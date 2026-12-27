import datetime as dt
import json
import unittest
from pathlib import Path
from unittest import mock

from radar import sources
from radar.cast import HEXES, Cast, _has, colour, finish, roster, seats, shades, split, sides
from radar.store import Store, now
from radar.who import Homes


def user(uid, name, why="", bio="", fans="2000", **o):
    return {"uid": str(uid), "name": name, "fans": fans, "why": why, "bio": bio, "sex": "f", "face": f"p{uid}", **o}


def her(u, n, r="", c="", a=""):
    return {"u": str(u), "a": a or f"{n}{r}_甲团Alpha", "n": n, "r": r, "c": c, "p": f"p{u}"}


CREW = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝"), her(3, "云羽", "Kumoha", "粉"), her(4, "可可", "Koko", "黄")]
AT = dt.datetime(2026, 12, 25, 20)


def who(text, crew=CREW, names=("甲团Alpha",)):
    n = {m["u"]: m["n"] for m in crew}
    return {d: {k: [n[u] for u in v] if k in "hxq" else v for k, v in finish(g, crew).items()} for d, g in seats(text, AT, crew, list(names)).items()}


class Roster(unittest.TestCase):
    def test_members_by_account_and_badge(self):
        got = roster(["甲团Alpha"], [
            user(1, "莫莫Momo_甲团Alpha", "甲团Alpha女子偶像团体成员", "担当色：红"), user(2, "触碰甲团的Ruri", "甲团Alpha偶像团体成员"),
            user(3, "云羽Kumoha-Alpha", bio="甲团Alpha 粉色担当"), user(4, "甲团Alpha_Official", "甲团Alpha偶像团体"), user(5, "可可_甲团Alpha", "甲团Alpha偶像团体成员", "已毕业"),
            user(6, "甲团的饭", bio="看甲团"), user(7, "甲团Alpha", "偶像团体")], own="7")
        self.assertEqual([(m["n"], m["r"], m["c"], m["p"]) for m in got], [("莫莫", "Momo", "红", "p1"), ("Ruri", "", "", "p2"), ("云羽", "Kumoha", "粉", "p3")])

    def test_a_short_team_name_inside_a_word(self):
        self.assertEqual([_has("rever", x) for x in ("夏夏_forever", "昭昭_Rever", "昭昭Rever", "reverse")], [False, True, True, False])
        self.assertEqual(split("千璃Cheri-G-FO4CE", sides("G-FO4CE")), ("千璃Cheri", "G-FO4CE"))
        self.assertEqual(split("YUMEDOLL-芽依", sides("YUMEDOLL")), ("芽依", "YUMEDOLL"))


class Colour(unittest.TestCase):
    def test_words(self):
        for s, c in (("担当色:天蓝", "水"), ("应援色 薄荷绿", "绿"), ("恋时青空的橙色担当", "橙"), ("担当色：紫", "紫"), ("喜欢红色的花", "")):
            self.assertEqual(colour(s), c, s)

    def test_hearts_in_front_of_accounts(self):
        crew = [her(1, "莫莫"), her(2, "琉璃")]
        p = {"text": "❤️@莫莫_甲团Alpha 💙@琉璃_甲团Alpha", "uid": "9", "mentions": []}
        self.assertEqual({(a, c) for a, c, _ in shades(p, crew, "7")}, {("莫莫_甲团Alpha", "红"), ("琉璃_甲团Alpha", "蓝")})


class Attendance(unittest.TestCase):
    def test_everyone(self):
        self.assertEqual(who("日期:12.26 19:55-20:15\n出席:全员\n演出服装:纯白"), {"2026-12-26": {"h": ["莫莫", "琉璃", "云羽", "可可"], "w": "纯白"}})

    def test_names_differ_by_day(self):
        got = who("12.26(六) 场地一\n出席成员：莫莫、Ruri\n\n12.27(日) 场地二\n出席成员：莫莫、琉璃、云羽、Kiku")
        self.assertEqual((got["2026-12-26"]["h"], got["2026-12-27"]["h"], got["2026-12-27"]["p"]), (["莫莫", "琉璃"], ["莫莫", "琉璃", "云羽"], ["Kiku"]))

    def test_hearts_and_a_flying_guest(self):
        got = who("🎶12.27(日):场地\n演出时间:17:40-18:00\n出席成员:❤️💙💛飞行成员@忧郁的俊狐 \n舞台服装:白帆午后")["2026-12-27"]
        self.assertEqual((got["h"], got["g"], got["w"]), (["莫莫", "琉璃", "可可"], ["忧郁的俊狐"], "白帆午后"))
        self.assertEqual(who("12.27\n出席成员:莫莫 琉璃 粥舟(飞行)")["2026-12-27"], {"h": ["莫莫", "琉璃"], "g": ["粥舟"]})

    def test_absent(self):
        got = who("12.27 演出\n出席成员：全员\n缺席成员：可可")["2026-12-27"]
        self.assertEqual((got["h"], got["x"]), (["莫莫", "琉璃", "云羽"], ["可可"]))

    def test_the_last_heart_tells_her_colour(self):
        crew = [*CREW[:3], her(4, "可可")]
        got = who("12.27\n出席成员:❤️💙🩷💜", crew)["2026-12-27"]
        self.assertEqual((got["h"], got["hue"]), (["莫莫", "琉璃", "云羽", "可可"], {"4": "紫"}))

    def test_a_time_is_not_a_day(self):
        self.assertEqual(list(who("时间:12.26\n演出:19:30~19:50\n出席:全员")), ["2026-12-26"])


