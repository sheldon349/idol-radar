import datetime as dt
import json
import unittest
from pathlib import Path
from unittest import mock

from radar import sources
from radar.store import Store, now
from radar.who import Homes, member, pick, star


def user(uid, name, bio="", fans="2000", why=""):
    return {"uid": str(uid), "name": name, "fans": fans, "why": why, "bio": bio}


class Pick(unittest.TestCase):
    def test_the_groups_own_account(self):
        crowd = [user(1, "陽花Ruru-ReHeart", why="ReHeart偶像团体成员", fans="9818"), user(2, "ReHeart_Official", why="ReHeart偶像团体"), user(3, "PureHeart丶3")]
        self.assertEqual(pick("ReHeart", crowd), "2")
        self.assertEqual(pick("Kawa!!um", [user(4, "Kawaiium_Official", "电子王道偶像团体")]), "4")
        self.assertEqual(pick("SORAYUME", [user(5, "空夢SORAYUME", why="SORAYUME少女偶像团体")]), "5")
        self.assertEqual(pick("StarXross", [user(6, "申夜Shinya_StarXross", why="偶像团体StarXross成员"), user(7, "StarX_Official", why="偶像团体StarXross")]), "7")
        self.assertEqual(pick("心率研究所", [user(8, "橹穆_心率研究所", "@心率研究所DOKISPEED", "77.6万", "娱乐博主"), user(9, "心率研究所DOKISPEED", why="偶像团体心率研究所DOKISPEED")]), "9")
        self.assertEqual(pick("青隙透过", [user(10, "青隙透過_official", why="AzureRift偶像团体")]), "10")
        self.assertEqual(pick("NinjaBlade", [user(14, "NinjaBlade", "独立音乐厂牌创始人。独立音乐人。", "3.2万"), user(15, "绯音_NinjaBlade", why="忍者刀NINJABLADE 偶像团体成员"), user(16, "時雨_NinjaBlade", why="忍者刀NINJABLADE 偶像团体成员"),
                                             user(17, "忍者刀NinjaBlade_Official", "天津偶像团体「忍者刀(NinjaBlade)」", "3906", "天津偶像团体 忍者刀NINJABLADE")]), "17")  # 同名的音乐厂牌粉丝再多也不是她们
        self.assertEqual(pick("冽序RASiN", [user(11, "二丿Nino_冽序RASiN"), user(13, "冽序RASiN_", "合作请私信", "850")]), "13")

    def test_members_carry_the_groups_name(self):
        crew = [user(i, f"{n}_INORA") for i, n in enumerate(("黑桃Momo", "小雅同学", "知知Yuki"), 1)]
        own = user(9, "INORA_Official", "以自我为光", "706")
        self.assertEqual(pick("INORA", [*crew, user(5, "INORAN_OFFICIAL", why="日本歌手"), own]), "9")
        self.assertIsNone(pick("INORA", [crew[0], own]))

    def test_birthday_star(self):
        for n, who in (("小夜生日SP", "小夜"), ("初雪:小雪生诞SP", "小雪"), ("单曲Kioku SP", "单曲Kioku"), ("杨宇歆生日SP part1", "杨宇歆"), ("响生日sp上", "响"), ("STARNIGHT", ""), ("甲团", "")):
            self.assertEqual(star(n), who, n)
        teams = ["呢喃fuwari", "EyesOnly", "无尽夏SUMMERL∞P", "AzureRift青隙透过", "iceSoda"]
        self.assertEqual(member("小雪", teams, [user(1, "小雪Yukari-ReHeart", why="ReHeart偶像团体成员"), user(2, "小雪-呢喃fuwari", why="某社旗下女子偶像团体呢喃fuwari成员"), user(3, "小雪", fans="99万")]), "2")
        self.assertEqual(member("响", teams, [user(1, "零響Hibiki_SAKASAMA", why="SAKASAMA偶像团体成员"), user(2, "响HIBIKI_备战0101生诞版", why="EysOnly偶像团体成员")]), "2")
        self.assertEqual(member("沐奇", teams, [user(1, "沐奇亲子游泳"), user(2, "沐奇Mokuki_无尽夏SUMMERLOOP")]), "2")
        self.assertIsNone(member("砂奈", teams, [user(1, "砂奈子-iceSoda"), user(2, "砂奈-别的团"), user(3, "iceSoda_Official")]))
        self.assertIsNone(member("砂奈", teams, [user(1, "砂奈-iceSoda"), user(2, "砂奈Nana-iceSoda")]))  # 分不清是哪个

    def test_strangers_with_the_same_name(self):
        self.assertIsNone(pick("GLACIER", [user(1, "glacier", "软件作者", "2.9万"), user(2, "Glacier李")]))
        self.assertIsNone(pick("今日晴", [user(1, "今日晴", fans="8"), user(2, "盐盐Shio_今日晴", why="偶像团体今日晴成员")]))
        self.assertIsNone(pick("SIRIUS", [user(1, "sirius", fans="559"), user(2, "糖纸-SIRIUS", why="SIRIUS偶像团体成员"), user(3, "苋苋-SIRIUS", why="SIRIUS偶像团体成员")]))
        self.assertIsNone(pick("星華魔法hanabana", [user(1, "小雨Serena_星華魔法hanabana", "星華魔法hanabana地下偶像团体的研修生")]))
        self.assertIsNone(pick("Zero", [user(1, "ZERO-G男团", why="中国大型男子偶像团体ZERO-G"), user(2, "zero", fans="6")]))
        self.assertIsNone(pick("yabai", [user(1, "yabai", "无痛搔痒", "314"), user(2, "桜月_yabai", "动漫博主")]))
        self.assertIsNone(pick("星", [user(1, "星_Official", why="偶像团体")]))


