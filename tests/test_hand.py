import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radar import cloud, hand, sources
from radar.engine import Engine
from radar.parser import _blank
from radar.pics import READER
from radar.store import Store, now
from tests.test_engine import DAY, engine, post

D = DAY.isoformat()
NEXT = (DAY + dt.timedelta(days=1)).isoformat()
LATER = (DAY + dt.timedelta(days=3)).isoformat()
WEEK = (DAY + dt.timedelta(days=7)).isoformat()


def src(author="甲主催", kind="主催", url="https://weibo.com/1111111111/a", **kw):
    return {"kind": kind, "author": author, "url": url, "at": now().isoformat(), "delay": 0, **kw}


def show(title, **kw):
    return _blank(title=title, date=D, city="广州", **kw)


def poster(day=D, start="13:00", hall="甲剧场", n="a", edit=0, title="霜降之夜", author="甲主催", lineup=("KiraNeko", "StarFairy", "Lunaria"), head="【演出情报】"):
    """一条写全了的官宣。n：第几条微博；edit：编辑过几次。"""
    text = "\n".join([head, f"「{title}」", f"日期：{dt.date.fromisoformat(day):%Y年%m月%d日}", *([f"开演 {start}"] if start else []), f"地点：广州 {hall}", *(["出演：", *lineup] if lineup else []), "票价：预售80元"])
    return post(text, author, url=f"https://weibo.com/1/{n}", id=f"wb:{n}:{edit}", mentions=[])


def listing(day=D, start="19:00", hall="乙剧场", n=12345):
    """秀动上架的一场。"""
    return {"id": f"ss:{n}", "url": f"https://www.showstart.com/event/{n}", "title": "霜降之夜", "date": day, "start": start, "city": "广州", "venue": hall, "price": 80, "lineup": ["KiraNeko", "StarFairy", "Lunaria"]}


class Lines(unittest.TestCase):
    """一行一行怎么读。"""

    def one(self, text):
        lines, names, bad = hand.read(text)
        self.assertEqual((names, bad), ([], []))
        return lines[0]

    def test_the_file_in_the_repo_is_all_notes(self):
        self.assertEqual(hand.read(hand.FILE.read_text("utf-8")), ([], [], []))

    def test_the_examples_in_the_file_all_work(self):
        text = "\n".join(l[4:] for l in hand.FILE.read_text("utf-8").splitlines() if l.startswith("#   ") and l[4] in "删改补屏")
        lines, names, bad = hand.read(text)
        self.assertEqual((sorted({l["do"] for l in lines}), len(lines), len(names), bad), (["删", "改", "补"], 5, 1, []))

    def test_four_kinds(self):
        self.assertEqual({k: self.one("删 2027-01-02 某某演出")[k] for k in ("do", "date", "word")}, {"do": "删", "date": "2027-01-02", "word": "某某演出"})
        self.assertEqual(self.one("改 2027-01-02 某 某 演出 时间=19:00 场地=某 某剧场(B1) 名字=New Live: Vol.2 日期=2027-01-05")["new"],
                         {"start": "19:00", "venue": "某 某剧场(B1)", "title": "New Live: Vol.2", "date": "2027-01-05"})
        x = self.one("补 2027-03-06 名字=某某祭 城市=广州 场地=某某剧场 时间=19:00 阵容=甲团、乙团")
        self.assertEqual((x["date"], x["new"]), ("2027-03-06", {"title": "某某祭", "city": "广州", "venue": "某某剧场", "start": "19:00", "lineup": ["甲团", "乙团"]}))
        self.assertEqual(hand.read("屏蔽 某某团\n屏蔽：https://weibo.com/u/7962270057")[1], [(1, "某某团"), (2, "https://weibo.com/u/7962270057")])

    def test_typed_on_any_keyboard(self):
        want = {"start": "09:30", "venue": "某某剧场"}
        for s in ("改 2027-01-02 某某演出 时间=9:30 场地=某某剧场", "改　2027－01－02　某某演出　时间：9：30　场地：某某剧场", "\ufeff改 2027/1/2 某某演出 时间＝9.30，场地＝某某剧场",
                  "改：2027年1月2日 某某演出 时间=0930 场地=某某剧场", "修改2027.1.2 某某演出 時間=930 場地=某某剧场"):
            x = self.one(s)
            self.assertEqual((x["date"], x["word"], x["new"]), ("2027-01-02", "某某演出", want), s)
        self.assertEqual(self.one("改 2027-01-02 某某演出 时间=19:00  # 主催改的")["new"], {"start": "19:00"})

    def test_dates_the_way_people_write_them(self):
        """不写年份、写成「号」、带着周几、写在名字后面，都认。"""
        with mock.patch.object(hand, "today", lambda: dt.date(2026, 12, 28)):
            for s, day, word in (("删 1月2日 某祭", "2027-01-02", "某祭"), ("删 1月2号周六 某祭", "2027-01-02", "某祭"), ("删 1-2 某祭", "2027-01-02", "某祭"), ("删 1.2（周六）某祭", "2027-01-02", "某祭"), ("删 1月2日某祭", "2027-01-02", "某祭"),
                                 ("删 2027年1月2号 星期六 某祭", "2027-01-02", "某祭"), ("删 某祭 2027-01-02", "2027-01-02", "某祭"), ("删 某祭（1月2日）", "2027-01-02", "某祭"), ("删 1月2日 周日偶像祭", "2027-01-02", "周日偶像祭"),
                                 ("删 12月20日 某祭", "2026-12-20", "某祭"), ("删 11月20日 某祭", "2027-11-20", "某祭"), ("删 2月29日 某祭", "2028-02-29", "某祭"),
                                 ("删 1/24の人生 2027-01-02", "2027-01-02", "1/24の人生"), ("删 2.5次元祭 1月3日", "2027-01-03", "2.5次元祭"), ("删 2027-01-02 1.2 某祭", "2027-01-02", "1.2 某祭")):  # 名字里像日期的不算
                x = self.one(s)
                self.assertEqual((x["date"], x["word"]), (day, word), s)
            self.assertEqual(self.one("改 某祭 1月2日 时间=19:00 日期=1/5 周二")["new"], {"start": "19:00", "date": "2027-01-05"})
            self.assertEqual({k: v for k, v in self.one("补 名字=某祭 城市=广州 日期=1月5日").items() if k in ("date", "word", "new")}, {"date": "2027-01-05", "word": "某祭", "new": {"title": "某祭", "city": "广州"}})
            for s in ("删 某祭", "删 2027-02-30 某祭", "删 13-02 某祭", "补 名字=某祭 城市=广州"):
                self.assertIn("日期要写成", hand.read(s)[2][0][1], s)

    def test_a_mark_left_in_front(self):
        """照着例子改好了，忘了去掉前面的 #：说一声。说明和例子不算。"""
        for s in ("# 删 2027-01-02 甲之祭", "#   改 1月2日 甲之祭 时间=19:00", "＃屏蔽 甲团", "#删2027-01-02 甲之祭", "# 補 2027-01-02 名字=甲之祭 城市=广州"):
            lines, names, ((n, why),) = hand.read(f"\n{s}")
            self.assertEqual((lines, names, n, why.startswith("前面多了 #")), ([], [], 2, True), s)
        self.assertEqual(hand.read("# 删掉一场\n# 改 一下格式\n# 屏蔽一个账号\n#   屏蔽 某某团\n#\n# 补一场 2027-01-02 的"), ([], [], []))

    def test_a_line_that_makes_no_sense_is_skipped(self):
        lines, names, bad = hand.read("删 2027-01-02 某某演出\n把它删了\n改 2027-01-02 某某演出\n改 2027-13-02 某某 时间=19:00\n改 2027-01-02 某某 时间=晚上\n改 2027-01-02 某某 票价=100\n补 2027-01-02 名字=某某祭\n补 2027-01-02 名字=某某祭 城市=火星\n屏蔽\n屏蔽 某某团")
        self.assertEqual((len(lines), names, [n for n, _ in bad]), (1, [(10, "某某团")], [2, 3, 4, 5, 6, 7, 8, 9]))
        self.assertTrue(all(s.startswith("看不懂：") for _, s in bad))
        self.assertIn("时间要写成 19:00", bad[3][1])
        self.assertIn("票价", bad[4][1])

    def test_clock(self):
        for given, want in (("9:30", "09:30"), ("19.30", "19:30"), ("19：00", "19:00"), ("1930", "19:30"), ("930", "09:30"), ("24:20", "24:20"), ("09:30", "09:30"),
                            ("晚上", None), ("19:75", None), ("31:00", None), ("", None), ("19", None), (None, None)):
            self.assertEqual(hand.clock(given), want, given)

    def test_other_encodings(self):
        text = "改 2027-01-02 某某演出 时间=19:00\n"
        for raw in (text.encode("utf-8-sig"), text.encode("gbk"), text.encode("utf-16"), text.replace("\n", "\r\n").encode()):
            with mock.patch.multiple(hand, LINES=[], NAMES=[], BLOCK=set(), BAD=[]):
                hand.load(raw)
                self.assertEqual((hand.LINES[0]["new"], hand.BAD), ({"start": "19:00"}, []))


