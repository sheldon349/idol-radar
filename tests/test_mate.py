import datetime as dt
import inspect
import json
import lzma
import re
import subprocess
import tempfile
import time
import unittest
from functools import partial
from pathlib import Path
from unittest import mock

from radar import cloud, mate, sources
from radar.engine import Engine
from radar.store import now

ROOT = Path(__file__).parents[1]
HOST, GROUP = "2676717721", "7766554433"


def post(uid="1234567", n=1, text="今天的出席成员", at=None, **kw):
    at = at or now()
    return {"id": f"wb:{n}:0", "bid": f"B{n}", "uid": uid, "author": "甲团", "at": at, "made": at, "text": text, "links": [], "raw": text, "bio": "", "hall": None, "mentions": [], "long": False,
            "pics": [], "still": [], "public": True, "talk": [], "url": f"https://weibo.com/{uid}/B{n}", **kw}


class Weibo:
    """假的微博：answers 里写着每一句怎么答。"""
    logged_in = False

    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def __getattr__(self, how):
        if how not in mate.READS:
            raise AttributeError(how)

        def ask(what):
            self.asked.append((how, what if isinstance(what, str) else what["bid"]))
            out = self.answers.get(how, [])
            out = out(what) if callable(out) else out
            if isinstance(out, Exception):
                raise out
            return out
        return ask


