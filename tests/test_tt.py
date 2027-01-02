import datetime as dt
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from radar import pics, tt
from radar.pics import Pics
from radar.pool import Pool
from radar.store import MEND, Store, redrawn
from radar.tt import moves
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


class Quit(unittest.TestCase):
    def test_whose_slot_it_is(self):
        """「FiNA夢三周年sp」是 FiNA夢 的第二段；「泉生日SP」说的是一个人，认不出是哪个团。"""
        for name, want in (("FiNA夢三周年sp", "FiNA夢"), ("1UP一周年SP", "1UP"), ("Vitaleet三周年sp", "Vitaleet"), ("甲团Alpha+莫莫生日SP", "甲团Alpha"), ("泉生日SP", "泉生日SP"), ("柔柔Ronnie 出道一周年SP", "柔柔Ronnie 出道一周年SP"), ("三周年sp", "三周年sp"), ("SPARKLE", "SPARKLE")):
            self.assertEqual(tt.whose(name), want)

    L = ["绝星悖论", "NovaNyx月蚀誓", "Astra", "终电爱丽丝", "Aunova", "鳴ル神"]

    def test_who_cannot_come(self):
        for text, want in (
            ("很遗憾的告知各位，Aunova因不可抗力无法出席本场活动，特此通知", ["Aunova"]), ("原定嘉宾Astra、鳴ル神和Aunova已无法正常出席", ["Aunova", "鳴ル神", "Astra"]),
            ("因终电爱丽丝成员个人行程安排原因无法出席本次活动，出演团体更新如下", ["终电爱丽丝"]), ("绝星悖论出席取消勿跑空‼️", ["绝星悖论"]), ("NovaNyx因故缺席12.26的演出", ["NovaNyx月蚀誓"]),
            ("终电爱丽丝照常出演，Aunova无法出席", ["Aunova"]), ("取消出演团体：Aunova、Astra", ["Aunova", "Astra"]), ("缺席：Aunova", ["Aunova"]), ("因不可抗力，AUNOVA 退出本次演出", ["Aunova"]), ("由于行程冲突，@Aunova_Official 无法出席", ["Aunova"]), ("@Aunova_Official 因行程冲突无法出席", ["Aunova"]),
        ):
            self.assertEqual(tt.quitters(text, self.L), want, text)

    def test_the_rest_still_come(self):
        for text in ("Aunova成员小A因身体原因无法出席", "Aunova的小A因身体原因无法出席", "Aunova 小A因身体原因无法出席", "如Aunova因故无法出席，恕不退票", "Aunova将于今晚登场！无法到场的朋友可以看直播",
                     "观众如无法到场可转让门票。Aunova 18:30登场", "Astral因故无法出席", "Aunova因行程原因无法参加本次特典会", "由于@冰冰koori_Aunova 突发高烧，需缺席周六演出与特典会", "【通知】@兔兔Poppy-Aunova 因身体不适将缺席今日活动", "出演阵容：Astra、Aunova\n部分粉丝无法到场"):
            self.assertEqual(tt.quitters(text, self.L), [], text)
        self.assertEqual(tt.quitters("我们因成员身体原因无法参加12.26的演出", self.L, "Astra"), ["Astra"])
        sick = "【病休通知】\n因成员身体不适,Vow!将遗憾缺席12.31跨年活动。\n2027.1.1 将正常演出。"  # 团名自己带着感叹号
        self.assertEqual(tt.quitters(tt.quitting(sick), [*self.L, "Vow!"], "Vow!"), ["Vow!"])
        self.assertEqual(tt.quitters("期待Aunova!Astra因故缺席", self.L), ["Astra"])
        self.assertEqual([tt.quitting(t) for t in ("三款限定设计,完整构成。 不拆分,不缺席。", "如您1月30日前无法到场退换,请联系客服邮寄特典券。", "Aunova不得不缺席")], ["", "", "Aunova不得不缺席"])
        self.assertEqual(tt.quitters("我们的小A因身体不适无法参加12.26的演出", self.L, "Astra"), [])

    def test_who_is_on_tonight(self):
        """「仅1.2日」只算那天；经纪公司不是团；专场没写阵容也知道是谁。"""
        e = {"date": "2027-01-01", "title": "起承转合", "sources": [], "lineup": ["DARENANO_ (仅1.2日)", "甲(仅1)", "空絵shiroi (仅跨年sp出演)", "银河系偶像事务所", "尼比鲁驻地球事务所", "MOD(24)"]}
        self.assertEqual(tt.tonight(e), ["甲", "空絵shiroi", "尼比鲁驻地球事务所", "MOD(24)"])
        self.assertEqual(tt.tonight({**e, "date": "2027-01-02"})[0], "DARENANO")
        self.assertEqual(tt.tonight({**e, "lineup": ["甲", "ﾟ･*:.｡..｡.:*･'･*:.｡･゜ﾟ･*"]}), ["甲"])
        self.assertEqual([tt.tonight({**e, "day": d, "lineup": ["甲(DAY2)"]}) for d in ("DAY1", "DAY2", None)], [[], ["甲"], ["甲"]])
        own = lambda title, who, kind="团体": tt.tonight({"date": "2027-01-01", "title": title, "lineup": [], "sources": [{"kind": kind, "author": who}]})
        self.assertEqual(own("月に誓う、二人の歌 午前4時 2ND ANNIVERSARY ONEMANLIVE", "午前4時_official"), ["午前4時"])
        self.assertEqual(own("ReNus&云梦 跨年twoman live", "ReNus_Official"), ["ReNus", "云梦"])
        self.assertEqual(own("🍄MOGUMOGU生长计划16🍄", "MOGUMOGU_Official"), ["MOGUMOGU"])
        self.assertEqual([own("KISS THE YEAR", "一骑当千OneKiss"), own("夏至 主催演出", "夏至Official"), own("黑塔生诞祭", "DOKICLUB_official", "主催")], [[], [], []])
        one = {"date": "2027-01-01", "title": "KISS THE YEAR", "lineup": [], "sources": [{"kind": "团体", "author": "一骑当千OneKiss", "one": 1}]}
        self.assertEqual(tt.tonight(one), ["一骑当千OneKiss"])  # 正文写了是专场
        self.assertEqual(tt.playing({**e, "out": {"甲": "u"}}), ["空絵shiroi", "尼比鲁驻地球事务所", "MOD(24)"])