class Hands(unittest.TestCase):
    """套到库里的场次上。"""

    def setUp(self):
        self.addCleanup(hand.load)
        self.s = Store(":memory:")

    def write(self, *lines):
        hand.load("\n".join(lines).encode())
        self.s.by_hand()

    def add(self, title, s=None, **kw):
        return self.s.upsert({**show(title), **kw}, s or src(url=f"https://weibo.com/1111111111/{abs(hash(title))}"))[2]["id"]

    def got(self, k="title", **kw):
        return [e[k] for e in self.s.events(**kw)]

    def test_delete_and_back(self):
        self.add("甲之祭")
        self.add("乙之夜")
        before = self.s.events()
        self.write(f"删 {D} 甲之祭")
        self.assertEqual((self.got(), self.s.notes), (["乙之夜"], []))
        self.assertEqual(self.s.upsert(show("甲之祭"), src(url="https://weibo.com/2/b"))[0], "same")  # 又有人发了，照样藏着
        self.assertEqual(self.got(), ["乙之夜"])
        self.write()
        self.assertEqual(self.got(), ["甲之祭", "乙之夜"])
        self.assertEqual([{k: v for k, v in e.items() if k != "sources"} for e in self.s.events()], [{**{k: v for k, v in e.items() if k != "sources"}, "updated": mock.ANY} for e in before])

    def test_change_and_back(self):
        i = self.add("甲之祭 Vol.1", start="18:00", venue="旧剧场")
        self.write(f"改 {D} 甲之祭 时间=19.30 场地=新剧场 名字=乙之祭 阵容=甲团、乙团")
        e = self.s.events()[0]
        self.assertEqual((e["title"], e["start"], e["venue"], e["lineup"]), ("乙之祭", "19:30", "新剧场", ["甲团", "乙团"]))
        self.s.patch(i, start="17:00", venue="别的剧场", ticket_url="https://www.showstart.com/event/7")  # 程序写别的照写，手写着的不动
        e = self.s.events()[0]
        self.assertEqual((e["start"], e["venue"], e["ticket_url"]), ("19:30", "新剧场", "https://www.showstart.com/event/7"))
        self.write()
        e = self.s.events()[0]
        self.assertEqual((e["title"], e["start"], e["venue"], e["lineup"], e.get("hand")), ("甲之祭 Vol.1", "18:00", "旧剧场", [], None))
        self.assertEqual(e["ticket_url"], "https://www.showstart.com/event/7")

    def test_the_post_changes_what_was_fixed(self):
        """手写改过的几项，原帖再怎么改网页上都不变，就不推变更；没改过的照推。"""
        s = src()
        self.add("甲之祭", s, start="18:00", venue="旧剧场", open="17:00")
        self.write(f"改 {D} 甲之祭 时间=19:00 场地=新剧场")
        self.assertEqual(self.s.upsert(show("甲之祭", start="17:30", venue="别的剧场", open="17:00"), s)[:2], ("same", []))
        got = self.s.upsert(show("甲之祭", start="17:30", venue="别的剧场", open="16:30"), s)
        self.assertEqual((got[:2], got[2]["start"], got[2]["venue"]), (("updated", ["入场时间：17:00 → 16:30"]), "19:00", "新剧场"))
        self.write()
        self.assertEqual((self.got("start"), self.got("venue")), (["17:30"], ["别的剧场"]))  # 去掉那一行，就是原帖现在写的
        self.assertEqual(self.s.upsert(show("甲之祭", start="17:00", venue="别的剧场", open="16:30"), s)[1], ["开演时间：17:30 → 17:00"])

    def test_a_new_value_on_the_same_line(self):
        self.add("甲之祭", start="18:00")
        self.write(f"改 {D} 甲之祭 名字=乙之祭 时间=19:00")
        self.write(f"改 {D} 甲之祭 时间=20:00")
        self.assertEqual([(e["title"], e["start"]) for e in self.s.events()], [("甲之祭", "20:00")])

    def test_moved_to_another_day(self):
        s = src()
        self.add("甲之祭", s, start="18:00")
        self.write(f"改 {D} 甲之祭 日期={LATER}")
        self.assertEqual(([e["title"] for e in self.s.events(LATER)], [r["date"] for r in self.s.db.execute("SELECT date FROM events")]), (["甲之祭"], [LATER]))
        self.assertEqual(self.s.upsert(show("甲之祭", start="18:00"), s)[0], "same")  # 写着旧日子的帖子再读一遍
        self.s.upsert(show("甲之祭", start="18:00"), src("乙团", "团体", "https://weibo.com/2/b"))
        self.assertEqual([(e["date"], len(e["sources"])) for e in self.s.events()], [(LATER, 2)])
        self.assertEqual(self.s.upsert({**show("甲之祭", start="18:00"), "date": LATER}, src("丙团", "团体", "https://weibo.com/3/c"))[0], "same")  # 写着新日子的，也是它
        self.assertEqual(len(self.s.events()), 1)
        self.write(f"改 {D} 甲之祭 日期={LATER}", f"删 {LATER} 甲之祭")  # 照网站上现在的日期写
        self.assertEqual(self.got(), [])
        self.write()
        self.assertEqual(self.got("date"), [D])

    def test_moved_into_the_past(self):
        """新日期已经过去了，多半是写错了：不改，说一声。改的时候还没过的，过了以后照用。"""
        self.add("甲之祭", start="18:00")
        self.write(f"改 {D} 甲之祭 日期=2020-01-02 时间=19:00")
        self.assertEqual([(e["date"], e["start"]) for e in self.s.events()], [(D, "18:00")])
        self.assertEqual([(n, s.startswith("日期已经过去（2020-01-02）：改")) for n, s, _ in self.s.notes], [(1, True)])
        self.write(f"改 {D} 甲之祭 日期={LATER}")
        self.assertEqual((self.got("date"), self.s.notes), ([LATER], []))
        with mock.patch("radar.store.now", lambda: now() + dt.timedelta(days=40)):
            self.s.by_hand()
        self.assertEqual((self.got("date"), self.s.notes), ([LATER], []))
        self.write(f"改 {D} 甲之祭 日期=2020-01-02")  # 后来又改成过去的
        self.assertEqual((self.got("date"), len(self.s.notes)), ([D], 1))
        self.assertEqual(hand.over([{"id": 800001, **show("甲之祭"), "sources": [src()]}], self.s.used)[0]["date"], D)  # 港澳台的也不改

    def test_a_date_without_a_year_stays_put(self):
        """一直照头一次读到的那天算：日子过了，也不会变成下一年的同一天。"""
        self.add("甲之祭")
        self.write(line := f"删 {DAY.month}月{DAY.day}日 甲之祭")
        self.assertEqual((self.got(), self.s.notes), ([], []))
        with mock.patch.object(hand, "today", lambda: DAY + dt.timedelta(days=90)):
            self.write(line)
            self.assertEqual((hand.LINES[0]["date"], self.got(), self.s.notes), (D, [], []))
            self.write(line + " ")  # 前后的空格不算改过
            self.assertEqual(hand.LINES[0]["date"], D)
            self.s.meta("hand-day", "{}")
            self.write(line)
            self.assertEqual(hand.LINES[0]["date"][:4], str(DAY.year + 1))

    def test_names_as_the_page_shows_them(self):
        i = self.s.upsert({**show("广州 拼盘演出（名字待公布）", lineup=["甲团", "乙团"], venue="喜邻里"), "plan": ["甲团", "乙团"]}, src("甲团", "团体"))[2]["id"]
        for word in ("广州 拼盘演出", "广州 拼盘演出（名字待公布）", "拼盘演出(名字待公布) 粤发LIVE", "拼盘演出（名字待公布） 喜邻里"):
            self.write(f"删 {D} {word}")
            self.assertEqual((self.got(), self.s.notes), ([], []), word)
        self.write()
        self.s.patch(i, feast=["甲团 生日SP", "乙团 周年SP"])
        self.assertEqual([e["title"] for e in cloud.fold(self.s.events())], ["甲团 生日SP × 乙团 周年SP"])
        for word in ("甲团 生日SP × 乙团 周年SP", "乙团 周年SP", "拼盘演出"):
            self.write(f"删 {D} {word}")
            self.assertEqual((self.got(), self.s.notes), ([], []), word)

    def test_several_shows_match(self):
        for t, v in (("14:00", "东剧场"), ("14:30", "西剧场(二楼)"), ("18:00", "东剧场")):
            self.s.db.execute("INSERT INTO events(date,data,first_seen,updated) VALUES(?,?,?,?)", (D, json.dumps({**show("偶像之夜 in 广州", start=t, open="14:00" if t == "14:30" else None, venue=v), "sources": [src(url=t)]}), now().isoformat(), now().isoformat()))
        self.write(f"删 {D} 偶像之夜")
        self.assertEqual(len(self.s.events()), 3)
        self.assertIn("对上了 3 场", self.s.notes[0][1])
        self.assertIn("14:30 西剧场", self.s.notes[0][1])
        self.write(f"删 {D} 偶像之夜 14:00")
        self.assertEqual((self.got("start"), self.s.notes), (["14:30", "18:00"], []))
        self.write(f"删 {D} 偶像之夜 18:20")  # 网页上的时间有时照海报写，跟库里差一点
        self.assertEqual((self.got("start"), self.s.notes), (["14:00", "14:30"], []))
        self.write(f"删 {D} 偶像之夜 18:00 东剧场")
        self.assertEqual((self.got("start"), self.s.notes), (["14:00", "14:30"], []))
        self.write(f"改 {D} 偶像之夜 西剧场 时间=15:00")
        self.assertEqual((self.got("start"), self.s.notes), (["14:00", "15:00", "18:00"], []))

    def test_the_whole_name_wins_over_a_part(self):
        self.add("甲之祭")
        self.add("甲之祭 番外冬日特别公演", start="10:00")
        self.write(f"删 {D} 甲之祭")
        self.assertEqual((self.got(), self.s.notes), (["甲之祭 番外冬日特别公演"], []))

    def test_other_scripts_and_marks(self):
        self.add("夢見少年隊・ONE MAN「覚醒」")
        self.write(f"删 {D} 梦见少年队 one man 觉醒")
        self.assertEqual(self.got(), [])

    def test_not_found_and_found_later(self):
        self.write(f"改 {D} 甲之祭 时间=19:00")
        self.assertIn("没有找到这一场", self.s.notes[0][1])
        got = self.s.upsert(show("甲之祭"), src())
        self.assertEqual((got[0], got[2]["start"], self.s.notes), ("new", "19:00", []))  # 一读到就套上
        self.s.delete(got[2]["id"])
        self.s.by_hand()
        self.assertEqual(self.s.notes, [])  # 对上过的，后来没有了也不用说

    def test_add_a_show(self):
        line = f"补 {D} 名字=手写之祭 城市=广州 场地=甲剧场 时间=9:30 阵容=甲团、乙团"
        self.write(line)
        e = self.s.events()[0]
        self.assertEqual((e["title"], e["city"], e["venue"], e["start"], e["lineup"], e["told"]), ("手写之祭", "广州", "甲剧场", "09:30", ["甲团", "乙团"], True))
        self.write(line)
        self.assertEqual([x["id"] for x in self.s.events()], [e["id"]])
        self.write(line.replace("9:30", "10:00"))
        self.assertEqual([(x["id"], x["start"]) for x in self.s.events()], [(e["id"], "10:00")])
        self.write()
        self.assertEqual(self.s.events(), [])

    def test_the_real_post_takes_over_an_added_show(self):
        line = f"补 {D} 名字=手写之祭 城市=广州 时间=18:00 阵容=甲团"
        self.write(line)
        self.s.upsert(show("手写之祭 Vol.1", start="18:30", venue="甲剧场"), src())
        e, = self.s.events()
        self.assertEqual((e["title"], e["start"], e["venue"], e["lineup"]), ("手写之祭 Vol.1", "18:30", "甲剧场", ["甲团"]))
        self.write()
        e, = self.s.events()
        self.assertEqual((e["title"], e["start"], e["lineup"], [s["kind"] for s in e["sources"]]), ("手写之祭 Vol.1", "18:30", [], ["主催"]))

    def test_add_two_on_one_day(self):
        """同一天的昼夜两场，名字一样：补两行就是两场。原帖来了，各归各的。"""
        a, b = (f"补 {D} 名字=手写之祭 城市=广州 时间={t}" for t in ("14:00", "18:00"))
        self.write(a, b)
        ids = {e["start"]: e["id"] for e in self.s.events()}
        self.assertEqual(sorted(ids), ["14:00", "18:00"])
        self.write(a, b)
        self.assertEqual({e["start"]: e["id"] for e in self.s.events()}, ids)
        self.s.upsert(show("手写之祭 Vol.1", start="18:30"), src(url="https://weibo.com/1/n"))
        self.s.upsert(show("手写之祭 Vol.1", start="13:45"), src(url="https://weibo.com/1/d"))
        self.assertEqual({e["start"]: e["id"] for e in self.s.events()}, {"13:45": ids["14:00"], "18:30": ids["18:00"]})
        self.assertEqual(self.s.upsert(show("手写之祭 Vol.1", start="18:30"), src(url="https://weibo.com/1/n"))[0], "same")
        self.write()
        self.assertEqual(sorted(self.got("start")), ["13:45", "18:30"])

    def test_adding_what_is_already_there_only_fills_the_gaps(self):
        self.add("手写之祭", start="18:00")
        self.write(f"补 {D} 名字=手写之祭 城市=广州 时间=19:00 场地=甲剧场")
        self.assertEqual([(e["start"], e["venue"]) for e in self.s.events()], [("18:00", "甲剧场")])
        self.write()
        self.assertEqual([(e["start"], e["venue"]) for e in self.s.events()], [("18:00", None)])

    def test_an_added_show_in_the_past(self):
        self.write("补 2020-01-02 名字=手写之祭 城市=广州")
        self.assertEqual(self.s.events(""), [])
        self.assertIn("日期已经过去", self.s.notes[0][1])

    def test_times_written_badly_before(self):
        i = self.add("甲之祭")
        bad = {"open": "19.00", "start": "1930", "end": "晚上十点"}
        self.s.db.execute("UPDATE events SET data=json_patch(data, ?)", (json.dumps(bad),))
        self.s.by_hand()  # 每次开工都会跑
        e, = self.s.events()
        self.assertEqual((e["open"], e["start"], e["end"]), ("19:00", "19:30", None))
        self.s.patch(i, start="9:30", end="21：00")
        e, = self.s.events()
        self.assertEqual((e["start"], e["end"]), ("09:30", "21:00"))
        with mock.patch.dict("radar.store.MEND", {"Zz": {D: {"start": "18.05"}}}):
            self.assertEqual(self.s.upsert(show("乙之夜", start="7:05"), src(url="https://weibo.com/1/Zz"))[2]["start"], "18:05")

    def test_a_card_made_of_two(self):
        """两位寿星同一天同一场，网页上合成一条「甲 × 乙」：照着整条写也认得，占的位一起藏。"""
        a, b = self.add("甲团 小明 生诞"), self.add("乙团 小红 生诞")
        x = self.s.upsert({**show("广州 拼盘演出（名字待公布）", lineup=["甲团", "乙团"]), "plan": ["甲团", "乙团"]}, src("甲团", "团体", "https://weibo.com/3/c"))[2]["id"]
        self.s.patch(x, fold=[a, b], act="拼")
        line = f"{D} 甲团 小明 生诞 × 乙团 小红 生诞"
        self.write(f"删 {line}")
        self.assertEqual((self.got(), self.s.notes), ([], []))
        self.write(f"删 {D} 甲团 小明 生诞")
        self.assertEqual(self.got(), ["乙团 小红 生诞", "广州 拼盘演出（名字待公布）"])
        self.write(f"改 {line} 名字=双人生诞祭")
        self.assertEqual((self.s.notes, [e["title"] for e in cloud.fold(self.s.events())]), ([], ["双人生诞祭"]))
        self.write()
        self.assertEqual([e["title"] for e in cloud.fold(self.s.events())], ["甲团 小明 生诞 × 乙团 小红 生诞"])

    def test_two_records_become_one(self):
        a, b = self.add("甲之祭", start="18:00"), self.add("完全不同的名字", start="18:00")
        self.write(f"改 {D} 完全不同的名字 场地=甲剧场")
        at = {e["id"]: e for e in self.s.events()}
        self.s.absorb(at[a], at[b])
        self.assertEqual([(e["id"], e["venue"]) for e in self.s.events()], [(a, "甲剧场")])
        self.write()
        self.assertEqual(self.got("venue"), [None])

    def test_doors_later_than_the_new_start(self):
        """只写了开演，原来的入场比它还晚：入场空着；自己写了入场的照写，早于开演的照留。"""
        s = src()
        self.add("甲之祭", s, start="15:30", open="14:45")
        for line, want in (("时间=14:00", ("14:00", None)), ("时间=14:45", ("14:45", None)), ("时间=15:00", ("15:00", "14:45")), ("时间=14:00 入场=13:30", ("14:00", "13:30"))):
            self.write(f"改 {D} 甲之祭 {line}")
            self.assertEqual([(e["start"], e["open"]) for e in self.s.events()], [want], line)
        self.write(f"改 {D} 甲之祭 时间=14:00")
        self.assertEqual(self.s.upsert(show("甲之祭", start="15:30", open="15:00"), s)[:2], ("same", []))
        self.assertEqual(self.s.upsert(show("甲之祭", start="15:30", open="13:00"), s)[2]["open"], "13:00")
        self.write()
        self.assertEqual([(e["start"], e["open"]) for e in self.s.events()], [("15:30", "13:00")])

    def test_saved_as_a_list(self):
        """存档里只记着用着哪几行的，照样认得，从现在起记下原帖的写法。"""
        self.add("甲之祭", start="18:00")
        self.write(line := f"改 {D} 甲之祭 时间=19:00")
        x, = self.s.events()
        x["hand"]["by"] = [*x["hand"]["by"]]
        self.s.db.execute("UPDATE events SET data=?", (json.dumps(x, ensure_ascii=False),))
        self.write(line)
        x, = self.s.events()
        self.assertEqual((x["start"], [*x["hand"]["by"].values()], self.s.hand_news()), ("19:00", [{"date": D, "start": "18:00"}], []))

    def test_a_hall_written_by_hand(self):
        """香港场次的场地手写补上了，「地点在购票后以邮件通知」就去掉，别的提示留着。"""
        for hint, want in (("VIP 票 18:30 入场，普通票 19:00 入场，地点在购票后以邮件通知", "VIP 票 18:30 入场，普通票 19:00 入场"), ("地点：葵青区，活动前一天以邮件通知", None), ("学生票要带证件", "学生票要带证件")):
            far = [{"id": 800001, "title": "香港之夜", "date": D, "city": "香港", "venue": None, "start": "19:00", "ticket_hint": hint, "lineup": [], "sources": [src()]}]
            self.s.meta("hk", json.dumps({"events": far}))
            self.write(f"改 {D} 香港之夜 时间=19:30")
            self.assertEqual([e["ticket_hint"] for e in hand.over(far, self.s.used)], [hint])
            self.write(f"改 {D} 香港之夜 场地=香港剧场")
            self.assertEqual([(e["venue"], e["ticket_hint"]) for e in hand.over(far, self.s.used)], [("香港剧场", want)])

    def test_from_afar_and_moved(self):
        """港澳台那边的也一样：改了期，写的日期、时间停用，说一声；删掉的还是藏着。"""
        far = [{"id": 800001, "title": "台湾之夜", "date": D, "city": "台湾", "venue": "甲馆", "start": "18:00", "lineup": [], "sources": [src()]}]
        for line, want in ((f"改 {D} 台湾之夜 日期={NEXT} 时间=19:00", [(WEEK, "20:00")]), (f"删 {D} 台湾之夜", [])):
            self.s.meta("hub", json.dumps({"events": far}))
            self.write(line)
            self.assertEqual(self.s.hand_news(), [])
            moved = [{**far[0], "date": WEEK, "start": "20:00"}]
            self.s.meta("hub", json.dumps({"events": moved}))
            for _ in range(2):  # 每一轮都重新认一遍
                self.write(line)
                self.assertEqual([(e["date"], e["start"]) for e in hand.over(moved, self.s.used)], want)
                self.assertEqual((self.s.notes, [(n, WEEK in s) for n, s, _ in self.s.hand_news()]), ([], [(1, True)] * len(want)))

    def test_from_afar(self):
        far = [{"id": 800001, "title": "台湾之夜", "date": D, "city": "台湾", "venue": "甲馆", "start": "18:00", "lineup": [], "sources": [src()]}]
        self.s.meta("hub", json.dumps({"events": far}))
        self.write(f"改 {D} 台湾之夜 时间=19:00")
        self.assertEqual(self.s.notes, [])
        self.assertEqual([e["start"] for e in hand.over(far, self.s.used)], ["19:00"])
        self.write(f"删 {D} 台湾之夜")
        self.assertEqual(hand.over(far, self.s.used), [])
        self.add("台湾之夜 甲馆场")
        self.write(f"删 {D} 台湾之夜 甲馆场")  # 用在这边的，那边不动
        self.assertEqual(len(hand.over(far, self.s.used)), 1)


