"""本机备用：同一份数据只开一个雷达；把云端的存档换到本机。

更新存档.bat 运行的是 python -m radar.spare。下载好、检查过才换，旧的改名留一份；没下载成就什么都不动。"""
from __future__ import annotations

import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

from .parser import same_event
from .sources import trust
from .store import Store

STATE = (("https://raw.githubusercontent.com/sheldon349/idol-radar/state/radar.db", {}),
         ("https://api.github.com/repos/sheldon349/idol-radar/contents/radar.db?ref=state", {"Accept": "application/vnd.github.raw+json"}))  # 同一份存档的两个地址，前一个打不开就换后一个


def hold(data: Path):
    """占住这份数据，返回的东西要一直拿着。已经有程序占着的返回 None；那个程序一关，系统自己会放开。"""
    f = open(data / "radar.lock", "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def answers(host: str, port: int, wait: float = 60) -> bool:
    """这个地址上的雷达能打开了没有。刚双击过、还在启动的，等它一会儿。"""
    end = time.monotonic() + wait
    while True:
        c = http.client.HTTPConnection(host, port, timeout=5)  # 不走系统代理
        try:
            c.request("GET", "/healthz")
            if (c.getresponse().getheader("Server") or "").startswith("idol-radar"):
                return True
        except (OSError, http.client.HTTPException):
            pass
        finally:
            c.close()
        if time.monotonic() >= end:
            return False
        time.sleep(.5)


def look(path: Path) -> tuple[list[dict], str]:
    """存档里的全部场次，和它最后一次有动静是什么时候。读不出来的抛 sqlite3.Error。"""
    db = sqlite3.connect(path)
    try:
        if (bad := db.execute("PRAGMA quick_check").fetchone()[0]) != "ok":
            raise sqlite3.DatabaseError(bad)
        return [dict(json.loads(d), id=i, first_seen=a, updated=b) for i, d, a, b in db.execute("SELECT id, data, first_seen, updated FROM events")], db.execute("SELECT max(at) FROM seen").fetchone()[0] or ""
    finally:
        db.close()


def fetch(to: Path) -> tuple[list[str], str]:
    """下载云端的存档。返回 (每个地址怎么没成，空的就是成了, 存档到什么时候)。"""
    bad = []
    for url, head in STATE:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=30, context=trust()) as r:
                to.write_bytes(r.read())
            events, at = look(to)
            if events:
                return [], at
            bad.append("存档是空的")
        except (OSError, http.client.HTTPException, sqlite3.Error, ValueError) as ex:
            bad.append(str(getattr(ex, "reason", ex))[:80] or type(ex).__name__)
    return bad, ""


def carry(mine: list[dict], store: Store, since: str) -> int:
    """本机收藏的、手动添加的，还有云端停了以后（since）本机才看到的，放进新的存档。已经有这一场的，标上收藏就行。"""
    there, n = store.events("", hidden=True), 0
    for e in mine:
        hands = [s for s in e["sources"] if s["kind"] == "手动" and not s.get("hand")]  # 带 hand 的是更正.txt 补的，自己会再补上
        if not (e.get("starred") or hands or e["first_seen"] > since):
            continue
        same = [x for x in there if same_event(x, e) or all(x.get(k) == e.get(k) for k in ("date", "title", "city", "start"))]
        if same:
            x = max(same, key=lambda x: (x.get("start") == e.get("start"), x["title"] == e["title"]))
            have = {s.get("url") for s in x["sources"]}
            x.update(starred=bool(x.get("starred") or e.get("starred")), sources=[*x["sources"], *(s for s in hands if s.get("url") not in have)])
            store.patch(x["id"], starred=x["starred"], sources=x["sources"])
        else:
            with store.lock, store.db:
                store.db.execute("INSERT INTO events(date,data,first_seen,updated) VALUES(?,?,?,?)", (e["date"], json.dumps({k: v for k, v in e.items() if k not in ("id", "first_seen", "updated")}, ensure_ascii=False), e["first_seen"], e["updated"]))
        n += 1
    return n


def swap(new: Path, db: Path, old: Path) -> None:
    """旧的改名留一份，换上新的。写到一半关掉时留下的 -journal 跟着旧的走，免得写坏新的。"""
    if had := db.exists():
        os.replace(db, old)
        Path(f"{old}-journal").unlink(missing_ok=True)
        if Path(f"{db}-journal").exists():
            os.replace(f"{db}-journal", f"{old}-journal")
    try:
        os.replace(new, db)
    except OSError:
        if had:
            os.replace(old, db)
        raise


def update(data: Path) -> int:
    data.mkdir(parents=True, exist_ok=True)
    if not (lock := hold(data)):
        print("雷达还开着。先关掉它的黑色窗口，再双击「更新存档」。")
        return 1
    db, new, old = data / "radar.db", data / "下载中.db", data / "上一份.db"
    try:
        print("正在下载云端的存档，大约 4 MB，网慢时要等几分钟……", flush=True)
        bad, at = fetch(new)
        if bad:
            print(f"没有下载成（{'；'.join(bad)}）。\n本机的存档没有动，雷达照常能用。\n换个网络，或者打开代理软件里的「系统代理」，再双击一次。")
            return 1
        try:
            mine, lost = look(db)[0] if db.exists() else [], ""
        except (sqlite3.Error, ValueError):
            mine, lost = [], "本机原来的存档已经读不出来，收藏的和手动添加的场次没能带过来。\n"
        store = Store(str(new))
        try:
            n, total = carry(mine, store, at), len(store.events())
            store.tidy()
        finally:
            store.db.close()
        swap(new, db, old)
        print(f"换好了。云端的存档到北京时间 {at[5:16].replace('T', ' ')}，今天起有 {total} 场。\n" + lost
              + (f"本机的 {n} 场（收藏的、手动添加的、云端还没有的）都留着。\n" if n else "") + (f"旧的那份改名叫 {old}。\n" if old.exists() else "") + "现在可以双击「启动雷达」。")
        return 0
    except (OSError, sqlite3.Error) as ex:
        print(f"没有换成：{ex}\n本机的存档没有动，雷达照常能用。")
        return 1
    finally:
        for tail in ("", "-journal"):
            Path(f"{new}{tail}").unlink(missing_ok=True)
        lock.close()


if __name__ == "__main__":
    code = update(Path(os.environ.get("RADAR_DATA", "data")))
    print()
    sys.exit(code)
