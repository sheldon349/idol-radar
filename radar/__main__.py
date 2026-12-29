from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import threading
import webbrowser
from pathlib import Path

from .engine import DEFAULTS, Engine, add_builtin_accounts, merge_config
from .server import make_server
from .spare import answers, hold
from .store import Store


def lan_ips() -> list[str]:
    """手机能连到的局域网地址。只是问系统走哪块网卡，不会真的发数据；挂着代理时排除它的虚拟网卡。"""
    found = []
    for target in ("192.168.1.1", "192.168.0.1", "10.0.0.1", "172.16.0.1", "223.5.5.5"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect((target, 9))
                found.append(s.getsockname()[0])
            except OSError:
                pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    home = re.compile(r"192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.")
    ok = [ip for ip in dict.fromkeys(found) if not ip.startswith(("127.", "0.", "169.254.", "198.18.", "198.19."))]
    return sorted(ok, key=lambda ip: (not ip.startswith("192.168."), not home.match(ip)))


def again(path: Path, a: argparse.Namespace) -> int:
    """已经开着一份了：打开它的网页，自己退出。返回 3，启动雷达.bat 见了就把这个窗口关掉。"""
    print("地偶雷达已经在运行，正在打开网页……", flush=True)
    port = lambda: a.port or (json.loads(path.read_text("utf-8-sig")) if path.exists() else {}).get("port") or DEFAULTS["port"]
    if not answers(here(a.host), port()):
        print("网页还打不开：可能还在启动，或者正在更新存档。过一分钟再双击一次。")
        return 1
    if a.open:
        webbrowser.open(f"http://{here(a.host)}:{port()}/?key={json.loads(path.read_text('utf-8-sig'))['access_key']}")
    print("这个窗口几秒后自己关，原来那个黑色窗口要留着。" if a.open else "原来那个窗口要留着。")
    return 3


def here(host: str | None) -> str:
    """这台电脑自己打开网页用的地址。"""
    return "127.0.0.1" if host in (None, "", "0.0.0.0") else host


def main() -> int | None:
    ap = argparse.ArgumentParser(prog="python3 -m radar", description="地偶雷达")
    ap.add_argument("--data", default=os.environ.get("RADAR_DATA", "data"), help="配置和数据库所在目录")
    ap.add_argument("--host", help="0.0.0.0 = 同一 Wi-Fi 下的手机均可访问")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-poll", action="store_true", help="仅启动网页服务")
    ap.add_argument("--open", action="store_true", help="启动后在这台电脑上打开网页")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    data = Path(a.data)
    data.mkdir(parents=True, exist_ok=True)
    path = data / "config.json"
    if not (held := hold(data)):  # 一直拿着，同一份数据只开一个
        return again(path, a)
    if os.name == "nt" and a.open:
        ctypes.windll.kernel32.SetConsoleTitleW("地偶雷达：开着才会更新，关掉就停")
    print("地偶雷达正在启动，大约要十几秒……", flush=True)
    try:
        cfg = merge_config(json.loads(json.dumps(DEFAULTS)), json.loads(path.read_text("utf-8-sig")) if path.exists() else {})
    except ValueError as ex:
        print(f"{path} 写坏了{f'，在第 {ex.lineno} 行附近' if hasattr(ex, 'lineno') else ''}。改好再双击；改不好就把它删掉，重新填一遍设置。")
        return 1
    add_builtin_accounts(cfg)
    cfg["access_key"] = cfg["access_key"] or secrets.token_urlsafe(12)
    lock = threading.Lock()

    def save() -> None:
        with lock:  # 里面有登录 Cookie，只给自己读写
            tmp = path.with_suffix(".tmp")
            tmp.touch(mode=0o600)
            tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
            tmp.replace(path)

    save()
    if a.host:
        cfg["host"] = a.host
    if a.port:
        cfg["port"] = a.port
    try:
        engine = Engine(cfg, Store(str(data / "radar.db")), save)
    except sqlite3.DatabaseError as ex:
        print(f"{data / 'radar.db'} 读不出来（{ex}）。双击「更新存档」换一份新的。")
        return 1
    if n := engine.prune():
        logging.info("按新规则整理了 %d 个场次", n)
    try:
        server = make_server(engine, save)
    except OSError as ex:
        print(f"\n{cfg['port']} 这个端口被占着（{ex}）。\n别的文件夹里的雷达开着的话，先关掉它。还不行就用记事本打开 {path}，把 \"port\" 后面的 {cfg['port']} 改成 {cfg['port'] + 1}。")
        return 1
    if not a.no_poll:
        engine.start()
    urls = [f"http://{h}:{cfg['port']}/?key={cfg['access_key']}" for h in
            ((lan_ips() or ["这台电脑的局域网 IP"]) if cfg["host"] == "0.0.0.0" else [cfg["host"]])]
    print("\n地偶雷达已启动。" + ("手机连接同一 Wi-Fi 后，用 Safari 打开：" if cfg["host"] == "0.0.0.0" else "打开："))
    print("\n".join("  " + u for u in urls) + ("\n  （如有多个地址，请依次尝试）" if len(urls) > 1 else "") + "\n", flush=True)
    if a.open:
        webbrowser.open(f"http://{here(cfg['host'])}:{cfg['port']}/?key={cfg['access_key']}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        engine.stop.set()
    held.close()
    print("雷达已经停了。要再开，双击「启动雷达」。")


if __name__ == "__main__":
    raise SystemExit(main())
