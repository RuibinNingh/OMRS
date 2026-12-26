"""按题目图片下标读取附件原件；不接受客户端文件名或路径。

共享校验仅解码原字节，不重新编码。Pillow 在校验时才导入，普通 Web
启动和仅导入本模块不增加第三方依赖。
"""

from contextlib import contextmanager
import io
import os
import stat
import warnings

from .common import ATTACHMENTS_DIR, QUESTIONS_DIR
from .path_safety import safe_component

MAX_IMAGE_BYTES = 8 * 1024 * 1024
_FORMATS = {"image/png": "png", "image/jpeg": "jpeg", "image/gif": "gif"}
_DIRECTORY_FDS = (os.open in os.supports_dir_fd and os.scandir in os.supports_fd
                  and hasattr(os, "O_NOFOLLOW"))


def validate_original_image(raw):
    """复用 MCP 上传的完整解码保护，返回元数据与原始字节。"""
    from PIL import Image, UnidentifiedImageError
    from . import drafts

    checked = drafts._validate_mcp_bytes(raw)
    mime, width, height = checked["mime"], checked["width"], checked["height"]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(checked["data"])) as original:
                if Image.MIME.get(original.format) != mime or original.size != (width, height):
                    raise ValueError("图片格式或尺寸与实际内容不一致")
                original.verify()
            # 逐帧检查像素流；始终返回 checked 中的原件，不保存解码结果。
            with Image.open(io.BytesIO(checked["data"])) as original:
                pixels = 0
                for frame in range(100):
                    original.seek(frame)
                    pixels += original.width * original.height
                    if pixels > drafts._MCP_MAX_IMAGE_PIXELS:
                        raise ValueError("图片解码像素总量超过 4000 万限制")
                    original.load()
                    try:
                        original.seek(frame + 1)
                    except EOFError:
                        break
                else:
                    raise ValueError("图片帧数超过 100 帧限制")
    except (OSError, SyntaxError, EOFError, UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("图片内容无法完整解码，请提供有效 PNG / JPEG / GIF") from exc
    return {**checked, "format": _FORMATS[mime]}


def _linked(info):
    # Windows 的目录联接也是重解析点，不能只检查符号链接 mode。
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)))


def _identity(info):
    return info.st_dev, info.st_ino


def _file_flags():
    return (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0))


@contextmanager
def _directory(name, parent=None):
    kwargs = {"dir_fd": parent} if parent is not None else {}
    expected = os.stat(name, follow_symlinks=False, **kwargs)
    if _linked(expected) or not stat.S_ISDIR(expected.st_mode):
        raise ValueError("题图附件目录不是安全的普通目录")
    descriptor = os.open(name, _file_flags() | os.O_DIRECTORY, **kwargs)
    try:
        if _identity(os.fstat(descriptor)) != _identity(expected):
            raise ValueError("题图附件目录在读取期间发生变化，请重试")
        yield descriptor
    finally:
        os.close(descriptor)