class Find(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        blank = {k: [] for k in ("prices", "tags")} | {k: None for k in ("day", "venue", "start", "open", "end")}
        for i, (d, names) in enumerate((((now() + dt.timedelta(days=9)), ["远期团"]), ((now() + dt.timedelta(days=1)), ["甲团", "Nova (仅1.2日)", "合影", "已知团"]))):
            self.store.upsert({**blank, "title": f"第{i}场", "date": f"{d:%Y-%m-%d}", "city": "广州", "lineup": names}, {"kind": "主催", "author": "某主催", "url": f"u{i}"})
        self.homes = Homes(self.store, [{"name": "已知团_Official", "uid": "77", "role": "团体"}], Path("没有这个文件"))

    def test_letters_with_marks(self):
        """海报上写「Thé Alpha」，账号名里只能写「The Alpha」。"""
        self.homes.known["thealpha"] = "88"
        self.assertEqual([self.homes.of(n) for n in ("Thé Alpha", "The Alpha", "Thé Beta", "ガンバ")], ["88", "88", None, None])

    def test_soon_shows_first_and_known_ones_are_done(self):
        self.assertEqual(list(self.homes.want().values()), ["甲团", "Nova", "远期团"])
        self.assertEqual((self.homes.of("已知团"), self.homes.of("甲团")), ("77", None))
        self.assertEqual(self.homes.of("已知团_Official"), "77")

    def test_one_of_several_groups_of_a_house(self):
        self.homes.known.update({"一骑当千alpha": "11", "一骑当千bravo": "12", "虚影shadow": "13"})
        self.assertEqual([self.homes.of(n) for n in ("Alpha", "Bra vo", "Shadow")], ["11", "12", None])

    def test_a_show_the_group_posted_itself(self):
        day = f"{now() + dt.timedelta(days=3):%Y-%m-%d}"
        blank = {k: [] for k in ("prices", "tags")} | {k: None for k in ("day", "venue", "start", "open", "end")}
        for i, (names, who) in enumerate(((["丙团"], "丙团_official"), (["mochi_x"], "Mochi_x"), (["丁团"], "某粉丝"))):
            self.store.upsert({**blank, "title": f"自家{i}", "date": day, "city": "上海", "lineup": names}, {"kind": "团体", "author": who, "url": f"https://weibo.com/9{i}/Abc{i}"})
        self.homes.want()
        self.assertEqual([self.homes.of(n) for n in ("丙团", "mochi_x", "丁团")], ["90", "91", None])

    def test_a_lineup_made_of_mentions(self):
        """阵容写成「@麻啾_甲 @乙团」：账号名没带「官方」也认；别的帖子里随口 @ 的不算。"""
        p = {"author": "某主催", "uid": "9", "url": "u1", "mentions": ["甲团", "-Nova-", "某成员-Nova", "远期团"]}
        self.homes.tagged({**p, "url": "别的"})
        self.assertEqual([self.homes._note(k) for k in ("甲团", "nova")], [{}, {}])
        self.homes.tagged(p)
        self.assertEqual([self.homes._note(k) for k in ("甲团", "nova", "远期团")], [{"as": "甲团"}, {"as": "-Nova-"}, {}])

    def test_the_account_right_after_the_name(self):
        """排期里一行一个「团名@账号」：主催写明了哪个号是这个团的。「@莫莫_甲团」是团员。"""
        from radar.who import paired
        for name, a, want in (("甲团Alpha", "Alpha甲团", True), ("小夜猫(初披露)", "橘猫小夜猫", True), ("甲团fluffy", "甲团Flu_ffy", True), ("甲团Alpha", "莫莫_甲团Alpha", False), ("甲团", "乙团", False)):
            with self.subTest(a):
                self.assertEqual(paired(name, a), want)
        text = "14:00-14:20 甲团(初披露)@大甲团\n14:20-14:35 Nova@Nova_Star \n14:35-14:55 远期团Alpha@Alpha远期团\n14:55-15:15 别的@别的"
        self.homes.tagged({"author": "某主催", "uid": "9", "url": "u1", "text": text, "mentions": ["大甲团", "Nova_Star", "Alpha远期团", "别的"]})
        self.assertEqual([self.homes._note(k) for k in ("甲团", "nova")], [{}, {}])  # 两个字的名字、带下划线的，拿不准
        self.homes.tagged({"author": "某主催", "uid": "9", "url": "u0", "text": text.replace("远期团Alpha@", "远期团@"), "mentions": ["大甲团", "Nova_Star", "Alpha远期团", "别的"]})
        self.assertEqual(self.homes._note("远期团"), {"as": "Alpha远期团"})

    def test_a_passing_post_is_enough(self):
        self.homes.learn({"author": "甲团_Official", "uid": "5", "bio": "地下偶像团体", "mentions": ["Nova_Official", "某成员-Nova"]})
        self.assertEqual(self.homes.of("甲团"), "5")
        self.assertEqual([self.homes.want()[k] for k in self.homes.due()], ["Nova", "远期团"])
        wb = mock.Mock()
        wb.resolve.return_value = "6"
        self.assertEqual(self.homes.seek(wb, self.homes.due()[0]), 1)
        wb.resolve.assert_called_once_with("Nova_Official")
        wb.users.assert_not_called()
        self.assertEqual(self.homes.of("Nova (仅1.2日)"), "6")

    def test_search_then_guess_then_rest(self):
        wb = mock.Mock()
        wb.users.return_value, wb.resolve.return_value = [], "8"
        wb.profile.return_value = user(8, "甲团_official", "北京地下偶像团体")
        k = self.homes.due()[0]
        self.assertEqual((self.homes.seek(wb, k), self.homes.of("甲团")), (1, "8"))
        wb.profile.return_value = user(9, "NOVA_official", "想要幸福", "6")
        k = self.homes.due()[0]
        self.assertEqual((self.homes.seek(wb, k), self.homes.of("Nova")), (0, None))
        self.assertNotIn(k, self.homes.due())  # 半个月后再找

    def test_a_namesake_who_never_plays_is_not_the_home(self):
        self.store.patch(self.store.events()[0]["id"], lineup=["花丸hanamaru"])
        wb = mock.Mock()
        wb.users.return_value, wb.resolve.return_value, wb.profile.return_value = [user(6, "花丸hanamaru", "动漫宅", "184")], None, user(6, "")
        wb.timeline.return_value = [{"text": "抽奖送签名照"}]
        k = self.homes.due()[0]
        self.assertEqual((self.homes.seek(wb, k), self.homes.of("花丸hanamaru")), (0, None))
        wb.timeline.return_value = [{"text": "明天的特典会见"}]
        self.homes.known.pop("花丸hanamaru", None)
        self.assertEqual((self.homes.seek(wb, k), self.homes.of("花丸hanamaru")), (1, "6"))
        self.homes.known["花丸hanamaru"] = "-6"  # 名单里写明不是她
        self.assertIsNone(self.homes.of("花丸hanamaru"))
        self.homes.lack = None
        self.assertIn(k, self.homes.due())
        self.assertEqual((self.homes.seek(wb, k), k in self.homes.due()), (0, False))  # 找到的还是那个，过半个月再找

    def test_birthday_star_belongs_to_one_show(self):
        eid = self.store.events()[0]["id"]
        self.store.patch(eid, lineup=["甲团", "小夜生日SP"])
        k = f"小夜生日sp@{eid}"
        self.assertNotIn("小夜生日sp", self.homes.want())
        self.assertEqual(self.homes.stars, {k: ("小夜", ["甲团"])})
        self.assertIn(k, self.homes.due())
        wb = mock.Mock()
        wb.users.return_value = [user(4, "小夜Yoru-甲团"), user(5, "小夜-乙团")]
        self.assertEqual((self.homes.seek(wb, k), self.homes.hers("小夜生日SP", eid), self.homes.hers("小夜生日SP", eid + 1)), (1, "4", None))
        self.assertNotIn(k, self.homes.due())

    def test_the_star_from_the_rosters_of_the_same_show(self):
        """寿星先在同场各团的成员名单里找；同一条帖子里那天还有别的场，那几个团也算。同场的团变了，再找一次。"""
        e = self.store.events()[0]
        k, url, wb = f"小夜生日sp@{e['id']}", "https://weibo.com/3/Same", mock.Mock()
        src = [{"author": "某主催", "kind": "主催", "url": url}]
        self.store.patch(e["id"], lineup=["甲团", "小夜生日SP"], sources=src)
        self.homes.want()
        self.homes.peers, wb.users.return_value = lambda who, teams: "9" if "丁团" in teams else None, []
        self.assertEqual((self.homes.seek(wb, k), k in self.homes.due()), (0, False))
        self.store.upsert({**e, "title": "另一场拼盘", "venue": "别的场地", "lineup": ["丁团", "戊团"], "start": "20:00"}, src[0])
        self.homes.lack = None
        self.assertIn(k, self.homes.due())
        self.assertEqual(self.homes.stars[k], ("小夜", ["甲团", "丁团", "戊团"]))
        self.assertEqual((self.homes.seek(wb, k), self.homes.hers("小夜生日SP", e["id"])), (1, "9"))

    def test_the_star_performs_alone(self):
        """阵容里写「甲甲Alpha」，时间表上写「甲甲生日SP」：她一个人演出，主页就是阵容里的那个；名字只对上一半的不算。"""
        eid = self.store.events()[0]["id"]; self.homes.known["小夜alpha"] = self.homes.known["小夜曲"] = "8"
        for team, want in (("小夜Alpha", "8"), ("小夜曲", None)):
            self.store.patch(eid, lineup=["甲团", team, "小夜生日SP"]); self.store.drop_meta([f"who:小夜生日sp@{eid}"]); self.homes.lack = None; self.homes.want()
            self.assertEqual((self.homes.hers("小夜生日SP", eid), bool(self.homes.stars)), (want, not want))

    def test_a_mention_names_the_star(self):
        eid = self.store.events()[0]["id"]
        self.store.patch(eid, lineup=["甲团", "小夜生日SP"])
        self.homes.want()
        self.homes.learn({"author": "某主催", "uid": "3", "mentions": ["小夜Yoru-甲团", "某成员-Nova"]})
        k = self.homes.due()[0]
        wb = mock.Mock()
        wb.resolve.return_value = "4"
        self.assertEqual((self.homes.seek(wb, k), self.homes.hers("小夜生日SP", eid)), (1, "4"))
        wb.resolve.assert_called_once_with("小夜Yoru-甲团")

    def test_users_from_a_search_page(self):
        wb = sources.Weibo("")
        page = {"cards": [{"card_group": [{"card_type": 10, "user": {"id": 7057598265, "screen_name": "ReHeart_Official", "followers_count": "2081", "verified_reason": "ReHeart偶像团体", "gender": "f", "avatar_hd": "https://wx1.sinaimg.cn/orj480/008yIF1Dly8igpluife8hj30ku0kugn4.jpg"}}, {"card_type": 42}]}]}
        with mock.patch.object(wb, "_json", return_value=page):
            self.assertEqual(wb.users("ReHeart"), [{**user("7057598265", "ReHeart_Official", fans="2081", why="ReHeart偶像团体"), "sex": "f", "face": "008yIF1Dly8igpluife8hj30ku0kugn4"}])

    def test_the_book_is_well_formed(self):
        book = json.loads(Path(sources.__file__).with_name("homes.json").read_text("utf-8"))
        self.assertTrue(len(book) > 300 and all(u.lstrip("-").isdigit() and k for k, u in book.items()))
        self.assertEqual([Homes(Store(":memory:")).of(n) for n in ("NERUNERU", "Y-sonva", "波子汽水")], [None, "4039352242", "7446728986"])


if __name__ == "__main__":
    unittest.main()
