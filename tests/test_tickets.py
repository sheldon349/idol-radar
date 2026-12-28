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


if __name__ == "__main__":
    unittest.main()