class Block(unittest.TestCase):
    def setUp(self):
        self.addCleanup(hand.load)

    def store(self, *lines):
        hand.load("\n".join(lines).encode())
        return Store(":memory:")

    def test_its_own_shows_go_and_the_shared_ones_stay(self):
        s = self.store("屏蔽 被屏蔽团")
        us, them = src("被屏蔽团_official", "团体", "https://weibo.com/2222222222/a"), src(url="https://weibo.com/1111111111/b")
        many = ["甲团", "乙团", "丙团", "被屏蔽团"]
        rows = [("被屏蔽团 专场", us, ["被屏蔽团"], False), ("被屏蔽团 2周年", them, [], False), ("冬日拼盘", them, many, True), ("春日拼盘", us, many, True), ("秋日公演", us, [], False),
                ("双团之夜", us, ["甲团", "被屏蔽团"], True), ("她办的拼盘", {**us, "kind": "主催"}, many[:3], False)]
        for n, (title, who, lineup, _) in enumerate(rows):
            s.upsert({**show(title, lineup=lineup), "date": (DAY + dt.timedelta(days=n)).isoformat()}, {**who, "url": f"{who['url']}{n}"})
        self.assertEqual([e["title"] for e in s.events()], [t for t, _, _, stay in rows if stay])
        for e in map(hand.bare, s.events()):
            self.assertEqual(e["lineup"], ["甲团"] if e["title"] == "双团之夜" else many[:3])
            self.assertTrue(e["sources"])  # 网页要有一个来源
            self.assertNotIn("被屏蔽团", json.dumps(e, ensure_ascii=False))
        hand.load(b"")
        s.by_hand()
        self.assertEqual([e["title"] for e in s.events()], [t for t, *_ in rows])
        self.assertIn("被屏蔽团", s.events()[2]["lineup"])

    def test_a_common_word_in_the_name(self):
        """屏蔽 ECHO：「偶像回响Idol Echo Live」是别家办的，留着；名字写在最前面的、写着是它的周年专场的，才是它自己的。"""
        rows = [("偶像回响Idol Echo Live Vol.39 林林生诞", True), ("冬日 Echo 祭", True), ("ECHO 3rd Live", False), ("某剧场 ECHO 2周年", False), ("冬日祭 Echo Oneman Live", False)]
        s = Store(":memory:")
        s.upsert({**show("春日拼盘", lineup=["甲团", "乙团", "ECHO"]), "date": WEEK}, src(url="https://weibo.com/1111111111/9"))
        for n, (title, _) in enumerate(rows):
            s.upsert({**show(title), "date": (DAY + dt.timedelta(days=n)).isoformat()}, src(url=f"https://weibo.com/1111111111/{n}"))
        hand.load("屏蔽 ECHO".encode())
        s.by_hand()
        self.assertEqual([e["title"] for e in s.events()], [t for t, stay in rows if stay] + ["春日拼盘"])
        s.upsert({**show("Idol Echo Live Vol.42"), "date": LATER}, src("ECHO_official", "主催", "https://weibo.com/2222222222/a"))  # 它自己办的
        self.assertNotIn("Idol Echo Live Vol.42", [e["title"] for e in s.events()])

    def test_two_on_the_bill(self):
        """只有它自己在说的双人专场，演出名里跟别家并排写着，也是它自己的；只是来演的、别家也在说的，留着。"""
        us, them = src("被屏蔽团_official", "团体", "https://weibo.com/2222222222/a"), src(url="https://weibo.com/1111111111/b")
        rows = [("下次见 被屏蔽团&甲团 跨年twoman live", us, False), ("冬夜 甲团 × 被屏蔽团", us, False), ("甲团×乙团 冬日祭", us, True), ("下次见 被屏蔽团&甲团 白昼场", them, True)]
        s = self.store("屏蔽 被屏蔽团")
        for n, (title, who, _) in enumerate(rows):
            s.upsert({**show(title, lineup=["甲团", "被屏蔽团"]), "date": (DAY + dt.timedelta(days=n)).isoformat()}, {**who, "url": f"{who['url']}{n}"})
        self.assertEqual([e["title"] for e in s.events()], [t for t, _, stay in rows if stay])
        s = self.store("屏蔽 被屏蔽团")  # 只是去当嘉宾、去参加的拼盘，整场留着，去掉它的名字
        for n, (title, lineup, hosts) in enumerate((("莉莉生诞祭 嘉宾 被屏蔽团&甲团", ["乙团", "被屏蔽团", "甲团"], []), ("霜降之夜 Vol.3 被屏蔽团 & more", ["被屏蔽团", "甲团", "乙团", "丙团"], []), ("霜降之夜 被屏蔽团×甲团", ["被屏蔽团", "甲团"], ["丁事务所"]))):
            s.upsert({**show(title, lineup=lineup), "hosts": hosts, "date": (DAY + dt.timedelta(days=n)).isoformat()}, {**us, "url": f"{us['url']}{n}"})
        self.assertEqual([hand.bare(e)["lineup"] for e in s.events()], [["乙团", "甲团"], ["甲团", "乙团", "丙团"], ["甲团"]])
        s = self.store("屏蔽 ECHO")
        s.upsert(show("偶像回响 Idol Echo Live × 冬日祭", lineup=["甲团", "ECHO"]), src("ECHO_official", "团体", "https://weibo.com/2222222222/a"))
        self.assertEqual(len(s.events()), 1)

    def test_the_way_it_is_written(self):
        hand.load("屏蔽 夢見Band-X".encode())
        for n in ("梦见band x", "夢見BAND·X", "夢見Band-X_official", "小明_梦见BandX"):
            self.assertTrue(hand.blocked(n), n)
        for n in ("梦见", "Band", "别的团", "", None):
            self.assertFalse(hand.blocked(n), n)

    def test_by_home_page(self):
        name, uid = next((n, u) for n, u in json.loads((hand.HERE / "homes.json").read_text("utf-8")).items() if u.isdigit())
        hand.load(f"屏蔽 https://weibo.com/u/{uid}".encode())
        self.assertTrue(hand.blocked(name))
        self.assertTrue(hand.blocked("随便什么", f"https://weibo.com/{uid}/abc"))
        self.assertFalse(hand.blocked("随便什么", "https://weibo.com/1/abc"))

    def test_timetable_and_push(self):
        hand.load("屏蔽 被屏蔽团".encode())
        e = {**show("冬日拼盘", lineup=["甲团", "被屏蔽团"]), "sources": [src("被屏蔽团", "团体", "u"), src(url="v")], "tt": [{"rows": [{"n": "甲团"}, {"n": "被屏蔽团"}, {"n": "甲团 × 被屏蔽团"}, {"n": "被屏蔽团:小明SP"}]}]}
        self.assertEqual(([r["n"] for r in hand.bare(e)["tt"][0]["rows"]], [s["url"] for s in hand.bare(e)["sources"]]), (["甲团", "甲团"], ["v"]))
        title, body, url = engine().message("new", [], {**e, "id": 1}, e["sources"][0])[:3]
        self.assertNotIn("被屏蔽团", f"{title}{body}")
        self.assertEqual(url, "v")

    def test_a_name_never_seen(self):
        hand.load("屏蔽 写错字的团\n屏蔽 甲团".encode())
        self.assertEqual([(n, k) for n, _, k in hand.strange({hand.plain("甲团")})], [(1, "写错字的团")])

    def test_a_name_never_seen_does_nothing_yet(self):
        """写错成「偶像祭典」这样的字，不会藏掉一大片；真有这个名字，见到了就照办。"""
        e = engine()
        s = e.store
        for n, t in enumerate(("偶像祭典 冬", "偶像祭典 春", "别的公演")):
            s.upsert({**show(t), "date": (DAY + dt.timedelta(days=n)).isoformat()}, src(url=f"https://weibo.com/1111111111/{n}"))
        hand.load("屏蔽 偶像祭典".encode())
        s.by_hand()
        self.assertEqual(len(s.events()), 3)
        (_, why, _), = e.hand_notes()
        self.assertIn("没有见过「偶像祭典」，先没有套用", why)
        s.upsert({**show("春日拼盘", lineup=["甲团", "乙团", "偶像祭典"]), "date": (DAY + dt.timedelta(days=9)).isoformat()}, src(url="https://weibo.com/1111111111/9"))
        self.assertEqual(([x["title"] for x in s.events()], e.hand_notes()), (["别的公演", "春日拼盘"], []))

    def test_names_seen_elsewhere_count(self):
        """只在港澳台那边、只当过主办、写成「成员_团名」的，也算见过。"""
        for key in ("hub", "hk", "stall"):
            s = Store(":memory:")
            s.meta(key, json.dumps({"events": [{"id": 800001, "lineup": ["远方团"], "hosts": ["远方主办"]}]}))
            self.assertLessEqual({"远方团", "远方主办"}, s.faces(), key)
        s = Store(":memory:")
        s.upsert(show("甲之祭", hosts=["甲主办"]), src("小明_甲团", "团体"))
        hand.load("屏蔽 甲主办\n屏蔽 甲团".encode())
        self.assertEqual(hand.strange(s.faces()), [])