class Mate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def engine(self, name="a"):
        (self.dir / name).mkdir(exist_ok=True)
        e, _ = cloud.assemble({}, self.dir / name)
        self.addCleanup(e.store.db.close)
        e.cfg["weibo"]["gap"] = 0
        return e

    def test_what_was_heard_is_told_again(self):
        """帮手听到的，扫描那台一字不差地再听一遍：时间还是时间，锁着的还是锁着的，删了的还是删了的。"""
        a, b = post(n=1, at=dt.datetime(2026, 12, 30, 9, 5)), post(n=2, long=True)
        gone = RuntimeError("HTTP 404")
        gone.code = 404
        ear = mate.Ear(Weibo(timeline=[a], full_text=lambda p: p, search=sources.Locked("要登录"), original=gone))
        said = ear.timeline("1")
        said[0]["text"] = "拿到以后改过"
        self.assertIs(ear.full_text(b), b)
        self.assertRaises(sources.Locked, ear.search, "甲")
        self.assertRaises(RuntimeError, ear.original, "https://weibo.com/1/x")
        self.assertIsNone(ear.bad)
        got = mate.unpack(mate.pack({"t": time.time(), "rest": 0, "jobs": [{"n": 1, "do": "visit", "x": ["a", "b"], "got": ear.got}]}))["jobs"][0]["got"]
        tape = mate.Tape(got)
        self.assertEqual(tape.timeline("1"), [{**post(n=1, at=dt.datetime(2026, 12, 30, 9, 5)), "text": "今天的出席成员"}])
        self.assertIsNot(tape.timeline("1")[0], tape.timeline("1")[0])  # 每次给一份新的
        self.assertIs(tape.full_text(b), b)
        with self.assertRaisesRegex(sources.Locked, "要登录"):
            tape.search("甲")
        with self.assertRaises(RuntimeError) as c:
            tape.original("https://weibo.com/1/x")
        self.assertEqual((c.exception.code, tape.miss), (404, 0))
        self.assertRaises(mate.Missing, tape.search, "乙")
        live, wait = Weibo(search=[a]), mock.Mock()
        tape = mate.Tape(got, live, wait)
        self.assertEqual((tape.search("乙"), tape.miss, wait.call_count, live.asked), ([a], 1, 1, [("search", "乙")]))  # 记录里没有的，歇一会儿再去问

    def test_the_same_word_asked_twice(self):
        n = iter(([post(n=1)], [post(n=2)]))
        ear = mate.Ear(Weibo(search=lambda w: next(n)))
        ear.search("甲"), ear.search("甲")
        tape = mate.Tape(ear.got)
        self.assertEqual([tape.search("甲")[0]["bid"] for _ in range(3)], ["B1", "B2", "B2"])

    def test_a_blocked_answer_is_not_kept(self):
        ear = mate.Ear(Weibo(timeline=sources.Blocked("HTTP 432")))
        self.assertRaises(sources.Blocked, ear.timeline, "1")
        self.assertEqual((ear.got, bool(ear.bad)), ([], True))

    def test_a_broken_book_is_no_book(self):
        t = time.time()
        good = {"t": t, "rest": 0, "shut": {"search": t + 60}, "jobs": [{"n": 1, "do": "glance", "x": ["1"], "got": []}]}
        self.assertEqual(mate.unpack(mate.pack(good)), good)
        for raw in (b"", b"abc", mate.pack(good)[:20], mate.pack([]), mate.pack({**good, "jobs": 3}), mate.pack({**good, "t": "x"}), mate.pack({**good, "jobs": [3]}), mate.pack({"t": t, "jobs": []}), mate.pack({**good, "t": t + 1e9}),
                    b"[" * 99, lzma.compress(b"[" * 200000), lzma.compress(b'{"t":' + b"9" * 5000 + b"}")):
            self.assertEqual(mate.unpack(raw), {}, raw[:40])
        with mock.patch.object(mate, "MOST", 50):
            self.assertEqual(mate.unpack(mate.pack(good)), {})  # 解开太大的不要
        self.assertLess(mate.unpack(mate.pack({**good, "rest": t + 1e9}))["rest"], t + mate.REST + 9)
        half = {**good, "jobs": [{**good["jobs"][0], "got": [["timeline:1", [{"text": "半个\ud83d表情"}]]]}]}
        self.assertEqual(mate.unpack(mate.pack(half)), half)

    def test_a_broken_job_is_left_out(self):
        t = time.time()
        ok = {"n": round(t * 1000), "do": "glance", "x": ["1"], "got": []}
        bad = [{**ok, "n": 10 ** 18}, {**ok, "n": "1"}, {**ok, "n": True}, {**ok, "do": "push", "x": ["标题", "内容"]}, {**ok, "x": []}, {**ok, "x": ["1", "2"]}, {**ok, "x": [1]}, {**ok, "got": [3]}, {**ok, "got": [[]]}, {**ok, "got": [[["a"], 1]]}]
        for x in bad:
            self.assertEqual(mate.unpack(mate.pack({"t": t, "rest": 0, "jobs": [x, ok]}))["jobs"], [ok], x)

    def test_a_clock_that_ran_ahead(self):
        """存档里的编号跑到将来去了，过一分钟就能接着做。"""
        e = self.engine()
        e.store.meta("mate:0", str(10 ** 18))
        self.assertLess(mate.acked(e.store, 0), (time.time() + 70) * 1000)

    def job(self, do, *x, n=None, got=()):
        return {"n": n or round(time.time() * 1000), "do": do, "x": [*x], "got": [*got]}

    def test_only_the_jobs_on_the_list_are_done(self):
        e = self.engine()
        with mock.patch.object(e, "push") as push:
            self.assertIsNone(mate.play(e, self.job("push", "标题", "内容")))
        push.assert_not_called()

    def test_older_than_my_own_look(self):
        """扫描那台后来自己又看过的，不拿帮手早先看到的盖回去。"""
        e = self.engine()
        with mock.patch.object(e, "_listen", return_value=0) as heard:
            old = self.job("glance", GROUP, n=round((time.time() - 300) * 1000), got=[[f"timeline:{GROUP}", []]])
            e.store.meta(f"glance:{GROUP}", (now() - dt.timedelta(minutes=2)).isoformat())
            self.assertIsNone(mate.play(e, old))
            heard.assert_not_called()
            e.store.meta(f"glance:{GROUP}", (now() - dt.timedelta(minutes=8)).isoformat())
            self.assertEqual(mate.play(e, old).miss, 0)
            heard.assert_called_once()
            e.store.meta(f"glance:{GROUP}", (now() + dt.timedelta(hours=20)).isoformat())
            self.assertTrue(mate.play(e, old))  # 很久没动静、往后推了一天的，帮手看到了就听

    def test_my_own_rest_is_mine(self):
        """扫描那台自己歇着，照样能照记录做；记录不全的也不用跟着歇；临时去问真被拦了的才歇。"""
        e, t = self.engine(), (now() + dt.timedelta(minutes=20)).isoformat()
        e.store.meta("home_rest", t)
        with mock.patch.object(e, "_listen", return_value=0) as heard:
            mate.play(e, self.job("glance", GROUP, got=[[f"timeline:{GROUP}", []]]))
            heard.assert_called_once()
            self.assertEqual(e.store.meta("home_rest"), t)
            e.store.drop_meta(["home_rest"])
            self.assertEqual(mate.play(e, self.job("glance", GROUP + "1")).miss, 1)
            self.assertFalse(e.store.meta("home_rest"))
            e.store.meta("home_rest", t)
            live = Weibo()
            mate.play(e, self.job("glance", GROUP + "3"), live)
            self.assertEqual((live.asked, e.store.meta("home_rest")), ([], t))  # 歇着的时候也不去补问
            e.store.drop_meta(["home_rest"])
            mate.play(e, self.job("glance", GROUP + "2"), Weibo(timeline=sources.Blocked("HTTP 432")))
            self.assertGreater(e.store.meta("home_rest"), now().isoformat())
        self.assertIsNone(e.tape)

    def test_every_job_goes_to_one_machine(self):
        jobs = [("glance", [str(6000000000 + 7 * i)]) for i in range(60)] + [("overhear", [f"特典 {i}"]) for i in range(40)] + [("find_cast", ["face", str(6000000000 + 7 * i)]) for i in range(60)]
        whose = [[i for i in range(3) if mate.mine(x, i, 3)] for _, x in jobs]
        self.assertTrue(all(len(w) == 1 for w in whose))
        self.assertEqual(whose[:60], whose[100:])  # 同一个团的事归同一台
        self.assertTrue(all(sum(w == [i] for w in whose[:60]) > 8 for i in range(3)))

    def test_two_books_are_done_in_order(self):
        e, done = self.engine(), []
        t = round(time.time() * 1000)
        books = {0: {"t": time.time(), "rest": 0, "jobs": [self.job("glance", "a", n=t + k) for k in (1, 4)]}, 1: {"t": time.time(), "rest": 0, "jobs": [self.job("glance", "b", n=t + k) for k in (2, 3)]}}
        crew = mate.Crew(e, 2, lambda i: books[i])
        with mock.patch.object(mate, "play", side_effect=lambda e, j, live: done.append(j["n"] - t)):
            crew.step(0, least=2)
            self.assertEqual((done, e.store.meta("mate:0"), e.store.meta("mate:1")), ([1, 2], str(t + 1), str(t + 2)))
            crew = mate.Crew(e, 2, lambda i: books[i])  # 下一次扫描接着做没做完的
            crew.step(9)
            self.assertEqual(done, [1, 2, 3, 4])
            crew.at = 0
            crew.step(9)
            self.assertEqual(done, [1, 2, 3, 4])

    def test_patterns_are_remembered(self):
        """读过的写法都记得住，不用每条帖子重新编译一遍。"""
        some = [re.compile(f"甲乙{k}丙") for k in range(3000)]
        self.assertTrue(all(re.compile(f"甲乙{k}丙") is x for k, x in enumerate(some)))

    def test_hosts_do_not_queue(self):
        """积压的时候，主催的主页先做；做到哪一件照样记得准，扫描半路停了，一件不漏、一件不重。"""
        e, done = self.engine(), []
        t = round(time.time() * 1000)
        book = {"t": time.time(), "rest": 0, "jobs": [self.job(do, "a", n=t + k) for k, do in ((1, "glance"), (2, "peek"), (3, "visit"), (5, "peek"), (6, "glance"))]}
        with mock.patch.object(mate, "play", side_effect=lambda e, j, live: done.append(j["n"] - t)):
            mate.Crew(e, 1, lambda i: book).step(0, least=2)
            self.assertEqual((done, e.store.meta("mate:0") or "", json.loads(e.store.meta("mate-ahead:0"))), ([2, 5], "", [t + 2, t + 5]))
            mate.Crew(e, 1, lambda i: book).step(0, least=1)
            self.assertEqual((done, e.store.meta("mate:0"), json.loads(e.store.meta("mate-ahead:0"))), ([2, 5, 1], str(t + 2), [t + 5]))
            book["jobs"].append(self.job("peek", "a", n=t + 7))
            mate.Crew(e, 1, lambda i: book).step(9)
            self.assertEqual((done, e.store.meta("mate:0"), e.store.meta("mate-ahead:0")), ([2, 5, 1, 7, 3, 6], str(t + 7), "[]"))

    def test_the_same_page_is_not_heard_again(self):
        """十回有九回主页上还是那几条：半小时里只听一遍，新帖不用跟着排队；多了一条、快到演出、认得了成员，当场就听。"""
        e, t, uid = self.engine(), time.time(), next(a["uid"] for a in self.engine("b").cfg["weibo"]["accounts"] if a.get("uid") and a["role"] == "主催")
        page = lambda u, n, talk=0, at=now().replace(microsecond=0): [post(u, k, at=at, talk=talk) for k in range(n)]
        do = lambda what, u, n, **kw: mate.play(e, self.job(what, u, n=round((time.time()) * 1000), got=json.loads(mate._plain([[f"timeline:{u}", page(u, n, **kw)]]), object_hook=mate._dated)))
        with mock.patch.object(e.cast, "learn") as glanced, mock.patch.object(e, "_missed", return_value=False), mock.patch.object(mate.log, "debug", side_effect=AssertionError):
            said = lambda what, u, n, **kw: (glanced.reset_mock(), do(what, u, n, **kw), glanced.call_count)[-1]
            for what, u in (("glance", GROUP), ("peek", uid)):
                e.store.drop_meta(["rules_at"])
                self.assertEqual([said(what, u, 2), said(what, u, 2), said(what, u, 2, talk=5), said(what, u, 3), said(what, u, 3)], [2, 0, 0, 3, 0])
                stamp = {"glance": f"glance:{u}", "peek": f"peek:{u}"}[what]
                e.store.drop_meta([stamp])
                self.assertEqual((said(what, u, 3), bool(e.store.meta(stamp))), (0, True))  # 看过了，照样记下是几点看的
                e.cast.soon[u] = {"names": ["甲团"], "days": [now().date().isoformat()], "near": False, "at": now().date().isoformat()}
                self.assertEqual([said(what, u, 3), said(what, u, 3)], [3, 0])
                with mock.patch.object(e.cast, "crew", return_value=[dict(zip("uanrcpks", ("1", "莫莫Momo_甲团", "莫莫", "Momo", "红", "", "", "")))]):
                    self.assertEqual([said(what, u, 3), said(what, u, 3)], [3, 0])
                with mock.patch.object(mate.time, "time", return_value=t + 60 * mate.SAME + 90):
                    self.assertEqual(said(what, u, 3), 3)
                e.store.meta("rules_at", now().isoformat())  # 读法刚改，旧帖要分几回重看
                self.assertEqual([said(what, u, 3), said(what, u, 3)], [3, 3])
        self.assertIsNone(e.tape)

    def test_half_heard_is_not_heard(self):
        """没看全的、没做成的，下一回照样从头听。"""
        e = self.engine()
        row = lambda: self.job("glance", GROUP, n=round(time.time() * 1000), got=[[f"timeline:{GROUP}", [post(GROUP, long=True, at=dt.datetime(2027, 1, 1))]]])
        with mock.patch.object(e, "_listen", side_effect=lambda wb, u, posts: wb.full_text(posts[0])) as heard:
            self.assertEqual([mate.play(e, row()).told for _ in range(2)], [False, False])
            self.assertEqual(heard.call_count, 2)
        with mock.patch.object(e, "_listen", side_effect=ValueError):
            self.assertEqual([mate.play(e, row()).told for _ in range(2)], [False, False])
        with mock.patch.object(e, "_listen", return_value=1):
            self.assertEqual([mate.play(e, row()).told for _ in range(2)], [False, True])

    def test_new_shows_come_first(self):
        """有了新消息该收尾的时候，剩下的留给下一次。"""
        e = self.engine()
        crew = mate.Crew(e, 1, lambda i: {"t": time.time(), "rest": 0, "jobs": [self.job("glance", "a", n=k) for k in range(1, 9)]})
        with mock.patch.object(mate, "play", return_value=None) as play, mock.patch.object(e, "late", side_effect=[False, False, True]):
            crew.step(9)
        self.assertEqual((play.call_count, len(crew.todo), e.store.meta("mate:0")), (2, 6, "2"))

    def test_blocked_once_is_enough(self):
        e, wb = self.engine(), Weibo(timeline=sources.Blocked("HTTP 432"))
        crew = mate.Crew(e, 1, lambda i: {"t": time.time(), "rest": 0, "jobs": [self.job("peek", u, n=k) for k, u in enumerate([a["uid"] for a in e.cfg["weibo"]["accounts"] if a.get("uid")][:5], 1)]})
        crew.step(9, live=wb), crew.step(9, live=wb)
        self.assertEqual((len(wb.asked), crew.did["做了"]), (1, 5))

    def test_who_is_here(self):
        e, t = self.engine(), time.time()
        book = lambda ago, rest=0: {"t": t - ago, "rest": rest, "jobs": []}
        for books, here in (({0: book(60), 1: book(100)}, True), ({0: book(60)}, False), ({0: book(60), 1: book(3600)}, False), ({0: book(60), 1: book(60, t + 600)}, False), ({0: book(60), 1: {**book(60), "shut": {"search": t + 600}}}, False), ({0: book(60), 1: {**book(60), "shut": {"comments": t + 600}}}, True), ({}, False)):
            crew = mate.Crew(e, 2, lambda i: books.get(i, {}))
            crew.look()
            self.assertEqual(crew.here(), here)
        self.assertFalse(mate.Crew(e, 0).here())  # 没有帮手的（本机版）

    def test_no_book_to_fetch(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(128, "git")):
            self.assertEqual(mate.fetch(0), {})
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 20)):
            self.assertEqual(mate.fetch(0), {})

    def listen(self, wb, jobs, secs=5.0, shut=None):
        e, out = self.engine(), []
        e.helping = lambda args: True
        rows = iter([jobs])
        with mock.patch.object(e, "chores", side_effect=lambda ear, lost: iter([("补全详情", partial(getattr(e, do), ear, *x)) for do, *x in next(rows, [])])), mock.patch.object(e, "_listen", return_value=0), mock.patch("time.sleep", side_effect=lambda s: rows is None or (_ for _ in ()).throw(StopIteration) if s > 1 else None):
            try:
                rest = mate.listen(e, wb, 0, out, time.time() + secs, shut=shut)
            except (StopIteration, RuntimeError):  # 没有事了，正要等一会儿
                rest = 0
        return out, rest, e

    def test_a_round_of_looking(self):
        wb = Weibo(timeline=lambda u: [post(u, n=int(u[-3:]))])
        jobs = [("glance", str(6000000000 + k)) for k in (101, 102, 103)]
        out, rest, _ = self.listen(wb, [*jobs, jobs[0]])
        self.assertTrue(all(isinstance(x["n"], int) for x in out))
        self.assertEqual([(x["do"], x["x"]) for x in out], [("glance", [x[1]]) for x in jobs])  # 一样的只做一次
        self.assertEqual((rest, sorted({x["n"] for x in out}) == [x["n"] for x in out]), (0, True))
        self.assertEqual(out[0]["got"][0][0], "timeline:6000000101")

    def test_the_word_that_most_new_posts_carry(self):
        """「特典」每分钟搜一次，几台帮手轮着来；搜到认识的团刚发的，跟翻主页一样听。"""
        clock, done = [10 ** 9 // 60 * 60], {}
        for i in range(mate.CREW):
            clock[0], e, out, heard = 10 ** 9 // 240 * 240, self.engine(), [], []
            e.helping, until = lambda args: True, clock[0] + 480
            e.homes.known["甲团"] = GROUP

            def look(ear, u, clock=clock):
                clock[0] += 5
                return 0
            wb = Weibo(search=lambda w: [post(GROUP, n=clock[0] // 60, at=now()), post("5550001112", n=7)])
            forever = lambda ear, lost: (("补全详情", partial(look, ear, str(k))) for k in range(10 ** 6))
            look.__name__ = "glance"
            with mock.patch.object(mate.time, "time", side_effect=lambda: clock[0]), mock.patch.object(e, "chores", side_effect=forever), mock.patch.object(e, "_listen", side_effect=lambda w, u, ps: heard.append(u) or 0), mock.patch.object(e, "breathe"):
                mate.listen(e, wb, i, out, until, hot=mate.HOT)
            done[i] = [x["x"] for x in out if x["do"] == "overhear"]
            self.assertEqual((done[i], heard), ([[mate.HOT]] * 2, [GROUP] * 2), i)  # 八分钟里每台两次

    def test_news_is_handed_in_at_once(self):
        """看到新场次的，马上交上去，不等到点。"""
        e, clock, sent, out = self.engine(), [10 ** 9], [], []

        def glance(ear, u):
            ear.timeline(u)
            clock[0] += 20
            if u.endswith("2"):
                e.queue.append({"id": 1, "state": "new"})

        rounds = iter([[str(6000000000 + k) for k in range(5)]])
        chores = lambda ear, lost: iter([("补全详情", partial(glance, ear, u)) for u in next(rounds, [])])
        with mock.patch.object(e, "chores", side_effect=chores), mock.patch.object(mate.time, "time", side_effect=lambda: clock[0]), mock.patch.object(mate.time, "sleep", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, mate.listen, e, Weibo(timeline=lambda u: [post(u, at=now() - dt.timedelta(hours=1))]), 0, out, 10 ** 9 + 900, lambda rest: sent.append(len(out)))
        self.assertEqual((sent, len(out)), ([3], 5))

    def test_a_post_just_written_is_handed_in_at_once(self):
        """刚发出来的帖子也马上交；同一条再看到，不再为它多交一次。"""
        e, clock, sent, out = self.engine(), [10 ** 9], [], []

        def glance(ear, u):
            ear.timeline(u)
            clock[0] += 20

        rounds = iter([[str(6000000000 + k) for k in range(5)]])
        said = lambda u: [post(u, 7, at=now() - dt.timedelta(minutes=3))] if u[-1] in "23" else [post(u, int(u[-1]) + 1, at=now() - dt.timedelta(hours=1))]
        chores = lambda ear, lost: iter([("补全详情", partial(glance, ear, u)) for u in next(rounds, [])])
        with mock.patch.object(e, "chores", side_effect=chores), mock.patch.object(mate.time, "time", side_effect=lambda: clock[0]), mock.patch.object(mate.time, "sleep", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, mate.listen, e, Weibo(timeline=said), 0, out, 10 ** 9 + 900, lambda rest: sent.append(len(out)))
        self.assertEqual((sent, len(out)), ([3], 5))

    def test_strangers_are_not_written_down(self):
        """搜出来的帖子里，路过的人写的既不看也不记。"""
        e = self.engine()
        e.homes.known["甲团"] = GROUP
        ear = mate.Ear(Weibo(search=[post(GROUP, 1, "1.1 特典时间"), post("5555555555", 2, "今天吃了火锅"), post("5555555556", 3, "1月1日 星光剧场 地下偶像拼盘演出"), post("5555555557", 4, "转", said={"author": "甲团", "uid": GROUP, "at": now(), "text": "改时间", "url": "u"})]))
        for do, left in (("overhear", ["B1", "B4"]), ("glance", ["B1", "B4"]), ("ask_host", ["B1", "B3", "B4"])):
            ear.start(mate.keeps(e, do))
            self.assertEqual([p["bid"] for p in ear.search("甲团")], left)
            self.assertEqual([p["bid"] for p in ear.got[0][1]], left)

    def test_three_blocks_and_rest(self):
        wb = Weibo(timeline=sources.Blocked("HTTP 432"))
        out, rest, e = self.listen(wb, [("glance", str(6000000000 + k)) for k in range(9)])
        self.assertEqual((out, len(wb.asked)), ([], 3))
        self.assertGreater(rest, time.time() + 1000)
        self.assertFalse(e.store.meta("home_rest"))

    def test_only_the_search_is_blocked(self):
        """只有搜索被拦：搜索先放着，主页照看；歇到什么时候记下来，下一回接着歇。"""
        shut, wb = {}, Weibo(timeline=lambda u: [post(u, n=int(u[-3:]))], search=sources.Blocked("HTTP 432"))
        jobs = [x for k in range(6) for x in (("overhear", f"1.{k + 1} 特典"), ("glance", str(6000000100 + k)))]
        out, rest, _ = self.listen(wb, jobs, shut=shut)
        self.assertEqual(([x["do"] for x in out], rest, sum(how == "search" for how, _ in wb.asked)), (["glance"] * 6, 0, 1))
        self.assertGreater(shut["search"], time.time() + 1000)
        out, rest, _ = self.listen(wb, jobs, shut=shut)
        self.assertEqual((len(out), sum(how == "search" for how, _ in wb.asked)), (6, 1))

    def test_only_the_comments_are_blocked(self):
        """评论看不了，原帖照样算看过了。"""
        wb = Weibo(original=lambda url: post(GROUP, 5, talk=3), comments=sources.Blocked("HTTP 432"))
        out, rest, _ = self.listen(wb, [("visit", f"https://weibo.com/{GROUP}/B{k}", "团体") for k in range(5)])
        self.assertEqual(([x["do"] for x in out], rest, sum(how == "comments" for how, _ in wb.asked)), (["visit"] * 5, 0, 1))
        b = self.engine("b")
        with mock.patch.object(b, "_sell") as after:
            tape = mate.play(b, out[0])
            b.store.meta("talk_rest", (now() + dt.timedelta(minutes=9)).isoformat())
            live = Weibo()
            mate.play(b, {**out[1], "n": round(time.time() * 1000)}, live)
        self.assertEqual((after.call_count, live.asked), (2, []))
        b.store.drop_meta(["talk_rest"])
        self.assertEqual((tape.miss, b.store.meta("talk_rest")), (1, None))

    def test_pages_with_nothing_on_them(self):
        """打得开、里面却是空的：一家两家不交上去，连着好多家就是被拦了。"""
        wb = Weibo(timeline=lambda u: [] if u.endswith("1") else [post(u, n=int(u[-3:]))])
        out, rest, _ = self.listen(wb, [("glance", str(6000000200 + k)) for k in range(4)])
        self.assertEqual(([x["x"][0][-1] for x in out], rest), (["0", "2", "3"], 0))
        out, rest, _ = self.listen(Weibo(), [("glance", str(6000000200 + k)) for k in range(20)])
        self.assertEqual((out, rest > time.time() + 1000), ([], True))

    def test_the_newer_words_stay(self):
        """主办刚改过帖子，扫描那台已经看到新的一版：帮手几分钟前记下的旧版不再听。下一次扫描也还记得。"""
        at = now() - dt.timedelta(minutes=9)
        old, new = post(GROUP, 41, "开演 13:00", at), {**post(GROUP, 41, "开演 14:00", at + dt.timedelta(minutes=5)), "id": "wb:41:1"}
        self.addCleanup(sources.EDITED.clear)
        ask = lambda p, how="timeline": getattr(mate.Tape([[f"{how}:x", p]]), how)("x")
        self.assertEqual(ask([old, post(n=42)])[0]["text"], "开演 13:00")
        self.assertTrue(sources.newest(new))
        self.assertEqual([p["bid"] for p in ask([old, post(n=42)])], ["B42"])
        self.assertEqual([p["bid"] for p in ask([old], "search")], [])
        self.assertRaises(mate.Missing, ask, old, "original")
        self.assertEqual(ask([new])[0]["text"], "开演 14:00")
        e = self.engine()
        mate.Crew(e, 1, lambda i: {}).step(1)
        sources.EDITED.clear()
        mate.Crew(e, 1, lambda i: {})
        self.assertEqual([p["bid"] for p in ask([old, post(n=42)])], ["B42"])
        sources.EDITED.clear()
        self.assertTrue(sources.newest({**new, "at": now() - dt.timedelta(days=3)}))
        self.assertEqual(sources.EDITED, {})  # 早就改过的不用记

    def test_a_long_post_left_unread(self):
        """记录里缺了一条长帖的全文，眼下又不能去问：别的几条照听，这一条下回还会去取，这个团也还排在原来的位置。"""
        e = self.engine()
        posts = [post(GROUP, k, f"1.{k} 演出情报 出席成员", long=True) for k in (1, 2, 3)] + [post(GROUP, 4, "1.4 演出情报 出席成员")]
        got = [[f"timeline:{GROUP}", posts], ["full_text:B1", {**posts[0], "text": "1.1 全文", "long": False}]]
        with mock.patch.object(e.cast, "hear") as heard:
            tape = mate.play(e, self.job("glance", GROUP, got=got))
            self.assertEqual([c.args[0]["bid"] for c in heard.call_args_list], ["B1", "B4"])
            self.assertEqual((tape.miss, e.store.meta(f"glance:{GROUP}")), (1, None))
            heard.reset_mock()
            wb = Weibo(timeline=posts, full_text=lambda p: {**p, "text": "全文", "long": False})
            e.glance(wb, GROUP)
            self.assertEqual([what for how, what in wb.asked if how == "full_text"], ["B2", "B3"])

    def test_a_locked_page_found_by_other_words(self):
        """主页锁着的团靠搜：两边各自轮到哪个搜法不一样，也照帮手搜到的听。"""
        e, wb = self.engine(), Weibo(timeline=sources.Locked("锁着"), search=lambda w: [post(GROUP, abs(hash(w)) % 10 ** 6, "1.9 演出情报 出席成员")])
        e.homes.known["甲团"] = GROUP
        got, ear = [], mate.Ear(wb)
        ear.start(lambda p: True)
        with mock.patch.object(e.cast, "hear", side_effect=lambda p, *a, **k: got.append(p["bid"])):
            e.glance(ear, GROUP)
            seen, said = set(got), json.loads(json.dumps(ear.got, default=str))
            self.assertEqual(len(seen), 2)
            for turn, shut in ((3, None), (6, (now() + dt.timedelta(days=1)).isoformat())):
                got.clear()
                b = self.engine(f"b{turn}")
                b.homes.known["甲团"] = GROUP
                b.store.meta(f"words:{GROUP}", str(turn))
                b.store.meta(f"word:{GROUP}", "甲团 别的说法")
                shut and b.store.meta(f"shut:{GROUP}", shut)
                with mock.patch.object(b.cast, "hear", side_effect=lambda p, *a, **k: got.append(p["bid"])):
                    tape = mate.play(b, self.job("glance", GROUP, got=said))
                self.assertEqual((set(got), tape.miss, tape.short, b.store.meta(f"words:{GROUP}")), (seen, 0, False, str(turn + 1)))
                self.assertGreater(b.store.meta(f"shut:{GROUP}"), now().isoformat())

    def test_the_time_of_the_look(self):
        """看过的时候是帮手看的时候：同一家主催有一早一晚两份，晚的那份也要做。"""
        e, t = self.engine(), time.time()
        uid = next(a["uid"] for a in e.cfg["weibo"]["accounts"] if a.get("uid") and a["role"] == "主催")
        rows = [self.job("peek", uid, n=round((t - ago) * 1000), got=[[f"timeline:{uid}", [post(uid, ago)]]]) for ago in (540, 120)]
        with mock.patch.object(e, "_take_posts", return_value=0) as took:
            mate.Crew(e, 1, lambda i: {"t": t, "rest": 0, "jobs": rows}).step(9)
        self.assertEqual([c.args[1][0]["bid"] for c in took.call_args_list], ["B540", "B120"])
        self.assertAlmostEqual((now() - dt.datetime.fromisoformat(e.store.meta(f"peek:{uid}"))).total_seconds(), 120, delta=9)
        mate.play(e, self.job("glance", GROUP, n=round((t - 60) * 1000), got=[[f"timeline:{GROUP}", [post(GROUP, 9, at=now() - dt.timedelta(days=40))]]]))
        self.assertGreater(e.store.meta(f"glance:{GROUP}"), (now() + dt.timedelta(hours=20)).isoformat())  # 很久没动静的，照旧一天后再来
        e.store.meta("near-at", json.dumps({"特典 演出": "2026-01-01T00:00:00"}))
        mate.play(e, self.job("overhear", "特典 演出", n=round((t - 200) * 1000), got=[["search:特典 演出", []]]))
        self.assertAlmostEqual((now() - dt.datetime.fromisoformat(json.loads(e.store.meta("near-at"))["特典 演出"])).total_seconds(), 200, delta=9)  # 搜的词也是

    def test_the_scan_knows_who_plays_first(self):
        """照记录做之前，先排好近几天哪些团有演出。"""
        e, seen = self.engine(), []
        e.crew = mate.Crew(e, 1, lambda i: {})
        with mock.patch.object(e.cast, "plan", side_effect=lambda *a: seen.append("排期")), mock.patch.object(e.crew, "step", side_effect=lambda *a: seen.append("照做")), mock.patch.object(sources, "Weibo", return_value=Weibo()), mock.patch.object(e, "_sleep"):
            for pause in (0, time.time() + 600):
                e.last["weibo_pause"] = pause
                e.scan_weibo(0)
                self.assertEqual(seen[:2], ["排期", "照做"])
                seen.clear()

    def test_a_helper_from_start_to_end(self):
        """帮手从头到尾走一回：扫描那台知道锁着的不再去撞，记录写得出来、读得回来。"""
        e = self.engine()
        rows = [a["uid"] for a in e.cfg["weibo"]["accounts"] if a.get("uid") and a["role"] != "揭示板"]
        (self.dir / "a/state.json").write_text(json.dumps({"locked": {u: time.time() for u in rows[1:]}, "cookie_set": True}), "utf-8")
        wb = Weibo(timeline=lambda u: [post(u, n=int(u[-4:]))])
        with mock.patch.object(mate, "CREW", 1), mock.patch.object(sources, "Weibo", return_value=wb), mock.patch.dict("os.environ", {"GH_TOKEN": "", "GITHUB_REPOSITORY": ""}), mock.patch.object(cloud, "GAP", 0), mock.patch.object(mate.time, "sleep"):
            mate.main(str(self.dir / "a"), "0", "1.5")
        book = mate.unpack((self.dir / "a/mate-0").read_bytes())
        self.assertEqual([x["x"][0] for x in book["jobs"] if x["do"] == "peek"], rows[:1])

    def test_two_machines_end_up_the_same(self):
        """帮手自己看了一遍，扫描那台照着记录做一遍：两边的存档一样，扫描那台一句也没问微博。"""
        d = (now() + dt.timedelta(days=6)).date()
        text = f"【星光偶像祭 Vol.3】\n日期：{d.year}年{d.month}月{d.day}日\n地点：上海 星光剧场\n入场 12:30 开演 13:00\n预售票 ¥68\n出演：候鸟航线、晨昏境、甲乙丙团\n地下偶像拼盘演出"
        a = self.engine("a")
        uid = next(x["uid"] for x in a.cfg["weibo"]["accounts"] if x.get("uid") and x["role"] == "主催")
        wb = Weibo(timeline=lambda u: [post(u, 7, text, author="星光主催")] if u == uid else [])
        a.helping = lambda args: True
        ear = mate.Ear(wb)
        a.peek(ear, uid)
        self.assertEqual([e["date"] for e in a.store.events()], [d.isoformat()])
        b = self.engine("b")
        crew = mate.Crew(b, 1, lambda i: mate.unpack(mate.pack({"t": time.time(), "rest": 0, "jobs": [self.job("peek", uid, got=ear.got)]})))
        with mock.patch.object(sources.Weibo, "_json", side_effect=AssertionError("去问微博了")):
            crew.step(9)
        drop = lambda e: {**{k: v for k, v in e.items() if k not in ("updated", "first_seen")}, "sources": [{**s, "delay": 0} for s in e["sources"]]}
        self.assertEqual([drop(e) for e in b.store.events()], [drop(e) for e in a.store.events()])
        self.assertEqual(len(wb.asked), 1)
        name = next(x["name"] for x in b.cfg["weibo"]["accounts"] if x.get("uid") == uid)
        self.assertEqual((b.checked[name], b.health[f"微博·{name}"]["ok"]), (b.round_no, True))  # 刚看过，自己就不用先看
        self.assertNotIn(uid, b.hosts_due())

    def test_who_is_due(self):
        e = self.engine()
        rows = [a["uid"] for a in e.cfg["weibo"]["accounts"] if a.get("uid") and a["role"] != "揭示板"]
        a, b, c, d = rows[:4]
        ago = lambda m: (now() - dt.timedelta(minutes=m)).isoformat()
        for u in rows:
            e.store.meta(f"peek:{u}", ago(1))
        e.store.meta(f"peek:{a}", ago(10)), e.store.meta(f"peek:{b}", ago(30)), e.store.meta(f"peek:{c}", ago(40)), e.store.meta(f"peek:{d}", ago(50))
        e.fed[c] = time.time()  # 关注流里有
        e.health["微博关注流"] = {"ok": True}
        e.locked[d] = time.time()
        self.assertEqual(e.hosts_due(), [b, a])
        e.health["微博关注流"] = {"ok": False}  # 小号掉了登录，关注流读不到：都靠看主页
        self.assertEqual(e.hosts_due(), [c, b, a])
        e.health["微博关注流"] = {"ok": True}
        e.store.meta(f"peek:{c}", ago(70))
        self.assertEqual(e.hosts_due(), [c, b, a])

    def test_the_pace_follows_the_day(self):
        """演出少的日子翻得勤：4、7、20 分钟；跨年夜三百个团同一天演，一起放慢，一分钟还是翻七十个左右。"""
        self.assertEqual(Engine._pace(57, 83, 400), (4, 7, 20))
        a, b, c = Engine._pace(312, 419, 720)
        self.assertAlmostEqual(312 / a + 107 / b + 301 / c, 70)
        self.assertTrue(5 < a < 7 and 9 < b < 12 and 25 < c < 35, (a, b, c))

    def test_which_groups_are_due(self):
        """今天要演的翻得最勤，两天内要演的其次，别的再少一些；先挑出归自己的，再取前面几件。"""
        e = self.engine()
        near, far, day = [str(6000000000 + k) for k in range(60)], [str(6100000000 + k) for k in range(60)], now().date().isoformat()
        e.homes.known = {f"团{u}": u for u in [*near, *far]}
        e.cast.soon = {u: {"names": ["团"], "days": [day]} for u in near}
        with mock.patch.object(e.cast, "plan"):
            for u in [*near, *far]:
                e.store.meta(f"glance:{u}", (now() - dt.timedelta(minutes=17)).isoformat())
            e.helping = lambda args: args[0] == near[-1] or args[0] in far
            names = lambda: [f.args[1] for _, f in e.chores(Weibo(), set()) if f.func.__name__ == "glance"]
            self.assertEqual(names(), [near[-1]])
            for u in [*near, *far]:
                e.store.meta(f"glance:{u}", (now() - dt.timedelta(minutes=50)).isoformat())
            self.assertEqual(len(names()), 25)
            e.helping = lambda args: args[0] in near[-2:]
            e.cast.soon[near[-2]]["days"] = [(now().date() + dt.timedelta(days=1)).isoformat()]
            for u, m in ((near[-1], 5), (near[-2], 5)):
                e.store.meta(f"glance:{u}", (now() - dt.timedelta(minutes=m)).isoformat())
            self.assertEqual(names(), [near[-1]])
            for u, m in ((near[-1], 3), (near[-2], 9)):
                e.store.meta(f"glance:{u}", (now() - dt.timedelta(minutes=m)).isoformat())
            self.assertEqual(names(), [near[-2]])
            for u in near:
                e.store.meta(f"glance:{u}", (now() - dt.timedelta(minutes=50)).isoformat())
            e.helping = None
            self.assertEqual(e.rota(), [])

    def test_nothing_leaks_when_the_push_fails(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["git", "push", "https://x-access-token:KEY@github.com/a/b.git"])), self.assertLogs("radar") as said:
            self.assertFalse(mate.push(b"1", 0, "https://x-access-token:KEY@github.com/a/b.git"))
        self.assertNotIn("KEY", " ".join(said.output))

    def test_only_the_last_book_is_kept(self):
        to = self.dir / "far.git"
        subprocess.run(["git", "init", "-q", "--bare", str(to)], check=True)
        self.assertTrue(mate.push(b"1", 1, str(to)) and mate.push(b"22", 1, str(to)))
        git = lambda *a: subprocess.run(["git", "-C", str(to), *a], check=True, capture_output=True).stdout
        self.assertEqual((git("show", "mate-1:book"), git("rev-list", "--count", "mate-1").strip()), (b"22", b"1"))

    def test_the_words_fit_together(self):
        """程序里问微博的每一种说法都记得下来；交给帮手的每一件事扫描那台都会做；几台要写得一样多。"""
        used = {m for f in ("engine", "cast", "who") for m in re.findall(r"\bwb\.([a-z_]+)\(", (ROOT / f"radar/{f}.py").read_text("utf-8"))}
        self.assertLessEqual(used - {"bid", "following"}, {*mate.READS})
        for how in mate.READS:
            self.assertEqual(len(inspect.signature(getattr(sources.Weibo, how)).parameters), 2, how)
        for do in mate.JOBS:
            args = [*inspect.signature(getattr(Engine, do)).parameters][1:]
            self.assertEqual((args[0], len(args) - 1), ("wb", mate.JOBS[do]), do)
        flow, scan = ((ROOT / ".github/workflows" / f).read_text("utf-8") for f in ("mate.yml", "scan.yml"))
        self.assertIn(f"part: [{', '.join(map(str, range(mate.CREW)))}]", flow)
        self.assertNotIn("secrets.", flow)
        self.assertIn("gh workflow run mate.yml", scan)

    def test_what_a_helper_does(self):
        """帮手排的活都在单子上，要用的东西都写得进记录。"""
        e = self.engine()
        e.helping = lambda args: True
        with mock.patch.object(e, "pressing", return_value=[GROUP]), mock.patch.object(e, "nearby", return_value=["12.31 特典"]), mock.patch.object(e, "to_visit", return_value=[((True, 1), "https://weibo.com/1/a", "团体"), ((False, 1), "https://weibo.com/1/b", "团体")]):
            jobs = [f for _, f in e.chores(mate.Ear(Weibo()), set())]
        names = {f.func.__name__ for f in jobs}
        self.assertLessEqual(names, {*mate.JOBS})
        self.assertEqual({"peek", "glance", "overhear", "visit"}, names - {"ask_host"})
        self.assertEqual([f.args[1:] for f in jobs if f.func.__name__ == "visit"], [("https://weibo.com/1/a", "团体")])  # 最急的扫描自己看
        json.dumps([f.args[1:] for f in jobs])

    def test_the_scan_lets_go(self):
        """帮手都来了，扫描那台只管主催；没来的，照旧全都自己看。"""
        e = self.engine()
        with mock.patch.object(e, "pressing", return_value=[GROUP]), mock.patch.object(e, "to_visit", return_value=[((False, 1), "https://weibo.com/1/b", "团体"), ((True, 1), "https://weibo.com/1/a", "团体")]):
            names = lambda: [f.func.__name__ for _, f in e.chores(Weibo(), set())]
            self.assertIn("glance", names())
            e.helped = True
            self.assertEqual({*names()} & {*mate.JOBS}, {"visit"})
            self.assertEqual(names().count("visit"), 1)


if __name__ == "__main__":
    unittest.main()
