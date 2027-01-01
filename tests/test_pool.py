import datetime as dt
import json
import unittest
from unittest import mock
from collections import Counter

from radar import pics, tt
from radar.parser import norm_name
from radar.pool import Pool, people_in, turned
from tests.test_engine import engine, post
from tests import test_tt
from tests.test_tt import SIZE, cell, event

COUNTS = {"PANDORA": 9, "idolzoo": 5, "StarFairy": 30, "StarFiary": 2, "Kawa!!um": 6, "惑星VORTEX": 4, "霧響KiriHibiki": 3, "燼骸Nemesis": 4, "StarLight": 8, "StarNight": 9, "PHNX": 7, "Meltic": 7,
          "SeaFoam": 7, "电波系": 3, "夜明序曲Liora": 5, "YUMELOCK": 3, "某某生日SP": 4, "只见过一次的": 1, "Rolipo公式": 3, "ANNYX": 12}
HOMES = {"StarFairy": "1", "StarFiary": "1", "SORAYUME": "2"}
POOL = Pool(COUNTS, HOMES.get, ["宮澤紗良", "小雪"])


class Names(unittest.TestCase):
    def test_first_show_mark_follows_the_new_spelling(self):
        from radar.cloud import spell
        n, homes = {"華": 3, "華SinoIdol": 9}, {"華": "1", "華sinoidol": "1"}
        e = {"city": "北京", "lineup": ["華"], "new": ["華"]}
        spell([e, {"city": "北京", "lineup": ["華SinoIdol"]}], Pool(n, lambda x: homes.get(norm_name(x))))
        self.assertEqual(e["new"], e["lineup"])

    def test_close_enough_takes_the_right_spelling(self):
        for read, want in (("惠星VORTEX", "惑星VORTEX"), ("雾牌KiriHibiki", "霧響KiriHibiki"), ("Nemesis", "燼骸Nemesis"), ("夜明序曲", "夜明序曲Liora"), ("UMELOCK", "YUMELOCK"), ("StarFiary", "StarFairy"),
                           ("oozjopi", "idolzoo"), ("5TARL1GHT", "StarLight"), ("SORAYUME", "SORAYUME")):
            self.assertEqual(POOL.near(read, False), want, read)
        self.assertEqual(turned("oozjopi")[1:], "dolzoo")

    def test_a_different_name_stays(self):
        for read in ("Wandora", "StarBright", "跨年特别环节", "只见过一次的", "小雪", "DJ"):
            self.assertIsNone(POOL.near(read, True), read)
        self.assertNotIn("某某生日SP", POOL)

    def test_letters_in_another_order_and_half_a_name_misread(self):
        """海报上把「Mewtel」印成「METELW」；「银河药剂StarPotion」只印了中文，还读错了一个字。"""
        pool = Pool({"Mewtel": 9, "Meltic": 9, "MetaMates": 9, "银河药剂StarPotion": 6, "银河Lovely": 9}, lambda n: None)
        self.assertEqual([pool.near(n, True) for n in ("METELW", "银河苑剂", "银河萨利", "MELTEW", "WETMEL")], ["Mewtel", "银河药剂StarPotion", None, "Mewtel", None])
        self.assertEqual(pool.several("银河lovely metelw 银河药剂"), ["银河Lovely", "Mewtel", "银河药剂StarPotion"])

    def test_the_lineup_comes_first(self):
        self.assertEqual(tt.who("StarLlght", ["StarLight"], POOL), "StarLight")
        self.assertEqual(tt.who("StarNight", ["StarLight"], POOL), "StarNight")  # 池子里明明有这个团，不是阵容里那个读错了
        self.assertEqual(tt.who("Nemesis", ["燼骸Nemesis"], POOL), "燼骸Nemesis")
        self.assertEqual(tt.spelled({"lineup": ["StarFiary", "Rolipo公式", "新团"]}, POOL)["lineup"], ["StarFairy", "Rolipo", "新团"])

    def test_the_full_name_and_the_right_capitals(self):
        pool = Pool({"某星": 12, "某星PROJECT": 5, "UMELive": 3, "甲团_Project": 4, "甲团": 4}, {"某星": "1", "某星PROJECT": "1", "甲团": "2", "甲团_Project": "2"}.get)
        self.assertEqual([pool.right(n) for n in ("某星", "某星PROJECT", "umelive", "UmeLive", "甲团", "新团")], ["某星PROJECT", "某星PROJECT", "UMELive", "UmeLive", "甲团", "新团"])

    def test_people_from_the_posts(self):
        self.assertEqual(people_in("🎂小弥、四白、宮澤紗良生日Special time", ["松弥Matsumi-ANNYX", "ANNYX_official", "路人甲"], POOL), {"小弥", "四白", "宮澤紗良", "松弥Matsumi"})
        self.assertEqual([POOL.person(n, True) for n in ("宫澤紗長生日SP", "ANNYX+宫澤紗長生日SP", "小夜生日SP", "跨年SP")], ["宮澤紗良生日SP", "ANNYX+宮澤紗良生日SP", "小夜生日SP", "跨年SP"])

    def test_members_are_kept_from_scan_to_scan(self):
        e = engine()
        e.meet([post("沐奇的生日SP环节🎂")]); e.meet([post("砂奈&小夜生诞祭")])
        self.assertEqual(json.loads(e.store.meta("people")), ["沐奇", "小夜", "砂奈"])
        self.assertIn("沐奇", e.pool().people.values())