def _open_image(name, parent=None, expected=None):
    kwargs = {"dir_fd": parent} if parent is not None else {}
    expected = expected or os.stat(name, follow_symlinks=False, **kwargs)
    if _linked(expected) or not stat.S_ISREG(expected.st_mode):
        raise ValueError("题目引用的图片不是安全的普通文件")
    descriptor = os.open(name, _file_flags(), **kwargs)
    try:
        actual = os.fstat(descriptor)
        if not stat.S_ISREG(actual.st_mode) or _identity(actual) != _identity(expected):
            raise ValueError("题目引用的图片在读取期间发生变化，请重试")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _read_bytes(descriptor, maximum=MAX_IMAGE_BYTES):
    before = os.fstat(descriptor)
    if maximum is not None and before.st_size > maximum:
        raise ValueError('SVG配图超过256KiB' if maximum == 256 * 1024 else '题图超过 MCP 单次图片返回限制（8 MiB）')
    chunks, size = [], 0
    while maximum is None or size <= maximum:
        chunk = os.read(descriptor, 64 * 1024 if maximum is None else min(64 * 1024, maximum + 1 - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    if maximum is not None and size > maximum:
        raise ValueError('SVG配图超过256KiB' if maximum == 256 * 1024 else '题图超过 MCP 单次图片返回限制（8 MiB）')
    after = os.fstat(descriptor)
    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise ValueError("题目引用的图片在读取期间发生变化，请重试")
    return b"".join(chunks)


def _read_from_directory_fds(vault, name, maximum=MAX_IMAGE_BYTES):
    found = None

    def visit(parent):
        nonlocal found
        with os.scandir(parent) as entries:
            for entry in entries:
                if entry.name == name:
                    if found is not None:
                        raise ValueError("题目引用的图片文件名不唯一，无法确定原图")
                    found = _open_image(entry.name, parent)
                elif entry.is_dir(follow_symlinks=False):
                    with _directory(entry.name, parent) as child:
                        visit(child)

    try:
        with _directory(vault) as base:
            with _directory(QUESTIONS_DIR, base) as questions:
                with _directory(ATTACHMENTS_DIR, questions) as attachments:
                    visit(attachments)
                    if found is None:
                        raise ValueError("题目引用的图片不存在")
                    return _read_bytes(found, maximum)
    finally:
        if found is not None:
            os.close(found)


def _read_from_paths(vault, name, maximum=MAX_IMAGE_BYTES):
    """无目录 FD 的平台：拒绝重解析点，并比对目录与文件身份。"""
    roots = [os.path.join(vault, QUESTIONS_DIR)]
    roots.append(os.path.join(roots[0], ATTACHMENTS_DIR))
    directories, candidate = {}, None

    def check_directory(path):
        info = os.lstat(path)
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("题图附件目录不是安全的普通目录")
        identity = _identity(info)
        if path in directories and directories[path] != identity:
            raise ValueError("题图附件目录在读取期间发生变化，请重试")
        directories[path] = identity

    def visit(path):
        nonlocal candidate
        check_directory(path)
        with os.scandir(path) as entries:
            for entry in entries:
                if os.path.normcase(entry.name) == os.path.normcase(name):
                    if candidate is not None:
                        raise ValueError("题目引用的图片文件名不唯一，无法确定原图")
                    # Windows 的 DirEntry.stat() 不提供真实 st_dev/st_ino；
                    # 独立 lstat 才能与打开后的 fstat 做同一文件身份校验。
                    candidate = entry.path, os.lstat(entry.path)
                elif entry.is_dir(follow_symlinks=False):
                    visit(entry.path)
        check_directory(path)

    for root in [vault, *roots]:
        check_directory(root)
    visit(roots[-1])
    if candidate is None:
        raise ValueError("题目引用的图片不存在")
    path, expected = candidate
    for directory in list(directories):
        check_directory(directory)
    with_descriptor = _open_image(path, expected=expected)
    try:
        raw = _read_bytes(with_descriptor, maximum)
        for directory in list(directories):
            check_directory(directory)
        if _identity(os.lstat(path)) != _identity(expected) or _linked(os.lstat(path)):
            raise ValueError("题目引用的图片在读取期间发生变化，请重试")
        return raw
    finally:
        os.close(with_descriptor)


def _attachment_parts(name):
    """逻辑附件名只在 HTTP 层解码一次，不接受磁盘绝对路径。"""
    if not isinstance(name, str) or not name or os.path.isabs(name) or "\\" in name:
        raise ValueError("附件名称不安全")
    parts = name.split("/")
    for part in parts:
        safe_component(part, "附件名称")
        if part != part.strip() or any(ord(char) < 32 for char in part):
            raise ValueError("附件名称不安全")
    return parts


def attachment_path(vault, name):
    """兼容导出查找；仅在附件树内唯一定位，逐层拒绝链接。"""
    parts = _attachment_parts(name)
    root = os.path.join(os.path.abspath(vault), QUESTIONS_DIR, ATTACHMENTS_DIR)
    for directory in (os.path.abspath(vault), os.path.dirname(root), root):
        info = os.lstat(directory)
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("附件目录不安全")
    if len(parts) > 1:
        current = root
        for part in parts[:-1]:
            current = os.path.join(current, part)
            info = os.lstat(current)
            if _linked(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError("附件目录不安全")
        candidates = [os.path.join(current, parts[-1])]
    else:
        candidates = []
        for current, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [part for part in dirs if not _linked(os.lstat(os.path.join(current, part)))]
            if parts[0] in files:
                candidates.append(os.path.join(current, parts[0]))
    if len(candidates) != 1:
        raise ValueError("附件不存在或文件名不唯一")
    info = os.lstat(candidates[0])
    if _linked(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError("附件不是安全的普通文件")
    return candidates[0]


def publish_attachment(vault, name, raw, maximum):
    """以不可覆盖的原子操作发布已通过领域校验的题图。"""
    _attachment_parts(name)
    if '/' in name or not 0 < len(raw) <= maximum:
        raise ValueError("附件名称或大小不合法")
    if not _DIRECTORY_FDS:
        _save_from_paths(vault, name, raw, maximum)
        return
    with _directory(os.path.abspath(vault)) as base, _directory(QUESTIONS_DIR, base) as questions:
        try:
            os.mkdir(ATTACHMENTS_DIR, dir_fd=questions)
        except FileExistsError:
            pass
        with _directory(ATTACHMENTS_DIR, questions) as attachments:
            try:
                descriptor = _open_image(name, attachments)
            except FileNotFoundError:
                temp_name = '.image-' + os.urandom(16).hex()
                descriptor = os.open(temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=attachments)
                try:
                    with os.fdopen(descriptor, 'wb') as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    try:
                        os.link(temp_name, name, src_dir_fd=attachments, dst_dir_fd=attachments, follow_symlinks=False)
                    except FileExistsError:
                        descriptor = _open_image(name, attachments)
                        try:
                            if _read_bytes(descriptor, maximum) != raw:
                                raise ValueError('附件已有不同内容，不能覆盖')
                        finally:
                            os.close(descriptor)
                    os.fsync(attachments)
                finally:
                    os.unlink(temp_name, dir_fd=attachments)
            else:
                try:
                    if _read_bytes(descriptor, maximum) != raw:
                        raise ValueError('附件已有不同内容，不能覆盖')
                finally:
                    os.close(descriptor)


def _save_from_paths(vault, name, raw, maximum):
    """无目录FD的平台仍逐层拒绝重解析点，核对身份并以硬链接原子发布。"""
    base = os.path.abspath(vault)
    questions = os.path.join(base, QUESTIONS_DIR)
    attachments = os.path.join(questions, ATTACHMENTS_DIR)
    directories = {}

    def check(path):
        info = os.lstat(path)
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError('附件目录不是安全的普通目录')
        identity = _identity(info)
        if path in directories and directories[path] != identity:
            raise ValueError('附件目录在保存期间变化，请重试')
        directories[path] = identity

    for path in (base, questions):
        check(path)
    try:
        os.mkdir(attachments)
    except FileExistsError:
        pass
    check(attachments)
    target = os.path.join(attachments, name)
    temp = os.path.join(attachments, '.image-' + os.urandom(16).hex())
    try:
        with open(temp, 'xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        for path in directories:
            check(path)
        try:
            os.link(temp, target)
        except FileExistsError:
            pass
        descriptor = _open_image(target)
        try:
            if _read_bytes(descriptor, maximum) != raw:
                raise ValueError('附件已有不同内容，不能覆盖')
        finally:
            os.close(descriptor)
        for path in directories:
            check(path)
    finally:
        # 目录已被替换时不沿新路径删除文件。
        if all(_identity(os.lstat(path)) == identity and not _linked(os.lstat(path))
               for path, identity in directories.items()):
            os.unlink(temp)


def read_attachment_image(vault, name, *, maximum=None):
    """Web/报告共用受限读取；保留已有大图，不套 MCP 的 8 MiB 返回限制。"""
    from .images import image_size
    parts = _attachment_parts(name)
    base = os.path.abspath(vault)
    from .question_svg import MAX_BYTES
    if name.lower().endswith('.svg'):
        maximum = min(MAX_BYTES, maximum) if maximum is not None else MAX_BYTES
    if len(parts) == 1:
        raw = (_read_from_directory_fds(base, parts[0], maximum) if _DIRECTORY_FDS
               else _read_from_paths(base, parts[0], maximum))
    elif _DIRECTORY_FDS:
        from contextlib import ExitStack
        with ExitStack() as stack:
            parent = stack.enter_context(_directory(base))
            for part in (QUESTIONS_DIR, ATTACHMENTS_DIR, *parts[:-1]):
                parent = stack.enter_context(_directory(part, parent))
            descriptor = _open_image(parts[-1], parent)
            try:
                raw = _read_bytes(descriptor, maximum)
            finally:
                os.close(descriptor)
    else:
        path = attachment_path(base, name)
        directories = [base, os.path.join(base, QUESTIONS_DIR), os.path.join(base, QUESTIONS_DIR, ATTACHMENTS_DIR)]
        for part in parts[:-1]:
            directories.append(os.path.join(directories[-1], part))
        identities = {directory: _identity(os.lstat(directory)) for directory in directories}
        expected = os.lstat(path)
        descriptor = _open_image(path, expected=expected)
        try:
            raw = _read_bytes(descriptor, maximum)
            for directory, identity in identities.items():
                actual = os.lstat(directory)
                if _linked(actual) or _identity(actual) != identity:
                    raise ValueError("附件目录在读取期间发生变化")
            actual = os.lstat(path)
            if _linked(actual) or _identity(actual) != _identity(expected):
                raise ValueError("附件文件在读取期间发生变化")
        finally:
            os.close(descriptor)
    from .question_svg import is_svg, inspect, verify_name
    if is_svg(raw) or name.lower().endswith('.svg'):
        inspect(raw)
        verify_name(name, raw)
        return raw, 'image/svg+xml'
    mime, _width, _height = image_size(raw)
    return raw, mime


def read_question_image(vault, uid, image_index, *, original_svg=False):
    """按共享 get_question.images 的当前顺序返回 (原始字节, 格式)。"""
    from .agent.tools import read as read_tools

    if not isinstance(uid, str) or not uid.strip() or len(uid) > 200:
        raise ValueError("uid 必须是 1 到 200 个字符的题目编号")
    if type(image_index) is not int or image_index < 0:
        raise ValueError("image_index 必须是从 0 开始的整数")
    images = read_tools.get_question({"vault": vault}, {"uid": uid.strip()})["result"]["images"]
    if not images:
        raise ValueError("题目没有引用图片")
    if image_index >= len(images):
        raise ValueError("图片下标超出题目图片列表范围")
    return _read_referenced(vault, images[image_index], original_svg=original_svg)


def attach_question_images(vault, names, *, max_count=6, max_total=MAX_IMAGE_BYTES):
    """按 get_question.images 的顺序读取多张题图，供一次读题同时返回。

    返回 (图片列表, 附带清单, 未附带清单)。单张读取失败或超出总量只跳过该张并写明原因，正文照常返回。"""
    pictures, attached, skipped, total = [], [], [], 0
    for index, name in enumerate(names):
        if len(pictures) >= max_count:
            skipped.append({"image_index": index, "reason": f"一次最多附带 {max_count} 张，请用 get_question_image 读取"})
            continue
        try:
            raw, image_format = _read_referenced(vault, name)
        except ValueError as exc:
            skipped.append({"image_index": index, "reason": str(exc)})
            continue
        if total + len(raw) > max_total:
            skipped.append({"image_index": index, "reason": "图片总量超过一次返回上限，请用 get_question_image 读取"})
            continue
        total += len(raw)
        pictures.append((raw, image_format))
        attached.append({"image_index": index, "name": name})
    return pictures, attached, skipped


def _read_referenced(vault, reference, *, original_svg=False):
    """读取正文引用的一张附件；只接受题目自己的引用名。"""
    try:
        name = safe_component(reference, "题图文件名")
        if any(ord(char) < 32 for char in name):
            raise ValueError("题图文件名包含控制字符")
    except (TypeError, ValueError):
        raise ValueError("题目引用的图片文件名不安全") from None
    try:
        base = os.path.realpath(vault)
        raw = (_read_from_directory_fds(base, name) if _DIRECTORY_FDS
               else _read_from_paths(base, name))
    except FileNotFoundError:
        raise ValueError("题目引用的图片不存在") from None
    except OSError:
        raise ValueError("题目引用的图片无法安全读取") from None
    from .question_svg import is_svg, inspect, verify_name, to_png
    if is_svg(raw) or name.lower().endswith('.svg'):
        inspect(raw)
        verify_name(name, raw)
        return (raw, 'svg') if original_svg else (to_png(raw), 'png')
    checked = validate_original_image(raw)
    return checked["data"], checked["format"]


def read_draft_image(vault, draft_id, image_index):
    """只读草稿来源列表中的原件，验证 SHA 和目录/文件身份。"""
    import hashlib
    import re
    from . import drafts
    from .common import QUESTIONS_DIR

    if not isinstance(draft_id, str) or not draft_id.strip() or len(draft_id) > 200:
        raise ValueError('draft_id 不能为空或超长')
    if type(image_index) is not int or image_index < 0:
        raise ValueError('image_index 必须是从 0 开始的整数')
    draft = drafts.get_draft(vault, draft_id.strip(), readonly=True)
    sources = draft.get('source_images') or []
    if image_index >= len(sources):
        raise ValueError('图片下标超出草稿来源图片列表范围')
    source = sources[image_index]
    sha = source.get('sha256', '')
    formats = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/gif': 'gif'}
    if not re.fullmatch('[0-9a-f]{64}', sha) or source.get('mime') not in formats:
        raise ValueError('草稿原图身份不合法')
    name = sha + '.' + formats[source['mime']]
    parts = [QUESTIONS_DIR, '.omrs', 'drafts', 'images']
    try:
        if _DIRECTORY_FDS:
            from contextlib import ExitStack
            with ExitStack() as stack:
                parent = stack.enter_context(_directory(os.path.realpath(vault)))
                for part in parts:
                    parent = stack.enter_context(_directory(part, parent))
                descriptor = _open_image(name, parent)
                try:
                    raw = _read_bytes(descriptor)
                finally:
                    os.close(descriptor)
        else:
            path = os.path.realpath(vault)
            directories = []
            for part in parts:
                path = os.path.join(path, part)
                info = os.lstat(path)
                if _linked(info) or not stat.S_ISDIR(info.st_mode):
                    raise ValueError('草稿图片目录不安全')
                directories.append((path, _identity(info)))
            descriptor = _open_image(os.path.join(path, name))
            try:
                raw = _read_bytes(descriptor)
                for directory, identity in directories:
                    if _identity(os.lstat(directory)) != identity or _linked(os.lstat(directory)):
                        raise ValueError('草稿图片目录在读取期间变化')
            finally:
                os.close(descriptor)
    except OSError:
        raise ValueError('草稿原图无法安全读取') from None
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError('草稿原图内容与登记 SHA 不一致')
    checked = validate_original_image(raw)
    return checked['data'], checked['format']
