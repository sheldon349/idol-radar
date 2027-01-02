import datetime as dt
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from radar import sources
from radar.cameo import invited, pairs
from radar.cast import _unnumbered, unlisted, came_in, paired, _dress, _team_in, _group_only, _only_half, own_words, _two, _twin_hearts, bio_shade, EAR, HUE, anyway, _DAY, _date, _rest_end, called, echoed, emblems, enrolled, introduced, joined, leavers, missing, parts, resting, row_signs, self_shade, HEXES, Cast, _has, _ranks, briefs, colour, finish, roll, roster, seats, shades, signed, split, sides, stage, stage_name, misnamed, stands, _lone_starts, turned
from radar.pics import READER
from radar.parser import norm_name
from radar.store import Store, now
from radar.who import Homes


def user(uid, name, why="", bio="", fans="2000", **o):
    return {"uid": str(uid), "name": name, "fans": fans, "why": why, "bio": bio, "sex": "f", "face": f"p{uid}", **o}


def her(u, n, r="", c="", a=""):
    return {"u": str(u), "a": a or f"{n}{r}_甲团Alpha", "n": n, "r": r, "c": c, "p": f"p{u}"}


CREW = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝"), her(3, "云羽", "Kumoha", "粉"), her(4, "可可", "Koko", "黄")]
AT = dt.datetime(2026, 12, 25, 20)
ALL = ["莫莫", "琉璃", "云羽", "可可"]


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

    def test_who_says_so_herself(self):
        """简介写着「某团黄色担当」、官号 @ 过的，都是成员；短的团名单独拿来搜。"""
        got = roster(["甲团Alpha"], [user(1, "癞皮", bio="唱跳团体甲团Alpha黄色担当"), user(2, "路人", bio="甲团Alpha 莫莫担当"), user(3, "甲团Alpha_绫夏Ayana", bio="coser"), user(4, "甲团Alpha_图图", bio="coser")], {"甲团Alpha_绫夏Ayana"})
        self.assertEqual([(m["n"], m["c"]) for m in got], [("癞皮", "黄"), ("绫夏", "")])
        self.assertEqual((briefs(["骸時鏡夢GaijiKyoumu"]), briefs(["StarHoney"])), (["骸時鏡夢", "GaijiKyoumu"], []))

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


    def test_a_row_of_hearts_then_a_row_of_accounts(self):
        t = "🩷 ❤ 🩵\n成员:\n@甲 @乙\n@丙\n解释权归官方"
        self.assertEqual(_ranks(t), [("甲", "粉"), ("乙", "红"), ("丙", "水")])
        self.assertEqual((_ranks("🩷❤🩵\n@甲 @乙"), _ranks("今天🩷❤🩵好开心\n@甲 @乙 @丙")), ([], []))
        self.assertEqual(signed("♥担当——莓兔Miyori", her(1, "莓兔", "Miyori")), "红")

    def test_a_table_of_members_or_her_own_words(self):
        """一人一个颜色排在一起的是成员表；自我介绍里写的「应援色」是她自己说的。"""
        crew = [her(1, "TOTO"), her(2, "火山火山"), her(3, "南秋", "Minami")]
        got = shades({"text": "❤火山@火山火山_甲团Alpha\n💙TOTO@TOTO_甲团Alpha\n🤍南秋@南秋Minami_甲团Alpha", "uid": "9", "mentions": []}, crew, "7")
        self.assertEqual({(a.split("_")[0], c) for a, c, n in got if n == 3}, {("火山火山", "红"), ("TOTO", "蓝"), ("南秋Minami", "白")})
        for s in ("应援色:🤍", "应援色：白", "担当色 白色"):
            with self.subTest(s):
                self.assertEqual(shades({"text": f"请多指教。\n{s}\n喜欢:跳舞", "uid": "3", "mentions": []}, crew, "7"), [("南秋Minami_甲团Alpha", "白", 3)])
        self.assertEqual(shades({"text": "请多指教。\n应援色:🤍", "uid": "9", "mentions": []}, crew, "7"), [])
        for s, c in (("来自@甲团Alpha_Official 的黑色🖤担当", "黑"), ("降臨日:12.16\n-應援色:緑💚\n·本體是綠色外星人", "绿"), ("🐟年年 丸丸 三个字随意组合!\n🎂8.6\n🎨🐥🐣💛\n❤️二棒舞台控", "黄")):
            with self.subTest(s):
                self.assertEqual({x[1] for x in shades({"text": s, "uid": "3", "mentions": []}, crew, "7") if x[2] == 3}, {c})
        for s, c in (("🕯️秘聞✝️解禁\n\n@南秋Minami_甲团Alpha\n\n秘聞等級色:🤍\n誕生日期:⚪️", "白"), ("檔案(1/4)\nName:@南秋Minami_甲团Alpha\nDate:4.30\n𝐂𝐨𝐥𝐨𝐫:❤️朱殷#B93A26\n转+关 抽成员cheki*2", "红")):  # 官号一条介绍一位
            with self.subTest(s):
                self.assertEqual([x for x in shades({"text": s, "uid": "7", "mentions": []}, crew, "7") if x[2] == 3], [("南秋Minami_甲团Alpha", c, 3)])

    def test_her_own_ways_of_saying_it(self):
        crew = [her(1, "TOTO"), her(2, "火山火山"), her(3, "南秋", "Minami")]
        for s, c in (("来自@甲团Alpha_Official 的红色担当❤️", "红"), ("应援色是绿", "绿"), ("☬代表色：🪬克莱因藍『002FA7』", "蓝"), ("【担当色】玄色", "黑"), ("🩻蓝色担当", "蓝"), ("元@乙团Beta 绿色担当💚\n@甲团Alpha_Official 水色担当🩵", "水"),
                     ("现役懒鬼/ENFP/银色担当/大王", "银"), ("代表色:来自月亮与星星的黄色", "黄"), ("我是甲团的黄担成员", "黄"), ("💙姓名：南秋Minami", "蓝"), ("可以叫我minami🤍", "白"),
                     ("想当一天绿色担当了", ""), ("恭喜红色担当生日快乐", ""), ("应援色:红\n应援色:蓝", ""), ("@乙团Beta 飞行成员(白担)", ""), ("今天TOTO是我们的红色担当", ""), ("今天也很开心💜", "")):
            with self.subTest(s):
                self.assertEqual([x[1] for x in shades({"text": s, "uid": "3", "mentions": []}, crew, "7") if x[0].startswith("南秋") and x[2] == 3], [c] if c else [])
        self.assertEqual(shades({"text": "应援色:绿", "uid": "3", "via": "别人", "mentions": []}, crew, "7"), [])

    def test_other_member_lists(self):
        crew = [her(1, "TOTO"), her(2, "火山火山"), her(3, "南秋", "Minami"), her(4, "小夏")]
        want = {("TOTO", "黄"), ("火山火山", "白"), ("南秋Minami", "水")}
        for t in ("🐰@TOTO_甲团Alpha 奶油黄💛\n🐦@火山火山_甲团Alpha 珍珠白🤍\n🎐@南秋Minami_甲团Alpha 清水蓝🩵", "出席成员:💛TOTO、🤍火山火山、🩵南秋Minami", "💛-皇帝👑-TOTO\n🤍-愚人🃏-火山火山\n🩵-恋人-南秋Minami",
                  "【黄色】TOTO\n【白色】火山火山\n【水色】南秋Minami", "出席成员:💛🤍🩵@TOTO_甲团Alpha @火山火山_甲团Alpha @南秋Minami_甲团Alpha", "💛|已连接 @TOTO_甲团Alpha\n🤍|已连接 @火山火山_甲团Alpha\n🩵|已连接 @南秋Minami_甲团Alpha"):
            with self.subTest(t):
                self.assertLessEqual(want, {(a.split("_")[0], c) for a, c, n in shades({"text": t, "uid": "7", "mentions": []}, crew, "7") if n == 3})
        one = lambda t, uid="7": [(a.split("_")[0], c, n) for a, c, n in shades({"text": t, "uid": uid, "mentions": []}, crew, "7")]
        self.assertIn(("小夏", "棕", 3), one("【成员披露】\n🤎小夏\n🤎担当色:棕色🤎\n🤎MBTI:ISTJ"))
        self.assertEqual(one("🩶Name 小夏"), [("小夏", "灰", 2)])
        self.assertIn(("小夏", "紫", 3), one("⛓今天是紫色担当@小夏_甲团Alpha 的生日⛓", "9"))
        self.assertEqual(one("想当紫色担当@小夏_甲团Alpha 的人", "9"), [])
        self.assertEqual(one("我们是好朋友!🩷🤍@小夏_甲团Alpha", "2"), [("小夏", "粉", 1)])  # 队友随手点名
        self.assertEqual([x for x in one("今天的小夏好可爱💕") if x[2] > 1], [])


class Leaving(unittest.TestCase):
    def post(self, text, uid="9", day=21):
        return {"text": text, "uid": uid, "author": "x", "mentions": ["莫莫Momo_甲团Alpha"], "at": dt.datetime(2026, 12, day, 9), "url": "u"}

    def test_whose_last_day(self):
        from radar.cast import leavers
        for s, want in (("2026.12.20 莫莫Momo生日毕业典礼 本番", {"1": "2026-12-20"}), ("关于成员莫莫毕业的通知\n最后一场:1月9日", {"1": "2027-01-09"}), ("莫莫大学毕业啦 12.20", {}),
                        ("12.20 莫莫生日SP\n嘉宾:琉璃", {}), ("莫莫生日毕业典礼", {}),
                        ("莫莫的12.15衣装报告,严肃出席小胡桃的毕业演出", {}), ("莫莫毕业sp易拉宝投放\nTime:2026.11.1\n抽一张特典券+3.10r", {"1": "2026-11-01"})):
            with self.subTest(s):
                self.assertEqual(leavers(self.post(s), CREW, "7"), want)
        self.assertEqual(leavers(self.post("关于成员琉璃毕业的通知", uid="7"), CREW, "7"), {"2": "2026-12-21"})
        self.assertEqual(leavers(self.post("【重要运营通知】\n结合成员琉璃Ruri的身体状态,决定:琉璃将在1月17日生日SP结束后,正式从甲团毕业。\n2026年12月23日", uid="7"), CREW, "7"), {"2": "2027-01-17"})
        self.assertEqual(leavers(self.post("12.27 莫莫、云羽助演\n小胡桃毕业公演", uid="7"), CREW, "7"), {})
        for s, want in (("经协商,成员@莫莫Momo_甲团Alpha 、成员@琉璃Ruri_甲团Alpha 将于12月29日演出后,正式从甲团毕业。", {"1": "2026-12-29", "2": "2026-12-29"}),
                        ("【毕业公告】\n成员云羽Kumoha和琉璃,因个人原因,即日起退出。", {"3": "2026-12-21", "2": "2026-12-21"}), ("成员可可在经过慎重考虑后,决定从甲团毕业。\n12.30 最后一场", {"4": "2026-12-30"}),
                        ("【毕业公告】\n成员@莫莫Momo_甲团Alpha 、@新人_甲团Alpha 因学业,将于1月3日正式毕业。\n未使用的特典券于2月15日前可用。", {"1": "2027-01-03"}),
                        ("【毕业公告】\n感谢莫莫一直以来的照顾,成员小丙因学业,将正式从甲团毕业。", {}), ("【毕业公告】\n莫莫将在琉璃毕业后担任队长。", {})):
            with self.subTest(s):
                self.assertEqual(leavers(self.post(s, uid="7"), CREW, "7"), want)
        self.assertEqual(leavers(self.post("甲团成员毕业公告\n即日起解除与成员@琉璃Ruri_甲团Alpha 的合作,正式从甲团脱退,不再参与任何公演。\n剩余成员将继续前行。", uid="7"), CREW, "7"), {"2": "2026-12-21"})

    def test_the_day_is_not_set_yet(self):
        """「举办毕业SP。(日期暂时未定)」后面列着剩余场次：哪一天都不是毕业那天；没展开的「1.16 i ...全文」也不拿最后看到的那天当真。"""
        from radar.cast import leavers, undated
        said = "关于成员【琉璃Ruri】毕业的通知\n\n成员 琉璃Ruri 因学业原因难以兼顾,决定年后从甲团毕业。按照本人意愿将于年后举办毕业SP。(日期暂时未定)\n\n琉璃活动剩余场次\n12.31 in 杭州\n1.16 in 杭州\n1.23 in 合肥\n生日+毕业SP(日期暂定)"
        for s, want, open_ in ((said, {}, {"2"}), (said[:said.index("n 杭州\n1.23")] + " ...全文", {}, set()), ("关于成员琉璃Ruri毕业的通知\n成员琉璃Ruri因学业,将于1月16日毕业。\n剩余场次\n1.9 上海\n1.16 ...全文", {"2": "2027-01-16"}, set())):
            with self.subTest(s):
                self.assertEqual((leavers(self.post(s, uid="7"), CREW, "7"), undated(self.post(s, uid="7"), CREW)), (want, open_))

    def test_trainees_and_helpers_leave_too(self):
        """「研修生某某将于12月31日后结束研修」「某某将于1月31日…正式结束在某团的支援成员身份」：也是离开。"""
        from radar.cast import leavers
        own = lambda s: self.post(s, uid="7")
        self.assertEqual(leavers(own("成员所属变更公告\n一、1月24日的演出,为琉璃作为甲团成员的最后一场演出。\n二、该场演出及特典会结束后,琉璃不再担任「甲团」成员和制作人职务。"), CREW, "7"), {"2": "2027-01-24"})
        for s, want in (("关于@莫莫Momo_甲团Alpha 的研修终了公告\n成员毕业公告\n感谢一直以来的照顾。因个人发展等原因,甲团研修生莫莫Momo将于2026年12月31日后结束研修。\n2026年12月21日", {"1": "2026-12-31"}),
                        ("公告\n甲团 支援成员 琉璃 将于 2027 年 1 月 31 日完成全部既定演出与工作后,正式结束在甲团的支援成员身份。\n自 2026 年 4 月 4 日加入以来,琉璃始终尽心尽力。\n2026年12月17日", {"2": "2027-01-31"}),
                        ("研修生公演\n12.31 莫莫、琉璃出演", {}), ("莫莫结束了今天的研修课程!12.21", {})):
            with self.subTest(s):
                self.assertEqual(leavers(own(s), CREW, "7"), want)
        from radar.cast import resting, unwrap
        self.assertEqual(resting(own("关于成员莫莫、琉璃的公告\n莫莫Momo:因专注学业备考,自12月25日起进入活动休止,预计明年四月回归。\n琉璃Ruri:预计明年一月中旬恢复活动。"), CREW)["2"], ["2026-12-21", "2027-01-10"])
        self.assertEqual(unwrap(["公告", "TENKI 支援成员 Asano 将于 2027 年 1 月 31 日完", "成全部既定演出与工作后,正式结束在TENKI的支援成", "员身份。", "余下场次将持续更新。"]).split("\n")[1],
                         "TENKI 支援成员 Asano 将于 2027年1月31日完成全部既定演出与工作后,正式结束在TENKI的支援成员身份。")

    def test_her_last_show_in_the_schedule(self):
        """行程的名单后面写着「(某某最终场)」：没有「毕业」两个字，也是她的最后一场。"""
        from radar.cast import last_show
        own = lambda s: self.post(s, uid="7")
        self.assertEqual(last_show(own("日期:12.31\n地点:喜邻里\n出席成员:莫琉羽(莫莫最终场)\n\n日期:1.1\n出席成员:琉羽"), CREW), {"1": "2026-12-31"})
        self.assertEqual(last_show(own("2027.01.09 某某FES 3.0(琉璃最终场)\n2027.01.10 某某之夜"), CREW), {"2": "2027-01-09"})
        self.assertEqual(last_show(own("⏰12.28-12.29成都 某某剧场(💛可可终场)"), CREW), {"4": "2026-12-29"})
        self.assertEqual(last_show(own("🧁制作人\n💿@莫莫Momo_甲团 (12.28毕业)\n💿@琉璃_甲团\n📍1.17 天津"), CREW), {"1": "2026-12-28"})  # 成员名单上括号里写着
        self.assertEqual(last_show(own("曲目《某某》(1.17毕业)\n💿琉璃 (1月17日正式毕业)"), CREW), {"2": "2027-01-17"})
        for s in ("12.31 某某之夜(今年最终场)", "12.31 某某之夜(巡演最终场)", "出席成员:莫莫(莫莫最终场)", "12.31 莫莫(琉璃最后一首歌)"):
            self.assertEqual(last_show(own(s), CREW), {}, s)

    def test_the_notice_says_when(self):
        """「将于1月2日毕业。请尽量于本场完成兑换」一行里前一句是日子；「具体毕业日期暂未确定」不拿发帖日顶上；后来写明了的，盖过先前猜的。"""
        own = lambda s, day=21: self.post(s, uid="7", day=day)
        first = own("【重要公告】\n关于甲团后续毕业安排\n莫莫和琉璃因工作安排,将会计划提前毕业,二人具体的毕业日期、毕业公演安排暂未确定。\n2026年12月1日", 1)
        then = own("【重要公告】\n成员莫莫将于 2026 年 12 月 26 日活动当天举办生日 SP,并在本场完成毕业。需要兑换的粉丝,请尽量于本场完成兑换。\n成员琉璃将于2027年1月2日举办生日SP,并在本场完成毕业。需要兑换的粉丝,请尽量于本场完成兑换。\n"
                   "成员云羽、可可将于 2027 年 1 月 9 日举办毕业 SP。请于 2027 年 1 月 19 日前完成全部兑换。", 12)
        self.assertEqual((leavers(first, CREW, "7"), leavers(then, CREW, "7")), ({}, {"1": "2026-12-26", "2": "2027-01-02", "3": "2027-01-09", "4": "2027-01-09"}))
        self.assertEqual(leavers(own("【毕业公告】\n成员莫莫因学业,即日起正式从甲团毕业。毕业公演时间另行通知。"), CREW, "7"), {"1": "2026-12-21"})
        for t, want in (("【莫莫毕业公告】\n将于1月2日正式毕业。\n毕业周边另行公告", {"1": "2027-01-02"}), ("【毕业公告】\n成员莫莫将从甲团毕业。\n最终演出:1.2\n毕业特典内容未公布", {"1": "2027-01-02"}), ("【毕业公告】\n成员莫莫将于1月2日毕业\n毕业SP的具体时间另行公布", {"1": "2027-01-02"}),
                        ("成员莫莫于今日正式毕业,毕业特典邮寄事宜另行通知", {"1": "2026-12-21"}), ("【毕业公告】成员莫莫将于2027年1月2日毕业。\n成员琉璃的毕业日期暂未确定", {"1": "2027-01-02"}), ("【毕业公告】成员莫莫、琉璃即将毕业,具体日期待定", {})):
            self.assertEqual(leavers(own(t), CREW, "7"), want, t)  # 没定的是周边、是另一位的日子，她的照记
        cast = Cast(Store(":memory:"), mock.Mock(), Path("nowhere")); cast.keep("7", CREW)
        cast.bye.update({"7|1": "2026-12-01", "7|2": "2026-12-01"})  # 早先猜错的
        for p in (then, first, own("关于琉璃毕业SP特典的通知\n请提前预约", 24)):
            cast.farewell(p)
            self.assertEqual((cast.bye["7|1"], cast.bye["7|2"]), ("2026-12-26", "2027-01-02"))

    def test_the_whole_group_ends(self):
        """「某日进行现体制的最后一场演出并解散」「正式终止团体活动」：全团到那天为止；换新体制继续的、只说一个人的不算。"""
        us = lambda d: {"1": d, "2": d, "3": d, "4": d}
        for s, want in (("【解散公告】\n甲团Alpha将在 2027年1月1日进行现体制的最后一场演出并解散。", us("2027-01-01")), ("甲团将于2027年1月15日,正式终止团体活动,并举办Final演出。\n成员 莫莫、琉璃 将从甲团 毕业。", us("2027-01-15")),
                        ("【甲团 全员毕业公告】\n甲团现体制将于1月24日全员毕业\n剩余场次:\n1月17日\n1月24日\n于1月25日-2月28日内联系官微处理退款", us("2027-01-24")), ("莫莫将于1月24日毕业,全员毕业快乐", {"1": "2027-01-24"}),
                        ("自2027年1月24起甲团Alpha终止现体制运营。\n剩余演出场次:\n2027.1.24\n出席成员:全员", us("2027-01-24")),
                        ("经协商,甲团Alpha将在1月17日封箱演出结束后停止现体制活动。", us("2027-01-17")), ("甲团Alpha将于1月17日结束现体制,以新体制继续活动。", {}), ("甲团Alpha解散后的特典券可用到1月17日。", {}),
                        ("甲团决定在2027年1月8日举办完Oneman Live后,正式结束团体活动并解散,至此,所有现役成员也将结束作为甲团成员的活动。\n剩余演出场次如下:\n1月2日 成都\n1月8日 成都Oneman Live", us("2027-01-08")),
                        ("甲团将于2027年1月3日起暂停活动,结束现体制。\n成员莫莫,将于2027年1月4日起移籍乙团;\n成员琉璃按原定计划于2027年1月17日举办毕业式;", {"1": "2027-01-03", "2": "2027-01-17"}),
                        ("决定:琉璃将在1月9日演出结束后,正式从甲团毕业,终止团体偶像相关活动。", {"2": "2027-01-09"})):
            with self.subTest(s):
                self.assertEqual(leavers(self.post(s, uid="7"), CREW, "7"), want)
        self.assertEqual(leavers(self.post("乙团将在 2027年1月1日进行现体制的最后一场演出并解散。"), CREW, "7"), {})  # 别人说的不算
        for s, want in (("甲团Al pha,将在2027年1月2日画上句点。", {m["u"]: "2027-01-02" for m in CREW}), ("莫莫在甲团Alpha的研修将在2027年1月2日画上句号。", {}), ("让我们一起,将在2027年1月2日画上句号", {})):
            self.assertEqual(leavers({**self.post(s, uid="7"), "author": "甲团Alpha_Official"}, CREW, "7"), want, s)

    def test_moving_to_another_group(self):
        """「将于1月4日起移籍乙团」：到前一天为止；后面的名单上 17 日还有她，就到那一场。日期的年份写成今年的，说的也是下个月。从别处移籍过来的不算走。"""
        for s, want in (("甲团将暂停活动。\n成员莫莫Momo,将于2027年1月4日起移籍@乙团_official ;\n剩余演出场次如下:\n2027年1月3日\n莫莫Momo/琉璃Ruri\n*2026年1月17日 琉璃生日特别本番\n莫莫Momo/琉璃Ruri", {"1": "2027-01-17"}),
                        ("【关于成员莫莫的移籍公告】\n双方协商一致,成员莫莫Momo 将正式由甲团Alpha移籍至旗下新团体。", {"1": "2026-12-21"}), ("成员莫莫Momo 将于1月4日起由乙团移籍至甲团Alpha,请多关照!", {}), ("成员莫莫Momo 移籍后首次登台!", {})):
            with self.subTest(s):
                self.assertEqual(leavers({**self.post(s, uid="7"), "author": "甲团Alpha_Official"}, CREW, "7"), want)

    def test_a_notice_told_only_in_the_picture(self):
        """官号只写「重要公告」，内容全在图上：图读完再听一遍，一句话排成几行的先接起来。"""
        from radar.cast import unwrap
        lines = ["甲团Alpha", "重要公告", "衷心感谢各位一直以来对甲团Alpha的陪伴与支持。", "因成员琉璃Ruri身体原因,经成员本人与运营组多次沟通商议", "后决定:琉璃 Ruri 将在1 月 9 日演出结束后,正式从 甲团Alpha毕", "业,终止团体偶像相关活动。"]
        self.assertIn("琉璃 Ruri 将在1月9日演出结束后,正式从 甲团Alpha毕业,终止", unwrap(lines))
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere")); cast.keep("7", CREW)
        t = now()
        post = lambda text, uid="7", pics=("a" * 30,): {**self.post(text, uid=uid), "id": "wb:1:0", "url": f"u{len(text)}{uid}", "at": t, "pics": list(pics), "mentions": []}
        for p in (post("【重要公告】"), post("【重要公告】", uid="9"), post("重要公告", pics=()), post("【通知】" + "今天的特典会在正门右侧进行请大家有序排队" * 4)):
            cast.learn(p)
        self.assertEqual([x["u"] for x in cast._load("notices").values()], ["7"])
        only = lambda text, **o: {**post(text, **o), "author": "甲团Alpha_Official"}
        for p in (only("甲团 分享图片", uid="8"), only("甲团 今天"), only("甲团", pics=("c" * 30, "d" * 30))):
            cast.learn(p)
        self.assertEqual(len(cast._load("notices")), 1)
        cast.learn(only("甲团", pics=("c" * 30,)))  # 正文只有团名、只有一张图：多半是公告
        self.assertEqual(len(cast._load("notices")), 2)
        cast._save("notices", {u: x for u, x in cast._load("notices").items() if x["p"][0][0] != "c"})
        cast.heed(lambda q: None)  # 图还没读
        self.assertEqual(cast.bye, {})
        day = (t + dt.timedelta(days=12)).date()
        cast.heed(lambda q: [l.replace("1 月 9 日", f"{day.month} 月 {day.day} 日") for l in lines])
        self.assertEqual(cast.bye, {"7|2": day.isoformat()})
        self.assertEqual([x.get("d") for x in cast._load("notices").values()], [1])
        t += dt.timedelta(minutes=5)
        cast.learn(post("【重要公告】", pics=("b" * 30,)))  # 公告改过，换了一张图：再读一遍
        self.assertEqual([(x["p"], x.get("d")) for x in cast._load("notices").values()], [(["b" * 30], None)])

    def test_names_written_before_the_account(self):
        """账号只写罗马字的，成员表上写着中文名；写角色、分工的不是名字。"""
        from radar.cast import titles
        rows = "🌙🩷 苺音 ——「爱」@Aine_甲团Alpha \n🌙💚 瑠芽 ——「生」@Purino_甲团Alpha\n🌙❤️琉绯【研修生】@Ruhi琉绯_甲团Alpha\n🌙💜喰咬【研修生】@Kukami_甲团Alpha"
        self.assertEqual(titles(rows), {"aine甲团alpha": "苺音", "purino甲团alpha": "瑠芽", "ruhi琉绯甲团alpha": "琉绯", "kukami甲团alpha": "喰咬"})
        for s in (rows.replace("琉绯【", "骑士【"), "小王@Meme_某团\n黑桃@Kuki_某团\n梅花@Moka_某团", "作曲@甲\n作词@乙\n编舞@丙"):
            self.assertEqual(titles(s), {}, s)
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere")); cast.soon = {"7": {"names": ["甲团Alpha"]}}
        cast.keep("7", [her(1, "Aine", a="Aine_甲团Alpha"), her(2, "Purino", a="Purino_甲团Alpha"), her(3, "琉绯", "Ruhi", a="Ruhi琉绯_甲团Alpha"), her(4, "Kukami", a="Kukami_甲团Alpha"), her(5, "桃子", a="桃子_甲团Alpha")])
        p = {"id": "wb:1:0", "uid": "7", "author": "甲团Alpha_Official", "text": rows, "at": now(), "url": "u", "pics": [], "mentions": [], "long": False}
        cast._enrol(mock.Mock(), "7", {**p, "text": "12.31 某某之夜\n出席成员:\n" + rows}, set(), lambda: None)
        self.assertEqual([m["u"] for m in cast.crew("7")], ["1", "2", "3", "4", "5"])  # 一场的出席名单，不拿来删人
        cast._enrol(mock.Mock(), "7", p, set(), lambda: None)
        self.assertEqual([(m["n"], m["r"], m["c"]) for m in cast.crew("7")], [("苺音", "Aine", "粉"), ("瑠芽", "Purino", "绿"), ("琉绯", "Ruhi", "红"), ("喰咬", "Kukami", "紫")])

    def test_a_stranger_with_the_same_name(self):
        """按「团名 菜菜」搜来的是个陌生人；成员表上 @ 的是另一个账号，就换成她。只是改了名字的，还是原来那位。"""
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere")); cast.soon = {"7": {"names": ["甲团Alpha"]}}
        cast.keep("7", [her(1, "莓兔", a="莓兔_甲团Alpha"), her(2, "小溪", a="小溪_甲团Alpha"), her(3, "菜菜", a="Alpha-菜菜"), her(4, "酥酥", a="酥酥新号")])
        found = {"菜菜Nana_乙团Beta": {"uid": "33", "name": "菜菜Nana_乙团Beta", "bio": "", "why": "", "face": "f"}}
        cast._look = lambda wb, a, rest: [found[a]] if a in found else []
        p = {"id": "wb:1:0", "uid": "7", "author": "甲团Alpha_Official", "text": "成员微博\n♥️🐰@莓兔_甲团Alpha\n💜🐈@小溪_甲团Alpha\n💛👑@菜菜Nana_乙团Beta (兼任)\n🩵🎐@酥酥_甲团Alpha", "at": now(), "url": "u", "pics": [], "mentions": [], "long": False}
        cast._enrol(mock.Mock(), "7", p, set(), lambda: None)
        self.assertEqual([(m["u"], m["n"], m["c"]) for m in cast.crew("7")], [("1", "莓兔", "红"), ("2", "小溪", "紫"), ("4", "酥酥", "水"), ("33", "菜菜", "黄")])
        self.assertEqual(json.loads(cast.store.meta("odd:7")), ["3"])

    def test_a_new_account_that_cannot_be_searched_yet(self):
        """成员表上 @ 的账号刚建，整个名字搜不出来：先只搜她的名字；还是没有，隔几天再找，找到了就补上。"""
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere")); cast.soon = {"7": {"names": ["甲团Alpha"], "near": True, "at": now().date().isoformat(), "days": [now().date().isoformat()]}}
        acc = {n: {"uid": u, "name": n, "bio": "", "why": "", "face": "f"} for u, n in (("1", "莫莫Momo_甲团Alpha"), ("2", "琉璃Ruri_甲团Alpha"), ("3", "云羽Kumoha_甲团Alpha"), ("4", "可可Koko_甲团Alpha"))}
        open_ = {"莫莫Momo_甲团Alpha": "1", "琉璃Ruri_甲团Alpha": "1", "云羽Kumoha": "1"}
        wb = mock.Mock(**{"resolve.return_value": None, "search.return_value": []}); wb.users.side_effect = lambda q: [x for n, x in acc.items() if q in open_ and n.startswith(q)]
        p = {"id": "wb:1:0", "uid": "7", "author": "甲团Alpha_Official", "text": "「成员名录」\n\n⟢ No.01|@莫莫Momo_甲团Alpha\n⟢ No.02|@琉璃Ruri_甲团Alpha\n⟢ No.03|@云羽Kumoha_甲团Alpha\n⟢ No.04|@可可Koko_甲团Alpha", "at": now(), "url": "u", "pics": [], "mentions": [], "long": False}
        cast._pinned(wb, "7", [p], lambda: None)
        self.assertEqual([m["n"] for m in cast.crew("7")], ["莫莫", "琉璃", "云羽"])
        self.assertEqual([*cast._load("lost")], ["7|可可Koko_甲团Alpha"])
        self.assertNotIn("lost", {k for k, _ in cast.due()})  # 过一天再找
        cast._save("lost", {"7|可可Koko_甲团Alpha": ["", 0, (now() - dt.timedelta(days=2)).isoformat()]})
        self.assertIn(("lost", "7|可可Koko_甲团Alpha"), cast.due())
        cast.do(wb, "lost", "7|可可Koko_甲团Alpha")
        self.assertEqual(cast._load("lost")["7|可可Koko_甲团Alpha"][1], 1)
        open_["可可Koko"] = "1"
        cast.do(wb, "lost", "7|可可Koko_甲团Alpha")
        self.assertEqual(([m["n"] for m in cast.crew("7")], cast._load("lost"), cast.on("7")), (["莫莫", "琉璃", "云羽", "可可"], {}, {"1", "2", "3", "4"}))

    def test_a_fancy_colour_name_with_english_beside_it(self):
        self.assertEqual([colour(x) for x in ("⚡️雷色担当 (Electric yellow)", "👻月華色担当 (Lunar White)", "夢色担当(indigo purple)", "黒色担当（Sunday）", "桜ピンク担当 -Sakana-", "コーラルオレンジ担当🪸", "アイスブルー担当", "緑担当", "空色担当")], ["黄", "白", "紫", "黑", "粉", "橙", "水", "绿", "水"])

    def test_small_things_on_the_member_pages(self):
        """各种写法：图标写在颜色前面、玫瑰色、🎂 后面的生日、「某某终场」、简写只有两个字的团名、改过名的账号。"""
        from radar.cast import _even, still_named
        for s, want in (("☬代表色:🐦\u200d🔥 勃艮第紅 『800020』", "红"), ("应援色:🌷玫瑰色(甲团Alpha)🍧白色(个人)", "粉"), ("应援色:🤍", "白"), ("玫瑰红担当", "红"), ("某团成员,粉色担当", "粉"), ("某团成员，粉担", "粉"), ("舞蹈担当，应援色：蓝", "蓝"), ("应援色:🧀黄色", "黄")):
            self.assertEqual(colour(s), want, s)
        self.assertEqual(seats("❤️🐦@莫莫_甲团 🎂01.19\n💛@琉璃_甲团 🎂2.8\n飞行成员\n💙@云羽_甲团 🎂6.22", AT, CREW, ["甲团"]), {})
        self.assertNotEqual(colour("应援色:黑玫瑰"), "粉")
        self.assertNotIn("少爷", still_named("11.28-11.29 成都 (💙少爷终场)\n🧡@小猪_甲团", "2026-12-29", AT))
        self.assertIn("少爷", still_named("2027.1.18 成都 (💙少爷终场)\n🧡@小猪_甲团", "2026-12-29", AT))  # 那天还没到，人还在
        long = ["暗夜MainSO"]
        self.assertEqual([m["n"] for m in roster(long, [user(1, "狼牙·暗夜", bio="这里是暗夜 兽圈一名成员 多多关照"), user(2, "花月赤靡_暗夜MainSO", "暗夜MainSO偶像团体成员"), user(3, "伊法EvA_暗夜", bio="暗夜MainSO 成员 🚫dm")])], ["花月赤靡", "伊法"])
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere")); wb = mock.Mock(); wb.users.return_value = [user(1, "心动档案_小菟Hinata"), user(2, "心动档案_空空")]
        self.assertEqual([u["uid"] for u in cast._look(wb, "心动档案_Hinata", lambda: None)], ["1"])
        wb.users.return_value, wb.resolve.return_value, wb.search.return_value = [user(3, "花梨Karin_星屑Hoshi")], None, []
        self.assertEqual([cast._look(wb, x, lambda: None) for x in ("Rin_星屑Hoshi", "Kari_星屑Hoshi")], [[], []])  # 名字只是碰巧含在队友的名字里

    def test_a_former_member_leaves_the_page(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            book = Path(d) / "cast.json"
            book.write_text(json.dumps({"7": [list(m.values()) for m in CREW]}, ensure_ascii=False), "utf-8")
            store = Store(str(Path(d) / "a.db"))
            cast, today = Cast(store, mock.Mock(), book), now().date()
            for name, n in (("莫莫Momo", -1), ("琉璃Ruri", 0)):
                x = today + dt.timedelta(days=n)
                cast.farewell({**self.post(f"{x.year}.{x.month}.{x.day} {name}毕业典礼"), "at": now()})
            self.assertEqual([m["n"] for m in cast.crew("7")], ["琉璃", "云羽", "可可"])  # 毕业当天还在
            self.assertEqual([m["n"] for m in Cast(store, mock.Mock(), book).crew("7")], ["琉璃", "云羽", "可可"])

    def test_the_host_names_only_the_group(self):
        """主办写「特别环节：甲团Alpha 莫莫毕业SP」，只 @ 了六个团：团名、人名、毕业在同一行，算。"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            book = Path(d) / "cast.json"
            book.write_text(json.dumps({"7": [list(m.values()) for m in CREW]}, ensure_ascii=False), "utf-8")
            cast = Cast(Store(str(Path(d) / "a.db")), mock.Mock(of=lambda n: "7" if n.startswith("甲团Alpha") else "8"), book)
            teams = ["甲团Alpha_Official", *(f"{c}团_Official" for c in "乙丙丁戊己")]
            cast.farewell({**self.post("时间:2027年1月2日下午 14:30\n特别环节:\n甲团Alpha 莫莫毕业SP", day=24), "mentions": teams})
            cast.farewell({**self.post("时间:2027年1月2日下午 14:30\n出演:甲团Alpha\n特别环节:\n琉璃毕业SP", day=24), "mentions": teams})
            self.assertEqual(cast.bye, {"7|1": "2027-01-02"})

    def test_the_groups_own_word_wins(self):
        """毕业 SP 之后还有最后一场：粉丝写的早一天，不让她提前离开。"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            book = Path(d) / "cast.json"
            book.write_text(json.dumps({"7": [list(m.values()) for m in CREW], "bye": {"7|3": "2026-06-26"}}, ensure_ascii=False), "utf-8")
            cast = Cast(Store(str(Path(d) / "a.db")), mock.Mock(), book)
            self.assertEqual([m["n"] for m in cast.crew("7")], ["莫莫", "琉璃", "可可"])
            fan, own = self.post("2026.12.20 祝莫莫毕业SP顺利", day=18), self.post("《重要公告》成员莫莫将于2026年12月27日作为最后一场正式毕业", uid="7", day=4)
            for posts, want in (((fan,), "2026-12-20"), ((own,), "2026-12-27"), ((fan,), "2026-12-27")):
                for p in posts:
                    cast.farewell(p)
                self.assertEqual(cast.bye["7|1"], want)

    def test_an_older_notice_does_not_take_the_day_back(self):
        """毕业改期了：一页微博新的在前，后读到的旧公告不把日子改回去。"""
        cast = Cast(Store(":memory:"), mock.Mock(), Path("nowhere")); cast.keep("7", CREW)
        new, old = self.post("【毕业公告】\n成员莫莫Momo将于2027年1月17日活动结束后,正式从甲团毕业。", uid="7", day=24), self.post("【毕业公告】\n成员莫莫Momo将于2027年1月3日活动结束后,正式从甲团毕业。", uid="7", day=20)
        for p in (old, new, old, new, old):
            cast.farewell(p)
        self.assertEqual(cast.bye, {"7|1": "2027-01-17"})
        cast.farewell({**new, "text": new["text"].replace("1月17日", "1月10日"), "at": dt.datetime(2026, 12, 26, 9)})
        self.assertEqual(cast.bye, {"7|1": "2027-01-10"})  # 官号后来又说提前，照它的


class Attendance(unittest.TestCase):
    def test_ways_of_writing_from_the_fifth_exam(self):
        """总名单不算最后一天的、简称后面一个个 @、日子写在「服装」前面、括号里说的是某一位。"""
        text = "1月1日\n参与成员:莫莫、琉璃\n演出 11:45-12:00\n1月2日\n参与成员:莫莫、云羽\n演出 16:40-17:00\n\n参加成员:\n@莫莫Momo-甲团 \n@琉璃Ruri-甲团 \n@云羽-甲团 \n@可可-甲团 "
        self.assertEqual({d: g["h"] for d, g in who(text).items()}, {"2027-01-01": ["莫莫", "琉璃"], "2027-01-02": ["莫莫", "云羽"]})
        got = seats("12.31\n参与成员:莫琉云可+✈️yorumi@甲团Alpha_莫莫 @甲团Alpha_琉璃 @甲团Alpha_云羽 @甲团Alpha_可可 @_夜見_ ", AT, CREW, ["甲团Alpha"])["2026-12-31"]
        self.assertEqual((got["here"], got["guest"]), (["1", "2", "3", "4"], ["_夜見_"]))
        self.assertEqual({d: g["w"] for d, g in who("出席成员:莫莫、琉璃\n12.31服装:黑色主题\n12.31时间:15:15-15:30\n1.1服装:毛茸茸主题\n1.1时间:16:30-16:45").items()}, {"2026-12-31": "黑色主题", "2027-01-01": "毛茸茸主题"})
        head = "12月31日(四)\n出席成员:❤️💙💕💛\n演出时间:18:50-19:10\n"
        for more, want in (("特典时间:21:30-23:30\n(⚠️@莫莫_甲团Alpha 特典至22:00)", "~22:00"), ("前特 17:00-18:30(莫莫只参与至18:00)", "~18:00"), ("前特 17:00-18:30(莫莫只参与至18:00)\n后特 21:00-22:30", None),
                           ("特典时间:21:30-23:30\nps:莫莫Momo仅参加乙团信号特典会,需要拍立得请到微店", "乙团信号"), ("特典时间:21:30-23:30\n莫莫仅参加本场特典会", None), ("特典时间:20:50-22:20(C桌)\n莫莫因身体原因仅特典30分钟,30分钟后仅留切", "~特典30分钟")):
            self.assertEqual((who(head + more)["2026-12-31"].get("o") or {}).get("1"), want, more)
        for raw, want in (("- 黑黑夜猫2.0🐈 -", "黑黑夜猫2.0"), ("某某(图放于plq)", "某某"), ("公式服,sp&特典服装为私服", "公式服"), ("打歌服4.0,入特福利:无签拍立得×1", "打歌服4.0")):
            self.assertEqual(who(f"12.31\n出席成员:全员\n演出服装:{raw}")["2026-12-31"]["w"], want, raw)

    def test_one_night_over_new_year(self):
        """「12.31-1.1」零点以后才上台的那一晚，出席成员只记在 31 日。"""
        text = "『12.31-1.1 in杭州 2026杭州某某年会』\n出席成员:莫莫 琉璃\n本场舞台及特典会,将是『小熊猫』主题\n舞台时间:{}\n本场特典时间为22:00-2:30"
        self.assertEqual({d: g["h"] for d, g in who(text.format("24:40-24:55")).items()}, {"2026-12-31": ["莫莫", "琉璃"]})
        self.assertEqual(sorted(who(text.format("14:40-14:55"))), ["2026-12-31", "2027-01-01"])

    def test_a_perk_called_off_at_night(self):
        """「终特22:00-24:10 取消」：那一段不开了；「(💙今日21:00结束平特)」：画着爱心说她只到几点；「转场至…」：换了地方。"""
        text = "12月25日\n🎤演出时间:19:15-19:30\n📷特典时间:平特19:30-22:00 七楼音控室前\n (💙今日21:00结束平特)\n 终特22:00-24:10 取消\n☀️出演成员:❤️💙🩷💛"
        self.assertEqual(stands(_group_only(text, CREW), AT, ["甲团Alpha"]), {"2026-12-25": [[1170, 1320, "平", "七楼音控室前", 1155]]})
        self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"])["2026-12-25"]["else"], {"2": "~21:00"})
        read = lambda x: [r[2:4] for r in stands(_group_only(x, CREW), AT, ["甲团Alpha"]).get("2026-12-25", [])]
        for x, want in (("甲团转场至剧场右手边红墙处", "剧场右手边红墙处"), ("甲团特典会将于现在转场至某某对面的四个朋友(长沙某某店)", "某某对面的四个朋友"), ("特典转移到场外C区啦!", "场外C区"), ("甲团Alpha 转场1楼某某劳啦!!🩷🧡🩵", "1楼某某劳")):
            self.assertEqual(read(x), [["", want]], x)
        self.assertEqual([read(x) for x in ("已购买的电切可移到下周", "希望将重心转移至学业", "已经转场到又又中心啦~~", "转场地点在这里~")], [[], [], [], []])

    def test_short_words_on_the_day(self):
        """「时间到20:10」「今日时刻表:」「追加特典在某某俱乐部」；末尾一句「12月25日的晚上」说的也是今天。"""
        read = lambda x: stands(_group_only(x, CREW), AT, ["甲团Alpha"]).get("2026-12-25")
        self.assertEqual(read("今日特典会已开始⬅️\n时间到21:10 甲团Alpha的微博视频"), [[None, 1270, "", "", None]])
        self.assertEqual(read("今日看板娘~@莫莫_甲团\n今日时刻表:23:00-01:30"), [[1380, 1530, "", "", None]])
        self.assertEqual(read("追加特典在某某俱乐部"), [[None, None, "", "某某俱乐部", None]])
        self.assertEqual(read("我们的前特将在19:30开始,演出21:15~21:30。\n12月25日,来收下甲团的圣诞礼物吧!"), [[1170, None, "前", "", 1275]])

    def test_where_we_are_in_one_line(self):
        """「今天在二楼G区」「我们在c区」「终特在V08房」：一句话说在哪，就是特典的位置。"""
        read = lambda x: [r[2:4] for r in stands(_group_only(x, CREW), AT, ["甲团Alpha"]).get("2026-12-25", [])]
        for x, want in (("今天在二楼G区🌼", "二楼G区"), ("甲团Alpha今天在场外走廊G摊位哦", "场外走廊G摊位"), ("我们在c区\n甲团Alpha_official", "C区"), ("转场在e区哦~!", "E区")):
            self.assertEqual(read(x), [["", want]], x)
        self.assertEqual([read(x) for x in ("今天在上海玩", "明天在A区见", "我们在聚一场8号馆等你", "今天在CC区吃饭")], [[], [], [], []])
        for x, want in (("终特在V08房", ["终", "V08房"]), ("平特在B12卡座", ["平", "B12卡座"]), ("特典会在V08包厢", ["", "V08包厢"])):
            self.assertEqual(read(x), [want], x)

    def test_perks_from_the_fifth_exam(self):
        """两段各是哪一种写在上一行；竖线后面是摊位；括号里说的是某一位到几点。"""
        read = lambda t: stands(_group_only(t, CREW), AT, ["甲团Alpha"])["2026-12-31"]
        head = "12月31日(四)\n演出时间:14:30-14:55\n"
        for k, sep, want in (("前特+终特(细则详见评论区)", "+", "前终"), ("前特+平特", "/", "前平")):
            self.assertEqual(read(f"{head}本场演出为{k}\n特典时间为12:30~13:30{sep}15:50~17:20(含电切)"), [[750, 810, want[0], "", 870], [950, 1040, want[1], "", 870]])
        self.assertEqual(read(head + "特典时间|17:50开始终特|摊位L区"), [[1070, None, "终", "摊位L区", 870]])
        self.assertEqual(read(head + "特典时间|17:50-19:00|摊位I区"), [[1070, 1140, "", "摊位I区", 870]])
        self.assertEqual(read(head + "特典时间:21:30-23:30\n(⚠️@甜甜_甲团Alpha 特典至22:00)"), [[1290, 1410, "", "", 870]])

    def test_what_is_worn_under_other_names(self):
        """只写了特典服装的，那天穿的就是它；「上台服装」「年会服装」「任务装备」「12.31👗」说的都是当天穿什么。"""
        wear = lambda t: {d: g.get("w") for d, g in who(t).items()}
        self.assertEqual(wear("12.31\n出席成员:全员\n特典服装:私服")["2026-12-31"], "私服")
        self.assertEqual(wear("12.31\n出席成员:全员\n特典服装:私服\n演出服装:青花瓷")["2026-12-31"], "青花瓷")
        self.assertIsNone(wear("12.31\n出席成员:全员\n演出服装:待定\n特典服装:私服")["2026-12-31"])
        for k in ("上台服装", "年会服装", "汇报服装", "排练服装", "任务装备", "特典装备", "特点服装"):
            self.assertEqual(wear(f"12.31\n出席成员:全员\n{k}:青花瓷")["2026-12-31"], "青花瓷", k)
        self.assertEqual(wear("出席成员:全员\n12.31👗:圣诞系列🎄\n1.1👗:私服"), {"2026-12-31": "圣诞系列", "2027-01-01": "私服"})
        self.assertEqual([wear(f"12.31\n出席成员:全员\n👗【服装关键词】:{x}")["2026-12-31"] for x in ("❤️➕🤍", "❤️❤️❤️", "🎁", "主题服装", "T")], ["红/白", "红色系", "🎁", None, "T恤"])
        self.assertEqual([wear(f"12.31\n出席成员:全员\n服装:{x}")["2026-12-31"] for x in ("🔴", "红色系小裙子(如p5)", "cosplay(详见成员微博)", "演出黑金打歌服,私服特典")], ["红色系", "红色系小裙子", "cosplay", "黑金打歌服"])

    def test_the_dress_said_before_the_day(self):
        """名单、服装写在前面，日期写在后面，全文只说一天：穿什么也记到那天。「记录服装」是切记录时穿的那身。"""
        wear = lambda t: {d: g.get("w") for d, g in who(t).items()}
        self.assertEqual(wear("来和我们一起跨年吧\n出席成员:莫莫、琉璃\n服装:中华风\n\n日期:12月31日(周四)\n地点:某某剧场"), {"2026-12-31": "中华风"})
        self.assertEqual(wear("出席人员:❤️💙\n出席衣装:公式服\n\n⏰活动时间:2026.12.31 20:00-22:00\n甲团:21:35-22:00"), {"2026-12-31": "公式服"})
        self.assertEqual(wear("12.31\n活动:某某跨年live\n记录服装:红色打歌服\n参与成员:❤️💙"), {"2026-12-31": "红色打歌服"})
        self.assertEqual(wear("出席成员:莫莫、琉璃\n服装:中华风\n\n12.31 广州\n1.1 上海"), {"2026-12-31": None, "2027-01-01": None})  # 两天，说不准是哪天
        self.assertIsNone(wear("12.25\n出席成员:全员\n服装:圣诞\n\n12.26\n出席成员:全员")["2026-12-26"])  # 昨天那场穿的，不是今天的

    def test_a_row_a_day_beside_the_label(self):
        """「参演:12.31🈚️本番💙💗✈️@某团」下面一天一行，衣装的日子写在后面的括号里：各是各的。"""
        got = who("甲团本周情报\n参演:12.31🈚️本番❤️💙✈️@NiceQ_official\n1.1❤️💙🩷💛\n1.2❤️🩷莫莫生日sp🎂\n🌸 12.31\n📍地点:某某冰室\n🌸1.1\n📍地点:某某空间\n🌸 1.2\n📍地点:某某冰室\n👗衣装:jk(12.31)🆕\n粉彩学院偶像(1.1)🆕\n私服猫猫主题(1.2)🆕\n电切见评")
        self.assertEqual({d: (g.get("h"), g.get("p"), g.get("w")) for d, g in got.items()}, {"2026-12-31": (["莫莫", "琉璃"], None, "jk"), "2027-01-01": (["莫莫", "琉璃", "云羽", "可可"], None, "粉彩学院偶像"), "2027-01-02": (["莫莫", "云羽"], None, "私服猫猫主题")})

    def test_the_word_list_is_no_guest(self):
        """「✨嘉宾名单✨」是下面一长串的标题，没有一位叫「名单」。"""
        self.assertEqual([g for g in who("12.31琉璃生日歌单+嘉宾大公开\n\n✨嘉宾名单✨\n@琉璃Ruri_甲团Alpha\n@小飘飘").values() if "名单" in str(g)], [])
        self.assertEqual(who("12.31\n出席成员:全员\n飞行嘉宾名单:@砂糖Shato_乙团")["2026-12-31"]["g"], ["砂糖Shato_乙团"])

    def test_two_shows_in_one_day(self):
        """同一天赶两场，各写了谁来、穿什么：分开记。两种粉心各是一位。只有一场写了名单的，不拆。"""
        crew = [*CREW, {**her(5, "蛙蛙", "Kaemi", "粉"), "s": "💖"}]
        text = "「甲某之夜」\n🗓️12/31(四)\n⏰出演17:40-18:00\n /特典 18:20-19:50(场内二楼)\n ❤️💙💛💖\n📍广州· 某某剧场\n🎀打歌服\n\n「乙某之夜」\n🗓️12/31(四)\n⏰出演22:55-23:10\n /特典 23:35-1:35\n ❤️💙💛🩷💖\n📍广州· 某某LIVE\n🎀中华风"
        two = seats(text, AT, crew, ["甲团"])["2026-12-31"]["two"]
        self.assertEqual([(a, finish(g, crew)["h"], g["wear"]) for a, g in two], [(1060, ["1", "2", "4", "5"], "打歌服"), (1375, ["1", "2", "4", "3", "5"], "中华风")])
        self.assertNotIn("two", seats(text.replace(" ❤️💙💛🩷💖\n", ""), AT, crew, ["甲团"])["2026-12-31"])
        self.assertNotIn("two", seats(text.replace("🗓️12/31(四)\n⏰出演22", "🗓️1/1(五)\n⏰出演22"), AT, crew, ["甲团"])["2026-12-31"])
        self.assertEqual(_twin_hearts("❤️@甲甲\n🩷@乙乙\n💖@丙丙\n💚@丁丁"), {"乙乙": "🩷", "丙丙": "💖"})
        self.assertEqual(_twin_hearts("🩷@甲甲\n🩷@乙乙\n💚@丁丁"), {})
        self.assertEqual(_twin_hearts("💖甲甲Aa🎀0326-@甲甲Aa_某团 \n🧡乙乙🌻1010-@乙乙_某团\n💗丙丙🐰0630-@丙丙_某团"), {"甲甲Aa_某团": "💖", "丙丙_某团": "💗"})
        crew = [{**her(1, "甜甜", c="粉"), "s": "🎀", "h": "💖"}, {**her(2, "桃桃", c="粉"), "s": "🐰", "h": "💗"}, her(3, "蓝蓝", c="蓝")]
        self.assertEqual([finish({"dots": d}, crew) for d in (["💖", "💙"], ["💗", "💙"], ["💖", "💗"])], [{"h": ["1", "3"]}, {"h": ["2", "3"]}, {"h": ["1", "2"]}])

    def test_an_icon_for_what_is_worn(self):
        """「🎀中华风」前后是「⏰出演」「📍剧场」：说的是穿什么。周年、特典券前面的 🎀 只是点缀。"""
        say = "12.31\n⏰出演17:40-18:00\n📍某某剧场\n出席成员:莫莫 琉璃\n%s"
        self.assertEqual([who(say % x)["2026-12-31"].get("w") for x in ("🎀中华风", "👗海军风", "🎀一周年周边返场🎀", "🎀甲团特典券")], ["中华风", "海军风", None, None])
        self.assertIsNone(who("12.31\n出席成员:莫莫 琉璃\n🎀中华风")["2026-12-31"].get("w"))

    def test_the_same_people_on_both_days(self):
        """一天一段写了时间，最后「两日出席人员:」：两天都是这些人。一个字一位、成员和嘉宾混着写的，认得出成员。"""
        text = "2026.12.31\n演出时间:19:00-19:15\n当日演出衣装:红色私服\n\n2027.1.1\n演出时间:15:45-16:00\n当日演出衣装:小羊主题\n\n两日出席人员:%s\n%s"
        got = who(text % ("莫阳栗雨", "❤️@莫莫Momo-甲团\n飞行嘉宾:\n💛@阳阳Muiki\n💛@栗尼Rini\n💙@小灯冻干"))
        self.assertEqual([(d, g["h"], len(g["g"]), g["w"]) for d, g in got.items()], [("2026-12-31", ["莫莫"], 3, "红色私服"), ("2027-01-01", ["莫莫"], 3, "小羊主题")])
        self.assertEqual([g["h"] for g in who(text % ("莫莫、琉璃", "")).values()], [["莫莫", "琉璃"]] * 2)
        self.assertEqual([g.get("h") for g in who((text % ("莫莫、琉璃", "")).replace("两日", "三日")).values()][0], None)

    def test_one_letter_for_each_of_them(self):
        """「两日出席人员:莫阳栗灯」是四位各取一个字，账号列在下面：没标飞行、支援的是自己人；拼起来的那个词不是一个人。"""
        text = "2026.12.31\n演出时间:19:00-19:15\n\n2027.1.1\n演出时间:15:45-16:00\n\n两日出席人员:%s\n\n❤️@莫莫Momo-甲团Alpha\n飞行成员:\n🌧️@小灯冻干\n支援成员:\n🧋@阳阳Muiki\n飞行嘉宾:\n💛@栗尼Rini"
        for d, g in who(text % "莫阳栗灯").items():
            self.assertEqual((g["h"], g.get("p"), len(g["g"])), (["莫莫"], None, 3), d)
        self.assertEqual(len(who(text % "莫阳栗灯")), 2)

    def test_away_after_a_comma(self):
        """「出席成员:❤️💙🩷,💛可可因行程原因不参与本次活动」：逗号后面说的那位来不了。只是不参加合切的还是来。"""
        say = "12.31\n演出时间:19:00-19:15\n出席成员:❤️💙🩷,%s"
        self.assertEqual([who(say % x)["2026-12-31"].get("x") for x in ("💛可可因行程原因不参与本次活动", "可可请假", "💛可可因行程原因不参与合切")], [["可可"], ["可可"], None])
        self.assertEqual(len(who(say % "💛可可因行程原因不参与本次活动")["2026-12-31"]["h"]), 3)

    def test_a_heart_and_a_code(self):
        """「❤️66,💙99,💛小8」：颜色后面跟的是代号，不是另一个人。"""
        self.assertEqual({k: v for k, v in who("12.31\n出席成员:❤️66,💙99,💛小8")["2026-12-31"].items() if k in "hpg"}, {"h": ["莫莫", "琉璃", "可可"]})

    def test_a_special_flying_guest(self):
        """「特殊飞行嘉宾:@某某」也是飞行嘉宾。"""
        self.assertEqual(who("12.31\n出席成员:❤️💙\n特殊飞行嘉宾:@芥末cookie_乙团")["2026-12-31"]["g"], ["芥末cookie_乙团"])

    def test_a_guest_and_the_days_she_comes(self):
        """「欢迎@某某 作为飞行嘉宾参与…」下面「参与场次:」一行一天：那几天有她。"""
        text = "飞行嘉宾解禁\n欢迎 @阿又_乙团Beta 作为飞行嘉宾参与甲团的演出\n\n ✈️参与场次:\n\n12.31成都\n1.1 成都\n\n期待@阿又_乙团Beta 的舞台"
        self.assertEqual({d: g["g"] for d, g in who(text).items()}, {"2026-12-31": ["阿又_乙团Beta"], "2027-01-01": ["阿又_乙团Beta"]})

    def test_more_words_for_what_is_worn(self):
        """「Costume:」「行动衣装∞」「特典服装为」「将是『…』主题」「仅后特(…服装)」：都是当天穿什么。填成地址的不算。"""
        say = "12.31\n演出时间:19:00-19:15\n出席成员:全员\n%s"
        for x, want in (("Costume:新年红色系自搭", "新年红色系自搭"), ("行动衣装∞新年🎆", "新年"), ("*特典服装为新年私服1", "新年私服1"), ("本场舞台及特典会,将是『小熊猫🐼』主题", "小熊猫主题"), ("仅后特(麻将服装)", "麻将"),
                        ("主题衣装:聚一场5号馆长宁区长宁路823号", None), ("服装:私服2号", "私服2号")):
            self.assertEqual(who(say % x)["2026-12-31"].get("w"), want, x)
        self.assertEqual({d: x.get("w") for d, x in who("🦋1月8日不见不散!\n🦋【某某地方】首发会\n🦋全新原创打歌服初登场\n🦋超多福利").items()}, {"2027-01-08": "全新原创打歌服"})  # 只有一句宣传
        got = who("元旦出没\n\n⏳12.31 某某剧场\n📖中华娘\n🔍掉落书页:莫莫、琉璃\n\n⏳1.1 某某馆\n📖学院系\n🔍掉落书页:莫莫、可可")
        self.assertEqual({d: (g["h"], g["w"]) for d, g in got.items()}, {"2026-12-31": (["莫莫", "琉璃"], "中华娘"), "2027-01-01": (["莫莫", "可可"], "学院系")})

    def test_the_meet_is_over_at(self):
        """「⏰ 23:30(演出) / 00:30(特典) / 02:00(特典结束)」：后两个是一段的头和尾。"""
        text = "🧭本周活动导览🧭\n📅 2026.12.31(周四)\n📍 某某剧场\n⏰ 23:30(演出) / 00:30(特典) / 02:00(特典结束)\n\n📅 2027.01.01(周五)\n📍 某某馆\n⏰ 20:45(演出) / 22:00(特典) / 23:30(特典结束)"
        self.assertEqual(stands(text, AT, ["甲团"], {}), {"2026-12-31": [[1470, 1560, "", "", 1410]], "2027-01-01": [[1320, 1410, "", "", 1245]]})

    def test_the_meet_said_once_for_every_day(self):
        """「演出地址:」下面一天一行，最后一行「特典时间:平特+终特」没写哪天：三天都是。12.31 几点上台写在前面，一起带上。"""
        t = "—演出情报—\n💘【12.31/1.1-2】\n出席成员:三日💛💙\n演出时间:\n12.31 19:10-19:30\n\n演出地址: 🎀衣装:\n12.31 某某冰室 自搭jk\n1.1 某某空间pro厅 新年服\n1.2 某某冰室 焦糖兔\n(衣装详情看成员个人微博)\n\n特典时间:平特+终特\n甲团"
        both = lambda on: [[None, None, "平", "", on], [None, None, "终", "", on]]
        self.assertEqual(stands(t, dt.datetime(2026, 12, 30, 22, 21), ["甲团"], {}), {"2026-12-31": both(1150), "2027-01-01": both(None), "2027-01-02": both(None)})

    def test_a_time_an_icon_and_what_is_worn(self):
        """「15:40-16:00|🪶 小羊主题私服」「✒️ 16:20-17:50 走廊C」：几点上台、穿什么、特典几点。"""
        text = "甲团元旦\n\n🎼 12.31 某某拼盘 15:40-16:00|🪶 小羊主题私服\n出席成员:莫莫 琉璃\n✒️ 16:20-17:50 场外走廊C\n\n🎼 1.1 某某拼盘\n 11:40-12:00|🪶 中华娘\n出席成员:莫莫 可可\n✒️ 12:20-13:50 场外走廊C"
        self.assertEqual({d: g["w"] for d, g in who(text).items()}, {"2026-12-31": "小羊主题私服", "2027-01-01": "中华娘"})
        ends = {}
        self.assertEqual(stands(text, AT, ["甲团"], ends), {"2026-12-31": [[980, 1070, "", "场外走廊C", 940]], "2027-01-01": [[740, 830, "", "场外走廊C", 700]]})
        self.assertEqual(ends, {"2026-12-31": {"940": 960}, "2027-01-01": {"700": 720}})

    def test_both_halves_before_the_show(self):
        """「22:15-23:45 & 24:30-25:30[前特J]」：两段都是前特，都在 J。"""
        self.assertEqual([x[:4] for x in stands("12.31\n演出时间:26:45-27:10\n特典时间:22:15-23:45 & 24:30-25:30[前特J]", AT, ["甲团"], {})["2026-12-31"]], [[1335, 1425, "前", "J"], [1470, 1530, "前", "J"]])

    def test_no_perk_at_all(self):
        """「🈚特典会」「无特典环节」：写明了那天没有。写在某一天下面的只管那一天，「本次活动」管写到的几天；谁不参加特典、平特没有的不算。"""
        none = [[None, None, "无", "", None]]
        self.assertEqual(stands("🕰️时间:2026.12.31跨年晚会 2027.1.1路演大赛\nps:注意本次线下活动🈚特典会", AT), {"2026-12-31": none, "2027-01-01": none})
        self.assertEqual(stands("12.31\n演出|19:00-19:20\n特典|因成员行程冲突,无特典\n1.1\n演出|19:15-19:30\n特典|19:40-20:40", AT, (), {}), {"2026-12-31": [[None, None, "无", "", 1140]], "2027-01-01": [[1180, 1240, "", "", 1155]]})
        self.assertEqual([stands(f"12.31\n演出时间:22:00-22:15\n特典时间:{x}", AT, (), {}) for x in ("(由于转场行程暂不参加21:00前特)", "19:00-20:00(不参加前特)", "19:00-20:00 在正门口 今天只参加平特 不参加终特")], [{}, *[{"2026-12-31": [[1140, 1200, x, y, 1320]]} for x, y in (("", ""), ("平", "正门口"))]])
        for x in ("因身体原因 @莫莫 今日不参加特典", "无特典券也可以合影", "本场没有平特,终特 21:00-23:00"):
            self.assertNotIn("无", str(stands(f"12.31\n演出时间:19:00-19:20\n{x}", AT)), x)
        self.assertEqual(joined(none, [[1180, 1240, "", "", 1155]]), none)
        self.assertEqual(joined([[1180, 1240, "", "", 1155]], none), [[1180, 1240, "", "", 1155]])

    def test_more_ways_to_say_when(self):
        """特典的种类、地点、时间，各种没见过的写法。"""
        got = lambda t: stands(t, AT).get("2026-12-31")
        self.assertEqual(got("12.31\n演出时间:20:15-20:35\n特典:平(21:10-22:00C区)+后(0:30-2:30)"), [[1270, 1320, "平", "C区", 1215], [1470, 1590, "终", "", 1215]])
        self.assertEqual(got("12.31\n终特时间:0:30-2:30\n后特地点:后特区域4"), [[1470, 1590, "终", "4区", None]])
        self.assertEqual(got("🎫开售时间:12.29 18:00\n12.31\n22:00 特典会"), [[1320, None, "", "", None]])
        self.assertEqual(got("12.31\n特典安排:\n仅后特(某某服装)"), [[None, None, "终", "", None]])

    def test_a_booth_open_all_day(self):
        """漫展上和演出同时进行的平特能开一整个下午；「后特区域1」是一区。"""
        self.assertEqual(stands("1.1\n演出时间:12:00-12:25\n平特时间:13:00-20:00", AT), {"2027-01-01": [[780, 1200, "平", "", 720]]})
        self.assertEqual(stands("12.31\n终演后特典:0:30-2:30(后特区域1)", AT)["2026-12-31"], [[1470, 1590, "终", "1区", None]])
        self.assertEqual(stands("12.31\n演出时间🎤:19:30-19:50\n特典时间⏰:20:00-21:00\n特典地点📍:A区", AT), {"2026-12-31": [[1200, 1260, "", "A区", 1170]]})  # 标签和冒号中间夹着小图标
        self.assertEqual(stands("12.31\n演出时间:22:00-22:20\n物贩时间:22:45-12:15", AT), {"2026-12-31": [[1365, 1455, "", "", 1320]]})
        self.assertEqual(stands("1.1\n物贩时间:\n1部 17:00-18:30 \n2部 19:00-21:00\n出演成员:全员", AT), {"2027-01-01": [[1020, 1110, "", "", None], [1140, 1260, "", "", None]]})

    def test_the_whole_thing_is_a_meeting(self):
        """活动本身就叫「大特典会」：写着「时间:」的就是特典时间，分一部二部的两段都记。不叫特典会的，「时间:」是活动时间。"""
        text = "📅日程:2027年1月1日\n🎧活动:%s\n📍地点:又又中心\n某某路823号(地铁站8号口旁)\n🕐时间:一部 17:00-18:30|二部 19:00-21:00"
        self.assertEqual(stands(text % "某某 冬日大特典会", AT), {"2027-01-01": [[1020, 1110, "", "", None], [1140, 1260, "", "", None]]})
        for x in ("一部 17:00-18:30|二部 19:00-21:00", "一部17:00-18:30 二部19:00-21:00", "第1部:17:00-18:30、第2部:19:00-21:00"):
            self.assertEqual(stands("1.1\n特典时间:" + x, AT), {"2027-01-01": [[1020, 1110, "", "", None], [1140, 1260, "", "", None]]}, x)
        self.assertEqual(stands(text % "某某 新年公演", AT), {})
        self.assertEqual(stands("1.1\n某某特典会\n演出时间:14:00-14:20\n时间:13:00-18:00", AT), {})

    def test_a_heading_then_its_time(self):
        """「▼开场前物贩」下一行「时间:18:00-19:00」：是前特，不是几点上台。"""
        text = "📅某某周年公演\n日期:12月30日\n时间:入场 19:00 / 开演 19:30\n\n▼开场前物贩\n时间:18:00-19:00\n地点:检票口处\n物贩内容:特典券、周边\n\n▼演出结束后物贩·特典会\n时间:21:30~(以现场实际情况为准)"
        ends = {}
        self.assertEqual((stands(text, AT, (), ends), ends), ({"2026-12-30": [[1080, 1140, "前", "", 1170], [1290, None, "终", "", 1170]]}, {}))

    def test_two_days_across_the_year(self):
        """「12.31-1.1 in杭州」一份名单，两天都算，零点以后才上台一次的只算 31 日；下面每天另起一段的，各说各的。提醒注意的话不是地点。"""
        text = "『12.31-1.1 in杭州 某某年会』\n出席成员:莫莫 琉璃\n舞台时间:24:40-24:55\n本场特典时间为22:00-2:30,请注意舞台及特典时间"
        one = who("12.31\n出席成员:莫莫 琉璃")["2026-12-31"]
        self.assertEqual(who(text), {"2026-12-31": one})
        self.assertEqual(who(text.replace("24:40-24:55", "14:40-14:55")), {"2026-12-31": one, "2027-01-01": one})
        self.assertEqual(stands(text, AT), {"2026-12-31": [[1320, 1590, "", "", 1480]]})
        for days in ("2026.12.31-2027.1.1", "2026.12.31—1.1", "2026/12/31~2027/1/1", "2026-12-31~2027-01-01", "26.12.31 - 27.01.01"):
            long = text.replace("12.31-1.1", days)
            self.assertEqual((who(long), stands(long, AT)), (who(text), stands(text, AT)), days)
        self.assertEqual([*seats("【12.25-12.27日情报公开】\n2026.12.25\n出席成员:莫莫\n2026.12.26\n演出地点:某某", AT, CREW, ["甲团"])], ["2026-12-25"])
        self.assertEqual([*seats("12.30-12.31福利\n12.30图1\n出席成员:莫莫\n12.31图2", AT, CREW, ["甲团"])], ["2026-12-30"])

    def test_labels_without_a_colon(self):
        """「【出席成员】❤️💙」「出席成员 莫莫 琉璃」「特典时间 终特」：少写了冒号，或者单独一行；「⌖」每一栏都有，是项目符号，不是谁的记号。"""
        same = lambda label, x: [f"{label}:{x}", f"{label} {x}", f"【{label}】{x}", f"「{label}」 {x}", f"✦ {label}\n{x}"]
        for x, want in (("❤️💙", ["莫莫", "琉璃"]), ("莫莫 琉璃", ["莫莫", "琉璃"])):
            for line in same("出席成员", x):
                self.assertEqual(who(f"12.31 上海\n{line}\n服装:中华风")["2026-12-31"]["h"], want, line)
        for x in ("终特", "20:00-21:30", "平特+终特", "平特 20:00-21:30"):
            rows = [stands(f"12.31 上海\n演出时间:18:00-18:20\n{line}\n特典地点:场外A", AT, ["甲团"]) for line in same("特典时间", x)]
            self.assertTrue(rows[0]); self.assertEqual(rows, rows[:1] * 5, x)
        text = "⌖ 演出时间\n12.31 12:00-12:20\n\n⌖ 特典时间\n12:40-13:40\n\n⌖ 演出地点\n南京·某某\n\n⌖ 出演成员\n❤️💙\n\n⌖ 演出服装\n圣诞风\n\n⌖ 电切链接"
        self.assertEqual((who(text)["2026-12-31"]["h"], who(text)["2026-12-31"]["w"]), (["莫莫", "琉璃"], "圣诞风"))
        self.assertEqual(stands(text, AT, ["甲团"]), {"2026-12-31": [[760, 820, "", "", 720]]})
        self.assertEqual(seats(text, AT, [], ["甲团"])["2026-12-31"]["dots"], ["❤", "💙"])

    def test_the_hours_written_another_way(self):
        """「18点20分」「1820-1950」「18.20」「18:20至19:50」，中间夹着看不见的字符：都是 18:20-19:50。"""
        text = "12.31 上海\n演出时间:17:40-18:00\n特典时间:18:20-19:50(平特E区)\n出席成员:❤️💙\n\n1.1 上海\n演出时间:16:00-16:20\n特典时间:\n16:40-18:10\n后特时间:预计20:30"
        want = stands(text, AT, ["甲团"])
        self.assertEqual(want, {"2026-12-31": [[1100, 1190, "平", "E区", 1060]], "2027-01-01": [[1000, 1090, "", "", 960], [1230, None, "终", "", 960]]})
        clock = r"(\d\d):(\d\d)"
        for how in (r"\1点\2分", r"\1點\2", r"\1时\2分", r"\1\2", r"\1.\2", r"\1 : \2", "\\1\u200b:\\2", "\\1:\\2\xa0"):
            self.assertEqual(stands(re.sub(clock, how, text), AT, ["甲团"]), want, how)
        self.assertEqual(stands(re.sub(r"(-\d\d):(?=\d\d)", r"\1", text), AT, ["甲团"]), want)  # 「18:20-1950」漏了一个冒号
        self.assertEqual(stands("❄️2026最后一夜❄️\n【2026偶像之夜】\n演出时间:17:40~18:00\n平特:18:20~19:50,场外特典E", AT, ["甲团"]), {"2026-12-31": [[1100, 1190, "平", "场外E", 1060]]})
        self.assertEqual(stands("12.31 广州\n入侵时间:17:15~17:30\n📷:18:30~20:30", AT, ["甲团"]), {"2026-12-31": [[1110, 1230, "", "", 1035]]})
        self.assertEqual(stands("12.31 广州\n探索时间:17:15~17:30\n祷告时间:18:20-19:50 场外走廊D", AT, ["甲团"]), {"2026-12-31": [[1100, 1190, "", "场外走廊D", 1035]]})
        self.assertEqual(stands("12.31 广州\n特典:18:30~20:30\n彩排时间:17:15~17:30\n沙龙时间:15:00", AT, ["甲团"]), {"2026-12-31": [[1110, 1230, "", "", None]]})
        self.assertEqual(stands("12.31 广州\n演:17:15-17:30 💜\n特:18:30-20:30 💜\n电:20:00-20:30", AT, ["甲团"]), {"2026-12-31": [[1110, 1230, "", "", 1035]]})
        for how in ("至", " 到 ", " ~ "):
            self.assertEqual(stands(re.sub(r"(?<=:\d\d)-", how, text), AT, ["甲团"]), want, how)
        self.assertEqual(stands(text.replace("\n", "\r\n"), AT, ["甲团"]), want)
        for line, want in (("特典时间:晚上8点半-10点", [1230, 1320]), ("特典时间:约22.00", [1320, None]), ("特典时间:00.00-", [1440, None]), ("特典时间:12.15-15.15", [735, 915])):
            self.assertEqual(stands(f"12.31 上海\n{line}", AT, ["甲团"])["2026-12-31"][0][:2], want, line)
        self.assertEqual(stands("12.31 上海\n特典时间:平特17:00开始+终特(特到20点)", AT, ["甲团"])["2026-12-31"][0], [1020, None, "平", "", None])  # 「到20点」说的是终特

    def test_other_dashes_between_the_hours(self):
        """「15:40−16:10」「15:40──16:10」「15:40 to 16:10」；每一行之间都空了一行。"""
        text = "12.31 上海\n演出时间:15:00-15:20\n特典时间:15:40-16:10\n出席成员:❤️💙\n服装:中华风\n\n1.1 上海\n演出时间:16:00-16:20\n特典时间:16:40-18:10\n出席成员:❤️"
        want = stands(text, AT, ["甲团"]); self.assertEqual(want, {"2026-12-31": [[940, 970, "", "", 900]], "2027-01-01": [[1000, 1090, "", "", 960]]})
        for dash in ("‑", "−", "‐", "──", "――", "ー", " to ", "直到", " − "):
            self.assertEqual(stands(re.sub(r"(?<=:\d\d)-", dash, text), AT, ["甲团"]), want, dash)
        self.assertEqual(stands(text.replace("\n", "\n\n"), AT, ["甲团"]), want)

    def test_her_own_word_for_the_line_up(self):
        """「沙龙成员」「振翼成员」是团里自己的叫法：后面全是自己人就是出席名单，不去抄后面那天的；「🐦‍🔥」少了连接符还是一个图标。"""
        text = "12.31 跨年音乐分享沙龙\n沙龙成员:❤️💙🩷\n当日衣装:毛绒\n1.3 待更新\n演出成员:❤️💙"
        hers = {d: x["h"] for d, x in who(text).items()}
        self.assertEqual([hers["2026-12-31"], hers["2027-01-03"]], [who(f"12.31\n出席成员:{x}")["2026-12-31"]["h"] for x in ("❤️💙🩷", "❤️💙")])
        self.assertEqual(who("12.31 某某剧场\n振翼成员:莫莫 琉璃 云羽"), who("12.31 某某剧场\n出席成员:莫莫 琉璃 云羽"))
        self.assertEqual(who("12.31 某某剧场\n默契成员:莫莫 路人甲"), {})
        bird = [{**m, "s": "🐦"} if m["n"] == "莫莫" else m for m in CREW]
        self.assertEqual(who("12.31\n出演:🐦🔥💙", bird), {"2026-12-31": {"h": who("12.31\n出席成员:莫莫 琉璃")["2026-12-31"]["h"]}})

    def test_the_last_day_of_the_year(self):
        text = "2026年的最后一天也和我们一起度过吧\n🏝️舞台时间:15:00-15:20\n🏝️特典时间:15:40-17:00\n出席成员:全员"
        self.assertEqual(stands(text, AT), {"2026-12-31": [[940, 1020, "", "", 900]]})
        self.assertEqual(list(who(text)), ["2026-12-31"])
        self.assertEqual(list(stands("新年的第一天\n上台时间:15:00-15:20\n特典时间:15:40-17:00", AT)), ["2027-01-01"])
        self.assertEqual(list(stands("12.30\n上台时间:15:00-15:20\n特典时间:15:40-17:00\n最后一天也要见面", AT)), ["2026-12-30"])
        text = "明日活动行程如下图\n\n地点:1933老场坊1号楼4F\n演出时间21:30-21:45\n特典时间19:00-21:00(本次为前特,演出前半小时结束特典,请各位准备好计划时间)\n演出衣装:王道系\n\n参演成员:琉璃、云羽"
        day = (AT + dt.timedelta(days=1)).date().isoformat()  # 「明日活动行程」：说的是发帖的第二天
        self.assertEqual([x[:3] + x[4:] for x in stands(text, AT)[day]], [[1140, 1260, "前", 1290]])
        self.assertEqual(list(who(text)), [day])
        got = who("12.31\n演出时间21:30-21:45\n本次甲团Alpha参演成员阵容为:@琉璃_甲团Alpha @云羽_甲团Alpha 携手飞行Support members@丁丁_乙团Beta @戊戊_乙团Beta 共同演绎不同曲目")["2026-12-31"]
        self.assertEqual((got.get("h"), got.get("g")), (["琉璃", "云羽"], ["丁丁_乙团Beta", "戊戊_乙团Beta"]), got)

    def test_january_with_one_digit(self):
        """「261231广州【…】」下面写「27101广州【…】」：2027 年 1 月 01 日。"""
        text = "\n".join(f"📅{d}广州【某某之夜】\n🕰️演出时间: {a}\n🕰️特典时间: {b}\n☀️出席成员:💛❤️" for d, a, b in (("261231", "13:10-13:50", "14:40-16:30"), ("27101", "19:40-20:00", "21:10-23:10"), ("27102", "13:55-14:20", "14:40-16:20")))
        self.assertEqual({d: x[0][:2] for d, x in stands(text, AT).items()}, {"2026-12-31": [880, 990], "2027-01-01": [1270, 1390], "2027-01-02": [880, 980]})
        self.assertEqual({d: sorted(g["h"]) for d, g in who(text).items()}, dict.fromkeys(("2026-12-31", "2027-01-01", "2027-01-02"), ["可可", "莫莫"]))

    def test_names_above_the_date(self):
        """一场一段，名单写在日期上面：说的是下面那一天。"""
        text = "【某某祭】\n\n演出名单:💚💙莫莫、💛可可(欢迎回来!!!)\n\n📅日期:2026.12.30\n❣️演出时间:19:40-20:00\n【👗服装主题】圣诞1\n\n——\n【某某会】\n排练名单:琉璃、云羽\n\n📅排练日期:2026.12.31\n【👗服装主题】圣诞2"
        got = who(text)
        self.assertEqual({d: (g["h"], g["w"], g.get("n")) for d, g in got.items()}, {"2026-12-30": (["莫莫", "可可"], "圣诞1", None), "2026-12-31": (["琉璃", "云羽"], "圣诞2", None)})

    def test_one_list_under_what_each_day_wears(self):
        text = "场次服装:\n12月31日 大步迈向2027🆕\n1月1日 紫气东来🆕\n1月2日 青花瓷🆕\n\n出席成员:\n莫莫❤️ 琉璃💙\n\n(每位成员每天限量15张)"
        self.assertEqual({d: (sorted(g["h"]), g["w"]) for d, g in who(text).items()}, {"2026-12-31": (["琉璃", "莫莫"], "大步迈向2027"), "2027-01-01": (["琉璃", "莫莫"], "紫气东来"), "2027-01-02": (["琉璃", "莫莫"], "青花瓷")})

    def test_the_meeting_has_begun(self):
        text = "---甲团特典会开始啦✨---\n✞成员:莫莫、琉璃、koe\n✞时间:19:40-21:10(前特)\n✞地点:场外走廊J"
        self.assertEqual(list(stands(text, AT).values()), [[[1180, 1270, "前", "场外走廊J", None]]])
        self.assertEqual([(g["h"], g["p"]) for g in who(text).values()], [(["莫莫", "琉璃"], ["koe"])])
        self.assertEqual(list(stands("今日特典地址 聚八场外A桌", AT).values()), [[[None, None, "", "聚八场外A桌", None]]])
        self.assertEqual(list(stands("甲团特典位置:特典A桌\n甲团特典时间:16:50-18:20", AT, ["甲团Alpha"]).values()), [[[1010, 1100, "", "A桌", None]]])
        self.assertEqual(list(stands("特典位置在舞台正下方甲团_Alpha", AT, ["甲团Alpha"]).values()), [[[None, None, "", "舞台正下方", None]]])

    def test_two_meetings_with_a_note_about_the_last(self):
        self.assertEqual(stands("12/31(木) 出演\n🎤 出演 21:20〜21:35\n📸 並行物販 20:00〜21:00 & 21:40〜22:25(注:不含终演后特典)", AT), {"2026-12-31": [[1200, 1260, "平", "", 1280], [1300, 1345, "平", "", 1280]]})  # 两段都是平行的，括号里说的是「不含」
        self.assertEqual(stands("12.31\n出演 21:20-21:35\n平特 20:00-21:00\n特典 22:40-23:25", AT), {"2026-12-31": [[1200, 1260, "平", "", 1280], [1360, 1405, "终", "", 1280]]})

    def test_small_names(self):
        crew = [{"u": "1", "a": "a", "n": "虫牙", "r": "Chiya", "c": "绿"}, {"u": "2", "a": "b", "n": "碓氷", "r": "Komizu", "c": "水"}, {"u": "3", "a": "c", "n": "浅葱", "r": "Asagi", "c": "青"}, {"u": "4", "a": "d", "n": "牧", "r": "Qing", "c": "红"}]
        self.assertEqual(who("12.31\n出席成员:牙牙、碓冰コミズ、ASAGI150", crew)["2026-12-31"]["h"], ["虫牙", "碓氷", "浅葱"])
        self.assertEqual(who("12.31\n出席成员:卿某❤️ 虫牙💚 碓氷🩵", crew)["2026-12-31"], {"h": ["虫牙", "碓氷", "牧"]})
        self.assertEqual(who("12.31\n❖出动角色:❤️💚", crew)["2026-12-31"]["h"], ["牧", "虫牙"])

    def test_a_gate_corridor_is_a_place(self):
        self.assertEqual(stands("1.2\n演出时间:16:00-16:20\n特典时间:18:10-19:40门廊B", AT), {"2027-01-02": [[1090, 1180, "", "门廊B", 960]]})

    def test_a_date_right_after_an_exclamation(self):
        self.assertEqual(who("第一次出远门,全中文大紧张中!!1.10出席:全员")["2027-01-10"]["h"], ["莫莫", "琉璃", "云羽", "可可"])

    def test_last_december_told_in_january(self):
        """元旦说的「12.31」「2026.12.31」是昨天，不是年底。"""
        day = lambda s, at: _date(_DAY.search(s), at)
        for s, at, want in (("12.31 某某毕业典礼", dt.datetime(2027, 1, 1, 0, 5), "2026-12-31"), ("2026.12.31 某某毕业典礼", dt.datetime(2027, 1, 1, 12), "2026-12-31"), ("1.3 出席", dt.datetime(2026, 12, 29), "2027-01-03"),
                            ("2026.1.9 出席", dt.datetime(2027, 1, 2), "2027-01-09"), ("2025.12.22 初披露", dt.datetime(2027, 1, 2), "None")):
            self.assertEqual(str(day(s, at)), want, s)

    def test_a_wish_after_the_names(self):
        """名单后面的祝福和长表情不是人名。"""
        got = who("12.31\n出席成员:莫莫、琉璃、云羽 一起度过2026的最后一天吧[给你小心心]")["2026-12-31"]
        self.assertEqual((got["h"], got.get("p")), (["莫莫", "琉璃", "云羽"], None))
        self.assertIsNone(who("12.31\n出席成员:莫莫、琉璃、云羽 祝可可生日快乐")["2026-12-31"].get("p"))

    def test_a_lineup_heading_without_a_colon(self):
        text = "🚄2027.01.03(周日)\n【某某祭】in 天津\n\n入场时间:\n本番:16:40-17:05\n特典:17:40-19:40\n\n🎤本次出席阵容 \n💛 可可@可可Koko_甲团Alpha \n❤️ 莫莫@莫莫Momo_甲团Alpha"
        self.assertEqual(sorted(who(text)["2027-01-03"]["h"]), ["可可", "莫莫"])
        self.assertEqual(stands(text, AT), {"2027-01-03": [[1060, 1180, "", "", 1000]]})

    def test_hearts_after_a_class_schedule(self):
        crew = [{**m, "a": f"{m['n']}_甲团Alpha"} for m in CREW]
        self.assertEqual(who("🎐1.2课程安排:❤️💙💛", crew)["2027-01-02"]["h"], ["莫莫", "琉璃", "可可"])
        self.assertEqual(who("🎐1.2课程安排:下午见", crew), {})
        p = {"uid": "8", "author": "主办", "text": "海报", "at": AT, "url": "https://weibo.com/8/A", "mentions": [], "said": {"uid": "9", "author": "甲团Alpha", "text": "🎐12.31课程安排:❤️💙💛", "at": AT, "url": "https://weibo.com/9/B"}}
        self.assertIsNotNone(echoed(p, "9", {"2026-12-31"}))

    def test_more_ways_to_say_who_comes(self):
        d = "1月2日 广州某场"
        for text, want in ((f"{d}\n本次出席成员 @莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha", {"h": ["莫莫", "琉璃"]}),
                           (f"{d}\n演出名单:❤️💗莫莫、💙琉璃", {"h": ["莫莫", "琉璃"]}),
                           (f"{d}\n服装:公式服 演出成员:全员", {"h": ["莫莫", "琉璃", "云羽", "可可"], "w": "公式服"})):
            got = who(text).get("2027-01-02", {})
            self.assertEqual({k: v for k, v in got.items() if k in want}, want, text)

    def test_two_days_two_halls(self):
        """「1.2在聚8场12:00,1.3在新世界树11:00」下一行「出席成员:全员」：两天都来。"""
        got = who("甲团初披露演出1.2在聚8场12:00,1.3在新世界树11:00\n出席成员:全员")
        self.assertEqual({d: len(x["h"]) for d, x in got.items()}, {"2027-01-02": 4, "2027-01-03": 4})

    def test_a_dress_for_each_day(self):
        got = who("出席成员:❤️💙\n活动时间:1.1-2\n1.1穿图上麻将旗袍,1.2穿公式服~")
        self.assertEqual({d: x.get("w") for d, x in got.items()}, {"2027-01-01": "麻将旗袍", "2027-01-02": "公式服"})

    def test_when_she_goes_on(self):
        at = dt.datetime(2026, 12, 28, 12)
        self.assertEqual(stands("12.31 世界树\n💠本番时间:14:40-15:00\n特典时间:15:20-17:20 场外C", at), {"2026-12-31": [[920, 1040, "", "场外C", 880]]})
        self.assertEqual(stands("12月31日\n🎤:20:45-21:00\n📸:自由平特➕终特", at), {"2026-12-31": [[None, None, "平", "", 1245], [None, None, "终", "", 1245]]})

    def test_the_end_of_the_year(self):
        """跨年那几天的写法：两段特典、写明是哪一段的地点、两天一起写的时间、年会的「汇报时间」。"""
        at = dt.datetime(2026, 12, 28, 12); two = "12.31\n演出时间:19:30-19:45\n特典时间:20:00-21:00【平行特典】\n 24:20-25:20【终演后特典】\n特典衣装:私服\n特典地点:%s"
        for where, a, b in (("平特D区", "D区", ""), ("终特D区", "", "D区"), ("D区", "", "D区")):
            self.assertEqual(stands(two % where, at), {"2026-12-31": [[1200, 1260, "平", a, 1170], [1460, 1520, "终", b, 1170]]}, where)
        self.assertEqual(stands("12.31\n【时间】汇报时间:20:55–21:10\n特典时间:21:20–", at), {"2026-12-31": [[1280, None, "", "", 1255]]})
        for s in ("1.1/1.2~20:00-23:00", "1.1&1.2 20:00-23:00", "1月1日、1月2日 20:00-23:00"):
            self.assertEqual(stands(f"出席日期:2027.1.1/2027.1.2\n🕐特典时间:{s}", at), {d: [[1200, 1380, "", "", None]] for d in ("2027-01-01", "2027-01-02")}, s)
        got = who("1.1&1.2 昆明\n👗出席服装:1.1-应援色制服1.2-团T自搭\n出席成员:❤️💙")
        self.assertEqual({d: x.get("w") for d, x in got.items()}, {"2027-01-01": "应援色制服", "2027-01-02": "团T自搭"})
        for label in ("平特时间", "后典时间", "终特时间", "特典时间"):  # 👗 后面写的是几点特典，不是穿什么
            self.assertEqual([x.get("w") for x in who(f"12.31\n👗{label}:22:30-23:30(平特D区)\n出席成员:❤️💙").values()], [None], label)

    def test_her_account_on_the_next_line(self):
        """「🤍小葵Aoi」下一行才是账号，小标题下面一位一位都这么写。"""
        text = "【正式成员】\n💙莫莫Momo\n @莫莫Momo_甲团 「布偶猫」 (兼任)\n🩷琉璃Ruri\n @琉璃Ruri_甲团\n\n【常驻飞行】\n🤍小葵Aoi\n @小葵本人 「奶牛猫」\n❤️可可Koko\n @可可Koko_乙团\n\n%s"
        self.assertEqual(parts(text % "往期行程\n@别人"), {"莫莫Momo_甲团": "兼任", "小葵本人": "飞行", "可可Koko_乙团": "飞行"})
        self.assertEqual(parts("【飞行成员】\n@小葵\n【正式成员】\n@莫莫\n🩷琉璃\n@琉璃"), {"小葵": "飞行"})

    def test_a_table_of_members(self):
        self.assertEqual(enrolled("粉🐽@心爱_星团 🎂5.20\n黄👑🐰@梦漓_星团 🎂1.2\n紫👾@露子_星团", {"星团"}), [("心爱_星团", "粉", "🐽"), ("梦漓_星团", "黄", "👑"), ("露子_星团", "紫", "👾")])
        self.assertEqual(enrolled("🧸 甲甲 Jia|桃色担当\n@甲甲_星团\n\n🕊️ 乙乙 Yi|绿色担当\n@乙乙_星团\n\n❄️ 丙丙 Bing|蓝色担当\n@丙丙_星团\n\n丁丁 Ding|红色担当\n@丁丁_星团", {"星团"}), [("甲甲_星团", "粉", "🧸"), ("乙乙_星团", "绿", "🕊"), ("丙丙_星团", "蓝", "❄"), ("丁丁_星团", "红", "")])  # 图标在账号上面一行
        turn = "三位成员已到齐\n🩸其壹@甲甲_kilig \n🔮其貳@乙乙_星团 \n📟其弎@丙丙_星团 \n\n📖特典细则"
        self.assertEqual(enrolled(turn, {"星团"}), [("甲甲_kilig", "", "🩸"), ("乙乙_星团", "", "🔮"), ("丙丙_星团", "", "📟")])  # 一位一位数下来的，没写团名的那位也是成员
        self.assertEqual(enrolled(turn.replace("其弎", "其肆"), {"星团"}), [])
        self.assertEqual(enrolled(turn.replace("乙乙_星团", "乙乙_月团"), {"星团"}), [])
        self.assertEqual(enrolled("💚银针@银针_星团 🌱\n💙织织@织织_星团 💧\n💜璃梨@璃梨_星团 🎂", {"星团"}), [("银针_星团", "绿", "🌱"), ("织织_星团", "蓝", "💧"), ("璃梨_星团", "紫", "")])

    def test_welcomed_as_a_flying_member(self):
        """「飞行成员公开 / 小葵 @某某 / 欢迎小葵作为飞行成员加入甲团」：没写颜色，也是正式介绍。"""
        t = "甲团 飞行成员公开\n小葵 @只是一朵花o\n誕生日:10.19\n\n欢迎小葵作为飞行成员加入甲团✨"
        self.assertEqual((introduced(t), stage_name(t), parts(t)), (("只是一朵花o", "", "飞行"), "小葵", {"只是一朵花o": "飞行"}))
        self.assertEqual(parts("欢迎小葵作为新成员加入甲团 @只是一朵花o"), {})

    def test_a_card_with_a_heart_on_every_line(self):
        """「@某某 / 💛:小满Man / 💛:小狐狸 / 💛:0925」：账号里看不出叫什么，第一行才是名字。册上先照账号猜了名字的，也改过来；账号里就写着的照旧。"""
        t = "甲团\n【甲团 新アー写公开】\n\n✧ ◌ ✧\n\n@{}\n\n💛:{}\n💛:小狐狸\n💛:0925\n💛:ISFP\n\n✧ ◌ ✧"
        self.assertEqual((introduced(t.format("无名小草_XwX", "小满Man")), stage_name(t.format("无名小草_XwX", "小满Man"))), (("无名小草_XwX", "黄", ""), "小满Man"))
        self.assertEqual(stage_name("成员解禁\n昵称:...全文"), "")  # 正好断在这里
        her = lambda a, n: {"u": "1", "a": a, "n": n, "r": "", "c": "黄", "p": ""}
        self.assertEqual([misnamed(her(a, n), said, {"甲团"}) for a, n, said in (("无名小草_XwX", "无名小草", "小满Man"), ("无名小草_XwX", "无名小草", ""), ("莫莫momo_甲团", "莫莫", "小满Man"), ("莫莫momo", "莫莫", "莫莫"), ("无名小草_XwX", "小满", "小满Man"))],
                         [("小满", "Man"), None, None, None, None])

    def test_the_two_halves_of_a_name_on_the_list(self):
        self.assertEqual([_two(s) for s in ("绯绯Samiru", "小兔", "Koko", "YN桑")], [["绯绯", "Samiru"], ["小兔", ""], ["Koko", ""], ["YN桑", ""]])

    def test_one_introduced_with_spaced_letters(self):
        self.assertEqual(introduced("▍M E M B E R\n「S O M E」\n@梦染Some-乙团 (兼任)\nC O L O R : Iris 🌌"), ("梦染Some-乙团", "", "兼任"))
        self.assertEqual(introduced("甲团成员解禁\n昵称:脚脚@莫莫Momo_甲团\n代表色:亮晶晶黄色\n#女团# #水色担当#"), ("莫莫Momo_甲团", "黄", ""))

    def test_a_name_with_something_after_it(self):
        """「甲甲Muiki奶茶重度依赖」「甲甲neki-UFO宇宙无敌」：名字后面的装饰、别的团名都不是名字。"""
        for a, want in (("甲甲Muiki奶茶重度依赖", ("甲甲", "Muiki")), ("甲甲neki-UFO宇宙无敌战神", ("甲甲", "neki")), ("甲甲Riri_某某境INFINITE", ("甲甲", "Riri")), ("甲甲Hina_0123生诞喜欢你来", ("甲甲", "Hina")), ("甲甲YONA-YourYouth研修生", ("甲甲", "YONA")),
                        ("甲甲Momo", ("甲甲", "Momo")), ("噗I噗", ("噗I噗", "")), ("YN桑", ("YN桑", "")), ("N小姐", ("N小姐", "")), ("Momo甲甲", ("甲甲", "Momo")), ("甲甲Momo酱", ("甲甲酱", "Momo"))):
            self.assertEqual(called(a), want, a)

    def test_a_name_kept_with_its_tail(self):
        """以前存下的「甲甲奶茶重度依赖」，读出来就是「甲甲」；本来就叫这么长的不动。"""
        store = Store(":memory:"); cast = Cast(store, Homes(store, []))
        cast.keep("9", [{"u": "1", "a": "甲甲Muiki奶茶重度依赖", "n": "甲甲奶茶重度依赖", "r": "Muiki", "c": "红", "p": ""}, {"u": "2", "a": "让某某海德格尔", "n": "让某某海德格尔", "r": "", "c": "粉", "p": ""}, {"u": "3", "a": "爱吃糖的乙乙Yiyi_丁团", "n": "爱吃糖的乙乙", "r": "Yiyi", "c": "蓝", "p": ""}])
        self.assertEqual([m["n"] for m in cast.crew("9")], ["甲甲", "让某某海德格尔", "爱吃糖的乙乙"])

    def test_only_the_costume_worn_on_stage(self):
        """衣装后面跟着的话题、福利、电切说明和特典穿的都不要；「A✖️B 联名」中间的叉留着；锁头是还没公开。"""
        for line, want in (("服装:喜庆的衣服🧨❤️🎆#魔法少女##某地地下偶像#", "喜庆的衣服"), ("服装:毛绒绒真暖和 远征福利:凭任意车票兑换视频券一张", "毛绒绒真暖和"), ("服装:红色丝缎芭蕾,电切已上", "红色丝缎芭蕾"),
                           ("👗服装:某某牌✖️某某团!联名", "某某牌×某某团联名"), ("服装:演出+平特 公式服3.0 Doomsday", "公式服3.0 Doomsday"), ("服装|居家服(LIVE)自搭(特典)", "居家服"), ("👒当日衣装:打歌服1.0&私服特", "打歌服1.0"),
                           ("演出&特典衣装:1.0打歌服➕特典私服", "1.0打歌服"), ("服装:打歌服 特典蕾服", "打歌服"), ("衣装:🔴⚪️", "红/白"), ("👗演出衣装:🔒", None), ("当日衣装:某某月兔&兔年年", "某某月兔&兔年年"), ("衣装:某某·  比邻星", "某某·比邻星")):
            self.assertEqual(who(f"12.31\n出席成员:全员\n{line}")["2026-12-31"].get("w"), want, line)
            self.assertEqual(want and _dress(want), want, line)  # 发布时再过一遍，不会变

    def test_more_ways_to_say_the_costume(self):
        for line, want in (("登台衣装:中国风", "中国风"), ("👗演出及服装:本番 中华风(不特)", "中华风"), ("👗衣服情报:舞台:寂静岭jk|特典:私服", "寂静岭jk"), ("👗衣服情报:跨年红黑", "跨年红黑"), ("演出服装:打歌服", "打歌服"), ("👗:舞台剧主题", "舞台剧主题")):
            self.assertEqual(who(f"12.31\n出席成员:全员\n{line}")["2026-12-31"].get("w"), want, line)

    def test_days_a_post_no_longer_reads_are_dropped(self):
        store = Store(":memory:")
        cast, day = Cast(store, Homes(store, [])), lambda n: (now() + dt.timedelta(days=n)).date()
        cast.keep("9", CREW)
        url = "https://weibo.com/9/A"
        store.meta("stand:9", json.dumps({day(2).isoformat(): {"v": [[1440, 1560, "", "", None]], "k": url}, day(3).isoformat(): {"v": [[900, 960, "", "", None]], "k": "https://weibo.com/9/B"}}))
        cast.hear({"id": "wb:1:1", "uid": "9", "author": "甲团Alpha", "url": url, "at": now(), "text": f"{day(1).month}.{day(1).day}\n特典时间:19:00-20:00", "mentions": [], "long": False})
        self.assertEqual([*json.loads(store.meta("stand:9"))], [day(1).isoformat(), day(3).isoformat()])  # 同一条帖子以前读错的那天不留，别的帖子说的留着

    def test_a_party_lists_who_joins_before_any_date(self):
        text = "💗派对参与成员:\n🐰莫莫 🐹琉璃 🐱小夜\n\n🎫入场券 109/枚 【仅限15枚 2026.12.28 晚上22:00开🎫】\n\n⏰派对时间:2026.12.31 20:00-23:59\n⏰特典会时间:2027.01.01 24:00-2:00(凌晨)"
        got = who(text)
        self.assertEqual([*got], ["2026-12-31"])
        self.assertEqual(got["2026-12-31"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("圣诞主题切\n参与成员:\n莫莫、琉璃\n上架时间:12月27日 20:00"), {})  # 卖照片的，不是出席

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

    def test_one_letter_for_each_member(self):
        crew = [her(1, "猫猫"), her(2, "稚七"), her(3, "bubu"), her(4, "噗"), her(5, "肘肘"), her(6, "夏夏")]
        self.assertEqual(who("12.27\n出席成员：猫七bu噗肘", crew)["2026-12-27"]["h"], ["猫猫", "稚七", "bubu", "噗", "肘肘"])
        self.assertEqual(who("12.27\n出席成员：猫夏天", crew)["2026-12-27"], {"p": ["猫夏天"]})  # 有一段对不上，就还是一个人的名字
        ice = [her(1, "纯奈"), her(2, "天灵灵"), her(3, "诗雨"), her(4, "凛月")]  # 四位成员写了四个字，三个对得上，剩下的「兔」就是纯奈的小名
        self.assertEqual({*who("12.27\n出席成员:灵雨兔月", ice)["2026-12-27"]["h"]}, {"纯奈", "天灵灵", "诗雨", "凛月"})
        self.assertEqual(who("12.27\n出席成员:灵雨兔花", ice)["2026-12-27"], {"p": ["灵雨兔花"]})

    def test_other_ways_to_list_the_members(self):
        sea = [her(1, "TOTO"), her(2, "火山火山"), her(3, "金水金水"), her(4, "南秋", "Minami")]
        for s in ("TO火Mi", "To 火 Mi", "TOTO,火山,Minami"):
            with self.subTest(s):
                self.assertEqual(who(f"12.27\n出席成员:{s}", sea)["2026-12-27"], {"h": ["TOTO", "火山火山", "南秋"]})
        cats = [her(i, n) for i, n in enumerate(("小猪", "杏子", "芯芯", "铥铥", "苏苏", "好好", "莓莓", "桐桐"), 1)]
        self.assertEqual(len(who("12.27\n参与成员:猪杏芯铥苏好莓桐", cats)["2026-12-27"]["h"]), 8)
        self.assertEqual(who("12.27\n参与成员:ALL\n特典:演出结束后", cats)["2026-12-27"].keys(), {"h"})
        self.assertEqual(who("12.27\n参与成员:莫莫 特典 演出结束后")["2026-12-27"], {"h": ["莫莫"]})
        both = "Day 1\n演出地址:聚一场\n演出时间:12月31日(周四)20:55-21:15\n\nDay 2\n演出地址:某某Livehouse\n演出时间:1月1日(周五)16:40-16:57\n\n🎭出演成员:@莫莫Momo_甲团Alpha\n @琉璃Ruri_甲团Alpha (1.1出席)\n @云羽Kumoha_甲团Alpha\n\n"
        for look in ("服装主题:day1『典藏·绯色恋心』\n day2『限定·毛茸茸』", "服装:day1典藏·绯色恋心 day2限定·毛茸茸", "服装:day1 典藏·绯色恋心;day2 限定·毛茸茸"):
            self.assertEqual(who(both + look), {"2026-12-31": {"h": ["莫莫", "云羽"], "w": "典藏·绯色恋心"}, "2027-01-01": {"h": ["莫莫", "琉璃", "云羽"], "w": "限定·毛茸茸"}}, look)
        self.assertEqual(who("2026.12.26-27 某某Fes\n出席成员:莫莫、琉璃\n演出服装:day1黑色皮衣 day2和风打歌服"), {"2026-12-26": {"h": ["莫莫", "琉璃"], "w": "黑色皮衣"}, "2026-12-27": {"h": ["莫莫", "琉璃"], "w": "和风打歌服"}})
        self.assertEqual(who("【甲团電切活動更新】\n\n【12.27日Lolita主题】\n\n【本次活动莫莫Momo|琉璃|二位參與】\n\n「贩卖截止时间」:12.26日晚上23:59")["2026-12-27"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("12.27\n🎤参演成员 💙❤️")["2026-12-27"]["h"], ["莫莫", "琉璃"][::-1])

    def test_a_guest_still_to_be_named(self):
        self.assertEqual(who("12.27\n出席成员：莫莫 琉璃\n飞行嘉宾：随机刷新🔄")["2026-12-27"], {"h": ["莫莫", "琉璃"]})

    def test_absent_from_the_show_and_the_meeting(self):
        self.assertEqual(who("由于可可持续高烧仍未康复，明日的演出与特典会也将缺席")["2026-12-26"], {"h": ["莫莫", "琉璃", "云羽"], "x": ["可可"]})
        self.assertEqual((who("12.26\n可可缺席演出后的特典会"), who("可可因身体不适，今天的特典会将缺席")), ({}, {}))

    def test_a_role_with_a_little_picture_inside(self):
        """「浅粉色🐾熊熊担当」「应援担当花色:粉色」。"""
        me = {"u": "1", "n": "熊喵啾啾", "r": "", "a": "熊喵啾啾_甲团Alpha"}
        for t, want in (("所属@某某Official\n@甲团Alpha 浅粉色🐾熊熊担当", "粉"), ("应援担当花色:粉色🐾", "粉"), ("今天的粉色✨裙子担当", ""), ("我是蓝色,喜欢粉色🐾熊熊", "")):
            self.assertEqual(self_shade({"text": t}, me, []), want, t)

    def test_the_last_heart_tells_her_colour(self):
        crew = [*CREW[:3], her(4, "可可")]
        got = who("12.27\n出席成员:❤️💙🩷💜", crew)["2026-12-27"]
        self.assertEqual((got["h"], got["hue"]), (["莫莫", "琉璃", "云羽", "可可"], {"4": "紫"}))

    def test_what_is_not_a_guest(self):
        """名单下面的歌名、以前的行程、说明，还有一句话的公告，都不是嘉宾。"""
        got = who("置顶导航\n12.27 上海 甲剧场\n\n成员:\n💜@莫莫_甲团\n💙@琉璃_甲团\n\n原创曲\n『甜蜜』\n『夏日』\n———\n7.25 上海 乙剧场\n8.13 上海 丙剧场")
        self.assertEqual({d: (g.get("h"), g.get("p"), g.get("g")) for d, g in got.items()}, {"2026-12-27": (["莫莫", "琉璃"], None, None)})
        self.assertEqual(who("12.27\n参加成员:\n莫莫\n琉璃\n\n本场特典将安排电切\n目前电切已上架,链接见评论。")["2026-12-27"], {"h": ["莫莫", "琉璃"]})
        got = who("飞行研究员@某某_O 将于2027年1月2日结束飞行活动,余下演出场次为2026.12.24、2026.12.31、2027.01.02。\n感谢她一直以来的付出")
        self.assertEqual({d: (g.get("g"), g.get("p")) for d, g in got.items()}, {d: (["某某_O"], None) for d in ("2026-12-24", "2026-12-31", "2027-01-02")})

    def test_her_name_without_the_family_name(self):
        self.assertEqual(who("12.27\n出席成员:霜霜 莫莫", [*CREW, her(9, "黒川霜霜")])["2026-12-27"], {"h": ["黒川霜霜", "莫莫"]})

    def test_lists_written_in_other_ways(self):
        """行程行、另一种分隔、写在一行中间、图标加账号、几天写在一起。"""
        plan = "【近期行程】\n12.31武汉❤️💙🩷💛\n2027.1.1-3 上海 ❤️🩷\n1.9 长沙 ❤️💙🎂\n1月16日 ???"
        got = who(plan)
        self.assertEqual({d: g["h"] for d, g in got.items()}, {"2026-12-31": ["莫莫", "琉璃", "云羽", "可可"], **{f"2027-01-0{d}": ["莫莫", "云羽"] for d in (1, 2, 3)}})
        self.assertEqual(who("12.31武汉❤️💙🩷"), {})  # 只有一行，不一定是行程
        self.assertEqual(who(plan + "\n12.31 演出情报\n出席成员:💙")["2026-12-31"]["h"], ["琉璃"])  # 单独写了名单的，听名单的
        self.assertEqual(who("✦ 12/31 Thu ✦\n💖出席成员 · 莫莫 、 云羽")["2026-12-31"], {"h": ["莫莫", "云羽"]})
        self.assertEqual(who("12.31 演出情报\n和我们一起跨年吧 出席成员@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha")["2026-12-31"], {"h": ["莫莫", "琉璃"]})
        self.assertEqual(who("12.31日全员出席")["2026-12-31"]["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertEqual(who("甲团🗡️1.1-2衣装预告\n出席成员: ❤️🩷")["2027-01-02"], {"h": ["莫莫", "云羽"]})
        self.assertEqual(who("特典 1.1-2张\n出席成员: ❤️🩷"), {})
        self.assertEqual(who("12.31\n出席成员：\n❄️@莫莫Momo_甲团Alpha\n🌻@可可Koko_甲团Alpha")["2026-12-31"], {"h": ["莫莫", "可可"]})  # 名字前面的图标说的就是她
        self.assertEqual(who("12.31\n出席成员：@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha 上海 聚一场8号馆 我们不见不散")["2026-12-31"], {"h": ["莫莫", "琉璃"]})
        self.assertEqual(who("🎂1月21日 可可生日\n欢迎大家参加 | 一定参加"), {})

    def test_words_beside_a_list_are_not_names(self):
        """「演出:15:30左右,以实际为准」「✈️杭州 某某公演」「全员(有新成员披露哦~)」「🎁互动:19:05」：时间后面的话、要去的城市、说明都不是人名。同一行里接着写「演出特典服装:…」的，说的是衣装。"""
        names = lambda t: {d: (g.get("h") or [], [x for k in "gpq" for x in g.get(k) or ()], g.get("w")) for d, g in who(t).items()}
        d = "2026-12-31"
        self.assertEqual(names("12.31\n演出:15:30左右,以实际为准\n服装:制服"), {d: ([], [], "制服")})
        self.assertEqual(names("12.31\n✈️杭州 某某心跳☆抵达日2.0\n演出|16:10-16:30\n出席成员:莫莫、琉璃"), {d: (["莫莫", "琉璃"], [], None)})
        self.assertEqual(names("12.31\n✈️小鱼\n出席成员:莫莫、琉璃"), {d: (["莫莫", "琉璃"], ["小鱼"], None)})
        self.assertEqual([who(f"12.31\n出席成员:全员{x}\n演出时间:15:00-15:20")[d].get("p") or [] for x in ("(有新成员披露哦~)", "(新成员初披露)")], [[], []])
        self.assertEqual(names("12.31\n⏰演出:18:30-18:50 🎁互动:19:05-20:05\n🌈出席成员:❤️💙"), {d: (["莫莫", "琉璃"], [], None)})
        for k in ("演出特典服装", "演出、特典衣装", "公演&特典服装", "演出服装"):
            self.assertEqual(names(f"12.31 出席成员:❤️💙飞行成员:@小鱼_丙团 {k}:4.0打歌服 电切请看置顶"), {d: (["莫莫", "琉璃"], ["小鱼_丙团"], "4.0打歌服")}, k)
            self.assertEqual(names(f"12.31\n出席成员:❤️💙\n{k}:4.0打歌服"), {d: (["莫莫", "琉璃"], [], "4.0打歌服")}, k)

    def test_where_the_perk_is_beside_the_dress(self):
        """「服装|打歌服(走廊F)」：括号里是特典在哪；「👗衣装见成员微博」：没说穿什么。"""
        self.assertEqual([who(f"12.31\n出席成员:全员\n{x}")["2026-12-31"].get("w") for x in ("服装|打歌服(走廊F)", "服装:红色系(场外B)", "服装:私服(中华风)", "👗衣装见成员微博", "👗见习魔女")], ["打歌服", "红色系", "私服(中华风)", None, "见习魔女"])

    def test_one_more_flies_in(self):
        """「❤️💙+飞行🩷」：自家只有一位是粉色，说的就是她；自家没有这个颜色的、已经写在前面的，不是。"""
        for t, want in (("❤️💙+飞行🩷", ["莫莫", "琉璃", "云羽"]), ("❤️💙 ➕ 神秘飞行成员🩷", ["莫莫", "琉璃", "云羽"]), ("❤️💙+飞行💚", ["莫莫", "琉璃"])):
            self.assertEqual(sorted(who(f"12.31\n出席成员:{t}")["2026-12-31"].get("h", ())), sorted(want), t)

    def test_two_shows_two_dresses(self):
        """「服装:本番 中华风(不特)」「3m主题服装 红色系」：「不特」说的是没有特典，前面几个字说的是哪一场。"""
        for t, want in (("本番 中华风(不特)", "中华风"), ("3m主题服装 红色系", "红色系"), ("中华风(无特典)", "中华风"), ("跨年SP", "跨年SP")):
            self.assertEqual(who(f"12.31\n出席成员:全员\n服装:{t}")["2026-12-31"].get("w"), want, t)

    def test_away_today_signed_with_the_date(self):
        """「momo 和琉璃因突发身体原因，无法参加今日的活动。」只写了罗马字的也认；最后一行「2026.12.25」是落款。"""
        t = "📣紧急通知\n\n🎀momo 和💙 琉璃因突发身体原因，无法参加今日的活动。\n给大家带来不便，还请谅解，也祝momo和琉璃 早日康复。\n\n甲团 运营组\n{}"
        for sign in ("2026.12.25", "2026年12月25日", ""):
            self.assertEqual({d: g["x"] for d, g in who(t.format(sign)).items()}, {"2026-12-25": ["莫莫", "琉璃"]}, sign)
        self.assertEqual(who("momo因身体原因,无法参加今日的活动。")["2026-12-25"]["x"], ["莫莫"])
        self.assertEqual(who("momoko因身体原因,无法参加今日的活动。"), {})  # 别人的名字

    def test_a_perk_after_midnight_is_still_that_night(self):
        """「后特:1月1号00:30-01:30」：还是前一晚那一场的特典，下面的衣装不算到第二天去。"""
        t = "2026.12.31(四)\n出席成员:❤️💙\n演出时间:21:45-22:00\n演出衣装:中华风\n特典时间:平特:22:15-23:15\n{}00:30-01:30\n特典衣装:中华风\n\n2027.01.02(六)\n出席成员:❤️\n演出时间:15:10-15:30\n演出衣装:小女仆"
        for x in ("后特:2027年1月1号", "终特1月1日", "✨ 特典时间:终特:1.1 "):
            got = who(t.format(x)); self.assertEqual((sorted(got), got["2026-12-31"].get("w"), got["2027-01-02"].get("w")), (["2026-12-31", "2027-01-02"], "中华风", "小女仆"), x)
        self.assertEqual(sorted(who("本周见面\n特典时间:1月2日16:30-18:30\n出席成员:❤️💙")), ["2027-01-02"])  # 只在这里写了日子的，日子要留着

    def test_the_same_thing_in_other_words(self):
        """英文标签、「罐」「出席部员」「本场服装为…」「飞飞❤️@…」：换了种说法，读出来一样。"""
        worn = lambda x: who(f"12.31\n出席成员:全员\n{x}")["2026-12-31"].get("w")
        for t, want in (("🎤 live罐&📷特典罐: 中华👊", "中华"), ("演出服装与特典服装:公式服", "公式服"), ("演出/特典服装:镭射打歌服/私服", "镭射打歌服"), ("终特19:00-22:00,本场服装为中华风。", "中华风"), ("📷:22:30-1:00 前特H,中华风[锦鲤附体]", "中华风"),
                        ("服装:中华风 歌单 1.某某", "中华风"), ("“侠义衣装”初披露!", None), ("👗“侠义衣装”初披露!", "侠义"), ("服装:成员生日衣装", "成员生日衣装"), ("衣装:一木胡桃[杏花疏影]", "一木胡桃 杏花疏影"), ("衣装:某某✖️iLiFE!联名", "某某×iLiFE!联名"), ("衣装:ダダダ!大冒険の書", "ダダダ!大冒険の書"), ("衣装:🍓衣装/睡衣", "🍓衣装/睡衣")):
            self.assertEqual(worn(t), want, t)
        for t in ("出席部员:❤️💙", "本次出席成员:❤️💙", "跨年远征驾到!!!! 出席❤️@莫莫Momo_甲团Alpha 💙@琉璃Ruri_甲团Alpha", "TIME :19:00~19:20\nMEET:20:00-21:00\nMEMBER:❤️💙"):
            self.assertEqual(sorted(who(f"12.31\n{t}")["2026-12-31"]["h"]), ["琉璃", "莫莫"], t)
        got = who("12.31\n远征驾到!! 出席❤️@莫莫Momo_甲团Alpha 💙@琉璃Ruri_甲团Alpha 飞飞💚@小雨Rin_乙团 歌单 1.某某")["2026-12-31"]
        self.assertEqual((sorted(got["h"]), got["g"]), (["琉璃", "莫莫"], ["小雨Rin_乙团"]))
        self.assertEqual(who("12.31\n出席成员:❤️💙🩷💚(✈️)")["2026-12-31"], {"h": ["莫莫", "琉璃", "云羽"]})  # 来飞行的那一位，不是自家谁换了颜色

    def test_written_once_for_the_whole_post(self):
        """「参与成员:ALL」写在最上面，下面一天一段没再写谁来；「🍚新年中华衣装🍚」单独一行，全文只讲一场。"""
        got = who("元旦行程\n参与成员:ALL\n1.1 甲地\n服装:私服\n1.2 乙地\n服装:制服")
        self.assertEqual({d: (len(g["h"]), g["w"]) for d, g in got.items()}, {"2027-01-01": (4, "私服"), "2027-01-02": (4, "制服")})
        self.assertEqual({d: g.get("h") for d, g in who("参与成员:ALL\n1.1 甲地\n1.2 乙地\n出席成员:❤️💙").items() if d == "2027-01-02"}, {"2027-01-02": ["莫莫", "琉璃"]})
        self.assertEqual(who("本周活动情报 某某全员出席\n🍚新年中华衣装🍚\n📅时间:1.2(周六)\n📍地址:某地")["2027-01-02"].get("w"), "新年中华")
        for t in ("🍚演出衣装🍚", "🍚新衣装公开🍚"):
            self.assertIsNone(who(f"某某全员出席\n{t}\n📅时间:1.2(周六)")["2027-01-02"].get("w"), t)

    def test_who_joins_which_meeting(self):
        """「特典时间」下一行「(❤️💙参与特典」：别人只参加前面的平特；「莫莫仅参与团切」。"""
        got = seats("1.3\n出席成员:❤️💙🩷💛\n平特时间:16:20-17:30\n特典时间:20:50-22:50\n(❤️💙参与特典\n", AT, CREW, ["甲团Alpha"])["2027-01-03"]
        self.assertEqual(got["else"], {"3": "~平特", "4": "~平特"})
        self.assertEqual(seats("1.3\n出席成员:❤️💙🩷💛\n特典时间:20:50-22:50\n(❤️💙参与特典)", AT, CREW, ["甲团Alpha"])["2027-01-03"]["else"], {"3": "", "4": ""})  # 只有这一段：别人只上台
        got = seats("12.31\n出席成员:❤️💙\n⚠️本场莫莫仅参与甲团团切⚠️\n1.1\n出席成员:❤️💙", AT, CREW, ["甲团Alpha"])
        self.assertEqual([g.get("else") for g in got.values()], [{"1": "~团切"}, None])

    def test_a_guest_only_on_stage(self):
        """「特邀嘉宾只演出不特典」「飞行成员:@某某 (仅参与演出环节不开设特典)」：她只上台。"""
        self.assertEqual(who("12.31\n出席成员:❤️💙\n飞行成员:@小雨Rin_乙团 (仅参与演出环节不开设特典)")["2026-12-31"], {"h": ["莫莫", "琉璃"], "g": ["小雨Rin_乙团"], "u": ["小雨Rin_乙团"]})
        self.assertNotIn("u", who("12.31\n出席成员:❤️💙\n飞行成员:@小雨Rin_乙团\n1.1\n出席成员:❤️💙\n特邀嘉宾只演出不特典哦")["2026-12-31"])

    def test_the_guest_in_the_list_only_sings(self):
        """名单里的客人括号里写着「因个人行程冲突,不参与特典」：她只上台；自家的「不参与后特」「❤️💙开特」也一样。"""
        t = "12.31\n参演成员:\n@莫莫Momo_甲团Alpha\n@小雨Rin_乙团 (小雨因个人行程冲突,不参与特典)"
        self.assertEqual(who(t)["2026-12-31"], {"h": ["莫莫"], "g": ["小雨Rin_乙团"], "u": ["小雨Rin_乙团"]})
        self.assertNotIn("u", who(t.replace("不参与特典", "不参与大合影"))["2026-12-31"])
        t = "12.31\n出席成员:❤️💙\n特典时间:18:00-18:45\n*因个人行程安排,琉璃不参与后特❗️"
        self.assertEqual(who(t)["2026-12-31"]["o"], {"2": ""})
        self.assertEqual(who(t.replace("特典时间:18:00-18:45", "平特:18:00-18:45\n终特:21:00-22:00"))["2026-12-31"]["o"], {"2": "~平特"})
        self.assertEqual(who("12.31\n出席成员:❤️💙🩷\n特典时间:16:10-17:30(❤️💙开特")["2026-12-31"]["o"], {"3": ""})

    def test_leaving_the_meeting_early(self):
        """「(💙琉璃仅特典到17:45)」「因行程原因莫莫&琉璃将在19:00终止特典」「*琉璃因行程原因特典时间为16:05-16:35」：她几点走。"""
        o = lambda x: who(f"12.31\n出席成员:❤️💙🩷\n演出时间:15:00-15:20\n特典时间:16:05-19:20{x}")["2026-12-31"].get("o")
        self.assertEqual(o("(💙琉璃仅特典到17:45)"), {"2": "~17:45"})
        self.assertEqual(o("(❗️因行程原因莫莫&琉璃将在19:00终止特典)"), {"1": "~19:00", "2": "~19:00"})
        self.assertEqual(o("\n*琉璃Ruri因行程原因特典时间为16:05-16:35"), {"2": "~16:35"})
        self.assertIsNone(o("\n特典到场请排队"))
        o = lambda x: who(f"12.31\n出席成员:❤️💙🩷\n演出时间:15:00-15:20\n特典时间:16:15-18:15{x}")["2026-12-31"].get("o")
        self.assertEqual(o("【成员莫莫由于身体原因,特典会将于17:00结束,只进行拍照留切环节】"), {"1": "~17:00"})
        self.assertEqual(o("\n(*成员莫莫、琉璃因身体原因特典调整为一小时后截队列)"), {"1": "~特典60分钟", "2": "~特典60分钟"})
        self.assertEqual(o("\n成员莫莫因身体原因,特典时间调整为1小时"), {"1": "~特典60分钟"})
        self.assertIsNone(o("\n因场地原因,特典时间调整为一小时"))
        got = seats("今日特典位置在T区 @莫莫Momo_甲团Alpha 因个人行程原因将在20:00之前结束特典", AT, CREW, ["甲团Alpha"])["2026-12-25"]
        self.assertEqual(got["else"], {"1": "~20:00"})
        self.assertEqual(o("\n💕莫莫平特:15:30-17:00"), {"1": "~平特 15:30-17:00"})  # 她一个人早一点开始
        self.assertIsNone(o("\n平行特典时间:15:30-17:00"))

    def test_two_spans_of_one_kind(self):
        """「特典时间:平特16:30-18:00;18:30-20:30」下面另写着终特：两段都是平特。"""
        text = "1月2日\n演出时间:16:00-16:20\n特典时间:平特16:30-18:00;18:30-20:30 \n (💙19:00结束特典)\n 终特20:30-21:00 七楼某某室前\n出演成员:❤️💙🩷"
        self.assertEqual([r[:3] for r in stands(text, AT, ["甲团"])["2027-01-02"]], [[990, 1080, "平"], [1110, 1230, "平"], [1230, 1260, "终"]])
        self.assertEqual(who(text)["2027-01-02"]["o"], {"2": "~19:00"})

    def test_today_and_tomorrow(self):
        """「因个人行程原因@莫莫_甲团 今日与明日特典都到20:30结束」：两天都记。"""
        for day in ("今日与明日", "今明两日", "今天和明天", "今日、明日"):
            got = seats(f"因个人行程原因@莫莫Momo_甲团Alpha {day}特典都到20:30结束~", AT, CREW, ["甲团Alpha"])
            self.assertEqual({d: g["else"] for d, g in got.items()}, {"2026-12-25": {"1": "~20:30"}, "2026-12-26": {"1": "~20:30"}}, day)
        got = seats("成员莫莫因身体不适,今明两日演出缺席", AT, CREW, ["甲团Alpha"])
        self.assertEqual({d: g["away"] for d, g in got.items()}, {"2026-12-25": ["1"], "2026-12-26": ["1"]})
        self.assertEqual({d: [r[:3] for r in v] for d, v in stands("今明两日特典时间均为20:30-22:00", AT, ["甲团"]).items()}, {"2026-12-25": [[1230, 1320, ""]], "2026-12-26": [[1230, 1320, ""]]})

    def test_only_the_day_of_the_week(self):
        """「周六在某某会议中心⏎出席成员:🩷💛」「本周六演出行程。出席成员:甲/乙」：整条没写几月几号，就是往后最近的那个星期六。"""
        got = seats("周六在某某会议中心lvup\n出席成员:❤️💙🩷\n衣装:满月之馆\n很久不见!", AT, CREW, ["甲团Alpha"])
        self.assertEqual({d: (g["dots"], g["wear"]) for d, g in got.items()}, {"2026-12-26": (["❤", "💙", "🩷"], "满月之馆")})
        got = seats("本周六演出行程。出席成员:莫莫/琉璃/云羽。琉璃将出演sp环节。", AT, CREW, ["甲团Alpha"])
        self.assertEqual({d: g["here"] for d, g in got.items()}, {"2026-12-26": ["1", "2", "3"]})
        for text in ("周六公布抽奖结果\n参与成员:莫莫、琉璃", "周六见!"):
            self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"]), {}, text)

    def test_the_booth_and_the_queue(self):
        """「甲团今天在这里噢~平特R~」下一行是前特、终特：平特R 是摊位；「【20:20截队列】」不是又一段特典；「演出服装:🆕」写成新衣装。"""
        self.assertEqual(stands("甲团今天在这里噢~平特R~\n见面会时间:前特20:40-21:00➕终特21:40-23:10", AT, ["甲团"]), {"2026-12-25": [[1240, 1260, "前", "R区", None], [1300, 1390, "终", "R区", None]]})
        self.assertEqual(stands("甲团今天在这里噢~平特E~\n见面会时间:20:40-21:00", AT, ["甲团"]), {"2026-12-25": [[1240, 1260, "平", "E", None]]})
        for tail in ("", " 武汉·某某公园武汉演出现场"):
            self.assertEqual(stands(f"今日终特位置在沙滩后场🏖️\n终特时间:20:20-21:40【21:20截队列】{tail}", AT, ["甲团"]), {"2026-12-25": [[1220, 1300, "终", "沙滩后场", None]]})
        self.assertEqual(seats("12.31\n出席成员:❤️💙\n演出服装:🆕", AT, CREW, ["甲团Alpha"])["2026-12-31"]["wear"], "新衣装")
        self.assertEqual(stands("特典会开始啦~~~特典位置如图H,特典时间为20:00-21:30", AT, ["甲团"]), {"2026-12-25": [[1200, 1290, "", "H区", None]]})

    def test_listed_by_their_own_marks(self):
        """「参与成员🐧🪼🐬|特典时间…」「1.3福州某某祭(🍑🐟)」：标签后面直接跟着各人的小图标；有一个对不上就不猜。"""
        crew = [{**m, "s": s} for m, s in zip(CREW, "🐧🐬🐙🐇")]
        for t in ("12月31日\n参与成员🐧🐬🐙|特典时间:21:20~22:20", "12月31日\n出席成员 🐧🐬🐙\n特典时间:21:20~22:20"):
            self.assertEqual(who(t, crew)["2026-12-31"]["h"], ["莫莫", "琉璃", "云羽"], t)
        rows = "12.31厦门 全员\n1.16厦门\n1.23福州某某祭(%s)\n1.24厦门"
        self.assertEqual({d: g["h"] for d, g in who(rows % "🐧🐬", crew).items()}, {"2026-12-31": ["莫莫", "琉璃", "云羽", "可可"], "2027-01-23": ["莫莫", "琉璃"]})  # 只算那一行的日子
        self.assertNotIn("2027-01-23", who(rows % "🎂🐬", crew))
        for t in ("1.2西安 『🐧🐬🐙』\n1.9郑州『🐧🐙🦈』", "1.2西安「🐧🐬🐙」\n1.9郑州【🐧🐙🦈】"):  # 🦈 是还没介绍的新人
            self.assertEqual({d: g["h"] for d, g in who(t, crew).items()}, {"2027-01-02": ["莫莫", "琉璃", "云羽"], "2027-01-09": ["莫莫", "云羽"]}, t)
            self.assertEqual({d: g.get("n") for d, g in who(t, crew).items()}, {"2027-01-02": None, "2027-01-09": 3}, t)  # 对不上是谁，人数照算
        self.assertEqual(who("1.23 郑州【🐧生诞】\n1.24 郑州【🎂🎤】", crew), {})
        got = {d[5:]: (sorted(g["h"]), g.get("n")) for d, g in who("1/9(六) 深圳\n🤍❤️💙\n1/10(日) 深圳\n❤️💙", CREW[:2]).items()}
        self.assertEqual(got, {"01-09": (["琉璃", "莫莫"], 3), "01-10": (["琉璃", "莫莫"], None)})  # 成员表上还没有的那一位：人数照写着的算
        self.assertNotIn("h", who("12月31日\n出席成员🎀✨\n演出时间:21:20~21:40", crew).get("2026-12-31", {}))

    def test_ways_of_writing_from_the_fourth_exam(self):
        """「行动编队∞」、去别的团飞行的、只写了「平行特典」、团名连着「特典衣装」、写在一句话里的地点。"""
        got = who("行动时间:2026/12/27\n行动编队∞莫莫Momo|琉璃Ruri|✈️某某Eri(@某某Eri )\n行动时段:16:10-16:40")["2026-12-27"]
        self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃"], ["某某Eri"]))
        text = "『12.27 in 上海 某某日』\n🌟出席成员:莫莫(将作为飞行嘉宾出席乙团)\n🌟本场演出为平行特典,请注意演出及特典时间\n————✈️以下为成员飞行行程✈️————"
        got = who(text)["2026-12-27"]
        self.assertEqual((got["h"], got.get("g"), got.get("p")), (["莫莫"], None, None))
        self.assertEqual(stands(text, AT, ["甲团"], {})["2026-12-27"], [[None, None, "平", "", None]])
        self.assertEqual(who("12.27\n出席成员:❤️💙\n🎀JOYFUL特典衣装:黄色主题私服💛")["2026-12-27"]["w"], "黄色主题私服")
        self.assertEqual([(g["h"], g.get("g")) for g in who("12.27\n出席成员:❤️💙 🥕(飞行)\n4.飞行嘉宾@小治_乙团 12月27日跟随甲团特典").values()], [(["莫莫", "琉璃"], ["小治_乙团"])])
        on = lambda t: [x[:4] for x in stands(t, dt.datetime(2026, 12, 27, 12), ["甲团"], {})["2026-12-27"]]
        self.assertEqual(on("由于时间限制,本日特典更改为平特➕终特,平特时间2000-2100,地点为二楼走廊,终特时间2140-2300,地点为场内,敬请谅解"), [[1200, 1260, "平", "二楼走廊"], [1300, 1380, "终", "场内"]])
        self.assertEqual(on("12.27\n[LIVE]12:30-12:50\n[特典会]13:10-15:40(仅平特,B区)"), [[790, 940, "平", "B区"]])
        self.assertEqual(on("今日特典时间为17:30-19:30,位置为图中的H"), [[1050, 1170, "", "H"]])
        self.assertEqual(on("alpha特典会开始啦 地点位于四个朋友旁边")[0][3], "四个朋友旁边")
        self.assertEqual(on("甲团\n今日前特开始啦\n在六号馆里噢!"), [[None, None, "前", "六号馆"]])
        self.assertEqual(on("甲团特典场地指引\n某某新所5号楼2楼(电梯和楼梯上来后)右手边玻璃门进,左手边第一间。"), [[None, None, "", "某某新所5号楼2楼"]])
        self.assertEqual(on("今日特典场地指引,进门左手边哦🩵"), [[None, None, "", "进门左手边"]])
        self.assertEqual(on("队列先停一停哦,零点再来见面叭!今日特典场地指引,进门左手边哦🩵"), [[None, None, "", "进门左手边"]])
        self.assertEqual(on("今日平特已开始 在场外A区~"), [[None, None, "平", "场外A区"]])
        self.assertEqual(on("平特开始啦~位置入口左手边甲团"), [[None, None, "平", "入口左手边"]])
        self.assertEqual(on("甲团特典会开始啦 地点位于某某里五楼四个朋友隔壁"), [[None, None, "", "某某里五楼四个朋友隔壁"]])
        self.assertEqual(on("平特开始啦!位置稍后公布"), [[None, None, "平", ""]])
        self.assertEqual(on("今日前特开始,位置:某某舞台正对面"), [[None, None, "前", "某某舞台正对面"]])
        self.assertEqual(on("平特开始啦 至八点半\n今日↓\n前特 07:35 ~ 08:25\n演出 09:15\n后特 00:30"), [[1175, 1225, "前", ""], [1470, None, "终", ""]])  # 晚上，按十二小时写的
        self.assertEqual(on("演出时间:10:30-10:45\n特典时间:11:00-11:50"), [[660, 710, "", ""]])
        for t, spot in (("甲团今日特典会开始啦!😇\n在门口b桌噢 *̥(∗)*̥", "门口B桌"), ("特典会开始啦!!某某场A桌哟~(进门第一桌~)", "某某场A桌"), ("今日特典会开始啦 来某某大厅见我们吧~", "某某大厅"),
                        ("甲团特典会开始啦,在某八场门口,欢迎大家", "某八场门口"), ("今日特典已开始\n位于舞台后方平行特典区", "舞台后方"), ("甲团特典会开始啦\n📷特典信息:某某空间5F B桌", "某某空间5F B桌"),
                        ("现在在场外进行平特哦", "场外"), ("今天在平行特典G桌!来和我们见面吧", "G桌"), ("甲团前特开始啦,在某某世界,外部走廊J摊位", "外部走廊J摊位"), ("在此处平特!", ""), ("今日平特开始啦,位置见下图", ""),
                        ("@莫莫_甲团 因工作原因在检票口平特40分钟左右", "")):  # 当天的短通知，说法不拘
            self.assertEqual({x[3] for x in stands(t, dt.datetime(2026, 12, 27, 18), ["甲团"], {}).get("2026-12-27", [["", "", "", ""]])}, {spot}, t)
        self.assertEqual(on("今日特典位置:特典F桌\n特典时间:21:00-23:00\n若要使用超出规定特典时间的券数需要到摊位报备加班\n23:45-00:05为场内跨年sp时间 特典暂停\n于00:10后继续特典\n(仅限报备)"), [[1260, 1380, "", "F桌"]])
        self.assertEqual(on("【12.27日跨年场特典时间通知】\n因甲团次日远征,12 月 27 日晚特典时间安排为前特:\n活动时间:20:00—22:30\n🕥 22:00 截队列"), [[1200, 1350, "前", ""]])
        self.assertEqual(on("特典信息来啦\n时间:21:00—22:20\n地点:某六场D区"), [[1260, 1340, "", "某六场D区"]])
        self.assertEqual(on("🪭1227 某8场🪭\n时间:13:00-14:30\n场地:平特D"), [[780, 870, "平", "D"]])
        self.assertEqual(on("今天终特地点为:\n某某南路286号德某会馆4F会议室\n时间:15:30-17:00\n有找不到的可以私信官博哦。"), [[930, 1020, "终", "德某会馆4F会议室"]])
        self.assertEqual(stands("周日特典时间:\n15:40-17:10\n\n周日特典位置:\n某某路823号又又中心B1某某馆D桌", dt.datetime(2026, 12, 25, 20), ["甲团"], {}), {"2026-12-27": [[940, 1030, "", "又又中心B1某某馆D桌", None]]})
        for t in ("由于身体原因@莫莫_甲团 今日演出结束后不参加特典,祝莫莫早日康复", "成员@莫莫_甲团 因个人行程冲突,今日将仅参与舞台演出环节,不参加演出后的特典会,请大家注意。",
                  "今日莫莫仅参与舞台演出,不参与特典会", "12.27\n出席成员:❤️💙🩷💛\n(莫莫不参与甲团特典会)"):
            self.assertEqual(seats(t, dt.datetime(2026, 12, 27, 20), CREW, ["甲团"])["2026-12-27"]["else"], {"1": ""}, t)
        self.assertEqual(seats("12.27\n参与成员:❤️💛(琉璃和云羽不参与甲团特典会,仅参与团切环节)", dt.datetime(2026, 12, 27, 20), CREW, ["甲团"])["2026-12-27"]["else"], {"2": "~团切", "3": "~团切"})
        self.assertNotIn("else", seats("12.27\n出席成员:❤️💛(琉璃不参与乙团特典会)", dt.datetime(2026, 12, 27, 20), CREW, ["甲团"])["2026-12-27"])
        for t in ("因个人行程原因@莫莫_甲团 不参与平特,仅终特~", "@莫莫_甲团 今日不参与平特"):  # 临时通知，没写哪天
            self.assertEqual((seats(t, dt.datetime(2026, 12, 27, 20), CREW, ["甲团"])["2026-12-27"]["else"], stands(_group_only(t, CREW), dt.datetime(2026, 12, 27, 20), ["甲团"], {})), ({"1": "~终特"}, {}), t)
        for day in ("1227", "12.27"):
            self.assertEqual(on(f"甲团{day}特典\n2000 - 2200\n平特场外C桌\n2000 - 2100限使用2枚特典券"), [[1200, 1320, "平", "场外C桌"]])
        self.assertEqual(on("12.27\n特典时间|17:00-20:00\n特典地点|地下一层B128号(某某棋牌)2号桌"), [[1020, 1200, "", "地下一层B128号2号桌"]])

    def test_two_pictures_of_the_same_animal(self):
        """成员表上是「🐇」，名单上写「🐰」：同一位；两种都有人用的，各是各的。"""
        crew = [{**m, "s": s} for m, s in zip(CREW, ("🐇", "🐧", "🐬", "🐢"))]
        self.assertEqual(who("12.27\n出演成员:🐧🐢🐰🐬", crew)["2026-12-27"]["h"], ["琉璃", "可可", "莫莫", "云羽"])
        crew = [{**m, "s": s} for m, s in zip(CREW, ("🐇", "🐰", "🐬", "🐢"))]
        self.assertEqual(who("12.27\n出演成员:🐰🐢🐬", crew)["2026-12-27"]["h"], ["琉璃", "可可", "云羽"])

    def test_when_the_queue_closes(self):
        """「19:20-21:20,21:05截队列」：那是不再排队的钟点，不是另一段特典；「图示 R 区域」就是 R 区。"""
        on = lambda t: stands(t, dt.datetime(2026, 12, 31, 19, 10), ["甲团"], {}).get("2026-12-31")
        self.assertEqual(on("今日特典位置:剧场门口A桌\n时间:19:20-21:20,21:05截队列"), [[1160, 1280, "", "剧场门口A桌", None]])
        for more in ("【21:30截队列】", "(21:10截队列哦!)", ",21:30队列截止"):
            self.assertEqual(on(f"12.31\n特典时间:20:00-21:40{more}\n演出时间:19:00-19:20"), [[1200, 1300, "", "", 1140]], more)
        self.assertEqual(on("特典在图示 R 区域哟"), [[None, None, "", "R 区", None]])

    def test_beside_the_stage(self):
        """「终特16:00开始 (B1舞台附近)」「16:00-17:00(舞台旁)」：括号里说的是特典在哪，不是上台时间。"""
        at = lambda t: stands(f"12.31\n演出时间:15:00-15:20\n特典时间:{t}", AT)["2026-12-31"]
        self.assertEqual(at("演出完后终特16:00开始 (B1舞台附近)"), [[960, None, "终", "B1舞台附近", 900]])
        self.assertEqual(at("16:00-17:00(舞台附近)"), [[960, 1020, "", "舞台附近", 900]])
        self.assertEqual(at("终特16:00开始(场外C区)"), [[960, None, "终", "场外C区", 900]])
        self.assertEqual(at("16:00-17:00(B1中庭)"), [[960, 1020, "", "B1中庭", 900]])

    def test_a_list_without_the_word_attendance(self):
        """没写「出席成员」的几种：日期那一行写着「全员」、名字后面写来哪几号、特典时间后面排着小心心、「初舞台⭐」下面一行一位、自家的叫法。"""
        got = who("🌟12.31 全员 某某周年祭\n【上台】21:55-22:10\n🌟1.1 全员 ⚠️ 不参与特调活动\n【上台】16:40-17:00")
        self.assertEqual({d: len(g["h"]) for d, g in got.items()}, {"2026-12-31": 4, "2027-01-01": 4})
        self.assertNotIn("2026-12-31", who("12.31 全员宿题开售\n演出时间:12:00-12:20"))
        t = "本周预告\n🎞️@莫莫Momo_甲团Alpha ❤️\n🎞️@琉璃Ruri_甲团Alpha 💙(31.1)\n🎞️@云羽Kumoha_甲团Alpha 🩷(2)\n\n12.31 某某祭\n演出时间:21:25-21:40\n\n1.1 某某祭\n演出时间:13:45-14:05\n\n1.2 某某祭\n演出时间:15:10-15:30"
        self.assertEqual({d: g["h"] for d, g in who(t).items()}, {"2026-12-31": ["莫莫", "琉璃"], "2027-01-01": ["莫莫", "琉璃"], "2027-01-02": ["莫莫", "云羽"]})
        self.assertEqual(who(t.replace("(31.1)", "(31.7)")).get("2026-12-31", {}).get("h"), None)  # 对不上哪一天的号数，就不是这个意思
        self.assertEqual(who("特典会开始啦~\n特:13:00-14:30 ❥❤️💙\n电:14:00-14:30")["2026-12-25"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("12.31 初舞台!\n初舞台⭐\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n甲团全员期待与你见面哦\n关注@甲团Alpha 抽偶活基金")["2026-12-31"], {"h": ["莫莫", "琉璃"]})
        self.assertEqual(who("时间:12月31日 16:45\n连接航线:❤️莫💙琉\n装备:红/圣诞主题")["2026-12-31"], {"h": ["莫莫", "琉璃"], "w": "红/圣诞主题"})
        self.assertEqual(who("上海12月31日 某某祭\n🌟【出演成员】:莫莫 琉璃\n云羽\nLive:19:00-21:30")["2026-12-31"]["h"], ["莫莫", "琉璃", "云羽"])

    def test_times_said_in_passing(self):
        """「本场终特」单独一行；「②Off会」的时间不是上台；「(详情见P3)」不是地方；没写哪天的，看电切截止到哪天。"""
        self.assertEqual(stands("【12.31】\n演出时间:14:40-15:00\n🎄本场终特", AT, ["甲团"], {}), {"2026-12-31": [[None, None, "终", "", 880]]})
        ends = {}
        stands("📍12.31\n①某某祭\n演出时间:13:50-14:10\n特典:15:40-17:10 B桌\n②Off会\n时间:18:30~20:00\n地点:某某咖啡", AT, ["甲团"], ends)
        self.assertEqual([*ends["2026-12-31"]], ["830"])
        self.assertEqual([v[3] for v in stands("12.31\n演出时间:18:35-18:50\n见面会时间:16:15-18:15;19:00-20:00(详情见P3)", AT, ["甲团"], {})["2026-12-31"]], ["", ""])
        t = "电切预约开启\n演出时间:16:30~16:45\n特典时间:19:00\n服装:雪花套\n电切截止至12月26日14:00"
        self.assertEqual(stands(t, AT, ["甲团"], {}), {"2026-12-26": [[1140, None, "", "", 990]]})
        self.assertEqual(who(t), {"2026-12-26": {"w": "雪花套"}})
        self.assertNotIn("2026-12-26", stands(t.replace("14:00", "18:00"), AT, ["甲团"], {}))  # 上台以后才截止：说不准是哪天

    def test_a_day_off_and_a_sale_are_no_shows(self):
        """「12.31」下面写着「休」：那天没有演出，前一天的名单不顺延；切奇的开售时间也不是演出。"""
        self.assertEqual([*who("12.30\n出演成员:❤️💙\n演出时间:17:30-17:45\n\n12.31\n休\n\n1.1\n\n休")], ["2026-12-30"])
        sale = "圣诞主题切奇\n本次参与成员:\n莫莫 琉璃\n⏰12.31 12:00\n❤️莫莫\n 三寸主题切90/枚,库存10\n💙琉璃\n 三寸主题切90/枚,库存10"
        self.assertEqual(who(sale), {})
        self.assertIn("2026-12-31", who(sale.replace("⏰12.31 12:00", "12.31\n演出时间:12:00-12:20")))

    def test_two_parts_under_one_day(self):
        """日期只写了一次，下面「第一场」「第二场」，或者空一行另写一段「演出时间、服装、出席成员」：各穿各的。"""
        for a, b in (("第一场\n", "第二场\n"), ("", "🎸甲团小分队\n")):
            t = f"12.31\n{a}出演成员:❤️💙\n演出时间:12:20-12:40\n服装:私服\n\n{b}出演成员:❤️💙🩷\n演出时间:17:00-17:20\n服装:幼稚园主题"
            two = seats(t, AT, CREW, ["甲团"])["2026-12-31"]["two"]
            self.assertEqual([(s, finish(g, CREW)["h"], g["wear"]) for s, g in two], [(740, ["1", "2"], "私服"), (1020, ["1", "2", "3"], "幼稚园主题")])

    def test_marks_that_say_the_theme(self):
        """「❄️主题私服」的图标就是主题；「Diamond%打歌服」的 % 是名字里的；「17:00-17:15|🪶 雪夜主题」图标后面是穿什么。"""
        worn = lambda x: who(f"12.31\n出席成员:全员\n{x}")["2026-12-31"].get("w")
        self.assertEqual([_dress(x) for x in ("「❀」的套装", "莫莫的私服")], ["❀的套装", "莫莫的私服"])  # 图标就是那一套的名字
        self.assertEqual([worn(x) for x in ("特典服装:❄️主题私服", "服装:❤️主题私服", "闪耀服装:Diamond%打歌服", "公开排练服装:特攻服", "服装:100%🎀")], ["❄️主题私服", "红色主题私服", "Diamond%打歌服", "特攻服", "100"])
        got = who("🎼 12.31 某某剧场 17:00-17:15|🪶 雪夜主题\n振翼成员:莫莫 琉璃\n\n🎼 1.1 某某剧场 14:40-15:00|🪶 黑夜主题\n振翼成员:莫莫 琉璃\n\n🎼 1.2 MAO|🪶 Cla系衣装\n振翼成员:莫莫 琉璃")
        self.assertEqual([(g["h"], g["w"]) for g in got.values()], [(["莫莫", "琉璃"], w) for w in ("雪夜主题", "黑夜主题", "Cla系")])

    def test_a_snowflake_for_the_white_one(self):
        """「❄️🌻🔮」：🌻🔮 各有主人，剩下的人里只有一位白色的，❄️ 是她；没有白色的说不准。"""
        crew = [{**her(1, "甲甲", c="黄"), "s": "🌻"}, {**her(2, "乙乙", c="紫"), "s": "🔮"}, her(3, "丙丙", c="白"), her(4, "丁丁", c="粉")]
        self.assertEqual(finish({"dots": ["❄", "🌻", "🔮"]}, crew), {"h": ["1", "2", "3"]})
        crew[2]["c"] = "绿"
        self.assertNotIn("3", finish({"dots": ["❄", "🌻", "🔮"]}, crew)["h"])

    def test_the_date_written_as_four_digits(self):
        """「1226」「1227」各占一行：是哪天，不是钟点；只有一个的说不准。"""
        text = "本周行程\n1226\n演出时间12:40-13:00\n特典时间1310-1440 物贩c区\n\n1227\n演出时间13:20-13:40\n特典时间1400-1530场外平特f"
        self.assertEqual({d: [tuple(r[:4]) for r in v] for d, v in stands(text, AT).items()}, {"2026-12-26": [(790, 880, "", "物贩C区")], "2026-12-27": [(840, 930, "平", "场外F")]})

    def test_two_days_in_one(self):
        """「周六…周日…」写在一行里，或者「日期:甲;乙」「演出时间:甲;乙」：一天一份。"""
        week = "【12.26-27】\n出席成员:❤️💙周六飞行@丁丁_乙团 周日飞行@戊戊_乙团\n时间:【周六】17:50-18:10\n【周日】16:10-16:30\n特典安排:\n周六 平特18:30开始+终特\n周日 平特17:30开始+终特(电切时间另行通知)\n服装:【周六】薄巧自搭【周日】黑白自搭"
        self.assertEqual({d: (g["h"], g["g"], g["w"]) for d, g in who(week).items()}, {"2026-12-26": (["莫莫", "琉璃"], ["丁丁_乙团"], "薄巧自搭"), "2026-12-27": (["莫莫", "琉璃"], ["戊戊_乙团"], "黑白自搭")})
        self.assertEqual({d: [(r[0], r[2], r[4]) for r in v] for d, v in stands(week, AT).items()}, {"2026-12-26": [(1110, "平", 1070), (None, "终", 1070)], "2026-12-27": [(1050, "平", 970), (None, "终", 970)]})
        both = "日期:2026.12.26;2026.12.27\n出席成员:❤️💙\n演出时间:14:00-14:20;13:20-13:40\n特典时间:14:30-16:00 G区;13:50-15:20 F区\n演出服装:day1 对抗服;day2 公式服"
        self.assertEqual({d: (g["h"], g["w"]) for d, g in who(both).items()}, {"2026-12-26": (["莫莫", "琉璃"], "对抗服"), "2026-12-27": (["莫莫", "琉璃"], "公式服")})
        self.assertEqual({d: [tuple(r) for r in v] for d, v in stands(both, AT).items()}, {"2026-12-26": [(870, 960, "", "G区", 840)], "2026-12-27": [(830, 920, "", "F区", 800)]})

    def test_who_is_asked_to_come(self):
        """「特邀成员」不是自家的；「飞行中」是账号的名字；两天共用的名单下面「飞行成员」单独一行，两天都来。"""
        self.assertEqual(who("12.31\n出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n特邀成员:\n🍊@丁丁Omoi飞行中\n🍀@戊戊_乙团")["2026-12-31"]["g"], ["丁丁Omoi", "戊戊_乙团"])
        day = lambda d, w: f"📆 {d} 📍 某某 Live House\n⭐ 当日服装:{w}\n\n━━━━━━\n\n"
        got = who(day("12月26日", "制服") + day("12月27日", "旗袍") + "⭐ 出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n\n⭐飞行成员\n🍊@丁丁Omoi飞行中\n\n⭐ 电切链接:见图")
        self.assertEqual({d: (g["h"], g["g"], g["w"]) for d, g in got.items()}, {f"2026-12-{d}": (["莫莫", "琉璃"], ["丁丁Omoi"], w) for d, w in ((26, "制服"), (27, "旗袍"))})

    def test_only_her_that_day(self):
        got = who("👑2026年12月26日\n💙琉璃个人行程:\n演出时间:21:00-21:30\n上台服装:生日T\n\n👑2026年12月27日\n出席成员:❤️💙💛")
        self.assertEqual([g["h"] for g in got.values()], [["琉璃"], ["莫莫", "琉璃", "可可"]])
        self.assertEqual(who("12.31\n出席成员:❤️💙💛(🩷因为行程原因不参加)")["2026-12-31"]["h"], ["莫莫", "琉璃", "可可"])
        self.assertEqual(who("12.31\n参与成员:莫琉可+✈️丁@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha @丁丁Omoi_乙团")["2026-12-31"], {"h": ["莫莫", "琉璃"], "g": ["丁丁Omoi_乙团"]})
        self.assertNotIn("p", who("12.31\n🔗演出:待更新\n出席成员:❤️💙")["2026-12-31"])

    def test_after_the_last_song(self):
        """「终演特典」「live结束后终特」「平终皆可」，还有写在「特典位置」里的地方。"""
        rows = lambda x: [(r[0], r[2], r[3]) for r in stands(f"12.31\n演出时间:15:00-15:20\n{x}", AT).get("2026-12-31", ())]
        for x, want in (("特典时间:终演特典", [(None, "终", "")]), ("特典时间:live结束后终特\n特典位置:后特F区", [(None, "终", "F区")]), ("特典时间|平终皆可", [(None, "平", ""), (None, "终", "")]), ("特典:16:00-17:00(C03摊位)", [(960, "", "C03摊位")]), ("特典|16:00-17:00(B3-E)", [(960, "", "B3-E")])):
            self.assertEqual(rows(x), want, x)
        ends = {}; stands("12.31\n演出时间:5:30-5:45\n特典时间:终特", AT, (), ends); self.assertEqual(ends, {"2026-12-31": {"1050": 1065}})  # 是傍晚

    def test_her_own_hours_beside_the_groups(self):
        """括号里写着她一个人的特典时间：不是整个团的；她到几点、参加哪一段照记。"""
        text = "12.31\n演出时间:17:50-18:10\n特典时间:18:40-20:10+终特(琉璃特典时间为前特16:30-17:30+平特18:40-19:30)\n出席成员:❤️💙💛"
        self.assertEqual(who(text)["2026-12-31"]["o"], {"2": "~19:30"}); self.assertEqual([(r[0], r[2]) for r in stands(_group_only(text, CREW), AT)["2026-12-31"]], [(1120, ""), (None, "终")])
        text = "12.31\n演出时间:16:00-16:20\n平行特典时间:16:30-18:00,14:00-15:00(莫莫前特)\n出席成员:❤️💙💛\n注❗️本场演出成员莫莫仅参与前特(14:00-15:00),琉璃、可可仅参与平特"
        self.assertEqual(who(text)["2026-12-31"]["o"], {"1": "~前特", "2": "~平特", "4": "~平特"}); self.assertEqual([(r[0], r[2]) for r in stands(_group_only(text, CREW), AT)["2026-12-31"]], [(990, "平")])
        self.assertEqual(who("12.31\n特典 |16:00-19:00\n*成员Ruri因个人行程原因不参与终特\n成员|❤️💙💛")["2026-12-31"]["o"], {"2": "~平特"})

    def test_all_in_one_line_with_icons(self):
        """「12月31日出席成员:@甲 |衣装💃新年|演出时间⏰20:15-20:30|特典时间🕰️平特…+后特00:20开始」：图标当冒号用。"""
        text = "12月31日(四)\n出席成员:@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha |衣装💃新年|演出时间⏰20:15-20:30|特典时间🕰️平特20:45-21:45+后特00:20开始|地点📍北京 · 某某剧场"
        self.assertEqual(who(text)["2026-12-31"], {"h": ["莫莫", "琉璃"], "w": "新年"}); self.assertEqual(stands(text, AT)["2026-12-31"], [[1245, 1305, "平", "", 1215], [1460, None, "终", "", 1215]])

    def test_only_the_outfit_for_the_meeting(self):
        for x, want in (("*特典服装为12月私服", "12月私服"), ("特典服装描述:黄色草莓Lo裙", "黄色草莓Lo裙"), ("演出&特典衣装:cosplay(详情见成员个人微博)", "cosplay")):
            self.assertEqual(who(f"12月31日 世界树\n演出时间 13:50-14:10\n{x}")["2026-12-31"]["w"], want, x)

    def test_a_name_of_their_own_for_what_they_wear(self):
        """「羽饰衣装」「补习衣装」「特典衣服」「演出服」「穿搭」：叫法不同，说的都是那天穿什么；卖的、新做的不是。"""
        worn = lambda x: who(f"12.31\n出席成员:全员\n{x}")["2026-12-31"].get("w")
        for k in ("羽饰衣装", "补习衣装", "特典衣服", "演出服", "演出服饰", "穿搭", "造型", "衣裳", "穿着", "特典服饰"):
            self.assertEqual(worn(f"{k}:礼拜日"), "礼拜日", k)
        self.assertEqual(worn("羽饰衣装:礼拜日\n演出服装:制服"), "制服")
        for k in ("新衣装", "全新衣装", "周年衣装", "预售服装", "生日衣装", "下次服装", "解锁服装"):
            self.assertIsNone(worn(f"{k}:礼拜日"), k)

    def test_a_label_without_its_colon(self):
        """「【特典衣装】X」「特典衣装 X」、另起一行的，「参与成员」一样；下面画了条横线、写别的栏目的不是衣装。"""
        for k in ("特典衣装", "演出衣装", "演出&特典衣装", "见面会衣装", "本场衣装", "祷告衣装", "主题衣装", "衣装"):
            for t in (f"【{k}】中华风", f"【{k}】:中华风", f"『{k}』 中华风", f"👗{k} 中华风", f"{k}\n中华风"):
                self.assertEqual(who(f"12.31\n出席成员:全员\n{t}")["2026-12-31"].get("w"), "中华风", t)
        self.assertEqual(who("12.31\n出席成员:全员\n特典衣装:\n1.0打歌服")["2026-12-31"].get("w"), "1.0打歌服")
        for t in ("———特典衣装 🪽 ———\n・正式成员:各自担当色衣装", "特典衣装:\n特典时间:16:00-17:00", "衣装\n12.31", "🫧见面会衣装:\n🫧出席阵容 \n💛 可可", "特典衣装\n特典地点"):
            self.assertIsNone(who(f"12.31\n出席成员:全员\n{t}")["2026-12-31"].get("w"), t)
        for k in ("参与成员", "参加成员", "本场参与成员", "上场成员", "出席成员"):
            for t in (f"【{k}】❤️💙", f"{k} ❤️💙", f"{k}\n❤️💙", f"{k}为❤️💙", f"{k}为:❤️💙"):
                if k == "上场成员" and "为" in t:
                    continue
                self.assertEqual(who(f"12.31\n{t}").get("2026-12-31", {}).get("h"), ["莫莫", "琉璃"], t)

    def test_one_dress_for_all_the_days(self):
        """一天一段都写了谁来，最后另起一段写穿什么：这几天都穿它；写在最后一天那一段里的，只说那一天。"""
        days = lambda t: {d: g.get("w") for d, g in who(t).items()}
        a, b = "12.31\n地点:甲地\n出席成员:莫莫、琉璃", "1.2\n地点:乙地\n出席成员:莫莫、琉璃"
        self.assertEqual(days(f"{a}\n\n{b}\n\n飞行嘉宾:随机刷新\n演出衣装:不良JK"), {"2026-12-31": "不良JK", "2027-01-02": "不良JK"})
        self.assertEqual(days(f"{a}\n\n{b}\n演出衣装:不良JK"), {"2026-12-31": None, "2027-01-02": "不良JK"})

    def test_their_own_name_for_the_members(self):
        """「出演UMI:🐙🐬」：自家成员的统称；「音乐沙龙出席:甲乙~一起跨年吧!服装:…」一行写完。"""
        sea = [{**m, "k": k} for m, k in zip(CREW, "🐙🐬🦞🦑")]
        for k in ("出演UMI", "出席UNE", "👥参演Members"):
            self.assertEqual(who(f"12.31\n{k}:🐙🐬🐧", sea)["2026-12-31"]["h"], ["莫莫", "琉璃"], k)
        self.assertEqual(who("12.31\n出演时间:16:00\n出演DJ:🐙🐬", sea).get("2026-12-31", {}).get("h"), None)
        for t in ("音乐沙龙出席:莫琉云~一起跨年吧🎆!服装:红色丝缎芭蕾,电切已上", "12.31 年会出席:莫琉云~一起跨年吧🎆!服装:红色丝缎芭蕾"):
            got = who(t if t[0] == "1" else f"12.31\n{t}")["2026-12-31"]
            self.assertEqual((sorted(got["h"]), got["w"]), (sorted(["莫莫", "琉璃", "云羽"]), "红色丝缎芭蕾"), t)

    def test_a_list_above_the_songs(self):
        """提前发的「阵容:@莫莫 @琉璃」下面附了歌单：上面的还是名单，歌单里谁唱哪首不算。"""
        self.assertEqual(sorted(who("12.31\n🎸 阵容:@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha\n\n🎵 SET LIST:\n第一首:💛❤️")["2026-12-31"]["h"]), ["琉璃", "莫莫"])
        for k in ("今日成员", "本场成员", "上场成员", "活动成员"):
            self.assertTrue(who(f"12.31\n{k}:全员")["2026-12-31"].get("h"), k)

    def test_guests_after_everyone(self):
        g = who("1月2日\n🪽出席成员:全员+飞行成员🪽\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩶 起子Sonic\n🤍 蛋卷Moko@某某的号\n\n演出衣装:打歌服")["2027-01-02"]
        self.assertEqual((g["h"], g["g"], g.get("p")), (["莫莫", "琉璃", "云羽", "可可"], ["起子Sonic", "某某的号"], None))

    def test_a_sleeping_face_is_a_rest_or_an_icon(self):
        self.assertEqual(parts("💜@莫莫Momo_甲团Alpha\n🩵@琉璃Ruri_甲团Alpha 💤\n💛@可可Koko_甲团Alpha 🎓"), {"琉璃Ruri_甲团Alpha": "暂休"})
        self.assertEqual(parts("💜@莫莫Momo_甲团Alpha (兼任队长)\n🩵@琉璃Ruri_甲团Alpha (休)\n💛@可可Koko_甲团Alpha (✈️)\n🩷@云羽_甲团Alpha (午休)"), {"琉璃Ruri_甲团Alpha": "暂休", "可可Koko_甲团Alpha": "飞行"})
        self.assertEqual(parts("💀@莫莫Momo_甲团Alpha🎚️\n🐍@琉璃Ruri_甲团Alpha💤\n👿@可可Koko_甲团Alpha🧿"), {})
        self.assertEqual([r[0] for r in enrolled("成员微博\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha\n💛@可可Koko_甲团Alpha 🎓", {"甲团alpha"})], ["莫莫Momo_甲团Alpha", "琉璃Ruri_甲团Alpha", "云羽Kumoha_甲团Alpha"])

    def test_the_colour_of_one_introduced(self):
        self.assertEqual(introduced("甲团 成员公开\n@莫莫Momo_甲团Alpha\n💜カラー:菖蒲色"), ("莫莫Momo_甲团Alpha", "紫", ""))
        self.assertEqual(introduced("新成员公开\n@莫莫Momo_甲团Alpha\n颜色:金"), ("莫莫Momo_甲团Alpha", "金", ""))
        self.assertEqual(introduced("【矯 正 對 象 檔 案 解 禁】\n(3/6)“某某的幸福”\nCode Name:曇/Éphémère\n【@曇Ephemere_甲团 】\nDate of Birth: 06.14"), ("曇Ephemere_甲团", "", ""))
        self.assertIsNone(introduced("【活动 解 禁】\n(3/6)\n出演:@某某_甲团"))
        self.assertEqual(introduced("甲团 成员解禁…\n 🩷🩷粉色担当🩷🩷\n ···@小光-乙团 ···\n12.19-12.20·来见面吧!\n···💛🩷🤍···"), ("小光-乙团", "粉", ""))
        self.assertEqual(introduced("甲团 兼任小队长解禁…\n 💛💛黄色担当💛💛\n ···@小桃-乙团 ···"), ("小桃-乙团", "黄", "兼任"))

    def test_two_spans_pressed_into_one_line(self):
        """转发时几行压成了一行：「平特位置: 13:20-16:00在某某门外 16:00-18:00某某馆1楼」，一段一段各在各的地方；没写在哪的照旧。"""
        read = lambda text: stands(text, dt.datetime(2026, 12, 25, 12, 4), ["甲团Alpha"]).get("2026-12-25")
        two = [[800, 960, "平", "空格现场门外", None], [960, 1080, "平", "某某城B馆-1楼共享空间", None]]
        self.assertEqual(read("今日平特位置: 13:20-16:00在空格现场门外 16:00-18:00某某城B馆-1楼共享空间 具体位置如p6p7。"), two)
        self.assertEqual(read("今日平特位置:\n13:20-16:00在空格现场门外\n16:00-18:00某某城B馆-1楼共享空间\n具体位置如p6p7。"), two)
        self.assertEqual(read("平特时间:13:20-16:00场外A区 16:00-18:00场外B区"), [[800, 960, "平", "场外A区", None], [960, 1080, "平", "场外B区", None]])
        self.assertEqual(read("特典时间:14:50-16:00(平特) 16:15-17:15(后特)"), [[890, 960, "平", "", None], [975, 1035, "终", "", None]])

    def test_a_hall_in_brackets_and_what_follows(self):
        """「某某House(二号馆)休闲厅」：是二号馆的休闲厅；「某某Live(某某店)二楼走廊」：店名不用写。"""
        read = lambda text: [v[3] for v in stands(text, dt.datetime(2026, 12, 25, 12, 4), ["甲团Alpha"]).get("2026-12-25", [])]
        for text, want in (("📢今日特典位置:\nAlphaHouse(二号馆)休闲厅\n甲团Alpha", "二号馆休闲厅"), ("特典地点:AlphaHouse(二号馆)休闲厅", "二号馆休闲厅"), ("特典位置:Alpha(一号馆)", "一号馆"), ("⚠️今日特典位置AlphaHouse(二号馆)休闲厅", "二号馆休闲厅"), ("特典位置:某某Live(某某仓店)二楼走廊", "二楼走廊")):
            self.assertEqual(read(text), [want], text)

    def test_the_credits_under_the_one_introduced(self):
        """「髮色設計:@某某」「美工:@某某」是谁做的图；「擔當色:綠色」照认。"""
        text = "甲团 新体制视觉公开\n@小梦Imu_甲团\n💚名前:小梦imu\n💚身份:某某之靈\n🦋擔當色:綠色\n\n髮色設計:@某某理发师\n美工:@某某_works\n🧱+關+評 抽2人"
        self.assertEqual((introduced(text), stage_name(text)), (("小梦Imu_甲团", "绿", ""), "小梦imu"))
        self.assertIsNone(introduced("甲团 新体制视觉公开\n@小梦Imu_甲团 @小光Hikari_甲团\n擔當色:綠色"))

    def test_one_heart_before_the_one_introduced(self):
        """「新成员披露 / ❤️@某某_甲团」：整条只有一颗心，就画在她名字前面；几颗心的、活动公告里的不算。"""
        self.assertEqual(introduced("🫧･.｡\n₊ ⊹ 新成员披露₊ ⊹\n ꒰ 天使 ⊹ ꒱ \n ❤️@甲团_莫莫Momo \n🧱➕评 抽一张特典券"), ("甲团_莫莫Momo", "红", ""))
        self.assertEqual(introduced("新视觉公开\n一会儿去吃小蛋糕吧\n💛@甲团_可可Koko"), ("甲团_可可Koko", "黄", ""))
        self.assertIsNone(introduced("新成员披露\n❤️@甲团_莫莫Momo\n大家多多支持💙"))
        self.assertEqual(introduced("【转关抽一张特典券】\n✟°💜✟°\n╲member three╲\n\n莫莫Momo@莫莫Momo-甲团Alpha \ncolor:💜\n诞:11.06"), ("莫莫Momo-甲团Alpha", "紫", ""))
        self.assertIsNone(introduced("新视觉公开\n谢谢老师❤️@某某摄影 拍的照片"))

    def test_a_time_is_not_a_day(self):
        self.assertEqual(list(who("时间:12.26\n演出:19:30~19:50\n出席:全员")), ["2026-12-26"])

    def test_a_post_written_on_one_line(self):
        """一行写到底：「出席」到下一个小图标为止，后面的特典时间、福利不是成员。"""
        got = who("1.3 上海 出席:❤️💙🩷💛 🎤演出时间:17:30-17:50 🎀特典时间:终特20:50-22:50 初披福利🪭首次购买任意特典券送手合券*1")["2027-01-03"]
        self.assertEqual({k: v for k, v in got.items() if k in "hpgq"}, {"h": ["莫莫", "琉璃", "云羽", "可可"]})

    def test_a_heading_without_a_colon(self):
        """「【出席成员】甲、乙」没有冒号；「⌖ 出演成员」下一行才写爱心。"""
        self.assertEqual(who("12.27 某某祭\n【演出时间】18:40-19:00\n【出席成员】莫莫、Ruri、云羽")["2026-12-27"]["h"], ["莫莫", "琉璃", "云羽"])
        self.assertEqual(who("12.27 某某祭\n⌖ 出演成员\n❤️💙💛\n⌖ 演出时间\n18:40-19:00")["2026-12-27"]["h"], ["莫莫", "琉璃", "可可"])

    def test_lines_that_are_not_about_members(self):
        """「出席衣装」是服装，「演出阵容」下面是团名，「演出:网页链接」是链接。"""
        self.assertEqual(who("12.27 某某祭\n出席成员:❤️💙\n出席衣装:🎄Christmas🎄")["2026-12-27"], {"h": ["莫莫", "琉璃"], "w": "Christmas"})
        self.assertEqual(who("12.27 某某祭\n🔴演出阵容:\n@别的团Official\n@另一团"), {})
        self.assertEqual(who("12.27 某某祭\n🔗演出:网页链接\n出席成员:❤️💙")["2026-12-27"], {"h": ["莫莫", "琉璃"]})

    def test_a_trainee_without_a_name(self):
        """「❤️💛+研修生」：「研修生」是身份，不是谁的名字。"""
        self.assertEqual(who("12月27日\n参演人员: ❤️💛+研修生\n表演时间:14:00")["2026-12-27"], {"h": ["莫莫", "可可"]})

    def test_flying_members_one_to_a_line(self):
        got = who("12.27 某某祭\n出席成员:❤️💙\n飞行成员:@乙团_茶冻chachari\n@丙团_我是糖糖\n演出时间:18:00-18:20")["2026-12-27"]
        self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃"], ["乙团_茶冻chachari", "丙团_我是糖糖"]))

    def test_the_days_something_is_on_sale(self):
        """「预售时间:12.10-12.20」「圣诞宿题预约12.18~12.25」：卖东西的起止，不是演出日。"""
        for text in ("预售时间:12.10-12.27\n参与成员:❤️💙💛", "圣诞宿题预约12.18~12.27\n❤️莫莫 3寸宿题限20张\n💙琉璃 3寸宿题限30张"):
            self.assertEqual(who(text), {}, text)
        self.assertEqual(who("12.27 预售已开启\n出席成员:❤️💙")["2026-12-27"]["h"], ["莫莫", "琉璃"])

    def test_a_plane_before_a_city(self):
        """「✈12.27北京」说的是去哪座城市，不是哪位飞行嘉宾。"""
        self.assertEqual(who("近期行程\n✈️12.27北京\n✈️12.30上海"), {})
        self.assertEqual(who("12.27 某某祭\n出席成员:❤️\n✈️小夜")["2026-12-27"]["g"], ["小夜"])

    def test_a_poster_for_two_days(self):
        """两天的海报，第一天正在特典时转的：说的是第一天；到了第二天再看到也一样。"""
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None, has=lambda u: True), Path("nowhere")); cast.keep("7", CREW)
        cast.soon = {"7": {"names": ["甲团Alpha"], "days": ["2026-12-27"], "near": True, "at": "2026-12-27"}}
        say = lambda t: {"uid": "99", "author": "某主办", "text": "某某Fes\nDAY1 2026.12.26 开演16:00\nDAY2 2026.12.27 开演16:00", "url": "https://weibo.com/99/p", "at": AT.replace(day=20),
                         "said": {"uid": "7", "author": "甲团Alpha_Official", "at": AT.replace(day=26, hour=19), "url": "https://weibo.com/7/r", "text": t}}
        now_ = say("甲团Alpha特典开始,特典区域在检票入口处\n📸平行特典时间:19:30~21:00")
        self.assertIsNone(cast._echo(now_, "7"))  # 没记过她们第一天也演：不能算到第二天去
        self.assertEqual(cast._echo(say("特典开始预约!\n📸特典时间:1.1的事情之后说\n12.27 特典时间:19:30~21:00"), "7")["text"][:6], "特典开始预约")
        cast.store.meta("stand:7", json.dumps({"2026-12-26": {"at": "2026-12-25T00:00:00", "v": [[1170, 1260, "平", "", 1120]], "k": "k"}}))
        self.assertEqual(cast._echo(now_, "7")["text"].split("\n")[0], "12月26日")
        self.assertIsNone(cast._echo(say("特典时间:19:30~21:00"), "7"))  # 说的是哪一天，看不出来
        plan = {"at": "2026-12-25T00:00:00", "v": [[1160, 1280, "平", "", 1080]]}
        cast.store.meta("stand:7", json.dumps({"2026-12-26": {**plan, "k": "k"}, "2026-12-27": {"at": "2026-12-26T19:00:00", "v": [[1170, 1260, "平", "检票口", 1080]], "k": "https://weibo.com/7/r", "more": {"k": plan}}}))
        cast._echo(now_, "7")  # 以前把它算到了第二天：换回行程帖里写的时间
        self.assertEqual(cast._load("stand:7")["2026-12-27"], {**plan, "k": "k"})
        cut = {**now_, "text": "某某Fes\n参演团体\n甲团Alpha / 乙团 ...全文"}  # 长帖没展开，看不到两天的日子
        self.assertEqual(cast._echo(cut, "7")["text"].split("\n")[0], "12月26日")

    def test_a_show_named_after_a_fraction(self):
        """演出名「1/24の人生」不是 1 月 24 日；转发时没写日期的，也不能套到那天去，以前套错了的重听时拿掉。"""
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None, has=lambda u: True), Path("nowhere")); cast.keep("7", CREW)
        cast.soon = {"7": {"names": ["甲团Alpha"], "days": ["2027-01-24"], "near": True, "at": "2027-01-24"}}
        p = {"uid": "99", "author": "某主办", "text": "【1/24の人生-某某生诞祭】\n2026.12.18(五)|OPEN 20:15\n2026.12.19(六)|OPEN 14:15", "url": "https://weibo.com/99/p", "at": AT.replace(day=16),
             "said": {"uid": "7", "author": "甲团Alpha_Official", "at": AT.replace(day=16), "url": "https://weibo.com/7/r", "text": "周六的活动在这里哦!出席:全员。衣装:打歌服"}}
        right = {"all": 1, "t": "2026-12-20T00:00:00", "k": "https://weibo.com/7/other"}
        cast.store.meta("seat:7", json.dumps({"2027-01-24": {"all": 1, "t": "2026-12-16T20:00:00", "k": "https://weibo.com/7/r"}, "2027-01-30": right}))
        self.assertIsNone(cast._echo(p, "7"))
        self.assertEqual(cast._load("seat:7"), {"2027-01-30": right})
        self.assertEqual(who("『1/24の人生-KAGAYAKI生诞祭』\n成员:❤️💙\n衣着:公式服2.0"), {})

    def test_one_more_colour_than_we_know(self):
        """「🤍💚🧡」：认识的两位都在，绿色的还没找到账号；两位照样算出席。多出好几种颜色的是花边。"""
        crew = [her(1, "莫莫", c="白"), her(2, "可可", c="橙")]
        for t in ("1/9(六) 深圳???\n🤍💚🧡\n1/10(日) 深圳\n🤍🧡", "1.9深圳 🤍💚🧡\n1.10深圳 🤍🧡"):
            self.assertEqual({d: g["h"] for d, g in who(t, crew).items()}, {"2027-01-09": ["莫莫", "可可"], "2027-01-10": ["莫莫", "可可"]}, t)
        self.assertEqual(who("1/9(六) 深圳\n❤️💛💚🤍🧡\n1/10(日) 深圳", crew), {})

    def test_the_same_people_twice(self):
        """「🩷💛❤️×🦭🐕🐈」：同样三位，按颜色、按扮相各写了一遍，不是六位。"""
        crew = [*CREW, her(5, "小五", c="紫")]
        self.assertEqual(who("12.27 某某祭\n出席成员:❤️🩷💛×🦭🐕🐈", crew)["2026-12-27"]["h"], ["莫莫", "云羽", "可可"])

    def test_absent_on_days_joined_by_slashes(self):
        """「缺席27/30/31/1.2的演出」：前面几个只写了几号，四天都不来。"""
        self.assertEqual({d: x.get("x") for d, x in who("@莫莫Momo_甲团Alpha 由于个人安排(缺席27/30/31/1.2的演出)").items()}, dict.fromkeys(("2026-12-27", "2026-12-30", "2026-12-31", "2027-01-02"), ["莫莫"]))

    def test_one_list_for_every_day(self):
        """几天的行程只写了一份名单，写在最前面或者最后面：每一天都是她们。各天有各天名单的，各算各的。"""
        days = "🗓12月26日\n某某嘉年华\n📍上海\n👗服装:公式服\n\n🗓12月27日\n某某年会\n📍杭州\n👗服装:红格子"
        for text in (f"本周末日程一览\n😇出席:莫莫、琉璃\n\n{days}", f"本周末日程一览\n{days}\n\n🎭出演成员:@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha"):
            self.assertEqual({d: x["h"] for d, x in who(text).items()}, dict.fromkeys(("2026-12-26", "2026-12-27"), ["莫莫", "琉璃"]), text)
        self.assertEqual({d: x["h"] for d, x in who("🗓12月26日\n出席:莫莫、琉璃\n🗓12月27日\n出席:云羽").items()}, {"2026-12-26": ["莫莫", "琉璃"], "2026-12-27": ["云羽"]})

    def test_everyone_on_the_next_line(self):
        self.assertEqual(who("2026年12月30日\n出席成员:\n🍬全员💕\n演出时间:18:00")["2026-12-30"], {"h": ["莫莫", "琉璃", "云羽", "可可"]})

    def test_the_nearest_blue(self):
        """团里没有蓝色、只有一位水色：名单上的 💙 就是她。两种都有的，各是各的。"""
        crew = [her(1, "莫莫", c="红"), her(2, "玖九", c="水"), her(3, "云羽", c="粉"), her(4, "可可", c="黄"), her(5, "小五", c="紫")]
        self.assertEqual(set(who("12.27 某某祭\n出席成员:❤️💙🩷", crew)["2026-12-27"]["h"]), {"莫莫", "玖九", "云羽"})
        self.assertEqual(who("12.27 某某祭\n出席成员:❤️💙", [*crew, her(6, "琉璃", c="蓝")])["2026-12-27"]["h"], ["莫莫", "琉璃"])

    def names(self, text, crew=CREW, day="2026-12-27"):
        return {k: sorted(v, key=[m["n"] for m in crew].index) if k in "hxq" else v for k, v in who(text, crew).get(day, {}).items()}

    def test_more_ways_the_photos_are_told(self):
        """终演后特典、平特加终特、开卖时间、线下不设物贩：各家写特典的说法。"""
        got = lambda t: stands("12.31\n" + t, AT, (), {}).get("2026-12-31")
        for text, want in (
                ("演出时间:20:10-20:25\n终演特典时间:20:40开始,队列截止时间以现场通知为准", [[1240, None, "终", "", 1210]]),
                ("演出时间:12:00-12:20\n特典时间:平特+终特 12:40后", [[760, None, "平", "", 720], [None, None, "终", "", 720]]),
                ("演出时间:12:00-12:20\n特典时间:终特15:40~\n物贩时间:15:20~", [[940, None, "终", "", 720]]),
                ("演出时间:12:00-12:20\n物贩时间:15:20~\n特典时间:终特15:40~", [[940, None, "终", "", 720]]),
                ("【上台】14:45-15:00\n【特典时间】全场演出结束后开始特典", [[None, None, "终", "", 885]]),
                ("时间:12:55(演出)+(平特+终特)", [[None, None, "平", "", 775], [None, None, "终", "", 775]])):
            self.assertEqual(got(text), want, text)
        self.assertEqual([x[2] for x in got("演出时间:19:30-19:50\n物贩信息:活动当日仅开放线上留切,线下不设物贩")], ["无"])

    def test_two_days_told_by_the_number_only(self):
        """「本周活动」下面「30日」「31日」各占一行。"""
        text = "本周活动\n30日\n某某祭 vol.1\n演出时间17:40-18:00\n特典时间1820-1950 场外c\n\n31日\n某某祭 vol.2\n演出时间20:25-20:45\n特典时间2100-2200"
        got = stands(text, AT, (), {})
        self.assertEqual({d: [x[:2] for x in v] for d, v in got.items()}, {"2026-12-30": [[1100, 1190]], "2026-12-31": [[1260, 1320]]})

    def test_more_ways_the_names_are_told(self):
        """「12.27 全员 场名」「全员+可可」；名单折到下一行；到几点为止；请来的那位不特典；扮的是谁。"""
        self.assertEqual(self.names("本周安排\n12.26 全员+小满 某某计划 vol.3\n【上台】14:45-15:00\n12.27 全员 某某序曲 X 2026琉璃生日sp\n【上台】14:00-14:20")["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertEqual(self.names("12.27\n出席成员:莫莫 琉璃\n云羽 可可\n演出时间:14:00-14:20")["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertEqual(self.names("12.27\n出席成员:❤️💙💗\n演出时间:16:20-16:40\n特典时间:17:00-22:00\n*成员莫莫因行程原因19:40结束终特")["o"], {"1": "~19:40"})
        self.assertEqual(self.names("12.27\n出席成员:❤️💙💗\n平行特典时间:12:10-14:10\n注:两日均仅有平特,无终特环节,12.27成员琉璃在甲团的平特时间截止13:00")["o"], {"2": "~13:00"})
        got = self.names("12.27\n参演成员:\n@莫莫Momo_甲团\n@琉璃Ruri_甲团\n@小满Mio_乙团\n(小满因个人行程冲突不参与27日特典)")
        self.assertEqual((got["g"], got["u"]), (["小满Mio_乙团"], ["小满Mio_乙团"]))
        got = self.names("12.27\n出席成员:\n❤️@莫莫Momo_甲团 ------帕恰狗\n💙@琉璃Ruri_甲团 --酷洛米\n特邀成员:\n🌸@小满Mio_乙团 ------甜点兔")
        self.assertEqual((got["h"], got.get("p"), got["g"]), (["莫莫", "琉璃"], None, ["小满Mio_乙团"]))
        self.assertEqual(self.names("12.27\n出席成员:❤️💙\n演出衣装:本番为公式服,莫莫sp环节为成员私服,莫莫为sp服装")["w"][:3], "公式服")

    def test_the_deadline_tells_the_day(self):
        """全文只有「截止时间:12.27.14:00」带日期，上台在它后面：就是那一天。"""
        self.assertEqual(self.names("电切预约开启\n演出成员:❤️💙\n截止时间:12.27.14:00\n演出时间:15:55~16:15\n特典会时间:18:30~21:00")["h"], ["莫莫", "琉璃"])

    def test_until_when_the_photos_go_on(self):
        """「20:15开始—最晚21:00」「下台后特典-17:00」：后面写的都是几点结束；「畅饮活动」是这一场的特典。"""
        got = lambda t: stands("12.31\n" + t, AT, (), {}).get("2026-12-31")
        self.assertEqual(got("演出时间:19:20-20:00\n特典时间:20:15开始—最晚21:00"), [[1215, 1260, "", "", 1160]])
        for t in ("+终特至21:30", "+终特到21:30", "+终特(最晚21:30)", "\n终特至21:30"):
            self.assertEqual(got(f"演出时间:16:50-17:10\n特典时间:平特17:20-18:50{t}"), [[1040, 1130, "平", "", 1010], [None, 1290, "终", "", 1010]], t)
        for t in ("稍后更新", "另行通知", "待定"):
            self.assertEqual(got(f"演出时间:16:50-17:10\n平特时间:无\n终特时间:{t}"), [[None, None, "终", "", 1010]], t)
        self.assertEqual(got("【演出时间】11:00-11:30\n【特典时间】下台后特典-17:00\n【特典地点】以现场为准"), [[690, 1020, "", "", 660]])
        self.assertEqual(got("演出时间:11:00-11:30\n特典时间:下台后至17:00"), [[690, 1020, "", "", 660]])
        self.assertEqual(got("登台时间:20:15-20:30\n特典时间:20:45-22:00\n00:00-00:30\n\n本场福利"), [[1245, 1320, "", "", 1215], [1440, 1470, "", "", 1215]])  # 第二段另起一行
        self.assertEqual(got("演出时间:20:15-20:30\n特典时间:20:45-22:00\n22:10-22:30 乙团"), [[1245, 1320, "", "", 1215]])
        self.assertEqual(got("⏰ 演出时间:15:25~15:50\n👗 演出衣装:私服\n⏰ 畅饮活动:17:40~19:40"), [[1060, 1180, "", "", 925]])
        self.assertEqual(got("演出时间:15:25~15:50\n特典时间:16:10-17:30\n畅饮时间:17:40~19:40"), [[970, 1050, "", "", 925]])  # 特典另外写了几点

    def test_the_first_day_is_not_january(self):
        """「【Day1 · 12.31】」是 12 月 31 日，不是 1 月 12 日。"""
        got = who("出席成员:莫莫、琉璃\n【Day1 · 12.31】\n👗 红色系\n📍TBA\n\n【Day2 · 01.01】\n👗 西装制服\n📍TBA")
        self.assertEqual({d: g.get("w") for d, g in got.items()}, {"2026-12-31": "红色系", "2027-01-01": "西装制服"})

    def test_her_photos_are_with_another_group(self):
        """「终演后特典:🩵❤️💚(莫莫特典跟随乙团)」：她上台，特典在乙团那边。"""
        for line in ("终演后特典:❤️💙💛(莫莫特典跟随乙团)", "终演后特典:❤️💙💛(莫莫特典会跟着@乙团一起)"):
            g = self.names(f"12.27 某某剧场\n演出时间:22:15-22:35\n出席成员:❤️💙🩷💛\n{line}")
            self.assertEqual((g.get("h"), g.get("o")), (ALL, {"1": "乙团"}), line)
        self.assertNotIn("o", self.names("12.27 某某剧场\n出席成员:❤️💙🩷💛\n无签特典券须跟随通用特典券同时使用,每人一张"))

    def test_the_mirror_is_what_they_wear(self):
        """「🪞祷告衣装:红色主题」「🪞小羊恶魔」：她们把特典叫「祷告」，镜子那一行是穿什么。"""
        self.assertEqual(self.names("12.27 某某剧场\n出席恶魔:❤️💙\n🪞祷告衣装:红色主题").get("w"), "红色主题")
        self.assertEqual(self.names("⛈️12.27 某某之夜\n🪞小羊恶魔\n🕯️祷告时间:18:00-19:30 场外走廊B\n😈出席恶魔:❤️💙").get("w"), "小羊恶魔")
        self.assertNotIn("w", self.names("12.27 某某剧场\n🪞小羊恶魔\n出席成员:❤️💙"))

    def test_a_list_under_the_microphone(self):
        """「🎤 :」下一行一排爱心，写在几天的前面：哪天都是她们。"""
        got = who("【本周行动汇总】\n\n🎤 :\n❤️💙💛\n\n12月27日(周日)\n📍:某某剧场\n🕒 Live时间:20:00-20:15\n\n12月28日(周一)\n📍:某某剧场")
        self.assertEqual({d: sorted(g.get("h", ())) for d, g in got.items()}, {d: sorted(["莫莫", "琉璃", "可可"]) for d in ("2026-12-27", "2026-12-28")})

    def test_the_last_day_of_a_sale(self):
        """「自今日起截止至2027年1月3号20:00」下面的「参与成员」：说的是拍立得卖到哪天。"""
        self.assertEqual(who("【圣诞宿题开售通知】\n【售卖时间】\n自今日起截止至2027年1月3号20:00\n【参与成员】\n❤️莫莫(仅参与主题切售卖)\n💙琉璃\n💛可可"), {})

    def test_a_name_in_brackets_is_not_sure(self):
        """「甲 乙 (丙) 丁」：丙来不来没说准，不算休息；「莫莫(Momo)」是同一个人。"""
        g = self.names("12.27 某某剧场\n参演:莫莫 琉璃 (云羽) 可可")
        self.assertEqual((g.get("h"), g.get("q")), (["莫莫", "琉璃", "可可"], ["云羽"]))
        self.assertNotIn("q", self.names("12.27 某某剧场\n参演:莫莫 (Momo) 琉璃 (Ruri)"))

    def test_everyone_is_said_above_the_day(self):
        """「本周的活动情报 莫全员出席」在最上面，日期在下面：只有一场的，说的就是它。"""
        self.assertEqual(self.names("本周的活动情报 甲全员出席\n🍚新年衣装🍚\n\n🎀某某一周年纪念Live🎀\n📅时间:12.27(周日)\n📍地址:某某剧场").get("h"), ALL)
        for text in ("本周的活动情报 甲全员出席\n12.27 某某剧场\n12.28 某某剧场", "本周的活动情报 非全员出席\n12.27 某某剧场"):
            self.assertEqual(self.names(text), {}, text)

    def test_labels_written_another_way(self):
        """「行动成员」「派遣人员」「👥 全员」、标签单独一行、【标签】后面直接写。"""
        for text, want in (("12.27\n行动成员:\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha", ["莫莫", "琉璃"]),
                           ("12.27\n[派遣人员] 全体出动", ALL),
                           ("12.27\n👥 • 全员", ALL),
                           ("12.27\n出席成员为❤️💙", ["莫莫", "琉璃"]),
                           ("12.27\n出席(仅SP):❤️💙💛", ["莫莫", "琉璃", "可可"]),
                           ("12.27\n出席成员(3人):❤️💙💛", ["莫莫", "琉璃", "可可"]),
                           ("12.27\n演出:13:30-13:50💛❤️ 特典:平特 C", ["莫莫", "可可"]),
                           ("12.27\n📍某某剧场\n出演时间:13:30-13:50\n物贩时间:14:20-15:50(场外平特C)\n💛❤️", ["莫莫", "可可"]),
                           ("12.27\n出演时间:13:30-13:50\n物贩时间:14:20-15:50\n🎁💛❤️通贩", None)):
            self.assertEqual(self.names(text).get("h"), want, text)

    def test_a_list_without_the_word(self):
        """没写「出席」两个字：整段都是自家的人、两位以上才算。"""
        for text in ("12.27\n演出时间:13:00-13:20\n值班管理员\n莫莫Momo 琉璃Ruri 7可可", "12.27\n演出时间:13:00-13:20\n※列车员:❤️💙💛",
                     "12.27\n⏰出演14:20-14:40\n/特典 15:10-17:10(二楼A区)\n❤️💙💛"):
            self.assertEqual(self.names(text).get("h"), ["莫莫", "琉璃", "可可"], text)

    def test_the_list_comes_before_any_date(self):
        """零点发的「今天是某某的生日」：第一行就是一个人的名字，不算名单，也读得下去。"""
        self.assertEqual(seats("💙今天是甲团蓝色担当琉璃的生日💙\n @琉璃Ruri_甲团 \n让我们祝琉璃生日快乐", AT.replace(hour=0, minute=0), CREW, ["甲团"]), {})

    def test_what_is_not_a_list(self):
        """歌单、结课、宿题、成员表、限定切里点到的名字，不是出席。"""
        for text in ("12.27 歌单\n第一首:❤️💙\n第二首:💛❤️", "12.27\n宿题成员:莫莫 琉璃 可可", "12.27\n成员表\n❤️莫莫\n💙琉璃\n🩷云羽\n💛可可", "12.27\n主题切:❤️💙💛",
                     "12.27\n演出时间:13:00-13:20\n生日成员:莫莫 琉璃"):
            self.assertFalse({"h", "p"} & self.names(text).keys(), text)

    def test_the_pinned_schedule(self):
        """置顶里先是演完的一天和那天的名单，后面几天还没写；最底下的「了解更多成员信息」是成员表，不是哪天的名单。"""
        old = "12.20:某某 Livehouse\n出席成员:莫莫 琉璃\n12.27:某某剧场\n网页链接"
        self.assertEqual((self.names(old), self.names(old.replace("12.20", "12.26"), day="2026-12-26")), ({}, {"h": ["莫莫", "琉璃"]}))
        self.assertEqual(self.names("12.26 某某剧场\n演出时间:14:40-15:00\n出席成员:@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha\n12.27 某某剧场\n\n⬇️了解更多成员信息⬇️\n" + "\n".join(f"@{m['a']}" for m in CREW)), {})

    def test_the_icon_of_a_guest(self):
        """「🍐🥬🍊+🍬(@某某 飞行)」：🍬 是飞行的那位；名字里有「芋」的 🍠 没写，她没来。"""
        crew = [her(1, "黎川", "Aiko", "紫"), her(2, "菜菜子", "Nanako", "红"), her(3, "橙", "Kinoto", "橙"), her(4, "小芋", "Mayu", "蓝")]
        self.assertEqual(self.names("12.27\n出席成员:🍐🥬🍊+🍬(@砂糖Shato_乙团 飞行)", crew), {"h": ["黎川", "菜菜子", "橙"], "x": ["小芋"], "g": ["砂糖Shato_乙团"]})
        self.assertEqual(self.names("12.27\n出席成员:全员\n演出服装:待议"), {"h": ALL})

    def test_everyone_but(self):
        self.assertEqual(self.names("12.27\n出席成员:全员(除琉璃)"), {"h": ["莫莫", "云羽", "可可"], "x": ["琉璃"]})
        self.assertEqual(self.names("12.27\n出席成员:❤️💙💛(云羽请假)"), {"h": ["莫莫", "琉璃", "可可"], "x": ["云羽"]})

    def test_absent_on_several_days(self):
        """「本月26日与27日」「26日至27日」「27号」：每一天都来不了。"""
        for text, days in (("莫莫因身体原因缺席本月26日与27日的演出", ["2026-12-26", "2026-12-27"]), ("莫莫因身体原因将缺席12月26日至27日的演出", ["2026-12-26", "2026-12-27"]),
                           ("莫莫因身体原因无法出席27号的演出", ["2026-12-27"]), ("莫莫因身体原因缺席了本月5日的演出", ["2026-12-05"]), ("琉璃不参与12.27的舞台演出\n", ["2026-12-27"])):
            got = who(text)
            self.assertEqual([d for d in sorted(got) if got[d].get("x")], days, text)

    def test_one_line_a_day(self):
        """「出席成员：」「服装主题：」单独一行，下面一天一行。"""
        text = "出席成员:\n12月26日 莫莫 琉璃\n12月27日 全员\n\n服装主题:\n12月26日 女仆主题\n12月27日 打歌服"
        self.assertEqual(self.names(text, day="2026-12-26"), {"h": ["莫莫", "琉璃"], "w": "女仆主题"})
        self.assertEqual(self.names(text), {"h": ALL, "w": "打歌服"})

    def test_who_flies_in(self):
        for text, want in (("12.27\n出席成员:❤️💙 小舟(飞行)", ["小舟"]), ("12.27\n出席成员:❤️💙 小舟✈️", ["小舟"]),
                           ("本周邀请到@小舟Zhou_乙团 作为飞行嘉宾\n12.27\n出席成员:❤️💙✈️", ["小舟Zhou_乙团"]),
                           ("12.27\n出席成员:❤️💙\n本场演出飞行嘉宾:@小舟Zhou_乙团", ["小舟Zhou_乙团"])):
            got = self.names(text)
            self.assertEqual((got.get("h"), got.get("g")), (["莫莫", "琉璃"], want), text)

    def test_other_ways_to_write_a_name(self):
        """异体字、小名：只有一位对得上才算。"""
        crew = [her(1, "優果", "Yuka"), her(2, "小熊咚咚", "Dodo"), her(3, "云羽", "Kumoha"), her(4, "云可", "Koko")]
        self.assertEqual(who("12.27\n出席成员:优果、咚、云羽", crew)["2026-12-27"].get("h"), ["云羽", "優果", "小熊咚咚"])
        self.assertNotIn("云可", who("12.27\n出席成员:优果、云", crew)["2026-12-27"].get("h"))

    def test_a_heart_nobody_is_known_by(self):
        """名单里有一颗心对不上人：应援色知道、她那颗心又没写的，不算来。"""
        self.assertEqual(self.names("12.27\n出席成员:❤️💙💛🖤").get("h"), ["莫莫", "琉璃", "可可"])

    def test_what_they_wear(self):
        for text, want in (("【演出衣装】盛夏服", "盛夏服"), ("⌖ 演出服装\n打歌服", "打歌服"), ("👗 公式打歌服", "公式打歌服"), ("演出&特典服装:圣诞主题", "圣诞主题"), ("本日衣装:私服", "私服"),
                           ("衣装:演出|特典:打歌服", "打歌服"), ("👗群号:123456789", None), ("👻成员衣装:中华风", "中华风"), ("派对/特典衣装:棕色可可", "棕色可可"), ("演出时间2040-2100 新打歌服", "新打歌服"), ("💃成员:❤️💙(格蕾女仆)", "格蕾女仆"), ("💃成员:❤️💙(初披露)", None)):
            self.assertEqual(self.names(f"12.27\n演出时间:13:00-13:20\n{text}").get("w"), want, text)
        got = self.names("12.27\n🎤13:00-13:20\n📸平特:13:40-14:30\n 终特:15:00-16:00\n\n👗演出:原创打歌服2-余白\n 特典:私服")  # 👗 后面的「演出:」说的是衣服，不是来的人
        self.assertEqual((got.get("w"), got.get("p")), ("原创打歌服2-余白", None))
        self.assertEqual(self.names("12.27\n👗演出:@可可Koko_甲团Alpha @云羽Kumoha_甲团Alpha")["h"], self.names("12.27\n出席成员:@可可Koko_甲团Alpha @云羽Kumoha_甲团Alpha")["h"])

    def test_guests_with_a_nickname(self):
        """「外派员工」下面一行一个「叫法@账号」：都是嘉宾。"""
        got = seats("12.27\n出席成员:❤️💙\n外派员工:鼠鼠@某某鼠\nyoyo@某某又\n小兔@某某兔", AT, CREW, ["甲团Alpha"])["2026-12-27"]
        self.assertEqual((got["guest"], got["nick"]), (["某某鼠", "某某又", "某某兔"], {"某某鼠": "鼠鼠", "某某又": "yoyo", "某某兔": "小兔"}))

    def test_on_stage_but_not_afterwards(self):
        """「@可可 不参与本场特典环节」：她会上台。"""
        for more in ("@可可Koko_甲团Alpha 不参与本场特典环节", "@云羽Kumoha_甲团Alpha 缺席本场演出、@可可Koko_甲团Alpha 不参与本场特典环节"):
            got = self.names(f"12.27\n出席成员:❤️💙\n{more}")
            self.assertEqual(("可可" in got["h"], "云羽" in got.get("x", ())), (True, "缺席" in more), more)

    def test_a_deadline_is_not_a_day(self):
        """「预约至」下一行的「12.29 23:59」是截止时间；「当日(17:30-18:30)」是全文唯一说到的那天。"""
        got = stands("❕演出当日无电切贩售,开放留切预约至\n12.26 23:59\n演出前物贩:当日 (17:30-18:30)\n2026.12.27(Sun.)\nOPEN 19:00|START 19:30", AT, ["甲团Alpha"])
        self.assertEqual({d: [x[:3] for x in v] for d, v in got.items()}, {"2026-12-27": [[1050, 1110, "前"]]})
        self.assertEqual(stands("12.31 某某社\n演出时间:22:10-22:25\n特典时间:22:35-次日1:00", AT), {"2026-12-31": [[1355, 1500, "", "", 1330]]})
        text = "2026年12月31日 周四\n(少量无料入场,请在12.30 18:00前dm)\n演出时间:20:15-20:30\n物贩信息:20:45-22:15\n出席成员:💜🩷"  # 括号里的是截止
        self.assertEqual((stands(text, AT), [*seats(text, AT, [], ["甲团"])]), ({"2026-12-31": [[1245, 1335, "", "", 1215]]}, ["2026-12-31"]))
        self.assertEqual([x[:3] for x in stands("12/31 [四]\n[LIVE] 22:00-22:15\n[特典会]22:45-23:00特调 23:05-23:55平特 0:30-2:30终特", AT)["2026-12-31"]], [[1385, 1435, "平"], [1470, 1590, "终"]])
        self.assertEqual(stands("12.31 前特19:00-20:00", AT)["2026-12-31"][0][:3], [1140, 1200, "前"])
        self.assertEqual([*stands("开放留切预约至12.26 23:59\n演出前物贩:当日 (17:30-18:30)\n2026.12.27(Sun.)", AT, ["甲团Alpha"])], ["2026-12-27"])

    def test_two_halls_on_one_day(self):
        """「tk360:20:00-20:30 大上海:22:10-22:30」「终特(tk360)」：特典跟着那一处的上台时间，另一处没有。"""
        self.assertEqual(stands("12.27\n🕙演出时间&出席成员:\ntk360:20:00-20:30\n大上海:22:10-22:30\n👾特典安排:终特(tk360)", AT)["2026-12-27"], [[None, None, "终", "", 1200], [None, None, "无", "", 1330]])

    def test_the_hall_opens_and_the_group_goes_on(self):
        """「OPEN 19:15 START 19:30」是整场的；「24:30~」没写结束；「(平特)场外C」写了在哪。"""
        self.assertEqual(stands("12.27\n⏰OPEN 19:15 START 19:30\n平特时间:19:45-20:35(场外D区)\n音乐分享时间:21:00-21:15", AT)["2026-12-27"], [[1185, 1235, "平", "场外D区", 1260]])
        self.assertEqual([x[:3] for x in stands("12.27\n📷特典时间:19:30~20:30(前特)\n24:30~", AT)["2026-12-27"]], [[1170, 1230, "前"], [1470, None, ""]])
        self.assertEqual(stands("12.27\n演出时间:21:30-21:50\n📷特典时间:19:30~20:30(前特)\n24:30~", AT)["2026-12-27"][1][:3], [1470, None, "终"])
        self.assertEqual(stands("12.27\n📷特典:13:00~14:30(平特)场外C", AT)["2026-12-27"][0][:4], [780, 870, "平", "场外C"])

    def test_the_date_of_last_year(self):
        """「2025.12.27 初披露」是去年的事。"""
        self.assertEqual(who("2025.12.27\n出席成员:全员"), {})
        self.assertEqual(who("2026.12.27\n出席成员:全员")["2026-12-27"]["h"], ALL)

    def test_her_meet_and_greet_is_with_the_other_team(self):
        """「*莫莫仅参与「乙团」特典会」：她在两个团都上台，那天的特典只在乙团；写的是本团就没有别的意思。一天一样。"""
        text = "{0}12月26日(六)\n参与成员:莫莫/琉璃\n📸平行特典:19:30~21:00\n*莫莫Momo仅参与【乙团】特典会\n\n{0}12月27日(日)\n参与成员:莫莫/琉璃\n*莫莫仅参与「甲团Alpha」特典会"
        got = who(text.format("🕧"))
        self.assertEqual({d: (g["h"], g.get("o")) for d, g in got.items()}, {"2026-12-26": (["莫莫", "琉璃"], {"1": "乙团"}), "2026-12-27": (["莫莫", "琉璃"], None)})
        self.assertEqual(who("●12月26日(六)\n地点:某剧场\n*莫莫仅参与「乙团」特典会"), {"2026-12-26": {"o": {"1": "乙团"}}})
        for s in ("*莫莫仅参与「终演后」特典会", "*莫莫只参加【前半场】特典会", "*路人仅参与「乙团」特典会"):
            self.assertEqual(who(f"12月26日\n参与成员:莫莫/琉璃\n{s}")["2026-12-26"], {"h": ["莫莫", "琉璃"]}, s)
        self.assertEqual(who("12月26日\n出席成员:全员\n@可可Koko_甲团Alpha 不参与本场特典环节")["2026-12-26"]["o"], {"4": ""})
        for t in ("*莫莫、琉璃仅参与「乙团」特典会", "*莫莫和琉璃仅参与「乙团」特典会", "成员莫莫/琉璃 只参加「乙团」特典会", "@莫莫Momo @琉璃Ruri 仅参与「乙团」特典会", "*莫莫&琉璃仅参与「乙团」特典会"):  # 写在一起的都算
            self.assertEqual(who(f"12月26日\n出席成员:全员\n{t}")["2026-12-26"]["o"], {"1": "乙团", "2": "乙团"}, t)
        self.assertEqual(who("12月26日\n出席成员:全员\n云羽生日快乐,莫莫因身体不适当日不参与特典\n琉璃、可可照常,路人仅参与「乙团」特典会")["2026-12-26"]["o"], {"1": ""})

    def test_a_members_own_act_on_the_same_day(self):
        """「甲团演出时间:15:50-16:10」「莫莫sp演出时间:19:50-20:10」：团几点上台听自己那一行；「平特时间」下面隔了三个多小时的「特典时间」是终特。"""
        text = "特殊项目启动:莫莫生日sp\n\n日期:2027.01.03\n地址:某市某某购物中心负一层\n出席成员:❤️🩵🤍💛💚🩷\n甲团演出时间:15:50-16:10\n莫莫sp演出时间:19:50-20:10\n\n平特时间:16:20-17:30\n特典时间:20:50-22:50\n(❤️🩵🤍🩷参与特典"
        for names in (["甲团", "Alpha"], ["莫莫SP", "甲团"]):  # 时间表上「莫莫SP」单独一行，也认作这个团
            self.assertEqual(stands(text, AT, names), {"2027-01-03": [[980, 1050, "平", "", 950], [1250, 1370, "终", "", 950]]}, names)
        self.assertEqual(stands("1.3 某地\n莫莫sp演出时间:19:50-20:10\n特典时间:20:50-22:50", AT, ["甲团"]), {"2027-01-03": [[1250, 1370, "", "", 1190]]})  # 只写了她的 SP

    def test_a_birthday_booth_in_rounds(self):
        """生日特典一轮一行，日期在小标题里：「⏰20:30–03:00|小红终轮特典会」过了零点还算那天；「转场舞房」以后的在新地方；下面另一天的不混进来。"""
        text = ("【2027.01.02 小红生日特典会安排公告】\n\n📅 1.2 场次安排:\n\n⏰16:20–16:40|全员五寸拍摄\n仅该时间段拍摄团体五寸\n\n⏰16:40–17:20|小红 首轮特典会\n门廊平特,全程限 1 券;将于 17:15 发放序号\n\n"
                "⏰17:20–18:10|拍摄双人 / 花墙\n\n⏰18:10–19:00|转场\n转场舞房(某路1号二楼)\n\n⏰19:00–20:30|小红 次轮特典会\n全程限 2 券\n\n⏰20:30–03:00|小红终轮特典会\n不限券\n\n📅 1.3 场次说明\n当天没有小红的特典")
        self.assertEqual(stands(text, AT, ["甲团Alpha"]), {"2027-01-02": [[1000, 1040, "平", "门廊", None], [1140, 1230, "", "舞房", None], [1230, 1620, "终", "舞房", None]]})

    def test_signing_at_a_fair(self):
        """漫展上「签售:14:30~17:00📍二楼」就是特典，📍后面是地方；「签售时间:11:00」说的是漫展请的画师。「服装预告」下面一天一行。"""
        text = "🗓️1月1日\n表演:13:00~13:30📍一楼·主舞台\n签售:14:00~17:00 📍二楼·签售区\n🗓️1月2日\n表演:13:00~13:20📍一楼·主舞台\n签售:14:30~17:00📍二楼·签售区\n\n🌟服装预告🌟\n1月1日:公式服\n1月2日:旗袍打歌服"
        self.assertEqual(stands(text, AT), {"2027-01-01": [[840, 1020, "", "二楼·签售区", 780]], "2027-01-02": [[870, 1020, "", "二楼·签售区", 780]]})
        self.assertEqual({d: g.get("wear") for d, g in seats(text, AT, [], ["甲团Alpha"]).items()}, {"2027-01-01": "公式服", "2027-01-02": "旗袍打歌服"})
        self.assertEqual(stands("画师小红签售会情报公开!\n📍签售时间:2027年1月2日11:00开始", AT), {})
        for t in ("画师签售:14:00-15:00", "嘉宾签售:13:00~15:00 某老师", "专辑签售:19:00-20:00"):
            self.assertEqual(stands(f"12月26日\n演出:13:00-13:20\n{t}", AT), {}, t)
        for t in ("衣装公开🎄\n12.26 广州某某圣诞祭", "服装预告\n12月26日 上海 某某偶像祭", "打歌服预告\n12.26 某某剧场"):  # 下面写的是去哪里，不是穿什么
            self.assertFalse([g for g in seats(t, AT, [], ["甲团Alpha"]).values() if "wear" in g], t)
        self.assertNotIn("wear", seats("1.2 周六\n服装 🎃\n\n1.3 周日 某某现场 in 某剧场", AT, [], ["甲团Alpha"]).get("2027-01-03", {}))

    def test_a_date_inside_a_title(self):
        self.assertEqual(list(who("12.27 广州『1/24の物语』\n出席成员:全员")), ["2026-12-27"])

    def test_guests_right_after_the_hearts(self):
        """「参演成员|❤️💙💛飞行嘉宾:@某某」：竖线当冒号，飞行嘉宾紧跟在心后面。"""
        got = self.names("12.27\n参演成员|❤️💙💛飞行嘉宾:@某某兔\n演出时间|13:00-13:20")
        self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃", "可可"], ["某某兔"]))
        for text in ("❤️莫莫\n💙琉璃\n🩷飞行嘉宾:@某某兔", "❤️💙\n✈️💛飞行嘉宾:@某某兔"):  # 行首的心只是项目符号，不是又来了一位
            got = self.names(f"12.27\n出席成员:\n{text}")
            self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃"], ["某某兔"]), text)

    def test_nobody_is_listed_twice(self):
        """「🩷@请来的某某」那颗心是客人的，不拿去找粉色的成员；账号写的就是她的别名，是她，不是客人；账号前的「颜色 小图标」说的是一个人。"""
        got = self.names("12.27\n出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@某某兔")
        self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃"], ["某某兔"]))
        crew = [*CREW[:2], {**her(3, "云云", "", "粉", a="云云的小号"), "k": "北原云"}, CREW[3]]
        got = who("12.27\n出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@北原云\n💛@某某兔", crew)["2026-12-27"]
        self.assertEqual((got["h"], got["g"]), (["莫莫", "琉璃", "云云"], ["某某兔"]))
        g = {"here": ["1"], "dots": ["❤", "🩷"], "guest": ["北原云", "云云的小号", "某某兔"]}
        self.assertEqual({k: v for k, v in finish(g, crew).items() if k in "hg"}, {"h": ["1", "3"], "g": ["某某兔"]})  # 颜色点出来的她，名单上写的是别名
        self.assertEqual(self.names("12.27\n出席成员:\n❤️🌻@莫莫Momo_甲团Alpha\n💙🐶@琉璃Ruri_甲团Alpha")["h"], ["莫莫", "琉璃"])
        self.assertEqual(self.names("12.27\n出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃今天也很困"), {"h": ["莫莫", "琉璃"]})  # 改了名、没写团名：是她的颜色，也写着她的名字
        self.assertEqual(self.names("12.27\n出席成员:\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_乙团"), {"h": ["莫莫"], "g": ["琉璃Ruri_乙团"]})  # 别的团有位同名同色的

    def test_the_dress_beside_the_names(self):
        """妆造也是衣装；跟名单写在一行、没写冒号的，也读得出来；还没定的不写。"""
        for text, want in (("舞台/特典妆造:中华风", "中华风"), ("服装 中华风", "中华风"), ("衣装💃新年", "新年"), ("服装 待定", None), ("特典衣装:待更新", None), ("服装:待公布", None), ("服装:待编辑", None), ("服装:待通知", None), ("衣装:稍后公布", None), ("特典服装:更新中", None), ("服装:暂定", None), ("服装:未来战士", "未来战士"), ("服装:待机室私服", "待机室私服"), ("服装 见图", None), ("👗衣装:跨年主题新衣装", "跨年主题新衣装"), ("演出服装 :中华风 旗袍", "中华风 旗袍"), ("服装 真夏特辑", "真夏特辑"), ("服装 费用自理", None), ("衣装 初披露!", None), ("衣装🎀大家喜欢吗", None), ("服装为了大家特地准备", None), ("妆造:@某某老师", None), ("妆造:阿强\n摄影:小王", None), ("衣装:Alpha Party!", "Alpha Party!"), ("服装:白 ...全文", None)):
            self.assertEqual(self.names(f"12.27\n出席成员:❤️💙\n{text}").get("w"), want, text)
        for text, want in (("12.27 出席成员:莫莫、琉璃 舞台/特典妆造:中华风", "中华风"), ("12.27\n出席成员:莫莫、琉璃 服装 机能风", "机能风")):
            self.assertEqual(self.names(text), {"h": ["莫莫", "琉璃"], "w": want}, text)

    def test_two_dresses_on_one_day(self):
        """「演出服装:中华风」下一行「主题服装 红色系」：没有另起日期，是同一天的第二身。"""
        self.assertEqual(self.names("12.27\n出席成员:❤️💙\n演出服装:中华风\n3m主题服装 红色系")["w"], "中华风/红色系")
        for text in ("特典服装 ...全文", "新衣装 初披露!", "下次衣装 敬请期待", "圣诞衣装 见图"):
            self.assertEqual(self.names(f"12.27\n出席成员:❤️💙\n演出服装:中华风\n{text}")["w"], "中华风", text)

    def test_a_schedule_with_everyone_or_planes(self):
        """行程表「12.27厦门 全员」：那天都来，没写的不推；「❤️💙✈️✈️」：照样认得成员。"""
        got = who("12月行程\n12.26厦门 全员\n12.27福州 全员\n1.3厦门")
        self.assertEqual({d: g["h"] for d, g in got.items() if g.get("h")}, {"2026-12-26": ALL, "2026-12-27": ALL})
        got = who("行程\n12.26广州 ❤️💙💛\n12.31杭州 某某新所❤️💙✈️✈️")
        self.assertEqual(got["2026-12-31"]["h"], ["莫莫", "琉璃"])

    def test_every_day_of_the_holiday(self):
        """「某团三日全勤」、下面列着三天「0101 温州」：那三天都是全员；说观众全勤有礼物的不算。"""
        days = "0101 温州 某某拼盘\n0102 温州 某某节\n0103 台州 某某大作战"
        self.assertEqual({d: g["h"] for d, g in who(f"元旦假期,甲团Alpha三日全勤,来不了的朋友请看电切。\n{days}").items()}, {f"2027-01-0{d}": ALL for d in (1, 2, 3)})
        for text in (f"元旦假期,三日全勤的朋友可以获得团切一张\n{days}", f"甲团Alpha三日全勤可以获得团切一张\n{days}", f"甲团Alpha四日全勤\n{days}", f"元旦假期,乙团三日全勤\n{days}", f"甲团Alpha三日全勤特典券\n{days}", f"甲团Alpha 三日全勤的宝宝有礼物\n{days}", f"【甲团Alpha三日全勤】\n三天都来的朋友送团切\n{days}", f"甲团Alpha三日全勤(除琉璃)\n{days}"):
            self.assertEqual([d for d, g in who(text).items() if g.get("h")], [], text)

    def test_four_digits_may_be_a_clock(self):
        """名单下面一行「1230 上海 开场」：别处写着日期的，说的是钟点，不是 12 月 30 日。"""
        self.assertEqual(who("12.27 上海\n出席成员:莫莫、琉璃\n1230 上海 开场\n演出服装:私服"), {"2026-12-27": {"h": ["莫莫", "琉璃"], "w": "私服"}})

    def test_only_those_who_cannot_come(self):
        """「12.27」下一行「莫莫&琉璃不出演」：点的是来不了的两位，不是出席名单。"""
        for text in ("莫莫&琉璃不出演", "莫莫、琉璃因身体不适无法出席", "莫莫、琉璃因身体不适无法出席\n云羽 可可\n演出时间:14:00-14:20"):
            self.assertEqual(self.names(f"12.27\n{text}"), {"h": ["云羽", "可可"], "x": ["莫莫", "琉璃"]}, text)
        self.assertEqual(who("12.27\n缺席成员:\n莫莫 琉璃"), {})
        self.assertEqual(self.names("12.27\n航行成员:琉璃 云羽 可可(莫莫缺席)"), {"h": ["琉璃", "云羽", "可可"], "x": ["莫莫"]})
        self.assertEqual(self.names("12.27\n莫莫、琉璃合切不参加")["h"], ["莫莫", "琉璃"])  # 只是不参加合切，人是来的

    def test_why_she_skips_the_meeting(self):
        """不参加特典、只参加平特的那位：原因写得长、写在括号里、前面带着日期，都认得出是谁。"""
        base = "12月27日 某某Fes\n演出时间:14:00-14:20\n特典时间:15:00-17:00%s\n出席成员:❤️💙🩷💛\n%s"
        for inside, below, want in (("", "注:莫莫本场由于成员个人行程安排冲突,不参与特典", ""), ("", "莫莫由于个人行程安排冲突,不参与特典环节", ""), ("", "12.27演出成员莫莫仅参与平特", "~平特"),
                                    ("(莫莫因行程原因不参与终特)", "", "~平特"), ("\n(momo仅特典到16:40)", "", "~16:40")):
            text = base % (inside, below)
            self.assertEqual(who(text)["2026-12-27"].get("o"), {"1": want}, text); self.assertEqual(stands(text, AT, ["甲团"], {}), {"2026-12-27": [[900, 1020, "", "", 840]]}, text)

    def test_off_as_said_in_the_next_sentence(self):
        """「莫莫因身体抱恙,…。」后一句、下一行「现先请假27日和28日」：是她；「29日视恢复情况再定」不算。"""
        for text in ("❗️莫莫因身体抱恙,目前已住院接受治疗。\n现先请假27日和28日。29日,30日视身体恢复情况再定是否出席。感谢大家理解,期待莫莫归来。", "莫莫因身体抱恙。目前已住院。现先请假27日和28日。"):
            self.assertEqual({d: g["x"] for d, g in who(text).items()}, {"2026-12-27": ["莫莫"], "2026-12-28": ["莫莫"]}, text)
        self.assertEqual({d: g["x"] for d, g in who("莫莫因身体不适无法出席12.27的演出。\n琉璃因学业请假28日").items()}, {"2026-12-27": ["莫莫"], "2026-12-28": ["琉璃"]})

    def test_the_time_stands_on_the_next_line(self):
        """「特典时间安排为前特:」下一行才写几点；「甲团 21:00-21:15」单独一行是几点上台，写着整场几点开门的不算。"""
        at, perk = dt.datetime(2026, 12, 30, 22, 0), lambda *x: {"2026-12-31": [[*x, "", None]]}
        for head, kind in (("晚特典时间安排为前特:", "前"), ("特典时间调整为平特", "平"), ("特典时间为:", ""), ("晚特典时间安排:", "")):
            self.assertEqual(stands(f"【12.31日跨年场通知】\n因次日前往外地,12 月 31 日{head}\n🕗 20:00—22:30\n🕥 22:00 截队列", at, ["甲团"], {}), perk(1200, 1350, kind), head)
        ends = {}
        self.assertEqual(stands("12月31日\n▷ OPEN 18:00 / START 18:30\n▷ 甲团 21:00–21:15\n▷ 预售 ¥88", at, ["甲团"], ends), {})
        self.assertEqual(ends, {"2026-12-31": {"1260": 1275}})
        self.assertEqual(stands("12月31日\n乙团 14:25-14:45\n甲团 14:45-15:05\n特典时间:平特\n17:40-19:40 演出", at, ["甲团"], {})["2026-12-31"][0][2:], ["平", "", 885])

    def test_time_place_and_her_own_names(self):
        """「TIME|14:50–15:10(12:20开始演出)」「阵容:@某某团-莫莫 @某某团-琉璃」：几点上台、谁来；「阵容:」后面 @ 的是几个团，不是出席名单。"""
        crew = [{**m, "a": f"某某团Alpha-{m['r']}"} for m in CREW]
        say = lambda who: f"☠️12.27|某某音乐节 宁波|☠️\n——————\n\n🕘 TIME|14:50–15:10(12:20开始演出)\n📍 PLACE|宁波 某某\n🎸 阵容:{who}\n\n🎵 SET LIST:\n蒲公英 / 倒影"
        ends = {}
        self.assertEqual((stands(say("@甲"), AT, ["某某团Alpha"], ends), ends), ({}, {"2026-12-27": {"890": 910}}))
        self.assertEqual({d: finish(dict(g), crew, set(), set())["h"] for d, g in seats(say(" ".join("@" + m["a"] for m in crew[:3])), AT, crew, ["某某团Alpha"]).items()}, {"2026-12-27": [m["u"] for m in crew[:3]]})
        self.assertEqual(seats(say("@甲团_official @乙团_official"), AT, crew, ["某某团Alpha"]), {})

    def test_a_line_of_names_alone(self):
        """「2026/12/27 某某 live house」下面单独一行「👼莫莫、琉璃、云羽」就是那天来的人；上一行「在新年的第一天见面吧」的「新」不是上新。"""
        say = "🦷甲团 One Man Live 某地站开催🪽\n\n2026/12/27\n-某某live house\n-无料入场\n\n{}\n👼莫莫、琉璃、云羽\n\n更多情报即将解禁…"
        for line, want in (("在新年的第一天见面吧", 1), ("新世界树见", 1), ("新品上架", 0), ("本月新周边", 0)):
            self.assertEqual(who(say.format(line)), {"2026-12-27": {"h": ["莫莫", "琉璃", "云羽"]}} if want else {}, line)

    def test_an_old_day_left_in_the_list(self):
        """行程改了几回，前几天的「【12月26日 星期六】」还夹在中间：那一段不是 31 日的；「Shining Time」是她们自己的叫法。"""
        at, ends = dt.datetime(2026, 12, 31, 11, 9), {}
        day = lambda d, a, b, c, e: f"【{d}】\n地点:广州·某某LIVE\nShining Time:{a}-{b}\nShining Dress: 某某女仆\n特典安排:平特 {c}-{e}\n特典衣装:私服\n"
        text = "甲团 第34、35、36次闪耀信息\n" + day("12月31日 星期四", "21:30", "21:45", "22:10", "23:10") + day("12月26日 星期六", "12:00", "12:20", "12:50", "14:50") + day("1月1日 星期五", "14:05", "14:25", "15:10", "17:10")
        self.assertEqual(stands(text, at, ["甲团"], ends), {"2026-12-31": [[1330, 1390, "平", "", 1290]], "2027-01-01": [[910, 1030, "平", "", 845]]})
        self.assertEqual(ends, {"2026-12-31": {"1290": 1305}, "2027-01-01": {"845": 865}})
        self.assertEqual({d: who["w"] for d, who in ((d, finish(dict(g), CREW, set(), set())) for d, g in seats(text, at, CREW, ["甲团"]).items())}, {"2026-12-31": "某某女仆", "2027-01-01": "某某女仆"})
        self.assertEqual(stands("甲团12月27演出须知\n\n12月11日\n🎤:14:00-14:20\n📸:终特", dt.datetime(2026, 12, 25, 21, 49), ["甲团"], {}), {"2026-12-27": [[None, None, "终", "", 840]]})  # 忘了改的日期

    def test_where_the_meeting_is_today(self):
        """当天临时发的一句「今日特典位置在过道处~特典时间15:20-16:50」：地方和时间都要。"""
        at = dt.datetime(2026, 12, 26, 15, 3)
        for text, want in (("今日特典位置在某某过道处~特典时间15:20-16:50", [920, 1010, "", "某某过道处", None]),
                           ("今日特典改平特,位置在五楼D区,特典时间为19:40-21:10❗", [1180, 1270, "平", "五楼D区", None]),
                           ("今日特典位置:电梯口\n特典时间:15:40-17:40", [940, 1060, "", "电梯口", None]),
                           ("特典地点:入口位置\n特典时间:15:00-16:00", [900, 960, "", "入口", None]),
                           ("今日特典位置指引\n📍某某 LIVE HOUSE (甲乙店)二楼走廊", [None, None, "", "二楼走廊", None]),
                           ("今日特典:某某场内\n特典时间:22:20~23:50(物贩截止)", [1340, 1430, "", "某某场内", None]),
                           ("甲团今天在这里哦~特典位置A\n见面会时间:15:35-17:35", [935, 1055, "", "A", None]),
                           ("今日特典时间:16:00-17:00,特典位置:A", [960, 1020, "", "A", None]),
                           ("🍓:今日特典截止至20:30!大家不要错过咯!", [None, 1230, "", "", None]),
                           ("今日平特22:00截止", [None, 1320, "平", "", None]),
                           ("平特已结束,终特见!终特时间23:30-01:00 位置场外C", [1410, 1500, "终", "场外C", None]),
                           ("今日终特取消,平特延长到22:00", [None, 1320, "平", "", None])):
            self.assertEqual(stands(text, at, ["甲团"], {}), {"2026-12-26": [want]}, text)
        for text in ("莫莫在路上了,特典会18:00到场", "可可临时有事,今日特典只到17:30"):  # 说的是她一个人
            self.assertEqual(stands(text, at, ["甲团"], {}), {}, text)
        self.assertEqual(stands("今日特典会全员队列于22:00截止", at, ["甲团"], {}), {})
        self.assertEqual(stands("12.27\n演出时间:19:30-19:45\n特典时间:\n全部演出结束后\n地点:某某", at, ["甲团"], {}), {"2026-12-27": [[None, None, "终", "", 1170]]})

    def test_she_leaves_the_meeting_early(self):
        """「*💙琉璃因个人行程特典时间提前一小时结束」：按上面写的几点结束往前推；短短一句「将在16:00结束特典」，没写日期就是今天。"""
        at = dt.datetime(2026, 12, 26, 14, 9)
        till = lambda t: {d: {next(m["n"] for m in CREW if m["u"] == u): x for u, x in finish(dict(g), CREW, set(), set())["o"].items()} for d, g in seats(t, at, CREW, ["甲团"]).items()}
        for text, want in (("今日特典\n特典时间:14:00-16:00\n特典区域:大厅口\n*💙琉璃因个人行程特典时间提前一小时结束\n💛可可因个人行程特典时间提前半小时结束", {"琉璃": "~15:00", "可可": "~15:30"}),
                           ("今日特典\n特典时间:22:50-00:20\n*💙琉璃 特典时间提前30分钟结束", {"琉璃": "~23:50"}),
                           ("📬琉璃因身体原因将在16:00结束特典到医院检查,需要留切的老师请及时联系~", {"琉璃": "~16:00"}),
                           ("由于行程原因,Ruri特典将于20:30结束。", {"琉璃": "~20:30"})):
            self.assertEqual(till(text), {"2026-12-26": want}, text)

    def test_said_on_the_day(self):
        """当天临时发的一句「今日莫莫不参与平特!琉璃不参与终特!」：没写日期，说的就是今天；只提了终特的，参加的是另一种。"""
        at = dt.datetime(2026, 12, 26, 15, 47)
        says = lambda t: {d: {k: ([next(m["n"] for m in CREW if m["u"] == u) for u in v] if k in "hx" else {next(m["n"] for m in CREW if m["u"] == u): x for u, x in v.items()}) for k, v in finish(dict(g), CREW, set(), set()).items() if k in "hxo"} for d, g in seats(t, at, CREW, ["甲团"]).items()}
        for text, want in (("今日莫莫不参与平特!琉璃不参与终特!", {"莫莫": "~终特", "琉璃": "~平特"}), ("莫莫不参与今日终特", {"莫莫": "~平特"}), ("今晚终特莫莫不参加", {"莫莫": "~平特"}), ("今天莫莫会晚到,不参与平特", {"莫莫": "~终特"}), ("莫莫今日只上台不参与特典", {"莫莫": ""})):
            self.assertEqual(says(text), {"2026-12-26": {"o": want}}, text)
        for text in ("莫莫今天来不了了", "今日莫莫因病不能到场", "莫莫突发高烧,今天的演出请假一次"):
            self.assertEqual(says(text), {"2026-12-26": {"h": ["琉璃", "云羽", "可可"], "x": ["莫莫"]}}, text)
        for text in ("今日出席成员:❤️💙🩷", "今天的出席成员有莫莫 琉璃 云羽"):
            self.assertEqual(says(text), {"2026-12-26": {"h": ["莫莫", "琉璃", "云羽"]}}, text)
        self.assertEqual(says("今日❤️莫莫生诞祭❤️\n来不了的宝宝可以电切"), {})

    def test_said_once_for_every_day(self):
        """「两日行程均全员出席」写在最后；「@某某 …将不参与本周演出」：这几天都不来。"""
        text = "近期行程\n12月27日(日)行程\n特典时间:15:00-17:00\n演出服装:私服\n\n12月28日(一)行程\n特典时间:16:00-17:00\n演出服装:打歌服\n\n"
        self.assertEqual({d: g["h"] for d, g in who(text + "两日行程均全员出席").items()}, dict.fromkeys(("2026-12-27", "2026-12-28"), ["莫莫", "琉璃", "云羽", "可可"]))
        self.assertEqual({d: g.get("h") for d, g in who(text + "三日行程均全员出席").items()}, dict.fromkeys(("2026-12-27", "2026-12-28")))
        self.assertEqual({d: g["x"] for d, g in who(text + "⚠️@莫莫Momo_甲团Alpha 由于个人行程原因,将不参与本周演出").items()}, dict.fromkeys(("2026-12-27", "2026-12-28"), ["莫莫"]))
        rows = "🍳12.27-12.29日行程安排\n12.27(日) 某某空间\n【某某频道】\n出席成员:莫莫/琉璃\n\n12.28(一)某某公园\n【某某特辑】\n出席成员:云羽/可可"
        self.assertEqual({d: g["h"] for d, g in who(rows).items()}, {"2026-12-27": ["莫莫", "琉璃"], "2026-12-28": ["云羽", "可可"]})

    def test_her_own_trip_below_the_groups(self):
        """当天写完大家的，又另起一段「❤️莫莫个人行程:」：那一段是她自己那场的。"""
        text = "👑2026年12月27日 in 杭州\n演出时间:16:05-16:25\n平特16:35-18:10 特典C\n出席成员:💙🩷💛\n上台服装:打歌服\n\n❤️莫莫个人行程:\n出席场次:网页链接\n演出时间:13:30-13:45+17:40-18:00(生日SP环节)\n物贩信息:平特+终特\n上台服装:粉色\n\n✦♕✦————✦♕✦\n\n👑2026年12月28日\n演出时间:19:45-20:00\n特典时间:20:15-21:15\n出席成员:💙🩷💛"
        self.assertEqual({d: g["h"] for d, g in who(text).items()}, dict.fromkeys(("2026-12-27", "2026-12-28"), ["琉璃", "云羽", "可可"]))
        self.assertEqual(stands(text, AT, ["甲团"], {}), {"2026-12-27": [[995, 1090, "平", "C", 965]], "2026-12-28": [[1215, 1275, "", "", 1185]]})

    def test_invited_this_week(self):
        """「本周邀请了飞行成员」下一行 @ 的是谁；名单里「✈️✈️」。一人一颗心的，带飞机的那颗是客人的。"""
        text = "本周邀请了飞行成员(  ´ ▽ ` )ノ\n❤️@某某Meguru_别的团 🐹\n\n12.27\n成员|💙🩷💛✈️✈️\n服装|黑色系"
        self.assertEqual([(g["h"], g["g"]) for g in who(text).values()], [(["琉璃", "云羽", "可可"], ["某某Meguru_别的团"])])
        text = "12.27\n出席成员:💙@琉璃Ruri_甲团Alpha 🩷@新来的kiki_甲团Alpha 💛✈️@某某nana_别的团 "
        self.assertEqual([(g["h"], g.get("g")) for g in who(text).values()], [(["琉璃", "云羽"], ["某某nana_别的团"])])

    def test_her_name_beside_her_account(self):
        """名单一行一位「小雨 @今天也要早睡」：还没有收进成员表的自家人，不是客人；「@甲 @乙」两个账号的照旧。"""
        text = "12.27\n出席成员:\n莫莫 @莫莫Momo_甲团Alpha\n小雨 @今天也要早睡-\n"
        self.assertEqual([(g["h"], g.get("p"), g.get("g")) for g in who(text).values()], [(["莫莫"], ["小雨"], None)])

    def test_words_behind_the_dress(self):
        for raw, want in (("私服,见各成员微博", "私服"), ("打歌服😺。㊗️佳期生日快乐!电切已上", "打歌服"), ("黑色私服,详见成员微博", "黑色私服")):
            self.assertEqual(who(f"12.27\n出席成员:全员\n演出服装:{raw}")["2026-12-27"]["w"], want)

    def test_times_beside_other_dates(self):
        """「下架时间:12月19日20:00」「12月14日14:00点前下单」不是演出那天；「🕒2026.12.27 15:55-16:15」单独一行是几点上台；「平特-位置在…,时间为…」；「平特+终特」下面才写平特几点。"""
        shop = "日期:2026年12月27日\n时间:OPEN 18:30 / START 19:00\n🕐开售时间:12月25日20:00\n🕐下架时间:12月26日20:00\n*12月26日14:00点前下单的指名票当天领取\n\n【流程】\n21:50-22:00 积分兑换\n22:00-24:00 特典会"
        self.assertEqual(stands(shop, AT, ["甲团"], {}), {"2026-12-27": [[1320, 1440, "", "", None]]})
        self.assertEqual(list(stands("截止时间:12.27.14:00\n演出时间:13:45~14:05\n特典会时间:18:30~ 21:00", AT, ["甲团"], {})), ["2026-12-27"])  # 全文只有这一个日期
        self.assertEqual(stands("某某 Vol.26\n🕒2026.12.27 15:55-16:15\n📍某某\n\n特典时间:平特:16:30-18:00\n 地点:场外特典区域", AT, ["甲团"], {}), {"2026-12-27": [[990, 1080, "平", "场外特典区", 955]]})
        self.assertEqual(stands("(12.27 in 天津)\n1平特-位置在天台四楼(如图1),时间为15:40-17:00\n2终特-特典位置另行通知,时间为18:30-21:30", AT, ["甲团"], {})["2026-12-27"], [[940, 1020, "平", "天台四楼", None], [1110, 1290, "终", "", None]])
        self.assertEqual(stands("12.27\n演出时间:12:30-12:50\n特典时间:平特+终特\n平特:场外B区 14:00-15:30", AT, ["甲团"], {})["2026-12-27"], [[840, 930, "平", "场外B区", 750], [None, None, "终", "", 750]])

    def test_only_hearts_and_accounts_above_the_day(self):
        """只说一天，「❤️@甲 💙@乙」紧接着「12.27📍郑州」：那天来的就是她们；全团都在上面的、隔着别的话的，是落款。"""
        a, b, c, d = (f"{h}@{m['n']}{m['r']}_甲团Alpha" for h, m in zip(("❤️", "💙", "🩷", "💛"), CREW))
        self.assertEqual(self.names(f"新年第一次见面\n\n{a} {b} {d}\n📆12.27📍郑州·某某中心 🕙10:00")["h"], ["莫莫", "琉璃", "可可"])
        for text in (f"{a} {b} {c} {d}\n📆12.27📍郑州·某某中心", f"{a} {b}\n抽一位送礼物\n📆12.27📍郑州·某某中心", f"{a} {b}\n12.27生日快乐", f"{a} {b}\n12.27📍郑州\n12.28📍上海", f"转发抽奖,送签名照\n{a} {b}\n12.27 20:00开奖", f"直播预告\n{a} {b}\n12.27 20:00", f"本次缺席成员\n{a} {b}\n12.27📍郑州"):
            self.assertEqual([x for x, g in who(text).items() if g.get("h")], [], text)

    def test_one_day_on_each_row(self):
        """「参演成员」下面「12.26-28全员」「12.29💙💛」：一天一行，或者几天写在一起。"""
        got = {d: g["h"] for d, g in who("跨年行程\n参演成员\n12.26-28全员\n12.29💙💛\n").items()}
        self.assertEqual(got, {**{f"2026-12-{d}": ALL for d in (26, 27, 28)}, "2026-12-29": ["琉璃", "可可"]})

    def test_a_clock_before_the_stage_time(self):
        """「🕒 15:45-16:00」单独一行，下面「⏰ 特典:16:30-19:30」：前面那段是上台；「(1/6)“…”」是第几份，不是日子。"""
        self.assertEqual(stands("12.27 某某剧场\n🕒 15:45-16:00\n📍 某某剧场\n⏰ 特典:16:30-19:30", AT, ["甲团"], {}), {"2026-12-27": [[990, 1170, "", "", 945]]})
        self.assertEqual(stands("12.27 某某剧场\n演出时间:12:45-13:00\n(→延迟半小时13:15-13:30)\n特典时间:14:00-16:00", AT, ["甲团"], {}), {"2026-12-27": [[840, 960, "", "", 795]]})
        self.assertEqual(who("(1/6)“小小的档案”\n莫莫 琉璃"), {})

    def test_nicknames_beside_her_heart(self):
        """「💙璃璃酱」：这颗心只有琉璃一位，又有同一个字；「💙琉璃(飞行乙团)」是她那天去别的团，名字照认。话题「starlink偶像计划」不是人。"""
        self.assertEqual([(g["h"], g.get("p")) for g in who("12.27\n出席成员:❤️莫莫 💙璃璃酱 💛可可").values()], [(["莫莫", "琉璃", "可可"], None)])
        self.assertEqual([(g["h"], g.get("g"), g.get("p")) for g in who("12.27\n出席成员:❤️莫莫 💙琉璃(飞行乙团)").values()], [(["莫莫", "琉璃"], None, None)])
        self.assertEqual([(g["h"], g.get("p")) for g in who("12.27\n出席成员:莫莫、琉璃 #starlink偶像计划#").values()], [(["莫莫", "琉璃"], None)])

    def test_a_flying_member_named_below(self):
        """名单上只有「🥕(飞行)」，下面写「飞行成员小治跟随本团特典」。"""
        self.assertEqual([(g["h"], g.get("g")) for g in who("12.27\n出席成员:❤️💙🥕(飞行)\n飞行成员小治跟随本团特典").values()], [(["莫莫", "琉璃"], ["小治"])])

    def test_each_her_own_dress(self):
        """「演出服装:」下面一人一行：并成一行；太长就留大家都有的牌子；下面的小标题照旧。"""
        for rows, want in (("莫莫-红格子\n琉璃-蓝格子", "红格子/蓝格子"), ("莫莫-某某家雪夜蔷薇红色长裙\n琉璃-某某家海底两万里蓝色短裙", "某某家"), ("莫莫-红格子\n琉璃-红格子\n特典服装:私服", "红格子")):
            self.assertEqual(who(f"12.27\n出席成员:全员\n演出服装:\n{rows}")["2026-12-27"]["w"], want, rows)

    def test_one_heart_has_her_own_hours(self):
        """「前特❤️💙🩷20:30-21:30 💛20:30-21:00」：团的是前一段，可可的是后一段。"""
        text = "12.27\n出席成员:❤️💙🩷💛\n前特❤️💙🩷20:30-21:30 💛20:30-21:00\n终特:23:00-24:00"
        self.assertEqual(stands(_group_only(text, CREW), AT, ["甲团"], {}), {"2026-12-27": [[1230, 1290, "前", "", None], [1380, 1440, "终", "", None]]})
        self.assertEqual(_only_half(text, AT, CREW), {"2026-12-27": {"4": "~前特 20:30-21:00"}})

    def test_on_stage_but_not_at_the_table(self):
        self.assertEqual([(g["h"], g.get("o")) for g in who("12.27\n出席成员:❤️💙🩷💛\n特邀guest:@小治_丙团\n").values()][0][0], ALL)
        self.assertEqual(who("12.27\n出席成员:❤️💙🩷💛\n特邀guest:@小治_丙团\n")["2026-12-27"].get("g") or who("12.27\n出席成员:❤️💙🩷💛\n特邀guest:@小治_丙团\n")["2026-12-27"].get("u"), ["小治_丙团"])

    def test_old_ways_of_writing(self):
        """老帖里的写法：标签粘着日期城市、自己队名的衣装、旧成员的爱心、简称连写、标题里的日期范围。"""
        got = lambda text, crew=None: who(text, *([crew] if crew else []))
        self.assertEqual(got("12.27上海出席成员:❤️💙\n演出时间:15:00-15:20")["2026-12-27"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(got("12.27\n出席成员:全员\nALPHA衣装:白色花嫁")["2026-12-27"]["w"], "白色花嫁")
        self.assertEqual(got("🐱12.26~12.30活动情报🐱\n2026.12.26\n出席成员:莫莫\n2026.12.30\n出席成员:琉璃"), {"2026-12-26": {"h": ["莫莫"]}, "2026-12-30": {"h": ["琉璃"]}})
        self.assertEqual(got("12.27\n出席成员:\n💙琉璃\n❤️桃桃@桃桃momo-甲团")["2026-12-27"]["h"], ["琉璃"])  # 红色是莫莫的，桃桃不在表上
        five = [her(i, n) for i, n in enumerate(("兮仔", "星诺", "瓜瓜", "小巡", "夜柚", "花岚"), 1)]
        self.assertEqual(got("12.27\n参与成员:兮诺秒瓜荧巡", five)["2026-12-27"], {"h": ["兮仔", "星诺", "瓜瓜", "小巡"]})  # 两个字对不上：已经走了的

    def test_a_notice_about_todays_meeting(self):
        """「因特殊原因,莫莫、琉璃不参加今日特典会」：两位照样上台；「@某某_乙团 「特殊飞行」」：没有一位叫「特殊」的。"""
        self.assertEqual(who("因特殊原因,莫莫、琉璃不参加今日特典会,为此带来不便非常抱歉,留切请联系客服退款")["2026-12-25"]["o"], {"1": "", "2": ""})
        self.assertEqual(who("1.1电切/留切已上架🐟\n出席成员\n@小治_丙团 「特殊飞行」\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha"), {"2027-01-01": {"h": ["莫莫", "琉璃"], "g": ["小治_丙团"]}})

    def test_a_title_with_all_the_days(self):
        """「1.1/1.3 某某指引位置」是总标题，下面一天一段：第一天的名单也要。"""
        t = "1.1/1.3 /🔮 甲团指引位置 ——\n\n「01.01」一番星初响拼盘\n🎫:网页链接\n📖 出席成员:❤️ 💙\n👗 演出及特典服装:中华风\n\n「01.03」初光共振见面会\n🎫:网页链接\n📖 出席成员:❤️💙🩷\n👗 演出及特典服装:「❀」的套装"
        got = who(t)
        self.assertEqual(got["2027-01-01"], {"h": ["莫莫", "琉璃"], "w": "中华风"})
        self.assertEqual(got["2027-01-03"]["h"], ["莫莫", "琉璃", "云羽"])

    def test_ways_of_writing_from_the_third_exam(self):
        """标题和第一天写在一行、「演出特典服装」、拍切的贩售帖、「ST 12:00」、名字里带「切」的连写、只有几位的特典段。"""
        self.assertEqual(who("【本周行程】12.26出席成员:❤️💙\n演出服装:打歌服\n\n12.27出席成员:🩷💛\n演出服装:私服"), {"2026-12-26": {"h": ["莫莫", "琉璃"], "w": "打歌服"}, "2026-12-27": {"h": ["云羽", "可可"], "w": "私服"}})
        self.assertEqual({d: g["w"] for d, g in who("出席成员:❤️💙\n12.26上海演出特典服装:打歌服4.0\n\n12.27南京演出服装:运动服 私服特典").items()}, {"2026-12-26": "打歌服4.0", "2026-12-27": "运动服"})
        self.assertEqual(who("甲团圣诞主题切\n\n售卖时间12.15-12.27\n参与成员:莫莫、琉璃\n购买须知:拍下需备注"), {})
        self.assertNotIn("p", who("日程:2026年12月27日\n🎤演出:ST 12:00\n🎁物贩:终特").get("2026-12-27", {}))
        self.assertEqual(who("『12.27 in 合肥 某某百货』\n🌟出席成员:莫莫 琉璃\n🌟本场特典会,将是『浴衣』主题(特别好看)")["2026-12-27"], {"h": ["莫莫", "琉璃"], "w": "浴衣主题"})
        four = [her(i, n) for i, n in enumerate(("笑笑", "切切", "茶茶", "小织", "弥音"), 1)]
        self.assertEqual(who("12.27\n参与成员:笑切茶织、✈️小兔\n服装:私服", four)["2026-12-27"], {"h": ["笑笑", "切切", "茶茶", "小织"], "g": ["小兔"], "w": "私服"})
        self.assertEqual(who("12.27\n出席成员:❤️💙🩷💛\n平特:17:00-18:00(莫莫 琉璃)\n终特:20:00-21:00(云羽 可可)")["2026-12-27"]["o"], {"1": "~平特", "2": "~平特", "3": "~终特", "4": "~终特"})
        crew = CREW
        self.assertEqual(stands(_group_only("12.27\n演出时间:16:30-16:50\n特典时间:\n前特(仅莫莫):13:30-15:30\n后特(全员):18:30-待定", crew), AT, ["甲团Alpha"])["2026-12-27"][0][:3], [1110, None, "终"])
        self.assertEqual([r[:4] for r in stands(_group_only("12.27\nOpen:16:30|Start:17:00\n前物贩/户外舞台处 16:30-17:00", crew), AT, ["甲团Alpha"])["2026-12-27"]], [[990, 1020, "前", "户外舞台处"]])
        self.assertEqual([r[:4] for r in stands("12.27\n❗️14:50—15:30在E区平特❗️", AT, ["甲团Alpha"])["2026-12-27"]], [[890, 930, "平", "E区"]])

    def test_only_her_flight(self):
        """「【本周成员💖莫莫✈️飞行安排】」下面一天一段：去的只有她。"""
        got = who("【本周成员❤️莫莫✈️飞行安排】:\n\n12月26日\n演出时间:15:00-15:20\n\n12月27日\n演出时间:16:00-16:20")
        self.assertEqual({d: g["h"] for d, g in got.items()}, {"2026-12-26": ["莫莫"], "2026-12-27": ["莫莫"]})

    def test_a_look_back(self):
        """「活动记录」写的是已经演完的；兑奖规则里的「参与活动成员」不是出席名单。"""
        self.assertEqual(who("甲团活动记录\n12.24\n出席成员:莫莫、琉璃"), {})
        self.assertEqual(who("12.27\n出席成员:莫莫、琉璃")["2026-12-27"]["h"], ["莫莫", "琉璃"])

    def test_who_is_at_which_meeting(self):
        """「❤️莫莫💙琉璃 平行特典:16:00-17:40(检票处)」「🩷云羽 终演后特典:19:00-21:00(场内)」：各参加各的。"""
        got = who("12.27\n出席成员:莫莫、琉璃、云羽\n❤️莫莫💙琉璃 平行特典:16:00-17:40(检票处)\n🩷云羽 终演后特典:19:00-21:00(场内)")["2026-12-27"]
        self.assertEqual(got["o"], {"1": "~平特", "2": "~平特", "3": "~终特"})
        for text in ("出席成员:全员\n特典时间:14:00-16:00\n%s", "出席成员:全员\n%s\n物贩:14:00-16:00"):
            got = who("12.27\n" + text % "@莫莫Momo_甲团Alpha 本场缺席,@琉璃Ruri_甲团Alpha 仅参与前1h特典")["2026-12-27"]
            self.assertEqual((got["h"], got["x"], got["o"]), (["琉璃", "云羽", "可可"], ["莫莫"], {"2": "~15:00"}))


    def test_rows_of_the_twentieth_round(self):
        """往年的几十种写法：一天上台两次、只有一位来、开票的日子、场馆叫 8.1 号馆、只来平特的那一位。"""
        read = lambda t: stands(_group_only(t, CREW), AT, ["甲团Alpha"])
        self.assertEqual(read("12.26\n演出时间:一部 18:10-18:30\n 二部 20:00-20:20\n特典时间:一部 19:00-19:45\n 二部 21:40-23:00")["2026-12-26"], [[1140, 1185, "", "", 1090], [1300, 1380, "", "", 1200]])
        self.assertEqual(read("12.26 某某Fes\n演出时间:20:25-20:45\n特典时间:18:30-20:15 6馆C桌")["2026-12-26"], [[1110, 1215, "", "6馆C桌", 1225]])
        self.assertEqual(read("12.26 某某Fes\n演出时间:15:00-15:20\n特典时间:18:00结束后")["2026-12-26"][0][0], 1080)
        self.assertEqual(read("12.26 某某Fes\n出席成员:全员\n演出时间:15:00-15:20\n物贩时间:21:00-22:30(平) 某某场五号馆B桌")["2026-12-26"], [[1260, 1350, "平", "某某场五号馆B桌", 900]])
        self.assertEqual(read("某某Fes\n国家会展中心 8.1号馆\n12.26\n演出时间:15:00-15:20\n特典时间:16:00-17:00")["2026-12-26"], [[960, 1020, "", "", 900]])
        self.assertEqual([*read("某某Fes\n国家会展中心 8.1号馆\n12.26\n演出时间:15:00-15:20\n特典时间:16:00-17:00")], ["2026-12-26"])
        self.assertEqual(who("12.26 某某Fes\n出席成员:全员\n缺席成员:云羽\n开票时间:12月24号19:00\n演出时间:15:00-15:20"), {"2026-12-26": {"h": ["莫莫", "琉璃", "可可"], "x": ["云羽"]}})
        for text in ("12月26日(周六) 仅可可出席\n演出时间:15:00-15:20", "12月26日\n出席成员:🟨\n演出时间:15:00-15:20"):
            self.assertEqual(who(text)["2026-12-26"]["h"], ["可可"], text)
        self.assertEqual(who("12月26日 某某Fes\n缺席成员:无\n演出时间:15:00-15:20").get("2026-12-26", {}).get("x"), None)
        for text, wear in (("12.26 某某Fes\n出席成员:全员\n衣服情报:演+特 赛博风", "赛博风"), ("12.26 某某Fes\n出席成员:全员\n当日服装:演出-水手服 特典-私服", "水手服"), ("12.26 某某Fes\n出席成员:全员\n演出➕留切衣装:原创一", "原创一")):
            self.assertEqual(next(iter(seats(text, AT, CREW, ["甲团Alpha"]).values())).get("wear"), wear, text)

    def test_rows_of_the_twenty_first_round(self):
        """行程博一行一天只写爱心、出演名单里全是团名、DAY1/DAY2 各写各的时间、本周成员飞行、时间表里自己那一行。"""
        names = ["甲团Alpha"]
        seat = lambda t, crew=CREW: {d: {**g, "h": [next(m["n"] for m in crew if m["u"] == u) for u in g.get("h", ())]} for d, g in ((d, finish(g, crew)) for d, g in seats(t, AT, crew, names).items())}
        read = lambda t, ends=None: stands(_group_only(t, CREW), AT, names, ends)
        got = who("甲团行程博\n(仅供参考)\n未来行程:\n\n12.27❤️💙🩷\n1.3某某❤️💛\n1.10待定\n1.17❤️💙💛✈️\n1.23💙🩷\n1.30待定\n\n已完成:\n12.26 上海📍某某馆 某某Fes\n1.24 上海📍某某馆")
        self.assertEqual({d: x["h"] for d, x in got.items()}, {"2026-12-27": ["莫莫", "琉璃", "云羽"], "2027-01-03": ["莫莫", "可可"], "2027-01-17": ["莫莫", "琉璃", "可可"], "2027-01-23": ["琉璃", "云羽"]})
        for t in ("■日程:12月26日\n■料金:128\n■出演:甲团Alpha/乙团/丙团/丁团", "12月26日\n🌀出演:\n甲团Alpha / 乙团 / 丙团-ABC- / \n丁团 / 戊团\n🌀Timetable🌀\nOPEN 18:15",
                  "12月26日\n时间:12:30-17:00\n本次出演:\n@甲团Alpha \n@乙团_Official \n@丙团_Official \n@丁团_Official"):
            self.assertEqual(who(t), {}, t)
        self.assertEqual(seat("12月26日\n出演:莫莫/琉璃/云羽")["2026-12-26"]["h"], ["莫莫", "琉璃", "云羽"])
        self.assertEqual(seat("12月26日\n本场甲团Alpha&乙团共同出演\n甲团Alpha出席成员:莫莫、琉璃\n乙团出席成员:小甲、小乙\n演出时间:20:18-20:36")["2026-12-26"], {"h": ["莫莫", "琉璃"]})
        two = "【本周演出情报】\n🕕2026.12.26-12.27 in 某某live\n出席成员:莫莫❤️ 琉璃💙\n\nDAY1🎵\n演出时间 16:25-16:45\n特典时间 19:30-22:00\n出席衣装 某某服A\n\nDAY2🌈\n演出时间 12:20-12:40\n特典时间 14:30-18:00\n出席衣装 某某服B"
        self.assertEqual(read(two), {"2026-12-26": [[1170, 1320, "", "", 985]], "2026-12-27": [[870, 1080, "", "", 740]]})
        self.assertEqual({d: (x["h"], x["w"]) for d, x in seat(two).items()}, {"2026-12-26": (["莫莫", "琉璃"], "某某服A"), "2026-12-27": (["莫莫", "琉璃"], "某某服B")})
        off = "✧本周演出预告✧\n12.26.(周六)\n出席成员:莫莫、琉璃\n演出时间:19:55-20:15\n特典时间:20:35-23:00\n\n✧本周成员飞行✧\n12.26.(周六)\n飞行成员:莫莫\n演出时间:15:05-15:25\n特典时间:15:40-17:10"
        self.assertEqual(read(off), {"2026-12-26": [[1235, 1380, "", "", 1195]]})
        self.assertEqual(seat(off), {"2026-12-26": {"h": ["莫莫", "琉璃"]}})
        card = "12月26日\nOPEN 18:15\nSTART 18:45\n18:45-19:10 ①乙团\n19:10-19:35 ②丙团\n19:35-20:00 ③甲团Alpha\n21:25-22:30 終演後特典会(65min)"
        self.assertEqual(read(card, ends := {}), {"2026-12-26": [[1285, 1350, "终", "", 1175]]})
        self.assertEqual(ends, {"2026-12-26": {"1175": 1200}})
        self.assertEqual(read("12月26日\n18:30-19:00 乙团\n19:00-19:30 丙团\n20:00-20:30 甲团Alpha\n20:30-21:00 莫莫生日sp\n21:00-23:00 特典会"), {"2026-12-26": [[1260, 1380, "", "", 1200]]})
        read("📅 活动日期:2026年12月31日\n⏰ 活动时间:21:00—00:30\n📍 活动地点:某某号", ends := {})
        self.assertEqual(ends, {})
        read("📍【时间】2026年12月31日 20:25-20:40\n📍【地点】某某馆", ends := {})
        self.assertEqual(ends, {"2026-12-31": {"1225": 1240}})
        self.assertEqual(read("2026.12.26某某次方\n2026.12.27某某漫展(非偶活,无特典)"), {"2026-12-27": [[None, None, "无", "", None]]})
        self.assertEqual(read("●12月26日(六) 某某嘉年华\n地点:某某馆5号馆\n*本场演出无特典\n\n●12月26日(六) 某某FES\n地点:某某剧场\n\n●12月27日(日) 某某祭\n地点:某某馆"), {})

    def test_labels_of_the_twenty_first_round(self):
        """衣装写作「演出装:“某某服”」、特典写在括号里、名单写成一串单字，还有几句容易看错的话。"""
        wear = lambda t: next(iter(seats(t, AT, CREW, ["甲团Alpha"]).values()), {}).get("wear")
        for t, w in (("▶演出特典装:“红格”打歌服", "红格打歌服"), ("▶12.26演出服装→“睡衣主题私服”", "睡衣主题私服"), ("演出&特典:新年旗袍!", "新年旗袍"), ("某某衣着:恶魔系", "恶魔系")):
            self.assertEqual(wear(f"12月26日\n出席成员:莫莫、琉璃\n{t}"), w, t)
        read = lambda t: stands(_group_only(t, CREW), AT, ["甲团Alpha"])
        self.assertEqual(read("12.26 某某Fes\n特典时间∶13:30-16:00(平行)"), {"2026-12-26": [[810, 960, "平", "", None]]})
        self.assertEqual(read("12.26 某某Fes\n平行特典(无终特):11:50-13:20 C区域"), {"2026-12-26": [[710, 800, "平", "C区", None]]})
        self.assertEqual(read("12.26 某某Fes\n特典时间:\n平特:12.26 13:50-15:20\n地点:七楼咖啡店D桌"), {"2026-12-26": [[830, 920, "平", "七楼咖啡店D桌", None]]})
        self.assertEqual(read("12月26日\n首次特典会会在下午一点准时开启,购买方式请搜索小店")["2026-12-26"][0][0], 780)
        self.assertEqual(read("2026.12.26\n🕒前物贩15:00-15:30(仅售卖生日周边&领取生日T恤)\n🕟OPEN15:30/START16:00"), {})
        self.assertEqual(read("12月26日\n🪭门票购买方式·12月25日20:00秀动APP\n16:00~21:00 终演后特典会"), {"2026-12-26": [[960, 1260, "终", "", None]]})
        self.assertEqual(who("这是一条直播预告\n时间:2026.12.26 19:30\n人员:❤️💙💛"), {})
        self.assertEqual(who("12月26日\n前区98/后区9.8\n出席成员:莫莫、琉璃"), {"2026-12-26": {"h": ["莫莫", "琉璃"]}})
        self.assertEqual(who("📅 12.26\n🎤 某某Fes\n👤 \n@莫莫_甲团Alpha \n@琉璃_甲团Alpha ")["2026-12-26"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("日期 12.26 20:00\n出席成员:\n❤️@莫莫_甲团Alpha\n💙@琉璃_甲团Alpha\n\n研修生:\n💛@可可_甲团Alpha")["2026-12-26"]["h"], ["莫莫", "琉璃", "可可"])
        self.assertEqual(who("12.26 某某派对\n演出时间:19:10-19:30\n▷莫莫,琉璃,小甲,小乙")["2026-12-26"], {"h": ["莫莫", "琉璃"], "p": ["小甲", "小乙"]})
        self.assertEqual(who("(2026/12/26)\n演出时间:14:00-14:10\n特典时间:18:45-20:30\n出席成员:❤️💙💛\n成员@可可_甲团Alpha 由于期末原因无法出席特典会。")["2026-12-26"], {"h": ["莫莫", "琉璃", "可可"], "o": {CREW[3]["u"]: ""}})
        crew = [her(1, "切切", "Chieko", "红"), her(2, "弥音", "Mio", "白"), her(3, "茶茶", "", "绿"), her(4, "笑笑", "", "黄"), her(5, "小织", "Hana", "紫")]
        for t in ("参与成员:切笑弥茶", "出席成员:弥音 切切 茶茶 笑笑"):
            self.assertEqual(sorted(who(f"12.26 某某Live\n{t}", crew)["2026-12-26"]["h"]), sorted(["切切", "弥音", "茶茶", "笑笑"]), t)
        self.assertEqual(who("12.26 某某Live\n出席成员:弥音 茶茶 主题切 团切", crew)["2026-12-26"]["h"], ["弥音", "茶茶"])

    def test_two_shows_under_one_day(self):
        """「🗓12月26日」下面两场各写各的「出席:」「服装:」「甲团Alpha演出时间:」，中间空一行：分开记。"""
        say = "🗓12月26日\n某某派对 Live\n📍某某中心3号馆\n😇出席:琉璃\n👗服装:某某校服\n🕦甲团Alpha演出时间:11:15-11:45\n🕧甲团Alpha特典时间:12:30-13:30\n\n某某之夜.08\n📍某某大舞台\n😇出席:莫莫、琉璃\n👗服装:中华风\n🕗甲团Alpha演出时间:20:18-20:43\n🕙甲团Alpha终特时间:22:00-23:00"
        two = seats(say, AT, CREW, ["甲团Alpha"])["2026-12-26"]["two"]
        self.assertEqual([(a, g["here"], g["wear"]) for a, g in two], [(675, [CREW[1]["u"]], "某某校服"), (1218, [CREW[0]["u"], CREW[1]["u"]], "中华风")])
    def test_plans_of_the_twenty_second_round(self):
        """行程博写四位数日期、中文数字日期，衣装写在 📖 后面，特典时间写在「还有后特哦!」下一行，几句容易看错的话。"""
        got = seats("【2026可公开行程】\n1114 💙💛 y2k私服\n1115 💛 黑红\n1129 睡衣派对\n1219 圣诞配色\n1226 某某中心聚一场 ❤️💙💛 休闲私服\n1231 华丽王子系 来跨年吧!\n0102\n0116\n0124\n\n原创一生产中", AT, CREW, ["甲团Alpha"])
        self.assertEqual({d: (g.get("dots"), g.get("wear")) for d, g in got.items()}, {"2026-12-26": (["❤", "💙", "💛"], "休闲私服"), "2026-12-31": (None, "华丽王子系")})
        self.assertEqual(who("☀️近期行程\n(除特别标注外均为演出特典)\n12.26 ❤️💙🩷💛🐹\n12.31 \n1.2")["2026-12-26"]["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertEqual(who("十二月二十六日电切链接已上\n服装:公式服1.0"), {"2026-12-26": {"w": "公式服1.0"}})
        self.assertEqual(who("⏳12.26 十二夜剧场 📖红绿系主题网页链接\n👤出席成员:莫莫、琉璃\n\n⏳12.27 某某馆 📖小白裙3.0\n👤出席成员:莫莫"), {"2026-12-26": {"h": ["莫莫", "琉璃"], "w": "红绿系主题"}, "2026-12-27": {"h": ["莫莫"], "w": "小白裙3.0"}})
        self.assertEqual(who("12.26\n✧ 🎵 某某歌\n✧ 🎀 红格制服"), {"2026-12-26": {"w": "红格制服"}})
        self.assertEqual(who("【本周课程安排】\n\n❤️@莫莫_甲团Alpha\n💙@琉璃_甲团Alpha\n\n12.26\n演出时间:19:40-19:55\n12.27\n演出时间:13:05-13:25"), {d: {"h": ["莫莫", "琉璃"]} for d in ("2026-12-26", "2026-12-27")})
        got = seats("12.26\n演出成员:❤️💙\n飞行成员:@小甲_乙团\n特典成员:❤️💙", AT, CREW, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual((got["guest"], got["mute"]), (["小甲_乙团"], ["小甲_乙团"]))
        self.assertEqual(seats("新世界树特典会开始啦~\n时间:21:30-22:00\n莫莫不在哦", AT, CREW, ["甲团Alpha"])["2026-12-25"]["else"], {"1": ""})
        self.assertEqual(seats("▶︎26.12.27活动结算◀\n出席成员:莫莫、琉璃", dt.datetime(2026, 12, 28, 12), CREW, ["甲团Alpha"]), {})
        self.assertEqual(who("重新扬帆起航~\n“但今晚,或许我们可以互道晚安。”\n成员:\n❤️莫莫 💙琉璃"), {})

    def test_hours_of_the_twenty_second_round(self):
        """前后两段特典各写一套衣装、「签售时间」「后特哦!」「A桌」、没写日期又早就演完的。"""
        read = lambda t: stands(_group_only(t, CREW), AT, ["甲团Alpha"])
        t = "【特别活动】\n❣️当日团切需预约❣️12月26日20:00停止预约\n\n演出日期:2026/12/27(日)\n出席成员:莫莫、琉璃\n\n一部特典(前特)服装为猫咪女仆装\n12:00-2:00\n\n二部特典(后特)服装为白色打歌服\n5:00-8:00"
        self.assertEqual(read(t), {"2026-12-27": [[720, 840, "前", "", None], [1020, 1200, "终", "", None]]})
        self.assertEqual(who(t), {"2026-12-27": {"h": ["莫莫", "琉璃"], "w": "猫咪女仆装"}})
        self.assertEqual(read("12.26 某某Fes\n🎤演出时间:20:20-20:40\n🕐物贩时间:演出结束半小时后平特"), {"2026-12-26": [[None, None, "平", "", 1220]]})
        self.assertEqual(read("12.26\n今天莫莫生日sp结束后还有后特哦!\n时间:16:00-17:00"), {"2026-12-26": [[960, 1020, "终", "", None]]})
        self.assertEqual(read("12.26 某某Fes\n地点:某某中心b3 A桌\n时间: 17:25-18:45"), {"2026-12-26": [[1045, 1125, "", "某某中心B3 A桌", None]]})
        self.assertEqual(read("🗓️12月26日 某某ONLY\n\n🕒演出时间:15:00左右,以实际为准\n*本场活动不设置签售环节"), {"2026-12-26": [[None, None, "无", "", 900]]})
        self.assertEqual(read("❄️演出时间:2026年12月26日 17:00-18:10\n🍓签售时间:18:30-20:00")["2026-12-26"][0][:2], [1110, 1200])
        on = lambda t: (ends := {}, stands(_group_only(t, CREW), AT, ["甲团Alpha"], ends))[0]
        self.assertEqual(on("🎤当日舞台|12:00-12:30 唱跳演出"), {})
        self.assertEqual(on("12.26\n乙团|16:40-17:00\n甲团Alpha|17:00-17:20\n丙团|17:20-17:40"), {"2026-12-26": {"1020": 1040}})

    def test_plans_of_the_twenty_third_round(self):
        """第二十三轮盲测：谁来、穿什么。"""
        seat = lambda t: seats(t, AT, CREW, ["甲团Alpha"])
        got = seat("场次服装:\n12月26日 流银主题\n12月27日 小镇主题\n\n出席成员:\n莫莫❤️琉璃💙 云羽💗 可可💛\n(琉璃💙可可💛仅出席26日)\n(每位成员每天限量15张)")
        self.assertEqual([sorted(finish(got[d], CREW)["h"]) for d in ("2026-12-26", "2026-12-27")], [["1", "2", "3", "4"], ["1", "3"]])
        got = seat("🌟┈ 261226/27活动 ┈🌟\n\n出席人员:\n❤️@莫莫Momo\n💙@琉璃Ruri\n\n🕐12月26日\n地点:某某冰室\n时间:13:20-13:40\n\n🕐12月27日\n地点:某某冰室\n时间:13:15-13:30")
        self.assertEqual([sorted(finish(got[d], CREW)["h"]) for d in ("2026-12-26", "2026-12-27")], [["1", "2"], ["1", "2"]])
        got = seat("🚉 12.26 SAT.\n「某某Live Vol.18」\n\nLIVE\n15:45 - 16:05\n\nMEET\n17:45 - 19:45\n\nUNIFORM\n夜行线+私服")
        self.assertEqual(got["2026-12-26"]["wear"], "夜行线+私服")
        self.assertEqual(seat("12.26\n演出时间:\n乙团:15:20-15:40\n甲团:17:00-17:20\n演出服装:\n乙团某:黑紫打歌服\n甲团Alpha:莫莫打歌服\n特典服装:黑紫打歌服")["2026-12-26"]["wear"], "莫莫打歌服")
        self.assertEqual(seat("📅日期:12月26日\n👗演出/特典衣装:不良JK(🏥下周穿哦~)\n出席:❤️💙")["2026-12-26"]["wear"], "不良JK")
        self.assertEqual(seat("💫日期:2026.12.26\n💫演出皮肤:樱桃护士\n出席成员:莫莫 琉璃")["2026-12-26"]["wear"], "樱桃护士")
        got = seat("12月26日\n出席成员:莫莫 琉璃\n🪄飞行成员:妮妮\n @久叶_乙团\n💜登台时间:14:40-15:00")["2026-12-26"]
        self.assertEqual({x.lstrip("@") for x in got["guest"]}, {"妮妮", "久叶_乙团"})
        got = seat("📅日程:2026年12月26日\n出席成员:莫莫 琉璃\n飞行嘉宾:@鹿鹿_乙团\n飞行嘉宾不跟随甲团Alpha特典")["2026-12-26"]
        self.assertEqual((got["guest"], got["mute"]), (["鹿鹿_乙团"], ["鹿鹿_乙团"]))
        got = seat("📅日期:12月26日\n👩出席:❤️💙💛\n\n❗💙琉璃Ruri因其他行程不参与本次特典❗")["2026-12-26"]
        self.assertEqual(finish(got, CREW)["o"], {"2": ""})
        self.assertEqual(seat("女仆时间\n✦ 女仆营业情报 ✦\n⏰ 12.26(周六)15:00-18:00 / 20:00-23:00"), {})
        got = seat("12.26、12.27及后续活动成员变动为莫莫、琉璃")
        self.assertEqual(sorted(finish(got["2026-12-26"], CREW)["h"]), ["1", "2"])

    def test_hours_of_the_twenty_third_round(self):
        """第二十三轮盲测：几点上台、几点特典。"""
        up = lambda t, crew=CREW: stands(_group_only(t, crew), AT, ["甲团Alpha"])
        got = up("🚉 12.26 SAT.\n「某某Live Vol.18」\n\nLIVE\n15:45 - 16:05\n\nMEET\n17:45 - 19:45\n\nUNIFORM\n夜行线")["2026-12-26"]
        self.assertEqual([x[:3] for x in got], [up("12.26\n演出时间:15:45-16:05\n特典时间:17:45-19:45")["2026-12-26"][0][:3]])
        plain = up("12.26某某Fes\n演出时间:17:50-18:10\n特典时间:18:30-20:30")["2026-12-26"]
        got = up("本周行程\n12.26某某Fes Vol.09\n演出时间:17:50-18:10\n特典时间:18:30-20:30\n12.272026莫莫 • 生诞祭\n演出时间:11:50-12:10\n特典时间:12:30-14:00")
        self.assertEqual((got["2026-12-26"], got["2026-12-27"][0][:2]), (plain, [750, 840]))
        self.assertEqual(up("12.26某某Fes\n演出时间:17:50-18:10\n特典时间:18:30-20:30\n*成员莫莫❤️因行程安排,特典时间为15:00-16:00(特典位置:检票口)")["2026-12-26"], plain)
        self.assertEqual(up("12.26某某Fes\n演出时间:17:50-18:10\n特典时间:18:30-20:30\nps:\n眠和雾由于需要赶车只特典至19:00", [])["2026-12-26"], plain)
        got = up("12.26 某某企划VOL.31\n演出时间: 15:00-15:20\n特典时间:18:30开始,前半小时为团切时间")["2026-12-26"]
        self.assertEqual(got[0][:2], [1110, None])
        got = up("12.26 in 某某\n⏰演出时间:12:55-13:15\n💌特典时间:前特12:00-12:30\n (因行程原因前特仅莫莫参与)\n 平特14:00-16:00")["2026-12-26"]
        self.assertEqual([x[:3] for x in got], [[840, 960, "平"]])
        self.assertEqual(up("📌活动须知\n▪️贩售日期2026年12月26日20:00至2026年12月28日00:00"), {})
        got = up("12.26【某某Fes】\n⏰20:40-20:55 📸18:00-20:30(前特 I区)\n出席成员 莫莫 琉璃\n飞行嘉宾 武一(特典19:30-20:30)")["2026-12-26"]
        self.assertEqual([x[:3] for x in got], [[1080, 1230, "前"]])
        got = up("出席日期:12.26\n见面地点:广州·某某馆\n见面时间:(alpha) 16:00-16:15\n特典时间:18:10-20:10")["2026-12-26"]
        self.assertEqual((got[0][:2], got[0][4]), ([1090, 1210], 960))
        got = up("今日特典开始了呀\n时间:21:30~23:30\n地点:某某空间进门第一间靠冰箱房间")["2026-12-25"]
        self.assertEqual(got[0][3], "某某空间进门第一间靠冰箱房间")

    def test_marks_learnt_from_her_row(self):
        """官号一行一位「❄️@莫莫」：图标就是她的；每行开头的「☀️」不是谁的。"""
        crew = [{"u": u, "a": a, "n": n, "r": "", "c": ""} for u, a, n in (("1", "莫莫_甲团", "莫莫"), ("2", "琉璃_甲团", "琉璃"), ("3", "云羽_甲团", "云羽"))]
        text = "☀️ 演出场地:某某\n☀️ 出席成员:❄️@莫莫_甲团 \n🍧@琉璃_甲团 \n 🌻@云羽_甲团"
        self.assertEqual(row_signs(text, crew), {"1": "❄", "2": "🍧", "3": "🌻"})
        self.assertEqual(row_signs(text.replace("🌻", "🍧"), crew), {})
        self.assertEqual(row_signs("❤️@莫莫_甲团\n💙@琉璃_甲团\n💛@云羽_甲团", crew), {})

    def test_seats_of_the_twenty_fourth_round(self):
        """第二十四轮盲测：谁来、谁不来、谁只上台、几个记号是谁。"""
        seat = lambda t, crew=CREW: seats(t, AT, crew, ["甲团Alpha"])
        fin = lambda t, day="2026-12-26", crew=CREW: finish(seat(t, crew)[day], crew)
        got = seat("出席成员:\n12月26日莫莫 琉璃\n12月27日莫莫 云羽\n\n飞行嘉宾:\n12月26日 妮妮_乙团\n12月27日 可可 妮妮_乙团\n\n服装主题:\n12月26日&12月27日 中华风主题")
        self.assertEqual([(sorted(finish(got[d], CREW)["h"]), got[d]["guest"], got[d]["wear"]) for d in ("2026-12-26", "2026-12-27")], [(["1", "2"], ["妮妮_乙团"], "中华风主题"), (["1", "3", "4"], ["妮妮_乙团"], "中华风主题")])
        signs = [{**m, "s": s} for m, s in zip(CREW, "🫐🍓🥒🍋")]
        got = fin("日期:12.26\n出席成员:🫐🍓🥒(SP飞行嘉宾👿@妮妮_乙团 )", crew=signs)
        self.assertEqual((sorted(got["h"]), got["g"]), (["1", "2", "3"], ["妮妮_乙团"]))
        self.assertFalse(finish(seat("日期:12.26\n演出服装:夜行线\n出席成员:❤️🫐🍓🥒")["2026-12-26"], CREW).get("h"))
        pink = [*CREW, her(5, "小满", "", "粉")]
        pink[4]["s"] = "🎀"
        self.assertEqual(sorted(fin("12.26【某某Fes Vol.10】❤️💙🎀🩷参演~", crew=pink)["h"]), ["1", "2", "3", "5"])
        got = fin("日期:12.26\n出席成员:莫莫因学业原因缺席,✈️@妮妮_乙团")
        self.assertEqual((sorted(got["h"]), got["x"], got["g"]), (["2", "3", "4"], ["1"], ["妮妮_乙团"]))
        got = fin("日期:12.26\n出席成员 莫莫 琉璃(特典会 琉璃不出席)")
        self.assertEqual((sorted(got["h"]), got["o"]), (["1", "2"], {"2": ""}))
        got = fin("日期:12.26\n出席成员:❤️💙💛(💚因受伤缺席首演\n💛不开特也不留下合影")
        self.assertEqual((sorted(got["h"]), got["o"], got.get("p", [])), (["1", "2", "4"], {"4": ""}, []))
        got = fin("日期:12.26\n出席成员:莫莫 琉璃 云羽\n终特时间:15:30-17:30(因莫莫行程原因不参加终特,13:45开始平特)")
        self.assertEqual(got["o"], {"1": "~平特"})
        self.assertEqual(fin("日期:12.26\n出席成员:莫莫 琉璃\n重磅嘉宾:@妮妮_乙团")["g"], ["妮妮_乙团"])
        self.assertNotIn("wear", seat("日期:12.26\n出席成员:莫莫 琉璃\n演出服装:根据成员转发公布")["2026-12-26"])
        got = seat("DAY1\n出席日期:12.26\n出席成员:莫莫\n演出时间:14:20-14:40\n\nDAY2\n出席成员:琉璃\n演出时间:15:20-15:40\n\nDAY3\n出席成员:云羽\n演出时间:16:20-16:40")
        self.assertEqual({d: finish(g, CREW)["h"] for d, g in got.items()}, {"2026-12-26": ["1"], "2026-12-27": ["2"], "2026-12-28": ["3"]})
        self.assertEqual({*seat("12.26 自家主催\n出席成员:莫莫 琉璃\nGuest:\n@乙团_Official\n@丙团_official\n@丁团")["2026-12-26"].get("guest", ())}, set())

    def test_hours_of_the_twenty_fourth_round(self):
        """第二十四轮盲测：几点上台、几点特典、在哪里。"""
        up = lambda t, at=AT: stands(_group_only(t, CREW), at, ["甲团Alpha"])
        plain = up("12.26某某Fes\n演出时间:17:50-18:10\n特典时间:18:30-20:30")["2026-12-26"]
        self.assertEqual(up("12.26某某Fes\n演奏时间:17:50-18:10\n特典时间:18:30-20:30")["2026-12-26"], plain)
        self.assertEqual(up("◆场次:1226 某某Vol.19 in 某某live\n演出时间:17:50-18:10\n特典时间:18:30-20:30")["2026-12-26"], plain)
        got = up("12.26某某Fes\n演出时间:20:05-20:25\n✨ 平19:00-20:00\n✨ 终 21:10————(需前特请 DM)")["2026-12-26"]
        self.assertEqual([x[:3] for x in got], [[1140, 1200, "平"], [1270, None, "终"]])
        got = up("12.26某某Fes\n演出时间:14:20-14:40\n特典时间:15:00-17:00(16:30截队列)平特E")["2026-12-26"]
        self.assertEqual(got[0][:4], [900, 1020, "平", "E"])
        got = up("12.26某某Fes\n演出时间:14:45-15:10\n特典时间:15:30-17:00(又又中心 平行A)")["2026-12-26"]
        self.assertEqual(got[0][:4], [930, 1020, "", "又又中心 平行A"])
        got = up("今日甲团特典资讯\n特典位置:某某二楼活动室平特区\n特典时间:11:50-13:30\n注:因私人行程原因,今日莫莫特典会将尽早开始,至12:50结束。", dt.datetime(2026, 12, 25, 10))["2026-12-25"]
        self.assertEqual([x[:2] + x[3:4] for x in got], [[710, 810, "某某二楼活动室"]])
        self.assertEqual(seats("今日甲团特典资讯\n特典时间:11:50-13:30\n特典服装:夜行线\n注:因私人行程原因,今日莫莫特典会将尽早开始,至12:50结束。", dt.datetime(2026, 12, 25, 10), CREW, ["甲团Alpha"])["2026-12-25"]["else"], {"1": "~12:50"})
        self.assertEqual(up("甲团Alpha 出演情报\nTIME 17:35-17:55\n出席成员:莫莫 琉璃\n电切:网页链接\n下单备注成员", dt.datetime(2026, 12, 25, 22, 16)), {})

    def test_seats_of_the_twenty_fifth_round(self):
        """第二十五轮盲测：按星期几写的缺席、那颗心是飞行嘉宾的、一栏一天的嘉宾。"""
        seat = lambda t, crew=CREW: seats(t, AT, crew, ["甲团Alpha"])
        fin = lambda t, crew=CREW: {d: finish(g, crew) for d, g in seat(t, crew).items()}
        one = lambda t, crew=CREW: fin(t, crew)["2026-12-26"]
        got = fin("·本周行程\n12.26(周六)北京·某某in网页链接\n12.27(周日)天津 · 某某派对 网页链接\n\n·出席成员👾\n🌬️@莫莫Momo_甲团Alpha 「队长」\n🎱@琉璃Ruri_甲团Alpha (周六不在)「舞」\n🩸@云羽Kumoha_甲团Alpha 「颜」\n·周六诚邀飞行成员:\n@妮妮_乙团 in 曲目Some Song")
        self.assertEqual({d: (sorted(g["h"]), g.get("g")) for d, g in got.items()}, {"2026-12-26": (["1", "3"], ["妮妮_乙团"]), "2026-12-27": (["1", "2", "3"], None)})
        got = fin("【本周情报】\n本周有一个@妮妮-乙团 飞行✈️嘉宾哦~\n欢迎🧡~\n时间:2026.12.26\n演出时间:14:30—14:45\n参与成员:❤️💙🧡\n\n时间:2026.12.27\n演出时间:15:45—16:00\n参与成员:❤️💙💛")
        self.assertEqual({d: (sorted(g["h"]), g.get("g")) for d, g in got.items()}, {"2026-12-26": (["1", "2"], ["妮妮-乙团"]), "2026-12-27": (["1", "2", "4"], None)})
        got = fin("出席成员:\n12月26日莫莫 琉璃\n12月27日莫莫 琉璃\n\n飞行嘉宾:\n12月26日 乙团Beta-妮妮 糖糖\n12月27日 乙团Beta-妮妮")
        self.assertEqual([g["g"] for g in got.values()], [["妮妮", "糖糖"], ["妮妮"]])
        self.assertEqual(sorted(one("👑甲团Alpha 261226莫莫生日场·限定团切👑\n⏰ 开售时间:12.26中午12:00截止\n🧸 甲团Alpha 4人全员出席")["h"]), ["1", "2", "3", "4"])
        for t, want in (("出席成员:莫莫、琉璃、特别飞行成员 妮妮Nini", ["妮妮Nini"]), ("出席成员:莫莫、琉璃\n惊喜嘉宾:妮妮", ["妮妮"])):
            got = one(f"12月26日 某某Fes\n{t}")
            self.assertEqual((sorted(got["h"]), got["g"], got.get("p")), (["1", "2"], want, None), t)
        got = one("📢- 2026.12.26\n📍某某剧场\n⚠️@莫莫Momo_甲团Alpha 本场缺席、@琉璃Ruri_甲团Alpha 本场不参与特典\n演出:1650 - 1710\n物贩:1720 - 1850 Meet B")
        self.assertEqual((sorted(got["h"]), got["x"], got["o"]), (["2", "3", "4"], ["1"], {"2": ""}))
        got = one("【某某 Air live】\n\n演出名单:❤️莫莫、💙琉璃\n飞行嘉宾:妮妮 @乙团_妮妮\n\n📅时间:2026.12.26\n❣️演出时间:13:45-14:00")  # 日期写在名单下面
        self.assertEqual((sorted(got["h"]), got["g"]), (["1", "2"], ["乙团_妮妮"]))
        got = one("2026.12.26\n出席成员:莫莫、琉璃+飞行|演出衣装&特典衣装:JK制服|演出时间:18:20-18:40")  # 几栏写成一行
        self.assertEqual((sorted(got["h"]), got.get("g"), got["w"]), (["1", "2"], None, "JK制服"))
        self.assertEqual(seat("♧出道月期间:2026.12.31~2027.01.31♣︎\n*因成员@莫莫Momo_甲团Alpha 个人行程安排,无法参加团队一月活动"), {})

    def test_clothes_of_the_twenty_fifth_round(self):
        wear = lambda t: {d: g.get("wear") for d, g in seats(t, AT, CREW, ["甲团Alpha"]).items()}
        self.assertEqual(wear("「某某之夜·活动预告」\n活动时间:12.26/12.27\n特典衣装:26号蓝色系/27号王道女仆"), {"2026-12-26": "蓝色系", "2026-12-27": "王道女仆"})
        for t, want in (("🌟本场演出及特典会,将是『❤️🖤🤍』主题", "红/黑/白"), ("🌟本场演出及特典会,将是『某某打歌服』主题", "某某打歌服"), ("本场主题服装👔:执事or女仆?总之欢迎回家", "执事or女仆"), ("当日服装:潜入?喫茶店女仆大作战", "潜入喫茶店女仆大作战")):
            self.assertEqual(wear(f"12.26 某某之夜\n出席成员:莫莫 琉璃\n{t}"), {"2026-12-26": want}, t)
        self.assertEqual(wear("12.26某某之夜衣装预告\n🤍水手服主题🤍\n出席成员:莫莫 琉璃"), {"2026-12-26": "水手服主题"})
        self.assertEqual(wear("12.26演出特典服装:打歌服3.0\n出席成员:莫莫 琉璃"), {"2026-12-26": "打歌服3.0"})

    def test_a_mark_that_opens_the_list(self):
        """「☀️ 出席成员:❄️🌻🔮」：行首那个图标每一行都用，也正好是其中一位的记号：不是说只有她一个人来。"""
        crew = [{**m, "s": s} for m, s in zip([*CREW, her(5, "小满", "", "白")], ["🍧", "🌻", "🔮", "", ""])]
        fin = lambda t: sorted(finish(seats(t, AT, crew, ["甲团Alpha"])["2026-12-26"], crew)["h"])
        self.assertEqual(fin("🗓️ 2026.12.26(六)\n🍧 出席成员:🌻🔮"), ["2", "3"])
        self.assertEqual(fin("🗓️ 2026.12.26(六)\n🍧 出席成员:🍧🌻🔮💠❄️"), ["1", "2", "3", "4", "5"])

    def test_hours_of_the_twenty_fifth_round(self):
        """第二十五轮盲测：地点跟在时间后面、只写了一颗「⏰」、没有终特。"""
        up = lambda t: stands(_group_only(f"12.26某某Fes\n{t}", CREW), AT, ["甲团Alpha"])["2026-12-26"]
        for t, want in (("⏰:14:20-14:40(终演后特典)", [None, None, "终", "", 860]),
                        ("演出时间:14:20-14:40\n⏰:19:00-20:30(终演后特典)", [1140, 1230, "终", "", 860]),
                        ("演出时间:14:30-14:50\nFANMEETING: 14:50-16:20(平)", [890, 980, "平", "", 870]),
                        ("⏰演出时间:21:20-21:40\n特典时间:19:00-20:30 无终特", [1140, 1230, "", "", 1280]),
                        ("🔘演出时间|21:10-21:30\n🔘特典时间|某某五楼A|终特", [None, None, "终", "某某五楼A", 1270]),
                        ("🔘演出时间|16:30-16:45\n🔘特典时间|平特 16:55-18:25 |B3-C", [1015, 1105, "平", "B3-C", 990]),
                        ("演出:1650 - 1710\n物贩:1720 - 1850 Meet B", [1040, 1130, "", "Meet B", 1010]),
                        ("【演出时间】14:40左右\n【特典时间】不开设特典\n【特典地点】无", [None, None, "无", "", 880]),
                        ("演出时间|16:00-18:00\n特典时间|终特18:30\n特典地点|某某银泰3F", [1110, None, "终", "某某银泰3F", 960]),
                        ("演出时间:19:20-19:40\n特典时间:20:00-21:30(场外走廊B,莫莫仅参加至21:00)", [1200, 1290, "", "场外走廊B", 1160]),
                        ("演出时间:20:20-20:35\n特典时间:20:40-21:40 店内", [1240, 1300, "", "店内", 1220])):
            self.assertEqual([x[:5] for x in up(t)], [want], t)
        got = stands(_group_only("🕐 2026.12.26 周六 14:40~15:00\n特典时间:平15:10-16:40", CREW), AT, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual([x[:5] for x in got], [[910, 1000, "平", "", 880]])
        late = seats("12月20日 某某漫展 (无特典环节)\n出席成员:莫莫、琉璃\n\n12月26日 某某之夜\n出席成员:莫莫、琉璃", AT, CREW, ["甲团Alpha"])
        self.assertEqual([*late], ["2026-12-26"])
        self.assertEqual(stands(_group_only("12月20日 某某漫展 (无特典环节)\n\n12月26日 某某之夜", CREW), AT, ["甲团Alpha"]).get("2026-12-26", []), [])

    def test_the_team_written_first(self):
        """嘉宾的账号「甲团_莫莫」：团名写在前面，不把她的名字当成团名。"""
        for a, want in (("甲团_莫莫", "甲团"), ("ALPHA_莫莫Momo", "ALPHA"), ("莫莫Momo_甲团", "甲团"), ("莫莫-甲-团", "甲-团"), ("莫莫", "")):
            self.assertEqual(_team_in({"a": a, "n": "莫莫", "r": "Momo"}), want, a)

    def test_a_day_in_the_same_frame_without_a_dot(self):
        """「🌸1226🌸」，后面一天写「🌸12.27🌸」：都是日子。"""
        text = "🌸1226🌸图1\n演出地点:某某剧场\n演出时间:20:20~20:40\n特典时间:21:10~22:30(终特)\n参与成员:莫莫/琉璃\n\n🌸12.27🌸 图2\n演出时间:15:40~16:00\n特典时间:16:20~17:50\n参与成员:全员"
        self.assertEqual({d: v[0][:3] for d, v in stands(text, AT, ["甲团Alpha"]).items()}, {"2026-12-26": [1270, 1350, "终"], "2026-12-27": [980, 1070, ""]})
        self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["here"], ["1", "2"])

    def test_a_clock_alone_and_perks_without_hours(self):
        """「🕒 18:46-18:58」单独一行，「⏰ 特典:平特 + 终特」没写几点：前面那个是上台。"""
        ends = {}
        got = stands("【Day1 · 12.26】\n🕒 18:46-18:58\n👗 某某风\n⏰ 特典:平特 + 终特\n\n【Day2 · 12.27】\n🕒 19:45-20:00\n⏰ 特典:平特", AT, ["甲团Alpha"], ends)
        self.assertEqual({d: [x[2] for x in v] for d, v in got.items()}, {"2026-12-26": ["平", "终"], "2026-12-27": ["平"]})
        self.assertEqual(ends, {"2026-12-26": {"1126": 1138}, "2026-12-27": {"1185": 1200}})

    def test_our_own_row_under_the_stage_label(self):
        """「演出时间:」下面两个团各一行，自己那行多了一个点，或者后面多写了外文。"""
        for name, mine in (("甲.团0", "甲团0"), ("甲团乙丙Φ-Order", "甲团乙丙")):
            ends = {}
            stands(f"12.26 某某Fes\n演出时间:\n丁团戊己:16:00-16:20\n{name} : 17:20-17:40\n特典时间:19:10-21:00", AT, [mine], ends)
            self.assertEqual(ends, {"2026-12-26": {"1040": 1060}}, name)
        self.assertEqual(stands("12.26 某某Fes\n演出时间:\n甲.团0 : 14:15-14:35\n特典时间:17:10-20:30", AT, ["甲团0"])["2026-12-26"][0][:2], [1030, 1230])

    def test_ways_of_writing_the_meeting(self):
        both = lambda text: stands(_group_only(text, CREW), AT, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual([x[:3] for x in both("12.26 某某Fes\n💃🏻: 13:30-13:45\n🕒:14:20-16:00(平)\n 17.00-(终)")], [[860, 960, "平"], [1020, None, "终"]])
        self.assertEqual([x[:3] for x in both("12.26 某某Fes\n🎤表演:14:40\n📷特典:平特15:30 终特:全场演出结束后")], [[930, None, "平"], [None, None, "终"]])
        self.assertEqual([x[:3] for x in both("12.26 某某Fes\n演出时间:12:45-13:00\n特典:平行特典13:15:17:00\n*成员@莫莫Momo_甲团 因个人行程原因仅参加演出前特典,12:00-12:35")], [[795, 1020, "平"]])
        self.assertEqual(both("12.26 某某Fes\n⏰演出时间:15:30-15:50|特典时间:16:10-17:40 特典位置:某歌5楼B桌")[0][:4], [970, 1060, "", "某歌5楼B桌"])
        self.assertEqual(both("🌙12.26又要和大家见面啦\n💃🏻: 14:10-14:30\n活动时间:15:00-17:00")[0][:3], [900, 1020, ""])

    def test_who_only_goes_on_stage(self):
        seat = lambda text: seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual(seat("12.26 某某Fes\n参与成员:莫莫 琉璃 云羽\n演出 13:45-14:00\n特典 终特(琉璃不参与,仅留切/电切)")["else"], {"2": ""})
        self.assertEqual(seat("时间:12.26\n演出成员:@莫莫Momo_甲团\n @琉璃Ruri_甲团\n @云羽Kumoha_甲团\n特典成员:❤️🩷\n表演时间:14:30-14:50")["else"], {"2": ""})
        self.assertEqual(seat("12.26 某某Fes\n出席:莫莫 琉璃 云羽\n演出时间:13:45-14:00\n特典时间:20:00-21:30(莫莫跟随乙团特典)")["else"], {"1": "乙团"})
        self.assertEqual(seat("12.26 某某Fes\n出席:全员\n特典:平行特典13:15:17:00\n*成员@莫莫Momo_甲团 因个人行程原因仅参加演出前特典,12:00-12:35")["else"], {"1": "~前特 12:00-12:35"})

    def test_a_second_list_under_the_meeting(self):
        """「特典时间」下面又列了一行「参与成员」：只有这几位参加特典。"""
        both = "12.26 某某Fes\n参与成员:❤️💙💛\n演出时间:13:45-14:00\n特典时间:20:00-21:30\n参与成员:❤️💛\n12.27 某某祭\n参与成员:❤️💙\n特典时间:20:00-21:30"
        got = seats(both, AT, CREW, ["甲团Alpha"])
        self.assertEqual(({u for u, t in got["2026-12-26"]["else"].items() if t == ""} & {"1", "2", "4"}, got["2026-12-27"].get("else")), ({"2"}, None))
        self.assertEqual(sorted(who(both)["2026-12-26"]["h"]), sorted(["莫莫", "琉璃", "可可"]))
        self.assertNotIn("else", seats("12.26 某某Fes\n演出时间:13:45-14:00\n特典时间:20:00-21:30\n参与成员:❤️💛", AT, CREW, ["甲团Alpha"])["2026-12-26"])  # 整条只有这一份名单
        crew = [{**m, "s": s} for m, s in zip(CREW, "🐲🐦🐉🐯")]  # 各用各的图标
        for row in ("参与成员:🐦🔥🐲", "终特成员:🐦🔥🐲", "参与成员:🐦🔥🐲(云羽和可可不参与甲团特典会)"):
            got = finish(seats(f"12.26 某某Fes\n参与成员:🐦🔥🐉🐯🐲\n演出时间:13:45-14:00\n特典时间:19:00-23:00\n {row}", AT, crew, ["甲团Alpha"])["2026-12-26"], crew)
            self.assertEqual((len(got["h"]), got["o"]), (4, {"3": "", "4": ""}), row)

    def test_the_same_meeting_written_for_two_lines(self):
        """「12.26 16:30-16:45」「12.26-27」都指到同一天：「平特+终特」只写一遍。"""
        got = stands("【12.25/12.26-27】\n演出时间:\n12.25 19:10-19:30\n12.26 16:30-16:45\n特典时间:平特+终特", AT - dt.timedelta(days=2), ["甲团Alpha"])
        self.assertTrue(got["2026-12-26"])
        self.assertTrue(all(len({str(x) for x in v}) == len(v) for v in got.values()), got)

    def test_only_the_meeting_outfit_that_day(self):
        """同一条里有「演出/特典服装为…」，也有只写「特典服装为…」的那天：那天台上穿什么没说。"""
        got = seats("12月26日 甲馆\n出席成员:全员\n演出时间 19:40-20:00\n*演出/特典服装为周年衣装\n\n12月27日 乙馆\n出席成员:全员\n演出时间 18:00-18:20\n*特典服装为新年私服1️⃣", AT, CREW, ["甲团Alpha"])
        self.assertEqual([got[d].get("wear") for d in ("2026-12-26", "2026-12-27")], ["周年衣装", None])
        self.assertEqual(seats("12月27日 乙馆\n出席成员:全员\n*特典服装为新年私服", AT, CREW, ["甲团Alpha"])["2026-12-27"]["wear"], "新年私服")

    def test_what_they_wear_on_stage(self):
        wear = lambda line: _dress(seats(f"12.26 某某Fes\n出席成员:莫莫 琉璃\n演出时间:13:45-14:00\n{line}", AT, CREW, ["甲团Alpha"])["2026-12-26"].get("wear", ""))
        for line, want in (("服装:🎤魔爪 📸私服", "魔爪"), ("演出&特典衣装:打歌服·4 & 私服", "打歌服·4"), ("演出&特典衣装:白色&蓝色系", "白色&蓝色系"), ("服装:演出(毛绒绒打歌服)特典(私服)", "毛绒绒打歌服"), ("👗:某某黑外套 (特典私服)", "某某黑外套"), ("特典时间2230-2400 后特 运动服", "运动服"), ("特典时间1800-1930 私服", "私服"), ("特典时间2030-2200 后特 打歌服1.5", "打歌服1.5"), ("👗:🍓衣装", "🍓衣装"), ("衣装:⬛️⬜️格", "黑白格")):
            self.assertEqual(wear(line), want, line)

    def test_a_guest_in_a_sentence_and_what_a_guest_wears(self):
        self.assertEqual(seats("🚄12月26日(六)某某Fes\n* @一只某某狗 将作为飞行嘉宾参加演出\nlive时间:16:40-17:00", AT, CREW, ["甲团Alpha"])["2026-12-26"]["guest"], ["一只某某狗"])
        self.assertNotIn("guest", seats("12.26在某某音乐厅\n出席成员:\n莫莫@莫莫Momo_甲团\n琉璃@琉璃Ruri_甲团\n\n本番演出服装:某某jk\n莫莫生日sp演出服装:\n– 助演嘉宾:莫莫应援衫\n– 莫莫:sp特殊衣装", AT, CREW, ["甲团Alpha"])["2026-12-26"])

    def test_her_new_account_name(self):
        """「@新账号名 momo」「momo@新账号名」：就是莫莫，不是另一位客人。"""
        for who in ("@某只躺獺 momo", "momo@某只躺獺"):
            got = seats(f"12.26\n👩: 琉璃、云羽、{who}\n💃🏻: 14:10-14:30", AT, CREW, ["甲团Alpha"])["2026-12-26"]
            self.assertEqual((sorted(got["here"]), got.get("guest")), (["1", "2", "3"], None), who)
        self.assertEqual(seats("12.26\n👩: 琉璃、云羽、momo@某某_乙团\n💃🏻: 14:10-14:30", AT, CREW, ["甲团Alpha"])["2026-12-26"].get("guest") or seats("12.26\n👩: 琉璃、云羽、momo@某某_乙团\n💃🏻: 14:10-14:30", AT, CREW, ["甲团Alpha"])["2026-12-26"].get("plus"), ["某某_乙团"])

    def test_one_list_above_a_birthday_show(self):
        """「参演:❤️💙🩷」写在最上面，第二天是「🎂某某生日sp」：两天都是她们。"""
        got = seats("本周开课情报\n参演:❤️💙🩷\n🌸 12.26某城 🍂某某运动会🍂\n⏰时间:20:00\n\n🌸12.27某城 🎂莫莫生日sp\n⏰live时间:13:45-14:00\n👗衣装:某某打歌服", AT, CREW, ["甲团Alpha"])
        self.assertEqual([got[d]["dots"] for d in ("2026-12-26", "2026-12-27")], [["❤", "💙", "🩷"]] * 2)


    def test_things_on_sale_are_not_a_show(self):
        """「主题/宿题】上架通知」「参与成员:」：卖的东西，不是哪天的演出。"""
        self.assertEqual(who("【甲团圣诞主题/宿题】上架通知🎄\n⏰上架时间12.26 18:30-12.30 18:30\n参与成员:💛❤️💙💕\n购买方式:见店内"), {})

    def test_her_own_perk_before_the_show(self):
        """寿星前特、赶车开的单人前特、括号里只有几位的前特：不是全团的。"""
        head = "12.26\n出席成员:全员\n{}\n演出时间:16:00-16:20\n特典时间:18:00-20:30"
        for x in ("寿星前特:12:30~13:30", "前特时间:14:30~15:30(莫琉)"):
            self.assertEqual(stands(_group_only(head.format(x), CREW), AT, ["甲团Alpha"]), {"2026-12-26": [[1080, 1230, "", "", 960]]}, x)
        text = head.format("").replace("\n\n", "\n") + "\n‼️莫莫由于赶车,开放单人队列前特14:00-15:30,后特仅参与团切环节。"
        self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["else"], {"1": "~前特 14:00-15:30"})
        self.assertEqual(stands(_group_only(text, CREW), AT, ["甲团Alpha"]), {"2026-12-26": [[1080, 1230, "", "", 960]]})

    def test_she_leaves_the_perk_early(self):
        """「(其中莫莫特典18:00结束🔚)」「⚠️因个人行程,💙将于14∶40结束特典」：只说她一个人。"""
        for x, u, t in (("(其中莫莫特典18:00结束🔚)", "1", "~18:00"), ("⚠️因个人行程,💙将于18∶00结束特典", "2", "~18:00")):
            text = f"12.26\n出席成员:莫莫💛❤️💙\n演出时间:16:40-17:00\n平行特典时间:17:00-18:30(平特A区)\n{x}"
            self.assertEqual(stands(_group_only(text, CREW), AT, ["甲团Alpha"]), {"2026-12-26": [[1020, 1110, "平", "A区", 1000]]}, x)
            self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["else"], {u: t}, x)

    def test_hearts_before_the_guests(self):
        """「出席成员:🤍💜@某某-乙团 @某某-丙团 @某某」：前面两颗心是自己人；「🖤🥒👿(飞行嘉宾)」：来客没写名字。"""
        got = who("12.26\n出席成员:💙💛@雨音_乙团 @露露_丙团 @某某_丁团\n演出时间:12:15-12:30")["2026-12-26"]
        self.assertEqual((got["h"], len(got["g"])), (["琉璃", "可可"], 3))
        got = who("12.26\n出席成员:💙💛@莫莫_甲团Alpha @琉璃_甲团Alpha @可可_甲团Alpha\n演出时间:12:15-12:30")["2026-12-26"]
        self.assertEqual((got["h"], got.get("g")), (["莫莫", "琉璃", "可可"], None))
        self.assertEqual(who("12.26\n出席成员:💙💛👿(飞行嘉宾)\n演出时间:14:00-14:25")["2026-12-26"]["h"], ["琉璃", "可可"])
        got = who("🎵出席小动物:\n莫莫🐑 琉璃🐰\n12.26\n🛩️限定飞行小动物:\n Kanon🐱 Maruru🐻 Yura🐭\n演出时间:15:40-16:00")["2026-12-26"]
        self.assertEqual(got["g"], ["Kanon", "Maruru", "Yura"])

    def test_a_leaf_and_a_secret(self):
        """「🍀💜」：四叶草是绿色的那位；「🍐🍇🍊+❓」：❓ 是还没公开的一位，不能凑成全员。"""
        crew = [her("1", "莫莫", "Momo", "紫", "莫莫_甲团"), her("2", "琉璃", "Ruri", "绿", "琉璃_甲团"), her("3", "云羽", "", "红", "云羽_甲团"), her("4", "可可", "", "白", "可可_甲团")]
        there = lambda t: finish(dict(seats(t, AT, crew, ["甲团Alpha"])["2026-12-26"]), crew).get("h", [])
        self.assertEqual(sorted(there("12.26\n出席成员:🍀💜\n演出时间:13:30-13:50")), ["1", "2"])
        self.assertNotEqual(len(there("12.26\n出席成员:🍐🍇🍊+❓\n演出时间:13:30-13:50")), 4)

    def test_stage_times_with_a_remark(self):
        """「live时间(含莫莫生日sp):」；「演出时间:14.00六楼某某」下一行又一处；「击掌时间」不是上台。"""
        on = lambda t: (ends := {}, stands(_group_only("12.26\n" + t, CREW), AT, ["甲团Alpha"], ends))[0].get("2026-12-26")
        self.assertEqual(on("⏰live时间(含莫莫生日sp):15:50-16:40\n📷特典时间:17:00-18:30"), {"950": 1000})
        self.assertEqual(on("演出时间:14.00六楼某某球\n 15:00~15:20(某某剧场)\n特典时间:15:40-17:10"), {"900": 920})
        self.assertEqual(on("演出时间:15:00~15:30\n击掌时间:15:30~16:00\n特典时间:17:00~18:00"), {"900": 930})
        self.assertEqual(on("排练时间:12:00-12:20\n演出时间:15:00~15:30\n特典时间:17:00~18:00"), {"900": 930})
        self.assertEqual(on("公开排练地点:某某剧场\n排练时间:11:00-11:15\n特典时间:13:30-15:30"), {"660": 675})

    def test_the_second_stage_has_its_own_perk(self):
        """一天赶两场，后一场只写「特典时间」：不补成终特。一场里隔了很久的那一段才是。"""
        text = "12.26\n演出时间:13:40-14:00\n特典时间:14:20-15:20 平特C\n\n12.26\n演出时间:19:25-19:45\n特典时间:20:05-21:35"
        self.assertEqual([r[2] for r in stands(text, AT, ["甲团Alpha"])["2026-12-26"]], ["平", ""])
        text = "12.26\n演出时间:16:00-16:20\n平特时间:16:20-17:30\n特典时间:20:50-22:50"
        self.assertEqual([r[2] for r in stands(text, AT, ["甲团Alpha"])["2026-12-26"]], ["平", "终"])

    def test_the_perk_cut_in_two_and_its_place(self):
        """「特典预计时间:17:30-20:30」下面拆成团切、特典：还是一段；特典在另一栋楼、写着哪张桌子。"""
        text = "12.26\n演出时间:15:40-16:00,特典预计时间:17:30-20:30,具体情况视现场情况定\n✨预计:团切:17:30-17:50\n 特典:17:50-20:30\n 电切预计:18:00-21:00"
        self.assertEqual(stands(_group_only(text, CREW), AT, ["甲团Alpha"]), {"2026-12-26": [[1050, 1230, "", "", 940]]})
        spot = lambda t: stands(_group_only("12.26\n演出时间:19:30-19:45\n" + t, CREW), AT, ["甲团Alpha"])["2026-12-26"][0][3]
        self.assertEqual(spot("特典时间:19:55-21:25(D桌)\n演出地点:某某路1398号\n🎬特典地点:上海市长宁区某某路1250号某某文化宫5楼"), "某某文化宫5楼D桌")
        self.assertEqual(spot("特典时间:演出后终特\n特典地点:1701 egg bar"), "1701 egg bar")
        self.assertEqual(spot("特典时段:20:15~21:45\n📷特典详情:中庭A桌,转场情况详见当日通知"), "中庭A桌")
        self.assertEqual([r[2] for r in stands(_group_only("12.26\n演出时间:13:50-14:10\n特典时间:仅留切|不参与特典", CREW), AT, ["甲团Alpha"])["2026-12-26"]], ["无"])

    def test_last_weeks_date_left_in(self):
        """「12.26(六)」下面又写「12.20(日)」：照抄上周的，说的是 27 日那个周日。"""
        text = "💠本周行程安排\n12.26(六)午场 聚八场\n👭出席成员:莫莫/琉璃\n⏰live时间:12:15-12:30\n👗衣装:黑白\n\n12.20(日) 聚八场\n👭出席成员:莫莫/可可\n⏰live时间:18:00-18:20\n👗衣装:水色"
        self.assertEqual({d: (g["h"], g["w"]) for d, g in who(text).items()}, {"2026-12-26": (["莫莫", "琉璃"], "黑白"), "2026-12-27": (["莫莫", "可可"], "水色")})

    def test_clothes_written_in_odd_ways(self):
        """日子写在衣装后面；「演出:生日T恤|特典:生日衣装」；「衣装是在p2基础上做加法哦」不是名字；同一天两场各穿各的。"""
        text = "参演:❤️💙💛\n12.26某某sp 12.27\n⏰Live时间:\n12.26:16:00-16:15\n12.27:16:00-16:20\n👗衣装:cosplay【甲/乙丙】(12.26号)🆕/公式服(12.27号)"
        self.assertEqual({d: g["w"] for d, g in who(text).items()}, {"2026-12-26": "cosplay 甲/乙丙", "2026-12-27": "公式服"})
        got = who("12.26\n👥 • 全员\n👚 • 演出:生日T恤|特典:生日衣装 / 私服\n演出时间:16:00-16:20")["2026-12-26"]
        self.assertEqual((got["w"], got.get("p")), ("生日T恤", None))
        self.assertNotIn("w", who("12.26\n出席成员:全员\n衣装是在p2基础上做加法哦\n演出时间:16:00-16:20")["2026-12-26"])
        text = "✨12月26日 周六\n『某某漫展』\n🧸演出成员:全员\n演出时间:14:20-14:40\n特典服装:打歌服1.0\n———\n✨12月26日 周六\n『某某 IDOL Fes -12.26场-』\n🧸演出成员:全员\n演出时间:17:00-17:20\n特典服装:狐仙"
        self.assertEqual([(a, g.get("wear")) for a, g in seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["two"]], [(860, "打歌服1.0"), (1020, "狐仙")])

    def test_a_guest_on_one_of_two_days(self):
        """「出席成员:」下面一天一行，「飞行嘉宾:」下面只写了其中一天。"""
        got = who("12月26日\n12月27日\n\n出席成员:\n12月26日 莫莫 琉璃\n12月27日 莫莫 云羽\n\n飞行嘉宾:\n12月26日 可可 某某Koi-雨音\n\n地点:\n12月26日\n某某剧场\n")
        self.assertEqual((got["2026-12-26"]["h"], got["2026-12-27"]["h"]), (["莫莫", "琉璃", "可可"], ["莫莫", "云羽"]))
    def test_cuts_sold_online_are_no_show(self):
        """「⏰12.27 12:30在微店开售」「参与成员:莫莫、琉璃」「宿题切90/张」：网上卖的，不是哪天的演出。写了演出时间、地点的照旧。"""
        for x in ("⏰12.27 12:30在微店开售\n参与成员:莫莫、琉璃\n圣诞宿题切价格90/张", "【限定拍立得】\n开售时间:\n2026年12月26日-12月31日\n参与成员:莫莫、琉璃", "主题切上架!\n🕐2026/12/27 21:00开售\n参与成员:全员",
                  "新年签绘宿题\n发售时间:12.27–12.31\n参与成员:❤️@莫莫Momo_甲团Alpha 💙@琉璃Ruri_甲团Alpha"):
            self.assertEqual(seats(text=x, at=AT, crew=CREW, names=["甲团Alpha"]), {}, x)
        got = who("🌟【甲团電切活動更新】 🌟\n\n【12.27日Lolita主题】\n\n【本次活动莫莫|琉璃|可可|三位參與】\n\n「购买渠道」:微店链接见评论区\n\n「贩卖截止时间」:12.26日晚上23:59\n\n「電切信息」:不填写默认仅拍立得")["2026-12-27"]
        self.assertEqual((got["h"], got["w"]), (["莫莫", "琉璃", "可可"], "Lolita主题"))  # 电切写明是哪天、什么主题的，就是那天来的人
        self.assertEqual(who("12月27日\n出席成员:莫莫、琉璃\n演出时间:13:00-13:20\n宿题切:当日微店12:30开售")["2026-12-27"]["h"], ["莫莫", "琉璃"])

    def test_her_last_stages_are_no_list(self):
        """「成员变动公告」「莫莫后续登台场次⏎12.27某地」：只说了她一个人还来哪几场。"""
        self.assertEqual(seats("【甲团Alpha成员变动公告】\n\n支援成员@云羽Kumoha_甲团Alpha 的支援期将于12.31届满。\n@琉璃Ruri_甲团Alpha 近期需要暂停活动休养。\n\n🪽云羽Kumoha后续登台场次\n\n12.26成都\n12.27成都\n\n🪽琉璃Ruri后续登台场次\n\n12.26成都", AT, CREW, ["甲团Alpha"]), {})

    def test_the_guest_with_a_mark_of_her_own(self):
        """「🕰️@某某 【飞行成员】」，接着「12.26北京·某某」「12.27北京某某」，最后一行「──❤️💙🩷💛🕰️──」：两天都是这些人，🕰️ 是飞行的。"""
        text = "❤️@莫莫Momo_甲团Alpha \n💙@琉璃Ruri_甲团Alpha \n🩷@云羽Kumoha_甲团Alpha \n💛@可可Koko_甲团Alpha \n🕰️@某某 【飞行成员】\n\n12.26北京·某某LiveHouse\n12.27北京某某空间\n\n──── ✩︎⸝❤️💙🩷💛🕰️ ･ ─────"
        got = who(text)
        self.assertEqual([(d, got[d]["h"], got[d]["g"]) for d in sorted(got)], [(d, ALL, ["某某"]) for d in ("2026-12-26", "2026-12-27")])
        self.assertNotIn("g", who(text.replace("──── ✩︎⸝❤️💙🩷💛🕰️ ･ ─────", "")).get("2026-12-26", {}))

    def test_a_meeting_of_her_own(self):
        """「见面会时间:12:00-14:00」下面「💛可可见面会时间:15:30-17:30」、「生日前特:13:30~14:30(莫莫)」：只有她一个人的，不算全团的。"""
        head = "12月26日\n出席成员:全员\n演出时间:16:15-16:30\n"
        for x, want in (("见面会时间:12:00-14:00\n💛可可见面会时间:15:30-17:30", [(720, 840)]), ("生日前特:13:30~14:30(莫莫)\n特典时间:16:40-18:30", [(1000, 1110)]), ("粉丝见面会时间:17:00-18:00\n见面会地点:大厅", [(1020, 1080)])):
            self.assertEqual([tuple(r[:2]) for r in stands(_group_only(head + x, CREW), AT, ["甲团Alpha"])["2026-12-26"]], want, x)

    def test_only_until_then(self):
        """「特典时间:18:15-19:45(莫莫仅特到19:15)」「(莫莫特到20点)」：她一个人先走。"""
        for said, till in (("莫莫仅特到19:15", "~19:15"), ("莫莫只能特到19.15", "~19:15"), ("莫莫特到20点", "~20:00"), ("莫莫特到19点半", "~19:30")):
            got = who(f"12月26日\n出席成员:全员\n特典时间:18:15-20:45({said})")["2026-12-26"]
            self.assertEqual(got["o"], {"1": till}, said)

    def test_some_minutes_after_the_stage(self):
        """「平特时间:下台后20分钟开始」：前面写了几点下台，就算得出几点开始。"""
        read = lambda t: [x[:5] for x in stands(t, AT, ["甲团Alpha"])["2026-12-26"]]
        self.assertEqual([x[:3] for x in read("12月26日\n演出时间:20:18-20:43\n平特时间:下台后20分钟开始\n终特时间:22:00-23:00")], [[1263, None, "平"], [1320, 1380, "终"]])
        self.assertEqual(read("12月26日\n演出时间:20:20-20:40\n特典时间:约于演出结束后20分钟开始(位置见图)")[0][0], 1260)
        self.assertEqual(read("12月26日\n演出时间:10:45-11:05\n特典时间: 平特:演出后40min(场外)\n终特:(时间待定)")[0], [705, None, "平", "场外", 645])
        self.assertEqual(read("12月26日\n演出时间:预计15:20-15:40(地偶表演环节13:40开始,以现场时间为准)\n特典时间:演出结束后20分钟开始")[0][0::4], [960, 920])
        self.assertEqual(stands("12月26日\n演出时间:20:20\n平特时间:演出结束后50分钟左右开始特典", AT, ["甲团Alpha"]), {})

    def test_the_whole_date_in_the_stage_line(self):
        """「演出时间:2026年12月26日(周六) 17:00-17:30」：带着年份，也是上台几点。"""
        for day in ("2026年12月26日 ", "2026年12月26日(周六) ", "2026年12月26日\n", "12月26日 ", "2026.12.26 "):
            self.assertEqual(stands(f"演出时间:{day}17:00-17:30\n特典时间:18:30-20:00", AT, ["甲团Alpha"])["2026-12-26"][0][4], 1020, day)

    def test_her_birthday_slot(self):
        """「演出时间:16:00~16:20」下一行「生日时间:17:20~17:50」：是她一个人的环节。"""
        ends = {}
        self.assertEqual(stands("12月26日\n演出时间:16:00~16:20\n生日时间:17:20~17:50\n特典时间:18:00~20:30", AT, ["甲团Alpha"], ends)["2026-12-26"][0][4], 960)
        self.assertEqual(len(ends["2026-12-26"]), 1)

    def test_not_after_the_last_song(self):
        """「※ 成员@可可 因工作需要,不参加终演后特典会」：只上台；另外还有平特的，是只参加平特。"""
        tail = "\n※ 成员可可因工作需要,不参加终演后特典会,仅保留留切及现场部分售卖拍立得"
        said = lambda t: [*who(t)["2026-12-26"]["o"].values()]
        self.assertEqual(said("12月26日\n出席成员:全员" + tail), [""])
        self.assertEqual(said("12月26日\n出席成员:全员\n平特时间:15:00-16:00" + tail), ["~平特"])

    def test_a_guest_with_her_team(self):
        """「飞行嘉宾:天天 某某团-雨音」：后面那个是一位，不是一个团加一个人。"""
        with mock.patch("radar.cast._homes", lambda: {"某某团beta": "1"}):
            self.assertEqual({*who("12月26日\n出席成员:莫莫 琉璃\n飞行嘉宾:天天 某某团Beta-雨音")["2026-12-26"]["g"]}, {"天天", "雨音-某某团Beta"})
            self.assertEqual(who("12月26日\n出席成员:莫莫 琉璃\n飞行嘉宾:雨音-某某团Beta")["2026-12-26"]["g"], ["雨音-某某团Beta"])

    def test_only_when_it_starts(self):
        """「表演时间:15:00」没写几点下台，也记下几点上台；写着几点入场的是整场几点开演。"""
        got = stands("本周演出情报\n12月27日\n参演人员:❤️💛\n表演时间:14:00\n特典时间:15:30\n服装:圣诞", AT, ["甲团Alpha"])
        self.assertEqual(got, {"2026-12-27": [[930, None, "", "", 840]]})
        got = stands("12月27日 某某Fes\n前特:16:00-17:30\n演出时间:18:00\n后特:20:30", AT, ["甲团Alpha"])["2026-12-27"]
        self.assertEqual([x[4] for x in got], [1080, 1080])
        self.assertEqual(_lone_starts("12月27日 某某Fes\n入场时间:18:30\n演出时间:19:00", AT), {})
        self.assertEqual(_lone_starts("12.27 某某漫展\n舞台时间:15:00左右\n出席成员:❤️💛\n\n12.28 某某Fes\n演出时间:13:00\n门票:无料", AT), {"2026-12-27": 900})

    def test_who_skips_the_meeting(self):
        g = who("12月26日 某某Fes\n👤 @莫莫Momo_甲团Alpha 、@琉璃Ruri_甲团Alpha 、@云羽Kumoha_甲团Alpha\n※ 成员@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha 因个人原因缺席特典环节,电切预约开放至12/26 16:00")["2026-12-26"]
        self.assertEqual((g["h"], g["o"]), (["莫莫", "琉璃", "云羽"], {"1": "", "2": ""}))

    def test_both_kinds_with_a_name_or_a_clock(self):
        got = stands("时间:2026.12.26\n演出时间:16:50-17:10\n特典时间:平特(莫莫)+终特", AT, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual([x[2] for x in got], ["平", "终"])
        got = stands("时间:2026.12.26\n演出时间:14:00-14:20\n物贩时间:演出后平特:15:00-终特", AT, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual([(x[0], x[2]) for x in got], [(900, "平"), (None, "终")])

    def test_the_place_after_a_bar_or_in_brackets(self):
        got = stands("12月26日 某某Fes\n🔘演出时间|18:55-19:15\n🔘特典时间|19:30-21:00|B3层", AT, ["甲团Alpha"])
        self.assertEqual(got, {"2026-12-26": [[1170, 1260, "", "B3层", 1135]]})
        got = stands("12月26日 某某Fes\n演出时间:13:45-14:05\n特典时间:14:15-16:15【本场仅平行特典/平特B区】", AT, ["甲团Alpha"])
        self.assertEqual(got, {"2026-12-26": [[855, 975, "平", "B区", 825]]})

    def test_hearts_after_the_meeting_time(self):
        self.assertEqual(sorted(who("♰.甲团Alpha.♰\n特典会开始啦~\n特:17.40-19.10 ❥💙💛💗🐈⬛\n电:18:40-19:10")["2026-12-25"]["h"]), ["云羽", "可可", "琉璃", "莫莫"])

    def test_what_she_wears_after_the_clock(self):
        text = "12月26日 某某Fes\n演出时间18:40-19:00 cosplay\n特典时间1910-2040 cosplay 物贩a"
        self.assertEqual(who(text)["2026-12-26"]["w"], "cosplay")
        self.assertEqual(stands(text, AT, ["甲团Alpha"]), {"2026-12-26": [[1150, 1240, "", "A区", 1120]]})

    def test_whose_tickets_are_sold(self):
        self.assertEqual(who("🫧福利更新通知🫧\n活动开始时间为12月26日11点起,官方微店会新上架特典券:\n30张券 售价1425(95折)\n可购买成员为:\n莫莫、琉璃、云羽\n具体规则如下:"), {})

    def test_who_is_left_on_which_day(self):
        got = who("由于个人原因@云羽Kumoha_甲团Alpha 无法出演12.25/26/27三天的演出,25/27仅@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha 出演,26@莫莫Momo_甲团Alpha @可可Koko_甲团Alpha @琉璃Ruri_甲团Alpha 出演")
        self.assertEqual({d[5:]: sorted(g["h"]) for d, g in got.items()}, {"12-25": ["琉璃", "莫莫"], "12-26": ["可可", "琉璃", "莫莫"], "12-27": ["琉璃", "莫莫"]})

    def test_the_team_is_not_one_of_them(self):
        """只有一位的名字全是字母：团名写在大家的账号里，别当成她。"""
        crew = [{**m, **({"n": "Ruri", "r": ""} if m["u"] == "2" else {})} for m in CREW]
        for text, name in (("12.26✨ 甲团新体制请多多指教\n▫️10 分钟结束,切换单人队列特典;\n 可至摊位兑换单人手机合影一张。\n甲团Alpha_#甲团alpha#", "甲团Alpha_"),
                           ("活动时间|12.26日当天见面期间\n#甲团Alpha#甲团Alpha", "甲团Alpha_Official")):
            self.assertEqual(seats(text, AT, crew, [name]), {}, name)

    def test_another_teams_stage_clothes(self):
        self.assertEqual(_dress("@乙团_Official 打歌服"), "乙团 打歌服")
        out = seats("12月26日\n出席成员:莫莫、琉璃\n演出时间:18:00-18:20\n特典时间:18:40-20:10(平特)\n(莫莫本场不随甲团Alpha特典)", AT, CREW, ["甲团Alpha"])
        self.assertEqual(who("12月26日\n出席成员:莫莫、琉璃\n演出时间:18:00-18:20\n特典时间:18:40-20:10(平特)\n(莫莫本场不随甲团Alpha特典)")["2026-12-26"]["o"], {"1": ""}, out)

    def test_a_date_is_no_outfit(self):
        self.assertFalse(who("👔 12/26 特典会\n今日は制服コーデ。").get("2026-12-26", {}).get("w"))

    def test_very_long_gaps(self):
        with mock.patch("radar.parser.log.warning") as said:
            for gap in (" " * 3000, "\n" * 3000, "\n " * 1500):
                t = f"12月26日 某某Fes{gap}出席成员:莫莫、琉璃\n演出时间:13:00-13:20\n特典时间:14:00-15:00"
                self.assertEqual(len(seats(t, AT, CREW, ["甲团Alpha"])["2026-12-26"]["here"]), 2)
                self.assertTrue(stands(t, AT, ["甲团Alpha"]))
        said.assert_not_called()

    def test_two_teams_by_their_hearts(self):
        """「参与成员:」下面「@甲团Alpha 💛💙🩷」「@乙团Beta 🤍❤️💜」：只算自己那一行。"""
        text = "【甲团&乙团 万圣节off会】\n🎃时间:2026年12月26日 13:00-20:00\n🎃地点:某某轰趴别墅(某某店)\n\n🎟️购票链接:网页链接\n\n参与成员:\n@甲团Alpha 💛💙🩷\n@乙团Beta 🤍❤️💜"
        self.assertEqual(who(text)["2026-12-26"]["h"], ["可可", "琉璃", "云羽"])

    def test_the_last_round_is_hers_alone(self):
        """「特典时间:平特+终特(仅莫莫)」：别的人只到平特。"""
        got = who("12月26日\n出席成员:全员\n演出时间:16:15-16:30\n特典时间:平特+终特(仅莫莫)")["2026-12-26"]
        self.assertEqual((got["h"], got["o"]), (ALL, {"2": "~平特", "3": "~平特", "4": "~平特"}))
        for t in ("特典时间:D区 17:10-19:10,终演特典 20:50-22:50(终特仅莫莫)", "特典时间:17:10-19:10、终特 20:50-22:50（仅莫莫参加）", "平特 17:10-19:10\n终演特典 20:50-22:50(终特仅莫莫)"):  # 两段都写着几点到几点
            got = who(f"12月26日\n出席成员:全员\n演出时间:19:10-19:30\n{t}")["2026-12-26"]
            self.assertEqual((got["h"], got.get("o")), (ALL, {"2": "~平特", "3": "~平特", "4": "~平特"}), t)
        for t in ("特典时间:17:10-19:10,终特 20:50-22:50(仅留切)", "特典时间:17:10-19:10,终特 20:50-22:50(终特仅限团切)"):
            self.assertFalse(who(f"12月26日\n出席成员:全员\n演出时间:19:10-19:30\n{t}")["2026-12-26"].get("o"), t)

    def test_on_at(self):
        """「甲团Alpha出场时间:16:40-17:00」是上台时间；写的是别的团，就不是。「演出1130-1150 打歌服1.0」后面是衣装。「🧡之夜」的爱心是名字里的字。"""
        ends = lambda x: [r[4] for r in stands(x, AT, ["甲团Alpha"])["2026-12-26"]]
        self.assertEqual(ends("12月26日\n甲团Alpha出场时间:16:40-17:00\n特典:平特,17:00-18:30"), [1000])
        self.assertEqual(ends("12月26日\n乙团Beta出场时间:16:40-17:00\n特典:平特,17:00-18:30"), [None])
        self.assertEqual(seats("12月26日\n演出1130-1150 打歌服1.0\n特典1245-1425 平特B 蓝色主题", AT, CREW, ["甲团Alpha"])["2026-12-26"]["wear"], "打歌服1.0")
        self.assertEqual(who("12月26日\n出席成员:全员\n主题衣装:🧡之夜")["2026-12-26"]["w"], "🧡之夜")

    def test_one_mark_for_every_row(self):
        """成员表每一行开头都是同一个图标：用核对过的那本里每个人自己的。"""
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("nowhere"))
        cast.book = {"7": [[m["u"], m["a"], m["n"], m["r"], m["c"], "", 0, "", s] for m, s in zip(CREW, "🍐🥬🍊🍠")]}
        cast.keep("7", [{**m, "s": "🎙"} for m in CREW])
        self.assertEqual([m.get("s") for m in cast.rows("7")], [*"🍐🥬🍊🍠"])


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

    def test_a_short_schedule_keeps_the_guest(self):
        """情报里写明了飞行嘉宾；后来的行程表上只有一句「1.1厦门 全员」：嘉宾照旧。单独一天的新名单没提她，照新的。"""
        d, x = self.day[5:].replace("-", "."), (now().date() + dt.timedelta(days=9)).strftime("%m.%d")
        tell = lambda text, u, ago: self.cast.hear(self.post(text, url=f"https://weibo.com/7/{u}", at=now() - dt.timedelta(hours=ago)))
        seat = lambda: json.loads(self.store.meta("seat:7"))[self.day]
        tell(f"{d}\n出席成员:全员\n飞行嘉宾:@小治_丙团\n演出时间:13:00-13:20", "a", 9)
        self.assertEqual(seat()["guest"], ["小治_丙团"])
        tell(f"行程\n{d}厦门 全员\n{x}福州 全员", "b", 5)
        self.assertEqual((seat()["k"][-1], [*seat()["fly"]], seat()["all"]), ("b", ["小治_丙团"], 1))

    def test_a_member_who_belongs_to_two_groups(self):
        """来兼任的账号叫「小乙团-莫莫」，前半截是她本来的团：名字照那边成员表上的写。账号叫「Zero_甲团」、另有一个团叫 Zero 的，她就叫 Zero。"""
        self.cast.homes = mock.Mock(of=lambda n: {"甲团Alpha": "7", "甲团": "7"}.get(n), known={"甲团alpha": "7", "小乙团beta": "8", "zero": "9"})
        self.cast.keep("8", [her(5, "莫莫", "Momo", "粉", "小乙团-莫莫"), her(6, "琉璃", "Ruri", "蓝")])
        self.cast.keep("9", [her(6, "琉璃", "Ruri", "蓝")])
        self.cast.keep("7", [*CREW[1:], her(5, "小乙团", "", "蓝", "小乙团-莫莫"), her(8, "Zero", "", "绿", "Zero_甲团"), her(9, "小乙团", "", "白", "小乙团-可乐")])
        self.assertEqual([(m["n"], m["r"], m["c"]) for m in self.cast.crew("7")][3:], [("莫莫", "Momo", "蓝"), ("Zero", "", "绿"), ("小乙团", "", "白")])

    def test_ill_in_both_of_her_groups(self):
        """莫莫在甲团也在乙团：甲团说她「因身体原因无法出席」，乙团那天也标上；行程撞了的不算。乙团后来的名单上有她的，听名单。"""
        d = self.day[5:].replace("-", "."); m = dt.date.fromisoformat(self.day)
        self.cast.keep("8", [CREW[0], her(9, "可乐", "", "白")]); me = CREW[0]["u"]
        seat = lambda: self.cast._load("seat:8").get(self.day)
        tell = lambda why, ago, **o: self.cast.hear(self.post(f"因成员莫莫{why},无法出席{m.month}月{m.day}日的演出。", at=now() - dt.timedelta(hours=ago), url=f"https://weibo.com/7/{ago}", **o))
        tell("行程原因", 9); self.assertIsNone(seat())
        tell("身体原因", 8); self.assertEqual(seat()["away"], [me])
        self.cast.hear(self.post(f"{d} 某某现场\n出席成员:可乐 莫莫\n演出时间:13:00-13:20", at=now() - dt.timedelta(hours=7), uid="8", author="乙团", url="https://weibo.com/8/b"))
        self.assertEqual((sorted(seat()["here"]), seat().get("gone")), (sorted([me, "9"]), None))
        tell("身体原因", 9); self.assertIsNone(seat().get("gone"))  # 比名单早的
        tell("身体原因", 6); self.assertEqual(seat()["gone"], [me])
        ours = lambda ago: self.cast.hear(self.post(f"@莫莫Momo_甲团Alpha 因身体不适不参加{m.month}月{m.day}日甲团Alpha的演出和特典环节,给您带来不便,非常抱歉!", at=now() - dt.timedelta(hours=ago), url=f"https://weibo.com/7/{ago}"))
        ours(5); self.assertIsNone(seat().get("gone"))  # 点明了是甲团的演出：乙团那边她照旧来，先前划掉的收回来
        self.assertIn(me, self.cast._load("seat:7")[self.day]["away"])
        self.cast.hear(self.post(f"【公告】莫莫因身体原因,无法出席{m.month}月{m.day}日的演出。", at=now() - dt.timedelta(hours=4), uid="8", author="乙团", url="https://weibo.com/8/c"))
        ours(3); self.assertEqual(seat()["gone"], [me])  # 乙团自己也说了她来不了

    def test_news_about_today_is_marked(self):
        """今天要演的团新说了特典时间、出席：记下来，扫描早点收尾。同一条再听一遍、几个小时前的帖、说明天的，都不算。"""
        today = now().date()
        self.cast.plan([{"id": n, "date": (today + dt.timedelta(days=n)).isoformat(), "start": "13:00", "city": "广州", "lineup": ["甲团Alpha", "乙团"]} for n in (0, 1)], {"广州"})

        tick = iter(range(60, 0, -5))  # 一条比一条晚几秒

        def heard(day, perk, who="❤️💙", ago=0):
            self.cast.fresh = 0.0
            self.cast.hear(self.post(f"{day.month}.{day.day} 某某现场\n出席成员:{who}\n演出时间:13:00-13:20\n特典时间:{perk}", at=now() - dt.timedelta(hours=ago, seconds=next(tick))))
            return bool(self.cast.fresh)
        self.assertFalse(heard(today + dt.timedelta(days=1), "14:00-15:00"))
        self.assertFalse(heard(today, "14:00-15:00", ago=5))
        self.assertTrue(heard(today, "14:30-15:30"))
        self.assertFalse(heard(today, "14:30-15:30"))
        self.assertTrue(heard(today, "14:30-15:30", who="❤️"))

    def test_looked_for_again_once_the_way_is_better(self):
        """名单上还没认出来的人，四天才再找一次；找人的办法改进以后，这几天就要来的马上再找。"""
        self.store.meta("her-on:丁丁", (now() - dt.timedelta(hours=9)).isoformat()); self.cast._unknown = lambda u: ["丁丁"] if u == "7" else []
        for hours, want in ((12, False), (1, True)):
            with mock.patch("radar.cast.FACE_AT", (now() - dt.timedelta(hours=hours)).isoformat()[:16]):
                self.assertEqual(("face", "7|丁丁") in self.cast.due(), want)

    def test_back_in_the_preview_of_the_week(self):
        """暂休通知没写到哪天；一周以后「本周放映预告」下面一行一位又点到她：回来了。旁边标着 💤 的没回来；普通帖子里 @ 到的不算。"""
        rest = lambda: self.cast._load("naps")["7|2"][1]
        ats = lambda *s: "\n".join(f"🎞️@{n}_甲团Alpha {h}" for n, h in zip(("莫莫Momo", "琉璃Ruri", "云羽Kumoha"), s))
        week = lambda head, body, **o: self.post(f"🌇 | about\n\n{head}\n\n{body}\n\n1.2 ✨某某现场\n演出时间:18:10-18:30", at=AT, **o)
        self.cast._save("naps", {"7|2": ["2026-09-06", "", [], "2026-09-06T21:18:58"]})
        for p in (week("🎥 本周放映预告", ats("❤️", "💙 💤", "🩷")), week("今天的合照", ats("❤️", "💙", "🩷")), week("🎥 本周放映预告", ats("❤️", "💙", "🩷"), made=AT - dt.timedelta(days=60))):
            self.cast.nap(p)
            self.assertEqual(rest(), "")
        self.cast.nap(week("🎥 本周放映预告", ats("❤️", "💙", "🩷")))
        self.assertEqual(rest(), "2026-12-24")
        self.cast._save("naps", {"7|2": ["2026-12-20", "", [], "2026-12-22T21:18:58"]})  # 刚说的暂休，预告的格式还没改
        self.cast.nap(week("🎥 本周放映预告", ats("❤️", "💙", "🩷")))
        self.assertEqual(rest(), "")

    def test_whose_mark_is_it(self):
        """名单上写的是「♣️⭐️🍀」，成员表上没有图标：去她的简介、介绍帖里找「红色梅花担当♣️」，剩一个图标、一个人的就是她。"""
        self.cast._save("seat:7", {self.day: {"dots": ["♣", "⭐", "🍀"], "k": "https://weibo.com/7/a", "t": now().isoformat()}})
        self.assertEqual(self.cast.odd_marks("7"), {"♣", "⭐", "🍀"})
        self.assertEqual([x for x in self.cast.due() if x[0] == "sign"], [("sign", f"7|{u}") for u in "123"])
        bios, said = {"1": "甲团红色梅花担当♣️//勿私信", "4": "祝你每天开心"}, {"琉璃Ruri": [("2", "甲团 蓝色星星⭐️担当\n\n琉璃不讲理")], "云羽Kumoha": [("7", "【新公式照】\n@云羽Kumoha_甲团Alpha\n应援担当花色:粉色🍀")]}
        wb = mock.Mock()
        wb.profile.side_effect = lambda u: {"uid": u, "bio": bios.get(u, "")}
        wb.search.side_effect = lambda q: [self.post(t, uid=u) for u, t in said.get(q.split("_")[0], ())]
        for u in "1234":
            self.cast.do(wb, "sign", f"7|{u}")
        self.assertEqual([m.get("s") or "" for m in self.cast.crew("7")], ["♣", "⭐", "🍀", ""])
        got = finish(self.cast._load("seat:7")[self.day], self.cast.crew("7"))
        self.assertEqual((sorted(got["h"]), got.get("q")), (["1", "2", "3"], None))
        self.assertEqual([x for x in self.cast.due() if x[0] == "sign"], [])
        self.cast.keep("7", [{**m, "s": s} for m, s in zip(CREW, ("♣", "⭐", "", "🐾"))])
        self.cast.learn(self.post("甲团 紫色担当✨生日快乐 @莫莫Momo_甲团Alpha"))
        self.assertEqual([m["s"] for m in self.cast.crew("7")], ["♣", "⭐", "🍀", "🐾"])  # 只剩她一个
        for text in ("今天是我们的紫色担当@甲 的生日\n一起庆祝吧🎉🍰", "紫色担当💜✨", "🍀给你一颗带来好运的四叶草"):
            self.assertEqual(emblems(text), set(), text)

    def test_the_same_mark_before_everyone(self):
        """成员表每一行开头都是「🎙️ 01」：不是哪一位的图标，不能盖掉各人的 🍐。"""
        self.cast.keep("7", [{**m, "s": "🎙"} for m in CREW])
        self.assertEqual({m.get("s") for m in self.cast.crew("7")}, {""})
        self.cast.keep("7", [{**m, "s": s} for m, s in zip(CREW, "🍐🎙🎙🎙")])
        self.assertEqual([m.get("s") for m in self.cast.crew("7")], [*"🍐🎙🎙🎙"])

    def test_two_accounts_of_the_same_member(self):
        self.cast.keep("7", [*CREW, her(9, "琉璃", "Ruri"), her(10, "琉璃", "Lapis"), her(11, "小新", ""), her(12, "小新", "")])
        self.assertEqual([m["u"] for m in self.cast.crew("7")], ["1", "2", "3", "4", "10", "11", "12"])

    def test_the_old_version_of_an_edited_post(self):
        """改过的那一版听过以后，搜索里还会一直搜到旧的那一版：不再听。"""
        p = lambda n, h, text: {**self.post(text, at=now() - dt.timedelta(hours=9 - h), id=f"wb:9:{n}"), "url": "https://weibo.com/7/x"}
        old = p(0, 0, f"{self.md()} 演出情报\n出席成员:莫莫 琉璃\n演出时间:15:00-15:20\n特典时间:15:30-17:30\n地点:???")
        new = p(1, 5, f"{self.md()} 演出情报\n出席成员:莫莫 琉璃 云羽\n演出时间:16:00-16:20\n特典时间:16:30-17:30\n地点:又又中心")
        look = lambda: [json.loads(self.store.meta(f"{k}:7") or "{}") for k in ("stand", "seat", "trip")]
        self.cast.hear(old)
        was = look()
        self.cast.hear(new)
        now_ = look()
        self.assertNotEqual(was, now_)
        self.assertEqual(now_[2]["days"][self.day][1], "又又中心")
        self.cast.hear(old), self.cast.route(old)
        self.assertEqual(look(), now_)

    def test_a_notice_about_a_guest_beside_the_list(self):
        """飞行嘉宾的公告只说请来谁、来哪几场：跟当天的名单放在一起，先发后发都一样；公告改了、不说那天了，就拿掉。"""
        d = dt.date.fromisoformat(self.day); md = f"{d.month}.{d.day}"
        fly = f"飞行嘉宾解禁\n欢迎 @阿又_乙团Beta 作为飞行嘉宾参与甲团的演出\n✈️参与场次:\n%s成都\n期待"
        told = lambda: (lambda g: (len(g["h"]), g.get("g")))(finish(self.cast._load("seat:7")[self.day], CREW))
        self.cast.hear(self.post(fly % md, url="https://weibo.com/7/f"))
        self.cast.hear(self.post(f"{md}\n演出时间:14:30-14:45\n出席成员:莫莫 琉璃", url="https://weibo.com/7/l")); self.assertEqual(told(), (2, ["阿又_乙团Beta"]))
        self.cast.hear(self.post(fly % md, url="https://weibo.com/7/f")); self.assertEqual(told(), (2, ["阿又_乙团Beta"]))
        self.cast.hear(self.post(f"{md}\n演出时间:14:30-14:45\n出席成员:莫莫 琉璃 可可", url="https://weibo.com/7/l")); self.assertEqual(told(), (3, ["阿又_乙团Beta"]))

    def test_the_time_she_took_back(self):
        """情报先写了特典时间，后来整条改成「待更新」：旧的时间不留着。没显示全的、别的帖子说的，不动。"""
        d = dt.date.fromisoformat(self.day); say = f"{d.month}.{d.day}\n演出时间:14:30-14:45\n特典时间:%s\n出席成员:全员"
        load = lambda: [x[:2] for v in self.cast._load("stand:7").values() for x in v["v"] if x[0]]
        self.cast.hear(self.post(say % "15:00-17:00")); self.assertEqual(load(), [[900, 1020]])
        self.cast.hear(self.post(say % "待更新" + " ...全文")); self.assertEqual(load(), [[900, 1020]])
        self.cast.hear(self.post(say % "待更新", url="https://weibo.com/7/b")); self.assertEqual(load(), [[900, 1020]])
        self.cast.hear(self.post(say % "待更新")); self.assertEqual(load(), [])

    def test_a_team_we_know_before_she_is_billed(self):
        """核对过主页的团，还没进哪一场的阵容，也先把特典时间记下来；不认识的号不记。"""
        d = dt.date.fromisoformat(self.day); say = f"{d.month}.{d.day}\n演出时间:14:30-14:45\n特典时间:15:00-17:00\n出席成员:小明 小红"
        self.homes.known = {"丙团": "9"}
        cast = Cast(self.store, self.homes, Path("nowhere"))
        for u in ("9", "10"):
            cast.hear(self.post(say, uid=u, author="丙团", url=f"https://weibo.com/{u}/a"))
        self.assertEqual([[*cast._load(f"stand:{u}")] for u in ("9", "10")], [[self.day], []])

    def test_a_named_show_without_a_date(self):
        """通篇没有日期，只写了「【某某偶像之夜】某剧场」：这个团接下来只有一天的演出叫这个名字，说的就是那天。"""
        a, b = (now().date() + dt.timedelta(days=n) for n in (3, 4))
        text = "【某某偶像之夜】聚一场八号馆\n👭出席成员:莫莫/琉璃\n⏰live时间:18:40-19:00\n📷特典时间:19:20-20:50"
        show = lambda d, name: {"id": d.day, "date": d.isoformat(), "start": "13:00", "city": "上海", "title": name, "lineup": ["甲团Alpha", "乙团"]}
        self.cast.plan([show(a, "2026某某偶像之夜 in 上海"), show(b, "另一场 Fes")]); self.cast.hear(self.post(text))
        self.assertEqual([sorted(self.cast._load(k)) for k in ("stand:7", "seat:7")], [[a.isoformat()]] * 2)
        for k in ("stand:7", "seat:7"):
            self.store.meta(k, "{}")
        self.cast.plan([show(a, "2026某某偶像之夜 in 上海"), show(b, "2026某某偶像之夜 in 广州")]); self.cast.hear(self.post(text))
        self.assertEqual({*self.cast._load("stand:7")} & {a.isoformat(), b.isoformat()}, set())

    def md(self):
        return f"{int(self.day[5:7])}.{int(self.day[8:])}"

    def test_the_same_post_moved_to_another_day(self):
        """同一条重读，说的已经是另一天了：以前记错的那天去掉；只露出前半截的不算。"""
        a, b = now().date() + dt.timedelta(days=1), now().date() + dt.timedelta(days=2)
        say = lambda d, more="": self.cast.hear(self.post(f"{d.month}.{d.day}\n演出时间:14:00-14:20\n特典时间:14:40-16:10{more}", url="https://weibo.com/7/same"))
        days = lambda: sorted(json.loads(self.store.meta("stand:7")))
        say(a); say(b, " ...全文")
        self.assertEqual(days(), [a.isoformat(), b.isoformat()])
        say(b)
        self.assertEqual(days(), [b.isoformat()])

    def test_the_marks_of_each_member(self):
        """行程里代表成员的小图标和颜色：只有她一个人用的才算；名字后面凑账号的字母不写。"""
        self.cast._save("crew:7", [her(1, "莫莫", "Momo", "红"), {**her(2, "琉璃", "sss", "蓝"), "s": "🍚"}, {**her(3, "小昼", "", "粉"), "s": "🫧"}, {**her(4, "小夜", "", "粉"), "s": "🫧"}])
        self.assertEqual(self.cast.marks("7"), {"❤": "莫莫Momo", "♥": "莫莫Momo", "💙": "琉璃", "🍚": "琉璃"})
        self.assertEqual(self.cast.marks("nobody"), {})

    def test_whether_she_is_from_another_group(self):
        """寿星对得上别的团的成员、自己的资料里没有她：是别的团的。哪边都没有的、自己有的、自己的资料不全的，说不准。"""
        self.cast._save("crew:7", [her(1, "莫莫", "Momo"), her(2, "琉璃", "Ruri"), her(3, "小昼")]); self.cast._save("crew:8", [her(11, "小夜", "Yoru"), her(12, "莫莫", "Momoko")])
        self.assertEqual([self.cast.stranger({w}, "7") for w in ("yoru", "小夜", "莫莫", "ruri", "没见过")], [True, True, False, False, False])
        self.assertFalse(self.cast.stranger({"琉璃"}, "8"))  # 只记着两位成员

    def test_official_post_reaches_the_page(self):
        self.assertEqual(self.cast.hear(self.post(f"{self.md()} 演出\n出席成员：莫莫、琉璃\n飞行嘉宾：@小夜Yoru_乙团")), 1)
        self.cast._save("her:小夜yoru乙团", {}), self.cast.keep("8", [her(11, "小夜", "Yoru", "紫", "小夜Yoru_乙团"), her(12, "小昼", a="小昼_乙团")])
        got = self.cast.tell({"甲团Alpha": "7", "乙团": "8"})
        s = got["7"]["s"][self.day]
        self.assertEqual((s["h"], s["g"], s["k"]), ([0, 1], [["11", "小夜", "Yoru", "紫", "p11", "乙团"]], "https://weibo.com/7/a"))
        self.assertEqual(got["7"]["m"][0], ["1", "莫莫", "Momo", "红", "p1"])
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"}, lambda p: False)["7"]["m"][0][4], 0)

    def test_two_groups_and_flying_members(self):
        """官号成员表写着兼任、飞行的，头像上标出来；在自己团那边写兼任了哪个团。"""
        self.cast.keep("8", [her(11, "小夜", "Yoru", "紫", "小夜Yoru_乙团Beta"), her(12, "小昼", a="小昼_乙团Beta")])
        self.cast.keep("7", [*CREW, her(11, "小夜", "Yoru", "紫", "小夜Yoru_乙团Beta")])
        rows = lambda: {h: {m[1]: m[6:] for m in x["m"] if len(m) > 6} for h, x in self.cast.tell({"甲团Alpha": "7", "乙团Beta": "8"}).items()}
        self.assertEqual(rows(), {"7": {"小夜": ["乙团Beta", "兼任"]}, "8": {"小夜": ["甲团Alpha", ""]}})  # 账号名写着乙团
        self.cast.sort(self.post("成员：\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha（常驻飞行）\n支援成员：\n@小夜Yoru_乙团Beta"))
        self.assertEqual(rows(), {"7": {"琉璃": ["", "飞行"], "小夜": ["乙团Beta", "支援"]}, "8": {}})
        self.cast.sort(self.post("成员：\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha"))  # 同一条改过了
        self.assertEqual(rows()["7"], {"小夜": ["乙团Beta", "兼任"]})
        self.cast.sort(self.post("成员：\n❤️@莫莫Momo_甲团Alpha\n飞行成员💙@琉璃Ruri_甲团"))  # 她后来在账号后面加了几个字
        self.assertEqual(rows()["7"]["琉璃"], ["", "飞行"])

    def test_a_member_whose_own_group_has_no_show_now(self):
        """账号写着另一个团、那个团的名单上也有她：那个团近期没有场次，也标出兼任。"""
        self.cast.homes.of = lambda n: {"甲团Alpha": "7", "乙团": "8", "丙团": "9"}.get(n)
        self.cast.keep("9", [her(13, "小青", a="小青_丙团")]); self.cast.keep("7", [*CREW, her(13, "小青", a="小青_丙团")])
        rows = lambda: {m[1]: m[6:] for m in self.cast.tell({"甲团Alpha": "7"}, lambda p: False)["7"]["m"] if len(m) > 6}
        self.assertEqual(rows(), {"小青": ["丙团", "兼任"]})
        self.cast.keep("9", [her(14, "小白", a="小白_丙团")])
        self.assertEqual(rows(), {})  # 那边的名单上没有她：说不准

    def test_one_notice_about_several_members(self):
        """一条公告里各人的日子不一样：写着她的那一行为准；没写日子的，看后面剩下的场次里最后一次有她是哪天。"""
        text = "关于成员毕业的通知\n成员莫莫将于2027年1月17日举办生诞祭&毕业式\n成员琉璃因学业原因毕业，不单独举办毕业sp。\n剩余演出如下:\n2026年12月31日\n莫莫/琉璃/云羽+✈️\n2027年1月10日\n琉璃/云羽\n特典券在2027年1月30日前均可使用"
        p = {**self.post(text), "at": AT}
        self.assertEqual(leavers(p, CREW, "7"), {"1": "2027-01-17", "2": "2027-01-10"})
        self.assertEqual({d: x["h"] for d, x in who(text).items()}, {"2026-12-31": ["莫莫", "琉璃", "云羽"], "2027-01-10": ["琉璃", "云羽"]})

    def test_labels_in_member_lists(self):
        for s, want in (("❤️@甲甲_某团（限定兼任）\n💙@乙乙_某团", {"甲甲_某团": "兼任"}), ("飞行成员\n@甲甲_某团\n@乙乙_某团\n\n练习生\n@丙丙_某团", {"甲甲_某团": "飞行", "乙乙_某团": "飞行"}),
                        ("飞行嘉宾：@甲甲_某团", {}), ("💜@甲甲_某团（暂休中）", {"甲甲_某团": "暂休"}), ("✈️12.31 广州 @主办", {}), ("飞行成员：@甲甲_某团\n主办：@某某", {"甲甲_某团": "飞行"}),
                        ("💛@甲甲_某团 (10.25)研修生\n🩵@乙乙_某团 (5.18)支援成员\n🩷@丙丙_某团 飞行成员", {"乙乙_某团": "支援", "丙丙_某团": "飞行"}), ("@甲甲_某团 飞行成员招募中", {})):
            self.assertEqual(parts(s), want, s)

    def test_the_team_first(self):
        """「Y-SNOVA-里奈Rina」「恋语心契_莲音」：团名写在前面；没写不看私信的、别的团的不算。"""
        us = [{"uid": str(i), "name": n, "bio": b, "why": "", "fans": "67", "sex": "f", "face": ""} for i, (n, b) in enumerate((("Y-SNOVA-里奈Rina", "紫色担当 🚫dm"), ("Y-SNOVA-Dyu丢", "DM🚫你发的我都会看"), ("Y-SNOVA_小鹿的朋友", "")))]
        self.assertEqual([(m["n"], m["r"]) for m in roster(["Y-SNOVA"], us)], [("里奈", "Rina"), ("丢", "Dyu")])
        self.assertEqual([split(n, {"gfo4ce", "fo4ce"}) for n in ("千璃Cheri-G-FO4CE", "G-FO4CE_千璃Cheri", "千璃_某某")], [("千璃Cheri", "G-FO4CE"), ("千璃Cheri", "G-FO4CE"), ("千璃_某某", "")])
        us = [{**us[0], "uid": str(i), "name": n, "bio": b} for i, (n, b) in enumerate((("恋语心契_莲音", "莲动之音｜dm🚫"), ("恋语心契_蛇蛇FuFu", "🐍🐍")))]
        self.assertEqual([m["n"] for m in roster(["恋语心契Kokoro"], us)], ["莲音"])
        self.assertEqual([called(x) for x in ("N小姐", "又又Coyuyu", "奏Sol")], [("N小姐", ""), ("又又", "Coyuyu"), ("奏", "Sol")])

    def test_more_ways_to_write_the_roster(self):
        """【红色】、「飞行成员」小标题、中间夹着「(已毕业)」；标了飞行、有自己颜色的也在表上，嘉宾不在。"""
        three = [("甲甲_某团", "红", ""), ("乙乙_某团", "绿", ""), ("丙丙_某团", "灰", "")]
        for s, want in (("成员：\n【红色】甲甲@甲甲_某团\n【薄荷绿】乙乙@乙乙_某团 (常驻飞行)\n【灰色】丙丙@丙丙_某团", three),
                        ("❤️@甲甲_某团\n002--丁丁(已毕业)\n💚@乙乙_某团\n飞行成员\n🩶@丙丙_某团", three),
                        ("❤️@甲甲_某团\n💚@乙乙_某团\n🩶@丙丙_某团\n💜@丁丁_别团 (飞行嘉宾)\n💛@戊戊_某团 (毕业)", three)):
            self.assertEqual(enrolled(s, {"某团"}), want, s)
        self.assertEqual((colour("所屬@某团_official 紺色擔當💙"), colour("飞行紫担")), ("蓝", "紫"))

    def test_sent_away(self):
        """「成员脱退公告」「除名」「解约」：也是离开了。"""
        gone = lambda t, **k: leavers({"text": t, "at": AT, "uid": "7", "author": "甲团Alpha_Official", **k}, CREW, "7")
        for t in ("【成员脱退公告】\n针对本团成员 莫莫Momo 多项违约行为,现公告如下:\n即日起,莫莫Momo从甲团Alpha与某某事务所脱退,不再具备本团成员身份。", "关于成员莫莫Momo解约的公告\n经双方协商,即日起与莫莫Momo解除合约", "即日起对成员莫莫Momo作出除名处理"):
            self.assertEqual(gone(t), {"1": "2026-12-25"}, t)
        for t in ("莫莫Momo的粉丝群已除名违规用户", "即日起莫莫Momo的特典券停止退换"):
            self.assertEqual(gone(t), {}, t)

    def test_a_member_table_without_accounts(self):
        """成员表一行一位「💗 莫莫Momo 🍉」，没写账号：认得的占大半，剩下那位按同团的写法去找。"""
        crew = [{**m, "a": f"{m['n']}{m['r']}_Alpha"} for m in CREW]
        text = "【成员资料】\n❤️ 莫莫Momo 🍉\n🀞 网页链接 🀞\n💙 琉璃Ruri 🎃\n网页链接\n🩷云羽Kumoha 🌼\n🤍 小丙Hei 🐰"
        self.assertEqual(unlisted(text, crew), [("小丙Hei_Alpha", "白")])
        self.assertEqual(unlisted("12.26 某某祭\n" + text, crew), [("小丙Hei_Alpha", "白")])
        for t in (text.replace("成员资料", "本周价目"), text.replace("【成员资料】", "【出席成员】"), text + "\n演出时间:13:00-13:20", "成员\n❤️ 莫莫Momo\n💙 某某A\n🩷 某某B\n🤍 某某C"):
            self.assertEqual(unlisted(t, crew), [], t)

    def test_leave_and_last_day(self):
        self.cast.rest = {"7|2": [self.day, "", []]}
        self.cast.bye["7|3"] = self.day
        got = self.cast.tell({"甲团Alpha": "7"})["7"]
        self.assertEqual((got["z"], got["b"]), ({1: [self.day, "", []]}, {2: self.day}))

    def test_colours_after_her_last_day(self):
        """两位粉色，一位今天毕业：明天名单上的 🩷 就是另一位，不用再说「说不准」。毕业那天和以前照旧说不准。"""
        self.cast.keep("7", [*CREW, her(5, "桃果", "Momoka", "粉")])
        for last, h, q in ((now().date().isoformat(), [0, 4], None), (self.day, [0], [2, 4])):
            self.cast.bye["7|3"] = last
            self.cast._save("seat:7", {self.day: {"here": [], "dots": ["❤", "🩷"], "plus": [], "guest": [], "k": "https://weibo.com/7/a"}})
            got = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
            self.assertEqual((sorted(got["h"]), got.get("q") and sorted(got["q"])), (h, q), last)

    def test_everyone_but_the_one_on_leave(self):
        """写「全员出席」：暂休中的不算来；名单上点了她的名，才算来。"""
        self.cast.rest = {"7|2": ["2000-01-01", "", []]}
        for g, want in (({"all": 1}, [0, 2, 3]), ({"all": 1, "here": ["2"]}, [0, 1, 2, 3])):
            self.cast._save("seat:7", {self.day: {"here": [], "dots": [], "plus": [], "guest": [], "k": "https://weibo.com/7/a", **g}})
            self.assertEqual(sorted(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["h"]), want, g)

    def test_everyone_said_after_the_note(self):
        """手工记下「那天她不来」之后，官号又说「全员」：听后来的；先说的、没写记下时间的、暂休一段日子的，照手工记的。"""
        said = f"{self.day}T00:00:00"
        for z, at, want in (([self.day, self.day, [], "2026-01-01T00:00:00"], said, True), ([self.day, self.day, [], said], "2026-01-01T00:00:00", False), ([self.day, self.day, []], said, False), ([self.day, "", [], "2026-01-01T00:00:00"], said, False)):
            self.cast.rest = {"7|2": z}
            self.cast._save("seat:7", {self.day: {"here": [], "dots": [], "plus": [], "guest": [], "all": 1, "t": at, "k": "https://weibo.com/7/a"}})
            got = self.cast.tell({"甲团Alpha": "7"})["7"]
            self.assertEqual((1 in got["s"][self.day]["h"], got.get("z")), (want, None if want else {1: z[:3]}), z)

    def test_a_pet_name_on_the_list(self):
        """「某某兔@有事呼叫某某兔」：名单上写的是某某兔，就叫某某兔；账号去掉小名只剩罗马字的，照账号写。"""
        for uid, name, alias, want in (("71", "有事呼叫某某兔", "某某兔", "某某兔"), ("72", "橙子Orange", "橙子", "橙子")):
            with mock.patch.object(self.cast, "face", lambda n, *_: {"u": uid, "a": n, "n": name if uid == "71" else "橙子", "r": "" if uid == "71" else "Orange", "c": "", "p": "", "t": ""}):
                self.cast._save("seat:7", {self.day: {"here": ["1"], "guest": [name], "nick": {name: alias}, "k": "https://weibo.com/7/a"}})
                self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["g"][0][1:3], [want, "" if uid == "71" else "Orange"])

    def test_a_member_by_another_account(self):
        """名单上 @ 的账号查出来就是本团成员：算她出席，不再列成客人。"""
        with mock.patch.object(self.cast, "face", lambda n, *_: {"u": "3", "a": n, "n": "云羽", "r": "", "c": "", "p": "", "t": ""} if n == "云羽的新号" else None):
            self.cast._save("seat:7", {self.day: {"here": ["1"], "guest": ["云羽的新号", "某某兔"], "k": "https://weibo.com/7/a"}})
            got = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
            self.assertEqual((got["h"], [x[1] for x in got["g"]]), ([0, 2], ["某某兔"]))

    def test_listening_again(self):
        """听法改进以后重听：特典时间那条也翻出来；这次没取到的，过会儿再来，三回为限。"""
        self.cast._save("seat:7", {}); self.cast._save("stand:7", {self.day: {"v": [[1050, 1110, "", "", None]], "k": "https://weibo.com/7/s", "at": "2026-01-01T00:00:00"}})
        self.store.meta("ear:7", "1")
        self.assertIn(("ear", "7"), self.cast.due())
        wb = mock.Mock(); wb.original.return_value = None
        for n in range(1, 5):
            self.cast.do(wb, "ear", "7")
            self.assertEqual((wb.original.call_args.args[0], self.store.meta("ear:7")), ("https://weibo.com/7/s", "1" if n < 4 else str(EAR)))

    def test_who_really_misses_the_show(self):
        for s, want in (("谷雨无法出演，成员莫莫、琉璃正常出演", []), ("莫莫因身体不适无法出演，琉璃正常出演", ["1"]), ("云羽仅参与舞台，不参加演出后的特典会", []), ("琉璃不参加特典", []), ("*琉璃不出演", ["2"])):
            self.assertEqual(missing(s, CREW), want, s)

    def test_more_ways_to_write_the_list(self):
        """转发语、一行写完的、没有冒号的、换个叫法的，都是出席名单。"""
        day = "12.27 上海\n"
        for t, want in (("出席成员：❤️💙|着装：红色|特典：18:00-19:00 场外A", ["莫莫", "琉璃"]), ("出席成员 ❤️💛 然后欢迎嘉宾@某某_乙团", ["莫莫", "可可"]), ("在这里~❤️💙🩷出席~", ["莫莫", "琉璃", "云羽"]),
                        ("出席成员 莫莫 云羽 可可", ["莫莫", "云羽", "可可"]), ("出席恶魔:❤️🩷", ["莫莫", "云羽"]), ("参与活动成员:❤️💛", ["莫莫", "可可"]), ("出行成员:❤️💙", ["莫莫", "琉璃"]), ("全员出席~", ["莫莫", "琉璃", "云羽", "可可"])):
            self.assertEqual({d: x.get("h") for d, x in who(day + t).items()}, {"2026-12-27": want}, t)
        for t in ("出席成员 感谢大家", "出席情况:❤️💙", "❤️出席", "不是全员出席哦"):
            self.assertFalse({d: x["h"] for d, x in who(day + t).items() if x.get("h")}, t)
        self.assertEqual(who(day + "出席成员：❤️💙|着装：红色|特典：18:00-19:00")["2026-12-27"]["w"], "红色")

    def test_a_flying_member_is_a_guest_that_day(self):
        got = who("12.27\n飞行成员:可可")["2026-12-27"]  # 只说了飞行的谁来：不是「只有她出席」
        self.assertEqual((got.get("h"), len(got["g"])), (None, 1))
        self.assertEqual(who("12.27\n出席成员:❤️💙\n飞行成员:可可")["2026-12-27"]["h"], ["可可", "莫莫", "琉璃"])

    def test_two_pinks(self):
        crew = [her(1, "甜甜", c="粉"), {**her(2, "桃桃", c="粉"), "s": "🍑"}, her(3, "蓝蓝", c="蓝")]
        self.assertEqual([finish({"dots": d}, crew)["h"] for d in (["🩷", "💙"], ["🍑", "💙"])], [["1", "3"], ["2", "3"]])

    def test_a_group_reposts_the_poster_with_its_own_list(self):
        p = {"uid": "99", "author": "某主办", "text": "12.27 大拼盘", "url": "https://weibo.com/99/p", "at": AT, "said": {"uid": "7", "author": "甲团Alpha_Official", "at": AT, "url": "https://weibo.com/7/r", "text": "明天见 出席成员：❤️💙//@某主办:来玩"}}
        got = echoed(p, "7", {"2026-12-27"})
        self.assertEqual((got["uid"], got["url"], got["text"].split("\n")[0]), ("7", "https://weibo.com/7/r", "12月27日"))
        self.assertEqual(who(got["text"])["2026-12-27"]["h"], ["莫莫", "琉璃"])
        self.assertIsNone(echoed(p, "8", {"2026-12-27"}))
        self.assertIsNone(echoed({**p, "said": {**p["said"], "text": "好期待"}}, "7", {"2026-12-27"}))
        self.assertIsNone(echoed({**p, "said": {**p["said"], "text": "出席成员：❤️💙"}}, "7", {"2026-12-27", "2026-12-28"}))  # 说的是哪一天，看不出来

    def test_a_repost_that_only_names_them(self):
        """转发时说「甲、乙、丙降临确认~」：点到两位以上，也是出席名单；过生日、助演、说谁来不了的不是。"""
        p = {"uid": "99", "author": "某主办", "text": "12.27 大拼盘", "url": "https://weibo.com/99/p", "at": AT}
        say = lambda t, crew=CREW: echoed({**p, "said": {"uid": "7", "author": "甲团Alpha_Official", "at": AT, "url": "https://weibo.com/7/r", "text": t}}, "7", {"2026-12-27"}, crew)
        for t, want in (("💖莫莫、琉璃、可可降临确认~", ["莫莫", "琉璃", "可可"]), ("本周日晚上云羽,琉璃和可可将在这里出现!!喜欢的小伙伴记得来看哦", ["云羽", "琉璃", "可可"])):
            self.assertEqual(sorted(who(say(t)["text"])["2026-12-27"]["h"]), sorted(want), t)
        for t in ("来给莫莫&琉璃过生日!现场等你", "莫莫、琉璃将助演降临", "莫莫、琉璃因行程不能降临", "莫莫降临确认~", "莫莫、琉璃好可爱", "莫莫、琉璃的票转让 确认收款", "琉璃、可可登场!莫莫请假一次", "期待莫莫和琉璃登场时的惊喜", "抽两位送莫莫、琉璃签名照 确认地址后寄出", "谢谢莫莫、琉璃的粉丝!在这里等下次见"):
            self.assertIsNone(say(t), t)
        self.assertIsNone(say("莫莫、琉璃降临确认~", []))

    def test_a_schedule_above_the_member_list(self):
        self.assertEqual(who("12.31 上海\n1.2 广州\n1.3 北京\n————\n成员\n❤️莫莫 @莫莫Momo_甲团Alpha\n飞行成员\n@琉璃Ruri_甲团Alpha"), {})
        self.assertEqual({d: x["h"] for d, x in who("12.31 上海\n出席成员：@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha\n@云羽Kumoha_甲团Alpha\n服装：打歌服").items()}, {"2026-12-31": ["莫莫", "琉璃", "云羽"]})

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
        gone = now() - dt.timedelta(days=2)
        self.cast._save("seat:7", {})
        self.cast.hear({**full, **later, "text": f"{full['text']}\n(请在{gone.month}.{gone.day} 18:00前报名)", "said": {**later["said"], "at": now(), "text": "琉璃由于交通原因不参加本场演出/特典环节"}})  # 原帖里还写着报名截止的那天，转发时已经过去了
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["x"], [1])

    def test_small_ways_of_writing_from_new_year(self):
        d, at = "12.27", AT
        read = lambda t, crew=CREW: [r[:3] for r in stands(_group_only(f"{d}\n演出时间:16:00-16:20\n{t}", crew), at).get("2026-12-27", ())]
        self.assertEqual(read("*演出前特典 本番演出后平特 无终特"), [[None, None, "前"], [None, None, "平"]])
        self.assertEqual(read("特典时间:平特+终特至 19:00"), [[None, None, "平"], [None, 1140, "终"]])
        self.assertEqual(read("*本番演出后平特➕终特"), [[None, None, "平"], [None, None, "终"]])
        self.assertEqual(read("成员莫莫特典时间为19:10-19:30,其他成员特典时间不变"), read(""))
        self.assertEqual(read("19:10-19:30为团切时间,期间优先拍摄团切"), read(""))
        got = who(f"{d}\n出席成员:❤️💙/if线:💚@小丁dd\n服装是格纹猫猫\n演出时间:16:00-16:20")["2026-12-27"]
        self.assertEqual((got["h"], got["w"]), (["莫莫", "琉璃"], "格纹猫猫"))
        self.assertEqual(who(f"{d}见面💧服装:水母\n出席成员:全员")["2026-12-27"]["w"], "水母")

    def test_odd_layouts_from_the_seventh_reading(self):
        """两天共用一份名单、衣服一天一套；身份夹在爱心中间；「5.30-6.1上海 (全员)」；八位连写的日期。"""
        got = who("12.27 甲地公演\n12.28 乙地公演\n12.27:\n某某路1号\n12.28:\n某某路2号\n🤍出席成员:莫莫 琉璃\n⭐️服装主题:12.27 私服\n 12.28 中华风")
        self.assertEqual({d: (g["h"], g["w"]) for d, g in got.items()}, {"2026-12-27": (["莫莫", "琉璃"], "私服"), "2026-12-28": (["莫莫", "琉璃"], "中华风")})
        got = who("12.27&12.28 某某公演\n出席成员:\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha\n👗舞台衣装:\n1⃣️20261227:公式照打歌服\n2️⃣20261228:契约十字")
        self.assertEqual({d: g["w"] for d, g in got.items()}, {"2026-12-27": "公式照打歌服", "2026-12-28": "契约十字"})
        self.assertEqual(who("12.27 出席成员:❤️研修生💙")["2026-12-27"]["h"], ["莫莫", "琉璃"])
        self.assertEqual({d: g["h"] for d, g in who("Live安排:\n·12.27-12.28上海 (全员:莫璃云可)").items()}, dict.fromkeys(("2026-12-27", "2026-12-28"), ["莫莫", "琉璃", "云羽", "可可"]))
        at = dt.datetime(2026, 12, 27, 12)
        for text, want in (("12.27\n🎤表演:21:10\n📷特典:前特/终特(19:30/21:30)", [[1170, None, "前", "", 1270], [1290, None, "终", "", 1270]]),
                           ("12.27\n▫️19:00-23:00 吧台值班+特典互动", [[1140, 1380, "", "", None]]), ("今日派对日记\n特典延直19:45~", [[None, 1185, "", "", None]])):
            with self.subTest(text):
                self.assertEqual(stands(text, at), {"2026-12-27": want})

    def test_odd_layouts_from_the_eighth_reading(self):
        """时间和名单写在同一个标题下；「演出降临」；「本周出勤」最后列着人；最后一句话才说下一场；特典跟着别的团。"""
        day, both = "2026-12-27", dict.fromkeys(("2026-12-27", "2026-12-28"), ["莫莫", "琉璃"])
        self.assertEqual(who("12.27\n🕙演出时间&出席成员:\n12:50-13:10 ❤️ 💙")[day]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("12月27日\n🪐本场演出降临:@莫莫Momo_甲团Alpha ❤️(红色形态)")[day]["h"], ["莫莫"])
        self.assertCountEqual(who("甲团、本周出勤!\n12.27(日)见!\n⏰演出:12:00-12:20\n\n来听我们唱歌吧\n\n❤️ 莫莫Momo 💙 Ruriii\n🩷 云羽羽 💛 可可")[day]["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertEqual({d: g["h"] for d, g in who("12.27-12.28·来见面吧!\n···❤️💙···").items()}, both)
        got = who("感谢各位~甲团的下一周演出为年前倒数第2场全员出席哦!12.27厦门,衣装为某某女仆主题 ~")[day]
        self.assertEqual((got["h"], got["w"]), (["莫莫", "琉璃", "云羽", "可可"], "某某女仆主题"))
        got = who("12.27 某某fes\n出席成员:全员\n【特典时间】13:15 - 14:40(14:15截队列哦!)(莫莫将随乙团Beta进行单人特典)\n【演出衣装】私服")[day]
        self.assertEqual(([*got["o"].values()], got["w"]), (["乙团Beta"], "私服"))
        at = dt.datetime(2026, 12, 25, 12)
        for text, want in (("12.27\n🕙演出时间&出席成员:\n12:50-13:10 ❤️ 💙\n特典安排:终特", [[None, None, "终", "", 770]]),
                           ("12.27\n特典|20:00-21:30\n服装|二代打歌服(走廊F)", [[1200, 1290, "", "走廊F", None]]),
                           ("12月27日(日)\n演出:15:30左右,以实际为准\n(本场无特典,如需留切可联系官号预约)", [[None, None, "无", "", 930]])):
            with self.subTest(text):
                self.assertEqual(stands(text, at), {day: want})
        self.assertEqual(_group_only("12.27\n甲团 成员 莫莫本周受邀飞行 乙团\n演出时间:16:50-17:20\n特典时间:18:25-20:30", CREW), "")
        self.assertIn("18:25", _group_only("12.27\n甲团 成员 莫莫本周受邀飞行 乙团\n出席成员:琉璃\n特典时间:18:25-20:30", CREW))
        self.assertEqual(parts("限定组支援成员\n💙 @莫莫_乙团\n💜 @琉璃_乙团"), {"莫莫_乙团": "支援", "琉璃_乙团": "支援"})

    def test_after_midnight(self):
        """过了零点说「现在已经开始了」是前一晚那一场；没说正在进行的「今日特典」不猜。「平特(2:00前)」「后特(2:00后)」是到几点、从几点。"""
        late = dt.datetime(2026, 12, 28, 0, 24)
        self.assertEqual(stands("甲团特典在5栋2楼左手边,现在已经开始了", late), {"2026-12-27": [[None, None, "", "5栋2楼左手边", None]]})
        self.assertEqual(stands("今日特典在走廊A", late), {})
        self.assertEqual(stands("跨年夜特典在二楼门口a桌", dt.datetime(2027, 1, 1, 0, 38)), {"2026-12-31": [[None, None, "", "二楼门口A桌", None]]})
        self.assertEqual([*stands("跨年夜特典在二楼门口a桌", dt.datetime(2026, 12, 31, 21, 38))], ["2026-12-31"])
        self.assertEqual(stands("🌙12.27\n平特(22:00前)区域:A区\n终特(22:00后)区域:B区", late.replace(day=27, hour=16)), {"2026-12-27": [[None, 1320, "平", "A区", None], [1320, None, "终", "B区", None]]})

    def test_her_own_word_for_members(self):
        """「🀦出席雀娘🀦❤️💙」：自家对成员的叫法，后面跟着一排颜色的就是出席成员。"""
        self.assertCountEqual(who("12月27日\n🎨出席雀娘🎨❤️💙🩷\n网页链接")["2026-12-27"]["h"], ["莫莫", "琉璃", "云羽"])

    def test_on_stage_only_from_a_day_on(self):
        """「且从 1 月开始仅参与预定演出不开设特典环节」：从那天起她来的场次都标成只上台。"""
        from radar.cast import no_table
        text = "【重要通知】\n感谢大家的支持。经过慎重考虑,莫莫决定将于2027年1月23日正式从组合毕业,且从27年1月开始仅参与预定演出不开设特典环节。所有已售电切将会完成交付。"
        self.assertEqual(no_table(text, CREW, AT), {"1": "2027-01-01"})
        self.assertEqual(no_table("琉璃将从12月28日起不参加特典会", CREW, AT), {"2": "2026-12-28"})
        for other in ("从1月开始特典会不再排队取号", "莫莫将于1月23日毕业", "1月3日 莫莫、琉璃出席,特典会照常"):
            self.assertEqual(no_table(other, CREW, AT), {})
        d = dt.date.fromisoformat(self.day)
        self.cast.farewell(self.post(f"【重要通知】\n莫莫将从{d.month}月{d.day}日起不参加特典会。", id="2", url="https://weibo.com/7/b"))
        self.cast.hear(self.post(f"{d.month}.{d.day}\n出席成员:全员"))
        got = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual((len(got["h"]), got["o"]), (4, {0: ""}))

    def test_two_clocks_one_for_the_stage_one_for_the_perks(self):
        """「⏰|14:30-15:00」下一行「🕤|13:30-14:10;15:00-16:00」：没写哪个是特典，上面短的那段是上台。"""
        go = lambda s: [x[:5] for x in stands("【福利】前三位随赠一张特典券。\n🗓️|12月27日\n🏟️|某某会展中心\n" + s + "\n👗| 蕾服", AT).get("2026-12-27", ())]
        self.assertEqual(go("⏰|14:30-15:00\n🕤| 13:30-14:10;15:00-16:00"), [[810, 850, "", "", 870], [900, 960, "", "", 870]])
        self.assertEqual(go("⏰|14:35-14:55\n🕤|15:25-17:00"), [[925, 1020, "", "", 875]])

    def test_the_kind_is_in_the_heading(self):
        """标题写着「今日特典-前特」，地点是「场外平特J」：是前特。「莫莫特典会转场至某处」说的只有她。"""
        at, go = AT.replace(hour=20, minute=41), lambda s: [x[:4] for x in stands(_group_only(s, CREW), at).get("2026-12-25", ())]
        self.assertEqual(go("🪽今日特典-前特\n📷特典时间:20:30-22:00\n📍场外平特J"), [[1230, 1320, "前", "场外J"]])
        self.assertEqual((go("莫莫特典会将于现在转场至红节奏对面的四个朋友(某某大厦店)"), go("特典会转场至剧场右手边红墙处")), ([], [[None, None, "", "剧场右手边红墙处"]]))

    def test_hearts_joined_with_plus_signs(self):
        self.assertCountEqual(who("近期行程\n12.26 郑州❤️+💙+🩷\n12.27 上海💙+💛")["2026-12-26"]["h"], ["莫莫", "琉璃", "云羽"])

    def test_ways_of_writing_from_the_fourteenth_round(self):
        """第十四轮考到的写法：几天写在一行、衣装预告、截止队列、日時的下一行、互动、公开排练。"""
        got = who("参演:12.26❤️💙🩷💛12.27团休💙💛参加某某sp🍰\n📍地点:某某冰室\n👗衣装:职业主题(12.26号)")
        self.assertCountEqual(got["2026-12-26"]["h"], ["莫莫", "琉璃", "云羽", "可可"])
        self.assertCountEqual(got["2026-12-27"]["h"], ["琉璃", "可可"])
        self.assertEqual((got["2026-12-26"]["w"], got["2026-12-27"].get("p")), ("职业主题", None))
        self.assertEqual(who("甲团❄️12.26衣装预告❄️\n ❄️毛衣主题❄️\n出席成员: ❤️💙")["2026-12-26"]["w"], "毛衣主题")
        self.assertNotIn("w", who("甲团🗡️12.26衣装预告\nMOMO BIRTHDAY 2027\n出席成员: ❤️💙")["2026-12-26"])
        self.assertEqual(who("12.26位于某某馆\n衣装演/特:中华风\n出席成员: ❤️💙")["2026-12-26"]["w"], "中华风")
        self.assertEqual([_dress(x) for x in ("🔴🀄🈶⚫️", "🤍🀄️🈶💙", "打歌服(12.26)")], ["红中有黑", "白中有蓝", "打歌服"])
        at = dt.datetime(2026, 12, 26, 14, 20)
        late = "今日特典地点:某某小镇\n今日特典时间:16:00-17:30\n成员莫莫因为行程原因17:00截止队列"
        self.assertEqual(who(late)["2026-12-25"]["o"], {"1": "~17:00"})
        when = lambda text: stands(_group_only(text, CREW), at)
        self.assertEqual([x[:2] for x in when(late)["2026-12-26"]], [[960, 1050]])  # 别人还排到 17:30
        self.assertEqual(who("今日见面会\n⏰时间:15:00-17:00\n出席成员:莫莫、琉璃、云羽、可可\n*因行程原因@莫莫 见面会时间至16:00结束。")["2026-12-25"]["o"], {"1": "~16:00"})
        ends = {}
        stands("▷今週のスケジュール\n・日時:2026.12.27\n 20:30-21:00\n・出演メンバー:❤️💙", at, ends=ends)
        self.assertEqual(ends, {"2026-12-27": {"1230": 1260}})
        self.assertEqual(when("我们将在2:40开始特典哦~~\n在舞台侧边"), {"2026-12-26": [[880, None, "", "舞台侧边", None]]})
        self.assertEqual(when("今天的特典开始咯\n在看台右侧")["2026-12-26"][0][3], "看台右侧")
        self.assertEqual(when("🌙今日特典会在mini厅右转再左转走廊区域进行")["2026-12-26"][0][3], "mini厅右转再左转走廊")
        self.assertEqual(when("今晚在码头演出结束后,将进行约 30 分钟特典互动。每位限定10张"), {"2026-12-26": [[None, None, "终", "", None]]})
        self.assertEqual(when("📆2026年12月27日(周日)\n⏰演出:18:30-18:50 🎁互动:19:05-20:05\n💎打歌服:可爱女仆"), {"2026-12-27": [[1145, 1205, "", "", 1110]]})
        plan = "▪️公开排练地点:某某舞房\n排练时间:15:25-15:45\n▪️特典地点:某某街道17幢\n特典时间:18:30-21:00"
        self.assertEqual((when(plan), when("今日公开排练\n" + plan)["2026-12-26"][0][:2]), ({}, [1110, 1260]))  # 没写哪天：不当成今天

    def test_ways_of_writing_from_the_fifteenth_round(self):
        """第十五轮考到的写法：环节、几号出席、OFF会的钟点、零点以后说的今日、称呼后面跟着账号。"""
        self.assertEqual(who("本周行程\n26出席❤️💙+从乙团借来的1166\n27出席❤️+云羽")["2026-12-26"]["g"], ["1166"])
        self.assertEqual({d: sorted(g["h"]) for d, g in who("本周行程\n26出席❤️💙+从乙团借来的小青\n27出席❤️+云羽").items()}, {"2026-12-26": sorted(["莫莫", "琉璃"]), "2026-12-27": sorted(["莫莫", "云羽"])})
        got = who("12.26 某某馆\n出席成员:❤️💙\n飞行嘉宾:\n安安 @Kuraa_AN")["2026-12-26"]
        self.assertEqual((got["g"], got.get("p")), (["Kuraa_AN"], None))
        self.assertEqual(who("12.26\n出席成员:莫莫 kaguya", crew=[*CREW, her(9, "KKaguya", "", "蓝")])["2026-12-26"]["h"], ["莫莫", "KKaguya"])
        self.assertEqual(who("甲团1.1某某站\n演出时间:18:00\n前特:16:00-17:30\n后特:20:30(某某女仆服装)")["2027-01-01"]["w"], "某某女仆")
        when = lambda text, at=dt.datetime(2026, 12, 26, 14, 50), ends=None: stands(_group_only(text, CREW), at, ["甲团Alpha"], ends)
        span = lambda text, **k: [v[:4] for v in when(text, **k)["2026-12-26"]]
        self.assertEqual(span("时间:12月26日(周六)17:00–21:00\n流程:17:00-19:00是特典环节,19:00-20:30是吃饭➕畅聊环节,20:00-21:30是特典环节~"), [[1020, 1140, "", ""], [1200, 1290, "", ""]])
        self.assertEqual(span("12.26 某某馆\n演出时间:17:10-17:30\n特典时间:平行特典18:00-19:00|终演后特典"), [[1080, 1140, "平", ""], [None, None, "终", ""]])
        self.assertEqual(span("甲团平行特典开始啦!\n时间:13:00-14:00"), [[780, 840, "平", ""]])
        self.assertEqual(span("12.26\n演出时间:\n15:20-15:40\n特典时间:\n18:20演出结束后"), [[1100, None, "终", ""]])
        self.assertEqual(span("甲团特典会开始了💧在E区\n平特14:40-16:40\n终特18:00-20:00"), [[880, 1000, "平", "E区"], [1080, 1200, "终", "E区"]])
        self.assertEqual(span("📆日期:2026年12月26日(周六)\n⏰时间:21:20-21:40\n📍地址:某某公园(某某路1398号B1层)\n🎁互动:21:55-22:55 某某空间5层"), [[1315, 1375, "", "某某空间5层"]])
        self.assertEqual(span("今日晚场特典在四楼特典区,00:00开始至00:30。", at=dt.datetime(2026, 12, 27, 0, 15)), [[1440, 1470, "", "四楼特典区"]])  # 说的是前一晚那场
        self.assertEqual(span("今天特典时间【24:40~清场】\n- 平特(2:00前)区域:一楼门口;后特(2:00后)区域:等通知", at=dt.datetime(2026, 12, 26, 20, 0))[:2], [[1480, 1560, "平", ""], [1560, None, "终", ""]])
        ends = {}
        when("12.26(周六)某某 Vol 59 in 某某馆\n🎤演出:15:45-16:10❤️💙\n12.26(周六)🎄甲团OFF会🎄 in 某某路55号\n时间:20:00-21:30❤️💙", ends=ends)
        self.assertEqual(ends, {"2026-12-26": {"945": 970}})

    def test_ways_of_writing_from_the_sixteenth_round(self):
        """第十六轮考到的写法：一行几天的名单和衣装、只有一位的平特、写在最后的共用名单、单字简称、自己的小图标、研修生另起一行。"""
        got = who("参演:12.26❤️💙💛12.27💙❤️🦊\n🌸 12.26 12.27\n👗衣装:白色毛绒主题(12.26号)🆕/公式服1.0(12.27)")
        self.assertEqual((sorted(got["2026-12-26"]["h"]), got["2026-12-26"]["w"]), (sorted(["莫莫", "琉璃", "可可"]), "白色毛绒主题"))
        self.assertEqual((sorted(got["2026-12-27"]["h"]), got["2026-12-27"]["w"]), (sorted(["莫莫", "琉璃"]), "公式服1.0"))
        got = who("日期:2026.12.26 星期六\n地点:某某空间\n时间:🎤15:00-15:20 📸17:10-19:10\n服装:马戏团\n\n日期:2026.12.27 星期日\n地点:某某乐园\n时间:🎤17:10-17:30\n服装:空腹\n\n出席甲车乘员:\n🍓@莫莫_甲团\n🫧@琉璃_甲团")
        self.assertEqual([sorted(got[d]["h"]) for d in ("2026-12-26", "2026-12-27")], [sorted(["莫莫", "琉璃"])] * 2)
        text = "12.26\n演出:13:00-13:20\n特典:19:00(琉璃为平特,时间为14:00~16:00)\n出席成员:莫莫、琉璃"
        self.assertEqual(who(text)["2026-12-26"]["o"], {"2": "~平特 14:00-16:00"})
        when = lambda text, at=AT, ends=None: stands(_group_only(text, CREW), at, ["甲团Alpha"], ends)
        self.assertEqual([v[:4] for v in when(text)["2026-12-26"]], [[1140, None, "", ""]])  # 平特只有她
        self.assertEqual(who("12.26\n出席成员:莫莫、琉璃\n特典时间:平特15:00-16:30/终特(莫莫因个人行程安排只参与本场平特)")["2026-12-26"]["o"], {"1": "~平特"})
        self.assertEqual(who("甲团今天在这里哦~\n见面会时间:15:40-17:40\n成员@莫莫 因身体不适特典时间为开始后一小时")["2026-12-25"]["o"], {"1": "~特典60分钟"})
        self.assertEqual(who("12.26\n◢◤◢◤◢◤◢◤\n出席成员:\n▸❤️莫莫\n▸💙琉璃\n▸💛95可可\n◢◤◢◤◢◤◢◤")["2026-12-26"]["h"], ["莫莫", "琉璃", "可可"])  # 分隔线不是哪一位
        self.assertEqual(who("【1226】\n特典成员:莫莫、琉璃\n特典时间:18:30-20:00")["2026-12-26"]["h"], ["莫莫", "琉璃"])
        got = who("12.26\n出席成员:莫莫、琉璃\n研究生:小鲸、可可")["2026-12-26"]
        self.assertEqual((got["h"], got["p"]), (["莫莫", "琉璃", "可可"], ["小鲸"]))
        short = [{**CREW[0], "k": "狐"}, {**CREW[1], "k": "咬"}, *CREW[2:]]
        self.assertCountEqual(who("12.26\n出席成员:狐咬云可", crew=short)["2026-12-26"]["h"], ["莫莫", "琉璃", "云羽", "可可"])
        marks = [{**CREW[0], "s": "🧿"}, {**CREW[1], "s": "🩸"}]
        self.assertEqual(who("「电切信息」\n12.26號🧿🩸\n\n衣装:🧿🩸水手服", crew=marks)["2026-12-26"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("「电切信息」\n28號🧿🩸", crew=marks)["2026-12-28"]["h"], ["莫莫", "琉璃"])
        self.assertEqual(who("12.26\n演出服装:\n【Part 1 】降临公式服\n【Part 2】派对夜主题")["2026-12-26"]["w"], "降临公式服")
        self.assertEqual(_dress("P8(演出和特典都是这一套)"), "")
        self.assertEqual([v[:5] for v in stands("2026.12.26受某某里邀请,将与@乙团 一同于19:00为大家献上演出\n会于19:35-20:30进行特典", AT, ["甲团"])["2026-12-26"]], [[1175, 1230, "", "", 1140]])
        self.assertEqual(when("本周五特典活动于21:55-22:55在某某空间五楼特典D区和大家见面哦~", at=dt.datetime(2026, 12, 24, 18, 0)), {"2026-12-25": [[1315, 1375, "", "某某空间五楼D区", None]]})
        self.assertEqual(when("甲团今日终演后特典四层特典区,时间22:00-24:00。"), {"2026-12-25": [[1320, 1440, "终", "四层特典区", None]]})
        self.assertEqual(when("12.26\n演出时间 13:10-13:25\n平行特典 15:00-17:00 平特区域B")["2026-12-26"][0][3], "B区")
        ends = {}
        when("今日甲团\n主持人莫莫&琉璃登场时间:1400-1405\n团体演出时间:1505-1525\n特典:1630-1800", ends=ends)
        self.assertEqual(ends, {"2026-12-25": {"905": 925}})

    def test_ways_of_writing_from_the_seventeenth_round(self):
        """第十七轮考到的写法：day1、day2 是几号只在最后写一次、本周几到周几、周几对着上面的日期、编号、方括号里的衣装、仅参与团切、不再设置特典、二十分钟的见面时间。"""
        when = lambda text, at=AT, ends=None: {d: [v[:4] for v in x] for d, x in stands(_group_only(text, CREW), at, ["甲团Alpha"], ends).items()}
        text = "场次:某某 Fes.01-02 in 南昌\n\n◆出席成员:莫莫,琉璃\n◆演出&特典衣装:day1黑色系皮衣,day2原创和风打歌服\n◆预计演出时间:\nday1 18:10-18:30\nday2 15:50-16:10\n◆预计特典时间:\nday1 终特 19:05-20:50\nday2 平特 16:20-17:50\n\n◆双日电切链接:【12.26-12.27】甲团电切(备注id)"
        got = who(text)
        self.assertEqual([(got[d]["h"], got[d]["w"]) for d in ("2026-12-26", "2026-12-27")], [(["莫莫", "琉璃"], "黑色系皮衣"), (["莫莫", "琉璃"], "原创和风打歌服")])
        self.assertEqual(when(text), {"2026-12-26": [[1145, 1250, "终", ""]], "2026-12-27": [[980, 1070, "平", ""]]})
        self.assertEqual(when("day1 18:10-18:30\nday2 15:50-16:10\n早鸟票12.20-12.21开售"), {})
        got = who("甲团再度南下🦋全员出席!\n本周五至日都有演出哦!12.25更是无料")
        self.assertEqual([len(got[d]["h"]) for d in ("2026-12-25", "2026-12-26", "2026-12-27")], [4, 4, 4])
        text = "本周行程:\n12.26北京 某某祭\n12.27 天津 某某会\n\n周六 北京某某Live (演出 18:45-19:00)「服装银」(平特19:20-20:50)「私服」\n\n周日 天津某某空间 (演出 16:40-17:00) 终特 18:30\n「服装黑红暴君」\n出席成员:\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha"
        got = who(text)
        self.assertEqual([(got[d]["h"], got[d]["w"]) for d in ("2026-12-26", "2026-12-27")], [(["莫莫", "琉璃"], "银"), (["莫莫", "琉璃"], "黑红暴君")])
        text = "12.26(六)\n出席成员:莫莫、琉璃\n演出时间:\n(1)本番:12:00-12:15\n(2)莫莫SP:15:20-15:40\n特典时间:\n(1)12:30-14:00(场外走廊D)\n(2)16:00-17:30(场外走廊D)"
        self.assertEqual(when(text)["2026-12-26"], [[750, 840, "", "场外走廊D"], [960, 1050, "", "场外走廊D"]])
        self.assertEqual(when("⏰Live时间:\n12.26:17:15-17:30\n12.27:16:30-16:45\n📸特典时间:\n12.26 终特20:30-\n12.27 17点平特+终特")["2026-12-27"], [[1020, None, "平", ""], [None, None, "终", ""]])
        self.assertEqual(who("今日特典位置位于 入场口左手边C桌\n特典时间:20:50-22:20\n莫莫仅参与团切,不参与个人特典会 上海·某某House")["2026-12-25"]["o"], {"1": "~团切"})
        self.assertEqual(when("现向大家同步27号活动的最新安排:\n电切已开放,本次活动当日现场不再设置线下特典环节,恳请支持。")["2026-12-27"], [[None, None, "无", ""]])
        ends = {}
        self.assertEqual(when("见面日期:12.27(周日)\n出现地点:某某广场一楼舞台\n见面时间:17:00-17:20\n演出衣装:红色公式服", ends=ends), {})
        self.assertEqual(ends, {"2026-12-27": {"1020": 1040}})
        text = "今日特典区域\n特点时间2100~2230\n特点服装:原创打歌服1.0\n出席成员\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha\n\n在SD一楼图3区域\n#地下偶像#"
        self.assertEqual((who(text)["2026-12-25"]["h"], when(text)), (["莫莫", "琉璃"], {"2026-12-25": [[1260, 1350, "", "SD一楼"]]}))

    def test_ways_of_writing_from_the_eighteenth_round(self):
        """第十八轮考到的写法：限时终特、在B区终特、三日同一身、演/特服装、衣装写在日期上面、几天共用一份名单、罗马字缩写、特典只列了谁、跨到第二天零点以后。"""
        when = lambda text, at=AT, ends=None: {d: [v[:4] for v in x] for d, x in stands(_group_only(text, CREW), at, ["甲团Alpha"], ends).items()}
        text = "时间: 2026.12.26(周六)\n演出时间:15:10-15:30\n演出衣装:新牛仔裙(🤠)\n出席成员: 莫❤️璃💙\n🕐物贩时间:\n17:30-18:50于B区平特\n19:45-21:45于B区终特"
        self.assertEqual((when(text)["2026-12-26"], who(text)["2026-12-26"]["w"]), ([[1050, 1130, "平", "B区"], [1185, 1305, "终", "B区"]], "新牛仔裙"))
        self.assertEqual(when("📆 12月26日 📍 合肥·某某\n♤ 演出时间:18:37-18:57\n♤ 特典时间:限时终特(如需特典请在微店私信预约)")["2026-12-26"], [[None, None, "终", ""]])
        text = "🎤演出时间:12月25日(周五)20:00-20:20\n🎤演出时间:12月26日(周六)12:50-13:10\n\n🎭出演成员:@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha\n\n服装主题:『两日均为限定主题,衣装详情参考各位微博』"
        self.assertEqual([who(text)[d]["w"] for d in ("2026-12-25", "2026-12-26")], ["限定主题"] * 2)
        self.assertEqual(who("12.26\n⏰演出时间:12:20-12:40\n🌈演/特服装:🩷")["2026-12-26"]["w"], "粉色系")
        self.assertEqual(who("DATE: 2026.12.26\nSTAGE TIME: 12:50-13:10\nDRESSING:〔 7.0 打歌服 〕(本番)\n〔 生诞衣装 〕(SP+特)")["2026-12-26"]["w"], "7.0 打歌服")
        self.assertEqual(who("💓12.26 长沙某某\n💓衣装:圣诞/粉白护士\n\n💙12.27 长沙某某\n💓薄荷促销员")["2026-12-27"]["w"], "薄荷促销员")
        text = "「某某会·活动预告」\n\n特典衣装:私服\n活动时间:2026年12月26日17:50-19:55\n参与人员:💙💛\n\n「某某会·活动预告」\n\n特典衣装:白色系🤍\n活动时间:2026年12月27日18:00-20:00\n参与人员:💙\n\n「某某会·活动预告」\n\n特典衣装:待终宣公布\n活动时间:2027年1月2日15:05-15:25\n参与人员:💛"
        self.assertEqual([who(text)[d].get("w") for d in ("2026-12-26", "2026-12-27", "2027-01-02")], ["私服", "白色系", None])
        text = "场次服装:\n12月26日 萌袖🆕\n12月27日 鸟笼🆕\n(另:可可终特有特殊衣装)\n\n出席成员:\n莫莫❤️琉璃💙 云羽🩷\n(云羽🩷仅出席26日)\n\n请仔细阅读规则"
        self.assertEqual([(who(text)[d]["h"], who(text)[d]["w"]) for d in ("2026-12-26", "2026-12-27")], [(["莫莫", "琉璃", "云羽"], "萌袖"), (["莫莫", "琉璃"], "鸟笼")])
        got = who("12.26日 12.27日甲团将出席某某动漫展\n出席成员 26 莫莫 琉璃\n27 莫莫 琉璃 可可")
        self.assertEqual([got[d]["h"] for d in ("2026-12-26", "2026-12-27")], [["莫莫", "琉璃"], ["莫莫", "琉璃", "可可"]])
        crew = [her(1, "酥酥", "Momoka"), her(2, "弥弥", "Yayoi"), her(3, "哩哩", "Erii")]
        self.assertEqual(who("特典地点: 某某12F E桌\n特典时间: 13:00-14:30 (mmk和yyi仅特典到14:10)", crew)["2026-12-25"]["o"], {"1": "~14:10", "2": "~14:10"})
        text = "成员莫莫由于行程原因,现在开20分钟前特,平特时间到4:40结束。其余成员平特时间4:30-6:10"
        self.assertEqual(finish(seats(text, AT.replace(hour=16), CREW, ["甲团Alpha"])["2026-12-25"], CREW)["o"], {"1": "~16:40"})
        self.assertEqual(when(text, AT.replace(hour=16))["2026-12-25"], [[990, 1090, "平", ""]])
        crew = [her(1, "莫莫", c="红"), her(2, "琉璃", c="蓝"), her(3, "云羽", c="粉"), her(4, "可可", c="黄")]
        self.assertEqual(who("12.26(周六)\n🎤演出:17:40-18:00❤️💙🩷💛\n⏰特典:18:30-20:30场外平特C(莫琉云)", crew)["2026-12-26"]["o"], {"4": ""})
        got = who("【本周行程】12.26南京某某出席成员:❤️💙\n演出特典服装:女仆装\n\n12.27合肥某某出席成员:❤️\n演出特典服装:打歌服")
        self.assertEqual([got[d]["h"] for d in ("2026-12-26", "2026-12-27")], [["莫莫", "琉璃"], ["莫莫"]])

    def test_a_day_that_has_to_be_worked_out(self):
        """「本周五跨周六 00:10~00:30」是周五夜里；「明天…下午四点,特典时间2.45-3.40」是钟点；「下一站」写的钟点都过了，不是今天；「今日演出:打车至…」是指路。"""
        ends = {}
        text = "甲团 本周五跨周六\n00:10~00:30 在某某\n参演《某某夜》!\n本场演出无特典!\n出席成员:❤️💙"
        self.assertEqual(stands(text, AT, ["甲团Alpha"], ends)["2026-12-25"][0][4], 1450)
        self.assertEqual((ends, who(text)["2026-12-25"]["h"]), ({"2026-12-25": {"1450": 1470}}, ["莫莫", "琉璃"]))
        self.assertEqual([v[:2] for v in stands("明天我们的演出时间是下午四点哦,特典时间2.45-3.40,以及4.30-5.30,期待和大家见面", AT)["2026-12-26"]], [[885, 940], [990, 1050]])
        text = "下一站!无锡\n地点:无锡某某\n演出时间:17:30-17:50\n特典时间:前特+平特\n注:16:45-17:00 有惊喜"
        self.assertEqual((stands(text, AT.replace(hour=18)), len(stands(text, AT.replace(hour=12)))), ({}, 1))
        self.assertEqual(who("📍今日特典&演出场地指引\n\n演出:打车至【某某新所】,下客点下车后直接往前,见到便利店后就近有电梯,上四楼"), {})
        self.assertEqual(who("📅12.26-12.27\n\n✈️远征福利————\n凭行程单领取五寸团切一张"), {})
        self.assertEqual(stands("莫莫、琉璃特典已开始~\n终特于晚上19:00结束\n地点于某某门口右手边镜子前", AT.replace(hour=14))["2026-12-25"][0][3], "某某门口右手边镜子前")
        self.assertEqual(who("🌹This Night✨跟甲团一起度过吧!\n演出时间:20:20-20:40\n衣装:白羽梦境")["2026-12-25"]["w"], "白羽梦境")

    def test_a_word_right_behind_her_name(self):
        """「@琉璃Ruri_甲团Alpha (不参与特典)」「飞行嘉宾 某某(不出席特典)」：上台，不参加特典；画着飞机的那一位算飞行。"""
        got = who("12.27\n参演成员:\n@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha (不参与特典)\n@小满Mio_乙团 (飞行嘉宾)")["2026-12-27"]
        self.assertEqual((got["h"], got["o"], got["g"]), (["莫莫", "琉璃"], {"2": ""}, ["小满Mio_乙团"]))
        got = who("12.27\n出席成员 莫莫 琉璃\n飞行嘉宾 小满(不出席特典)")["2026-12-27"]
        self.assertEqual((got["h"], got["g"], got["u"]), (["莫莫", "琉璃"], ["小满"], ["小满"]))
        got = who("12.27 ❤️💙✈️\n出席成员:莫莫、琉璃、小满\n12.28 ❤️💙\n出席成员:莫莫、琉璃")
        self.assertEqual([(got[d]["h"], got[d].get("g")) for d in ("2026-12-27", "2026-12-28")], [(["莫莫", "琉璃"], ["小满"]), (["莫莫", "琉璃"], None)])
        self.assertEqual(who("12.27\n出席成员:莫莫、琉璃 (不参与特典)")["2026-12-27"]["o"], {"2": ""})

    def test_where_it_is_tonight(self):
        """「地点在场外特典A」后面跟着一句「因特殊原因,暂时不售卖5寸」：地点照记。"""
        self.assertEqual(stands("今日特典已经开始\n地点在场外特典A\n因特殊原因,暂时不售卖5寸,售卖时间另行通知", AT), {AT.date().isoformat(): [[None, None, "", "场外A", None]]})

    def test_icons_nobody_knows_still_count(self):
        """「出席：🐢🐘🐬🐙🐧」认得出四位，第五位还没找到是谁：人数照名单写的五位算；「飞行成员:🐶」也算一位。"""
        crew = [her(1, "甲甲"), her(2, "乙乙"), her(3, "丙丙"), her(4, "丁丁")]
        for m, x in zip(crew, "🐢🐘🐬🐙"):
            m["s"] = x
        self.assertEqual(finish({"dots": ["🐢", "🐘", "🐬", "🐙", "🐧"]}, crew)["n"], 5)
        self.assertEqual(who("12.27\n出席成员:🐢🐘🐬🐙\n飞行成员:🐶", crew)["2026-12-27"]["n"], 5)

    def test_what_she_said_the_last_time(self):
        """「谢谢大家//@甲团:莫莫将缺席12.31的演出」：前一次转发时说的也是自己的话；别人说的、当天的「今日…」不混在一起。"""
        say = lambda t: own_words({"uid": "7", "author": "甲团Alpha", "text": "1月3日(周日)\n广州", "at": AT, "url": "a", "via": "甲团Alpha", "said": {"author": "甲团Alpha", "text": t, "at": AT, "url": "b"}})["text"]
        self.assertEqual(say("给大家添麻烦了//@甲团Alpha:莫莫将缺席12.31的演出"), "莫莫将缺席12.31的演出\n给大家添麻烦了")
        self.assertEqual(say("今日特典场外B桌//@甲团Alpha:1.3全员出席"), "今日特典场外B桌")
        self.assertEqual(say("1.3特典安排更新//@甲团Alpha:1.3见面 演出成员:全员"), "1.3见面 演出成员:全员\n1.3特典安排更新")
        self.assertNotIn("全员", say("谢谢大家//@路人:1.3全员出席"))

    def test_absent_that_day_only(self):
        """「莫莫将缺席12.31的活动,1.1、1.2将正常演出」：缺的只有前面那天；先前几天都划掉了的，补回来。"""
        a, b = self.day, (dt.date.fromisoformat(self.day) + dt.timedelta(days=1)).isoformat()
        md = lambda d: f"{int(d[5:7])}.{int(d[8:])}"
        self.cast.hear(self.post(f"{md(a)}\n出席成员：莫莫、琉璃\n{md(b)}\n出席成员：莫莫、琉璃"))
        self.cast._save("seat:7", {d: {**g, "gone": ["2"]} for d, g in self.cast._load("seat:7").items()})
        self.cast.hear(self.post(f"因身体不适,琉璃将遗憾缺席{md(a)}广州的活动,{b.replace('-', '.')}将正常演出,感谢大家的支持!", at=now() + dt.timedelta(minutes=5), url="https://weibo.com/7/c"))
        got = self.cast.tell({"甲团Alpha": "7"})["7"]["s"]
        self.assertEqual((got[a]["h"], got[a]["x"], got[b]["h"], got[b].get("x")), ([0], [1], [0, 1], None))

    def test_jobs_take_turns(self):
        self.assertEqual(self.cast.due()[0], ("seat", "7"))
        self.assertIn(("crew", "8"), self.cast.due())
        lead = set()
        for i in range(12):  # 一轮做不完：今明两天的名单总在最前，后面每轮换一类打头
            with mock.patch("radar.cast.now", return_value=now().replace(hour=12, minute=5 * i, second=0)):
                x = self.cast.due(); self.assertEqual(x[0], ("seat", "7")); lead.add(x[1])
        self.assertGreater(len(lead), 1)
        wb = mock.Mock()
        wb.timeline.return_value = [self.post(f"演出情报 {self.md()}\n出席成员：全员")]
        self.assertEqual(self.cast.do(wb, "seat", "7"), 1)
        self.assertNotIn(("seat", "7"), self.cast.due())

    def test_a_new_group_is_not_left_waiting(self):
        """听法刚改进，要重听的团很多：成员表一次都没看过的那个团，也排得上。"""
        for u in range(100, 112):
            self.cast.soon[str(u)] = {**self.cast.soon["7"], "names": [f"某团{u}"], "near": True}
            for k, v in ((f"ear:{u}", "1"), (f"hear-at:{u}", "2026-01-01T00:00:00"), (f"top:{u}", "-#5")):
                self.store.meta(k, v)
            self.cast._save(f"seat:{u}", {self.day: {"dots": ["❤"], "k": "https://weibo.com/7/a"}})
            self.cast.keep(str(u), [{"u": f"{u}{i}", "a": f"{n}_某团{u}", "n": n, "r": "", "c": c, "p": "p"} for i, (n, c) in enumerate((("甲甲", "红"), ("乙乙", "蓝"), ("丙丙", "黄")))])
        self.store.meta("hear-at:7", now().isoformat()); self.store.meta(f"ear:7", "99")
        jobs = self.cast.due()
        self.assertEqual((jobs[0][0], jobs[1]), ("ear", ("seat", "7")))

    def test_a_drawing_gives_way_to_the_official_photo(self):
        self.cast.look = {"1": "q1_10_20_300"}
        self.cast.hear(self.post(f"{self.md()} 演出\n出席成员：莫莫、琉璃"))
        row = lambda **k: [m[4] for m in self.cast.tell({"甲团Alpha": "7"}, **k)["7"]["m"][:2]]
        self.assertEqual((row(), row(have=lambda p: "_" not in p)), (["q1_10_20_300", "p2"], ["p1", "p2"]))  # 还没取回来，先用账号的头像
        self.assertEqual(self.cast.faces()[:3], ["q1_10_20_300", "p1", "p2"])

    def test_said_long_ago_about_a_coming_day(self):
        """置顶的行程早就写好了：还没演的那天，照样听它的。空的名单也要重听。"""
        old = now() - dt.timedelta(days=20)
        for i, (first, more) in enumerate(((f"近期活动\n{self.md()} 广州\n出席成员:❤️💙", "晚安"), ("近期活动", f"演出情报\n{self.md()} 广州\n出席成员:❤️💙"), (f"公告 剩余场次\n{self.md()} 出席成员:❤️💙", ""))):
            with self.subTest(i):
                self.setUp()
                self.cast._save("seat:7", {})
                for k, v in (("ear:7", "1"), ("hear-at:7", now().isoformat()), ("top:7", "-#5")):
                    self.store.meta(k, v)
                self.assertEqual([x for x in self.cast.due() if x[1] == "7" and x[0] in ("ear", "seat")], [("seat", "7")])
                wb = mock.Mock()
                wb.timeline.return_value = [self.post(first, id="1", at=old, url="https://weibo.com/7/a"), self.post(more, id="2", at=old - dt.timedelta(days=1), url="https://weibo.com/7/b")]
                self.cast.do(wb, "seat", "7")
                self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["h"], [0, 1])
                self.assertNotIn(("seat", "7"), self.cast.due())

    def test_a_guest_by_an_odd_account_name(self):
        wb = mock.Mock()
        wb.users.return_value = [user(21, "忧郁的俊狐", "乙团女子偶像团体成员", "已毕业")]
        wb.timeline.return_value = []
        self.assertEqual(self.cast.do(wb, "face", "7|@忧郁的俊狐"), 1)
        self.assertEqual({k: self.cast.face("忧郁的俊狐")[k] for k in "unt"}, {"u": "21", "n": "忧郁的俊狐", "t": "乙团"})
        wb.timeline.return_value = [{**self.post("🦊暮雨kureame个人行程🦊\n12.24 某团飞行"), "uid": "21"}]
        self.cast.do(wb, "face", "7|@忧郁的俊狐")
        self.assertEqual([self.cast.face("忧郁的俊狐")[k] for k in "nr"], ["暮雨", "Kureame"])

    def test_the_stage_name_behind_an_odd_account(self):
        p = lambda t, uid="21": {"uid": uid, "text": t}
        for u, posts, want in ((user(21, "忧忧休眠中zzZ", "Lumina偶像团体成员唯一Yuii"), [], ("唯一", "Yuii")), (user(21, "天使用户6502", "", "水優yua💧这场雨"), [], ("", "")),
                               (user(21, "忧郁的俊狐"), [{**p("快乐"), "hall": ["暮雨Kureame"]}, {**p("某某的号", "22"), "hall": ["别人Other"]}, {**p("甲团"), "hall": ["甲团Alpha"]}], ("暮雨", "Kureame")),
                               (user(21, "糖糖Tokiho"), [{**p("一"), "hall": ["糖糖Tokiho"]}, {**p("二"), "hall": ["别人Other"]}, p("糖糖的个人行程")], ("", "")), (user(21, "糖糖Tokiho"), [p("糖糖的个人行程")], ("", "")),
                               (user(21, "九鳥九"), [p("🐦鳩九(Hatoku)\n🐦176.5cm")], ("鳩九", "Hatoku")), (user(21, "死人切片"), [p("可以叫我银溪或口魔力\nb站:银溪_Yix")], ("", "")),
                               (user(21, "路人"), [p("暮雨kureame个人行程", "22"), p("今天粤發Live"), p("圣诞Merry"), p("圣诞Merry")], ("", "")), (user(21, "某某"), [p("甲团Alpha的个人行程")], ("", ""))):
            self.assertEqual(stage(u, posts, lambda s: "Alpha" in s), want, u["name"])

    def test_a_team_whose_members_are_not_known_yet(self):
        """官号只写了名字：照着名单显示；后来找到账号，再补成员。"""
        self.cast.soon["8"] = {"names": ["乙团Beta"], "days": [self.day], "near": False, "at": self.day}
        self.assertEqual(self.cast.hear({**self.post(f"{self.md()}\n出席成員:Nero、Zephyr"), "uid": "8"}), 1)
        self.assertEqual(self.cast.hear({**self.post(f"{self.md()}\n出席成员: 已经知道了吧"), "uid": "8"}), 0)
        got = self.cast.tell({"乙团Beta": "8"})["8"]
        self.assertEqual((got["m"], got["g"], [x[1] for x in got["s"][self.day]["p"]]), ([], 1, ["Nero", "Zephyr"]))
        self.assertEqual(self.cast._unknown("8"), ["+Nero", "+Zephyr"])
        wb = mock.Mock()
        wb.users.side_effect = lambda q: [user(41, "Nero_乙团Beta")] if "Nero" in q else []
        wb.timeline.return_value = wb.search.return_value = []
        wb.resolve.return_value = None
        self.assertEqual(self.cast.do(wb, "face", "8|+Nero"), 1)
        got = self.cast.tell({"乙团Beta": "8"})["8"]
        self.assertEqual(([m[1] for m in got["m"]], got["g"], got["s"][self.day]["h"], [x[1] for x in got["s"][self.day]["p"]]), (["Nero"], 1, [0], ["Zephyr"]))
        self.cast.keep("9", [{"u": "91", "a": "小朝_丙团", "n": "小朝", "r": "", "c": "蓝", "p": ""}])
        self.assertNotIn("9", self.cast.tell({"丙团Gamma": "9"}))
        self.cast.book["9"] = [["91", "小朝_丙团", "小朝", "", "蓝", ""]]  # 核对过是一个团，只查到一位：也列出来
        self.assertEqual([(x["m"][0][1], x["g"]) for x in self.cast.tell({"丙团Gamma": "9"}).values()], [("小朝", 1)])

    def test_words_in_front_of_a_name(self):
        """「飞行成员小啊橙」「练习生小兔」：前面的说明不是名字，以前存下的也理干净。"""
        got = who("12.27\n参演成员:莫莫、练习生小兔、飞行成员chiri、飞行成员小啊橙", CREW)["2026-12-27"]
        self.assertEqual((got["h"], got["p"], got["g"]), (["莫莫"], ["小兔"], ["chiri", "小啊橙"]))
        self.cast._save("seat:7", {self.day: {"here": ["1"], "plus": ["练习生小兔"], "guest": ["chiri", "飞行成员小啊橙"]}})
        self.cast.plan([{"id": 1, "date": self.day, "start": "13:00", "city": "广州", "lineup": ["甲团Alpha"]}], {"广州"})
        self.assertEqual(self.cast._load("seat:7")[self.day], {"here": ["1"], "plus": ["小兔"], "guest": ["chiri", "小啊橙"]})

    def test_names_checked_by_hand(self):
        """账号名看不出是谁的，核对过的艺名优先；成员的名字不拆碎。"""
        self.cast.aka = {"51": ["优梨", "Yuri"]}
        self.cast._save("her:天使用户6502", {"s": 1, "u": "51", "a": "天使用户6502", "n": "水優", "r": "yua", "c": "", "p": "p51"})
        self.assertEqual([self.cast.face("天使用户6502")[k] for k in "unrc"], ["51", "优梨", "Yuri", ""])
        self.cast.aka["51"].append("红")
        self.assertEqual([self.cast.face("天使用户6502")[k] for k in "unrc"], ["51", "优梨", "Yuri", "红"])
        self.assertFalse(self.cast._raw("天使用户6502"))
        self.assertEqual([called(x) for x in ("噗I噗", "YN桑", "熊喵啾啾", "又又Coyuyu", "小圆moka")], [("噗I噗", ""), ("YN桑", ""), ("熊喵啾啾", ""), ("又又", "Coyuyu"), ("小圆", "moka")])

    def test_two_teams_with_one_short_name(self):
        """两个团的成员账号都写「一骑-某某」：看简介里写的是哪一个。"""
        self.cast.soon |= {"8": {"names": ["一骑OneKiss"], "days": [self.day], "near": False, "at": self.day}, "9": {"names": ["一骑HiSpark"], "days": [self.day], "near": False, "at": self.day}}
        us = [user(61, "一骑-甲甲", bio="@一骑OneKiss 成员"), user(62, "一骑-乙乙", bio="所属一骑Hispark蜀国"), user(63, "一骑-丙丙", bio="所属一骑蜀国")]
        got = {u["uid"]: {"a": u["name"]} for u in us}
        self.assertEqual((self.cast._kin("8", ["一骑OneKiss"], us, got), self.cast._kin("9", ["一骑HiSpark"], us, got)), (["62"], ["61"]))
        self.cast.keep("9", [her(63, "丙丙"), her(62, "乙乙")])
        self.assertEqual(self.cast._kin("8", ["一骑OneKiss"], us, got), ["62", "63"])

    def test_the_official_picture_until_the_members_are_found(self):
        self.cast.soon["8"] = {"names": ["乙团Beta"], "days": [self.day], "near": False, "at": self.day}
        self.assertIn(("logo", "8"), self.cast.due())
        wb = mock.Mock()
        wb.profile.return_value = user(8, "乙团Beta_Official", "乙团Beta女子偶像团体")
        self.cast.do(wb, "logo", "8")
        self.assertNotIn(("logo", "8"), self.cast.due())
        self.assertIn("p8", self.cast.faces())
        self.assertEqual(self.cast.tell({"乙团Beta": "8"}), {"8": {"m": [], "l": "p8"}})
        self.cast._save("crew:8", [{"u": "81", "a": "政-Beta", "n": "政", "r": "", "c": "", "p": "p81"}])  # 只认出其中一位：还是放团自己的
        self.assertIn("p8", self.cast.faces())
        self.assertEqual(self.cast.tell({"乙团Beta": "8"}), {"8": {"m": [], "l": "p8"}})
        self.assertEqual(self.cast.tell({"乙团Beta": "8"}, lambda p: False), {})
        self.cast.keep("8", [her(51, "甲"), her(52, "乙")])
        self.assertEqual((len(self.cast.tell({"乙团Beta": "8"})["8"]["m"]), "p8" in self.cast.faces()), (2, False))

    def test_the_three_days_are_not_a_person(self):
        """「出席成员:三日💛🩵」：三天都是她们，「三日」不是谁的名字。"""
        text = "【12.31/1.1-2】\n出席成员:三日❤️💙\n演出时间:\n12.31 19:10-19:30\n1.1 16:20-16:40\n"
        self.assertEqual({d: finish(g, CREW) for d, g in seats(text, AT, CREW, ["甲团"]).items() if d in ("2026-12-31", "2027-01-01")}, {d: {"h": ["1", "2"]} for d in ("2026-12-31", "2027-01-01")})

    def test_the_name_is_at_the_end_of_her_account(self):
        """名单上写「咔嚓」，她的账号是「kazami_一口咔嚓酱」；公告里 @ 的「云羽kumoha-UFO」，她后来在后面加了几个字。"""
        crew = [*CREW, {"u": "5", "a": "kazami_一口咔嚓酱", "n": "kazami", "r": "", "c": "紫"}]
        self.assertEqual(finish({"here": ["1"], "plus": ["咔嚓"]}, crew), {"h": ["1", "5"]})
        crew = [*CREW[:2], {**CREW[2], "a": "云羽Kumoha-UFO宇宙无敌"}]
        self.assertEqual(finish({"here": ["1", "3"], "guest": ["乙乙"], "fly": {"云羽Kumoha-UFO": "https://weibo.com/7/A"}}, crew), {"h": ["1", "3"], "g": ["乙乙"]})

    def test_who_is_at_which_half_of_the_meet(self):
        """「前特时间:…(仅莫莫 琉璃参加 剧场门口)」「后特时间:…(无莫莫 琉璃 A桌)」：谁只参加哪一段，各在哪里。"""
        text = f"{self.md()}\n演出时间:21:05-21:25\n前特时间:19:20-20:50(仅琉璃 莫莫参加 特典区域剧场门口)\n后特时间:21:35-23:05(无琉璃 莫莫 特典区域A桌)\n演出成员:莫莫 琉璃 云羽"
        self.cast.hear(self.post(text))
        self.assertEqual(self.cast._load("seat:7")[self.day]["else"], {"1": "~前特", "2": "~前特", "3": "~终特"})
        self.assertEqual([v[:4] for v in self.cast._load("stand:7")[self.day]["v"]], [[1160, 1250, "前", "剧场门口"], [1295, 1385, "终", "A桌"]])
        self.cast.hear(self.post(text.replace("(仅琉璃 莫莫参加 特典区域剧场门口)", "(剧场门口)").replace("(无琉璃 莫莫 特典区域A桌)", "(A桌)"), id="wb:9:1"))
        self.assertNotIn("else", self.cast._load("seat:7")[self.day])

    def test_part_of_the_photo_time(self):
        """她来了，特典只参加平特，或者几点就走。"""
        day = "12月26日\n出席成员:全员\n"
        for line, want in (("成员莫莫Momo仅参与平特环节。", {"1": "~平特"}), ("*因行程安排,@莫莫Momo_甲团Alpha 于1:00结束特典", {"1": "~01:00"}), ("成员莫莫因身体不适将于23:00结束特典", {"1": "~23:00"}),
                           ("由于行程原因,Momo特典将于20:30提前结束。", {"1": "~20:30"}), ("注:莫莫本场由于个人行程安排冲突,只参与平特,不参与终特", {"1": "~平特"}), ("莫莫、琉璃只参加终演后特典", {"1": "~终特", "2": "~终特"})):
            self.assertEqual(who(day + line)["2026-12-26"].get("o"), want, line)
        for line in ("本场只参加平特", "全员特典将于20:30结束", "莫莫仅参与平特和终特", "特典时间:15:50-17:50(由于行程原因仅参加平特)"):
            self.assertNotIn("o", who(day + line)["2026-12-26"], line)
        self.cast.hear(self.post(f"{self.md()}\n出席成员:莫莫、琉璃\n*莫莫仅参与平特环节"))
        self.assertEqual(self.cast._load("seat:7")[self.day]["else"], {"1": "~平特"})

    def test_silver_and_unknown_signs(self):
        """银色的那位平常写 🩶；「🧸❄️🕊️🎐」不知道是谁，除去暂休的正好四位：都来了。"""
        crew = [her(1, "甲甲", "Azuki", "红"), her(2, "乙乙", "Hauna", "紫"), her(3, "丙丙", "Moe", "黄"), her(4, "凛", "Rin", "银"), her(5, "陌竹", "Moki", "绿")]
        self.assertEqual(sorted(finish({"dots": ["❤", "💛", "🩶", "💜"]}, crew)["h"]), ["1", "2", "3", "4"])
        self.assertEqual(finish({"dots": ["🧸", "❄", "🕊", "🎐"]}, crew, {"1", "2", "3", "4"}), {"h": ["1", "2", "3", "4"]})
        self.assertNotIn("h", finish({"dots": ["🧸", "❄", "🕊"]}, crew, {"1", "2", "3", "4"}))
        self.assertEqual(finish({"dots": ["🧸", "❄", "🕊", "🎐"]}, crew, idle={"5"}), {"h": ["1", "2", "3", "4"]})

    def test_two_kinds_of_pink_and_signs(self):
        crew = [her(1, "不渝", c="红"), her(2, "愛咪", c="粉"), her(3, "小乱", c="粉"), her(4, "噜噜", c="水")]
        self.assertEqual({k: v for k, v in finish({"dots": ["❤", "🩷", "💝"]}, crew, {"1", "2", "4"}).items()}, {"h": ["1", "2", "3"]})
        self.assertEqual(finish({"dots": ["❤", "💝"]}, crew)["q"], ["2", "3"])
        crew = [her(1, "崎夏"), her(2, "蓝莓"), her(3, "梨夏"), her(4, "小奏")]
        f = finish({"dots": ["🍐", "🃏", "🐥"]}, crew)
        self.assertEqual((sorted(f["h"]), f["x"]), (["1", "3", "4"], ["2"]))

    def test_a_guest_the_official_account_introduced(self):
        """名单里只写了名字：官号介绍她的时候 @ 过谁，就是谁。"""
        found = {"某某某某某某世界Koe": user(31, "某某某某某某世界Koe"), "羽璃neki-丙社": user(32, "羽璃neki-丙社又加了字"), "小白Kino": user(33, "小白Kino-丙社")}
        wb = mock.Mock()
        wb.users.side_effect = lambda q: [found[q]] if q in found else []
        wb.resolve.return_value = None
        wb.timeline.return_value = [self.post("飞行成员 @某某某某某某世界Koe @羽璃neki-丙社", mentions=["某某某某某某世界Koe", "羽璃neki-丙社"])]
        wb.search.return_value = []
        for name, want in (("+koe", ("31", "koe", "")), ("+Neki", ("32", "羽璃", "neki")), ("+小白Kino", ("33", "小白", "Kino"))):
            self.assertEqual(self.cast.do(wb, "face", f"7|{name}"), 1, name)
            f = self.cast.face(name[1:]); self.assertEqual((f["u"], f["n"], f["r"]), want)
        self.assertEqual(self.cast.do(wb, "face", "7|+Someone"), 0)

    def test_the_account_behind_a_supporting_member(self):
        """「支援成员解禁 @我是路人甲 / 丁香 Ding Xiang」：名单上只写「Xiang」的是她，不是别的团里也叫这个名字的那位。"""
        rule = "✦ ───────☀️ ─────── ✦"
        text = f"🏮 甲团Alpha支援成员解禁 🏮\n支援成员\n{rule}\n@我是路人甲 \n近期参与舞台:\n12月\n☀️ 丁香 Ding Xiang\n✦ ───────🦊─────── ✦\n@小狐狸riki\n近期参与舞台:\n11.28(某市)\n✦ ──────待解禁────── ✦\n🍉"
        self.assertEqual(came_in(text), {"我是路人甲": ("丁香", "Ding Xiang")})
        self.assertEqual(came_in("🎐甲团 支援成员披露🎐\n名字:诗雨kiyo\n应援色:水色🩵\n微博指路:@诗诗诗诗"), {"诗诗诗诗": ("诗雨", "kiyo")})
        self.assertEqual(came_in("✨Alpha飞行成员解禁✨\n@路人乙_退出模式\n🎂 04.23\n欢迎参与演出!\n甲团 Alpha", {"甲团alpha"}), {})
        self.assertEqual(came_in("成员披露\n@我是路人甲\n丁香 Ding Xiang"), {})
        self.cast._save("her:xiang", {"s": 2, "u": "61", "a": "丙团-Xiang", "n": "Xiang", "r": "", "c": "蓝", "p": "", "t": "丙团"})
        self.assertEqual(self.cast.face("Xiang", "7")["u"], "61")
        self.cast.sort(self.post(text))
        self.cast.hear(self.post(f"{self.md()}\n出席成员：全员、Xiang"))
        self.assertIsNone(self.cast.face("Xiang", "7"))
        self.assertIn("+Xiang", self.cast._unknown("7"))
        self.store.meta("her-on:xiang", now().isoformat())  # 介绍她以前刚找过同名的：照样要按介绍的账号去找
        self.assertIn(("face", "7|+Xiang"), self.cast.due())
        wb = mock.Mock(**{"resolve.return_value": None, "timeline.return_value": [], "search.return_value": []})
        wb.users.side_effect = lambda q: [user(62, "我是路人甲", "丁团偶像团体成员", "☀️金色担当")] if q == "我是路人甲" else []
        self.assertEqual(self.cast.do(wb, "face", "7|+Xiang"), 1)
        self.assertEqual([self.cast.face("Xiang", "7")[k] for k in "unrc"], ["62", "丁香", "Ding Xiang", "金"])
        self.assertEqual(self.cast.face("Xiang")["u"], "61")
        self.assertNotIn(("face", "7|+Xiang"), self.cast.due())

    def test_her_name_is_in_her_own_tag(self):
        """账号「哈哈哈-」认证是某团成员，每条都带「#人生就是丁香又哈哈#」：名单上的「丁香」就是她。只有一条的、没有认证的，不算。"""
        wb = mock.Mock(**{"resolve.return_value": None, "timeline.return_value": [], "users.return_value": []})
        mine = [{**self.post(f"今天 #人生就是丁香又哈哈##偶像#", url=f"https://weibo.com/62/{i}"), "uid": "62", "author": "哈哈哈-"} for i in range(3)]
        fan = [{**self.post("丁香今天好可爱", url=f"https://weibo.com/63/{i}"), "uid": "63", "author": "路人"} for i in range(3)]
        for posts, why, n in ((mine + fan, "丁团偶像团体成员", 1), (mine[:1] + fan, "丁团偶像团体成员", 0), (mine + fan, "娱乐博主", 0)):
            self.setUp()
            wb.search.side_effect = lambda q: posts if q == "丁香 特典" else []
            wb.profile.side_effect = lambda u: user(int(u), "哈哈哈-", why) if u == "62" else None
            self.assertEqual(self.cast.do(wb, "face", "7|丁香"), n)
        wb.search.side_effect = lambda q: mine if q == "丁香 特典" else []
        wb.profile.side_effect = lambda u: user(62, "哈哈哈-", "丁团偶像团体成员")
        self.setUp()
        self.cast.do(wb, "face", "7|丁香")
        self.assertEqual([self.cast.face("丁香", "7")[k] for k in "unt"], ["62", "丁香", "丁团"])

    def test_a_guest_one_fan_wrote_beside_the_group(self):
        """一个人的帖里同时 @ 了官号、队友和她：算数；只 @ 了她的，要两个人以上。"""
        wb = mock.Mock(**{"resolve.return_value": None, "timeline.return_value": []})
        wb.users.side_effect = lambda q: [user(41, "小霖_Ame")] if q == "小霖_Ame" else []
        wb.search.side_effect = lambda q: [self.post("合影", uid="900", mentions=["小霖_Ame"])]
        self.assertEqual(self.cast.do(wb, "face", "7|+小霖"), 0)
        wb.search.side_effect = lambda q: [self.post("❤️💙 飞行嘉宾", uid="900", mentions=["莫莫Momo_甲团Alpha", "琉璃Ruri_甲团Alpha", "小霖_Ame"])]
        self.assertEqual((self.cast.do(wb, "face", "7|+小霖"), self.cast.face("小霖")["u"]), (1, "41"))

    def test_her_stage_name_is_not_in_the_account(self):
        """名单写「丁香」，账号叫「某某某世界Lila-甲团」：官号写过「💜丁香らいら@某某某世界Lila-甲团」，就是她。"""
        wb = mock.Mock(**{"resolve.return_value": None, "timeline.return_value": []})
        wb.users.side_effect = lambda q: [user(41, "某某某世界Lila-甲团Alpha")] if q == "某某某世界Lila-甲团Alpha" else []
        row = "💜丁香らいら@某某某世界Lila-甲团Alpha\n💙琉璃るり@琉璃Ruri_甲团Alpha"
        wb.search.side_effect = lambda q: [self.post(row, uid="7", mentions=["某某某世界Lila-甲团Alpha", "琉璃Ruri_甲团Alpha"])]
        self.assertEqual(self.cast.do(wb, "face", "7|+丁香"), 1)
        self.assertEqual([(m["n"], m["r"]) for m in self.cast.crew("7") if m["u"] == "41"], [("丁香", "Lila")])
        row = "💙星夜せいや@琉璃Ruri_甲团Alpha"  # 早就收进来了，只是账号上写的是另一个名字
        self.setUp()
        self.assertEqual(self.cast.do(wb, "face", "7|+星夜"), 1)
        self.assertEqual([(m["n"], m["k"]) for m in self.cast.crew("7") if m["a"] == "琉璃Ruri_甲团Alpha"], [("星夜", "琉璃")])
        fan = lambda uid, t: {"uid": uid, "text": t}
        for posts, want in (([fan("900", "🤍莫莫@某某某-甲团")], []), ([fan("900", "🤍莫莫@某某某-甲团"), fan("901", "莫莫もも @某某某-甲团")], ["某某某-甲团", "莫莫", ""]),
                            ([fan("7", "莫莫生日快乐@某某某-甲团")], []), ([fan("7", "莫莫Momo(@某某某-甲团)")], ["某某某-甲团", "莫莫", "Momo"]), ([fan("7", "莫莫@某某某-甲团\n莫莫@别的号-甲团")], [])):
            self.assertEqual(paired(posts, "莫莫", "7"), want)

    def test_a_graduate_back_as_a_guest(self):
        wb = mock.Mock(**{"resolve.return_value": None, "timeline.return_value": [], "search.return_value": [], "users.return_value": []})
        wb.profile.side_effect = lambda u: user(int(u), {"51": "别的名字", "52": "秋凪求职中_休息版"}[u])
        self.cast.bye.update({"7|51": "2026-10-01", "7|52": "2026-12-18", "8|53": "2026-12-18"})
        self.assertEqual((self.cast.do(wb, "face", "7|+秋凪"), self.cast.face("秋凪")["u"], self.cast.face("秋凪")["n"]), (1, "52", "秋凪"))

    def test_nicknames_in_a_list(self):
        crew = [*CREW, {**her(5, "斎", "ITSUKI"), "k": "咬"}]
        for word, want in (("莫琉云可咬", ["1", "2", "3", "4", "5"]), ("咬", ["5"]), ("练习生莫莫", ["1"])):
            self.assertEqual(sorted(finish({"plus": [word]}, crew)["h"]), want, word)
        g = who("12.26 场地一\n出席成员：莫莫、飞行成员chiri、飞行成员小啊橙")["2026-12-26"]
        self.assertEqual((g["h"], g["g"]), (["莫莫"], ["chiri", "小啊橙"]))

    def test_shapes_of_a_member_table(self):
        """官号置顶的成员表：爱心、「某色担当」、写在上一行的颜色、小图标，都认得。"""
        want = [("甲甲_星团", "红", ""), ("乙乙_星团", "蓝", ""), ("丙丙_星团", "粉", "")]
        for text in ("【✪ 星团 ✪】\n某某事务所所属偶像团体,为您带来闪光!\n\n红色担当@甲甲_星团\n蓝色担当💙@乙乙_星团\n粉色担当@丙丙_星团\n\n特典规则:网页链接\n摄影@某某",
                     "♡成员\n❤️@甲甲_星团\n💙@乙乙_星团\n🩷@丙丙_星团 (见习)\n✈️@客人_外团 (飞行成员)\n♡行程", "❤️@甲甲_星团 💙@乙乙_星团 🩷@丙丙_星团",
                     "甲甲|红色担当\n@甲甲_星团\n\n乙乙|蓝色担当\n@乙乙_星团\n\n丙丙|桃色担当\n@丙丙_星团\n━━━\n暂休成员\n丁丁|紫色担当",
                     "❤️@甲甲_星团\n诞生日：02.29\n💙@乙乙_星团\n诞生日：05.12\nMBTI：INFP\n🩷@丙丙_星团\n诞生日：07.22", "甲（红色）：@甲甲_星团\n乙（深蓝色）：@乙乙_星团\n丙（粉色）：@丙丙_星团"):
            self.assertEqual(enrolled(text, {"星团"}), want, text)
        self.assertEqual([a for a, *_ in enrolled("🥕@甲甲_星团\n☁️@乙乙_星团\n🧀@丙丙_星团\n👾@丁丁_星团\n❓@星团会社大好专", {"星团"})], ["甲甲_星团", "乙乙_星团", "丙丙_星团", "丁丁_星团"])
        self.assertEqual(enrolled("甲（红色）：@某星的甲\n乙（烟草色）：@某星的乙\n丙（粉色）：@某星的丙\n丁（银色）：@某星的丁"), [("某星的甲", "红", ""), ("某星的乙", "", ""), ("某星的丙", "粉", ""), ("某星的丁", "银", "")])
        self.assertEqual(enrolled("🐱@甲甲_星团\n🦦@乙乙_星团\n🖤@丙丙_星团", {"星团"}), [("甲甲_星团", "", "🐱"), ("乙乙_星团", "", "🦦"), ("丙丙_星团", "黑", "")])
        self.assertEqual(enrolled("红色担当@甲甲_星团\n青色担当💙@乙乙_星团\n粉色担当@丙丙_星团", {"星团"})[1], ("乙乙_星团", "青", "💙"))  # 显示青色，名单上用的是 💙
        for text in ("🐱@甲甲\n🦦@乙乙\n🐰@丙丙", "毕业成员\n❤️@甲甲_星团\n💙@乙乙_星团\n🩷@丙丙_星团", "出席成员:\n🐱@甲甲_星团\n🦦@乙乙_星团\n🐰@丙丙_星团"):
            self.assertEqual(enrolled(text, {"星团"}), [], text)

    def test_a_member_table_without_colours(self):
        """「成员名录」「成员」下面一行一位、账号都带团名：没写颜色也是成员表；出席、参与的不是，账号不带团名的不是。"""
        for t in ("「成员名录」\n\n⟢ No.01|@甲甲_星团\n⟢ No.02|@乙乙_星团\n⟢ No.03|@丙丙_星团\n\n初次见面", "🍄成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团 (预备生)\n特典规则:网页链接", "🌍【团体成员】\n勇者:@甲甲_星团\n骑士:@乙乙_星团\n歌者:@丙丙_星团", "【Member】\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团\n\n暂休:@丁丁_星团"):
            self.assertEqual(enrolled(t, {"星团"}), [("甲甲_星团", "", ""), ("乙乙_星团", "", ""), ("丙丙_星团", "", "")], t)
        for t in ("出席成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团", "参与成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团", "成员:\n@甲甲_星团\n@乙乙_星团", "成员:\n@甲甲\n@乙乙\n@丙丙", "12.27 上海\n成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团\n演出时间:14:00-14:20", "圣诞宿题切\n成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团"):  # 说的是某一场、宿题切的，不在上面的不是走了
            self.assertEqual(enrolled(t, {"星团"}), [], t)
        self.assertEqual([a for a, *_ in enrolled("成员:\n@甲甲_星团\n@乙乙_星团\n@丙丙_星团\n前成员:@丁丁_星团\n摄影:@戊戊_星团", {"星团"})], ["甲甲_星团", "乙乙_星团", "丙丙_星团"])

    def test_marks_on_the_member_table(self):
        for t, want in (("💜@甲_某团\n常驻飞行:\n🩷@乙_某团\n💛@丙", {"乙_某团": "飞行", "丙": "飞行"}), ("🧡 @甲 [暂休]", {"甲": "暂休"}), ("暂休成员\n🌙甲甲 | 紫色担当\n@甲甲_某团", {"甲甲_某团": "暂休"}),
                        ("【暂休】\n@甲_某团", {"甲_某团": "暂休"}), ("💚@甲_乙团 *兼任@乙团BETA", {"甲_乙团": "兼任"}), ("💚@甲_某团 *兼任@乙团BETA", {})):
            self.assertEqual(parts(t), want, t)
        self.assertEqual(enrolled("🩷@甲_某团\n🧡@乙_某团 *兼任@丁团\n💚@丙_丁团 *兼任@丁团"), [("甲_某团", "粉", ""), ("乙_某团", "橙", ""), ("丙_丁团", "绿", "")])

    def test_one_post_introduces_one_member(self):
        for t, want in (("新体制成员公开 2/7\n@莫莫_甲团\n担当色:紫色", ("莫莫_甲团", "紫", "")), ("飞行成员披露\n昵称:乙\n代表色 青色\n成员微博:@乙乙", ("乙乙", "青", "飞行")), ("NAME:壹\nColor:红\n昵称 @壹_某团", ("壹_某团", "红", "")),
                        ("成员介绍 @甲 @乙 红色担当", None), ("成员@甲 毕业公告 担当色:红", None), ("今天@甲 穿了红色的衣服", None)):
            self.assertEqual(introduced(t), want, t)

    def test_a_colour_written_at_the_end_of_a_row(self):
        """「应援色:丁香紫(A182D8)@小染_某团」一行一位；「COLOR-蓝」用短横连着写。"""
        crew = [her(1, "小染", a="小染_甲团"), her(2, "立夏", a="立夏_甲团"), her(3, "霜霜", a="霜霜_甲团")]
        p = lambda t, uid="9": {"text": t, "uid": uid, "author": "甲团", "at": now(), "url": "u"}
        rows = shades(p("成员指路:\n🍓立夏,生日5.6,应援色:草莓红(C7323D)@立夏_甲团\n🌈小染,生日3.31,应援色:丁香紫(A182D8)@小染_甲团"), crew, "9")
        self.assertEqual({(a, c) for a, c, n in rows if n > 2}, {("立夏_甲团", "红"), ("小染_甲团", "紫")})
        self.assertEqual(introduced("【档案解禁·其四】\n治療型·霜霜\n@霜霜_甲团\n🌀DATE-1213\n🌀COLOR-蓝"), ("霜霜_甲团", "蓝", ""))
        self.assertEqual([x for x in shades(p("应援色:丁香紫 真好看@小染_甲团", "77"), crew, "9") if x[2] > 2], [])  # 别人随口说的不算

    def test_a_month_she_cannot_come(self):
        """「因个人行程安排,无法参加团队一月活动,回归时间预计在2027年2月」：歇一月这一个月。"""
        crew = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝")]
        for t, want in (("【因成员@莫莫_甲团 个人行程安排,无法参加团队一月活动,回归时间预计在2027年2月💛莫莫♧福利券售卖时间另行计算】", {"1": ["2027-01-01", "2027-01-31"]}),
                        ("成员琉璃因学业原因不参加2027年1月份的所有演出", {"2": ["2027-01-01", "2027-01-31"]}), ("莫莫无法参加1月3日的活动", {})):
            self.assertEqual(resting({"text": t, "at": dt.datetime(2026, 12, 29, 20)}, crew), want, t)

    def test_outside_the_ship(self):
        """「场外特典活动」下一行「12 月 31 日 21:30—22:00」：是特典时间，在场外。"""
        t = "❄️ 某某 珠江跨年航班 ❄️\n📅 活动日期:2026 年 12 月 31 日\n⏰ 活动时间:21:00—00:30\n📍 活动地点:某某号\n\n⚠️ 场外特典活动\n12 月 31 日 21:30—22:00\n到场小伙伴可领取成员偶像无料一份"
        self.assertEqual(stands(t, AT, ["甲团"]), {"2026-12-31": [[1290, 1320, "", "场外", None]]})

    def test_the_place_before_the_time(self):
        """「见面会时间:三楼 22:30-00:30」「见面会时间:谷多星C 17:25-19:25」：地点写在时间前面；「见面会衣装」就是那天穿的。"""
        for say, spot in (("物贩信息:谷多星E区19:00-20:30", "谷多星E区"), ("📷时间:仅平特19:00~20:30\n(场内二楼C)", "场内二楼C"), ("📷时间:仅平特19:00~20:30\n(以现场实际时间为准)", ""), ("📷平特:19:00~20:30(B区)\n(场内请保持安静)", "B区")):
            self.assertEqual(stands(f"12月31日(周四)\n📍地点:广州·某某馆\n🎶时间:18:20-18:40\n{say}", AT)["2026-12-31"][0][3:], [spot, 1100], say)
        t = "日期:12.31 1:45\n地点:某某里\n出席:全员\n见面会时间:三楼 22:30-00:30\n见面会衣装:「光」\n\n日期:01.02 16:40-17:05\n地点:某某馆\n出席:全员\n见面会时间:谷多星C 17:25-19:25\n见面会衣装:「SanderSonII」"
        self.assertEqual(stands(t, AT, ["甲团"]), {"2026-12-31": [[1350, 1470, "", "三楼", 1545]], "2027-01-02": [[1045, 1165, "", "谷多星C", 1000]]})
        self.assertEqual({d: g["wear"] for d, g in seats(t, AT, CREW, ["甲团"]).items()}, {"2026-12-31": "光", "2027-01-02": "SanderSonII"})

        got = stands("12.27 某某市 某某嘉年华\n演出时间:15:50-16:10\n特典会时段:16:25-17:30(舞台及特典区域如图二所示)", AT, ["甲团"])  # 「如图」不是地方
        self.assertEqual(got, {"2026-12-27": [[985, 1050, "", "", 950]]})

    def test_when_she_takes_a_break(self):
        crew, p = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝")], lambda t: {"text": t, "at": dt.datetime(2026, 12, 18, 11)}
        for t, want in (("成员莫莫Momo因学业原因,即日起暂停一切活动", {"1": ["2026-12-18", ""]}), ("成员 琉璃 将于2026年12月27日上海演出结束后暂时停止偶像活动,暂休", {"2": ["2026-12-28", ""]}),
                        ("❗️本场为❤️暂休前最后一场❗️\n📅2026年12月19日", {"1": ["2026-12-20", ""]}), ("成员莫莫将于12月30日正式回归", {"1": ["", "2026-12-29"]}), ("莫莫今天请假,感谢理解", {}), ("本团即日起暂停活动", {})):
            self.assertEqual(resting(p(t), crew), want, t)

    def test_the_schedule_in_a_long_pinned_post(self):
        """置顶的长帖早先看过、行程没记下的，补看一次全文；看过就不再看。"""
        d = (now() + dt.timedelta(days=9)).date(); wb = mock.Mock(); wb.users.return_value = []
        p = {**self.post("甲团Alpha 指路 ...全文", at=now(), id="wb:5:0"), "long": True, "uid": "7", "url": "https://weibo.com/7/L"}
        wb.full_text.return_value = {"text": f"近期行程\n{d.month}.{d.day} 上海 世界树"}
        self.store.meta("top:7", f"wb:5:0@{p['at'].isoformat()}#5")
        for _ in range(2): self.cast._pinned(wb, "7", [p], lambda: None)
        self.assertEqual((wb.full_text.call_count, json.loads(self.store.meta("trip:7"))["days"][d.isoformat()][:2]), (1, ["上海", "新世界树剧场"]))

    def test_the_official_table_has_the_last_word(self):
        """颜色照官号写的改，没收进来的补上，表上没有、最近也没提过的不再算；下次搜到她的账号也不加回来。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo", c="红"), her(2, "琉璃", "Ruri", c="紫"), her(3, "云羽", "Kumoha"), her(5, "旧人"), her(6, "刚来")])
        wb = mock.Mock()
        wb.users.side_effect = lambda q: [user(4, q, bio="DM🚫")] if q == "可可Koko_甲团Alpha" else []
        p = self.post("【成员微博】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🐰@云羽Kumoha_甲团Alpha\n💛@可可Koko_甲团Alpha\n\n特典规则", at=now())
        self.cast._pinned(wb, "7", [p], lambda: None, {self.cast.crew("7")[4]["a"]})
        self.assertEqual([(m["n"], m["c"], m.get("s", "")) for m in self.cast.crew("7")], [("莫莫", "红", ""), ("琉璃", "蓝", ""), ("云羽", "", "🐰"), ("刚来", "", ""), ("可可", "黄", "")])
        self.assertEqual((self.cast.on("7"), json.loads(self.store.meta("off:7"))), ({"1", "2", "3", "4"}, ["5"]))
        self.assertEqual(sorted(finish({"dots": ["❤", "🐰"]}, self.cast.crew("7"))["h"]), ["1", "3"])
        self.cast.keep("7", [*self.cast.crew("7"), her(8, "旧名", c="绿"), her(9, "旧人二", c="橙")])
        wb.users.side_effect = lambda q: []
        wb.resolve.return_value, wb.search.return_value = None, []
        self.cast._pinned(wb, "7", [self.post(p["text"].replace("\n\n特典", "\n💚@新名_甲团Alpha\n\n特典"), at=now(), id="b")], lambda: None)
        self.assertEqual([m["n"] for m in self.cast.crew("7")][-2:], ["可可", "旧名"])  # 搜不到「新名」，绿色的那位多半就是她
        self.cast.keep("7", [her(1, "莫莫", "Momo"), her(2, "琉璃", "Ruri", c="紫"), her(9, "旧人二")])
        self.cast._pinned(wb, "7", [{**p, "id": "c", "at": now() - dt.timedelta(days=70)}], lambda: None)
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")], [("莫莫", "红"), ("琉璃", "紫"), ("旧人二", "")])  # 两个月没改过的表，只补颜色

    def test_a_colour_with_no_heart_of_its_own(self):
        """青、银、金没有自己的心：表上那一行没画心、或者她还没有颜色，都照样读。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo", c="青"), her(2, "琉璃", "Ruri", c="银"), her(3, "云羽", "Kumoha")])
        self.cast._pinned(mock.Mock(**{"users.return_value": [], "resolve.return_value": None, "search.return_value": []}), "7", [self.post("【成员微博】\n❤️@可可Koko_甲团Alpha\n🐰@莫莫Momo_甲团Alpha\n🤍@琉璃Ruri_甲团Alpha\n🐱@云羽Kumoha_甲团Alpha\n\n特典规则", at=now())], lambda: None)
        self.assertEqual([(m["n"], m["c"], m.get("s", "")) for m in self.cast.crew("7")], [("莫莫", "青", "🐰"), ("琉璃", "银", "🤍"), ("云羽", "", "🐱")])
        self.assertEqual(self.cast._admit(mock.Mock(), "7", [("云羽Kumoha_甲团Alpha", "金")], lambda: None), 1)
        self.assertEqual(self.cast.crew("7")[2]["c"], "金")

    def test_the_colour_she_has_here(self):
        """别的团来支援的，在这边是另一种颜色：「支援成员 @莫莫… 担当色-白色」。本团的成员已有颜色，不因为一条介绍就改。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast._save("part:7", {"1": ["支援", "", self.day]})
        say = lambda i, a: {**self.post(f"甲团Alpha 部员披露\n支援成员 @{a}\n姓名-某某\n担当色-白色", at=now(), id=f"wb:{i}:0"), "uid": "7"}
        for i, m in enumerate(CREW[:2]):
            self.cast.roll(mock.Mock(**{"users.return_value": [], "resolve.return_value": None, "search.return_value": []}), say(i, m["a"]))
        self.assertEqual([m["c"] for m in self.cast.crew("7")][:2], ["白", "蓝"])

    def test_a_new_group_introduced_one_by_one(self):
        """新团「成员解禁 (2/6)」一条一位：去搜官号的这几条，都收进来；账号里没写团名的，名字照官号写的「Code Name:12」。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo")])
        say = lambda i, a, n: {**self.post(f"【檔 案 解 禁】\n({i}/6)\nCode Name:{n}\n【@{a} 】", at=now(), id=f"wb:{i}:0"), "uid": "7"}
        posts = {"甲团Alpha 解禁": [say(2, "燐夜Rinnoku_甲团Alpha", "燐夜/Rinnoku"), say(5, "小猫小猫r", "12"), {**say(6, "路人某某", "路人"), "uid": "99"}]}
        face = lambda u, n: {"uid": u, "name": n, "fans": "9", "why": "", "bio": "", "sex": "f", "face": "f"}
        found = {"燐夜Rinnoku_甲团Alpha": [face("21", "燐夜Rinnoku_甲团Alpha")], "小猫小猫r": [{**face("22", "小猫小猫r"), "bio": "DM都会看 乙团小猫-甲团Alpha.飞行成员12"}], "路人某某": [face("23", "路人某某")]}
        wb = mock.Mock(**{"timeline.return_value": [], "search.side_effect": lambda q: posts.get(q, []), "users.side_effect": lambda q: found.get(q, []), "resolve.return_value": None, "profile.return_value": {}})
        self.cast.homes.known = {}
        for _ in range(2):  # 过几天再找一遍：账号里没写团名，也还在
            self.cast._crew(wb, "7", lambda: None)
            self.assertEqual([(m["u"], m["n"], m["r"]) for m in self.cast.crew("7")], [("1", "莫莫", "Momo"), ("21", "燐夜", "Rinnoku"), ("22", "12", "")])
        self.assertEqual({u: x[0] for u, x in self.cast.part("7").items()}, {"22": "飞行"})

    def test_words_for_her_own_colour(self):
        """「みどり担当」「黄色担当💛」是她的颜色；「我是某某的黑色担当」说的是她推的人。"""
        me = {**her(1, "莫莫", "Momo"), "c": ""}
        for text, want in (("甲团Alpha みどり担当 莫莫", "绿"), ("甲团Alpha的桃色担当 莫莫です", "粉"), ("黄色担当💛", "黄"), ("今天的天气很好", ""), ("是所有颜色聚在一起的光\n档案标识色 白\n档案编号 IM003", "白"), ("檔案表示色:♠️黑色/ black /", "黑")):
            self.assertEqual(self_shade({**self.post(text), "uid": "1"}, me, [me]) or "", want, text)

    def test_a_colour_nobody_owns(self):
        """官号写的出席爱心一人一颗，却有一颗全团没有人认：有人的颜色记错了，看各人自己怎么写，剩下一位一颗的就是她。"""
        self.cast.homes.known = {}; self.store.meta("top:7", "x#5")
        crew = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "水"), her(3, "云羽", "Kumoha", "蓝"), her(4, "可可", "Koko", "粉")]
        own = {"1": "💛莫莫!\n💛1.18\n所属@甲团Alpha_Official", "2": "琉璃是谁\n所属 @甲团Alpha_Official 🩷\n不是很典型的白羊座"}
        def look(u):
            if u == "4":
                raise sources.Locked("主页需登录查看")
            return [{**self.post(own.get(u, "今天好冷❤️")), "uid": u}]
        wb = mock.Mock(); wb.profile.return_value = {"bio": "DM🚫但是都会看的"}; wb.timeline.side_effect = look
        for says, want in (("🩵💛🩷", "红水蓝粉"), ("🩵💛🩷❤️", "黄粉蓝红")):  # 有人没来的说不准
            self.cast.keep("7", crew); self.store.meta("seat:7", "{}"); self.store.meta("hue-try:7", "")
            self.cast.hear(self.post(f"演出情报 {self.md()}\n出席成员:{says}"))
            self.assertEqual(("hue", "7") in self.cast.due(), len(says.replace("\ufe0f", "")) == 4, says)
            self.cast.do(wb, "hue", "7")
            self.assertEqual("".join(m["c"] for m in self.cast.crew("7")), want, says)
        self.assertNotIn(("hue", "7"), self.cast.due())

    def test_a_table_not_brought_up_to_date(self):
        """官号置顶的成员表上还有一位，可表写好以后公布的出席名单场场都没有她那颗心：毕业了，表还没改，不收。写着暂休的照收。"""
        self.cast.homes.known = {}; d = dt.date.fromisoformat(self.day) + dt.timedelta(days=1)
        rows = "【成员微博】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha\n💛@可可Koko_甲团Alpha\n💜@小夜Yoru_甲团Alpha"
        wb = mock.Mock(); wb.users.side_effect = lambda q: [{"uid": "5", "name": "小夜Yoru_甲团Alpha", "fans": "900", "why": "", "bio": "", "sex": "f", "face": "p5"}] if "小夜" in q else []
        table = lambda s: {**self.post(s, id="9"), "at": now() - dt.timedelta(days=2), "mentions": []}
        for days, text, want in ((2, rows, 4), (2, rows + " (暂休)", 5), (1, rows, 5)):  # 只有一场没来的，可能只是那天有事
            self.cast.keep("7", CREW); self.store.meta("seat:7", "{}")
            self.cast.hear(self.post("\n\n".join(f"{self.md()}\n出席成员:❤️💙🩷💛" if i == 0 else f"{d.month}.{d.day}\n出席成员:❤️💙🩷💛" for i in range(days))))
            self.assertEqual(len(self.cast._load("seat:7")), days)
            self.cast._enrol(wb, "7", table(text), set(), lambda: None)
            self.assertEqual(len(self.cast.crew("7")), want, (days, text[-6:]))

    def test_looking_for_a_colour_by_the_word(self):
        """头一页没写，就搜「账号 担当」。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo"), her(2, "琉璃", "Ruri", c="蓝")])
        wb = mock.Mock(); wb.profile.return_value = {"bio": "DM🚫但是都会看的💜"}; self.cast.homes.known = {}
        wb.timeline.return_value = [self.post("今天好冷")]
        wb.search.side_effect = lambda q: [{**self.post("甲团Alpha 绿色担当 莫莫Momo 请多指教"), "uid": "1"}] if q.endswith(" 担当") else []
        self.assertEqual(self.cast.do(wb, "hue", "1"), 1)
        self.assertEqual((self.cast.her("1")["c"], wb.search.call_count), ("绿", 1))
        self.cast.keep("7", [her(1, "莫莫", "Momo", c="绿"), her(3, "云羽", "Kumoha")])  # 自我介绍只露出开头：展开再看
        wb.timeline.return_value = [{**self.post("【自我介绍】初次见面 ...全文"), "uid": "3", "long": True}, {**self.post("今天吃了什么 ...全文"), "uid": "3", "long": True}]
        wb.full_text.side_effect = lambda p: {**p, "text": "【自我介绍】初次见面\n甲团Alpha 橙色担当 云羽です", "long": False}
        self.cast.do(wb, "hue", "3"); self.assertEqual((self.cast.her("3")["c"], wb.full_text.call_count), ("橙", 1))

    def test_her_colour_in_her_bio(self):
        """简介里写着「某某团白色担当」「❤️担」的，直接就是；写的是别的团的颜色、随手点缀的爱心不算。"""
        me = {**her(3, "云羽", "Kumoha"), "c": ""}
        for bio, want in (("甲团Alpha青🩵 dm不看", "青"), ("甲团Alpha的🩵 dm不看", ""), ("北京甲团Alpha❤️担，🚫dm。 心外无物。", "红"), ("花与心事白色担当🤍云羽  dm只看不回哦💕🐼", "白"), ("ピンク担当|DM🚫但是可以看到哦| 请一直喜欢我吧 ♡", "粉"), ("@甲团Alpha 🩷你好呀我是云羽🐾", "粉"),
                          ("乙团Beta粉色担当 dm🚫 未来一直都有你们", ""), ("易碎物品请轻拿轻放❄️🤍🚫回复dm 但是会看喔", ""), ("乙团的红担｜甲团Alpha 的蓝担", "蓝"), ("以前是蓝色担当 现在是绿色担当", "绿"), ("", ""), ("狂想！天外剧团橙色小丑担当🧡🃏", "橙"), ("「甲团Alpha」湖水绿担当💚 梦想是一天睡满16小时", "绿"), ("163公分的INFP大熊猫 代表色是百合白", "白"), ("希望云羽的生命里有更多大家的身影🤍", ""), ("蓝推担 只推💙", "")):
            self.assertEqual(bio_shade(bio, me, [me], lambda s: "乙团" in s), want, bio)
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo", c="蓝"), her(3, "云羽", "Kumoha")])
        self.cast.homes.known = {"甲团Alpha": "7", "乙团Beta": "8"}
        wb = mock.Mock(); wb.timeline.return_value = wb.search.return_value = []
        wb.profile.return_value = {"bio": "乙团Beta 粉色担当"}; self.cast.do(wb, "hue", "3"); self.assertEqual(self.cast.her("3")["c"], "")
        wb.profile.return_value = {"bio": "甲团Alpha 紫色担当"}; wb.timeline.reset_mock(); self.cast.do(wb, "hue", "3")
        self.assertEqual((self.cast.her("3")["c"], wb.timeline.called), ("紫", False))
        self.cast.keep("8", [her(5, "卷卷", c="红"), her(3, "云羽", "Kumoha")]); self.cast.at = None  # 在两个团，这个团还没有颜色：写明是这个团的才算
        wb.timeline.return_value = [{**self.post("甲团Alpha 紫色担当 云羽です"), "uid": "3"}, {**self.post("我是乙团Beta的云羽\n代表色 薄荷绿"), "uid": "3"}]
        self.cast.do(wb, "hue", "3")
        self.assertEqual([next(x["c"] for x in self.cast.crew(h) if x["u"] == "3") for h in "78"], ["紫", "绿"])

    def test_a_card_about_her(self):
        """应援会写的成员资料卡、官号只写了艺名的成员档案，都说得准是什么颜色；写了两位、没有资料的只是随口一说。"""
        crew = [her(1, "莫莫", "Momo", c="蓝"), her(3, "云羽", "Kumoha")]; a = crew[1]["a"]
        card = lambda t: {**self.post(t), "uid": "99", "author": "云羽应援会"}
        self.assertIn((a, "粉", 3), shades(card(f"【云羽基本信息】\n生日:9月15日\n星座:处女座\n家乡:某市\n微博: @{a} \n应援色:粉色"), crew, "7"))
        for t in (f"@{a} 今天好可爱 应援色:粉色", f"生日:9月15日\n星座:处女座\n@{a} @{crew[0]['a']} \n应援色:粉色", "生日:9月15日\n星座:处女座\n应援色:粉色"):
            self.assertNotIn(3, [v[2] for v in shades(card(t), crew, "7")], t)
        self.assertEqual(introduced("🎀【练习生甜心档案初披露】🎀\n甜心名字:云羽kumo\n代表色&应援色:樱花粉🌸\n生日&星座:9.14处女座", True), ("云羽kumo", "粉", ""))
        self.assertIsNone(introduced("🎀【练习生甜心档案初披露】🎀\n甜心名字:云羽kumo\n代表色&应援色:樱花粉🌸"))

    def test_the_pinned_list_tells_two_of_one_colour_apart(self):
        """两位都是蓝色，官号置顶的「成员微博」里只有琉璃：写着 💙 的就是琉璃；写「全员」时，名单以外的那位说不准。"""
        crew = [*CREW, her(5, "卷卷", c="蓝")]
        self.cast.keep("7", crew)
        text = "【自我介绍】\n@甲团Alpha_Official\n\n📖【成员微博】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha\n💛@可可Koko_甲团Alpha\n\n📷@路人_摄影"
        self.assertEqual(roll(self.post(text), crew), ["1", "2", "3", "4"])
        self.assertEqual(roll(self.post("今天的演出\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha"), crew), [])
        wb = mock.Mock()
        wb.full_text.return_value = {"text": text, "mentions": []}
        wb.timeline.return_value = [self.post("【自我介绍】...全文", long=True, id="9"), self.post(f"演出情报 {self.md()}\n出席成员:❤️💙🩷")]
        self.cast.hear(wb.timeline.return_value[1])
        self.store.meta("hear-at:7", now().isoformat())
        self.assertEqual(self.cast.due()[:2], [("ear", "7"), ("seat", "7")])  # 听法改进以后先重听一遍，然后照旧
        self.store.meta("ear:7", str(EAR))
        self.assertEqual(self.cast.due()[0], ("seat", "7"))
        self.cast.do(wb, "seat", "7")
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual((s["h"], s.get("q")), ([0, 1, 2], None))
        g = finish({"all": True}, crew, self.cast.on("7"))
        self.assertEqual((g["h"], g["q"]), (["1", "2", "3", "4"], ["5"]))
        self.assertNotIn(("seat", "7"), self.cast.due())
        self.cast.do(wb, "seat", "7")
        self.assertEqual(wb.full_text.call_count, 1)

    def test_guests_of_a_birthday_stage(self):
        """歌单上的「小夜Fr.乙团」：寿星那一组的嘉宾。换成公司名的，在寿星自己团里找。"""
        self.cast.homes = mock.Mock(of=lambda n: {"甲团Alpha": "7", "乙团": "8"}.get(n), hers=lambda n, i: "1" if n == "莫莫生日SP" else None)
        self.cast.keep("8", [her(11, "小夜", "Yoru", "紫", "小夜Yoru_乙团"), her(12, "小昼", a="小昼_乙团"), her(13, "可可", a="可可_乙团")])
        self.cast.plan([{"id": 1, "date": self.day, "start": "13:00", "city": "广州", "lineup": ["甲团Alpha", "乙团", "莫莫生日SP"]}], {"广州"})
        self.assertEqual(self.cast.solo, {"1": {"name": "莫莫", "days": [self.day], "with": {"7", "8"}, "near": True}})
        self.assertIn(("song", "1"), self.cast.due())
        self.cast.songs(self.post("琉璃生诞『SONGLIST』", url="u0", pics=["other"]))
        self.assertIsNone(self.store.meta("songs"))
        self.cast.songs(self.post("莫莫2026生诞『SONGLIST & GUEST』", url="u1", pics=["list"], at=now() - dt.timedelta(hours=3)))
        self.cast.songs(self.post("莫莫生诞的歌单公开", url="u2", pics=["plain"]))
        lines = ["01.某首歌", "琉璃Fr.某某文化 小夜Fr.乙团", "02.另一首", "可可Fr.某某文化 路人甲Fr.丙团", "小夜Fr.乙团路人甲Fr.丙团"]
        self.store.meta("pic:list", json.dumps({"v": READER, "text": lines}))
        self.store.meta("pic:plain", json.dumps({"v": READER, "text": ["01.某首歌", "莫莫"]}))
        got = self.cast.tell({"甲团Alpha": "7", "莫莫生日SP": "1"})["1"]
        s = got["s"][self.day]
        self.assertEqual((s["h"], s["k"], s["sp"], [(x[0], x[1], x[5]) for x in s["p"]]), ([0], "u1", 1, [("2", "琉璃", ""), ("11", "小夜", "乙团"), ("4", "可可", ""), ("", "路人甲", "")]))
        self.assertLessEqual({"p1", "p2", "p11"}, set(self.cast.faces()))
        self.cast.songs(self.post("莫莫生日SP 歌单&特典\nSP助演嘉宾(随机排序,不分先后): 小昼/琉璃/路人乙", url="u3", at=now() + dt.timedelta(minutes=1)))
        got = self.cast.tell({"甲团Alpha": "7", "莫莫生日SP": "1"})["1"]["s"][self.day]
        self.assertEqual((got["k"], [(x[0], x[1], x[5]) for x in got["p"]]), ("u3", [("12", "小昼", "乙团"), ("2", "琉璃", ""), ("", "路人乙", "")]))

    def test_guests_written_in_the_post(self):
        for text, want in (("SP助演嘉宾（随机排序，不分先后）：云宝/沐樱/白川莉奈", ([], ["云宝", "沐樱", "白川莉奈"])), ("嘉宾：敬请期待", ([], [])), ("🎀GUEST\n@小夜_乙团\n@小昼_乙团\n\n📷@路人", (["小夜_乙团", "小昼_乙团"], [])),
                           ("出席成员：@莫莫_甲团Alpha\n飞行嘉宾：@小夜_乙团", ([], [])), ("『SONGLIST & GUEST』\n转发抽2位\n@微博抽奖平台", ([], [])), ("guest：@小夜_乙团 @小昼_乙团", (["小夜_乙团", "小昼_乙团"], [])),
                           ("◇莫莫生日SP歌单预告◇\n1️⃣solo\n\n2️⃣四粉一蓝\n@小夜_乙团 \n@小昼_乙团\n\n📷@路人", (["小夜_乙团", "小昼_乙团"], [])), ("本周行程\n1.公演 @某某剧场", ([], []))):
            self.assertEqual(invited(text), want, text)

    def test_names_on_a_song_list(self):
        for line, known, want in (("KannaFr.Rever 初一Fr.七韵文化", set(), [("Kanna", "Rever"), ("初一", "七韵文化")]), ("卓卓Fr.ReHeartMisakiFr.七韵文化", {"misaki"}, [("卓卓", "ReHeart"), ("Misaki", "七韵文化")]),
                                  ("暮暮 Fr.Diamond", set(), [("暮暮", "Diamond")]), ("恋栀Fr.Re:Comi!", set(), [("恋栀", "Re:Comi")]), ("Friday night", set(), []), ("泡芙Fr.Re:Comi云云Fr.Re:Comi", set(), [("泡芙", "Re:Comi"), ("云云", "Re:Comi")])):
            self.assertEqual(pairs([line], known), want, line)

    def test_a_plain_name_needs_the_group(self):
        """同名的陌生人不算；官号 @ 过的「名字_团名」才是她，还补进成员。"""
        self.cast.hear(self.post(f"{self.md()}\n出席成员：莫莫、小绒、天使用户6502"))
        self.assertEqual(self.cast._unknown("7"), ["+小绒", "+天使用户6502"])
        self.assertEqual([x[1] for x in self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["p"]], ["小绒", "天使用户6502"])
        wb = mock.Mock()
        wb.timeline.return_value, wb.search.return_value = [self.post("今日看板娘", mentions=["甲团Alpha-小绒"])], []
        wb.users.side_effect = lambda q: [user(31, "小绒", bio="美妆日常")] if q == "小绒" else [user(32, "甲团Alpha-小绒")] if q == "甲团Alpha-小绒" else []
        self.assertEqual(self.cast.do(wb, "face", "7|+小绒"), 1)
        self.assertEqual({k: self.cast.crew("7")[-1][k] for k in "un"}, {"u": "32", "n": "小绒"})
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual((s["h"], [x[1] for x in s["p"]]), ([0, 4], ["天使用户6502"]))

    def test_members_whose_accounts_do_not_name_the_group(self):
        """KiraNeko 的「前星Kirarin」：官号发应援色时 @ 的那几个。"""
        wb = mock.Mock(profile=lambda u: {})
        wb.timeline.return_value = [{**self.post("🖤@猫猫Kitana\n🤍@前星Kirarin\n📷@某某摄影", mentions=["猫猫Kitana", "前星Kirarin", "某某摄影"]), "uid": "8", "id": str(i)} for i in range(2)]
        wb.search.return_value = []
        wb.users.side_effect = lambda q: {"猫猫Kitana": [user(41, "猫猫Kitana")], "前星Kirarin": [user(42, "前星Kirarin", bio="很高兴认识你")]}.get(q, [])
        self.assertEqual(self.cast.do(wb, "crew", "8"), 2)
        self.assertEqual([(m["n"], m["r"]) for m in self.cast.crew("8")], [("猫猫", "Kitana"), ("前星", "Kirarin")])

    def test_one_letter_each_on_every_day(self):
        """「1.3 参与成员:莫云可」，最后「参加成员:」下面把几天来的人合起来 @ 一遍：每天各来了谁，听那一天写的。"""
        ats = "\n".join(f"@{n}_甲团Alpha" for n in ("莫莫Momo", "琉璃Ruri", "云羽Kumoha", "可可Koko"))
        text = "【演出情报】\n12.31\n参与成员:%s\n演出 21:45-22:05\n\n1.3\n参与成员:%s\n演出 19:00-19:20\n\n参加成员:\n" + ats + "\n\n本场特典将安排电切"
        come = lambda *a: [sorted(x["h"]) for x in who(text % a).values()]
        self.assertEqual(come("莫琉云可", "莫云可"), [sorted(ALL), sorted(["莫莫", "云羽", "可可"])])
        self.assertEqual(come("琉可云", "莫云可"), [sorted(["琉璃", "云羽", "可可"]), sorted(["莫莫", "云羽", "可可"])])
        self.assertEqual(come("莫琉云可", "莫琉云可"), [sorted(ALL)] * 2)

    def test_on_stage_only_because_of_her_plans(self):
        text = "1.2(周六)\n演出时间:18:00-18:20\n出席成员:全员出席,%s不参与特典环节"
        for s in ("🩷Kumoha因行程原因", "云羽因身体原因", "🩷Kumoha", "@云羽Kumoha_甲团Alpha 由于行程原因"):
            self.assertEqual({k: who(text % s)["2027-01-02"][k] for k in ("h", "o")}, {"h": ALL, "o": {"3": ""}}, s)

    def test_the_theme_beside_the_day(self):
        wear = lambda s: who(f"【某团电切更新】\n{s}\n【本次活动莫莫|琉璃|云羽|三位参与】")["2027-01-03"].get("w") or ""
        self.assertEqual([wear("【1.3日洋装主题】"), wear("【1.3日】")], ["洋装主题", ""])

    def test_accounts_that_end_in_the_groups_initials(self):
        """NoraNeko 的成员都叫「某某_NRNK」；搜不到账号的直接打开主页；观众起的「某某_乙团」不算。"""
        wb = mock.Mock()
        wb.timeline.return_value = [{**self.post("本月行程", mentions=["元宵Yosaki_NRNK", "木梓Azusa_NRNK", "招财猫_NRNK", "偶联剧场"]), "uid": "8"}]
        wb.search.return_value = [{**self.post("看了演出", author="路人_乙团", mentions=[]), "uid": "77", "id": "2"}]
        wb.users.side_effect = lambda q: {"元宵Yosaki_NRNK": [user(51, "元宵Yosaki_NRNK")], "招财猫_NRNK": [user(53, "招财猫_NRNK")], "路人_乙团": [user(77, "路人_乙团")]}.get(q, [])
        wb.resolve.side_effect = lambda n: "52" if n == "木梓Azusa_NRNK" else None
        wb.profile.side_effect = lambda u: user(u, "乙团_Official") if u == "8" else user(u, "木梓Azusa_NRNK", bio="黄色担当木梓💛")
        self.assertEqual(self.cast.do(wb, "crew", "8"), 3)
        self.assertEqual({m["n"] for m in self.cast.crew("8")}, {"元宵", "木梓", "招财猫"})
        self.assertEqual(self.store.meta("nick:8"), "_NRNK")
        day = {"id": 1, "date": self.day, "start": "13:00", "city": "广州", "lineup": ["乙团"]}
        self.assertEqual(self.cast.plan([day])["8"]["names"], ["乙团", "_NRNK"])
        self.store.meta("bill:9", json.dumps(["甲团Alpha", "乙团"]))  # 正文没写阵容、只写在海报上的，也去找成员和头像
        self.assertEqual({n for x in self.cast.plan([{"id": 9, "date": self.day, "start": None, "city": None, "title": "跨年特别活动", "lineup": []}]).values() for n in x["names"]} - {"_NRNK"}, {"甲团Alpha", "乙团"})

    def test_the_teams_other_name_comes_first(self):
        us = [user(1, "Harumeku_柚希", bio="长沙女子地下偶像团体Harumeku＿春意渐浓成员 ♡粉色担当柚希Aki♡")]
        self.assertEqual([(m["n"], m["c"]) for m in roster(["春意渐浓"], us, {"Harumeku_柚希"})], [("柚希", "粉")])

    def test_a_three_letter_team(self):
        """「PON!」的成员要认证写着，或者官号 @ 过。"""
        us = [user(1, "PON_ivy"), user(2, "小白_PON"), user(3, "小黑_PON", "PON!偶像团体成员"), user(4, "Pony_官网"), user(5, "爆爆_PonPonPick", "PonPonPick偶像团体成员")]
        self.assertEqual([m["u"] for m in roster(["PON!"], us, {"PON_ivy"})], ["1", "3"])
        self.assertEqual([m["n"] for m in roster(["PON!"], [user(6, "PON_Riri-勇者赞歌270101预约中-")], {"PON_Riri-勇者赞歌270101预约中-"})], ["Riri"])

    def test_solo_idols_have_no_crew(self):
        """个人偶像和单独登台的成员，不带出整团的人。"""
        homes = mock.Mock(of=lambda n: "9" if n == "TakeBlue" else None)
        cast = Cast(Store(":memory:"), homes, Path("nowhere"))
        for name, why, names, want in (("梦沫Momoo_TakeBlue", "动漫博主", ["梦沫"], True), ("小塞壬kiki", "个人偶像小塞壬kiki", ["小塞壬kiki"], True), ("Dream-Reset", "偶像团体", ["Dream-Reset"], False), ("綾Aya_SAKASAMA", "SAKASAMA偶像团体成员", ["SAKASAMA"], False), ("Tako-StarDiary", "StarDiary偶像团体成员", ["Tako-StarDiary"], True)):
            self.assertEqual(cast._alone(user(5, name, why), names), want, name)

    def test_groups_with_similar_names(self):
        """ECHO 的成员里不该有「诺Nono-StarEcho」。"""
        homes = mock.Mock(of=lambda n: {"ECHO": "5", "StarEcho": "6"}.get(n))
        cast = Cast(Store(":memory:"), homes, Path("nowhere"))
        cast.keep("5", [her(61, "诺", "Nono", a="诺Nono-StarEcho"), her(62, "小月", a="小月_ECHO"), her(63, "阿一", a="阿一")])
        cast.plan([{"id": 1, "date": self.day, "start": "13:00", "city": "广州", "lineup": ["ECHO"]}])
        self.assertEqual([m["u"] for m in cast.crew("5")], ["62", "63"])

    def test_times_written_another_way(self):
        """隔了一行的标题、两个减号、「12:00-12.25」、零点大合影后、写错的钟点、整场的开始时间：读成同一种。"""
        on = lambda t: (lambda e: ({k: v for x in stands(t, AT, ["甲团"], e).values() for k, v in enumerate(x)}, {k: v for x in e.values() for k, v in x.items()}))({})
        self.assertEqual(on("📅 演出时间\n\n2026.12.31 19:25--19:45\n平特时间:20:00-21:20")[0], {0: [1200, 1280, "平", "", 1165]})
        self.assertEqual([x[0][4] for x in stands("🎤出席时间:1.1~12:25-12:50\n 1.2~12:00-12.25\n🕐特典时间:1.1/1.2~20:00-23:00", AT, ["甲团"], {}).values()], [745, 720])
        self.assertEqual(on("12.31\n演出时间:22:00-22:20\n⏰物贩时间:平特23:30-23:50\n 00:00大合影后-1:30")[0], {0: [1410, 1430, "平", "", 1320], 1: [None, 1530, "终", "", 1320]})
        self.assertEqual(on("1.3\n演出时间:16:05 - 15:25\n特典时间:17:40 - 19:40"), ({0: [1060, 1180, "", "", 905]}, {"905": 925}))
        self.assertEqual(on("12.31\n演出时间:23:50 - 0:10\n特典时间:0:30 - 1:30")[0], {0: [1470, 1530, "", "", 1430]})
        self.assertEqual(on("12.31\n演出时间:23:00-23:20\n【演出前特典】20:15-21:45(场外L)/22:00-22:40(场外L)")[0], {0: [1215, 1305, "前", "场外L", 1380], 1: [1320, 1360, "前", "场外L", 1380]})
        self.assertEqual(on("1.1\n⏰开始时间:13:30\n特典时间:19:30\n地偶阵容:甲团、乙团、丙团、丁团")[0], {0: [1170, None, "", "", None]})
        self.assertEqual(on("12.31\n演出时间:21:30-22:30(全场)\n终特时间:22:45-23:45")[0], {0: [1365, 1425, "终", "", None]})
        self.assertEqual(on("1.2\n演出时间:11:00-11:20\n场外平特D 13:20~14:50")[0], {0: [800, 890, "平", "场外D", 660]})

    def test_a_meeting_of_her_own(self):
        """「📸平特:20:00-20:50」下一行「💕莫莫平特:19:20-20:50」：后一行说的是她一个人。"""
        self.cast.hear(self.post(f"{self.md()}\n📸平特:20:00-20:50(场外C区)\n💕莫莫平特:19:20-20:50"))
        self.assertEqual([v[:2] for v in self.cast._load("stand:7")[self.day]["v"]], [[1200, 1250]])

    def test_the_page_says_the_guest_only_sings(self):
        self.cast.hear(self.post(f"{self.md()}\n特邀嘉宾小治 特邀嘉宾只演出不特典哦"))
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual(([x[1] for x in s["g"]], s["u"]), (["小治"], [0]))
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙\n特邀嘉宾小治 特邀嘉宾只演出不特典哦", url="https://weibo.com/7/z", id="wb:z:1"))
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual((s["h"], s["u"]), ([0, 1], [0]))

    def test_the_team_in_the_guests_account(self):
        """嘉宾认证没写在哪个团：账号名后半写着、那个团又认得的，写上；这天只写了名字、别的几天写着账号的，是同一位。"""
        self.cast.homes.of = lambda n: {"乙团Beta": "8"}.get(n)
        self.cast._save(f"her:{norm_name('小星Hoshi_乙团Beta')}", {"s": 2, "u": "71", "a": "小星Hoshi_乙团Beta", "n": "小星", "r": "Hoshi", "c": "橙", "p": "", "t": ""})
        self.assertEqual(self.cast.face("小星Hoshi_乙团Beta")["t"], "乙团Beta")
        later = now().date() + dt.timedelta(days=5)
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙\n飞行嘉宾:小星\n\n{later.month}.{later.day}\n出席成员:❤️💙\n飞行嘉宾:@小星Hoshi_乙团Beta"))
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"]
        self.assertEqual([[x[:3] + x[5:] for x in g["g"]] for g in s.values()], [[["71", "小星", "Hoshi", "乙团Beta"]]] * 2)

    def test_when_a_group_meets_its_fans(self):
        at = dt.datetime(2026, 12, 24, 16, 25)
        for text, want in (("周日 12.27 北京某 Live (演出 12:10-12:25)\n(平特13:30-15:30)「皮衣」", {"2026-12-27": [[810, 930, "平", "", 730]]}),
                           ("场次2:12.27 某某 in 武汉\n预计演出时间:14:00-14:20\n预计特典时间:场外平特+场内终特15:00-18:00", {"2026-12-27": [[900, 1080, "", "", 840]]}),
                           ("12月27日(周天)\n特典:平特15:00-17:00/终特19:30-21:30", {"2026-12-27": [[900, 1020, "平", "", None], [1170, 1290, "终", "", None]]}),
                           ("12.28 天津 (演出 16:40-17:00) 终特 18:30", {"2026-12-28": [[1110, None, "终", "", 1000]]}),
                           ("12.31 特典时间:终特/23:30-01:00/场外F", {"2026-12-31": [[1410, 1500, "终", "场外F", None]]}),
                           ("📅26.12.27【某某 Fes】\n⏰14:20-14:40 📸15:00-16:30(又又6号馆D)", {"2026-12-27": [[900, 990, "", "又又6号馆D", 860]]}),
                           ("12.27(日)\n⏰live时间:13:40-14:00\n📷特典时间:14:20-15:50 特典b桌\n12.27(日) 晚\n⏰live时间:21:00-21:20\n📷特典时间:19:00-20:30 前特场外走廊I", {"2026-12-27": [[860, 950, "", "B桌", 820], [1140, 1230, "前", "场外走廊I", 1260]]}),
                           ("12.27 某某 Fes\n【演出时间】14:40 - 15:00\n【特典地点】聚一场6号馆E\n【特典时间】15:20 - 16:50", {"2026-12-27": [[920, 1010, "", "聚一场6号馆E", 880]]}),
                           ("12.27\n⏰演出时间:19:00-21:00\n⌚️特典时间:21:30-\n🚩特典位置:孵化基地五楼", {"2026-12-27": [[1290, None, "", "孵化基地五楼", 1140]]}),
                           ("2026.12.27\n📢演出:1340 - 1400\n📢物贩:1420 - 1550 场外平特E", {"2026-12-27": [[860, 950, "平", "场外E", 820]]}),
                           ("12.27(周日)\n💃🏻: 12.20-12.40\n🕒: 13.30-15.30", {"2026-12-27": [[810, 930, "", "", 740]]}),
                           ("12.27(天)\n⏰:11:20-11:40(舞台) /12:00-14:00(特典)", {"2026-12-27": [[720, 840, "", "", 680]]}),
                           ("12.27\n⏰ 闪耀时间 15:20~15:40/见面时间 19:20~21:00", {"2026-12-27": [[1160, 1260, "", "", 920]]}),
                           ("12.27\n⏰演出:17:40-18:00 \n🎁互动:18:15-19:45", {"2026-12-27": [[1095, 1185, "", "", 1060]]}),  # 换个说法的特典
                           ("『2026.12.27』\n「第一场」\n演出时间:20:25-20:45\n特典时间:18:30-20:00\n地点:又又中心\n「第二场」\n演出时间:22:15-22:30\n特典时间:无特典\n地点:1933老场坊", {"2026-12-27": [[1110, 1200, "", "", 1225], [None, None, "无", "", 1335]]}),
                           ("12.27\n演出时间 16:40~17:00\n\nAfter Meet 17:10~18:40 A桌", {"2026-12-27": [[1030, 1120, "", "A桌", 1000]]}),
                           ("12.27\n⏰演出:17:40-18:00 \n🎁互动:18:00-18:10\n特典:18:15-19:45", {"2026-12-27": [[1095, 1185, "", "", 1060]]}),
                           ("12.27\n见面时间:15:20-15:40\n特典时间:终特", {"2026-12-27": [[None, None, "终", "", 920]]}),
                           ("12.27\n🎤演出时间:11:45-12:00\n📷特典时间:平特12.15-15.15 二楼咖啡厅\n 终特19.00-21.00 剧场前厅", {"2026-12-27": [[735, 915, "平", "二楼咖啡厅", 705], [1140, 1260, "终", "剧场前厅", 705]]}),
                           ("12.27\n📸见面会时间:前特19:00-21:00\n演出时间:21:20-21:40", {"2026-12-27": [[1140, 1260, "前", "", 1280]]}),
                           ("12.27\n终特时间:终特C区域20:15-22:15", {"2026-12-27": [[1215, 1335, "终", "C区", None]]}),
                           ("-12.27-\n演出:18:55-19:20//特典:演出结束后", {"2026-12-27": [[None, None, "终", "", 1135]]}),
                           ("时间: 2026.12.27(周日)\n演出时间:\n地点:暂定\n🕐物贩时间: 演出完终特", {"2026-12-27": [[None, None, "终", "", None]]}),
                           ("12.27 上海\n特典时间:演出完后", {"2026-12-27": [[None, None, "终", "", None]]}),
                           ("12月31日\n上台:1:05\n前特:20:30-22:00\n平特:1:50-2:50\n特典地点:场外前特K|场外平特D", {"2026-12-31": [[1230, 1320, "前", "场外K", 1505], [1550, 1610, "平", "场外D", 1505]]}),
                           ("今日特典会开始啦\n特典时间:16:10-18:10\n特典地点:4F", {"2026-12-24": [[970, 1090, "", "4F", None]]}),
                           ("12.26 北京\n12.27 天津\n周六 某 Live (演出 12:10-12:25)\n(平特13:30-15:30)\n周日 某空间 (演出 16:40-17:00) 终特 18:30", {"2026-12-26": [[810, 930, "平", "", 730]], "2026-12-27": [[1110, None, "终", "", 1000]]}),
                           ("2026.12.26 某某\n演出时间:1 5:20-15:40\n特典时间:17:30", {"2026-12-26": [[1050, None, "", "", 920]]}),
                           ("⛈️12.26 聚8场 🪞一代目打歌服网页链接\n🕯️祷告时间:18:40-20:10 场外走廊B", {"2026-12-26": [[1120, 1210, "", "场外走廊B", None]]}),
                           ("见面区域在五楼特典区域M\n见面时间:16:50-18:50☁️\n团切拍摄时间为特典会的前10分钟", {"2026-12-24": [[1010, 1130, "", "五楼M", None]]}),
                           ("📅演出日期:2026·12·26\n🎤演出时间:14:25-14:50\n🕐特典时间:19:30-23:00", {"2026-12-26": [[1170, 1380, "", "", 865]]}),
                           ("明日特典时间:16:10-18:10", {"2026-12-25": [[970, 1090, "", "", None]]}), ("今天特典时间:16:10-18:10\n明天也要来玩哦", {"2026-12-24": [[970, 1090, "", "", None]]}), ("12.27\n每场特典前15-20分钟为团切时间\n特典券预售 13:00-15:00", {}),
                           ("12.27 双日\nday2 平特 16:20-17:50", {}), ("12.27 特典券 30元 12:00-13:00", {}), ("昨天的平特 13:00-15:00", {})):
            self.assertEqual(stands(text, at), want, text)

    def test_two_posts_about_one_day(self):
        """周行程写了上台和地点，当天又发一条只写时间的：时间听新的，别的留着；没提到的那一段也留着。"""
        old = [[900, 990, "平", "场外A", 860], [None, None, "终", "", 860]]
        self.assertEqual(joined([[910, 1000, "", "", None]], old), [[910, 1000, "平", "场外A", 860], [None, None, "终", "", 860]])
        self.assertEqual(joined([[1200, 1320, "终", "", None]], old), [[900, 990, "平", "场外A", 860], [1200, 1320, "终", "", 860]])
        for new, was, want in (("六号馆", "聚六场D区", "聚六场D区"), ("场外", "场外D桌", "场外D桌"), ("F桌", "场外F桌", "场外F桌"), ("六号馆", "聚一场8号馆C桌", "六号馆"), ("门口B桌", "场外B", "门口B桌"), ("A", "MAO大厅", "A"), ("聚8场", "聚一场8号馆门口", "聚一场8号馆门口")):  # 后说的只是个大概
            self.assertEqual(joined([[None, None, "", new, None]], [[1260, 1340, "", was, None]]), [[1260, 1340, "", want, None]])

    def test_no_perks_at_the_other_show_of_the_day(self):
        """一天两场：一条两场都说了（第二场「无特典」），后来又单发一条第一场的，第二场的照留。同一场改口说没有特典的，听后来的。"""
        first, both = [[1110, 1215, "", "6馆C桌", 1205]], [[1110, 1200, "", "", 1205], [None, None, "无", "", 1335]]
        self.assertEqual(joined(first, both), [*first, both[1]])
        self.assertEqual(joined(both, first), [[1110, 1200, "", "6馆C桌", 1205], both[1]])
        self.assertEqual(joined([both[1]], first), [*first, both[1]])
        for a in (None, 1205, 1225):
            self.assertEqual(joined([[None, None, "无", "", a]], first), [[None, None, "无", "", a]])

    def test_one_of_two_posts_is_edited(self):
        """周行程写了两场，当天那条只写了一场：当天那条改了时间，或者按新读法重听一遍，周行程补进来的还在；周行程自己改了，也只换它说的。"""
        day = now().date() + dt.timedelta(days=1)
        self.cast.keep("7", CREW)
        week = lambda t="19:30-21:00": self.post(f"{day.month}.{day.day}\n演出时间:16:00-16:20\n平特时间:16:30-17:45(场外A)\n终特时间:{t}")
        today = lambda t="16:30-17:45", n=1, **kw: self.post(f"{day.month}.{day.day}\n演出时间:16:00-16:20\n特典时间:{t}", url="https://weibo.com/7/b", at=now() + dt.timedelta(minutes=n), **kw)
        have = lambda: [v[:4] for v in self.cast._load("stand:7")[day.isoformat()]["v"]]
        late = [1170, 1260, "终", ""]
        self.cast.hear(week()); self.cast.hear(today())
        self.assertEqual(have(), [[990, 1065, "平", "场外A"], late])
        self.cast.hear(today()); self.assertEqual(have(), [[990, 1065, "平", "场外A"], late])  # 重听一遍
        self.cast.hear(today("16:40-17:50", 2)); self.assertEqual(have(), [[1000, 1070, "平", "场外A"], late])
        self.cast.hear(week("20:00-21:30")); self.assertEqual(have(), [[1000, 1070, "平", "场外A"], [1200, 1290, "终", ""]])
        self.assertEqual(self.cast._load("stand:7")[day.isoformat()]["k"], "https://weibo.com/7/b")
        self.cast.hear({**today(n=3), "text": "特典时间:待更新"}); self.assertEqual(have(), [[990, 1065, "平", "场外A"], [1200, 1290, "终", ""]])  # 当天那条不写了：听周行程的
        self.cast.hear({**week(), "text": "行程待更新"}); self.assertEqual(self.cast._load("stand:7"), {})

    def test_where_without_when(self):
        """「📍特典在五楼B区」：没说几点，地方也写到网页上；只知道几点截止的不写。"""
        day = now().date().isoformat()
        self.cast.keep("7", CREW)
        self.cast._save("stand:7", {day: {"at": now().isoformat(), "v": [[None, None, "", "五楼B区", None], [None, 1200, "", "", None], [None, None, "终", "", None]]}})
        self.assertEqual([v[2:4] for v in self.cast.tell({"甲团Alpha": "7"})["7"]["t"][day]], [["", "五楼B区"], ["终", ""]])

    def test_when_she_leaves_the_stage(self):
        """「演出时间:14:25-14:45」：几点下台另外记着，一起写到网页上；只写了几点上台的没有。后来又发一条没写下台的，记着的还在。"""
        a, b = (now().date() + dt.timedelta(days=n) for n in (1, 2))
        self.cast.keep("7", CREW)
        self.cast.hear(self.post(f"{a.month}.{a.day} 天津\n演出时间:14:25-14:45\n特典时间:17:40-19:40\n\n{b.month}.{b.day} 北京\n演出时间:12:10\n特典时间:13:30-15:30"))
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["t"], {a.isoformat(): [[1060, 1180, "", "", 865, 885]], b.isoformat(): [[810, 930, "", "", 730]]})
        self.cast.hear(self.post(f"{a.month}.{a.day}\n特典时间:17:50-19:40", url="https://weibo.com/7/b", at=now() + dt.timedelta(minutes=1)))
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["t"][a.isoformat()], [[1070, 1180, "", "", 865, 885]])

    def test_the_schedule_under_a_groups_own_repost(self):
        """团体把自己的行程又转发了一遍：底下的原文也要听。"""
        day = now().date() + dt.timedelta(days=1)
        self.cast.keep("7", CREW)
        p = self.post(f"{day.month}.{day.day}\n演出时间:14:00-14:20\n特典时间:14:40-16:10")
        self.cast.hear({**p, "via": p["author"], "said": {"author": p["author"], "at": now(), "text": "明天见", "url": "https://weibo.com/7/z"}})
        self.assertEqual(json.loads(self.store.meta("stand:7"))[day.isoformat()]["v"], [[880, 970, "", "", 840]])

    def test_what_they_wear_without_a_roster(self):
        """还没有成员表的团，写了穿什么也收下来，网页能写。"""
        self.cast.hear(self.post(f"🌟服装预告🌟\n{self.md()}:旗袍打歌服", uid="8", author="乙团_Official", url="https://weibo.com/8/a"))
        self.assertEqual(self.cast.tell({"乙团": "8"})["8"], {"m": [], "l": 0, "s": {self.day: {"w": "旗袍打歌服", "k": "https://weibo.com/8/a"}}})

    def test_her_birthday_stage_at_a_shared_show(self):
        """来演的团写「本场💜参演小夜生日sp环节」，小夜是同场另一个团的成员：这一场有生诞。同一天有两场都对得上、名字对不上的，不标。"""
        def tags(text, *bills):
            store = Store(":memory:")
            cast = Cast(store, mock.Mock(of=lambda n: {"甲团Alpha": "7", "乙团": "8"}.get(n)), Path("nowhere"))
            cast.keep("7", CREW), cast.keep("8", [her(11, "小夜", "Yoru", "紫"), her(12, "小昼")])
            for i, bill in enumerate(bills):
                store.upsert({"title": f"某某祭{'甲乙'[i]}", "date": self.day, "city": "广州", "lineup": bill, "prices": [], "tags": [], "venue": None}, {"kind": "主催", "author": "主办", "url": f"u{i}", "at": now().isoformat(), "delay": 0})
            cast.plan(store.events(), set())
            cast.hear(self.post(f"{self.md()}\n参与成员:莫莫、琉璃\n演出时间:13:05-13:25\n{text}"))
            self.assertNotIn("fete", str(store.meta("seat:7")))
            cast.plan(store.events(), set())
            return [e["tags"] for e in store.events()]
        both = ["甲团Alpha", "乙团"]
        self.assertEqual(tags("本场💜参演小夜生日sp环节", both), [["生诞"]])
        self.assertEqual(tags("本场💜参演小夜生日sp环节", both, ["甲团Alpha", "丙团"]), [["生诞"], []])
        self.assertEqual(tags("本场💜参演小夜生日sp环节", both, ["丙团", "小夜生日SP"]), [[], ["生诞"]])  # 单列在同一天下一场的阵容里
        for text, bills in (("本场💜参演小夜生日sp环节", (both, both)), ("本场💜参演小夜生日sp环节", (["甲团Alpha"],)), ("本场💜参演路人生日sp环节", (both,)), ("成员参演生日SP环节", (both,)), ("本场💜将飞行参与小夜本番环节", (both,))):
            self.assertEqual(tags(text, *bills), [[]] * len(bills), text)

    def test_the_other_teams_booth_reaches_the_page(self):
        """名单和「特典只在乙团」写在两条里，先后都留着；网页上按成员的位置写。"""
        note, names = f"{self.md()}\n*莫莫仅参与「乙团」特典会", f"{self.md()}\n出席成员:莫莫、琉璃"
        for posts in ((note, names), (names, note)):
            self.store.drop_meta(["seat:7"])
            for i, text in enumerate(posts):
                self.cast.hear(self.post(text, url=f"https://weibo.com/7/{i}", at=now() - dt.timedelta(hours=2 - i)))
            got = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
            self.assertEqual((got["h"], got["o"]), ([0, 1], {0: "乙团"}), posts)
        old, fix = self.post(note, url="https://weibo.com/7/0", at=now() - dt.timedelta(hours=2)), self.post(f"{self.md()}\n出席成员:莫莫、琉璃\n*莫莫仅参与「甲团Alpha」特典会", url="https://weibo.com/7/2", at=now())
        for p in (old, fix, fix, old):  # 后来改口说在本团：照后来的，旧的再读一遍也不变回去
            self.cast.hear(p)
        self.assertNotIn("o", self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day])
        for t in ("A区", "VIP", "合影", "圣诞限定", "本团", "线上"):  # 引号里写的不是哪个团
            self.store.drop_meta(["seat:7"])
            self.cast.hear(self.post(f"{self.md()}\n出席成员:莫莫、琉璃\n*莫莫仅参与「{t}」特典会", url="https://weibo.com/7/3"))
            self.assertNotIn("o", self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day], t)

    def test_official_goodbye_is_looked_up(self):
        """几个月前发的毕业公告，主页翻不到了，搜一次。毕业以后又回来的、现在的成员表上有的，不算。"""
        self.assertIn(("bye", "7"), self.cast.due())
        wb, ago = mock.Mock(), lambda n: now() - dt.timedelta(days=n)
        wb.search.return_value = [self.post("【毕业公告】成员莫莫因学业,即日起正式从甲团毕业。", at=ago(100)), self.post("【毕业公告】成员琉璃因学业,即日起正式从甲团毕业。", at=ago(100)),
                                  self.post("【毕业公告】成员云羽因学业,即日起正式从甲团毕业。", at=ago(20)), self.post("【毕业公告】成员可可即日起正式从甲团毕业。", at=ago(20), uid="99")]
        wb.timeline.side_effect = lambda u: [self.post("今天的甲团Alpha", uid=u, author="琉璃Ruri_甲团Alpha", at=ago(3))] if u == "2" else []
        self.assertEqual(self.cast.do(wb, "bye", "7"), 2)
        self.assertEqual([m["n"] for m in self.cast.crew("7")], ["琉璃", "可可"])
        self.assertNotIn(("bye", "7"), self.cast.due())
        self.assertIsNone(self.cast.who("莫莫Momo_甲团Alpha"))
        soon, t = now() + dt.timedelta(days=5), ago(9)  # 早就记错了的，搜到的公告写明是以后哪天：改回来；官号后来发过别的公告的，不听早先那条
        wb.search.return_value = [self.post(f"【毕业公告】成员莫莫将于{soon.month}月{soon.day}日演出后,正式从甲团毕业。", at=t)]
        for said, left in ((ago(1), 0), (t, 1)):
            self.cast._save("bye-said", {"7|1": said.isoformat()})
            self.assertEqual(self.cast.do(wb, "bye", "7"), left)
        self.assertEqual(self.cast.bye["7|1"], soon.date().isoformat())

    def test_goodbye_told_by_the_agency(self):
        """事务所代发的公告写明了是哪个团，也算；她之后只转发过，不是又回来了。"""
        wb, ago = mock.Mock(), lambda n: now() - dt.timedelta(days=n)
        day = ago(90)
        text = f"@甲团Alpha_Official 成员莫莫 毕业公告\n将于{day.month}月{day.day}日的演出后正式毕业。"
        wb.search.return_value = [self.post(text, at=ago(93), uid="99", mentions=["甲团Alpha_Official"]), self.post(text.replace("莫莫", "可可"), at=ago(93), uid="98")]
        self.cast.homes.of = lambda n: "7" if n.startswith("甲团") else None
        said = {"author": "莫莫", "at": ago(2), "text": "", "url": ""}
        for post, left in ((self.post("今天的甲团Alpha", uid="1", at=ago(2), via="莫莫", said=said), 1), (self.post("今天的甲团Alpha", uid="1", at=ago(2)), 0)):
            wb.timeline.side_effect = lambda u: [post]
            self.cast.bye.clear()
            self.assertEqual(self.cast.do(wb, "bye", "7"), left)
        self.assertNotIn("7|4", self.cast.bye)

    def test_only_when_she_is_on(self):
        """只说了几点上台：也记下来，后来又写了特典的，上台照留；倒过来，特典照旧、上台听新的。"""
        d = dt.date.fromisoformat(self.day); load = lambda: self.cast._load("stand:7")[self.day]["v"]
        self.cast.hear(self.post(f"{d.month}.{d.day}\n演出时间:14:30-14:45\n演出地点:某某剧场"))
        self.assertEqual((load(), self.cast.times({"date": self.day, "lineup": ["甲团Alpha"]}, [])), ([[None, None, "", "", 870]], []))
        self.assertEqual(self.cast.tell({"甲团Alpha": "7"})["7"]["t"][self.day], [[None, None, "", "", 870, 885]])
        self.cast.hear(self.post(f"{d.month}.{d.day}\n特典时间:15:00-17:00", url="https://weibo.com/7/b", at=now() + dt.timedelta(minutes=1)))
        self.assertEqual(load(), [[900, 1020, "", "", 870]])
        self.cast.hear(self.post(f"{d.month}.{d.day}\n演出时间:14:20-14:35", url="https://weibo.com/7/c", at=now() + dt.timedelta(minutes=2)))
        self.assertEqual(load(), [[900, 1020, "", "", 860]])

    def test_two_lists_for_one_day_are_told_apart(self):
        """同一天两场，发布出去也是两份名单。"""
        d = dt.date.fromisoformat(self.day); say = "出席日期:%d.%d\n演出时间:%s\n出席成员:%s\n"
        self.cast.hear(self.post(say % (d.month, d.day, "14:30-14:45", "莫莫 琉璃 云羽") + say % (d.month, d.day, "20:00-20:20", "莫莫 琉璃 可可")))
        s = self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]
        self.assertEqual([(a, x["h"]) for a, x in s["m"]], [(870, [0, 1, 2]), (1200, [0, 1, 3])])

    def test_a_note_with_no_date(self):
        """「在北京的最后一场了！全员出席！」：没写日期，她接下来四天只有一天有演出，说的就是那天。"""
        text = "今年在北京的最后一场了!\n全员出席!\n服装为:紫色打歌服"
        self.cast.shows = {"7": {(self.day, "某某派对"), ((now().date() + dt.timedelta(days=20)).isoformat(), "另一场")}}
        self.cast.hear(self.post(text)); self.assertTrue(self.cast._load("seat:7")[self.day]["all"])
        self.cast.shows["7"].add(((now().date() + dt.timedelta(days=2)).isoformat(), "又一场"))
        self.assertEqual(self.cast.named(self.post(text))["text"], text)

    def test_the_show_in_square_brackets(self):
        """「本周末严肃出席[某某年会]」「特典时间:平特待定➕终特」：没写日期，那场叫这个名字的就是那天；平特、终特都有。"""
        self.cast.shows = {"7": {(self.day, "2026某市某某年会"), ((now().date() + dt.timedelta(days=9)).isoformat(), "另一场")}}
        for hour in (0, 3, 12, 23):  # 半夜发的也一样
            self.store.meta("stand:7", "{}")
            self.cast.hear(self.post("❗本周末严肃出席[2026某市某某年会]❗\n\n汇报时间:18:10-18:25\n特典时间:平特待定➕终特", at=now().replace(hour=hour)))
            self.assertEqual({d: [v[2] for v in x["v"]] for d, x in self.cast._load("stand:7").items()}, {self.day: ["平", "终"]}, hour)
        self.assertEqual([v[:3] for v in stands("12.31 上台时间:18:10\n特典时间:平特待定+终特 20:00-21:00", AT, ["甲团"], {})["2026-12-31"]], [[None, None, "平"], [1200, 1260, "终"]])

    def test_their_own_word_and_no_date(self):
        """「【2026某市之夜】某馆 / 🪺振翼成员:莫莫 琉璃 / 🪶羽饰衣装:礼拜日」：没写日期，也没写「出席」：演出名对得上、名单认得出来，就是那一天。"""
        self.cast.shows = {"7": {(self.day, "2026某市之夜 in 某地"), ((now().date() + dt.timedelta(days=9)).isoformat(), "另一场")}}
        text = "🪽收进羽翼\n\n【2026某市之夜】某某馆网页链接\n\n🪺振翼成员:莫莫 琉璃 云羽\n✒️栖息时间:待更新\n🪶羽饰衣装:礼拜日"
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}; self.cast.keep("7", CREW)
        wb = mock.Mock(); wb.timeline.return_value = [self.post(text, id="wb:1:0"), self.post("【2026某市之夜】谢谢大家", id="wb:2:0")]
        self.cast._seat(wb, "7", lambda: None)
        got = json.loads(self.store.meta("seat:7"))[self.day]
        self.assertEqual((got["here"], got["wear"]), (["1", "2", "3"], "礼拜日"))
        self.assertEqual(self.cast.named(self.post("【2026某市之夜】见面有礼:莫莫"))["text"], "【2026某市之夜】见面有礼:莫莫")

    def test_a_list_by_another_name_is_still_heard(self):
        """「掉落书页:莫莫、琉璃」：没写「出席」「成员」这些词，名单认得出来的，轮到她们时也要听。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}; self.cast.keep("7", CREW)
        d = dt.date.fromisoformat(self.day); wb = mock.Mock()
        wb.timeline.return_value = [self.post(f"{d.month}.{d.day} 书页会飘向哪里\n🔍掉落书页:莫莫、琉璃、云羽\n🪑课后补习:待更新", id="wb:1:0"), self.post("谢谢大家", id="wb:2:0")]
        self.cast._seat(wb, "7", lambda: None)
        self.assertEqual(json.loads(self.store.meta("seat:7"))[self.day]["here"], ["1", "2", "3"])

    def test_the_table_comes_second(self):
        """置顶了两条，成员表是第二条：第一条不是成员表才看它，而且比下一条旧、全文里有「成员微博」这样的标题。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [], "near": True, "at": self.day}}
        ago = lambda d: now() - dt.timedelta(days=d)
        table = self.post("【成员微博】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha", id="t", made=ago(30), at=ago(9))
        song, day = self.post("新歌", id="s", made=ago(40), at=ago(40)), self.post("谢谢大家", id="d", made=ago(1), at=ago(1))
        wb = mock.Mock()
        read = lambda *posts: (self.store.meta("top:7", ""), self.store.meta("off:7", "[]"), self.store.meta("roll", "{}"), self.cast.keep("7", CREW), setattr(wb.timeline, "return_value", list(posts)), self.cast._seat(wb, "7", lambda: None), len(self.cast.crew("7")))[-1]
        self.assertEqual(read(song, table, day), 3)
        self.assertEqual(self.store.meta("top:7").count("#5"), 2)
        with mock.patch.object(self.cast, "_enrol") as again:
            self.cast._seat(wb, "7", lambda: None)
        again.assert_not_called()
        old = {**day, "made": ago(60), "at": ago(60)}
        self.assertEqual(read(song, table, {**old, "said": {"author": old["author"], "at": ago(1), "text": "", "url": ""}}), 3)
        wb.full_text = lambda p: {"text": table["text"]}
        self.assertEqual(read(song, {**table, "text": "【演出预定】 ...全文", "long": True}, day), 3)
        self.assertEqual(read(song, {**table, "made": ago(0), "at": ago(0)}, day), 4)
        self.assertEqual(read(song, {**table, "text": table["text"].replace("成员微博", "本周演出")}, day), 4)
        self.store.meta("shut:7", (now() + dt.timedelta(days=1)).isoformat())
        with mock.patch.object(self.cast, "_pinned") as pinned, mock.patch.object(self.cast, "_own", return_value=[song, table, day]):
            self.store.meta("top:7", "x#5")
            self.cast._seat(wb, "7", lambda: None)
        self.assertEqual(pinned.call_args[0][2], [song])
        self.store.meta("shut:7", "")
        self.assertEqual(read({**table, "id": "u", "text": table["text"] + "\n💛@可可Koko_甲团Alpha"}, table, day), 4)
        self.cast._seat(wb, "7", lambda: None)
        self.assertEqual(len(self.cast.crew("7")), 4)
        wb.full_text = lambda p: {"text": "成员微博\n🩷@莫莫Momo_甲团Alpha\n🩷@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha"}
        with mock.patch.object(self.cast, "_enrol", return_value=[]):
            read({**song, "long": True}, day, day)
        self.assertEqual(self.cast._load("roll")["7"]["u"], ["1", "2", "3"])

    def test_back_on_the_table(self):
        self.cast.bye["7|1"] = (now().date() - dt.timedelta(days=60)).isoformat()
        self.assertFalse(self.cast._back("7", "1", now() - dt.timedelta(days=50)))
        self.assertTrue(self.cast._back("7", "1", now()))
        self.assertEqual(self.cast.crew("7")[0]["n"], "莫莫")

    def test_the_table_says_who_has_left(self):
        """表里写着「(已毕业)」的，还有「已毕业」下面那几位，是以前的成员；写了哪天才毕业、还没到的，还在。"""
        from radar.cast import still_named
        got = still_named("❤️@甲甲_星团\n💜@乙乙_星团 (已毕业)\n💙@丙丙_星团(1.17毕业)\n【已毕业】\n🤍@丁丁_星团\n\n行程 戊戊", "2026-12-28", dt.datetime(2026, 12, 25))
        self.assertEqual([x for x in ("甲甲", "乙乙", "丙丙", "丁丁", "戊戊") if x in got], ["甲甲", "丙丙", "戊戊"])

    def test_a_namesake_group(self):
        """「某某-知更Robin」里混进来的「ROBIN-某某」，是另一个团的。"""
        from radar.cast import half
        crew = [her(i, n, a=a) for i, (n, a) in enumerate((("甲", "甲-知更Robin"), ("乙", "乙-知更Robin"), ("丙", "丙-知更Robin"), ("丁", "ROBIN-丁")), 1)]
        self.assertEqual((half(crew, sides("知更Robin")), half(crew[1:], sides("知更Robin"))), ({"4"}, set()))
        crew = [her(i, "甲", a=a) for i, a in enumerate(("甲Yuri_虚影Shadow", "乙_虚影Shadow", "丙_虚影Shadow", "丁_ShadowLover", "Shadow7night-戊", "己_Shadow", "庚_Shadow1227备战", "辛_NeoShadow"), 1)]
        self.assertEqual(half(crew, sides("虚影Shadow")), {"4", "5", "6"})

    def test_until_the_small_hours_of_the_next_day(self):
        """「22:35-次日1:00」「22:35-1月1日1:00」「22:35-(次日)1点」：都是到第二天凌晨一点。"""
        from radar.cast import stands
        for till, end in (("次日1:00", 1500), ("(次日)1:00", 1500), ("次日凌晨1:00", 1500), ("1月1日1:00", 1500), ("2027.1.1 01:00", 1500), ("次日1点半", 1530), ("凌晨1点", 1500), ("1:00", 1500), ("23:30", 1410)):
            text = f"【12月31日 星期四】\n『某某年会』\n出席成员:小奏\n演出时间:22:10-22:25\n特典时间:22:35-{till}\n特典服装:打歌服\n\n【1月2日 星期六】\n演出时间:14:15-14:30\n特典时间:14:45-16:15"
            got = stands(text, dt.datetime(2026, 12, 29, 14), ["甲团"], {})
            self.assertEqual((got["2026-12-31"][0][:2], got["2027-01-02"][0][:2]), ([1355, end], [885, 975]), till)

    def test_accounts_heard_before_the_crew_was_known(self):
        """「出席成员:@甲团-Kururu」听到时还没有成员表，记的是账号；成员表补上以后，就是她本人出席。"""
        crew = [{**her(1, "Kururu", "", ""), "a": "甲团Alpha-Kururu"}, {**her(2, "Hana", "", ""), "a": "甲团Alpha-Hana"}]
        got = finish({"plus": ["甲团Alpha-Kururu", "路人"], "at": ["甲团Alpha-Kururu"]}, crew)
        self.assertEqual((got["h"], got["p"]), (["1"], ["路人"]))

    def test_only_the_accounts_above_the_day(self):
        """「@甲 @乙」单独一行，下面就是「12月31日 某某跨年夜」「📍地址」：来的是她们俩；全团都 @ 了的是署名，不算。"""
        text = "ALPHA 喊你一起跨年啦\n{}\n12月31日 🍻 某站跨年夜\n快乐起飞!\n🎫票务:免费 时间:18:00\n📍地址:某市交通路步行街"
        crew = [{**m, "a": f"{m['n']}_甲团"} for m in CREW]
        self.assertEqual(who(text.format("@莫莫_甲团 @琉璃_甲团"), crew)["2026-12-31"]["h"], ["莫莫", "琉璃"])
        self.assertNotIn("h", who(text.format("@莫莫_甲团 @琉璃_甲团 @云羽_甲团 @可可_甲团"), crew).get("2026-12-31", {}))
        self.assertNotIn("h", who(text.format("@莫莫_甲团 @路人"), crew).get("2026-12-31", {}))

    def test_called_by_the_sound_of_her_name(self):
        """「咪咪」是実彌Mimi；两位都叫这个音的，不猜。"""
        from radar.cast import _nick
        crew = [her(1, "実彌", "Mimi", "紫"), her(2, "風鈴", "Suzuri", "黄"), her(3, "小昼", "Nana", "粉"), her(4, "小夜", "nana", "蓝")]
        self.assertEqual([(_nick(w, crew) or {}).get("u") for w in ("咪咪", "米米", "娜娜", "露露", "咪")], ["1", "1", None, None, None])

    def test_called_by_the_last_part_of_her_name(self):
        """「雕雕」是白雕雕；两位都以这个结尾的，不猜。"""
        from radar.cast import _nick
        crew = [{**her(1, "Bai", "", ""), "k": "白雕雕"}, her(2, "黑兔子", "", "黑"), her(3, "白兔子", "", "白"), her(4, "爱丽丝", "", "粉")]
        self.assertEqual([(_nick(w, crew) or {}).get("u") for w in ("雕雕", "兔子", "丽丝")], ["1", None, "4"])
        got = who("12月31日 某某跨年夜\n出席成员:🤍💛、雕雕✈️", [{**crew[0], "a": "baidiao"}, {**crew[1], "c": "黄"}, crew[2]])["2026-12-31"]
        self.assertEqual((sorted(got["h"]), got.get("g")), (["Bai", "白兔子", "黑兔子"], None))

    def test_the_guest_brings_her_own_icon(self):
        """「出席成员：🩹🪶🕷@某某」：自己的团员都登记了图标，没见过的「🕷」是来飞行的那位，不算成剩下的团员。"""
        from radar.cast import finish
        crew = [{**her(i, n), "s": s} for i, (n, s) in enumerate((("甲", "🕯"), ("乙", "🩹"), ("丙", "🪶"), ("丁", "👁")), 1)]
        crew[0]["c"] = "蓝"
        self.assertEqual(finish({"dots": ["🩹", "🪶", "🕷"], "guest": ["蛛蛛"]}, crew)["h"], ["2", "3"])
        self.assertEqual(finish({"dots": ["🩹", "🪶", "🕷"]}, [{k: v for k, v in m.items() if k != "s" or m["n"] != "丁"} for m in crew])["h"], ["2", "3", "4"])

    def test_the_birthday_star_is_on_a_roster(self):
        """「琉璃生日SP」：同场各团的名单上叫琉璃的那一位；两个团都有同名的，不猜。「甲团-周周生日SP」只看甲团，「甲团周年SP」是整个团。"""
        self.cast.homes.of = lambda n: {"甲团Alpha": "7", "乙团": "8"}.get(n)
        self.cast.keep("7", CREW); self.cast.keep("8", [her(11, "琉璃", "Lapis"), her(12, "小昼", "Hiru")])
        for who, teams, want in (("云羽", ["甲团Alpha", "乙团"], "3"), ("Hiru", ["甲团Alpha", "乙团"], "12"), ("小昼Hiru", ["乙团"], "12"), ("琉璃", ["甲团Alpha", "乙团"], None), ("甲团Alpha-琉璃", ["甲团Alpha", "乙团"], "2"),
                                 ("Alpha二周年", ["甲团Alpha", "乙团"], "7"), ("某某", ["甲团Alpha"], None), ("云羽", ["没见过的团"], None)):
            self.assertEqual(self.cast.starring(who, teams), want, who)

    def test_members_sign_with_three_letters(self):
        """「SCM-甲乙团」的成员账号写「某某_SCM」；全是字母的团名不拆出三个字母来。"""
        self.assertIn("scm", sides("SCM-甲乙团"))
        for g, k in (("NEO Dream", "neo"), ("极恶NEO", "neo"), ("甲乙SYN-TAR", "tar")):
            self.assertNotIn(k, sides(g), g)
        got = roster(["SCM-甲乙团"], [user(1, "莫莫Momo_SCM"), user(2, "琉璃Ruri_SCM"), user(3, "路人SCMusic")], {"莫莫Momo_SCM", "琉璃Ruri_SCM", "路人SCMusic"})
        self.assertEqual([m["n"] for m in got], ["莫莫", "琉璃"])

    def test_the_newest_official_photo_names_everybody(self):
        """名单上不到三位：搜「团名 公式照」，官号最近那条一行一位、各带一颗心，照它收。旧的那条上有人已经退出。"""
        self.cast.keep("7", []); self.cast.homes.known = {}
        line = lambda *who: "✧ 甲团Alpha新公式照披露 ✧\n\n%s\n\n🧱+关,抽3位送「团体公式照拍立得*1」" % "\n".join(f"{h}@{a}" for h, a in who)
        a, b, c, d = ("🤍", "莫莫Momo_甲团Alpha"), ("🩷", "琉璃Ruri_甲团Alpha"), ("💜", "云羽Kumoha_甲团Alpha"), ("💚", "可可Koko_甲团Alpha")
        us, wb = {x: user(20 + i, x) for i, (_, x) in enumerate((a, b, c, d))}, mock.Mock()
        wb.search.side_effect = lambda w: [self.post(line(a, b, c, d), at=now() - dt.timedelta(days=120), id="wb:1:0"), self.post(line(a, b, c), at=now() - dt.timedelta(days=60), id="wb:2:0")] if w == "甲团Alpha 公式照" else []
        wb.users.side_effect, wb.profile.return_value, wb.timeline.return_value = lambda q: [us[q]] if q in us else [], None, []
        self.cast.do(wb, "crew", "7")
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")], [("莫莫", "白"), ("琉璃", "粉"), ("云羽", "紫")])

    def test_she_becomes_a_flying_member(self):
        """成员变动公告：「二、琉璃Ruri转为飞行成员」。"""
        self.cast.keep("7", CREW)
        self.cast.sort(self.post("【重要公告】\n一、可可Koko正式退出甲团Alpha。\n\n二、琉璃Ruri转为飞行成员。\n因琉璃现阶段需完成外地学业任务，将暂停正式偶像活动"))
        self.assertEqual({u: x[0] for u, x in self.cast.part("7").items() if x[0]}, {"2": "飞行"})
        self.cast.sort(self.post("成员云羽即日起转为飞行成员", id="wb:9:0", url="https://weibo.com/7/z"))
        self.assertEqual({u: x[0] for u, x in self.cast.part("7").items() if x[0]}, {"2": "飞行", "3": "飞行"})

    def test_a_namesake_who_got_in_earlier(self):
        """「虚影Shadow」里以前混进来的「某某_ShadowLover」，认证写着「ShadowLover偶像团体成员」：不提虚影的，拿掉。"""
        self.cast.homes.of = lambda n: {"虚影Shadow": "8"}.get(n)
        self.cast.soon["8"] = {**self.cast.soon["8"], "names": ["虚影Shadow"]}
        ours = [user(i, f"{n}_虚影Shadow", why="虚影Shadow偶像团体成员") for i, n in ((51, "甲子"), (52, "乙丑"), (53, "丙寅"))]
        self.cast.keep("8", [*(her(u["uid"], u["name"][:2], a=u["name"]) for u in ours), her(54, "锤锤", a="锤锤_ShadowLover")]); wb = mock.Mock()
        wb.search.return_value, wb.users.return_value = [], [*ours, user(54, "锤锤_ShadowLover", why="ShadowLover偶像团体成员")]
        wb.timeline.return_value = [self.post("今天也在台上 @乙_ShadowLover", uid="54")]
        self.cast.do(wb, "crew", "8")
        self.assertEqual(sorted(m["u"] for m in self.cast.crew("8")), ["51", "52", "53"])

    def test_sworn_to_a_group_we_have_never_met(self):
        """认证写着「甲乙丙丁戊少女成员」，账号名、简介都没提这个团：她是那边的，哪怕那个团还没有主页记录。"""
        self.cast.homes.of = lambda n: None
        she = user(60, "小离喵", why="中国偶像团体PowerGirls成员")
        self.assertTrue(self.cast._sworn(she, "7", sides("甲团Alpha")))
        self.assertFalse(self.cast._sworn({**she, "bio": "甲团Alpha兼任"}, "7", sides("甲团Alpha")))
        self.assertFalse(self.cast._sworn(user(61, "小离喵", why="女子偶像团体成员"), "7", sides("甲团Alpha")))
        for why, there in (("B3Q JUN成员", True), ("JUN成员", False), ("成都女子地下偶像团体JUN成员", False), ("Jun Jun成员", False)):  # 三个字母的团名，前面还连着别的词：是另一个团的全名
            self.assertEqual(self.cast._sworn(user(62, "B3Q-莫莫", why=why, bio="B3Q JUN"), "7", sides("JUN")), there, why)
        for why, there in (("音乐人，Alpha Heart、某某企划乐队成员", True), ("Alpha Idol成员", False), ("某某 Alpha偶像团体成员", False), ("STUDIO Alpha成员", False), ("MIRAI Alpha成员", False)):
            self.assertEqual(self.cast._sworn(user(63, "莫莫", why=why), "7", sides("甲团Alpha")), there, why)

    def test_a_member_of_the_group_with_a_similar_name(self):
        """搜「ETERNAL」搜到「某某_永昼」，认证写着「永昼Eternal女子偶像团体成员」：是那个团的；以前混进来的也拿掉，核对过的留着。"""
        self.cast.homes.of = lambda n: {"永昼Eternal": "9", "永恆劇場_ETERNAL": "8"}.get(n)
        self.cast.soon["8"] = {**self.cast.soon["8"], "names": ["永恆劇場_ETERNAL"]}
        theirs = [user(54, "璃兔Rulito_永昼", why="永昼Eternal女子偶像团体成员"), user(55, "希子Kiyoko_永昼", why="永昼Eternal女子偶像团体成员")]
        self.cast.keep("8", [her(54, "璃兔", a="璃兔Rulito_永昼"), her(56, "云子", a="云子_ETERNAL")]); wb = mock.Mock()
        wb.timeline.return_value, wb.search.return_value = [], []
        wb.users.return_value = [*(user(i, f"{n}_ETERNAL", why="永恆劇場_ETERNAL偶像团体成员") for i, n in ((51, "甲子"), (52, "乙丑"), (53, "丙寅"))), *theirs]
        self.cast.do(wb, "crew", "8")
        self.assertEqual(sorted(m["u"] for m in self.cast.crew("8")), ["51", "52", "53", "56"])
        self.cast.book = {"8": [["55", "希子Kiyoko_永昼", "希子", "Kiyoko", "", ""]]}
        self.assertFalse(self.cast._sworn(theirs[1], "8", sides("永恆劇場_ETERNAL")))

    def test_first_show_from_the_official_account(self):
        self.cast.hear(self.post(f"可公开行程:\n{self.md()} 广州(初披露)"))
        self.assertEqual(self.cast.debuts(), {"7": self.day})
        self.assertTrue(self.cast.before("7", "9999") or not self.cast._load("stand:7"))

    def test_locked_home_falls_back_to_search(self):
        wb = mock.Mock()
        wb.timeline.side_effect = sources.Locked("需要登录")
        wb.search.return_value = [self.post(f"演出情报 {self.md()}\n出席成员：全员"), self.post("别人写的", uid="99")]
        self.assertEqual(self.cast.do(wb, "seat", "7"), 1)

    def test_a_new_book_fills_the_gaps(self):
        """名单换了新的：缺的人补上，名字照新的写，自己找到的人和颜色留着。"""
        dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(dir.cleanup)
        book, store = Path(dir.name) / "b.json", Store(":memory:")
        store.meta("crew:7", json.dumps([her(1, "花与心事", c="红"), her(9, "新人")]))
        book.write_text(json.dumps({"7": [["1", "a1", "伽贝", "", "", "one"], ["2", "a2", "小绒", "", "蓝", "two"]], "8": [["3", "a3", "丙", "", "", "x"]]}), "utf-8")
        cast = Cast(store, mock.Mock(), book)
        self.assertEqual([(m["n"], m["c"]) for m in cast.crew("7")], [("伽贝", "红"), ("小绒", "蓝"), ("新人", "")])
        self.assertEqual([m["n"] for m in cast.crew("8")], ["丙"])
        cast.keep("7", cast.crew("7")[:1])
        self.assertEqual(len(Cast(store, mock.Mock(), book).crew("7")), 1)

    def test_a_new_book_keeps_her_new_name(self):
        """账号「甲甲Yi-Alpha」，官号介绍的是「莫莫」：核对表换新的时候，名字不改回「甲甲」；别人的名字照核对过的写。"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            book, store = Path(d) / "b.json", Store(":memory:")
            store.meta("crew:7", json.dumps([{**her(1, "莫莫", "Yi", "白", "甲甲Yi-Alpha"), "k": "甲甲"}, her(2, "琉璃酱", "Ruri", "蓝", "琉璃Ruri-Alpha")]))
            book.write_text(json.dumps({"7": [["1", "甲甲Yi-Alpha", "甲甲", "Yi", "白", "x"], ["2", "琉璃Ruri-Alpha", "琉璃", "Ruri", "蓝", "x"]]}), "utf-8")
            self.assertEqual([m["n"] for m in Cast(store, mock.Mock(of=lambda n: None), book).crew("7")], ["莫莫", "琉璃"])

    def test_a_new_book_corrects_the_old_store(self):
        """改正过的应援色盖掉库里的旧颜色，官号两个月内的成员表上读到的不动；表上去掉的人，再读几遍、换了名单也不回来；核对过的颜色不听简介的，自己找到的人听；账号后半截改了，名字不变。"""
        dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(dir.cleanup)
        book, store = Path(dir.name) / "b.json", Store(":memory:")
        store.meta("crew:7", json.dumps([her(1, "莫莫", c="黄"), her(2, "琉璃", c="蓝")]))
        store.meta("crew:8", json.dumps([her(1, "莫莫", c="黄"), her(2, "琉璃", c="蓝")]))
        store.meta("crew:9", json.dumps([her(1, "莫莫", c="黄")]))
        ago = lambda d: (now() - dt.timedelta(days=d)).isoformat()
        for h in "89":
            store.meta(f"top:{h}", "wb:1:0@x#5")
        store.meta("roll", json.dumps({"8": {"t": ago(20), "u": ["1"]}, "9": {"t": ago(90), "u": ["1"]}}))
        rows = [["1", "莫莫_甲团Alpha", "莫莫", "", "橙", "x"], ["2", "琉璃_甲团Alpha", "琉璃", "", "", "x"], ["3", "云羽_甲团Alpha", "云羽", "", "粉", "x"], ["4", "旧人_甲团Alpha", "旧人", "", "绿", "x"]]
        load = lambda **more: (book.write_text(json.dumps({"7": rows, "8": rows, "9": rows, **more}), "utf-8"), Cast(store, mock.Mock(of=lambda n: None), book))[1]
        cast = load()
        self.assertEqual([[(m["n"], m["c"]) for m in cast.crew(h)][:2] for h in "78"], [[("莫莫", "橙"), ("琉璃", "蓝")], [("莫莫", "黄"), ("琉璃", "蓝")]])
        self.assertEqual(cast.crew("9")[0]["c"], "橙")
        cast.soon = {"7": {"names": ["甲团Alpha"]}}
        table = self.post("成员微博\n🧡@莫莫_甲团Alpha\n💙@琉璃_甲团Alpha\n🩷@云羽_甲团Alpha")
        for _ in range(2):
            cast._enrol(mock.Mock(), "7", table, set(), lambda: None)
        self.assertEqual([m["n"] for m in load(**{"9": rows[:1]}).crew("7")], ["莫莫", "琉璃", "云羽"])
        cast._enrol(mock.Mock(users=lambda q: [user(4, q)]), "7", {**table, "text": table["text"] + "\n💚@旧人_甲团Alpha"}, set(), lambda: None)
        self.assertEqual(store.meta("off:7"), "[]")
        wb = mock.Mock()
        cast.keep("7", [*cast.crew("7"), {**her(5, "可可", c="橙"), "a": "可可_甲团Alpha"}, her(6, "六六", "Sati", a="66Sati_甲团Alpha"), her(8, "无曲", "Kina")])
        wb.users.return_value = [user(1, "莫莫_甲团Alpha", "甲团Alpha偶像团体成员", "橙黄色担当"), user(5, "可可_甲团Alpha", "甲团Alpha偶像团体成员", "紫色担当"), user(6, "66Sati_甲团Alpha_备战0103", "甲团Alpha偶像团体成员"), user(8, "無名Nana_甲团Alpha", "甲团Alpha偶像团体成员")]
        wb.timeline.return_value = wb.search.return_value = []
        cast._crew(wb, "7", lambda: None)
        self.assertEqual([(m["c"], m["p"]) for m in cast.crew("7") if m["u"] in "15"], [("橙", "p1"), ("紫", "p5")])
        self.assertEqual([(m["n"], m["r"], m["a"][-4:]) for m in cast.crew("7") if m["u"] in "68"], [("六六", "Sati", "0103"), ("無名", "Nana", "lpha")])

    def test_two_days_in_one_post(self):
        text = "2027.1.1-1.2\n🗡甲的生日🗡\n&\n🧜乙的生日🧜\n参与成员:❤️💙\n演出时间:1.1,14:30-15:00\n1.2,14:05-14:35\n特典时间:\n全员终特 1.1:20:00-22:00\n1.2:19:40-22:00\n演出&特典衣装:1.1打歌服;1.2私服"
        self.assertEqual({d: (x["h"], x.get("w")) for d, x in who(text).items()}, {"2027-01-01": (["莫莫", "琉璃"], "打歌服"), "2027-01-02": (["莫莫", "琉璃"], "私服")})
        self.assertEqual(stands(text, AT), {"2027-01-01": [[1200, 1320, "终", "", 870]], "2027-01-02": [[1180, 1320, "终", "", 845]]})
        self.assertEqual(stands("派对时间:2026.12.31 20:00-23:59\n特典会时间:2027.01.01 24:00-2:00(凌晨)", AT), {"2026-12-31": [[1440, 1560, "", "", None]]})  # 演完以后过了零点的，还是前一天那场
        self.assertEqual({d: x["h"] for d, x in who("1.1&1.2\n出席成员:❤️💙\n1月2日 琉璃因身体不适无法出席").items()}, {"2027-01-01": ["莫莫", "琉璃"], "2027-01-02": ["莫莫"]})

    def test_colours_on_cards_and_lists(self):
        """官号一条介绍一位的、每行都带团标心的、简介里用英文写的；核对过的颜色别处改不动。"""
        crew = [dict(zip(("u", "a", "n", "r", "c", "p"), (str(i), f"{n}_甲团", n, "", "", ""))) for i, n in enumerate(("虞殷", "落幻", "天南星"), 1)]
        said = lambda t: {a.partition("_")[0]: c for a, c, n in shades({"text": t, "uid": "9", "author": "甲团", "mentions": []}, crew, "9") if n == 3}
        self.assertEqual(said("🌟虞殷\n担当色:雪青色❄️\n生日:09.21\n特技:吃辣🌶️\nーーーー\n@虞殷_甲团"), {"虞殷": "紫"})
        self.assertEqual(said("【新视觉公开】\n🪸虞殷(@虞殷_甲团)\n🪸珊瑚珠色担当\n抽特典券两张❤️"), {"虞殷": "红"})
        lines = "👼微博指路:\n💖🤍🧠@虞殷_甲团\n💖💜🔔@落幻_甲团\n💖💚🌱@天南星_甲团"
        self.assertEqual((said(lines), [x[:2] for x in enrolled(lines)]), ({"虞殷": "白", "落幻": "紫", "天南星": "绿"}, [("虞殷_甲团", "白"), ("落幻_甲团", "紫"), ("天南星_甲团", "绿")]))
        self.assertEqual([colour(x) for x in ("广州偶像团某某成员|RED|DM禁止|", "Red Velvet 的粉丝", "成员 / pink")], ["红", "", "粉"])

    def test_said_in_one_breath(self):
        """转发时一句话说完的：「1.9&1.10长沙某某见~参演成员:甲、乙@账号(飞行嘉宾)」「1.10出席!🩵💙」。"""
        got = seats("1.1&1.2长沙某某 FES见~参演成员:莫莫、琉璃、氿音@金枪鱼仙人 (飞行嘉宾)", AT, CREW, ["甲团"])
        self.assertEqual(got["2027-01-01"], {"here": ["1", "2"], "guest": ["金枪鱼仙人"], "at": ["金枪鱼仙人"], "nick": {"金枪鱼仙人": "氿音"}})
        self.assertEqual(got["2027-01-02"], got["2027-01-01"])
        for t in ("1.2出席!❤️💙✈️@某位", "1.2 某地\n❤️💙确认出席!!出道快乐~", "1.2 某地\n确认出席❤️💙,披露顺利!"):
            self.assertEqual({d: x["dots"] for d, x in seats(t, AT, CREW, ["甲团"]).items()}, {"2027-01-02": ["❤️"[0], "💙"]}, t)
        self.assertEqual(seats("1.2出席:全员", AT, CREW, ["甲团"]), {"2027-01-02": {"all": 1}})
        self.assertEqual([*seats("1.1、1.2演出信息:\n\n时间:1月1日(周五)\n出席成员:莫莫、琉璃", AT, CREW, ["甲团"])], ["2027-01-01"])

    def test_the_end_of_a_guest_stint(self):
        """「将于2027年1月2日结束在某团的飞行活动，余下场次为……」：到最后一场为止。"""
        p = self.post("限定兼任研究员@莫莫_甲团Alpha 依原计划于2026年12月结束在甲团的兼任活动,余下场次为2026.12.26。\n\n飞行研究员@琉璃_甲团Alpha 将于2027年1月2日结束在甲团的飞行活动,余下演出场次为2026.12.24、2026.12.31、2027.01.02。")
        self.assertEqual(leavers({**p, "at": dt.datetime(2026, 12, 22, 12)}, CREW, str(p["uid"])), {"1": "2026-12-26", "2": "2027-01-02"})

    def test_half_a_name_is_not_enough(self):
        """「甲团计划-幽灵」只沾了半个团名，最近也没提过全名：不算；官号成员表上的人，名字里不写团名也留着；短名和别的团撞了就不单独搜。"""
        store = Store(":memory:"); cast = Cast(store, mock.Mock(of=lambda n: None, known={}), Path("没有这个文件")); cast.soon = {"7": {"names": ["甲团Alpha"]}}
        cast.keep("7", [her(1, "莫莫"), her(6, "六六", a="六六_XII")]); store.meta("odd:7", '["6"]')
        store.meta("roll", json.dumps({"7": {"t": now().isoformat(), "u": ["1", "6"]}}))
        wb = mock.Mock(); wb.search.return_value = []
        wb.users.return_value = [user(1, "莫莫_甲团Alpha", "甲团Alpha偶像团体成员"), user(6, "六六_XII", "甲团Alpha偶像团体成员"), user(8, "幽灵-甲团计划", "甲团计划偶像团体成员"), user(9, "无曲-甲团企划", "甲团企划偶像团体成员")]
        wb.timeline.side_effect = lambda u: [{"text": "今天是甲团Alpha的公演" if u == "9" else "甲团计划的公演", "at": now(), "mentions": [], "uid": u, "author": "", "id": "wb:" + u, "url": "", "pics": []}] if u != "7" else []
        cast._crew(wb, "7", lambda: None)
        self.assertEqual(sorted(m["u"] for m in cast.crew("7")), ["1", "6", "9"]); self.assertEqual(json.loads(store.meta("odd:7")), ["8"])
        old = [{"text": "好久不见", "at": now() - dt.timedelta(days=d), "mentions": [], "uid": "5", "author": "", "id": f"wb:{d}", "url": "", "pics": []} for d in (20, 380, 400)]
        wb.users.return_value = [user(i, f"{n}_甲团Alpha", "甲团Alpha偶像团体成员") for i, n in ((1, "莫莫"), (5, "松塔"), (4, "可可"))] + [user(9, "无曲", "甲团Alpha偶像团体成员")]
        wb.timeline.side_effect = lambda u: old if u == "5" else [{**old[0], "id": f"wb:{i}", "at": now()} for i in range(4)] if u == "4" else []
        cast._crew(wb, "7", lambda: None)
        self.assertEqual(sorted(m["u"] for m in cast.crew("7")), ["1", "4", "6", "9"])  # 人齐了又冒出来的：一年发一条的不算；认证还写着这个团的老成员留着
        cast.homes.known = {"乙团alpha": "8"}
        self.assertEqual([cast._shared("7", w) for w in ("Alpha", "甲团")], [True, False])

    def test_the_team_under_its_other_name(self):
        """阵容里写「甲团审判」，官号和成员的账号写的都是「TrialOfAlpha」：看了官号叫什么再搜；找毕业公告也搜这个名字。事务所的号、一个人的号不算。"""
        store = Store(":memory:"); cast = Cast(store, mock.Mock(of=lambda n: None, known={}), Path("没有这个文件")); cast.soon = {"7": {"names": ["甲团审判"]}}
        me = {**user(7, "TrialOfAlpha_Official"), "bio": "自营地下偶像团体"}; wb = mock.Mock(); wb.search.return_value = wb.timeline.return_value = []; wb.profile.return_value = me
        wb.users.side_effect = lambda q: [me, user(1, "莫莫_TrialOfAlpha", "TrialOfAlpha偶像团体成员"), user(2, "琉璃_TrialOfAlpha", "TrialOfAlpha偶像团体成员")] if q == "TrialOfAlpha" else []
        cast._crew(wb, "7", lambda: None)
        self.assertEqual(([m["n"] for m in cast.crew("7")], cast.soon["7"]["names"], store.meta("own:7")), (["莫莫", "琉璃"], ["甲团审判", "TrialOfAlpha"], "TrialOfAlpha"))
        gone = self.post("【活动情报】11.1莫莫生日&毕业SP\n出席成员:全员", at=dt.datetime(2026, 10, 29, 12)); gone["uid"] = "7"
        wb.search.side_effect = lambda q: [gone] if q == "TrialOfAlpha 毕业" else []
        with mock.patch("radar.cast.now", return_value=dt.datetime(2026, 12, 30, 12)):
            cast._bye(wb, "7", lambda: None)
        self.assertEqual(cast.bye.get("7|1"), "2026-11-01")
        for who in ({"name": "某某偶像事务所"}, {"name": "UFO", "bio": "旗下多个各具风格的女子偶像团体"}, {"name": "冰冰_Kokoori"}, {"name": "甲团审判官方"}):
            self.assertEqual(cast._also("7", who), "", who)

    def test_whose_day_it_is(self):
        """只写「谁的生诞」「哪个团周年」的，也知道是哪个团；名字对不全、两个团都有这个人、拼盘，都不猜。"""
        store = Store(":memory:")
        for h, *ms in (("7", her(1, "四一"), her(2, "小溪")), ("8", her(3, "小溪"))):
            store.meta(f"crew:{h}", json.dumps([{**m, "r": {"四一": "Kokona", "小溪": "Miru"}[m["n"]]} for m in ms]))
        with store.db:
            store.db.executemany("INSERT INTO groups(name, n) VALUES (?, ?)", [("甲团Alpha", 5), ("甲团alpha", 1), ("乙团", 3)])
        cast = Cast(store, mock.Mock(of=lambda n: {"甲团alpha": "7", "乙团": "8"}.get(n.lower())), Path("没有这个文件"))
        for title, want in (("四一Kokona生诞祭", ["甲团Alpha"]), ("乙团二周年om", ["乙团"]), ("四一生诞祭", []), ("小溪Miru生诞祭", []), ("路人Kokona生诞祭", []),
                            ("四一Kokona生日拼盘", []), ("丙团二周年", []), ("四一Kokona 主题Live", [])):
            self.assertEqual(cast.whose(title), want, title)
        self.assertEqual([cast.whose("小溪生诞祭", x) for x in (["甲团Alpha", "丙团"], ["甲团Alpha", "乙团"], ["丙团"])], [["甲团Alpha"], [], []])  # 主办自己旗下的团里只有她叫这个

    def test_a_trade_is_not_her_name(self):
        """认证「某团成员 动漫博主」：博主是身份，不是艺名；以前记错的，按账号名来。"""
        self.assertEqual(stage(user(1, "森里Rika", "朝凪Asanagi偶像团体成员 动漫博主"), []), ("", ""))
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: None), Path("没有这个文件"))
        cast._save("her:森里rika", {"s": 2, "u": "1", "a": "森里Rika", "n": "动漫博主", "r": "", "c": "紫", "p": "", "t": "朝凪Asanagi"})
        self.assertEqual([cast.face("森里Rika")[k] for k in "nr"], ["森里", "Rika"])

    def test_who_does_not_belong(self):
        """认证是大团成员的、账号名写着另一个团研修生的，不算这个团的人。"""
        from radar.cast import _away
        who = lambda why, name="某某": {"name": name, "why": why, "bio": ""}
        self.assertEqual([_away(who(w)) for w in ("SNH48成员", "前SNH48成员", "甲团偶像团体成员", "某某男子偶像团体成员")], [True, False, False, True])
        cast = Cast(Store(":memory:"), homes := mock.Mock()); homes.of = lambda n: {"信号灯joyful": "2", "信号灯colorful": "1"}.get(n.lower())
        self.assertEqual([cast._elsewhere(n, "1", {"信号灯colorful", "信号灯"}) for n in ("桃香Momoka-信号灯Joyful研修生", "桃香Momoka-信号灯Joyful", "桃香Momoka-信号灯Colorful研修生")], [True, True, False])

    def test_the_book_is_well_formed(self):
        book = json.loads(Path(sources.__file__).with_name("cast.json").read_text("utf-8"))
        for k, day in book.pop("bye").items():
            self.assertRegex(f"{k} {day}", r"^\d+\|\d+ 20\d\d-\d\d-\d\d$")
            self.assertIn(k.split("|")[0], book)
        for k in book.pop("out"):
            self.assertRegex(k, r"^\d+\|\d+$")
            self.assertNotIn(k.split("|")[1], {m[0] for m in book.get(k.split("|")[0], ())})
        for u, x in book.pop("aka").items():
            self.assertTrue(u.isdigit() and len(x) in (2, 3) and x[0] and all(c in HEXES for c in x[2:]), x)
        for h, x in book.pop("parts").items():
            self.assertTrue(h.isdigit() and all(u.isdigit() and k in ("兼任", "飞行", "支援", "暂休") for u, k in x.items()), x)
        for k, (a, b, but, *_) in book.pop("rest").items():
            self.assertRegex(k, r"^\d+\|\d+$")
            self.assertTrue(a <= (b or "9") and all(a <= d <= (b or "9") for d in but))
        for k, c in book.pop("hues").items():
            self.assertEqual([m[4] for m in book[k.split("|")[0]] if m[0] == k.split("|")[1]], [c], k)
        for u, p in book.pop("look").items():
            self.assertRegex(f"{u} {p}", r"^\d+ \w{32}_\d{1,3}_\d{1,3}_\d{1,4}$")
        for h, crew in book.items():
            self.assertTrue(h.isdigit() and crew)
            for m in crew:
                self.assertTrue(m[0].isdigit() and m[1] and m[2] and (not m[4] or m[4] in HEXES) and m[5], m)

    def test_a_table_in_three_parts(self):
        """【正式成员】【练习生/预备生/研修生】【暂休成员】是一张表：三段都读到；写「全员」时，暂休的不算出席。"""
        self.cast.keep("7", [*CREW, her(5, "小五", c="白"), her(6, "小六")])
        p = self.post("【正式成员】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n🩷@云羽Kumoha_甲团Alpha\n\n【练习生/预备生/研修生】\n@可可Koko_甲团Alpha\n@小六_甲团Alpha\n\n【暂休成员】\n🤍@小五_甲团Alpha (暂休)")
        self.assertEqual(len(enrolled(p["text"], {"甲团alpha"})), 6)
        self.cast._pinned(mock.Mock(users=mock.Mock(return_value=[])), "7", [p], lambda: None)
        self.cast.hear(self.post(f"{self.md()} 演出\n出席成员：全员", url="https://weibo.com/7/b"))
        s, m = (x := self.cast.tell({"甲团Alpha": "7"})["7"])["s"][self.day], x["m"]
        self.assertEqual(([m[i][1] for i in s["h"]], [m[i][1] for i in s.get("q", ())]), (["莫莫", "琉璃", "云羽", "可可", "小六"], []))

    def test_leaves_but_still_comes_as_a_guest(self):
        """「即日起从某团毕业，以飞行成员身份参与后续演出」：不是离开，是换成了飞行成员。"""
        self.cast.keep("7", list(CREW))
        self.cast.farewell(self.post("💎琉璃生日&毕业快乐~~\n由于学业规划原因，根据琉璃本人意愿，琉璃即日起从甲团Alpha毕业，以飞行成员身份参与后续演出。\n应琉璃本人要求，不设生日和毕业sp。"))
        u = next(m["u"] for m in CREW if m["n"] == "琉璃")
        self.assertEqual(({k: v for k, v in self.cast.bye.items() if u in k}, self.cast.part("7").get(u, [""])[0]), ({}, "飞行"))
        self.cast.farewell(self.post("由于学业原因，琉璃即日起从甲团Alpha毕业。"))
        self.assertIn(f"7|{u}", self.cast.bye)

    def test_a_guest_from_now_on_undoes_the_goodbye(self):
        """先说哪天毕业，后来说转为飞行成员：早先记的那天不算数，再读到旧预告、别人写的毕业 SP 也不加回来。"""
        self.cast.keep("7", list(CREW))
        old = {**self.post("【毕业公告】\n成员琉璃Ruri将于2027年1月17日活动结束后,正式从甲团Alpha毕业。", uid="7"), "at": AT - dt.timedelta(days=5)}
        new = {**self.post("琉璃Ruri即日起从甲团Alpha毕业,以飞行成员身份参与后续演出。", uid="7"), "at": AT}
        self.cast.farewell(old)
        self.assertEqual(self.cast.bye, {"7|2": "2027-01-17"})
        fan = {**self.post("2027.1.17 甲团Alpha 琉璃Ruri毕业SP", uid="99"), "mentions": ["甲团Alpha_Official"], "at": AT}
        for p in (new, old, fan):
            self.cast.farewell(p)
            self.assertEqual((self.cast.bye, self.cast.part("7")["2"][0]), ({}, "飞行"), p["text"])
        for text in ("琉璃退出甲团Alpha,成员云羽转为飞行成员", "琉璃从甲团Alpha毕业,感谢一直以来以粉丝身份支援的大家", "琉璃从甲团Alpha毕业,云羽以支援成员身份加入"):  # 后半句说的是别人
            self.assertEqual(turned(self.post(text), CREW), {}, text)

    def test_a_break_after_her_birthday(self):
        """「12月26日生日SP结束后暂停活动」：当天照常，第二天起才是暂休。"""
        at = {"text": "成员莫莫Momo将于2026年12月26日生日SP结束后,暂时停止偶像活动,预计暂休至2027年3月底。", "at": dt.datetime(2026, 12, 18, 22)}
        self.assertEqual(resting(at, CREW)["1"][0], "2026-12-27")

    def test_a_numbered_trip(self):
        """「行程1:12月25日」：冒号前面是第几个行程，不是几点。"""
        self.assertEqual(stands("行程1:12月26日(周六)|某某祭\n演出时间:18:00-18:15\n💝 特典时间:18:40-20:10(场外走廊E)", AT), {"2026-12-26": [[1120, 1210, "", "场外走廊E", 1080]]})

    def test_the_name_of_the_show_stays_with_the_day(self):
        """同一天的几条帖子，写了活动名的比只写在哪的准；没显示全的不算。轮流读多少遍，存着的都不变。旧的存档没有 wing、bare、host，照样读得了。"""
        at = now(); day = at + dt.timedelta(days=9); d, iso = f"{day.month}.{day.day}", day.date().isoformat(); cast = Cast(self.store, mock.Mock(of=lambda n: None, known={}), Path("nowhere"))
        say = lambda i, line: {**self.post(f"近期行程\n{d} {line}"), "uid": "7", "url": f"https://weibo.com/7/R{i}", "at": at - dt.timedelta(hours=9 - i)}
        def told(*lines, old=None):
            self.store.meta("trip:7", json.dumps(old or {})); seen = []
            for _ in range(3):
                for i, x in enumerate(lines):
                    cast.route(say(i, x))
                seen.append(self.store.meta("trip:7"))
            self.assertEqual(len({*seen}), 1, lines)
            x = json.loads(seen[0]); return x["days"][iso][1], x["what"][iso].strip(), x.get("wing", {}).get(iso)
        named = "广州 MAO中大二号馆 某某FES Vol.2"
        self.assertEqual(told(named, "广州 MAO"), ("MAO Livehouse", named, {"MAO Livehouse": "中大二号馆"}))
        self.assertEqual(told("广州 MAO", named), ("MAO Livehouse", named, {"MAO Livehouse": "中大二号馆"}))
        self.assertEqual(told("广州 喜邻里 某某FES Vol.2", "广州 喜邻里 别的祭典 Vol.3")[1], "广州 喜邻里 别的祭典 Vol.3")
        self.assertEqual(told("广州 喜邻里 某某FES Vol.2", "上海 聚8场")[:2], ("聚一场8号馆", "上海 聚8场"))  # 换了城市的，不留原来的名字
        self.assertEqual(told(named, "广州 MAO中大二...全文")[1], named)
        old = {"name": "甲团", "days": {iso: ["广州", "MAO Livehouse", "https://weibo.com/7/Q", (now() - dt.timedelta(days=3)).isoformat()]}, "what": {iso: "广州 MAO"}}
        self.assertEqual(told(named, old=old), ("MAO Livehouse", named, {"MAO Livehouse": "中大二号馆"}))

    def test_meet_and_greet_after_the_show(self):
        """「特典详情:演出后6号馆19:30-20:50平特」：说的是特典会，不是演出。"""
        self.assertEqual(stands("📅场次日程:2026年12月27日\n🕖演出时段:18:50-19:10\n📷特典详情:演出后6号馆19:30-20:50平特", AT), {"2026-12-27": [[1170, 1250, "平", "6号馆", 1130]]})

    def test_a_list_without_names(self):
        """官号只写了爱心，或者只写了嘉宾，没有「出席」那一栏：照样读得完。"""
        for text in (f"新年派对\n{self.md()} 上海❤️💙", f"新年活动\n{self.md()} 上海\n特邀嘉宾：@小夜Yoru_乙团"):
            self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
            wb = mock.Mock(full_text=dict); wb.timeline.return_value = [self.post(text, long=True)]
            self.store.meta("ear:7", "0"); self.store.meta("heard:7", "[]"); self.cast._seat(wb, "7", lambda: None)
            self.assertEqual(self.store.meta("ear:7"), str(EAR), text)

    def test_a_namesake_does_not_empty_the_list(self):
        """有两个团都叫 Astra：每天理一遍名单时，官号成员表上写着的几位不动，别处搜来的才理掉。"""
        crew = [her(1, "初意", "Hatsui", "水", "初意Hatsui_Astra"), her(2, "阿湫", "Aki", "橙", "阿湫Aki_Astra"), her(3, "路人", "", "", "路人_Astra")]
        cast = Cast(Store(":memory:"), mock.Mock(of=lambda n: {"Astra": "77", "Astra女子偶像团体": "7"}.get(n)), Path("nowhere"))
        cast.keep("7", crew); cast._save("roll", {"7": {"u": ["1", "2"], "t": now().isoformat()}})
        cast.plan([{"id": 1, "date": self.day, "start": "13:00", "city": "太原", "lineup": ["Astra女子偶像团体"]}], {"广州"})
        self.assertEqual([m["u"] for m in cast.crew("7")], ["1", "2"])

    def test_a_run_across_midnight(self):
        """零点前排好的「账号 → 成员」，过了零点要重排：昨天毕业的已经不在名单里。"""
        self.cast.hear(self.post(f"{self.md()} 演出\n出席成员：莫莫、琉璃")); self.cast.bye["7|1"] = now().date().isoformat()
        self.assertTrue(self.cast.who("莫莫Momo_甲团Alpha"))
        late = now() + dt.timedelta(days=1)
        with mock.patch("radar.cast.now", return_value=late):
            self.assertIsNone(self.cast.who("莫莫Momo_甲团Alpha"))
            self.assertEqual([m[1] for m in self.cast.tell({"甲团Alpha": "7"})["7"]["m"]], ["琉璃", "云羽", "可可"])

    def test_the_many_ways_to_announce_a_break(self):
        """「暂停全部演出」「回归时间暂定为12月下旬」「为期两个月」「将从8月起」：都是暂休，什么时候回来也写着。"""
        crew, p = [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝")], lambda t: {"text": t, "at": dt.datetime(2026, 10, 20, 11)}
        for t, want in (("【暂休公告】\n感谢大家对甲团的支持。\n成员@莫莫Momo_甲团 因学业原因,难以平衡时间。经商议,Momo从即日起暂停全部演出及团体相关活动。", {"1": ["2026-10-20", ""]}),
                        ("感谢大家的喜爱与支持。成员@莫莫Momo-甲团 因学业原因,决定自2026年11月1日起进行暂休,暂休期间将不再参与团体常规演出。", {"1": ["2026-11-01", ""]}),
                        ("因伤,@莫莫Momo-甲团 将于2026年10月25日演出结束后开始暂休,暂休期间将暂停团体所有演出及相关活动,回归时间暂定为2026年12月下旬。", {"1": ["2026-10-26", "2026-12-20"]}),
                        ("成员莫莫 将于10.28日演出后开始暂休,专注完成学业安排,预计将于1月份回归。", {"1": ["2026-10-29", "2026-12-31"]}),
                        ("成员莫莫 因外出实习,将于11月起暂休,预计12月中旬后回归。", {"1": ["2026-11-01", "2026-12-15"]}),
                        ("成员莫莫 决定自11月01日活动结束后进行短暂休息,12月20日起恢复正常活动。\n暂休期间仍会参加11.15、12.5、12.6日的活动", {"1": ["2026-11-02", "2026-12-19"]}),
                        ("成员@莫莫Momo_甲团 因个人原因将会进行为期两个月的暂休。\n自10月25日生日SP演出后,莫莫将暂时停止活动,进入暂休阶段。", {"1": ["2026-10-26", "2026-12-25"]}),
                        ("成员莫莫 因学业繁忙,从这周开始暂休至2027年1月份回归。", {"1": ["2026-10-20", "2026-12-31"]}),
                        ("女仆时间|莫莫\n名字:莫莫\n代表色:红色❤️\n活动时间:12.11-12.12\n莫莫出勤日:12.11-12.12", {"1": ["", "2026-12-10"]}),
                        ("【公告】\n因学业安排,成员@莫莫Momo_甲团 将于12月期间暂休告别舞台一段时间。暂休前最后一场演出为11月29日。\n具体回归时间敬请关注官方微博后续发布的行程信息。", {"1": ["2026-12-01", "2026-12-31"]}),
                        ("今天是@莫莫Momo_甲团 的生日\n下周开始莫莫将回归舞台演出活动,请大家以更热烈的应援迎接吧~", {"1": ["", "2026-10-19"]}),
                        ("@莫莫Momo_甲团 因需准备比赛,将于本周暂休至2027年1月中旬,计划恢复演出时间为2027年1月23日,让我们祝莫莫取得好成绩!", {"1": ["2026-10-20", "2027-01-22"]}),
                        ("医生建议静养,@莫莫Momo_甲团 自【11月6日】起,将暂停参与团体演出,并进行休养。", {"1": ["2026-11-06", ""]}),
                        ("成员@莫莫Momo_甲团 受伤,将从10月28日起暂停所有演出及相关活动。", {"1": ["2026-10-28", ""]}),
                        ("成员莫莫 将于12月26日生日SP结束后,暂时停止偶像活动,预计暂休至2027年3月底。\n暂休期间,莫莫将以休养为重,暂休期间仅参加1月9-10日远征及1月16日专场", {"1": ["2026-12-27", "2027-03-31"]}),
                        ("成员莫莫 将于10月31日演出结束后,开始正式暂休。\n暂休周期为2026年11月至2027年2月,具体回归日期将另行通知。", {"1": ["2026-11-01", "2027-02-28"]}),
                        ("【暂休公告】\n成员@天天Amai_甲团 因学业繁忙将在10月28日之后进行无期限暂休\n10.25 小聚生日SP 10.28 莫莫生日SP", {})):
            self.assertEqual(resting(p(t), crew), want, t)
        self.assertEqual(anyway(p("暂休期间,莫莫将以休养为重,暂休期间仅参加1月9-10日长沙远征及1月16日专场")), ["2027-01-09", "2027-01-10", "2027-01-16"])
        self.assertEqual(anyway(p("暂休期间仍会参加11.15、12.5、12.6日的活动")), ["2026-11-15", "2026-12-05", "2026-12-06"])
        self.assertEqual(anyway(p("暂休期间将不参加团体活动,11月20日再见")), [])
        left = "莫莫 Momo 暂休公告\n我团@莫莫Momo_甲团 因个人身体原因 将暂休一段时间\n\n莫莫未来场次%s\n1.9\n1.10 某地\n\n让我们期待莫莫未来回归舞台\n\n1.10之后 甲团将进入全体休息阶段"
        self.assertEqual([anyway(p(left % x), ("莫莫", "Momo")) for x in ("", ":")], [["2027-01-09", "2027-01-10"]] * 2)
        self.assertEqual([anyway(p(left % ""), ("琉璃", "Ruri")), anyway(p(left % ""))], [[], []])  # 写的是别人、不知道是谁的，不算
        self.assertEqual(anyway(p("未来行程\n1.9\n1.10\n成员莫莫即日起暂休"), ("莫莫", "Momo")), [])  # 全团的行程

    def test_two_breaks_in_one_sentence_on_a_picture(self):
        """正文只有「关于@甲 @乙 的暂休公告」，两个人哪天起、到几月都写在图上的同一句里。"""
        head, at = "关于@莫莫Momo_甲团Alpha @琉璃_甲团Alpha 的暂休公告", dt.datetime(2026, 11, 9, 18)
        said = "因未来数月处于学业备考关键阶段,莫莫Momo自11月29日起暂休至明年四月;琉璃Ruri 自12月20日起暂休至明年四月。"
        self.assertEqual(resting({"text": head, "at": at, "pics": ["a"]}, CREW), {})
        self.assertEqual(resting({"text": f"{head}\n{said}", "at": at, "pics": []}, CREW), {"1": ["2026-11-29", "2027-04-30"], "2": ["2026-12-20", "2027-04-30"]})
        for t, want in (("暂休至2027年2月", "2027-02-28"), ("暂休至12月初", "2026-12-05"), ("暂休到十二月底", "2026-12-31"), ("暂休至1月15日", "")):
            self.assertEqual(_rest_end(t, at), want, t)
        k = "7|2"  # 核对过的写着哪天记的：官号后来又发了通知，照后来的
        self.cast.rest[k] = ["2026-12-20", "2027-04-30", [], "2026-11-09T18:00:00"]
        self.assertEqual(self.cast.napping("7", "2")[:2], ["2026-12-20", "2027-04-30"])
        self.cast.nap({"uid": "7", "text": "成员琉璃将于2月1日起暂休至3月", "at": dt.datetime(2027, 1, 5, 9)})
        self.assertEqual(self.cast.napping("7", "2")[:2], ["2027-02-01", "2027-03-31"])
        self.cast.nap({"uid": "7", "text": "成员琉璃将于3月1日正式回归", "at": dt.datetime(2027, 2, 20, 9)})
        self.assertEqual(self.cast.napping("7", "2")[:2], ["2027-02-01", "2027-02-28"])
        self.cast.rest["7|3"] = ["2026-10-26", "", []]  # 核对时还不知道歇到哪天
        self.cast._save("naps", {**self.cast._load("naps"), "7|3": ["2026-10-26", "2026-12-31", [], "2026-09-07T19:30:00"]})
        self.assertEqual(self.cast.napping("7", "3")[:2], ["2026-10-26", ""])  # 歇之前的旧说法不算
        name = next(m["n"] for m in self.cast.crew("7") if m["u"] == "3")
        self.cast.nap({"uid": "7", "text": f"【关于成员{name}恢复活动的通知】\n新年第一天,成员{name}将于2027年1月10日起正式恢复活动。", "at": dt.datetime(2027, 1, 1, 12)})
        self.assertEqual(self.cast.napping("7", "3")[:2], ["2026-10-26", "2027-01-09"])

    def test_a_cast_line_with_the_names_cut_to_one_letter(self):
        """「Date/时间:26-12-26」「Cast:莫琉云可+支援@某某 +✈️@某某」；「*支援成员莫莫仅参与甲团演出环节」是上台不参加特典。"""
        read = lambda t: {d: finish(g, CREW) for d, g in seats(t, AT, CREW, ["甲团Alpha"]).items()}
        got = read("Date/时间:26-12-26\nVenue/地点:广州某某\n\nCast:莫琉云可+支援@小满_乙团 +✈️@阿紫_丙团\nCostume:打歌服\n\nDate/时间:27-01-02\nCast:莫云可+支援@小满_乙团")
        self.assertEqual({d: ("".join(sorted(g.get("h", ()))), g.get("g")) for d, g in got.items()}, {"2026-12-26": ("1234", ["小满_乙团", "阿紫_丙团"]), "2027-01-02": ("134", ["小满_乙团"])})
        got = read("12.26\n特典时间:2026-12-27 00:00-02:00\n出席成员:全员")
        self.assertEqual([*got], ["2026-12-26"])
        for line, want in (("*支援成员莫莫仅参与甲团Alpha演出环节", {"1": ""}), ("莫莫不参与甲团特典会,仅参与团切环节", {"1": "~团切"}), ("莫莫不参与平特特典", None), ("莫莫不参与乙团特典会", None)):
            self.assertEqual(read(f"12.26\n演出成员:莫莫、琉璃、云羽、可可\n{line}")["2026-12-26"].get("o"), want, line)

    def test_everybody_named_one_by_one(self):
        """「全员出席!」下面一行一位点了名：成员表上还没写进去的那位也来。只写「全员」的，她来不来说不准。"""
        crew = [{**m, "a": f"{m['n']}_甲团Alpha"} for m in CREW]
        read = lambda t: finish(next(iter(seats(t, AT, crew, ["甲团Alpha"]).values())), crew, {"1", "2", "3"})
        head = "12.27 广州\n出席成员:全员出席!\n"
        self.assertEqual(read(head)["q"], ["4"])
        self.assertFalse(read(head + "💿@莫莫_甲团Alpha\n🌬️@琉璃_甲团Alpha\n🩸@云羽_甲团Alpha\n🎱@可可_甲团Alpha").get("q"))
        self.assertEqual(read(head + "💿@莫莫_甲团Alpha\n🌬️@琉璃_甲团Alpha\n🩸@云羽_甲团Alpha\n@可可_甲团Alpha 状态待定")["q"], ["4"])

    def test_hearts_after_the_time(self):
        """「演出时间&出席成员:」下一行时间、爱心连着写。"""
        got, = seats("出席场次:12.26\n地点:某某剧场\n演出时间&出席成员:\n12:50-13:10 ❤️ 💙 💛+飞行🩵", AT, CREW, ["甲团Alpha"]).values()
        self.assertEqual("".join(sorted(finish(got, CREW)["h"])), "124")

    def test_a_member_who_left_without_a_word(self):
        """没发毕业公告，账号名、简介都去掉了团名，两个月里每场点名都没有她：不在团里了。只缺一半的不算；认证还写着这个团的，是休息。"""
        self.cast.soon["7"], wb = {"names": ["甲团Alpha"], "days": [], "near": False, "at": ""}, mock.Mock()
        day = lambda n: (now() + dt.timedelta(days=n)).date()
        self.cast._save("seat:7", {day(n).isoformat(): {"here": ["1", "3", "4"], "t": "", "k": ""} for n in (1, 2, 3)})
        gone = {"uid": "2", "name": "琉璃的日常", "bio": "吃饭睡觉", "why": ""}
        post = lambda n, who: {"id": f"wb:{n}:0", "uid": "7", "author": "甲团Alpha", "text": "".join(f"{day(-7 * n + i):%m.%d}\n出席成员:{who}\n演出时间:15:00-15:20\n" for i in (1, 2)), "at": now() - dt.timedelta(days=7 * n), "long": False, "mentions": []}
        for she, posts, want in ((gone, [post(n, "莫莫、云羽、可可") for n in range(1, 6)], 1),
                                 (gone, [post(n, "莫莫、云羽、可可") for n in range(1, 3)], 0),
                                 (gone, [post(n, "莫莫、云羽、可可" + "、琉璃" * (n == 5)) for n in range(1, 6)], 0),
                                 ({**gone, "why": "女子偶像团体甲团Alpha成员"}, [post(n, "莫莫、云羽、可可") for n in range(1, 6)], 0)):
            wb.profile.return_value, wb.search.side_effect = she, lambda q: posts if "出席" in q else []
            self.cast.bye.clear()
            self.assertEqual((self.cast._bye(wb, "7", lambda: None), self.cast.left("7", "2")), (want, bool(want)), (she, len(posts)))

    def test_a_cut_off_search_comes_back_the_next_day(self):
        self.cast.soon["7"], wb = {"names": ["甲团Alpha"], "days": [], "near": False, "at": ""}, mock.Mock()
        wb.search.side_effect = OSError("歇一会儿")
        with self.assertRaises(OSError):
            self.cast._bye(wb, "7", lambda: None)
        self.assertLess(self.store.meta("bye-at:7"), (now() - dt.timedelta(days=7)).isoformat())
        wb.search.side_effect, wb.search.return_value = None, []
        self.cast._bye(wb, "7", lambda: None)
        self.assertGreater(self.store.meta("bye-at:7"), (now() - dt.timedelta(days=1)).isoformat())

    def test_the_first_day_of_a_break_is_not_its_end(self):
        """「10月25日演出后,于10月26日至12月底暂休」：10月26日是开始那天；说的日子过了，后来的成员表上还标着暂休，就是没回来。"""
        p = {"text": "成员琉璃将于10月25日演出活动后,于2026年10月26日至2026年12月底暂休。", "at": dt.datetime(2026, 10, 20, 11)}
        self.assertEqual(resting(p, CREW), {"2": ["2026-10-26", "2026-12-31"]})
        self.assertEqual(resting({**p, "text": "成员琉璃将于10月26日至11月9日暂休"}, CREW), {"2": ["2026-10-26", "2026-11-09"]})
        self.cast._save("naps", {"7|2": ["2026-10-26", "2026-11-09", [], "2026-10-20T11:00:00"]})
        for mark, want in ((["暂休", "https://weibo.com/7/t", "2026-12-22"], ["2026-12-22", "", []]), (["", "", ""], ["2026-10-26", "2026-11-09", []])):
            with mock.patch.object(self.cast, "part", return_value={"2": mark}):
                self.assertEqual(self.cast.napping("7", "2"), want)

    def test_an_old_schedule_edited_after_she_dropped_out(self):
        """官号另发一条说她来不了，又去改了旧行程的别处，名单上照旧写着她：还是来不了。"""
        old = self.post(f"{self.md()} 演出\n出席成员：莫莫、琉璃", id="wb:1:0", at=now() - dt.timedelta(hours=9))
        self.cast.hear(old); self.cast.hear(self.post(f"{self.md()} 琉璃因身体不适无法出席", id="wb:2:0", url="https://weibo.com/7/b", at=now() - dt.timedelta(hours=5)))
        seat = lambda: finish(self.cast._load("seat:7")[self.day], CREW)
        self.assertEqual((seat()["h"], seat()["x"]), (["1"], ["2"]))
        self.cast.hear({**old, "id": "wb:1:1", "text": old["text"] + "\n票务：现场票 58", "at": now() - dt.timedelta(hours=1)})
        self.assertEqual((seat()["h"], seat()["x"]), (["1"], ["2"]))

    def test_an_official_account_is_never_one_person(self):
        """「RE-IDOL_official」按横线拆开有个 IDOL，正好是 idolzoo 的开头：还是团的官号。"""
        self.cast.soon = {"5": {"names": ["Re:IDOL"], "days": [], "near": True, "at": self.day}, "6": {"names": ["idolzoo"], "days": [], "near": True, "at": self.day}}
        self.assertFalse(self.cast._alone(user(5, "RE-IDOL_official", "RE:IDOL偶像团体"), ["Re:IDOL"]))
        self.assertTrue(self.cast._alone(user(9, "星河kira_idolzoo", "动漫博主"), ["星河kira"]))
        self.assertEqual([self.cast._alone(user(9, "黄某某Lio", "音乐博主", x), ["黄某某Lio"]) for x in ("歌手|唱作人|全平台同名", "偶像团体Lio 主唱是唱作人")], [True, False])  # 唱作歌手，「某某_Lio」是别的团的

    def test_half_a_table_is_not_the_table(self):
        """置顶的成员表没取到全文，只有前两位：不把后面几位当成走了的，下回再看；几次都取不到就不再占名额。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [], "near": True, "at": self.day}}
        half = self.post("【成员微博】\n❤️@莫莫Momo_甲团Alpha\n💙@琉璃Ruri_甲团Alpha\n ...全文", id="t", made=now(), at=now(), long=True)
        wb = mock.Mock(**{"timeline.return_value": [half]}); wb.full_text = lambda p: p
        self.cast._seat(wb, "7", lambda: None)
        self.assertEqual((len(self.cast.crew("7")), self.store.meta("top:7") or ""), (4, ""))
        for _ in range(8): self.cast._seat(wb, "7", lambda: None)
        self.assertEqual((len(self.cast.crew("7")), "t@" in self.store.meta("top:7")), (4, True))
        self.store.meta("top:7", ""); wb.full_text = lambda p: {**p, "text": p["text"].replace(" ...全文", "🩷@云羽Kumoha_甲团Alpha")}
        self.cast._seat(wb, "7", lambda: None); self.assertEqual([m["n"] for m in self.cast.crew("7")], ["莫莫", "琉璃", "云羽"])

    def test_more_ways_to_say_when_they_meet(self):
        at = dt.datetime(2026, 12, 24, 16, 25)
        for text, want in (("12.27\n演出时间:13:00-13:20\n特典时间:终特", [[None, None, "终", "", 780]]),
                           ("12.27\n演出时间:20:00-20:20\n*演出后平特➕终特", [[None, None, "平", "", 1200], [None, None, "终", "", 1200]]),
                           ("12.27\n演出时间:13:15-13:30\n特典时间:13:45-15:45 二楼+终演后特典", [[825, 945, "", "二楼", 795], [None, None, "终", "", 795]]),
                           ("12.27\n演出时间:12:40-13:00\n特典时间:平特17:00开始+终特", [[1020, None, "平", "", 760], [None, None, "终", "", 760]]),
                           ("12.27\n📅 演出时间\n10:50--11:05\n📍 演出地点\n平行:11:20--12:50 (六号馆)", [[680, 770, "平", "六号馆", 650]]),
                           ("12.27\n演出时间:19:45-20:00\n特典时间:20 :10-21:10", [[1210, 1270, "", "", 1185]]),
                           ("12.27\n特典时间:18.40-20:10", [[1120, 1210, "", "", None]]),
                           ("12.27\n出演:12:00-12:20\n特典时间:~18:45", [[None, 1125, "", "", 720]]),
                           ("12.27\n演出时间:\n甲团0 : 17:00-17:25\n特典时间:17:30-结束", [[1050, None, "", "", 1020]]),
                           ("⌖ 演出时间\n12.27 18:45-19:00\n⌖ 特典时间\n19:20-20:50", [[1160, 1250, "", "", 1125]])):
            self.assertEqual(stands(text, at, ["甲团0"]).get("2026-12-27"), want, text)

    def test_what_they_say_on_the_day(self):
        """当天的一句话：开始了、在哪、是平特还是终特。"""
        at = dt.datetime(2026, 12, 27, 16, 25)
        for text, want in (("特典会开始啦\n📍场外走廊D", [[None, None, "", "场外走廊D", None]]), ("今日平特取消,改为终特", [[None, None, "终", "", None]]),
                           ("甲团Alpha今日终特哦!", [[None, None, "终", "", None]]), ("平特时间4:30-6:10", [[990, 1090, "平", "", None]])):
            self.assertEqual(stands(text, at, ["甲团Alpha"]).get("2026-12-27"), want, text)

    def test_no_meeting_at_all(self):
        at = dt.datetime(2026, 12, 24, 16, 25)
        self.assertEqual(stands("12.27\n演出时间:23:05-23:30(无特典环节)", at), {"2026-12-27": [[None, None, "无", "", 1385]]})
        for text in ("12.27\n演出时间:13:00-13:20\n莫莫因行程原因特典时间为16:05-16:35", "12.27\n活动时间:12:00-19:00"):
            self.assertEqual(stands(text, at), {}, text)

    def test_a_new_time_without_its_start(self):
        """后一条只写了几点结束：时间不丢。"""
        got = joined([[None, 1125, "", "", None]], [[1020, None, "", "B桌", 720]])
        self.assertEqual(got[0][1], 1125)

    def test_a_post_that_only_says_what_to_wear(self):
        """只说了穿什么的一条：名单照旧，衣装听新的；先说衣装、后来名单，也都留着。"""
        for first, then in (("出席成员:❤️💙", "演出服装:圣诞主题"), ("演出服装:圣诞主题", "出席成员:❤️💙")):
            self.setUp()
            self.cast.keep("7", [dict(m) for m in CREW])
            self.cast.hear(self.post(f"{self.md()}\n{first}", at=now() - dt.timedelta(hours=2)))
            self.cast.hear(self.post(f"{self.md()}\n{then}", id="2", url="https://weibo.com/7/b"))
            got = json.loads(self.store.meta("seat:7"))[self.day]
            self.assertEqual((got.get("wear"), bool(got.get("dots") or got.get("here"))), ("圣诞主题", True), first)

    def test_a_new_list_keeps_what_they_wear(self):
        """先有「名单＋衣装」，后来一条只写了名单，同一条又重听一遍：衣装都还在。"""
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙\n演出服装:圣诞主题", at=now() - dt.timedelta(hours=2)))
        for _ in range(2):
            self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙💛", id="2", url="https://weibo.com/7/b"))
            got = json.loads(self.store.meta("seat:7"))[self.day]
            self.assertEqual((got.get("wear"), len(got["dots"])), ("圣诞主题", 3))
        self.store.meta("seat:7", "{}")  # 主页上新的在前：先听到后发的
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙💛", id="2", url="https://weibo.com/7/b"))
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙\n演出服装:圣诞主题", at=now() - dt.timedelta(hours=2)))
        got = json.loads(self.store.meta("seat:7"))[self.day]
        self.assertEqual((got.get("wear"), len(got["dots"])), ("圣诞主题", 3))

    def test_an_address_kept_as_the_outfit(self):
        """「主题衣装」那一栏填成了地址，早先当衣装记下了：同一条重听一遍，去掉。"""
        text = f"{self.md()}\n主题衣装:某某5号馆长宁区长宁路823号又又中心\n参与成员:莫莫/琉璃"
        self.cast._save("seat:7", {self.day: {"here": ["1", "2"], "wear": "某某5号馆长宁区长宁路823号又又", "t": (now() - dt.timedelta(hours=1)).isoformat(), "k": "https://weibo.com/7/a"}})
        self.cast.hear(self.post(text))
        self.assertNotIn("wear", self.cast._load("seat:7")[self.day])

    def test_two_shows_and_photos_after_one(self):
        """一天赶两场，只有后一场写了特典：前一场几点上台也记下；同一场的两段不算两场。"""
        days = lambda: [v[:5] for v in self.cast._load("stand:7")[self.day]["v"]]
        self.cast.hear(self.post(f"{self.md()}\n第一场\n演出时间:12:10-12:40\n第二场\n演出时间:19:20-19:35\n特典时间:19:50-21:20"))
        self.assertEqual(days(), [[1190, 1280, "", "", 1160], [None, None, "", "", 730]])

    def test_an_account_in_the_other_script(self):
        """成员表上 @ 的是「LOVE浮遊中」，她的账号写「LOVE浮游中」：是同一个账号。"""
        wb = mock.Mock(**{"resolve.return_value": None, "search.return_value": []}); wb.users.return_value = [user(5, "小丙Hei_LOVE浮游中"), user(6, "小丁_LOVE浮遊中")]
        self.assertEqual([[u["uid"] for u in self.cast._look(wb, a, lambda: None)] for a in ("小丙hei_LOVE浮遊中", "小戊_LOVE浮遊中")], [["5"], []])

    def test_teams_invited_are_not_guests(self):
        """「嘉宾: 甲团|乙团|丙团」：请来的是几个团，不算飞行成员；一个人的名字正好跟一个团一样的，还是她。"""
        self.cast.homes.of = lambda n: {"乙团": "8", "丙团": "9"}.get(n)
        said = lambda x, i: (self.cast.hear(self.post(f"{self.md()}\n嘉宾: {x}\n出席成员:莫莫、琉璃", id=i, url=i)), self.cast._load("seat:7")[self.day].get("guest", []))[1]
        self.assertEqual([said("乙团|丙团", "a"), said("乙团|丙团|小鱼", "b"), said("乙团、小鱼", "c")], [[], ["小鱼"], ["乙团", "小鱼"]])

    def test_an_account_found_by_what_she_wrote(self):
        """搜用户搜不到的：她自己发的微博搜得到；改了名字、简介里还写着原来那个团的，也是她。"""
        wb = mock.Mock(**{"resolve.return_value": None})
        wb.users.side_effect = lambda q: [user(5, "小丙Hei_丁团", bio="乙团Beta /_丁团 紫担"), user(6, "小丙Hei", bio="路过")] if q == "小丙Hei" else []
        wb.search.side_effect = lambda q: [{"uid": "9", "author": "路人", "text": f"@{q}"}, {"uid": "8", "author": "小戊Bo_乙团Beta", "text": "晚安"}]
        wb.profile.side_effect = lambda u: {"uid": u, "name": "小戊Bo_乙团Beta", "bio": "", "why": "", "face": ""}
        look = lambda a: [u["uid"] for u in self.cast._look(wb, a, lambda: None)]
        self.assertEqual([look(a) for a in ("小丙Hei_乙团Beta", "小戊Bo_乙团Beta", "小己Ki_乙团Beta")], [["5"], ["8"], []])

    def test_a_table_that_names_most_of_them(self):
        """名单里才两位，官号没置顶的那条「成员档案新公开」一行一位写着五个：照表补齐，不在表上的不算。只差一两位的、某一场的出席名单，不照着加。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        accounts = {a: user(i, a, bio="来自某地") for i, a in enumerate(("莫莫aian_", "琉璃-Ruzuki", "云羽-Yukii", "可可minto-", "小戊MIYA"), 11)}
        wb = mock.Mock(**{"resolve.return_value": None, "search.return_value": []}); wb.users.side_effect = lambda q: [accounts[q]] if q in accounts else []
        rows = "\n".join(f"{h}角色{i}❄️@{a}" for i, (h, a) in enumerate(zip("💜💛💙💚💖", accounts)))
        two = [her(13, "云羽", "", a="云羽-Yukii"), her(20, "路过", "KaImo", a="路过KaImo")]
        for head, crew, want in (("❥成员档案新公开", two, ["11", "12", "13", "14", "15"]), ("明天见\n出席名单如下", two, ["13", "20"]), ("❥成员档案新公开", [her(11 + i, a[:2], "", a=a) for i, a in enumerate([*accounts][:4])], ["11", "12", "13", "14"])):
            self.cast.keep("7", crew)
            got = self.cast.roll(wb, self.post(f"大家好\n\n{head}\n\n{rows}\n\n商务合作请联系官号", at=now(), id=head + str(len(crew)), mentions=[*accounts]))
            self.assertEqual((sorted(m["u"] for m in self.cast.crew("7")), bool(got)), (want, len(want) == 5))

    def test_on_the_roster_and_on_the_list(self):
        """官号的成员表上有、我们没收进来的那位，近期的名单里也有她那颗心：记下来去找她的账号。名单上没有她的，不找；最近才发的表就不用等名单。"""
        roster_ = lambda days=60: self.cast.sort({**self.post("成员:\n" + "\n".join(f"{h}@{m['a']}" for h, m in zip("❤💙🩷💛", CREW)) + "\n🤍@小丙Hei_甲团Alpha"), "made": now() - dt.timedelta(days=days)})
        roster_(2); self.assertEqual({k: x[:2] for k, x in self.cast._load("lost").items()}, {"7|小丙Hei_甲团Alpha": ["白", 0]}); self.cast._save("lost", {})
        roster_(); self.assertEqual(self.cast._load("lost"), {})
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙🩷💛🤍")); roster_()
        self.assertEqual({k: x[:2] for k, x in self.cast._load("lost").items()}, {"7|小丙Hei_甲团Alpha": ["白", 0]})
        self.assertIn(("lost", "7|小丙Hei_甲团Alpha"), self.cast.due())
        wb = mock.Mock(**{"resolve.return_value": None, "search.return_value": []}); wb.users.return_value = [user(5, "小丙Hei_甲团Alpha")]
        self.cast.do(wb, "lost", "7|小丙Hei_甲团Alpha"); roster_()
        self.assertEqual(([(m["n"], m["c"]) for m in self.cast.crew("7")][-1], self.cast._load("lost")), (("小丙", "白"), {}))

    def test_the_latest_card_says_her_colour(self):
        """官号后来重新介绍她：「名字:Momo / 代表色:Sky Blue 水色🩵」，换过颜色了，听最新一张。只是写法相近、旧的那种也写着的不动。"""
        day = now() - dt.timedelta(days=20)
        card = lambda name, c, at=day, uid="7": (self.cast.learn({**self.post(f"女仆时间|{name}\n名字:{name}\n生日:1.6\n代表色:{c}\n活动时间:12.11", at=at, url=f"https://weibo.com/7/{name}{at:%d}"), "uid": uid}), {m["n"]: m["c"] for m in self.cast.crew("7")})[1]
        was = {"莫莫": "红", "琉璃": "蓝", "云羽": "粉", "可可": "黄"}
        for name, c in (("Momo", "酒红色❤️"), ("Ruri", "Sky Blue 水色🩵"), ("Koko", "黄绿"), ("Kumoha", "🩷/🩵"), ("Momo", "紫色💜 限定"), ("路人", "紫色💜")):
            self.assertEqual(card(name, c), was, (name, c))
        self.assertEqual(card("Momo", "紫色💜", uid="9"), was)  # 别人写的不算
        self.assertEqual(card("Momo", "Sky Blue 水色🩵"), {**was, "莫莫": "水"})
        self.assertEqual(card("Momo", "紫色💜", day - dt.timedelta(days=9)), {**was, "莫莫": "水"})  # 更早的一张
        self.assertEqual(card("Momo", "紫色💜", day + dt.timedelta(days=9)), {**was, "莫莫": "紫"})

    def test_the_guest_was_announced_first(self):
        """后发的「嘉宾名单」先听到了，里面只有请来谁、穿什么；早先那条有完整的出席名单，照样记下。"""
        early = self.post(f"{self.md()}\n出席:❤️莫莫💙琉璃🩷云羽\n服装:私服", at=now() - dt.timedelta(days=2), url="https://weibo.com/7/list")
        late = self.post(f"生日sp嘉宾解禁\n{self.md()}\n飞行嘉宾:@小己_乙团Beta\n服装:女仆装", url="https://weibo.com/7/guest")
        self.cast.hear(late)
        self.assertEqual({*self.cast._load("seat:7")[self.day]}, {"wear", "t", "k", "fly"})
        for p in (early, late), (early, late):
            [self.cast.hear(x) for x in p]
            got = self.cast._load("seat:7")[self.day]
            self.assertEqual((got["here"], got["wear"], [*got["fly"]]), (["1", "2", "3"], "女仆装", ["小己_乙团Beta"]))

    def test_lent_to_another_group_for_the_day(self):
        """「无本番 莫莫、琉璃✈️乙团」：自己团那天不演，这两位去了乙团。"""
        for i, line in enumerate(("成都 无本番 莫莫、琉璃✈️乙团 ", "🈚️本番❤️💙✈️@乙团 ")):
            self.cast._save("seat:7", {}), self.cast._save("seat:8", {})
            self.cast.hear(self.post(f"本周情报\n参演:{self.md()}{line}\n特典时间:平特+终特", url=f"https://weibo.com/7/{i}"))
            self.assertEqual([*self.cast._load("seat:8")[self.day]["fly"]], ["莫莫Momo_甲团Alpha", "琉璃Ruri_甲团Alpha"], line)
            self.assertNotIn(self.day, self.cast._load("seat:7"))
        self.cast._save("seat:8", {})
        for line in ("无本番 莫莫、小己✈️乙团", "成都 莫莫✈️丙丙团", "无本番 琉璃生日SP"):
            self.cast.hear(self.post(f"参演:{self.md()} {line}"))
            self.assertEqual(self.cast._load("seat:8"), {}, line)

    def test_a_new_member_on_the_list(self):
        """「出席成员:@甲团Alpha_小丙」，她刚来、我们还没收进来：记下来去找她。飞来的、别家的、毕业了的不找。"""
        ask = lambda who: (self.cast.hear(p := self.post(f"{self.md()}\n出席成员:@莫莫Momo_甲团Alpha\n@琉璃Ruri_甲团Alpha\n{who}\n演出时间:20:15-20:30")), self.cast.sort(p), {k: x[:2] for k, x in self.cast._load("lost").items()})[2]
        self.assertEqual([ask(x) for x in ("@云羽Kumoha_甲团Alpha", "@小戊_乙团Beta", "飞行嘉宾:@小己_甲团Alpha")], [{}] * 3)
        self.cast.sort(self.post("全员新视觉公开\n\n" + "\n".join(f"{h}@{m['a']}" for h, m in zip("❤💙🩷💛", CREW)) + "\n💜@小丙Hei_甲团Alpha", id="wb:3:0", url="https://weibo.com/7/v"))
        self.assertEqual(ask("@小丙Hei_甲团Alpha"), {"7|小丙Hei_甲团Alpha": ["紫", 0]})
        wb = mock.Mock(**{"resolve.return_value": None, "search.return_value": []}); wb.users.return_value = [user(5, "小丙Hei_甲团Alpha")]
        self.cast.do(wb, "lost", "7|小丙Hei_甲团Alpha")
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")][-1], ("小丙", "紫"))

    def test_guests_known_only_by_their_stage_name(self):
        """嘉宾只写了艺名：姐妹团、当天同场的团里正好有一位的，连到她本人；账号搜不到的自家人，用官号成员表上的颜色；都没有，用名单上的称呼。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}, "9": {"names": ["乙团Beta"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("9", [her(71, "夏小米", "Natsumi", "橙", a="夏小米_乙团Beta"), her(72, "小星", a="小星_乙团Beta")])
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙\n外派员工:夏小米@夏小米小号\nyoyo@某某又"))
        self.cast.sort(self.post("成员:\n" + "\n".join(f"{h}@{m['a']}" for h, m in zip("❤💙🩷💛", CREW)) + "\n🤍@小丙Hei_甲团Alpha"))
        self.assertEqual(json.loads(self.store.meta("lost:7"))["m"], [["小丙", "Hei", "白"]])
        g = lambda: self.cast.tell({"甲团Alpha": "7"})["7"]["s"][self.day]["g"]
        self.assertEqual([x[1:4] for x in g()], [["夏小米", "Natsumi", "橙"], ["yoyo", "", ""]])  # 三个汉字以上、所有团里只有一位这么叫：没同台过也是她
        self.cast.keep("10", [her(81, "夏小米", "Xia", "蓝", a="夏小米_丙团")])
        self.assertEqual([x[1:4] for x in g()], [["夏小米", "", ""], ["yoyo", "", ""]])
        self.cast.mates = {("7", self.day): {"7", "9"}}
        self.assertEqual([x[1:4] + x[5:] for x in g()], [["夏小米", "Natsumi", "橙", "乙团Beta"], ["yoyo", "", "", ""]])
        self.cast.mates = {("7", (now().date() + dt.timedelta(days=4)).isoformat()): {"7", "9"}}  # 前后几场同台过的也认；只对得上罗马字的、两个字的小名不认
        self.assertEqual([x[1:4] + x[5:] for x in g()], [["夏小米", "Natsumi", "橙", "乙团Beta"], ["yoyo", "", "", ""]])
        self.assertEqual([self.cast.mate(n, "7", self.day) for n in ("Natsumi", "小星")], [None, None])

    def test_a_group_that_shows_its_table_first(self):
        """还没有成员的团，路过的微博里正好是官号写的成员表：直接收进来。"""
        self.cast.keep("7", []); wb = mock.Mock()
        wb.users.side_effect = lambda q: [user(60 + "甲乙丙".index(q[0]), q, why="甲团Alpha成员")]
        table = self.post("在此向您介绍她们:\n@甲子_甲团Alpha 🤍\n@乙丑_甲团Alpha 💜\n@丙寅_甲团Alpha 💙")
        self.assertEqual(self.cast.roll(wb, {**table, "uid": "9"}), 0)
        self.assertEqual(self.cast.roll(wb, table), 3)
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")], [("甲子", "白"), ("乙丑", "紫"), ("丙寅", "蓝")])
        self.assertEqual(self.cast.roll(wb, table), 0)

    def test_more_hearts_than_members(self):
        """出席名单上的爱心比册子上的人多：隔天就重找一遍，官号「成员解禁 粉色担当 @小光-乙团」介绍过的也收进来，账号里写的是别的团也一样。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "蓝")])
        self.assertFalse(self.cast._short("7"))
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙"))
        self.assertFalse(self.cast._short("7"))
        self.cast.hear(self.post(f"{self.md()}\n出席成员:❤️💙🩷", id="wb:2:0", at=now()))
        self.assertTrue(self.cast._short("7"))
        self.store.meta("crew-at:7", (now() - dt.timedelta(hours=21)).isoformat())
        self.assertIn(("crew", "7"), self.cast.due())
        intro = self.post("甲团Alpha 成员解禁…\n 🩷🩷粉色担当🩷🩷\n ···@小光-乙团 ···", id="wb:3:0")
        self.cast.homes.known, wb = {}, mock.Mock(profile=lambda u: {}); wb.timeline.return_value = []
        wb.search.side_effect = lambda q: [intro, {**intro, "id": "wb:4:0", "uid": "9", "text": "成员解禁 紫色担当 @路人-丙团"}] if q == "甲团Alpha 担当" else []
        wb.users.side_effect = lambda q: [user(8, "小光-乙团", why="乙团偶像团体成员")] if q == "小光-乙团" else []
        self.cast._crew(wb, "7", lambda: None)
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")], [("莫莫", "红"), ("琉璃", "蓝"), ("小光", "粉")])
        self.assertFalse(self.cast._short("7"))

    def test_hearts_nobody_answers_to(self):
        """名单上多出来的心：几个月前的「新体制公开」成员表、一条一位的介绍里找，只收颜色对得上的；表上别的人可能已经离开了。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        self.cast.keep("7", [her(1, "莫莫", "Momo", "红"), her(2, "琉璃", "Ruri", "紫")])
        self.cast.hear(self.post(f"{self.md()}\n参与成员:💜❤️💗💚"))
        self.assertEqual(self.cast._spare("7"), {"粉", "绿"})
        ago = lambda d: now() - dt.timedelta(days=d)
        table = self.post("甲团Alpha\n♰ 新体制团体视觉公开 ♰\n💜@琉璃Ruri_甲团Alpha\n❤️@莫莫Momo_甲团Alpha\n💗@小光Hikari_甲团Alpha\n💙@小葵Aoi_甲团Alpha\n\n美工:@某某_works", id="wb:3:0", at=ago(74))
        one = self.post("甲团Alpha\n♰ 新体制视觉公开 ♰\n@小梦Imu_甲团Alpha\n💚名前:小梦imu\n🦋擔當色:綠色\n髮色設計:@某某理发师\n美工:@某某_works", id="wb:4:0", at=ago(80))
        old = self.post("甲团Alpha\n♰ 新体制视觉公开 ♰\n@小旧Furu_甲团Alpha\n擔當色:綠色", id="wb:5:0", at=ago(400))
        self.cast.homes.known, wb = {}, mock.Mock(profile=lambda u: {}); wb.timeline.return_value = []
        wb.search.side_effect = lambda q: [old, one, table, {**table, "id": "wb:6:0", "uid": "9"}] if q == "甲团Alpha 公开" else []
        found = {n: user(i, n) for i, n in ((5, "小光Hikari_甲团Alpha"), (6, "小葵Aoi_甲团Alpha"), (8, "小梦Imu_甲团Alpha"), (9, "小旧Furu_甲团Alpha"))}
        wb.users.side_effect = lambda q: [found[q]] if q in found else []
        self.cast._crew(wb, "7", lambda: None)
        self.assertEqual([(m["n"], m["c"]) for m in self.cast.crew("7")], [("莫莫", "红"), ("琉璃", "紫"), ("小光", "粉"), ("小梦", "绿")])
        self.assertEqual(self.cast._spare("7"), set())

    def test_a_name_written_twice(self):
        """「某某某頌歌_某某某颂歌」：同一个名字写了两遍，拿前一半去搜；「蝴蝶某某_Alpha」照旧。"""
        for name, want in (("甲乙頌歌_甲乙颂歌", ["甲乙頌歌", "甲乙頌歌_甲乙颂歌"]), ("甲乙丙丁_Alpha", ["甲乙丙丁_Alpha"]), ("E_A甲乙計画", ["E_A甲乙計画"])):
            with mock.patch.object(self.cast.homes, "of", lambda n: "7" if n == name else None):
                self.cast.soon = {}
                self.cast.plan([{"id": 1, "date": self.day, "start": "13:00", "city": "广州", "title": "某某拼盘", "lineup": [name]}], set())
                self.assertEqual(self.cast.soon["7"]["names"], want)

    def test_the_meeting_time_is_in_the_comments(self):
        """「特典时间:以此帖评论区公告为准」：官号在评论区补了几点，照它写；还没补、评论看不了，帖子照听。"""
        from radar.sources import Blocked
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        p = self.post(f"📅 {self.md()}\n某某之夜\n出席成员:莫莫、琉璃\n演出时间 :18:45-19:05\n特典时间 :以此帖评论区公告为准 \n演出服装 :黑系私服", id="wb:9:0")
        wb = mock.Mock(); wb.timeline.return_value = [p]
        v = lambda: json.loads(self.store.meta("stand:7") or "{}").get(self.day, {}).get("v", [])
        for says, want in (([], []), (["抽奖 21:00 截止"], []), (["抽奖 21:00 截止", "平特时间:19:25-20:55 6号馆A区"], [[1165, 1255, "平"]]), (["19:30-21:00"], [[1170, 1260, ""]])):
            self.store.meta("stand:7", "{}"); self.store.meta("heard:7", "[]")
            wb.comments.return_value = [{"text": t, "at": now() + dt.timedelta(minutes=i)} for i, t in enumerate(says)]
            self.cast._seat(wb, "7", lambda: None)
            self.assertEqual([x[:3] for x in v() if x[0] is not None], want, says)
            self.assertEqual(json.loads(self.store.meta("seat:7"))[self.day]["here"], ["1", "2"])
        wb.comments.side_effect = Blocked("x"); wb.comments.reset_mock()
        self.cast._seat(wb, "7", lambda: None); self.cast._seat(wb, "7", lambda: None)
        self.assertEqual(wb.comments.call_count, 1)  # 被拦了，歇一个小时
        wb.comments.reset_mock(); self.store.meta("talk_rest", "")
        wb.timeline.return_value = [{**p, "text": p["text"].replace("以此帖评论区公告为准", "19:20-20:50")}]
        self.cast._seat(wb, "7", lambda: None)
        wb.comments.assert_not_called()

    def test_where_they_are_right_now(self):
        """当天的「平特开始啦,在五楼B区」没有日期、没有「出席」：也要听；只知道在哪的，写地方。"""
        self.cast.soon = {"7": {"names": ["甲团Alpha"], "days": [self.day], "near": True, "at": self.day}}
        wb = mock.Mock()
        noon = now().replace(hour=15, minute=0); today = noon.date().isoformat()
        for text, kept, shown in (("平特开始啦,在五楼B区", 1, 1), ("特典会开始啦\n📍场外走廊D", 1, 1), ("谢谢大家", 0, 0)):
            self.store.meta("stand:7", "{}")
            wb.timeline.return_value = [self.post(text, id="n", made=noon, at=noon)]  # 凌晨发的不当作今天
            self.cast._seat(wb, "7", lambda: None)
            self.assertEqual(len(json.loads(self.store.meta("stand:7") or "{}").get(today, {}).get("v", [])), kept, text)
            self.assertEqual(len(self.cast.tell({"甲团Alpha": "7"})["7"].get("t", {}).get(today, [])), shown, text)

    def test_her_colour_changes(self):
        """官号写「即日起莫莫将变更为💚担当」：成员表跟着换；写着以后哪天才换的先不动；一句里两位的不猜。"""
        colour = lambda: {m["n"]: m["c"] for m in self.cast.crew("7")}
        for text, want in (("关于成员应援色的说明\n即日起莫莫将变更为💚担当", "绿"), ("莫莫和琉璃的应援色更换为紫色担当", "红"), (f"{(now() + dt.timedelta(days=9)):%m月%d日}起莫莫的应援色更换为紫色担当", "红"), ("成员莫莫应援色由红色更换为紫色担当", "紫")):
            self.cast.keep("7", CREW); self.store.meta("card:7", "{}")
            self.cast._card(self.post(text))
            self.assertEqual(colour()["莫莫"], want, text)
        with mock.patch.object(self.cast, "book", {"7": [["1", "莫莫_甲团", "莫莫", "", "红", "p1"]]}):
            self.cast._merge()  # 核对过的名单换了一版，上面还是旧颜色
        self.assertEqual(colour()["莫莫"], "紫")

    def test_the_colour_of_a_guest(self):
        """请来的人不在成员表上：看她自己写的应援色；别人写的、写了两种的不算。"""
        seat = {self.day: {"here": [], "guest": ["小治_丙团"], "k": "https://weibo.com/7/a", "t": now().isoformat()}}
        key = "her:" + norm_name("小治_丙团")
        for posts, bio, want in (([self.post("应援色:紫色\n名前:小治", uid="77", author="小治_丙团")], "", "紫"), ([self.post("小治的应援色是紫色", uid="78", author="路人")], "", ""), ([], "丙团💚担当", "绿")):
            self.store.meta("seat:7", json.dumps(seat)); self.store.meta(key, json.dumps({"s": 2, "u": "77", "a": "小治_丙团", "n": "小治", "r": "", "c": "", "p": "p77", "t": ""}))
            wb = mock.Mock(); wb.profile.return_value = {"name": "小治_丙团", "bio": bio, "why": ""}; wb.timeline.return_value = posts; wb.search.return_value = []
            self.assertEqual(self.cast._visitor(wb, "77", lambda: None), 1)
            self.assertEqual(self.cast._load(key)["c"], want, bio or posts[0]["text"])

    def test_a_guest_never_looked_up_comes_first(self):
        """没有颜色的成员再多，还没找过颜色的嘉宾也先排一位。"""
        self.cast.keep("7", [*CREW[:1], *(her(str(k), f"甲{k}", "", "", f"甲{k}_甲团Alpha") for k in range(20, 26))])
        self.store.meta("seat:7", json.dumps({self.day: {"here": ["1"], "guest": ["小治_丙团"], "k": "https://weibo.com/7/a", "t": now().isoformat()}}))
        self.store.meta("her:" + norm_name("小治_丙团"), json.dumps({"s": 2, "u": "77", "a": "小治_丙团", "n": "小治", "r": "", "c": "", "p": "p77", "t": ""}))
        hues = lambda: [x[1] for x in self.cast.due() if x[0] == "hue"]
        self.assertEqual(hues()[0], "77")
        self.store.meta("hue-try:77", f"{now().isoformat()}#{HUE}")
        self.assertNotIn("77", hues())


class NewYearPosts(unittest.TestCase):
    """第三十轮盲考里读错过的团体帖。"""

    def here(self, text, day):
        got = finish(dict(seats(text, AT, CREW, ["甲团Alpha"]).get(day) or {}), CREW, set(), set())
        return {n["n"] for n in CREW if n["u"] in got.get("h", ())}

    def test_one_list_for_all_the_days(self):
        """「安排」下面先列一份「出席成员:」，再一天一段：几天都是她们；写着谁缺席的不这样算。"""
        list_ = "💒 出席成员:\n❤️ @莫莫Momo_甲团Alpha\n💙 @琉璃Ruri_甲团Alpha\n💗@云羽Kumoha_甲团Alpha\n━━━━━━\n"
        days = "【Day1 · 12.26】\n🕒 19:10–19:30\n👗 汉服\n⏰ 特典:19:30–22:00\n\n【Day2 · 12.27】\n🕒 16:50–17:10\n👗 王道系\n⏰ 特典:17:30–22:00\n"
        for d in ("2026-12-26", "2026-12-27"):
            self.assertEqual(self.here("年末LIVE安排\n" + list_ + days, d), {"莫莫", "琉璃", "云羽"}, d)
        text = "🔗本周行程表\n✨12月26日 &12月27日✨\n⚡️演出成员: 莫莫、琉璃、可可\n📍演出地址:某某剧场\nDAY1\n演出时间:17:25-17:45\n物贩时间:18:40-20:10\nDAY2\n演出时间:17:40-18:00\n物贩时间:19:00-20:30"
        for d in ("2026-12-26", "2026-12-27"):
            self.assertEqual(self.here(text, d), {"莫莫", "琉璃", "可可"}, d)

    def test_a_list_for_that_day_only(self):
        """「2026.12.26」下面的名单只是 26 日的；后面「12.27电切售卖时间」「12.27:网页链接」不是演出那天。"""
        text = "甲团12月26日演出情报\n\n2026.12.26\n地址:某某剧场\n登台时间: 16:40-17:00\n\n出席成员:@莫莫Momo_甲团Alpha \n @琉璃Ruri_甲团Alpha \n @云羽Kumoha_甲团Alpha \n\n电切相关\n12.26电切售卖时间:\n12.27 20:00 开售\n12.28 20:00 截止"
        self.assertEqual((self.here(text, "2026-12-26"), self.here(text, "2026-12-27"), self.here(text, "2026-12-28")), ({"莫莫", "琉璃", "云羽"}, set(), set()))
        self.assertEqual(self.here("【甲团12.26/27电切已上架】\n参与成员:❤️💙💗\n购买链接:\n12.26:网页链接\n12.27:网页链接", "2026-12-27"), set())

    def test_one_letter_for_each_account(self):
        """「参与成员:甲乙丙@…@…@…」一字一位，照顺序对上；隔天只写「参与成员:莫钟云」也认得。账号名里临时加的「_0808生诞版」不算。"""
        text = "日期:2026.12.26\n参与成员:莫钟云可@莫莫Momo_甲团Alpha_0808生诞版 @琉璃Ruri_甲团Alpha @云羽Kumoha_甲团Alpha @可可Koko_甲团Alpha \n演出时间:15:40-16:00\n\n日期:2026.12.27\n参与成员:莫钟云\n演出时间:15:20-15:40"
        got = seats(text, AT, CREW, ["甲团Alpha"])
        self.assertEqual((self.here(text, "2026-12-26"), self.here(text, "2026-12-27")), ({"莫莫", "琉璃", "云羽", "可可"}, {"莫莫", "琉璃", "云羽"}))
        self.assertFalse(got["2026-12-26"].get("else") or got["2026-12-26"].get("guest"))

    def test_the_heart_after_her_name(self):
        """「出席成员:@莫莫 💙@某某 💛(飞行成员)」：心跟在名字后面，不是琉璃、可可也来。"""
        self.assertEqual(self.here("12月26日\n出席成员:@莫莫Momo_甲团Alpha 💙@小治_乙团 💛(飞行成员)\n演出时间:15:50-16:10", "2026-12-26"), {"莫莫"})

    def test_when_they_meet_written_otherwise(self):
        """特典的时间、地点、哪一种，换了几种写法。"""
        day = "12月26日\n出席成员:全员\n"
        for text, want in (("时间: 19: 10🎤/21:00📸", [(1260, None, "")]), ("演出时间|17:20-17:40\n特典时间|18:00-19:00|平特C区", [(1080, 1140, "平")]), ("演出时间:14:00-14:15\n⏰活动时间: 16:40-18:40", [(1000, 1120, "")]),
                           ("上场时间: 15:10-15:30\n📸特典时间: 17:30-19:10\n📍特典位置:终演后特典", [(1050, 1150, "终")]), ("演出时间:20:15-20:30\n平特时间:21:00-22:20\n平特位置:三楼\n本场仅平特。", [(1260, 1340, "平")])):
            got = stands(day + text, AT, ["甲团Alpha"])["2026-12-26"]
            self.assertEqual([(x[0], x[1], x[2] or "") for x in got if x[0] is not None or x[2]], want, text)

    def test_the_corner_is_named_after_the_word(self):
        """「特典区在某某B区,时间 2.10-4.10」「特典地点:今日于D桌」「今日特典于场外B」：地点只留那个地方。"""
        for text, want in (("特典区在谷多星B区,时间 2.10-4.10~", (850, 970, "谷多星B区")), ("特典时间:14:00-15:00\n特典地点:今日于D桌", (840, 900, "D桌")), ("今日特典于场外B", (None, None, "场外B"))):
            got = stands("12月26日\n" + text, AT.replace(day=26, hour=14), ["甲团Alpha"])["2026-12-26"][0]
            self.assertEqual((got[0], got[1], got[3]), want, text)
        self.assertEqual(stands("12月26日\n特典会于19:00开始", AT, ["甲团Alpha"]).get("2026-12-26", [[0, 0, "", ""]])[0][3], "")

    def test_what_they_wear_and_where(self):
        """「当日服装:演出服装- 打歌服 特典服装-私服」取台上穿的；「运动服(同乙团)」不带括号里的；「周六12.26某地出席成员:」是 26 日。"""
        for line, want in (("👗当日服装:演出服装- 黑色打歌服 特典服装-私服", "黑色打歌服"), ("出席衣装:运动服👕(同乙团Beta)", "运动服")):
            self.assertEqual(seats("12月26日\n出席成员:全员\n" + line, AT, CREW, ["甲团Alpha"])["2026-12-26"]["wear"], want, line)
        text = "本周甲团行程!!!\n周六12.26杭州出席成员:❤️💙\n演出特典服装:打歌服3.0\n\n周日12.27上海出席成员:💗💛\n演出服装:打歌服2.0"
        self.assertEqual((self.here(text, "2026-12-26"), self.here(text, "2026-12-27")), ({"莫莫", "琉璃"}, {"云羽", "可可"}))


class NotesFromEarlierMonths(unittest.TestCase):
    """第三十一轮盲考里读错过的团体帖。"""

    def read(self, text, day="2026-12-26", at=AT, crew=CREW):
        got = finish(dict(seats(text, at, crew, ["甲团Alpha"]).get(day) or {}), crew, set(), set())
        return {n["n"] for n in crew if n["u"] in got.get("h", ())}, got

    def times(self, text, day="2026-12-26"):
        return [[*x[:4]] for x in stands(text, AT, ["甲团Alpha"]).get(day, ())]

    def test_sold_from_one_day_to_another(self):
        """「物贩时间:1.1 18:00~1.31」「开售时间:…~11月21日」：卖到哪天，不是哪天演出；跨夜的物贩照旧。"""
        who = "参与成员:@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha @云羽Kumoha_甲团Alpha\n"
        for line in ("🕐物贩时间:2026.12.26 18:00~2027.01.25\n", "⏰ 开售时间:\n12月24日晚上24:00\n~12月26日中午12:00\n"):
            text = "👑甲团|全员掉落切开售预告👑\n🎫物贩价格:40元~50元/张\n" + line + "📦领取方式:手渡/邮寄\n" + who
            self.assertEqual((seats(text, AT, CREW, ["甲团Alpha"]), stands(text, AT, ["甲团Alpha"])), ({}, {}), line)
        self.assertEqual(self.times("12月26日\n演出时间:21:00-21:20\n物贩时间:12.26 22:00-12.27 01:00"), self.times("12月26日\n演出时间:21:00-21:20\n物贩时间:22:00-01:00"))

    def test_thanks_are_not_clothes(self):
        """「机能作战服(服装特别鸣谢某某工作舱)」只留衣服；「【前特】16:30-17:30 D区:机能作战服」只留「D区」；「打歌服·人鱼公主」「特别衣装」下一行。"""
        text = "12月26日\n出席成员:全员\n演出服装:机能作战服(服装特别鸣谢🫶某某未来工作舱)\n演出时间:17:45-18:00\n特典时间:\n【前特】16:30-17:30 D区:机能作战服🤍\n【平特】18:10-待定:黄色系💛"
        self.assertEqual(self.read(text)[1]["w"], "机能作战服")
        self.assertEqual(self.times(text), [[990, 1050, "前", "D区"], [1090, None, "平", ""]])
        for line, want in (("💖打歌服·人鱼公主", "人鱼公主"), ("♪💙特别衣装💕♪\n某某未·爱神", "某某未·爱神"), ("演出、特典及电切服装:格纹猫咪🐱", "格纹猫咪")):
            self.assertEqual(self.read("🕐2026.12.26 16:10~16:30\n🎡某地·某某广场\n\n" + line)[1].get("w"), want, line)

    def test_on_stage_three_times(self):
        """「演出时间:」下面一行一段：三段都算；「平特… 终特21:20 (…可能提前截止特典)」两样都有；「特典start:…终特」「终演后物贩,位置更新」。"""
        ends = {}
        stands("12.26(六):\n演出时间:\n18:00-18:05\n18:25-18:45\n19:35-20:00\n特典时间: 终演后特典", AT, ["甲团Alpha"], ends)
        self.assertEqual({int(a): b for a, b in ends["2026-12-26"].items()}, {1080: 1085, 1105: 1125, 1175: 1200})
        self.assertEqual(self.times("12月26日\n🎤演出时间:16:25\n📷特典安排:平特17:20~18:50 终特21:20 (队列结束时可能提前截止特典,敬请留意)"), [[1040, 1130, "平", ""], [1280, None, "终", ""]])
        for line in ("特典start:全场活动结束后开始终特", "📢终演后物贩,位置更新"):
            self.assertEqual([x[2] for x in self.times("12月26日\n演出时间:20:00-21:30\n" + line)], ["终"], line)

    def test_only_she_stops_early(self):
        """「平行特典时间:13:25-15:25(成员莫莫Alpha平特于14:25截止)」：别人照样到 15:25。"""
        text = "12月26日\n出席成员:❤️💙💗\n演出时间:12:50-13:10\n平行特典时间:13:25-15:25(成员莫莫Alpha平特于14:25截止)"
        who, got = self.read(text)
        self.assertEqual((who, got["o"], self.times(text)), ({"莫莫", "琉璃", "云羽"}, {"1": "~14:25"}, [[805, 925, "平", ""]]))

    def test_this_week_for_every_day(self):
        """最上面写「本周支援成员@可可 休!」「限定飞行成员@小野」，下面一天一段：几天都没有可可、都有小野。"""
        text = "📢甲团演出情报📢\n\n🦭本周支援成员@可可Koko_甲团Alpha 休!\n☁️限定飞行成员@乙团-小野 \n\n-011📢- 2026.12.26\n某某 Vol.15\n📢演出时间18:30-18:50\n\n-012📢- 2026.12.27\n某某 Vol.17\n📢演出时间15:00-15:20\n"
        for d in ("2026-12-26", "2026-12-27"):
            got = seats(text, AT, CREW, ["甲团Alpha"])[d]
            self.assertEqual((got["away"], got["guest"]), (["4"], ["乙团-小野"]), d)
        text = "【本周情报】\n本周有两个@莲-乙团 @光-乙团 飞行✈️嘉宾哦~\n欢迎🧡和✨~\n时间:2026.12.26\n演出时间:15:00—15:15\n参与成员:❤️💙💗🧡✨\n\n时间:2026.12.27\n演出时间:16:15—16:30\n参与成员:❤️💙🧡✨\n"
        for d, want in (("2026-12-26", {"莫莫", "琉璃", "云羽"}), ("2026-12-27", {"莫莫", "琉璃"})):
            who, got = self.read(text, d)
            self.assertEqual((who, sorted(got["g"])), (want, ["光-乙团", "莲-乙团"]), d)

    def test_days_inside_each_field(self):
        """「登台时间:6月13日 …⏎6月14日 …」「特典时间:6月13日平行特典⏎6月14日终演后特」，衣装只写一次：两天都是那一身。"""
        text = "【某某Live Vol.23&某某Live Vol.24】\n\n🎵登台时间:12月26日 12:10-12:30\n 12月27日 15:20-15:40\n\n🗺️演出地点:12月26日 某某俱乐部\n 12月27日 某某展演中心\n\n👗演出服装:打歌服\n👘特典服装:打歌服\n📷特典时间:12月26日平行特典\n 12月27日终演后特\n\n☎️电切链接:网页链接"
        for d, kind, on in (("2026-12-26", "平", 730), ("2026-12-27", "终", 920)):
            self.assertEqual((self.read(text, d)[1].get("w"), [(x[2], x[4]) for x in stands(text, AT, ["甲团Alpha"])[d]]), ("打歌服", [(kind, on)]), d)

    def test_two_shows_and_no_list(self):
        """同一天赶两场，都没写谁来，只写了各穿什么：分开记。"""
        text = "12.26活动预告\n『某某专场 & 某某0571』\n————\n1️⃣ 『某某专场』\n地点:某某中心\n演出服装:黑银\n演出时间:14:00-14:20\n特典时间:前特12:30-13:30\n\n————\n2️⃣ 『某某0571』\n地点:某某LIVE\n演出、特典及电切服装:格纹猫咪\n演出时间:17:25-17:40\n特典时间:下场后特典17:45-待定"
        self.assertEqual([(a, g["wear"]) for a, g in seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["two"]], [(840, "黑银"), (1045, "格纹猫咪")])

    def test_guests_under_a_line(self):
        """「──── Guest ────」下面一行一个 @：带着团名的是来飞行的人，单写团名的是团。"""
        text = "甲团 一周年 One Man Live\n演出日期:2026年12月26日(周六)\n演出时间:19:30\n\n⋆✰• ───── Guest ───── • ✰⋆\n@-乙团- \n@莲Ren_丙团 \n@光Hikari_丁团 \n\n⋆✰• ───── ✾ ───── • ✰⋆\n票种\nNormal:免费入场"
        self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"])["2026-12-26"]["guest"], ["莲Ren_丙团", "光Hikari_丁团"])

    def test_the_other_blue(self):
        """团里只有水色、没有蓝色，行程表上写的是 💙：就是水色那位。"""
        crew = [{**m, "c": "水"} if m["c"] == "蓝" else m for m in CREW]
        text = "行程公告:\n2026.12.26 杭州❤️💙💗💛\n2027.01.12 温州❤️💙💗\n"
        self.assertEqual((self.read(text, crew=crew)[0], self.read(text, "2027-01-12", crew=crew)[0]), ({"莫莫", "琉璃", "云羽", "可可"}, {"莫莫", "琉璃", "云羽"}))

    def test_two_corners_in_one_breath(self):
        """「…在某某入口外进行平特!开始时间4:00~终特在某某层」：平特、终特各在一处；「特典在某某进门左边哦」也是地方。"""
        at = AT.replace(day=26, hour=14)
        for text in ("甲团12.26在某某演出入口外进行平特!开始时间4:00~终特在某某城-1层宅舞空间,9:00截队列哦!", "12.26\n平特位置:某某演出入口外\n平特时间:4:00-\n终特位置:某某城-1层宅舞空间"):
            self.assertEqual([[*x[:4]] for x in stands(text, at, ["甲团Alpha"])["2026-12-26"]], [[960, None, "平", "某某演出入口外"], [None, None, "终", "某某城-1层宅舞空间"]], text)
        self.assertEqual([[*x[:4]] for x in stands("今天特典在不歪进门左边哦\n今日仅平特:14:30-18:00", at, ["甲团Alpha"])["2026-12-26"]], [[870, 1080, "平", "不歪进门左边"]])

    def test_two_shows_one_without_a_time(self):
        """同一天赶两场，第二场写着「时间:???」：衣装、名单也各记各的，几点上台记 -1。没有另写一处地方的不拆。"""
        day = "❖任务日期:2026年12月26日\n❖任务地点:{}\n❖探索时间:{}\n❖任务装备:{}\n❖出动角色:❤️💙{}\n\n"
        two = lambda t: [(a, g.get("wear"), len(g.get("dots", ()))) for a, g in seats(t, AT, CREW, ["甲团Alpha"])["2026-12-26"].get("two", ())]
        text = day.format("某某馆", "12:20-12:40", "魔法少女", "") + day.format("某某Live", "???", "JK", "💛")
        self.assertEqual(two(text), [(740, "魔法少女", 2), (-1, "JK", 3)])
        self.assertEqual(two(text.replace("???", "")), [])
        self.assertEqual(two(text.replace("❖任务地点:某某Live\n", "")), [])

    def test_one_corner_for_both_days(self):
        """「本次两天特典会都不进行终特,…特典会场地在某某馆-1楼次元街区共享空间」：「次元」不是价钱；「两天特典会场地在…」也是两天都在那里。"""
        days = "日期:2026年12月26日\n演出时间:12:00-12:25\n平特时间:13:00-20:00\n\n日期:2026年12月27日\n演出时间:12:25-12:50\n平特时间:13:30-20:00\n\n"
        for tail in ("⚠️本次两天特典会都不进行终特,会与演出同时进行平特,特典会场地在某某馆-1楼次元街区共享空间,具体位置如p6。", "⚠️两天特典会场地在某某馆-1楼次元街区共享空间"):
            self.assertEqual([v[0][3] for _, v in sorted(stands(days + tail, AT, ["甲团Alpha"]).items())], ["某某馆-1楼次元街区共享空间"] * 2, tail)

    def test_hours_in_characters(self):
        """「今天四点开始平特,就在某某门口」「平特三点结束」「九点半」：汉字写的钟点。「晚一点」「以下两点」「九点健身俱乐部」不是。"""
        at = AT.replace(day=26, hour=15, minute=13)
        one = lambda t: [tuple(v[:4]) for x in stands(t, at, ["甲团Alpha"]).values() for v in x]
        for t, want in (("今天四点开始平特欧, 就在空格现场门口~", (960, None, "平", "空格现场门口")), ("今天16:00开始平特", (960, None, "平", "")), ("今日16:00开始特典会,在二楼走廊", (960, None, "", "二楼走廊")),
                        ("平特开始啦🍎 至八点半🥺", (None, 1230, "平", "")), ("特典会在门口这里~平特三点结束噢!", (None, 900, "平", "门口")), ("今日特典六点钟截止", (None, 1080, "", ""))):
            self.assertEqual(one(t), [want], t)
        self.assertEqual(one("已经开始特典啦。早间某某参加生日已经转场,稍晚一点在某某空间和大家见面。"), [])
        self.assertEqual(one("平特场地,在某某House的后方,九点健身俱乐部的背后。")[0][:2], (None, None))

    def test_numbered_days(self):
        """「①26.12.26 …⏎💃🏻14:55-15:25⏎📷17:00-18:30(场内)」「②26.12.27 …」：带圈的编号不是日期里的数字。"""
        ends = {}
        got = stands("①26.12.26\n某某花火~莫莫生日SP~\n💃🏻14:55-15:25(某某 LIVEHOUSE)\n📷17:00-18:30(场内)\n\n②26.12.27\n某某 IDOL Fes -27场-\n💃🏻18:20-18:40(某某剧场)\n📷19:00-20:30(7楼AB馆C桌)", AT, ["甲团Alpha"], ends)
        self.assertEqual({d: [x[:5] for x in v] for d, v in got.items()}, {"2026-12-26": [[1020, 1110, "", "场内", 895]], "2026-12-27": [[1140, 1230, "", "7楼AB馆C桌", 1100]]})

    def test_hearts_after_both_meets(self):
        """「平特&终演后特典:❤️💙(莫莫特典跟随乙团)」：平特、终特都有；「演出:15:45-16:05(新原创打歌服)」：上台那段和衣服。"""
        self.assertEqual([x[2] for x in self.times("12月26日\n演出时间:16:30-16:50\n出席成员:❤️💙💗\n平特&终演后特典:❤️💙💗(莫莫特典跟随乙团Beta)")], ["平", "终"])
        text = "✨ 12月26日 星期六 ✨\n🎤演出:15:45-16:05(新原创打歌服)\n📸特典:17:05-19:05(新原创打歌服)\n💃成员:❤️💙"
        self.assertEqual((self.read(text)[1]["w"], stands(text, AT, ["甲团Alpha"])["2026-12-26"][0][4]), ("新原创打歌服", 945))

    def test_place_before_the_hours(self):
        """「特典场地:…」写在演出时间前面；「2F科学小镇」「4楼店内」也是地方；「17:30-19:20(18:50截队列)平特位置:…」。"""
        for text, want in (("12月26日\n特典场地:某某七楼AB馆I区\n演出时间:17:40-18:00\n特典时间:演出后特典\n出席成员:全员", "某某七楼AB馆I区"), ("12月26日\n演出时间:16:30-16:50\n特典时间:14:00-16:00\n特典地点:2F科学小镇", "2F科学小镇"),
                           ("12月26日\n演出时间:19:30-20:00\n特典时间:20:30-22:00(4楼店内)", "4楼店内"), ("12月26日\n演出时间:14:40-15:00\n平行特典时间:15:20-17:20(16:50截队列)平特位置:检票门口J桌", "检票门口J桌")):
            self.assertEqual([x[3] for x in self.times(text)], [want], text)

    def test_two_days_in_one_field(self):
        """「参演:❤️💙💗💛26号❤️💙💗27号」「衣装:应援色打歌服(26号)/某某信笺(27号)」：各归各的那天。"""
        text = "12.26 某某 Vol.1\n演出时间:14:15-14:30\n12.27 某某 Vol.2\n演出时间:14:45-15:00\n\n参演:❤️💙💗💛26号❤️💙💗27号\n👗衣装:应援色打歌服(26号)🆕/某某信笺(27号)"
        for d, who, wear in (("2026-12-26", {"莫莫", "琉璃", "云羽", "可可"}, "应援色打歌服"), ("2026-12-27", {"莫莫", "琉璃", "云羽"}, "某某信笺")):
            got = self.read(text, d)
            self.assertEqual((got[0], got[1]["w"], got[1].get("p") or []), (who, wear, []), d)

    def test_told_above_the_only_day(self):
        """最上面写「本周【莫莫】请假,缺席演出」「特邀飞行嘉宾:⏎@小野_乙团」，下面只有一天：就是那天；「限定飞行小动物:⏎小野🐱(不参与特典会)」只上台。"""
        who, got = self.read("♪本周演出情报♪\n本周【莫莫Momo】请假,缺席演出\n特邀飞行嘉宾:\n@小野Ono_乙团Beta \n@小林Lin_乙团Beta \n\n【某某 Live Vol.29】\n2026年12月26日(星期六)\n👗:成员自选\n⏰:14:40-15:00(终演后特典)")
        self.assertEqual((got.get("x"), sorted(got["g"])), (["1"], ["小林Lin_乙团Beta", "小野Ono_乙团Beta"]))
        who, got = self.read("💕2026.12.26 in 某某LIVEHOUSE\n🎵出席小动物:\n Momo🐑 Ruri🐰\n🛩️限定飞行小动物:\n Ono🐱(不参与特典会)\n🎤表演时间:14:40-15:00")
        self.assertEqual((got["g"], got.get("u")), (["Ono"], ["Ono"]))

    def test_corner_of_another_place(self):
        """「见面区域在某某星特典区域A」：写成「某某星A区」；「五楼特典区域M」还是「五楼M」。"""
        for said, spot in (("某某星特典区域A即进门后走到底最深处。欢迎大家来找我们玩", "某某星A区"), ("五楼特典区域M", "五楼M")):
            self.assertEqual([v[0][3] for v in stands(f"甲团见面区域在{said}\n见面时间:16:05-18:00☁️", AT, ["甲团Alpha"]).values()], [spot])

    def test_not_a_name(self):
        """「[派遣人员]全体战斗人员派遣」是全员；「@可可Koko_甲团Alpha(初参战✨)」是她；「全员变身某某打歌服」只留衣服。"""
        who, got = self.read("12月26日\n[派遣人员]全体战斗人员派遣\n演出时间:16:15-16:40")
        self.assertEqual((who, got.get("p") or []), ({"莫莫", "琉璃", "云羽", "可可"}, []))
        self.assertEqual(self.read("12月26日\n出席成员:\n❤️ @莫莫Momo_甲团Alpha\n🤍 @可可Koko_甲团Alpha(初参战✨)\n演出时间:16:15-16:40")[0], {"莫莫", "可可"})
        self.assertEqual(self.read("12月26日\n演出时间:16:15-16:40\n【特典衣装】:全员变身suiki打歌服")[1]["w"], "suiki打歌服")

    def test_order_before_this_day(self):
        """「【预约截止时间】 12.28 18:00」：生日主题切预约到哪天，不是哪天演出。"""
        text = "甲团!!! 莫莫2026生日主题🍰\n「✨主题切&宿题切&生写」预售开启!\n🗓️【预约截止时间】 12.28 18:00\n🗓️购买方式:V店\n🧁参与成员:\n【❤️莫莫】@莫莫Momo_甲团Alpha \n\n‼️商品性质特殊,款式随机,售出不退不换,请检查好收货地址再付款喔✨"
        self.assertEqual((seats(text, AT, CREW, ["甲团Alpha"]), stands(text, AT, ["甲团Alpha"])), ({}, {}))

    def test_everyone_is_no_outfit(self):
        """「出席成员:❤️💙(全员)」说的不是衣服；「图2莫莫、图3琉璃」说的是看哪张图；两个人穿的一样只写一遍。"""
        names, got = self.read("12.26 活动情报\n出席成员:❤️💙(全员)\n演出时间:15:00-15:20\n舞台&特典服装:莫莫的衣橱")
        self.assertEqual((names, got["w"]), ({"莫莫", "琉璃"}, "莫莫的衣橱"))
        self.assertEqual([_dress(x) for x in ("图2莫莫、图3琉璃、图4云羽", "中华🀄️麻将", "❤️水手服 💙水手服 🩷国中服 💛国中服")], ["", "中华麻将", "水手服/国中服"])

    def test_a_late_flight_and_no_meeting(self):
        """「*琉璃因航班时间冲突,将不参与现场特典」。"""
        names, got = self.read("12.26 活动预告\n出席成员:全员\n演出时间:14:55-15:15\n特典时间:平特\n*琉璃因航班时间冲突,将不参与现场特典")
        self.assertEqual((len(names), [*got["o"]]), (4, [next(n["u"] for n in CREW if n["n"] == "琉璃")]))

    def test_only_her_own_early_meeting(self):
        """「【特典时间】莫莫前特17:40—19:40」下一行「全员后特20:20—22:00」：前特是她一个人的。"""
        text = "🌟12.26 全员 某某 Fes.01\n【地点】上海· 某某场\n【上台】19:55—20:10\n【特典时间】莫莫前特17:40—19:40 F区\n 全员后特20:20—22:00 F区"
        self.assertEqual([[*x[:4]] for x in stands(_group_only(text, CREW), AT, ["甲团Alpha"])["2026-12-26"]], [[1220, 1320, "终", "F区"]])

    def test_guests_still_to_come(self):
        """「嘉宾解禁中」还没有人；「上架时间12月26日 20:00」是卖东西的时间。"""
        got = seats("🎵某某 Midweek\n第三场|12月26日(周六)\n嘉宾解禁中\nOPEN:19:15 / START:19:30", AT, CREW, ["甲团Alpha"])
        self.assertFalse(any(g.get("guest") for g in got.values()))
        self.assertEqual(seats("『圣诞宿题』\n上架时间12月26日 20:00\n成员:\n莫莫×5(宿题)\n琉璃×3(宿题)\n云羽×10(主题)\n", AT, CREW, ["甲团Alpha"]), {})

    def test_the_remaining_shows_and_who_comes(self):
        """「12.26(僅 Ruri 出演)」「12.27(全體出演)」。"""
        text = "【剩餘場次】\n12.26(僅 Ruri 出演)\n12.27(全體出演)\n1.3(全體出演,本體制最終場)"
        self.assertEqual([len(self.read(text, d)[0]) for d in ("2026-12-26", "2026-12-27", "2027-01-03")], [1, 4, 4])

    def test_a_meeting_on_the_stage(self):
        """「特典时间:21:00~22:30(2号馆舞台)」：特典在舞台上办。"""
        self.assertEqual(self.times("12.26\n演出地点:某某剧场\n演出时间:20:30~20:45\n特典时间:21:00~22:30(2号馆舞台)"), [[1260, 1350, "", "2号馆舞台"]])

    def test_three_names_of_four(self):
        """「阵容:@甲 @乙 @丙 等4人」：剩下刚好一位，就是她；剩下的不止这么多，说不准是谁，只记一共几人。"""
        line = "12.26 某某 Live\n🎸 阵容:@甲团Alpha-莫莫Momo @甲团Alpha-琉璃Ruri @甲团Alpha-云羽Kumoha 等4人\n"
        self.assertEqual(len(self.read(line)[0]), 4)
        names, got = self.read("12.26 某某 Live\n出席成员:@莫莫Momo_甲团Alpha @琉璃Ruri_甲团Alpha 等3人\n")
        self.assertEqual((names, len(got["q"]), got["n"]), ({"莫莫", "琉璃"}, 2, 3))

    def test_two_days_in_one_outfit(self):
        for text in ("日期:12.26/27\n服装:夏日水手服\n多个活动,购买电切请备注日期\n", "💌12月26-27日(六、日)💌\n「银河某某Mini」\n出席成员:莫莫、琉璃\n演出服装:夏日水手服\n特典服装:私服\n\n【26日】\n演出:13:40 ~ 14:00\n\n【27日】\n演出:13:20 ~ 13:40\n"):
            for day in ("2026-12-26", "2026-12-27"):
                self.assertEqual(self.read(text, day)[1]["w"], "夏日水手服")

    def test_who_comes_stands_above_the_date(self):
        text = "12.27 🆕 新服装\n\n🎀参与成员:❤️💙\n🕰️ 时间:12月26日(六)\n 开演时间: 17:30-18:00\n📸 特典时间: 终特到 06:30 结束\n\n🎀参与成员:❤️💙💛\n🕰️ 时间:12月27日(日)\n 开演时间: 13:00-13:20\n"
        self.assertEqual(self.read(text)[0], {"莫莫", "琉璃"})
        self.assertEqual(self.read(text, "2026-12-27")[0], {"莫莫", "琉璃", "可可"})
        self.assertEqual(self.times(text)[0][1], 1110)

    def test_the_meeting_lasts_until(self):
        self.assertEqual(self.times("12.26\n演出时间:21:00-21:20\n特典时间:演出结束-23:00(场内终特)\n")[0][:4], [None, 1380, "终", "场内"])
        self.assertEqual(self.times("12.26\n演出时间:20:10-20:30\n特典时间:22:00开始 新歌5楼A\n")[0][:4], [1320, None, "", "新歌5楼A"])

    def test_on_stage_and_afterwards(self):
        self.assertEqual(self.read("12.26\n演出时间:12:00-12:30\n舞台:打歌服&T恤\n特典:T恤\n")[1]["w"], "打歌服&T恤")
        names, got = self.read("12.26 某某FES\n演出➕特典:中华风\n出席成员:莫莫 琉璃 云羽 可可\n因可可还在处罚期,不参与此次活动特典及电切\n")
        self.assertEqual((len(names), got["w"], [*got["o"].values()]), (4, "中华风", [""]))

    def test_one_sign_of_a_member_who_left(self):
        crew = [*CREW, her("5", "bubu", "", "绿", "bubu_甲团Alpha")]
        self.assertEqual(len(self.read("12.26\n演出时间:12:00-12:30\n出席成员:莫琉云可bu听\n", crew=crew)[0]), 5)

    def test_accounts_renamed_for_the_anniversary(self):
        text = "12.26\n演出时间:12:00-12:30\n出席成员:\n🧲@莫莫Momo_530周年1stAnniversary \n🫧@琉璃Ruri_530周年1stAnniversary \n\n“甲团1st Anniversary 無限”\n\n㊗️乙乙,丙丙生日快乐~\n"
        names, got = self.read(text)
        self.assertEqual((names, got.get("g"), got.get("p")), ({"莫莫", "琉璃"}, None, None))

    def test_guests_on_all_the_days(self):
        text = "演出成员: 莫莫、琉璃\n😋飞行成员:佳佳Naki、小兔Usa\n\n【187】12.26\n甲团演出时间:2310-2330\n\n【188】12.27\n甲团演出时间:1615-1635\n"
        for day in ("2026-12-26", "2026-12-27"):
            names, got = self.read(text, day)
            self.assertEqual((names, got["g"]), ({"莫莫", "琉璃"}, ["佳佳Naki", "小兔Usa"]))

    def test_another_word_for_who_comes(self):
        self.assertEqual(self.read("12.26\n共鸣者:Momo,Ruri,Hare\n演出时间:16:40-17:00\n")[0], {"莫莫", "琉璃"})

    def test_the_hours_of_the_whole_show(self):
        text = "【某某Candy Vol.08】\n\n日期 2026年12月26日\n地点 某某俱乐部\n时间 14:00入场 14:05开演\n\n<平行特典会>\n@乙团_official \n@甲团Alpha (开放电切&留切)\n"
        self.assertEqual([x[4] for x in stands(text, AT, ["甲团Alpha"])["2026-12-26"]], [None])

    def test_only_her_meeting_is_late(self):
        """当天发的「成员莫莫因突发过敏,其特典时间将在18:20开始」：说的是她一个人；说的是全团的照旧。"""
        at = AT.replace(day=26, hour=17, minute=45)
        for text in ("成员莫莫因突发冷空气过敏,其特典时间将在18:20开始", "莫莫Momo由于赶车,她的特典时间改为18:20-19:00"):
            self.assertEqual(stands(_group_only(text, CREW), at, ["甲团Alpha"]), {}, text)
        self.assertEqual([x[0] for x in stands(_group_only("因前面的演出延后,特典时间将在18:20开始", CREW), at, ["甲团Alpha"])["2026-12-26"]], [1100])

    def test_labels_in_any_dress(self):
        """「出席成员▶」「演出时间——」「【特典时间】」「出 席 成 员:」「特典時間｜」：标签后面跟什么都当冒号；「14:00→14:20」是从几点到几点，「由14:00→14:30」说的是改了。"""
        want = ({"莫莫", "琉璃"}, [[920, 1000, "", ""]])
        def both(text):
            return self.read(text)[0], [x[:4] for x in stands(text, AT, ["甲团Alpha"]).get("2026-12-26", [])]
        plain = "12月26日\n出席成员:莫莫、琉璃\n演出时间:14:00-14:20\n特典时间:15:20-16:40"
        self.assertEqual(both(plain), want)
        for sign in "▶", "➡️", "——", "-", "丨", "｜", "|", "»", " ":
            self.assertEqual(both(re.sub(r"(?m)(?<=成员|时间):", sign, plain)), want, sign)
        for text in (re.sub(r"(?m)^(..(?:成员|时间)):", r"【\1】", plain), re.sub(r"(?m)^(..(?:成员|时间)):", lambda m: " ".join(m[1]) + "：", plain), plain.replace("时间", "時間").replace("成员", "成員"), plain.replace("出席", "到场").replace("演出时间", "出番"),
                     plain.replace("演出时间", "STAGE"), plain.replace("00-14", "00→14").replace("20-16", "20➡️16")):
            self.assertEqual(both(text), want, text)
        self.assertEqual(self.read("12月26日\nMEMBER:❤️💙\n演出时间:14:00-14:20")[0], {"莫莫", "琉璃"})

    def test_a_small_animal_flies_in(self):
        """「出席小动物:」里「可可🐱(飞行小动物)」：可可是飞行的，没有人叫「小动物」；「今天特典位置在某某四楼~甲团」：后面是落款，不是地方。"""
        got, out = self.read("2026.12.26 in 某某动漫展\n\n🎵出席小动物:\n 莫莫🐰 琉璃🐹\n 云羽🦝\n Kanon🐱(飞行小动物)\n\n🎤表演时间:14:20-14:40")
        self.assertEqual((got, out.get("g")), ({"莫莫", "琉璃", "云羽"}, ["Kanon"]))
        self.assertEqual([x[3] for x in stands("今天特典位置在mao四楼~甲团Alpha", AT, ["甲团Alpha"])["2026-12-25"]], ["mao四楼"])

    def test_until_half_past_eight(self):
        """「特典在某某门口,到八点半结束~」「特典六点半开始,到八点半结束」「特典到八点半截止」；「推迟到8点」说的是改到几点开始，不是几点结束。"""
        at = lambda t: [x[:2] for x in stands(t, AT.replace(hour=18), ["甲团Alpha"]).get("2026-12-25", [])]
        for t in ("甲团元旦节特典在聚八场门口,到八点半结束~", "今日特典在场外B区,到8点半结束", "特典到八点半截止", "特典一直到晚上八点半结束"):
            self.assertEqual(at(t), [[None, 1230]], t)
        for t in ("今天特典六点半开始,到八点半结束", "今天特典18:30开始,20:30结束", "平特18:30开始,一直到20:30结束"):
            self.assertEqual(at(t), [[1110, 1230]], t)
        for t in ("特典时间推迟到8点", "平特改到八点开始", "特典推迟到20:00开始,地点场外B区", "特典提前到晚上8:00开始!"):
            self.assertEqual(at(t), [[1200, None]], t)
        for t in ("特典时间下午6:30-晚上8:30", "特典大概六点半左右开始,八点半左右结束", "特典开始时间:18:30\n特典结束时间:20:30", "今日特典时间改为18:30-20:30"):
            self.assertEqual(at(t), [[1110, 1230]], t)
        self.assertEqual(at("场内如图,特典结束时间20:30 ~"), [[None, 1230]])
        self.assertEqual([x[3] for x in stands("终特18:30开始,场外B区见~", AT, ["甲团Alpha"])["2026-12-25"]], ["场外B区"])

    def test_a_note_as_short_as_this(self):
        """很短的特典通知，只写着一段时间：「平行特典在某某处⏎时间16:30-18:00」就是特典，不是上台；「特典会已开始⏎⏰20:00」是到几点。"""
        at = AT.replace(hour=18)
        one = lambda t: stands(t, at, ["甲团Alpha"]).get("2026-12-25", [[]])[0][:4]
        for t, want in {"平行特典在场地通道连接处哦\n时间18:30-20:00\n本场不设置终特": [1110, 1200, "平", "场地通道连接处"],
                        "📍唐人馆·5F (终特B)\n⏰20:30~22:00\n\n要兑换生写的观众21:00后可以兑换!": [1230, 1320, "终", "唐人馆·5F B区"],
                        "甲团Alpha\n12.25甲团特典\n时间:18:25-19:55\n地点:某某小剧场内E桌": [1105, 1195, "", "某某小剧场内E桌"],
                        "平特通知\n📍场外B区\n🕐18:30-20:30": [1110, 1230, "平", "场外B区"], "🕐18:30-20:30\n📍场外B区\n今日平特": [1110, 1230, "平", "场外B区"],
                        "今日特典会已开始\n⏰20:00 甲团Alpha的微博视频": [None, 1200, "", ""], "特典改到场外B区": [None, None, "", "场外B区"],
                        "今天特典移到里面小房间咯~": [None, None, "", "里面小房间"], "特典位置从A区换到场外B区": [None, None, "", "场外B区"]}.items():
            self.assertEqual(one(t), want, t)
        self.assertEqual(stands("‼️12.26 某某LIVE 1.0\n📍某某剧场\n🕐14:30-14:50\n💚🧡不参与特典。", at, ["甲团Alpha"]).get("2026-12-26", [[None]])[0][0], None)

    def test_she_will_not_be_on_stage_today(self):
        """「(💙因个人行程将不会出席此次活动)」：蓝的那位不来；「因为特殊情况今日不演出,特典待定」「今天休息一天」「取消今日出席」都是来不了。"""
        got = lambda t: seats(t, AT.replace(day=26, hour=11), CREW, ["甲团Alpha"]).get("2026-12-26", {})
        self.assertEqual(got("12.26某某拼盘\n出席成员:❤️💛💚(💙因个人行程将不会出席此次活动)").get("dots"), ["❤", "💛", "💚"])
        for t in ("‼️莫莫因为特殊情况今日不演出,特典待定‼️", "很抱歉,莫莫因身体原因今天休息一天", "【通知】成员莫莫因突发高烧取消今日出席", "莫莫今日无法登台", "成员莫莫因个人原因今日行程取消"):
            self.assertEqual(got(t).get("away"), ["1"], t)
        for t in ("甲团今日不演出,大家好好休息", "莫莫因身体原因今天不上台,仅参加特典"):
            self.assertEqual(got(t), {}, t)

    def test_a_cross_behind_her_name(self):
        """「今日出勤表」下面「云羽❌」：云羽不来；「今日出席成员变更为:」后面才是人名；「今日缺席:莫莫」。"""
        got = lambda t: {k: sorted(v) for k, v in seats(t, AT.replace(day=26, hour=11), CREW, ["甲团Alpha"]).get("2026-12-26", {}).items() if k != "t"}
        for t in ("今日出勤表\n莫莫✅\n琉璃✅\n云羽❌\n可可✅", "今日出勤\n✅莫莫\n✅琉璃\n✖️云羽\n✅可可"):
            self.assertEqual(got(t), {"here": ["1", "2", "4"], "away": ["3"]}, t)
        self.assertEqual(got("12.26 某某拼盘\n出席:❤️✅💙✅🩷❌💛✅"), {"dots": sorted(["❤", "💙", "💛"])})
        self.assertEqual(got("今日出席成员变更为:琉璃、云羽、可可"), {"here": ["2", "3", "4"]})
        self.assertEqual(got("今日缺席:莫莫"), {"away": ["1"]})

    def test_a_long_row_of_mentions(self):
        """一行连着 @ 十几个人、后面还有一句话：马上读得完（以前每多一个人就慢五倍）。"""
        row = " ".join(f"@某某{i}号" for i in range(16)); start = time.time()
        for text in (row + " 谢谢大家", "出席成员:\n" + row + " 谢谢大家", row + "\n出席成员:莫莫、琉璃"):
            seats(f"12.26 某地\n{text}", AT, CREW, ["甲团Alpha"])
        self.assertLess(time.time() - start, 3)

    def test_where_the_meeting_is_today(self):
        """当天一句话说特典在哪：「在某某星球的捌星这里哦」「在商场三楼如图所示区域」「in麻將桌」「在控台前」。"""
        place = lambda t: [x[3] for v in stands(t, AT, ["甲团Alpha"]).values() for x in v]
        for text, want in (("今日特典位置在麻雀某某的捌星这里哦", "麻雀某某的捌星"), ("今日特典在麻雀某某贰星!某某的森林冒险", "麻雀某某贰星"), ("今日特典在A区这边~", "A区"), ("特典在门口右手边这里!", "门口右手边"), ("特典会开始啦!\n在某某控台前!", "某某控台前"),
                           ("甲团特典会的位置在某某LIVE靠里面的位置 现在已经开始特典", "某某LIVE靠里面"), ("今日漫展特典位置在b馆如图所示区域~", "B馆"), ("今日特典位置在商场三楼如图所示区域~", "商场三楼"), ("今日终特位置在沙滩后场🏖️", "沙滩后场"), ("今日特典in麻將桌", "麻將桌")):
            self.assertEqual(place(text), [want], text)
        for text in ("特典在这里哦", "今日特典在甲团这边", "今日特典位置如图所示", "特典位置在如图所示区域"):
            self.assertEqual(place(text), [], text)

    def test_she_has_to_leave_earlier(self):
        """「成员莫莫因体调不良,今日特典会将在21:30结束」说的是她；没写是谁的才是整个团。"""
        for text in ("【通知】\n成员莫莫因体调不良,今日特典会将在21:30结束,请各位注意时间安排", "莫莫因身体不适,今日特典21:30截止", "成员莫莫因行程原因,今日特典会将于21:30结束"):
            self.assertEqual([stands(text, AT, ["甲团Alpha"]), seats(text, AT, CREW, ["甲团Alpha"])], [{}, {"2026-12-25": {"come": ["1"], "else": {"1": "~21:30"}}}], text)
        for text in ("因行程原因,今日特典会将在21:30结束", "因天气过冷,今日特典会将在21:30结束"):
            self.assertEqual([stands(text, AT, ["甲团Alpha"]), seats(text, AT, CREW, ["甲团Alpha"])], [{"2026-12-25": [[None, 1290, "", "", None]]}, {}], text)


class NoMeeting(unittest.TestCase):
    """这天没有特典、只有她一个人不参加特典的各种写法。"""
    TOP, END = "【甲团】\n12.27 某某派对\n演出时间:16:20-16:40\n", "\n特典时间:17:15-18:45"

    def test_nobody_meets(self):
        for line in ("本场由于成员时间安排不开放特典仅参与演出环节", "本场不开设特典会", "今日不举办特典会", "我团本场不参与特典会", "【特典时间】无", "今日特典会因故取消", "特典会:取消"):
            self.assertEqual(stands(self.TOP + line, AT, ["甲团Alpha"]), {"2026-12-27": [[None, None, "无", "", 980]]}, line)
        self.assertEqual(stands("今日特典会因故取消", AT, ["甲团Alpha"]), {"2026-12-25": [[None, None, "无", "", None]]})
        for line in ("本场不开放特典券购买", "特典时间:暂无", "莫莫本场不进行特典"):
            self.assertNotIn("无", str(stands(self.TOP + line, AT, ["甲团Alpha"])), line)

    def test_only_she_does_not_meet(self):
        for line in ("本场无团切 琉璃不参与个人特典🩵", "琉璃今日不特典", "琉璃本场仅演出", "琉璃下台后先走,不参加特典"):
            self.assertEqual(who(self.TOP + line + self.END)["2026-12-27"]["o"], {"2": ""}, line)
            self.assertEqual(stands(self.TOP + line + self.END, AT, ["甲团Alpha"]), {"2026-12-27": [[1035, 1125, "", "", 980]]}, line)

    def test_she_meets_until(self):
        for line in ("琉璃特典到17:45", "琉璃和可可特典到17:45"):
            text = _group_only(self.TOP + line + self.END, CREW)
            self.assertEqual(stands(text, AT, ["甲团Alpha"]), {"2026-12-27": [[1035, 1125, "", "", 980]]}, line)

    def test_day_place_and_time_in_one_row(self):
        for line, want in (("💖12月27日|某某中心B1聚一场|17:20-17:40", {"2026-12-27": {"1040": 1060}}), ("12.27 某某中心 17:20-17:40", {"2026-12-27": {"1040": 1060}}),
                           ("12.27 场外特典 17:20-17:40", {}), ("12.27 某某中心 17:20-19:40", {}), ("12.27 公开排练 17:20-17:50", {})):
            ends: dict = {}
            stands("出道演出来啦:\n" + line, AT, ["甲团Alpha"], ends)
            self.assertEqual(ends, want, line)


class ChangedLater(unittest.TestCase):
    """官号先发了时间，后来另发一条只说改了什么。"""
    setUp, post = Keeping.setUp, Keeping.post
    FLAT, LAST = [930, 1020, "平", 900], [1140, 1200, "终", 900]

    def after(self, note, one="平特15:30-17:00 终特19:00-20:00"):
        """两条都听过以后，那天记成什么；先听到后发的那条也一样。"""
        m, got = dt.date.fromisoformat(self.day), []
        d = f"{m.month}月{m.day}日「霜降之夜 Vol.3」\n"
        for turn in (1, -1):
            self.cast._save("stand:7", {})
            for t, h in ((f"{d}演出时间:15:00-15:20\n特典时间:{one}", 30), (d + note, 2))[::turn]:
                self.cast.hear(self.post(t, at=now() - dt.timedelta(hours=h), url=f"https://weibo.com/7/T{h}"))
            got.append([[*v[:3], v[4]] for v in self.cast._load("stand:7")[self.day]["v"]])
        self.assertEqual(*got, note)
        return got[0]

    def test_from_then_to_now(self):
        for line in ("终特由19:00-20:00改为20:00-21:00", "终特时间:19:00-20:00→20:00-21:00", "终特时间:19:00-20:00 ➜ 20:00-21:00", "终特时间改为20:00-21:00"):
            self.assertEqual(self.after(line), [self.FLAT, [1200, 1260, "终", 900]], line)
        for line in ("演出时间:15:00-15:20→16:00-16:20", "出演时间由15:00调整为16:00", "上台时间变更为16:00-16:20"):
            self.assertEqual([v[3] for v in self.after(line)], [960, 960], line)
        self.assertEqual(stands("12月26日\n演出→特典 15:00-15:20→16:00-17:00", AT, ["甲团Alpha"])["2026-12-26"][0][:2], [900, 920])  # 一行写着两样：不是改了时间

    def test_one_meeting_called_off(self):
        """「终特取消」「本场无终特」：先前写的那一段不算了；这条自己写着几点的、只说某一位的、说特典券的，不动。"""
        for line in ("终特取消", "因场地原因终特取消", "今日无终特,请大家在平特期间参与", "平特13:30开始,无终特"):
            self.assertEqual([v[2] for v in self.after(line)], ["平"], line)
        self.assertEqual(self.after("由于不可抗力原因今日平特取消,改为终特"), [self.LAST])
        self.assertEqual(self.after("本场终特取消", one="终特19:00-20:00"), [[None, None, "", 900]])  # 几点上台照旧
        for line in ("莫莫无终特", "💙琉璃本场无终特", "无终特券", "终特19:00-20:00 无平特外的安排"):
            self.assertEqual(self.after(line), [self.FLAT, self.LAST], line)

    def test_here_until(self):
        """「今天在某某C区🌿1215-1415(1345截列)」：短短一句，说的是在哪、几点到几点特典。"""
        for line, want in (("今天在某某星C区🌿1215-1415(1345截列)", [735, 855, "", "某某星C区", None]), ("今天在这里🌼22:00-00:00(2320截列)", [1320, 1440, "", "", None]), ("今天在D桌!入门直走后右拐\n📷:19:00~21:00", [1140, 1260, "", "D桌", None]),
                           ("今晚在二楼\n20:00-22:00 21:30截队", [1200, 1320, "", "二楼", None])):
            self.assertEqual(stands(line, AT, ["甲团Alpha"]), {"2026-12-25": [want]}, line)
        for line in ("今天在这里演出!20:00-20:20", "今天在某某现场 18:00-20:00", "我们在三楼排练 18:00-20:00"):
            self.assertEqual(stands(line, AT, ["甲团Alpha"]), {}, line)

    def test_small_slips_of_the_pen(self):
        """「16:40:20:40」横线打成了冒号；「地点🎈某某2楼」用图案当冒号；「成员@莫莫 今天只特一小时哦」。"""
        got = stands("【1.3】某某FES\n活动时间:2027年1月3日\n演出时间:16:00-16:20\n特典时间:16:40:20:40\n特典地点:场外J", AT, ["甲团Alpha"])
        self.assertEqual([x[:4] for x in got["2027-01-03"]], [[1000, 1240, "", "场外J"]])
        got = stands("甲团特典会 07:35 开始~\n地点🎈某某星球2楼 陆星", AT, ["甲团Alpha"])
        self.assertEqual([x[:4] for x in got["2026-12-25"]], [[1175, None, "", "某某星球2楼 陆星"]])
        got = seats("见面区域在某某特典区域A即进门后最里面\n成员@莫莫Momo_甲团Alpha 今天只特一小时哦\n\n见面时间:16:05-18:00", AT.replace(hour=15), CREW, ["甲团Alpha"])
        self.assertEqual(got["2026-12-25"]["else"], {"1": "~特典60分钟"})

    def test_a_word_on_the_spot(self):
        """现场随手发的一句，没写今天：「平特在某处,稍等一下就开」「延长特典在麦当劳最最里面进行」；过了零点说「约00.55开始」，是前一晚那场。图里才有位置的、说别的事的不算。"""
        night = dt.datetime(2026, 12, 26, 0, 39)
        for text, at, want in (("平特在演出场地出来楼梯下方,稍等一下就开! 甲团Alpha的微博视频", night, [None, None, "平", "演出场地出来楼梯下方"]), ("终特在某某城12楼观光电梯下摊位哦,约00.55开始", night, [1495, None, "终", "某某城12楼观光电梯下摊位"]),
                               ("alpha延長特典在麥當勞最最裡面進行", AT, [None, None, "", "麦当劳最最里面"]), ("甲团现在特典的位置在某某剧场大屏幕面前 现在已经开特了 终特位置一会公布", AT, [None, None, "", "某某剧场大屏幕面前"])):
            self.assertEqual([x[:4] for x in stands(text, at, ["甲团Alpha"]).get("2026-12-25", [])], [want], text)
        for text, want in (("甲团Alpha今日特典场地在这~\n(演出场地上二楼直走直达)\n#甲团#", [None, None, "", "演出场地上二楼直走直达"]), ("终特在这里噢!(小酒馆2楼)", [None, None, "终", "小酒馆2楼"])):  # 「在这」后面括号里才是地方
            self.assertEqual([x[:4] for x in stands(text, AT, ["甲团Alpha"]).get("2026-12-25", [])], [want], text)
        for text, want in (("今天等演出结束后终特,不过如果有朋友来不及的话可以到了场地门口和我说我平特哦。", [None, None, "终", ""]), ("甲团特典会开始啦!\n特典时间:21:15 甲团的微博视频", [None, 1275, "", ""]), ("特典会开始啦——💜21:20 北京·某某俱乐部", [None, 1280, "", ""]),
                           ("特典会将于21:15开始", [1275, None, "", ""]), ("今日甲团特典会开始啦~\n特典时间:19:45-21:15【平行特典】", [1185, 1275, "平", ""])):  # 已经开始了，还没到的那个钟点是结束
            self.assertEqual([x[:4] for x in stands(_group_only(text, CREW), AT, ["甲团Alpha"]).get("2026-12-25", [])], [want], text)
        self.assertEqual(_group_only("今日莫莫特典会开始啦~\n特典时间:19:45-21:15【平行特典】\n特典地点:平特D区", CREW), "")  # 今天只有她一个人在
        for text in ("甲团 平特在这里哦", "特典在这里哦(请看图)", "平特在如图位置,马上开始", "明天平特在某某剧场门口哦"):
            self.assertEqual(stands(text, AT, ["甲团Alpha"]), {}, text)

    def test_unwell_after_the_stage(self):
        """「@莫莫_甲团 今日演出后突发身体不适,经评估无法坚持参与后续的特典环节」：上了台，没有特典。演出也来不了的是缺席；写着别的日子的、说整个团的不算。"""
        for text, want in (("🛜成员@莫莫Momo-甲团Alpha 今日演出后突发身体不适,经评估无法坚持参与后续的特典环节,造成不便深感抱歉。\n甲团Alpha", ["1"]), ("成员@莫莫Momo_甲团Alpha 因身体不适无法坚持特典,将缺席特典会,请各位粉丝知悉", ["1"]),
                           ("成员莫莫身体不适,无法参与今日特典", ["1"]), ("由于成员琉璃身体不适,无法参与今日特典", ["2"]), ("因特殊原因,莫莫、琉璃身体不适,无法参加今日特典会", ["1", "2"]), ("因特殊原因,莫莫、琉璃不参加今日特典会,留切请联系客服", ["1", "2"]),
                           ("成员莫莫因身体不适,今日特典缺席", ["1"])):
            got = seats(text, AT, CREW, ["甲团Alpha"])["2026-12-25"]
            self.assertEqual((got.get("else"), got.get("away")), (dict.fromkeys(want, ""), None), text)
        for text in ("成员莫莫因身体不适,无法参与今日演出及特典", "成员莫莫今日因身体不适无法出席演出,也无法参与特典"):
            got = seats(text, AT, CREW, ["甲团Alpha"])["2026-12-25"]
            self.assertEqual((got.get("else"), got.get("away")), (None, ["1"]), text)
        for text in ("甲团今日因场地原因无法进行特典", "成员莫莫因学校安排,10月7日不参加特典", "成员莫莫由于期末原因无法出席特典会。", "成员莫莫因个人规划,无法参与后续活动,将于近期毕业"):
            self.assertEqual(seats(text, AT, CREW, ["甲团Alpha"]), {}, text)

    def test_some_of_us_only_the_first_part(self):
        """「特典时间:因成员行程原因莫莫、琉璃仅参与平特14:00-16:00(场外卡座区域)」：钟点和地方是整个团的平特；另一位去了别的团的摊位。"""
        head = "12月26日\n-出席成員:全員\n-衣裝:打歌服\n-演出时间:13:00-13:15\n"
        crew = [*CREW[:3]]
        text = head + "-特典时间:因成員行程原因莫莫、ruri僅參與平特14:00-16:00(場外卡座區域)\n云羽將在乙團BETA攤位參與終特\n\n微博正文: 网页链接"
        self.assertEqual(stands(text, AT, ["甲团Alpha"])["2026-12-26"], [[840, 960, "平", "場外卡座區域", 780]])
        got = seats(text, AT, crew, ["甲团Alpha"])["2026-12-26"]
        self.assertEqual((bool(got.get("all")), got.get("plus"), got["else"]), (True, None, {"1": "~平特", "2": "~平特", "3": "乙團BETA"}))
        for say, want in (("本场琉璃跟随乙团演出。琉璃的特典也将在乙团摊位进行", {"2": "乙团"}), ("云羽将在二楼摊位参与终特", None), ("莫莫将在本团摊位参与终特", None), ("琉璃将在新歌4楼摊位进行签售", None)):
            self.assertEqual(seats(f"{head}-特典时间:平特14:00-16:00\n{say}", AT, crew, ["甲团Alpha"])["2026-12-26"].get("else"), want, say)

    def test_away_here_and_meeting_with_the_other_team(self):
        """「*莫莫仅参与「乙团」特典会」上面后来添了一行「缺席成员:@莫莫」：这一天她不跟自己团上台；没添的那天照旧。"""
        a, b = dt.date.fromisoformat(self.day), dt.date.fromisoformat(self.day) + dt.timedelta(days=1)
        text = f"●{a.month}月{a.day}日 某某Land\n地点:广州·某某厅\n%s*莫莫仅参与「乙团」特典会\n\n●{b.month}月{b.day}日 某某Fes\n地点:广州·某某馆\n*莫莫仅参与「乙团」特典会"
        for t, h in ((text % "", 30), (text % "缺席成员:@莫莫Momo_甲团Alpha\n", 2)):
            self.cast.hear(self.post(t, at=now() - dt.timedelta(hours=h), url="https://weibo.com/7/Ta"))
        got, crew = self.cast._load("seat:7"), self.cast.crew("7")
        first, second = (finish(got[d.isoformat()], crew, set()) for d in (a, b))
        self.assertEqual((first.get("x"), first.get("o")), (["1"], None)); self.assertEqual((second.get("x"), second.get("o")), (None, {"1": "乙团"}))

    def test_the_list_is_read_again_after_a_notice(self):
        """行程帖后来又改过；中间先听到了一条「莫莫那天来不了」的公告：行程帖照样再听，来不了的人照旧划掉。"""
        a, b = dt.date.fromisoformat(self.day), dt.date.fromisoformat(self.day) + dt.timedelta(days=1)
        text = f"{a.month}月{a.day}日 某某Land\n地点:广州·某某厅\n出席成员:莫莫 琉璃 云羽\n服装:%s\n\n{b.month}月{b.day}日 某某Fes\n地点:广州·某某馆\n出席成员:%s\n服装:公式服"
        hear = lambda t, h, url: self.cast.hear(self.post(t, at=now() - dt.timedelta(hours=h), url=f"https://weibo.com/7/{url}"))
        hear(text % ("公式服", "莫莫 琉璃"), 30, "Ta")
        hear(f"【公告】莫莫因身体原因无法出席{a.month}月{a.day}日的演出", 10, "Tb")
        hear(text % ("女仆装", "琉璃 云羽"), 20, "Ta")
        got, crew = self.cast._load("seat:7"), self.cast.crew("7")
        first, second = (finish(got[d.isoformat()], crew, set()) for d in (a, b))
        self.assertEqual((first["h"], first["x"], first["w"]), (["2", "3"], ["1"], "女仆装")); self.assertEqual(second["h"], ["2", "3"])
        hear(text % ("公式服", "莫莫 琉璃"), 30, "Ta")  # 搜索里又搜到旧的那一版
        self.assertEqual(self.cast._load("seat:7"), got)

    def test_only_one_part_in_a_note_of_her_birthday(self):
        """生日场另发一条特典说明「0102莫莫生日SP…」「1、莫莫仅终特,约20:50开始,…限定券…」：日期连着写，「仅终特」前面没有「参加」。"""
        note = "🐈 0102莫莫生日SP限定活动|特典说明 🐈\n【特典说明】\n1、莫莫仅终特,约20:50开始,服装为生日服,生日限定券参与积分和买十送一日常活动;\n2、特典会前2小时单轮限券5张,2小时后开始整理队列"
        self.assertEqual(seats(note, AT, CREW, ["甲团Alpha"]), {"2027-01-02": {**seats("1.2\n莫莫仅参加终特", AT, CREW, ["甲团Alpha"])["2027-01-02"]}})
        self.assertEqual(stands(note.replace("0102", "1.2 "), AT, ["甲团Alpha"]), {"2027-01-02": [[1250, None, "终", "", None]]})
        got = seats("1.2\n出席:全员\n特典时间:平特+终特(成员琉璃仅平特)", AT, CREW, ["甲团Alpha"])["2027-01-02"]
        self.assertEqual(got["else"], {"2": "~平特"})
        self.assertNotIn("else", seats("1.2\n出席成员:全员\n甲团Alpha特典仅平特 16:00-18:00", AT, CREW, ["甲团Alpha"])["2027-01-02"])

    def test_the_place_and_the_hours_changed_rows(self):
        """「特典时间:某某7F大舞台附近」「特典地点:15:30-17:0+终特」：两行写反了，零也少打了一个。「特典时间:演出后」不是地方，不换。"""
        d = dt.date.fromisoformat(self.day); said = f"{d.month}.{d.day}\n演出时间:14:40-15:00\n特典时间:%s\n特典地点:%s\n出席成员:❤️💙"
        got = lambda *x: [r[:4] for r in stands(said % x, dt.datetime.combine(d - dt.timedelta(days=1), dt.time(20)), ["甲团Alpha"])[d.isoformat()]]
        want = got("15:30-17:00+终特", "某某红7F大舞台附近"); self.assertEqual(want, [[930, 1020, "", "某某红7F大舞台附近"], [None, None, "终", "某某红7F大舞台附近"]])
        self.assertEqual(got("某某红7F大舞台附近", "15:30-17:0+终特"), want)
        self.assertEqual(_unnumbered("特典时间:演出后\n特典地点:15:30-17:00"), "特典时间:演出后\n特典地点:15:30-17:00")
        self.assertEqual(_unnumbered("特典时间:16:00-18:0 ...全文"), "特典时间:16:00-18:0 ...全文")