class Keeping(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.homes = Homes(self.store)
        self.cast = Cast(self.store, mock.Mock(of=lambda n: {"甲团Alpha": "7", "乙团": "8"}.get(n)), Path("nowhere"))
        self.cast.keep("7", CREW)
        day = (now().date() + dt.timedelta(days=1)).isoformat()
        self.day = day
        self.cast.plan([{"id": 1, "date": day, "start": "13:00", "city": "广州", "lineup": ["甲团Alpha", "乙团"]}], {"广州"})

    def post(self, text, **o):
        return {"id": "1", "uid": "7", "author": "甲团Alpha_Official", "text": text, "at": now(), "url": "https://weibo.com/7/a", "mentions": [], "long": False, **o}

    def md(self):
        return f"{int(self.day[5:7])}.{int(self.day[8:])}"

    def test_official_post_reaches_the_page(self):
        self.assertEqual(self.cast.hear(self.post(f"{self.md()} 演出\n出席成员：莫莫、琉璃\n飞行嘉宾：@小夜Yoru_乙团")), 1)
        self.cast._save("face:小夜yoru乙团", {}), self.cast.keep("8", [her(11, "小夜", "Yoru", "紫", "小夜Yoru_乙团"), her(12, "小昼", a="小昼_乙团")])
        got = self.cast.tell({"甲团Alpha": "7", "乙团": "8"})
        s = got["7"]["s"][self.day]
        self.assertEqual((s["h"], s["g"], s["k"]), ([0, 1], [["11", "小夜", "Yoru", "紫", "p11", "乙团"]], "https://weibo.com/7/a"))
        self.assertEqual(got["7"]["m"][0], ["1", "莫莫", "Momo", "红", "p1"])
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"}, lambda p: False)["7"]["m"][0][4], 0)

    def test_a_newer_post_wins_and_a_repost_is_ignored(self):
        self.cast.hear(self.post(f"{self.md()}\n出席成员：莫莫"))
        self.cast.hear(self.post(f"{self.md()}\n出席成员：全员", at=now() - dt.timedelta(days=2)))
        self.cast.hear(self.post(f"{self.md()}\n出席成员：全员", via="某人"))
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["h"], [0])

    def test_someone_falls_ill_after_the_list_is_out(self):
        full, sick = self.post(f"{self.md()}\n出席成员：莫莫、琉璃、云羽\n飞行嘉宾：粥舟\n演出服装：私服"), f"{self.md()} 琉璃因身体不适无法出席"
        later = {"via": "甲团Alpha_Official", "said": {"author": "甲团Alpha_Official", "text": sick, "at": now() + dt.timedelta(minutes=5), "url": "https://weibo.com/7/b"}}
        want = {"h": [0, 2], "x": [1], "g": [["", "粥舟", "", "", 0, ""]], "w": "私服", "k": "https://weibo.com/7/a"}
        for order in ((full, {**full, **later}), ({**full, **later}, full)):  # 先看到哪条都一样
            self.cast._save("seat:7", {})
            for p in (*order, *order):
                self.cast.hear(p)
            self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day], want)
        self.cast._save("seat:7", {})
        self.cast.hear({**full, **later, "said": {**later["said"], "text": "琉璃因身体不适将缺席本次演出"}})  # 没写日期，说的是原帖那天
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["x"], [1])
        self.assertEqual(self.cast.hear({**full, **later, "said": {**later["said"], "author": "路人"}}), 0)

    def test_jobs_take_turns(self):
        self.assertEqual(self.cast.due()[:2], [("seat", "7"), ("crew", "8")])
        wb = mock.Mock()
        wb.timeline.return_value = [self.post(f"演出情报 {self.md()}\n出席成员：全员")]
        self.assertEqual(self.cast.do(wb, "seat", "7"), 1)
        self.assertNotIn(("seat", "7"), self.cast.due())

    def test_a_guest_by_an_odd_account_name(self):
        wb = mock.Mock()
        wb.users.return_value = [user(21, "忧郁的俊狐", "乙团女子偶像团体成员", "已毕业")]
        self.assertEqual(self.cast.do(wb, "face", "7|忧郁的俊狐"), 1)
        self.assertEqual({k: self.cast.face("忧郁的俊狐")[k] for k in "unt"}, {"u": "21", "n": "忧郁的俊狐", "t": "乙团"})

    def test_locked_home_falls_back_to_search(self):
        wb = mock.Mock()
        wb.timeline.side_effect = sources.Locked("需要登录")
        wb.search.return_value = [self.post(f"演出情报 {self.md()}\n出席成员：全员"), self.post("别人写的", uid="99")]
        self.assertEqual(self.cast.do(wb, "seat", "7"), 1)

    def test_the_book_is_well_formed(self):
        book = json.loads(Path(sources.__file__).with_name("cast.json").read_text("utf-8"))
        for h, crew in book.items():
            self.assertTrue(h.isdigit() and len(crew) > 1)
            for m in crew:
                self.assertTrue(m[0].isdigit() and m[1] and m[2] and (not m[4] or m[4] in HEXES) and m[5], m)
