"""启动本地 PostgreSQL、迁移及前后端，退出时只清理本次子进程。"""

import argparse
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def process_identity(pid):
    """读取进程启动时间与命令，防止残留PID被复用后误停其他进程。"""
    # ps的日期格式受终端语言和时区影响，固定查询环境以支持跨终端重启。
    environment = {**os.environ, "LC_ALL": "C", "TZ": "Asia/Shanghai"}
    return subprocess.run(
        ["ps", "-ww", "-p", str(pid), "-o", "lstart=", "-o", "args="],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    ).stdout.strip()


def _stable_child_identity(child, timeout=2.0):
    """等待刚 fork/symlink-reexec 的子进程稳定，避免记录下瞬态括号进程名或未跳转路径。"""
    deadline = time.monotonic() + timeout
    previous = ""
    while time.monotonic() < deadline:
        if child.poll() is not None:
            return ""
        identity = process_identity(child.pid)
        tail = identity.rsplit(" ", 1)[-1] if identity else ""
        if identity and not (tail.startswith("(") and tail.endswith(")")):
            if identity == previous:
                return identity
            previous = identity
        time.sleep(0.1)
    return previous or process_identity(child.pid)


def _install_stop_signals(handler):
    """注册常见终端退出信号，确保关闭窗口时也能清理本项目子进程。"""
    for sig_name in ("SIGTERM", "SIGINT", "SIGHUP"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, handler)


def _write_lock_state(state, children=()):
    """原子更新当前运行锁文件中的启动器与子进程组身份记录。"""
    state.seek(0)
    state.truncate()
    json.dump(
        {
            "pid": os.getpid(),
            "identity": process_identity(os.getpid()),
            "children": list(children),
        },
        state,
    )
    state.flush()


def _verified_alive_children(records):
    """筛选仍存活且命令行与启动时间与锁记录完全一致的项目子进程。"""
    matched = []
    for item in records or ():
        if not isinstance(item, dict):
            continue
        pid = item.get("pid")
        pgid = item.get("pgid", pid)
        identity = item.get("identity")
        if (
            type(pid) is not int
            or type(pgid) is not int
            or pid <= 1
            or pgid <= 1
            or not identity
        ):
            continue
        if process_identity(pid) == identity:
            matched.append({"pid": pid, "pgid": pgid, "identity": identity})
    return matched


def _terminate_process_group(pgid, pid, identity):
    """仅向身份仍匹配的已登记子进程组发送终止信号并等待退出。"""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process_identity(pid) != identity:
            return
        time.sleep(0.1)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return
    kill_deadline = time.monotonic() + 5
    while time.monotonic() < kill_deadline:
        if process_identity(pid) != identity:
            return
        time.sleep(0.05)


def _cleanup_orphaned_children(state, restart):
    """若上一次启动器意外中止未清理锁中登记的子进程，按策略拒绝 start 或安全清理 restart。"""
    state.seek(0)
    raw = state.read().strip()
    if not raw:
        return
    try:
        record = json.loads(raw)
    except ValueError:
        return
    alive = _verified_alive_children(record.get("children"))
    if not alive:
        return
    if not restart:
        pids = "、".join(str(item["pid"]) for item in alive)
        sys.exit(
            f"检测到上次启动的前后端进程仍在运行（PID {pids}）；请使用 ./scripts/start-local.sh restart 重启或先手动停止"
        )
    print("检测到上次意外残留的已登记前后端进程，正在停止…", flush=True)
    for item in alive:
        _terminate_process_group(item["pgid"], item["pid"], item["identity"])