class Tables(unittest.TestCase):
    def fit(self, names, lineup, sure=0.95):
        rows = [cell(100, 200 + 60 * i, f"17:{5 * i:02d}-17:{5 * i + 5:02d}") for i in range(len(names))] + [[*cell(400, 200 + 60 * i, n)[:2], sure if n in lineup else 0.8] for i, n in enumerate(names)]
        return [r["n"] for r in tt.fit(tt.read_tables(rows, SIZE), event(lineup=lineup), True, POOL)[0]]

    def test_one_missing_between_two_neighbours(self):
        ours = ["PHNX", "StarLight", "Kawa!!um", "Meltic", "SeaFoam", "YUMELOCK", "ANNYX"]
        self.assertEqual(self.fit(["PHNX", "StarLight", "Rnma!m", "Meltic", "SeaFoam", "YUMELOCK", "ANNYX&AKANESP"], ours), [*ours[:6], "ANNYX&AKANE SP"])
        self.assertEqual(self.fit(["PHNX", "StarLight", "跨年特别节目", "Meltic", "SeaFoam", "YUMELOCK", "ANNYX"], ours)[2], "跨年特别节目")

    def test_the_last_one_that_cannot_be_read(self):
        ours = ["PHNX", "StarLight", "Kawa!!um", "Meltic", "SeaFoam", "YUMELOCK", "ANNYX", "idolzoo"]
        self.assertEqual(self.fit(["PHNX", "StarLight", "nnzAxN", *ours[3:]], ours), ours)

    def test_an_empty_cell_takes_what_the_second_look_saw(self):
        ours = ["PHNX", "StarLight", "PANDORA", "Meltic"]; clock = lambda i: cell(100, 200 + 60 * i, f"17:{5 * i:02d}-17:{5 * i + 5:02d}")
        rows = lambda names: [clock(i) for i in range(4)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate(names) if n]
        read = lambda one, two, lineup: [r["n"] for r in tt.fit(tt.read_tables(rows(one), SIZE), event(lineup=lineup), True, POOL, tt.read_tables(rows(two), SIZE))[0]]
        once = [*ours[:2], "", ours[3]]
        self.assertEqual(read(once, [*ours[:2], "Wandora", ours[3]], [*ours[:2], ours[3], "idolzoo", "ANNYX"]), [*ours[:2], "Wandora", ours[3]])
        self.assertEqual(read(once, [*ours[:2], "nnz", ours[3]], ours), ours)  # 阵容里正好缺一个，就是它

    def test_the_birthday_girl_as_the_post_spells_her(self):
        ours = ["伊猫Eneko生日SP", "响生日SP上", "响生日SP下"]
        self.assertEqual([tt.who(n, ours, POOL) for n in ("伊猫Encko生日SP", "响 生日sp下", "雪猫Eneko生日SP下", "小雪生日SP")], ["伊猫Eneko生日SP", "响生日SP下", None, None])

    def test_the_zone_letter_is_not_part_of_the_time(self):
        self.assertEqual([[(p["a"], p["b"]) for p in tt._pieces([cell(10, 10, t)]) if "a" in p] for t in ("外614:50-16:2014:00-14:20", "12月27日14:00-14:20")], [[(890, 980), (840, 860)], [(840, 860)]])

    def test_the_second_dj(self):
        ours = ["PHNX", "Meltic", "SeaFoam", "恒谷guu", "中川星璃"]
        self.assertEqual(self.fit(["PHNX", "Meltic", "SeaFoam", "恒谷guu", "DJ世U"], ours), ours)


