from __future__ import annotations

import argparse
import json
import logging
import os
import re
import secrets
import socket
import threading
from pathlib import Path

from .engine import DEFAULTS, Engine, add_builtin_accounts, merge_config
from .server import make_server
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


def main() -> None:
    ap = argparse.ArgumentParser(prog="python3 -m radar", description="地偶雷达")
    ap.add_argument("--data", default=os.environ.get("RADAR_DATA", "data"), help="配置和数据库所在目录")
    ap.add_argument("--host", help="0.0.0.0 = 同一 Wi-Fi 下的手机均可访问")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-poll", action="store_true", help="仅启动网页服务")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    data = Path(a.data)
    data.mkdir(parents=True, exist_ok=True)
    path = data / "config.json"
    cfg = merge_config(json.loads(json.dumps(DEFAULTS)), json.loads(path.read_text("utf-8")) if path.exists() else {})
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
    engine = Engine(cfg, Store(str(data / "radar.db")), save)
    if n := engine.prune():
        logging.info("按新规则整理了 %d 个场次", n)
    server = make_server(engine, save)
    if not a.no_poll:
        engine.start()
    urls = [f"http://{h}:{cfg['port']}/?key={cfg['access_key']}" for h in
            ((lan_ips() or ["这台电脑的局域网 IP"]) if cfg["host"] == "0.0.0.0" else [cfg["host"]])]
    print("\n地偶雷达已启动。" + ("手机连接同一 Wi-Fi 后，用 Safari 打开：" if cfg["host"] == "0.0.0.0" else "打开："))
    print("\n".join("  " + u for u in urls) + ("\n  （如有多个地址，请依次尝试）" if len(urls) > 1 else "") + "\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        engine.stop.set()


if __name__ == "__main__":
    main()