class Posts(unittest.TestCase):
    """读几条帖子，写一行更正，再接着读。"""

    def setUp(self):
        self.addCleanup(hand.load)

    def begin(self, *posts, line=None):
        hand.load(b"")
        self.e: Engine = engine()
        self.e.store.learn_groups(["KiraNeko", "StarFairy", "Lunaria"] * 3)
        self.e.homes.known["甲团alpha"], self.e.home = "900000001", {"甲主催": "广州"}
        for p in posts:
            self.read(p)
        self.e.sent.clear()
        if line:
            self.write(line)
            self.assertEqual(self.e.store.notes, [])

    def read(self, p):
        if p["id"].startswith("ss:"):
            self.e.take_listings([p], True)
        else:
            self.e.ingest_post(p, "主催" if p["author"] == "甲主催" else "团体")

    def write(self, *lines):
        hand.load("\n".join(lines).encode())
        self.e.store.by_hand()

    def got(self):
        return [(e["date"], e["start"]) for e in self.e.store.events()]

    def heard(self):
        """站长收到的提醒。"""
        self.e.prune()
        self.e.tell_news()
        said, self.e.sent[:] = [s for s in self.e.sent if s[0].startswith("更正.txt")], [s for s in self.e.sent if not s[0].startswith("更正.txt")]
        return said

    def moves(self):
        """改期的几种说法。"""
        m = lambda d: f"{int(d[5:7])}月{int(d[8:])}日"
        notice = poster(WEEK, "19:00", "乙剧场", "c", head=f"【延期公告】\n「霜降之夜」原定{m(D)}的演出延期至{m(WEEK)}")
        said = {"另发公告": [notice], "编辑原帖": [poster(WEEK, "19:00", "乙剧场", "a", 1)], "先说延期，再定日子": [post(f"「霜降之夜」{m(D)}的演出因故延期，新日期另行通知", "甲主催", 30, url="https://weibo.com/1/d", id="wb:d:0", mentions=[]), poster(WEEK, "19:00", "乙剧场", "c") | {"at": now()}]}
        return {k: [{**p, "at": p["at"] + dt.timedelta(seconds=20)} if "at" in p else p for p in posts] for k, posts in said.items()}  # 都是官宣以后才发的


