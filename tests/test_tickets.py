import base64
import datetime as dt
import io
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from radar import cloud, sources, tickets
from radar.ledger import Ledger
from radar.store import Store, now

DAY = (now() + dt.timedelta(days=6)).date().isoformat()
BARK = "A" * 22


def listing(sid="319456", title="7.in GuangZhou Fes Vol.2", city="广州", lineup=("胧月", "Solstella", "青苔法则", "月匙Moon-Key", "神的爱恋诗"), day=DAY):
    return {"id": f"ss:{sid}", "url": f"https://www.showstart.com/event/{sid}", "title": title, "date": day, "start": "12:00", "city": city, "venue": "广州 中大MAO Livehouse", "price": 128, "lineup": list(lineup)}


class Shelf:
    """GitHub 上那份记录：带着版本号才改得动，版本旧了就拒绝。"""

    def __init__(self):
        self.book, self.n, self.gets, self.started, self.clash = {}, 0, 0, [], 0
        self.lock = threading.Lock()

    def ledger(self) -> Ledger:
        x = Ledger("a/b", "t")
        x.call = self.call
        return x

    def call(self, path, data=None, method="GET"):
        with self.lock:
            if method == "GET":
                self.gets += 1
                return {"content": base64.b64encode(json.dumps(self.book).encode()).decode(), "sha": str(self.n)}
            if method == "POST":
                return self.started.append(path) or {}
            if self.clash:
                self.clash -= 1
                self.n += 1
            if data["sha"] != str(self.n):
                raise urllib.error.HTTPError(path, 409, "", {}, io.BytesIO())
            self.book, self.n = json.loads(base64.b64decode(data["content"])), self.n + 1
            return {}


