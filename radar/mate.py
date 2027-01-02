"""帮手：跟扫描同时跑的几台机器，各看一部分团体主页、时间表、线索帖和主催主页，把微博答的话原样记下来（记录）。
扫描那台照着记录把同样的事做一遍，不用再去问微博。读法只有一份，存档和推送也只有扫描那台管；帮手没来，扫描照旧全都自己看。

    python3 -m radar.mate <存档目录> <第几台> <看多少秒>
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import lzma
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import zlib
from collections import Counter
from functools import partial
from pathlib import Path

from . import sources
from .parser import maybe_show
from .store import CST, now

log = logging.getLogger("radar")
CREW = 4  # 几台帮手。改了这里，mate.yml 里的 matrix 也要改
TRUST = True  # 帮手都来了，扫描那台就把这些事放手交给她们，自己多看主催；有一台没来，照旧全都自己看
READS = ("timeline", "search", "users", "profile", "resolve", "original", "full_text", "comments")
JOBS = {"peek": 1, "visit": 2, "overhear": 1, "glance": 1, "ask_host": 2}  # 帮手做的事，都是 Engine 里的；后面是要带几样东西
STAMP = {"peek": "peek:", "glance": "glance:", "visit": "visit:"}  # 做这件事的时候会记下时间：扫描那台后来自己又看过的，不拿旧的盖回去
RESTS = ("home_rest", "cast_rest", "talk_rest")
ASIDE = {"search": "search", "users": "search", "comments": "comments"}  # 搜索、评论常常单独被拦：各歇各的，主页照看
FRESH, REST = 12 * 60, 30 * 60  # 多久没交记录算没来；被微博拦了歇多久
SEND, SOON, FETCH = 120, 15, 45  # 隔多少秒交一次；看到新场次、刚发的帖子，隔这么久就能交；隔多少秒取一次
AGAIN = 210  # 同一件至少隔多少秒
HOT, BEAT = "特典", 60  # 有内容的新帖三条里有两条带着的词：每分钟搜一次，几台帮手轮着来
BLANK = 8  # 连着这么多家主页打得开、里面却是空的，当作被拦了
SAME = 30  # 同一家说的还是那几句，隔多少分钟才从头再听一遍
KEEP, MOST = 500, 64 << 20  # 扫描那台一直没来取的，最多留几件；一份记录解开最多多大


_COUNTS = re.compile(r'"talk":\d+,?')


class Missing(sources.Blocked):
    """记录里没有这一句，眼下也不能去问微博。"""


def _key(how: str, what) -> str:
    return f"{how}:{what if isinstance(what, str) else what.get('bid') or what['id']}"


def _dated(x: dict) -> dict:
    return {k: dt.datetime.fromisoformat(v) if k in ("at", "made") and isinstance(v, str) else v for k, v in x.items()}


def _plain(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=dt.datetime.isoformat)


def pack(book: dict) -> bytes:
    return lzma.compress(_plain(book).encode("utf-8", "surrogatepass"), preset=6)  # 帖子里会有半个表情，照样写得进去


def _sound(j: dict, last: float) -> bool:
    """一件事该有的样子。"""
    return JOBS.get(j["do"]) == len(j["x"]) and all(isinstance(v, str) for v in j["x"]) and type(j["n"]) is int and 0 < j["n"] < last and all(isinstance(g, list) and len(g) > 1 and isinstance(g[0], str) for g in j["got"])


def unpack(raw: bytes) -> dict:
    """打不开的、不成样子的，当作没有。"""
    try:
        box = lzma.LZMADecompressor()
        text = box.decompress(raw, MOST)
        if not box.eof:
            return {}
        x, t = json.loads(text, object_hook=_dated), time.time()
        if abs(t - x["t"]) > 86400 or not isinstance(x["rest"], (int, float)):
            return {}
        return {"t": min(x["t"], t), "rest": min(x["rest"], t + REST), "shut": {k: min(float(v), t + REST) for k, v in x.get("shut", {}).items() if k in ASIDE.values()}, "jobs": [j for j in x["jobs"] if _sound(j, (t + 60) * 1000)]}
    except Exception:
        return {}


class _Wb:
    """样子跟 sources.Weibo 一样，问什么都走 _ask。"""
    logged_in = False
    bid = staticmethod(sources.Weibo.bid)


for _how in READS:
    setattr(_Wb, _how, lambda self, what, how=_how: self._ask(how, what))


class Ear(_Wb):
    """帮手这边：照常问微博，答的话都记下来。搜出来的只留 keep 认得的：路过的人写的不看，也不记。"""

    def __init__(self, wb, keep=lambda p: True, shut: dict | None = None):
        self.wb, self.keep, self.got, self.bad, self.hard, self.blank = wb, keep, [], None, False, 0
        self.shut = {} if shut is None else shut  # 搜索、评论各歇到什么时候
        self.fresh: set[str] = set()  # 刚发出来的帖子

    def start(self, keep) -> None:
        self.keep, self.got, self.bad, self.hard = keep, [], None, False

    def _ask(self, how: str, what):
        side = ASIDE.get(how)
        if side and self.shut.get(side, 0) > time.time():
            ex = sources.Blocked("歇着")
            self.bad = self.bad or (ex if side != "comments" else None)
            raise ex
        try:
            out = getattr(self.wb, how)(what)
        except sources.Locked as ex:
            self.got.append([_key(how, what), None, "锁着", str(ex)])
            raise
        except Exception as ex:
            if (code := getattr(ex, "code", 0)) in (400, 404):  # 帖子删了
                self.got.append([_key(how, what), None, "没有", code])
            elif side:  # 只是评论没看到的，别的照样算数
                self.shut[side] = time.time() + REST
                self.bad = self.bad or (ex if side != "comments" else None)
            else:  # 被拦了、断网了：这一件不算做过
                self.bad, self.hard = ex, True
            raise
        if how == "timeline":
            self.blank = 0 if out else self.blank + 1
        if how == "search":
            out = [p for p in out if self.keep(p)]
        if how in ("timeline", "search"):
            self.fresh |= {p["id"] for p in out if p.get("at") and now() - p["at"] < dt.timedelta(minutes=10)}
        self.got.append([_key(how, what), None, "原样"] if out is what else [_key(how, what), json.loads(_plain(out))])  # 拿到的人会往上添东西，现在就抄一份
        return out


class Tape(_Wb):
    """扫描这边：先翻记录，记录里没有的才去问微博（live）。"""

    def __init__(self, got: list, live=None, wait=lambda: None, mute: bool = False):
        self.mute = mute  # 评论歇着，别的可以问
        self.book, self.live, self.wait, self.miss, self.bad, self.short = {}, live, wait, 0, None, False
        self.told = False  # 每一句都是刚听过的
        for key, *said in got:
            self.book.setdefault(key, []).append(said)

    def asked(self, how: str) -> list[str]:
        """这一类她问过哪几样，照先后。"""
        return [k.partition(":")[2] for k in self.book if k.startswith(how + ":")]

    def _ask(self, how: str, what):
        said = self.book.get(_key(how, what))
        if not said:
            self.miss += 1
            if not self.live or self.mute and how == "comments":
                self.short = self.short or how != "comments"
                raise Missing(f"{how} 没有记录")
            self.wait()
            try:
                return getattr(self.live, how)(what)
            except Exception as ex:
                self.bad, self.short = ex, True
                raise
        out, *err = said.pop(0) if len(said) > 1 else said[0]
        if not err:
            out = json.loads(_plain(out), object_hook=_dated)
            if how in ("timeline", "search"):
                return [p for p in out if sources.newest(p)]
            if how in ("original", "full_text") and not sources.newest(out):
                self.short = True
                raise Missing("看过更新的一版了")
            return out
        if err[0] == "原样":
            return what
        if err[0] == "锁着":
            raise sources.Locked(err[1])
        ex = RuntimeError(f"HTTP {err[1]}")
        ex.code = err[1]
        raise ex


def _marks(engine, job: dict) -> list[str]:
    """这一件里的每一句各编一个号。换了日子、多了一场演出、刚认得成员，同样的话也要重听，号跟着变；评论多了几条不算。"""
    do, x, rules = job["do"], job["x"][0], engine.store.meta("rules_at") or ""
    if do not in ("glance", "peek") or rules > (now() - dt.timedelta(hours=3)).isoformat():  # 读法刚改：旧帖要分几回重看
        return []
    soon = engine.cast.soon.get(x, {})
    about = now().date(), sorted(soon.get("days", ())), bool(soon) and len(engine.cast.crew(x)), rules
    return [str(zlib.crc32(f"{about}{key}{_COUNTS.sub('', _plain(said))}".encode("utf-8", "surrogatepass"))) for key, *said in job["got"]]


def play(engine, job: dict, live=None) -> Tape | None:
    """照着记录做一件。做不成的，跟自己看的时候一样，记一笔就过去。"""
    store, do = engine.store, job["do"]
    mark, at = do in STAMP and STAMP[do] + job["x"][0].rpartition("/")[2], dt.datetime.fromtimestamp(job["n"] / 1000, CST).replace(tzinfo=None).isoformat()
    was, t = mark and store.meta(mark) or "", now().isoformat()
    if do not in JOBS or at < was <= t:  # 往后推到将来的（很久没动静、主页锁着）看不出上回是几点看的，照做
        return None
    held, quiet = {k: store.meta(k) or "" for k in RESTS}, engine.last.get("no_search", 0)  # 扫描那台自己歇着，不耽误照记录做；照记录做不成，也不用歇
    tape = Tape(job["got"], None if quiet > time.time() or max(held["home_rest"], held["cast_rest"]) > t else live, engine.breathe, held["talk_rest"] > t)
    store.drop_meta([k for k, v in held.items() if v])
    marks, same, minute = _marks(engine, job), f"same:{do}:{job['x'][0]}", int(time.time() / 60)
    heard = {k: v for k, v in json.loads(marks and store.meta(same) or "{}").items() if minute - SAME < v <= minute}
    engine.tape, tape.told = tape, bool(marks) and heard.keys() >= {*marks}  # 翻十回主页，九回半跟上回一字不差：只记下看过了，新帖就不用排在后面等
    try:
        getattr(engine, do)(tape, *job["x"])
        if marks and not (tape.told or tape.miss or tape.short):
            store.meta(same, _plain({**heard, **dict.fromkeys(marks, minute)}))
    except Exception as ex:
        log.debug("照记录没做成：%s %r", do, ex)
    finally:
        engine.tape = None
        for k, v in held.items():
            new = tape.bad and store.meta(k) or ""  # 临时去问，真被拦了的，照旧歇
            store.drop_meta([k])
            if new or v:
                store.meta(k, max(new, v))
        if not tape.bad:
            engine.last["no_search"] = quiet
        if tape.short and mark:  # 没看全的，还排在原来的位置
            store.meta(mark, was) if was else store.drop_meta([mark])
        elif mark and t <= (store.meta(mark) or "") <= now().isoformat():
            store.meta(mark, at)  # 看过的时候是帮手看的时候。往后推的（很久没动静、主页锁着）照旧
        elif do == "overhear" and (near := json.loads(store.meta("near-at") or "{}")).get(job["x"][0], "") >= t:
            store.meta("near-at", _plain({**near, job["x"][0]: at}))  # 搜词也一样：记成现在，下一回就白白晚两三分钟
    return tape


# —— 扫描这一边 ——

def fetch(i: int) -> dict:
    """第 i 台交上来的。取不到的当作没来。"""
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, timeout=20, check=True).stdout
    try:
        git("fetch", "-q", "--depth", "1", "origin", f"+refs/heads/mate-{i}:refs/mate/{i}")
        return unpack(git("show", f"refs/mate/{i}:book"))
    except (OSError, subprocess.SubprocessError):
        return {}


def acked(store, i: int) -> int:
    """第 i 台交上来的，做到哪一件了。"""
    return min(int(store.meta(f"mate:{i}") or 0), round(time.time() * 1000) + 60000)


class Crew:
    """几台帮手交上来的记录，隔一阵取一次，按先后排好，一件件照着做。主催的主页先做：积压的时候，新公布的场次不跟着排队。"""

    def __init__(self, engine, n: int = CREW, get=fetch):
        self.engine, self.n, self.get = engine, n, get
        self.at, self.books, self.todo, self.did, self.shut = 0.0, {}, [], Counter(), False
        self.ahead = {i: {*json.loads(engine.store.meta(f"mate-ahead:{i}") or "[]")} for i in range(n)}  # 插队做过的，前面还有没做的
        if n:  # 上几次扫描见过的版本
            for k, v in json.loads(engine.store.meta("edited") or "{}").items():
                sources.EDITED[k] = max(v, sources.EDITED.get(k, 0))

    def look(self) -> None:
        if not self.n or time.time() - self.at < FETCH:
            return
        began = time.time()
        for i in range(self.n):
            if x := self.get(i):
                self.books[i] = x
        self.at = time.time() + 3 * (time.time() - began)  # 网络慢的时候少取几次
        done = {i: acked(self.engine.store, i) for i in self.books}
        self.todo = sorted(((j["do"] != "peek", j["n"], i, j) for i, x in self.books.items() for j in x["jobs"] if j["n"] > done[i] and j["n"] not in self.ahead[i]), key=lambda x: x[:3])

    def tick(self, i: int, n: int) -> None:
        """第 i 台的这一件做过了。「做到哪一件」只往后挪到前面都做完的地方，插队的另外记着。"""
        store, rest = self.engine.store, min((m for _, m, k, _ in self.todo if k == i), default=float("inf"))
        some = self.ahead[i] | {n}
        if past := [m for m in some if m < rest]:
            store.meta(f"mate:{i}", str(max(past)))
        self.ahead[i] = {m for m in some if m > rest}
        if (new := _plain(sorted(self.ahead[i]))) != (store.meta(f"mate-ahead:{i}") or "[]"):
            store.meta(f"mate-ahead:{i}", new)

    def here(self) -> bool:
        """都来了、也都搜得到，扫描那台才放手。"""
        return 0 < self.n == sum(time.time() - x["t"] < FRESH and max(x["rest"], x.get("shut", {}).get("search", 0)) < time.time() for x in self.books.values())

    def step(self, secs: float, least: int = 0, live=None) -> None:
        """照着做，最多 secs 秒，至少 least 件。"""
        self.look()
        end, live = time.time() + secs, None if self.shut else live
        while self.todo and (least > 0 or time.time() < end) and not self.engine.late():
            _, n, i, job = self.todo.pop(0)
            least -= 1
            had = len(self.engine.queue)
            self.tick(i, n)  # 先记下：坏的一件也只错一次
            tape = play(self.engine, job, live)
            if tape and isinstance(tape.bad, sources.Blocked):
                self.shut, live = True, None  # 正被拦着，这一轮不再补问
            self.did.update({"做了": 1, "跳过": not tape, "补问": tape.miss if tape else 0})
            if len(self.engine.queue) != had:
                self.engine.flush()
        if self.n:
            self.engine.store.meta("edited", _plain(dict([*sources.EDITED.items()][-300:])))


# —— 帮手这一边 ——

def mine(args, i: int, n: int) -> bool:
    """几台一起看，这一件归不归我。同一个团的事都归同一台。"""
    who = re.search(r"\d{6,}", " ".join(map(str, args)))
    return zlib.crc32((who[0] if who else str(args[-1])).encode()) % n == i


def keeps(engine, do: str):
    """搜出来的帖子哪些要留：名单里的主催、认识的团自己发的；找谁办的那一场，还要留写着演出的。"""
    ours = {a["uid"] for a in engine.cfg["weibo"]["accounts"] if a.get("uid")} | {*engine.homes.known.values(), *engine.cast.soon}
    return lambda p: p["uid"] in ours or (p.get("said") or {}).get("uid") in ours or do == "ask_host" and maybe_show(p["text"])


def listen(engine, wb, i: int, jobs: list, until: float, send=lambda rest: None, shut: dict | None = None, hot: str = "") -> float:
    """一件件看，看过的添进 jobs，隔一阵交一次。hot：轮到自己那一分钟就先搜一次的词。被拦了的，返回歇到什么时候。"""
    ear, strikes, met, idle, sent, last = Ear(wb, shut=shut), 0, {}, 0, time.time(), max(acked(engine.store, i), jobs[-1]["n"] if jobs else 0)
    todo, new = iter(()), lambda: len(engine.queue) + len(ear.fresh)
    had, beat = new(), 0
    while time.time() < until:
        if time.time() - sent > (SOON if new() > had else SEND):
            had = new()
            engine.soft("交记录", send, 0)
            sent = time.time()
        turn = int(time.time() // BEAT)
        if ours := bool(hot) and turn != beat and turn % CREW == i:
            beat, job = turn, ("搜新帖", partial(engine.overhear, ear, hot))
        else:
            job = engine.soft("排活", next, todo, None)
        if not job:  # 排下一圈。一圈下来都没有事的，等一会儿
            if idle:
                time.sleep(min(20, max(0, until - time.time())))
            todo, idle = engine.chores(ear, set()), idle + 1
            continue
        do, args = job[1].func.__name__, [*job[1].args[1:]]
        if do not in JOBS or not ours and time.time() - met.get((do, *args), 0) < AGAIN:
            continue
        met[(do, *args)] = time.time()
        ear.start(keeps(engine, do))
        try:
            job[1]()
        except Exception as ex:
            log.info("这件没做成：%s %r", do, ex)
        engine.store.drop_meta([*RESTS])  # 该歇多久由这里管
        engine.last.pop("no_search", None)
        strikes += ear.hard
        if strikes > 2 or ear.blank >= BLANK:
            log.warning("微博连续三次没答，先歇着" if strikes > 2 else "主页都是空的，先歇着")
            return time.time() + REST
        if ear.got and not ear.bad and not any(g[0].startswith("timeline:") and g[1] == [] for g in ear.got):  # 空白的主页不交，免得扫描以为她没有动静
            strikes = idle = 0
            last = max(round(time.time() * 1000), last + 1)
            jobs.append({"n": last, "do": do, "x": args, "got": ear.got})
            del jobs[:-KEEP]
        engine.breathe()
    return 0


def push(book: bytes, i: int, to: str) -> bool:
    """记录单独放一个分支，只留最新的一份。推不上去的，下一次一起推。"""
    who = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
    with tempfile.TemporaryDirectory() as d:
        try:
            (Path(d) / "book").write_bytes(book)
            for a in (["init", "-q", "-b", "m"], ["add", "book"], [*who, "commit", "-qm", "更新"], ["push", "-qf", to, f"m:refs/heads/mate-{i}"]):
                subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, timeout=30)
            return True
        except (OSError, subprocess.SubprocessError) as ex:
            log.warning("记录没推上去：%s", type(ex).__name__)  # 命令里带着钥匙，不写出来
            return False


def main(state: str, i: str, secs: str) -> None:
    from . import cloud
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    began, i, env = time.time(), int(i), dict(os.environ)
    to = f"https://x-access-token:{env['GH_TOKEN']}@github.com/{env['GITHUB_REPOSITORY']}.git" if env.get("GH_TOKEN") and env.get("GITHUB_REPOSITORY") else ""
    path = Path(state) / f"mate-{i}"
    old = unpack(path.read_bytes()) if path.exists() else {}
    if (rest := old.get("rest", 0)) > time.time():
        log.info("还在歇着")
        return time.sleep(min(float(secs), rest - time.time()))
    engine, saved = cloud.assemble({}, Path(state))
    engine.locked, shut = dict(saved.get("locked", {})), old.get("shut", {})  # 哪些主页锁着，跟扫描那台认的一样
    engine.helping, engine.late, engine.cfg["weibo"]["gap"] = lambda args: mine(args, i, CREW), lambda: False, cloud.GAP
    engine.last.pop("no_search", None)
    engine.soft("排期", engine.cast.plan, engine.store.events(), set(engine.near))
    jobs = [x for x in old.get("jobs", []) if x["n"] > acked(engine.store, i)]
    for x in jobs:  # 扫描那台还没做的：自己这份存档先跟上，免得又看一遍
        play(engine, x)
    engine.store.drop_meta([*RESTS])
    log.info("接着上回：%d 件还没被取走，跟上用了 %.0f 秒", len(jobs), time.time() - began)
    had = len(jobs)

    def send(rest: float) -> None:
        raw = pack({"t": time.time(), "rest": rest, "shut": shut, "jobs": jobs})
        path.write_bytes(raw)
        if to:
            push(raw, i, to)

    rest = listen(engine, sources.Weibo(), i, jobs, began + float(secs), send, shut, HOT)
    send(rest)
    log.info("这一回看了 %d 件：%s", len(jobs) - had, dict(Counter(x["do"] for x in jobs[had:])))


if __name__ == "__main__":
    main(*sys.argv[1:])