class Reader(unittest.TestCase):
    def fit(self, rows, ev=None, sole=True, groups=()):
        return tt.fit(tt.read_tables(rows, SIZE), ev or event(), sole, list(groups))

    def test_two_stages_on_one_poster(self):
        """照片一格一格摆着，下半张是「7F 外场」，时间又从头来：是另一个舞台，两张表都要。没有小标题的，是读错了钟点。"""
        clock = lambda m: f"{m // 60}:{m % 60:02d}"
        def poster(head):
            rows, team = [cell(600, 100, "12.26"), cell(700, 180, "主舞台")], lambda k: "甲乙丙丁戊己庚辛壬癸子丑"[k] * 3 + "团"
            for k in range(8):
                x, y, at = 100 + 400 * (k % 4), 400 + 300 * (k // 4), 1035 + 15 * k
                rows += [cell(x, y, team(k)), cell(x, y + 45, f"{clock(at)}-{clock(at + 15)}")]
            rows += [cell(700, 850, head)] if head else []
            for k in range(4):
                x, at = 100 + 400 * k, 1095 + 15 * k
                rows += [cell(x, 1050, team(8 + k)), cell(x, 1095, f"{clock(at)}-{clock(at + 15)}")]
            return self.fit(rows, event(start="17:15", lineup=[team(k) for k in range(12)]))
        got = brief(poster("7F 外场"))
        self.assertEqual([len(t) for t in got], [8, 4])
        self.assertEqual((got[0][0], got[0][-1], got[1][0], got[1][-1]), ((1035, 1050, "甲甲甲团"), (1140, 1155, "辛辛辛团"), (1095, 1110, "壬壬壬团"), (1140, 1155, "丑丑丑团")))
        self.assertEqual([len(t) for t in brief(poster(""))], [8])

    def test_a_volume_is_not_a_day(self):
        """「Vol.02」认成「Vo1.02」：不是 1 月 2 日，这张表只算 1 月 3 日那场的。"""
        cell = lambda x, y, t: [[x, y, x + 20 * len(t), y + 30], t, 0.99]
        rows = [cell(30, 50, "Vo1.02"), cell(300, 100, "2027.1.3"), *(c for i in range(5) for c in (cell(100, 200 + 60 * i, f"团体{'甲乙丙丁戊'[i]}"), cell(500, 200 + 60 * i, f"13:{10 * i:02d}-13:{10 * i + 10:02d}")))]
        self.assertEqual({d for t in tt.read_tables(rows, [1000, 1000]) for d in t["dates"]}, {(1, 3)})

    def test_a_watermark_over_the_last_digit(self):
        rows = [{"a": 660 + 25 * i, "b": 685 + 25 * i, "n": f"团{i}", "pa": 700 + 25 * i, "pb": 800 + 25 * i} for i in range(6)]
        want = rows[5]["pb"]
        rows[5]["pb"] += 3
        tt._even(rows)
        self.assertEqual(rows[5]["pb"], want)
        rows[5]["pb"] += 38  # 差得多的不是看错
        tt._even(rows)
        self.assertEqual(rows[5]["pb"], want + 38)

    def test_only_an_area_means_after_the_show(self):
        names = [A, B, C, D, "戊团Epsilon", "己团Zeta"]
        rows = [cell(400, 40, "2026.12.26"), cell(650, 150, "平行特典会(场外)"), cell(900, 150, "终演后特典会(场内)")]
        rows += [x for i, n in enumerate(names) for x in (cell(100, 200 + 60 * i, n), cell(400, 200 + 60 * i, f"17:{10 * i:02d}-17:{10 * i + 9:02d}"))]
        rows += [cell(650, 200 + 60 * i, f"17:{30 + 5 * i}-18:{30 + 5 * i},{z}区") for i, z in ((0, "A"), (1, "C"), (3, "A"))]
        rows += [cell(900, 200 + 60 * i, z) for i, z in ((2, "F区"), (4, "口区"), (5, "C区"))] + [cell(300, 640, "终演后特典会于19:00-21:00场内举行")]
        got, = self.fit(rows, event(lineup=names))
        self.assertEqual([(r["p"], r["pa"], r["pb"]) for r in got], [("A区", 1050, 1110), ("C区", 1055, 1115), ("F区", 1140, 1260), ("A区", 1065, 1125), ("D区", 1140, 1260), ("C区", 1140, 1260)])

    def test_three_stages_whose_rows_do_not_line_up(self):
        """几个舞台并排、行距各不相同：一栏一栏地读，谁也不串到别的舞台去。「平特0」是 O 区，「前特P」照写。"""
        size, rows, want = [1500, 2600], [cell(1000, 60, "12月26日")], []
        for k, (long, gap) in enumerate(((25, 62), (20, 53), (15, 45))):
            x = 60 + 480 * k
            rows += [cell(x + 20, 300, "演出"), cell(x + 330, 300, "特典")]
            for i in range(10):
                a, y, z = 1020 + long * i, 400 + gap * i, "ABCDEFGHJKLMNO"[(4 * i + k) % 14]
                f = lambda v: f"{v // 60}:{v % 60:02d}"
                rows += [[[x, y, x + 120, y + 26], f"{f(a)}-{f(a + long)}", 1.0], [[x + 135, y - 12, x + 250, y + 12], f"{'甲乙丙'[k]}{'子丑寅卯辰巳午未申酉'[i]}团", 1.0], [[x + 137, y + 12, x + 230, y + 34], f"Team{chr(65 + k)}{chr(75 + i)}", 1.0],
                         [[x + 280, y, x + 380, y + 26], f"{f(a + 40)}~{f(a + 130)}", 1.0], [[x + 390, y, x + 450, y + 26], ("前特P" if i == 9 else f"平特{z}").replace("O", "0"), 1.0]]
                want.append((a, "甲乙丙"[k] + "子丑寅卯辰巳午未申酉"[i], "前特P" if i == 9 else f"平特{z}"))
        got = [t for t in tt.read_tables(rows, size) if not t.get("grid")]
        self.assertEqual([len(t["items"]) for t in got], [10, 10, 10])
        for i, (a, n, z) in zip((i for t in got for i in t["items"]), want):
            self.assertEqual((i[0], n in i[2] or f"Team{chr(65 + '甲乙丙'.index(n[0]))}{chr(75 + '子丑寅卯辰巳午未申酉'.index(n[1]))}" in i[2], i[4]), (a, True, z))

    def test_columns_win_over_cells_without_a_lineup(self):
        """还不知道有谁的一场，也照一栏一栏的读，不拿横着凑成的一格一格。"""
        table = {"dates": [(12, 26)], "items": [[1020 + 20 * i, 1040 + 20 * i, n, None, ""] for i, n in enumerate((A, B, C, D))]}
        cells = {"dates": [(12, 26)], "grid": True, "items": [[1020 + 5 * i, 1025 + 5 * i, "", None, "", [(9, n)], []] for i, n in enumerate((A, B, C))]}
        self.assertEqual(brief(tt.fit([table, cells], event(lineup=[]), True, [A, B, C, D])), [[(1020 + 20 * i, 1040 + 20 * i, n) for i, n in enumerate((A, B, C, D))]])

    def test_the_words_beside_the_names(self):
        """右边写着「平行特典」「终演后特典」；最底下「终演后特时间:18:30-20:00」是大家共用的；「A3」「上1」是在哪一桌。"""
        names = [A, B, C, D, "戊团Epsilon", "Meta"]
        table = lambda right: [cell(400, 40, "2026.12.26")] + [x for i, n in enumerate(names) for x in (cell(100, 200 + 60 * i, f"17:{10 * i:02d}-17:{10 * i + 9:02d}"), cell(400, 200 + 60 * i, n), *right(i))]
        got, = self.fit(table(lambda i: [cell(700, 200 + 60 * i, "平行特典" if i < 3 else "终演后特典")]), event(lineup=names))
        self.assertEqual([(r["n"], r["p"]) for r in got], [(n, "平特" if i < 3 else "终特") for i, n in enumerate(names)])
        got, = self.fit(table(lambda i: [cell(700, 200 + 60 * i, f"17:{30 + i}-19:{i:02d}", w=180), cell(900, 200 + 60 * i, f"{'ABC'[i]}区")] if i < 3 else [cell(700, 200 + 60 * i, f"终演后特{'ABC'[i - 3]}区")]) + [cell(300, 600, "终演后特时间:18:30-20:00")], event(lineup=names))
        self.assertEqual([(r["pa"], r["pb"], r["p"]) for r in got][2:], [(1052, 1142, "C区"), (1110, 1200, "终演后特A区"), (1110, 1200, "终演后特B区"), (1110, 1200, "终演后特C区")])
        got, = self.fit(table(lambda i: [cell(700, 200 + 60 * i, "18:30-20:00", w=180), cell(900, 200 + 60 * i, ("A3", "C1", "上1", "上2", "走廊", "B2")[i])]), event(lineup=names))
        self.assertEqual([r["p"] for r in got], ["A3", "C1", "上1", "上2", "走廊", "B2"])

    def test_the_meet_and_greet_row(self):
        """名字写在左边的表，最底下「特典会 18:00-20:00」「终演特典时间 …」也留着；一格一格的海报也一样。"""
        rows = [cell(400, 40, "2026.12.26")] + [x for i, n in enumerate((A, B, C, D)) for x in (cell(100, 200 + 60 * i, n), cell(500, 200 + 60 * i, f"17:{10 * i:02d}-17:{10 * i + 9:02d}"))]
        for name in ("特典会", "终演特典时间"):
            got, = self.fit(rows + [cell(100, 440, name), cell(500, 440, "18:00-20:00")])
            self.assertEqual({k: v for k, v in got[-1].items() if k != "n"} | {"n": got[-1]["n"]}, {"a": 1080, "b": 1200, "n": name, "rest": 1})
        cells = [x for i, n in enumerate((A, B, C, D)) for x in (cell(100 + 400 * (i % 2), 200 + 300 * (i // 2), n), cell(100 + 400 * (i % 2), 400 + 300 * (i // 2), f"17:{10 * i:02d}-17:{10 * i + 9:02d}", w=170))]
        got, = self.fit(cells + [cell(200, 900, "特典会"), cell(300, 900, "18:00-20:00", w=170)])
        self.assertEqual([(r["n"], r.get("rest")) for r in got][3:], [(D, None), ("特典会", 1)])

    def test_two_captions_read_as_one(self):
        """左右两格的名字粘成了一段：在中间断开。"""
        cells = [x for i, n in enumerate((A, B, C, D)) for x in (*([cell(100 + 400 * (i % 2), 200 + 300 * (i // 2), n, w=170)] if i < 2 else []), cell(100 + 400 * (i % 2), 400 + 300 * (i // 2), f"17:{10 * i:02d}-17:{10 * i + 9:02d}", w=170))]
        got, = self.fit(cells + [cell(90, 500, f"{C} {D}", w=590)])
        self.assertEqual([r["n"] for r in got], [A, B, C, D])

    def test_trainees_are_not_the_group(self):
        self.assertEqual((tt.who("Meltic研修生", [], [C]), tt.who("Meltic", [], [C]), tt.who("Meltic研修", [C], [C])), (None, C, C))

    def test_a_separate_list_of_perks_on_the_right(self):
        """右边那一栏是全场共用的「特典会安排」，跟左边的演出顺序不是一行对一组：不配给团体。"""
        rows = [cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, f"{17 + i // 3}:{20 * (i % 3):02d}-{17 + (i + 1) // 3}:{20 * ((i + 1) % 3):02d}") for i in range(5)]
        rows += [cell(300, 200 + 60 * i, n) for i, n in enumerate((A, B, C, D, "戊团Epsilon"))] + [cell(650, 150, "特典会")]
        rows += [cell(650, 200, "16:30-17:30"), cell(650, 260, "17:00-18:30"), cell(650, 320, "17:30-19:00")]
        got, = self.fit(rows, event(lineup=[A, B, C, D, "戊团Epsilon"]))
        self.assertEqual(([r["n"] for r in got], [r for r in got if "pa" in r]), ([A, B, C, D, "戊团Epsilon"], []))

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

    def test_a_full_date_is_not_a_time(self):
        """「2026.12.31」不是 12:31；开始、结束各占一列。"""
        rows = [cell(400, 40, "2026.12.31 星期四")] + [cell(x, 200 + 60 * i, t) for i, (n, a, b) in enumerate(((A, "19:30", "19:45"), (B, "19:45", "20:00"), (C, "20:00", "20:15"), (D, "20:15", "20:30"), ("最后的歌声+新年好运", "20:30", "20:45"))) for x, t in ((100, n), (500, a), (700, b))]
        got = self.fit(rows, event(date="2026-12-31", start="19:30"))
        self.assertEqual(brief(got)[0], [(1170, 1185, A), (1185, 1200, B), (1200, 1215, C), (1215, 1230, D), (1230, 1245, "最后的歌声+新年好运")])
        self.assertEqual([r.get("rest") for r in got[0]], [None] * 4 + [1])

    def test_a_colon_too_thin_to_read(self):
        """照片底下写时间：「14:55-1515」「1515-1535」漏了冒号。「2026-2027」是年份。"""
        self.assertEqual([tt._clean(x) for x in ("14:55-1515", "1515-1535", "1535-16:00", "2026~2027", "0101-0102", "16:00-1745")], ["14:55-15:15", "15:15-15:35", "15:35-16:00", "2026~2027", "0101-0102", "16:00-17:45"])
        self.assertEqual([tt._clean(x) for x in ("19:30-202PON_official", "19:30-202@某某", "19:30-23某团_official", "19:30-202场内")], ["19:30-20:20", "19:30-20:20", "19:30-23某团_official", "19:30-202场内"])  # 最后一位被微博水印压住了

    def test_three_photos_set_left_and_right(self):
        """三组的小海报：照片左右错开，名字和时间贴在各自的照片底下。"""
        rows = [cell(20, 20, "入场时间:14:45"), cell(770, 676, A, 230, 60), cell(790, 751, "14:55-1515", 200, 60), cell(300, 1041, "CROSS", 280, 80), cell(200, 1111, B, 460, 60), cell(335, 1193, "1515-1535", 200, 60),
                cell(980, 1533, "琉璃生日SP", 200, 60), cell(970, 1606, "1535-16:00", 210, 60), cell(1238, 2235, "@某某事务所", 350, 50)]
        got = tt.fit(tt.read_tables(rows, (1600, 2302)), event(start="14:55", lineup=[B, A, "琉璃生日SP"]), True, [A, B])
        self.assertEqual([(r["a"], r["b"], r["n"]) for r in got[0]], [(895, 915, A), (915, 935, B), (935, 960, "琉璃生日SP")])
        both = lambda **kw: tt.fit(tt.read_tables(rows, (1600, 2302)), event(**{"start": "14:55", "lineup": [B, A, "琉璃生日SP"], **kw}), False, [A, B])  # 同一条帖子里还有一场
        self.assertEqual((len(both()[0]), both(start="14:45"), both(lineup=[A, B, C, D])), (3, [], []))

    def test_a_bonus_that_only_says_when_it_begins(self):
        """地偶唱完办特典，台上接着 DJ：「18:00 特典会」夹在中间；最右下角「@某某-Project」是图片的水印。"""
        rows = [cell(60, 100, "17:00-17:20"), cell(320, 100, A), cell(60, 140, "17:20-17:40"), cell(320, 140, B), cell(60, 180, "17:40-18:00"), cell(320, 180, C), cell(160, 220, "18:30", 76), cell(320, 220, "特典会"),
                cell(60, 260, "18:00-18:10"), cell(320, 260, "换气时间"), cell(60, 300, "18:10-19:10"), cell(320, 300, "DJ阿云", 120), cell(60, 340, "19:10-20:00"), cell(320, 340, "Seki", 80), cell(402, 344, "@某某-Project")]
        got = self.fit(rows)[0]
        self.assertEqual([(r["a"], r["b"], r["n"], r.get("rest")) for r in got], [(1020, 1040, A, None), (1040, 1060, B, None), (1060, 1080, C, None), (1080, 1090, "换气时间", 1), (1090, 1150, "DJ阿云", None), (1110, None, "特典会", 1), (1150, 1200, "Seki", None)])

    def test_perks_at_the_gate_and_the_encore(self):
        """「检票口E 17:40~19:10」是特典；最底下「18:00 返场安可」只写了几点开始。"""
        rows = [cell(400, 40, "2026.12.26")] + [cell(x, 200 + 60 * i, t) for i, n in enumerate((A, B, C)) for x, t in ((60, f"17:{20 * i:02d}-{17 + (i == 2)}:{20 * (i + 1) % 60:02d}"), (320, n), (600, f"{('场内A', '检票口E', '检票口E')[i]} {18 + i}:00-{19 + i}:30"))]
        got = self.fit(rows + [cell(60, 380, "18:00"), cell(320, 380, "返场安可!")])[0]
        self.assertEqual([(r["a"], r["b"], r["n"], r.get("pa"), r.get("p")) for r in got], [(1020, 1040, A, 1080, "场内A"), (1040, 1060, B, 1140, "检票口E"), (1060, 1080, C, 1200, "检票口E"), (1080, None, "返场安可!", None, None)])
        for text in ("别的话", D):
            self.assertEqual(len(self.fit(rows + [cell(60, 380, "18:00"), cell(320, 380, text)])[0]), 3, text)

    def test_lines_set_in_the_middle(self):
        """整行居中，长短不一：看中间对不对齐；「特典会」那一行也留着。"""
        lines = ("17:00-17:20演出part1", "17:30-18:30互动1", "18:40-19:00演出part2", "19:00-20:00用餐+特典会", "20:00-21:00特典会")
        got = self.fit([cell(300, 40, "2026.12.26")] + [cell(500 - w // 2, 200 + 110 * i, x, w, 90) for i, (x, w) in enumerate(zip(lines, (900, 720, 910, 930, 740)))], event(lineup=[A]))
        self.assertEqual([(r["a"], r["b"], r["n"], r.get("rest")) for r in got[0]], [(1020, 1040, A, None), (1050, 1110, "互动1", 1), (1120, 1140, A, None), (1140, 1200, "用餐+特典会", 1), (1200, 1260, "特典会", 1)])

    def test_a_lost_name_beside_the_meet_and_greet(self):
        """名字没认出来、旁边写着「特典会」的，还是那一组在演，不是特典。"""
        rows = [cell(400, 40, "2026.12.26")] + [cell(x, 200 + 60 * i, t) for i, n in enumerate((A, B, "", D)) for x, t in ((60, f"{17 + i // 3}:{20 * (i % 3):02d}-{17 + (i > 1)}:{20 * (i + 1) % 60:02d}"), (320, n), (600, "特典会")) if t]
        self.assertEqual([i[2] for i in tt.read_tables(rows, SIZE)[0]["items"]], [A, B, "", D])
        tt.read_tables(rows, SIZE)[0]["items"].clear()  # 读过的记着，给出去的每次是新的一份
        self.assertEqual(len(tt.read_tables(rows, SIZE)[0]["items"]), 4)
        self.assertEqual(brief(self.fit(rows))[0][2], (1060, 1080, C))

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

    def test_one_long_column_of_photos(self):
        """一栏到底的长图：每一格照片上面写名字，正下方写时间，一段接着一段；隔得很开、旁边写着别的字的，还是老办法。"""
        times = ("17:00-17:15", "17:17-17:32", "17:34-17:49", "17:51-18:06")
        tall = lambda step=400, dx=0: [c for i, (t, n) in enumerate(zip(times, (A, B, C, D))) for c in (cell(440, 200 + step * i, n, 120), cell(420 + dx * i, 200 + step * i + 300, t, 160))]
        want = [[(1020, 1035, A), (1037, 1052, B), (1054, 1069, C), (1071, 1086, D)]]
        fit = lambda rows: brief(tt.fit(tt.read_tables(rows, (1000, 2400)), event(), True, [A, B, C, D]))
        self.assertEqual(fit(tall()), want)
        self.assertEqual(tt._tower_of([], []), False)

    def test_the_birthday_girl_is_someone_we_know(self):
        """「某团-莫莫生BSP」是「生日SP」；两遍读出来的人名不一样，听帖子里写过的那一个。"""
        known = Pool({"甲团": 9}, lambda n: None, ["莫莫", "琉璃"])
        self.assertEqual([known.heard(x) for x in ("甲团-莫莫生BSP", "莫莫生日SP", "甲团-默默生BSP", "甲团")], [True, True, False, False])
        rows = [{"a": 930, "b": 950, "n": "甲团-莫莫生BSP"}]
        tt._both(rows, [{"a": 930, "b": 950, "n": "甲团-默默生BSP"}], [], set(), known.heard); self.assertEqual(rows[0]["n"], "甲团-莫莫生BSP")
        tt._both(rows, [{"a": 930, "b": 950, "n": "甲团-琉璃生BSP"}], [], set(), None); self.assertEqual(rows[0]["n"], "甲团-琉璃生BSP")
        names = (A, B, C, "甲团-莫莫生BSP")
        got = tt.fit(tt.read_tables([cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, f"17:{15 * i:02d}-17:{15 * i + 14:02d}") for i in range(4)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate(names)], SIZE), event(), True, known)
        self.assertEqual(got[0][-1]["n"], "甲团-莫莫生日SP")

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

    def across(self, names, times, at=(100, 420, 740), step=150):
        """一格里名字在左、时间在右，一行三格，从左往右接着演。"""
        rows = []
        for i, (n, t) in enumerate(zip(names, times)):
            x, y = at[i % 3], 400 + 100 * (i // 3)
            rows += ([cell(x, y, n, 120)] if n else []) + [cell(x + step, y, t, 140)]
        return rows

    def test_the_caption_beats_the_logo_on_the_photo(self):
        """照片上印着团标，底下写的是「某团+某某生日SP」；中间一行前一格的钟点读错了，后一格也读错了。"""
        names = [A, B, C, D, "Arena", "惑星VORTEX", "Arena+小一生日sP"]
        times = ["17:00-17:20", "17:20-17:40", "17:40-18:00", "15:00-18:20", "16:20-16:40", "18:40-19:00", "19:00-19:40"]
        rows = [r for i, (n, h) in enumerate(zip(["A", B, C, D, "SORAYUME", "惠星VORTEX", names[-1]], times)) for x, y in [(100 + 300 * (i % 3), 300 + 300 * (i // 3))]
                for r in (cell(x, y, n, 200), cell(x, y + 32, h, 200))]
        rows += [cell(110, 760, "ARENA", 180, 60)]
        got = self.fit(rows, event(lineup=[A, B, C, D, "SORAYUME"]), groups=["Arena", "惑星VORTEX"])
        self.assertEqual(brief(got)[0][3:], [(1080, 1100, D), (1100, 1120, "SORAYUME"), (1120, 1140, "惑星VORTEX"), (1140, 1180, "Arena+小一生日SP")])
        self.assertEqual((tt.whose("Arena+小一生日SP"), tt.whose("ANNYX&AKANESP"), tt.whose("A+B"), tt.whose("小一生日SP")), ("Arena", "ANNYX", "A+B", "小一生日SP"))
        self.assertIsNone(tt.match("Wandora", ["PANDORA"], True))

    def test_the_closer_look_decides_a_birthday_name(self):
        look = lambda n, m: [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-{17 + (i == 2)}:{20 * (i + 1) % 60:02d}") for i in range(3)] + [cell(400, 200 + 60 * i, x) for i, x in enumerate((A, n, m))]
        got = tt.fit(tt.read_tables(look("杨宇散生日sppart", "某某生口SP"), SIZE), event(), True, [], tt.read_tables(look("杨宇歆生日sppartl", "某某生口SP"), SIZE))
        self.assertEqual([r["n"] for r in got[0]], [A, "杨宇歆生日SP part1", "某某生日SP"])

    def test_names_left_of_the_time_row_by_row(self):
        names = [A, B, C, D, "PHNX", "MoonArc"]
        times = ["19:30-19:45", "19:45-20:00", "20:00-20:15", "20:15-20:30", "20:35-20:50", "20:50-21:05"]
        got = self.fit(self.across(names, times), event(start="19:30", lineup=names))
        self.assertEqual([[r["n"] for r in t] for t in got], [names])  # 一张表，不是三个舞台，也没有错开一格
        self.assertEqual((got[0][0]["a"], got[0][-1]["b"]), (1170, 1265))

    def test_an_unreadable_name_is_worked_out_from_the_lineup(self):
        names, times = [A, B, C, D, "PHNX", "MoonArc"], ["17:00-17:20", "17:20-17:40", "17:40-18:00", "18:00-18:20", "18:20-18:40", "18:40-19:00"]
        for lineup in (names, ["PHNX", D, A, "MoonArc", C, B]):  # 阵容按上台顺序写的；没按顺序、只剩一个没对上的
            got = self.fit(self.across([A, B, "", D, "PHNX", "MoonArc"], times), event(lineup=lineup))
            self.assertEqual([r["n"] for r in got[0]], names)
        two = self.fit(self.across([A, "", "", D, "PHNX", "MoonArc"], times), event(lineup=["PHNX", D, A, "MoonArc", C, B]))
        self.assertEqual([r["n"] for r in two[0]], [A, D, "PHNX", "MoonArc"])  # 两格都看不清，又没有顺序可依，不乱猜

    def test_reading_twice_keeps_the_better_of_each(self):
        names, times = [A, B, C, D, "PHNX", "MoonArc"], ["17:00-17:20", "17:20-17:40", "17:40-18:00", "18:00-18:20", "18:20-18:40", "18:40-19:00"]
        once = self.across([A, "乱码乱", "", D, "PHNX", "MoonArc"], times)
        again = self.across([A + "x!", B, "nnz", D, "", C], times)
        got = tt.fit(tt.read_tables(once, [1000, 1000]), event(lineup=names), True, [], tt.read_tables(again, [1000, 1000]))
        self.assertEqual([r["n"] for r in got[0]], names)

    def test_a_program_item_is_not_the_missing_group(self):
        rows = [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-17:{20 * i + 19}") for i in range(3)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, B, "跨年特别环节"))]
        self.assertEqual([r["n"] for r in self.fit(rows, event(lineup=[A, B, "花与心事"]))[0]], [A, B, "跨年特别环节"])

    def test_a_group_named_like_a_countdown(self):
        rows = [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-17:{20 * i + 19}") for i in range(3)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, "末日倒计时", B))]
        self.assertFalse(any(r.get("rest") for r in self.fit(rows, event(lineup=[A, "末日倒计时", B]))[0]))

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
        self.assertTrue(tt.is_rest("换气&再入场") and tt.is_rest("大合影") and tt.is_rest("现金红包大掉落❤小知识问答") and not tt.is_rest("终焉蓝星"))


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

    def says(self, pid, *lines, size=(1000, 1500)):
        self.learn(pid, [cell(10, 10 + 60 * i, x) for i, x in enumerate(lines)], size)

    def test_the_wall_calendar_of_a_livehouse(self):
        """场馆整月的演出表：场名、日子都对得上，可那不是哪一场的海报；这一场自己的海报照用。"""
        show = lambda *pids: event(title="星星 Hyper Link Vol.09", sources=[{"kind": "微博", "author": "云朵武汉", "url": "u5", "pics": list(pids)}])
        for day in ("SAT. 20:00", "SUN.13:00"), ("周六 20:00", "周日13:00"):
            self.says(self.a, "一月演出", "云朵 LIVEHOUSE", *(x for n in range(5) for x in (f"{n + 20}", f"某某乐队 {n}", day[n % 2], "¥68/¥88")), "26", "星星 Hyper Link Vol.09", day[0])
            self.assertIsNone(pics.cover(show(self.a), self.store))
        self.says(self.b, "星星 Hyper Link Vol.09", "2026.12.26 SAT", "OPEN 12:00 START 12:30", "云朵 LIVEHOUSE")
        self.assertEqual(pics.cover(show(self.a, self.b), self.store), self.b)

    def test_two_names_read_as_one(self):
        """邮票一样一格一格排的海报，并排两格的团名识字连成了一条：按团名拆开，各归各的钟点。"""
        slot = lambda i: f"{17 + i // 3}:{i % 3 * 20:02d}-{17 + (i + 1) // 3}:{(i + 1) % 3 * 20:02d}"
        rows = [cell(400, 40, "2026.12.26")] + [cell(60 + 240 * (i % 4), 330 + 200 * (i // 4), slot(i), 180) for i in range(8)]
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Eta", "己团Zeta", "庚团Iota", "辛团Kappa"]
        rows += [cell(60 + 240 * i, 290, n, 180) for i, n in enumerate(names[:4])] + [cell(60, 490, "戊团Eta·己团ZETA", 420), cell(530, 490, "庚团Iota辛团Kappa", 430), cell(330, 440, "ZErA", 100)]
        ev = {**self.events[0], "lineup": names}
        self.learn(self.a, rows)
        got = pics.timetable(ev, self.store, [ev], [])
        self.assertEqual([r["n"] for t in got for r in t["rows"]], names)
        book = ["甲团Alpha", "乙团Beta", "甲团Alpha乙团Beta"]
        one = [cell(60, 200, "甲团Alpha乙团Beta", 420), cell(60, 240, "17:00-17:20", 180), cell(300, 240, "17:20-17:40", 180)]
        self.assertEqual(tt.unglue(one, book), one)  # 本来就叫这个名字的不拆
        self.assertEqual([r[1] for r in tt.unglue(one[:2], book[:2])], ["甲团Alpha乙团Beta", "17:00-17:20"])  # 底下只有一个钟点

    def test_one_broken_table_does_not_stop_the_rest(self):
        """哪一场的时间表弄坏了，只有那一场先不放，别的照常；阵容里混进只有符号的名字也不出错。"""
        rows, names = [{"n": n, "a": 600 + 20 * i, "b": 620 + 20 * i} for i, n in enumerate(("甲甲", "乙乙", "丙丙", "丁丁", "戊戊", "XNR", "己己"))], ["甲甲", "乙乙", "丙丙", "丁丁", "戊戊", "･*:.｡", "己己"]
        tt._fill(rows, names, set()); self.assertEqual(rows[5]["n"], "XNR")
        good, bad = {**self.events[0], "id": 1}, {**self.events[0], "id": 2, "date": None}
        self.learn(self.a, self.table())
        with mock.patch.object(pics, "STRICT", False), mock.patch.object(pics, "WOES", {}) as woes:
            self.assertEqual([bool(pics.timetable(e, self.store, [good, bad], [A, B, C])) for e in (good, bad)], [True, False]); self.assertEqual([*woes], [2])

    def test_the_organizers_poster_comes_first(self):
        self.assertEqual(pics.of(self.events[0]), [self.a, self.b, self.c])
        self.assertIsNone(pics.cover(self.events[0], self.store))  # 图上写了什么还不知道
        for p in (self.a, self.b, self.c):
            self.says(p, "2026.12.26")
        self.assertEqual(pics.cover(self.events[0], self.store), self.a)
        self.learn(self.a, self.table())  # 时间表排在海报后面
        self.assertEqual(pics.cover(self.events[0], self.store), self.b)
        self.says(self.b, "2026.12.27")  # 别的日子
        self.assertEqual(pics.cover(self.events[0], self.store), self.c)

    def test_a_video_stands_in_until_the_poster_is_out(self):
        """先发了视频预告：封面那一帧暂时当海报，正式海报一出来就换掉。"""
        film = {"kind": "团体", "author": "甲团", "url": "u1", "pics": [self.a], "still": 1}
        show = lambda *more, **kw: event(title="冬日公演", sources=[film, *more], **kw)
        self.assertIsNone(pics.cover(show(), self.store))  # 还没看过画面上写了什么
        self.says(self.a, "COMING SOON")
        self.assertEqual(pics.cover(show(), self.store), self.a)
        self.assertIsNone(pics.cover(event(title="冬日公演", sources=[{**film, "still": 2}]), self.store))  # 那条视频说了好几场
        self.assertIsNone(pics.cover(show(plan=["甲"]), self.store))
        poster = {"kind": "主催", "author": "乙社", "url": "u2", "pics": [self.b]}
        self.says(self.b, "观众须知")
        self.assertEqual(pics.cover(show(poster), self.store), self.a)
        self.says(self.b, "冬日公演", "2026.12.26")
        self.assertEqual(pics.cover(show(poster), self.store), self.b)
        self.says(self.a, "冬日公演", "2026.12.26")  # 视频画面上也写着这一场，仍然让位给海报
        self.assertEqual(pics.cover(show(poster, lineup=["甲团"]), self.store), self.b)
        self.says(self.a, "2026.12.30")  # 画面上写的是别的日子
        self.assertIsNone(pics.cover(show(), self.store))

    def test_a_cover_has_to_be_about_this_show(self):
        def show(title, date="2026-12-26", lineup=(), author="夏至Official", **kw):
            return event(title=title, date=date, lineup=list(lineup), sources=[{"kind": "主催", "author": author, "url": "u", "pics": [self.a]}], **kw)
        table = [
            (show("夏至 主催演出(名字待公布)"), ["音乐唐人馆", "第29", "@夏至Official"], False),  # 上一场的合影
            (show("惑星VORTEX~定制歌单专场 Special~Oneman Live", "2027-01-07", author="惑星VORTEX"), ["12.23", "2026", "Winter", "2MANLIVE", "@惑星VORTEX"], False),  # 别场的海报
            (show("梦梦2027生诞祭", "2027-02-20"), ["梦梦", "生日应援拍立得", "贩/卖/开/始"], True),  # 正式海报没出以前先用着
            (show("綺麗之花v9", "2026-12-27", ["Dream-Reset", "ECHO", "ReCream", "NoraNeko"]), ["4F平特分布图", "Dream-Reset/ReCream", "ECHO", "NoraNeko"], False),
            (show("KRACK 演出", lineup=["KRACK"]), ["余弦", "爆爆", "发箍+罩衣", "菠萝"], False),
            (show("再登楼·第十层"), ["闪光meki", "第十层", "Lace Dream"], True),
            (show("SPARKLE·未来~SPARKLE 1st Anniversary~", "2026-12-30", author="SPARKLE"), ["mniiversary", "26.12.30@聚一场8号馆"], True),
            (show("真夜中Wisp 四季巡り", "2026-12-29", author="真夜中ELF_Official", start="19:30", venue="Mask 朝阳区东信商业广场"), ["真夜中ELF二周年念演出", "29", "MASK", "东信商业广场", "OPEN19:15START19:30"], True),
            (show("THE INFINITE PARADE OF YUMEHANABI"), ["2026.12.26", "VIP", "全员五寸拍立得"], True),
        ]
        for ev, lines, good in table:
            with self.subTest(ev["title"]):
                self.says(self.a, *lines)
                self.assertEqual(pics.cover(ev, self.store), self.a if good else None)

    def test_a_birthday_picture_stands_in_until_the_poster_is_out(self):
        """只有生日应援图、贺图的：先当封面；正式的海报一出来就换掉。一条里排了好几场的、价目表不用。"""
        shop = {"kind": "团体", "author": "甲团", "url": "u1", "pics": [self.a]}
        show = lambda *more, title="Aoyi 生诞祭", **kw: event(title=title, date="2027-01-10", sources=[shop, *more], **kw)
        self.says(self.a, "01.10 00:00", "AOYI.zip", "贩售开始", "生日应援", "拍立得", size=(1600, 1067))
        self.assertEqual([pics.cover(show(title=t), self.store) for t in ("Aoyi 生诞祭", "冬日公演")], [self.a, None])
        self.says(self.b, "某某拼盘 Vol.3", "2027.01.10", "OPEN 13:00", "Aoyi生诞祭")
        self.assertEqual(pics.cover(show({"kind": "主催", "author": "乙社", "url": "u2", "pics": [self.b]}), self.store), self.b)
        self.assertEqual(pics.cover(show(title="冬日公演", pic=self.c), self.store), self.c)
        self.says(self.b, "冬日公演", "2027.01.10")
        self.assertEqual(pics.cover(show({"kind": "主催", "author": "乙社", "url": "u2", "pics": [self.b]}, title="冬日公演", pic=self.c), self.store), self.b)  # 团体的公式照先顶着，海报出来照样换
        self.says(self.a, "生日宿题", *(f"{n} 80元" for n in range(20)))
        self.assertIsNone(pics.cover(show(), self.store))
        self.says(self.a, "Aoyi生日拍立得", "主题切 ￥66(共20张)", "白边相纸共5张")
        self.assertIsNone(pics.cover(show(), self.store))
        self.says(self.a, "Happy Birthday")  # 图上没写是谁的：这条帖子只说了这一场才算
        with mock.patch.object(self.store, "told_by", side_effect=[1, 3]):
            self.assertEqual([pics.cover(show(plan=["甲团"]), self.store) for _ in range(2)], [self.a, None])

    def test_a_poster_printed_before_the_day_was_changed(self):
        """改期以后海报还印着原来的日子：封面照用，上面的钟点不用。"""
        self.says(self.a, "KISS THE YEAR", "一骑当千Onekiss", "2026年12月31日", "OPEN 20:00 START 20:30")
        ev = event(title="KISS THE YEAR", date="2027-01-01", lineup=["一骑当千OneKiss"], sources=[{"kind": "团体", "author": "一骑当千OneKiss", "url": "u", "pics": [self.a]}])
        self.assertEqual([pics.cover({**ev, "old": old}, self.store) for old in ({}, {"date": "2026-12-30"}, {"date": "2026-12-31"})], [None, None, self.a])
        self.assertEqual(pics.doors({**ev, "old": {"date": "2026-12-31"}}, self.store), (None, None))

    def test_a_title_drawn_by_hand(self):
        """演出名是艺术字，图上只读得出水印：单独一条帖子里唯一的竖图就是海报；横的、写着别的字的、几场共用的不算，正式海报出来照样换。"""
        post = {"kind": "团体", "author": "甲团", "url": "https://weibo.com/7/a", "pics": [self.a]}
        ev = event(title="诡异副本:壹心不乱", date="2027-01-17", lineup=["甲团", "乙团"], sources=[post])
        self.assertIsNone(pics.cover(ev, self.store))
        put = lambda i, **k: self.store.db.execute("INSERT INTO events(id, date, data) VALUES (?, ?, ?)", (i, ev["date"], json.dumps({**{x: v for x, v in ev.items() if x != "id"}, **k})))
        put(901)
        self.says(self.a, "@甲团_Official")
        self.assertEqual(pics.cover(ev, self.store), self.a)
        self.assertIsNone(pics.cover({**ev, "plan": ["甲"]}, self.store))
        self.assertIsNone(pics.cover({**ev, "sources": [{**post, "pics": [self.a, self.b]}]}, self.store))
        self.says(self.b, "2027.1.17", "壹心不乱")
        self.assertEqual(pics.cover({**ev, "sources": [post, {**post, "kind": "主催", "url": "u2", "pics": [self.b]}]}, self.store), self.b)
        self.says(self.a, "余弦", "爆爆", "发箍+罩衣", "菠萝")
        self.assertIsNone(pics.cover(ev, self.store))
        self.store.meta(f"pic:{self.a}", json.dumps({**pics.notes(self.store, self.a), "text": [], "size": [1600, 1066]}))
        self.assertIsNone(pics.cover(ev, self.store))
        self.says(self.a, "@甲团_Official")
        put(902, title="另一场")
        self.assertIsNone(pics.cover(ev, self.store))

    def test_the_photo_schedule_comes_after_the_poster(self):
        """特典时间表上特典写了一遍又一遍，主海报上只提一两次。"""
        self.says(self.a, "12.2H(SUN)", "2F 特典时间", "平特 13:20", "终特 18:40", "3F 特典时间", "特典 19:20")
        self.says(self.b, "2026.12.26", "特典会")
        self.assertEqual(pics.cover(self.events[0], self.store), self.b)

    def test_how_long_a_show_runs(self):
        from radar.tt import guess, hosts
        show = lambda n, **k: {"title": "x", "start": "14:00", "lineup": [f"团{i}" for i in range(n)], "sources": [{"kind": "主催", "author": "甲", "url": "u"}], **k}
        a, b = show(10), show(5)
        self.assertEqual(guess(a, [(hosts(a), 10, 260), (hosts(a), 10, 260)]), 14 * 60 + 260)  # 同一家以往演多久
        self.assertLess(guess(b, []), guess(a, []))
        self.assertEqual(guess({**b, "fin": 17 * 60 + 30}, []), 17 * 60 + 30)  # 购票页写了

    def test_the_seating_plan_comes_after_the_poster(self):
        self.says(self.a, "2026.12.26", "场地分区", "安静观演区")
        self.says(self.b, "2026.12.26")
        self.assertEqual(pics.cover(self.events[0], self.store), self.b)

    def test_days_on_a_picture(self):
        for text, days in {"2026.12.26": [(12, 26)], "26.12.27": [(12, 27)], "27.01.02": [(1, 2)], "2026 / 12 / 26": [(12, 26)], "20261226": [(12, 26)], "1226(Sat.)": [(12, 26)], "12.2615:00": [(12, 26)],
                           "2026.12.26.": [(12, 26)], "12月26-27日": [(12, 26), (12, 27)], "12.31-1.2": [(12, 31), (1, 2)], "DEC 26": [(12, 26)], "26 DEC": [(12, 26)], "1/2(六)": [(1, 2)],
                           "2026:12.26": [(12, 26)], "2026/12127": [(12, 27)], "2026712/ 31": [(12, 31)], "6/12/31": [(12, 31)], "7.1.2": [(1, 2)], "2026.12.2614：50-15：50": [(12, 26)], "14:00-14:15": [], "14:10-1:02": [],
                           "11:30-11:50": [], "11.30-11.50": [], "¥9.9": [], "19.9": [], "特典 12.5元": [], "OPEN 18:30": []}.items():
            with self.subTest(text):
                self.assertEqual(pics.find_days([text]), set(days))

    def test_lineup_from_the_poster(self):
        """正文没写阵容：用海报上列的，数量那一列跳过；只认得一个的不算。"""
        ev, known = {**self.events[0], "lineup": []}, ["甲团Alpha", "乙团Beta", "丙团Gamma"]
        head = ["2026.12.26", "跨年活动", "参与本次活动的团体及赠送数量"]
        self.says(self.a, *head, "甲团Alpha", "50张", "乙团Beta", "20张", "丙团Gamma", "10张", "@某某IdolProductions")
        self.assertEqual(pics.bill(ev, self.store, known), known)
        self.says(self.a, "2027.1.2", *head[1:], "甲团Alpha", "乙团Beta")
        self.assertEqual(pics.bill(ev, self.store, known), [])  # 同一条帖子里另一天的
        self.says(self.a, *head, "甲团Alpha", "50张", "谢谢大家", "@某某IdolProductions")
        self.assertEqual(pics.bill(ev, self.store, known), [])
        self.says(self.a, "跨年活动", "甲团Alpha", "乙团Beta")
        self.assertEqual(pics.bill(ev, self.store, known), [])

    def test_the_poster_and_those_who_said_so_themselves(self):
        """主催正文没列阵容，两三个团照自己的行程并进来了：海报上的名单照样在前面，她们接在后面。待公布的占位不看海报。"""
        self.says(self.a, "2026.12.26", "参演团体", "甲团Alpha", "乙团Beta", "丙团Gamma")
        ev = {**self.events[0], "lineup": ["丁团Delta", "戊团Epsilon"], "met": ["丁团Delta", "戊团Epsilon"]}
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Epsilon"]
        self.assertEqual(self.shelf.dress(ev, [ev], names).get("lineup"), names)
        for x in ({**ev, "met": []}, {**ev, "act": "拼"}):  # 主催自己列的
            self.assertNotIn("lineup", self.shelf.dress(x, [x], names))

    def test_lineup_from_a_poster_without_a_heading(self):
        """海报上没写「参演团体」，团名直接排着：靠团名库认，三个以上、图也只说这一场的才算；主办、鸣谢那几行不算。"""
        pool = Pool({n: 9 for n in ("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta")}, lambda n: None)
        ev, head = {**self.events[0], "lineup": []}, ["2026.12.26", self.events[0]["title"]]
        self.says(self.a, *head, "甲团Alpha", "乙团Beta | 丙团Gamma", "主办:丁团Delta", "拼盘演出", "敬请期待")
        self.assertEqual(pics.bill(ev, self.store, pool), ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        self.assertEqual(pics.bill(ev, self.store, ["甲团Alpha", "乙团Beta", "丙团Gamma"]), [])
        for rows in (["甲团Alpha", "乙团Beta"], ["2026.12.27", "甲团Alpha", "乙团Beta", "丙团Gamma"]):
            self.says(self.a, *head, *rows)
            self.assertEqual(pics.bill(ev, self.store, pool), [], rows)

    def test_names_squeezed_into_one_line(self):
        """「狂言绮语TakeBlue 银河药剂SHINEMOON」：一行挤着几个团；中文名下面一行才是外文名的，是一个团；「at 13:00pm」是开演。"""
        homes = {"月令时Mirage": "1", "Mirage": "2", "忍者刀": "3", "NinjaBlade": "3", "银烁花火": "4"}
        pool = Pool({**{n: 9 for n in ("狂言绮语", "TakeBlue", "银河药剂StarPotion", "SHINEMOON", "四号拉芙", "SweetQuartet甜蜜四重奏", *homes)}, "NinjaBlade": 2, "森森Moriri-银烁花火": 2}, homes.get)
        ev, head = {**self.events[0], "lineup": [], "start": None, "open": None}, ["December 26th", "at 13:00pm", self.events[0]["title"]]
        self.says(self.a, *head, "狂言绮语TakeBlue 银河药剂SHINEMOON", "四号拉芙", "SweetQuartet", "忍者刀", "月令时", "甜蜜四重奏", "NINJABLADE MIRAGE", "银烁花火", "森森Moriri-银烁花火")
        self.assertEqual(pics.bill(ev, self.store, pool), ["狂言绮语", "TakeBlue", "银河药剂StarPotion", "SHINEMOON", "四号拉芙", "SweetQuartet甜蜜四重奏", "忍者刀", "月令时Mirage", "银烁花火", "森森Moriri-银烁花火"])
        self.assertEqual(pics.doors(ev, self.store), (None, "13:00"))
        for line in ("今天TakeBlue很好看", "HAPPY NEW YEAR", "TakeBlue专场"):
            self.assertEqual(pool.several(line), [], line)

    def test_one_name_under_the_heading(self):
        """海报上「参演团体」下面只认得一个团：不补，也不能出错（出错那一场就从网页上掉了）；下面一行才写主办名字的，不当成来演的；自己的专场上排着的是成员。"""
        pool = Pool({n: 9 for n in ("甲团Alpha", "乙团Beta", "丙团Gamma", "小梨Liz", "夏夏Moa")}, lambda n: None)
        ev, day = {**self.events[0], "lineup": []}, "2026.12.26"
        for rows, want in ((["参演团体", "甲团Alpha"], []), (["参演团体", "甲团Alpha", "敬请期待"], []), (["甲团Alpha", "参演团体:", "乙团Beta"], []), (["甲团Alpha | 丙团Gamma", "参演团体:", "乙团Beta"], ["甲团Alpha", "丙团Gamma", "乙团Beta"]),
                           (["甲团Alpha", "乙团Beta", "主办:", "丙团Gamma"], []), (["主办:某某文化", "甲团Alpha", "乙团Beta", "丙团Gamma"], ["甲团Alpha", "乙团Beta", "丙团Gamma"])):
            self.says(self.a, day, ev["title"], *rows)
            self.assertEqual(pics.bill(ev, self.store, pool), want, rows)
            self.assertEqual(self.shelf.dress(ev, [ev], pool).get("lineup") or [], want, rows)
        for title, want in (("甲团Alpha 二周年专场", []), ("甲团Alpha 小梨生诞祭", []), ("霜降之夜 Vol.3", ["甲团Alpha", "小梨Liz", "夏夏Moa"])):
            self.says(self.a, day, title, "甲团Alpha", "小梨Liz", "夏夏Moa")
            self.assertEqual(self.shelf.dress({**ev, "title": title, "lineup": ["甲团Alpha"]}, [ev], pool).get("lineup") or [], want, title)

    def test_who_says_she_comes_and_who_is_on_the_poster(self):
        """主催没写阵容，一两个团自己发帖说要来：海报上读出来的别的团还在；2MAN、海报上一个也对不上的不动。"""
        pool = Pool({n: 9 for n in ("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta")}, lambda n: None)
        own = {**self.events[0]["sources"][0], "kind": "团体", "author": "丁团Delta_official", "url": "https://weibo.com/9/z", "pics": []}
        ev = {**self.events[0], "title": "冬日大特典会", "sources": [*self.events[0]["sources"], own]}
        self.says(self.a, "2026.12.26", ev["title"], "甲团Alpha", "乙团Beta", "丙团Gamma")
        for title, lineup, want in ((ev["title"], ["甲团Alpha", "丁团Delta"], ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"]), (ev["title"], ["丁团Delta"], None), (ev["title"], ["甲团Alpha", "丁团Delta", "戊团Echo"], None), ("甲乙 2MAN LIVE", ["甲团Alpha", "丁团Delta"], None)):
            self.assertEqual(self.shelf.dress({**ev, "title": title, "lineup": lineup}, [ev], pool).get("lineup"), want, (title, lineup))
        self.assertIsNone(self.shelf.dress({**ev, "sources": ev["sources"][:1], "lineup": ["甲团Alpha", "乙团Beta"]}, [ev], pool).get("lineup"))

    def test_doors_from_the_poster(self):
        """帖子没写几点，海报上写了的，拿来补上；说法不一致、不是这一天的、已经写了别的时间的，都不动。"""
        ev = {**self.events[0], "start": None, "open": None}; name = ev["title"]
        for lines, want in ((("OPEN 10:40 / START 11:00",), ("10:40", "11:00")), (("OPEN", "13:05", "START", "13:20"), ("13:05", "13:20")), (("OPEN / START", "13:05 / 13:20"), ("13:05", "13:20")),
                            (("检票时间:13.30演出时间:14.00",), ("13:30", "14:00")), (("START 19:00",), (None, "19:00")), (("演出时间:12.26",), (None, None)), (("演出时间 13:00-13:20",), (None, None)), (("演出时间：16:00-17:20",), (None, "16:00")), (("LIVE时间+13:00-20:10",), (None, "13:00")), (("演出时间：21:00-00:30",), (None, "21:00")), (("演出时间 13:30-13:00",), (None, None)), (("入场 15:30 演出时间 16:00–17:20",), ("15:30", "16:00")),
                            (("10:35入场10:45开场",), ("10:35", "10:45")), (("(星期日) 10:35 入场  10:45 开演",), ("10:35", "10:45")),
                            (("10:35 入场", "10:45 开演", "10:50 " + ev["lineup"][0]), ("10:35", "10:45")), (("12:00 检票", "12:30 开始入场", "13:00 开演"), (None, None)), (("13:00 入场 13:30 开始特典",), (None, None)),
                            (("OPEN 10:40 / START 11:00", "OPEN 17:00 / START 17:30"), (None, None))):
            self.says(self.a, "2026.12.26", name, *lines); self.assertEqual(pics.doors(ev, self.store), want, lines)
        self.says(self.a, "2026.12.26", name, "OPEN 10:40 / START 11:00")
        self.assertEqual(pics.doors({**ev, "start": "11:00"}, self.store), ("10:40", "11:00"))
        self.assertEqual(pics.doors({**ev, "start": "12:00"}, self.store), (None, None))
        self.says(self.a, "2026.12.26", *ev["lineup"], "19:15入场", "某某路某号", "19:30开场"); self.assertEqual(pics.doors({**ev, "start": "19:30"}, self.store), ("19:15", None))
        self.says(self.a, "2026.12.26", *ev["lineup"], "19:15检票结束", "19:30开场"); self.assertEqual(pics.doors({**ev, "start": "19:30"}, self.store), (None, None))
        self.says(self.a, "2026.12.26", name, "OPEN 10:40 / START 11:00")
        self.says(self.b, "2026.12.26", name, "START 12:00"); self.assertEqual(pics.doors(ev, self.store), (None, None))
        self.says(self.a, "2026.12.26", *ev["lineup"], "入场14:05丨开场14:15"); self.says(self.b, "2026.12.26", "别的场", "入场10:35丨开场10:45")  # 写着名字的图优先
        self.assertEqual(pics.doors(ev, self.store), ("14:05", "14:15")); self.assertEqual(pics.doors({**ev, "open": "14:15"}, self.store), ("14:05", "14:15"))
        self.says(self.b); self.says(self.a, "2026.12.27", name, "OPEN 10:40 / START 11:00"); self.assertEqual(pics.doors(ev, self.store), (None, None))

    def test_doors_read_a_little_wrong(self):
        """「13:00人场」是入场；「送应援棒」是票里带的，这张还是海报；两个字一栏、两个时间一栏的，照顺序对上。"""
        ev = {**self.events[0], "start": None, "open": None}; name = ev["title"]
        for lines, want in ((("13:00人场", "14:00开场", "送应援棒 时间通行证"), ("13:00", "14:00")), (("人场 13:00", "开演 13:30"), ("13:00", "13:30")), (("13:00 新人场", "14:00开场"), (None, None)), (("应援 13:00入场", "14:00开场"), (None, None)),
                            (("【OPEN】", "[START]", "【单人预售】", "【双人预售】", "11:45", "11:50", "50.88", "88"), ("11:45", "11:50"))):
            self.says(self.a, "2026.12.26", name, *lines); self.assertEqual(pics.doors(ev, self.store), want, lines)

    def test_the_meet_after_the_last_song(self):
        """海报上「15:30-16:00 生日票合影(场内)」「16:00-18:00 终演后特典会(夜猫)」：终演后的只有一段，几点、在哪都有。人多的拼盘，团体自己的图说的只是自己。"""
        ev = {**self.events[0], "start": "13:00", "lineup": ["甲团Alpha"]}; lines = "2026.12.26", ev["title"], "15:30–16:00 生日票合影(场内)", "16:00-18:00 终演后特典会(夜猫)"
        self.says(self.a, *lines); one = {**ev, "sources": [{**ev["sources"][0], "kind": "团体", "pics": [self.a]}]}
        self.assertEqual(pics.finale(one, self.store), [960, 1080, "夜猫"])
        self.assertEqual(self.shelf.dress(one, [one], ["甲团Alpha"]).get("uni"), [960, 1080, "夜猫"])
        self.assertIsNone(pics.finale({**one, "lineup": ["甲团Alpha", "乙团Beta", "丙团Gamma"]}, self.store))
        self.says(self.a, *lines, "19:00-20:00 终演后特典会"); self.assertIsNone(pics.finale(one, self.store))

    def test_the_account_name_is_shorter_than_the_group(self):
        """账号叫「StarX」，时间表上写「StarXross」：是同一个团，也认得时间表末尾的场外终特。"""
        rows = [{"a": 840 + 15 * i, "b": 855 + 15 * i, "n": n} for i, n in enumerate((A, B, "StarXross", C))]
        tt._left(rows, [A, B, C, "StarX"], {"StarXross"})
        self.assertEqual([r["n"] for r in rows], [A, B, "StarX", C])
        self.assertTrue(tt.is_rest("全员场外终特")); self.assertFalse(tt.is_rest("特别的她"))

    def test_doors_written_the_other_way_round(self):
        ev = {**self.events[0], "start": None, "open": None}; name = ev["title"]
        for lines, want in ((("13:45 open 14:00 start",), ("13:45", "14:00")), (("OPEN", "17:30", "上海·某某5号馆", "START", "17:45"), ("17:30", "17:45")),
                            (("OPEN 17:30", "17:45 - 18:05", "START 19:00"), (None, "19:00"))):
            self.says(self.a, "2026.12.26", name, *lines); self.assertEqual(pics.doors(ev, self.store), want, lines)

    def test_only_the_entry_time_is_on_the_poster(self):
        """知道几点开演，图上只写了几点入场：早不过一小时才补。"""
        ev = {**self.events[0], "open": None, "start": "14:00", "title": "海盐之夜"}; name = ev["title"]
        for lines, want in ((("0PEN:13:45入场",), "13:45"), (("特典入场 13:30",), None), (("Open14:00",), None), (("OPEN 12:30",), None), (("VIP入场 13:30",), None), (("OPEN 13:30", "START 15:00"), None)):
            self.says(self.a, "2026.12.26", name, *lines); self.assertEqual(pics.doors(ev, self.store), (want, None), lines)
        self.says(self.a, "2026.12.26", "OPEN:13:45"); self.assertEqual(pics.doors(ev, self.store), (None, None))  # 只有日子对得上，说不定是别的场
        self.says(self.a, "2026.12.26", name, "OPEN", "13:40", "某某SP", "另一位SP", "START", "14:00"); self.assertEqual(pics.doors({**ev, "start": None}, self.store), ("13:40", "14:00"))

    def test_the_other_hall_on_the_same_day(self):
        """两个馆的海报名字和日子都一样：写着一堆别人、这场的一组都没有的那张，排在写着好几组的后面。"""
        self.says(self.a, "偶像之夜", "2026.12.26", *(f"别的团{x}" for x in "ABCDEFGHIJKLMNOPQRS")); self.says(self.b, "偶像之夜", "2026.12.26", A, B, C, D)
        ev = {**self.events[0], "title": "偶像之夜"}
        self.assertEqual(pics.cover(ev, self.store), self.b)
        self.assertEqual(pics.cover({**ev, "lineup": [A, B, C]}, self.store), self.a)
        for lines in ((A,), ("OPEN 13:30",)):  # 只画了主视觉、没写阵容的，照样是正式海报
            self.says(self.a, "偶像之夜", "2026.12.26", *lines)
            self.assertEqual(pics.cover(ev, self.store), self.a)

    def test_a_signed_setlist_is_a_ticket_gift(self):
        for text, aside in (("SVIP 全员签名歌单", False), ("本场歌单", True)):
            self.says(self.a, "2026.12.26", *self.events[0]["lineup"], text)
            self.assertEqual(pics.proof(self.events[0], pics.notes(self.store, self.a))[1], aside, text)

    def test_goods_are_not_a_poster_and_a_misread_slash(self):
        ev = {**self.events[0], "title": "Aoyi 生诞祭", "lineup": []}
        for lines, ok in ((("Aoyi 生诞祭", "2026.12.26", "应援拍立得 贩售开始"), False), (("Aoyi 生诞祭", "2026.12.26", "贩售启动", "宿题"), False), (("Aoyi 生诞祭", "2026.12.26", "OPEN 13:30", "应援拍立得贩售中"), True),
                          (("First Light", "12126/2026", "Coming Soon"), True), (("First Light", "11126/2026", "Coming Soon"), False)):
            self.says(self.a, *lines)
            self.assertEqual(bool(pics.proof(ev, pics.notes(self.store, self.a))), ok, lines)

    def test_another_citys_poster_from_the_comments(self):
        """主办在评论里贴了同一天另一座城市那场的海报：只有日子一样，场馆在别的城市，上面的时间不能用。自己这场还没写场地，也认得出来。"""
        ev = {**self.events[0], "title": "7.in 跨年特别活动", "lineup": [], "venue": None, "start": None, "open": None, "city": "上海"}
        for hall, ok in (("MAOLivehouse广州中大店（二号馆）", False), ("MAO Livehouse 上海", True), ("MAO Livehouse", True)):
            self.says(self.a, "NEMULESS IDOL WORLD", "2026.12.26", "OPEN 15:45 | START 16:00", hall)
            self.assertEqual(bool(pics.proof(ev, pics.notes(self.store, self.a))), ok, hall)

    def test_a_birthday_greeting_is_not_the_poster(self):
        """当天的贺图写着「1224」，正文顺带说生日 SP 定在哪天：不是那一场的海报。"""
        ev = {**self.events[0], "title": "初恋教室 黑猫neko生日SP", "lineup": ["初恋教室"]}
        for lines, ok in ((("Happy Birthday", "初恋教室", "黑猫neko生日SP", "1224"), False), (("Happy Birthday", "初恋教室 黑猫neko生日SP", "12.26"), True), (("Happy Birthday", "初恋教室 黑猫neko生日SP"), True),
                          (("Happy Birthday", "初恋教室 黑猫neko生日SP", "OPEN 12:24"), True)):
            self.says(self.a, *lines)
            self.assertEqual(bool(pics.proof(ev, pics.notes(self.store, self.a))), ok, lines)
        self.says(self.a, "偶像之夜", "2026.12.26", A, B, C); self.says(self.b, "偶像之夜", "2026.12.26", A, B, C)
        self.assertEqual([pics.cover({**self.events[0], "title": "偶像之夜", **k}, self.store) for k in ({}, {"pic": self.b}, {"pic": "x"})], [self.a, self.b, self.a])  # 更正表里可以指定用哪一张

    def test_a_portrait_or_a_notice_is_not_the_poster(self):
        """行程表里拆出来的场次配的是成员介绍图；毕业公告整张都是字。"""
        ev = {**self.events[0], "title": "甲团 小苏生诞", "lineup": ["甲团"]}
        self.says(self.a, "小苏生诞")
        self.assertEqual([bool(pics.proof({**ev, **k}, pics.notes(self.store, self.a))) for k in ({}, {"plan": ["甲团"]})], [True, False])
        self.says(self.a, "小苏生诞", "12.26")
        self.assertTrue(pics.proof({**ev, "plan": ["甲团"]}, pics.notes(self.store, self.a)))
        for end, ok in (("感谢大家", False), ("OPEN 13:00", True)):
            self.says(self.a, "小苏毕业公告", "小苏生诞将于12月26日举行" + "很高兴在这里遇见大家" * 11, end)
            self.assertEqual(bool(pics.proof(ev, pics.notes(self.store, self.a))), ok, end)

    def test_the_way_there_or_a_shop_link_is_not_the_poster(self):
        """指路的长图、电切的购买链接上也写着场名：封面用海报。海报只写「12月31日-1月3日」「一月二日至三日」，中间那天也算。"""
        ev = {**self.events[0], "title": "某某工社·新次元嘉年华", "date": "2027-01-01", "lineup": ["甲团"]}
        ev["sources"] = [{"kind": "团体", "author": "甲团", "url": "u1", "pics": [self.a, self.b]}]
        for way in (["高德导航某某工社", "新次元嘉年华", "进入大楼左拐", "上三楼"], ["电切链接", "【1.1电切】某某工社·新次元嘉年华", "¥30.00"]):
            self.says(self.a, *way)
            for when, ok in (("12月31日-1月3日", True), ("十二月三十一日至一月三日", True), ("1月2日-1月3日", False)):
                self.says(self.b, "某某工社", "新次元嘉年华", when)
                self.assertEqual(pics.cover(ev, self.store) == self.b, ok, (way[0], when))
        self.says(self.b, "另一处的活动", "12月31日-1月3日")  # 只有日子挨得上
        self.assertIsNone(pics.cover(ev, self.store))
        self.assertEqual([pics.find_days([x]) for x in ("一月二日至三日", "1.112:30-20:30", "1.112:30", "十二月三十一日")], [{(1, 2), (1, 3)}, {(1, 1)}, {(1, 11)}, {(12, 31)}])

    def test_the_key_visual_with_a_name_in_fancy_letters(self):
        """横着的主视觉图，场名是花体字读不出：两处都写着「3rd Anniversary Oneman Live」，一条帖子只有这一张，就是它。"""
        ev = {**self.events[0], "title": "3rd Anniversary Oneman Live「ABCD:EF;GHI」", "lineup": ["甲团"], "sources": [{"kind": "团体", "author": "甲团", "url": "u1", "pics": [self.a]}]}
        with mock.patch.object(self.store, "told_by", return_value=1):
            for lines, ok in ((("0", "QWRTYPSD", "3rdAnniversary OnemanLive"), True), (("QWRTYPSD", "Oneman Live"), False), (("3rdAnniversary OnemanLive", "2026.12.10"), False)):
                self.says(self.a, *lines, size=(1600, 873))
                self.assertEqual(pics.cover(ev, self.store), self.a if ok else None, lines)

    def test_a_face_cut_from_the_photo(self):
        def run(args, **k):
            for p in args[4:]:
                (Path(args[3]) / f"c{p[1:]}.jpg").write_bytes(b"cut")
        whole, cut = PID.format(7), PID.format(8) + "_100_50_400"
        with mock.patch.object(pics.subprocess, "run", side_effect=run) as ran:
            self.shelf.faces([whole, cut])
            self.assertFalse(self.shelf.face(cut).exists() or ran.called)  # 没有工具裁，下次再说
            self.shelf.faces([whole, cut], python="py")
            many = [PID.format(8) + f"_{n}_50_400" for n in range(30)]
            left = [sum(self.shelf.face(p).exists() for p in many) for _ in range(2) if self.shelf.faces([whole, cut, *many], python="py") is None]
        self.assertEqual(left, [24, 30])  # 一轮裁不完的，下一轮接着裁
        self.assertEqual([self.shelf.face(p).read_bytes()[:3] for p in (whole, cut)], [b"xxx", b"cut"])
        self.assertEqual([u.split("/")[-2] for u in self.got[:2]], ["orj360", "mw2000"])

    def test_their_own_hours_fill_the_table(self):
        """团自己写了几点上台、时间表上没有的：同一时刻是个没见过的名字，就是她们；那一段空着，补一行。撞上别人的、那天还有别的场的、说了不来的不动。"""
        self.learn(self.a, [cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, t) for i, t in enumerate(("17:00-17:15", "17:20-17:35", "18:00-18:15", "18:20-18:35"))] + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, B, "XNR", C))])
        def rows(stage, **kw):
            ev = {**self.events[0], **kw}
            got = self.shelf.dress(ev, [ev], [A, B, C, D], (), stage)
            return [(r["n"], r["a"], r["b"]) for r in got["tt"][0]["rows"]]
        plain = rows({})
        self.assertEqual([n for n, *_ in plain], [A, B, "XNR", C])
        self.assertEqual([n for n, *_ in rows({D: (False, [(1080, 1095)])})], [A, B, D, C])  # 两处跑场也认：同一时刻
        self.assertEqual(rows({D: (True, [(1060, 1075)])}), [*plain[:2], (D, 1060, 1075), *plain[2:]])
        for stage, kw in (({D: (True, [(1050, 1070)])}, {}), ({D: (False, [(1060, 1075)])}, {}), ({D: (True, [(1060, None)])}, {}), ({D: (True, [(1300, 1320)])}, {}), ({A: (True, [(1060, 1075)])}, {}), ({D: (True, [(1060, 1075)])}, {"out": {D: "u"}})):
            self.assertEqual(rows(stage, **kw), plain, stage)

    def test_one_wide_slot_for_several_teams(self):
        """漫展正文只写「12:45-13:45 甲团、乙团」：自己写了「13:05-13:25」的听自己的；一团一段、各排各的表照旧。"""
        def rows(table, stage):
            ev = {**self.events[0], "title": "某某动漫展", "start": "12:45", "open": None, "lineup": [A, B, C], "sources": [{"kind": "主催", "url": "u1", "pics": [], "rows": table}]}
            return [(r["n"], r["a"], r["b"]) for r in self.shelf.dress(ev, [ev], [A, B, C, D], (), stage)["tt"][0]["rows"]]
        wide = [[765, 825, A], [765, 825, B], [765, 780, C]]
        self.assertEqual(sorted(rows(wide, {A: (False, [(785, 805), (1035, 1050)])})), sorted([(A, 785, 805), (B, 765, 825), (C, 765, 780)]))
        self.assertEqual(sorted(rows(wide, {A: (False, [(1035, 1050)]), B: (True, [(780, None)]), C: (True, [(770, 775)])})), sorted([(A, 765, 825), (B, 765, 825), (C, 765, 780)]))
        alone = [[765, 825, A], [830, 845, B], [850, 865, C]]
        self.assertEqual(rows(alone, {A: (True, [(770, 790)])}), [(A, 765, 825), (B, 830, 845), (C, 850, 865)])

    def test_her_own_show_starts_when_she_does(self):
        """「甲团 One Man Live 某某站」主帖没写几点，她后来写了「演出时间:18:00」：就是开演。别人的活动、写了开演的、占位的、两个时间的照旧。"""
        ev = {**self.events[0], "title": "甲团 One Man Live 某某站", "lineup": [A], "start": None, "open": None}
        def start(stage, **kw):
            return self.shelf.dress({**ev, **kw}, [ev], [A, B], (), stage).get("start")
        self.assertEqual(start({A: (True, [(1080, None)])}), "18:00")
        for stage, kw in (({}, {}), ({A: (False, [(1080, None)])}, {}), ({A: (True, [(780, None), (1080, None)])}, {}), ({A: (True, [(1080, None)])}, {"title": "某某动漫展"}), ({A: (True, [(1080, None)])}, {"plan": [A]}), ({A: (True, [(1080, None)])}, {"start": "17:30"}), ({A: (True, [(1080, None)])}, {"lineup": [A, B]})):
            self.assertIsNone(start(stage, **kw), (stage, kw))

    def test_one_price_or_free_on_the_poster(self):
        ev = {**self.events[0], "prices": [], "tags": []}
        for lines, cost, free in ((("TICKET", "DATE", "39R", "1.1"), [39], False), (("预约套餐:99r", "无料入场"), [], True), (("TICKET", "某某广场", "FREE"), [], True), (("免票",), [], True), (("票价:免费",), [], True), (("学生免票",), [], False), (("TICKET", "预售", "68元", "现场", "88元"), [], False), (("凭门票领取", "39R"), [], False),
                                  (("TICKET", "39R", "无料入场"), [], True), (("无料场",), [], False), (("特典无料入场",), [], False), (("FREE",), [], False), (("预售68", "学生", "无料入场"), [], False),
                                  (("TICKET", "VIP", "128元"), [], False), (("凭漫展门票", "免费入场"), [], False), (("仅限会员", "无料入场"), [], False)):
            self.says(self.a, "2026.12.26", *ev["lineup"], *lines)
            got = self.shelf.dress(ev, self.events, [])
            self.assertEqual(([x["price"] for x in got.get("prices", [])], "免费" in got.get("tags", [])), (cost, free), lines)
        self.says(self.a, "2026.12.24", *ev["lineup"], "无料入场", "TICKET", "39R")  # 别的日子
        self.assertFalse({"prices", "tags"} & {*self.shelf.dress(ev, self.events, [])})
        for lines in (("无料入场",), ("TICKET", "39R")):  # 只有日子对得上：同一条帖子里同一天的另一场
            self.says(self.a, "2026.12.26", "另一场", *lines)
            self.assertFalse({"prices", "tags"} & {*self.shelf.dress(ev, self.events, [])}, lines)
        self.says(self.a, "2026.12.26", *ev["lineup"], "无料入场")
        self.assertEqual(["免费" in self.shelf.dress({**ev, "ticket_hint": x}, self.events, []).get("tags", []) for x in (None, "凭漫展门票入场")], [True, False])
        for hall, free in (("又又中心 聚一场", True), ("MAO Livehouse上海", False)):  # 名字是花体认不出来，日子和场馆都写着是这里
            self.says(self.a, "2026.12.26", hall, "免费入场")
            self.assertEqual("免费" in self.shelf.dress({**ev, "title": "Starry SH 冬日大特典会", "lineup": [], "venue": "又又中心(长宁路823号)"}, [], []).get("tags", []), free, hall)

    def test_the_picture_of_the_other_show(self):
        """一条帖子写了同一天两场、去的是同样两个团，配图是另一场的时间表：时间全对不上，不拿来当这一场的原图。对得上的照配。"""
        said = {"kind": "主催", "url": "x", "at": "2026-12-25T12:00", "pics_at": "2026-12-25T12:00"}
        words = [{"a": 930, "b": 950, "n": A}, {"a": 950, "b": 970, "n": B}, {"a": 985, "b": 1050, "n": "特典会", "rest": 1}]
        other = [{"pic": self.a, "rows": [{"a": 1150, "b": 1170, "n": A}, {"a": 1170, "b": 1190, "n": B}]}]
        mine = [{"pic": self.b, "rows": [{"a": 930, "b": 950, "n": A}, {"a": 950, "b": 970, "n": B}]}]
        self.assertEqual([t["pic"] for t in pics._as_said(words, said, other, {}, set())], [None])
        self.assertEqual([t["pic"] for t in pics._as_said(words, said, other + mine, {}, set())], [self.b])

    def test_each_day_on_its_own_lines(self):
        """「12.31-1.1」一张图，Day1、Day2 底下各写各的时间：跨年的也按先后对。"""
        lines = "12.31-1.1双日偶活!!", "Day1:", "跨年晚会18:50-19:00", "Day2:", "路演大赛13:00开场", "神秘人"
        for date, want in (("2026-12-31", ("18:50", "19:00")), ("2027-01-01", ("13:00", None))):
            ev = {**self.events[0], "start": None, "open": None, "end": None, "date": date}
            self.learn(self.a, [cell(10, 10 + 60 * i, x) for i, x in enumerate((ev["title"], *lines))]); got = self.shelf.dress(ev, [ev], [])
            self.assertEqual((got.get("start"), got.get("end")), want, date)

    def test_an_event_in_parts(self):
        """「1部 17:00-18:30」「2部 19:00-21:00」：从第一部开始，到最后一部结束。"""
        ev = {**self.events[0], "start": None, "open": None, "end": None}
        for lines, want in ((("1部|17:00-18:30", "2部|19:00-21:00"), ("17:00", "21:00")), (("第一部 17:00～18:30", "第二部 19:00～21:00"), ("17:00", "21:00")),
                            (("1部|17:00-18:30",), (None, None)), (("2部|17:00-18:30", "1部|19:00-21:00"), (None, None)), (("1部|17:00-18:30", "2部|18:00-21:00"), (None, None))):
            self.says(self.a, "2026.12.26", ev["title"], *lines); got = self.shelf.dress(ev, [ev], [])
            self.assertEqual((got.get("start"), got.get("end")), want, lines)

    def test_one_line_on_her_own_poster(self):
        """单团专场的海报只写着「甲团 15:00-15:50」：也是上台的时间，底下的终演后特典照样认。"""
        for lineup, src in ((["甲团Alpha"], {}), ([], {"kind": "团体", "author": "甲团Alpha_Official"})):
            ev = {**self.events[0], "lineup": lineup, "start": "15:00", "prices": [], "sources": [{**self.events[0]["sources"][1], "author": "甲团Alpha", **src}]}
            self.says(self.a, "甲团Alpha生长计划", "2026.12.26", "OPEN", "14:40", "START", "15:00", "甲团Alpha 15:00-15:50", "终演后特典", "16:00-18:00")
            got = self.shelf.dress(ev, [ev], ["甲团Alpha"])
            self.assertEqual(([[(r["n"], r["a"], r["b"]) for r in t["rows"]] for t in got["tt"]], got["aft"]), ([[("甲团Alpha", 900, 950)]], [960, 1080]))
        ev = {**self.events[0], "lineup": ["甲团Alpha", "乙团", "丙团"], "start": "15:00"}  # 拼盘里只写了一家的，不当成整张表
        self.assertNotIn("tt", self.shelf.dress(ev, [ev], []))

    def test_the_end_from_the_group_itself(self):
        """时间表最后一行写「18:00-end」，那个团自己写了「演出时间:18:00-18:20」：用它补上。上台时间对不上的、离谱的不用。"""
        rows = [[1020, 1035, A], [1040, 1055, B], [1060, 1075, C], [1080, None, D]]
        ev = {**self.events[0], "sources": [{"kind": "主催", "author": "某主催", "url": "u1", "rows": rows}]}
        ends = lambda *own: [r["b"] for t in self.shelf.dress(ev, [ev], [A, B, C, D], own)["tt"] for r in t["rows"]]
        self.assertEqual(ends(), [1035, 1055, 1075, None])
        self.assertEqual(ends([D, 1140, 1200, "", 1080, True, 1100], [B, 1140, 1200, "", 1040, True, 1090]), [1035, 1055, 1075, 1100])
        self.assertEqual(ends([D, 1140, 1200, "", 1070, True, 1100]), [1035, 1055, 1075, None])
        self.assertEqual(ends([D, 1140, 1200, "", 1080, True, 1200]), [1035, 1055, 1075, None])
        rows[1][1] = None
        self.assertEqual([ends([B, 1140, 1200, "", 1040, True, z])[1] for z in (1060, 1065)], [1060, None])  # 下一组 17:40 就上台了

    def test_the_line_at_the_bottom_of_the_table(self):
        """时间表最下面一行小字「open: 12: 00 start: 12: 30」「某市某区某路488号迷笛Live」，左右两角「2026」「1226」：入场、开演、场地都有了。"""
        ev = {**self.events[0], "city": "杭州", "venue": None, "open": None, "start": None}
        says = lambda *a: self.says(self.a, "WELCOME", *ev["lineup"], "open: 12: 00 start: 12: 30", "杭州市拱墅区小河路488号迷笛Live", *a)
        says("2026", "1226")
        self.assertEqual([pics.place(ev, self.store), pics.doors(ev, self.store)], ["迷笛Live(拱墅区小河路488号)", ("12:00", "12:30")])
        says("2026", "1227")
        self.assertEqual(pics.doors(ev, self.store), (None, None))
        self.assertIsNone(pics.place({**ev, "city": "上海"}, self.store))

    def test_where_it_is_from_the_poster(self):
        ev = {**self.events[0], "city": "沈阳", "venue": None}; name = ev["title"]
        place = lambda **kw: pics.place({**ev, **kw}, self.store)
        self.says(self.a, "2026.12.26", *ev["lineup"], "领取地点:二楼前台", "地点:某某岛吧", "辽宁省沈阳市和平区某某街14号(院内)")
        self.assertEqual(place(), "某某岛吧(和平区某某街14号 院内)")
        self.assertEqual(place(venue="某某岛吧"), "某某岛吧(和平区某某街14号 院内)")
        self.assertIsNone(place(venue="某某岛吧(和平区某某街14号)")); self.assertIsNone(place(venue="另一家")); self.assertIsNone(place(city="上海", venue="某某岛吧"))
        self.store.meta("spot:1", json.dumps([41.8, 123.4, "某某岛吧", "和平区某某街14号", "沈阳"]))
        self.assertIsNone(place(venue="某某岛吧"))  # 地图上找得到
        self.says(self.a, "2026.12.26", *ev["lineup"], "地点:沈阳市和平区某某街14号"); self.assertEqual(place(), "沈阳市和平区某某街14号")
        self.says(self.a, "2026.12.26", *ev["lineup"], "领取地点:二楼前台", "特典会场地:三楼"); self.assertIsNone(place())
        self.says(self.a, "2026.12.27", *ev["lineup"], "地点:某某岛吧"); self.assertIsNone(place())
        self.says(self.a, "2026.12.26", "地点:某某岛吧"); self.assertIsNone(place())  # 只有日子对得上
        self.says(self.a, "2026.12.26", *ev["lineup"], "地点:甲剧场", "地点:乙剧场"); self.assertIsNone(place())
        self.says(self.a, "2026.12.26", *ev["lineup"], "地点:上海某某剧场"); self.assertIsNone(place())
        self.says(self.a, "2026.12.26", *ev["lineup"], "甲剧场", "和平区甲街14号广场", "乙剧场", "和平区乙街15号广场"); self.assertIsNone(place(venue="乙剧场"))
        self.says(self.a, "2026.12.25", "地点:某某岛吧", "2026.12.26", *ev["lineup"], "另一处"); self.assertIsNone(place())  # 写在另一天底下的
        self.says(self.a, "2026.12.26", *ev["lineup"], "某某岛吧", "观众席A区3楼5号"); self.assertIsNone(place(venue="某某岛吧(二店)")); self.store.drop_meta(["spot:1"]); self.assertIsNone(place(venue="某某岛吧"))
        self.says(self.a, "2026.12.26", *ev["lineup"], "南方2区4楼萌萌厂"); self.assertEqual(place(city="上海", venue="萌萌厂"), "萌萌厂(南方2区4楼)")
        self.says(self.a, "2026.12.26", *ev["lineup"], "随机舞蹈", "扩列")  # 图钉旁边单独写着常去的场地
        self.assertEqual([place(city=c) for c in ("重庆", "成都")], ["扩列Space", None])
        self.says(self.a, "2026.12.26", *ev["lineup"], "新世界树剧场", "聚一场8号馆"); self.assertIsNone(place(city="上海"))

    def two(self, *names):
        """同一条帖子写了两天，名单只有一份。"""
        src = [{"kind": "主催", "author": "某某社", "url": "u", "pics": [self.a, self.b, self.c]}]
        self.events = [{**event(id=i, date=d, start=None, title="某某漫展", lineup=list(names), sources=src), "prices": [], "tags": ["免费"]} for i, d in ((1, "2027-01-01"), (2, "2027-01-02"))]
        return lambda: [self.shelf.dress(e, self.events, []) for e in self.events]

    def test_who_comes_on_which_day(self):
        dress = self.two("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta")
        self.says(self.a, "1月1-2日", "丁团Delta", "【1月1日】演出13:00~13:30签售14:00~17:00", "【1月2日】演出13:00~13:20签售14:30~17:00", "0101-01.02某某会展中心")
        self.says(self.b, "1月2日", "甲团Alpha", "演出12:20", "0101-01.02某某会展中心")
        self.says(self.c, "1月2日", "乙团Beta", "丙团Gamma", "0101-01.02某某会展中心")
        self.assertNotIn("lineup", dress()[0])  # 三组里只有一组有自己的图
        self.says(self.c, "1月2日", "乙团Beta", "0101-01.02某某会展中心")
        self.assertNotIn("lineup", dress()[0])  # 还有一组不知道哪天来
        dress = self.two("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "丁团Delta2")
        self.assertNotIn("lineup", dress()[0])
        self.says(self.a, "1月1-2日", "丁团Delta", "丙团Gamma", "【1月1日】演出13:00~13:30签售14:00~17:00", "0101-01.02某某会展中心")
        dress = self.two("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta")
        one, both = dress()
        self.assertEqual((one["lineup"], one["start"]), (["丙团Gamma", "丁团Delta"], "13:00")); self.assertNotIn("lineup", both)

    def test_the_plan_of_the_evening_is_no_timetable(self):
        """海报上写着「前特」「演出」「后特」各几点：说的是整场，不是哪个团几点上台。"""
        ev = self.events[0]
        rows = [cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, t) for i, t in enumerate(("17:00-18:00", "18:15-19:30", "19:45-21:00"))]
        self.learn(self.a, rows + [cell(400, 200 + 60 * i, n) for i, n in enumerate(("前特", "演出", "后特"))])
        self.assertEqual(pics.timetable(ev, self.store, self.events, []), [])
        self.learn(self.a, rows + [cell(400, 200 + 60 * i, n) for i, n in enumerate((A, "演出", B))]); self.assertTrue(pics.timetable(ev, self.store, self.events, []))

    def test_a_table_of_another_day(self):
        """甲团的行程写了两天，附着第一天那场的时间表，图上没写日子：第二天另一座城市的那场，不能拿它当时间表。"""
        names = [A, B, C, D, "戊团Epsilon", "己团Zeta"]
        self.learn(self.a, [cell(400, 40, "演出时间表")] + [x for i, n in enumerate(names) for x in (cell(100, 200 + 60 * i, n), cell(400, 200 + 60 * i, f"{19 + i // 2}:{30 * (i % 2):02d}-{19 + i // 2}:{30 * (i % 2) + 20}"))])
        src = lambda who: [{"kind": "团体", "author": who, "url": who, "pics": [self.a]}]
        one = {**event(id=1, date="2026-12-31", start=None, lineup=names, sources=src(B)), "prices": []}
        for lineup, want in (([A, "庚团", "辛团", "壬团"], 0), ([A, B, C, D], 1)):
            two = {**event(id=2, date="2027-01-01", start=None, lineup=lineup, sources=src(A)), "prices": []}
            self.assertEqual([len(pics.timetable(x, self.store, [one, two], names)) for x in (one, two)], [1, want], lineup)

    def test_the_first_day_is_over(self):
        """「12.31、1.2 两日行程」附了两张时间表，跨年那张没写日子：跨年那场演完、不在名单里了，那张表也不会跑到后一场去。"""
        names = [A, B, C, D, "戊团Epsilon", "己团Zeta", "庚团Iota"]
        at = lambda i, h: f"{h + i // 3}:{20 * (i % 3):02d}-{h + i // 3}:{20 * (i % 3) + 15:02d}"
        table = lambda some, h, *head: [cell(400, 40, x) for x in head] + [x for i, n in enumerate(some) for x in (cell(100, 200 + 60 * i, n), cell(400, 200 + 60 * i, at(i, h)))]
        self.learn(self.a, table(names, 19, "演出时间表")); self.learn(self.b, table(names[:3], 15, "2027.1.2"))
        plan = lambda when: [{"kind": "团体", "author": A, "url": "u", "at": when, "pics": [self.a, self.b]}]
        for when, want in (("2026-12-30T20:00:00", [self.b]), ("2027-01-01T12:00:00", [self.b, self.a])):  # 跨年以后才贴出来的，不会是跨年的
            one = {**event(id=1, date="2026-12-31", start=None, lineup=names, sources=[{"kind": "团体", "author": B, "url": "v", "pics": []}]), "prices": []}
            two = {**event(id=2, date="2027-01-02", start=None, lineup=names[:3], sources=plan(when)), "prices": []}
            self.events = [one, two]
            self.assertEqual([t["pic"] for t in pics.timetable(two, self.store, [two], names)], want, when)

    def test_the_tables_of_the_last_days_are_kept(self):
        """演过的场次，时间表再留十天给后面几场比对；更早的清掉。"""
        day = lambda n: (pics.now() + dt.timedelta(days=n)).date().isoformat()
        self.events = [event(id=i, date=day(n), sources=[{"kind": "主催", "url": "u", "pics": [self.a]}]) for i, n in ((1, -20), (2, -3), (3, 1))]
        self.store.events = lambda since=None, hidden=False: [e for e in self.events if e["date"] >= (since or "")]
        for i in (1, 2, 3):
            self.store.meta(f"tt:{i}", json.dumps({"pics": [self.a], "rows": [[A, 900, 920]]}))
        self.shelf.moved(self.events[2:], [])
        self.assertEqual(sorted(self.store.meta_keys("tt:")), ["tt:2", "tt:3"])

    def test_a_table_that_names_both_days(self):
        """「2026.12.31-2027.1.1」跨年专场的时间表，附在甲团写了两天的行程里：元旦那场只公布了甲团，不能把整张表、连甲团那一行搬过去。"""
        names = [A, B, C, D, "戊团Epsilon", "己团Zeta"]
        self.learn(self.a, [cell(400, 10, "2026.12.31-2027.1.1"), cell(400, 40, "演出时间表")] + [x for i, n in enumerate(names) for x in (cell(100, 200 + 60 * i, n), cell(400, 200 + 60 * i, f"{19 + i // 2}:{30 * (i % 2):02d}-{19 + i // 2}:{30 * (i % 2) + 20}"))])
        src = lambda who, kind="团体": [{"kind": kind, "author": who, "url": who, "pics": [self.a]}]
        one = {**event(id=1, date="2026-12-31", start=None, lineup=names, sources=src(B)), "prices": []}
        for kind, want in (("团体", 0), ("主催", 1)):  # 主催自己两天一起贴的，照旧
            two = {**event(id=2, date="2027-01-01", start=None, title="元旦晚会", lineup=[], sources=src(A, kind)), "prices": []}
            self.assertEqual([len(pics.timetable(x, self.store, [one, two], names)) for x in (one, two)], [1, want], kind)

    def test_a_dated_table_in_a_plan_of_two_days(self):
        """甲团的行程写了两天，附着「12.31」那场的时间表：第二天的场次来的几乎是同一批团，也不能拿它当时间表；图上写着第二天的，才是第二天的。"""
        names = [A, B, C, D, "戊团Epsilon", "己团Zeta"]
        src = lambda who: [{"kind": "团体", "author": who, "url": who, "pics": [self.a]}]
        one, two = ({**event(id=i, date=d, start=None, lineup=names, sources=src(w)), "prices": []} for i, d, w in ((1, "2026-12-31", B), (2, "2027-01-01", A)))
        for day, want in (("2026.12.31", [1, 0]), ("2027.1.1", [0, 1])):
            self.learn(self.a, [cell(400, 10, day), cell(400, 40, "演出时间表")] + [x for i, n in enumerate(names) for x in (cell(100, 200 + 60 * i, n), cell(400, 200 + 60 * i, f"{19 + i // 2}:{30 * (i % 2):02d}-{19 + i // 2}:{30 * (i % 2) + 20}"))])
            self.assertEqual([len(pics.timetable(x, self.store, [one, two], names)) for x in (one, two)], want, day)

    def test_who_is_missing_from_the_days_timetable(self):
        dress = self.two("断月Alpha", "乙团Beta", "丙团Gamma", "丁团Delta")
        day = lambda d, *names: [cell(400, 40, d)] + [cell(x, 200 + 60 * i, t) for i, n in enumerate(names) for x, t in ((100, f"13:{15 * i:02d}-13:{15 * i + 14:02d}"), (400, n))]
        self.says(self.c, "观演区域"); self.learn(self.a, day("2027.1.1", "斷月Alpha", "乙团Beta", "丙团Gamma")); self.learn(self.b, day("2027.1.2", "断月Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"))
        one, two = dress()
        self.assertEqual(one["lineup"], ["断月Alpha", "乙团Beta", "丙团Gamma"]); self.assertNotIn("lineup", two)
        self.says(self.c, "1月1日", "???"); self.assertNotIn("lineup", dress()[0])  # 这一天的，没认出写着谁
        self.store.drop_meta([f"pic:{self.c}"]); self.assertNotIn("lineup", dress()[0])  # 还没读
        self.says(self.c, "观演区域")
        self.learn(self.a, day("2027.1.1", "断月Alpha", "乙团Beta", "丙团Gamma", "认不出的名字"))
        self.assertNotIn("lineup", dress()[0])
        dress = self.two("断月Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Epsilon")  # 少了好几组：另一个舞台的表还没出来
        self.learn(self.a, day("2027.1.1", "断月Alpha", "乙团Beta", "丙团Gamma")); self.learn(self.b, day("2027.1.2", *self.events[0]["lineup"]))
        self.assertNotIn("lineup", dress()[0])

    def test_one_line_a_day(self):
        """只有一组的场次：「【1月1日】演出13:00~13:30 签售14:00~17:00」就是整场。"""
        dress = self.two("丁团Delta")
        self.says(self.a, "1月1-2日", "丁团Delta", "【1月1日】演出13:00~13:30签售14:00~17:00", "【1月2日】演出13:00~13:20签售14:30~17:00")
        self.assertEqual([(d["start"], d["end"], d["aft"]) for d in dress()], [("13:00", "13:30", [840, 1020]), ("13:00", "13:20", [870, 1020])])
        self.assertFalse({"end", "aft"} & {*self.two("丁团Delta", "甲团Alpha")()[0]})

    def test_the_poster_corrects_the_start(self):
        """帖子写的开演比第一组上台早，海报写的开演正好是第一组上台的时间：听海报的。"""
        ev = {**self.events[0], "open": None, "start": "13:45"}; name = ev["title"]
        table = [cell(100, 10, "2026.12.26"), cell(400, 10, name)]
        for i, x in enumerate((A, B, C)):
            table += [cell(100, 200 + 60 * i, f"14:{i * 20:02d}-14:{i * 20 + 20 if i < 2 else 59}"), cell(400, 200 + 60 * i, x)]
        self.learn(self.a, table + [cell(100, 900, "13:45 open 14:00 start")])
        d = self.shelf.dress(ev, self.events, [A, B, C]); self.assertEqual((d["open"], d["start"]), ("13:45", "14:00"))
        self.learn(self.a, table)  # 海报没写，就照帖子的
        self.assertNotIn("start", self.shelf.dress(ev, self.events, [A, B, C]))

    def test_the_day_is_taken_from_the_whole_picture(self):
        """日子和几点连在一起写、表旁边没写的，也认得出是别的日子的表。"""
        for text in ("2026/12/2611:10·周年庆系列演出DAY3", "20261226", "2026:12.26"):
            n = {"v": pics.READER, "size": [1000, 1500], "rows": [cell(100, 10, text)] + [cell(x, 200 + 60 * i, t) for i, a in enumerate((A, B, C)) for x, t in ((100, f"14:{i * 15:02d}-14:{i * 15 + 15:02d}"), (400, a))]}
            self.assertEqual([[tuple(x) for x in t["dates"]] for t in pics.tables(n)], [[(12, 26)]], text)

    def test_the_table_of_the_day_before(self):
        """行程写了三天，附着第一天那场的时间表（没写日子）：那场的阵容只在主催自己的时间表上，第二天的占位场也不能拿它当时间表。"""
        acts = [*"甲乙丙丁戊己庚辛"]
        table = lambda: [cell(100, 200 + 60 * i, f"17:{20 * i:02d}-17:{20 * i + 15:02d}" if i < 3 else f"18:{10 * (i - 3):02d}-18:{10 * (i - 3) + 10:02d}") for i in range(8)] + [cell(400, 200 + 60 * i, n + "团团") for i, n in enumerate(acts)]
        self.learn(self.a, table()); self.learn(self.b, table())
        full = [n + "团团" for n in acts]
        first = event(id=1, lineup=["甲团团"], sources=[{"kind": "主催", "author": "主办", "url": "u1", "pics": [self.a]}])
        after = event(id=2, date="2026-12-27", start=None, lineup=["甲团团", "乙团团"], sources=[{"kind": "团体", "author": "甲团团", "url": "u2", "pics": [self.b]}])
        both = [first, after]
        self.store.meta("tt:1", json.dumps({"pics": [self.a], "rows": [[n, 1020 + 10 * i, 1030 + 10 * i] for i, n in enumerate(full)]}))
        self.assertEqual((len(pics.timetable(first, self.store, both, full)[0]["rows"]), pics.timetable(after, self.store, both, full)), (8, []))

    def test_a_table_only_the_guests_reposted(self):
        """主办的时间表只有来演的团转发了：图上写着这一天，这一场公布的团大半在上面，就是这一场的；写着别的日子、阵容对不上、是别的场的图，都不算。"""
        from radar.store import now
        import datetime as dt
        day = now().date() + dt.timedelta(days=2); nxt = day + dt.timedelta(days=1); md = lambda d: f"{d.year}.{d.month}.{d.day}"
        names = [A, B, C, D, "Kamiu"]; pid = PID.format(7)
        board = lambda *days: self.learn(pid, [cell(300, 40, " ".join(map(md, days)))] + [cell(100, 200 + 60 * i, f"1{7 + i // 3}:{20 * (i % 3):02d}-1{7 + i // 3}:{20 * (i % 3) + 15:02d}") for i in range(5)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate(names)])
        self.store.meta("loose", json.dumps({pid: now().isoformat()}))
        ev = lambda i=1, **kw: event(**{"id": i, "date": day.isoformat(), "lineup": names[:4], **kw})
        got = lambda e, *more: [r["n"] for t in pics.timetable(e, self.store, [e, *more], names) for r in t["rows"]]
        board(day); self.assertEqual(got(ev()), names)
        self.assertEqual(got(ev(), ev(2, lineup=names)), [])  # 同一天另一场对得更多
        self.assertEqual(got(ev(lineup=[A, "甲甲", "乙乙", "丙丙"])), [])
        self.assertEqual(got(ev(), ev(2, lineup=["甲甲"], sources=[{"kind": "主催", "url": "u", "pics": [pid]}])), [])  # 是另一场自己的图
        self.store.meta("tt:1", json.dumps({"pics": [pid], "rows": [[n, 1040, 1055] for n in names]}))
        self.assertEqual(got(ev(lineup=[A])), [])  # 早先误认过的那张表不作数
        self.store.meta("tt:1", "{}")
        board(day, nxt); self.assertEqual((got(ev()), got(ev(date=nxt.isoformat()))), (names, []))  # 「12.31-1.1」跨年：是前一天的
        board(nxt); self.assertEqual(got(ev()), [])

    def test_two_stages_on_one_poster(self):
        """一张图上分「主舞台」「7F 外场」两段：两张时间表各写各的名字。"""
        rows = lambda n: {"pic": self.a, "rows": [{"n": n, "a": 1040, "b": 1055}]}
        for heads, want in ((("主舞台", "7F 外场 +"), ["主舞台", "7F外场"]), (("主舞台", "主舞台"), [None, None]), (("主舞台",), [None, None])):
            self.learn(self.a, self.table() + [cell(400, 100 + 300 * i, h) for i, h in enumerate(heads)])
            pics.halls(event(venue="某某冰室"), tt_ := [rows(A), rows(B)], self.store)
            self.assertEqual([t.get("hall") for t in tt_], want, heads)

    def test_pictures_read_before_the_words_were_kept(self):
        for p, day in ((self.a, 27), (self.b, 26)):
            self.store.meta(f"pic:{p}", json.dumps({"v": pics.READER, "dates": [[12, day]], "size": [1000, 1500]}))
        self.assertEqual(pics.cover(self.events[0], self.store), self.b)  # 先看日子
        self.assertEqual(self.shelf.unread()[0], self.c)  # 没读过的先读，这些随后重读
        self.assertEqual(set(self.shelf.unread()), {self.a, self.b, self.c})
        stray, seen = "0" * 32, []
        self.store.meta("loose", json.dumps({stray: "2026-12-25T10:00:00"}))
        with mock.patch.object(self.shelf, "_get", side_effect=lambda p, size, to: seen.append(p) or False), mock.patch.object(pics, "brain", return_value=None):
            self.shelf.read("python", 20)
        seen = list(dict.fromkeys(seen)); self.assertEqual((set(seen[:2]), set(seen[2:])), ({self.c, self.b}, {stray, self.a}))  # 没读过的、要放大看的在前，散图和重读的在后；同一批是一起取的，先后不定

    def test_one_act_after_another_is_a_table(self):
        """旧的读图结果只留下了字：一段接着一段的时间，不管隔着什么，都要重读一次。"""
        line = ["16:40-16:55", "甲团", "16:57-17:12", "乙团", "17:14-17:29", "丙团", "17:31-17:46", "丁团", "17:48-18:03"]
        self.assertTrue(tt.many(line)); self.assertFalse(tt.many(["16:40-16:55 甲团", "18:00-20:00 特典"]))

    def test_a_table_missed_by_the_old_rules_is_read_again(self):
        """写着好几段时间、以前没认出是时间表的：认表的办法改进了就重读一次，读过还不是的不再重读。"""
        text = ["12.26", "甲团", "17:30-19:30", "乙团", "18:00-20:00", "丙团", "18:30-20:30"]; new = pics.digest([[[10, 40 * i, 90, 40 * i + 30], t, 1.0] for i, t in enumerate(text)], [1000, 1500])
        old = {k: v for k, v in new.items() if k != "t"}; self.assertNotIn("rows", new); seen = lambda n: (self.store.meta(f"pic:{self.a}", json.dumps(n)), pics.notes(self.store, self.a) is not None)[1]
        self.assertEqual([seen(old), self.a in self.shelf.unread(), seen(new), seen({**old, "text": ["12.26", "某某公演"]})], [False, True, True, True])

    def test_odd_picture_names_are_ignored(self):
        self.assertEqual(pics.of(event(sources=[{"kind": "主催", "pics": ["../../etc/passwd", "a b", self.a]}])), [self.a])

    def test_a_gift_list_is_not_the_poster(self):
        """礼包清单上也写着日子和名字：封面用主海报，票价照它写的补上。"""
        ev = {**self.events[0], "title": "摇滚是一种态度", "prices": [], "tags": []}
        self.says(self.a, "Rock Is An", "12.26 16:00")
        gifts = ["礼包一览", "摇滚是一种态度", "普票", "VIP", "SVIP", "福利明细", "¥68·40人", "¥148·40人", "¥209·30人", "12.26 16:00", "特调券¥49.9/张"]
        self.says(self.b, *gifts)
        self.assertEqual(pics.cover(ev, self.store), self.a)
        self.assertEqual([(x["name"], x["price"]) for x in pics.fares(ev, self.store)], [("普票", 68), ("VIP", 148), ("SVIP", 209)])
        for bad in (["SVIP", "VIP"] + ["¥380", "¥580"], ["VIP", "SVIP", "¥380"], ["普票", "¥68"]):  # 名字和价钱对不上的不猜
            self.says(self.b, "摇滚是一种态度", "12.26 16:00", *bad)
            self.assertEqual(pics.fares(ev, self.store), [], bad)

    def test_the_dj_part(self):
        """「DJ PART」下面的是 DJ，不当成同名的偶像。"""
        rows = [cell(300, 100, "IDOL PART"), cell(100, 200, "14:00-14:20"), cell(400, 200, A), cell(300, 300, "DJ PART"), cell(100, 400, "16:30-17:00"), cell(400, 400, B), cell(300, 500, "LIVE PART"), cell(100, 600, "18:00-18:20"), cell(400, 600, C)]
        self.store.meta(f"pic:{self.a}", json.dumps({"v": pics.READER, "rows": rows, "size": [900, 1200], "dates": []}))
        t = [{"pic": self.a, "rows": [{"a": 840, "b": 860, "n": A}, {"a": 990, "b": 1020, "n": B}, {"a": 1080, "b": 1100, "n": C}]}]
        self.assertEqual((pics.decks(t, self.store), [r.get("dj") for r in t[0]["rows"]]), ({B}, [None, 1, None]))

        t = [{"pic": "", "rows": [{"a": 840, "b": 860, "n": A}, {"a": 990, "b": 1020, "n": B}]}]
        self.assertEqual((pics.decks(t, self.store, [B]), [r.get("dj") for r in t[0]["rows"]]), ({B}, [None, 1]))  # 帖子里写着「参演DJ」

        t = [{"pic": "", "rows": [{"a": 840, "b": 860, "n": "TakeBlue"}, {"a": 990, "b": 1020, "n": "梦沫Momoo"}]}]  # 放歌的名字里带着自己的团，团照样是团
        self.assertEqual((pics.decks(t, self.store, ["梦沫Momoo_TakeBlue"], [A, "TakeBlue"]), [r.get("dj") for r in t[0]["rows"]]), ({"梦沫Momoo", "梦沫Momoo_TakeBlue"}, [None, 1]))

    def test_covers_are_fetched_once(self):
        self.says(self.a, "2026.12.26")
        self.assertEqual((self.shelf.covers(), self.shelf.covers()), (1, 0))
        self.assertEqual(self.got, [f"https://wx1.sinaimg.cn/orj360/{self.a}.jpg"])

    def later(self, minutes=0, names=(A, B, C)):
        """同一张时间表，从第二组起往后挪。"""
        return [cell(400, 40, "2026.12.26")] + [cell(100, 200 + 60 * i, f"17:{20 * i + (minutes if i else 0):02d}-17:{20 * i + 15 + (minutes if i else 0):02d}") for i in range(3)] + [cell(400, 200 + 60 * i, n) for i, n in enumerate(names)]

    def test_the_newest_timetable_wins(self):
        ev = self.events[0]
        ev["sources"] = [{"kind": "主催", "author": "甲", "url": "u1", "at": "2026-12-20T10:00:00", "pics": [self.a]}, {"kind": "主催", "author": "乙", "url": "u2", "at": "2026-12-25T10:00:00", "pics": [self.b]}]
        self.learn(self.a, self.table())
        self.learn(self.b, self.later(4))
        self.assertEqual([t["pic"] for t in pics.timetable(ev, self.store, self.events, [])], [self.b])  # 改之前的那版不会又当成一个舞台
        ev["sources"][0]["pics_at"] = "2026-12-25T12:00:00"  # 甲后来编辑微博换了图
        self.assertEqual([t["pic"] for t in pics.timetable(ev, self.store, self.events, [])], [self.a])
        ev["sources"][0]["more"] = [[self.c, "2026-12-25T13:00:00"]]  # 又在评论区贴了一张
        self.learn(self.c, self.later(3))
        self.assertEqual([t["pic"] for t in pics.timetable(ev, self.store, self.events, [])], [self.c])

    def test_a_swapped_timetable_says_who_moved(self):
        ev = self.events[0]
        ev["sources"] = [{"kind": "主催", "author": "甲", "url": "u1", "at": "2026-12-20T10:00:00", "pics": [self.a]}]
        ev["tt_note"] = {"by": A, "at": "2026-12-25T08:50:00", "url": "n"}
        self.learn(self.a, self.table())
        self.assertEqual(self.shelf.moved(self.events, []), [])  # 第一次有时间表，没什么可比
        d = self.shelf.dress(ev, self.events, [])
        self.assertEqual((d["tt_note"]["by"], "tt_was" in d), (A, False))  # 有人说改了，新的还没贴
        ev["sources"][0].update(pics=[self.b], pics_at="2026-12-25T09:30:00")
        self.assertEqual(self.shelf.moved(self.events, []), [])  # 换上的图还没读
        self.learn(self.b, self.later(4))
        clock = mock.patch.object(pics, "now", return_value=dt.datetime(2026, 12, 25, 10, 0))
        clock.start(); self.addCleanup(clock.stop)
        (e, what, url), = self.shelf.moved(self.events, [])
        self.assertEqual((what, url), (f"时间表已调整：{B} 17:20 → 17:24、{C} 17:40 → 17:44", "u1"))
        d = self.shelf.dress(ev, self.events, [])
        self.assertEqual((d["tt_was"], d["tt_note"]), ({B: 1040, C: 1060}, None))
        self.assertEqual(self.shelf.moved(self.events, []), [])  # 说过一次就好
        self.learn(self.b, self.later(3))
        self.assertEqual(self.shelf.moved(self.events, []), [])  # 还是那张图，只是读得更准了
        self.assertEqual(self.shelf.dress(ev, self.events, [])["tt_was"], {B: 1040, C: 1060})
        had = json.loads(self.store.meta(f"tt:{ev['id']}"))
        self.store.meta(f"tt:{ev['id']}", json.dumps({**had, "pics": [self.b] * 3, "from": [self.b]}))
        self.assertEqual(self.shelf.moved(self.events, []), [])
        self.assertNotIn("tt_was", self.shelf.dress(ev, self.events, []))

    def test_an_old_picture_is_no_fresh_change(self):
        ev = self.events[0]
        ev["sources"] = [{"kind": "主催", "author": "甲", "url": "u1", "at": "2026-12-15T10:00:00", "pics": [self.a]}]
        self.learn(self.a, self.table())
        self.shelf.moved(self.events, [])
        ev["sources"].append({"kind": "团体", "author": "乙", "url": "u2", "at": "2026-12-20T10:00:00", "pics": [self.b]})
        self.learn(self.b, self.later(4))
        with mock.patch.object(pics, "now", return_value=dt.datetime(2026, 12, 24, 9, 0)):
            self.assertEqual(self.shelf.moved(self.events, []), [])  # 四天前就贴着的图，今天才换它来看
        had = {"pics": [self.b], "rows": json.loads(self.store.meta(f"tt:{ev['id']}"))["rows"], "at": "2026-12-24T09:00:00", "was": {B: 1040}, "from": [self.a]}
        self.store.meta(f"tt:{ev['id']}", json.dumps(had))
        self.shelf.moved(self.events, [])  # 先前记错的也收回来
        self.assertNotIn("tt_was", self.shelf.dress(ev, self.events, []))

    def test_lines_in_the_post_beat_the_picture(self):
        ev = self.events[0]
        ev["sources"] = [{"kind": "主催", "author": "甲", "url": "u1", "at": "2026-12-20T10:00:00", "pics": [self.a]}]
        self.learn(self.a, self.table())
        src = ev["sources"][0]
        seen = pics.timetable(ev, self.store, self.events, [])
        self.assertTrue(seen)
        self.shelf.moved(self.events, [])
        rows = [[r["a"] + 5, r["b"] + 5, r["n"]] for r in seen[0]["rows"]] + [[1400, 1415, "第一次抽奖:五寸团切"]]
        src["rows"] = rows
        got, = pics.timetable(ev, self.store, self.events, [])
        self.assertEqual([[r["a"], r["b"], r["n"]] for r in got["rows"]], rows)
        self.assertEqual((got["pic"], got["rows"][-1]["rest"]), (seen[0]["pic"], 1))  # 图还能放大看
        self.assertEqual(self.shelf.moved(self.events, []), [])  # 从看图换成看正文，不算主催改了时间
        src["rows"] = [[a + 20, b + 20, n] if i == 0 else [a, b, n] for i, (a, b, n) in enumerate(rows)]
        self.assertEqual(len(self.shelf.moved(self.events, [])), 1)  # 正文改了时间才算
        self.assertEqual(self.shelf.rough(), [])  # 有正文就不用再细读图
        src["rows"] = []  # 手写的那份拿掉了，照着同一张图来：不是主催改了时间
        self.assertEqual(pics.timetable(ev, self.store, self.events, [])[0].get("said"), None)
        self.assertEqual(self.shelf.moved(self.events, []), [])
        src["rows"] = rows
        self.shelf.moved(self.events, [])
        src["pics"] = []
        self.assertIsNone(pics.timetable(ev, self.store, self.events, [])[0]["pic"])

    def test_two_stages_are_not_two_versions(self):
        x, y = [[A, 600, 620], [B, 620, 640], [C, 640, 660]], [["D", 600, 620], ["E", 620, 640]]
        self.assertEqual(moves(x, x + y), {})  # 后来又贴了另一个舞台的
        self.assertEqual(moves(x, y), {})
        self.assertEqual(moves(x, [[A, 600, 620], [C, 620, 640], [B, 640, 660]]), {C: (640, 620), B: (620, 640)})
        self.assertTrue(pics.older({(600, A), (625, B), (650, C)}, {(600, A), (620, B), (640, C)}))
        self.assertFalse(pics.older({(600, A), (625, B), (650, C)}, {(900, A), (920, B), (940, C)}))  # 同一批团的下半场

    def test_the_bar_takes_its_colour_from_the_poster(self):
        self.says(self.a, "2026.12.26")
        self.shelf.covers()
        seen = []

        def run(cmd, **kw):
            seen.append((cmd[-1], set(kw["env"])))
            return SimpleNamespace(returncode=0, stdout=json.dumps({"pid": self.a, "tint": ["#ffb0a0"]}), stderr="")
        with mock.patch.object(pics.subprocess, "run", side_effect=run):
            self.shelf.tints("py")
            self.shelf.tints("py")
        self.assertEqual(seen, [(self.a, {"PATH", "HOME", "PYTHONIOENCODING"})])
        self.assertEqual(self.shelf.dress(self.events[0], self.events, [])["tint"], ["#ffb0a0"])
        self.store.meta(f"pic-tint:{self.a}", '["#fe99b2"]')  # 老规则取的：先照用，下一轮重新取
        self.assertEqual(self.shelf.dress(self.events[0], self.events, [])["tint"], ["#fe99b2"])
        with mock.patch.object(pics.subprocess, "run", side_effect=run):
            self.shelf.tints("py")
        self.assertEqual(self.shelf.dress(self.events[0], self.events, [])["tint"], ["#ffb0a0"])

    def test_when_the_stage_ends(self):
        row = lambda n, a, b, **k: {"n": n, "a": a, "b": b, **k}
        acts = [row("甲", 940, 960), row("乙", 960, 980), row("丙", 980, 1000)]
        self.assertEqual(pics.last([{"rows": acts}]), {"last": 1000})
        self.assertEqual(pics.last([{"rows": [*acts, row("特典会", 1000, 1200, rest=1)]}]), {"last": 1000})
        self.assertEqual(pics.last([{"rows": [*acts, row("换气时间", 1000, 1010, rest=1), row("跨年SP环节", 1010, 1030, rest=1), row("终演后特典", 1030, 1100, rest=1)]}]), {"last": 1030})
        self.assertEqual(pics.last([{"rows": [*acts, row("最后的歌声+新年好运", 1000, 1015, rest=1)]}]), {"last": 1015})
        self.assertEqual(pics.last([{"rows": [*acts, row("丁", 1000, None)]}]), {"est": 1020})  # 最后一组只写了上台时间
        self.assertEqual(pics.last([{"rows": [*acts, row("丁", 1000, None)]}, {"rows": [row("戊", 1000, 1080)]}]), {"last": 1080})  # 另一个场地演得更晚
        self.assertEqual(pics.last([{"rows": [row(n, a, None) for n, a in (("甲", 600), ("乙", 625), ("丙", 650))]}]), {"est": 675})
        self.assertEqual(pics.last([]), {})
        self.assertEqual([pics.last([{"rows": acts}], ["团"] * n) for n in (3, 5, 9)], [{"last": 1000}, {"last": 1000}, {"est": 1000}])  # 九家只知道三家几点上台，后面还有没有人说不准

    def test_the_meet_and_greet_after_the_stage(self):
        row = lambda n, a, b, **k: {"n": n, "a": a, "b": b, **k}
        ev = {"id": 1, "title": "某某拼盘", "date": "2026-12-27", "start": "13:00", "open": "12:40", "end": None, "lineup": [], "sources": []}
        acts = [row("甲", 780, 800, pa=820, pb=910), row("乙", 800, 960), row("丙", 960, 1000)]
        self.assertIsNone(pics.after(ev, [{"rows": acts}]))
        self.assertEqual(pics.after(ev, [{"rows": [*acts, row("特典会", 1010, 1130, rest=1)]}]), [1010, 1130])
        self.assertEqual(pics.after(ev, [{"rows": [*acts, row("丁", 1000, 1020, pa=1030, pb=1100), row("戊", 1020, 1040, pa=1040, pb=1130)]}]), [1040, 1130])
        self.assertEqual(pics.after(ev, [{"rows": [*acts, row("丁", 1000, 1020, pa=1030, pb=1100, p="平特场外A"), row("戊", 1020, 1040, pa=1040, pb=1130, p="场内终特")]}]), [1040, 1130])  # 写明是平特的，开始得晚也不算终特
        self.assertEqual(pics.after({**ev, "start": "22:00"}, [{"rows": [row("甲", 1320, 1380), row("乙", 1380, 1440), row("终演后特典", 0, 120, rest=1)]}]), [1440, 1560])  # 过了零点

        def read(*rows):
            tt, note = [{"pic": "x", "rows": acts}], {"rows": [[b, s, 0.99] for b, s in rows], "size": [1000, 1400], "v": pics.READER}
            store = mock.Mock(meta=lambda k: json.dumps(note) if k == "pic:x" else None)
            with mock.patch.object(pics, "of", return_value=["x"]):
                return pics.after(ev, tt, store)
        self.assertEqual(read([[600, 100, 800, 140], "演後終特"], [[540, 160, 800, 190], "16:50-18:50"], [[10, 160, 300, 190], "同窗票¥130"]), [1010, 1130])  # 时间写在底下
        self.assertEqual(read([[10, 900, 400, 940], "特典时间17：00-19：00"]), [1020, 1140])
        words = {"text": ["6/12/27", "某某拼盘", "特典会开始", "17:00", "某某商场"], "size": [1000, 1400], "v": pics.READER}
        with mock.patch.object(pics, "of", return_value=["x"]):  # 没有时间表的海报，一行上下两格
            self.assertEqual(pics.after({**ev, "end": "16:40"}, [], mock.Mock(meta=lambda k: json.dumps(words))), [1020, None])
        self.assertEqual(read([[10, 900, 400, 940], "开场12:40开演13:00特典17:00"]), [1020, None])
        self.assertEqual(read([[10, 900, 200, 940], "特典会"], [[600, 902, 800, 940], "17:00-19:00"]), [1020, 1140])  # 隔得远，同一行
        self.assertEqual(read([[10, 900, 200, 940], "最早的特典会"], [[400, 902, 480, 940], "17:00"], [[600, 902, 680, 940], "19:00"]), [1020, 1140])  # 开始、结束各占一列
        self.assertEqual(read([[10, 900, 400, 940], "终演后特典会-19:00"]), [1000, 1140])  # 只写了到几点：从台上演完算起
        for no in ("平特17:00-19:00", "特典券 17:00-19:00", "特典时间13:40-15:10"):  # 平特、卖券，还有台上没演完的
            self.assertIsNone(read([[10, 900, 400, 940], no]), no)

    def test_the_groups_own_times_settle_when_the_show_is_over(self):
        """海报没写终特：几个团自己写的对得上，就用她们的；别的场次、前特不算。"""
        ev = {"id": 1, "title": "某某拼盘", "date": "2026-12-27", "start": "13:00", "open": None, "end": None, "lineup": ["甲", "乙"], "sources": []}
        rows = [{"rows": [{"n": "甲", "a": 780, "b": 800}, {"n": "乙", "a": 960, "b": 1000}]}]
        own = [["乙", 1010, 1100, "", 960, False], ["甲", 1000, 1090, "终", 780, False]]
        self.assertEqual(pics.after(ev, rows, None, own), [1000, 1100])
        self.assertIsNone(pics.after(ev, rows, None, [["甲", 1010, 1100, "", 1200, False], ["乙", 1010, 1100, "前", 960, True], ["乙", 1010, 1100, "", None, False], ["甲", 830, 920, "平", 780, True], ["甲", None, None, "终", 780, True]]))
        alone = {**ev, "start": "19:00", "lineup": ["甲"]}
        self.assertEqual(pics.after(alone, [], None, [["甲", 1290, None, "", 1140, True]]), [1290, None])  # 单独公演，演完才特典
        self.assertIsNone(pics.after({**alone, "lineup": ["甲", "乙"]}, [], None, [["甲", 1290, None, "", 1140, True]]))

    def test_where_the_perks_are_and_the_secret_part(self):
        """「11:40-12:00 甲 12:20-13:50 平特 场外A」：地点写在特典时间右边；「？？？」是神秘环节，不是团。"""
        rows = []
        for i, (n, a, spot) in enumerate((("璨Sannka", 700, "平特 场外A"), ("云梦CloudDream", 720, "平特 场外B"), ("第六页序", 740, "门廊A/B桌"), ("朔望Syzygy", 760, "场内终特"), ("???", 780, ""))):
            y, hm = 200 + 60 * i, lambda x: f"{x // 60}:{x % 60:02d}"
            rows += [cell(80, y, f"{hm(a)}-{hm(a + 20)}", 180), cell(300, y, n, 200), *([cell(560, y, f"{hm(a + 40)}-{hm(a + 130)}", 180), cell(780, y, spot, 160)] if spot else [])]
        items = tt.read_tables(rows, SIZE)[0]["items"]
        self.assertEqual([(i[2], i[4]) for i in items], [("璨Sannka", "平特 场外A"), ("云梦CloudDream", "平特 场外B"), ("第六页序", "门廊A/B桌"), ("朔望Syzygy", "场内终特"), ("???", "")])
        self.assertTrue(tt.is_rest("???") if hasattr(tt, "is_rest") else tt._REST.search("？？？"))
        self.assertFalse(tt._REST.search("?"))

    def test_times_written_on_two_lines(self):
        """「12:00」底下写「12:20」是一段；右边分区和特典也是上下两行；最后几组共用一格「终演后场内物贩」。"""
        hm = lambda x: f"{x // 60}:{x % 60:02d}"
        acts, rows = [("胧月", 720, 740, "谷多星A区"), ("無理GENOME", 740, 760, "谷多星B区"), ("光祈Hikiori", 760, 780, "谷多星C区"), ("Rêver", 780, 805, "谷多星D区"), ("LAMENTiS", 805, 825, ""), ("永昼Eternal", 825, 850, "")], []
        for i, (n, x, y, zone) in enumerate(acts):
            top = 780 + 82 * i
            rows += [[[113, top, 185, top + 31], hm(x), 1.0], [[113, top + 30, 185, top + 61], hm(y), 1.0], [[290, top + 8, 480, top + 52], n, 1.0]]
            if zone:
                rows += [[[559, top + 14, 677, top + 47], zone, 1.0], [[680, top - 1, 751, top + 30], hm(x + 40), 1.0], [[679, top + 30, 751, top + 61], hm(x + 160), 1.0]]
        rows += [[[660, 1120, 745, 1150], "终演后", 1.0], [[650, 1148, 752, 1178], "场内物贩", 1.0], [[660, 1176, 744, 1210], "14:20", 1.0], [[660, 1210, 744, 1246], "16:20", 1.0], [[123, 498, 453, 565], "2027年1月2日", 1.0]]
        table = tt.read_tables(rows, [1600, 2134])[0]
        self.assertEqual(table["items"], [[x, y, n, [x + 40, x + 160], zone] if zone else [x, y, n, [860, 980], "终特"] for n, x, y, zone in acts])
        self.assertTrue(tt.many([r[1] for r in rows]))
        alone = [r for i in range(6) for r in ([[100, 100 + 40 * i, 180, 130 + 40 * i], hm(720 + 20 * i), 1.0], [[300, 100 + 40 * i, 480, 130 + 40 * i], acts[i][0], 1.0])]
        self.assertEqual([i[:3] for i in tt.read_tables(alone, [1600, 2134])[0]["items"]], [[720 + 20 * i, 740 + 20 * i if i < 5 else None, acts[i][0]] for i in range(6)])  # 只写几点开始、一行一个的，照旧

    def test_only_the_start_and_the_floor(self):
        """左边一列只写几点上台，右边一列写平特几点到几点、在几楼：左边的是演出，过了零点接着排，楼层跟在特典后面。"""
        hm = lambda x: f"{x // 60 % 24}:{x % 60:02d}"
        acts, rows = [("胧月", 1290), ("無理GENOME", 1320), ("光祈Hikiori", 1350), ("Rêver", 1380), ("LAMENTiS", 1410), ("永昼Eternal", 1440), ("薛定谔的喵", 1470)], []
        for i, (n, x) in enumerate(acts):
            top = 300 + 80 * i
            rows += [[[100, top, 190, top + 34], hm(x), 1.0], [[300, top, 560, top + 34], n, 1.0], [[800, top, 870, top + 34], "平特", 1.0], [[900, top, 960, top + 34], "5楼", 1.0], [[1050, top, 1290, top + 34], f"{hm(x + 40)}-{hm(x + 160)}", 1.0]]
        items = tt.read_tables(rows, [1500, 1000])[0]["items"]
        self.assertEqual([(i[0], i[2], i[3]) for i in items], [(x, n, [(x + 40) % 1440, (x + 160) % 1440]) for n, x in acts])
        self.assertEqual({i[4] for i in items}, {"平特 5楼"})

    def test_the_desk_between_the_kind_and_the_hours(self):
        """「11:00-11:15 甲 平特 谷多星A 11:45-13:45」：摊位写在平特和时间中间；字母没读准的（B 像「日」、D 像「·」「0」），照「同一桌同一时间只有一组」补回来。"""
        hm, rows, names = lambda x: f"{x // 60}:{x % 60:02d}", [[[1085, 40, 1288, 78], "MEET INFO", 1.0]], ("光祈Hikiori", "风铃祈愿", "白兔狸藻", "無理GENOME", "胧月", "Faelune", "SunnyPetit", "恋时青空", "Angelic", "绮幻人形", "青苔法则", "Solstella")
        for i, (n, desk) in enumerate(zip(names, ("A", "日", "C", "·", "E", "F", "A", "日", "C", "0", "E", "F"))):
            y, at, meet = 100 + 36 * i, 660 + 15 * i, 705 + 15 * i + 40 * (i // 6)
            rows += [[[203, y, 384, y + 30], f"{hm(at)} - {hm(at + 15)}", 1.0], [[600, y, 760, y + 30], n, 1.0], [[966, y, 1030, y + 30], "平特", 1.0], [[1070, y, 1173, y + 30], "谷多星" + desk, 1.0], [[1217, y, 1398, y + 30], f"{hm(meet)} - {hm(meet + 120)}", 1.0]]
        for i, n in enumerate(("LAMENTiS", "月匙Moon-Key", "G-FO4CE")):
            y, at = 532 + 36 * i, 840 + 20 * i
            rows += [[[203, y, 384, y + 30], f"{hm(at)} - {hm(at + 20)}", 1.0], [[600, y, 760, y + 30], n, 1.0], [[966, y, 1030, y + 30], "终特", 1.0], [[1090, y, 1153, y + 30], "场内", 1.0], [[1217, y, 1398, y + 30], "21:50 - 23:50", 1.0]]
        items = tt.read_tables(rows, [1600, 2217])[0]["items"]
        self.assertEqual([(i[2], i[3], i[4]) for i in items[:12]], [(n, [705 + 15 * i + 40 * (i // 6), 825 + 15 * i + 40 * (i // 6)], "平特 谷多星" + "ABCDEF"[i % 6]) for i, n in enumerate(names)])
        self.assertEqual([i[3:] for i in items[12:]], [[[1310, 1430], "终特 场内"]] * 3)
        for r in rows:  # 那一格写的是一个个不同的团，就不是摊位
            if r[1].startswith("谷多星"):
                r[1] = "甲乙丙丁戊己庚辛壬癸子丑"[(r[0][1] - 100) // 36] + "某团"
        self.assertEqual({i[4] for i in tt.read_tables(rows, [1600, 2217])[0]["items"][:12]}, {"平特"})

    def test_the_last_groups_share_the_hours_below(self):
        """前面的组写着平特几点，后面的只写「场内后特」；表底那一栏写着「演后终特 18:50-20:50」。"""
        hm, rows = lambda x: f"{x // 60}:{x % 60:02d}", [[[629, 1018, 975, 1090], "2027·01.02", 1.0]]
        for i in range(8):
            at, y = 960 + 20 * i, 100 + 70 * i
            rows += [[[320, y, 530, y + 58], f"甲乙丙丁戊己庚辛"[i] + "团Alpha", 1.0], [[663, y, 937, y + 58], f"{hm(at)}-{hm(at + 20)}", 1.0]]
            rows += [[[1040, y, 1300, y + 58], f"{hm(at + 55)}-{hm(at + 145)}", 1.0], [[1330, y, 1500, y + 58], f"平特{'ABCD'[i]}区", 1.0]] if i < 4 else [[[1168, y, 1297, y + 58], "场内后特", 1.0]]
        rows += [[[726, 700, 873, 758], "演后终特", 1.0], [[647, 780, 955, 838], "18:50-20:50", 1.0]]
        self.assertEqual([i[3:] for i in tt.read_tables(rows, [1600, 1200])[0]["items"]][3:8], [[[1075, 1165], "平特D区"], *[[[1130, 1250], "场内终特"]] * 4])

    def test_perks_with_start_and_end_in_two_columns(self):
        rows = []
        for i, (n, zone, x, y) in enumerate((("甲团Alpha", "场冰A区", "19:35", "20:25"), ("乙团Beta", "场外C区", "20:00", "20:50"), ("丙团Gamma", "场外口区", "19:45", "20:35"), ("丁团Delta", "C区", "20:30", "21:20"))):
            rows += [[[a, 100 + 60 * i, a + 100, 130 + 60 * i], s, 1.0] for a, s in ((100, n), (300, zone), (500, x), (700, y))]
        got = tt.read_perks(rows, [1000, 700])
        self.assertEqual([(s["left"][0], s["a"], s["b"], s["p"]) for s in got], [("甲团Alpha", 1175, 1225, "场外A区"), ("乙团Beta", 1200, 1250, "场外C区"), ("丙团Gamma", 1185, 1235, "场外D区"), ("丁团Delta", 1230, 1280, "场外C区")])

    def test_a_picture_of_nothing_but_perks(self):
        """「After Live」：一格一组，名字底下写「14:00–15:30 A区」，在另一个馆办。"""
        names, at = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"], ["14:00-15:30 A区", "14:20-15:50B区", "14:40-16:10 C区", "16:00-17:30 A区"]
        rows = [[[60 + 300 * (i % 2), 200 + 200 * (i // 2), 200 + 300 * (i % 2), 235 + 200 * (i // 2)], n, 0.99] for i, n in enumerate(names)]
        rows += [[[20 + 300 * (i % 2), 250 + 200 * (i // 2), 250 + 300 * (i % 2), 285 + 200 * (i // 2)], s, 0.99] for i, s in enumerate(at)]
        rows += [[[100, 600, 300, 700], "12.27", 1.0], [[350, 600, 700, 640], "上海·某某6号馆", 1.0], [[350, 650, 700, 680], "长宁区长宁路823号又又中心B1楼", 1.0]]
        note = pics.digest(rows, [700, 900])
        self.assertEqual(len(note["meet"]), len(rows))
        ev = {"id": 1, "title": "某某拼盘", "date": "2026-12-27", "start": "13:20", "open": None, "end": None, "lineup": names, "sources": [], "venue": "某某公园(上海市长宁区愚园路1398号B1层)"}
        store = mock.Mock(meta=lambda k: json.dumps({"pic:" + "x" * 32: note, "loose": {"x" * 32: "2026-12-27T00:55:00"}}.get(k)))
        table = [{"rows": [{"n": n, "a": 800 + 20 * i, "b": 820 + 20 * i} for i, n in enumerate(names[:3])]}]
        more, site = pics.meets(ev, table, store)
        self.assertEqual([(r["pa"], r["pb"], r["p"]) for r in table[0]["rows"]], [(840, 930, "A区"), (860, 950, "B区"), (880, 970, "C区")])
        self.assertEqual((more, site), ([["丁团Delta", 960, 1050, "A区"]], "某某6号馆(长宁区长宁路823号又又中心B1楼)"))
        self.assertEqual(pics.meets({**ev, "date": "2026-12-28"}, [], store), ([], ""))
        self.assertEqual(pics.meets({**ev, "lineup": ["戊", "己", "庚"]}, [], store), ([], ""))
        self.assertEqual(tt.read_perks([[[0, 50 * i, 300, 50 * i + 30], f"{12 + i}:00-{13 + i}:00 某某", 1.0] for i in range(5)], [700, 900]), [])  # 一场接一场的是演出

    def test_two_prints_of_one_timetable(self):
        a, b = [{"a": 720, "b": 745, "n": "ReRa"}, {"a": 745, "b": 770, "n": "JADX"}], [{"a": 720, "b": 745, "n": "ReRa", "pa": 765, "pb": 855, "p": "A区"}]
        tt.patch(a, b, {"ReRa", "JADX"})
        self.assertEqual(a, [{"a": 720, "b": 745, "n": "ReRa", "pa": 765, "pb": 855, "p": "A区"}, {"a": 745, "b": 770, "n": "JADX"}])

    def board(self, pid, names, mark="2026.12.31", more=()):
        self.learn(pid, [cell(400, 40, mark)] + [c for i, n in enumerate(names) for c in (cell(100, 200 + 60 * i, f"{17 + i // 3}:{20 * (i % 3):02d}-{17 + (i + 1) // 3}:{20 * ((i + 1) % 3):02d}"), cell(400, 200 + 60 * i, n))] + [*more], (2000, 2600))

    def test_another_group_takes_the_slot(self):
        """主催换了时间表：有一格换成了阵容里没有的团。别的团转发的是旧表，不能拿旧表把新的盖回去；被换下来的不再算在阵容里。"""
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Epsilon", "己团Zeta", "庚团Eta", "辛团Theta", "壬团Iota"]
        pool = Pool({n: 9 for n in [*names, "璨Sannka"]}, lambda n: None)
        src = [{"kind": "主催", "author": "某某社", "url": "u", "at": "2026-12-25T20:00", "pics": [self.a], "more": [[self.b, "2026-12-30T00:08"]]}, {"kind": "团体", "author": names[0], "url": "v", "at": "2026-12-29T22:00", "pics": [self.c]}]
        ev = event(date="2026-12-31", start="17:00", title="偶像之夜", lineup=names, sources=src); self.events = [ev]
        self.board(self.a, names); self.board(self.c, names); self.board(self.b, [*names[:5], "璨SannKa", *names[6:]])
        x = self.shelf.dress(ev, self.events, pool)
        self.assertEqual([r["n"] for r in x["tt"][0]["rows"]], [*names[:5], "璨Sannka", *names[6:]])
        self.assertEqual({*x["lineup"]}, {*names, "璨Sannka"} - {names[5]})
        swapped = lambda e=ev: pics.swapped(e, pics.timetable(e, self.store, [e], pool), self.store, [e], pool)
        self.assertEqual(swapped(), {names[5]})
        self.assertEqual(swapped({**ev, "sources": [*src, {"kind": "团体", "author": names[5], "url": "w", "at": "2026-12-30T09:00"}]}), set())  # 换表以后自己又说来
        self.board(self.b, [*names[:5], "看不清的字", *names[6:]]); self.assertEqual(swapped(), set())  # 新表上有一格没认清
        self.board(self.b, names[:4]); self.assertEqual(swapped(), set())  # 只是半张表

    def test_the_groups_bring_the_new_timetable(self):
        """有一组不来了，前面几组都往后挪二十分钟，主办没有另外发：两个团自己写的都跟其中一个团附的新表一样，就用新表。"""
        names = [f"{x}团{y}" for x, y in zip("甲乙丙丁戊己庚辛壬癸", ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa"))]
        pool, at = Pool({n: 9 for n in names}, lambda n: None), lambda i: 1020 + 20 * i
        cells = lambda rows: [cell(400, 40, "2026.12.31")] + [c for i, (n, t) in enumerate(rows) for c in (cell(100, 200 + 60 * i, f"{t // 60}:{t % 60:02d}-{(t + 20) // 60}:{(t + 20) % 60:02d}"), cell(400, 200 + 60 * i, n))]
        self.learn(self.a, cells([(n, at(i)) for i, n in enumerate(names)]), (2000, 2600))
        self.learn(self.c, cells([(n, at(i)) for i, n in enumerate(names)]), (2000, 2600))
        self.learn(self.b, cells([(n, at(i + (i < 3))) for i, n in enumerate(names) if i != 3]), (2000, 2600))
        host = {"kind": "主催", "author": "某某社", "url": "u", "at": "2026-12-25T20:00", "pics": [self.a]}
        one = {"kind": "团体", "author": names[1], "url": "v", "at": "2026-12-27T10:00", "pics": [self.b], "pics_at": "2026-12-29T13:45", "turn": [names[1], at(2), "2026-12-29T13:45"]}
        two = {"kind": "团体", "author": names[0], "url": "w", "at": "2026-12-29T16:30", "pics": [], "turn": [names[0], at(1), "2026-12-29T16:30"]}
        old = {"kind": "团体", "author": names[5], "url": "x", "at": "2026-12-26T09:00", "pics": [self.c], "pics_at": "2026-12-29T21:00", "fresh": True}

        def used(*src):
            ev = event(date="2026-12-31", start="17:00", title="偶像之夜", lineup=names, sources=[*src]); self.events = [ev]
            return [t["pic"] for t in pics.timetable(ev, self.store, [ev], pool)], pics.swapped(ev, pics.timetable(ev, self.store, [ev], pool), self.store, [ev], pool)
        self.assertEqual(used(host, one, two), ([self.b], {names[3]}))
        self.assertEqual(used(host, old, one, two)[0], [self.b])  # 别的团改了文字、附的还是旧表
        self.assertEqual(used(host, one), ([self.a], set()))  # 只有一个团这么说
        self.assertEqual(used(host, one, {**two, "turn": [names[0], at(0), "2026-12-29T16:30"]})[0], [self.a])  # 另一个团说的跟新表对不上
        self.assertEqual(used({**host, "pics_at": "2026-12-30T10:00"}, one, two)[0], [self.a])  # 主办后来又发了一张
        self.assertEqual(used({**host, "more": [[self.b, "2026-12-24T10:00"]]}, one, two)[0], [self.a])  # 她们附的是主办改之前的那张

    def test_a_picture_that_stayed_is_not_new(self):
        s = {"kind": "团体", "at": "2026-12-20T10:00", "pics": [self.a, self.b]}
        s.update(redrawn(s, {"pics": [self.a, self.c], "pics_at": "2026-12-25T12:00"}))
        self.assertEqual(pics.posted({"sources": [s]}), {self.a: "2026-12-20T10:00", self.c: "2026-12-25T12:00"})
        s.update(redrawn(s, {"pics": [self.a, self.c], "pics_at": "2026-12-26T12:00"}))
        self.assertEqual(pics.posted({"sources": [s]}), {self.a: "2026-12-20T10:00", self.c: "2026-12-25T12:00"})
        self.assertEqual(redrawn(s, {"pics": [self.b], "pics_at": "2026-12-27T12:00"})["kept"], {})

    def test_two_rounds_of_bonus_in_one_row(self):
        """「前特 2楼 21:15–23:15 & 平特 5楼 1:00–2:00」"""
        names = ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"]
        rows = [c for i, n in enumerate(names) for y in [200 + 60 * i] for c in (cell(100, y, f"{22 + i // 2}:{30 * (i % 2):02d}"), cell(300, y, n), cell(620, y, "前特 2楼"), cell(770, y, f"{19 + i // 2}:{30 * (i % 2):02d} - {21 + i // 2}:{30 * (i % 2):02d}"))]
        self.learn(self.a, [cell(400, 40, "2026.12.31"), *rows, cell(1010, 260, "&", 30), cell(1060, 260, "平特 5楼"), cell(1220, 260, "1:00 - 2:00")], (1600, 2100))
        ev = event(date="2026-12-31", start="22:00", lineup=names, sources=[{"kind": "主催", "author": "某某社", "url": "u", "pics": [self.a]}])
        got = pics.timetable(ev, self.store, [ev], names)[0]["rows"]
        self.assertEqual([(r["pa"], r["pb"], r["p"], r.get("pc")) for r in got], [(1140, 1260, "前特 2楼", None), (1170, 1290, "前特 2楼", [1500, 1560, "平特 5楼"]), (1200, 1320, "前特 2楼", None), (1230, 1350, "前特 2楼", None)])

    def test_a_small_shows_bonus_time_under_the_name(self):
        ev = event(date="2026-12-31", start="15:00", title="次元突破", lineup=["甲团Alpha", "乙团Beta"], sources=[{"kind": "团体", "author": "甲团Alpha", "url": "u", "pics": [self.a]}])
        self.says(self.a, "2026.12.31", "次元突破", "甲团Alpha", "15:00-15:30", "特典16:00-17:00", "乙团Beta", "15:45-16:15", "无料入场")
        self.assertEqual(pics.timetable(ev, self.store, [ev], [])[0]["rows"], [{"a": 900, "b": 930, "n": "甲团Alpha", "pa": 960, "pb": 1020}, {"a": 945, "b": 975, "n": "乙团Beta"}])

    def test_a_logo_the_reader_almost_got(self):
        """海报上都是花体字：读出三个，「STARWINE」是阵容里已有的 StarWinK，不耽误把另外几个补上。"""
        pool = Pool({n: 9 for n in ("StarLight", "Sparkle", "Astoria", "StarWinK", "StarAx1s")}, lambda n: None)
        src = [{"kind": "主催", "author": "某某社", "url": "u", "pics": [self.a]}, {"kind": "团体", "author": "StarAx1s", "url": "v", "pics": []}]
        ev = event(date="2027-01-01", start="17:00", title="冬日大特典会", lineup=["Astoria", "StarAx1s", "StarWinK"], sources=src); self.events = [ev]
        bill = lambda *w: self.shelf.dress(ev, [ev], pool).get("lineup") if not self.says(self.a, "冬日大特典会", "17:00-18:30", *w, "2027/1/1") else 0
        self.assertEqual(bill("StarLight", "STARAMTE", "Sparkle", "STARWINE", "Astoria"), ["StarLight", "Sparkle", "Astoria", "StarAx1s", "StarWinK"])
        self.assertIsNone(bill("StarLight", "Sparkle", "Astoria"))  # 阵容里的 StarWinK 图上找不到：这张图说不准

    def test_the_hall_is_only_on_the_poster(self):
        """帖子里只写了门牌，海报上同一个门牌后面写着「哦哦Live」。"""
        ev = {**self.events[0], "city": "西安", "venue": "陕西省西安市莲湖区某某街某某巷33号负一层"}
        def place(line, **kw):
            self.says(self.a, "2026.12.26", *ev["lineup"], line)
            return pics.place({**ev, **kw}, self.store)
        self.assertEqual(place("ADD:西安市莲湖区某某街某某巷33号负一层 哦哦Live"), "哦哦Live(陕西省西安市莲湖区某某街某某巷33号负一层)")
        for line in ("ADD:西安市莲湖区某某街某某巷33号负一层", "ADD:西安市莲湖区某某街某某巷35号负一层 哦哦Live", "ADD:西安市莲湖区某某街某某巷33号负一层 入场请排队"):
            self.assertIsNone(place(line))
        self.assertIsNone(place("ADD:西安市莲湖区某某街某某巷33号负一层 哦哦Live", venue="甲剧场(某某街某某巷33号负一层)"))

    def test_dress_and_tidy(self):
        self.says(self.a, "2026.12.26")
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
        self.assertEqual(self.store.meta_keys("pic"), [f"pic:{self.a}", f"pic:{self.b}"])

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
            self.assertEqual(self.shelf.read("py", 90), 3)
        self.assertEqual(set(seen[0]), {"PATH", "HOME", "PYTHONIOENCODING"})
        self.assertEqual(self.shelf.unread(), [])
        self.store.drop_meta([f"pic:{self.a}"])
        with mock.patch.object(self.shelf, "_get", return_value=None):  # 网络不通，不算图的错
            for _ in range(5):
                self.shelf.read("py", 90)
        self.assertEqual(self.shelf.unread(), [self.a])
        with mock.patch.object(self.shelf, "_get", return_value=False):
            for _ in range(5):
                self.shelf.read("py", 90)
        self.assertEqual(self.shelf.unread(), [])
        self.assertNotEqual(pics.cover(self.events[0], self.store), self.a)

    def test_the_larger_model_is_kept_only_when_whole(self):
        import hashlib
        body = b"model" * 1000
        class Page(io.BytesIO):
            pass
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pics.urllib.request, "urlopen", side_effect=lambda *a, **k: Page(body)) as get:
            with self.assertLogs("radar", "WARNING"):  # 内容对不上
                self.assertIsNone(pics.brain(Path(d)))
            self.assertEqual(list(Path(d).iterdir()), [])
            with mock.patch.object(pics, "BRAIN", ("https://x", hashlib.sha256(body).hexdigest())):
                self.assertEqual(pics.brain(Path(d)).read_bytes(), body)
                pics.brain(Path(d))
            self.assertEqual(get.call_count, 2)

    def test_a_better_reader_goes_over_the_old_pictures(self):
        """换了模型：以前读的照用，有空再重读；重读没成、或者反倒没读出时间表的，留着以前的。"""
        old = lambda p, rows: self.store.meta(f"pic:{p}", json.dumps({k: v for k, v in pics.digest(rows, [1000, 1500]).items() if k != "eye"}))
        old(self.a, self.table()); old(self.b, self.table()); old(self.c, [cell(10, 10, "2026.12.26")])
        self.shelf.dir.mkdir(exist_ok=True)
        for p in (self.a, self.b, self.c): self.shelf.large(p).write_bytes(b"w")
        self.shelf.rough = lambda: []
        self.assertEqual((self.shelf.unread(), self.shelf.stale(True), self.shelf.stale(False)), ([], [self.a, self.b], [self.c]))
        seen = []

        def run(cmd, **kw):
            fine = cmd[4:] == ["fine", "rec.onnx"]; out = []
            for f in sorted(Path(cmd[3]).glob("*.jpg")):
                seen.append((f.stem, fine)); f.with_suffix(".webp").write_bytes(b"w")
                rows = self.later(4) if f.stem == self.a else []
                out.append(json.dumps({"pid": f.stem, "size": [1000, 1500], "rows": rows, **({"fine": rows} if fine else {})}))
            return SimpleNamespace(returncode=0, stdout="\n".join(out), stderr="")
        get, self.shelf.models = self.shelf._get, self.dir
        with mock.patch.object(pics, "brain", return_value=Path("rec.onnx")), mock.patch.object(pics.subprocess, "run", side_effect=run), mock.patch.object(self.shelf, "_get", side_effect=lambda p, size, to: p != self.c and get(p, size, to)):
            self.shelf.read("py", 90); self.shelf.read("py", 90)
        self.assertEqual(seen, [(self.a, True), (self.b, True)])
        second = lambda p: pics.tables(pics.notes(self.store, p))[0]["items"][1][0]
        self.assertEqual((second(self.a), second(self.b)), (1044, 1040))
        self.assertEqual((self.shelf.stale(True), self.shelf.stale(False), pics.words(pics.notes(self.store, self.c)), self.store.meta(f"pic-try:{self.c}")), ([], [], ["2026.12.26"], None))

    def test_timetables_wait_for_the_larger_model(self):
        """大模型取不到：先用小模型读，不反复读；三小时后再取，取到了再细读一遍。"""
        self.shelf.models, seen = self.dir / "models", []

        def run(cmd, **kw):
            f = next(Path(cmd[3]).glob("*.jpg")); f.with_suffix(".webp").write_bytes(b"w")
            seen.append((f.stem, cmd[4:]))
            return SimpleNamespace(returncode=0, stdout=json.dumps({"pid": f.stem, "size": [1000, 1500], "rows": self.table(), "fine": self.table()}), stderr="")
        self.events[0]["sources"] = self.events[0]["sources"][1:]; self.events[0]["sources"][0]["pics"] = [self.a]
        self.shelf.rough = lambda: []
        self.store.meta(f"pic:{self.a}", json.dumps(pics.digest(self.table(), [1000, 1500], 1)))
        self.shelf.dir.mkdir(exist_ok=True); self.shelf.large(self.a).write_bytes(b"w")
        with mock.patch.object(pics.subprocess, "run", side_effect=run), mock.patch.object(pics, "brain", return_value=None) as get:
            for _ in range(3):
                self.shelf.read("py", 90)
            self.assertEqual((seen, get.call_count), ([(self.a, ["fine"])], 1))
            self.store.meta("brain", "0")
            get.return_value = Path("rec.onnx")
            for _ in range(2):
                self.shelf.read("py", 90)
        self.assertEqual(seen[1:], [(self.a, ["fine", "rec.onnx"])])
        self.assertEqual(pics.notes(self.store, self.a)["eye"], pics.EYE)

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
                self.shelf.read("py", 90)
        self.assertTrue(pics.notes(self.store, self.a) and pics.notes(self.store, self.c))
        self.assertEqual(self.shelf.unread(), [])

    def test_one_cover_times_out(self):
        """有一张封面没取到：其余的照取，后面的图片工作照做。"""
        self.says(self.a, "2026.12.26")
        with mock.patch.object(self.shelf, "_get", return_value=None):
            self.assertEqual(self.shelf.covers(), 0)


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

    def test_a_rule_about_another_show(self):
        """帖子说的「本场禁止摄影」是另一天的场：更正表里写了 cam，就听它的。"""
        x = self.e.store.events()[0]
        self.e.keep_pics([post(id="wb:9", uid="11", url="https://weibo.com/11/AAA", pics=[], text="⚠️本场演出全场禁止摄影")])
        film = lambda: pics.film(self.e.store.events()[0], self.e.store)
        self.assertEqual(film(), [[0, "全场禁止摄影"]])
        with mock.patch.dict(MEND, {"AAA": {x["date"]: {"cam": []}}}):
            self.assertEqual(film(), [])

    def test_the_rule_on_the_poster_of_another_day(self):
        """甲团一条行程写了两天，附着第二天那场的海报（没写日子，写着「话剧演出中全程禁止录像」）：第一天那场不算有这条规定。"""
        src = {**self.src("团体", "33/CCC"), "author": "甲团", "pics": ["p" * 32]}
        self.e.store.meta("pic:" + "p" * 32, json.dumps({"v": pics.READER, "eye": pics.EYE, "size": [1000, 1500], "rows": [cell(100, 60 * i, t) for i, t in enumerate(("话剧·天鹅之歌", "Idol:甲团", "话剧演出中全程禁止录像"))]}))
        day = "2099-02-0{}".format
        for n, title in ((3, "某某联合跨年专场"), (4, "元旦晚会|话剧·天鹅之歌")):
            self.e.store.upsert(self.show(day(n), "西安") | {"title": title, "venue": f"第{n}剧场"}, src)
        self.assertEqual({e["title"]: bool(pics.film(e, self.e.store)) for e in self.e.store.events() if e["city"] == "西安"}, {"某某联合跨年专场": False, "元旦晚会|话剧·天鹅之歌": True})

    def test_a_dance_for_everyone(self):
        """「偶像主题随舞」是大家一起跳，不是哪个团。"""
        self.assertTrue(tt._REST.search("二次元主题随舞") and pics._FINALE.search("二次元主题随舞"))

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

    def test_whether_photos_are_allowed(self):
        """主催原帖里写的记到场次上；还没写全的下回再看；有主催的，不拿团体自己的规矩当全场的。"""
        film = lambda: [pics.film(e, self.e.store) for e in self.e.store.events()]
        old = post(id="wb:9", uid="22", url="https://weibo.com/22/BBB", pics=[], text="1月3日 广州某场\n⚠️本场演出全场禁止摄影 ...全文")
        self.e.keep_pics([old])
        self.assertEqual((film(), self.e.no_cam()), ([[], []], ["https://weibo.com/11/AAA", "https://weibo.com/22/BBB"]))
        self.e.keep_pics([{**old, "text": "1月3日 广州某场\n⚠️本场演出全场禁止摄影\n⭕️安可环节摄影允许"}])
        self.assertEqual((film()[1], self.e.no_cam()), ([[0, "全场禁止摄影"], [1, "安可环节可摄影"]], ["https://weibo.com/11/AAA"]))
        first = self.e.store.events()[0]
        self.e.store.patch(first["id"], sources=[*first["sources"], self.src("团体", "33/CCC")])
        self.e.keep_pics([{**old, "url": "https://weibo.com/33/CCC", "text": "全程允许摄影"}])
        self.assertEqual(film()[0], [])
        self.e.store.patch(first["id"], sources=[self.src("团体", "33/CCC")])
        self.e.keep_pics([{**old, "url": "https://weibo.com/33/CCC", "text": "全程允许摄影"}])
        self.assertEqual(film()[0], [[1, "全程可摄影"]])
        self.e.keep_pics([{**old, "url": "https://weibo.com/33/CCC", "text": "改过了，没有再写"}])  # 帖子改了就按改过的
        self.assertEqual(film()[0], [])


class Doors(unittest.TestCase):
    def test_the_entry_time_is_not_an_act(self):
        """名字在上、时间在下的排法，「入场 12:15-12:30」上面写的是场地。"""
        rows = [[[103, 630, 451, 674], "上海 MAO Livehouse", .97], [[104, 689, 298, 720], "入场 12:15-12:30", .97]]
        for i, (n, s) in enumerate((("甲团", "12:30-12:50"), ("乙团", "12:50-13:10"), ("丙团", "13:10-13:30"), ("丁团", "13:30-13:50"), ("戊团", "13:50-14:10"), ("己团", "14:10-14:30"), ("庚团", "14:30-14:50"), ("辛团", "14:50-15:10"))):
            x, y = 122 + 352 * (i % 4), 1551 + 311 * (i // 4)
            rows += [[[x, y, x + 95, y + 32], n, 1.0], [[x, y + 37, x + 130, y + 62], s, 1.0]]
        t, = tt.read_tables(rows, (1600, 2063))
        self.assertEqual([i[:2] for i in t["items"]], [[a, a + 20] for a in range(750, 910, 20)])

    def test_none_of_the_shows_above(self):
        """「本周的演出场次:」下面列了两场，最后「很遗憾都无法出席」：两场这个团都不来；说的是某位成员的不算。"""
        rows = "本周的演出场次:\n12.26 某某生诞祭\n12.27 某某 Fes\n\n很遗憾都无法出席"
        self.assertEqual(tt.gathered(rows), "本周的演出场次:\n12.26、12.27 本团都无法出席")
        for text in ("成员莫莫因身体原因\n12.26 某某生诞祭\n12.27 某某 Fes\n很遗憾都无法出席", "12.26 某某生诞祭\n演出时间 13:00", "很遗憾都无法出席"):
            self.assertEqual(tt.gathered(text), text)



class LittlePictures(unittest.TestCase):
    """一格一张卡片：团名在上，中间是花体标志，时间在下，时间旁边画着小草莓。"""
    ROWS = [[[112, 1022, 502, 1091], f"{B}(上海)", 0.95], [[637, 1005, 969, 1062], C, 0.97], [[1058, 1026, 1475, 1097], f"{A}(杭州)", 0.96],
            [[207, 1170, 436, 1261], "WOISE", 0.85], [[687, 1179, 932, 1248], "Molko", 0.7], [[1146, 1116, 1384, 1227], "Fairu", 0.92],
            [[119, 1329, 530, 1388], "13:00-13:306", 0.89], [[579, 1331, 1008, 1386], "13:30-14:006", 0.92], [[1048, 1331, 1439, 1385], "14:00-14:30", 0.93],
            [[636, 1461, 962, 1538], "莫莫生日SP", 0.91], [[595, 1780, 964, 1838], "14:30-15:00", 0.94], [[548, 1909, 1053, 1979], "日期：2026年12月26日", 0.99]]

    def test_a_drawing_read_as_a_number(self):
        """「13:00-13:306」：最后那个「6」是小草莓。不合常理的长短、别的数字都不动。"""
        self.assertEqual([tt._clean(x) for x in ("13:00-13:306", "13:30 - 14:006", "13:00-18:306", "13:00-13:30 6号", "13:00-13:30")], ["13:00-13:30", "13:30 - 14:00", "13:00-18:306", "13:00-13:30 6号", "13:00-13:30"])
        t, = tt.read_tables(self.ROWS, (1600, 2134))
        self.assertEqual([i[:2] for i in t["items"]], [[780, 810], [810, 840], [840, 870], [870, 900]])
        rows, = tt.fit([t], event(start="13:00", lineup=[A, B, C]), True, [A, B, C])
        self.assertEqual([(r["a"], r["n"]) for r in rows], [(780, B), (810, C), (840, A), (870, "莫莫生日SP")])

    def test_read_again_when_it_was_missed(self):
        """以前因为这个没认出表的，再读一次。"""
        text = [r[1] for r in self.ROWS]
        self.assertTrue(tt.many(text))
        self.assertFalse(tt.many([x.replace(":306", ":30").replace(":006", ":00") for x in text]))

    def test_half_of_a_fancy_name(self):
        """花体标志「Fairy」「Kira」分两行读，「kira」不是另一个团；有自己主页的、不比它少见多少的，照旧。"""
        names = Pool({"FairyKira": 33, "kira": 2, "Meltic": 20, "NoraMel": 30, "Mel": 9}, {"FairyKira": "1", "Mel": "2"}.get)
        self.assertEqual(pics._whole_names(["Meltic", "FairyKira", "kira"], names), ["Meltic", "FairyKira"])
        self.assertEqual(pics._whole_names(["NoraMel", "Mel"], names), ["NoraMel", "Mel"])
        self.assertEqual(pics._whole_names(["FairyKira", "kira"], ["FairyKira", "kira"]), ["FairyKira", "kira"])


class WhenItWasShown(unittest.TestCase):
    def test_an_old_picture_in_an_edited_post(self):
        """来演的团只改了正文，图还是两天前那张旧表：不能盖过主办后来发的新表。图是编辑时才传上去的，按传上去的时候算。"""
        old, new, late = "008abcdegy1ikiyxitterj30s20gogqy", "00fghijkgy1ikj6f5wo9kj20s20go7pc", "008abcdegy1ikjzcb1jtxj30lu0r3767"
        ev = {"sources": [{"kind": "团体", "url": "https://weibo.com/7/Rylynrvlp", "at": "2026-12-30T16:22:00", "pics_at": "2026-12-31T13:11:38", "pics": [old, late]},
                          {"kind": "团体", "url": "https://weibo.com/8/Ryng4bZ6m", "at": "2026-12-30T20:43:17", "pics": [new]}]}
        at = pics.posted(ev)
        self.assertEqual(sorted(at, key=at.get), [old, new, late])
        self.assertEqual((at[old][:15], at[late][:15]), ("2026-12-30T16:2", "2026-12-31T13:1"))
        self.assertEqual([pics.shown_at(p, u) for p, u in (("t_12345678901234567890", "https://weibo.com/8/Ryng4bZ6m"), (new, "https://www.showstart.com/event/1"))], ["", ""])


if __name__ == "__main__":
    unittest.main()