class Posters(unittest.TestCase):
    setUp, http, learn, says, table = (getattr(test_tt.Shelf, x) for x in ("setUp", "http", "learn", "says", "table"))

    def test_the_other_days_table_stays_out(self):
        """两天的场次，第一天演完了，第一天的时间表不会算到第二天头上。"""
        ours = self.events[0]["lineup"]; day = lambda d, h, names: [cell(400, 40, d)] + [r for i, n in enumerate(names) for r in (cell(100, 200 + 60 * i, f"{h}:{15 * i:02d}-{h + (i == 3)}:{15 * (i + 1) % 60:02d}"), cell(400, 200 + 60 * i, n))]
        self.learn(self.a, day("2026.12.26", 17, ours)); self.learn(self.b, day("2026.12.25", 19, ours))
        self.assertEqual([t["pic"] for t in pics.timetable(self.events[0], self.store, self.events, POOL)], [self.a])

    def test_two_days_side_by_side_are_told_apart_by_the_day_number(self):
        """「01.01」没读出来，旁边的「DAY2」读出来了；全图写着「12.31/01.01」。"""
        self.assertEqual(pics.find_days(["12.31/01.01"]), {(12, 31), (1, 1)})
        one = lambda x, day, h: [cell(x, 100, day)] + [r for i, n in enumerate(("PHNX", "Meltic", "SeaFoam")) for r in (cell(x, 200 + 60 * i, f"{h}:{20 * i:02d}-{h}:{20 * i + 19}"), cell(x + 220, 200 + 60 * i, n))]
        self.learn(self.a, [cell(600, 20, "12.31/01.01"), *one(50, "DAY1", 16), *one(550, "DAY 2", 17)])
        self.assertEqual([([tuple(d) for d in t["dates"]], t["items"][0][0]) for t in pics.tables(pics.notes(self.store, self.a)) if not t.get("grid")], [([(12, 31)], 960), ([(1, 1)], 1020)])

    def test_the_date_above_the_table_counts_more_than_the_one_below(self):
        rows = lambda *more: [cell(400, 100, "1月2日")] + [r for i, n in enumerate(("PHNX", "Meltic", "SeaFoam")) for r in (cell(100, 200 + 60 * i, f"12:{20 * i:02d}-12:{20 * i + 19}"), cell(400, 200 + 60 * i, n))] + list(more)
        dates = lambda *more: [sorted(map(tuple, t["dates"])) for t in tt.read_tables(rows(*more), SIZE) if not t.get("grid")]
        self.assertEqual(dates(cell(100, 900, "1.01-01.02某某会展中心")), [[(1, 2)]])
        self.assertEqual(dates(cell(400, 230, "1月3日")), [[(1, 2), (1, 3)]])  # 夹在表中间的，说不准

    def test_one_meeting_time_for_everybody_is_not_one_groups(self):
        """三个团一排，最底下只写了一个「全场后特 15:00-17:00」：不挂在正上方那个团下面。"""
        rows = lambda *more: [r for i, n in enumerate(("PHNX", "Meltic", "SeaFoam", "ANNYX", "idolzoo", "StarLight")) for r in (cell(100 + 300 * (i % 3), 100 + 200 * (i // 3), n), cell(100 + 300 * (i % 3), 150 + 200 * (i // 3), f"13:{10 * i:02d}-13:{10 * i + 9:02d}"))] + list(more)
        perks = lambda *more: [bool(i[3]) for t in tt.read_tables(rows(*more), SIZE) if t.get("grid") for i in t["items"]]
        self.assertEqual(perks(cell(400, 440, "15:00-17:00")), [False] * 6)
        self.assertEqual(perks(*(cell(100 + 300 * (i % 3), 185 + 200 * (i // 3), "15:00-17:00") for i in range(6))), [True] * 6)

    def test_a_new_group_read_twice_the_same_stays(self):
        """阵容和团名池里都没有的团：两遍读得一样就不动它，不拿没上台的团顶替；读得不一样的听放大的那遍。"""
        line = ["PHNX", "Meltic", "SeaFoam", "ANNYX", "idolzoo", "StarLight", "MoonArc", "ARCHE PIECE"]
        ev = {"date": "2027-01-02", "start": "13:00", "open": None, "lineup": line, "sources": []}
        def table(name, sure):
            rows = [cell(100, 100 + 60 * i, f"13:{5 * i:02d}-13:{5 * i + 5:02d} {n}") for i, n in enumerate(line[:7])]
            return tt.read_tables([*rows, [*cell(100, 520, f"13:35-13:40 {name}")[:2], sure]], SIZE)
        last = lambda a, b=None: tt.fit(table(*a), ev, True, Pool({}), table(*b) if b else ())[0][-1]["n"]
        self.assertEqual(last(("Azurerift", 0.98)), "Azurerift")
        self.assertEqual(last(("Azurerift", 0.9), ("Azurerift", 0.97)), "Azurerift")
        self.assertEqual(last(("狂想天外刷团", 0.95), ("狂想天外剧团", 0.99)), "狂想天外剧团")

    def test_two_letters_the_wrong_way_round(self):
        """「StarFiary」@ 到了一个陌生账号，也还是 StarFairy；常见程度差不多的两个团不混在一起。"""
        uid = {"StarFairy": "1", "StarFiary": "2"}.get
        self.assertEqual(Pool({"StarFairy": 39, "StarFiary": 2}, uid).right("StarFiary"), "StarFairy")
        pool = Pool({"黑夜星Stern": 6, "Komet": 5}, {"黑夜星Stern": "7", "Komet": "8"}.get)  # 票面上「rn」抄成了「m」
        self.assertEqual([pool.right(n) for n in ("黑夜星Stem", "黑夜星Stern", "Komet", "Kom")], ["黑夜星Stern", "黑夜星Stern", "Komet", "Kom"])
        self.assertEqual([Pool({}).right(n) for n in ("RightNow_idol", "StarX", "And", "Arena组合", "Andy")], ["RightNow!!", "StarXross", "And&", "Arena", "Andy"])
        self.assertEqual(Pool({"StarFairy": 10, "StarFiary": 8}, uid).right("StarFiary"), "StarFiary")

    def test_one_group_one_spelling(self):
        """各场写得不一样的，网页上统一；账号名里放不下的符号照海报；研修生、同一个账号下的另一个团不合并。"""
        n = {"SeaFoam": 44, "Rever": 34, "PON": 34, "夢響YUMEHIBIKI": 6, "YUMEHIBIKI": 13, "Last_Calling": 20, "LIBER_SIX": 9, "虫信号_BugEyEs": 27, "0nline": 24, "0n!ine": 19, "信号灯Colorful": 9, "信号灯Joyful": 5, "甲团": 9, "甲团研修生": 3, "星辰": 9, "星辰PROJECT": 5, "澪澪mio": 31}
        u = {"SeaFoam": 1, "Rever": 2, "PON": 3, "夢響YUMEHIBIKI": 4, "YUMEHIBIKI": 4, "Last_Calling": 5, "LIBER_SIX": 6, "虫信号_BugEyEs": 7, "0nline": 8, "0n!ine": 8, "信号灯Colorful": 9, "信号灯Joyful": 9, "甲团": 10, "甲团研修生": 10, "星辰": 11, "星辰PROJECT": 11, "澪澪mio": 12}
        homes = {norm_name(k): str(v) for k, v in u.items()}
        pool, shown = Pool(n, lambda x: homes.get(norm_name(x))), Counter(["Seafoam", "SeaFoam", "Rêver", "Rever", "PON!", "夢響YUMEHIBIKI", "Last_Calling", "LastCalling", "LIBER_SIX", "虫信号_BugEyEs", "0nline", "0n!ine", "信号灯Joyful", "甲团研修生", "星辰PROJECT", "澪澪MIO", "Rêver & 甲团", "没见过的团", "PON 小雪生日SP"])
        self.assertEqual([pool.usual(x, shown) for x in shown], ["SeaFoam", "SeaFoam", "Rêver", "Rêver", "PON!", "YUMEHIBIKI", "LastCalling", "LastCalling", "LIBER_SIX", "虫信号BugEyEs", "0n!ine", "0n!ine", "信号灯Joyful", "甲团研修生", "星辰PROJECT", "澪澪MIO", "Rêver & 甲团", "没见过的团", "PON 小雪生日SP"])

    def test_the_spelling_stays_after_the_show(self):
        """海报上写「甲团Alpha!」的那场演完就不在网页上了，别的场次的写法不跟着变回账号名；只见过一回的大小写、找不到主页的写法，不换过去。"""
        from radar.cloud import spell
        n, homes = {"甲团Alpha": 30, "乙团_Beta": 20, "丙团gamma": 40, "丁团Delta": 30}, {"甲团alpha": "1", "乙团beta": "2", "乙团_beta": "2", "丙团gamma": "3", "丁团delta": "4"}
        past = [{"city": "广州", "lineup": ["甲团Alpha!", "乙团Beta", "丁团Dèlta"]}, {"city": "上海", "lineup": ["甲团Alpha!", "丙团Gamma"]}, *({"city": "上海", "lineup": ["丙团gamma"]} for _ in range(5)), {"city": "香港", "lineup": ["丙团Gamma"]}]
        e = {"city": "广州", "lineup": ["甲团Alpha", "乙团_Beta", "丙团gamma", "丁团Delta"]}
        spell([e], Pool(n, lambda x: homes.get(norm_name(x))), past)
        self.assertEqual(e["lineup"], ["甲团Alpha!", "乙团Beta", "丙团gamma", "丁团Delta"])

    def test_a_sign_before_the_name(self):
        """账号名「某某正负零」，海报上写「±某某」：正负号也是名字里的。"""
        homes = {"zoo": "1", "zoo正负零": "1", "正负零zoo": "1"}
        pool, shown = Pool({"Zoo": 30, "Zoo正负零": 12, "±Zoo": 9}, lambda x: homes.get(norm_name(x))), Counter(["Zoo正负零", "±Zoo", "Zoo"])
        self.assertEqual({pool.usual(x, shown) for x in shown}, {"±Zoo"})

    def test_only_the_marks_differ(self):
        """港澳台的名字不经过团名池，只差符号、假名大小的也统一；太短的、字不同的不动。"""
        from radar.cloud import spell
        ev = lambda city, *names, **k: {"city": city, "lineup": [*names], **k}
        events = [ev("台湾", "月宵◇クレシエンテ", "Flora Fiore", "ECHO", who={"Flora Fiore": "https://x.com/f"}), ev("台湾", "月宵◇クレシェンテ", "Flora・Fiore", "StarEcho", tt=[{"rows": [{"n": "Flora Fiore"}]}]), ev("香港", "Stardust Novel", "PON!", "Right Now", who=1),
                  ev("香港", "Stardust☆Novel", who=1), ev("上海", "PON", "RightNow!!", out={"RightNow!!": "x"})]
        spell(events, Pool({}))
        self.assertEqual([e["lineup"] for e in events], [["月宵◇クレシェンテ", "Flora・Fiore", "ECHO"], ["月宵◇クレシェンテ", "Flora・Fiore", "StarEcho"], ["Stardust☆Novel", "PON!", "RightNow!!"], ["Stardust☆Novel"], ["PON", "RightNow!!"]])
        self.assertEqual(events[0]["who"], {"Flora・Fiore": "https://x.com/f"})
        self.assertEqual((events[1]["tt"][0]["rows"], events[4]["out"]), ([{"n": "Flora・Fiore"}], {"RightNow!!": "x"}))

    def test_half_a_bracket_is_a_heart(self):
        from radar.pool import tidy
        self.assertEqual([tidy(x) for x in ("Neo(Pop", "蝴蝶空鏡(仅27)", "某团(仅")], ["Neo Pop", "蝴蝶空鏡", "某团"])

    @mock.patch.object(pics, "now", lambda: dt.datetime(2026, 12, 20))
    def test_volume_numbers_are_not_days(self):
        self.assertEqual(pics.find_days(["预售票9.9/现场票28", "12.2H(SUN)", "12.26SAT"]), {(12, 26), (12, 27)})  # 花体的 7 读成了 H，按星期几补回来
        self.assertEqual([pics.find_days([x]) for x in ("12.2O(SUN)", "12.2H", "1.H(THU)")], [{(12, 20)}, set(), set()])
        self.assertEqual(pics.find_days(["4.5小时超长舞台", "2.5次元", "地铁5/6号线", "12.27 6小时"]), {(12, 27)})
        self.assertEqual([pics.find_days([x]) for x in ("12.27 万代南梦宫上海文化中心", "12.27万达广场", "12/31 万象城", "12.26 次元裂缝", "1.2万人", "1.2米以下免票", "2.5 次元")], [{(12, 27)}, {(12, 27)}, {(12, 31)}, {(12, 26)}, set(), set(), set()])
        self.assertEqual(pics.find_days(["Shikisai Vo1.4", "VOL.12", "2026.12.27"]), {(12, 27)})

    def test_more_ways_to_write_the_doors(self):
        ev = {**self.events[0], "start": None, "open": None}; name = ev["title"] = "某某的演出名字"
        for lines, want in ((("12:45", "OPEN", "2026年12月26日", "13:00", "START"), ("12:45", "13:00")), (("DPEN 17:30", "SIARI 17:45"), ("17:30", "17:45")),
                            (("12:45", "OPEN", "2026年12月26日", "START 13:00"), ("12:45", "13:00")), (("SOPEN12:00START12:20",), ("12:00", "12:20")),
                            (("【12月26日】演出13:00~13:30签售14:00~17:00", "【12月27日】演出12:00~12:30"), (None, "13:00"))):
            self.says(self.a, name, "2026.12.26", *lines); self.assertEqual(pics.doors(ev, self.store), want, lines)

    def test_stages_go_by_their_names(self):
        ev = {**self.events[0], "venue": "某某空间(mini厅、pro厅)某市某区某路8号"}
        two = [{"pic": self.a, "rows": []}, {"pic": self.b, "rows": []}]
        self.says(self.a, "PRO厅", "某某空间"); self.says(self.b, "MINI厅", "某某空间")
        pics.halls(ev, two, self.store); self.assertEqual([t["hall"] for t in two], ["PRO厅", "MINI厅"])
        for more, want in ((("开场11:3012:00开演",), [["11:10", "11:40"], ["11:30", "12:00"]]), (("开场 11:10 | 11:40 开演",), [None, None]), ((), [None, None])):  # 两个舞台不是同时开门的，各写各的
            two = [{"pic": self.a, "rows": []}, {"pic": self.b, "rows": []}]
            self.says(self.a, "PRO厅", "某某空间", "开场11:10|11:40开演"); self.says(self.b, "MINI厅", "某某空间", *more)
            pics.halls(ev, two, self.store); self.assertEqual([t.get("at") for t in two], want)
        one = [{"pic": self.a}, {"pic": self.b}]; self.says(self.b, "某某空间")
        pics.halls(ev, one, self.store); self.assertNotIn("hall", one[0])

    def test_the_same_table_posted_twice(self):
        names = lambda x: [*self.table()[:4], cell(400, 200, "午前4时"), cell(400, 260, x), cell(400, 320, "Meltic")]
        self.events[0]["lineup"] = ["午前4时", "Meltic"]
        self.learn(self.a, names("Qzvb")); self.learn(self.b, names("PHNX"))
        got = pics.timetable(self.events[0], self.store, self.events, POOL)
        self.assertEqual([[r["n"] for r in t["rows"]] for t in got], [["午前4时", "PHNX", "Meltic"]])


if __name__ == "__main__":
    unittest.main()