class Tickets(unittest.TestCase):
    def setUp(self):
        self.shelf, self.sent, self.box = Shelf(), [], tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        for p in (mock.patch.object(sources, "app_links", side_effect=lambda ids: {i: f"https://app/{i}" for i in ids}), mock.patch.object(tickets.time, "sleep"),
                  mock.patch("radar.engine.Engine.push", lambda e, title, body, url="", copy="", urgent=False, extra=None: self.sent.append((title, body, url)) or list(self.fail))):
            p.start()
            self.addCleanup(p.stop)
        self.fail = []

    def known(self, store, **more):
        ev = {"title": "7.in GuangZhou Fes Vol.2", "day": None, "date": DAY, "open": None, "start": "12:00", "city": "广州", "venue": "中大MAO", "status": None, "sale_at": None, "prices": [],
              "lineup": ["胧月", "Solstella", "青苔法则"], "tags": [], "ticket_url": None, "ticket_hint": None, "on_sale": False, **more}
        _, _, got = store.upsert(ev, {"kind": "主催", "author": "七韵", "url": "https://weibo.com/1/A", "at": now().isoformat(), "delay": 0})
        store.patch(got["id"], told=True)
        return got["id"]

    def state(self, name="a"):
        folder = Path(self.box.name) / name
        folder.mkdir()
        store = Store(str(folder / "radar.db"))
        store.meta("told", "1")
        return folder, store

    def watcher(self, folder, env=()):
        t = tickets.Tickets({"GITHUB_REPOSITORY": "a/b", "GH_TOKEN": "t", "BARK": BARK, **dict(env)})
        t.ledger = self.shelf.ledger()
        t.over.wait = lambda s=0: False
        mine = Path(self.box.name) / f"copy{len(list(Path(self.box.name).iterdir()))}"
        shutil.copytree(folder, mine)  # 盯票程序用的是下载来的一份
        t.use(mine)
        t.engine.cfg["push"]["cities"] = ["广州"]
        return t

    def scan(self, store):
        e = cloud.CloudEngine(cloud.build_config({"BARK": BARK}, {}, "", "广州"), store, {})
        e.ledger = self.shelf.ledger()
        return e

    def test_a_listing_rings_once_from_whichever_program_sees_it_first(self):
        folder, store = self.state()
        i = self.known(store)
        t = self.watcher(folder)
        with mock.patch.object(sources, "showstart_newest", return_value=[listing()]):
            self.assertEqual(t.look(), [f"319456/{DAY}"])
            self.assertEqual(t.look(), [])
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.sent[0][0].startswith("秀动上架｜"), self.sent)
        self.assertEqual(self.shelf.started, ["actions/workflows/scan.yml/dispatches"])  # 马上叫扫描程序更新网页
        e = self.scan(store)
        e.take_listings([listing()], True)
        e.flush()
        self.assertEqual((len(self.sent), e.wave), (1, []))
        ev = next(x for x in e.store.events() if x["id"] == i)
        self.assertEqual((sources.showstart_id(ev), ev["said"], ev["on_sale"]), ("319456", "319456", True))
        self.assertTrue(e.rush)
        e.adopt()
        self.assertTrue(e.rang["title"].startswith("秀动上架｜"))

    def test_a_scan_that_stopped_is_woken_up(self):
        """扫描程序很久没有存新档：每隔一刻钟叫它一次，停满一小时说一声。"""
        folder, _ = self.state()
        t = self.watcher(folder)
        for n, (kicks, says) in enumerate(((0, 0), (1, 0), (2, 0), (3, 0), (4, 1), (5, 1))):
            with mock.patch.object(tickets.time, "time", lambda now=t.fresh + n * 901: now):
                t.wake(); t.wake()
            self.assertEqual((len(self.shelf.started), len(self.sent)), (kicks, says), n)
        self.assertEqual({*self.shelf.started}, {"actions/workflows/scan.yml/dispatches"})

    def archive(self, t, ok, name):
        """扫描程序存了一份新档。ok：里面记着的上次成功扫描的时间；None 是还没有这份记录的旧存档。"""
        folder = t.folder

        def git(*a):
            if a[0] == "ls-remote":
                return f"{name} refs/heads/state".encode()
            if a[0] == "show" and a[1].endswith("alarm.json"):
                if ok is None:
                    raise tickets.subprocess.CalledProcessError(128, "git")
                return json.dumps({"broke": 0, **({"ok": ok} if ok else {})}).encode()
            return (folder / a[1].partition(":")[2]).read_bytes() if a[0] == "show" and (folder / a[1].partition(":")[2]).exists() else b"{}"
        t.git = git

    def test_failing_scans_do_not_count_as_alive(self):
        """扫描次次出错，存档照样换新：一小时没有一次成功的，说一声；没发成的下次再说；成功以后重新算。"""
        folder, _ = self.state()
        t = self.watcher(folder)
        began, clock = t.fresh, [0]

        def see(minute, ok):
            clock[0] = began + minute * 60
            self.archive(t, ok and began + ok * 60, f"sha{minute}")
            with mock.patch.object(tickets.time, "time", lambda: clock[0]):
                t.reload()
            return len(self.sent)
        self.assertEqual([see(m, 2) for m in range(5, 62, 5)], [0] * 12)
        self.fail = ["断网"]
        self.assertEqual([see(65, 2), see(66, 2)], [1, 2])
        self.fail = []
        self.assertEqual([see(67, 2), see(70, 2), see(120, 2)], [3, 3, 3])
        self.assertEqual({x[0] for x in self.sent}, {"扫描已停一小时"})
        self.assertEqual(self.sent[0][2], "https://github.com/a/b/actions/workflows/scan.yml")
        self.assertEqual([see(125, 124), see(180, 124), see(186, 124)], [3, 3, 4])

    def test_working_scans_stay_quiet(self):
        """每二十分钟成功一次的、刚开工时手上是昨晚存档的、还没有这份记录的，都不响。"""
        for name, ok in (("慢一点", lambda m: m - 1), ("旧存档", lambda m: None)):
            t = self.watcher(self.state(name)[0])
            began = t.fresh
            for m in range(20, 400, 20):
                at = ok(m)
                self.archive(t, at and began + at * 60, f"sha{m}")
                with mock.patch.object(tickets.time, "time", lambda: began + m * 60):
                    t.reload()
        t = self.watcher(self.state("早上")[0])
        self.archive(t, t.fresh - 5 * 3600, "sha1")
        t.reload()
        with mock.patch.object(tickets.time, "time", lambda now=t.fresh + 3000: now):
            t.reload()
        self.assertEqual(self.sent, [])

    def test_web_push_tries_again(self):
        folder, store = self.state()
        self.known(store, city="上海")
        t = self.watcher(folder, {"EDGEONE": "x"}.items())
        t.engine.ring = mock.Mock(side_effect=[OSError, None])
        with mock.patch.object(sources, "showstart_newest", return_value=[listing(city="上海")]):
            t.look()
        self.assertEqual([c.args[1] for c in t.engine.ring.call_args_list], ["now", "now"])
        self.assertEqual(t.engine.ring.call_args.args[0][0]["id"], 1)

    def test_the_other_way_round(self):
        folder, store = self.state()
        self.known(store)
        e = self.scan(store)
        t = self.watcher(folder)  # 手上还是旧的存档
        e.take_listings([listing()], True)
        e.flush()
        with mock.patch.object(sources, "showstart_newest", return_value=[listing()]):
            t.look()
        self.assertEqual(len(self.sent), 1)

    def test_only_the_chosen_city_rings_but_every_listing_is_noted(self):
        folder, store = self.state()
        self.known(store, city="上海", venue="某某空间")
        t = self.watcher(folder, {"EDGEONE": "x"}.items())
        t.engine.ring = mock.Mock()
        with mock.patch.object(sources, "showstart_newest", return_value=[listing(city="上海"), listing("319500", "跨年脱口秀", "广州", ("某某",))]):
            self.assertEqual(t.look(), [f"319456/{DAY}"])
        self.assertEqual(self.sent, [])
        rung, how = t.engine.ring.call_args[0]
        self.assertEqual((how, [(r["c"], r["k"]) for r in rung]), ("now", [(["上海"], "319456")]))

    def test_a_failed_push_is_left_to_the_other_program(self):
        folder, store = self.state()
        self.known(store)
        t = self.watcher(folder)
        self.fail = ["断了"]
        with mock.patch.object(sources, "showstart_newest", return_value=[listing()]):
            self.assertEqual(t.look(), [])
        self.assertEqual((len(self.sent), self.shelf.book), (3, {}))
        self.fail = []
        e = self.scan(store)
        e.take_listings([listing()], True)
        e.flush()
        self.assertEqual(len(self.sent), 4)

    def test_the_record_survives_two_programs_writing_at_once(self):
        a, b = self.shelf.ledger(), self.shelf.ledger()
        self.shelf.clash = 2
        with mock.patch("radar.ledger.time.sleep"):
            self.assertTrue(a.claim("1/x"))
            self.assertFalse(b.claim("1/x"))
            n = self.shelf.gets
            self.assertTrue(a.claim("1/x"))
            self.assertEqual(self.shelf.gets, n)
            got = []
            who = [threading.Thread(target=lambda: got.append(self.shelf.ledger().claim("2/x"))) for _ in range(6)]
            [x.start() for x in who]
            [x.join() for x in who]
            self.assertEqual(sorted(got), [False] * 5 + [True])
            for i in range(200):
                a.add([f"{i}/y"], at=i)
        self.assertLessEqual(len(self.shelf.book), 150)
        a.call = mock.Mock(side_effect=OSError())
        self.assertTrue(a.claim("3/x"))  # 记录打不开时照推

    def test_the_check_is_written_down(self):
        folder, _ = self.state()
        t = self.watcher(folder, {"EDGEONE": "x"}.items())
        t.engine.ring = mock.Mock(side_effect=OSError())
        with mock.patch.object(t, "reload"), mock.patch.object(sources, "showstart_newest", return_value=[listing()]):
            t.check()
        self.assertEqual(self.shelf.book["on"]["check"], {"档": "好", "页": "好", "网页推送": "OSError"})
        e = self.scan(Store(":memory:"))
        e.adopt()
        self.assertEqual(e.sent, [])

    def test_hours(self):
        at = lambda h, m=0: dt.datetime(2026, 12, 28, h, m)
        self.assertEqual([tickets.shift(at(*x)) for x in ((7, 59), (8,), (23,), (0, 30), (1,), (4,))], [0, 17 * 3600, 7200, 1800, 0, 0])

    def test_slows_down_when_the_page_does_not_open(self):
        folder, _ = self.state()
        t, waits = self.watcher(folder), []
        t.checked, clock = tickets.time.time(), [0.0]
        t.over.wait = lambda s=0: waits.append(s) or clock.__setitem__(0, clock[0] + s)
        with mock.patch.object(tickets.time, "time", lambda: clock[0]), mock.patch.object(t, "reload"), \
                mock.patch.object(sources, "showstart_newest", side_effect=[sources.Blocked("HTTP 429")] * 3 + [[listing(title="脱口秀", lineup=())]] * 50):
            t.run(120)
        self.assertEqual(waits[:5], [15, 30, 60, tickets.PAUSE, tickets.PAUSE])

    def test_an_older_store_does_not_ring_again(self):
        """盯票说过以后，换上的存档是扫描在上架以前读的：再看到这张票不再响。"""
        folder, store = self.state()
        self.known(store)
        old = Path(self.box.name) / "older"
        shutil.copytree(folder, old)
        t = self.watcher(folder)
        with mock.patch.object(sources, "showstart_newest", return_value=[listing()]):
            t.look()
            t.use(old)
            t.look()
        self.assertEqual([x[0][:5] for x in self.sent], ["秀动上架｜"])

    def test_a_link_in_a_post_is_the_same_ticket(self):
        """秀动上架，主催同时发微博贴出链接：盯票说过「秀动上架」，扫描不再说一遍「购票链接：秀动」。"""
        from tests.test_flow import by, show
        day = now() + dt.timedelta(days=6)
        item = listing("319777", "星月协奏曲 Vol.9", lineup=("KiraNeko",))
        for first in ("盯票", "扫描"):
            self.sent.clear()
            self.shelf = Shelf()
            folder, store = self.state(first)
            e = self.scan(store)
            e.ingest_post(by(show("星月协奏曲 Vol.9", day), 1, 30), "主催")
            e.catch_up()
            e.flush()
            self.sent.clear()
            store.db.commit()
            t = self.watcher(folder)

            def tick():
                with mock.patch.object(sources, "showstart_newest", return_value=[item]):
                    t.look()

            def scan():
                e.ledger = self.shelf.ledger()
                e.ingest_post(by("星月协奏曲 Vol.9 开票啦！购票在这里", 2, .05, links=[item["url"]]), "主催")
                e.flush()
                e.take_listings([item], True)
                e.flush()
            for f in (tick, scan) if first == "盯票" else (scan, tick):
                f()
            self.assertEqual(len(self.sent), 1, (first, self.sent))

    def test_two_shows_on_one_ticket_page(self):
        """同一天的午场、晚场共用一个票页，晚场下一轮才读到：两场都说。"""
        _, store = self.state()
        for n, (title, start) in enumerate((("DOKIFES!Vol.80", "13:40"), ("仮面之夜", "18:30"))):
            e = self.scan(store)
            _, _, ev = store.upsert({"title": title, "day": None, "date": DAY, "open": None, "start": start, "city": "广州", "venue": "MAO", "status": None, "sale_at": None, "prices": [], "lineup": [], "tags": [],
                                     "ticket_url": "https://www.showstart.com/event/319005", "ticket_hint": None, "on_sale": True}, {"kind": "主催", "author": f"主催{n}", "url": f"https://weibo.com/{n}/A", "at": now().isoformat(), "delay": 0})
            e.notify_event("new", [], ev, ev["sources"][0])
            e.flush()
        self.assertEqual(len(store.events()), 2)
        self.assertEqual([title in "".join(x[:2]) for title, x in zip(("DOKIFES!Vol.80", "仮面之夜"), self.sent)], [True, True])

    def test_a_changed_listing_is_left_to_the_scan(self):
        """只在秀动上有的一场改了开演时间：扫描程序说一次，盯票的不说。"""
        folder, store = self.state()
        store.learn_groups(["胧月", "Solstella", "青苔法则"])
        item = listing("319777", "偶像之夜 地下偶像拼盘")
        e = self.scan(store)
        e.take_listings([item], True)
        e.flush()
        store.db.commit()
        t = self.watcher(folder)
        self.sent.clear()
        with mock.patch.object(sources, "showstart_newest", return_value=[{**item, "start": "14:30"}]):
            t.look()
        self.assertEqual(self.sent, [])
        e = self.scan(store)
        e.take_listings([{**item, "start": "14:30"}], True)
        e.flush()
        self.assertEqual(len(self.sent), 1)

    def test_a_record_cut_off_halfway(self):
        """「已推送记录」只传来一半：当作没有记录，照推。"""
        import http.client
        x = self.shelf.ledger()
        x.call = mock.Mock(side_effect=http.client.IncompleteRead(b"{", 900))
        self.assertTrue(x.claim("319456/2027-01-01"))


if __name__ == "__main__":
    unittest.main()
