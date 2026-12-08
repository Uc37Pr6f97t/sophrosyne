"""Sophrosyne 顶层入口（main.py）：系统托盘 + 守护，后台托管「接入服务(src/server.py) + MCP服务(src/mcp_service.py)」。

- 右下角托盘图标：右键菜单可看状态 / 打开数据目录 / 打开今日报告 / 重启 / 退出；
- 子进程异常自动重启；
- 单实例（避免重复起端口冲突）；
- 用 pythonw.exe 启动即无控制台窗口；放入「启动」文件夹可开机自启。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
PY = sys.executable

from appconfig import load_panel_runtime, load_tray_runtime  # noqa: E402
from core.logging import setup_logging  # noqa: E402
from core.maintenance import purge_old_events  # noqa: E402

rt = load_tray_runtime()
CREATE_NO_WINDOW = 0x08000000
DBDIR = (ROOT / rt.storage.db_path).parent
DATA = DBDIR.parent
LOGS = ROOT / rt.storage.logs_dir
REPORTS = ROOT / rt.storage.reports_dir
LOCK_PORT = rt.tray.lock_port  # 单实例锁：占用该本地端口

PROCS: dict[str, subprocess.Popen] = {}
# 托管的子进程（名字, 脚本）；start_all 与 _supervise 共用，避免两处各写一份
CHILDREN: tuple[tuple[str, str], ...] = (
    ("ingest", "src/server.py"),
    ("mcp", "src/mcp_service.py"),
    ("panel", "src/panel_service.py"),
)
_lock_sock = None


def ensure_dirs() -> None:
    for d in (DBDIR, LOGS, REPORTS):
        d.mkdir(parents=True, exist_ok=True)


def _env() -> dict:
    e = os.environ.copy()
    e["PYTHONPATH"] = str(ROOT / "src")
    e["PYTHONIOENCODING"] = "utf-8"
    e["SOPHROSYNE_CONFIG"] = str(ROOT / "config" / "config.json")
    return e


def _log(name: str):
    LOGS.mkdir(parents=True, exist_ok=True)
    return open(LOGS / f"{name}.log", "a", encoding="utf-8")


def start_child(name: str, script: str) -> None:
    if name in PROCS and PROCS[name].poll() is None:
        return
    PROCS[name] = subprocess.Popen(
        [PY, str(ROOT / script)],
        cwd=str(ROOT), env=_env(),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,  # 子进程自建日志，避免重复大文件
        creationflags=CREATE_NO_WINDOW,
    )


def stop_child(name: str) -> None:
    p = PROCS.get(name)
    if p and p.poll() is None:
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


def start_all() -> None:
    for name, script in CHILDREN:
        start_child(name, script)


def stop_all() -> None:
    for n in list(PROCS):
        stop_child(n)


def _alive() -> bool:
    return all(p.poll() is None for p in PROCS.values()) and len(PROCS) == len(CHILDREN)


def _status_text() -> str:
    if not PROCS:
        return "未启动"
    parts = []
    for n, p in PROCS.items():
        parts.append(f"{n}:{'●' if p.poll() is None else '○'}")
    return "运行中" if _alive() else "部分停止 " + " ".join(parts)


def _icon_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((6, 6, 58, 58), radius=14, fill=(13, 148, 136, 255))
    d.text((22, 18), "S", fill=(255, 255, 255, 255))
    return img


icon: pystray.Icon = None  # type: ignore


def _open_dir() -> None:
    DATA.mkdir(exist_ok=True)
    os.startfile(str(DATA))  # type: ignore[attr-defined]


def _open_report() -> None:
    files = sorted(REPORTS.glob("report_*.md"))
    if files:
        os.startfile(str(files[-1]))  # type: ignore[attr-defined]


def _panel_url() -> str | None:
    """面板地址（经 appconfig 读配置；读不到不影响托盘其余功能）。"""
    try:
        return load_panel_runtime().panel.base_url
    except Exception:
        return None


def _open_panel() -> None:
    url = _panel_url()
    if url:
        os.startfile(url)  # type: ignore[attr-defined]


def _restart() -> None:
    stop_all()
    time.sleep(0.5)
    start_all()
    if icon:
        icon.update_menu()


def _quit() -> None:
    stop_all()
    if icon:
        icon.stop()


def _supervise() -> None:
    """按 rt.tray.supervisor_interval_s 巡检，子进程挂了自动重启。"""
    while True:
        time.sleep(rt.tray.supervisor_interval_s)
        for name, script in CHILDREN:
            p = PROCS.get(name)
            if p is None or p.poll() is not None:
                start_child(name, script)
        if icon:
            try:
                icon.update_menu()
            except Exception:
                pass


def purge_once() -> tuple[int, str | None]:
    """按保留期归档+清理过期事件（尽力而为，不抛）。"""
    try:
        db = ROOT / rt.storage.db_path
        arch = ROOT / rt.storage.archive_dir
        return purge_old_events(str(db), rt.storage.retention_days, str(arch))
    except Exception:
        return 0, None


def _purge_loop() -> None:
    purge_once()  # 启动先跑一次
    while True:
        time.sleep(rt.tray.purge_interval_h * 3600)
        purge_once()


def main() -> None:
    global _lock_sock, icon
    ensure_dirs()
    setup_logging("main", str(LOGS), rt.logging)
    # 单实例
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        _lock_sock = s
    except OSError:
        # 已有实例在跑
        sys.exit(0)

    start_all()
    threading.Thread(target=_supervise, daemon=True).start()
    threading.Thread(target=_purge_loop, daemon=True).start()

    _days = rt.storage.retention_days
    menu = pystray.Menu(
        pystray.MenuItem(lambda _: "状态: " + _status_text(), None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("打开数据目录", lambda: _open_dir()),
        pystray.MenuItem("打开今日报告", lambda: _open_report()),
        pystray.MenuItem("打开面板", lambda: _open_panel()),
        pystray.MenuItem("重启服务", lambda: _restart()),
        pystray.MenuItem(f"清理过期数据（>{_days}天）", lambda: purge_once()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", lambda: _quit()),
    )
    icon = pystray.Icon("sophrosyne", _icon_image(), "Sophrosyne 日省", menu)
    icon.run()


if __name__ == "__main__":
    main()
