"""盯票程序：只看秀动全国最新上架的那一页，几秒一次，查到当场推送，再叫扫描程序去更新网页。海报、时间表、微博都归扫描程序。"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import sources
from .cloud import CloudEngine, assemble
from .ledger import Ledger
from .store import now

log = logging.getLogger("radar")
PAUSE = 4  # 看完一次歇几秒再看
HOURS = (8, 25)  # 北京时间几点到几点（25 是第二天凌晨一点）
LONGEST = 330 * 60  # 一次最多跑多久，GitHub 六小时会强制结束


def shift(at: dt.datetime) -> float:
    """现在该不该盯，还能盯多少秒。"""
    h = at.hour + at.minute / 60 + at.second / 3600
    h += 24 if h < HOURS[1] - 24 else 0
    return max(0.0, (HOURS[1] - h) * 3600) if h >= HOURS[0] else 0.0


class Tickets:
    def __init__(self, env: dict):
        self.env, self.over = env, threading.Event()
        self.ledger = Ledger(env["GITHUB_REPOSITORY"], env["GH_TOKEN"])
        self.engine: CloudEngine | None = None
        self.sha, self.checked, self.turn, self.box, self.folder = "", 0.0, None, Path(tempfile.mkdtemp()), None
        self.fresh = self.kicked = time.time()  # 上次成功扫描（开工以前的不算）、上次看到新档或去叫扫描程序
        self.said = False

    def git(self, *a: str) -> bytes:
        return subprocess.run(["git", *a], check=True, capture_output=True, timeout=60).stdout

    def reload(self) -> None:
        """扫描程序存了新档就换上：新认识的演出，这边也要认得。"""
        self.checked = time.time()
        sha = self.git("ls-remote", "origin", "refs/heads/state").split()[0].decode()
        if sha == self.sha:
            return self.wake()
        self.kicked = time.time()
        self.git("fetch", "-q", "--depth", "1", "origin", sha)
        if (ok := self.last_ok(sha)) > self.fresh:
            self.fresh, self.said = ok, False
        self.wake()
        folder = Path(tempfile.mkdtemp(dir=self.box))
        for f in ("radar.db", "state.json"):
            (folder / f).write_bytes(self.git("show", f"{sha}:{f}"))
        self.use(folder)
        self.sha = sha

    def last_ok(self, sha: str) -> float:
        """上次成功扫描的时间，扫描以后记在存档里。扫描出错也会存新档，光看存档换没换不算数。还没有这份记录的，就当是现在。"""
        try:
            return json.loads(self.git("show", f"{sha}:alarm.json")).get("ok", 0)
        except (subprocess.CalledProcessError, ValueError):
            return time.time()

    def wake(self) -> None:
        """扫描程序每次都会存新档。隔了太久没有新的，就去叫它；一小时没有一次成功的，说一声，发出去了才算说过。"""
        t = time.time()
        if t - self.kicked > 900:
            self.kicked = t
            log.warning("扫描停了 %d 分钟，去叫它", (t - self.fresh) / 60)
            self.ledger.start("scan.yml", auto="1")
        if t - self.fresh > 3600 and self.engine and not self.said:
            self.said = not self.engine.push("扫描已停一小时", "场次暂时没有更新，请到 GitHub 的 Actions 页面查看", f"https://github.com/{self.env['GITHUB_REPOSITORY']}/actions/workflows/scan.yml", urgent=True)

    def use(self, folder: Path) -> None:
        old, (engine, _) = self.engine, assemble(self.env, folder)
        engine.queue, engine.wave, engine.rung, engine.ledger = [], [], [], self.ledger  # 排着队的归扫描程序发
        engine.settle = lambda: None  # 回执也归它对
        engine.turn = self.turn = self.turn if self.turn is not None else engine.turn + 12  # 图标错开用
        self.engine, gone, self.folder = engine, self.folder, folder
        if old:
            old.store.db.close()
            shutil.rmtree(gone, ignore_errors=True)

    def look(self) -> list[str]:
        """看一次。返回这次推了哪几张。"""
        items = sources.showstart_newest(20)
        if not items:
            raise ValueError("页面可访问，但内容为空")
        e = self.engine
        e.take_listings(items, True)
        e.queue, e.wave = ([q for q in x if q.get("state") == "new" or "秀动上架" in q.get("changes", ())] for x in (e.queue, e.wave))  # 这边只说新上架的；改时间、日期、场地由扫描程序说
        if not e.queue:
            return []
        began, had = time.time(), {m["id"] for m in e.sent}
        events = {x["id"]: x for x in e.store.events()}
        keys = {q["id"]: e.key(events[q["id"]]) for q in e.queue if q.get("id") in events}
        for i in range(3):
            for q in e.queue:
                q.pop("held", None)
            e.bad = 0
            e.flush()
            if not any(q.get("held") for q in e.queue):
                break
            self.over.wait(3)
        else:
            log.warning("推送没有发成，交给扫描程序")
            self.ledger.release(list(keys.values()))
            keys = {}
        e.queue, self.turn = [], e.turn
        self.ledger.mine.update(dict.fromkeys(keys.values(), False))  # 说过了。换上的存档可能是上架以前读的列表，再看到这张票也不再响
        log.info("新上架 %d 张，用时 %.1f 秒", len(keys), time.time() - began)
        self._after(e, keys, had)
        return list(keys.values())

    def _after(self, e: CloudEngine, keys: dict[int, str], had: set[str]) -> None:
        for what, fn in (("网页推送", lambda: self._web(e)), ("记录回执", lambda: self._note(e, keys, had)), ("通知扫描程序", lambda: self.ledger.start("scan.yml", auto="1"))):
            try:
                fn()
            except Exception as ex:
                log.warning("%s没有完成：%s", what, type(ex).__name__)

    def _web(self, e: CloudEngine) -> None:
        todo = e.bells(sale=False) and self.env.get("EDGEONE") and e.rung
        e.wave, e.rung = [], []
        for i in range(3 if todo else 0):  # 编号一样的，手机上只留一条
            try:
                return e.ring(todo, "now")
            except Exception:
                if i == 2:
                    raise
                self.over.wait(3)

    def _note(self, e: CloudEngine, keys: dict[int, str], had: set[str]) -> None:
        """这条推送的回执交给扫描程序去对：手机断网没收到的，它会补推。"""
        new = [m for m in e.sent if m["id"] not in had]
        if keys and (new or e.rang):
            note = [{**m, "q": [{**q, "key": keys[q["id"]]} for q in m["q"] if q.get("id") in keys]} for m in new]
            self.ledger.add(list(keys.values()), sent=note, rang=e.rang)

    def check(self) -> None:
        """开工先试一遍：存档拿得到，那一页打得开，网页推送的通道通着。结果写进记录，出了问题看得见。"""
        said = {}
        for k, fn in (("档", self.reload), ("页", lambda: len(sources.showstart_newest(20)) or 1 / 0), ("网页推送", lambda: self.engine.ring([], "now") if self.env.get("EDGEONE") else None)):
            try:
                fn()
                said[k] = "好"
            except Exception as ex:
                said[k] = type(ex).__name__
        log.info("自检 %s", said)
        try:
            self.ledger.change(lambda b: b.update({"on": {"at": round(time.time(), 1), "check": said}}))
        except Exception as ex:
            log.warning("已推送记录写不进：%s", type(ex).__name__)

    def run(self, seconds: float) -> None:
        until, bad = time.time() + seconds, 0
        while time.time() < until and not self.over.is_set():
            try:
                if time.time() - self.checked > 60:
                    self.reload()
                self.look()
                bad = 0
            except Exception as ex:
                bad += 1
                log.warning("这次没看成：%s", self.engine.scrub(str(ex)) if self.engine else type(ex).__name__)
                if not self.engine and bad > 3:
                    raise
            self.over.wait(min(900, 15 * 2 ** (bad - 1)) if bad else PAUSE)  # 打不开就越等越久


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    left = shift(now())
    if not left:
        return log.info("现在不是盯票的时间")
    t = Tickets(dict(os.environ))
    for s in (signal.SIGINT, signal.SIGTERM):  # 换新版本时把手上这张推完再停
        signal.signal(s, lambda *_: t.over.set())
    t.check()
    t.run(min(left, LONGEST))
    if not t.over.is_set() and shift(now()) > 60:
        t.ledger.start("tickets.yml")  # 接着盯


if __name__ == "__main__":
    main()
