import datetime as dt
import unittest

from radar.debut import firsts, marked, said, stamped, titled

AT = dt.date(2026, 12, 20)


class Said(unittest.TestCase):
    """官号自己说的初披露是哪天。"""
    def test_said_in_plain_words(self):
        """「我们的出道演出来啦」下一行才写日期；「初登场就在明天」。"""
        soon = lambda n: str(AT + dt.timedelta(days=n))
        d = AT + dt.timedelta(days=3)
        for text, day in ((f"新的一年,是属于我们的开始。\n我们的出道演出来啦:\n💖{d.month}月{d.day}日|某某聚一场|17:20-17:40\n出征!", 3), (f"【出道演出情报】\n📅{d.month}月{d.day}日", 3), (f"我们将于{d.month}月{d.day}日在某某中心迎来出道首演!", 3),
                          (f"首次演出将会在{d.month}月{d.day}日广州进行,请大家来看我们的首演", 3), (f"{d.month}月{d.day}日初披露演出电切已上架微店", 3), ("初登场就在明天,来提前认识成员吧🪭", 1), ("甲团初披露就在后天啦!", 2)):
            self.assertEqual(str(said(text, AT, {"甲团"})), soon(day), text)
        for text in ("新衣装初披露就在明天", "莫莫初披露就在明天", "乙团初披露就在明天,我们也会到场", f"我们的出道福利\n截止{d.month}月{d.day}日", f"我们出道啦!\n特典券优惠至{d.month}月{d.day}日", f"出道百天!{d.month}月{d.day}日我们在聚一场等你", f"我们的原创曲{d.month}月{d.day}日初披露"):
            self.assertIsNone(said(text, AT, {"甲团"}), text)

    def test_the_day_is_written_beside_it(self):
        for text, day in (("12.27 北京(初披露)", "2026-12-27"), ("甲团 初披露公演\n日期:2027.01.09\n地点:某剧场", "2027-01-09"), ("初披露时间:1.14", "2027-01-14"), ("🎀未来演出日程🎀\n1.3 初披 深圳\n1.9 深圳", "2027-01-03"),
                          ("可公开行程:\n12.26 长春(初披露)\n12.31 长春", "2026-12-26"), ("【初披露】\n✨2026.12.26长春 某livehouse", "2026-12-26"),
                          ("12月20日,新世界树(初披露)网页链接", "2026-12-20"), ("12.25 初披露 【IDOL DREAM 2026】", "2026-12-25"), ("甲团将于12.27初披露！", "2026-12-27"), ("12.26-27(昆明)初披露网页链接", "2026-12-26"),
                          ("12.26 长春(初披露)\n1.1 长春 (初披露)", "2026-12-26")):
            self.assertEqual(str(said(text, AT, {"甲团"})), day, text)

    def test_a_first_time_of_something_else(self):
        for text in ("12.27 新衣装初披露", "12.27 广州 新体制初披露", "12.27 原创曲《某某》初披露", "12.27 新成员小丙初披露", "正式成员初披露 12.27", "恭喜@小丙_甲团 正式出道!12.27 见",
                     "12.27 初披露福利抽奖", "12.19 初披露圆满结束,感谢大家", "预计将于12.31初披露 甲团的微博视频", "下一场 12.27 北京", "甲团 初披露公演\n12.27 北京\n1.3 上海", "12.27|上海 新歌(初披露)"):
            self.assertIsNone(said(text, AT, {"甲团"}), text)


class Marked(unittest.TestCase):
    """主办在阵容、时间表里标了谁。"""
    def test_beside_the_name_or_under_a_heading(self):
        self.assertEqual(marked("14:00-14:20 甲团\n14:25-14:45 丁团（初披露）"), ["丁团"])
        self.assertEqual(marked("【初披露】\n丁团\n戊团\n\n【出演】\n甲团"), ["丁团", "戊团"])
        self.assertEqual(marked("初披露：丁团、戊团"), ["丁团", "戊团"])
        self.assertEqual(marked("甲团\n乙团"), [])
        self.assertEqual(titled("丁团 初披露公演", ["丁团", "甲团"]), ["丁团"])
        self.assertEqual(titled("某某祭 vol.3", ["丁团"]), [])

    def test_only_the_last_of_a_row(self):
        """「甲 / 乙 / 丙 (初披露)」写在一行：括号跟着谁，说的就是谁。"""
        self.assertEqual(marked("参演团: 甲团 / 乙团 / 丁团 (初披露)"), ["丁团"])
        self.assertEqual(marked("甲团、丁团(初披露)、乙团", False), ["丁团"])
        self.assertEqual(marked("初披露:丁团、戊团"), ["丁团", "戊团"])


class Firsts(unittest.TestCase):
    def pick(self, days=(), before=lambda n: False, new=("丁团",), date="2026-12-27", **o):
        e = {"date": date, "title": "某某祭", "lineup": ["甲团", "丁团"], "sources": [{"new": list(new)}], **o}
        return firsts(e, {"甲团": "1", "丁团": "4"}, dict(days), before)

    def test_only_the_named_group(self):
        self.assertEqual(self.pick(), ["丁团"])
        self.assertEqual(self.pick(new=["丁团新衣装"]), [])
        self.assertEqual(self.pick(new=[], days={"1": "2026-12-27"}), ["甲团"])
        self.assertEqual(self.pick(new=[], days={"1": "2026-12-26"}), [])

    def test_not_for_a_group_seen_before(self):
        self.assertEqual(self.pick(before=lambda n: n == "丁团"), [])


class Stamp(unittest.TestCase):
    """盖在格子右上角的章：团名在正下方。"""
    ROWS = [[[60, 940, 250, 980], "甲团"], [[350, 940, 480, 980], "乙团"], [[600, 940, 740, 980], "丙团"], [[80, 980, 230, 1005], "13:30-13:45"],
            [[60, 1210, 250, 1245], "丁团"], [[350, 1210, 480, 1245], "戊团"], [[600, 1210, 740, 1245], "己团"]]

    def read(self, *marks, known="甲乙丙丁戊己"):
        return stamped([*self.ROWS, *marks], lambda s: s if s in {f"{x}团" for x in known} else None)

    def test_the_name_right_below(self):
        self.assertEqual(self.read([[430, 760, 555, 845], "初披露!"], [[170, 1030, 300, 1110], "初披露！"]), ["乙团", "丁团"])

    def test_other_stamps(self):
        self.assertEqual(self.read([[430, 760, 555, 845], "新体制!"], [[430, 760, 555, 845], "新衣装初披露"]), [])

    def test_too_far_below(self):
        self.assertEqual(self.read([[430, 760, 555, 845], "初披露!"], known="戊"), [])
        self.assertEqual(self.read([[1400, 760, 1525, 845], "初披露!"]), [])


class Song(unittest.TestCase):
    def test_the_song_comes_out_not_the_group(self):
        """上面写着作曲、编舞是谁，下面「将于12月31日 某某剧场 初披露」：说的是歌。写了团名的照样算。"""
        song = "甲团.原创9『 下次见 』\n作曲:某某\n编舞:某某\n将于12月31日 某某剧场"
        self.assertIsNone(said(f"{song}初披露", AT, {"甲团"}))
        self.assertEqual(str(said("甲团 初披露公演\n12月31日 某某剧场\n原创1『下次见』 作曲:某某", AT, {"甲团"})), "2026-12-31")


if __name__ == "__main__":
    unittest.main()
