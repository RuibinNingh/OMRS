"""作业帮独立暂存；短租约、原子发布、私有权限，不保存到源码目录。"""
import hashlib
import json
import os
import re
from pathlib import Path
from ..common import questions_root
from ..vault_lifecycle import atomic_json, lease
from ..locking import write_lock


class ZybError(ValueError):
    def __init__(self, message, code='zuoyebang', status=400):
        super().__init__(message)
        self.code, self.status = code, status


def root(vault):
    path = Path(questions_root(os.path.realpath(vault))) / '.omrs' / 'zuoyebang'
    for parent in reversed([path, *path.parents]):
        if parent == Path(os.path.realpath(vault)) or Path(os.path.realpath(vault)) in parent.parents:
            if parent.is_symlink():
                raise ZybError('作业帮存储目录不允许符号链接')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


def location(vault, identity):
    if not isinstance(identity, str) or not re.fullmatch(r'(search|render|job)-[a-f0-9]{32}', identity):
        raise ZybError('作业帮记录编号不合法')
    path = root(vault) / identity
    if path.is_symlink():
        raise ZybError('作业帮记录不允许符号链接')
    return path


def read_json(path, default=None):
    if path.is_symlink():
        raise ZybError('作业帮文件不允许符号链接')
    try:
        return json.loads(path.read_text('utf-8'))
    except FileNotFoundError:
        if default is not None:
            return default
        raise ZybError('作业帮记录不存在', status=404)


def read(vault, identity):
    with lease(vault):
        return read_json(location(vault, identity) / 'record.json')


def save(vault, identity, record):
    with lease(vault), write_lock():
        directory = location(vault, identity)
        directory.mkdir(mode=0o700, exist_ok=True)
        atomic_json(str(directory / 'record.json'), record)


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()