class Later(Posts):
    """写好以后，原帖又有变化。"""

    def test_only_the_one_named(self):
        """同一天有两场同名的，只搬写了的那一场；另一场再读到、编辑过、别家转发、秀动上架，都还在原来那天。"""
        a, b, line = poster(), poster(start="19:00", hall="乙剧场", n="b"), f"改 {D} 霜降之夜 13:00 日期={NEXT}"
        for more in (b, poster(start="19:00", hall="乙剧场", n="b", edit=1), poster(start="19:00", hall="乙剧场", n="k", author="KiraNeko"), listing()):
            self.begin(a, b, line=line)
            self.read(more)
            self.assertEqual((self.got(), [s for s in self.e.sent if "日期" in s[0]]), ([(D, "19:00"), (NEXT, "13:00")], []), more["url"])
            self.write()
            self.assertEqual(self.got(), [(D, "13:00"), (D, "19:00")])
        for first in (b, listing()):  # 写更正的时候，另一场还没有读到
            self.begin(a, line=line)
            self.read(first)
            self.assertEqual(self.got(), [(D, "19:00"), (NEXT, "13:00")], first["url"])

    def test_the_host_changes_the_post(self):
        """主催在原帖里改了时间、把日子也改对了，还是那一场；来演的团写自己几点上台，说的也是它。"""
        for p, start in ((poster(start="17:30", edit=1), "17:30"), (poster(NEXT, edit=1), "13:00"), (poster(start="16:00", n="k", author="KiraNeko"), "13:00"), (poster(n="k", author="KiraNeko"), "13:00")):
            self.begin(poster(), line=f"改 {D} 霜降之夜 日期={NEXT}")
            self.read(p)
            self.assertEqual((self.got(), self.heard()), ([(NEXT, start)], []), p["url"])
        self.begin(poster(), line=f"改 {D} 霜降之夜 日期={NEXT} 时间=19:00")
        self.read(poster(n="k", author="KiraNeko"))  # 别家照抄了写错的日期和时间
        self.assertEqual(self.got(), [(NEXT, "19:00")])

    def test_the_show_moves_for_good(self):
        """演出改了期：写的日期、时间、场地停用，跟着新的来；名字照手写的。提醒站长一次，去掉那一行就是原帖的样子。"""
        for how, posts in self.moves().items():
            for line in (f"改 {D} 霜降之夜 时间=14:00 场地=丙剧场 名字=冬夜祭", f"改 {D} 霜降之夜 日期={NEXT} 名字=冬夜祭", f"改 {D} 霜降之夜 日期={NEXT} 时间=14:00 名字=冬夜祭"):
                self.begin(poster(), line=line)
                for p in posts * 2:
                    self.read(p)
                self.assertEqual([(e["date"], e["start"], e["venue"], e["title"], e.get("status")) for e in self.e.store.events()], [(WEEK, "19:00", "广州 乙剧场", "冬夜祭", None)], (how, line))
                (title, body, _, _), = self.heard()
                self.assertEqual((title, "改期到 " + WEEK in body, self.heard()), ("更正.txt 第 1 行写的演出，原帖又改了", True, []))
                self.assertTrue(any(s[0].startswith("日期｜") for s in self.e.sent), how)  # 访客照样收到改期
                self.write()
                self.assertEqual([(e["date"], e["start"], e["venue"], e["title"]) for e in self.e.store.events()], [(WEEK, "19:00", "广州 乙剧场", "霜降之夜")])

    def test_an_added_show_moves_for_good(self):
        """补的那一场，原帖后来写了新的日子：跟着原帖走，也提醒站长一次。"""
        self.begin()
        self.write(f"补 {D} 名字=霜降之夜 城市=广州 场地=丙剧场 时间=14:00")
        self.read(poster(start=None))
        self.assertEqual((self.got(), self.heard()), ([(D, "14:00")], []))
        for p in self.moves()["另发公告"]:
            self.read(p)
        (_, body, _, _), = self.heard()
        self.assertEqual((self.got(), "日期、时间、场地已经停用" in body, self.heard()), ([(WEEK, "19:00")], True, []))

    def test_a_listing_moves_for_good(self):
        for line in (f"改 {D} 霜降之夜 日期={NEXT}", f"改 {D} 霜降之夜 时间=14:00"):
            self.begin(listing(), line=line)
            for _ in range(3):
                self.read(listing(WEEK))
            self.assertEqual((self.got(), [s[0] for s in self.e.sent]), ([(WEEK, "19:00")], ["日期｜%d.%d 广州 霜降之夜" % (int(WEEK[5:7]), int(WEEK[8:]))]))
            self.assertEqual((len(self.heard()), self.heard()), (1, []))

    def test_a_cancelled_show_with_another_day(self):
        """日期手写改过，主催用原来的日子说取消：标在那一场上。"""
        self.begin(poster(), line=f"改 {D} 霜降之夜 日期={NEXT}")
        self.read(post(f"「霜降之夜」原定{DAY.month}月{DAY.day}日的演出因故取消，票款原路退回", "甲主催", 30, url="https://weibo.com/1/d", id="wb:d:0", mentions=[]))
        self.assertEqual([(e["date"], e.get("status")) for e in self.e.store.events()], [(NEXT, "cancelled")])

    def test_the_post_changes_what_was_written(self):
        """写着的那一项，原帖后来又改了：照手写的，提醒站长；同一个值只说一次，改回写的时候那样也不用说。"""
        early = {"start": None, "lineup": ()}  # 时间和阵容都还没公布
        for line, now_, new in (("时间=14:00", {"start": "18:30"}, "时间=18:30"), ("场地=丙剧场", {"hall": "丁艺术中心"}, "场地=广州 丁艺术中心"), ("阵容=KiraNeko、StarFairy", {"lineup": ("KiraNeko", "StarFairy", "Lunaria", "Moonlit", "AquaBell")}, "阵容=KiraNeko、StarFairy、Lunaria、Moonlit、AquaBell"),
                                ("名字=冬夜祭", {"title": "白昼公演"}, "名字=白昼公演")):
            self.begin(poster(**(early if "title" in now_ else {})), line=f"改 {D} 霜降之夜 {line}")
            key = {"start": "start", "hall": "venue", "lineup": "lineup", "title": "title"}[next(iter(now_))]
            shown = lambda: [e[key] for e in self.e.store.events()]
            was = shown()
            self.assertEqual(self.heard(), [])
            self.read(poster(edit=1, **now_))
            self.assertEqual((shown(), [s for s in self.e.sent if "演出名" in s[1]]), (was, []), line)
            (title, body, _, _), = self.heard()
            self.assertEqual((title, new in body, line in body), ("更正.txt 第 1 行写的演出，原帖又改了", True, True), body)
            for n, again in enumerate((now_, {}, now_), 2):
                self.read(poster(edit=n, **again))
                self.assertEqual(self.heard(), [])

    def test_another_new_value_is_told_too(self):
        self.begin(poster(), line=f"改 {D} 霜降之夜 时间=14:00")
        for n, (start, told) in enumerate((("14:30", 1), ("14:00", 0), ("15:00", 1)), 1):  # 14:00：原帖改成了手写的那样
            self.read(poster(start=start, edit=n))
            self.assertEqual((self.got(), len(self.heard())), ([(D, "14:00")], told), start)
        self.e.push = lambda *a, **k: ["断网"]
        self.read(poster(start="15:30", edit=5))
        self.e.tell_news()
        self.e.push = lambda title, body, url="", copy="", urgent=False, extra=None: self.e.sent.append((title, body, url, urgent)) or []
        self.assertEqual(len(self.heard()), 1)  # 没发成的，下一轮再说
        self.write()
        self.e.tell_news()
        self.assertEqual(self.e.store.meta("hand-news"), "[]")

    def test_only_the_owner_is_told(self):
        """提醒只发给站长，访客那边一条也没有。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        self.e, said, out = e, [], []
        with mock.patch.object(e, "push", side_effect=lambda t, b="", u="", *a, **k: said.append((t, u, k.get("urgent"))) or []), mock.patch.object(e, "_add", side_effect=lambda *a, **k: out.append(a)), mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "a/b"}):
            e.store.upsert(show("甲之祭", start="18:00"), src())
            self.write(f"改 {D} 甲之祭 时间=19:00")
            e.store.upsert(show("甲之祭", start="18:30"), src())
            e.prune()
            e.prune()
        self.assertEqual((said, out), ([("更正.txt 第 1 行写的演出，原帖又改了", "https://github.com/a/b/edit/main/%E6%9B%B4%E6%AD%A3.txt", True)], []))

    def test_a_deleted_show_moves(self):
        """删掉的演出改了期，还是藏着，谁也收不到推送；去掉那一行，就在新日子上。"""
        for how, posts in {**self.moves(), "秀动改期": [listing(WEEK)]}.items():
            first = listing() if how == "秀动改期" else poster()
            self.begin(first, line=f"删 {D} 霜降之夜")
            for p in [*posts, first, *posts]:
                self.read(p)
            self.read(poster(first.get("date", D), first.get("start", "13:00"), n="k", author="KiraNeko"))  # 来演的团还写着原来那天
            self.assertEqual((self.got(), self.heard(), self.e.sent), ([], [], []), how)
            self.write()
            self.assertEqual(self.got(), [(WEEK, "19:00")], how)

    def test_a_deleted_show_is_spoken_of_again(self):
        """删掉以后，来演的团写自己几点上台、主催在原帖里换了演出名：说的还是删掉的那一场。"""
        self.begin(poster(), line=f"删 {D} 霜降之夜")
        self.read(poster(start="17:30", n="k", author="KiraNeko"))
        self.assertEqual((self.got(), self.e.sent), ([], []))
        self.begin(poster(start=None, lineup=()), line=f"删 {D} 霜降之夜")
        self.read(poster(title="白昼公演", edit=1))
        self.assertEqual((self.got(), self.e.sent), ([], []))
        self.write()
        self.assertEqual([e["title"] for e in self.e.store.events()], ["白昼公演"])


class Neighbours(Posts):
    """删掉的只是那一场：留着的那条、后来的别的场次，照常显示，照常更新。"""

    def md(self, n):
        d = DAY + dt.timedelta(days=n)
        return f"{d.month}.{d.day}"

    def plan(self, *rows, n=1, edit=0):
        """主催的日程，一行一场。"""
        return post("\n".join(f"{self.md(k)} {what}" for k, what in rows), "甲主催", 9000 - n * 100, id=f"wb:p{n}:{edit}", url=f"https://weibo.com/9/P{n}", mentions=[])

    def bill(self, *rows, n=1, edit=0):
        """写了演出名的日程。"""
        return self.plan(n=n, edit=edit) | {"text": "【近期活动预告】\n" + "\n".join(f"{DAY + dt.timedelta(days=k):%m月%d日} {what}" for k, what in rows)}

    def trip(self, *rows, n=1, edit=0):
        """团体自己的行程。"""
        return post("近期行程\n出演成员:全员\n\n" + "\n\n".join(f"🗓{(DAY + dt.timedelta(days=k)).month}月{(DAY + dt.timedelta(days=k)).day}日\n📍{hall}\n🕔演出时间:{at}" for k, hall, at in rows), "甲团Alpha", 9000 - n * 100, uid="900000001", id=f"wb:t{n}:{edit}", url=f"https://weibo.com/900000001/T{n}", mentions=[])

    def feast(self, *rows, n=1):
        return self.trip(n=n) | {"text": "近期行程\n" + "\n".join(f"{self.md(k)} {what}" for k, what in rows)}

    def seen(self, k="venue"):
        return [((dt.date.fromisoformat(e["date"]) - DAY).days, e[k]) for e in self.e.store.events()]

    def test_next_week_is_another_show(self):
        """删掉团体的一场，下一份行程里下一周的、别的城市的，都是新的场次。编辑原来那条换的日子，才是改期。"""
        first = self.trip((1, "广州市聚一场", "18:00-18:20"))
        name = "甲团Alpha 聚一场演出"
        for later in ([(8, "广州市聚一场", "18:30-18:50")], [(8, "广州市聚一场", "18:30-18:50"), (15, "广州市聚一场", "18:30-18:50")]):
            self.begin(first, line=f"删 {NEXT} {name}")
            self.read(self.trip(*later, n=2))
            self.assertEqual(self.seen("title"), [(k, name) for k, *_ in later])
        self.begin(first, line=f"删 {NEXT} {name}")
        self.read(self.trip((3, "广州市聚一场", "18:00-18:20"), edit=1))
        self.assertEqual((self.got(), self.e.sent), ([], []))
        self.begin(self.feast((1, "广州 莉莉生日SP"), (3, "深圳")), line=f"删 {NEXT} 莉莉生日SP")
        self.read(self.feast((3, "深圳"), (7, "长沙 莉莉生日SP"), n=2))
        self.assertEqual(self.seen("city"), [(7, "长沙")])
        self.begin(self.feast((1, "广州 莉莉生日SP"), (3, "深圳")), line=f"删 {NEXT} 莉莉生日SP")
        self.read(self.feast((3, "深圳"), (7, "广州 莉莉生日SP"), n=2))  # 同一位、同一座城市的生日，只是换了日子
        self.assertEqual((self.seen("city"), self.e.sent), ([], []))

    def test_the_plan_rolls_on(self):
        """每周都有的，删掉一期：编辑原来那条，去掉这一期、添上最新的一期，中间那期还在，最新的照常显示，照常推送。"""
        x, y, a, b = "广州·喜邻里", "广州·唐人馆", "霜降定期公演", "白露偶像祭 特别篇"
        hall, at = "广州市聚一场", "18:00-18:20"
        for first, later, name in ((self.plan((1, x), (8, x), (22, y)), self.plan((8, x), (15, x), (22, y), edit=1), "喜邻里 演出"),
                                   (self.bill((1, a), (2, b), (8, a)), self.bill((2, b), (8, a), (15, a), edit=1), a),
                                   (self.trip((1, hall, at), (8, hall, at)), self.trip((8, hall, at), (15, hall, at), edit=1), "甲团Alpha 聚一场演出")):
            self.begin(first, line=f"删 {NEXT} {name}")
            self.read(later)
            self.assertLessEqual({8, 15}, {k for k, _ in self.seen()}, name)
            self.assertEqual([s[0][:3] for s in self.e.sent], ["新场次"], name)

    def test_next_week_is_not_a_change_of_date(self):
        """写了演出名的日程，整份换成下一周：名字对得上的才是改期，不把「立冬」报成「霜降」换了日子。"""
        a, b, c = "霜降定期公演", "白露偶像祭 特别篇", "立冬偶像祭 特别篇"
        self.begin(self.bill((1, a), (2, b), (3, c)))
        self.read(self.bill((8, a), (9, b), (10, c), n=2))
        self.assertEqual([(x["date"], x["title"]) for x in self.e.store.events()], [((DAY + dt.timedelta(days=n)).isoformat(), t) for n, t in ((8, a), (9, b), (10, c))])
        for n, name in ((8, a), (9, b), (10, c)):
            head, body = next(s[:2] for s in self.e.sent if name in s[0])
            self.assertTrue(not head.startswith("日期") or (DAY + dt.timedelta(days=n - 7)).isoformat() in body, (head, body))

    def test_a_few_days_off_is_the_same_show(self):
        """另发一份日程，名字、场地都一样，只差几天，原来那天没了：是改期，还藏着。长文先读到前半截的也一样。"""
        x, y, a = "广州·喜邻里", "广州·唐人馆", "霜降祭 Vol.40 优莉生诞"
        self.begin(self.plan((1, x), (15, y), (22, y)), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((2, x), (15, y), (22, y), n=2))
        self.assertEqual((self.seen(), self.e.sent), ([(15, "唐人馆"), (22, "唐人馆")], []))
        self.begin(self.bill((1, "白露偶像祭 特别篇"), (2, "立冬偶像祭 特别篇"), (8, a)), line=f"删 {(DAY + dt.timedelta(days=8)).isoformat()} {a}")
        self.read(self.bill((1, "白露偶像祭 特别篇"), (2, "立冬偶像祭 特别篇"), (6, a), n=2))  # 挪到前面去了，成了最后一行
        self.assertEqual(([k for k, _ in self.seen()], self.e.sent), ([1, 2], []))
        self.begin(self.plan((0, y), (1, x), (4, y), (9, x)), line=f"删 {NEXT} 喜邻里 演出")
        half, full = self.plan((0, y), (2, x), (4, y), edit=1), self.plan((0, y), (2, x), (4, y), (9, x), edit=2)
        for p in (half | {"text": half["text"] + "\n...全文"}, full):
            self.read(p)
            self.assertEqual((self.seen(), self.e.sent), ([(0, "唐人馆"), (4, "唐人馆"), (9, "喜邻里")], []))
        self.begin(self.bill((1, "广州 霜降巡演"), (2, "深圳 霜降巡演"), (15, "长沙 霜降巡演")), line=f"删 {NEXT} 霜降巡演")
        self.read(self.bill((2, "深圳 霜降巡演"), (3, "广州 霜降巡演"), (15, "长沙 霜降巡演"), edit=1))  # 一个名字去好几座城市的，各算各的
        self.assertEqual((self.seen("city"), self.e.sent), ([(2, "深圳"), (15, "长沙")], []))
        self.begin(self.feast((1, "广州 莉莉生日SP"), (4, "武汉")), line=f"删 {NEXT} 莉莉生日SP")
        self.read(self.feast((3, "广州 莉莉生日SP"), (4, "武汉"), (6, "深圳 莉莉生日SP"), n=2))
        self.assertEqual(self.seen("city"), [(6, "深圳")])
        self.begin(self.plan((1, x), (4, y), (9, x)), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((4, y), (8, x), (20, y), edit=1))  # 留着的那期提前了一天：离它近，是它
        self.assertEqual((self.seen(), [s[0][:2] for s in self.e.sent]), ([(4, "唐人馆"), (8, "喜邻里"), (20, "唐人馆")], ["日期", "新场"]))
        b, c = "白露偶像祭 特别篇", "立冬偶像祭 特别篇"
        for title, want in ((a, [2, 3]), ("霜降祭 ZhengZhouVol.13", [2, 3]), ("霜降偶像祭 2周年", [2, 3]), ("2027 霜降定期公演", [2, 3, 12]), ("霜降祭 Piano 2027", [2, 3, 12])):  # 写着第几期、几周年的只有一场，隔得远也是它
            self.begin(self.bill((1, title), (2, b), (3, c)), line=f"删 {NEXT} {title}")
            self.read(self.bill((2, b), (3, c), (12, title), n=2))
            self.assertEqual([k for k, _ in self.seen()], want, title)
        first = self.plan((1, x), (15, y), (22, y)), self.plan((1, x), (15, y), (22, y), n=2)  # 两份都写过它，编辑的是后一份
        self.begin(*first, line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((11, x), (15, y), (22, y), n=2, edit=1))
        self.assertEqual((self.seen(), self.e.sent), ([(15, "唐人馆"), (22, "唐人馆")], []))
        hall, at = "广州市聚一场", "18:00-18:20"
        self.begin(self.trip((1, hall, at)), self.trip((1, hall, at), n=2), line=f"删 {NEXT} 甲团Alpha 聚一场演出")
        self.read(self.trip((3, hall, at), n=2, edit=1))
        self.assertEqual((self.seen(), self.e.sent), ([], []))
        self.begin(self.plan((1, x), (7, x), (15, x)), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((1, x), (3, x), (7, x), (15, x), n=2))  # 原来那天还写着：多出来的是新的一场
        self.assertEqual(self.seen(), [(3, "喜邻里"), (7, "喜邻里"), (15, "喜邻里")])

    def test_only_the_one_that_fits_is_hidden(self):
        """认得准才跟着藏：同一天排了两处的，看场地；没写名字的，看是不是编辑同一条帖子；同名的有两期，都是新的。"""
        x, y, a = "广州·喜邻里", "广州·唐人馆", "霜降定期公演"
        self.begin(self.plan((1, y), (8, x), (15, x)))
        self.e.store.upsert(show("霜降之夜", venue="喜邻里", start="14:00", lineup=["甲团", "乙团"]) | {"date": NEXT}, src(url="https://weibo.com/9/O1"))
        self.write(f"删 {NEXT} 霜降之夜")
        self.read(self.plan((1, x), (1, y), (8, x), (15, x), n=2))
        self.assertEqual(self.seen(), [(1, "唐人馆"), (8, "喜邻里"), (15, "喜邻里")])
        self.begin(self.plan((0, y), (1, x), (15, y), (22, y)), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((0, y), (8, x), (15, y), (22, y), n=2))
        self.assertEqual(self.seen(), [(0, "唐人馆"), (8, "喜邻里"), (15, "唐人馆"), (22, "唐人馆")])
        self.begin(self.bill((1, a), (2, "白露祭"), (3, "立冬祭")), line=f"删 {NEXT} {a}")
        self.read(self.bill((2, "白露祭"), (3, "立冬祭"), (8, a), (15, a), edit=1))
        self.assertLessEqual({8, 15}, {k for k, _ in self.seen()})
        hall, at = "广州市聚一场", "18:00-18:20"
        self.begin(self.trip((1, hall, at)), line=f"删 {NEXT} 甲团Alpha 聚一场演出")
        self.read(self.trip((8, hall, at), (15, hall, at), edit=1))
        self.assertEqual([k for k, _ in self.seen()], [8, 15])

    def test_the_line_in_the_plan_stays(self):
        """一场有两条，删掉正式的那条，留着日程里的：日程再读到、又发一份，留着的都在；只剩正式的那条，删了就一直藏着。"""
        rows = [(1, "广州·喜邻里"), (8, "广州·喜邻里"), (15, "广州·喜邻里")]
        for again in (self.plan(*rows, (22, "广州·喜邻里"), edit=1), self.plan(*rows, (22, "广州·喜邻里"), n=2)):
            for placed in (True, False):
                self.begin(*([self.plan(*rows)] if placed else []))
                self.e.store.upsert(show("霜降之夜", venue="喜邻里", start="14:00", lineup=["甲团", "乙团"]) | {"date": NEXT}, src(url="https://weibo.com/9/O1"))
                self.write(f"删 {NEXT} 霜降之夜")
                self.read(again)
                self.assertEqual(self.seen(), [(k, "喜邻里") for k in ((1,) if placed else ()) + (8, 15, 22)])
        self.begin(self.plan((1, "广州·喜邻里"), (1, "广州·唐人馆"), (15, "广州·喜邻里")), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((1, "广州·聚八场"), (15, "广州·喜邻里"), (22, "广州·喜邻里"), n=2))
        self.assertEqual(self.seen(), [(1, "聚八场"), (15, "喜邻里"), (22, "喜邻里")])

    def test_another_name_in_the_plan_is_another_show(self):
        """日程里删掉的那场，名字一样的一行换了日子才跟着搬。"""
        a, b, c = (1, "霜降祭 Vol.39 林林生诞"), (2, "霜降祭 Vol.40 优莉生诞"), (15, "霜降祭 Vol.41 莉莉生诞")
        line = f"删 {(DAY + dt.timedelta(days=2)).isoformat()} 优莉生诞"
        for row, want in (((8, "春日偶像祭 特别篇"), [1, 8, 15]), ((8, b[1]), [1, 15])):
            self.begin(self.bill(a, b, c), line=line)
            self.read(self.bill(a, row, c, n=2))
            self.assertEqual(([k for k, _ in self.seen()], any("优莉" in t for _, t in self.seen("title"))), (want, False), row)
        d = (8, "春日偶像祭 特别篇")
        self.begin(self.bill(a, b, (2, d[1]), c), line=line)  # 同一天两场，删掉一场，另一场后来挪走了
        self.read(self.bill(a, b, d, c, edit=1))
        self.assertEqual((self.seen("title"), [s[0][:2] for s in self.e.sent]), ([(1, a[1]), d, (15, c[1])], ["日期"]))
        self.begin(self.bill(a, b, (2, "主催演出"), c), line=line)  # 另一场还没写名字
        self.read(self.bill(a, b, (6, "主催演出"), c, edit=1))
        self.assertEqual(([k for k, _ in self.seen()], any("优莉" in t for _, t in self.seen("title"))), ([1, 6, 15], False))
        self.begin(self.bill(a, b, c))  # 同一场占了两条，名字一样，删掉一条
        twin = self.e.store.upsert(show("新春特别企划", start="14:00", lineup=["甲主催"]) | {"date": line.split()[1]}, src(url="https://weibo.com/9/P1"))[2]
        self.e.store.patch(twin["id"], title=b[1], plan=self.e.store.events()[0]["plan"], of=1)
        self.write(line + " 14:00")
        self.read(self.bill(a, b, c, d, edit=1))
        self.assertEqual(self.seen("title"), [a, b, d, c])
        self.begin(self.bill(a, (2, d[1]), c))  # 删掉的那场是另发的公告，日程后来才写上它
        self.e.store.upsert(show(b[1], start="14:00", lineup=["甲团", "乙团"]) | {"date": (DAY + dt.timedelta(days=2)).isoformat()}, src(url="https://weibo.com/9/O1"))
        self.write(line)
        self.read(self.bill(a, b, d, c, edit=1))
        self.assertEqual((self.seen("title"), [s[0][:2] for s in self.e.sent]), ([(1, a[1]), d, (15, c[1])], ["日期"]))
        weekly = "霜降定期公演"
        self.begin(self.bill((1, weekly), (2, "白露祭"), (3, "立冬祭")), line=f"删 {NEXT} {weekly}")
        self.read(self.bill((8, weekly), (9, "白露祭"), (10, "立冬祭"), n=2))  # 下一周的日程，每周同名的
        self.assertIn(8, [k for k, _ in self.seen()])
        self.begin(self.plan((1, "广州·喜邻里"), (15, "广州·唐人馆"), (22, "广州·唐人馆")), line=f"删 {NEXT} 喜邻里 演出")
        self.read(self.plan((3, "广州·喜邻里"), (15, "广州·唐人馆"), (22, "广州·唐人馆"), edit=1))  # 编辑原来那条日程，只有这一行换了日子
        self.assertEqual((self.seen(), self.e.sent), ([(15, "唐人馆"), (22, "唐人馆")], []))

    def test_the_one_left_gets_the_news(self):
        """两条其实是一场，删掉名字认错的：主催把原帖改对了，时间和来源记到留着的那条上。另发一条别的演出，是新的一场。"""
        self.begin(poster(title="新春特别企划", start="19:00", lineup=("Moonlit", "AquaBell")), poster(start=None, n="k", author="KiraNeko", lineup=("KiraNeko", "StarFairy")), line=f"删 {D} 新春特别企划")
        self.read(poster(start="19:00", edit=1, lineup=("KiraNeko", "StarFairy", "Lunaria", "Moonlit", "AquaBell")))
        e, = self.e.store.events()
        self.assertEqual((e["title"], e["start"], {s["author"] for s in e["sources"]}), ("霜降之夜", "19:00", {"KiraNeko", "甲主催"}))
        self.begin(poster(title="新年祭", start=None, lineup=()), line=f"删 {D} 新年祭")
        self.read(poster(start="19:00", n="z"))
        self.assertEqual(([e["title"] for e in self.e.store.events()], [s[0][:3] for s in self.e.sent]), (["霜降之夜"], ["新场次"]))

    def test_the_ticket_page_goes_to_the_one_left(self):
        """删掉秀动收来的那条，留着的那条后来有了名字：购票页配给它。网站上没有对得上的，就一直藏着。"""
        i = listing(NEXT, hall="喜邻里")
        self.begin(self.plan((1, "广州·喜邻里"), (8, "广州·喜邻里"), (15, "广州·喜邻里")), i, line=f"删 {NEXT} 霜降之夜")
        self.read(i)
        self.assertEqual([e["ticket_url"] for e in self.e.store.events()], [None] * 3)
        self.read(poster(NEXT, "19:00", "喜邻里", "o"))
        self.read(i)
        self.assertEqual([(e["title"], e["ticket_url"]) for e in self.e.store.events()][0], ("霜降之夜", i["url"]))
        self.begin(i, line=f"删 {NEXT} 霜降之夜")
        for x in (i, listing(LATER, hall="喜邻里")):
            self.read(x)
            self.assertEqual((self.got(), self.e.sent), ([], []))

    def test_the_deleted_post_read_again(self):
        """删掉的那条帖子又编辑过：说的还是删掉的那场，日程里占着的那条照旧。"""
        self.begin(self.plan((1, "广州·喜邻里"), (8, "广州·喜邻里"), (15, "广州·喜邻里")))
        old = poster(NEXT, "14:00", "聚八场", "o")
        self.e.store.upsert(show("霜降之夜", venue="聚八场", start="14:00", lineup=["KiraNeko", "StarFairy", "Lunaria"]) | {"date": NEXT}, src(url=old["url"]))
        self.write(f"删 {NEXT} 霜降之夜")
        self.read(poster(NEXT, "14:30", "聚八场", "o", 1))
        self.assertEqual(self.seen(), [(1, "喜邻里"), (8, "喜邻里"), (15, "喜邻里")])
        self.assertTrue(all("名字待公布" in e["title"] for e in self.e.store.events()))

    def test_the_one_that_stays_gets_its_lineup(self):
        """同一天同一场地有两场，写错日期的那场搬走了：行程里写着那天在那儿的团，去的是留下的那场。"""
        self.begin()
        hall = {"venue": "广州·音乐唐人馆"}
        self.e.store.upsert(show("某某冬日祭", **hall), src(url="https://weibo.com/9/1"))
        self.e.store.upsert(show("跨年夜", start="19:00", lineup=["乙团Beta", "丙团Gam", "庚团Eps"], **hall), src(url="https://weibo.com/9/2"))
        self.write(f"改 {D} 跨年夜 日期={LATER}")
        self.e.homes.known["丁团delta"] = "900000004"
        self.e.cast.route(post(f"NEXT:\n{self.md(0)}🏷唐人馆", "丁团Delta", uid="900000004", id="wb:d4:0", url="https://weibo.com/900000004/Y4"))
        self.e.converge()
        self.assertEqual([(e["title"], e["lineup"]) for e in self.e.store.events()], [("某某冬日祭", ["丁团Delta"]), ("跨年夜", ["乙团Beta", "丙团Gam", "庚团Eps"])])


class Rounds(unittest.TestCase):
    """扫描的时候，手写的不会被改回去。"""

    def setUp(self):
        self.addCleanup(hand.load)
        self.e: Engine = engine()

    def write(self, *lines):
        hand.load("\n".join(lines).encode())
        self.e.store.by_hand()

    def test_the_same_post_read_again(self):
        self.e.ingest_post(post(), "主催")
        x, = self.e.store.events()
        self.write(f"改 {D} {x['title']} 日期={LATER} 时间=20:15 城市=深圳")
        self.e.sent.clear()
        self.e.ingest_post(post(), "主催")
        self.e.prune()
        self.assertEqual([(e["date"], e["start"], e["city"]) for e in self.e.store.events()], [(LATER, "20:15", "深圳")])
        self.assertEqual(self.e.sent, [])
        self.e._reread(post(), self.e.store.events()[0], self.e.store.events()[0]["sources"][0])
        self.assertEqual([(e["date"], e["start"], e["city"]) for e in self.e.store.events()], [(LATER, "20:15", "深圳")])

    def test_a_fixed_day_is_not_told_as_changed(self):
        for e in (self.e, cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})):
            e.store.upsert(show("甲之祭", start="18:00"), src())
            hand.load(f"改 {D} 甲之祭 日期={LATER}".encode())
            e.store.by_hand()
            said = []
            with mock.patch.object(e, "push", side_effect=lambda t, *a, **k: said.append(t) or []), mock.patch.object(e, "_add", create=True, side_effect=said.append):
                x, = e.store.events()
                e.notify_event("updated", [f"日期：{D} → 2030-01-01"], x, src())
                self.assertEqual((said, e.store.events()[0].get("old")), ([], None))
                e.notify_event("updated", [f"日期：{D} → 2030-01-01", "状态：取消"], x, src())
            self.assertEqual(len(said), 1)

    def test_a_deleted_show_stays_quiet(self):
        self.write(f"删 {D} NEMULESS")
        self.e.ingest_post(post(), "主催")
        self.assertEqual((self.e.store.events(), self.e.sent), ([], []))

    def test_deleted_by_mistake_everything_is_still_there(self):
        """删错了又把那一行去掉：读过的时间表、图、票页都还在，不用从头再读。"""
        e = cloud.CloudEngine(cloud.build_config({}, {}, "", "广州"), Store(":memory:"), {})
        i = e.store.upsert(show("甲之祭", ticket_url="https://www.showstart.com/event/7"), src(pics=[p := "a" * 32]))[2]["id"]
        page = {"v": READER, "size": [10, 15], "rows": [[[0, 0, 9, 9], DAY.strftime("%Y.%m.%d"), 0.99], [[0, 10, 9, 14], "甲之祭", 0.99]]}
        keys = {f"tt:{i}": json.dumps({"pics": [p], "rows": [["乙团", 840, 860]]}), f"bill:{i}": '["乙团"]', f"mall:{i}": "x", f"pic:{p}": json.dumps(page),
                "sale:7": json.dumps({"art": "", "from": [], "at": now().isoformat()[:16]})}
        for k, v in keys.items():
            e.store.meta(k, v)
        hand.load(f"删 {D} 甲之祭".encode())
        e.store.by_hand()
        self.assertEqual(e.store.events(), [])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(sources, "showstart_page", side_effect=AssertionError):
            shelf = cloud.Pics(e.store, Path(d))
            (shelf.dir / f"{p}.jpg").write_bytes(b"x")
            shelf.moved(e.store.events(), []); shelf.tidy(); e.shop_pages(); e.locate()
            self.assertTrue((shelf.dir / f"{p}.jpg").exists())
        hand.load(b"")
        e.store.by_hand()
        self.assertEqual(([x["id"] for x in e.store.events()], {k: e.store.meta(k) for k in keys}), ([i], keys))
        e.store.delete(i)  # 真没有了的照清
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            shelf = cloud.Pics(e.store, Path(d))
            shelf.moved(e.store.events(), []); shelf.tidy(); e.shop_pages(); e.locate()
        self.assertEqual({k: e.store.meta(k) for k in keys}, dict.fromkeys(keys))

    def test_an_added_show_is_kept_by_the_cleaning(self):
        self.write(f"补 {D} 名字=民谣之夜 城市=广州")
        i = self.e.store.events()[0]["id"]
        self.e.prune()
        self.assertEqual([x["id"] for x in self.e.store.events()], [i])

    def test_a_placeholder_with_a_name(self):
        day = {"date": D, "city": "杭州", "venue": None}
        x = self.e.store.upsert({**_blank(title="杭州 拼盘演出（名字待公布）", **day), "lineup": ["甲团", "乙团"], "plan": ["甲团", "乙团"]}, src("甲团", "团体"))[2]
        self.e.store.patch(x["id"], act="拼", of=1)
        self.write(f"改 {D} 杭州 拼盘演出 名字=杭州跨年祭 场地=甲剧场")
        self.assertEqual([(e["title"], e["venue"]) for e in self.e.store.events()], [("杭州跨年祭", "甲剧场")])
        self.e.store.patch(x["id"], title="杭州 拼盘演出（名字待公布）", lineup=["甲团", "乙团", "丙团"])  # 每一轮都会再写一遍
        self.assertEqual([(e["title"], e["lineup"]) for e in self.e.store.events()], [("杭州跨年祭", ["甲团", "乙团", "丙团"])])

    def test_a_blocked_group_still_tells_what_kind_of_show_it_is(self):
        """乐队的场里只认得她一个团：屏蔽了只是不写她的名字，场次照留。"""
        self.e.homes.known["甲团"] = "3333333333"
        self.e.store.upsert(show("摇滚之夜 band live", lineup=["甲团", "某乐队", "另一乐队"]), src("某场地", "微博"))
        n = len(self.e.store.events())
        self.write("屏蔽 甲团")
        self.e.prune()
        self.assertEqual((n, [hand.bare(x)["lineup"] for x in self.e.store.events()]), (1, [["某乐队", "另一乐队"]]))

    def test_too_many_to_clean_at_once(self):
        """名录写错一个词，六场以上会被清掉：先不删，说一声。规则刚改进过的那一轮，三成以上才拦。"""
        for i in range(30):
            self.e.store.upsert({**show(f"第{i:02}号冬日公演"), "date": (DAY + dt.timedelta(days=i)).isoformat()}, src(url=f"https://weibo.com/1111111111/{i}"))
        self.e.prune()  # 记下现在的规则版本
        with mock.patch("radar.engine.is_other", lambda *a, title="", **k: any(f"第{i:02}号" in title for i in range(6))):
            self.e.prune()
            self.e.prune()
        self.assertEqual(len(self.e.store.events()), 30)
        self.assertEqual([(s[0], s[2]) for s in self.e.sent], [("清理已暂停", "")])  # 只说一次；本机版没有网址可点
        self.assertIn("有 6 场会被当成不收的演出删掉（一共 30 场），先没有删", self.e.sent[0][1])
        self.e.prune()
        with mock.patch("radar.engine.is_other", lambda *a, title="", **k: any(f"第{i:02}号" in title for i in range(5))):
            self.e.prune()  # 零星几场照清
        self.assertEqual((len(self.e.store.events()), self.e.store.meta("halt")), (25, None))
        for last, left in ((13, 25), (12, 18)):  # 规则刚改进过：8 场太多，7 场放行
            self.e.store.meta("rules", "旧")
            with mock.patch("radar.engine.is_other", lambda *a, title="", **k: any(f"第{i:02}号" in title for i in range(5, last))):
                self.e.prune()
            self.assertEqual(len(self.e.store.events()), left)


if __name__ == "__main__":
    unittest.main()