@contextmanager
def running_instance(path, restart=False):
    """持有项目运行锁；重启只通知身份匹配的旧启动器并等待其清理。

    Args:
        path: 当前项目独享的运行锁文件，不保存环境变量或凭据。
        restart: 是否优雅结束已登记实例（含上次异常残留的已登记子进程），再取得运行锁。

    Raises:
        SystemExit: 重复启动、身份无法确认或旧实例未及时退出。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # 锁文件保留原inode，不在退出时删除，避免并发启动锁住不同文件。
    with path.open("a+") as state:
        os.chmod(path, 0o600)
        try:
            fcntl.flock(state, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not restart:
                sys.exit(
                    "本项目本地服务已运行；使用 ./scripts/start-local.sh restart 重启"
                )
            state.seek(0)
            try:
                record = json.load(state)
                pid = record["pid"]
                identity = record["identity"]
                if (
                    type(pid) is not int
                    or pid <= 1
                    or not identity
                    or process_identity(pid) != identity
                ):
                    raise ValueError("进程身份不匹配")
            except (ValueError, KeyError, TypeError):
                sys.exit(
                    "无法确认旧启动器身份；请在原终端按 Ctrl+C 后重新启动，不会停止未知进程"
                )
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            print("等待旧启动器停止前后端，PostgreSQL 保持运行…", flush=True)
            deadline = time.monotonic() + 30
            while True:
                try:
                    fcntl.flock(state, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        sys.exit("旧启动器30秒内未退出，重启取消；请检查原终端日志")
                    time.sleep(0.1)
        _cleanup_orphaned_children(state, restart)
        try:
            _write_lock_state(state)

            def register_children(children):
                """登记当前启动器管理的前后端子进程身份，供异常退出后安全恢复。"""
                records = []
                for child in children:
                    identity = _stable_child_identity(child)
                    if identity:
                        records.append(
                            {
                                "pid": child.pid,
                                "pgid": child.pid,
                                "identity": identity,
                            }
                        )
                _write_lock_state(state, records)

            yield register_children
        finally:
            state.seek(0)
            state.truncate()
            state.flush()
            fcntl.flock(state, fcntl.LOCK_UN)


def main():
    """解析启动或重启命令，在项目独占锁内完成初始化和服务运行。"""
    parser = argparse.ArgumentParser(description="启动或重启本地前后端，保留PostgreSQL")
    parser.add_argument(
        "command", nargs="?", default="start", choices=("start", "restart")
    )
    args = parser.parse_args()

    def stop(signum, frame):
        """初始化阶段也响应重启和终端关闭请求并释放运行锁。"""
        raise KeyboardInterrupt

    lock_path = Path(
        os.environ.get("START_LOCAL_LOCK") or (ROOT / ".local" / "start-local.lock")
    )
    _install_stop_signals(stop)
    try:
        with running_instance(lock_path, args.command == "restart") as register_children:
            start_services(register_children=register_children)
    except KeyboardInterrupt:
        pass


def _describe_port_listener(port):
    """只读查询正在监听本地指定端口的进程详情，便于用户人工排查冲突。"""
    try:
        output = subprocess.run(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
    except OSError:
        return ""
    pids = [
        int(line[1:])
        for line in output.splitlines()
        if line.startswith("p") and line[1:].isdigit()
    ]
    if not pids:
        return ""
    pid = pids[0]
    identity = process_identity(pid)
    cwd_output = subprocess.run(
        ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    cwd = next(
        (line[1:] for line in cwd_output.splitlines() if line.startswith("n")), ""
    )
    detail = f"PID {pid}"
    if cwd:
        detail += f"，目录 {cwd}"
    if identity:
        detail += f"：{identity}"
    return detail


def check_ports(ports):
    """允许已关闭连接的TIME_WAIT，但拒绝仍在监听的未知服务。"""
    for port in ports:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                listener = _describe_port_listener(port)
                if listener:
                    sys.exit(
                        f"端口 {port} 已被占用（{listener}）；请先停止对应本地服务或调整 .env；脚本不会杀死既有进程"
                    )
                sys.exit(
                    f"端口 {port} 已被占用，请先停止对应本地服务或调整 .env；脚本不会杀死既有进程"
                )


def start_services(register_children=None):
    """验证端口后启动本地服务，任一服务退出则停止另一服务。"""
    os.chdir(ROOT)
    load_dotenv(ROOT / ".env")
    os.environ.setdefault("PGHOST", "127.0.0.1")
    os.environ.setdefault("PGPORT", "55432")
    api_port = int(os.getenv("API_PORT", "8000"))
    web_port = int(os.getenv("WEB_PORT", "5173"))
    if api_port == web_port:
        sys.exit("API_PORT 与 WEB_PORT 不能相同")
    check_ports((api_port, web_port))
    if os.environ["PGHOST"] not in ("127.0.0.1", "localhost"):
        sys.exit("本地启动脚本仅连接本机 PostgreSQL，请设置 PGHOST=127.0.0.1")
    compose = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.local.yaml"]
    # 可复用本机已启动的同一项目库，不接管或修改它的容器配置。
    with socket.socket() as sock:
        reachable = sock.connect_ex(("127.0.0.1", int(os.environ["PGPORT"]))) == 0
    if not reachable:
        subprocess.run(
            [*compose, "up", "-d", "--wait", "--wait-timeout", "90", "postgres"],
            check=True,
        )
    sys.path.insert(0, str(ROOT / "api"))
    from app.db import engine
    from sqlalchemy import text

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(ROOT / "api/alembic.ini"),
            "upgrade",
            "head",
        ],
        check=True,
    )
    os.environ["API_PROXY_TARGET"] = f"http://127.0.0.1:{api_port}"
    children = []

    def stop(signum, frame):
        """将终止请求转交主流程，保证统一回收子进程组。"""
        raise KeyboardInterrupt

    _install_stop_signals(stop)
    try:
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(api_port),
                ],
                cwd=ROOT / "api",
                start_new_session=True,
            )
        )
        children.append(
            subprocess.Popen(
                [
                    "npm",
                    "run",
                    "dev",
                    "--",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(web_port),
                    "--strictPort",
                ],
                cwd=ROOT / "web",
                start_new_session=True,
            )
        )
        if register_children is not None:
            register_children(children)
        print(
            f"前端：http://localhost:{web_port}\nAPI：http://localhost:{api_port}/docs\n按 Ctrl+C 停止前后端，PostgreSQL 和数据保留。",
            flush=True,
        )
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("前端或后端已退出，请检查上方日志")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    main()
