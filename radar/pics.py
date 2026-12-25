"""海报和时间表：图片取回来存一份，图上的字读一次就记住。"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import sources
from .tt import fit, match, read_tables

log = logging.getLogger("radar")
CDN = "https://wx1.sinaimg.cn"
REFERER = {"Referer": "https://weibo.com/"}  # 图床只认从微博打开的
RANK = {"主催": 0, "团体": 1, "微博": 2, "场地": 3}
READER = 1  # 读图的办法变了就加一，全部重读
GONE = f"{READER}:3"  # 试过三回都不行的，不再试
PID = re.compile(r"[0-9A-Za-z]{20,40}")


def of(ev: dict) -> list[str]:
    """这一场各条原帖里的图，主催发的在前。"""
    own = sorted((s for s in ev["sources"] if s.get("pics")), key=lambda s: RANK.get(s["kind"], 4))
    return list(dict.fromkeys(p for s in own for p in s["pics"] if PID.fullmatch(p)))


def notes(store, pid: str) -> dict | None:
    """这张图读出来的东西：{"rows": 图上的字, "size": 尺寸}；没读过是 None。"""
    try:
        n = json.loads(store.meta(f"pic:{pid}") or "null")
    except ValueError:
        return None
    return n if n and n.get("v") == READER else None


def dates(n: dict) -> set[tuple[int, int]]:
    return {tuple(d) for d in n.get("dates") or []}


def digest(rows: list, size: list) -> dict:
    """只留用得上的：有时间表的留下整张图的字，别的只记日期。"""
    tables = read_tables(rows, size)
    found = sorted({(int(m[1]), int(m[2])) for r in rows for m in re.finditer(r"(?<![\d:.])(?:20\d\d ?[./年-] ?)?(1[0-2]|0?[1-9]) ?[./月] ?(3[01]|[12]\d|0?[1-9])(?![\d:])", r[1])})
    return {"v": READER, "dates": found, "size": size, **({"rows": rows} if tables else {})}


def tables(n: dict | None) -> list[dict]:
    return read_tables(n["rows"], n["size"]) if n and n.get("rows") else []


def cover(ev: dict, store) -> str | None:
    """封面用哪张：写着别的日子的、横着的、时间表都排后面，其余按发的顺序。"""
    _, m, d = map(int, ev["date"].split("-"))

    def key(p: str) -> tuple:
        n = notes(store, p) or {}
        day = dates(n)
        w, h = n.get("size") or (0, 1)
        return store.meta(f"pic-try:{p}") == GONE, bool(day) and (m, d) not in day, w > h, any(not t.get("grid") for t in tables(n))
    return min(of(ev), key=key, default=None)


def timetable(ev: dict, store, events: list[dict], groups: list[str]) -> list[dict]:
    """[{"pic": 哪张图, "rows": [...]}]，一个舞台一张。"""
    out, seen = [], []
    others = {p for x in events if x["id"] != ev["id"] for p in of(x)}
    _, m, d = map(int, ev["date"].split("-"))
    mine = [(p, ts) for p in of(ev) if (ts := tables(notes(store, p)))]
    dated = [x for x in mine if any((m, d) in t["dates"] for t in x[1])]

    def add(some: list) -> None:
        for p, ts in some:
            for rows in fit(ts, ev, p not in others, groups):
                key = {(r["a"], r["n"]) for r in rows}
                if any(len(key & k) * 2 > min(len(k), len(key)) for k in seen):
                    continue  # 同一张表发了两遍
                seen.append(key)
                out.append({"pic": p, "rows": rows})
    add(dated)
    add([x for x in mine if x not in dated and (not out or x[0] not in others)])  # 两天合发、没写日期的，前面没对上才用
    return out


def last(tt: list[dict]) -> int | None:
    """最后一组几点下台。"""
    ends = [r["b"] for t in tt for r in t["rows"] if r["b"] and not r.get("rest")]
    return max(ends, default=None)


class Pics:
    def __init__(self, store, folder: Path, near: list[str] = ()):
        self.store, self.dir, self.near = store, folder, set(near)
        folder.mkdir(parents=True, exist_ok=True)

    def small(self, pid: str) -> Path:
        return self.dir / f"{pid}.jpg"

    def large(self, pid: str) -> Path:
        return self.dir / f"{pid}.webp"

    def order(self) -> list[dict]:
        """先常去的城市，再看哪天近。"""
        return sorted(self.store.events(), key=lambda e: (e.get("city") not in self.near, e["date"]))

    def _get(self, pid: str, size: str, to: Path) -> bool | None:
        """取到 True，图没了 False，网络不通 None。"""
        try:
            r, body = sources.http(f"{CDN}/{size}/{pid}.jpg", REFERER, timeout=20)
        except urllib.error.HTTPError as ex:
            log.info("图没取到：HTTP %d", ex.code)
            return False if ex.code < 500 else None
        except Exception as ex:
            log.info("图没取到：%s", type(ex).__name__)
            return None
        if len(body) < 500 or not (r.headers.get("Content-Type") or "").startswith("image/"):
            return False
        tmp = to.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.replace(to)
        return True

    def _missed(self, pid: str) -> None:
        n = int((self.store.meta(f"pic-try:{pid}") or f"{READER}:0").rpartition(":")[2])
        self.store.meta(f"pic-try:{pid}", f"{READER}:{n + 1}")

    def covers(self, seconds: float = 25) -> int:
        """还没有封面的场次，把封面取回来。"""
        stop = time.time() + seconds
        todo = list(dict.fromkeys(p for e in self.order() if (p := cover(e, self.store)) and not self.small(p).exists() and self.store.meta(f"pic-try:{p}") != GONE))

        def one(p: str) -> bool:
            return time.time() < stop and self._get(p, "orj360", self.small(p))
        with ThreadPoolExecutor(4) as pool:
            return sum(pool.map(one, todo))

    def unread(self) -> list[str]:
        """还没读过的图，和要放大看却还没有大图的。"""
        out = []
        for e in self.order():
            mine = of(e)
            out += [p for p in mine if not notes(self.store, p)]
            out += [p for p in self.shown(e) if not self.large(p).exists()]
        return [p for p in dict.fromkeys(out) if self.store.meta(f"pic-try:{p}") != GONE]

    def shown(self, e: dict) -> list[str]:
        c = cover(e, self.store)
        return list(dict.fromkeys(([c] if c else []) + [p for p in of(e) if tables(notes(self.store, p))]))

    def read(self, python: str, seconds: float) -> int:
        """把没读过的图读一遍。读图在单独的程序里做，不带任何密钥。"""
        stop, done = time.time() + seconds, 0
        todo = self.unread()
        while todo and time.time() < stop - 8:
            some, todo = todo[:6], todo[6:]
            with tempfile.TemporaryDirectory() as d:
                box = Path(d)
                with ThreadPoolExecutor(4) as pool:
                    got = dict(zip(some, pool.map(lambda p: self._get(p, "mw2000", box / f"{p}.jpg"), some)))
                for p in some:
                    if got[p] is False:
                        self._missed(p)
                left = {p for p in some if got[p]}
                if not left:
                    if None in got.values():
                        return done
                    continue
                try:
                    r = subprocess.run([python, "-I", str(Path(__file__).with_name("eye.py")), d], capture_output=True, text=True, encoding="utf-8",
                                       timeout=60, env={"PATH": os.environ.get("PATH", ""), "HOME": d, "PYTHONIOENCODING": "utf-8"})
                    text, code, why = r.stdout, r.returncode, (r.stderr.strip().splitlines() or ["?"])[-1][:200]
                except subprocess.TimeoutExpired as ex:
                    text, code, why = (ex.stdout or b"").decode("utf-8", "replace") if isinstance(ex.stdout, bytes) else ex.stdout or "", 1, "超时"
                except OSError as ex:
                    log.warning("读图没跑起来：%s", type(ex).__name__)
                    return done
                for line in text.splitlines():
                    try:
                        x = json.loads(line)
                    except ValueError:
                        continue
                    self.store.meta(f"pic:{x['pid']}", json.dumps(digest(x["rows"], x["size"]), ensure_ascii=False))
                    if (big := box / f"{x['pid']}.webp").exists():
                        shutil.copyfile(big, self.large(x["pid"]))
                        done += 1
                    else:
                        self._missed(x["pid"])
                    left.discard(x["pid"])
                for p in sorted(left)[:1 if code else None]:  # 按名字顺序读的，断在哪张就算哪张的
                    self._missed(p)
                if code:
                    log.warning("读图出错：%s", why)
        return done

    def begin(self, eye: Path, seconds: float) -> None:
        """扫描大半时间在等，趁这会儿把图取回来读掉。"""
        def run() -> None:
            stop = time.time() + seconds
            try:
                self.covers(min(25, seconds))
                if self.unread() and (py := ready(eye)):
                    self.read(py, stop - time.time())
            except Exception as ex:
                log.warning("图片这次没弄好：%s", type(ex).__name__)
        self.side = threading.Thread(target=run, daemon=True)
        self.side.start()

    def finish(self) -> None:
        self.side.join(75)

    def dress(self, e: dict, events: list[dict], groups: list[str]) -> dict:
        """网页上这一场要用的：封面、有没有大图、时间表、最后一组几点下台。"""
        c, tt = cover(e, self.store), timetable(e, self.store, events, groups)
        c = c if c and (self.small(c).exists() or self.large(c).exists()) else None
        acts, more = [r for t in tt for r in t["rows"] if not r.get("rest")], {}
        if acts and (a := min(r["a"] for r in acts)) < 1440 and (not (s := e.get("start")) or a < int(s[:2]) * 60 + int(s[3:])):  # 没写几点开演，或者时间表上更早就有人上台
            more = {"start": f"{a // 60:02d}:{a % 60:02d}"}
            more.update({"open": None} if (e.get("open") or "") >= more["start"] else {})
        if new := [n for n in dict.fromkeys(r["n"] for r in acts) if n in groups and not re.search(r"\d:\d", n) and not match(n, e["lineup"])]:
            more["lineup"] = [*e["lineup"], *new]
        return {**more, **({"pic": c} if c else {}), **({"big": 1} if c and self.large(c).exists() else {}), **({"tt": tt} if tt else {}), **({"last": z} if (z := last(tt)) else {})}

    def tidy(self) -> None:
        """演完的场次，图和记录一起清掉。"""
        events = self.store.events()
        keep = {p for e in events for p in of(e)}
        show = {p for e in events for p in self.shown(e)}
        for f in self.dir.iterdir():
            if f.stem not in show:
                f.unlink()
        self.store.drop_meta([k for k in self.store.meta_keys("pic") if k.partition(":")[2] not in keep])


def ready(folder: Path) -> str | None:
    """读图的程序装好了没有；没装就装一次。"""
    py = folder / "bin" / "python"
    if py.exists():
        return str(py)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(folder)}
    try:
        subprocess.run([sys.executable, "-m", "venv", str(folder)], check=True, capture_output=True, timeout=60, env=env)
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--no-cache-dir", "--no-deps", "--only-binary", ":all:", "--require-hashes", "-r", str(Path(__file__).with_name("eye.txt"))],
                       check=True, capture_output=True, text=True, timeout=120, env=env)
    except (OSError, subprocess.SubprocessError) as ex:
        log.warning("读图的程序没装上：%s", ((getattr(ex, "stderr", "") or "").strip().splitlines() or [type(ex).__name__])[-1][:200])
        subprocess.run(["rm", "-rf", str(folder)], check=False)
        return None
    return str(py)
