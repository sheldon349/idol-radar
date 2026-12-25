import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from radar import pics, tt
from radar.pics import Pics
from radar.store import Store
from tests.test_engine import engine, post

SIZE = (1000, 1500)
A, B, C, D = "午前4时", "SeaFoam", "Meltic", "山海誓约"
PID = "0091leK9gy1ikdb77abb0j34605k0u1{}"


def cell(x, y, text, w=None, h=30):
    return [[x, y, x + (w or 16 * len(text)), y + h], text, 0.95]


def event(**kw):
    return {"id": 1, "title": "x", "date": "2026-12-26", "city": "广州", "start": "17:00", "open": None, "lineup": [A, B, C, D], "sources": [], **kw}


def brief(tables):
    return [[(r["a"], r["b"], r["n"]) for r in t] for t in tables]


class Reader(unittest.TestCase):
    def fit(self, rows, ev=None, sole=True, groups=()):
        return tt.fit(tt.read_tables(rows, SIZE), ev or event(), sole, list(groups))

    def test_plain_column(self):
        rows = [cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-{17 + (i == 2)}:{20 * (i + 1) % 60:02d}") for i in range(3)]
        rows += [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, B, C))]
        self.assertEqual(brief(self.fit(rows)), [[(1020, 1040, A), (1040, 1060, B), (1060, 1080, C)]])

    def test_name_and_perk_in_one_line(self):
        rows = [cell(100, 200, f"{A} 17:00-17:20"), cell(500, 200, "平特A 17:40-19:20"), cell(100, 260, f"{B} 17:20-17:40"), cell(500, 260, "平特B 18:00-19:40"),
                cell(100, 320, f"{C} 17:40-18:00"), cell(500, 320, "平特C 18:20-20:00")]
        got = self.fit(rows)
        self.assertEqual(brief(got), [[(1020, 1040, A), (1040, 1060, B), (1060, 1080, C)]])
        self.assertEqual([(r["pa"], r["pb"], r["p"]) for r in got[0]], [(1060, 1160, "平特A"), (1080, 1180, "平特B"), (1100, 1200, "平特C")])

    def test_only_start_times(self):
        rows = [cell(100, 200 + 60 * i, f"{17 + i // 3}:{20 * (i % 3):02d}") for i in range(4)] + [cell(300, 200 + 60 * i, n) for i, n in enumerate((A, B, C, D))]
        self.assertEqual(brief(self.fit(rows)), [[(1020, 1040, A), (1040, 1060, B), (1060, 1080, C), (1080, None, D)]])

    def grid(self, dy, times=("17:00-17:20", "17:20-17:40", "17:40-18:00", "18:00-18:20"), names=(A, B, C, D)):
        rows = []
        for i, (t, n) in enumerate(zip(times, names)):
            x, y = 150 + 500 * (i % 2), 400 + 300 * (i // 2)
            rows += [cell(x, y, t, 160), cell(x + 20, y + dy, n, 120)]
        return rows

    def test_poster_cells_with_the_name_above_or_below(self):
        want = [[(1020, 1040, A), (1040, 1060, B), (1060, 1080, C), (1080, 1100, D)]]
        self.assertEqual(brief(self.fit(self.grid(-45))), want)
        self.assertEqual(brief(self.fit(self.grid(45))), want)

    def test_a_misread_hour_is_put_back(self):
        got = self.fit(self.grid(-45, ("17:00-17:20", "11:20-11:40", "17:40-18:00", "18:00-18:20")))
        self.assertEqual(brief(got)[0][1], (1040, 1060, B))

    def test_after_midnight(self):
        rows = [cell(100, 200 + 60 * i, t) for i, t in enumerate(("23:20-23:40", "23:40-00:00", "00:00-00:20"))] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, B, C))]
        self.assertEqual(brief(self.fit(rows, event(start="22:30")))[0], [(1400, 1420, A), (1420, 1440, B), (1440, 1460, C)])

    def test_another_shows_poster_is_left_alone(self):
        other = self.grid(-45, names=("Alpha9", "BetaQQ", "Gamma7", "Delta5"))
        self.assertEqual(self.fit(other), [])
        same_group_everywhere = self.grid(-45, names=("META", "META", "META", "META"))
        self.assertEqual(self.fit(same_group_everywhere, groups=["META"]), [])

    def test_wrong_day_or_wrong_hour(self):
        rows = [cell(400, 40, "2026.12.27")] + [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-17:{20 * i + 15:02d}") for i in range(3)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, "别的团", "又一个团"))]
        self.assertEqual(self.fit(rows, sole=False), [])
        self.assertEqual(self.fit(rows[1:], event(start="11:00")), [])

    def test_names(self):
        self.assertEqual(tt.match("SeaFoan", [A, B]), B)
        self.assertEqual(tt.match("LAMENTiS", ["LAMENTIS"]), "LAMENTIS")
        self.assertIsNone(tt.match("Wandora", ["PANDORA"], True))
        self.assertIsNone(tt.match("Wandora", ["And"]))
        self.assertIsNone(tt.match("箱箱Hako生日SP", ["Hako"]))
        self.assertTrue(tt.is_rest("换气&再入场") and tt.is_rest("大合影") and not tt.is_rest("终焉蓝星"))


class Shelf(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.store = Store(self.dir / "r.db")
        self.a, self.b, self.c = (PID.format(i) for i in "123")
        self.events = [event(sources=[{"kind": "场地", "url": "u2", "pics": [self.c]}, {"kind": "主催", "url": "u1", "pics": [self.a, self.b]}])]
        self.store.events = lambda *a, **k: self.events
        self.shelf = Pics(self.store, self.dir / "pics", ["广州"])
        self.got = []
        patch = mock.patch.object(pics.sources, "http", side_effect=self.http)
        patch.start()
        self.addCleanup(patch.stop)

    def http(self, url, headers=None, timeout=0):
        self.got.append(url)
        return SimpleNamespace(headers={"Content-Type": "image/jpeg"}), b"x" * 900

    def learn(self, pid, rows, size=(1000, 1500)):
        self.store.meta(f"pic:{pid}", json.dumps(pics.digest(rows, size)))

    def table(self, date="2026.12.26"):
        return [cell(400, 40, date)] + [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-17:{20 * i + 15:02d}") for i in range(3)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, B, C))]

    def test_the_organizers_poster_comes_first(self):
        self.assertEqual(pics.of(self.events[0]), [self.a, self.b, self.c])
        self.assertEqual(pics.cover(self.events[0], self.store), self.a)
        self.learn(self.a, self.table())  # 时间表不当封面
        self.assertEqual(pics.cover(self.events[0], self.store), self.b)
        self.learn(self.b, [cell(10, 10, "2026.12.27")])  # 别的日子
        self.assertEqual(pics.cover(self.events[0], self.store), self.c)

    def test_odd_picture_names_are_ignored(self):
        self.assertEqual(pics.of(event(sources=[{"kind": "主催", "pics": ["../../etc/passwd", "a b", self.a]}])), [self.a])

    def test_covers_are_fetched_once(self):
        self.assertEqual((self.shelf.covers(), self.shelf.covers()), (1, 0))
        self.assertEqual(self.got, [f"https://wx1.sinaimg.cn/orj360/{self.a}.jpg"])

    def test_dress_and_tidy(self):
        self.shelf.covers()
        self.learn(self.b, self.table())
        self.events[0]["start"] = None
        got = self.shelf.dress(self.events[0], self.events, [A, B, C])
        self.assertEqual((got["pic"], got["start"], got["last"], len(got["tt"][0]["rows"])), (self.a, "17:00", 1075, 3))
        self.assertNotIn("big", got)
        (self.shelf.dir / "old123.jpg").write_bytes(b"x")
        self.store.meta("pic:old123", "{}")
        self.shelf.tidy()
        self.assertEqual([f.name for f in self.shelf.dir.iterdir()], [f"{self.a}.jpg"])
        self.assertEqual(self.store.meta_keys("pic"), [f"pic:{self.b}"])

    def test_the_same_table_twice_is_one_table(self):
        self.learn(self.a, self.table())
        self.learn(self.b, self.table())
        self.assertEqual(len(pics.timetable(self.events[0], self.store, self.events, [])), 1)

    def test_reading_carries_no_secrets_and_gives_up_after_three_tries(self):
        seen = []

        def run(cmd, **kw):
            seen.append(kw["env"])
            out = []
            for f in Path(cmd[-1]).glob("*.jpg"):
                (f.with_suffix(".webp")).write_bytes(b"w")
                out.append(json.dumps({"pid": f.stem, "size": [1000, 1500], "rows": self.table()}))
            return SimpleNamespace(returncode=0, stdout="\n".join(out), stderr="")
        with mock.patch.dict("os.environ", {"WEIBO_COOKIE": "secret", "BARK": "secret"}), mock.patch.object(pics.subprocess, "run", side_effect=run):
            self.assertEqual(self.shelf.read("py", 60), 3)
        self.assertEqual(set(seen[0]), {"PATH", "HOME", "PYTHONIOENCODING"})
        self.assertEqual(self.shelf.unread(), [])
        self.store.drop_meta([f"pic:{self.a}"])
        with mock.patch.object(self.shelf, "_get", return_value=None):  # 网络不通，不算图的错
            for _ in range(5):
                self.shelf.read("py", 60)
        self.assertEqual(self.shelf.unread(), [self.a])
        with mock.patch.object(self.shelf, "_get", return_value=False):
            for _ in range(5):
                self.shelf.read("py", 60)
        self.assertEqual(self.shelf.unread(), [])
        self.assertNotEqual(pics.cover(self.events[0], self.store), self.a)

    def test_one_picture_that_crashes_the_reader_does_not_block_the_rest(self):
        def run(cmd, **kw):
            files = sorted(Path(cmd[-1]).glob("*.jpg"))
            out = []
            for f in files:
                if f.stem == self.b:
                    return SimpleNamespace(returncode=-11, stdout="\n".join(out), stderr="")
                f.with_suffix(".webp").write_bytes(b"w")
                out.append(json.dumps({"pid": f.stem, "size": [1000, 1500], "rows": []}))
            return SimpleNamespace(returncode=0, stdout="\n".join(out), stderr="")
        with mock.patch.object(pics.subprocess, "run", side_effect=run), self.assertLogs("radar", "WARNING"):
            for _ in range(6):
                self.shelf.read("py", 60)
        self.assertTrue(pics.notes(self.store, self.a) and pics.notes(self.store, self.c))
        self.assertEqual(self.shelf.unread(), [])


class OldShows(unittest.TestCase):
    """改版以前收的场次，海报从哪补。"""
    def setUp(self):
        self.e = engine()
        self.e.store.upsert({**self.show("2099-01-02", "上海")}, self.src("主催", "11/AAA"))
        self.e.store.upsert({**self.show("2099-01-03", "广州")}, self.src("主催", "22/BBB"))
        self.e.cfg["push"]["cities"] = ["广州"]

    @staticmethod
    def show(date, city):
        return {"title": f"{city}某场", "day": None, "date": date, "city": city, "start": "13:00", "open": None, "venue": None, "prices": [], "lineup": [], "tags": []}

    @staticmethod
    def src(kind, tail):
        return {"kind": kind, "author": tail, "url": f"https://weibo.com/{tail}", "at": "", "delay": 0}

    def pics(self):
        return [s.get("pics") for x in self.e.store.events() for s in x["sources"]]

    def test_seen_posts_still_hand_over_their_pictures(self):
        old = post(id="wb:9", uid="22", url="https://weibo.com/22/BBB", pics=["p1", "p2"])
        self.e.store.is_new("wb:9")
        self.assertEqual([s["url"][-3:] for _, s in self.e.no_pics()], ["BBB", "AAA"])
        self.e._take_posts(None, [old], "uid:22", self.e.role_of)
        self.assertEqual(self.pics(), [None, ["p1", "p2"]])
        self.e.keep_pics([{**old, "pics": []}])  # 列表里没带图，不把已有的抹掉
        self.assertEqual(self.pics(), [None, ["p1", "p2"]])
        self.assertEqual(self.e.sent, [])

    def test_ask_once_then_leave_it(self):
        wb = mock.Mock()
        wb.original.return_value = None
        with mock.patch("radar.engine.time.sleep"):
            self.e.ask_pics(wb, "https://weibo.com/11/AAA")
            self.assertEqual(self.pics(), [[], None])
            wb.original.side_effect = OSError("x")
            for _ in range(3):
                self.assertRaises(OSError, self.e.ask_pics, wb, "https://weibo.com/22/BBB")
            self.e.ask_pics(wb, "https://weibo.com/22/BBB")
        self.assertEqual(self.e.no_pics(), [])


if __name__ == "__main__":
    unittest.main()
