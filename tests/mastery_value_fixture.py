"""掌握度跨页验收的确定性题库和隔离服务；只接受临时Vault。"""
from contextlib import contextmanager
from datetime import date, timedelta
import importlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.request import urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_VERSION = "mastery-value-3"
DAY = date(2026, 12, 1)
DIAGRAM = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100">'
           '<title>运动方向示意图</title><rect width="300" height="100" fill="white"/>'
           '<path d="M10 80L280 20" fill="none" stroke="black" stroke-width="1.2"/>'
           '<text x="50" y="50" font-size="16">A → B</text></svg>')


def seed(vault, today=DAY):
    """实际多日反馈产生五种推荐类别，另有占位与停用题。"""
    from omrs.creation import create_question
    from omrs.feedback import process_feedback
    from omrs.sessions import create_session_from_selection
    from omrs.question_ops import suspend_question
    subjects = ["物理", "化学", "数学", "数学", "数学", "物理", "数学", "化学", "数学", "物理", "数学", "化学"]
    questions = []
    for index, subject in enumerate(subjects):
        question = (f"第{index + 1}道合成题：已知 $x+1=2$，求 $x$。" + "比较条件、说明理由。" * (index % 3 * 5))
        if index == 1:
            question += "\n\n| 项目 | 数值 |\n| --- | --- |\n| 测量 | $\\frac{1}{2}$ |"
        if index == 9:
            question = "![[示意图.svg]]\n\n根据图中位置，判断物体运动方向。"
        class CreationDay(date):
            @classmethod
            def today(cls):
                return today
        with patch('omrs.creation.datetime', SimpleNamespace(date=CreationDay)):
            questions.append(create_question(str(vault), subject, "价值验收", 5, question_text=question, answer_text="$x=1$"))
    attachment = Path(vault, '错题', '附件')
    attachment.mkdir(parents=True, exist_ok=True)
    # 正式题图检索同时兼容同级附件；不联网获取图片。
    for folder in (attachment,):
        folder.mkdir(parents=True, exist_ok=True)
        from omrs.question_svg import inspect
        inspect(DIAGRAM.encode())
        (folder / '示意图.svg').write_text(DIAGRAM)

    def feedback(index, ago, score, correct):
        with patch('omrs.feedback.business_today', return_value=today - timedelta(days=ago)):
            process_feedback(str(vault), [{"question_id": questions[index]["question_id"], "sub_score": score, "is_correct": correct}])

    for index in (2, 3):
        feedback(index, 90, 6, True)
        feedback(index, 90, 6, True)
    for index in (4, 5):
        feedback(index, 90, 8, True)
    feedback(6, 2, 2, False)
    for ago in (8, 5, 2):
        feedback(7, ago, 2, False)
    for index in (8, 9, 10):
        feedback(index, 0, 8, True)
    feedback(8, 0, 8, False)  # 80%边界仍为early，击杀标签已退出。
    feedback(11, 3, 2, False)
    suspend_question(str(vault), questions[11]['uid'])
    create_session_from_selection(str(vault), [{"question_id": questions[10]["question_id"], "source": "proficiency"}])
    return questions


def serve(tree, vault, port, today):
    os.environ.pop('OMRS_SYSTEMD_SERVICE', None)
    os.environ.pop('OMRS_BOXDETECT_CONTROL', None)
    sys.path.insert(0, str(tree))
    common = importlib.import_module('omrs.common')
    common.business_today = lambda *args, **kwargs: today
    cli = importlib.import_module('omrs.cli')
    for module in list(sys.modules.values()):
        if getattr(module, '__name__', '').startswith('omrs.') and hasattr(module, 'business_today'):
            module.business_today = common.business_today
    original = socket.socket.connect

    def local_connect(sock, address):
        if isinstance(address, tuple) and (address[0] not in ('127.0.0.1', '::1', 'localhost') or address[1] != port):
            raise OSError('隔离验收禁止出站连接')
        return original(sock, address)

    socket.socket.connect = local_connect
    sys.argv = ['omrs_engine.py', '--vault', str(vault), 'serve', '-p', str(port)]
    cli.main()


@contextmanager
def instance(vault, out, *, tree=ROOT, today=DAY):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {key: value for key, value in os.environ.items() if key not in ('OMRS_SYSTEMD_SERVICE', 'OMRS_BOXDETECT_CONTROL')}
    log_path = Path(out) / 'server.log'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('w') as log:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--serve', str(vault), str(tree), str(port), today.isoformat()],
                                   cwd=tree, env=env, stdout=log, stderr=log)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(150):
                try:
                    with urlopen(base + '/api/status', timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    if process.poll() is not None:
                        raise RuntimeError(f'隔离服务退出，见{log_path}')
                    time.sleep(.2)
            else:
                raise RuntimeError(f'隔离服务未就绪，见{log_path}')
            yield base
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != '--serve':
        raise SystemExit('该入口只用于隔离验收子进程')
    serve(Path(sys.argv[3]), Path(sys.argv[2]), int(sys.argv[4]), date.fromisoformat(sys.argv[5]))
