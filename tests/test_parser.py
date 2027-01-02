import datetime as dt
import json
import re
import unittest
from unittest import mock

from radar import parser
from radar.parser import (beside, days_off, big_news, clean_group, feasts, hosted, is_free, own_bill, fairs, fete, feted, clean_title, clean_venue, extract_links, find_cam, find_city, find_event_dates, find_guests, find_lineup, find_prices, find_rows, find_sale_time, find_status, find_table, find_times, find_venue, html_to_text, idol_score, is_hers, is_organizer_bio, is_other, is_overground, norm_name, normalize, parse_approval, parse_plan, parse_post, parse_roundup, relight, same_event, split_names, ticket_hint, ticket_links, stage_at, trips, find_title, find_shop, hall_name, venue_city)

POSTED = dt.datetime(2026, 12, 23, 5, 37)

# 用户截图里的真实微博（截图底部被遮住的部分没有写进来）
NEMULESS = """【Nemuless IDOL World~暮れ明けDay&Night~】

✨岁末 & 初日✨
@眠梦莉丝IDOLworks @MOMENTIA @七韵IdolProductions
邀您共同迎接崭新的一年🎊

・・・┈┈┈┈༚༅༚˳.୨୧.˳༚༅༚┈┈┈・・・

𝗗𝗔𝗬𝟭参演团体
KiraNeko / Cascade / 青苔法則 / Moriri & Ruma & Tako / StarFairy / 胧月 / ReHeart / 山海誓约 / G-FO4CE / SIRIUS / Rêver / Seafoam / Meltic / 银烁花火 / 弥漫星雲 / StarHoney / 空色軌跡 / 午前4時 / Kawa!!um / Re:Comi! / ReaLume / 恋音契约

📅2026.12.31
OPEN 15:45 | START 16:00

🎫预售票：98元 | 🎫现场票：108元
🎫VIP票：368元
包含*两轮优先入场*10倍指名权*VIP限定T恤

另外！"""

NOW = dt.datetime(2026, 12, 20, 12, 0)


AT = dt.datetime(2026, 12, 10, 12, 0)


def host(text, at=AT, **kw):
    """主催自己发的。"""
    return parse_post(text, at, keep_schedule=True, own=True, **kw)


def team(text, at=AT, **kw):
    """团体自己发的。"""
    return parse_post(text, at, own=True, **kw)


def col(events, *keys):
    return [tuple(e[k] for k in keys) if len(keys) > 1 else e[keys[0]] for e in events]


class RealPost(unittest.TestCase):
    def setUp(self):
        self.events = parse_post(NEMULESS, POSTED)

    def test_a_drink_is_not_a_price(self):
        self.assertEqual(find_prices("🎫现场1D(28R)入场 凭手环无限续杯"), [])
        self.assertEqual([p["price"] for p in find_prices("预售票68 现场票:88 VIP 188r")], [68, 88, 188])

    def test_labels_on_their_own_line(self):
        text = ("🎄『Dramatic 圣诞 OFF会』活动情报解禁!\n🎀 参与团体\n@Angelic_Official \n@Faelune_official \n📅 活动时间\n2026.12.26(SAT)18:00–19:30\n\n"
                "📍 活动地点\n广州市海珠区南洲路154号侨建大厦1楼\n\n🎫 活动门票\n98元/人\n⏰ 预售时间\n2026.12.18(FRI)19:00")
        e, = parse_post(text, dt.datetime(2026, 12, 17, 20, 0))
        self.assertEqual((e["date"], e["start"], e["venue"], e["city"]), ("2026-12-26", "18:00", "广州市海珠区南洲路154号侨建大厦1楼", "广州"))

    def test_each_day_in_one_post_keeps_its_own_show(self):
        text = ("【追加公演‼️三场无料入场‼️】\n12月23日 碎夜瑠璃 x 惑星VORTEX Winter Twoman Live\n📍新世界树剧场\nopen 19:00 start 19:30\n"
                "12月24日 惑星VORTEX ~Winter Special~Oneman Live\n📍聚一场8号馆\nopen 19:30 start 20:00\n2027年1月24日 凉時Uri生诞祭&Rever BANDSET敬請期待")
        a, b, c = parse_post(text, dt.datetime(2026, 12, 21, 19, 0))
        self.assertEqual((a["title"], a["start"], a["venue"]), ("碎夜瑠璃 x 惑星VORTEX Winter Twoman Live", "19:30", "新世界树剧场"))
        self.assertEqual((b["title"], b["start"], b["venue"]), ("惑星VORTEX ~Winter Special~Oneman Live", "20:00", "聚一场8号馆"))
        self.assertEqual((c["title"], c["date"], c["open"], c["start"]), ("凉時Uri生诞祭&Rever BANDSET", "2027-01-24", None, None))

    def test_dates_of_sales_are_not_shows(self):
        text = "某某 Live 36.0\n📆2026.12.27(日)14:30\n演出时间:15:00~17:00\n地点:NEO LIVE\n上架时间:2026.12.24 19:30\n下架时间:2026.12.27 00:00"
        self.assertEqual([(e["date"], e["start"]) for e in parse_post(text, dt.datetime(2026, 12, 24, 12, 0), keep_schedule=True)], [("2026-12-27", "15:00")])

    def test_small_details(self):
        self.assertEqual([p["price"] for p in find_prices("一般:9.9\nA票:68(含优先入场)\nVIP票:388(团体5寸拍立得)")], [9.9, 68, 388])
        self.assertEqual(find_prices("预售12.22 20:00 开始"), [])
        self.assertEqual([clean_venue(v) for v in ("新世界树剧场❗️", "Address: 某路1号", "待通知", "•音乐唐人馆", "广州 •音乐唐人馆")], ["新世界树剧场", "某路1号", None, "音乐唐人馆", "广州·音乐唐人馆"])
        self.assertEqual(find_city("山西省晋中市榆次区龙湖大街998号"), "晋中")
        self.assertEqual(split_names("TENKI-official (成都)\n初雪:小雪生诞SP\n━━━━\n交通:地铁1号线\nRe:IDOL"), ["TENKI", "初雪", "Re:IDOL"])
        self.assertEqual([clean_title(t) for t in ("🔥 重磅官宣|@ JAM上海 新年开演!", "GLORY Vol.55-@某某 生日SP", "[MUREBOSHI vol.18]")], ["JAM上海 新年开演!", "GLORY Vol.55", "MUREBOSHI vol.18"])
        e, = parse_post("心动信号Vol.01\n活动时间:12.26\n预售票:58¥\n检票:12:50\nstart:1:00", dt.datetime(2026, 12, 14, 18, 0))
        self.assertEqual(e["start"], "13:00")

    def test_sale_time_as_organizers_write_it(self):
        ref = dt.datetime(2026, 12, 14, 18, 0)
        for text, want in (("预售时间2026.12.24 20:00", "2026-12-24T20:00"), ("16号 18:00 开售", "2026-12-16T18:00"), ("开票时间:\n12.23 20:00", "2026-12-23T20:00"),
                           ("普通票⏰开售:12. 22 20:00", "2026-12-22T20:00"), ("摄影票开售时间:12月25日晚21:00", None)):
            self.assertEqual(find_sale_time(text, ref), want, text)

    def test_new_year(self):
        """1 月初看到的 12/31 是刚过去的那天，12 月看到的 1/2 是明年。"""
        row = "<br />".join(f"{x} <a href='https://weibo.com/1/a{i}'>网页链接</a>" for i, x in enumerate(("12/31 广州 Nemuless IDOL World Day1", "1/1 广州 新春公演", "1/2 广州 Kuria Session", "1/3 上海 冬日公演", "1/4 北京 月见MOTO")))
        for ref, want in ((dt.date(2027, 1, 1), ["2026-12-31", *(f"2027-01-0{n}" for n in range(1, 5))]), (dt.date(2026, 12, 25), ["2026-12-31", *(f"2027-01-0{n}" for n in range(1, 5))])):
            self.assertEqual([e["date"] for e in parse_roundup(row, ref)], want)
        text = "【冬日公演】\n12月31日\n地点:广州MAO\nOPEN 18:00 START 18:30\n预售票:58元"
        self.assertEqual([e["date"] for e in parse_post(text, dt.datetime(2027, 1, 1, 9))], ["2026-12-31"])

    def test_time_before_label(self):
        for text, want in (("18:30开场 19:00开演", ("18:30", "19:00")), ("12:30 OPEN / 13:00 START", ("12:30", "13:00")), ("Open Time11:30\nStart Time12:00", ("11:30", "12:00")),
                           ("10:35(入场) / 10:45(开场)", ("10:35", "10:45")), ("演出时间:16:10-16:30", (None, None)),
                           ("入场时间:12:15—12:30\n演出时段:12:30—15:10", ("12:15", "12:30"))):
            self.assertEqual(find_times(text), want, text)

    def test_two_days_in_one_line(self):
        base = "【冬日公演 LIVE】\n📅{}\n地点:广州MAO\nOPEN 18:00 START 18:30\n预售票:58元"
        for d in ("2027.1.9-1.10", "2027年1月9日&1月10日", "2027.1.9-10"):
            self.assertEqual([e["date"] for e in parse_post(base.format(d), NOW)], ["2027-01-09", "2027-01-10"], d)

    def test_ticket_notes_are_not_status(self):
        for text, want in (("如遇不可抗力演出取消,将全额退款", None), ("VIP票:188(已售罄)", None), ("本次公演因故取消", "cancelled"), ("两天演出均取消", "cancelled"), ("「秋分之夜」因故取消", "cancelled"), ("甲星因故取消出演", None)):
            self.assertEqual(find_status(text), want, text)

    def test_draw_dates_are_not_shows(self):
        text = "【冬日公演 LIVE】\n2027年1月9日\n地点:广州MAO\nOPEN 18:00 START 18:30\n预售票:58元\n转发抽2位送门票,12月29日公布"
        self.assertEqual([e["date"] for e in parse_post(text, NOW)], ["2027-01-09"])

    def test_lineup_and_venue_without_labels(self):
        base = "【冬日公演 LIVE】\n2027年1月9日\n{}\nOPEN 18:00 START 18:30\n普通票 50元"
        for text, venue, names in (("🚏SD LiveHouse 南馆\n午前4时/Meltic/SeaFoam/恋音契约/G-FO4CE", "SD LiveHouse 南馆", 5),
                                   ("🎊派对地点🎊\n🍎We Show Live 🍎\n派对嘉宾\n暗夜MainSO 美月星华 Mistake\n风铃祈愿 GLACIER 终焉蓝星", "We Show Live", 6),
                                   ("📍 Address: 广州MAO\n👥 Group: FILMi!,天枢Polaris,Mirast", "广州MAO", 3),
                                   ("📌:广州MAO\n@Kuria_Official × 梅花五 × @透明教室与平行女孩", "广州MAO", 3)):
            e, = parse_post(base.format(text), NOW)
            self.assertEqual((e["venue"], len(e["lineup"])), (venue, names), e["lineup"])

    def test_price_tiers_and_doors(self):
        text = ("AuNova Festival Vol 03上海\n▸ 时间|2026.12.25周五\n▸ 进场 15:30 开场 16:00\n▸ 场地|上海 MAO Livehouse\n"
                "▸ 票务|全通通票:预售88 / 全价 108\n VIP权益预售 128 / 全价 208\n SVIP1权益 288/ SVIP2权益666")
        e, = parse_post(text, dt.datetime(2026, 12, 24, 20, 0))
        self.assertEqual((e["open"], e["start"], [p["price"] for p in e["prices"]]), ("15:30", "16:00", [88, 108, 128, 208, 288, 666]))

    def test_basic(self):
        self.assertEqual(len(self.events), 1)
        e = self.events[0]
        self.assertEqual(e["title"], "Nemuless IDOL World~暮れ明けDay&Night~")
        self.assertEqual((e["day"], e["date"], e["open"], e["start"]), ("DAY1", "2026-12-31", "15:45", "16:00"))
        self.assertIsNone(e["city"])  # 发布于上海，实际在广州：没写就不猜

    def test_the_line_under_the_title(self):
        """演出名正下方单独一行「🎂莫莫Momo生诞祭🎂」「🐴年封箱🧨」，接在名称后面；隔着一行花边字也算。"""
        name = lambda t: parse_post(t + "\n⏰2027年1月23日\n📍郑州某某剧场\n出演:甲团、乙团", dt.datetime(2026, 12, 30, 18), own=True)[0]["title"]
        self.assertEqual(name("○某某✘闪耀vol.4○\n\n✧ 夢の続きは ここから ✧\n 🎂莫莫Momo生诞祭🎂"), "某某✘闪耀vol.4 莫莫Momo生诞祭")
        self.assertEqual(name("○某某✘闪耀vol.5○\n 🐴年封箱🧨"), "某某✘闪耀vol.5 马年封箱")
        self.assertEqual(name("○某某✘闪耀vol.6○\n封箱以后见"), "某某✘闪耀vol.6")
        self.assertEqual(name("○某某✘闪耀vol.7 莫莫Momo生诞祭○\n🎂莫莫Momo生诞祭🎂"), "某某✘闪耀vol.7 莫莫Momo生诞祭")

    def test_the_day_of_the_draw_is_no_title(self):
        """「🧱➕🍎抽1位50r / 『1.8手动开』」：哪天开奖，不是演出名；「中原区」在郑州。"""
        text = "○SameNa✘心跳闪耀vol.5○\n 🐴年封箱🧨\n⏰ 2027.01.24\n📍 某某馆|中原区岗坡路与华山路交叉口\n\n🧱➕🍎抽1位50r偶活金\n『%s』"
        for x in ("1.8手动开", "1.8号开", "1月8日晚8点开奖", "1.8 20:00准时开"):
            e, = parse_post(text % x, dt.datetime(2026, 12, 30, 18), own=True)
            self.assertEqual((e["title"], e["date"]), ("SameNa✘心跳闪耀vol.5 马年封箱", "2027-01-24"), x)
        for v, c in (("中原区岗坡路与华山路交叉口TZ HOUSE", "郑州"), ("TZ HOUSE", "郑州"), ("鹿城区车站大道789号", "温州"), ("徐汇滨江区域", None), ("朝阳区神路街39号", None)):
            self.assertEqual(venue_city(v), c, v)

    def test_prices(self):
        self.assertEqual({p["name"]: p["price"] for p in self.events[0]["prices"]},
                         {"预售票": 98, "现场票": 108, "VIP票": 368})
        self.assertEqual({p["name"]: p["price"] for p in find_prices("💛TICKET\n莫莫kiki生日票358元:优先入场+限定生日短袖t恤\n预售票:90 元\n当日票:120元\n本场支持积分兑换(生日票8000积分兑换,普通票2000积分兑换)")}, {"生日票": 358, "预售票": 90, "当日票": 120})

    def test_lineup(self):
        l = self.events[0]["lineup"]
        self.assertEqual(len(l), 22)
        for n in ("KiraNeko", "Moriri & Ruma & Tako", "G-FO4CE", "午前4時", "Kawa!!um", "Re:Comi!", "恋音契约"):
            self.assertIn(n, l)


class Variants(unittest.TestCase):
    def test_two_days(self):
        t = NEMULESS + "\n\nDAY2参演团体\nAAA / BBB / CCC\n\n📅2027.1.1\nOPEN 13:00 | START 13:30\n预售票：88元\n"
        a, b = parse_post(t, POSTED)
        self.assertEqual((a["date"], b["date"]), ("2026-12-31", "2027-01-01"))
        self.assertEqual((b["start"], b["prices"][0]["price"], b["lineup"]), ("13:30", 88, ["AAA", "BBB", "CCC"]))
        self.assertFalse(same_event(a, b))

    def test_year_rollover_and_sale_time(self):
        t = "【新春偶像祭】\n日期：1月3日（周日）\n地点：广州 某某LIVEHOUSE\nOPEN/START 17:00/17:30\n预售58 当日68\n12月25日20:00 秀动开票\n秀动搜索：新春偶像祭"
        e, = parse_post(t, POSTED)
        self.assertEqual((e["date"], e["city"], e["open"], e["start"]), ("2027-01-03", "广州", "17:00", "17:30"))
        self.assertEqual(e["sale_at"], "2026-12-25T20:00")
        self.assertEqual(e["ticket_hint"], "秀动搜「新春偶像祭」")
        self.assertEqual([p["price"] for p in e["prices"]], [58, 68])

    def test_sale_date_is_not_event_date(self):
        self.assertEqual(parse_post("预售票：98元\n12月25日20:00开票\nOPEN 15:00", POSTED), [])

    def test_tonight_sale(self):
        t = "【测试公演】2027.1.9\nOPEN 18:00 START 18:30\n预售票68元\n今晚8点开票"
        self.assertEqual(parse_post(t, POSTED)[0]["sale_at"], "2026-12-23T20:00")

    def test_ignores_chat_and_reports(self):
        for t in ("今天也好开心，谢谢大家！", "12/20 返图来啦，感谢大家来场！", "成员招募！报名截止1月10日，面试时间14:00",
                  "4.5分的一顿饭，人均98元"):
            self.assertEqual(parse_post(t, POSTED), [], t)

    def test_notices_are_not_shows(self):
        at = dt.datetime(2026, 12, 20, 20, 0)
        text = ("【2027.01.02 小葵 生日特典会安排公告】\n\n📅 1.2 场次安排:\n\n⏰16:20–16:40|全员五寸拍摄\n\n📅 1.3 场次说明:\n1.3 加班请于 1.2 现场确认\n\n"
                "📌 如需在1.2/1.3单次使用特典券20张及以上,请于2026.12.27 24:00前联系官方客服并告知以下两点:")
        self.assertEqual(parse_post(text, at), []); self.assertEqual(find_venue(text), None)
        self.assertEqual(find_event_dates("请于2026.12.27 24:00前联系客服\n12月28日之前可退", at.date()), [])
        for line in ("2026年12月31日 前夜祭", "2026年12月31日 前売 80", "2026.12.31 18:00 前排票 128"):
            self.assertEqual([d for _, d in find_event_dates(line, at.date())], [dt.date(2026, 12, 31)], line)
        self.assertEqual(find_venue("📌 如需退票请于12.30前联系客服\n📍 广州MAO Livehouse"), "广州MAO Livehouse")
        e = parse_post("『🎄LUMEN FES🎄偶像日 』开催决定!!\n\n⏰2026.12.26-27\n🗺️地点:待解禁\n\n🎂小弥生日Special time🎂", at)
        self.assertEqual([(x["date"], x["venue"]) for x in e], [("2026-12-26", None), ("2026-12-27", None)])
        self.assertEqual((clean_venue("待解禁"), clean_title("下次见 甲&乙 跨年twoman live"), clean_title("下次见 12.27 某某live")), (None, "下次见 甲&乙 跨年twoman live", "12.27 某某live"))

    def test_roundup(self):
        def line(t, i): return f'{t} <a  href="https://weibo.com/7716940453/{i}" data-hide=""><span>网页链接</span></a>'
        raw = "<br />".join(["‼️活动整理‼️", "おすすめライブ", line("1/2 上海 🎂 ULTIMATUM GAME", 1), "", "12月", line("12/25 呼和浩特 生长计划15", 2),
                             "12/26 上海 梦花火 二周年纪念", line("ONEMAN LIVE", 3), line("12/26 成都 🎂 2️⃣ LUMEN FES", 4),
                             line("12/26 上海 绮丽偶像日mini Vol.222", 5), line("12/26 上海 绮丽偶像日mini Vol.226", 6), line("1/2 上海 🎂 ULTIMATUM GAME", 1)])
        es = parse_roundup(raw, POSTED.date())
        self.assertEqual([(e["date"], e["city"], e["title"]) for e in es], [
            ("2027-01-02", "上海", "ULTIMATUM GAME"), ("2026-12-25", "呼和浩特", "生长计划15"), ("2026-12-26", "上海", "梦花火 二周年纪念 ONEMAN LIVE"),
            ("2026-12-26", "成都", "LUMEN FES"), ("2026-12-26", "上海", "绮丽偶像日mini Vol.222"), ("2026-12-26", "上海", "绮丽偶像日mini Vol.226")])
        self.assertEqual((es[0]["tags"], es[0]["detail_url"]), (["生诞"], "https://weibo.com/7716940453/1"))
        self.assertFalse(same_event(es[4], es[5]))

    def test_account_tails_are_not_the_name(self):
        for raw, name in (("Glitch-Reset_偶像团体", "Glitch-Reset"), ("甲乙美_Chiemi但流浪小鼠版", "甲乙美_Chiemi"), ("甲叶hakumei-小姐睡觉中zzz", "甲叶hakumei"), ("无限偶像", "无限偶像"), ("甲团Niako+解散sp", "甲团Niako"), ("甲团&小美生日sp", "甲团"), ("Prince+", "Prince+"), ("甲团&乙团", "甲团&乙团")):
            self.assertEqual(parser.clean_group(raw), name)
        self.assertEqual(parser.split_names("新增!\nStarGazer\n纯白天使"), ["StarGazer", "纯白天使"])

    def test_hong_kong_notation(self):
        t = ("0114💜霙誕2027🤍【Indulge】ずっと一緒🧸\n\nDATE : 2027-01-14(THU)\nOPENING TIME:1900\nSTARTING TIME:1930\n地址:茶豆Chamame \n\nGuest(排名不分先後)\n甲星 @a_star\n乙夢 @b_yume\n丙月 @c_moon\nAnd more…\n\n"
             "门票種類:(*任何门票均需演出當天进场時支付$20 场地Drink)\n🧸VVIP $680🧸\n第一順位入场\n🧸VIP $420🧸\n🧸早鳥门票 $220🧸\n🧸普通门票 $250🧸\n🌙Walk IN $280🌙\n1. 應援T $180")
        e, = parse_post(t, dt.datetime(2026, 12, 16, 22, 25))
        self.assertEqual((e["title"], e["open"], e["start"], e["city"], e["lineup"]), ("霙誕2027【Indulge】", "19:00", "19:30", "香港", ["甲星", "乙夢", "丙月"]))
        self.assertEqual([(p["name"], p["price"], p["cur"]) for p in e["prices"]], [("VVIP票", 680, "HK$"), ("VIP票", 420, "HK$"), ("早鸟票", 220, "HK$"), ("普通票", 250, "HK$"), ("现场票", 280, "HK$")])

    def test_a_show_by_one_group(self):
        yes = ("Onekiss跨年专场演唱会·「KISS THE YEAR」\n将于2026.12.31 20:00-21:30在@某某 举行", "🌌2026单独公演情报解禁🌌\n某某冬季定期公演\n「四季巡り」", "某某 1st ONE MAN LIVE\n2027.1.2")
        no = ("某某FES Vol.2\n参演团体:\n@甲 @乙", "甲×乙 跨年twoman live\n2026.12.31", "某某专场\n嘉宾:@乙", "某某专场拼盘\n2027.1.2")
        self.assertEqual([parser.find_solo(x) for x in (*yes, *no)], [True] * 3 + [False] * 4)
        self.assertEqual(find_city("WHOHOT LIVEHOUSE"), "呼和浩特")

    def test_guests_announced_one_by_one(self):
        self.assertEqual(find_guests("某某 Festival、4月10-11日於香港举行\n\n接下來第二彈日本演出隊伍是...📣\n◤ 甲星 ◢ ( 网页链接 )\n\n令人期待的第三彈公布將會是什麼团体呢?👀 \n活動詳細亦會陸續解禁"), ["甲星"])
        self.assertEqual(find_guests("📣第一彈日本演出隊伍將於近日公布,敬請留意!!\n\n【某某 Festival】"), [])

    def test_dated_plan_with_blank_days(self):
        text = ("某团海底电报局\n(12月底活动最新资讯)\n\n12月19日 深圳???\n\n12月26日 澳门LVUP IDOL STAGE\n🎫 网页链接\n📍澳门科学馆会议中心\n"
                "⏰ 活动时间 12:00-19:00\n🎤 舞台演出 ~14:00-16:30\n🎀 物贩时间 ~17:00-18:30\n\n12月27日 深圳???")
        got = parser.parse_post(text, dt.datetime(2026, 12, 15, 12), None, ["https://t.example/x"])
        self.assertEqual([(e["title"], e["date"], e["start"], e["city"], e["venue"]) for e in got], [("LVUP IDOL STAGE", "2026-12-26", "12:00", "澳门", "澳门科学馆会议中心")])

    def test_goods_links_are_not_tickets(self):
        shop, pic = "https://shop1.v.weidian.com/item.html?itemID=1", "https://www.instagram.com/some.idol"
        base = "【重要情报】\n「梦境作战计划」梦梦2027生诞祭\n2027.02.20(六)\n{}"
        one = lambda t, *u: [e["ticket_url"] for e in parse_post(base.format(t), NOW, links=list(u))]
        for t in ("生日应援拍立得已上架VD:网页链接\n贩售时间:12/11 20:00-12/21 20:00", "生日应援拍立得贩售启动\n网页链接", "周边通贩:网页链接", "生日应援拍立得已上架 VD 店铺首页"):
            self.assertEqual(one(t, shop), [None], t)
        for t in ("购票链接:网页链接", "🎫微店\n网页链接", "微店:网页链接", "门票及生日拍立得:网页链接", "生日拍立得同步上架\n购票:网页链接"):
            self.assertEqual(one(t, shop), [shop], t)
        self.assertEqual(one("拍立得:网页链接\n门票:网页链接", shop, shop + "2"), [shop + "2"])
        self.assertEqual(one("IG:网页链接\n預約page:网页链接", pic, "https://forms.gle/abc"), ["https://forms.gle/abc"])
        self.assertEqual(one("IG:网页链接", pic), [None])
        self.assertEqual(one("拍立得贩售中\n网页链接", "https://wap.showstart.com/pages/activity/detail/detail?activityId=1"), ["https://wap.showstart.com/pages/activity/detail/detail?activityId=1"])

    def test_small_places(self):
        def line(t, i): return f'{t}<a  href="https://weibo.com/77/{i}" data-hide=""><span>网页链接</span></a>'
        raw = "<br />".join(["北方地偶团体活动一览🔍", "2026", line("12/27沈阳【甲乙Stage 生贺】", 1), line("12/31长春[STAR IDOL LIVE vol.19 跨年特别演出]", 2), "1/17 沈阳 【丙丁二周年om】", "官博指路💬", "吉林", line("@某某 招募企划", 3)])
        self.assertEqual([(e["date"], e["city"], e["title"], e["detail_url"]) for e in parse_roundup(raw, POSTED.date())],
                         [("2026-12-27", "沈阳", "甲乙Stage 生贺", "https://weibo.com/77/1"), ("2026-12-31", "长春", "STAR IDOL LIVE vol.19 跨年特别演出", "https://weibo.com/77/2"), ("2027-01-17", "沈阳", "丙丁二周年om", None)])
        self.assertEqual(parse_roundup(raw.replace("一览", "招募"), POSTED.date()), [])
        e = parse_post("✨第三届IDOL LIVE✨\n日期:2026.12.27\n时间:14:00~19:00\n地点:新疆乌鲁木齐某某小舞台\n活动内容:地偶拼盘/舞台展示/lolita走秀(报名中)/随机舞蹈(宅舞、地偶曲、kpop)\n\n特邀新疆地偶团体:\n「甲花酒酿_official 」@小璇_甲花 \n「天宅乙」@星淼_seina \n「@馨馨丙Kaoru 」\n希望大家可以在台下与她们互动好嘛!!", POSTED)[0]
        self.assertEqual((e["city"], e["start"], e["end"], e["lineup"]), ("乌鲁木齐", "14:00", "19:00", ["甲花酒酿", "天宅乙", "馨馨丙Kaoru"]))
        self.assertEqual([find_city(x) for x in ("保定市某某广场", "昌吉 | 小剧场", "台中・某某", "九江路168号", "大同小异的舞台", "12.31大上海跨年", "大上海城1F 某某舞台")], ["保定", "昌吉", "台中", None, None, "郑州", "郑州"])
        self.assertEqual(parse_post("【二宣】\n凭购票记录可在2027.1.1甲乙Off会领取一张无签\n2026.12.20晚19:00开演\n🎫78元", POSTED), [])
        self.assertEqual(parse_post("甲乙公共日历\n2027.1.1 汕头 某某广场 14:00\n2027.1.5 东莞 某某剧场 15:00\n成员:甲/乙/丙", POSTED), [])

    def test_hong_kong(self):
        t = """【12月27日 Hong Kong Idol Stage 2026】
大家久等了!將於2026年12月27日(日)舉行Hong Kong Idol Stage 2026!

公演詳細
日期:2026年12月27日 (日)
地點:SAMPLE Live House (樣本)
時間:
上半部開場 / 11:45 上半部開演 / 12:00
下半部開場 / 17:30 下半部開演 / 17:45
票價:各部 - 一般 250 / 優先 300
 全日劵(一部+二部)一般 320 / 優先 420
當日劵:Walk in+100
※觀眾入場時(上/下半各部)需另購1 Drink - 30※

出演(排名不分先後):
上半部(一部) : Aaa / Bb♡b / Ccc Polaire

下半部(二部) : Ddd / EEE / Fff S

主辦: Sample Production"""
        e, f = parse_post(t, POSTED)  # 上半部、下半部各有各的开场和名单，是两场
        self.assertEqual((e["title"], e["city"], e["open"], e["start"], e["venue"]), ("Hong Kong Idol Stage 2026", "香港", "11:45", "12:00", "SAMPLE Live House (樣本)"))
        self.assertEqual((f["day"], f["open"], f["start"], f["lineup"]), ("第二部", "17:30", "17:45", ["Ddd", "EEE", "Fff S"]))
        self.assertEqual([(p["name"], p["price"], p["cur"]) for p in e["prices"]], [("一般票", 250, "HK$"), ("优先票", 300, "HK$"), ("全日一般票", 320, "HK$"), ("全日优先票", 420, "HK$")])
        self.assertEqual(e["lineup"], ["Aaa", "Bb♡b", "Ccc Polaire"])
        es = parse_post("2027.04.10-11|HONG KONG 🇭🇰\n◤ SAMPLE Festival 27 ◢開催決定‼️👑\n來年春天,4月10-11日於香港舉行❤️🔥\n活動詳細亦會陸續解禁,各位敬請期待!", POSTED)
        self.assertEqual([(e["title"], e["date"], e["city"]) for e in es], [("SAMPLE Festival 27", "2027-04-10", "香港"), ("SAMPLE Festival 27", "2027-04-11", "香港")])

    def test_two_halls_real_post(self):
        t = """2026偶像之夜 in 上海

 —— 绮丽偶像日 × 舫Freya ——

📅 2026.12.31(周四)

🕠
聚8场: OPEN 14:15 / START 14:30
聚5场:OPEN 17:10 / START 17:25

📍
上海 · 聚一场8号馆 (黄浦区南京西路 新世界城12F)

🎫 聚8场票价:
 预售118
 当日138

⏰ 开票:12月27日 18:00

【出演阵容】
 聚8场:
@Candycore糖果盒
@KickBoom_Official
@-RAIJIN-

聚5场:
@YAIX_official
@MetaMates

⚠️ 特典会安排以后续公告为准"""
        e, f = parse_post(t, dt.datetime(2026, 12, 24, 19, 0))  # 两个馆各卖各的票，是两场
        for x in (e, f):
            self.assertEqual((x["title"], x["date"], x["city"], x["sale_at"]), ("2026偶像之夜 in 上海", "2026-12-31", "上海", "2026-12-27T18:00"))
        self.assertEqual((e["day"], e["open"], e["start"], [p["price"] for p in e["prices"]], e["lineup"]), ("聚8场", "14:15", "14:30", [118, 138], ["Candycore糖果盒", "KickBoom", "RAIJIN"]))
        self.assertEqual((f["day"], f["open"], f["start"], f["prices"], f["lineup"], f["venue"]), ("聚5场", "17:10", "17:25", [], ["YAIX", "MetaMates"], None))
        self.assertIn("聚一场8号馆", e["venue"])

    def test_real_post_styles(self):
        """都是实测抓到的主催写法。"""
        at = dt.datetime(2026, 12, 21, 12, 0)
        free, = parse_post("「COLINE IDOL LIVE Vol.4~」情报公开\n\n2026年12月25日(周五)\n🎫本场无料观演\n@光祈Hikiori_official\n@夜明序曲Liora_official \n@CAMELLiA-Official- \n@恋薬KUSURI", at)
        self.assertEqual((free["title"], free["date"], free["tags"], free["lineup"]),
                         ("COLINE IDOL LIVE Vol.4", "2026-12-25", ["免费"], ["光祈Hikiori", "夜明序曲Liora", "CAMELLiA", "恋薬KUSURI"]))
        opst, = parse_post("【‼️活动情报及周边情报解禁‼️】\n超偏爱本能~出雲Ayaha生日sp~\n\n12 / 26\n⏰OP 11:30 / ST 12:00\n📍MAO Livehouse / 上海市黄浦区重庆南路308号3楼\n一般票 ¥75\n"
                           "秀动🔍STARRY 12月22日 20:00开售\n售卖时间:12月22日 20:00~12月25日12:00\n截止申请时间2026.12.24 24:00", at)
        self.assertEqual((opst["title"], opst["date"], opst["open"], opst["start"], opst["city"], opst["sale_at"], opst["prices"]),
                         ("超偏爱本能~出雲Ayaha生日sp~", "2026-12-26", "11:30", "12:00", "上海", "2026-12-22T20:00", [{"name": "一般票", "price": 75}]))
        spaced, = parse_post("真夜中エルフ冬季定期公演\n「真夜中Wisp」\n 2 0 2 6 . 1 2 . 2 9 星期二(火)\n🕓 OPEN : 19:15 / START : 19:30\n📍Mask(朝阳区霄云路35号东信商业广场)", at)
        self.assertEqual((spaced["date"], spaced["start"]), ("2026-12-29", "19:30"))
        plain, = parse_post("【演出公告】\n透明教室自习课 第21堂~角&邹斑斑生日Party~\n2027年1月2日(周六) 14:00\nRiff(长沙市岳麓区保利时光汇5F)", at)
        self.assertEqual((plain["title"], plain["start"], plain["city"]), ("透明教室自习课 第21堂~角&邹斑斑生日Party~", "14:00", "长沙"))

    def test_status(self):
        t = "【冬日拼盘】延期公告\n原定2026.12.31 START 16:00 预售票98元 的演出延期"
        self.assertEqual(parse_post(t, POSTED)[0]["status"], "postponed")

    def test_first_announcement_with_little_detail(self):
        """第一条官宣常常只有演出名、日期和场地，这正是最该早知道的。"""
        at = dt.datetime(2026, 12, 24, 20, 0)
        e, = parse_post("【重要情报】\nStarHoney 3rd Anniversary One Man Live「Promise」三周年纪念公演\n举办日期:2027.01.23(六)\n地点:MAO LIVE HOUSE 广州中大一号馆\n1月23号不见不散✨\n🧱+关 抽三张普票🎫", at)
        self.assertEqual((e["title"], e["date"], e["city"]), ("StarHoney 3rd Anniversary One Man Live「Promise」三周年纪念公演", "2027-01-23", "广州"))
        e, = parse_post("【重要情报】\n「YUME-II梦境作战计划 重构昭时」⛓️梦梦2027生诞祭⚙️\n🕰️活动详情\n2027.02.20(六)\n🪽更多情报待解禁中\n⏳贩售时间:12/11 20:00-12/21 20:00", dt.datetime(2026, 12, 11, 20, 0))
        self.assertEqual((e["date"], e["title"][:8]), ("2027-02-20", "「YUME-II"))
        a, b = parse_post("【🔥 阵容官宣|@ JAM上海 POP Vol.11 参演阵容公布!】\n2027年1月2日-3日,@ JAM上海 POP Vol.11 参演阵容今日正式发布🔥\n📅 演出信息\n2027年1月2日-3日\n📍 新世界树剧场", at)
        self.assertEqual((a["title"], a["date"], b["title"], b["date"]), ("JAM上海 POP Vol.11", "2027-01-02", "JAM上海 POP Vol.11", "2027-01-03"))
        for t in ("【#流媒体解禁#】\n2027.01.01| 00:00 |Digital Release\n8th Streaming Single\n『Just Fight! LIVE』", "🎂HAPPY BIRTHDAY\n祝某某生日快乐\n某某的生日SP将于2027.02.13举办。"):
            self.assertEqual(parse_post(t, at), [])

    def test_schedule_lines_are_the_lineup(self):
        t = "绮丽偶像日mini Vol.221\n📅 日期:2026年12月25日\n⏰ 时间:16:45入场|17:00正式开演\n💴 票价:普通58|现场78\n🎤 演出排期:\n糖果盒 17:00-17:15\nNiakoNiako 17:15-17:30\n凌晨12点 17:30-17:45\n17:45-18:00 璨SannKa\n特典会 18:00-20:00"
        e, = parse_post(t, dt.datetime(2026, 12, 23, 20, 0))
        self.assertEqual((e["open"], e["start"], e["lineup"]), ("16:45", "17:00", ["糖果盒", "NiakoNiako", "凌晨12点", "璨SannKa"]))
        self.assertEqual([normalize(x) for x in ("A/凌晨12点/B", "22:00-凌晨12点", "开票时间:凌晨12点", "凌晨12点开票")], ["A/凌晨12点/B", "22:00-凌晨 12:00", "开票时间:凌晨 12:00", "凌晨 12:00 开票"])

    def test_things_that_only_look_right(self):
        for t in ("上海/北京/广州/成都/武汉/深圳", "点赞/关注/转发/评论/收藏", "参与者需提前报名,现场不接受,谢谢"):
            self.assertEqual(find_lineup(t, True), [])
        for t in ("🎫票务:秀动(见🍎区)", "普通票:50(详见评论区)"):
            self.assertIsNone(find_venue(t))
        self.assertEqual(find_venue("📍演出地址:\n酸空间Sourspace"), "酸空间Sourspace")
        for t, st in (("票数有限,售罄为止", None), ("若早鸟票售罄,请购买普通票", None), ("本场已售罄", "soldout")):
            self.assertEqual(find_status(t), st)
        self.assertEqual(find_prices("🎫:未雨票 ￥66 / 现世票 ￥86"), [{"name": "未雨票", "price": 66}, {"name": "现世票", "price": 86}])
        self.assertEqual((find_prices("门票:98人民币")[0]["price"], find_prices("本场活动普通门票 1 张")), (98, []))
        at = dt.datetime(2026, 12, 25, 12, 0)
        for t, want in (("生日权益包贩售\n12.27 20:00开售", None), ("摄影票开售时间:12月27日晚21:00", None), ("VIP票:388(含周边一份)\n开票时间:12.27 20:00", "2026-12-27T20:00"), ("普通票、VIP票、摄影票均于12月27日20:00开售", "2026-12-27T20:00")):
            self.assertEqual(find_sale_time(t, at), want)

    def test_each_day_keeps_its_own_prices(self):
        t = "『SYNAPSE WEEKEND』先行解禁!\n📅DATE:2026年08月07日~08月09日\n📍广州·粤发LIVE\n🎫TICKET\n08.07 :网页链接\n预售票 ¥58\n现场票 ¥68\n\n08.08 :【户外同步举行】网页链接\n预售票 ¥98\n现场票 ¥108\n\n08.09 :网页链接\n预售票 ¥88"
        got = parse_post(t, dt.datetime(2026, 7, 27, 12, 0), keep_schedule=True)
        self.assertEqual([(e["date"][5:], [p["price"] for p in e["prices"]], e["city"], e["title"]) for e in got], [("08-07", [58, 68], "广州", "SYNAPSE WEEKEND"), ("08-08", [98, 108], "广州", "SYNAPSE WEEKEND"), ("08-09", [88], "广州", "SYNAPSE WEEKEND")])

    def test_odd_layouts(self):
        """真实帖子的写法：招呼语打头、ADD/TIME、A 组 B 组、「随机舞蹈及表演参与团队」、几天的行程各有名字。"""
        at = dt.datetime(2026, 12, 14, 12, 0)
        one = lambda t: parse_post(t, at, keep_schedule=True)[0]
        self.assertEqual(one("是谁许愿今年要和小偶像共度圣诞的!我快要被圣诞老人打死了!\n打不过只能安排上了,杭州大悦城12.25圣诞拼盘启动!\n\n活动时间:2026.12.25 18:20-20:20\n活动地点:杭州大悦城地下一楼\n@KATARU-OFFICIAL\n@CutieHoney_official")["title"], "杭州大悦城圣诞拼盘")
        self.assertEqual(one("星焰家族小偶像\nBlazeStarFactory&Glitch-Reset\n周年庆系列演出其二\n12.25 18:00\n派对地点\nWe Show Live\n早鸟49.9\n预售69.9")["title"], "BlazeStarFactory&Glitch-Reset 周年庆系列演出其二")
        e = one("【音动vol.7 二次元专场】\n2026 .12.27(sun)\nADD:陕西省西安市莲湖区甜水井街33号负一层\nTIME :13:30 - 21:00\n🎫:预售39.9/现场49.9")
        self.assertEqual((e["start"], e["venue"], e["city"]), ("13:30", "陕西省西安市莲湖区甜水井街33号负一层", "西安"))
        self.assertEqual([p["price"] for p in one("「見えてるか? 1st Anniversary One-Man Live」\n2026.12.30\nOPEN 19:00|START 19:30\n🎫Normal:44|VIP:298(开票时间:12.17 20:00)")["prices"]], [44, 298])
        self.assertEqual(one("星尘引力场 Vol.1 情报公开!\n日期:2026年12月27日\n地点:梓驿Space\n引力A组:不可解原子、RightNow!!\n引力B组:DustStar、真夜中ELF\n预售票:58元")["lineup"], ["不可解原子", "RightNow!!", "DustStar", "真夜中ELF"])
        self.assertEqual(one("『LUMEN FES 偶像日』\n2026.12.26\n地点:成都不歪艺术空间\n预售票:98\n随机舞蹈及表演参与团队:\nStarCandy/StarXross/KyuMent\n🎂小弥、四白生日")["lineup"], ["StarCandy", "StarXross", "KyuMent"])
        week = "🧚StarFairy本周活动情报\n\n12月19日(SAT) 广州\n💫恋栀Zhizhi · 2026生诞专场\n🕰 OPEN 10:30/START 11:00\n📍 MAOLivehouse(中大二号馆)\n\n12月20日(SUN) 广州 \n💫小南2026生诞祭\n🕰 OPEN 11:30/START 12:00\n📍 MAOLivehouse (太古仓)"
        self.assertEqual([(e["date"][8:], e["title"]) for e in parse_post(week, at, keep_schedule=True)], [("19", "恋栀Zhizhi · 2026生诞专场"), ("20", "小南2026生诞祭")])

    def test_a_joint_name_is_not_a_group(self):
        """「S³ | 甲 × 乙 × 丙」：前面是这次联动的名字。"""
        e, = parse_post("S³ | SolameИte × SUSURRO × SUEÑO\n三團聯合專場 3MAN LIVE 決定\n『视差 * PARALLAX』\n📅2027.01.08(Fri.)\n📍上海・聚一場8號館\n🕒OPEN 18:00 / START 18:30\n✦ 一般入場 ¥9.8", dt.datetime(2026, 12, 20))
        self.assertEqual((e["title"], e["lineup"]), ("视差 * PARALLAX", ["SolameИte", "SUSURRO", "SUEÑO"]))

    def test_schedule_names_the_hall_in_brackets(self):
        rows = parse_plan("主催日程预告:\n1.2 黑塔生诞祭\n1.24 淅璃Kiko生诞祭(门空间马年封箱)\n1.30 过小年包饺子(梓驿马年封箱)\n2.3 春日会(马年封箱)", dt.datetime(2026, 12, 26), "某主催")
        self.assertEqual([x["venue"] for x in rows], [None, "门空间", "梓驿", None])

    def test_each_show_has_its_own_status_and_link(self):
        """一条帖子写好几场：取消、售罄和购票页只算到自己那一场。"""
        base = "【霜降巡演 LIVE】{}\n1月14日\n地点:上海育音堂\nOPEN 12:30 START 13:00\n{}\n1月21日\n地点:广州MAO\nOPEN 12:30 START 13:00\n{}"; ss = [f"https://www.showstart.com/event/{i}" for i in (1, 2)]
        run = lambda *x, links=(): [(e["status"], e["ticket_url"]) for e in parse_post(base.format(*x), NOW, links=list(links))]
        for x, want in ((("", "本场演出取消", "预售票:58元"), ["cancelled", None]), (("\n‼️上海站演出取消‼️", "预售票:58元", "预售票:58元"), ["cancelled", None]),
                        (("", "预售票:58元", "预售票:58元\n非常抱歉,由于场地原因,演出取消"), ["cancelled"] * 2), (("", "预售票:58元(已售罄)", "预售票:58元"), ["soldout", None]), (("\n演出取消", "", ""), ["cancelled"] * 2)):
            self.assertEqual([s for s, _ in run(*x)], want, x)
        for x, links, want in ((("", "购票:网页链接", "购票:网页链接"), ss, ss), (("\n购票:网页链接", "", ""), ss[:1], ss[:1] * 2), (("", "购票:网页链接", "无料入场"), ss[:1], [ss[0], None])):
            self.assertEqual([u for _, u in run(*x, links=links)], want, x)

    def test_posts_that_only_mention_dates(self):
        """行程回顾、摄影征集里的日期不是新场次；写了「待定」的那场不借别场的时间。"""
        at = dt.datetime(2026, 12, 25, 14, 0)
        self.assertEqual(parse_post("偶活行程记录\n2026年\n9.05 杭州 Echo Space 椰椰生日SP\n9.26上海 黄浦剧场 皇冠心初披露\n10.01杭州 无料\n地点:上海MAO LIVE", at), [])
        fan = "♬• * 未来{}预告•. ¸¸ ♬\n\n2026.12.31 In广州 中大MAO\n\n2026.12.31 In 广州 粤发LIVE\n\n2027.01.01 In广州\n\n2027.01.24 In广州 甲甲生日SP\n\n……. \n\n{}\n\n2026.12.12 【乙乙生日专场·「小岛」】"
        self.assertEqual(parse_post(fan.format("偶活", "过往偶活记录册📝"), at), [])
        self.assertTrue(parse_post(fan.format("演出", ""), at))
        self.assertEqual(parse_post("木木是木鱼偶活出席预告\n2026.12.31 广州 中大MAO 甲祭 Live\nOPEN 16:00", at), [])
        self.assertTrue(parse_post("【甲祭 Live】\n12月31日 16:00开演\n地点:广州MAO\n预售票:58元\n转关抽一人送偶活基金\n快来看偶活", at))
        self.assertEqual(parse_post("甲团 × 乙社|周年庆摄影活动正式开启!\n拍摄时间:2026年12月24日~12月27日\n- 12.26|致未来的约定\n- 12.27|联合OFF会\n地点:广州MAO\n预售票:58元", at, keep_schedule=True), [])
        two = parse_post("出演情报\n2026.12.26\n【甲祭 Live Vol.2】\n演出地点:福州 宝龙广场\n演出时间:START 19:30\n2026.12.27\n【乙祭 Live Vol.75】\n演出地点:福州 上升气流\n演出时间:待定\n【甲祭 Live Vol.2】\n演出时间:START 19:30", at, keep_schedule=True)
        self.assertEqual([(e["date"][-2:], e["start"]) for e in two], [("26", "19:30"), ("27", None)])
        self.assertEqual([e["date"] for e in parse_post("【甲祭 Live】\n日期:2月14日\n地点:广州MAO\n预售票:58元", at)], ["2027-02-14"])

    def test_common_words_do_not_match_names(self):
        a = {"title": "叮咚 圣诞邀约", "date": "2026-12-26", "city": None, "start": "15:00", "open": None, "venue": "哦哦 LIVE", "lineup": [], "sources": [{"kind": "主催", "author": "STAR_TOWN星计划", "url": "a"}]}
        self.assertFalse(same_event(a, {**a, "title": "StarHoney 圣诞特别公演", "city": "广州", "venue": "广州SD Livehouse", "sources": [{"kind": "团体", "author": "StarHoneyOfficial", "url": "b"}]}))

    def test_short_live_by_the_organizer(self):
        t = "【某某 Mini Live】\n日期:12月30日\n演出时间:19:00-19:40\n地点:MAO Livehouse广州"
        at = dt.datetime(2026, 12, 25, 12, 0)
        self.assertEqual(parse_post(t, at, keep_schedule=True)[0]["start"], "19:00")
        self.assertIsNone(parse_post(t, at)[0]["start"])


class Selling(unittest.TestCase):
    def test_goods_are_not_tickets(self):
        at = dt.datetime(2026, 12, 20, 12)
        for s, want in (("应援拍立得贩售启动\n(今日20:00开售~1月3日20:00截止)", None), ("📷3寸宿题:120元(12月24日20:00开售)", None), ("开票时间：12月24日 20:00", "2026-12-24T20:00"), ("门票12月24日20:00开售~12月30日20:00截止", "2026-12-24T20:00")):
            self.assertEqual(parser.find_sale_time(s, at), want, s)

    def test_midnight(self):
        """「今晚0点」「今晚12点」「24:00」都是第二天零点；中午十二点照旧。"""
        at = dt.datetime(2026, 12, 28, 20)
        for s, want in (("门票今晚0点开票", "2026-12-29T00:00"), ("门票今晚12点开票", "2026-12-29T00:00"), ("门票12月31日24:00开票", "2027-01-01T00:00"), ("门票12月29日0点开票", "2026-12-29T00:00"), ("门票明天中午12点开票", "2026-12-29T12:00"), ("门票今晚9点开票", "2026-12-28T21:00")):
            self.assertEqual(find_sale_time(parser.normalize(s), at), want, s)

    def price(self, text):
        return [(p["name"], p["price"]) for p in find_prices(normalize(text))]

    def test_a_photo_with_the_team_is_no_ticket(self):
        self.assertEqual(self.price("团切价格:200元"), [])

    def test_names_of_tickets(self):
        self.assertEqual(self.price("▓普通入场券——45R\n▓VIP入场券——188R"), [("普通券", 45), ("VIP券", 188)])
        self.assertEqual(self.price("VIP坐席|¥238\n普票站席|¥88(早鸟价¥77)"), [("VIP票", 238), ("普票", 88), ("早鸟票", 77)])
        self.assertEqual(self.price("🎫 上部:88\n🎫 下部:88\n🎫 全天通票:128"), [("上部票", 88), ("下部票", 88), ("通票", 128)])
        self.assertEqual(self.price("🎫早鸟 9.9 预售 78 现场 88"), [("早鸟票", 9.9), ("预售票", 78), ("现场票", 88)])
        self.assertEqual(self.price("普通票:【45】\n双人票:【80】"), [("普通票", 45), ("双人票", 80)])
        self.assertEqual(self.price("门票/Ticket : 30 (Early) / 30 (Student)\n50 (Full) / 80 (Double)"), [("早鸟票", 30), ("学生票", 30), ("全价票", 50), ("双人票", 80)])
        self.assertEqual(self.price("1️⃣普票 29.9(早鸟票) 39.9(当日票)"), [("早鸟票", 29.9), ("当日票", 39.9)])
        self.assertEqual(self.price("(昼) 280HKD / 当日券 380HKD"), [("预售票", 280), ("当日券", 380)])
        self.assertEqual(self.price("预售票55元 / 三人票150元"), [("预售票", 55), ("三人票", 150)])
        self.assertEqual([p for _, p in self.price("前售:¥58 / 当日:¥68")], [58, 68])
        self.assertEqual([p for _, p in self.price("🎫 票价:CNY 39")], [39])
        self.assertEqual([p for _, p in self.price("🎫:39r/1D(含饮品一杯)现场扫码购票")], [39])

    def test_a_smile_is_not_a_price(self):
        self.assertEqual(self.price("按购票番号入场。购入其他票种的观众按先来后到入场:3"), [])

    def test_free(self):
        for text in ("🆓无料 主催@-莫莫Momo-", "FREE(凭转发记录入场)"):
            self.assertTrue(is_free(normalize(text)), text)
        self.assertFalse(is_free("舞台招募:表演当日免票入场"))

    def test_where_to_search(self):
        self.assertEqual([ticket_hint(x) for x in ("秀动🔍甲乙FES 12月22日 20:00开售", "✨门票见评论或秀动🔍甲乙Fes", "请提前下载【秀动APP】,搜索“雨后派对”")], ["秀动搜「甲乙FES」", "秀动搜「甲乙Fes」", "秀动搜「雨后派对」"])

    def test_days_that_are_not_shows(self):
        ref = AT.date()
        for text in ("早鸟优惠持续至2026年12月31日23:59,售完即止。", "🎫 售票时间&方式\n12月22日 22:00起", "我们将放出部分早鸟票(预计放出时间12月21日周六 20:00之后)", "甲团Alpha运营组\n2026年12月10日"):
            self.assertEqual(find_event_dates(normalize(text), ref), [], text)
        self.assertEqual(find_sale_time(normalize("我们将放出部分早鸟票,手快有手慢无!(预计放出时间12月21日周一 20:00之后)"), AT), "2026-12-21T20:00")


class Own(unittest.TestCase):
    """主催和团体自己主页上说的：主催日程、周年、专场、生诞。"""

    AT = dt.datetime(2026, 12, 25, 16)

    def test_each_kind_of_ticket_has_its_own_sale_time(self):
        """「开票时间」下面一种票一行、票名打头的：那是开票，不是又一场。"""
        text = "甲团 新年 KTV/桌游 off 会\n📅 时间|2027.01.03\n⏰ 开场|14:00\n📍 地点|人民广场附近\n🎫 票务信息\n▪️ 优先票|¥168(限 10 张)\n▪️ 普通票|¥218(限 10 张)\n\n⏳ 开票时间\n▪️ 优先票|2026.12.30 19:00【请先确认积分】\n▪️ 普通票|2026.12.30 19:30\n\n🛒 购买渠道:见评论区\n\n📌 温馨提示\n· 当天 off 会结束后再安排转场"
        for keep in (True, False):
            self.assertEqual([(e["date"], e["start"], e["sale_at"], len(e["prices"])) for e in parse_post(text, self.AT, own=True, keep_schedule=keep)], [("2027-01-03", "14:00", "2026-12-30T19:00", 2)])

    def test_a_free_show_beside_a_ticketed_one(self):
        """一条帖子两场：前一场卖票、有购票链接，后一场无料入场。链接只算前一场的。"""
        text = ("「某某花·叁拾贰」\n\n📍演出地点:DDC黄昏黎明俱乐部(北京市朝阳区神路街39号地下一层)\n⏰演出时间:2027.1.3(星期日)10:35 (入场) / 10:45(开场)\n🎫:未雨票 ￥77 / 现世票 ￥97\n\n🌺出演阵容:\n甲团 / 乙团 / 丙团\n\n"
                "购票链接:\n早鸟票:北京·「某某花·叁拾贰」早鸟票\n\n「登楼·第十一层」\n\n📍演出地点:DDC黄昏黎明俱乐部(北京市朝阳区神路街39号地下一层)\n⏰演出时间:2027.1.3(星期日) 14:45(入场) / 14:55(开场)\n🎫:无料入场\n\n🌺出演阵容:丁团 / 戊团")
        link = "http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_110079549265220004240762"
        got = {e["title"]: (e["ticket_url"], e["tags"]) for e in parse_post(text, self.AT, links=[link], own=True, keep_schedule=True)}
        self.assertEqual(got, {"某某花·叁拾贰": (link, []), "登楼·第十一层": (None, ["免费"])})

    def test_the_front_page_of_a_shop_sells_goods(self):
        """置顶里「微店关注:某团 网页链接」是整家店的首页；旁边写着门票的才是买票的。"""
        front, item = "https://weidian.com/?userid=1840169713&p=iphone", "https://weidian.com/item.html?itemID=1"
        self.assertEqual([ticket_links(t, [u]) for t, u in (("SCHEDULE\n01/24(日)广州封箱\nGOODS MENU\n微店关注:某某Moon-Key 网页链接", front), ("1.24 广州封箱\n🎫门票:网页链接", front), ("1.24 广州封箱\n购买链接:某某Moon-Key 网页链接", item))], [[], [front], [item]])

    def test_the_ticket_line_belongs_to_its_own_day(self):
        """一周行程：「购票方式:北京·某某夜in北京」只写在 12 月 31 日那一段，1 月 3 日天津那场不挂这条链接。写在最后面的，两天都算。"""
        one = "🗓️ 2026.12.31(周四)\n✧【某某偶像之夜 in 北京】\n📍 北京 · 幸会剧场\n⏰ 演出时间:20:45-21:00\n{}\n🗓️ 2027.1.3(周日)\n✧ 【映津湾Special Vol.02】\n📍 梦歌音乐现场\n【天津市河东区津塘路154号】\n⏰ 演出时间:15:25~15:50\n{}"
        link, buy = "http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_110040287116300003998329", "🎫 购票方式:北京·某某偶像之夜in北京\n"
        read = lambda *a: [e["ticket_url"] for e in parse_post(one.format(*a), self.AT, links=[link], own=True)]
        self.assertEqual((read(buy, ""), read("", "\n" + buy)), ([link, None], [link, link]))

    def test_the_link_below_a_ticket_heading(self):
        """「🎫:」这一段里先写 VIP 送合影，再写「购买链接:」：是买票的链接。抬头是电切的，不是。"""
        text = "【某某拼盘 Vol.12.0】\n\n⏰演出时间:\n2027.1.1(周五)|Open 13:45 & Start 14:00\n\n{}\n购饮料券即可入场观演\nVIP福利(优先物贩+任选一位成员五寸合影)\n购买链接:网页链接\n\n📍演出地址:厦门市某某商业广场2楼"
        read = lambda head: parse_post(text.format(head), self.AT, links=["https://k.youshop10.com/uN-V"], own=True, keep_schedule=True)[0]["ticket_url"]
        self.assertEqual(read("🎫:"), "https://k.youshop10.com/uN-V")
        self.assertIsNone(read("📷电切:"))

    def test_news_about_merchandise_is_no_show(self):
        """「2nd One Man Live 周边情报」：晚上八点上架，专场那天在物贩摊位抽一番赏。同一条里也写了演出的，演出照收。"""
        text = "*☆.|2nd One Man Live 周边情报| ‧🎼\n\n🛍周边内容:\n👕2nd OM T 恤|88 元(XL/3XL )\n🪧 成员立牌|40 元\n\n⏰上架时间:\n2026.12.30日 20:00\n\n———\n\n🎟 甲团 ✨幸运一番赏 VOL2.0\n\n将于 1 月 2 日 One Man Live 物贩摊位 幸运开启!\n🎁50¥/抽,抽完即止"
        for kw in ({"own": True}, {"own": True, "keep_schedule": True}):
            self.assertEqual(parse_post(text, self.AT, **kw), [])
        self.assertEqual([(e["date"], e["start"]) for e in parse_post("【演出情报及周边情报解禁】\n甲团 2nd One Man Live\n\n2027.1.2\nOPEN 13:00 START 13:30\n地点:MAO Livehouse\n门票:预售票98\n\n周边:T恤 88元", self.AT, own=True)], [("2027-01-02", "13:30")])

    def test_plans_come_in_many_shapes(self):
        rows = parse_plan("【近期活动预告】\n2026年\n12月27日 偶像回响 Idol Echo Live Vol.38\n\n2027年\n01月09日 偶像回响 Idol Echo Live Vol.39\n01月23日 MoonArc Fes2.0\n01月24日-01月25日 外出\n02月06日 未定", self.AT, "某主催")
        self.assertEqual([(e["date"], e["title"]) for e in rows][:3], [("2026-12-27", "偶像回响 Idol Echo Live Vol.38"), ("2027-01-09", "偶像回响 Idol Echo Live Vol.39"), ("2027-01-23", "MoonArc Fes2.0")])
        rows = parse_plan("💫主办活动预告:\n12.27 🥤🩷💜🎂\n2027.01.23 🥤🐾💖\n2027.01.24 🌟\n\n往期主办Live官方视频发布在B站同名官号。", self.AT, "星辰iDols")
        self.assertEqual([(e["date"], e["title"]) for e in rows][1:], [("2027-01-23", "星辰iDols 主催演出（名字待公布）"), ("2027-01-24", "星辰iDols 主催演出（名字待公布）")])
        self.assertEqual(parse_plan("主办活动预告:\n1.23 🌟\n1.24 🌟", self.AT, "星辰iDols"), [])
        self.assertEqual([e["date"] for e in parse_plan("主办活动预告:\n2026.01.10 旧场次一\n2026.12.27 旧场次二\n2027.01.23 新场次三", self.AT, "某主催")], ["2026-12-27", "2027-01-23"])

    def test_a_groups_own_big_show(self):
        text = "【重大发表】\n2027.01.30(SAT)\nMAO Livehouse永庆坊店\n1ST ANNIVERSARY ONEMAN LIVE(with bandset part)\n敬请期待"
        self.assertEqual(parse_post(text, self.AT), [])  # 别人的帖子里这样写，不当一场
        [e] = parse_post(text, self.AT, own=True)
        self.assertEqual((e["date"], e["venue"], e["title"]), ("2027-01-30", "MAO Livehouse永庆坊店", "1ST ANNIVERSARY ONEMAN LIVE(with bandset part)"))
        [e] = parse_post("阿离 Airi 2027 生日 SP\n「First Light · 熹微」\n\n2027.01.09(周六)\n上海·新世界树剧场(黄浦区南京西路 2-68 号)\n\n演出阵容 / 特典 / 周边等更多详情即将解禁", self.AT, own=True)
        self.assertEqual((e["date"], e["city"], e["title"]), ("2027-01-09", "上海", "阿离 Airi 2027 生日 SP「First Light · 熹微」"))
        for head, name in (("『某团 Final OneMan』预告\n\n『624光年』", "某团 Final OneMan「624光年」"), ("『某团 Final OneMan』预告\n\n『2027.1.15』", "某团 Final OneMan"), ("『某团 Final OneMan』\n门票『预售』开启", "某团 Final OneMan"),
                           ("💗某团 Oneman Live开催💗\n\n ‧₊🌱新的气息🌱₊‧ ", "某团 Oneman Live「新的气息」"), ("💗某团 Oneman Live开催💗\n\n‼️无料入场‼️", "某团 Oneman Live"), ("💗某团 Oneman Live开催💗\n🌱🌱新的气息~~", "某团 Oneman Live")):
            [e] = parse_post(f"{head}\n\n📍音乐唐人馆\n⏰2027年1月15日\n\nComing Soon...", self.AT, own=True)
            self.assertEqual(e["title"], name)
        self.assertTrue(big_news(text, self.AT.date()))
        self.assertFalse(big_news("1月行程\n1.2 上海\n1.3 杭州", self.AT.date()))

    def test_a_long_bracket_after_the_last_act(self):
        """「@琉璃Ruri (助演嘉宾 个人势偶像@甲 、 某某乐队主唱 @乙 、 某某乐队主唱 @丙 )」：括号里 @ 了几位助演，前面那位还是名单里的。"""
        text = "【某某Fes Vol.01】\n\n日期 2027年1月10日\n地点 广东省深圳市原鼓live\n入场 11:45\n\n演职团队\n@甲团_official \n@乙团_Official \n@丙团_official \n@琉璃Ruri ({} )\n\n*请勿携带大型应援物"
        for aid in ("助演嘉宾 个人势偶像@云羽_official 、 甲乙乐队主唱小黑 @可可2号 、 丙丁乐队主唱 @月月VV", "助演嘉宾 @云羽_official"):
            [e] = parse_post(text.format(aid), self.AT, own=True)
            self.assertEqual(e["lineup"], ["甲团", "乙团", "丙团", "琉璃Ruri"])

    def test_whose_show_it_is(self):
        known = {"ReNus": "ReNus", "云梦": "云梦CloudDream", "StarAxis": "STARAXIS"}.get
        self.assertEqual(own_bill("下次见 ReNus&云梦 跨年twoman", "ReNus", "下次见 ReNus&云梦 跨年twoman", known)[0], ["ReNus", "云梦CloudDream"])
        self.assertEqual(own_bill("StarAxis × Astoria 2Man Live", "Astoria", "StarAxis × Astoria 2Man Live", known), (["STARAXIS", "Astoria"], "StarAxis × Astoria 2Man Live"))
        self.assertEqual(own_bill("1ST ANNIVERSARY ONEMAN LIVE", "Meltic", "1ST ANNIVERSARY ONEMAN LIVE"), (["Meltic"], "Meltic 1ST ANNIVERSARY ONEMAN LIVE"))


class Html(unittest.TestCase):
    def test_html_and_links(self):
        raw = ('【A】<br />2026.12.31<span class="url-icon"><img alt="[打call]" src="x"></span>'
               '<a href="https://weibo.cn/sinaurl?u=https%3A%2F%2Fwww.showstart.com%2Fevent%2F123">网页链接</a>'
               '<a href="https://m.weibo.cn/n/abc">@abc</a>')
        self.assertIn("2026.12.31 网页链接", html_to_text(raw))
        self.assertEqual(extract_links(raw), ["https://www.showstart.com/event/123"])


class Merge(unittest.TestCase):
    def test_which_ticket_the_sale_time_is_for(self):
        at = dt.datetime(2026, 12, 28, 19, 50)
        show = "某某公演\n2026.12.31 OPEN 21:50 START 22:00\n地点:某某剧场\n"
        for tail, want in (("普通票:💰无料入场!!!\nVIP🎫:💰277\nVIP开售时间:12.29 21:00(VIP番号入场)", "VIP票"), ("优先票 128\n普通票 68\n优先票 12.29 20:00开售", "优先票"),
                           ("预售票 68\n现场票 88\n预售票开票时间:12.29 20:00", None), ("普通票 68\nVIP票 128\n开票时间:12.29 20:00", None), ("普通票 44|VIP票 298(开票时间:12.29 20:00)", None)):
            e, = parser.parse_post(parser.normalize(show + tail), at)
            self.assertEqual((e["sale_at"][:10], e.get("sale_for")), ("2026-12-29", want), tail)

    def test_whose_birthday_it_is(self):
        self.assertTrue(feted("黑塔生诞祭", "黑塔Kuroto Birthday Live 2027")); self.assertTrue(feted("波子汽水二周年om", "【波子汽水 2nd Anniversary Live】"))
        self.assertFalse(feted("黑塔生诞祭", "鱼鱼生诞祭")); self.assertFalse(feted("梦梦一周年", "梦梦生诞祭")); self.assertFalse(feted("Rio生诞祭", "Riona生诞祭"))
        self.assertIsNone(feted("黑塔生诞祭", "冬日公演 Vol.3")); self.assertIsNone(feted("一周年纪念公演", "一周年纪念公演"))
        self.assertFalse(feted("2027黑塔生诞祭", "2027鱼鱼生诞祭")); self.assertTrue(feted("鱿鱼&蜗牛合同生诞祭", "蜗牛Wowo&桃子 Birthday Live"))
        self.assertEqual((fete("呼吸—2026小角生诞祭"), fete("小绒&豆腐&袭&鱼籽生日SP"), fete("TiARA FES VOL.25 X 小藻生日SP")), ({True: {"小角"}}, {True: {"小绒", "豆腐", "鱼籽"}}, {True: {"小藻"}}))
        day = lambda a, b: same_event(*({"title": t, "date": "2027-01-09", "city": "北京", "venue": None, "start": None, "open": None, "lineup": [], "sources": []} for t in (a, b)))
        self.assertFalse(day("2026小角生诞祭", "2026小雪生诞祭")); self.assertFalse(day("白夜预言 1st Anniversary Oneman Live", "ReRa 1st Anniversary ONEMAN LIVE"))
        self.assertFalse(day("黑塔生诞祭~昼~", "黑塔Kuroto Birthday ~夜~")); self.assertFalse(day("黑塔生诞祭 Day Time", "黑塔生诞祭 Night Time")); self.assertTrue(day("圣诞之夜 黑塔生诞祭", "黑塔生诞祭"))

    def test_the_hall_and_the_group_call_it_by_different_names(self):
        a = {"title": "KISS THE YEAR", "date": "2027-01-01", "city": "上海", "venue": "百联南方4楼星光厂", "open": None, "start": "19:00", "end": "21:00", "lineup": ["一骑当千Alpha", "Beta"], "sources": []}
        b = {**a, "title": "Alpha专场", "lineup": ["Alpha", "Beta", "Gamma"]}
        self.assertTrue(same_event(a, b))
        self.assertFalse(same_event(a, {**b, "end": "22:00"})); self.assertFalse(same_event(a, {**b, "lineup": ["Gamma"]}))

    def test_same_event_across_sources(self):
        a = parse_post(NEMULESS, POSTED)[0]
        b = dict(a, title="Nemuless IDOL World Day1", city="广州", lineup=[])  # 秀动上的写法
        c = dict(a, title="完全不同的公演", lineup=["X", "Y", "Z"])
        self.assertTrue(same_event(a, b))
        self.assertFalse(same_event(a, c))

    def test_a_group_at_a_convention_is_the_convention_show(self):
        a = dict(parse_post(NEMULESS, POSTED)[0], title="萌卡动漫展", venue="长沙红星国际会展中心", start="12:20", open=None, city="长沙", lineup=[])
        for t, same in (("第56届萌卡动漫展", True), ("长沙萌卡漫展", True), ("40th长沙米卡漫展", False), ("长沙漫展", False)):  # 同城同一天的同一个漫展，各家写的名字长短不一
            self.assertEqual(same_event(dict(a, start=None, venue="甲馆"), dict(a, title=t, venue="乙馆二层4号馆", start=None)), same)
        b = dict(a, title="春意渐浓Harumeku第一次漫展拼盘", venue="萌卡动漫展(长沙红星国际会展中心)", start=None)
        self.assertTrue(same_event(a, b) and same_event(b, a))
        self.assertFalse(same_event(a, dict(b, date="2099-01-01")))
        c = dict(a, title="萌卡动漫展 偶像拼盘", start=None)  # 漫展那边改了名字，还是同一场
        self.assertTrue(same_event(c, b) and same_event(b, c))
        self.assertFalse(same_event(dict(c, title="米卡动漫展 偶像拼盘"), b))
        self.assertFalse(same_event(c, dict(b, city="武汉")))

    def test_a_grand_meet_is_a_show(self):
        """「大特典会」也是一场活动的名字；一个人说「参加特典会」不是。"""
        [e] = parse_post("【情报解禁】\nStarry SH 冬日大特典会\n开催决定❗️❗️\n\n📅2027.1.1\n📌又又中心\n🏬上海市长宁区长宁路823号(中山公园地铁站8号口旁)\n\n转+关抽50*2", dt.datetime(2026, 12, 29, 21), keep_schedule=True, own=True)
        self.assertEqual((e["title"], e["date"], e["city"], {e["venue"][:4]}), ("Starry SH 冬日大特典会", "2027-01-01", "上海", {"又又中心"}))
        self.assertEqual(parse_post("第一次参加特典会\n2027.1.1\n又又中心", dt.datetime(2026, 12, 29, 21), keep_schedule=True, own=True), [])

    def test_her_own_off_party_under_a_joke(self):
        """开头是玩笑话，下面才是「20261231 甲甲跨年off会 紧急开催!」。票价单独一个小数也认，「🎫 12.31」是日子。"""
        text = "×××甲甲 2.0.2.7版本更新中……×××\n\n▓▓▓▓▓100%加载完成!\n20261231 甲甲跨年off会 紧急开催!\n\n🎫:💰20.27\n开售时间:2026年12月31日12:00\n⏰:2026/12/31 22:30(根据现场情况调整,有延后可能)\n📍:购票后通知"
        got = parse_post(text, dt.datetime(2026, 12, 30, 22), own=True)
        self.assertEqual([(e["title"], e["date"], e["start"], e["prices"], e["sale_at"]) for e in got], [("甲甲跨年off会", "2026-12-31", "22:30", [{"name": "票价", "price": 20.27}], "2026-12-31T12:00")])
        self.assertEqual([find_prices(t) for t in ("🎫 12.31", "🎫:78/88\n", "🎫:💰20")], [[], [{"name": "票价", "price": 78}, {"name": "票价", "price": 88}], [{"name": "票价", "price": 20}]])

    def test_first_show_written_after_the_account(self):
        """名单里一行「@甲团_Official ✨【初披露】」：照样收。账号改成「甲-乙-丙-丁_Abc公式」：横线是花样。"""
        text = "🥂 某某 Time 🥂\n\n🏮 年末特別公演\n\n📅 2026.12.31(木)\n📍 成都市锦江区某某购物中心7F 某某剧场\n\n▍主舞台出演阵容(按演出顺序)\n\n@爱-意-甲-乙_Abc公式 \n@甲甲团_Official\n@NEiRO_Official ✨【初披露】\n@乙乙团\n\n※ 本场设有两个演出区域,请注意各团体的演出时间及地点。"
        got = parse_post(text, dt.datetime(2026, 12, 30, 23), own=True, keep_schedule=True)
        self.assertEqual([e["lineup"] for e in got], [["爱意甲乙_Abc公式", "甲甲团", "NEiRO", "乙乙团"]])
        self.assertEqual(split_names("@甲甲团\n@NEiRO_Official ✨初披露\n@丁丁团 【新体制】"), ["甲甲团", "NEiRO", "丁丁团"])

    def test_the_place_is_empty_and_the_lace_is_not_a_name(self):
        """「演出地址: 🎀衣装:」：地址空着，「衣装」是下一栏；「ღ᭄ꦿ꯭演出情报ღ᭄ꦿ꯭」两边是花边。"""
        self.assertIsNone(parser.clean_venue("🎀衣装:"))
        self.assertEqual(parser.clean_venue("衣装街剧场"), "衣装街剧场")
        self.assertEqual(parser.clean_venue("某某艺术空间(mini厅)成都市武侯区某某路8号A座3层"), "某某艺术空间(mini厅) 成都市武侯区某某路8号A座3层")
        self.assertEqual(parser.normalize("—ღ᭄ꦿ꯭演出情报ღ᭄ꦿ꯭—").strip("— "), "演出情报")
        self.assertEqual(clean_title("某某live元旦晚会|ʚ话剧·天鹅之歌"), "某某live元旦晚会|话剧·天鹅之歌")
        self.assertEqual([e["title"] for e in parse_post("♡ʚ某地也有偶像拼盘Live!ɞ♡\n时间:2027年1月1日\n地点:长沙某某剧场\n出演:甲团、乙团、丙团", dt.datetime(2026, 12, 20), own=True, keep_schedule=True)], ["某地也有偶像拼盘Live!"])
        text = "———ღ᭄ꦿ꯭演出情报ღ᭄ꦿ꯭———\n出席成员:三日💛🩵\n演出时间:\n12.31 19:10-19:30\n\n演出地址: 🎀衣装:\n12.31 天府红冰室 自搭jk\n1.1 不歪艺术空间pro厅 新年服\n特典时间:平特+终特\n"
        self.assertEqual(parse_post(text, dt.datetime(2026, 12, 30, 22), own=True), [])

    def test_the_name_is_above_the_day(self):
        """团体通告一段一场：日期上面一行「『某某·新次元嘉年华』➡️…」是这一场的名字；「📍演出地点:(in.金华)某某公社」括号里是城市。"""
        day = lambda name, d, at: f"———🎤演出预告🎤———\n{name}\n⏰演出日期:{d}\n📍演出地点:{at}\n⭐出席成员:甲甲、乙乙\n🕑演出时间:19:20-20:00\n🕒特典时间:20:15开始\n\n"
        got = lambda *a: [(e["date"], e["title"], e["city"], e["venue"], e["start"]) for e in feasts(day(*a), dt.date(2026, 12, 30), "甲团", {})]
        self.assertEqual(got("『某拖61工社·新次元嘉年华』➡️4 【跨年来 - 某某文化】 网页链接", "2027.01.01", "(in.金华)永康市某拖61公社"), [("2027-01-01", "某拖61工社·新次元嘉年华", "金华", "永康市某拖61公社", "19:20")])
        self.assertEqual([got(x, "2027.01.01", "(in.金华)某拖61公社")[0][1] for x in ("【本周行程安排】", "【1.1 周五】", "———")], ["甲团 某拖61公社演出"] * 3)

    def test_the_place_is_called_the_hall(self):
        """团体行程里写「🏤会场:」的，跟「地点:」一样算。"""
        day = lambda d, t, at: f"【某某之夜】网页链接\n🗓️日期:{d}\n⏰演出时间:{t}\n🏤会场:{at}\n\n"
        text = "💫本周活动详情💫\n" + day("2026年12月31日", "21:05-21:25", "长宁区长宁路823号又又中心B1楼104 聚一场5号馆") + day("2027年1月2日", "13:20-13:40", "黄浦区南京西路2-68号新世界城12F 聚一场8号馆")
        self.assertEqual(parser.trips(text, dt.date(2026, 12, 30)), [("2026-12-31", "上海", "聚一场5号馆"), ("2027-01-02", "上海", "聚一场8号馆")])

    def test_the_stage_in_the_mall(self):
        """「天府红7F胜义冰室」「天府红购物中心7F」是同一个台子；单独写的「扩列」是重庆那家。"""
        at = dt.date(2026, 12, 29)
        for hall in ("天府红7F胜义冰室", "天府红7F 勝記冰室", "天府红购物中心7F", "天府红冰室", "(四)成都 冰室"):
            self.assertEqual(trips(f"一年的最后一秒一定要在一起!\n时间:12.31\n地点:{hall}\n电切见plq", at), [("2026-12-31", "成都", "胜记冰室")])
        self.assertEqual(trips("时间:12.31\n地点:天府红不歪LIVE", at), [("2026-12-31", "成都", "不歪艺术空间")])
        self.assertEqual(trips("时间:12.31\n地点:重庆扩列space", at), [("2026-12-31", "重庆", "扩列Space")])
        self.assertEqual(trips("12月31日(周四)\n梦境坐标:天府红7F勝記冰室\nLive时间:19:30\n\n1月1日(周五)\n梦境坐标:不歪Pro厅\nLive时间:TBA", at), [("2026-12-31", "成都", "胜记冰室"), ("2027-01-01", "成都", "不歪艺术空间")])
        self.assertEqual(trips("日程:2027-01-01\n演出时间:12:30-12:50\n停靠地点:不歪艺术空间(mini厅)\n特典时间:13:50-15:50\n\n日程:2027-01-02\n停靠地点:四川成都\n特典时间:2027-1-3 00:00-02:00", at), [("2027-01-01", "成都", "不歪艺术空间"), ("2027-01-02", "成都", None)])

    def test_the_day_of_a_convention(self):
        """一天一段的行程：漫展写在哪天那一段；全文只说了一天的，日期写在漫展名前面、后面都算。"""
        at = dt.date(2026, 12, 29)
        days = lambda t: [d for d, _ in fairs(t, at)]
        self.assertEqual(days("元旦行程\n1.1\n40th广州平行线漫展\n演出时间:13:00-13:20\n1.2\n???\n1.3\n某某见面会\n地点:深圳某某LIVE"), ["2027-01-01"])
        self.assertEqual(days("一起逛平行线动漫展\n📆2027.1.2📍郑州"), ["2027-01-02"])
        self.assertEqual(days("元旦行程\n1.1\n上海 某某剧场\n1.2\n北京 某某LIVE"), [])
        rule = "•················· ⭑·················•"
        self.assertEqual(days(f"本周行程\n【某某生日SP】\n时间:1月1日(五)\n地点:广州某某馆\n{rule}\n平行线漫展\n参与成员:💙🩵\n时间:1月2日(六)\n地点:某某博览馆\n{rule}"), ["2027-01-02"])  # 名字写在日期上面，中间有分隔线

    def test_one_group_written_two_ways(self):
        self.assertEqual(norm_name("SØNICIDE"), norm_name("SONICIDE"))
        self.assertEqual(split_names("STEP ONE\nSTEP-ONE第一歩\nMIX UP! 缤纷派\nMIXUP缤纷派\nREVEAL\nREVEAL#"), ["STEP ONE", "MIX UP! 缤纷派", "REVEAL"])
        self.assertEqual(split_names("PumpkinPuff\n🆕 華(初披露)\n终到站Terminus\n等"), ["PumpkinPuff", "華", "终到站Terminus"])
        self.assertEqual(split_names("夏二乘/華/等/PumpkinPuff"), ["夏二乘", "華", "PumpkinPuff"])
        shop = "https://k.youshop10.com/a"
        self.assertEqual([ticket_links(f"{t} 网页链接", [shop]) for t in ("DOKICLUB电切预约、周边", "门票预约")], [[], [shop]])  # 约的是切奇，不是票
        self.assertEqual(split_names("初雪\n初雪:小雪生诞SP\nREIDOL\nREIDOL 杏崎毕业SP"), ["初雪", "REIDOL"])
        self.assertEqual(split_names("閃光Meki / Lace Dream:Meika生诞sp"), ["閃光Meki", "Lace Dream"])
        self.assertEqual(split_names("Reset\nDream-Reset\nGlitch-Reset\nTwo\nSTARRY\nSTARRY48"), ["Reset", "Dream-Reset", "Glitch-Reset", "Two", "STARRY", "STARRY48"])

    def test_only_kaichang_is_the_start(self):
        self.assertEqual(find_times("⏰演出时间:2026.12.26(星期六) 14:15开场"), (None, "14:15"))
        self.assertEqual(find_times("▫️ 开场:12:40"), (None, "12:40"))
        self.assertEqual(find_times("开场12:30\n开演12:45"), ("12:30", "12:45"))
        self.assertEqual(find_times("OPEN 18:00"), ("18:00", None))

    def test_venue_in_a_sentence(self):
        self.assertEqual(find_venue("将于2026.12.31 20:00-21:30在@萌趣厂 举行"), "萌趣厂")
        self.assertIsNone(find_venue("我们在这里举行了第一次公演"))


class Approval(unittest.TestCase):
    """样本是按公开批文的常见字段拼的，不是抄来的真实批文。"""
    DOC = """上海市营业性演出准予许可决定
批文号：沪文演（2026）0000号
举办单位：某某文化传播有限公司
演出名称：冬日偶像拼盘
演员人数：30
演出场次：2
演出日期：2026年12月31日 至 2027年1月1日
演出场所：某某剧场C厅
演员名单：甲某 E12345678、乙某、丙某"""

    def test_fields(self):
        a = parse_approval(self.DOC)
        self.assertEqual((a["title"], a["organizer"], a["venue"]), ("冬日偶像拼盘", "某某文化传播有限公司", "某某剧场C厅"))
        self.assertEqual(a["dates"], ["2026-12-31", "2027-01-01"])
        self.assertEqual(a["performers"], ["甲某", "乙某", "丙某"])
        self.assertEqual(a["city"], "上海")

    def test_guangdong_layout(self):
        t = "演出名称\n “丛林嘉年华”\n \n举办单位\n 某某文化传媒有限公司\n证号\n 440600120013\n演员人数\n 35(人)\n入境停留日期\n 至共天\n本地演出日期\n 2027-01-03\n演出场所\n 广东省佛山市顺德区某体育场"
        a = parse_approval(t)
        self.assertEqual((a["title"], a["dates"], a["city"], a["doc_no"]), ("丛林嘉年华", ["2027-01-03"], "佛山", "440600120013"))

    def test_id_numbers_are_dropped(self):
        self.assertNotIn("E12345678", str(parse_approval(self.DOC)))

    def test_not_an_approval(self):
        self.assertIsNone(parse_approval("关于春节放假的通知"))

    def test_idol_score(self):
        known = {norm_name(x) for x in ("KiraNeko", "Seafoam")}
        self.assertGreaterEqual(idol_score("冬日拼盘", ["KiraNeko", "Seafoam", "X"], known, set())[0], 2)
        self.assertLess(idol_score("某交响音乐会", ["SIRIUS弦乐团"], known, {"七韵"})[0], 2)

    def test_overground_is_excluded(self):
        for t in ("SNH48 GROUP 偶像年度盛典", "CGT48-郑佳男 生诞祭 live", "乃木坂46 idol live", "天偶拼盘", "时代少年团 偶像派对"):
            self.assertTrue(is_overground(t), t)
            self.assertEqual(idol_score(t, [], set(), set())[0], 0, t)
        for t in ("绮丽偶像日mini Vol.248", "MUREBOSHI IDOL LIVE vol.48", "天空偶像日", "見えてるか? 4EYEZ"):
            self.assertFalse(is_overground(t), t)

    def test_singer_shows_need_more_than_the_word_idol(self):
        for t, who in (("ODD陈思键《失格 Fail As An Idol》巡演广州站", ["ODD陈思键"]), ("赵天杨《生诞苹果派》生日会", ["赵天杨"])):
            self.assertLess(idol_score(t, who, {norm_name("StarHoney")}, {"MOMENTIA"})[0], 2, t)
        for t in ("绮丽偶像日mini Vol.225", "Idol in FUZHOU Vol.75", "突如其来的 mini 偶像Live Vol.2 圣诞场", "YGG IDOL Fes -12.25专场-", "［MUREBOSHI IDOL LIVE vol.18]", "「银河Fes 09」地下偶像拼盘"):
            self.assertGreaterEqual(idol_score(t, [], set(), set())[0], 2, t)
        self.assertGreaterEqual(idol_score("「初雪」YUKII2026生诞祭", ["StarHoney"], {norm_name("StarHoney")}, set())[0], 2)

    def test_nostalgia_show_is_not_idol(self):
        self.assertEqual(idol_score("2026-2027跨年『千禧偶像回忆杀』演唱会|华语乐团黄金年代", [], set(), set())[0], 0)
        self.assertGreaterEqual(idol_score("冬日偶像拼盘，翻唱曲目见图", [], set(), set(), "冬日偶像拼盘")[0], 2)


class Organizers(unittest.TestCase):
    CROSSING = """【活动速览】👉「克珞星IDOL FES」VOL.14 温州

【转➕关,抽限定福利🎁】
开奖时间:1月1日 晚6点

时间:2027年1月2日下午14点30分
地点:温州市某某路1号

出演团体:
甲团、乙团、丙团
"""

    def test_chinese_clock_and_vol_after_bracket(self):
        e, = parse_post(self.CROSSING, POSTED)
        self.assertEqual((e["title"], e["date"], e["start"] or e["open"]), ("克珞星IDOL FES VOL.14", "2027-01-02", "14:30"))
        self.assertIn("19:30", normalize("晚上7点半"))
        self.assertEqual(normalize("加3点心意"), "加3点心意")

    def test_weekly_schedule_is_not_a_show(self):
        t = "【本周行程】\n12月26日(周六)\nOPEN 13:30 / START 14:00\n地点:某某LIVE\n预售 80 现场 100"
        self.assertEqual(parse_post(t, POSTED), [])
        for name in ("本周末演出情报", "本周yunion 演出安排", "活动情报/电切预约开启"):
            self.assertEqual(parse_post(t.replace("本周行程", name), POSTED), [], name)
        self.assertEqual(len(parse_post(t, POSTED, keep_schedule=True)), 1)  # 主催自己发的不能丢
        for name in ("冬日拼盘", "一周年纪念Live", "本周公主 idol live"):
            self.assertEqual(len(parse_post(t.replace("本周行程", name), POSTED)), 1, name)

    def test_merch_post_is_not_a_show(self):
        t = "【2026年纪念团T开售】\n12月26日(周六)\nOPEN 13:30\n地点:某某LIVE\n价格 80"
        self.assertEqual(parse_post(t, POSTED, keep_schedule=True), [])

    def test_anniversary_number_is_not_a_date(self):
        self.assertEqual(find_event_dates("某团1.5周年OneMan Live", POSTED.date()), [])

    def test_organizer_bio(self):
        for bio in ("PowerX次方偶像事务所", "北京 地下偶像拼盘主办方", "上海DreamFlyer偶像事务所｜旗下团体：HeartRaiders", "偶像活动主办厂牌 MOMENTIA"):
            self.assertTrue(is_organizer_bio(bio), bio)
        for bio in ("UFO偶像事务所旗下CKS偶像团成员", "造梦师厂牌虚拟偶像", "Freya舫事务所旗下地下偶像团体", "以上海为主进行live活动的王道系偶像团体", ""):
            self.assertFalse(is_organizer_bio(bio), bio)

    def test_members_are_not_groups(self):
        for head in ("出席成员:", "【参与成员】", "🔮出席成员(可能会有增加):"):
            self.assertEqual(find_lineup(normalize(f"{head}\n@莫莫Momo_甲团\n@果果Coco_甲团\n@圆圆Yuan_甲团")), [], head)
        self.assertEqual(find_lineup(normalize("成员微博\n@莫莫Momo-甲团\n@果果Coco-甲团\n@圆圆Yuan-甲团")), [])

    def test_hours_after_the_heading(self):
        self.assertEqual(find_lineup(normalize("🎤 出演 12:20〜12:40\n📸 終演後物販\n👗 蓝色主题私服")), [])
        self.assertEqual(find_lineup(normalize("⏰ 出演| 20:00 - 20:20\n👗 服装| 水手服")), [])

    def test_the_first_guest_keeps_his_at(self):
        self.assertEqual(find_lineup(normalize("💞演出嘉宾:@莫莫Momo @果果Coco")), ["莫莫Momo", "果果Coco"])

    def test_headings(self):
        self.assertEqual(find_lineup(normalize("参加地偶:\n🩷@甲团Alpha\n💜@ 乙团Beta")), ["甲团Alpha", "乙团Beta"])
        self.assertEqual(find_lineup(normalize("with:\n@甲团Alpha\n@乙团Beta_Official\n@丙团Gamma_official (Debut)")), ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        self.assertEqual(find_lineup(normalize("🧊出席小偶像名单(排名不代表演出顺序)\n甲团Alpha@甲团阿尔法_舞\n乙团Beta@乙团-BETA_Official\n丙团Gamma")), ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        self.assertEqual(find_lineup(normalize("甲团Alpha、乙团Beta、丙团Gamma、螢石 Delta 将共同参与本次特别企划。")), ["甲团Alpha", "乙团Beta", "丙团Gamma", "螢石 Delta"])

    def test_names_without_their_tails(self):
        self.assertEqual([clean_group(x) for x in ("Alpha(山东)", "MIRU(SH)", "甲团Alpha_official(28日限定)", "@甲团Alpha_Official (5日/6日)", "乙团Beta(仅27)", "丙团Gamma (排名不分先後)", "ゲスト:Delta☆Charm", "@甲团Alpha- (莫莫)", "戊团Echo_official (Debut)")],
                         ["Alpha", "MIRU", "甲团Alpha", "甲团Alpha", "乙团Beta", "丙团Gamma", "Delta☆Charm", "甲团Alpha", "戊团Echo"])
        self.assertEqual(split_names("甲团Alpha / 乙团Beta / 丙团Gamma 等。"), ["甲团Alpha", "乙团Beta", "丙团Gamma"])

    def test_two_on_a_line_that_lost_its_break(self):
        self.assertEqual(split_names("(温州)甲团Alpha@甲团Alpha_official(温州)乙团Beta@乙团Beta_Official"), ["甲团Alpha", "乙团Beta"])

    def test_words_are_not_groups(self):
        for text in ("┆ 通報 ┆ STAGE TIME", "本番", "SP", "开放电切", "链接见评论区"):
            self.assertEqual(split_names(text), [], text)


class ManyDates(unittest.TestCase):
    def test_the_past_is_left_out(self):
        """「【历史行程】」「—过往行程—」下面的都是演过的，后面又写「近期行程」的接着算。"""
        for head in ("【历史行程】", "—————过往行程—————", "▼往期行程▼", "2026【历史行程】网页链接", "已结束的行程", "往期活动一览❀", "♰.往 期 行 程.♰", "── ✧ 过 往 回 忆 ✧ ──"):
            self.assertEqual(parser.to_come(f"1.9 上海\n{head}\n1.1 上海 某某祭").strip(), "1.9 上海", head)
        self.assertEqual(parser.to_come("【过往行程】\n1.1 上海\n【近期行程】\n1.9 广州"), "【近期行程】\n1.9 广州")
        for s in ("历史行程见置顶\n1.1 上海", "【行程】\n1.1 上海", "── ✧ 近 期 行 程 ✧ ──\n1.1 上海"):
            self.assertEqual(parser.to_come(s), s)

    def test_the_label_is_not_the_place(self):
        """「📍 LIVE VENUE」写的是栏目，下一行才是地方。"""
        for v in ("📍 LIVE VENUE\n喜邻里商业中心", "📍 LIVE VENUE:喜邻里商业中心", "📍LIVE VENUE|喜邻里商业中心", "📍 LIVE VENUE 喜邻里商业中心", "LIVE VENUE\n📍喜邻里商业中心",
                  "🏟 LIVE VENUE\n喜邻里商业中心", "LIVE VENUE:\n喜邻里商业中心", "📍 PLACE:喜邻里商业中心", "📍地点 VENUE\n喜邻里商业中心"):
            t = f"📢『某某 Fes Vol.13』开催情报解禁!\n📆 2027.1.2(SAT)\n🪩 START 17:00\n{v}\n🎤 出演团体\n甲甲\n乙乙\n丙丙\n🎫 TICKET\n无料入场"
            self.assertEqual([(e["venue"], e["start"]) for e in parse_post(t, dt.datetime(2026, 12, 31, 12), "广州", own=True, keep_schedule=True)], [("喜邻里商业中心", "17:00")], v)
        t = "『某某 Fes Vol.13』\n2027.1.2\n📍 LIVE VENUE\n🎤 出演团体\n甲甲\n乙乙\n丙丙"
        self.assertNotIn("VENUE", str([e["venue"] for e in parse_post(t, dt.datetime(2026, 12, 31, 12), "广州", own=True, keep_schedule=True)]))

    def test_headings_spread_out(self):
        """「✧ 近 期 行 程 ✧」合成一个词；一行三个单字的名字不动。"""
        self.assertEqual(parser.tighten("── ✧ 近 期 行 程 ✧ ──\n雾 雪 月\n【特 典 情 报】"), "── ✧ 近期行程 ✧ ──\n雾 雪 月\n【特典情报】")

    def test_where_everybody_meets(self):
        """「特典会开始 23:00」下面「特典会位置 舞台附近」：中间是空格，也是在哪里。"""
        for t in ("特典会位置 舞台附近", "特典会位置:舞台附近", "📍特典地点 某某咖啡内"):
            self.assertEqual(parser.one_perk(f"开场 21:30\n特典会开始 23:00\n{t}", "21:30"), [1380, None, t.split(" " if " " in t else ":")[1]], t)

    """一条帖子写了好几天、好几个城市。"""

    def rows(self, text, *keys):
        return [tuple(e[k] for k in keys) for e in parse_post(text, dt.datetime(2026, 12, 25, 12))]

    def test_each_stop_of_a_tour_keeps_its_own_city(self):
        for text in ("「星光TOUR」官宣!\n\n📅2027年1月9日 上海站\n📍新世界树剧场\nOPEN 18:30 START 19:00\n\n📅2027年1月23日 广州站\n📍MAO Livehouse 中大一号馆\nOPEN 18:30 START 19:00\n\n预售票 88 / 当日票 108",
                     "「星光TOUR」官宣!\n\n—上海公演—\n📅2027年1月9日\n📍新世界树剧场\nOPEN 18:30 START 19:00\n\n—广州公演—\n📅2027年1月23日\n📍MAO Livehouse\nOPEN 18:30 START 19:00"):
            self.assertEqual(self.rows(text, "date", "city"), [("2027-01-09", "上海"), ("2027-01-23", "广州")])

    def test_a_column_name_over_a_list_of_days(self):
        text = ("【星光厂live情报】新年特别场\n\n🆓无料观演!\n1.1专场含无料自助餐\n\n1.1 Alpha专场 19:00-21:00\n嘉宾团队 \nBeta \nGamma\n\n1.2 偶像日\n15:00-15:15 小夜Yoru\n15:15-15:30 Alpha\n15:30-15:45 Beta\n"
                "\n1.3 偶像日\n15:00-15:15 Alpha\n15:15-15:30 Delta\n15:30-15:45 Gamma\n\n地址:闵行区百联南方2区4楼星光厂")
        self.assertEqual([(e["date"], e["title"], e["start"], e["end"], e["lineup"]) for e in parse_post(text, dt.datetime(2026, 12, 30, 14), own=True, keep_schedule=True)], [
            ("2027-01-01", "Alpha专场", "19:00", "21:00", ["Alpha", "Beta", "Gamma"]),
            ("2027-01-02", "星光厂 新年特别场", "15:00", "15:45", ["小夜Yoru", "Alpha", "Beta"]),
            ("2027-01-03", "星光厂 新年特别场", "15:00", "15:45", ["Alpha", "Delta", "Gamma"])])

    def test_a_hall_is_not_a_show_name(self):
        self.assertEqual(self.rows("【Shikisai 新春两日】情报公开!\n📅2027年1月9日(六)-1月10日(日)\n📍广州·粤發Live\nOPEN 11:20 START 11:40\n🎫预售票75元 现场票90元", "date", "title"),
                         [("2027-01-09", "Shikisai 新春两日"), ("2027-01-10", "Shikisai 新春两日")])

    def test_one_line_per_show(self):
        self.assertEqual(self.rows("1月演出情报🎀\n1.2(六) 广州·音乐唐人馆【Shikisai Vol.6】OPEN 12:00 START 12:20\n1.9(六) 广州·喜邻里【MINERAL IDOL LIVE Vol.30】OPEN 18:50 START 19:00\n票务:秀动", "date", "title", "start"),
                         [("2027-01-02", "Shikisai Vol.6", "12:20"), ("2027-01-09", "MINERAL IDOL LIVE Vol.30", "19:00")])

    def test_two_shows_on_one_day(self):
        self.assertEqual(self.rows("【Shikisai Vol.5】\n📅2027年1月1日 OPEN 12:00 START 12:20\n📍广州·粤發Live\n🎫预售票75元\n\n【MINERAL IDOL LIVE Vol.29】\n📅2027年1月1日 OPEN 18:50 START 19:00\n📍喜邻里商业中心5F\n🎫票价38元", "title", "start"),
                         [("Shikisai Vol.5", "12:20"), ("MINERAL IDOL LIVE Vol.29", "19:00")])

    def test_city_and_name_of_each_stop(self):
        for text, want in (
            ("拼盘情报\n1月9日(六) 来自上海的团体参演!\n📍广州·喜邻里\nOPEN 18:30 START 19:00\n1月10日(日) 续演\n📍广州·喜邻里\nOPEN 18:30 START 19:00\n预售票 58", ["广州", "广州"]),
            ("霜降TOUR 2027\n\n【上海公演】\n2027年1月9日(六)\n会场:瓦肆\nOPEN 18:30 START 19:00\n\n【广州公演】\n2027年1月23日(六)\n会场:声音共和\nOPEN 18:30 START 19:00\n\n预售票 88", ["上海", "广州"]),
            ("【霜降 TOUR】\n1月9日(六) 上海\n📍瓦肆\nOPEN 18:30 START 19:00\n1月23日(六) 广州\n时间场地后续公布\n预售票:88元", ["上海", "广州"])):
            rows = self.rows(text, "city", "title")
            self.assertEqual([c for c, _ in rows], want, text)
            self.assertFalse([n for _, n in rows if "公演" in n], rows)

    def test_names_on_the_date_line(self):
        text = "1月公演情报\n1月2日(六) %s\n📍广州·喜邻里\nOPEN 18:30 START 19:00\n1月9日(六) %s\n📍广州·喜邻里\nOPEN 18:30 START 19:00\n预售票 58"
        for names in (("圣诞特别LIVE", "新年LIVE"), ("ANNYX LIVE", "Rever Live")):
            self.assertEqual(self.rows(text % names, "title"), [(n,) for n in names])
        self.assertNotIn(("已售罄",), self.rows("1月情报\n1.2(六) 广州·喜邻里【已售罄】OPEN 12:00 START 12:20\n1.9(六) 广州·粤發Live【霜降之夜】OPEN 18:50 START 19:00\n票务:秀动", "title"))

    def test_handshake_slot_is_not_a_second_show(self):
        self.assertEqual(self.rows("【霜降 Vol.5】\n📅2027年1月1日 OPEN 12:00 START 12:20\n📍广州·粤發Live\n🎫预售票75元\n【特典会 A场】\n📅1月1日 13:30-14:00", "title"), [("霜降 Vol.5",)])

    def test_a_date_with_nothing_else_is_not_another_show(self):
        first = "【绮丽偶像日GZ Vol.21】\n📅2026年12月30日(三)\n📍广州市海珠区南洲路154号侨建大厦2F SDLivehouse(南馆)\nOPEN 18:30 START 19:00\n🎫普通票58\n\n"
        for tail in ("📅2027年1月9日(六)\n广州再见!", "——————&——————\n1.9\n暂定"):
            self.assertEqual(self.rows(first + tail, "date"), [("2026-12-30",)], tail)
        self.assertEqual(self.rows("这个账号真不是客服号,但看到会回。\n旗下团体:\n@Party2x \n@拡散性Eclipa\n预计举办活动日期:\n\n2026.12.26\n2027.1.9", "date", "title"), [])

    def test_the_day_of_a_draw_is_not_a_show(self):
        """「12月21日抽2人」「抽1位…12月23日晚上开」「(12月30日中午 12:00 开)」：都是开奖的日子。"""
        for more in ("🧱➕🥫➕评 ,12月30日抽本场5寸团切*1。", "🥫+🧱,12月30日手抽5位幸运观测员", "🧱关注转发,12月30日抽2人各送门票一张", "🧱关+转抽1位送预售票,12月30日晚上开", "转发抽3位送特典券(12月30日中午 12:00 开)", "转发抽3位送特典券(12月30日下午 15:00 开)"):
            self.assertEqual(self.rows(f"【霜降之夜】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n{more}", "date"), [("2027-01-09",)], more)
        self.assertEqual([str(d) for _, d in find_event_dates("【霜降之夜】\n1月9日晚上开演", dt.date(2026, 12, 25))], ["2027-01-09"])

    def test_sale_times_listed_by_day(self):
        """「开票时间:」下面一天一行，截止写成「中午12点前」：都不是演出日，票价也不能被它们分走。"""
        got = self.rows("【某某祭】\n📅2027年1月9日(六)-1月10日(日)\n📍广州·粤發Live\n🎫预售票75元\n\n📅开票时间:\n9日:2026/12/30 19:00\n10日:2026/12/31 19:00\n\n投稿请于1月6日中午12点前私信联系", "date", "prices")
        self.assertEqual([(d, [p["price"] for p in x]) for d, x in got], [("2027-01-09", [75]), ("2027-01-10", [75])])

    def test_meet_and_greet_hours_listed_by_day(self):
        """「特典时间:」下面一天一行：那两天前面写过开演了，这是特典会几点。前面没写过的，仍然是一场。"""
        self.assertEqual(self.rows("【霜降生诞祭】\n⏰演出时间:\n2027.1.9(六)| OPEN 20:15 & START 20:30\n2027.1.10(日)| OPEN 14:15 & START 14:30\n📍广州·粤發Live\n\n特典时间:\n1.9 23:10-24:30 前20min为VIP提前入场时间\n1.10 19:10-20:40 前20min为VIP提前入场时间", "date", "open", "start"),
                         [("2027-01-09", "20:15", "20:30"), ("2027-01-10", "14:15", "14:30")])
        self.assertEqual(self.rows("【霜降特典会】\n📍广州·粤發Live\n特典时间:\n1.9 14:00-16:00", "date"), [("2027-01-09",)])

    def test_free_entry_said_once_for_every_day(self):
        """「(无料入场)」写在开头，下面一天一段：每一天都免费。开头写了票价的不算。"""
        days = "⏰1月9日·Live 时间:\n【19:50】:入场\n【20:00-20:20】:甲团\n\n⏰1月10日·Live 时间:\n【20:20】:入场\n【20:30-20:50】:甲团\n\n🏠地点:四川省成都市成华区某某剧场"
        self.assertEqual(self.rows("🎄圣诞之夜🍎\n(无料入场)!\n\n" + days, "date", "tags"), [("2027-01-09", ["免费"]), ("2027-01-10", ["免费"])])
        self.assertEqual(self.rows("🎄圣诞之夜🍎\n预售票68元,会员免费入场\n\n" + days, "date", "tags"), [("2027-01-09", []), ("2027-01-10", [])])

    def test_a_countdown_that_ends_next_year(self):
        """「12.31(周四) 19:30-1.1(周五) 00:30」：跨年的一场，后面那个日期是散场。"""
        for text, start in (("⏰2026.12.31(周四) 19:30-2027.1.1(周五) 00:30", "19:30"), ("⏰时间:2026年12月31日(周四)16:30-2027年1月1日 01:00", "16:30")):
            self.assertEqual(self.rows(f"【甲乙跨年祭】\n{text}\n📍广州·粤發Live", "date", "start"), [("2026-12-31", start)])

    def test_three_days_in_a_row_or_not(self):
        """「1日、2日、3日」三天都有；「1日、3日」只有写着的两天；「1日-3日」是连着三天。"""
        for text, want in (("1月1日、2日、3日", "123"), ("1月1日、3日", "13"), ("1月1日-3日", "123"), ("1月1日(五)、2日(六)、3日(日)", "123")):
            self.assertEqual([d for d, in self.rows(f"【某某祭】\n日期:2027年{text}\n📍广州·粤發Live\nSTART 19:00", "date")], [f"2027-01-0{x}" for x in want], text)

    def test_a_name_in_brackets_right_under_its_date(self):
        """一条写两天，日期自己占一行，下一行只有【演出名】：第二天有自己的名字，不套用第一天的。"""
        show = "\n网页链接\n\n👤出演成员:❤️甲🤍乙\n🎤演出地址:%s\n\n⏰演出时间:%s\n⌚️特典时间:12:45-14:15\n"
        got = parse_post("✧ 甲团 演出安排 ✧\n12.31\n【2026偶像之夜 in 上海】" + show % ("新世界树剧场", "20:05-20:30") + "\n——————&——————\n1.2\n【ULTIMATUM GAME & 小茜 Akane BIRTHDAY SPECIAL】" + show % ("上海·MAO Livehouse", "12:00-12:25"), dt.datetime(2026, 12, 25, 12))
        self.assertEqual([(e["date"], e["title"]) for e in got], [("2026-12-31", "2026偶像之夜 in 上海"), ("2027-01-02", "ULTIMATUM GAME & 小茜 Akane BIRTHDAY SPECIAL")])

    def test_a_week_of_one_group(self):
        """团体的「Yours 1.9-1.10活动情报」：一天一段，没写演的是哪一场。主催自己有帖子，和「本周行程」一样不收；写了演出名的那天照收。"""
        week = "Yours 2027.1.9-1.10活动情报\n\n1月9日\n📍广州·粤發Live\n演出时间 14:00-14:20\n特典时间 14:40-16:00\n\n1月10日%s\n📍广州·MAO Livehouse\n演出时间 15:00-15:20\n特典时间 15:40-17:00"
        self.assertEqual(self.rows(week % "", "date"), [])
        self.assertEqual(self.rows(week % "【霜降之夜】", "date", "title"), [("2027-01-10", "霜降之夜")])
        self.assertEqual(self.rows("【霜降之夜】\n📅2027年1月9日-1月10日\n📍广州·粤發Live\nSTART 19:00", "date"), [("2027-01-09",), ("2027-01-10",)])

    def test_numbered_days_in_a_schedule(self):
        """「【167】2026.12.27」下一行「【某某 】」：每一天用自己的演出名，不沿用上一天的。"""
        text = "演出情报\n\n【167】2026.12.27\n【 绮丽偶像日mini Vol.220】\n活动地址:上海市黄浦区南京西路2-68号新世界城12F\n演出时间:19:40 - 20:00\n\n【168】2026.12.28\n【 降雪预告 Vol.59 】\n活动地址:上海市闵行区虹许路731号\n演出时间:13:30 - 13:50\n\n【169】2026.12.30\n【绮丽偶像日mini 】\n活动地址:上海市黄浦区南京西路2-68号新世界城12F\n演出时间:14:20 - 14:40"
        self.assertEqual(self.rows(text, "date", "title"), [("2026-12-27", "绮丽偶像日mini Vol.220"), ("2026-12-28", "降雪预告 Vol.59"), ("2026-12-30", "绮丽偶像日mini")])

    def test_handshake_hours_listed_by_day(self):
        """两天的入场、开演写过了，后面「特典时间:」下面又按日子写钟点：不是又一场。"""
        text = "【1/24の人生-生诞前夜祭&生诞祭】\n\n演出时间:\n2026.12.28(一)| OPEN 20:15 & START 20:30\n2026.12.29(二)| OPEN 14:15 & START 14:30\n\n特典时间:\n12.28 23:10-24:30 前20min为VIP提前入场时间\n12.29 19:10-20:40 前20min为VIP提前入场时间\n\n活动地址:福州市台江区苍霞路13号"
        self.assertEqual(self.rows(text, "date", "open", "start"), [("2026-12-28", "20:15", "20:30"), ("2026-12-29", "14:15", "14:30")])

    def test_a_day_never_borrows_from_the_next(self):
        a, b = host("甲乙偶像祭 两天连办\n\n📅12月24日 甲乙偶像祭 Vol.1\n场地时间后续公开\n\n📅12月26日 甲乙偶像祭 Vol.2\n地点:育音堂\nOPEN 14:00 START 14:30\n预售:88元")
        self.assertEqual((a["open"], a["start"], a["venue"], a["prices"]), (None, None, None, []))
        self.assertEqual((b["open"], b["start"], b["venue"], [p["price"] for p in b["prices"]]), ("14:00", "14:30", "育音堂", [88]))

    def test_the_whole_title_stays_with_its_own_day(self):
        out = team("【甲团Alpha 周末演出】\n2026年12月19日(周六)\n甲乙FES Vol.3网页链接\n地点:新世界树剧场\n\n2026年12月20日(周日)\n丙丁偶像纪 Vol.8.0「新月」网页链接\n地点:聚一场8号馆")
        self.assertEqual(col(out, "date", "title"), [("2026-12-19", "甲乙FES Vol.3"), ("2026-12-20", "丙丁偶像纪 Vol.8.0「新月」")])

    def test_a_name_field_names_the_day(self):
        out = team("甲团Alpha ·演出情报\n📅日期:2026年12月26日\n🎫活动:甲乙IDOL Fes -12.26场-\n📍地点:新世界树剧场\n\n📅日期:2026年12月27日\n🎫活动:丙丁FES. SHANGHAI VOL.01\n📍地点:上海MAO Livehouse\n\n"
                   "📅日期:2026年12月27日\n🎫活动:戊己偶像日mini Vol.2\n📍地点:聚一场8号馆")
        self.assertEqual(col(out, "date", "title"), [("2026-12-26", "甲乙IDOL Fes -12.26场"), ("2026-12-27", "丙丁FES. SHANGHAI VOL.01"), ("2026-12-27", "戊己偶像日mini Vol.2")])
        e, = team("甲团Alpha次回演出情报\n◆场次:南京 ✨甲乙Festival 2026✨\n◆时间:2026.12.19(周六)\n◆地点:南京1701 Livehouse")
        self.assertEqual((e["title"], e["city"]), ("甲乙Festival 2026", "南京"))

    def test_a_name_above_each_date(self):
        out = host("甲乙偶像纪主催活动情报\n\n🏰甲乙之巅 Vol.2前夜祭 —— 风起\n📅 时间:2026.12.19 OPEN 18:45 START 19:00\n📍地点:北京梓驿Space\n\n🏰甲乙之巅 Vol.2 —— 云涌\n📅 时间:2026.12.20 OPEN 10:50 START 11:00\n📍地点:北京门空间")
        self.assertEqual(col(out, "date", "title", "start"), [("2026-12-19", "甲乙之巅 Vol.2前夜祭 —— 风起", "19:00"), ("2026-12-20", "甲乙之巅 Vol.2 —— 云涌", "11:00")])

    def test_what_is_written_once_after_two_days_is_for_both(self):
        out = host("💫「甲乙Fes Mini」地下偶像拼盘\n场地:元气次元站(长沙市天心区)\n\n✨2026年12月19日(周六)\n🕑开场:13:30 / 开演:13:40\n\n✨2026年12月20日(周日)\n🕑开场:13:10 / 开演:13:20\n\n"
                   "✨演出嘉宾团队:\n@甲团Alpha_Official (19日/20日)\n@乙团Beta_official (19日/20日)\n@丙团Gamma (19日/20日)\n@丁团Delta(20日限定)\n\n🎫 本场无料观演")
        self.assertEqual(col(out, "lineup"), [["甲团Alpha", "乙团Beta", "丙团Gamma"], ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"]])
        self.assertEqual(col(out, "start"), ["13:40", "13:20"])
        self.assertTrue(all("免费" in e["tags"] for e in out))

    def test_days_at_the_head_of_a_line(self):
        a, b = host("🎶【甲乙Fes 北京 Vol 1.0 前夜】\n📅演出时间:2026/12/19 (SAT)\n🕔OPEN:16:30\n🕔START:17:00\n📍地点:WeShow Live(北京市朝阳区)\n\n🎶【甲乙Fes 北京 Vol 1.0】\n📅演出时间:2026/12/20 (SUN)\n🕙OPEN:09:45\n🕙START:10:00\n📍地点:东三Live乐游园(北京市朝阳区)\n\n"
                    "📅开票时间:\n19日:2026/12/12 19:00\n20日:2026/12/13 19:00\n\n🎫门票种类:\n2026/12/19\n预售:108元/现场:128元\n\n2026/12/20\n预售:128元/现场:158元\n\n"
                    "演出团队:\n19&20日:甲团Alpha/乙团Beta/丙团Gamma\n\n仅20日:丁团Delta/戊团Echo")
        self.assertEqual((a["lineup"], b["lineup"]), (["甲团Alpha", "乙团Beta", "丙团Gamma"], ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Echo"]))
        self.assertEqual((a["sale_at"], b["sale_at"]), ("2026-12-12T19:00", "2026-12-13T19:00"))
        self.assertEqual([[p["price"] for p in e["prices"]] for e in (a, b)], [[108, 128], [128, 158]])

    def test_columns_marked_with_a_date(self):
        a, b = host("『甲团生诞前夜祭&生诞祭』\n2026.12.18 OPEN 20:15 START 20:30\n2026.12.19 OPEN 14:15 START 14:30\n地点:福州回响福气厂\n⚠️12.18参演团体:甲团Alpha / 乙团Beta / 丙团Gamma\n⚠️12.19参演团体:甲团Alpha / 丁团Delta / 戊团Echo / 己团Foxy\n"
                    "票务信息:\n12.18 全场票 ￥47 / VIP票 ￥77\n12.19 预售票 ￥67 / 现场票￥77")
        self.assertEqual(col([a, b], "date", "start"), [("2026-12-18", "20:30"), ("2026-12-19", "14:30")])
        self.assertEqual((len(a["lineup"]), len(b["lineup"])), (3, 4))
        self.assertEqual([[p["price"] for p in e["prices"]] for e in (a, b)], [[47, 77], [67, 77]])

    def test_shared_hours_and_a_hall_for_each_day(self):
        out = host("Start甲乙Idol Fes FUYU\n🗓 日期:2026年12月19日-12月20日 OPEN13:30 START14:00\n🏟 地点:西安市曲江新区创意谷展演中心\n\n12.19(六)西演SPACE·车库LIVE(入口后右侧)\n12.20(日)西演SPACE·B2 LIVE(入口后左侧)")
        self.assertEqual(col(out, "date", "open", "start", "city"), [("2026-12-19", "13:30", "14:00", "西安"), ("2026-12-20", "13:30", "14:00", "西安")])
        self.assertEqual([("车库LIVE" in a["venue"], "B2 LIVE" in b["venue"]) for a, b in [out]], [(True, True)])

    def test_two_sessions_each_with_its_own(self):
        out = host("【POP甲乙 LIVE IN WINTER VOL8】\n日期:2026年12月19日-20日\n时间:开场 12:00 / 开演 12:40(白天场)\n开场 17:30 / 开演 18:00(夜场)\n地点:香港CHAMAME\nADV:300+1D(人民币270)+1D,DOOR:350+1D(人民币315)+1D\n[所有出演嘉宾/表演团体]:甲团Alpha (JP)/乙团Beta (SH)/丙团Gamma (GZ)")
        self.assertEqual(col(out, "date", "day", "start"), [("2026-12-19", "日场", "12:40"), ("2026-12-19", "夜场", "18:00"), ("2026-12-20", "日场", "12:40"), ("2026-12-20", "夜场", "18:00")])
        self.assertTrue(all(e["lineup"] == ["甲团Alpha", "乙团Beta", "丙团Gamma"] and [(p["price"], p["cur"]) for p in e["prices"]] == [(300, "HK$"), (350, "HK$")] for e in out))

    def test_the_other_days_of_a_fair(self):
        out = host("【暑假甲乙动漫展地偶演出专场】\n📆时间:2026年12月18-20日\n地点:长沙国际会展中心\n\n【12月19日】\n@甲团Alpha\n@乙团Beta\n\n【12月20日】\n@丙团Gamma\n@丁团Delta\n@戊团Echo\n\n【策划执行】\n@某某iDols")
        self.assertEqual(col(out, "date", "lineup"), [("2026-12-19", ["甲团Alpha", "乙团Beta"]), ("2026-12-20", ["丙团Gamma", "丁团Delta", "戊团Echo"])])

    def test_days_gone_by_are_cut_first(self):
        out = host("2026.12.12【甲团生诞祭】福州回响福气场\n预售:58元\n\n12.20 厦门【7.in 甲乙 Vol.10.0】\n地点:厦门瑞景商业广场", dt.datetime(2026, 12, 15, 12, 0))
        self.assertEqual(col(out, "date", "title", "city", "prices"), [("2026-12-20", "7.in 甲乙 Vol.10.0", "厦门", [])])


class Details(unittest.TestCase):
    def one(self, text):
        e, = parse_post(text, dt.datetime(2026, 12, 25, 12))
        return e

    def test_status_that_is_not_about_this_show(self):
        base = "【霜降之夜】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n"
        for more, want in (("购票须知:除演出取消外,门票一经售出概不退换", None), ("现场票:78元\n预售票已售罄,现场票当日贩售", None), ("预售票已售罄", "soldout"), ("非常抱歉,演出取消", "cancelled")):
            self.assertEqual(self.one(base + more)["status"], want, more)
        for more, want in (("预售票:38元 已售罄\n无现场票", "soldout"), ("预售票已售罄,现场票视情况开放", "soldout"), ("因不可抗力导致演出取消或延期,主办方不承担责任", None)):
            self.assertEqual(self.one(base + more)["status"], want, more)
        both = parse_post("【霜降TOUR】\n【重要通知】深圳站因故取消,广州站照常举行\n📅2027年1月9日 广州站\n📍粤發Live\nSTART 19:00\n📅2027年1月16日 深圳站\n📍九序音乐中心\nSTART 19:00\n预售票 88", dt.datetime(2026, 12, 25, 12))
        self.assertEqual({e["city"]: e["status"] for e in both}, {"广州": None, "深圳": "cancelled"})
        moved = parse_post("延期公告\n原定于2026年12月30日举办的「霜降之夜」因场地原因,现延期至2027年1月17日举办。\n📍广州·粤發Live", dt.datetime(2026, 12, 25, 12))
        self.assertEqual({e["date"]: e["status"] for e in moved}.get("2027-01-17"), None)

    def test_only_the_whole_show_is_off(self):
        """「本场取消限购」「抽奖活动取消」「成员小红取消本次演出」说的都不是整场取消；「演出已取消」「演出推迟举办」是。"""
        base = "【霜降之夜】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n"
        for more in ("本场演出取消限购", "演出取消限购,欢迎购票", "因场地原因,本场取消见送", "本场取消摄影", "本次公演取消特典会", "演出取消站位限制", "活动取消入场排队,按编号进场", "演出中止拍摄", "原定的抽奖活动取消", "取消本场特典预约制", "本场取消现场票,只有预售", "成员小红因身体原因取消本次演出",
                     "乙团因成员受伤,演出取消,其余团体照常演出", "往期场次已取消", "上次演出已取消,这次重新办", "若本场取消,门票自动退款", "演出一经取消,全额退款", "演出推迟10分钟开始", "公演推迟至13:45开始", "活动推迟入场", "小红平特取消,请见谅", "乙团取消出演", "小红因病缺席本次演出"):
            self.assertIsNone(self.one(base + more)["status"], more)
        for more, want in (("演出已取消", "cancelled"), ("很遗憾,演出不得不取消", "cancelled"), ("由于成员小红受伤,取消本次演出", "cancelled"), ("演出取消,特典会也一并取消", "cancelled"), ("本场演出取消预售票全额退款", "cancelled"), ("演出推迟举办", "postponed"), ("本场演出将推迟,新的时间另行通知", "postponed"), ("演出无法如期举行,将延期", "postponed"), ("原定的演出取消,改期举办", "postponed")):
            self.assertEqual(self.one(base + more)["status"], want, more)

    def test_a_notice_is_not_a_show(self):
        """「【病休通知】…缺席跨年活动。1.1、1.2 将正常演出」：说的是人；通知里写齐了时间、票价的才是演出。"""
        at = dt.datetime(2026, 12, 29, 18)
        for head in ("病休通知", "关于成员小月暂休的说明", "临时维护公告", "致歉声明"):
            text = f"【{head}】\n\n因成员身体不适,甲团将遗憾缺席12.31跨年活动。\n\n2027.1.1、2027.1.2 将正常演出。\n此次临时调整给大家带来不便,我们深表歉意。\n\n也请大家全力应援1.1 小月生日SP及团队三周年活动,感谢您的支持!"
            for kw in ({"own": True}, {}, {"own": True, "keep_schedule": True}):
                self.assertEqual(parser.parse_post(text, at, **kw), [], head)
        self.assertEqual([e["date"] for e in parser.parse_post("【演出通知】\n2027.1.2\n上海 新世界树剧场\nOPEN 13:00 START 13:30\n预售票 98 全价票 118\n出演团体:甲团Alpha、乙团Beta、丙团Gamma", at, own=True)], ["2027-01-02"])

    def test_a_farewell_notice_is_not_a_show(self):
        at = dt.datetime(2026, 12, 26, 16)
        note = "公告\n致各位粉丝:\n感谢大家一直以来对某团及成员小月@小月 的喜爱与支持。\n因其个人规划原因,经双方友好协商,她将于2026.12.27场次后正式从某团毕业。\n%s\n● 时间:2026.12.27 13:05\n● 地点:辽宁沈阳\n● 🎫🔗:网页链接\n毕业不是终点,而是新的起点。"
        self.assertEqual(parse_post(note % "毕业场次公演信息如下:", at), [])
        self.assertEqual(parse_post("【小月毕业公演】\n演出信息如下:\n时间:2026.12.27 13:05\n地点:沈阳某剧场\n票价:68元", at)[0]["title"], "小月毕业公演")
        self.assertEqual(find_venue("📍沙龙地点:白驹餐厅(北京市朝阳区麦子店街道B209)"), "白驹餐厅(北京市朝阳区麦子店街道B209)")

    def test_running_order_in_the_text(self):
        head = "霜降mini Vol.12\n日期:2027.1.9 星期六\n地点:郑州市某商场1F舞台处\n"
        for rows in ("活动开始 :13:30\n1(银河Lovely) 13:30-13:50\n2(Kamizaku) 13:50-14:10\n3(Uomi)14:10-14:30\n特典会开始 14:40", "【13:20】:入场\n【13:30-13:50】:银河Lovely\n【13:50-14:10】:Kamizaku\n【14:10-14:30】:Uomi\n【14:30】:SP环节"):
            e = self.one(head + rows); self.assertEqual((e["start"], e["lineup"]), ("13:30", ["银河Lovely", "Kamizaku", "Uomi"]))
        self.assertEqual(find_rows("演出时间:19:20~19:40\n特典:20:00~21:30"), [])
        self.assertEqual(find_rows("20:30-21:00 山葵 潼\n21:00-21:25 木木 江眠\n21:50-22:20 星瞳"), [])

    def test_timetable_in_the_post(self):
        text = "19:30-19:45 甲乙团\n19:45-20:00 Neo♡Pop\n20:00-20:05 第一次抽奖:任选团无签5寸团切x3\n20:05-20:20 丙丁团\n23:55-00:00 跨年倒计时环节\n演出时间:2026年12月31日\n演出地点:汉神购物广场\n无料"
        self.assertEqual(find_rows(text), [(1170, "甲乙团"), (1185, "Neo♡Pop"), (1205, "丙丁团")])
        self.assertEqual(find_rows("甲团 19:00-19:20\n乙团 19:20-19:40\n丙团+解散sp 19:40-20:20"), [(1140, "甲团"), (1160, "乙团"), (1180, "丙团+解散SP")])
        e, = parse_post("【西安跨年专场】\n" + text, dt.datetime(2026, 12, 26))
        self.assertEqual((e["date"], e["start"], len(e["table"])), ("2026-12-31", "19:30", 4))
        self.assertEqual(find_table("23:20-23:40 甲乙团\n23:40-00:00 丙丁团\n00:00-00:20 戊己团\n00:20-02:00 特典会")[-2:], [(1440, 1460, "戊己团", True), (1460, 1560, "特典会", False)])

    def test_one_oclock_means_the_afternoon(self):
        e, = parse_post("【心动信号 Vol.01】\n时间:2026.12.26\nopen 12:50 start 1:00\n地点:Tonton Stage\n1:00-1:15 甲乙团\n1:15-1:35 丙丁团", dt.datetime(2026, 12, 20))
        self.assertEqual((e["start"], e["table"][0]), ("13:00", [780, 795, "甲乙团"]))

    def test_notes_after_a_name(self):
        self.assertEqual(split_names("爱恋契约Lovel Covenant(解散场)\n宇宙之心-杨宇歆Nekomi (Day2生日)\n甲团(毕业公演)\nRe:Comi!\nG(I-DOL)"), ["爱恋契约Lovel Covenant", "宇宙之心-杨宇歆Nekomi", "甲团", "Re:Comi!", "G(I-DOL)"])

    def test_days_without_a_show(self):
        got = parse_post("「霜降 冬日主题派对」\n⏱️时间:\n1月8日 18:30-20:30 随机宅舞\n1月9日 15:30-18:30宅舞大赛\n1月10日\n18:00-19:00地偶演出\n19:00-21:00 随机宅舞\n📍活动地址:太原市某商场1F中庭", dt.datetime(2026, 12, 25, 12))
        self.assertEqual([(e["date"], e["start"]) for e in got], [("2027-01-10", "18:00")])

    def test_links_and_prices_by_stage(self):
        ss, shop = "https://www.showstart.com/event/318858", "http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_1"
        a, b = parse_post("「霜降之花」\n📍演出地点:北京·某剧场\n⏰演出时间:2027.1.9(星期六) 10:35(入场) / 10:45(开场)\n🎫:未雨票 ￥77\n早鸟票:北京·「霜降之花」早鸟票\n秀动:网页链接\n🌺出演阵容:\n甲团 / 乙团 / 丙团\n「登楼之夜」\n📍演出地点:北京·某剧场\n⏰演出时间:2027.1.9(星期六) 14:15开场\n🎫:无料入场\n🌺出演阵容:丁团 / 戊团", dt.datetime(2026, 12, 25, 12), links=[shop, ss], keep_schedule=True)
        self.assertEqual((a["ticket_url"], b["ticket_url"], b["start"], b["tags"]), (ss, None, "14:15", ["免费"]))
        self.assertEqual([(p["name"], p["price"]) for p in find_prices("【甲舞台单日预售票】118元\n【乙舞台单日预售票】98元\n【乙舞台单日全价票】118元")], [("甲舞台单日预售票", 118), ("乙舞台单日预售票", 98), ("乙舞台单日全价票", 118)])

    def test_doors_and_start_side_by_side(self):
        for line in ("开场/开演:13:30/14:00", "入场/开演 13:30/14:00", "OP/ST 13:30/14:00", "开场&开演 13:30 & 14:00"):
            e = self.one(f"【星屑偶像祭 Vol.3】\n📅2027年1月9日(六)\n{line}\n📍广州·喜邻里商业中心5F")
            self.assertEqual((e["open"], e["start"]), ("13:30", "14:00"), line)

    def test_from_and_until_is_not_doors_and_start(self):
        e = self.one("【星屑偶像祭 Vol.3】\n📅2027年1月9日(六)\n开场/开演 13:30-20:00\n📍广州·喜邻里商业中心5F")
        self.assertNotEqual(e["start"], "20:00")

    def test_a_badge_lets_you_in(self):
        """「时尚精品潮流小吧唧:38R」：主办的开演公告里只有这一个价钱，买它入场。团体卖的周边、生日吧唧不是票价。"""
        head = "甲甲 × 乙乙 年末特別公演\n📅 2026.12.31(木)\n📍 某某购物中心7F 某某剧场\n\n%s\n\n▍出演阵容\n@甲甲团\n@乙乙团\n@丙丙团\n@丁丁团\n@戊戊团"
        at = dt.datetime(2026, 12, 30, 23)
        for line, want in (("时尚精品潮流小吧唧:38R", [{"name": "票价", "price": 38}]), ("🎫58元\n小吧唧:38R", [{"name": "票价", "price": 58}]), ("无料观演!\n小吧唧:38R", []), ("生日大脸吧唧:15r", []),
                           ("镜面吧唧:15r/枚", []), ("小吧唧:38R\n爱心徽章:20R", [])):
            self.assertEqual([e["prices"] for e in parse_post(head % line, at, own=True, keep_schedule=True)], [want], line)

    def test_points_are_not_a_price(self):
        self.assertEqual([p["price"] for p in self.one("【星屑偶像祭】\n📅2027年1月9日 19:00\n预售票125\n普通票2000积分兑换")["prices"]], [125])

    def test_dates_with_middle_dots(self):
        """「2026·12·26」和「2026.12.26」是一回事。"""
        for s in ("演出日期:2026·12·26", "演出日期:2026・12・26", "演出日期:2026 • 12 • 26"):
            self.assertEqual([d for _, d in find_event_dates(normalize(s), dt.date(2026, 12, 21))], [dt.date(2026, 12, 26)], s)

    def test_date_right_after_the_number(self):
        at = dt.datetime(2026, 12, 14, 17)
        e, = parse_post("【SP】\n星屑 同窗会 Vol.2 12.26\n\nTimetable:\n18:00 开场\n19:00-19:20 星屑 Mini Live\nAddress:\n广州市海珠区革新路新民八街36号\n本活动入场免费", at)
        self.assertEqual((e["date"], e["title"], e["city"]), ("2026-12-26", "星屑 同窗会 Vol.2", "广州"))
        self.assertEqual(parse_post("【12月行程】\n霜降之夜 Vol.3 12.20\n星屑祭 Vol.8 12.27\n广州见", at), [])

    def test_opening_line_is_not_the_name(self):
        rest = "\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n预售票:58元"
        self.assertEqual(self.one("🌌霜降主催活动解禁🎼\n🔭星屑·2027生誕祭🗺️" + rest)["title"], "星屑·2027生誕祭")
        self.assertIn("霜降之夜", self.one("霜降之夜主催活动解禁!!" + rest)["title"])
        self.assertEqual(self.one("【星屑偶像祭 Vol.3 明日18:00开票!】" + rest)["title"], "星屑偶像祭 Vol.3")

    def test_timetable_with_bars(self):
        e = self.one("【星屑偶像祭】\n📅2027年1月9日\n📍广州·粤發Live\n演出排期:\n霜降|18:30-18:50\n月蚀誓|18:50-19:10\nAstra|19:10-19:30\n终电爱丽丝|19:30-19:50")
        self.assertEqual(e["lineup"], ["霜降", "月蚀誓", "Astra", "终电爱丽丝"])

    def test_lottery_link_is_not_a_group(self):
        e = self.one("【星屑偶像祭】\n📅2027年1月9日 19:00\n📍广州·粤發Live\n参演团体:\n@霜降\n@月蚀誓\n@AuroraWhisper 抽奖详情")
        self.assertEqual(e["lineup"][-1], "AuroraWhisper")

    def test_price_after_a_bracketed_tier(self):
        e = self.one("【星屑偶像祭】\n📅2027年1月9日 19:00\n📍广州·粤發Live\n【单日预售票】¥118\n【单日全价票】138元")
        self.assertEqual([p["price"] for p in e["prices"]], [118, 138])
        e = self.one("【星屑偶像祭】\n📅2027年1月9日 19:00\n📍广州·粤發Live\n【入场】3楼\n【参演团体】\n7SENSES")
        self.assertEqual(e["prices"], [])

    def test_when_it_ends(self):
        head = "【星屑偶像祭】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 13:30 START 14:00\n预售票:58元\n"
        table = "演出排期:\n霜降 14:00-14:20\n月蚀誓 14:20-14:40\nAstra 14:40-15:00\n终电 15:10-15:30\n"
        for more, end in (("END 18:00", "18:00"), ("散场时间:17:40", "17:40"), ("活动时间:14:00-19:30", "19:30"), ("活动时间:13:30~次日 00:30", "24:30"), (table, "15:30"),
                          (table + "终演后特典 16:00-18:00", "15:30"), ("终演后特典会 17:30-19:30", "17:30"), ("特典时间:18:10-20:00(终特)", "18:10"),
                          (table + "...全文", None), ("特典会:15:00-19:00", None), ("预售时间:1.2 14:00-20:00", None), ("团切拍摄 14:00-17:00", None), ("", None),
                          ("12:40-13:30 VIP入场\n14:00-15:30 A组演出\n15:50-17:20 B组演出\n18:00-20:00 特典会", "17:20")):
            with self.subTest(more):
                self.assertEqual(self.one(head + more)["end"], end)
        self.assertEqual(self.one(head.replace("13:30 START 14:00", "21:30 START 22:00") + "END 00:30")["end"], "24:30")
        off = "Start:19:00%s\n流程:\n19:00-20:30 户外烧烤\n20:30-22:00 游玩\n22:00 特典会\n23:45-24:15 新年烟花"
        self.assertEqual([parser.find_end(off % x, "19:00") for x in ("", "-??:??", " ~ ？")], ["22:00", "24:15", "24:15"])  # 自己说了还不知道几点结束：到流程的最后一项
        self.assertIsNone(parser.find_end("Start:19:00-??:??\n特典会 22:00-23:00", "19:00"))


    def test_a_show_whose_place_is_still_to_come(self):
        got = parser.parse_post("无料❗️【7.in 跨年特别活动】\n⏰演出时间：\n2026.12.31｜Open&Start&活动地址待公开\n\n🎉我们也将在12.31举办跨年活动。\n👇具体安排如图👇", dt.datetime(2026, 12, 24, 19, 30))
        self.assertEqual([(e["title"], e["date"], e["venue"], e["start"]) for e in got], [("7.in 跨年特别活动", "2026-12-31", None, None)])
        self.assertIn("免费", got[0]["tags"])
        self.assertEqual(parser.parse_post("【会员招募活动】\n时间：2026.12.31\n地址待公开", dt.datetime(2026, 12, 24, 19, 30)), [])

    def test_disc_jockeys_are_not_in_the_lineup(self):
        """「参演DJ」下面的两位是放歌的。"""
        text = "参演偶像团体:\n@甲团Alpha_Official\n@乙团Beta_Official\n@丙团Gamma\n参演DJ\n@某甲\n@某乙\n🎆本场设有跨年sp\n\n🎫TICKET"
        self.assertEqual((parser.find_lineup(text), parser.find_djs(text)), (["甲团Alpha", "乙团Beta", "丙团Gamma"], ["某甲", "某乙"]))
        self.assertEqual(parser.find_djs("阵容:\n@甲团Alpha\n@乙团Beta"), [])

    def test_frills_and_times_in_brackets(self):
        """花边字不当字看；名单里跟在账号后面的「(20:00-20:20)」是上台时间。"""
        e, = parse_post('''☆"𓂂˙✞🐾꙳✧𓏻˚. ⑅ ☆"𓂂˙✞🐾꙳✧𓏻˚. ⑅
某某广场 ✖️ 某某企划
跨年偶像之夜 IDOL Festival

⏰活动时间:2026.12.31 20:00-21:15
地点:郑州市金水区某某路58号 某某广场 L2舞台(地铁3号线某某站)

🍬参演团体及演出时间表
@甲团_SIX (20:00-20:20)
@MaruMaruMaru (20:20-20:35)
@AuroraAurora_official (20:35-20:55)
@-丙丙Lovely- (20:55-21:15)

场地提供:某某广场
主办方:某某企划''', dt.datetime(2026, 12, 27, 21))
        self.assertEqual((e["title"], e["start"], e["end"], e["city"]), ("跨年偶像之夜 IDOL Festival", "20:00", "21:15", "郑州"))
        self.assertEqual(e["lineup"], ["甲团_SIX", "MaruMaruMaru", "AuroraAurora", "丙丙Lovely"])
        self.assertEqual([parser.bad_title(t) for t in ("𓂂˙✞🐾꙳✧𓏻˚. ⑅", e["title"])], [True, False])  # 以前认成花边的，先重读

    def test_the_first_show_of_the_year_is_not_a_name(self):
        self.assertEqual(parser.find_title("27年的第一场演出🎊🎊\n初光共振偶像见面会\n📆 2027年1月3日(周日)"), "初光共振偶像见面会")

    def test_the_lineup_ends_before_the_organizers(self):
        self.assertEqual(parser.find_lineup("演出团体\n@甲甲甲_official\n@乙乙乙\n@丙丙丙\n\n主办单位:\n@某某偶像事务所\n\n#地下偶像#"), ["甲甲甲", "乙乙乙", "丙丙丙"])
        self.assertEqual(parser.find_lineup("出演阵容\n甲甲甲\n乙乙乙\nKawa!!um\n🌙Special🌙\n小猫生日SP"), ["甲甲甲", "乙乙乙", "Kawa!!um"])

    def test_searching_without_the_name_of_the_shop(self):
        """「※票务:🔍STARRY」：没写平台，说的是在秀动里搜；写了微店、小程序、预约的听它的。"""
        read = lambda line: (lambda e: (e["shop"], e["ticket_hint"]))(parse_post(f"【情报解禁】某某 Fes In GZ\n日期:2027.01.03\nOPEN 12:00/START 12:30\n🎒票务情报\n{line}\n※优先票:150(优先进场)\n※普通票:50\n🎒活动地点\nSD Livehouse(南馆)", dt.datetime(2026, 12, 29, 15))[0])
        self.assertEqual([read(x) for x in ("※票务:🔍STARRY", "购票方式:🔍「某某FES」")], [("秀动", "秀动搜「STARRY」"), ("秀动", "秀动搜「某某FES」")])
        self.assertEqual([read(x) for x in ("※票务:微店🔍STARRY", "🎫票务:🔍某某小程序", "🎫票务:🔍见评论区", "※VD:🔍STARRY-WEST")], [("微店", None), ("微信小程序", "微信小程序搜「某某」"), (None, "购票方式见原帖评论"), (None, None)])

    def test_a_new_song_is_not_a_show(self):
        """「原创07「ONE」先行预览公开」下面写着作词作曲、歌词，再写「1月2日 某团 2ND ANNIVERSARY ONEMANLIVE📍中大Mao(1号馆)首演」：演出是那场专场，歌名不是演出名，「首演」不是场地。"""
        text = "☆🌙|原创07「ONE」先行预览公开!!|\n《 ONE 》\n作词/作曲/编曲/混音/母带:某某\n编舞:松冈某某(HIDE&SEEK)\nきっと何万回間違えたって\n夢だって 君と見たんだ\n\n2027年1月2日🌌甲团 2ND ANNIVERSARY ONEMANLIVE📍中大Mao(1号馆)首演\n\n转+关抽102💰*1,全员签名纪念版歌词海报*1"
        [e] = parse_post(text, dt.datetime(2026, 12, 29, 15, 55), own=True)
        self.assertEqual((e["title"], e["date"], e["city"], e["venue"]), ("甲团 2ND ANNIVERSARY ONEMANLIVE", "2027-01-02", "广州", "中大Mao(1号馆)"))
        self.assertTrue(parser.same_event(e, {**e, "title": "月に誓う、二人の歌 甲团 2ND ANNIVERSARY ONEMANLIVE", "venue": "中大Mao LiveHouse(1号馆)", "start": "19:00", "open": "18:40", "lineup": ["甲团"]}))

    def test_the_songs_of_last_time(self):
        """「RERA12/27 OM歌单」下面一首一行，最后顺带说跨年来哪里：歌单不是演出名，「苏州河」不是苏州；链接跟正式那场是同一张票，就是那一场。"""
        text = "🧱+关 抽三个🧧\n某某12/27 OM歌单\npart1\n01/ゾクゾク-ファントムシータ\n02/苏州河+裹着心的光\n\npart2\n01/红嫁衣\n\n感谢大家一年来的支持!\n所以一周年对我们来说,不是“终于熬过来了”\n\n12/31 晚一起来跨年吧!\n⚠限定活动|共赴跨年倒计时\n活动地点:世界树剧场\n购票通道:\n上海·2026偶像之夜 in 上海"
        [e] = parse_post(text, dt.datetime(2026, 12, 29, 15), own=True, links=["http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_110079253284210003915359"])
        self.assertEqual((e["date"], e["city"], [x for x in ("歌单", "part", "/", "所以") if x in e["title"]]), ("2026-12-31", "上海", []))
        main = {**e, "title": "2026偶像之夜 in 上海", "venue": "上海 · 新世界树剧场 (黄浦区南京西路2-68号新世界城12楼6号馆)", "start": "19:00", "ticket_url": "https://shop.sc.weibo.com/h5/goods/index?iid=110079253284210003915359"}
        self.assertTrue(parser.same_event({**e, "title": "跨年倒计时"}, main))
        self.assertFalse(parser.same_event({**e, "title": "跨年倒计时"}, {**main, "ticket_url": "https://shop.sc.weibo.com/h5/goods/index?iid=110064369239510004074270"}))
        self.assertFalse(parser.same_event({**e, "title": "跨年倒计时", "venue": "聚一场8号馆"}, {**main, "venue": "聚一场5号馆"}))

    def test_one_time_for_everybody(self):
        """眩晕症「特典时间:2027.1.1周五 16:30-18:00 统一后特」：每个团都是这个时间。提到平特、写了几段的不算。"""
        at = dt.datetime(2026, 12, 24, 16); text = "某某祭\n\n演出时间:2027.1.1周五 14:00-16:30\n演出地点:西投银泰城1F中庭2号厅\n\n特典时间:%s\n特典地点:杭州西投银泰城1F中庭2号厅舞台旁\n%s\n\n舞台演出时间表:\n14:00-14:20 甲团\n14:20-14:35 乙团\n16:05-16:30 丙团"
        got = lambda t: [e.get("uni") for e in parse_post(t, at, own=True)]
        self.assertEqual(got(text % ("2027.1.1周五 16:30-18:00", "统一后特")), [[990, 1080, "杭州西投银泰城1F中庭2号厅舞台旁"]])
        self.assertEqual(got(text % ("16:30", "")), [[990, None, "杭州西投银泰城1F中庭2号厅舞台旁"]])
        self.assertEqual(got(text.replace("特典时间:%s", "特典会开始 %s") % ("16:30", ""))[0][:2], [990, None])
        self.assertEqual([got(text % x) for x in (("16:30-18:00", "平特/终特均可"), ("14:30-15:30", "乙团特典时间:16:30-18:00"), ("各团自行安排", ""))], [[None]] * 3)

    def test_before_the_show_and_after_it(self):
        """「20:00-21:15 前特」「21:30-22:30 演出」「22:45-24:30 后特」：一行一段的，演出那一段才是开演。"""
        at = dt.datetime(2026, 12, 29, 22); text = "突如其来的迷你偶像Live Vol.3 跨年场\n参演团体: 甲团 / 乙团 / 丙团\n活动地址:福州某某商场B1层舞台\n活动时间:\n2026.12.31(四)\n\n%s"
        [e] = parse_post(text % "20:00 - 21:15 前特 某某咖啡内\n21:30 - 22:30 演出 B1层舞台\n22:45 - 24:30 后特 某某咖啡内", at, own=True)
        self.assertEqual((e["start"], e["end"], e["perk"], e["uni"]), ("21:30", "22:30", "24:30", [1365, 1470, "某某咖啡内", [1200, 1275, "某某咖啡内"]]))
        [e] = parse_post(text % "19:00-20:30 演出\n20:30-22:00 特典会", at, own=True); self.assertEqual((e["start"], e["end"]), ("19:00", "20:30"))
        self.assertEqual(parser.find_times("甲团Alpha\n14:00-14:20 演出\n14:40-16:00 后特"), (None, None))  # 团体自己上台的二十分钟

    def test_the_doors_in_the_part_of_that_day(self):
        """团的行程开头列着哪天去哪场，下面一天一段：「【活动时间】」下面一行「19:00开场」是那场开场，「演出时间:19:30-19:45」是她自己上台。"""
        text = "🎆元旦假期演出情报🎆\n🎆 12.31(Thu.)【某某联合跨年专场】\n🎆 1.1(Fri.) 某某live一月一日元旦晚会\n\n🎆 12.31\n🎆【演出时间】19:30-19:45\n🎆【活动地点】西安·某某购物广场\n\n🎆 1.1\n🎆【活动时间】\n19:00开场\n🎆【活动地点】陕西省西安市某某街33号"
        self.assertEqual([(e["date"], e["title"], e["start"]) for e in parse_post(text, dt.datetime(2026, 12, 30, 19, 32), own=True)], [("2026-12-31", "某某联合跨年专场", None), ("2027-01-01", "某某live一月一日元旦晚会", "19:00")])

    def test_the_ticket_of_the_day_before(self):
        """「凭12.31切 可免费入场」「12.31 VIP票同样享有1.1优先入场」：说的是另一天的票，不是又有一场。"""
        text = "甲团&乙团包饺子OFF会\n📅时间:2027.01.01\nOpen:18:45 | Start:19:00\n📍场地:上海某某路1599号B2 某某展示空间\n凭12.31切 可免费入场\n12.31 VIP票同样享有1.1优先入场及优先物贩"
        self.assertEqual([(e["date"], e["start"]) for e in parse_post(text, dt.datetime(2026, 12, 30, 20, 38), own=True)], [("2027-01-01", "19:00")])
        days = lambda s: [d.isoformat()[5:] for _, d in parser.find_event_dates(parser.normalize(s), dt.date(2026, 12, 30))]
        self.assertEqual([days(s) for s in ("12.31 VIP票 298元", "12.31门票已开售", "12.31当日切可入场", "1.2 切片蛋糕试吃")], [["12-31"], days("12.31门票已开售"), [], ["01-02"]])

    def test_the_same_party_said_twice(self):
        src = lambda who: [{"kind": "团体", "author": who, "url": who + "1"}]
        a = {"title": "甲团 × 乙团 Special off会", "date": "2027-01-01", "city": "上海", "lineup": ["甲团", "乙团"], "sources": src("甲团_Official")}
        b = {"title": "甲团&乙团包饺子OFF会", "date": "2027-01-01", "start": "19:00", "city": "上海", "venue": "某某展示空间", "lineup": [], "sources": src("甲团_Official")}
        self.assertTrue(parser.same_event(a, b))
        self.assertFalse(parser.same_event(a, {**b, "sources": src("丙团")}))
        self.assertFalse(parser.same_event(a, {**b, "title": "甲团 新年演出"}))
        self.assertFalse(parser.same_event({**a, "start": "13:00"}, b))

    def test_the_name_of_the_show_under_the_date(self):
        """「【1月2日·周六】」下一行「📍某某乌托邦」是活动名，再往下「演出地点|」才是在哪；「1️⃣ 『某某乌托邦』」也是。两个团写得一样，就是这一场的名字。"""
        a = "📣某团本周行程🌙\n\n【1月1日·周五】\n📍某某山跨年夜\n🔘演出时间|20:10-20:40\n🔘演出地点|西湖区文三路某某park\n\n【1月2日·周六】\n📍某某乌托邦AirIdol\n🔘演出时间|14:45-15:05\n🔘特典时间|平特\n🔘演出地点|杭州市拱墅区小河路488号迷笛live"
        b = "1.2&1.3活动预告\n————————\n1️⃣ 『某某乌托邦 AirIdol』\n时间:2027年1月2日\n地点:杭州市拱墅区迷笛LIVE\n演出时间:14:50-15:10\n————————————\n2️⃣ 『怪奇大作战』\n时间:2027年1月3日\n地点:浙江省台州市椒江区某某路6号黄色潜水艇Max\n演出时间:17:10-17:30"
        at = dt.date(2026, 12, 30)
        self.assertIn(("2027-01-02", "杭州", "迷笛"), parser.trips(a, at))
        self.assertIn(("2027-01-02", "杭州", "迷笛"), parser.trips(b, at))
        self.assertEqual(parser.one_bill([parser.billed(parser.outings(x, at)[1, 2]) for x in (a, b)]), ("某某乌托邦 AirIdol", 2))
        for line in ("·周六】\n📍杭州市拱墅区小河路488号", "·周六】\n📍聚一场8号馆", "\n出席成员:全员", "周六\n🔘演出时间|14:45"):
            self.assertEqual(parser.billed(line), ("", False), line)

    def test_a_trip_to_japan(self):
        """「JADX首次日本远征」：吉祥寺在东京，票价是日元；自己家特典券写的「80元」不相干。国内的场次照旧。"""
        at = dt.datetime(2026, 12, 17, 12); text = "【🐲甲团首次日本远征解禁🐲】\n\n🕐 2026/12/30(水)\n「某某 大忘年会 2026」\n📍 %s\n⏰ OPEN23:30 / START23:45\n🎫 VIP ¥5,000(囲み写メ付き&優先入場)\n一般 ¥1,000、女性 ¥0、当日 ¥2,900\n※各1D別\n🔗 网页链接\n\n特典券价格调整\n有签特典券:80元"
        for hall in ("吉祥寺SEATA", "某某SEATA"):
            [e] = [e for e in parse_post(text % hall, at, own=True, links=["https://tiget.net/events/1"])]
            self.assertEqual((e["city"], e["venue"], e["start"], [(p["name"], p["price"], p["cur"]) for p in e["prices"]]), ("日本", hall, "23:45", [("VIP票", 5000, "日元"), ("一般票", 1000, "日元"), ("女性票", 0, "日元"), ("当日票", 2900, "日元")]))
        [e] = parse_post("某某Fes vol.2\n12月30日\n地点:上海·新宿剧场\nOPEN 13:00 START 13:30\n预售票 80元\n出演:日本远征归来的甲团", at, own=True)
        self.assertEqual((e["city"], e["prices"]), ("上海", [{"name": "预售票", "price": 80}]))
        self.assertEqual([find_prices("前売2,000円/当日2,500円"), find_prices("预售票60 女生免费入场")], [[{"name": "预售票", "price": 2000}, {"name": "当日票", "price": 2500}], [{"name": "预售票", "price": 60}, {"name": "女生票", "price": 0}]])

    def test_which_platform_sells_the_tickets(self):
        for text, shop in {"🔗 购票:微博购\n⚠️本场为微博独家售票": "微博购", "🎫购票:千岛APP": "千岛", "🎫票务:粗门(🔗稍后见🍎)": "粗门", "🛒 预售平台\n微🏪「某某事务所」": "微店", "🔗购票链接:v.d(二维码见评论区)": "微店",
                           "购票指引 | 秀动【搜索本演出名称即可】": "秀动", "🎫 票务信息\n大麦APP": "大麦", "谨防倒票，请勿在闲鱼购票": None, "关注我们的小红书、b站": None, "预售票98 现场票108": None,
                           "🎫 电切预约受付中\n\n微店搜索【某某Sign】": None, "圣诞限定宿题切,微店预售开启!": None, "🎫 购票&电切预约\n微店搜索【某某Sign】": "微店"}.items():
            self.assertEqual(parser.find_shop(text), shop, text)
        card = "http://apps.weibo.com/linkcard/2017845002:shop_sc_weibo_110040168282250003911224"
        self.assertEqual([parser.shop_url(u) for u in (card, "https://k.youshop10.com/bn0XqeEr", "https://wap.showstart.com/x", "https://weibo.com/1/a", "https://x.com/?u=showstart.com", None)], ["微博购", "微店", "秀动", None, None, None])
        self.assertEqual([parser.buy_page(u) for u in (card, "https://k.youshop10.com/a", None)], ["https://shop.sc.weibo.com/h5/goods/index?iid=110040168282250003911224", "https://k.youshop10.com/a", None])
        self.assertEqual(parser.shop_url(parser.buy_page(card)), "微博购")
        self.assertEqual(parser.extract_links(f'<a href="{card}">票</a><a href="https://weibo.com/1/a">原帖</a>'), [card])

    def test_prices_and_times_written_another_way(self):
        def read(t): return [(p["name"], p["price"]) for p in find_prices(parser.normalize(t))]
        self.assertEqual(read("🎫 58CNY (现场)\n演出阵容"), [("现场票", 58)])
        self.assertEqual(read("预售票:¥58RMB"), [("预售票", 58)])
        self.assertEqual(read("单日通票 ¥158\n双日VIP通票 ¥468"), [("单日通票", 158), ("双日VIP通票", 468)])
        self.assertEqual(read("全日通票:105 CNY\n全日VIP:145 CNY"), [("全日通票", 105), ("全日VIP票", 145)])
        self.assertEqual([read(t) for t in ("入场仍需购买🔗0.01门票", "10.01门票开售", "1.01门票")], [[("普通票", 0.01)], [], []])
        self.assertEqual(parser.find_times(parser.normalize("开场时间:1520\n开演时间:1530")), ("15:20", "15:30"))
        [e] = parse_post("【1231跨年倒数·某某狂欢节】\n日期 2026年12月31日\n时间 1900~2130\n地点 广州市番禺区某某广场\n观演 ‼️免费‼️\n<演出嘉宾>\n个人势地下偶像 凉平某某 with 17某某@某某 \n乐队主唱 Hana Mafia@某某、星落残响", dt.datetime(2026, 12, 22))
        self.assertEqual((e["start"], e["end"], e["tags"], e["lineup"]), ("19:00", "21:30", ["免费"], ["凉平某某", "Hana Mafia", "星落残响"]))
        self.assertEqual(parser.normalize("开演时间:2026年1月3日\n开演时间:2026.1.3"), "开演时间:2026年1月3日\n开演时间:2026.1.3")

    def test_free_and_members_only(self):
        def read(t, name="某某拼盘"): return parse_post(f"【{name}】\n2027年1月2日\nOPEN 14:00 START 14:30\n地点:某某空间\n{t}", dt.datetime(2026, 12, 28, 12, 0))[0]
        def tags(*a): return read(*a)["tags"]
        self.assertEqual([tags(t) for t in ("🎫购票方式:无料", "入场方式:无料➕1d", "特典无料", "特典入场:免费", "入场:免费(限女生)", "儿童门票:免费")], [["免费"], [], [], [], [], []])
        self.assertEqual({read(t)["ticket_hint"] for t in ("仅会员观演,升级会员请关注会员制度", "【无门票】:此次为非公开排练场", "本场仅限会员入场", "入场方式:线下🎫 会员入场")}, {"会员可入场"})
        self.assertEqual({read(t)["ticket_hint"] for t in ("入场方式:会员入场免费", "入场:非会员入场请购票", "会员优先入场", "购票:会员购", "非公开排练", "13:50仅限会员入场 14:00普通入场", "预售票:58\n第二部仅会员观演")}, {None})
        self.assertEqual([read(t)["ticket_hint"] for t in ("🎫:\n购饮料券即可入场观演\n场周VIP福利(优先物贩+五寸合影)\n购买链接:网页链接", "点一杯饮品即可入场", "购酒水券入场", "预售票:58\n购饮料券即可入场", "禁止携带酒水入场", "价格包含提前入场+盒装饮料")], ["购饮料券入场", "购饮品入场", "购酒水券入场", None, None, None])
        self.assertEqual([parser.born(n) for n in ("再生日记", "先生日和", "新生日常")], [False] * 3)
        self.assertEqual([tags("", n) for n in ("甲的生日SP", "霙誕2027", "聖誕2026")], [["生诞"], ["生诞"], []])
        self.assertEqual([tags(t) for t in ("泉IZUMI2027生诞·「某某拼盘」", "预祝甲生日快乐", "甲团 乙生日SP")], [["生诞"], [], []])

    def test_the_address_on_the_next_line(self):
        for text, venue in {"📍演出地点:某某购物广场\n(未央区某某路168号 五楼)": "某某购物广场(未央区某某路168号 五楼)", "📍某某剧场\n吉林省长春市朝阳区 某某购物广场5F": "某某剧场(长春市朝阳区 某某购物广场5F)",
                            "地点:某某空间\n详细地址:海珠区某某路82号": "某某空间(海珠区某某路82号)", "📍某某剧场\n特典会在某某路5号楼": "某某剧场", "📍某某剧场\n2026年12月31号 周四": "某某剧场", "📍某某剧场\n请从3号门进入": "某某剧场", "📍某某剧场\n导航搜某某路5号": "某某剧场", "📍某某剧场\n海珠区某某路82号🏠": "某某剧场(海珠区某某路82号)", "📍某某剧场\n🎫票价88 某某路3号取票": "某某剧场", "📍某某LIVE(下沙店)\n福田区某某中心5F": "某某LIVE(下沙店)(福田区某某中心5F)"}.items():
            self.assertEqual(find_venue(parser.normalize(text)), venue, text)

    def test_the_bands_are_not_in_the_lineup(self):
        self.assertEqual(find_lineup("✨乐队阵容:甲乐、乙乐、丙乐、丁乐\n💕地偶阵容:甲团、乙团、丙团"), ["甲团", "乙团", "丙团"])
        self.assertEqual(find_lineup("地偶阵容:\n甲团\n乙团\n丙团\n乐队阵容:\n甲乐\n乙乐"), ["甲团", "乙团", "丙团"])

    def test_live_news_with_only_a_name_and_a_day(self):
        e, = parse_post("【Live情报解禁】\n\n[某某副本:一心不乱]\n甲@甲团_official ×乙@乙团_Official\nTWOMAN LIVE\n\n2027/1/17\ncoming soon...\n昆明", dt.datetime(2026, 12, 27, 19, 59))
        self.assertEqual((e["title"], e["date"], e["city"]), ("某某副本:一心不乱", "2027-01-17", "昆明"))
        e, = parse_post("甲团跨年特别演出\n[哆啦A梦花心]\n2027年1月3日 上海\nSTART 14:30\n地点:某某空间", dt.datetime(2026, 12, 27, 19, 59))
        self.assertEqual(e["title"], "甲团跨年特别演出")  # 单独一行的表情不是演出名

    def test_talk_about_a_changed_timetable(self):
        for text in ("周六TT有调整，别记错时间哟", "12.15演出tt改动请注意时间！", "由于前序团队有所调整，开场时间调整为13:30/14:00，tt表也相应调整了", "tt已更新，演出时间及终特时间均有调整。", "由于迟到导致TT延迟，演出顺序变更", "12.26mini厅tt变动以最新时间表为准", "从某团开始,后续团队的时间后延25分钟"):
            self.assertEqual(parser.tt_talk(text), "moved", text)
        self.assertEqual(parser.tt_talk("timetable已更新，请注意查收"), "new")
        for text in ("时间表如有调整以现场为准", "特典时间视现场情况调整", "后续开票时间会提前通知", "后面的时间会延长特典", "演出时间可能会有变动", "本场演出时间表见下图", "周末上活调整一下心情\n大家对不起TT", "对不起TT 调整一下心情"):
            self.assertIsNone(parser.tt_talk(text), text)
        d = dt.date(2026, 12, 25)  # 周五
        for text, day in {"周六TT有调整": 26, "12.26mini厅tt变动": 26, "今晚的TT": 25, "明天": 26, "下周日": 34}.items():
            self.assertEqual(parser.days_said(text, d), {d + dt.timedelta(days=day - 25)}, text)
        self.assertEqual(parser.days_said("tt有调整，13:30开场", d), set())
        self.assertEqual(parser.days_said("汇报地点：水墩北路1号首章新所、某某大道 28号大厦", d), set())  # 门牌号不是日期
        self.assertTrue(parser.days_said("大家都知道28号要来", d))
        for text, days in {"26号因一些原因某某团无法出席!很抱歉大家": ["2026-12-26"], "1号的演出": ["2027-01-01"], "聚一场8号馆 1号线3号出口 5号桌": [], "7日内可退": [], "缺席本月27日与31日的行程": ["2026-12-27", "2026-12-31"], "12月31日": ["2026-12-31"]}.items():
            self.assertEqual(sorted(map(str, parser.days_said(text, d))), days, text)

    def test_a_short_opening_act_still_belongs_to_the_timetable(self):
        rows = "14:00 - 14:05 甲团\n14:05 - 14:25 乙团\n14:25 - 14:45 丙团\n14:45- 15:10 丁团 (初披露)\n15:10 -15:20 戊团\n15:20 -15:45 己团\n15:45 -15:50 大合影\n16:10 -18:00 特典"
        got = find_table(normalize(rows))
        self.assertEqual([(a, b) for a, b, *_ in got], [(840, 845), (845, 865), (865, 885), (885, 910), (910, 920), (920, 945), (945, 950), (970, 1080)])
        self.assertEqual(find_table("14:00-14:05 甲团\n14:05-14:10 乙团\n14:10-14:15 丙团"), [])

    def test_places_not_announced_yet_are_not_groups(self):
        self.assertEqual(find_lineup("参演团体:\n甲团\n乙团\n丙团\n待解锁......"), ["甲团", "乙团", "丙团"])
        self.assertIn("未定义X", find_lineup("参演团体:甲团 / 未定义X / 丙团"))

    def test_the_hall_is_named_under_its_address(self):
        head = "📅活动时间\n1月9日(Sat.)\n\n📍活动地点\n"
        self.assertEqual(find_venue(head + "长沙市岳麓区保利时光汇5F \n达丰空间(保利店)& RIFF LIVE\n\n🎫票价"), "达丰空间(保利店)& RIFF LIVE(长沙市岳麓区保利时光汇5F)")
        self.assertEqual(find_venue(head + "长沙市岳麓区保利时光汇5F\n🎫票价:58元"), "长沙市岳麓区保利时光汇5F")
        long = "郑州·Tonton Stage(管城回族区经济开发区明湖街道经北六路经开第五大街交口176号院-5号)"
        self.assertEqual(find_venue(head + long + "\n"), long)

    def test_a_live_house_is_not_the_title(self):
        one = lambda name, day: f"【{name}】\n{day} 粤發Live\nOPEN 12:30 START 13:00\n预售票58元\n\n"
        found = parse_post("演出预告\n" + one("冬日星光祭", "1月3日(日)") + one("新春祭", "1月9日(六)"), dt.datetime(2026, 12, 26, 12))
        self.assertEqual([(e["date"], e["title"]) for e in found], [("2027-01-03", "冬日星光祭"), ("2027-01-09", "新春祭")])

    def test_when_the_group_itself_goes_on_is_not_another_show(self):
        found = parse_post("KRACK ✖演出情报✖\n➤12月25日 成都 勝义場 2026.12.25 网页链接\n演出地址:天府红7F胜记冰室\nLive时间:21:15-21:35\n\n➤12月26-27日 成都 糖分补充企划VOL.36&37成都特别场网页链接\n"
                           "演出地址:麓湖水上剧场\nLive时间:\n12.26 15:45-16:00\n12.27 16:15-16:30\n特典时间:平特17:00 + 终特\n服装:\n12.26 黑哥特\n12.27 公式服3.0", dt.datetime(2026, 12, 26, 4, 31))
        self.assertEqual([(e["date"], e["title"]) for e in found if e["date"] > "2026-12-25"], [("2026-12-26", "糖分补充企划VOL.36&37成都特别场"), ("2026-12-27", "糖分补充企划VOL.36&37成都特别场")])

    def test_headings_of_ones_own(self):
        """「狂欢时间」「狂欢地点」「课程参与」：小标题各家不一样，日子写成 1227。"""
        teams = " ".join("@" + n for n in ("暗夜MainSO", "雪雾SchneeHaze公式", "Glitch-Reset_偶像团体", "Party2x", "E_A人間計画"))
        text = (f"#星焰家族小偶像#\n当灯光亮起的时候,\n我们又见面了。\n\n“摇滚,是一种态度”联合off会\n\n🎸狂欢时间🎸\n🥁1227 16:00(svip/vip优先入场)\n\n🤘🏻狂欢地点🤘🏻\n🍺光华路世纪财富中心 晓酌🍺\n\n"
                f"课程参与\n{teams}\n\n纪元第一课课程 16:00-18:40\n指名合影 18:40-19:00\n后特时间:19:10-21:10")
        e, = parse_post(text, dt.datetime(2026, 12, 21, 18, 38), keep_schedule=True)
        self.assertEqual([e["title"], e["date"], e["start"], e["end"], e.get("perk"), e["venue"]], ["“摇滚,是一种态度”联合off会", "2026-12-27", "16:00", "18:40", "21:10", "光华路世纪财富中心 晓酌"])
        self.assertEqual(len(e["lineup"]), 5)

    def test_days_written_in_other_ways(self):
        for s in ("1227 16:00", "20261227(周日)", "📅20261227", "261227 16:00", "12-27 16:00", "12·27 16:00", "Dec.27 16:00", "27th Dec 16:00", "1️⃣2️⃣.2️⃣7️⃣"):
            with self.subTest(s):
                self.assertEqual([d.isoformat() for _, d in find_event_dates(normalize(f"某某冬日祭\n{s}\n地点:某某空间"), dt.date(2026, 12, 20))][:1], ["2026-12-27"])
        for s in ("20261224 舞台部分", "电话 1227 1600", "¥1227"):
            with self.subTest(s):
                self.assertEqual(find_event_dates(normalize(s), dt.date(2026, 12, 20)), [])

    def test_when_the_show_and_the_photos_end(self):
        head = "【冬日派对】\n12.27\n📍某某空间\n"
        for body, want in {
            "18:00-19:00 偶像演出\n19:00-21:00 特典会\n19:00-21:00 随机宅舞": ("19:00", "21:00"),
            "演出时间:14:00-17:20\n特典时间:17:30-19:00": ("17:20", "19:00"),
            "OPEN 13:30 START 14:00": (None, None),
        }.items():
            with self.subTest(body):
                e, = parse_post(head + body, dt.datetime(2026, 12, 20), keep_schedule=True)
                self.assertEqual((e["end"], e.get("perk")), want)

    def test_a_gap_in_the_running_order_is_not_a_postponement(self):
        """排期里留的一行「时间调整 18:30-18:40」、惯例的「(根据现场演出时间调整)」：照常演出。真改了时间的还是改了。"""
        rows = "\n".join(f"{x}团 {17 + i // 3}:{i % 3 * 20:02d}-{17 + i // 3}:{i % 3 * 20 + 15}" for i, x in enumerate("甲乙丙丁戊己"))
        for text, want in ((f"{rows}\n时间调整 19:00-19:10\n庚团 19:10-19:25", None), ("特典时间:19:00-20:00(根据现场演出时间调整)", None), (f"{rows}\n演出时间调整至18:00", "postponed"), ("演出时间调整:18:30-20:00", "postponed")):
            self.assertEqual(find_status(text), want, text)

    def test_a_date_is_not_a_price(self):
        """「抽3张门票 2026.8.21开」「TICKET」下一行「06.05」是日子；「58.8元」的小数留着。"""
        for text, want in (("抽3张门票 2026.8.21开", []), ("TICKET\n06.05 :某某", []), ("门票:58.8元", [58.8]), ("票价:¥2026", [2026]), ("票价 88元", [88]), ("TICKET 128", [128])):
            self.assertEqual([p["price"] for p in find_prices(text)], want, text)

    def test_a_free_ticket_as_a_prize(self):
        """「普票🎫:💰78」加「关抽3位无料入场🎫」：收费的场次，免费的是奖品。「🎫 ¥58 (秀动)」也是票价。"""
        base = "【霜降之夜】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n"
        for more, price, tags in (("普票🎫:💰78(含 手机合影一张)\nSVIP🎫:💰188\n🧱+关抽3位无料入场🎫", [78, 188], []), ("🎫 ¥58 (秀动)", [58], []), ("🎫普票75元", [75], []), ("🎫无料入场", [], ["免费"])):
            e = self.one(base + more)
            self.assertEqual(([p["price"] for p in e["prices"]], e["tags"]), (price, tags), more)

    def test_changes_that_are_not_about_the_show(self):
        """排期里夹着一行「时间调整 18:30-18:40」、开票改时间、周边延期发货：演出没有延期。"""
        base = "【霜降之夜】\n📅2027年1月9日\n📍广州·粤發Live\nOPEN 18:30 START 19:00\n"
        for more, want in (("演出排期:\n甲团 19:00-19:15\n时间调整 19:15-19:25\n乙团 19:25-19:45", None), ("甲团 19:00-19:15\n19:15-19:25 时间调整\n乙团 19:25-19:45", None), ("开票时间调整为12月26日 22:00", None),
                           ("周边发货延期,非常抱歉", None), ("① 集章活动延期\n原定于今日截止的集章活动将继续延长", None), ("霜降之夜特典会作时间变更如下:\n整体后延1小时", None), ("因场地原因,演出时间调整", "postponed"), ("【延期公告】非常抱歉,本场演出延期", "postponed")):
            self.assertEqual(self.one(base + more)["status"], want, more)

    def test_the_day_of_a_prize_draw(self):
        """「(12月30日中午 12:00 开)」是开奖，那天没有演出。"""
        text = "【瞳战:HIBIKI BIRTHDAY】\n\n生诞预告视频公开\n\n2027.1.1 in空格现场\nOPEN 13:00 START 13:30\n\n抽:60元*1\n(12月30日中午 12:00 开)\n昆明"
        self.assertEqual([e["date"] for e in parse_post(text, dt.datetime(2026, 12, 25, 12))], ["2027-01-01"])
        self.assertEqual(parse_post("抽一位送签名海报\n(12月30日下午 15:00 开)\n昆明", dt.datetime(2026, 12, 25, 12)), [])

    def test_the_link_at_the_end_is_not_the_name(self):
        self.assertEqual([clean_title(x) for x in ("»» 甲乙 Idol Party Vol.30 ««网页链接", "甲乙 Idol Party Vol.31 ~ 聖夜 ~ · ✶ 网页链接", "甲乙 Party Vol.28网页链接")],
                         ["甲乙 Idol Party Vol.30", "甲乙 Idol Party Vol.31 ~ 聖夜 ~", "甲乙 Party Vol.28"])
        self.assertEqual([clean_venue(x) for x in ("聚一场8号馆网页链接", "长沙国际会展中心#甲乙动漫展##同人祭#", "武汉VOXLIVEHOUSE @VOX武汉", "【破晓艺术中心】", "待更新")],
                         ["聚一场8号馆", "长沙国际会展中心", "武汉VOXLIVEHOUSE", "破晓艺术中心", None])

    def test_set_phrases_are_not_names(self):
        self.assertEqual([clean_title(x) for x in ("甲团_Official🎄圣诞节特别活动", "甲团 · 冬日饭局会开启 (12.25开奖)", "甲乙星耀 3MAN Live 终宣", "「呼吸」-莫莫2026生诞祭")],
                         ["圣诞节特别活动", "甲团 · 冬日饭局会开启", "甲乙星耀 3MAN Live", "「呼吸」-莫莫2026生诞祭"])

    def test_the_first_line_is_a_lottery(self):
        e, = team("【🧱+关 抽66*2】\n\n✨甲团Alpha Oneman Live 暨 莫莫Momo 生日SP✨\n🪞 「镜中迷森」 🪞\n📅 时间:2026.12.19(周六) OPEN 18:00 START 18:30\n📍 地点:北京门空间\n🎫 VIP票:238元")
        self.assertEqual(e["title"], "甲团Alpha Oneman Live 暨 莫莫Momo 生日SP「镜中迷森」")
        self.assertIn("生诞", e["tags"])
        e, = team("免票入场!\n\n2026年12月20日(周日)\nOPEN 17:30 START 17:50\n地点:广州池沼LIVEHOUSE\n演出团体:甲团Alpha/乙团Beta/丙团Gamma")
        self.assertEqual((e["title"], e["tags"]), ("未命名场次", ["免费"]))

    def test_the_name_wears_two_lines(self):
        for text, want in (("甲乙idol live vol.09 『NEW ERA』\n2026.12.19 OPEN 18:10 START 18:30\n地点:海口次元创想空间", "甲乙idol live vol.09 『NEW ERA』"),
                           ("✧ 2nd Mini One Man Live ✧\n✧ 「晨昏线」 ✧\n2026.12.19 OPEN 12:30 START 13:00\n地点:合肥791Crow\n普通票:45元", "2nd Mini One Man Live「晨昏线」"),
                           ("莫莫Momo2026生诞🍓\n「逢生之爱」\n2026.12.19\n地点:新世界树剧场\nOPEN 10:00 START 10:15\n预售票:78元", "莫莫Momo2026生诞「逢生之爱」")):
            self.assertEqual(col(team(text), "title"), [want])

    def test_the_day_in_brackets_and_the_number_in_brackets(self):
        e, = team("👾🖤【关卡007】2026.12.17\n【甲乙 mini Fes vol.09】\n地点:聚一场8号馆\n出席成员:莫莫、果果\n演出时间:13:20-13:40")
        self.assertEqual(e["title"], "甲乙 mini Fes vol.09")

    def test_the_line_with_live_beats_a_quoted_word(self):
        e, = host("【二宣】💥“摇滚×偶像甲乙场LIVE”\n原创重型 × 二次元重型 × 摇滚系地偶\n同一天出现在同一个「甲乙场」\n📅 时间:2026/12/19 14:00\n📍 场地:VOXLIVEHOUSE(武汉)\n🎸乐队part:\n某某乐队\n\n💓地偶part:\n甲团Alpha\n乙团Beta\n丙团Gamma(初披露)")
        self.assertEqual((e["title"], e["start"], e["lineup"]), ("摇滚×偶像甲乙场LIVE", "14:00", ["甲团Alpha", "乙团Beta", "丙团Gamma"]))

    def test_decorations_are_not_letters(self):
        self.assertEqual(normalize("๑⃙⃘ᛝㆍ甲乙之夜ㆍ୨୧").strip(), "甲乙之夜")

    def test_the_share_of_a_ticket_page(self):
        out = team("10.3演出已上票:\n此次购票仅秀动\n我在秀动发现一场有趣的演出「【兰州地下偶像活动!】甲乙vol.1 」 @秀动ShowStart 网页链接", dt.datetime(2026, 9, 20, 12, 0))
        self.assertEqual(col(out, "date", "title", "city"), [("2026-10-03", "甲乙vol.1", "兰州")])


    def test_a_birthday_right_under_the_name(self):
        e, = host("💫「甲乙Fes 09」地下偶像拼盘\n🎂莫莫&果果生日SP\n📅时间:2026年12月27日(周日)\n开场:12:30 / 开演:12:45\n场地:红节奏livehouse长沙\n预售:68元")
        self.assertEqual((e["title"], e["tags"]), ("甲乙Fes 09", ["生诞"]))
        e, = host("甲乙 IDOL FES VOL.13\n📅时间:2026年12月12日(周六)\n开场:12:30 / 开演:12:45\n场地:红节奏livehouse长沙\n预售:68元\n特别环节: 甲团莫莫生日SP")
        self.assertEqual(e["tags"], [])

    def test_clocks_said_in_other_ways(self):
        for line, want in (("开始:14时10分", ("14:10", None)), ("开场:【12:00】|结束:【16:00】", ("12:00", "16:00")), ("将与@甲团Alpha 一同于19:00为大家献上演出", ("19:00", None))):
            e, = host(f"甲乙idol live vol.3\n2026.12.19\n地点:深圳九序音乐中心\n预售:58元\n{line}")
            self.assertEqual((e["start"] or e["open"], e["end"]), want, line)

    def test_the_second_show_of_the_day_is_free(self):
        e, = team("🏰活动预告🏰\n\n12.20(日)in DDC\n「甲乙那朵花·叁拾」\n网页链接\n\n👑出席成员:莫莫 果果\n🪄演出时间:12:50-13:10\n🪞特典时间:16:15-19:15\n\n「再登楼·第九层」莫莫生日sp\n❗️无料入场\n演出时间:15:30-15:55")
        self.assertEqual((e["title"], e["city"], e["tags"]), ("甲乙那朵花·叁拾", "北京", []))


class Fair(unittest.TestCase):
    TEXT = "某某团2027的第一次见面✨\n和我们前往中原大地 逛郑州平行线动漫展\n📆2027.1.2📍郑州·中原国际会展中心 🕙10:00\n🎫B站 💰75 早鸟39 现场88 VIP168 🔗评论区\n*我团演出时间待定,建议大家尽早入场!"

    def test_a_group_at_a_convention(self):
        """团体说自己去漫展：演出名就是漫展的名字，场地后面跟着的时间不算在场地里。"""
        [e] = parse_post(self.TEXT, dt.datetime(2026, 12, 4, 15, 30), own=True)
        self.assertEqual((e["title"], e["date"], e["city"], e["venue"]), ("郑州平行线动漫展", "2027-01-02", "郑州", "郑州·中原国际会展中心"))
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("普通票", 75), ("早鸟票", 39), ("现场票", 88), ("VIP票", 168)])


class ShowsAudited(unittest.TestCase):
    def test_mask_stage_is_in_beijing(self):
        """「MaskStage」也是北京那家；「无料入场」「免费入场」是说明，不是团名。"""
        e, = parse_post("某某乌托邦Vol.1\n📅日期:2027年1月10日\n📍地点:MaskStage\n出演团体:\n甲团Alpha\n乙团Beta\n丙团Gamma\n无料入场\n免费入场", dt.datetime(2026, 12, 28, 20))
        self.assertEqual((e["city"], e["lineup"]), ("北京", ["甲团Alpha", "乙团Beta", "丙团Gamma"]))

    def test_a_block_for_each_day(self):
        """「Day 1 / 演出地址 / 演出时间:12月31日」：地址写在日期前面，也是这一天的；「萌趣场」就是萌趣厂。"""
        text = "【某某剧场本周演出情报】\nDay 1\n🎟️演出地址:聚一场/武汉市某某广场5楼\n🎤演出时间:12月31日(周四)20:55-21:15\n\nDay 2\n🎟️演出地址:武汉MAO Livehouse\n🎤演出时间:1月1日(周五)16:40-16:57"
        self.assertEqual([(d[5:], c, h) for d, c, h in trips(text, dt.date(2026, 12, 30))], [("12-31", "武汉", None), ("01-01", "武汉", "MAO Livehouse")])
        self.assertEqual([*parser.stages("上海 萌趣场")], [*parser.stages("上海 萌趣厂")])

    def test_the_number_of_a_stop_is_not_an_hour(self):
        """「行程1:12月31日」「场次2:12.06」：冒号前面是第几场；「入场12:05」照旧是时间。"""
        at = dt.date(2026, 12, 1)
        self.assertEqual([str(d) for _, d in parser.find_event_dates(parser.normalize("行程1:12月31日(周四)|某某之夜\n行程2:1月2日|某某 Fes"), at)], ["2026-12-31", "2027-01-02"])
        self.assertTrue(parser.maybe_show("某团|本周活动预告\n\n行程1:12月31日(周四)|某某之夜"))

    def test_the_next_stage(self):
        """歌单最后一行「Next Stage:1.3 武汉 in 元气幻界」「THE NEXT 1.1武汉」：下一场在哪。没写在哪的不算行程。"""
        at = dt.date(2026, 12, 30)
        for text, day in (("歌单\n1.某某歌\n\nNext Stage:1.3 武汉 in 元气幻界\n#某某#", ("2027-01-03", "武汉", "元气幻界")), ("💥 セトリ💥\n\n2026.12.26\nSE.\n1.某某歌\n\n💥THE NEXT 1.1武汉💥", ("2027-01-01", "武汉", None)),
                          ("Next Live 12月31日晚 广州", ("2026-12-31", "广州", None)), ("Next Stage ▸ 12.31", None)):
            self.assertEqual(parser.trips(text, at), [day] if day else [])

    def test_a_space_after_the_year(self):
        """「————2026 12.31 in杭州———」：年份后面空一格。行里别的「2025 2.0」不是日子。"""
        text, at = "————2026 12.31 in杭州———\n\n『2026杭州某某年会』\n出席成员:全员", dt.date(2026, 12, 30)
        self.assertEqual(parser.trips(text, at), [("2026-12-31", "杭州", None)])
        self.assertIn("2026杭州某某年会", parser.outings(text, at)[12, 31])
        self.assertEqual(parser.find_event_dates(parser.normalize("STARRY FES 2025 2.0\n生日:2009 9.23"), at), [])
        for text in ("场地1:12.5元", "活动1:12.5元", "演出1:12.05.30", "开场12:05"):
            self.assertEqual(parser.normalize(text), text)

    def test_a_notice_on_the_day_is_not_a_name(self):
        """「【今日公演通知】」不是演出名；「今日开票|…🎆TT来咯!速来抽奖」只留中间那一段。"""
        text = "✨【今日公演通知】\n预售票已全部售罄!!本场不设当日票售卖!\n\n📅甲团·未来~ALPHA 1st Anniversary~\n日期:12月30日\n会场:聚一场8号馆\n时间:入场 19:00 / 开演 19:30"
        self.assertEqual([(e["title"], e["start"]) for e in parse_post(text, dt.datetime(2026, 12, 30, 12), own=True)], [("甲团·未来~ALPHA 1st Anniversary~", "19:30")])
        for raw, name in (("今日开票|@ JAM上海 POP Vol.11🎆TT来咯!速来抽奖", "@ JAM上海 POP Vol.11"), ("某某 Fes Vol.3 时间表公开", "某某 Fes Vol.3"), ("开票!某某偶像之夜", "某某偶像之夜")):
            self.assertEqual(parser.clean_title(raw), name)

    def test_whose_last_show_it_is(self):
        """「将筹备 小蓝Rin毕业SP 特别演出,作为最终场次」下面列着「1.22 最终场」：是她的毕业场；整个团最后一场的，还写最终场。"""
        text = "【甲团Alpha成员毕业通知】\n%s\n为圆满收官小蓝的舞台旅程,将筹备 小蓝Rin毕业SP 特别演出,作为最终场次。\n本次演出定于 2027.01.22 ,更多信息请关注官方微博。\n毕业前剩余场次如下:\n12.25-12.27、1.16-1.17\n1.22 最终场"
        got = lambda s: [(e["date"], e["title"]) for e in feasts(s, dt.date(2026, 12, 23), "甲团Alpha")]
        self.assertEqual(got(text % "小蓝Rin 自 2027年1月22日 正式毕业"), [("2027-01-22", "甲团Alpha 小蓝Rin 毕业SP")])
        self.assertEqual(got(text % "甲团Alpha 将于 2027年1月22日 解散"), [("2027-01-22", "甲团Alpha 最终场")])
        self.assertEqual(got("行程\n1.22 最终场"), [("2027-01-22", "甲团Alpha 最终场")])
        self.assertEqual(got("【甲团 全员毕业公告】\n甲团现体制将于1月22日全员毕业\n目前暂定剩余场次:\n1月17日\n1月22日\n于1月25日-2月28日内联系官微处理退款"), [("2027-01-22", "甲团Alpha 最终场")])
        self.assertEqual(got("成员莫莫将于1月22日毕业\n全员感谢大家"), [])
        self.assertEqual(got("自2027年1月22起甲团终止现体制运营。\n现体制剩余演出场次如下:\n2027.1.10\n出席成员:莫莫\n2027.1.22\n出席成员:全员"), [("2027-01-22", "甲团Alpha 最终场")])
        self.assertEqual(got("自2027年1月22日起甲团终止现体制运营。\n最后一场演出:\n2027.1.10"), [])
        self.assertEqual([got(f"已确定行程\n1月10日 成都\n💿1月22日💿 {x}\n1月23日 成都") for x in ("甲团Alpha OM最终次", "甲团OM最终次", "最终次特典 换礼")], [[("2027-01-22", "甲团Alpha OM最终次")]] * 2 + [[]])

    def test_two_days_on_one_line(self):
        """行程里两天写在一行：「1月23-24日 广州」「1.16/17 上海」「1.23/1.24合肥」，每天都去；「2027.2.27.合肥」后面多个点。"""
        at = dt.date(2026, 12, 28)
        got = lambda s, *a: [(d[5:], c, h) for d, c, h in trips(s, at, *a)]
        self.assertEqual(got("1月9-10日 长沙\n1.16/17 上海\n1.23/1.24合肥"), [("01-09", "长沙", None), ("01-10", "长沙", None), ("01-16", "上海", None), ("01-17", "上海", None), ("01-23", "合肥", None), ("01-24", "合肥", None)])
        self.assertEqual(got("2027.1.27.合肥\n1.3 广州"), [("01-27", "合肥", None), ("01-03", "广州", None)])
        self.assertEqual(got("1月2日-3日 上海\n1.2 新世界树\n1.3 聚一场8号馆"), [("01-02", "上海", "新世界树剧场"), ("01-03", "上海", "聚一场8号馆")])
        self.assertEqual(got("1.5-30 广州"), [])  # 一整个月，不是天天去

    def test_the_two_months_run_from_today(self):
        """半个月前置顶的行程，往后两个月从今天算；没写年份的还是照写的那天算。"""
        at, today = dt.date(2026, 12, 14), dt.date(2026, 12, 29)
        self.assertEqual([trips("2.27 合肥", at), trips("2.27 合肥", at, today)], [[], [("2027-02-27", "合肥", None)]])
        self.assertEqual(trips("1.10 长沙", dt.date(2026, 1, 5), today), [("2026-01-10", "长沙", None)])  # 去年写的，不是 2027 年

    def test_the_hall_on_a_line_of_its_own(self):
        """日期一行、场地一行、时间一行；每一场前面编了号的。"""
        ref = dt.date(2026, 12, 29)
        text = "元旦活动\n12月31日\n某某之夜 in 上海\n—— 某某 新世界树剧场 ——\n演出时间15:20-15:40\n\n1月1日\n世界树\n演出时间15:15-15:30\n特典时间1545-1715 平特f\n\n1月2日\n@ 某某 Vol.11\n聚8场\n演出时间12:40-13:00"
        self.assertEqual(trips(text, ref)[-2:], [("2027-01-01", "上海", "新世界树剧场"), ("2027-01-02", "上海", "聚一场8号馆")])
        text = "👾【关卡014】2026.12.31\n【某某之夜 in 上海】\n\n活动地址:上海市黄浦区南京西路2-68号新世界城12F 新世界树剧场\n票务信息:\n\n👾【关卡015】2027.01.01\n【待公布】\n\n活动地址:上海市黄浦区南京西路2-68号新世界城12F 新世界树剧场\n票务信息:\n某某演出时间:"
        self.assertEqual(trips(text, ref), [("2026-12-31", "上海", "新世界树剧场"), ("2027-01-01", "上海", "新世界树剧场")])
        self.assertEqual(trips("1月1日\n世界树下的约定\n1月2日\n又又想你了\n1月3日\n特典在又又中心二楼", ref), [])

    def test_other_ways_to_write_the_day(self):
        """「12·31/广州」月、日都写两位数才算；「13.31」夹在 12.27 和 1.1 中间只能是 12.31；一行好几段「日期＋城市」逐段读；「12.25/26/27」每天都去。"""
        ref, today = dt.date(2026, 12, 18), dt.date(2026, 12, 29)
        got = lambda s, *a: [d[5:] for d, *_ in trips(s, ref, *a)]
        self.assertEqual(trips("【2026未来行程】\n12·27/广州\n12·31/广州\n01·09/长沙http://t.cn/A\n01·16/广州 ☀️MINI OM", ref), [("2026-12-27", "广州", None), ("2026-12-31", "广州", None), ("2027-01-09", "长沙", None), ("2027-01-16", "广州", None)])
        self.assertEqual((got("1·9 广州\n1·16 广州"), got("12.5郑州 本番歌单\n1·ハピハピ法被 郑州\n2·6秒エンパシー 郑州", today)), ([], []))
        self.assertEqual(got("魔法旅程:\n12.26 成都 麓湖\n12.27 成都 麓湖\n13.31 成都\n1.1 成都\n1.2 成都"), ["12-26", "12-27", "12-31", "01-01", "01-02"])
        for rows in ("12.5 成都\n13.20 成都\n1.31 成都", "1.1 成都\n13.31 成都\n12.27 成都", "12.27 成都\n13.30 开场\n1.1 成都", "13.31 成都\n1.1 成都", "12.27 成都\n某某专场\n13.31 成都\n1.1 成都"):  # 说不准是几月的、是钟点的、前后不挨着的
            self.assertEqual([d for d in got(rows) if d not in ("12-27", "01-01", "01-31")], [], rows)
        self.assertEqual([x[0] for x in trips("剩余场次:\n2026:\n12.06长春、12.16长春、12.26长春、12.31长春\n2027:\n01.10长春", dt.date(2026, 11, 27))], ["2026-12-06", "2026-12-16", "2026-12-26", "2026-12-31", "2027-01-10"])
        self.assertEqual([(d[5:], c) for d, c, _ in trips("12.26 杭州 / 1.9上海", ref)], [("12-26", "杭州"), ("01-09", "上海")])
        self.assertEqual(trips("行程\n1.3 hou\n1.9 九序\n1.10 原鼓\n1.16 kkone", ref), [("2027-01-03", "深圳", "HOU LIVE"), ("2027-01-09", "深圳", "九序音乐中心"), ("2027-01-10", "深圳", "原鼓LIVE"), ("2027-01-16", "深圳", "HOU LIVE")])
        self.assertEqual(trips("12.26 /🔮 预言指引位置\n「12.26」某某偶像日 ShenZhen vol.04 × 某某偶像见面会\n📍地址:广东省深圳市福田区KK ONE购物中心负一层B112aHouLive\n👗 演出及特典服装:棒球服", ref), [("2026-12-26", "深圳", "HOU LIVE")])
        self.assertEqual(trips("公开行程\n1.3苏州金地广场二周年庆\n1.9南岸livehouse", ref), [("2027-01-03", "苏州", None), ("2027-01-09", "苏州", "南岸Livehouse")])
        self.assertEqual(trips("8.22成都某某 Live(晚场)\n9.5成都in 某某场\n10.4成都某某场\n11.6成都某某 Live\n11.21-11.22合肥某某\n12.5成都某某 vol.02\n12.31成都????in 天府红7F(跨年咯)!\n1.1成都?????(元旦节快乐🎉)", dt.date(2026, 12, 28)),
                         [("2026-12-31", "成都", "胜记冰室"), ("2027-01-01", "成都", None)])  # 从夏天一路排到明年一月，只听后面这几天
        self.assertEqual(trips("🕊️ 行程\n🎐 深圳12.6 福田区KK ONE购物中心\n12月\n🎐 广州12.20 小月生诞\n📅广州 12.27(天) 中大二\n1月\n🎐 深圳1.1 宝安区九序音乐中心\n🎐 深圳1.3 福田区KK ONE购物中心负一层 HOULIVE 猫猫生诞", ref),
                         [("2026-12-20", "广州", None), ("2026-12-27", "广州", "MAO Livehouse"), ("2027-01-01", "深圳", "九序音乐中心"), ("2027-01-03", "深圳", "HOU LIVE")])  # 城市写在日期前面，一行一场
        self.assertEqual(got("🎐活动行程\n 12.31郑州\n 1.3武汉\n ……\n🎐结束行程\n 4.25郑州\n 5.5 郑州\n 10.5太原\n 12.6天津\n 12.26郑州"), ["12-31", "01-03"])
        self.assertEqual(got("「未来行程」\n12.27广州\n12.31 广州\ncoming soon\n\n「闪耀完成」\n8.15 某某 Fes.in喜邻里\n9.06 小某生诞祭\n10.1 某某派对\n10.18 某某 广州"), ["12-27", "12-31"])
        self.assertEqual(got("•近期行程:\n9.19 西安\n9.25 西安\n9.26 西安\n10.18 西安\n11.7 成都\n12.12 西安\n12.17 西安\n----------------\n12.26 西安\n12.31 西安 网页链接"), ["12-26", "12-31"])  # 横线下面只剩这个月的
        self.assertEqual(trips("12.31-1.2活动安排💿\n时间⏰: 2026.12.31(周四)\n演出衣装:蝴蝶\n地点📍:不歪艺术空间(mini厅)\n时间⏰: 2027.1.1(周五)\n地点:暂定\n时间⏰: 2027.1.2(周六)\n地点:不歪艺术空间(mini厅)", ref),
                         [("2026-12-31", "成都", "不歪艺术空间"), ("2027-01-02", "成都", "不歪艺术空间")])  # 标签和冒号中间夹着小图标
        self.assertEqual(got("12.26 上海 MAO 12.26 某某 BIRTHDAY SPECIAL"), ["12-26"])
        self.assertEqual(got("预告:\n12.25/26/27 武汉\n12.31 武汉\n1.23/24 武汉"), ["12-25", "12-26", "12-27", "12-31", "01-23", "01-24"])
        self.assertEqual((got("1.9/16/23 上海"), got("1.16/18 上海"), got("1.9、10、11日 上海"), got("1/9/27 上海"), got("1.9/10:30 上海")), (["01-09", "01-16", "01-23"], ["01-16", "01-18"], ["01-09", "01-10", "01-11"], ["01-09"], ["01-09"]))
        self.assertEqual(got("后续活动:\n12.27沈阳\n往期活动:\n1.4 沈阳\n1.7/20/27 沈阳剧场拯救计划！\n1.24/25/31 沈阳"), ["12-27"])  # 往期的，连着写几天也不算
        self.assertEqual([*parser.outings("1.1-2in 昆明🎂")], [(1, 1)])
        long = "2025.12.31日初披露!一起迎接2026年吧!\n可公开行程\n✔2025\n12.31 in成都 初披露\n2026\n✔01.03 in成都\n✔12.26in成都\n12.31in 成都 二周年\n2027.1.3 in 北京"
        self.assertEqual({k: v.split("\n")[0].strip() for k, v in parser.outings(long, dt.date(2026, 12, 28)).items()}, {(12, 31): "in 成都 二周年", (1, 3): "in 北京", (12, 26): "in成都"})  # 去年的同一天不算
        self.assertEqual(parser.outings("2026年1月1日 上海 某某节", dt.date(2026, 12, 28))[1, 1].strip(), "上海 某某节")  # 年份写错的照样算
        self.assertEqual({k: v.strip() for k, v in parser.outings("12.26/27 杭州 某某文化年会\n1.9、1.10 长沙\n1.10 长沙 某某动漫节").items()}, {(12, 26): "杭州 某某文化年会", (12, 27): "杭州 某某文化年会", (1, 9): "长沙", (1, 10): "长沙 某某动漫节"})

    def test_a_city_with_one_question_mark(self):
        """「1.9 合肥 ?」去不去还没定，不算；三个问号说的是活动还没公布，照旧算；「成都·?🎂」是场地没定。"""
        ref = dt.date(2026, 12, 26)
        got = lambda s: [(d[5:], c) for d, c, _ in trips(s, ref)]
        self.assertEqual(got("🌙12.31 杭州-2026某某年会\n🌙1.1 ？\n🌙1.9 合肥 ？\n🌙1.31 Chicago ？"), [("12-31", "杭州")])
        self.assertEqual(got("1.10南京\n1.17上海？\n1.16(六)上海?\n1.30 广州 ?(待定)\n1.23合肥🩷🎂"), [("01-10", "南京"), ("01-23", "合肥")])
        self.assertEqual(got("1.16  广州 ？？？\n1.17 武汉,???\n1.1 成都·？🎂\n1.3 上海 ???♟"), [("01-16", "广州"), ("01-17", "武汉"), ("01-01", "成都"), ("01-03", "上海")])
        self.assertEqual(got("1.17上海？\n📍聚8场"), [("01-17", "上海")])  # 下面写了在哪

    def test_a_pin_rewritten_nobody_knows_when(self):
        """七月发的置顶，表是后来改的、又没给修改时间：最近一行离发帖两个月以上、都排在今天前后的，按今天算。"""
        today = dt.date(2026, 12, 29); got = lambda s, at, stale=True: [(d, c, h) for d, c, h in trips(s, at, today, stale) if d >= "2026-12-29"]
        rows = "✶行程安排✶\n12.19 新世界城\n12.20 MAO LIVEHOUSE\n12.24 新世界树\n12.31 ？\n01.01 新世界树\n01.02 聚八场\n01.10 新世界树\n01.16 MAO LIVEHOUSE\n01.24 五角场"
        want = [("2027-01-01", "上海", "新世界树剧场"), ("2027-01-02", "上海", "聚一场8号馆"), ("2027-01-10", "上海", "新世界树剧场"), ("2027-01-16", "上海", "MAO Livehouse"), ("2027-01-24", "上海", None)]
        self.assertEqual([got(rows, dt.date(2026, 7, 1)), got(rows, dt.date(2026, 7, 1), False), got(rows, dt.date(2025, 12, 20))], [want, [], []])
        show = "演出：\n12.20 某某 Festival无锡mao\n12.24鼎植\n12.25 某某 Festival mao\n1.8鼎植\n1.16聚八\n1.17 聚八\n1.24 某某 Festival mao"
        self.assertEqual(got(show, dt.date(2026, 8, 20)), [("2027-01-08", "上海", "鼎植偶像公园"), ("2027-01-16", "上海", "聚一场8号馆"), ("2027-01-17", "上海", "聚一场8号馆"), ("2027-01-24", "上海", "MAO Livehouse")])
        self.assertEqual(got(show, dt.date(2026, 12, 18), False), got(show, dt.date(2026, 8, 20)))  # 去过一趟无锡，不碍着往后几行补城市
        for text, at in (("行程\n1.10 广州\n1.17 广州\n1.24 广州", dt.date(2026, 3, 1)), ("行程\n1.10 广州\n3.7 广州\n5.2 广州", dt.date(2026, 8, 20)),
                         ("2026某团行程\n1.10 广州\n1.17 广州", dt.date(2026, 8, 20)), ("往期行程:\n1.10 广州\n1.17 广州", dt.date(2026, 8, 20)), ("行程\n8.22 广州\n12.26 广州\n1.10 广州", dt.date(2026, 8, 20)),
                         ("后续活动:\n1.17沈阳\n1.23沈阳\n往期活动:\n1.24 沈阳\n1.31 沈阳", dt.date(2024, 12, 15))):  # 刚演完的、一整年都列着的、写明了哪一年的、往期的、发了一年多的
            self.assertEqual(got(text, at), [], text)

    def test_going_to_a_named_event(self):
        """「1.3 广州 某某《…》」「OFF会」：说的是别处的一场，不拿来和同城同一天的团归到一起。"""
        self.assertEqual(trips("⏰成都 12月31日\n🏠地址:???\n⏰成都 1月1日", dt.date(2026, 12, 28)), [("2026-12-31", "成都", None), ("2027-01-01", "成都", None)])
        year = "\n".join(f"✔{m}.{d} in成都" for m in range(1, 13) for d in ("05", "20"))  # 一整年都列着，演过的打了勾
        self.assertEqual(trips(f"2026\n{year}\n12.31in 成都\n2027.1.3 in 北京", dt.date(2026, 12, 28)), [("2026-12-31", "成都", None), ("2027-01-03", "北京", None)])
        self.assertEqual(trips(f"✔2025\n12.31 in成都 初披露\n2026\n{year}\n2027.1.3 in 北京", dt.date(2026, 12, 28)), [("2027-01-03", "北京", None)])  # 去年的那天
        self.assertEqual(trips("12.31 广州 OFF会 (线下聚会)\n1.3 广州 某某《星际旅行》\n1.9 广州", dt.date(2026, 12, 28)), [("2027-01-09", "广州", None)])

    def test_an_egg_is_a_birthday(self):
        """「上海 💙🥚」：💙 是谁，看下面的成员表。"""
        got = lambda s: [(x["title"], x["city"]) for x in feasts(f"演出行程\n01.03(日)上海\n{s}\n成员\n💙@Aoi_甲团\n💜@Mia_甲团", dt.date(2026, 12, 28), "甲团Alpha")]
        self.assertEqual([got("01.09(土)上海 💙🥚"), got("01.09(土)上海 🌻🥚")], [[("甲团Alpha Aoi 生诞", "上海")], []])

    def test_a_birthday_at_a_hall(self):
        """「2027.1.17 世界树 🫧🎂」：只写了场地，也知道是哪座城市。"""
        self.assertEqual([(x["date"], x["city"], x["venue"], x["title"]) for x in feasts("近期活动预告\n2027.1.16 世界树\n2027.1.17 世界树 🫧🎂", dt.date(2026, 12, 28), "幻夢YUMEUTSUTSU")], [("2027-01-17", "上海", "新世界树剧场", "幻夢YUMEUTSUTSU 生诞")])

    def test_filming_the_performance(self):
        self.assertEqual(find_cam("因不可抗力,部分禁止摄像(特调除外)另有官摄为小偶像们记录表演时刻,请大家开心享受派对"), [[0, "部分禁止摄像（特调除外）"]])

    def test_goods(self):
        self.assertEqual(team("▀▄「甲团圣诞🎄宿题切预售」▄▀\n\n【参与成员】\n@甲团-莫莫 \n@甲团-果果 \n@甲团-圆圆 \n\n【贩售价格】\n宿题:💰120/张\n\n1️⃣圣诞手渡\n【截止时间】\n2026/12/15 20:00\n【购买方式】\n扫描图中二维码(微店)下单"), [])
        self.assertEqual(team("【甲团3rd Anniversary Merch】\n(贩卖时间:12.23 15:00-12.25 20:00)\n\n三款限定设计,完整构成。", dt.datetime(2026, 12, 23, 13, 10)), [])

    def test_bands(self):
        self.assertEqual(host("某某四夜band only2.0\n2026.12.19 19:00\n地点:武汉VOX\n参演乐队:甲-乙-丙\n预售:88元"), [])

    def test_shared_for_a_friend_and_a_ban(self):
        self.assertEqual(host("【友好宣传分享】十年拾遗\n十周年演唱会 佛山收官站\n📍佛山 · UIG工坊\n📅12月28日 19:30"), [])
        self.assertEqual(host("【出禁通知】\n在2026年12月12日武汉进行的甲团一周年活动中,某某扰乱秩序,禁止任何形式的预约、购票。\n甲团运营组\n2026年12月18日", dt.datetime(2026, 12, 18, 12, 0)), [])

    def test_looking_back(self):
        self.assertEqual(team("2026.12.09【甲团生诞祭】\n歌曲List\n1.甲\n2.乙\n12.10【乙团生日SP】\n演出歌单\n1.丙"), [])
        self.assertEqual(find_event_dates(normalize("祝莫莫12月12日生日快乐以及12月11日生日sp顺利举办"), AT.date())[0][1], dt.date(2026, 12, 11))


class DayThenHall(unittest.TestCase):
    def test_the_hall_after_the_day(self):
        """「📍2027年1月17日(午场)in上海·MAO Livehouse」：日子后面才是地方；「📌1月17日前联系…」不是。"""
        for text, want in (("📍2027年1月17日(午场)in上海·MAO Livehouse", "上海·MAO Livehouse"), ("📍2027.1.17 @上海·新歌空间", "上海·新歌空间"), ("📌2027年1月17日前联系场务领取", None)):
            self.assertEqual(find_venue(normalize(text)), want, text)

    def test_a_date_and_a_name_after_the_pin(self):
        self.assertEqual(find_venue(normalize("📍12月19日(六)💛甲乙FES!Vol.78 ~莫莫生诞祭~\n活动链接:网页链接\n地点:门空间TheDoorSpace")), "门空间TheDoorSpace")
        self.assertIsNone(find_venue(normalize("📍 12月31日(四)「甲乙跨年音乐分享沙龙」\n活动链接:网页链接")))
        self.assertEqual(find_venue(normalize("📍 活动信息\n· 时间:12月26日\n· 地点:杭州市拱墅区迷笛LIVE")), "杭州市拱墅区迷笛LIVE")

    def test_in_a_hall(self):
        self.assertEqual(find_venue(normalize("2026.12.05 in 新世界树剧场")), "新世界树剧场")
        out = team("甲团Alpha time\n\n2026.12.24 in 世界树 甲乙 IDOL Fes\n演出时间:15:20-15:40\n出席成员:莫莫、果果\n\n2026.12.26 in 世界树 甲乙 IDOL Fes\n演出时间:14:20-14:40\n出席成员:莫莫、果果")
        self.assertEqual(col(out, "venue", "title"), [("世界树", "甲乙 IDOL Fes")] * 2)

    def test_an_address_and_the_hall_below(self):
        self.assertEqual(find_venue(normalize("❣️天津市河东区津塘路146号某某PARK 4号楼\n二十年音乐现场")), "二十年音乐现场(天津市河东区津塘路146号某某PARK 4号楼)")

    def test_a_pin_before_a_city_or_a_shop(self):
        self.assertIsNone(find_venue(normalize("📍上海:\n@甲团Alpha\n📌 平台:秀动,链接见图二")))
        self.assertIsNone(find_venue(normalize("【会场】(只提供給確認參加及完成支付費用的人仕)")))

    def test_cities(self):
        for hall, city in (("西演SPACE·光圈CLUB", "西安"), ("1701LiveHouse", "南京"), ("江阴 南门八佰伴A馆", "无锡"), ("聚一场 江汉区佳丽广场五楼", "武汉"), ("某某IDOL 南京西", None)):
            self.assertEqual(find_city(hall), city, hall)


class GroupsOwnParty(unittest.TestCase):
    def test_a_party_with_tickets(self):
        """「2026.12.28 晚上22:00开🎫」是开票；「特典会时间:2027.01.01 24:00-2:00」还是前一晚那场。"""
        text = "【JOYFUL动物园跨年派对✨】\n🎫派对入场券 109/枚\n 【仅限15枚 2026.12.28 晚上22:00开🎫】\n🎮派对时间:2026.12.31 20:00-23:59\n💫全员跨年倒计时:23:59-24:00\n📸特典会时间:2027.01.01 24:00-2:00(凌晨)\n🕹️派对游玩项目:\n1.立直麻将\n🔻派对举办地点:长沙市岳麓区麓山南路4号 甜梦屋"
        [e] = parse_post(text, dt.datetime(2026, 12, 28, 19), own=True)
        self.assertEqual((e["title"], e["date"], e["start"], e["end"], e["city"], e["sale_at"], [p["price"] for p in e["prices"]]), ("JOYFUL动物园跨年派对✨", "2026-12-31", "20:00", "24:00", "长沙", "2026-12-28T22:00", [109]))
        self.assertEqual([hosted("信号灯Joyful", x) for x in (e["title"], "某某 POP Vol.3", "别人家的派对")], [True, False, False])
        self.assertTrue(hosted("GWIDOL团", "GW idoldoll 珠江跨年航班"))

    def test_her_own_name_above_the_title(self):
        """第一行「甲团序曲 · Alpha」只是自己的名字，下一行「新年 KTV/桌游 off 会」才说是什么；「优先票|5000 积分+¥168」是 168 元，还要 5000 积分。"""
        text = "甲团序曲 · Alpha\n\n新年 KTV/桌游 off 会\n\n旧岁落幕,新章启幕 ✨\n\n📅 时间|2027.01.03\n⏰ 开场|14:00\n📍 地点|某某广场附近\n🎫 票务信息\n▪️ 优先票|5000 积分+¥168(限 10 张)\n▪️ 普通票|¥218(限 10 张)"
        [e] = parse_post(text, dt.datetime(2026, 12, 29, 18), own=True)
        self.assertEqual((e["title"], e["start"], [(p["name"], p["price"]) for p in e["prices"]]), ("甲团序曲 · Alpha 新年 KTV/桌游 off 会", "14:00", [("优先票（需5000积分）", 168), ("普通票", 218)]))
        self.assertEqual(parse_post(text.replace("新年 KTV/桌游 off 会", "莫莫生诞物贩预约"), dt.datetime(2026, 12, 29, 18), own=True)[0]["title"], "甲团序曲 · Alpha")

    def test_where_the_ship_leaves(self):
        """「活动地点:某某号」下面写着「登船地点:某某码头」：括号里写上码头，不然不知道去哪。"""
        text = "❄️ ALPHA 珠江跨年航班 ❄️\n📅 活动日期:2026 年 12 月 31 日\n⏰ 活动时间:21:00—00:30\n📍 活动地点:珠江某某号\n📍 登船地点:珠江夜游某某码头\n🎫 购票方式:详见海报二维码"
        [e] = parse_post(text, dt.datetime(2026, 12, 28, 17), own=True)
        self.assertEqual((e["venue"], e["start"], e["end"]), ("珠江某某号(珠江夜游某某码头)", "21:00", "24:30"))

    def test_the_slogan_above_the_name(self):
        """「甲团 喊你一起跨年啦」是口号，下面「12月31日 🍻 某某跨年干杯夜」才是名字；「票务:免费 时间:18:00」写在同一行。"""
        text = "ALPHA 喊你一起跨年啦✨\n@甲甲 @乙乙 \n12月31日 🍻🍻🍻 某站跨年干杯夜\n在黄石·点石成金,快乐起飞! \n🎫票务:免费 🆓 🕕时间:18:00 \n📍地址:湖北省黄石市交通路步行街\n共有三大区域"
        got = parse_post(text, dt.datetime(2026, 12, 29, 19, 15), own=True)
        self.assertEqual([(e["title"], e["date"], e["start"], e["city"], e["venue"]) for e in got], [("某站跨年干杯夜", "2026-12-31", "18:00", "黄石", "湖北省黄石市交通路步行街")])

    def test_everyone_comes_is_not_the_name(self):
        """「参与成员:…【全员出席!】」不是演出名，第一行才是；名字中间的烟花只是隔开。"""
        text = "🎆初空花火,岁末夜明🎆轰趴OFF会\n\n📆时间:2026年12月31日\n⏰Open:18:30\n Start:19:00-??:??\n📍地点:福州市某某别墅区A606\n\n参与成员:🩷🩵❤️💜🤍【全员出席!】"
        self.assertEqual(find_title(normalize(text)), "初空花火,岁末夜明 轰趴OFF会")

    def test_acts_line_by_line_under_her_own_name(self):
        """自己主办的小场：没写「阵容」，参演的一行一个，自己那行是「@自己」。"""
        text = "「次元计划」vol.2\n主催@甲团Alpha\n\n演出时间:2026.12.31\nstart:15:00\n 无料入场\n\n详细地址:徐州市云龙区某某路58号(某某门口)\n@甲团Alpha\n乙团Beta(乐队)"
        self.assertEqual(beside(text, "甲团Alpha"), ["甲团Alpha", "乙团Beta"])
        self.assertEqual(beside(text.replace("主催@甲团Alpha", "主催@某某偶像日"), "甲团Alpha"), [])
        self.assertEqual(beside(text.replace("\n@甲团Alpha\n乙团Beta(乐队)", ""), "甲团Alpha"), [])
        got = parse_post("某某偶像日 Vol.229\n日期:2027年1月3日\n时间:15:45入场|16:00正式开演\n地址:上海市某某路823号 聚一场5号馆\n演出排期:\n甲团Alpha|16:00-16:20\n乙团Beta|16:20-16:40\n丙团Gamma|16:40-17:00\nDELTA+莫莫出道一周年SP17:00-17:20", dt.datetime(2026, 12, 29, 19))[0]
        self.assertEqual((got["lineup"], got["end"]), (["甲团Alpha", "乙团Beta", "丙团Gamma", "DELTA"], "17:20"))  # 最后一行漏了竖线
        for t in ("🛒 购买渠道:NexPro 微商城,见评论区", "票务见评论区~", "🎫票务(见评论):", "【门票信息🎫】见评论区二维码", "🎫购票信息稍后更新在评论区", "票务信息已更新至评论区", "open 19:30 start 20:00\n\n🎫🔗见评论"):  # 没写明在哪个平台
            self.assertEqual(ticket_hint(t), "购票方式见原帖评论", t)
        for t in ("🔗购票链接:平台秀动,见评论区", "VD购买见评论🔗", "购票方式:网页链接 福利见评论区", "本次票务由主办方负责"):
            self.assertNotEqual(ticket_hint(t), "购票方式见原帖评论", t)
        self.assertEqual([ticket_hint(x) for x in ("🎫 购票方式:详见海报二维码", "票务:扫描海报二维码", "购票方式:网页链接 特典详情见海报")], ["购票码见海报", "购票码见海报", None])
        self.assertEqual(find_city("活动地点:珠江翡翠号\n登船地点:珠江夜游大沙头码头"), "广州")

        [e] = parse_post("某某粉丝见面\n特典会时间:2027.1.3 14:00\n地点:上海市黄浦区某某路2号 某某剧场\n入场券 50元", dt.datetime(2026, 12, 28, 19), own=True)
        self.assertEqual(e["date"], "2027-01-03")  # 只写了特典会哪天的，就是那天

    def test_twenty_minutes_on_stage_is_not_curtain_up(self):
        for line in ("演出时间:12.19 14:30-14:50", "🎵登台时间:12月19日 14:30-14:50"):
            e, = team(f"甲乙idol live vol.17网页链接\n{line}\n地点:聚一场8号馆\n出席成员:莫莫、果果")
            self.assertIsNone(e["start"], line)

    def test_two_hours_on_stage_is_our_own_show(self):
        e, = team("甲团Alpha 入侵情報\n2026.12.19(周六)\n演出时间:14:00-16:00\n地点:回授The Feedback(某某店)")
        self.assertEqual((e["title"], e["start"]), ("未命名场次", "14:00"))

    def test_where_we_show_up(self):
        for text in ("甲团Alpha次回演出情报\n12.19\n地点:聚一场8号馆\n演出时间:13:20-13:40\n出席成员:莫莫、果果\n演出服装:水手服", "【行程更新】\n12.19 聚一场8号馆 13:20-13:40\n12.20 新世界树剧场 15:00-15:20\n出席成员:莫莫、果果",
                     "🍃甲团本周春日时刻表🍃\n12.19 广州MAO 13:20-13:40\n12.20 广州SD 15:00-15:20", "甲团Alpha\n12.12\n地点:聚八场门口 E 桌\n时间: 13:20-14:50"):
            self.assertEqual(team(text), [], text)

    def test_nothing_said_yet(self):
        out = team("12.19、12.20演出信息:\n\n时间:12月19日(周六)\n活动:重庆浮岛 甲乙 IDOL LIVE Vol.30 网页链接\n地点:蜚声Livehouse\n出席成员:莫莫、果果\n演出时间:14:10-14:30\n\n时间:12月20日(周日)\n活动:待更新\n地点:待更新\n出席成员:莫莫、果果\n\n【团切】\n团切价格:200元")
        self.assertEqual(col(out, "date", "title", "venue", "prices"), [("2026-12-19", "重庆浮岛 甲乙 IDOL LIVE Vol.30", "蜚声Livehouse", [])])


class YearSlip(unittest.TestCase):
    def test_last_years_number_in_december(self):
        at = dt.datetime(2026, 12, 28, 14, 22)
        text = "「某某 LAND」\n📅 {}\n⏰ OPEN 10:40 START 11:00\n🚏某某LiveHouse\n🎫门票:\n普通票 88元\n甲团/乙团/丙团\n票务:秀动"
        read = lambda day, own=True, more="": [e["date"] for e in parse_post(text.format(day) + more, at, own=own)]
        self.assertEqual([read(d) for d in ("2026年1月2日 星期六", "2026.1.2", "26.1.2(周六)")], [["2027-01-02"]] * 3)
        self.assertEqual(read("2026年1月2日 星期五"), [])  # 星期对得上去年：真是去年的
        self.assertEqual(read("2026.6.2") + read("2026.1.2", more="\n往期活动回顾") + read("2026.1.2", own=False), [])


class SlashTimes(unittest.TestCase):
    def test_a_slash_before_the_time(self):
        for t, want in (("🕐时间 | 入场/13:20 开场/13:30", ("13:20", "13:30")), ("OPEN/18:00 START/18:30", ("18:00", "18:30")), ("OPEN/START 18:00/18:30", ("18:00", "18:30")), ("开场/13:30", (None, "13:30"))):
            self.assertEqual(parser.find_times(t), want, t)

    def test_other_ways_to_write_the_hours(self):
        """STRAT 是 START 打错了；「下午12:45」「演出时间段」；日期和时间在同一行；日期写了两遍，钟点跟着第二遍。"""
        day = "【霜降之夜】\n📍广州·粤發Live\n"
        for text, want in (("📅2027.1.9\nOPEN:18:10 STRAT:18:30", ("18:10", "18:30", None)), ("📅2027.1.9\n入场时间:下午12:45\n开演时间:下午1:00", ("12:45", "13:00", None)), ("📅2027.1.9\n演出时间段:16:00-22:00", (None, "16:00", "22:00")),
                           ("日期:2027年1月9日 时间:14:00-19:00", (None, "14:00", "19:00")), ("2027/1/9 霜降之夜\n\n🕒 2027.1.9 14:00", (None, "14:00", None))):
            e, = parse_post(day + text, dt.datetime(2026, 12, 25, 12))
            self.assertEqual((e["open"], e["start"], e["end"]), want, text)


class PlainWords(unittest.TestCase):
    AT = dt.datetime(2026, 12, 22, 9)

    def test_start_in_words(self):
        for t, want in (("🕓:14:00开始", "14:00"), ("预售 20:00开始售票", None), ("特典:16:00开始", None)):
            self.assertEqual(parser.find_times(t)[1], want, t)

    def test_a_list_ends_where_the_talk_begins(self):
        """名单下面接着写的说明不是团名；夹在两个 @ 中间没 @ 到的那个是。"""
        text = "派对嘉宾: @暗夜Main @溺夜时分OBo_Official Reset Two @Dream-Reset @蝉鸣骤雨之后_Official\n本场入场赠送盲盒红包\n奖池见💚\n此次特调收益全部捐赠\n请大家开心享受派对,合理安排出行"
        self.assertEqual(parser.find_lineup(text), ["暗夜Main", "溺夜时分OBo", "Reset Two", "Dream-Reset", "蝉鸣骤雨之后"])
        self.assertEqual(parser.find_lineup("参演:\n@仲夏夜 Midsummer Night\n@霜月 Frosty Moon\n@甲团\n@乙团")[0], "仲夏夜 Midsummer Night")

    def test_guests_then_our_own_members(self):
        self.assertEqual(parser.find_lineup("特邀团体:\n@META_Official\n@Chu2_Official\n@Moira命运之序_official\n出席成员:\n@甲团-九九\n@甲团-奈桃"), ["META", "Chu2", "Moira命运之序"])

    def test_places_tell_the_city(self):
        self.assertEqual([parser.venue_city(v) for v in ("梓驿Space(朝阳门店)", "聚一场8号馆", "又又中心", "梦歌音乐现场", "首章新所1号楼", "某某空间")], ["北京", "上海", "上海", "天津", "杭州", None])

    def test_an_address_is_not_a_name(self):
        text = "星映津湾Special Vol.02\n\n📅演出日期:2027年1月3日(周日)\n🕐开演时间:Open | 14:00 Start | 14:20\n📍演出地点:梦歌音乐现场\n【天津市河东区津塘路154号金地广场3层339】\n\n参演:\n@甲团 @乙团 @丙团"
        self.assertEqual([(e["title"], e["city"]) for e in parser.parse_post(text, self.AT)], [("星映津湾Special Vol.02", "天津")])
        self.assertEqual([parser.born(x) for x in ("出道两周年庆生日", "多莉生日SP")], [False, True])

    def test_two_groups_one_short_name(self):
        self.assertEqual([parser.clean_group(n) for n in ("Astra女子偶像团体", "Alpha女子偶像团体", "Astra")], ["Astra女子偶像团体", "Alpha", "Astra"])

    def test_plan_with_only_a_city(self):
        text = "近期活动预告🎫\n\n12.26 太原 闪耀偶像日 VOL.24 圣诞派对\n1.3 太原 小藻生日SP\n1.23 太原\n\n……"
        self.assertEqual([(e["date"][5:], e["city"], e["title"]) for e in parser.parse_plan(text, self.AT, "TiARA_Official")],
                         [("12-26", "太原", "闪耀偶像日 VOL.24 圣诞派对"), ("01-03", "太原", "小藻生日SP"), ("01-23", "太原", "太原 演出（名字待公布）")])

    def test_a_schedule_without_names(self):
        """还没起名的一行：标题写着「主办／主催」的才说是谁主催；「近期活动预告」只写在哪，🎂 是生诞，这一行自己写了是什么场的照写。"""
        plan = lambda text, who="夏至Official": [(e["date"][5:], e["city"], e["title"]) for e in parser.parse_plan(text, self.AT, who)]
        rows = "12.24 广州·喜邻里 圣诞专场\n12.31 广州·喜邻里\n1.1 广州·唐人馆🎂\n1.1 成都·?🎂\n1.10 成都·?"
        self.assertEqual(plan("近期活动预告🎫\n" + rows), [("12-24", "广州", "喜邻里 圣诞专场（名字待公布）"), ("12-31", "广州", "喜邻里 演出（名字待公布）"), ("01-01", "广州", "唐人馆 生诞演出（名字待公布）"), ("01-01", "成都", "成都 生诞演出（名字待公布）"), ("01-10", "成都", "成都 演出（名字待公布）")])
        self.assertEqual({t for *_, t in plan("夏至主办活动日程🎫\n" + rows)}, {"夏至 主催演出（名字待公布）"})
        self.assertEqual({t for *_, t in plan("主催预告\n" + rows)}, {"夏至 主催演出（名字待公布）"})
        self.assertEqual(plan("【活动预告】\n2027.01.16 Akatsuki Idol Party 🎂\n2027.01.30 ???\n2027.02.06 🌟🎂", "某主催"), [("01-16", None, "Akatsuki Idol Party"), ("01-30", None, "某主催 演出（名字待公布）"), ("02-06", None, "某主催 生诞演出（名字待公布）")])
        self.assertEqual([parser.fete(t) for t in ("成都 生诞演出（名字待公布）", "唐人馆 生诞演出（名字待公布）")], [{}, {}])  # 场地、城市不是寿星
        a, b = ({"title": "喜邻里 演出（名字待公布）", "date": "2027-01-01", "city": "广州", "venue": "喜邻里", "plan": [who]} for who in ("夏至", "别家"))
        self.assertEqual((parser.same_event(a, b), parser.same_event(a, {**a})), (False, True))  # 两家主催都排了，各算各的

    def test_the_name_on_a_line_of_the_schedule(self):
        """行程那一行写着的活动名；日期的尾巴、场地、栏目标题、宣传话都不是。"""
        for line, want in (("福州音企only", "福州音企only"), ("(六)长沙VOLT FES 3.0V", "VOLT FES 3.0V"), ("星映津湾 Vol.02 梦歌音乐现场", "星映津湾 Vol.02"), ("Aunova Festival无锡mao", "Aunova Festival")):
            self.assertEqual(parser.billed(line), (want, True), line)
        for line in ("-24日 广州", "/1.24合肥🎸", "~1.2活动情报", "(待定)", "唐人馆", "【镜之日】", "广州 跨年专场", "上海 新世界树 生日sp", "武汉 (多莉生日sp)", "???", "西安 封箱", "活动详情🔎:待通知", "活动:稍后更新", "活动:敬请期待", "活动详情🔎:网页链接"):
            self.assertEqual(parser.billed(line), ("", False), line)
        name = lambda *rows: parser.one_bill([parser.billed(x) for x in rows])
        self.assertEqual(name("福州音企only", "福州音企o"), ("福州音企only", 2))
        self.assertEqual(name("怪奇大作战", "台州怪奇大作战")[1], 2)  # 看着不像活动名的，两个团写得一样才算
        for rows in (("怪奇大作战", "台州"), ("长沙萌卡", "长沙萌卡"), ("星映津湾 Vol.1", "别处祭典 Vol.2"), ()):
            self.assertEqual(name(*rows), ("", 0), rows)
        self.assertEqual(name("星映津湾 Vol.1", "星映津湾 Vol.11", "星映津湾 Vol.11"), ("星映津湾 Vol.11", 2))
        self.assertTrue(parser.is_the_one("长沙VOLT FES 3.0V", "2027 长沙 VOLT FES 3.0V 新春场"))

    def test_the_hall_is_not_part_of_the_name(self):
        """活动名旁边写的是哪个馆、几楼，不混进名字里：「中大MAO Summer Fes」「新世界城12F聚8场」。"""
        for line, want in (("广州 中大MAO Summer Fes Vol.2", "Summer Fes Vol.2"), ("广州 太古仓MAO 某某FES Vol.3", "某某FES Vol.3"), ("广州 MAO中大二号馆 某某FES", "某某FES"), ("广州 MAO Livehouse 广州中大店(2号馆) 初光共振 Vol.2", "初光共振 Vol.2"),
                           ("上海 新世界12楼聚8场 某某FES", "某某FES"), ("【To The Moon Vol.07】in SD南", "To The Moon Vol.07"), ("【某某祭典 Vol.8】in 太古仓MAO", "某某祭典 Vol.8")):
            self.assertEqual(parser.billed(line), (want, True), line)
        for line in ("上海 新世界城12F聚8场", "广州 SD Livehouse 南场馆", "广州 中大店一号馆 MAO"):
            self.assertEqual(parser.billed(line), ("", False), line)

    def test_which_hall_is_written_before_the_name(self):
        """哪个馆写在 MAO、SD 前面的，只写「中大二」「南」的，也认得出。"""
        for text, want in (("中大二号馆MAO", "中大二号馆"), ("中大店一号馆 MAO", "中大一号馆"), ("中大二MAO", "中大二号馆"), ("MAO Live House 中大二", "中大二号馆"), ("太古仓MAO", "太古仓"), ("某某大厦2F·南馆 SD LIVEHOUSE", "南馆"), ("SD Livehouse 南", "南馆"), ("SD南", "南馆"), ("MAO Livehouse", ""), ("SD Livehouse 广州", "")):
            self.assertEqual(parser.wing(text), want, text)
        self.assertEqual(parser.stage_at("SD南"), ("SD Livehouse", "广州")); self.assertIsNone(parser.stage_at("SD南方某某"))

    def test_days_that_run_over_the_end_of_the_month(self):
        """「12月31日-1月1日 上海」一天一行；隔着空格的「2026」是活动名；「重庆 12.31」城市写在前面。"""
        ref = dt.date(2026, 12, 20); got = lambda t: [(d[2:], c, h) for d, c, h in trips(t, ref)]
        eve, first = ("26-12-31", "上海", None), ("27-01-01", "上海", None)
        for t in ("12月31日-1月1日 上海", "2026.12.31-2027.1.1 上海", "12.31/1.1 上海", "26年12.31/27年1.1 上海"):
            self.assertEqual(got(t), [eve, first], t)
        self.assertEqual(got("12.31~1.2 上海"), [eve, first, ("27-01-02", "上海", None)])
        self.assertEqual(got("1.31-2.1 武汉"), [("27-01-31", "武汉", None), ("27-02-01", "武汉", None)])
        self.assertEqual([k for k, w in parser.outings("12.31-1.1 上海 聚8场 小红生日SP🎂").items() if "生日" in w], [(12, 31)])  # 过生日的是哪一天说不准，只算在头一天
        for t in ("12.31-1.2日某某电切上架啦", "12.28-1.8 上海", "12.31 2027.1.1 上海"):  # 没写在哪、隔得太久、两个日子挨着写的，不猜
            self.assertEqual(got(t), [], t)
        self.assertEqual(got("12.24 2026圣诞夜 in 上海\n26.12.31 2026偶像之夜 in 上海📍新世界树剧场"), [("26-12-24", "上海", None), ("26-12-31", "上海", "新世界树剧场")])
        self.assertEqual(got("重庆 12.31\n成都 01.01\n成都 01.02 💜🎂"), [("26-12-31", "重庆", None), ("27-01-01", "成都", None), ("27-01-02", "成都", None)])
        self.assertEqual(got("12.25 新世界12夜剧场"), [("26-12-25", "上海", "十二夜剧场")])

    def test_two_halls_on_one_day(self):
        """「聚8场/新世界树」：第二处写着「新」字、哪家店的，也是两处，不是一处都没写。"""
        ref = dt.date(2026, 12, 20); got = lambda t: [(h, w) for *_, h, w in parser.trip_rows("1.7 " + t, ref)]
        tree, eight = ("新世界树剧场", ""), ("聚一场8号馆", "")
        for t in ("上海 聚8场/新世界树", "上海 聚一场8号馆+新世界树剧场", "上海 (聚8➕新世界树)", "上海 聚8场/世界树"):
            self.assertEqual(got(t), [eight, tree], t)
        self.assertEqual(got("广州 喜邻里+太古仓MAO"), [("粤发LIVE", ""), ("MAO Livehouse", "太古仓")])
        self.assertEqual(got("广州 SD南馆➡️MAO中大二号馆"), [("SD Livehouse", "南馆"), ("MAO Livehouse", "中大二号馆")])
        for t in ("上海 聚8场 新世界树", "上海 聚8场/小毛MAO生日SP", "上海 聚8场或新世界树"):
            self.assertEqual(got(t), [(None, "")], t)

    def test_who_is_hosting(self):
        """行程里点了主办是谁、没写城市的那一行；往期的、只是招募的不算。"""
        ref = dt.date(2026, 12, 25)
        self.assertEqual(parser.vowed("近期行程\n12.31 夏至×宫灯百合联合主办🌿出道场\n1.1 唐人馆\n往期活动\n12.27 夏至主办", ref), {"2026-12-31": "夏至×宫灯百合联合主办🌿出道场"})
        self.assertEqual(parser.vowed("12.31 夏至主办 出演招募\n12.20 夏至主办", ref), {})

    def test_a_meet_and_greet_that_ends_early(self):
        """「特典时间将提前结束」：特典会收得早，时间表没有改。"""
        self.assertEqual([parser.tt_talk(x) for x in ("特典时间:平特12:20-14:00(因转场需要,特典时间将提前结束)", "安琪的特典时间将会提前30min结束🙇", "TT有调整,别记错时间哟", "时间表提前20分钟")], [None, None, "moved", "moved"])


class Goods(unittest.TestCase):
    AT = dt.datetime(2026, 12, 9, 9)

    def test_goods_have_their_own_opening_time(self):
        """整篇卖的是应援拍立得，「12月9日20:00开售」不是开票。"""
        text = "🩷某某2027生诞祭🩷\n🗓️2027年1月17日\n🩷详情将在日后解禁…\n\n* 物贩信息 *\n\n应援拍立得抢先售卖中💞\n🔍VD【某社】\n12月9日12:00上架\n12月9日20:00开售"
        self.assertEqual([find_sale_time(t, self.AT) for t in (text, text + "\n🎫优先票 12月10日20:00开票", "Mini Fes In CD\n※限量礼包:268⏰开售:12.22 20:00")], [None, "2026-12-10T20:00", "2026-12-22T20:00"])
        self.assertTrue(parser.only_goods(text) and not parser.only_goods(text + "\n票务:秀动"))

    def test_a_photo_ticket_has_its_own_sale_time(self):
        """「摄影票:¥98(限10张)【12.24 晚20:00开票】」：说的只有摄影票，不是门票几点开票。"""
        at = dt.datetime(2026, 12, 23, 12)
        self.assertEqual([find_sale_time(x, at) for x in ("预售票:¥68\n摄影票:¥98(限10张)【12.24 晚20:00开票】", "🎫摄影票 12.24 20:00开票", "预售票、摄影票 12.24 20:00开票", "门票 12.24 20:00开票\n摄影票:¥98")],
                         [None, None, "2026-12-24T20:00", "2026-12-24T20:00"])


class TwoHalls(unittest.TestCase):
    def test_two_shows_and_two_halls_on_one_day(self):
        """「2026.12.31」下面「第一场」「第二场」各写着地点：那天跑两个场地。写着年份的一天也认。"""
        day = "『2026.12.31』\n 「第一场」\n演出时间:20:25-20:45\n地点:又又中心\n 「第二场」\n演出时间:22:15-22:30\n地点:%s"
        ref = dt.date(2026, 12, 30)
        self.assertEqual(trips(day % "1933老场坊", ref), [("2026-12-31", "上海", "又又中心"), ("2026-12-31", "上海", "1933老场坊")])
        self.assertEqual(trips(day % "某某小馆", ref), [("2026-12-31", "上海", "又又中心")])
        self.assertEqual(trips("甲团跨年\n演出时间:2026年12月31日19:30\n演出地点:上海市黄浦区新世界树剧场", ref), [("2026-12-31", "上海", "新世界树剧场")])


class LastDay(unittest.TestCase):
    def test_the_day_of_her_last_show(self):
        """「成员@某某_甲团 …毕业。毕业sp设在1月10号」：名字写在上一句。"""
        says = lambda t: [(e["date"], e["title"]) for e in feasts(t, dt.date(2026, 12, 30), "甲团")]
        want = [("2027-01-10", "甲团 莫莫 毕业SP")]
        self.assertEqual(says("成员@莫莫_甲团 因学业问题,于2027年1月10号毕业。毕业sp设在1月10号 \n感谢莫莫"), want)
        self.assertEqual(says("成员@莫莫_甲团 将于1月10日毕业。\n毕业SP定于2027年1月10日"), want)
        self.assertEqual(says("成员@莫莫_甲团 将于1月10日毕业,不举办毕业sp"), [])
        self.assertEqual(says("@莫莫_甲团 毕业\n@可可_甲团 也毕业\n毕业sp设在1月10号"), [])


class Feasts(unittest.TestCase):
    """团体行程里写明了是什么场的那几行。"""
    AT = dt.date(2026, 12, 28)

    def test_the_group_turns_one(self):
        """「1.9 无锡Pnpn一岁啦!🎂」：满一岁的是团，Pnpn 是 Punipuni；写着成员名字的还是她的生诞。"""
        at = dt.date(2026, 12, 30); said = lambda t, me: [(e["title"], e["city"], e["tags"]) for e in feasts(f"近期行程\n{t}\n1.16 上海", at, me, {})]
        self.assertEqual(said("1.9 无锡Pnpn一岁啦!🎂", "-Punipuni-"), [("Punipuni 一周年", "无锡", [])])
        self.assertEqual(said("1.9 无锡 一周年🎂", "甲团Alpha"), [("甲团Alpha 一周年", "无锡", [])])
        self.assertEqual(said("1.9 无锡 小蓝🎂", "甲团Alpha"), [("甲团Alpha 小蓝 生诞", "无锡", ["生诞"])])

    def test_one_show_told_in_full_under_a_weekly_heading(self):
        """「本周的活动情报」底下只有一场，名字、地址、OPEN / START 都写全了：就是一场。写了两场的、没写全的，还是行程。"""
        t = "本周的活动情报 全员出席\n🍚新年中华衣装🍚\n\n🎀甲团Alpha一周年纪念Live · 新年场🎀\n📅时间:1.2(周六)\n📍地址:海口市琼山区某某里19栋\n⏰Open 15:10 / Start 15:30\n\n活动一:红包派送中"
        at = dt.datetime(2026, 12, 29, 23, 57)
        self.assertEqual([(e["title"], e["date"], e["city"], e["open"], e["start"]) for e in parse_post(t, at, own=True)], [("甲团Alpha一周年纪念Live · 新年场", "2027-01-02", "海口", "15:10", "15:30")])
        self.assertEqual(parse_post(t.replace("⏰Open 15:10 / Start 15:30", "演出时间:16:00-16:20"), at, own=True), [])
        self.assertEqual(parse_post(t.replace("活动情报", "行程"), at, own=True), [])
        known = {"甲团alpha": "甲团Alpha"}.get
        self.assertEqual(own_bill(t, "乙团Beta", "甲团Alpha一周年纪念Live · 新年场", lambda n: known(norm_name(n))), (["甲团Alpha", "乙团Beta"], "甲团Alpha一周年纪念Live · 新年场"))
        self.assertEqual(own_bill("", "乙团Beta", "一周年纪念Live", lambda n: known(norm_name(n))), (["乙团Beta"], "乙团Beta 一周年纪念Live"))

    def test_when_the_cheki_sale_ends_is_no_title(self):
        t = "—演出情报—\n【12.31电切演出日12点下架,1.1-2电切演出日0点下架】\n出席成员:三日💛💙\n演出时间:\n12.31 19:10-19:30\n演出地址: 🎀衣装:\n12.31 成都 不歪艺术空间 自搭jk\n1.1 成都 不歪艺术空间 新年服"
        self.assertEqual([e["title"] for e in parse_post(t, dt.datetime(2026, 12, 30, 22, 21), own=True) if "切" in e["title"]], [])

    def test_her_hours_are_set_though_the_meet_is_not(self):
        """「演出地点:福州 宝龙广场」「演出时间:15 : 00开始」「特典时间:待定」：没定的只是特典。演出地点只写了城市的，等说清楚。"""
        t = "本周行程\n1.2.(周六)\n演出地点:温州 \n演出时间:15:10-15:30\n特典时间:待定\n\n1.3.(周天)\n出席成员:小蓝\n演出地点:福州 宝龙广场1层中庭舞台\n演出时间:15 : 00开始\n特典时间:待定\n\n1.4.(周一)\n演出地点:福州 某某商场\n演出时间:待定\n特典时间:15:00-16:00"
        self.assertEqual([(e["title"], e["date"], e["city"], e["venue"], e["start"]) for e in feasts(t, dt.date(2026, 12, 30), "甲团Alpha", {})], [("甲团Alpha 宝龙广场1层中庭舞台演出", "2027-01-03", "福州", "宝龙广场1层中庭舞台", "15:00")])

    def test_halls_in_short(self):
        """「1.10 上海 @ YYTP」是育音堂，「1.23 事务所主催 @ CAVE」是 CAVE ART VENUE；洞穴秘社是另一家。"""
        self.assertEqual(trips("行程\n1.23 事务所主催 @ CAVE\n1.10 上海 @ YYTP", dt.date(2026, 12, 30)), [("2027-01-23", "上海", "CAVE ART VENUE"), ("2027-01-10", "上海", "育音堂")])
        self.assertEqual([parser.stages(t) for t in ("上海 coven cave洞穴秘社", "Coven by cave", "cavern")], [{}, {}, {}])

    def test_a_birthday_marked_with_her_own_sign(self):
        text = "【成员微博指路】\n🎀 @小田-甲团 \n☘️ @Izumi-甲团 \n\n行程\n2.21 广州 🍀🥚???\n2.28 广州 🐟🥚???"
        self.assertEqual([(e["date"], e["title"]) for e in feasts(text, dt.date(2026, 12, 19), "甲团")], [("2027-02-21", "甲团 Izumi 生诞")])

    def test_a_colon_between_the_day_and_the_city(self):
        text, ref = "🌲公开行程:\n1.3:苏州金地\n1.9:苏州南岸-Misuzu生日sp", dt.date(2026, 12, 26)
        self.assertEqual([x[:2] for x in trips(text, ref)], [("2027-01-03", "苏州"), ("2027-01-09", "苏州")])
        self.assertEqual([(e["date"], e["city"]) for e in feasts(text, ref, "甲团")], [("2027-01-09", "苏州")])
        self.assertEqual(trips("1.9:30 苏州", ref), [])  # 钟点，不是日子

    def test_last_years_list_after_new_year(self):
        """过了元旦再读「2026某团行程表」：从 1.11 排起的是去年演过的，十二月后面的才是今年的。"""
        say = lambda head, *days: f"{head}\n\n" + "\n".join(f"✅ {d}" for d in days)
        old = ("1.11 杭州 某某生日sp", "1.18 杭州", "3.8 杭州")
        for ref in (dt.date(2027, 1, 2), dt.date(2027, 1, 9)):
            for days, want in ((old, []), ((*old, "12.26 上海", "1.13 杭州 某某生日sp", "2.7 上海"), ["2027-01-13", "2027-02-07"]), (("12.26 上海", "1.13 杭州 某某生日sp"), ["2027-01-13"])):
                self.assertEqual([d for d, *_ in trips(say("2026某团【行程表】", *days), ref)], want, (ref, days))
                self.assertEqual([e["date"] for e in feasts(say("2026某团【行程表】", *days), ref, "某团")], [d for d in want if d == "2027-01-13"], (ref, days))

    def test_a_dash_between_the_day_and_the_hall(self):
        """「1231-聚8场」「~2027.1.16~门空间」「2026年12月31日~星期四~」：日期后面的横线只是隔开；「12.31-1.2」才是一段日子。"""
        ref = dt.date(2026, 12, 28)
        for text in ("12.31-聚一场8号馆网页链接", "1231-聚一场8号馆", "~2026.12.31~\n📍地点:聚一场8号馆", "☀️2026年12月31日~星期四☀️\n📍演出场地:聚一场8号馆(上海市黄浦区)"):
            self.assertEqual(trips(text, ref), [("2026-12-31", "上海", "聚一场8号馆")], text)
        lines = "【本周行程】\n12.31 上海 聚一场8号馆\n演出时间:15:00\n特典时间:16:00\n1.2 杭州\n📍地点:杭州MAO Livehouse\n演出时间:15:00\n特典时间:16:00\n1.3 南京"
        self.assertEqual(trips(lines.replace("\n", "\n\n"), ref), trips(lines, ref))  # 每一行之间都空了一行

    def test_the_price_before_its_name(self):
        """「¥58 预售票 / ¥78 现场票」「58元预售票」「58(预售)/78(现场)」：价钱写在前面，别错配到下一种票上。"""
        want = [{"name": "预售票", "price": 58}, {"name": "现场票", "price": 78}]
        for text in ("🎫 ¥58 预售票 / ¥78 现场票", "¥58 预售票\n¥78 现场票", "58元预售票 78元现场票", "🎫票价:58(预售)/78(现场)", "¥58(预售票) ¥78(现场票)", "预售票(58) 现场票(78)", "预售票=58 现场票=78",
                     "预售¥58 现场¥78", "预售票58元(现场票78元)", "预售 58元\n现场 78元"):
            self.assertEqual(parser.find_prices(parser.normalize(text)), want, text)
        self.assertEqual(parser.find_prices(parser.normalize("🎫TICKET:¥38(现场票)")), [{"name": "现场票", "price": 38}])
        self.assertEqual(parser.find_prices(parser.normalize("抽2位送88元现场票")), [])
        for text in ("¥68 未雨票\n¥88 VIP票\n¥130 两票三人", "¥68未雨票 ¥88VIP ¥130两票三人"):
            self.assertEqual({p["name"]: p["price"] for p in parser.find_prices(parser.normalize(text))}, {"未雨票": 68, "VIP票": 88, "两票三人": 130}, text)
        self.assertEqual(parser.find_prices(parser.normalize("¥30 三寸拍立得\n¥50 五寸拍立得")), [])
        self.assertEqual(parser.find_prices(parser.normalize("普通票:258R\n感谢票:198R\n(身着团T可购入感谢票)")), [{"name": "普通票", "price": 258}, {"name": "感谢票", "price": 198}])
        self.assertEqual([p["name"] for p in parser.find_prices(parser.normalize("普通票:58\n摄影票:48\n特典票:30\n门票:58"))], ["普通票"])

    def test_a_name_with_only_the_day_and_the_doors(self):
        """「【某某生长计划16】」下面就是日子和 OPEN/START，场地、票价都还没写。"""
        at, text = dt.datetime(2026, 12, 25, 13), "【🍄甲甲生长计划16🍄】\n🗓️2027.1.9\n⏰OPEN 14:40|START 15:00\n🍄和甲甲迎接2027的第一场吧~"
        e, = parse_post(text, at, own=True, keep_schedule=True)
        self.assertEqual((e["date"], e["open"], e["start"]), ("2027-01-09", "14:40", "15:00"))
        self.assertIn("甲甲生长计划16", e["title"])
        self.assertEqual(parse_post(text, at), [])

    def test_a_name_framed_with_ornaments(self):
        """「✦ 甲甲 定期公演 ✦」「❤️2026优优 • 生诞祭❤️」：别处读不出场名，花边里的就是。"""
        at = dt.datetime(2026, 12, 25, 12)
        for line, want in (("✦ 甲甲 定期公演 · 未明 ✦", "甲甲 定期公演 · 未明"), ("❤️2026优优 • 生诞祭❤️", "2026优优 • 生诞祭")):
            e, = parse_post(f"──── ° 出演情报 ° ────\n\n2027.1.9 (Sat.)\n{line}\n📍 广州·粤發Live\n网页链接\n演出时间:19:00-19:25\n特典时间:演出后终特", at, own=True, keep_schedule=True)
            self.assertEqual((e["title"], e["date"]), (want, "2027-01-09"))
        self.assertEqual(parser._framed("✨ 本周活动情报 ✨\n❤️莫莫生日SP 门票❤️"), "✨ 本周活动情报 ✨\n❤️莫莫生日SP 门票❤️")

    def test_a_song_in_angle_brackets(self):
        """「✨ 甲甲 Idol Live Vol.18」下面的《某某》是唱的歌，不是场名。"""
        e, = parse_post("甲甲 Idol Live Vol.18 情报公开\n《落日小夜曲》\n📅2027.1.9\nOPEN 12:00 / START 12:30\n📍广州·粤發Live\n甲团/乙团/丙团", dt.datetime(2026, 12, 25, 12), own=True)
        self.assertIn("甲甲 Idol Live Vol.18", e["title"])

    def test_doors_without_a_colon(self):
        """「OPEN 16.45 / START 17.00」「1645入场 1700开场」「开演 1700」；「开演 12.31」是日子，「start 2027」是年份。"""
        at, form = dt.datetime(2026, 12, 25, 12), "【霜降之夜】\n📅2027.1.9\n{}\n📍广州·粤發Live\n甲团/乙团/丙团"
        for line in ("OPEN 16.45 / START 17.00", "1645入场 1700开场", "入场 1645 开演 1700", "开场时间:16.45 开演时间:17.00", "open 1645\nstart 1700", "⏰ 时间:16.45入场|17.00正式开演", "16.45(入场) / 17.00(开场)", "1645 open 1700 start", "OPEN 1645/START 1700"):
            e, = parse_post(form.format(line), at, own=True)
            self.assertEqual((e["open"], e["start"]), ("16:45", "17:00"), line)
        self.assertEqual([parser.normalize(x) for x in ("开演 12.31 广州", "start 2027", "入场 10.11", "开场 2027.1.9", "12.27 入场 12.28 开演")], ["开演 12.31 广州", "start 2027", "入场 10.11", "开场 2027.1.9", "12.27 入场 12.28 开演"])
        e, = parse_post(form.format("Open 10.15 Start 10.30 End 18.00"), at, own=True)
        self.assertEqual((e["open"], e["start"], e["end"]), ("10:15", "10:30", "18:00"))

    def test_last_years_number_in_a_list(self):
        """年底、一月的行程表把年份写成了去年：按今年的算。真去过的、星期对得上去年的不动。"""
        for ref in (dt.date(2026, 12, 28), dt.date(2027, 1, 4)):
            read = lambda text: [d for d, *_ in trips(text, ref)]
            want = ["2027-01-09", "2027-01-10"]
            for text in ("【一月行程】\n2026.1.9 上海 某某剧场\n2026.1.10 杭州", "近期行程\n2026.1.9(六) 上海\n2026.1.10(日) 杭州", "行程\n2027.1.9 上海\n2026.1.10 杭州\n2027.1.10 杭州", "📅日程:2026年1月9日\n🎧活动:某某公演\n📍地点:上海 某某剧场\n\n📅日程:2026年1月10日\n📍地点:杭州 某某剧场",
                         "时间:2026.1.9 上海\n2026.1.10 杭州\n12.31 VIP票同样可以入场", "【一月行程】\n2026.1.9 上海\n2026.1.10 杭州\n过往之旅:\n2026.11.7 成都\n2026.12.6 成都"):
                self.assertEqual(read(text), want, (ref, text))
            for text in ("近期行程\n2026.1.9(五) 上海\n2026.1.10(六) 杭州", "【已参与活动】\n2026.1.9 上海\n2026.1.10 杭州", "行程\n2026.1.9 上海\n2026.1.10 杭州\n2026.3.7 北京", "行程\n2026.1.9 上海\n2026.1.10 杭州\n3.7 北京\n5.1 成都",
                         "✅2026.1.9 上海\n✅2026.1.10 杭州", "行程\n2026.1.9 上海\n2026.1.10 杭州\n2026.12.1 北京", "去年今日\n2026.1.9 上海", "行程\n2026.1.9 上海 初披露\n2026.1.10 杭州"):
                self.assertEqual(read(text), [], (ref, text))
            self.assertEqual(read("行程\n2027.1.9 上海\n2026.1.9 广州\n2026.1.10 杭州"), want[:1])
        ref = dt.date(2026, 12, 28)
        self.assertEqual([d for d, *_ in trips("行程\n2026.12.31 上海\n2026.1.1 杭州\n2027.1.2 北京", ref)], ["2026-12-31", "2027-01-01", "2027-01-02"])
        self.assertEqual([d for d, *_ in trips("行程\n2026.1.9 上海\n2026.1.10 杭州\n2026.12.31 北京", ref)], ["2026-12-31"])
        self.assertEqual([(e["date"], e["title"]) for e in feasts("近期行程\n2026.1.9 上海 莫莫生诞祭 某某剧场\n2026.1.10 杭州", ref, "甲团")], [("2027-01-09", "甲团 莫莫生诞祭")])
        text = "【本周演出情报】\n\n" + "\n\n".join(f"📅日程:{d}\n🎧活动:{n}\n📍地点:某某剧场\n🎤演出时间:19:00-21:00" for d, n in (("2026年12月31日", "甲甲跨年公演"), ("2026年1月1日", "乙乙新年公演"), ("2026年1月2日", "丙丙公演Vol.2")))
        self.assertEqual([e["date"] for e in parse_post(text, dt.datetime(2026, 12, 28, 20), own=True, keep_schedule=True)], ["2026-12-31", "2027-01-01", "2027-01-02"])

    def test_yesterday_is_last_year(self):
        for text in ("甲团 无法出席12.31的演出", "12.31公演因故取消"):
            self.assertEqual(parser.days_said(text, dt.date(2027, 1, 1)), {dt.date(2026, 12, 31)}, text)

    def test_a_list_headed_by_this_year(self):
        """「2026某团【行程表】」下面从 1.11 排起：是这一年演过的，不当成明年一月。"""
        ref = dt.date(2026, 12, 8); say = lambda head, *days: f"{head}\n\n" + "\n".join(f"✅ {d}" for d in days)
        old = ("1.11 杭州 某某生日sp", "1.18 杭州", "3.8 杭州")
        for head, days, want in (("2026某团【行程表】", old, []), ("【2026年行程】", (*old, "12.26 上海", "1.3 杭州 某某生日sp"), ["2026-12-26", "2027-01-03"]), ("某团【行程表】", ("1.11 杭州 某某生日sp", "1.18 杭州"), ["2027-01-11", "2027-01-18"]),
                                 ("2026-2027 行程", ("1.11 杭州 某某生日sp",), ["2027-01-11"]), ("2027行程", ("1.11 杭州 某某生日sp",), ["2027-01-11"]), ("某某2026生日SP情报披露", ("1.11 杭州 某某生日sp",), ["2027-01-11"])):
            self.assertEqual([d for d, *_ in trips(say(head, *days), ref)], want, head)
            self.assertEqual([e["date"] for e in feasts(say(head, *days), ref, "某团")], [d for d in want if d[5:] in ("01-11", "01-03")], head)

    def test_a_form_with_labels(self):
        """「📅日程:2026年12月31日」下面接着「2026年1月2日」：写的是明年；「@ 聚八场」写的是在哪；「活动时间:12.25-12.27」是整场活动。"""
        ref = dt.date(2026, 12, 28)
        self.assertEqual(trips("📅日程:2026年12月31日\n🎧活动:\n📍地点:(四川省成都市)\n\n📅日程:2026年1月2日\n🎧活动:\n📍地点:(四川省成都市)", ref), [("2026-12-31", "成都", None), ("2027-01-02", "成都", None)])
        self.assertEqual(trips("1.1(五) 某某mini Vol.8\n@ 聚八场\n演出时间:18:40-19:00\n1.3(日) 某某FES\n@ 世界树", ref), [("2027-01-01", "上海", "聚一场8号馆"), ("2027-01-03", "上海", "新世界树剧场")])
        self.assertEqual(trips("12月29日\n18:00-19:00演出\n活动时间:2026.12.28-12.30\n活动地址:山西省晋中市榆次区某某路1号", ref), [("2026-12-29", "晋中", None)])
        self.assertEqual(trips("2026.12.20 上海\n2026.12.13 北京\n2026.1.10 长沙\n2026.1.3 上海", ref), [])

    def test_a_plan_from_this_month_into_spring(self):
        ref = dt.date(2026, 12, 24)
        got = trips("行程\n12.31(四)成都\n1.9(六)长沙\n2.27(六)重庆\n3.6(六)重庆\n3.7(日)重庆", ref)
        self.assertEqual([x[:2] for x in got][:2], [("2026-12-31", "成都"), ("2027-01-09", "长沙")])
        self.assertEqual(trips("行程\n1.2 上海\n4.5 南京\n5.6 杭州", ref), [])  # 没有这个月的，还是当作演过的

    def says(self, text, *want, me="甲团Alpha"):
        self.assertEqual([(e["date"][5:], e["city"], e["title"]) for e in feasts(text, self.AT, me)], list(want), text)

    def test_rows(self):
        self.says("0109 武汉 (昼生日sp)\n0110 武汉\n0124 南昌", ("01-09", "武汉", "黑匣星 昼生日SP"), me="黑匣星_SKStern")
        self.says("270116<未公开>武汉 小绝生日sp\n270117<未公开>武汉 封箱", ("01-16", "武汉", "甲团Alpha 小绝生日SP"), ("01-17", "武汉", "甲团Alpha 封箱"))
        self.says("1.23 郑州【🍚生诞】\n1.22 成都 🐰🐉🎂\n1.24 成都最终场🔚|???", ("01-23", "郑州", "甲团Alpha 生诞"), ("01-22", "成都", "甲团Alpha 生诞"), ("01-24", "成都", "甲团Alpha 成都最终场"))
        self.says("‼️2027/1/24 凉時Uri生诞祭&甲团Alpha BANDSET敬請期待", ("01-24", None, "凉時Uri生诞祭&甲团Alpha BANDSET"))
        self.says("1.17上海?\n1.23合肥🩷🎂\n1.24合肥🩷🎓", ("01-23", "合肥", "甲团Alpha 生诞"), ("01-24", "合肥", "甲团Alpha 毕业公演"))
        self.says("1.3 单曲Kioku·2027生誕祭", ("01-03", None, "单曲Kioku·2027生誕祭"))  # 去别人的生诞上演

    def test_who_and_where(self):
        """名字缺了的，照成员栏和🎂🎓补上；写在哪家的，归到场地。"""
        me = "夜色特调Carol"
        self.says("1月16日 鼎植偶像公园\n1月17日 新世界树💙💜🎂\n【成员微博】\n💜@夜色特调_弱弱yowa \n❤️@夜色特调_星铃rinrin \n💙@夜色特调_黛黛sia ", ("01-17", "上海", f"{me} 黛黛sia、弱弱yowa 生诞"), me=me)
        self.says("1.16 【杭州】柚木生日SP 迷笛\n1.9 武汉,小慎🎂\n1.3 又又中心 金沐妍一周年出道sp[许愿星]\n1.5日 心電♡SiGNAL毕业限定OFF会",
                  ("01-16", "杭州", "心電SiGNAL 柚木生日SP"), ("01-09", "武汉", "心電SiGNAL 小慎 生诞"), ("01-03", "上海", "心電SiGNAL 金沐妍一周年出道SP"), ("01-05", None, "心電SiGNAL 毕业限定OFF会"), me="心電SiGNAL_Official")
        self.says("1.23福州 Moka🥚\n01.09 晚(土)上海 彻夜部💙🌻🥚", ("01-23", "福州", "甲团Alpha Moka 生诞"))
        crew = "@响HIBIKI-甲团Alpha\n@7Nana-甲团Alpha\n%s\n1.16 重庆\n1.23 成都 7🥚"
        self.says(crew % "@7Up-别的团", ("01-23", "成都", "甲团Alpha 7Nana 生诞")); self.says(crew % "@7Up-甲团Alpha")  # 只写了一个字的，名单里对得上一位才算
        self.says("1.1 北京\n1.17天津\n💿@伊甸idya (1.17毕业)")  # 那天毕业，不一定有自己的专场
        self.assertEqual([e["venue"] for e in feasts("1.16 【杭州】柚木生日SP 迷笛\n1.17 新世界树🎂", self.AT, "甲团")], ["迷笛", "新世界树剧场"])

    def test_the_hour_and_the_hall_are_both_there(self):
        """团体行程里连几点上台、在哪上台都写了的那一天：是一场，场地写实。"""
        got = lambda t, me="甲团_Official": [(e["date"][5:], e["city"], e["title"], e["venue"], e["start"], e["end"]) for e in feasts(t, self.AT, me) if e.get("slot")]
        day = "【1月2日·周六】【镜之日】\n📍宁波某某会客厅\n\n参演成员|🤍💜\n演出时间|{}\n特典时间|14:00起\n演出地点|{}\n特典地点|某某会客厅\n\n"
        self.assertEqual(got("🪭本周行程🪭\n\n【12月31日·周四】\n📍杭州(具体时间地点请dm)\n\n" + day.format("13:30-14:00", "某某会客厅")), [("01-02", "宁波", "甲团 某某会客厅演出", "某某会客厅", "13:30", "14:00")])
        self.assertEqual(got(day.format("9:30", "浙江省宁波市某某路12号某某广场3楼中庭")), [("01-02", "宁波", "甲团 宁波演出", "某某路12号某某广场3楼中庭", "09:30", None)])
        self.assertEqual(got("📆:2026.12.31\n\n💫:二次元某某局\n\n🏠:某某广场(乌鲁木齐经开店)\n\n⏰:19:00\n\n出席成员:\n@小夜_甲团\n"), [("12-31", "乌鲁木齐", "二次元某某局", "某某广场(乌鲁木齐经开店)", "19:00", None)])
        self.assertEqual(got("1月9日\n演出名称:【某某FES VOL13.0】\n演出时间:21:00~21:20\n演出地点:石家庄市某某酒吧"), [("01-09", "石家庄", "某某FES VOL13.0", "某某酒吧", "21:00", "21:20")])
        for t in (day.format("待定", "某某会客厅"), day.format("13:30-14:00", "待公布"), day.format("13:30", "某某会客厅") + "演出取消", day.format("13:30", "浙江省宁波市 ...全文"), "📆:2026.12.31\n🏠:某某广场(乌鲁木齐经开店)\n⏰:19:00\n欢迎来玩"):
            self.assertEqual(got(t), [], t)

    def test_words(self):
        self.says("*黑猫🐈⬛生日SP定档27.1.2,大家一起来吧", ("01-02", None, "甲团Alpha 黑猫生日SP"))
        self.says("🌟雪咲Nyako的生日SP将于2027.02.13举办。", ("02-13", None, "甲团Alpha 雪咲Nyako生日SP"))
        self.says("@薄荷Minto_MiraiTowaAB 生日SP将于2027年1月9日举办,详细信息请关注后续官博发布。", ("01-09", None, "甲团Alpha 薄荷Minto生日SP"))  # 团名连在后面、很长的
        self.says("将于 2027年1月17日(周日)最终场结束后,正式结束所有团体活动")  # 一句话里的，不猜

    def test_a_show_of_their_own(self):
        """「1月8日 成都Oneman Live」：行程里只写了这几个字，是自己的专场；写着别家名字的，去的是别人的场。"""
        self.says("剩余演出场次如下:\n1月2日 成都\n1月8日 成都Oneman Live", ("01-08", "成都", "甲团Alpha Oneman Live"))
        self.says("1.9 甲团Alpha 1st Mini One-Man Live\n1.24 聚一场8号馆 oneman 网页链接", ("01-09", None, "甲团Alpha 1st Mini One-Man Live"), ("01-24", "上海", "甲团Alpha oneman"))
        self.says("1.24 上海【乙团1st ONEMAN LIVE】世界树\n1.25 上海 oneman 延期")

    def test_their_own_night_told_in_one_sentence(self):
        """公告里一句话公布自己的周年演出、专场：日子、城市、叫什么；去别人的场、开票上线的日子不算。"""
        self.says("全国巡演 『某·SONG·某』预定于2027年3月开始\n\n本次巡演将以甲团周年专场演出『某·FOUR·某』，于2027年1月25日，在广州落下帷幕🧡", ("01-25", "广州", "甲团Alpha 周年专场演出「某·FOUR·某」"))
        self.says("🧊 甲团两周年Live也将于1月18日举办，演出详情将于日后发表，欢迎大家来玩!", ("01-18", None, "甲团Alpha 两周年 Live"))
        self.says("「甲团」五周年纪念演出应援募集\n2027年2月27日我们即将迎来出道五周年纪念日\n届时将举办五周年纪念演出\n", ("02-27", None, "甲团Alpha 五周年纪念演出"))
        for t in ("受邀参加乙团周年专场演出，于2027年2月5日在上海举办", "甲团周年专场演出录像将于2027年2月5日上线", "专场演出于2027年2月5日20:00开票", "周年专场演出定于2027年2月5日公布阵容"):
            self.says(t)

    def test_the_last_show_of_the_year(self):
        """「1.24 郑州【封箱】」：年前最后一场，写法跟生诞一样；说的是饺子会、休整的不算。"""
        self.says("1.23 郑州\n1.24 郑州 【封箱】", ("01-24", "郑州", "甲团Alpha 封箱"))
        self.says("1.10 北京(封箱)\n1.23封箱场", ("01-10", "北京", "甲团Alpha 封箱"), ("01-23", None, "甲团Alpha 封箱"))
        self.says("270124<未公开>武汉 马年封箱公演", ("01-24", "武汉", "甲团Alpha 封箱"))
        self.says("过年封箱\n1.24 郑州\n1.30 过小年包饺子(梓驿马年封箱)\n1.31 封箱后休息")

    def test_the_last_show_in_one_city(self):
        """「成都最终场」只是成都这边的最后一场；城市跟名字分开写的照旧去掉。"""
        self.says("1.23 成都最终场🔚\n1.24 成都 最终场", ("01-23", "成都", "甲团Alpha 成都最终场"), ("01-24", "成都", "甲团Alpha 最终场"))

    def test_marks_that_stand_for_a_member(self):
        """🩷🎂、🍚生诞：成员栏里写着是谁的用名字，没写的查存着的成员资料；全员共用的团徽、好几位共用的颜色不算谁。"""
        got = lambda t, me="甲团Alpha", marks=None: [(e["date"][5:], e["title"]) for e in feasts(t, self.AT, me, marks)]
        crew = "\n驯兽师💗🩷@时苏苏sss_甲团Oneman备战中 \n乐手🎺❤️ @小塩Siomi_甲团 \n🩵🎐@酥酥Susu_甲团 2.16\n💛👑@菜菜Nanano_乙团 2.26(兼任)"
        self.assertEqual(got("1.23合肥🩷🎂\n1.24合肥🩷🎓\n2.27 重庆🩵💛🎂" + crew, "甲团"), [("01-23", "甲团 时苏苏 生诞"), ("01-24", "甲团 时苏苏 毕业公演"), ("02-27", "甲团 酥酥Susu、菜菜Nanano 生诞")])
        self.assertEqual(got("1.23合肥🩷🎂\n🩷@小红_甲团\n🩷@小绿_甲团", "甲团", {"🩷": "小红"}), [("01-23", "甲团 生诞")])  # 这条里两位都是这颗心
        self.assertEqual(got("1.23 郑州【🍚生诞】\n1.24 成都🦁🎂\n1.30 成都💙🎂", marks={"🍚": "饭饭Hina", "🦁": "Kirari", "💙": "可可"}), [("01-23", "甲团Alpha 饭饭Hina 生诞"), ("01-24", "甲团Alpha Kirari 生诞"), ("01-30", "甲团Alpha 可可 生诞")])
        self.assertEqual(got("1.23 郑州【🍚生诞】\n1.24 郑州【🎉生诞】", marks={"🦁": "Kirari"}), [("01-23", "甲团Alpha 🍚 生诞"), ("01-24", "甲团Alpha 生诞")])  # 查不到是谁：照写记号
        self.assertEqual(got("🫧甲团Alpha🫧\n1.23 郑州🫧🎂\n1.24 成都【🫧生诞】", marks={"🫧": "泡泡"}), [("01-23", "甲团Alpha 生诞"), ("01-24", "甲团Alpha 生诞")])

    def test_birthday_that_is_also_the_last_day(self):
        """生日场就是毕业那天：名字后面接上「毕业」；说的是从学校毕业、别的日子毕业的不接。"""
        says = lambda t: [(e["date"], e["city"], e["title"]) for e in feasts(t, dt.date(2026, 12, 12), "甲团Alpha")]
        self.assertEqual(says("小丙Ping将在1月17日生日SP专场演出结束后,正式从甲团Alpha毕业。"), [("2027-01-17", None, "甲团Alpha 小丙Ping生日SP・毕业")])
        self.assertEqual(says("1.9 武汉,小慎🎂🎓"), [("2027-01-09", "武汉", "甲团Alpha 小慎 生诞・毕业")])
        for t in ("小丙Ping将在1月17日举办生日SP,之后会以大学毕业为目标努力。", "小丙Ping将在1月17日举办生日SP,并于1月30日毕业。", "小丙Ping将在1月17日举办生日SP,不会在这天毕业。"):
            with self.subTest(t):
                self.assertEqual(says(t), [("2027-01-17", None, "甲团Alpha 小丙Ping生日SP")])
        out = "【毕业公告】\n甲团Alpha成员 @小森玉奈yuna_甲团Alpha_HBK 因个人学业规划原因将于2027年1月10日从甲团Alpha毕业,{}。\n剩余场次:\n12.31长春\n01.10长春"
        self.assertEqual(says(out.format("并定于 2027 年1月10日举办毕业sp")), [("2027-01-10", "长春", "甲团Alpha 小森玉奈yuna 毕业SP")])
        self.assertEqual(says(out.format("不另开毕业sp")), [])

    def test_the_day_on_a_line_of_its_own(self):
        """「[ Richa2027生日拍立得 ]」下面单独一行日子，再下面说 SP：那天是她的生日SP；只卖拍立得的不算。"""
        text = "✨ [ Richa2027生日拍立得 ] ✨\n朝露、青苔,与未醒的微光。\n\n🦖『 2027.01.16 』\n🦖{}\n\n🕰️ 预约时间\n✦ 2026.12.23 20:00"
        self.says(text.format("SP活动及剩余物贩详情将陆续解禁。"), ("01-16", None, "甲团Alpha Richa生日SP"))
        self.says(text.format("拍立得陆续寄出。"))

    def test_the_hall_right_after_the_city(self):
        """「苏州南岸-Misuzu生日sp」：城市后面紧跟着场地，横线后面才是名字；写在下一行的「地点:」也算。"""
        got = lambda t, me="甲团Alpha", **k: [(e["city"], e["title"], e["venue"]) for e in feasts(t, self.AT, me, **k)]
        self.assertEqual(got("1.9:苏州南岸-Misuzu生日sp"), [("苏州", "甲团Alpha Misuzu生日SP", "南岸")])
        self.assertEqual(got("1.9:苏州跨年祭-Misuzu生日sp")[0][2], None)
        self.assertEqual(got("●1月9日(六) Yukii 2027生诞祭\n地点:广州·MAO LIVE HOUSE中大二号馆\n●1月16日(六) 小南生诞祭"), [("广州", "甲团Alpha Yukii 2027生诞祭", "广州·MAO LIVE HOUSE中大二号馆"), (None, "甲团Alpha 小南生诞祭", None)])

    def test_someone_from_another_group(self):
        """寿星是别的团的：前面不写自己的团名；这条里写着她是自己团的、说不准的照旧。"""
        got = lambda t, who: [(e["title"], e.get("guest")) for e in feasts(t, self.AT, "甲团Alpha", {}, lambda names: names == who)]
        self.assertEqual(got("1.23福州 Moka🥚", {"moka"}), [("Moka 生诞", 1)])
        self.assertEqual(got("1.23福州 Moka🥚", set()), [("甲团Alpha Moka 生诞", None)])
        self.assertEqual(got("1.23福州 Moka🥚\n💜@Moka_甲团Alpha", {"moka"}), [("甲团Alpha Moka 生诞", None)])
        self.assertEqual(got("1.9 广州 6677生日SP・新体制初披露", {"6677"}), [("甲团Alpha 6677生日SP・新体制初披露", None)])

    def test_the_ones_already_over(self):
        """「已演出」「---END---」下面的、行尾写着「已结束」的、打了勾的，都是演过的：不当成明年的。"""
        soon = "近期行程\n1.9 上海 小蓝生诞祭\n1.17 广州\n\n"
        for t in (soon + f"{head}\n2.7 杭州 封箱\n3.14 上海 小红生诞祭" for head in ("完结✅", "已演出", "已落幕", "演出足迹", "———END———")):
            self.says(t, ("01-09", "上海", "甲团Alpha 小蓝生诞祭"))
        self.says("1.3 上海 小红生诞祭(已结束)\n1.9 上海 小蓝生诞祭", ("01-09", "上海", "甲团Alpha 小蓝生诞祭"))
        self.says("1.24 上海 小绿生诞祭✅\n2.7 杭州 封箱✅\n12.27 北京✅\n1.9 上海 小蓝生诞祭\n1.17 广州", ("01-09", "上海", "甲团Alpha 小蓝生诞祭"))
        self.says("12.20 北京✅\n1.9 上海 小蓝生诞祭✅\n1.17 杭州 封箱", ("01-09", "上海", "甲团Alpha 小蓝生诞祭"), ("01-17", "杭州", "甲团Alpha 封箱"))  # 勾也可能是「定了」
        self.says("1.9 上海 WEEKEND LIVE 小蓝生诞祭\n1.17 杭州 甲团封箱", ("01-09", "上海", "WEEKEND LIVE 小蓝生诞祭"), ("01-17", "杭州", "甲团Alpha 封箱"))

    def test_an_old_post_read_again(self):
        """一月发的「1.17 封箱」，十二月才第一次看到：说的是年初那天，不是明年的；写了年份的照写的；旧置顶后来改过的，按今天算。"""
        today = dt.date(2026, 12, 28)
        got = lambda t, y, m, d, **k: [(e["date"], e["title"]) for e in feasts(t, dt.date(y, m, d), "甲团Alpha", today=today, **k)]
        self.assertEqual(got("1.17 杭州【封箱】\n1.18 上海 小红生诞祭", 2026, 1, 10, stale=True), [])
        self.assertEqual(got("3.14 杭州 小红生日sp", 2026, 3, 5), [])
        self.assertEqual(got("2027.1.17 杭州【封箱】", 2026, 1, 10, stale=True), [("2027-01-17", "甲团Alpha 封箱")])
        self.assertEqual(got("1.17 杭州【封箱】", 2026, 12, 1), [("2027-01-17", "甲团Alpha 封箱")])
        pinned = "近期行程\n12.31 广州\n1.10 上海\n1.17 杭州【封箱】"
        self.assertEqual((got(pinned, 2026, 6, 10, stale=True), got(pinned, 2026, 1, 20)), ([("2027-01-17", "甲团Alpha 封箱")], []))

    def test_going_to_someone_elses_birthday(self):
        """「参演乙团小蓝生诞祭」「@小蓝_乙团 生诞祭」：是别家的生诞，前面不写自己的团名。"""
        got = lambda t: [(e["title"], e.get("guest")) for e in feasts(t, self.AT, "甲团Alpha", {}, lambda names: "小蓝" in names)]
        self.assertEqual(got("1.10 上海 参演乙团小紫生诞祭"), [("乙团小紫生诞祭", 1)])
        self.assertEqual(got("1.10 上海 @小蓝_乙团 生诞祭"), [("小蓝_乙团 生诞祭", 1)])
        self.assertEqual(got("1.10 上海 @小红_甲团Alpha 生诞祭"), [("小红_甲团Alpha 生诞祭", None)])

    def test_going_back_to_a_named_show(self):
        """「尾声将在1.16 HiLAND Hyper Link小绝生诞中回归」：写的是那场演出自己的名字。"""
        self.says("「尾声」将在1.16 HiLAND Hyper Link小绝生诞中回归", ("01-16", None, "HiLAND Hyper Link 小绝生诞"))
        self.says("新衣服将在1.16小绝生诞中初披露")  # 没写演出名的，不猜

    def test_what_is_over_or_for_sale(self):
        self.says("未来行程\n1.3 上海\n已参与活动:\n1.4 武汉(贝贝生日sp)")
        self.says("1.25 北京 某某生日SP\n3.7 明草生日SP\n9.20 依希生日SP\n12.5 上海")  # 一整年的，没写年份：演过的
        self.says("1.5 某某生日SP特典券截止\n1.6 某某生日SP 拍立得贩售\n1.8 某某生日SP延期\n17:00 糖炒油栗生日SP\n【1/24の人生-某某生诞祭】")


class Missed(unittest.TestCase):
    """漏收过的写法。"""

    def test_a_host_calling_for_acts(self):
        """主催的招募帖：「某日主催某地地偶拼」加上场地，先占一场名字待公布的；没写场地的不收。"""
        post_ = "2027.1.1主催杭州西投银泰商场地偶拼,报名私信\n\n无料场,不限语言\n演出地点:杭州西投银泰城1F中庭2号厅,室内舞台\n演出时间:预计下午\n特典时间:平特/终特均可,自行选择\n\n报名截止2026.11.27(周五) 22:00"
        for t in (post_, post_.replace("地偶拼,报名私信", "地偶拼盘")):
            e, = parse_plan(t, dt.datetime(2026, 11, 25, 18), "甲团Alpha", [])
            self.assertEqual((e["date"], e["title"], e["city"], e["venue"], e["tags"]), ("2027-01-01", "甲团Alpha 主催演出（名字待公布）", "杭州", "西投银泰城1F中庭2号厅", ["免费"]))
        e, = parse_plan("12.6主催杭州地偶女拼\n\n全中文有料场\n场地:ETA演艺活动中心(300人Livehouse,杭州市萧山区奥体AT天地负一层)\n演出时间:16- 20:00 \n特典时间:16- 22:00", dt.datetime(2026, 11, 20, 9), "甲团Alpha", [])
        self.assertEqual((e["date"], e["city"], e["venue"], e["tags"]), ("2026-12-06", "杭州", "ETA演艺活动中心", []))
        self.assertEqual(parse_plan("2027.1.1主催杭州地偶拼,报名私信", dt.datetime(2026, 11, 25, 18), "甲团Alpha", []), [])

    def test_whose_day_after_the_brackets(self):
        """主催日程「【偶像回响Vol.39】林林🎂」：括号后面跟着是谁的生诞、毕业，或者「封箱」。"""
        rows = parse_plan("主催日程预告:\n1.9【偶像回响Idol Echo Live Vol.39】林林🎂\n1.23【MoonArc Fes2.0】光光🎓\n1.24【偶像回响Idol Echo Live Vol.41】封箱\n1.30【偶像回响Idol Echo Live Vol.42】🎂\n1.31【偶像回响Idol Echo Live Vol.43】开票中", dt.datetime(2026, 12, 26), "某主催")
        self.assertEqual([e["title"] for e in rows], ["偶像回响Idol Echo Live Vol.39 林林生诞", "MoonArc Fes2.0 光光毕业公演", "偶像回响Idol Echo Live Vol.41 封箱", "偶像回响Idol Echo Live Vol.42", "偶像回响Idol Echo Live Vol.43"])

    def test_the_name_after_a_kind_of_post(self):
        """「【远征行程】2026某地某某文化年会」：括号里只是哪一类帖子，名字在后面。"""
        got = lambda t: find_title(t + "\n📅2026.12.31\n📍杭州市上城区某某路1号")
        self.assertEqual(got("🧊【远征行程】2026杭州波浪线文化年会"), "2026杭州波浪线文化年会")
        self.assertEqual([got("【某某年会】远征行程一览"), got("【本周行程】")], ["某某年会", "本周行程"])

    def test_the_hall_on_the_date_line(self):
        """「~2027.1.16~门空间」：日期后面只剩一个认得的场馆，就是场地。"""
        got = lambda line: [(e["date"], e["venue"], e["city"]) for e in parse_post(f"⭐情报解禁⭐\n\n{line}\n萝北2027生诞SP『心之共振』💞\n\n票价:普通票60元", dt.datetime(2026, 12, 20), own=True)]
        self.assertEqual(got("~2027.1.16~门空间"), [("2027-01-16", "门空间", "北京")])
        self.assertEqual([x[1] for x in got("~2027.1.16~敬请期待") + got("~2027.1.16~新年快乐")], [None, None])

    def test_a_show_after_a_hyphen(self):
        e, = host("🦷甲团Alpha One Man Live 珠海站开催🪽\n\n2027/1/1\n-珠海纵梦live house\n-无料入场\n\n更多情报即将解禁…", dt.datetime(2026, 12, 14, 15))
        self.assertEqual((e["date"], e["title"], e["city"], e["venue"]), ("2027-01-01", "甲团Alpha One Man Live 珠海站", "珠海", "珠海纵梦live house"))

        for line, want in (("🦷「甲团Alpha One Man Live」1.1珠海站", [("甲团Alpha One Man Live", "2027-01-01", "18:00", "珠海")]), ("🦷「甲团Alpha 曲目单」1.1版本", [])):  # 名字后面紧跟着哪天、哪一站
            self.assertEqual([(e["title"], e["date"], e["start"], e["city"]) for e in host(line + "\n演出时间:18:00\n演出地点:纵梦live house\n\n前特:16:00-17:30\n后特:20:30", dt.datetime(2026, 12, 31, 13))], want, line)

    def test_her_day_told_in_a_sentence(self):
        """公告的一句话里说的生日 SP、毕业 SP；「不另开毕业sp」、特典券能用到哪场，都不是演出。"""
        at, says = dt.date(2026, 12, 12), lambda t: sorted((e["date"], e["title"]) for e in feasts(t, at, "甲团Alpha"))
        self.assertEqual(says("成员小久将于 2026 年 12 月 26 日活动当天举办生日 SP,并在本场完成毕业。\n- 1 月 2 日|周周生日 SP\n- 1 月 9 日|甲团Alpha 毕业 SP"),
                         [("2026-12-26", "甲团Alpha 小久生日SP・毕业"), ("2027-01-02", "甲团Alpha 周周生日SP"), ("2027-01-09", "甲团Alpha 毕业 SP")])
        self.assertEqual(says("结合成员@小丙Ping_甲团Alpha 的身体状态:小丙Ping将在1月17日生日SP专场演出结束后,正式从甲团Alpha毕业。"), [("2027-01-17", "甲团Alpha 小丙Ping生日SP・毕业")])
        for t in ("因个人原因,成员小丙将于1月17日毕业,不另开毕业sp。", "未使用的特典券即可于1月17日小丙生日SP场使用,逾期失效。"):
            with self.subTest(t):
                self.assertEqual(says(t), [])
        self.assertEqual(says("🩷小丁Harena☆生日物贩\n贩售时间:12月21日-12月28日 22:00\n\n2027.01.09 聚8场\n小丁Harena@小丁Harena_甲团Alpha 生日特别公演"), [("2027-01-09", "甲团Alpha 小丁Harena 生日特别公演")])

    def test_notice_is_not_a_show(self):
        self.assertEqual(host("【甲团Alpha重要运营通知】\n小丙将在1月17日生日SP专场演出结束后,正式从甲团Alpha毕业,结束团体偶像活动。\n1月17日生日 SP,也将成为她的最后一次舞台。", dt.datetime(2026, 12, 23, 17)), [])

    def test_routes_with_halls_in_brackets(self):
        at = dt.date(2026, 12, 26)
        got = [tuple(map(str, x)) for x in trips("🗒️未来行程更新在这里🔜\n\n12.31(1933)\n1.1 (聚8)\n1.9²(聚8➕新世界)\n1.16(聚8)\n1.17(yyt)\n1.24(mao)", at)]
        self.assertEqual(got, [("2026-12-31", "上海", "1933老场坊"), ("2027-01-01", "上海", "聚一场8号馆"), ("2027-01-09", "上海", "聚一场8号馆"), ("2027-01-09", "上海", "新世界树剧场"), ("2027-01-16", "上海", "聚一场8号馆"), ("2027-01-17", "上海", "育音堂"), ("2027-01-24", "上海", "MAO Livehouse")])
        got = [tuple(map(str, x)) for x in trips("【12月31日·周四】【镜之日】\n📍杭州(具体时间地点请dm)\n\n参演成员|🤍❤️\n\n【1月2日·周六】【镜之日】\n📍宁波鼓楼站某某客厅\n\n参演成员|🤍💜", at)]
        self.assertEqual(got, [("2026-12-31", "杭州", "None"), ("2027-01-02", "宁波", "None")])

    def test_one_price_for_three(self):
        for text in ("🎫票务:\n未雨票 ¥77\n现世票 ¥97\n同窗共赴 两票三人(限预售) ¥140", "🎫:未雨票 ¥77 / 现世票 ¥97 / 同窗共赴 两票三人(研究生、本科生及教职工) ¥140"):  # 限学生的票，名字的前半截也要留着
            self.assertEqual([(x["name"], x["price"]) for x in find_prices(text)], [("未雨票", 77), ("现世票", 97), ("同窗共赴 两票三人", 140)], text)


class Camera(unittest.TestCase):
    """能不能拍：写法都来自真实的公告。"""

    def says(self, text, *want):
        self.assertEqual(find_cam(text), [list(w) for w in want], text)

    def test_a_rule_inside_brackets(self):
        self.says("VVIP HK$888 包括一次合照及签名,可优先入场并于最前排观看演出(除VVIP外禁止拍摄)", (0, "除VVIP外禁止拍摄"))
        self.says("VIP 特典 可与成员合照一张并签名,数量有限先到先得(特典会禁止拍摄成员)")

    def test_whole_show(self):
        self.says("⚠️本场演出全场禁止摄影摄像及录音!", (0, "全场禁止摄影、摄像、录音"))
        self.says("🚫本场演出全程禁止摄影摄像，谢谢配合！🚫", (0, "全程禁止摄影、摄像"))
        self.says("本场演出禁止非官方人员一切形式摄影摄像行为 感谢配合", (0, "禁止摄影、摄像"))
        self.says("❗️演出禁止摄影 录像统一由场地方负责❗️", (0, "禁止摄影、录像"))
        self.says("全程允许录影录像（仅限后方安全区）。", (1, "全程可录像（仅限后方安全区）"))

    def test_parts_of_a_show(self):
        self.says("⚠️本番环节禁止摄影录像录音\n⭕️Special Part摄影允许", (0, "本番环节禁止摄影、录像、录音"), (1, "Special Part 可摄影"))
        self.says("⭕️仅开场至第一次MC环节摄影允许\n⚠️本场演出后续环节禁止摄影录像录音", (1, "仅开场至第一次MC环节可摄影"), (0, "后续环节禁止摄影、录像、录音"))
        self.says("撮影可 録画不可", (1, "可摄影"), (0, "禁止录像"))
        self.says("⚠️后续环节禁止摄影录像录音\n❗️本场设有可摄见送环节", (0, "后续环节禁止摄影、录像、录音"), (1, "见送环节可摄影"))
        self.says("仅第一环节(MC为止)允许摄影 后续内容不可摄影 终演后见送", (1, "仅第一环节(MC为止)可摄影"), (0, "后续内容禁止摄影"))
        self.says("摄影可 录像不可", (1, "可摄影"), (0, "禁止录像"))

    def test_said_again_before_the_show(self):
        """临演前转发原帖补的一句：新说的在前，旧话里说同一段的换掉，「本番环节禁止」成了「本番其余环节」。"""
        had, new = [[0, "本番环节禁止摄影、录像、录音"], [1, "Special Part 可摄影"]], [[1, "本番最后一首歌、SP 环节可摄影"]]
        self.assertEqual(find_cam("2Man就在明天‼️ 📢:本番最后一首歌&sp环节可以摄影📷👌"), new)
        self.assertEqual(relight(had, new), [new[0], [0, "本番其余环节禁止摄影、录像、录音"]])
        self.says("2man就在明天!本番最后一首歌与SP环节摄影允许📷", (1, "本番最后一首歌与 SP 环节可摄影"))
        self.says("明天的演出最后两首歌开放摄影", (1, "最后两首歌可摄影"))
        self.says("安可环节解禁摄影📷", (1, "安可环节可摄影"))
        self.says("本场sp环节允许摄影,本番禁摄", (1, "SP 环节可摄影"), (0, "本番禁止摄影"))
        self.assertEqual(relight([[1, "全程可摄影"]], [[0, "全场禁止摄影"]]), [[0, "全场禁止摄影"]])
        self.assertEqual((relight(had, []), relight([], new)), (had, new))

    def test_gear_and_groups(self):
        self.says("※本场活动仅可于摄影区架设器材设备", (1, "仅可于摄影区架设器材设备"))
        self.says("-禁止携带手机以外的摄影设备入场(包括单反相机、运动相机等)", (0, "禁止携带手机以外的摄影设备"))
        self.says("本活动设官方摄影，观众仅限手持设备拍摄，禁止使用三脚架", (1, "仅限手持设备拍摄"))
        self.says("禁止摄影摄像的出演团体为：甲团 / 乙团! / Primulav。\n其他允许摄影摄像的出演组合，具体拍摄规则请通过各出演团体的SNS确认。", (0, "甲团、乙团!、Primulav 禁止摄影、摄像"), (1, "其他团体可摄影、摄像"))

    def test_things_that_are_not_about_the_show(self):
        for x in ("摄影票:¥98(限10张)【12.24 晚20:00开票】", "4.特典会禁止摄影，摄像，录音；", "特典会全程禁止任何形式的摄影摄像录音", "3.电话特典严格遵循特典规则，严禁录制。", "【特典规则】\n1.禁止录音录像",
                  "*拍摄团切的时间为特典会的前10分钟，请需要拍摄团切的粉丝提前到达物贩处", "1.【拍摄舞台照片/视频，发布任意平台】get手机合影一枚", "关于是否可摄影、应援物等将另行公告", "感谢允许全场录制~", "现场有可以拍照打卡的圣诞树", "30秒动画摄影券10"):
            self.says(x)

    def test_which_day(self):
        ref, both = dt.date(2026, 12, 25), "12月31日 跨年第一夜\nOPEN 18:00\n1月1日 新年第一场\nOPEN 13:00\n"
        self.assertEqual([find_cam(both + "⚠️全场禁止摄影", d, ref) for d in ("2026-12-31", "2027-01-01")], [[[0, "全场禁止摄影"]]] * 2)  # 主催写在最后的，两天都算
        self.assertEqual([find_cam(both + "⚠️全场禁止摄影", d, ref, False) for d in ("2026-12-31", "2027-01-01")], [[], [[0, "全场禁止摄影"]]])  # 团体的行程，写在哪一天下面就是哪一天
        own = "12月31日 跨年第一夜\n全场禁止摄影\n1月1日 新年第一场\n全程允许摄影"
        self.assertEqual([find_cam(own, d, ref) for d in ("2026-12-31", "2027-01-01")], [[[0, "全场禁止摄影"]], [[1, "全程可摄影"]]])

    def test_a_post_that_was_cut_off(self):
        """没拿到全文：断在最后的半截名字、半截地址先不要，下一轮拿到全文再补。"""
        at = dt.datetime(2026, 12, 26, 12)
        head = "星屑FES Vol.4\n日期:2027.1.9\nOPEN 13:00 START 13:30\n预售票 88\n"
        one = lambda t: parse_post(head + t, at)[0]
        e = one("地点:上海·新世界树剧场(黄浦区南京西路2-68号)\n出演团体:\n@午前4时 @Meltic @恋音 ...全文")
        self.assertEqual((e["lineup"], e["venue"]), (["午前4时", "Meltic"], "上海·新世界树剧场(黄浦区南京西路2-68号)"))
        self.assertEqual(one("地点:上海·新世界树剧场\n出演团体:\n@午前4时\n@Meltic\n ...全文")["lineup"], ["午前4时", "Meltic"])
        self.assertEqual(one("地点:新世界树剧场(黄浦区南京西路2-6 ...全文")["venue"], "新世界树剧场")
        self.assertEqual([one(f"地点:{v} ...全文")["venue"] for v in ("天津市河西区广东路万", "上海")], ["天津市河西区广东路万", None])

    def test_a_groups_notice_for_the_week(self):
        """第一行是花边团名，第二行「本周演出公告」：是行程汇总，不建场次。没有这一行的，每天的演出名各归各的。"""
        t = "✧⋆ mayonaka ELF ⋆✧\n\n 本周演出公告\n\n🗓️ 2026.12.29(周二)\n\n✧【某某冬季定期公演 某某Wisp 「四季巡り」】\n📍Mask(朝阳区霄云路35号)\n🌙 演出时间:19:30 - \n\n🗓️ 2026.12.31(周四)\n\n✧【2026偶像之夜】\n网页链接\n\n📍幸会剧场 (西城区莲花池东路16号)\n🌙 演出时间:22:45 - 23:00"
        at = dt.datetime(2026, 12, 28, 16)
        self.assertEqual(parse_post(t, at, own=True), [])
        self.assertEqual([(e["date"], e["title"]) for e in parse_post(t.replace("本周演出公告", ""), at, own=True)], [("2026-12-29", "某某冬季定期公演 某某Wisp 「四季巡り」"), ("2026-12-31", "2026偶像之夜")])

    def test_each_day_has_its_boxed_name(self):
        """每一天的日期下面单独一行【演出名】：有一个认得出是演出名，别的也是。各天都写同样的小标题就不是。"""
        t = "✧ 某团 演出安排 ✧\n12.31\n【2026偶像之夜 in 上海】\n网页链接\n\n🎤演出地址:大树剧场\n⏰演出时间:1:05-1:30\n\n————&————\n1.2\n【%s】\n网页链接\n\n🎤演出地址:上海·MAO Livehouse\n⏰演出时间:12:00-12:25"
        got = lambda x: [(e["date"], e["title"]) for e in parse_post(t % x, dt.datetime(2026, 12, 28, 18), own=True)]
        self.assertEqual(got("ULTIMATUM GAME & 小茜 BIRTHDAY SPECIAL"), [("2026-12-31", "2026偶像之夜 in 上海"), ("2027-01-02", "ULTIMATUM GAME & 小茜 BIRTHDAY SPECIAL")])
        self.assertEqual(got("本场出席成员"), [("2026-12-31", "2026偶像之夜 in 上海")])  # 那天演的是哪一场，没有说

    def test_both_waves_of_a_title(self):
        for t, want in (("💚DOKIFES!Vol.81 ~黑塔生诞祭~🥎\n📅2027.1.2", "DOKIFES!Vol.81 ~黑塔生诞祭~"), ("星之夜 Vol.2~🥎\n📅2027.1.2", "星之夜 Vol.2"), ("A~B 公演🥎\n2027.1.2", "A~B 公演")):
            self.assertEqual(find_title(normalize(t)), want)
        self.assertEqual(find_shop("🎫票务：叔叔家绘圆购"), "会员购")

    def test_words_of_posts_from_years_ago(self):
        """往年宣传博里见过的写法。"""
        at = dt.datetime(2026, 4, 21, 18, 0)
        one = lambda t, **k: (parser.parse_post(t, at, own=True, **k) or [None])[0]
        e = one("#某场演出预告# \n5月3日 甲团与乙女孩|你不会是谁 首张专辑巡演 武汉站\n\n时间:14:00\n票价:预售90/ 全价120\n购票:网页链接\n\n曾参演2025草莓音乐节、音乐竞演真人秀《某某星球来的人》。")
        self.assertEqual((e["title"], e["city"], e["start"]), ("甲团与乙女孩|你不会是谁 首张专辑巡演 武汉站", "武汉", "14:00"))
        e = one("甲团主催 vol.06\n2026.5.6\n\n@乙团A_official\n@丙团B\n@丁团C_Official\n\nopen12:30 star13:00")
        self.assertEqual((e["open"], e["start"]), ("12:30", "13:00"))
        e = one("偶像革命 某某 (偶像拼盘公演!!!)\n\n活动日期:6月21日⏰\n\n演出地点:杭州市某某广场二楼大舞台\n\n参演团体\n@乙团A_official\n@丙团B\n@丁团C\n tt请稍后!\n依旧是🧱抽🎫✖️2")
        self.assertEqual(e["lineup"], ["乙团A", "丙团B", "丁团C"])
        e = one("📅 定档!11.11\n边缘某某:甲团 × 某某美术馆\n\n5月11日,上海某某美术馆。\n🕐活动时间:\n5月11日 18:30开始入场,19:00活动正式开始(持续至22:00)\n\n🎨 活动地址:\n上海市浦东新区滨江大道1号·某某美术馆".replace("11.11", "5.11"))
        self.assertEqual((e["title"], e["open"], e["start"]), ("边缘某某:甲团 × 某某美术馆", "18:30", "19:00"))
        self.assertIsNone(one("甲团_official#某某计划# \n2026.4.30 某某2U 平特\n时间:14:00~17:00\n地点:聚一场门口\n成员:@某某A @某某B"))

    def test_more_words_of_posts_from_years_ago(self):
        at = dt.datetime(2026, 4, 21, 18, 0)
        one = lambda t, **k: (parser.parse_post(t, at, own=True, **k) or [None])[0]
        e = one("🦁5.14,甲团.32x idol某某 🤍白色主题公演(🎂甲甲 X 🎂乙乙生日SP)开催!!!\n\n🎉于5.14正式开园啦🎉\n\n【Open time】13:00\n【Live time】13:10\n(*仅供参考)\n\n【出演嘉宾】:\n乙团A\n丙团B(重庆)\n丁团C\n(排名不分先后)\n\n🏠地址:四川省成都市成华区某某公园4号仓 某某剧场")
        self.assertEqual((e["date"], e["open"], e["start"], e["city"], e["lineup"]), ("2026-05-14", "13:00", "13:10", "成都", ["乙团A", "丙团B", "丁团C"]))
        self.assertTrue(e["title"].startswith("甲团.32x idol某某"), e["title"])
        e = one("2026/05/06\n甲乙idol Live Vol.04 / 广州 / 191Space livehouse\n\n⛰️参演成员:@甲甲-甲团 @乙乙-甲团 \n⛰️演出时间:13:50-14:10\n⛰️特典时间:终演后")
        self.assertEqual((e["title"], e["city"], e["venue"]), ("甲乙idol Live Vol.04", "广州", "191Space livehouse"))
        e = one("@甲团与乙女孩 4周年特别公演(某某转学场)\n2026年5月26日 14:00 @红节奏livehouse长沙 \n演出嘉宾:\n乙团DIVER(@乙团DIVER )\n丙团12点(@丙团12点偶像团 )\n丁团timeless(@丁团Timeless )\n原po指路:网页链接\n甲团与乙女孩的微博视频")
        self.assertEqual((e["title"], e["city"], e["venue"], e["start"], e["lineup"]), ("甲团与乙女孩 4周年特别公演(某某转学场)", "长沙", "红节奏livehouse长沙", "14:00", ["乙团DIVER", "丙团12点", "丁团timeless"]))
        e = one("🔊5.02成都·超次元某某音乐节Vol.6🔊\n【活动时间】2026年5月2日 \n地下偶像舞台❕15:30-18:00\nAnison DJ Time❕18:00-18:30\nACG乐队Live❕18:30-22:50\n【活动地点】@MAOLivehouse成都(Live厅)\n【购🎫】秀动/大麦\n\n【活动嘉宾】\n🌟地下偶像@甲团_OFFICIAL |@乙团A |@丙团official |@丁天使west 🌟ACG乐队@某某乐队 |@空气某某🌟Anison DJ@某某13")
        self.assertEqual((e["start"], e["lineup"]), ("15:30", ["甲团", "乙团A", "丙团", "丁天使west"]))
        e = one("甲乙 IDOL FES VOL.1\n『“赶海”行动』\n这个暑假来大连赶海吧!\n\n时间:2026.5.17\n地点:大连某某 null island\n开演时间:17:00\n\n参与团体(排名不分先后)\n\n大连\n@-甲团-\n@乙团A\n沈阳\n@丙团B")
        self.assertEqual((e["title"], e["lineup"]), ("甲乙 IDOL FES VOL.1", ["甲团", "乙团A", "丙团B"]))
        text = "杭州某某城即将迎来周末狂欢!\n📍 活动地点:杭州某某城\n本周双休!5月2日-5月3日,开启周末模式!👇\n5月2日(周六)\n⏰出演&特典会时间 14:00 - 19:00\n出演团队\n甲团 @甲团_official \n丙某子(有飞行嘉宾哦)@丙某子Nana \n乙团 @乙团_Official \n\n其余活动:\n 1. 5月3日(周日):乐队&随机舞蹈专场\n 2. 5月2日-3日 :15:00 - 18:00\n凭消费凭证参与抽奖"
        got = parser.parse_post(text, at, own=True, keep_schedule=True)
        self.assertEqual([(e["date"], e["start"], e["lineup"]) for e in got], [("2026-05-02", "14:00", ["甲团", "丙某子", "乙团"])])
        self.assertEqual(parser.clean_title("迎来一场超燃的某某祭·宅舞嘉年华💥"), "某某祭·宅舞嘉年华")
        self.assertEqual(parser.clean_title("说来都来了地下偶像专场Live【免费入场】"), "说来都来了地下偶像专场Live")
        self.assertEqual(parser.clean_title("甲乙 POP Vol.11 正式定档🔥"), "甲乙 POP Vol.11")

    def test_small_words_in_old_posts(self):
        at = dt.datetime(2026, 4, 21, 18, 0)
        one = lambda t, **k: (parser.parse_post(t, at, own=True, **k) or [None])[0]
        e = one("参与 Fuzhou Idol Live\n2026年第一场 福州偶像拼盘Live\n时间:2026.05.14\n入场时间:14:00\n开始时间:14:15\n特典时间:15:30\n地址:福州市鼓楼区湖滨路66号(灵犀 LIVE HOUSE )\n\n🌸 本次Live无料入场^_^")
        self.assertEqual((e["title"], e["open"], e["start"]), ("Fuzhou Idol Live", "14:00", "14:15"))
        e = one("甲海星梦&某某偶像拼盘计划\n演出地点:北京海洋馆鲨鱼小镇(北京市海淀区气象路6号)\n特典会地点:北京海洋馆鲟鱼馆\n\n百场福利🧧延期:买5⃣️送1⃣️,延期至2026.5.11(双十一场结束)\n\n演出时间:2026.05.08 20:05\n特典时间:20:30-22:30\n\n📌5月福利:每场第一次购买的第一张价格为50~")
        self.assertEqual((e["date"], e["venue"]), ("2026-05-08", "北京海洋馆鲨鱼小镇(北京市海淀区气象路6号)"))
        self.assertEqual({x["date"] for x in parser.parse_post("甲海星梦&某某偶像拼盘计划\n演出地点:北京海洋馆\n福利延期:买5送1,延期至2026.5.11\n演出时间:2026.05.08 20:05", at, own=True)}, {"2026-05-08"})
        e = one("【活动速览】👉「克某星IDOL FES」VOL.1 2026NEW START\n\n出演团体/环节:@甲团_Official @乙团_official @丙团播报\n(活动整体流程详见p2)\n\n本期活动设有【枕头大战】环节,【枕头大战】规则详见p3\n\n📍地点:温州市鹿城区某某广场4楼-L401(意空间)\n🕙时间:2026年5月2日 17:30\n🎫票务:预售58元,现场78元")
        self.assertEqual((e["title"], e["lineup"]), ("克某星IDOL FES VOL.1", ["甲团", "乙团", "丙团播报"]))
        self.assertEqual(parser.clean_title("本周是与甲乙丙丁一起举办的术力口Only哦!"), "术力口Only")
        e = one("甲魏填海 Vol.012\n2026年5月23日\nOPEN: 13: 00\nSTART: 13: 30\n\nADDRESS:\nin游声空间\n天津市南开区中南道46号增1号-负107")
        self.assertEqual((e["venue"], e["city"]), ("游声空间(天津市南开区中南道46号增1号-负107)", "天津"))
        t = parser.normalize("2026年第一场活动来啦~\n\n时间🕰️:2026年5月18日\n\n地点🧭:重庆解放碑五一路95号某某商场\n\n出席人员:\n@甲甲_某团 \n@乙乙_某团 \n\n出席曲目:\n某某主义 \nshooting star \n(曲目顺序)\n\n服装:\n某某熊")
        self.assertEqual((parser.find_venue(t), parser.find_lineup(t, True)), ("重庆解放碑五一路95号某某商场", []))
        t = "🌸5.18🌸上海偶像节SIF2026 图1\n演出地点:上海正大广场 9F主会场\n演出时间:19:00-19:20\n\n🌸5.19🌸【魔境Fes 260519】海外专场 图2\n演出地点:上海·ROJO A馆THE VENUE(上海市长宁区淮海西路570号)\n演出时间:16:00-16:20"
        self.assertEqual([x[:2] for x in parser.trips(t, at.date())], [("2026-05-18", "上海"), ("2026-05-19", "上海")])

    def test_notice_words_are_not_the_name(self):
        at = dt.datetime(2026, 4, 21, 18, 0)
        one = lambda t, **k: (parser.parse_post(t, at, own=True, **k) or [None])[0]
        e = one("【5.11活动一宣】开催!\n🍬CandyDolly Idol Fes🍬\n🤍糖豆&然也🩵联合生诞~糖果色梦境~\n\n🫧TIME:2026.05.11\n💭OPEN:12:45 |START:13:00\n📍整点剧场DO.Livehouse\n沈阳市沈河区中街某某大家庭4楼\n\n💌参演团体\n@甲团 \n@乙团Official \n(以上排名不分先后)\n🎫TICKET:预售¥68 /现场¥78")
        self.assertEqual((e["title"], e["lineup"]), ("CandyDolly Idol Fes", ["甲团", "乙团"]))
        e = one("【一宣•5.6日】\n转抽3张初披露新团团切\n☁2NG云与梦的纪念 idol live Vol.04☁\n主催:\n@2NG_Official \n票价:\n5月6日单日预售88现场108\n6+7日联票预售108现场128\n时间:\n2026年5月6日11:00入场\n地点:\n整点剧场DO.Livehouse\n沈阳市沈河区中街某某大家庭4楼\n参演团体:\n@甲团_offical \n@乙团_Official \n@丙芋KaImo 抽奖详情 沈阳·DO Livehouse整点现场")
        self.assertEqual((e["title"], e["open"], e["lineup"]), ("2NG云与梦的纪念 idol live Vol.04", "11:00", ["甲团", "乙团", "丙芋KaImo"]))
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("单日预售票", 88), ("现场票", 108), ("联票预售票", 108), ("联票现场票", 128)])
        e = one("线上蓄能💫线下相见💫\n某遇企划|偶像新章大典 北京第二站启动✨\n⏰5月19日 某遇企划北京站第二场\n📍地点:THE BOX 朝外|年轻力中心 B馆 L4层\nGUEST: 甲团/乙团/丙团!!/丁团\n\n现场MC:\n@甲甲Mio-甲团\n@乙乙Hina-乙团\n\n期待与大家本周六相见🌟\n\n🎫:无料")
        self.assertEqual((e["title"], e["date"], e["city"], e["lineup"]), ("某遇企划北京站第二场", "2026-05-19", "北京", ["甲团", "乙团", "丙团!!", "丁团"]))
        self.assertEqual([(p["name"], p["price"]) for p in parser.find_prices("两日联票:预售168 现场198\n单日票:预售88 现场108")][:2], [("双日预售票", 168), ("双日现场票", 198)])

    def test_halls_learned_from_years_of_posts(self):
        for hall, city in {"乐活livehouse": "长春", "音浪 LIVE HOUSE": "长春", "背影骑士LIVEHOUSE国祯广场店": "合肥", "候朋现场": "南宁", "麓湖水上剧场": "成都", "蜚声Livehouse": "重庆", "扩列Space": "重庆", "坚果NUTS LIVE HOUSE": "重庆",
                           "那晚声音乐现场": "哈尔滨", "Echo Space": "杭州", "瞬MATATAKI Livehouse": "杭州", "不晚Intime 403店": "武汉", "TK360 L2舞台": "郑州", "空格现场": "昆明", "Riff Livehouse": "长沙", "白玉兰剧场3层": "上海", "191Space livehouse": "广州"}.items():
            self.assertEqual(parser.venue_city(hall), city, hall)
        at = dt.datetime(2026, 4, 21, 18, 0)
        e = parser.parse_post("【💥活动解禁💥】\n某某 vol.8\n\n🌍时间2026.5.14\nOPEN 13:15\nSTART 13:30\n📍乐活livehouse\n朝阳区-工农大路1128号某某商都A座10F\n——————\n@甲团_Official \n@乙团_official", at, own=True)[0]
        self.assertEqual((e["city"], e["date"]), ("长春", "2026-05-14"))

    def test_no_show_of_their_own_that_day(self):
        """「12.31 成都 无本番 甲、乙✈️某团」：本团那天不演，是两位去别的团飞行。"""
        days = lambda t: {x[0]: x[1] for x in trips(t, dt.date(2026, 12, 24))}
        self.assertEqual(days("开课行程:\n12.31 成都 无本番 甲甲、乙乙✈️某团\n1.1 成都\n1.2 成都 🎂丙丙生日SP"), {"2027-01-01": "成都", "2027-01-02": "成都"})
        self.assertIn("2026-12-31", days("开课行程:\n12.31 成都 无本番,仅特典\n1.1 成都"))

    def test_trips_that_begin_next_month(self):
        rows = parser.trips("未来可公开行程:\n6.1 北京 某某 space 地下偶像拼盘live 网页链接\n6.9 北京\n6.23 天津\n7.13 北京\n7.27 重庆\n7.28 重庆", dt.date(2026, 5, 3))
        self.assertEqual([x[:2] for x in rows], [("2026-06-01", "北京"), ("2026-06-09", "北京"), ("2026-06-23", "天津")])
        self.assertEqual(parser.trips("【行程速报】2026年4月28日 某某『LIVE Vol.010』in 长沙 红节奏LIVEHOUSE", dt.date(2026, 4, 19)), [("2026-04-28", "长沙", "红节奏Livehouse")])
        self.assertEqual(parser.clean_title("上海 闇夜祭vol.2 主催活动"), "上海 闇夜祭vol.2")
        self.assertEqual(parser.split_names("甲团/乙团/Kiya Birthday Special🎂"), ["甲团", "乙团"])

    def test_two_days_told_in_one_line(self):
        a, b = parser.parse_post("【活动情报】\n2026年8月1-2日 双日拼盘情报公开\n⭐️某某 Idol Party Vol.18 \n⭐️某某 Idol Party Vol.19 ~ 瑠璃の海 ~\n【砖关赞】抽2位分别得[Vol.18入场] 、[Vol.19入场]\n\n📍地点:广西南宁市兴宁区 三街两巷人民剧院\n🕐时间:8月1日 18:05 OPEN | 8月2日 12:55 OPEN\n🌟嘉宾:@甲团_official、@乙团\n🎫入场:8月1日 预售票68元 当日票78元 | 8月2日 预售票88元 三人票238元 当日票98元 【取伙】\n\n村里最好的偶活,来袭!1组上海、4组广州的拼盘,8月2日设有某人的生日SP环节!", dt.datetime(2026, 7, 20, 15), own=True)
        self.assertEqual((a["date"], a["title"], a["open"], a["prices"]), ("2026-08-01", "某某 Idol Party Vol.18", "18:05", [{"name": "预售票", "price": 68}, {"name": "当日票", "price": 78}]))
        self.assertEqual((b["date"], b["title"], b["open"], [x["price"] for x in b["prices"]]), ("2026-08-02", "某某 Idol Party Vol.19 ~ 瑠璃の海 ~", "12:55", [88, 238, 98]))
        self.assertEqual({a["city"], b["city"]}, {"南宁"})

    def test_names_among_notices(self):
        at = dt.datetime(2026, 5, 19, 19, 0)
        read = lambda t: parser.parse_post(t, at, own=True)[0]
        e = read("票务偶像革命 IDOL REBELLION (首次拼盘活动!)\n\n活动日期:6月1日\n演出地点:杭州市万达广场未来科技城店二楼大舞台\n特典票价:早鸟票58/现场票68\n参演团体:\n@甲团 \n@乙团_Official \ntt稍后更新! ")
        self.assertEqual(e["title"], "偶像革命 IDOL REBELLION (首次拼盘活动!)")
        e = read("【情报公开】\n为了庆祝小狗出道550天🐶\n小狗拼盘2.0—小狗年会来袭!\n@甲团_Official @乙团\n🐾日期:2026年6月26日\n🐾地点:南宁市青秀区金浦路23号民歌湖广场福馆Full house\n🐾开场:14:20\n🐾开演:14:30\n🐾门票:20元")
        self.assertEqual(e["title"], "小狗拼盘2.0—小狗年会")
        e = read("某期ACG【🎸乐队偶像日🎙️—杭州场】重磅归来!!\n6月3日,📍杭州下沙龙湖吾角天街EchoSpace!期待与你相遇🌟\n🎸参演乐队:\n@某某乐队 \n🎤参演偶像团体:\n@甲团_official \n@乙团 ")
        self.assertEqual((e["title"], e["venue"], e["lineup"]), ("乐队偶像日🎙️—杭州场", "杭州下沙龙湖吾角天街EchoSpace", ["甲团", "乙团"]))
        e = read("#某某Fes!# vol.2地下偶像拼盘Live in杭州 开催!\n【时间】6月4日\nopen 13:30 start14:00\n【🎤嘉宾阵容】\n甲团/乙团/🆕丙团\n【地点】吉吉partyhouse(吉吉跳舞街)")
        self.assertEqual(e["title"], "某某Fes! vol.2地下偶像拼盘Live in杭州")
        e = read("6月大悦城某某偶像拼盘开冲!\n活动时间:2026.6.17 14:00-20:00\n活动地点:杭州大悦城(拱墅区隐秀路一号)地下一楼舞台区\n参与团队\n甲团 @甲团 \n乙团 @乙团_official \n\n@某某bot @某某揭示板 麻烦各位板板转发~")
        self.assertEqual((e["title"], e["lineup"]), ("6月大悦城某某偶像拼盘", ["甲团", "乙团"]))
        e = read("【🎮FINALONEMAN情报】转+评+关 抽💰32.8*6 \n\n💠甲团 Final Oneman 💠\n🚏2026.6.28(Sat.)\n🚏音乐唐人馆\n🚏OPEN 18:40 START 19:00")
        self.assertEqual(e["title"], "甲团 Final Oneman")

    def test_days_of_draws_are_no_shows(self):
        at = dt.date(2026, 10, 11)
        for line in ("砖关抽 2位报销门票 10月15日10:12 开 ", "砖抽一位幸运鹅得🎫*1,10月14日随机数开", "去年11月14日,我在北京邂逅了某团"):
            self.assertEqual(parser.find_event_dates(line, at), [], line)
        self.assertEqual([d.day for _, d in parser.find_event_dates("10月17日10:45 开场 11:00 开演", at)], [17])

    def test_more_ways_to_write_names_and_rows(self):
        at = dt.datetime(2026, 9, 21, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True)
        a, b = read("🎆某团主催活动🎆\n\n『 .*👑放課後の革命Vol.1~洛洛生日sp~🌙*·̩͙ 』\n『 .*👑放課後の革命Vol.2🌙*·̩͙ 』\n\n🗓️2026年10月17日(土)&18日(日)\n\n更多情报近日解锁")
        self.assertEqual([(e["date"], e["title"][:12], e["tags"]) for e in (a, b)], [("2026-10-17", "放課後の革命Vol.1~", ["生诞"]), ("2026-10-18", "放課後の革命Vol.2🌙", [])])
        e = read("🎭-假面舞会·偶像拼盘-\n\n转+关 抽2人得「门票*1」\n🦹戴面具入场可领取一张「单人手机合影」\n演出日期:2026年9月24日(周四)\n入场时间:19:00\n演出时间:19:20\n🪩 票种\n普票:60\n🪩地址|上海市长宁区凯旋路1388号")[0]
        self.assertEqual(e["title"], "假面舞会·偶像拼盘")
        e = read("青空偶像纪Vol.7「曾经喜欢的、这个地方」\n\n🗓活动日期:2026.09.30\n⌚️入场时间:15:00/演出开始:15:10\n📍活动地点:深圳HOU LIVE\n出演团体:\n甲团/@乙团 /丙团")[0]
        self.assertEqual(e["title"], "青空偶像纪Vol.7「曾经喜欢的、这个地方」")
        e = read("绮丽偶像日某某 VOL 01\n2026年9月27日\n开场时间:13:30\n开演时间:14:00\n1400-1415 晴空甲团\n1415-1430 初夏乙团 \n1430-1445 Rebels\n1445-2100 终演后物贩 \n\n演出地址:广东省佛山市顺德区怡和路6号ALSO(C座2层)")[0]
        self.assertEqual((e["lineup"], e["end"]), (["晴空甲团", "初夏乙团", "Rebels"], "14:45"))
        self.assertEqual(parser.split_names("@绝启甲_Official@逆命乙@丙团_official@丁团-Official@偶像团戊@心愿己_Official"), ["绝启甲", "逆命乙", "丙团", "丁团", "偶像团戊", "心愿己"])
        self.assertEqual([x[:2] for x in parser.trips("【未来行程】\n10.1 广西柳州 ❤️🍏🐬🌸(🐣✡️)\n10.14 广西南宁 ❤️(🐣)", at.date())], [("2026-10-01", "柳州"), ("2026-10-14", "南宁")])

    def test_weibo_faces_and_plain_labels(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True)[0]
        e = read("[送花花]石家庄-地下偶像 live专场启动![打call]\n日期:2026年12月2日\n地点:石家庄国际会展中心1、2号馆\n【出席阵容】\n@甲团_Official \n@乙团_official ")
        self.assertEqual((e["title"], e["lineup"]), ("石家庄-地下偶像 live专场启动!", ["甲团", "乙团"]))
        e = read("某某新世界计划vol.6×降临之夜sp\n时间 2026.11.28\n地点 太原某某购物中心7层会议厅\n出席团队\n@甲团_official \n@乙团 ")
        self.assertEqual((e["city"], e["venue"]), ("太原", "太原某某购物中心7层会议厅"))
        e = read("「四分之一的甲团」💌live情报解禁\n[爱抖露物语·Echo Spring]\n📅:2026.12.11(土)\nTIME:开场时间14:00 终特时间16:00\n地点:葵艺术空间 \n出演团体:@甲团_official @乙团_official ")
        self.assertEqual(e["title"], "爱抖露物语·Echo Spring")
        e = read("❗❗因不可抗力,本次活动调整场地至广州吃谷圣地,全场无料\n \n✨青空偶像纪✨赛博朋克3028\n📅日期:11月15日(周日)\n📍场地:广州吃谷圣地\n🚪Open 12:25 Start 12:40\n🎤团体\n甲团 /乙团 / 丙团")
        self.assertEqual((e["title"], e["venue"]), ("青空偶像纪✨赛博朋克3028", "广州吃谷圣地"))
        e = read("浮岛某某 ANISON LIVE Vol.00\n📍 活动时间:2026年12月3日 17:30~\n📍 活动地点:@MAOLivehouse重庆 \n演出阵容\nACG乐队:某鹿/MOMO/空气不详\n地下偶像:BUBBLES/H!TOMI/病碎废墟录\n")
        self.assertEqual(e["lineup"], ["BUBBLES", "H!TOMI", "病碎废墟录"])

    def test_labels_and_greetings_above_the_name(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True)
        def first(t):
            e = read(t)[0]
            return e["title"], e["start"]
        for t, want in ((
            "【演出情报/开票】#某某嘉年华# \n💗 12月31日 Star Mini Vol 7.6 ~星语星愿·LastDay~ ✨\n今年的最后一天咯!\n\n【🎫独家票务平台】秀动 (🔗见评论)\n【⌚️开票时间】预售票12月27日19:00起售\n【🎁早鸟购入场特典】前50位购票观众可获得小礼品\n【💰票价】预售59/当日79\n【活动地点】上海·聚一场Livehouse\n2026年12月31日(周四)11:45 OPEN 12:00 START",
            ("Star Mini Vol 7.6 ~星语星愿·LastDay~", "12:00")), (
            "统宣上线啦~\n歌单大披露!\n还有两天就要见面了,还没买票的小伙伴要抓紧啦!\n———🌊星海之约IDOL festival Vol.1———\n参演团队:\n@甲团 \n@乙团 \n演出时间:2026.12.26 19:00-21:00\n演出地点:青岛市市北区Downtown.Live",
            ("星海之约IDOL festival Vol.1", "19:00")), (
            "大家好,我们是来自大连的某某Project,简称Sup。\n大连首场地下偶像拼盘Live即将举办,本场活动不光有地偶曲目等你来发现!\n演出时间:2026年12月22日\n演出地点:大连赫兹空间·佳兆业店",
            ("大连首场地下偶像拼盘Live", None)), (
            "ea入选册#ea人类计划##starlink偶像计划# \n极次元动漫音乐派对2026\n🕑2026年12月28日\n📍 坚果NUTS LIVE HOUSE-重庆渝中区较场口得意潮馆负一楼21号",
            ("极次元动漫音乐派对2026", None)), (
            "【TimeTable 告知お知らせ ‼】\n本週日 - 12月29日 #HKIF2026# 举行!\n※门票預約於12月28日18時結束※\n\nHong Kong Idol Festival 2026 (ALL STAR) 公演詳細\n日期:2026年12月29日 (二)\n时间:\n上半部开场 13:45 上半部开演 14:00\n地点: Youth Square 青年廣場 2F Y-Studio",
            ("Hong Kong Idol Festival 2026 (ALL STAR)", "14:00")), (
            "某某来也\n【🔮魔境Fes 1214】大战来也\n⏰ 2026年12月14日,LIVE时间13:00 - 20:30\n📍 上海市浦东新区高青西路777号前滩31 Park\n🎫 门票价格:早鸟票128 | 预售票148",
            ("魔境Fes 1214", "13:00"))):
            self.assertEqual(first(t), want)
            self.assertEqual(len(read(t)), 1, t)

    def test_angle_brackets_and_place_after_a_topic(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True)
        e = read("Lumos Idol Live vol.19\n——小蓝生日公演\n<日期>12月12日(星期六)\n<地点>西单魅现场(北京市西西友谊商城二层)\n<参演团队>荧光计划/甲乙研究所/某某交响曲\n<开场时间>13:30\n<入场时间>12:50\n<特典会>17:30(预计)")[0]
        self.assertEqual((e["venue"], e["open"], e["start"], e["lineup"]), ("西单魅现场(北京市西西友谊商城二层)", "12:50", "13:30", ["荧光计划", "甲乙研究所", "某某交响曲"]))
        e = read("#背影骑士演出预告#\nFancy Set Idol special live vol.2.0\n阵容:@甲团_official 、@乙团_official \n时间:2026/12/13 周日15:20\n风格:地下偶像\n#现场演出##演出##合肥# 合肥·背影骑士LIVEHOUSE国祯广场店")[0]
        self.assertEqual((e["city"], e["venue"], e["start"]), ("合肥", "合肥·背影骑士LIVEHOUSE国祯广场店", "15:20"))
        e = read("【🔥活动速递】明州偶像日·RE:IDOL诞生\n\n⏰时间:2026.12.06 12:00-16:00\n📍地址:鄞州区杨柳街150号K11艺术中心负一层\n🎫指名票:68 现场票:88\n「B站 / 秀动 / 大麦 / 猫眼」均有销售\n\n本次的演出团队如下(顺序不分先后):\n(宁波)夏草标本@夏草标本_offical \n(温州)试用期少女@試用期少女小队 ")[0]
        self.assertEqual((e["title"], e["city"], e["lineup"]), ("明州偶像日·RE:IDOL诞生", "宁波", ["夏草标本", "试用期少女"]))
        rows = parser.parse_post("🔮【某某×星光LIVE 重庆偶像节CIF v1】第一届CIF盛大开幕!\n⏰ 2026年12月14 - 15日13- 22:00 \n📍 重庆·寅派动力(九龙坡区奥体路1号)\n🎫 单日预售88 | 当日108\n参演阵容:\n特别邀请:Sumomo🇹🇭、宇宙之心、液态像素", at, own=True, keep_schedule=True)
        self.assertEqual([(e["date"], e["start"], e["end"], e["lineup"]) for e in rows], [("2026-12-14", "13:00", "22:00", ["Sumomo", "宇宙之心", "液态像素"]), ("2026-12-15", "13:00", "22:00", ["Sumomo", "宇宙之心", "液态像素"])])
        self.assertEqual(read("【✨25HOURS IDOL LIVE Vol.7✨】\n\n日期: 2026年12月12日(周六)\n时间⏲: OPEN 16:50 / START 17:00\n场地: 粤发剧场\n门票🎫: 58元 票务详见评论区\n地址:喜邻里商业中心5楼\n\n#地下偶像##深圳地偶#")[0]["city"], "广州")

    def test_notes_beside_the_names_and_the_places(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)
        rows = read("KileFestivalCity Vol.16&17~IdolSuperLive~\n\n第四弹演出嘉宾官宣\n\n甲团(两日出演)\nV17声优少女(13日出演)\n乙团(两日出演)\n\n时间&地点\n2026年12月12日(土)\n2026年12月13日(日)\n万代南梦宫上海文化中心未来剧场")
        self.assertEqual([(e["date"], e["city"], e["venue"], e["lineup"]) for e in rows], [("2026-12-12", "上海", "万代南梦宫上海文化中心未来剧场", ["甲团", "乙团"]), ("2026-12-13", "上海", "万代南梦宫上海文化中心未来剧场", ["甲团", "V17声优少女", "乙团"])])
        e = read("【倍速 Speed horse】地下偶像演出计划15.0\n🕓:2026.12.20 13:00开场\n天津市河东区津塘路146号津一PARK 4号楼\n二十年音乐现场\n\n🧊出席小偶像名单(排名不代表演出顺序)\n\n23:11@2311_贰叁壹壹 \n某某恒子@某某恒子_Tsuneko \n心动警报@心动警报HE \n\n💭购票方式:\n秀动app等待开票\n🔸预售票:75")[0]
        self.assertEqual((e["title"], e["lineup"]), ("倍速 Speed horse 地下偶像演出计划15.0", ["2311_贰叁壹壹", "某某恒子", "心动警报"]))
        e = read("“转赞关”抽三位无门槛入场\n\n【12月19日深圳免费地偶拼盘】\n次元重启--光盒世界地偶拼盘Vol.01\n\nOpen: 13:15\n地点:深圳华强北光盒世界\n参演团队:\n@甲团_official \n@乙团 ")[0]
        self.assertEqual((e["title"], e["date"]), ("次元重启--光盒世界地偶拼盘Vol.01", "2026-12-19"))
        e = read("◆2026/12/06(日)\n「ULTiMATUM GAME」\n◉場所:上海新歌空間(上海市长宁区愚园路1250号3层)\n◉OPEN 12:30 START 13:00\n[出演]\nANNYX/MAGMAZ/Misology")[0]
        self.assertEqual((e["title"], e["venue"]), ("ULTiMATUM GAME", "上海新歌空間(上海市长宁区愚园路1250号3层)"))
        self.assertEqual(read("山海Fantasy Idol Live Vol.03-《晨曦》\n⭐活动时间:2026年12月14日晚19:00\n⭐活动地点:广州R空间(珠江创梦园)")[0]["title"], "山海Fantasy Idol Live Vol.03-《晨曦》")

    def test_the_same_hall_written_two_ways(self):
        a = dict(title="2026某某之夜·跨年公演", date="2026-12-31", city="上海", open="14:15", start="14:30", day=None, lineup=[], venue="上海 · 聚一场8号馆(黄浦区南京西路新世界城12F)", tags=[], sources=[])
        b = {**a, "title": "2026偶像之夜 in 上海", "day": "聚8场", "lineup": ["甲团", "乙团"], "venue": "上海市黄浦区南京西路2-68号新世界城12F 聚一场8号馆"}
        self.assertTrue(parser.same_event(a, b) and parser.same_event(b, a))
        self.assertFalse(parser.same_event(a, {**b, "venue": "上海 新世界树剧场(黄浦区南京西路2-68号新世界城12楼)"}))
        for t in ("2026某某之夜·跨年公演 正式开票!!", "2026某某之夜·跨年公演 现已开票啦!", "2026某某之夜·跨年公演·今晚开票"):
            self.assertEqual(parser.clean_title(t), "2026某某之夜·跨年公演")

    def test_where_the_groups_come_from(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)
        e = read("【🧱🌸揪3位保送入场见证毕业礼】\n☁️某某日和5th - 梦想的尾迹 -☁️\n广西地下偶像拼盘live情报解禁🔔\n这是「某华镜」最后一次落英\n\n✨参演团体✨ \n广西柳州|某华镜@某华镜_Official \n广西钦州|Licht@Licht_Official \n广西|NezMax! @NezMax_Official \n黑龙江哈尔滨|MiRAKLE_某光企劃@MiRAKLE_某光企劃 \n\n演出时间: \n2026年12月5日(周六)14:00-18:00 \n\n场地地址: \n广西壮族自治区柳州市鱼峰区万象路2号河东交通枢纽1层A区A-8号")[0]
        self.assertEqual((e["title"], e["lineup"]), ("某某日和5th - 梦想的尾迹", ["某华镜", "Licht", "NezMax!", "MiRAKLE_某光企劃"]))
        e = read("【深圳拼盘·某某 Candy Vol.04】\n主办:@Smoky_official \n十一个团体同场集结--\n@HoneyedVenom \n@MAMOHOSHI_official (广东潮汕地区)\n@跃动某某_Official \n\n时间:12月5日(周六)\n进场:13:30\n开场:13:40\n入场:购票入场")[0]
        self.assertIsNone(e["venue"])
        e = read("✨ 某某年前最后一场免费偶像拼盘\n地点:重庆观音桥远东城b1中庭\n时间:19:30到21:30\n12.14重庆封箱,六组舞台已就位✨\n\n@甲团_official \n@乙团_official \n@丙团 ")[0]
        self.assertEqual((e["date"], e["city"], e["venue"]), ("2026-12-14", "重庆", "重庆观音桥远东城b1中庭"))
        self.assertEqual(parser.trips("「12.26」 某某LIVE偶像见面会 vol.3\n🎫: 网页链接\n📍地址:深圳 HOU LIVE(下沙店)", at.date(), dt.date(2026, 12, 20))[0][:2], ("2026-12-26", "深圳"))

    def test_numbered_names_and_the_hall_behind_the_street(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)[0]
        e = read("Dreamland idollive1.0和要在七夕大家见面啦——!宣发的有些晚了抱歉大家\n\nlive日期:2026.12.10\nlive地点:沈阳盛京龙城四季有戏\n门票:预售55 现场65\n\n🔮参演嘉宾阵容:\n1.@某进制_BinarySystem \n2.@DokiDoki少女 \n3. @上升某流Upairs \n4.乙团")
        self.assertEqual((e["title"], e["venue"], e["lineup"]), ("Dreamland idollive1.0", "沈阳盛京龙城四季有戏", ["某进制_BinarySystem", "DokiDoki少女", "上升某流Upairs", "乙团"]))
        e = read("倍速_speed horse“地下偶像演出计划vol.5即刻起航 \n\n时间:2026.12.5 13:00\n地点:天津市西青区华苑开华道20号智慧山西塔一楼.@二十年音乐现场 \n\n出席嘉宾 :\n@极夜某昼_KuRoHirU \n@Binary_Official ")
        self.assertEqual((e["title"], e["venue"], e["lineup"]), ("倍速_speed horse 地下偶像演出计划vol.5", "二十年音乐现场(天津市西青区华苑开华道20号智慧山西塔一楼)", ["极夜某昼_KuRoHirU", "Binary"]))
        e = read("【倍速Speed Horse】“地下偶像演出计划vol.8”\n即刻起航!!\n🕑:2026.12.5 13:00\n📍:天津·二十年音乐现场\n(天津市西青区华苑开华道20号智慧山西塔一楼)")
        self.assertEqual(e["title"], "倍速Speed Horse 地下偶像演出计划vol.8")
        self.assertEqual(read("Aki idol live 2.0首宣\nLive日期:2026.12.28\nLive地点:沈阳市中街大悦城E馆六楼原料库\n🎫价:预售65 现场75")["title"], "Aki idol live 2.0")

    def test_square_brackets_under_the_notice_and_a_clock_beside_the_day(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)[0]
        self.assertEqual(read("🎤某音堂主催活动 Live演出信息公布!🎤\n\n[某音堂频道:idol show2.0]\n\n🕛演出时间:\n2026.12.7(周一)\nopen15:00 start:15:30\n\n📍演出地址:\n某音堂小镇c厅(长宁区昭化路658号地下一层)")["title"], "某音堂频道:idol show2.0")
        self.assertEqual(parser.clean_title("某某Net 14.0 2026.05.01"), "某某Net 14.0")
        self.assertEqual(parser.trips("👁️演出情报👁️\n演出时间:2026.11.19 14:25-14:50\n演出地点:石家庄市裕华区某某艺术中心负一\n演出成员:❤️🔥", at.date()), [("2026-11-19", "石家庄", None)])

    def test_clocks_in_brackets_and_english_days(self):
        at = dt.datetime(2026, 6, 24, 20, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)
        e = read("❗初主催LIVE❗\nNez Fes Vol.1-初晴の約束 真夏の約束-\n\n【日期】2026.07.04\n【地点】广西壮族自治区南宁市青秀区会展动漫城综合厅\n【开场】14:00\n【开演】14:30\n【终演后特典会】19:10-\n【门票】预售￥58 现场￥68")[0]
        self.assertEqual((e["open"], e["start"], e["city"]), ("14:00", "14:30", "南宁"))
        e = read("NeoQ x 纪星Genki 联合披露Live\n元气偶像日 Vol.1 正式开催!\n\n日期:2026.7.19\n入场:13:40\n演出:14:00-18:00\n特典:18:00-21:00\n\n地点:武昌区烟霞路1号汉街万达广场3层302号\n预售票:¥58\n现场票:¥68")[0]
        self.assertEqual((e["title"], e["open"], e["start"], e["end"]), ("元气偶像日 Vol.1", "13:40", "14:00", "18:00"))
        for day in ("25 Jul 2026", "Jul 25, 2026", "July 25th 2026"):
            e = read(f"【PoP Star Music Live 上海月光乐潮】\n■日期:{day}\n■场地:THE BOXX城市乐园\n■时间 : OP 19:00 ST 19:20\n■门票 :预售 118/现场 138")[0]
            self.assertEqual((e["date"], e["city"], e["start"]), ("2026-07-25", "上海", "19:20"))
        self.assertEqual(read("这是一条直播预告\n时间:2026.7.31 19:30\n地点:🧣某某-Reset_偶像团体\n人员:❤️💚💛🤍🩷\n内容:属于我们的第一个跨年"), [])

    def test_a_schedule_with_a_label_on_every_line(self):
        text = "某某法則本周行程&本周电切链接已上架\n\n🟩DAY1 PoP Star Idol Festival Vol.5 网页链接\n出席日期:7.4\n见面地点:广州·Mao Livehouse(中大店二号馆)\n见面时间:15:00-15:20\n特典时间:17:30终特\n\n🟩DAY2 Summer Fes. 网页链接\n出席日期:7.5\n见面地点:喜邻里\n见面时间:13:15-13:30"
        self.assertEqual(parser.trips(text, dt.date(2026, 7, 2)), [("2026-07-04", "广州", "MAO Livehouse"), ("2026-07-05", "广州", "粤发LIVE")])
        self.assertEqual([parser.trips(f"12.31 {x}", dt.date(2026, 12, 20))[0][1] for x in ("声音共和", "HOU LIVE", "南宁候朋", "瓦肆VAS ear", "THE BOXX城市乐园")], ["广州", "深圳", "南宁", "上海", "上海"])

    def test_the_city_spelt_out_and_the_number_after_the_name(self):
        at = dt.datetime(2026, 7, 23, 20, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)
        e = read("「某某之花」v4\n\n@甲事务所 x @乙偶像日联合主办\n\n📅2026.07.25(六)\n📍DDC黄昏黎明俱乐部:北京市朝阳区神路街39号地下一层\n\n🎫预售票¥88|现场票¥98\n\n🕐OPEN-11:00\n🎤START-11:10")[0]
        self.assertEqual((e["title"], e["open"], e["start"]), ("某某之花 v4", "11:00", "11:10"))
        self.assertFalse(parser.same_event(e, {**e, "title": "某某之花 v5", "start": "14:00", "open": "13:50"}))
        e = read("✨Unity Idol Live Vol.11✨\n⏰2026年8月16日 OPEN 13:20 START 13:30\n📍:东郎·偶联剧场\n北京市朝阳区印艺文创园内\n\n💃🏻出席团体:\nMeguri Kaado\n螢石FluorMelo")[0]
        self.assertEqual((e["city"], e["venue"]), ("北京", "东郎·偶联剧场"))
        e = read("【夏末余响——Ume Idol Party 1.0 】\n\n📅 时间:2026年8月30日(周日)15:00-22:00\n📍 地点:银川市金凤区黄河东路 某某livehouse\n\n🎤 出演团体:\nume · 逐星某 · 烟火某(西安)· Elisa某约(呼和浩特)\n\n@烟火某_OFFICAL \n@Elisa_某约 ")[0]
        self.assertEqual(e["lineup"][:4], ["ume", "逐星某", "烟火某", "Elisa某约"])
        e = read("【💠主催预告🎂】\n⏰2026.08.28(五)\n「某某之外」生日sp\n📍日不落剧场 开催")[0]
        self.assertEqual((e["city"], e["venue"]), ("上海", "日不落剧场"))
        e = read("〈Mo wet 夏水祭in Macau〉\n日程:9月5日\n时间:开场 12:00 演出 12:30\n场地:澳门十六浦某某酒店游泳池\n主办:甲")[0]
        self.assertEqual((e["open"], e["start"], e["city"]), ("12:00", "12:30", "澳门"))
        self.assertEqual(read("【Idol in FUZHOU Vol.68】Anisong专场 时间流程发布\n\n⏰演出时间:\n2026.8.23(日)| OPEN 14:00 & START 14:30\n\n💕参演团体:\n甲团 / 乙团 / 丙团")[0]["city"], "福州")
        two = read("✨本周活动汇总✨\n\n🗓️8月19日 【1/24の人生-某某生诞祭】\n🕒演出时间:16:35-16:55\n\n🗓️8月20日 【7.in XIAMEN Vol.10.0~某某生日SP】\n🕒演出时间:15:00-15:20")
        self.assertEqual([e["city"] for e in two], [None, "厦门"])

    def test_the_show_begins_before_the_meeting(self):
        at = dt.datetime(2026, 9, 1, 13, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)[0]
        e = read("#某某企划#【重要活动情报🚦】\n ₊ 甲团Colorful×Joyful TWO MAN LIVE◌· ⊹\n🕕时间 2026.12.06 下午场\n13:40VIP优先入场\n13:50普通入场\n14:00演出开始\n16:00-18:00特典会\n\n📍地点 RIFF LIVEHOUSE(湖南省长沙市岳麓区保利时光汇5F)")
        self.assertEqual((e["title"], e["open"], e["start"]), ("甲团Colorful×Joyful TWO MAN LIVE", "13:50", "14:00"))
        self.assertEqual(read("「玖月·#某某研究会# vol.1」\n地下偶像拼盘演出\n2026年10月17日\n📍云南省昆明市西山区滇池路569号\n预售88 现场106\nopen 11:00 start 11:30")["title"], "玖月·某某研究会 vol.1")
        self.assertEqual(read("【#虹某演播室#启动回】\n\n时间:2026年9月30日(Wed.)\n入场:18:45 / 开演:19:15\n地点:第一百货C馆7楼YGG世界树剧场")["title"], "虹某演播室启动回")
        self.assertEqual(read("【主催情报】\n.⊹ ᯓ★. ݁₊Re:Com! 主催活动Vol.1⋆. ⟡⊹₊⋆\n\n⏰时间:\n2026.10.06(周二)|Open 15:05 & Start 15:10\n🎫门票:\n免费入场‼️")["title"], "Re:Com! 主催活动Vol.1")
        self.assertEqual(parser.trips("💙本周行程 \n9.5 最终🔚\n某某Oneman Live 【某某留序】\nin 番禺区 喜邻里粤发live\n前特19:00-21:00", dt.date(2026, 9, 4)), [("2026-09-05", "广州", "粤发LIVE")])

    def test_countdowns_first_timers_and_the_numbered_line_first(self):
        for raw, want in (("「某某情」生日会倒计时⌛3天", "「某某情」生日会"), ("官宣定档|@ JAM某地 POP Vol.9 11月14日开演!", "@ JAM某地 POP Vol.9"), ("2026跨年倒计时Live", "2026跨年倒计时Live"), ("甲团Live 4月10-11日举办", "甲团Live 4月10-11日举办")):
            self.assertEqual(parser.clean_title(raw), want)
        for raw, want in (("小某某kiki (初)", ["小某某kiki"]), ("圣某某咏叹调(台州偶像团体)", ["圣某某咏叹调"]), ("注:以上排序仅作为团队介绍", [])):
            self.assertEqual(parser.split_names(raw), want)
        at = dt.datetime(2026, 9, 1, 13, 0)
        read = lambda t: parser.parse_post(t, at, own=True, keep_schedule=True)
        e = read("9.15 |「乐队某某次元趴」登陆深圳 某某主题专场带你领略次元盛宴!\n单人票:¥98\n时间:2026年9月15日14:00-17:30\n地址:深圳市南山区海上世界C区2楼")[0]
        self.assertEqual((e["title"], e["start"], e["end"]), ("乐队某某次元趴", "14:00", "17:30"))
        self.assertEqual(read("Vol 2.0来啦!\nShadow Mini Idol Fes\n还是老地方 来见面!\n地址:郑州御星社\n时间:2026年9月28日 13:45 Open 14:00 Start\n预售48 当日58")[0]["title"], "Shadow Mini Idol Fes Vol 2.0")
        self.assertEqual(parser.find_times(parser.normalize("演出时间:20.00-21.30")), (None, "20:00"))
        self.assertEqual([parser.clean_title(t) for t in ("Moe&More协办|某某 Festival Vol 03上海", "我们将会作为BandSet助阵某某六周年演出", "合流Live 拼盘公演如约而至")], ["某某 Festival Vol 03上海", "某某六周年演出", "合流Live 拼盘公演"])
        self.assertEqual(parser.find_title("某某 长春 idol live Vol.1~\n7月28日\n地点:GOIN LIVE"), "某某 长春 idol live Vol.1")
        self.assertEqual([parser.venue_city(v) for v in ("小寨银泰百货2F", "THE BOX 朝外", "上滨生活广场B2上滨荟", "琶洲保利世贸博览馆")], ["西安", "北京", "上海", "广州"])
        e = read("还有五天来看某某!\n让我们来线下见面吧~\n沈阳·某某幻想偶像拼盘 2026.09.17 13:00 - 09.17 19:00 沈阳市 原料库\n#bilibili#网页链接")[0]  # 从 B 站分享的
        self.assertEqual([e[k] for k in ("title", "date", "start", "end", "city", "venue")], ["沈阳·某某幻想偶像拼盘", "2026-09-17", "13:00", "19:00", "沈阳", "沈阳市 原料库"])
        both = read("🌄9月28日/29日活动资讯\n「2026年9月28日」\n◆场次:神京 x 某某企划 · 南京 x 合肥 · 地下偶像音乐节\n◆地点:南京1701 Livehouse\n◆演出时间:11:45-12:05\n「2026年9月29日」\n◆场次:神京 x 某某企划 · 南京 x 合肥 · 地下偶像音乐节\n◆地点:南京1701 Livehouse\n◆演出时间:12:45-13:05")
        self.assertEqual([(e["date"], e["lineup"]) for e in both], [("2026-09-28", []), ("2026-09-29", [])])
        self.assertEqual(read("【甲团主催🧬】\nAxis Mundi\n\n10.19(土)\nin育音堂\nOP12:30/ ST13:00\n🎫门票\n预售票/现场票¥98(+1D)\n演出团体:\n甲团/乙团 /丙团")[0]["title"], "Axis Mundi")
        self.assertEqual(read("🎉新年伊始,星光赴约🌟\n和喜欢的xox一起吧\n披露!✨主催演出情报✨\n2026年10月24日 IDOLKINGDOM 广州\n📍演出地址:\nSD Livehouse\n🕐演出时间:\nOPEN 11:00 START 11:30\n甲团/ 乙团 / 丙团")[0]["title"], "IDOLKINGDOM 广州")
        self.assertEqual(read("2025地下偶像观演年报\n从5月20日某某Fes 1.0(某某LIVE)开始,到12月31日某某的钟声(偶联剧场)落幕。走过9座场馆"), [])
        self.assertEqual(read("6.22某某生日sp应援\n祝我最喜欢的蓝色小偶像生日快乐🎂\n易拉宝*1\n小卡*60\n投放时间:2026.9.22\n投放地点:阶梯 Eutopia(青岛市南区中联创意广场G3楼)"), [])

    def test_who_comes_on_one_day_only(self):
        at = dt.datetime(2026, 11, 10, 17, 0)
        rows = parser.parse_post("「玖月·#偶像研究会# vol.1」~课题一~地下偶像拼盘演出\n2026年12月12日/12月13日\n📍昆明市西山区滇池路569号.摩登天空livehouse\n入场时间:10:45\nLIVE演出:11:00-17:00\n预售:88r/\n参演团体(排名顺序按首字母,不分先后)\n@春臆病_OFFICIAL \n@滇娘Dinner 【初披露】\n@某某果篮子 【仅12.12】\n@天福满堂 ", at, own=True)
        self.assertEqual([(e["title"], e["start"], e["lineup"]) for e in rows], [("玖月·偶像研究会 vol.1", "11:00", ["春臆病", "滇娘Dinner", "某某果篮子", "天福满堂"]), ("玖月·偶像研究会 vol.1", "11:00", ["春臆病", "滇娘Dinner", "天福满堂"])])
        e = parser.parse_post("【某某_fes 5.0】开催!\n时间:12.18(五) 15:00open 15:30start\n地点:红节奏livehouse\n出演团体:@甲甲Soda_Official (初次登场!)@某某果篮子 @Vanilla_Info @透明教室与平行女孩 @信号灯Colorful \n🎫秀动🔍SealPuppet", at, own=True)[0]
        self.assertEqual(e["lineup"], ["甲甲Soda", "某某果篮子", "Vanilla", "透明教室与平行女孩", "信号灯Colorful"])

    def test_two_oclock_in_a_mall_is_afternoon(self):
        at = dt.datetime(2026, 11, 4, 21, 56)
        e = parser.parse_post("地下偶像拼盘演出来啦!\n多组偶像同台表演\n⏰时间:12.12 2:00-5:00\n📍地点:济南云泉中心中庭\n免费入场 欢迎大家来玩!", at)[0]
        self.assertEqual((e["start"], e["end"]), ("14:00", "17:00"))
        e = parser.parse_post("某某跨年偶像拼盘\n⏰时间:2027.1.1 2:00-5:00\n📍地点:上海某某剧场\n🎫预售票68", at)[0]
        self.assertEqual(e["start"], "02:00")

    def test_a_schedule_that_begins_next_month(self):
        """十二月发的简介里「SCHEDULE」下面「01.10 南京」「03.06 上海」「03.27 上海」：这个月没有、隔了一个月又有，整条一天比一天晚，说的是往后；一直列到夏天的是过去那一年的。"""
        text, ref = "〔 SCHEDULE 〕\n01.10 南京\n03.06 上海\n03.07 南京\n03.27 上海\n〔 INFORMATION 〕\n特典细则见评论", dt.date(2026, 12, 28)
        self.assertEqual([r[:2] for r in parser.trip_rows(text, ref, dt.date(2027, 1, 8))], [("2027-01-10", "南京"), ("2027-03-06", "上海"), ("2027-03-07", "南京")])
        self.assertEqual(parser.trip_rows(text.replace("03.27", "07.25"), ref, ref), [])

    def test_a_diary_under_the_coming_trips(self):
        """上面「活动预告」只有一行，下面「某某观测日记」列着去年从头到尾的每一场：上面那一行照读，日记里的不算接下来的；一开头就叫「行程记录」的照旧。"""
        from radar.parser import trip_rows
        past = "\n".join(f"{m:02}/{m + 5:02}「某某Party Vol.{m}」 - 南宁市青秀区中山路某某现场" for m in range(2, 13))
        got = lambda t: [r[:2] for r in trip_rows(t, dt.date(2026, 12, 31), dt.date(2026, 12, 31))]
        for head in ("₊ 星群观测日记 ₊", "∞ 目击记录 2026ver. ∞", "▶︎2026年活动记录◀︎"):
            self.assertEqual(got(f"₊ 活动预告 ₊\n01/16「 」 - 南宁市青秀区中山路某某现场\n\n{head}\n{past}"), [("2027-01-16", "南宁")], head)
        self.assertEqual(got("🌧行程记录🌧\n2026:\n1219 in福州某某\n2027:\n01.02 in温州某某\n01.03 in台州某某"), [("2027-01-02", "温州"), ("2027-01-03", "台州")])

    def test_two_days_with_a_space_and_a_name_that_begins_with_a_digit(self):
        """「1.16 1.17 武汉」是两天；「1.2 7.in GuangZhou Fes」「1.9 4EYEZ生诞」后面的数字是活动名，「60s加时券」不是。"""
        got = lambda t: [r[:3] for r in trips(t, dt.date(2026, 12, 30))]
        self.assertEqual(got("1.3 北京 某某\n1.16 1.17 武汉 某某\n1月23日 1月24日 上海 某某"), [("2027-01-03", "北京", None), ("2027-01-16", "武汉", None), ("2027-01-17", "武汉", None), ("2027-01-23", "上海", None), ("2027-01-24", "上海", None)])
        self.assertEqual(got("☪1.2 7.in GuangZhou Fes Vol.2|广州|音乐唐人馆\n☪1.9 4EYEZ生诞|上海|聚一场8号馆"), [("2027-01-02", "广州", "音乐唐人馆"), ("2027-01-09", "上海", "聚一场8号馆")])
        self.assertEqual(got("1.16 1.23 武汉"), [("2027-01-16", "武汉", None), ("2027-01-23", "武汉", None)])
        self.assertEqual(parser.outings("1.3 北京 甲甲\n1.16 1.17 武汉 乙乙")[1, 3], "北京 甲甲")  # 前一行的活动名到自己那行为止
        for t in ("1.3 60s加时券 武汉", "1.16 1.17"):
            self.assertEqual(got(t), [], t)

    def test_dated_rows_under_past_trips(self):
        text = "甲团某某 \n🌟往期行程:\n2025.3.9 宁波 某某嘉年华 地下偶像专场 \n2026.4.12 杭州 某某专场\n2026.4.25 杭州 某某周年\n2026.5.16 厦门 某某演出"
        ref = dt.date(2026, 4, 21)
        self.assertEqual([x[:2] for x in parser.trips(text, ref)], [("2026-04-25", "杭州"), ("2026-05-16", "厦门")])
        self.assertEqual(parser.parse_post(text, dt.datetime(2026, 4, 21, 9, 0), own=True), [])
        self.assertEqual(parser.trips("甲团行程\n往期行程\n4.25 杭州\n5.16 厦门", ref), [])  # 没写年份的，照小标题说的算过去

    def test_a_park_is_not_the_city(self):
        self.assertIsNone(parser.find_city("龙之梦城市生活中心 某某 in 中山公园龙之梦"))
        self.assertEqual(parser.find_city("中山 某某广场"), "中山")

    def test_the_floor_of_the_mall_and_the_hall(self):
        """「新世界12楼🐈聚一场8号馆」：前面是大楼。"""
        self.assertEqual(trips("12月31日晚🐈新世界12楼🐈聚一场8号馆", dt.date(2026, 12, 29)), [("2026-12-31", "上海", "聚一场8号馆")])
        self.assertEqual(trips("📅261231广州【某某之夜】\n📍活动地点:MAO Livehouse(中大二号馆)\n📅27101广州【某某之夜】\n📍活动地点:MAO Livehouse(中大二号馆)", dt.date(2026, 12, 29)), [("2026-12-31", "广州", "MAO Livehouse"), ("2027-01-01", "广州", "MAO Livehouse")])

    def test_a_city_and_stage_under_the_day(self):
        """日期下面单独一行「图标 城市· 场地」，演出名很长、后面还跟着链接。"""
        t = "#某团# 本周活动情报!♪\n\n2026/12/31(四) Nemuless IDOL World~暮れ明けDay&Night~ 网页链接\nℹ️ 广州· MAO Livehouse(中大二号馆)\n\n2027/01/02(六) MOMENTIA LAND 网页链接\nℹ️ 广州· MAO Livehouse(中大一号馆)\n\n2027/01/03(日)???\nℹ️ 广州· SD Livehouse(南馆)\n\n一起来见面吧♪"
        self.assertEqual(trips(t, dt.date(2026, 12, 28), dt.date(2026, 12, 29)), [("2026-12-31", "广州", "MAO Livehouse"), ("2027-01-02", "广州", "MAO Livehouse"), ("2027-01-03", "广州", "SD Livehouse")])
        self.assertEqual(trips("2026年12月26日(周六)\n武汉•Beach No.11\n\n演出时间:16:50-17:10\n出席成员:❤️💚", dt.date(2026, 12, 24)), [("2026-12-26", "武汉", "Beach No.11")])
        self.assertEqual(trips("12月26日(周六)\n武汉 某某商场\n演出时间:16:50", dt.date(2026, 12, 24)), [])  # 不认得的地方不算场地

    def test_the_name_above_two_man_live(self):
        """「2Man Live in 某市」只说了形式，单独一行、下文又用「」提到的才是名字。"""
        text = "☆.|2Man Live 情报解禁|\n\n☁️ 恋の某某馆 🐬\n\n@甲团 × @乙团\n2Man Live in Guangzhou\n\n🔹 2027.1.8(五)\n🔹 OPEN:19:10\n🔹 START:19:30\n📍 演出地点\n广州 · MAO Livehouse 太古仓店\n\n1月8日,我们在「恋の某某馆」等你"
        self.assertEqual(parse_post(text, AT)[0]["title"], "恋の某某馆 2Man Live")
        self.assertEqual(parse_post(text.replace("「恋の某某馆」", "现场"), AT)[0]["title"], "2Man Live")

    def test_two_parts_with_their_own_tickets(self):
        """「上部」无料、「下部」另外卖票：票名带上是哪一部，不当成整场免费；下部几点开演另记；在微信小程序里买票的写明搜哪个。"""
        text = "【甲乙 Fes. 再见2026】情报公开!\n🗓活动日程:12月31日(星期四)\n🏠活动场所:广州·粤发LIVE\n\n🎫TICKET\n「上部」无料\nOPEN 16:00 START 16:15\n\n「下部」\nOPEN 18:50 START 19:00\n预售票:¥68\n现场票:¥88\n摄影票:¥148(限量8张,仅限在后排摄影区进行拍摄)\n\n🔗购票方式:某某小程序商城(VX搜索“某某计划”或见评论区传送门)"
        [e] = parse_post(text, AT)
        self.assertEqual((e["start"], e["part"], e["prices"], e["shop"], e["ticket_hint"]), ("16:15", ("18:50", "19:00"), [{"name": "上部", "price": 0}, {"name": "下部预售票", "price": 68}, {"name": "下部现场票", "price": 88}], "微信小程序", "微信小程序搜「某某计划」"))
        self.assertNotIn("免费", e["tags"]); self.assertEqual(find_cam(normalize(text)), [[1, "摄影票 148，可在后排摄影区拍摄"]])
        self.assertEqual(find_cam("※摄影票 ￥98(仅二楼摄影区可使用脚架,凭摄影票前往,数量有限)\n\n※ 本场活动仅购买摄影票观众可在二楼摄影区架设设备"), [[1, "仅二楼摄影区可使用脚架"], [1, "仅购买摄影票观众可在二楼摄影区架设设备"]])
        self.assertEqual([p["price"] for p in find_prices("「上部」\n预售票:58\n\n「下部」\n预售票:68")], [58, 68])
        for t, want in (("🎫vx🔍“某某票务系统”小程序", "微信小程序搜「某某票务系统」"), ("购票渠道:芋圆小程序", "微信小程序搜「芋圆」"), ("💌电切:团切vx搜“某某偶联”小程序", None), ("🎫小程序见评论区", None)):
            self.assertEqual(ticket_hint(normalize(t)), want, t)

    def test_each_free_day_is_marked(self):
        """三天写在一条里、「三场无料入场」、门票标 0.01：每一天都是免费的。"""
        text = "【追加公演‼️三场无料入场‼️】\n甲乙星夜祭\n\n2027.1.1 某某剧场\nOPEN 13:00 START 13:30\n门票:0.01\n\n2027.1.2 某某剧场\nOPEN 13:00 START 13:30\n门票:0.01"
        got = parse_post(text, AT); self.assertEqual([(e["date"], "免费" in e["tags"]) for e in got], [("2027-01-01", True), ("2027-01-02", True)])

    def test_titles_in_odd_places(self):
        """前后一对的表情去掉一个，另一个也不留；招呼语下面单独一行的漫展名；平台名不是演出名；日期、城市开头的见面会；一连两天的日期。"""
        for t, want in (("⬛⬜检查甲点vol.19 💥2027跨年回💥⬛⬜\n🕒时间:2026.12.31 17:00开场\n📍地点:某某剧场\n🎫票价:88元", "检查甲点vol.19 2027跨年回"),
                        ("新的一年要来啦！大家准备好了吗\n甲乙动漫游戏嘉年华SP·武汉站\n时间：2027年1月1日-2日\n地点：某某会展中心\n嘉宾：甲团", "甲乙动漫游戏嘉年华SP·武汉站"),
                        ("购票平台：【某某动】\n甲乙拼盘LIVE vol.2\n2027.1.2 某某剧场 14:00开演", "甲乙拼盘LIVE vol.2"),
                        ("2026.12.27杭州 | 甲甲子1st见面会\n14:00开场\n地点：某某空间", "甲甲子1st见面会"),
                        ("3月14日-15日 甲乙祭vol.6-7\n上海某某剧场\n13:00开演", "甲乙祭vol.6-7"),
                        ("〖甲乙祭 vol.3〗\n12月31日 某某Livehouse\n17:00开场", "甲乙祭 vol.3")):
            self.assertEqual(find_title(normalize(t)), want)
        for t, want in (("甲乙拼盘LIVE vol.2 双场来袭", "甲乙拼盘LIVE vol.2"), ("广州站·甲甲跨年专场演", "广州站·甲甲跨年专场演出"), ("甲甲跨年专场演出", "甲甲跨年专场演出")):
            self.assertEqual(clean_title(t), want)

    def test_a_weekly_digest_under_the_groups_name(self):
        """第一行是团名、第二行才写「本周演出情报」，而且只有一场：演出叫什么没有说，不拿团名当演出名。写了名字的照常。"""
        at, text = dt.datetime(2026, 12, 28, 17, 45), "某团M_c0re\n💥M_c0re 本周演出情报💥\n\n1月1日(五)\n演出时间: {}\n活动地点:某某广场2楼 某某LIVE\n出席成员:💙💚\n门票:网页链接"
        self.assertEqual(parse_post(text.format("待解禁"), at, own=True), [])
        self.assertEqual(parse_post(text.format("15:20-15:40"), at, own=True), [])
        self.assertEqual([e["title"] for e in parse_post("某团M_c0re\n1月1日(五) 上海\n「冬日幻想 Vol.3」\nOPEN 13:00 START 13:30\n地点:新世界树剧场", at, own=True)], ["冬日幻想 Vol.3"])

    def test_where_a_group_goes(self):
        """团体的行程：哪天、哪座城市、哪个场地。演过的、不是演出的那几行不算。"""
        ref = dt.date(2026, 12, 28)
        self.assertEqual(trips("本周演出情报\n1月1日(五)\n演出时间:待解禁\n活动地点:某广场2楼 E-FIVE\n\n1月2日(六)\n📍上海·又又中心\n1月3日 周日\n特典时间:14:00\n1月10日 Sun.\n地点:新歌空间\n1月16日 新歌", ref), [("2027-01-01", "厦门", "E-FIVE BOX"), ("2027-01-02", "上海", "又又中心"), ("2027-01-10", "上海", "新歌空间"), ("2027-01-16", "上海", "新歌空间")])  # 日期单独一行
        self.assertEqual(trips("NEXT:\n12.31🏷粤发LIVE\n1.1 上海 聚八场†\n1/3 (日)???📍上海\n270109 广州\n1.16 武汉 又又\n1.17 取消 广州\n1.20 广州应援棒投放\n\n过往行程\n12.29 北京", ref), [
            ("2026-12-31", "广州", "粤发LIVE"), ("2027-01-01", "上海", "聚一场8号馆"), ("2027-01-03", "上海", None), ("2027-01-09", "广州", None), ("2027-01-16", "武汉", None)])
        self.assertEqual(trips("演出行程\n1.2 上海\n4.5 南京\n5.6 杭州", ref), [])  # 一整年都列着又没写年份
        year = "🌙12.31 杭州\n🌙1.9 合肥\n{}🌙12.25 北京\n🌙11.8 天津\n🌙8.9 青岛\n🌙5.2 北京\n🌙1.10 北京"
        for cut in ("", "———————\n", "历史行程\n"):  # 上面是要去的，下面是这一年去过的
            self.assertEqual([x[:2] for x in trips(year.format(cut), ref)], [("2026-12-31", "杭州"), ("2027-01-09", "合肥")], cut)
        self.assertEqual([x[:2] for x in trips("近期活动\n12.31 成都\n3.20 成都音乐节\n往期行程\n1.10 成都\n4.6 成都\n5.2 成都", ref)], [("2026-12-31", "成都")])
        self.assertEqual([stage_at(x) for x in ("北京 Mask Stage", "戴masks", "聚一场5号馆", "聚5场", "中大MAO 一号馆", "某地")], [("Mask", "北京"), None, ("聚一场5号馆", "上海"), ("聚一场5号馆", "上海"), ("MAO Livehouse", None), None])
        self.assertEqual(trips("本周活动情报\n12月31日(四) 某某 World~Day&Night~\n地点:广州·MAO LIVE HOUSE中大二号馆\n1月2日(六) 广州\n【某某 Fes】\nOPEN 11:45\n📍 音乐唐人馆\n1月3日(SUN.)广州\n📍 SD LiveHouse 南馆\n【1/24の人生-某某生诞祭】\n演出地点:福州市某某路13号 回响福气厂", ref),
                         [("2026-12-31", "广州", "MAO Livehouse"), ("2027-01-02", "广州", "音乐唐人馆"), ("2027-01-03", "广州", "SD Livehouse")])  # 场地写在下面几行的；歌名里的分数不是日子

    def test_two_halls_in_one_day(self):
        """一天跑两处的，两处都给出来；挨着写的是同一个地方；第二处认不出、不在一座城市的，不猜。"""
        ref = dt.date(2026, 12, 20); go = lambda t: trips("近期行程\n" + t, ref)
        two = [("2027-01-09", "上海", "MAO Livehouse"), ("2027-01-09", "上海", "聚一场8号馆")]
        for t in ("1.9 上海 MAO+聚8场", "1.9 MAO➡️聚8场", "1.9 上海 MAO → 聚8场", "1.9 上海(MAO/聚8)", "1.9 上海 MAO\n1.9 上海 聚8场"):
            with self.subTest(t):
                self.assertEqual(go(t), two)
        self.assertEqual(go("1.9 上海 新世界12楼 聚一场8号馆"), [("2027-01-09", "上海", "聚一场8号馆")])
        self.assertEqual(go("1.9 上海 MAO"), [("2027-01-09", "上海", "MAO Livehouse")])
        self.assertEqual([x[:2] for x in go("1.9 上海 MAO+某某广场")], [("2027-01-09", "上海")])
        self.assertEqual(go("1.9 粤发LIVE+聚8场"), [("2027-01-09", "广州", None)])
        for t in ("1.9 上海 昼 MAO/夜 聚8场", "1.9 上海 MAO(13:00)→聚8场(18:00) 甲主题", "1.9 上海 MAO Livehouse 2号馆 & 聚一場8號館"):
            with self.subTest(t):
                self.assertEqual(go(t), two)
        for t in ("1.9 上海 场地变更 MAO→聚8场", "1.9 上海 原定MAO→聚8场", "1.9 上海 MAO/聚8场 待定", "1.9 上海 MAO/聚8场?", "1.9 上海 聚8场(小红/Mao)", "1.9 上海 聚8场 出席:小红、Mao", "1.9 上海 聚8场&Mao生日SP"):  # 只去一处；后面那个是人名
            with self.subTest(t):
                self.assertEqual(go(t), [("2027-01-09", "上海", None)])
        self.assertEqual(go("甲团\n1.9 上海 聚8场\n1.10 上海 MAO\n乙团\n1.9 上海 MAO\n1.10 上海 聚8场"), [two[1], ("2027-01-10", "上海", "MAO Livehouse")])  # 下面那份是别的团的
        self.assertEqual(go("1.9 上海 聚8场\n1.9 上海 又又中心 特典会"), two[1:])

    def test_which_hall_of_the_livehouse(self):
        """MAO、SD 有好几家店、好几个馆：写法不同也认得出是哪一个；都写明了又不一样的，不是同一处；有一边没写明的照旧。"""
        two = "MAO Livehouse 中大二号馆"
        for t, want in (("广州·MAO LIVE HOUSE中大二号馆", two), ("MaoLivehouse（中大二号馆）", two), ("中大Mao LiveHouse(2号馆)", two), ("广州· MAO Livehouse中大店（二号馆）", two), ("MAO LIVE HOUSE 广州中大一号馆", "MAO Livehouse 中大一号馆"),
                        ("MAO LiveHouse 太古仓", "MAO Livehouse 太古仓"), ("广州Mao Livehouse永庆坊店(Club厅)", "MAO Livehouse 永庆坊"), ("中大MAO", "MAO Livehouse 中大"), ("SD Livehouse（南场馆）", "SD Livehouse 南馆"), ("SD Livehouse 北馆", "SD Livehouse 北馆"),
                        ("广州 MAO", "MAO Livehouse"), ("MAO 微店电切", "MAO Livehouse"), ("MAO Livehouse 3楼 2号桌", "MAO Livehouse"), ("MAO Livehouse(某某路82号)", "MAO Livehouse"), ("聚8场", "聚一场8号馆"), ("某地", None)):
            self.assertEqual(parser.hall_at(t), want, t)
        for a, b, want in ((two, "MAO LiveHouse 太古仓", False), (two, "MAO LIVE HOUSE 广州中大一号馆", False), ("SD Livehouse 南馆", "SD Livehouse(北馆)", False), (two, "中大Mao LiveHouse(2号馆)", True), (two, "中大MAO", True), (two, "广州MAO", True),
                           ("SD Livehouse", "SD Livehouse 南馆", True), ("聚8场", "聚一场5号馆", False), ("聚一场5号馆", "上海 又又中心", True), (two, "SD Livehouse", False), (two, None, False)):
            self.assertEqual((parser.at_hall(a, b), parser.at_hall(b, a)), (want, want), (a, b))
        for t, want in (("不歪艺术空间(mini厅)", "mini厅"), ("某路8号A座3层不歪艺术空间.Mini厅", "mini厅"), ("不歪艺术空间Pro厅", "Pro厅"), ("不歪艺术空间(大厅)", "Pro厅"), ("不歪艺术空间pro ...全文", "Pro厅"), ("不歪艺术空间(mini厅、pro厅)", ""), ("不歪艺术空间 Mini Live", ""), ("不歪艺术空间", "")):
            self.assertEqual(parser.hall_at(t), f"不歪艺术空间 {want}".strip(), t)
        for a, b, want in (("不歪艺术空间(mini厅)", "不歪 Pro厅", False), ("不歪艺术空间(大厅)", "不歪艺术空间Pro厅", True), ("不歪艺术空间", "不歪艺术空间Pro厅", True)):
            self.assertEqual((parser.at_hall(a, b), parser.at_hall(b, a)), (want, want), (a, b))
        ref = dt.date(2026, 12, 21); rows = lambda t: parser.trip_rows("本周活动情报\n" + t, ref)
        self.assertEqual(rows("📌 12.24 广州·MAO LIVE HOUSE中大二号馆\n⭐活动：某某 Fes In GZ"), [("2026-12-24", "广州", "MAO Livehouse", "中大二号馆")])
        self.assertEqual(rows("12月24日（四）广州\n某某 Fes In GZ\n📍 MaoLivehouse（中大二号馆）"), [("2026-12-24", "广州", "MAO Livehouse", "中大二号馆")])
        self.assertEqual(rows("🎵12.24（四）：MAO LiveHouse 太古仓\n🎵12.27 广州 MAO"), [("2026-12-24", "广州", "MAO Livehouse", "太古仓"), ("2026-12-27", "广州", "MAO Livehouse", "")])
        show = lambda title, venue: {"title": title, "date": "2026-12-24", "city": "广州", "venue": venue, "open": "17:30", "start": "18:00", "lineup": [], "sources": []}
        for venue, want in (("MAO LiveHouse 太古仓", False), ("MAO Livehouse", True), ("中大Mao LiveHouse(2号馆)", True)):  # 开场、开演一分不差，名字不同
            self.assertEqual(parser.same_event(show("星月协奏曲", "MAO LIVE HOUSE中大二号馆"), show("冬日歌会", venue)), want, venue)

    def test_the_hall_inside_a_building(self):
        """「又又中心B1楼104聚一场5号馆」：写了大楼又写了里面的馆，是那个馆；用「➕」「/」隔开的是两个地方。只写大楼的还是大楼。"""
        for t in ("上海市某某路823号又又中心B1楼104聚一场5号馆", "上海市某某路823号又又中心B1楼104 聚一场5号馆", "上海 · 聚一场5号馆 (又又中心)"):
            self.assertEqual(stage_at(t), ("聚一场5号馆", "上海"), t)
        for t in ("又又中心➕聚一场5号馆", "又又中心/聚一场5号馆", "又又中心\n聚一场5号馆", "新世界➕聚一场8号馆", "又又中心 聚一场8号馆"):
            self.assertIsNone(stage_at(t), t)
        for t in ("新世界12楼 聚一场8号馆", "黄浦区南京西路2-68号新世界城12F 聚一场8号馆"):
            self.assertEqual(stage_at(t), ("聚一场8号馆", "上海"), t)
        self.assertEqual(stage_at("又又中心B3层平特A桌"), ("又又中心", "上海"))

    def test_the_mall_is_not_the_tree(self):
        """同一条里别的几行写「世界树」，这一行只写商场「新世界」：说的不一定是新世界树剧场，场地空着。只写「新世界」的照旧。"""
        ref = dt.date(2026, 12, 21); go = lambda t: trips("演出行程\n" + t, ref)
        self.assertEqual(go("1.1 上海 新世界\n1.3 上海 又又中心\n12.26 上海 世界树"), [("2027-01-01", "上海", None), ("2027-01-03", "上海", "又又中心"), ("2026-12-26", "上海", "新世界树剧场")])
        self.assertEqual(go("1.1 上海 新世界\n1.3 上海 又又中心"), [("2027-01-01", "上海", "新世界树剧场"), ("2027-01-03", "上海", "又又中心")])
        self.assertEqual(go("1.1 上海 新世界树\n1.3 上海 世界树"), [("2027-01-01", "上海", "新世界树剧场"), ("2027-01-03", "上海", "新世界树剧场")])

    def test_an_address_next_to_the_hall(self):
        """「某某广场2楼 （场馆名）」「某某广场2楼 场馆名」：前面、括号里写着地址。"""
        for t, want in (("某省某市某区瑞景商业广场2楼 (Efive-BOX)", ("E-FIVE BOX", "某省某市某区瑞景商业广场2楼")), ("活动地点:瑞景商业广场2楼 E-FIVE", ("E-FIVE BOX", "瑞景商业广场2楼")), ("E-FIVE BOX(某某路288号2楼)", ("E-FIVE BOX", "某某路288号2楼")),
                        ("1.1 厦门 E-FIVE", None), ("E-FIVE BOX(1.1出演)", None), ("某某广场2楼", None),
                        ("中大2号馆 MAO Livehouse", None), ("需要26号提前在 粤发live", None), ("【活动地点】某某市·某某城12楼 E-FIVE", ("E-FIVE BOX", "某某市·某某城12楼")), ("⏰2026.12.29某某城12楼 E-FIVE", ("E-FIVE BOX", "某某城12楼"))):
            self.assertEqual(parser.road_said(t), want, t)

    def test_the_latest_part_under_a_line(self):
        """上面列着演过的好几个月，隔一条横线，最后一段从这个月排到下个月：那一段才是接下来的。"""
        past = "7.4 西安\n7.18 西安\n8.1 西安\n8.15 成都\n9.5 西安\n9.19 西安\n10.2 西安"
        ref = dt.date(2026, 12, 20)
        self.assertEqual([x[0] for x in trips(f"行程\n{past}\n——————\n12.27 西安\n1.3 西安\n1.16 西安", ref)], ["2026-12-27", "2027-01-03", "2027-01-16"])
        self.assertEqual(trips(f"行程\n12.5 西安\n——————\n{past}", ref), [])  # 下面那段才是演过的
        self.assertEqual([x[0] for x in trips(f"行程\n12.27 西安\n1.3 西安\n——————\n{past}\n——————\n12.20 西安\n1.16 西安", ref)], ["2026-12-27", "2027-01-03"])  # 接下来的写在最上面，最底下是去年的
        self.assertEqual(trips("9.5 西安\n10.3 西安\n——————\n6.1 西安\n7.2 西安\n——————\n3.1 西安\n4.5 西安\n——————\n12.20 西安\n1.3 西安", ref), [])  # 新的写在上面的

    def test_the_account_is_not_part_of_the_name(self):
        """「15:15-15:30 某团alpha@某团_Alpha」：量名字多长不连账号；一行好几个账号的、环节带着账号的照旧。"""
        rows = ["甲甲乙乙丙丙alphaalpha@甲甲乙乙丙丙_Alpha_Alpha_Official", "乙团Beta@乙团Beta_Official  ", "丙团Gamma@丙团Gamma", "丁团Delta"]
        text = normalize("\n".join(f"{15 + i // 4}:{i % 4 * 15:02d}-{15 + (i + 1) // 4}:{(i + 1) % 4 * 15:02d} {n}" for i, n in enumerate(rows)))
        names = ["甲甲乙乙丙丙alphaalpha", "乙团Beta", "丙团Gamma", "丁团Delta"]
        self.assertEqual([(r[2], r[3]) for r in find_table(text)], [(n, True) for n in names])
        self.assertEqual(find_lineup(text), names)
        text = normalize("15:00-15:15 甲团Alpha\n15:15-15:30 乙团Beta\n15:30-15:45 飞行嘉宾小红@小红Red_丙团 小蓝@小蓝Blue_丁团\n15:45-16:00 抽奖环节@某主办")
        self.assertNotIn("小红", [r[2] for r in find_table(text)])
        self.assertEqual([r[2] for r in find_table(text) if r[3]][:2], ["甲团Alpha", "乙团Beta"])
        self.assertFalse([r for r in find_table(text) if r[3] and "抽奖" in r[2]])
        self.assertEqual([r[2] for r in find_table("1(甲团@甲团Official) 21:30-21:50\n2(乙团@乙团Official) 21:50-22:10")], ["甲团", "乙团"])  # 账号在括号里

    def test_a_birthday_in_one_word(self):
        """「1.9 yyt 某诞」：认得的场地后面写着谁的诞；「圣诞」「冬诞」是过节，「诞生」不是生诞。"""
        ref = dt.date(2026, 12, 20); go = lambda t: [(x["title"], x["date"], x["city"], x["venue"]) for x in feasts("近期行程\n" + t, ref, "甲团Alpha")]
        self.assertEqual(go("1.9 yyt 某诞"), [("甲团Alpha 某生诞", "2027-01-09", "上海", "育音堂")])
        for t in ("12.25 yyt 圣诞", "12.25 yyt 冬诞", "1.9 yyt 新团诞生", "1.9 yyt", "1.9 yyt 国庆华诞", "1.9 yyt 三周年诞"):
            with self.subTest(t):
                self.assertEqual(go(t), [])
        self.assertEqual(go("1.9 长沙Mao 小红生日SP"), [("甲团Alpha 小红生日SP", "2027-01-09", "长沙", "MAO Livehouse")])
        for who in ("小红Mao", "红Mao", "Mask子", "新歌"):  # 名字里带着场地的写法
            with self.subTest(who):
                self.assertEqual(go(f"1.9 上海 {who} 生日SP"), [(f"甲团Alpha {who} 生日SP", "2027-01-09", "上海", None)])

    def test_the_hall_inside_a_mall(self):
        """只写了商场的，显示成里面那家场馆；本来就写着场馆名、写了别的地方的，照原样。"""
        for v, want in (("喜邻里", "粤发LIVE（喜邻里）"), ("广州·喜邻里商业中心5F", "粤发LIVE（喜邻里商业中心5F）"), ("粤发LIVE", "粤发LIVE"), ("粤发LIVE(喜邻里)", "粤发LIVE(喜邻里)"), ("聚8场", "聚8场"), ("喜邻里旁边的公园", "喜邻里旁边的公园"), ("某某剧场", "某某剧场")):
            self.assertEqual(hall_name(v, "广州"), want)
        self.assertEqual(hall_name("喜邻里", "北京"), "喜邻里")

    def test_boy_groups_in_traditional_chinese(self):
        """繁体写的男团、女团跟简体一样认；翻跳男团舞的女团帖子不是男团。"""
        for t in ("男子組合BLAZE", "男子團體", "男子團", "男性組合", "男愛豆", "偶像男團", "地下組合 男子部", "香港男子地下偶像組合", "男子组合BLAZE", "偶像男团"):
            self.assertTrue(is_other(title=t), t)
        for t in ("今天翻跳男团舞", "Holic Q 翻跳男團舞", "女子組合 × 男子組合 拼盤", "女團 vs 男子團", "女僕咖啡店 × 男子組合"):
            self.assertFalse(is_other(title=t), t)
        for t in ("香港女子組合", "地下女團", "女愛豆", "女仆咖啡店"):
            self.assertTrue(is_hers(t, [], set(), set()), t)

    def test_the_girls_are_guests(self):
        """男地偶的帖子请了女团、穿女仆装，还是男地偶的；女团自己的帖子提到男团，还是女团的。"""
        for t in ("香港男子地下偶像 甲团 主催！特別嘉賓 女團 乙团", "香港男子地下偶像 甲团 主催！特别嘉宾:女团 乙团", "男地下偶像 甲团 全員女僕裝！", "男子地下偶像LIVE「女僕之夜」"):
            self.assertTrue(is_other(text=t), t)
        for t in ("女子地下偶像 乙团 主催！嘉賓 男子組合 甲团", "女團 乙团 × 男子組合 甲团", "女仆咖啡店 × 男子组合"):
            self.assertFalse(is_other(text=t), t)

    def test_an_empty_line_in_the_other_list(self):
        """others.json 里不小心留了一对空引号：不能谁都对得上。"""
        import importlib.util
        from pathlib import Path
        from unittest import mock
        import radar.parser as p
        real = Path.read_text
        def read(f, *a, **k):
            if f.name != "others.json":
                return real(f, *a, **k)
            d = json.loads(real(f, *a, **k))
            return json.dumps({k: [*v, "", "  "] for k, v in d.items()})
        spec = importlib.util.spec_from_file_location("radar.parser_again", p.__file__)
        m = importlib.util.module_from_spec(spec)
        with mock.patch.object(Path, "read_text", read):
            spec.loader.exec_module(m)
        self.assertEqual(m._BOOK, p._BOOK)
        self.assertFalse(m.is_other("甲主催", title="冬日公演", names=["甲团"]))

    def test_not_forbidden(self):
        self.says("▸ 拍摄|全场不禁摄", (1, "全场可摄影"))
        self.says("全场不禁摄", (1, "全场可摄影"))
        self.says("本场演出不禁止摄影", (1, "可摄影"))
        self.says("全场禁摄", (0, "禁止摄影"))


class OldPosts(unittest.TestCase):
    """往年宣传博里的写法。"""

    def test_lists_without_a_heading(self):
        text = "某某Idol Live Vol.2\n2026.12.26 13:00\n📍哈尔滨·某某Livehouse\n票价:58元\n\n甲团Alpha|乙团Beta|丙团Gamma|丁团Delta(排名不分前后)"
        self.assertEqual(host(text)[0]["lineup"], ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta"])
        rows = "\n".join(f"🐱{n}@{n}_official " for n in ("甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Echo"))
        self.assertEqual(host(f"某某Idol Live Vol.4\n2026.12.26 13:00\n📍长春·某某Livehouse\n票价:58元\n\n{rows}")[0]["lineup"], ["甲团Alpha", "乙团Beta", "丙团Gamma", "丁团Delta", "戊团Echo"])
        self.assertEqual(find_lineup("出演团体:\n甲团\n乙团\n丙团\nand more...\n\n#偶像 #idol #某某LiveinWinter #アイドル #香港"), ["甲团", "乙团", "丙团"])

    def test_headings_of_the_list(self):
        for head in ("团队阵容:", "🔥女子偶像团体", "出演团体 & 特典:", "所有参演团体:"):
            with self.subTest(head):
                self.assertEqual(find_lineup(f"{head}\n甲团、乙团、丙团"), ["甲团", "乙团", "丙团"])
        self.assertEqual(find_lineup("参演团体:\n@甲团Alpha (莫莫 琉璃)\n@乙团Beta (Eri 可可 千凌)\n@丙团Gamma (橙子 云羽)"), ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        self.assertEqual(split_names("甲团dinner@莫莫_甲团Dinner @琉璃_甲团Dinner\n@乙团"), ["甲团dinner", "乙团"])
        self.assertEqual(find_lineup("🎀 出席阵容:@莫莫Momo_甲团Alpha \n\n甲团Alpha"), [])

    def test_each_day_has_its_own_list(self):
        text = "某某地偶拼盘音乐节\n2026年12月26日-27日 14:00\n地点:昆明某某购物中心二楼舞台\n团队阵容:\n12.26:\n@甲团\n@乙团\n@丙团\n12.27;\n@甲团\n@丁团\n@戊团"
        self.assertEqual(col(host(text), "date", "lineup"), [("2026-12-26", ["甲团", "乙团", "丙团"]), ("2026-12-27", ["甲团", "丁团", "戊团"])])

    def test_each_day_has_its_own_hall(self):
        text = "某某Live in Winter\n日期:2026/12/26、12/27\n场地:26日 發現號 (香港觀塘海濱道86號)\n 27日 東華三院東蒲 (香港新蒲崗七寶街2號)\n演出者:\n甲团\n乙团\n丙团"
        self.assertEqual(col(host(text), "date", "venue"), [("2026-12-26", "發現號 (香港觀塘海濱道86號)"), ("2026-12-27", "東華三院東蒲 (香港新蒲崗七寶街2號)")])

    def test_what_the_days_share(self):
        text = ("某某IDOL FESTIVAL VOL.04~05\n\n【活动时间】\nVOL.04 ~莫莫生诞~\n2026年12月26日(星期六)\nOPEN 12:40 START 13:00\n\nVOL.05\n2026年12月27日(星期日)\nOPEN 11:40 START 12:00\n\n"
                "‼️(可能会出现因演出场地等不可抗力因素进行的时间变更,以现场情况为准)\n\n【 活动地点 】\n西安市新城区太华南路251号 某某CLUB\n\n【参演团队】\n@甲团\n@乙团 (27日出演)\n@丙团\n@丁团\n\n票价:\n12月26日 预售128/现场148\n12月27日 预售108/现场118\n双日联票228")
        self.assertEqual(col(host(text), "date", "open", "venue", "lineup", "status"), [
            ("2026-12-26", "12:40", "西安市新城区太华南路251号 某某CLUB", ["甲团", "丙团", "丁团"], None), ("2026-12-27", "11:40", "西安市新城区太华南路251号 某某CLUB", ["甲团", "乙团", "丙团", "丁团"], None)])

    def test_names_above_the_dates(self):
        text = "近期活动\n\n🩻《某某 IDOL Theatre VOL.7》 HK\n日期:12月26號\n时间:19:15open 19:30 start\n\n🩻《未公開》HK\n日期:12月27號\n\n🩻《某某主催LIVE Vol.2》 HK\n日期:12月28號"
        got = {e["date"]: e["title"] for e in team(text)}
        self.assertEqual((got["2026-12-26"], got["2026-12-28"]), ("某某 IDOL Theatre VOL.7", "某某主催LIVE Vol.2"))
        self.assertNotIn("VOL.7", got.get("2026-12-27", ""))

    def test_names_between_the_date_and_the_hall(self):
        text = "~某团本周末#降临日程#一览~\n\n🗓12月26日\n某某偶像日mini Vol.213\n📍上海市黄浦区新世界城12F 聚一场8号馆\n🕔演出时间:17:00-17:20\n\n🗓12月27日\n关于世界末日の终极幻想\n📍上海市黄浦区新世界城12F 聚一场8号馆\n🕑演出时间:13:40-14:00"
        self.assertEqual(col(team(text), "date", "title"), [("2026-12-26", "某某偶像日mini Vol.213"), ("2026-12-27", "关于世界末日の终极幻想")])

    def test_dates_that_are_no_show(self):
        text = "某某拼盘Live Vol.3\n2026.12.27 14:00\n📍上海·某某Livehouse\n票价:88元\n自2026年8月起将开启系列主题演出,每月一场,最终于2027年1月17日二周年专场迎来终章。"
        self.assertEqual(col(host(text), "date"), ["2026-12-27"])

    def test_times_of_the_perks(self):
        text = "某某现场 Vol.45\n日期:2026.12.27(星期日)\n时间:OPEN 11:10 START 11:20\n地点:某某现场(北京)\n参演嘉宾:甲团、乙团、丙团\n\n平行特典时间段\n甲团 12:10-14:10\n乙团 13:30-15:30\n丙团 15:20-16:30\n\n位置:公区"
        self.assertEqual(col(host(text), "open", "start", "end"), [("11:10", "11:20", None)])

    def test_the_whole_day_and_her_own_stage(self):
        """「活动时间 15:00-21:00」下一行「演出时间 19:00-20:00」：开演、结束听整场的，后面一段是她们自己上台。"""
        for a, b, want in (("15:00-21:00", "19:00-20:00", ("15:00", "21:00")), ("13:30-19:30", "13:30-16:15", ("13:30", "19:30")), ("19:00-20:00", "19:30-21:30", ("19:30", "21:30"))):
            text = f"1/2(六) 珠海某某响律ACG乐队拼盘\n📍 珠海市香洲区某某广场二期外广场\n活动时间 {a}\n演出时间 {b}"
            e = parse_post(text, dt.datetime(2026, 12, 30, 17), own=True)[0]
            self.assertEqual((e["start"], e["end"]), want)

    def test_the_time_of_another_day(self):
        text = "【12月26-27日双日活动公开】\n12/26 某某动漫盛典 甲团Idol 特别舞台\n🌟出演团体:甲团、乙团、丙团\n\n12/27 甲团 Idol Party Vol.6\n\n📍地点:广西南宁市兴宁区 人民剧院\n🕐时间:2026年12月27日 13:30-19:30"
        self.assertEqual({e["date"]: e["start"] for e in host(text)}, {"2026-12-26": None, "2026-12-27": "13:30"})

    def test_halls(self):
        self.assertEqual(find_venue("📍地点:THE BOX 朝外|年轻力中心 A馆 L2层多功能厅\nGUEST:甲团"), "THE BOX 朝外 年轻力中心 A馆 L2层多功能厅")
        self.assertEqual(find_venue("📍演出地址:\n新歌空间(上海市长宁区愚园路1250号3楼)\n育音堂音乐公园(上海市长宁区愚园路1398号B1层)\n🎫票价88"), "新歌空间、育音堂音乐公园")
        self.assertEqual(find_venue("📆12.26\n🗺️Downtown.live 青岛市市北区宁海路18号\n🎫88"), "Downtown.live 青岛市市北区宁海路18号")
        self.assertEqual(find_venue("⏰ 2027.01.24\n📍 TZ HOUSE|中原区岗坡路与华山路交叉口"), "TZ HOUSE 中原区岗坡路与华山路交叉口")
        self.assertEqual(parser.stage_at("聚一场(八号馆)"), ("聚一场8号馆", "上海"))

    def test_prices(self):
        for text, want in (("🎫信息:\n 预55,现65(🔗见🍎)", ["预售票55", "现场票65"]), ("预60￥ 现场70￥", ["预售票60", "现场票70"]), ("早鸟:48\n普票:60\n学生/女性18(23日23:59截止)", ["早鸟票48", "普票60", "学生/女性票18"]),
                           ("预售票/现场票¥98(+1D)", ["预售票98", "现场票98"]), ("【预售】单人¥58 双人¥108 \n【现场】单人¥68 双人¥128", ["预售单人票58", "预售双人票108", "现场单人票68", "现场双人票128"]),
                           ("🎫 午场88 | 晚场98 | 全天168", ["午场票88", "晚场票98", "全天票168"]), ("前売120人民元 / 当日140人民元(各+1D 40人民元)", ["预售票120", "当日票140"]), ("🎫观演无料\n💰全场后特,特典会入场券69元", []),
                           ("早鸟 未雨券 ￥137 / 现场 现世券 ￥157 / 饕餮券 ￥187", ["未雨券137", "现世券157", "饕餮券187"]), ("Cosplay票:¥68\n单人票:¥98", ["Cosplay票68", "单人票98"]), ("■门票:💴120", ["门票120"]),
                           ("票价:¥68/¥88", ["票价68", "票价88"]), ("单人特典券 ¥60 双人特典券 ¥100", []), ("午场13:30 晚场18:00", [])):
            with self.subTest(text):
                self.assertEqual([f"{p['name']}{p['price']}" for p in find_prices(parser.normalize(text))], want)

    def test_one_group_one_row(self):
        """商场里的小公演：整帖就一行「20:00-20:30 甲团」，开演、结束、出演的团都在这一行。"""
        text = "6月18日\n某某偶像日 mini 98\n20:00-20:30 甲团Alpha\n免费入场\n地址:上海市黄浦区南京东路800号第一百货C馆4楼"
        e, = parse_post(text, dt.datetime(2026, 6, 17), keep_schedule=True, own=True)
        self.assertEqual((e["start"], e["end"], e["lineup"]), ("20:00", "20:30", ["甲团Alpha"]))
        self.assertEqual(find_lineup(parser.normalize(text.replace("甲团Alpha", "签售环节")), True), [])
        self.assertEqual(find_times("演出场馆:大麦66 Livehouse\n演出开始时:20:30", True)[1], "20:30")

    def test_the_line_that_carries_the_name(self):
        for text, want in (("【甲团】\n🗓️ 2026.11.14\n📋 某某偶像日 Changsha Vol.25 『小夜生诞祭』\n📍 长沙·红节奏\n歌单:\n00:02 SE", "某某偶像日 Changsha Vol.25 『小夜生诞祭』"),
                           ("【甲团】\n🗓️ 2026.12.20\n📋 【HANA IDOL LIVE Vol.17】~小夜生日SP\n📍 长沙", "HANA IDOL LIVE Vol.17~小夜生日SP"), ("【更新预告..... 】\n拼盘:某某轨迹vol.04\n2026.12.20", "某某轨迹vol.04"),
                           ("【上海ラストライブ】\n◆2026/04/06(日)\n某某Idols主催\n「ULTiMATUM GAME」\n◉場所:上海新歌空間", "ULTiMATUM GAME"), ("✨ Stellar Idol Live 二宣来袭✨\n#星辰漫游计划 Vol.3 in 哈尔滨#\n📅 10月18日", "星辰漫游计划 Vol.3 in 哈尔滨"),
                           ("终宣!!山东某某 only 1.0 震撼来袭\n\n舞台live+地下偶像拼盘\n📆2026.04.06", "山东某某 only 1.0")):
            with self.subTest(want):
                self.assertEqual(find_title(parser.normalize(text)), want)

    def test_times_told_as_a_programme(self):
        for text, want in (("⏰:18:30入场/18:40有奖竞猜/19:00开演/20:30特典会", ("18:30", "19:00")), ("时间表:\n12:45 观众进场\n13:00-13:20 甲团\n13:20-13:40 乙团", ("12:45", "13:00")),
                           ("17:00-17:30 检票入场\n17:30-17:50 甲团\n17:50-18:15 乙团", ("17:00", "17:30")), ("演出时间:2026.12.28 18:20准时开演!(18:00入场)", ("18:00", "18:20")),
                           ("💘開場/開演:11:00/11:30", ("11:00", "11:30")), ("时间:1830 OPEN 1900 START", ("18:30", "19:00")), ("OPEN▶13:45\nSTART▶14:00", ("13:45", "14:00")),
                           ("⏰活动时间:\n2026年12月21日(周一),\n开场18:45\n演出19:00~19:40\nOFF会:20:00~", ("18:45", "19:00"))):
            with self.subTest(text[:12]):
                self.assertEqual(find_times(parser.normalize(text), True), want)

    def test_deadlines_are_not_shows(self):
        ref = dt.date(2026, 12, 10)
        for line in ("想送祝花的请于12月17日23点前私信登记", "将于12月14-15日漫展开启线下售票", "手抽两位入场 2026.12.11晚 19:00后开", "前24小时每人限一张,24小时后不限(12月12号12点)", "【12月26日0点前】未报备者禁止摆放"):
            with self.subTest(line[:10]):
                self.assertEqual([str(d) for _, d in find_event_dates(parser.normalize("演出时间:2026年12月19日 13:00\n" + line), ref)], ["2026-12-19"])

    def test_the_day_they_come_to_the_fair(self):
        text = "🎤#东莞萤火虫# 地下偶像【甲团】出演官宣!\n📍演出时间:2026年12月18日13:30-16:00\n📍演出地点:活动舞台(5.1号馆)\n\n东莞某某EX次元派对\n【日期】2026年12月18日-20日(共3天)\n【时间】每日10:00-17:00\n【地点】广东现代国际展览中心4.1B、5.1号馆"
        self.assertEqual(col(host(text), "date", "start", "title"), [("2026-12-18", "13:30", "东莞某某EX次元派对")])
        text = "女子偶像团体甲团 专场活动\n【某某动漫游戏嘉年华3rd】\n展会时间:2026年12月19日-12月20日\n展会地点:北京·展览馆\n【现场情报】\n出席日期:12月19日\n舞台时间:13:15-13:45(舞台活动区)"
        self.assertEqual({str(d) for _, d in find_event_dates(parser.normalize(text), dt.date(2026, 12, 10))}, {"2026-12-19"})

    def test_two_sessions_in_one_day(self):
        text = "【唐某IDOLFES VOL1.0】\nLive演出信息&Timetable 公布!\n⏰演出时间:\n2026.12.26(周六)|\n上部Open 13:00& Start 15:00\n下部Open 18:40& Start 19:00\n📍演出地址:\n上海市长宁区愚园路1398号B1层(鼎植偶像公园)\n🎫票务信息:\n无料观演!!!"
        self.assertEqual(col(host(text), "date", "open", "start"), [("2026-12-26", "13:00", "15:00"), ("2026-12-26", "18:40", "19:00")])
        text = ("👑【午场】PoP Idol Festival Vol.1 ~ 甲团 Debut Live\n&\n🐹【晚场】PoP Idol Festival Vol.1 ~ 莫莫生诞特别LIVE\n📆2026/12/27(周日)\n📍粤发live(喜邻里商业中心)\n🎫两场通票 128\n\n----------\n\n"
                "👑【午场】PoP Idol Festival Vol.1 ~ 甲团 Debut Live\n⏰OPEN 11:00 / START 11:40\n🎫普通票 68\n【出演嘉宾】\n甲团(!!🆕新团披露!!)\n乙团Beta\n丙团Gamma\n\n----------\n\n"
                "🐹【晚场】PoP Idol Festival Vol.1 ~ 莫莫生诞特别LIVE\n⏰OPEN 16:30 / START 17:00\n🎫普通票 78\n【出演嘉宾】\n丁团Delta\n戊团Epsilon\n己团Zeta")
        got = host(text)
        self.assertEqual(col(got, "open", "start"), [("11:00", "11:40"), ("16:30", "17:00")])
        self.assertEqual([e["lineup"] for e in got], [["甲团", "乙团Beta", "丙团Gamma"], ["丁团Delta", "戊团Epsilon", "己团Zeta"]])
        self.assertIn("Debut", got[0]["title"])
        self.assertIn("莫莫生诞", got[1]["title"])

    def test_two_halls_in_one_night(self):
        text = "2026偶像之夜·跨年公演 正式开票!!\n微博独家售票 · 12.31 · 聚一场双馆接力\n\n📅 聚8会场\n12.31(周四)OPEN 14:15 / START 14:30\n📍 上海 · 聚一场8号馆(黄浦区南京西路新世界城12F)\n\n📅 聚5会场\n12.31(周四)OPEN 17:10 / START 17:25\n📍 上海 · 聚一场5号馆(长宁区长宁路823号又又中心B1)"
        got = host(text)
        self.assertEqual(col(got, "date", "open", "start"), [("2026-12-31", "14:15", "14:30"), ("2026-12-31", "17:10", "17:25")])
        self.assertTrue("8号馆" in got[0]["venue"] and "5号馆" in got[1]["venue"])
        known = {**got[1], "title": "2026偶像之夜 in 上海", "venue": "上海 · 聚一场5号馆(又又中心) (长宁区长宁路823号 又又中心B1)"}
        self.assertTrue(same_event(known, got[1]))  # 早先收过的同一场，场馆名后面多写了商场
        self.assertFalse(same_event(known, got[0]))

    def test_title_place_time_blocks(self):
        text = ("『各种信息整合』IN【2026.12.19-12.20】\n————\n🌻『Oi某壹 IDOL LIVE vol.1.0 in天津』🌻\n🐾地点:梦歌音乐现场(天津市河东区津塘路156号)\n🕓时间:2026.12.19(周六) 13:30开场\n————\n"
                "🌻『E-BLOCK 地下会议 Vol.33』\n🐾地点:天津市南开区 中南道 乒乓PingpongSpace\n🕓时间:2026.12.20(周日) 11:15开场")
        got = host(text)
        self.assertEqual(col(got, "date", "start"), [("2026-12-19", "13:30"), ("2026-12-20", "11:15")])
        self.assertTrue("梦歌" in got[0]["venue"] and "Pingpong" in got[1]["venue"])
        self.assertTrue("Oi某壹" in got[0]["title"] and "E-BLOCK" in got[1]["title"])

    def test_one_list_for_both_days(self):
        text = ("⚡CAUTION⚡\n@某某_Official 主办!\n\n「感電注意 IDOL LIVE Vol.01 & 莫莫生日SP」\n\n📅活动时间:2026年12月19日\n11:30 Open 12:00 Start\n\n📍活动地点:ThreeLive武汉店\n\n「感電注意 IDOL LIVE Vol.02」\n\n📅活动时间:2026年12月20日\n11:30 Open 12:00 Start\n\n📍活动地点:ThreeLive武汉店\n\n"
                "🎫票价:\n12.19 DAY1 88\n12.20 DAY2 78\n两日票 148\n\n出演团体:\n@甲团Alpha\n@乙团Beta\n@丙团Gamma\n@丁团Delta\n(排序不分先后)\n\n🔍购买方式:秀动")
        got = host(text)
        self.assertEqual([e["date"] for e in got], ["2026-12-19", "2026-12-20"])
        self.assertEqual([len(e["lineup"]) for e in got], [4, 4])
        self.assertEqual([e["prices"][0]["price"] for e in got], [88, 78])

    def test_names_with_a_colon(self):
        text = parser.normalize("12:20-12:40 甲团Alpha\n12:40-13:00 共鸣Re:Sonate\n13:00-13:20 乙团Beta")
        self.assertEqual([n for _, n in find_rows(text)], ["甲团Alpha", "共鸣Re:Sonate", "乙团Beta"])
        self.assertIn("共鸣Re:Sonate", find_lineup("时间表\n" + text, True))

    def test_words_that_are_not_names(self):
        for text in ("出演团体火热招募中:只要你是地下偶像,不论个人与团体,不论自营团与公司团,都可以报名", "出演团体:\n第一弹发表~\n敬请期待"):
            with self.subTest(text[:8]):
                self.assertEqual(find_lineup(parser.normalize(text), True), [])
        self.assertEqual(find_lineup(parser.normalize("出演团体:\n(括号内数字为参演Day1)\n甲团Alpha(3)\n乙团Beta(2)\n丙团Gamma(3)"), True), ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        self.assertEqual(find_lineup(parser.normalize("参演团体:\n@甲团Alpha\nPink Lady (@莫莫 @琉璃)\n@乙团Beta"), True), ["甲团Alpha", "Pink Lady", "乙团Beta"])

    def test_titles_from_past_years(self):
        for text, want in (("『【ECHO FES 2026】「某某2026周年庆典」』\n📅12.19", "ECHO FES 2026 “某某2026周年庆典”"), ("某某日K.F.C×猫某 【 Guangzhou 】\n📍Mao livehouse 太古仓店\n🕐Open 11:50\n2026/12/19", "某某日K.F.C×猫某 Guangzhou"),
                           ("IDOL UNITY\n偶像联合VOL.32\n📅2026.12.28", "IDOL UNITY 偶像联合VOL.32"), ("【⌚️12/18-12/20⌚️】\n👑IDOL KINGDOM TAIPEI 👑\n🏠会場 台北", "IDOL KINGDOM TAIPEI"),
                           ("-甲团-首次策划\n暨\n“你不在的世界”主题sp(生日) by@莫莫\n2026年12月19日", "“你不在的世界”主题sp"), ("#2026年某某二次元跨年晚会#\n一年一度,某某再次相约与你一起跨年!\n2026.12.31 21:00", "2026年某某二次元跨年晚会"),
                           ("24.11.23 Have A Mio Day 2024莫莫生日特别演出\n出演团体已确认", "Have A Mio Day 2024莫莫生日特别演出"), ("★【演出+OFF会情报】★\nSweet 521 某某偶像日特别企划\n12.21", "Sweet 521 某某偶像日特别企划"),
                           ("某某 Idol Festival vol.24 (3/1)\n2027.3.1", "某某 Idol Festival vol.24")):
            with self.subTest(want):
                self.assertEqual(find_title(parser.normalize(text)), want)

    def test_a_year_on_its_own_line(self):
        text = "行程\n12.26 济南\n2027:\n1.30 青岛\n2.6 济南"
        self.assertEqual([x[:2] for x in trips(text, dt.date(2026, 12, 20))], [("2026-12-26", "济南"), ("2027-01-30", "青岛"), ("2027-02-06", "济南")])

    def test_a_free_show_with_front_seats(self):
        e = host("某某 iDOL TiME VOL.3\n⏰2026.12.27\nOPEN 14:00 START 14:30\n📍太原 THE BOO\n🎫无料入场\n前区入场券:80")[0]
        self.assertIn("免费", e["tags"])

    def test_own_one_man_in_a_weekly_plan(self):
        text = "🎐本周安排\n\n12.22 「隙THE RIFT」甲团 1st ONEMAN暨莫莫生诞SP\n📍Mask Stage(朝阳区霄云路35号东信商业广场一层)\n🎤舞台衣装:公式衣装5.0\n🕐演出时间:17:45-19:45\n📷终特:20:00-END"
        e = feasts(text, dt.date(2026, 12, 18), "甲团")[0]
        self.assertEqual((e["date"], e["city"], e["venue"], e["start"], e["end"]), ("2026-12-22", "北京", "Mask Stage", "17:45", "19:45"))

    def test_the_same_group_twice_in_one_table(self):
        """「FiNA夢三周年sp」是同一个团的第二段；没有同名的团、说的是一个人生日的，照旧留着。"""
        table = "17:00-17:15 FiNA夢@-FiNA夢-\n17:15-17:30 1UP\n17:30-17:45 Vitaleet\n17:45-18:05 冬未Fuyumi生日sp@冬未Fuyumi_眩晕症Megrims\n18:05-18:35 FiNA夢三周年sp@-FiNA夢-\n18:35-18:50 色撞Colorflict\n18:50-19:05 1UP一周年SP\n19:05-19:20 Vitaleet三周年sp"
        e = host(f"某某抵达日2.0\n2026.12.27 杭州\n地点:某某LIVEHALL\n12:00进场 12:15开演\n{table}")[0]
        self.assertEqual(e["lineup"], ["FiNA夢", "1UP", "Vitaleet", "冬未Fuyumi", "色撞Colorflict"])
        self.assertEqual(split_names("甲团Alpha\n乙团Beta三周年sp\n小藻生日SP\n甲团Alpha生日sp"), ["甲团Alpha", "乙团Beta三周年sp", "小藻生日SP"])
        self.assertEqual(split_names("甲团Alpha三周年sp\n乙团Beta\n甲团Alpha"), ["乙团Beta", "甲团Alpha"])  # 第二段写在前面也一样

    def test_two_halves_are_two_shows(self):
        """「1月17日(午场)」「1月17日(晚场)」各发一条，钟点都还没说：是两场；一边没写、一边写「晚间」一边写「晚场」的是一场。"""
        read = lambda half, more="": parse_post(f"【霜降之夜】\n日期:2027年1月17日{half}\n地点:广州MAO Livehouse\n预售票:58元\n{more}", dt.datetime(2026, 12, 25, 12))[0]
        for a, b, same in ((("(午场)",), ("(晚场)",), False), (("(午场)", "START 13:00"), ("(晚场)",), False), (("(午场)",), ("",), True), (("(晚场)",), (" 晚间",), True), (("(晚场)",), ("", "START 19:00"), True), (("(下午场)",), ("(午场)",), True)):
            self.assertEqual((same_event(read(*a), read(*b)), same_event(read(*b), read(*a))), (same, same), (a, b))

    def test_which_half_of_the_day(self):
        """「2027年1月17日(午场)in上海」「2027年1月5日 晚间」：是哪一场放进时段那一格。通篇午场、晚场都有的，不猜。"""
        text = "🤡琦琦kiki生诞Special Bandset Misology Oneman Live🤡\n📍2027年1月17日%sin上海·MAO Livehouse"
        for said, want in (("（午场）", "午场"), ("(晚场)", "晚场"), ("（周日）（晚间）", "晚间"), ("（周日）", None), ("（午饭后）", None), ("", None), ("（午场）\n晚场是别家的\n", None)):
            e = parse_post(text % said, dt.datetime(2026, 12, 28, 12, 0), own=True)[0]
            self.assertEqual((e["date"], e["day"]), ("2027-01-17", want), said)

    def test_tickets_by_points(self):
        """「持有20积分起,入场费用18元/人」：几档都读准了才放进票价，读不准就只留怎么入场那句话。"""
        text = "【毕业限定OFF会】\n2027年1月5日 晚间\n（具体时间地点将另行告知）\n\n凭积分卡报名参加OFF会：\n持有30积分起，免费入场并赠送五寸团切拍立得1张\n持有20积分起，入场费用18元/人\n持有10积分起，入场费用38元/人\n不足10积分的，入场费用58元/人\n\n入场券购买：http://t.cn/AXQkJ9eu"
        read = lambda t: [(e["title"], e["day"], e["city"], e["venue"], e["start"], [(p["name"], p["price"]) for p in e["prices"]], e["ticket_hint"], e["tags"]) for e in parse_post(t, dt.datetime(2026, 12, 24, 20, 40), own=True)]
        self.assertEqual(read(text), [("毕业限定OFF会", "晚间", None, None, None, [("20积分起", 18), ("10积分起", 38), ("不足10积分", 58)], "凭积分卡报名，30积分起免费", [])])
        self.assertEqual(read(text.replace("38元/人", "看情况"))[0][5:7], ([], "凭积分卡报名，30积分起免费"))
        for other in ("普通票2000积分兑换", "会员积分规则：入场一次积10积分", "持有20积分可换拍立得"):
            self.assertEqual(parser.by_points(other), ([], None))

    def test_a_stage_inside_a_fair(self):
        """「互动舞台」是漫展里的舞台，写进场地；漫展开三天、没写哪天有地偶的不收；漫展几点开门不是几点开演。"""
        text = "👀所有目光看向【互动舞台】！虫娘约你在漫展看节目——\n\n揪3位幸运儿获得【40th 广州萤火虫漫展门票×1张】！\n✨更多节目·氛围满分\n地下偶像元气唱跳、舞台主持人高能控场！\n\n萤火虫动漫游戏嘉年华 广州站 40th\n【漫展日期】%s\n【漫展时间】每日09:00-17:00（16:00停止检票入场）\n【漫展地点】广州琶洲·保利世贸博览馆1-6号馆\n预售票:60元"
        read = lambda t: [(e["date"], e["title"], e["venue"], e["open"], e["start"], e["end"]) for e in host(t, dt.datetime(2026, 12, 24, 20, 40))]
        self.assertEqual(read(text % "2027年1月1日-3日（共3天）"), [])
        self.assertEqual(read(text % "2027年1月1日"), [("2027-01-01", "萤火虫动漫游戏嘉年华 广州站 40th", "广州琶洲·保利世贸博览馆1-6号馆 互动舞台", None, None, None)])
        fair = "甲乙动漫展\n日期:2027年1月1日\n%s\n地点:某某会展中心\n预售票:60元\n地下偶像演出"
        self.assertEqual([read(fair % t)[0][4:] for t in ("时间:10:00-17:00", "漫展时间:09:00-17:00", "演出时间:10:00-17:00", "时间:14:00-16:00")], [(None, None), (None, None), ("10:00", "17:00"), ("14:00", "16:00")])
        two = "♡长沙也有偶像拼盘Live!♡\n【参演团队】\n@甲团Alpha\n@乙团Beta\n@丙团Gamma\n \n🌟第56届萌卡动漫展🌟\n时间:2027.1.1-1.2\n地点:长沙红星国际会展中心"
        self.assertEqual([(e["date"], len(e["lineup"])) for e in host(two, dt.datetime(2026, 12, 23, 23, 0))], [("2027-01-01", 3), ("2027-01-02", 3)])  # 写了是哪几个团的照收
        self.assertEqual(read("某某动漫展\n1月2日 14:00 主舞台 甲团地偶专场\n📍长沙红星国际会展中心"), [("2027-01-02", "某某动漫展", "长沙红星国际会展中心 主舞台", None, "14:00", None)])
        self.assertEqual(len(host("某某偶像嘉年华\n2027年1月1日-2日\n地点:广州某某会展中心\n预售票:60元", dt.datetime(2026, 12, 24, 20, 40))), 2)  # 地偶自己的两天，不是漫展

    def test_only_on_air(self):
        """「地点:B站直播间」是在网上看的，不收；真有场地、顺带说直播间同步的，照收。"""
        read = lambda v: [(e["city"], e["venue"]) for e in parse_post(f"【霜降之夜 Vol.3】\n日期:2027年1月17日\n地点:{v}\nSTART 13:30\n预售票:58元\n参演团体:\n甲团Alpha\n乙团Beta", dt.datetime(2026, 12, 25, 12))]
        for v in ("B站直播间", "线上", "线上(B站直播间)", "哔哩哔哩直播间123456"):
            self.assertEqual(read(v), [], v)
        for v in ("广州MAO Livehouse(B站直播间同步直播)", "广州MAO Livehouse / B站直播间同步", "线上+线下 广州MAO Livehouse", "广州某某直播间live house"):
            self.assertEqual(read(v), [("广州", v)], v)
        self.assertEqual(read("某某直播间剧场"), [(None, "某某直播间剧场")])

    def test_points_are_not_a_group(self):
        """阵容下面紧跟着的「持积分卡入场」「积分 1.5 倍」不是团名。"""
        for more in ("积分 1.5 倍", "持积分卡入场", "凭积分卡入场可兑换小礼物", "积分兑换周边"):
            self.assertEqual(find_lineup(f"参演团体:\n甲团Alpha\n乙团Beta\n丙团Gamma\n{more}"), ["甲团Alpha", "乙团Beta", "丙团Gamma"], more)

    def test_which_day_of_the_fair(self):
        """漫展开三天，写明了哪天有地偶的就只收那天，旁边的名字当阵容；团体说去两天的漫展、没说哪天的先不收，说了两天都在的照收。"""
        head, at = "第56届萌卡动漫展\n时间:2027.1.1-1.3\n地点:长沙红星国际会展中心\n预售票:60元\n", dt.datetime(2026, 12, 24, 20, 40)
        read = lambda t: [(e["date"][5:], e["lineup"], e["start"]) for e in host(t, at)]
        for more, want in (("1.1 参演团体:甲团Alpha、乙团Beta\n1.2 参演团体:丙团Gamma、丁团Delta", [("01-01", ["甲团Alpha", "乙团Beta"], None), ("01-02", ["丙团Gamma", "丁团Delta"], None)]), ("1.2 地下偶像:丙团Gamma、丁团Delta", [("01-02", ["丙团Gamma", "丁团Delta"], None)]),
                           ("1月2日 地下偶像拼盘", [("01-02", [], None)]), ("【1月1日】\n声优签售\n【1月2日】\n地下偶像舞台\n【1月3日】\nCOS大赛\n\n#地下偶像#", [("01-02", [], None)]), ("1月2日 13:00-15:00 地下偶像拼盘", [("01-02", [], "13:00")]), ("地下偶像元气唱跳", []), ("周六下午 地下偶像拼盘", [])):
            self.assertEqual(read(head + more), want, more)
        trip = "某某团2027的第一次见面✨\n和我们前往中原大地 逛郑州平行线动漫展\n📆2027.1.2-1.3 📍郑州·中原国际会展中心\n🎫B站 💰75 早鸟39 现场88\n%s"
        go = lambda more: [(e["date"], e["title"]) for e in parse_post(trip % more, at, own=True)]
        self.assertEqual((go("*我团演出时间待定"), go("我们两天都在!")), ([], [("2027-01-02", "郑州平行线动漫展"), ("2027-01-03", "郑州平行线动漫展")]))

    def test_one_day_told_in_a_sentence(self):
        text = "12.31来跟莫莫一起跨年吧,又要穿打歌服了好开心\n\n📍演出地点:新世界12楼 聚一场8号馆\n⏰演出时间:14:30-14:45\n🖊️特典时间:15:00-17:00\n👗服装:打歌服"
        self.assertEqual([x[:2] for x in trips(text, dt.date(2026, 12, 28))], [("2026-12-31", "上海")])
        self.assertEqual(trips(text.replace("12.31来", "12.31直播,来"), dt.date(2026, 12, 28)), [])


class BillNames(unittest.TestCase):
    """行程、预告里写的演出名：只留名字，同一个名字的几种写法认得出。"""
    def test_only_the_name_is_kept(self):
        for line, want in (("活动:The Asphalt World Vol.3", "The Asphalt World Vol.3"), ("武汉,電気安全検査協定Vol.03,in Beach No.11.", "電気安全検査協定Vol.03"), ("in 世界树 YGG IDOL Fes", "YGG IDOL Fes"), ("YGG IDOL Fes -12.24场-", "YGG IDOL Fes"),
                           ("Akatsuki Idol Party Vol.31 ~ 聖夜に咲く花 ~ - 南宁市青秀区中山路万象汇候朋现场", "Akatsuki Idol Party Vol.31 ~ 聖夜に咲く花"), ("<VOLT FES 3.0V>长沙 达丰空间(保利店)& RIFF LIVE", "VOLT FES 3.0V"),
                           ("「Stay Gold」可游米 idol Live Vol.53指名票票序来喽", "Stay Gold idol Live Vol.53"), ("广州 BLAZE WAVE Vol.3 MAO中大二号馆", "BLAZE WAVE Vol.3"), ("广州 MAO 太古仓 波浪线文化年会", "波浪线文化年会"), ("上海 甲团 One Man Live 聚一场5号馆", "甲团 One Man Live"),
                           ("【7.in】XIAMEN Vol.10.0", "7.in XIAMEN Vol.10.0"), ("福州音企only", "福州音企only")):
            self.assertEqual(parser.billed(line), (want, True), line)

    def test_same_name_other_digits(self):
        """「Vol.02」和「Vol.2」是一回事，「Vol.2」和「Vol.21」不是；她只写了系列名、没写副标题的也对得上。"""
        self.assertTrue(parser.named_in("某某Fes Vol.02", "【某某Fes Vol.2】岁末")); self.assertFalse(parser.named_in("某某Fes Vol.2", "某某Fes Vol.21")); self.assertFalse(parser.named_in("", "某某Fes"))
        self.assertTrue(parser.is_the_one("天津 MOMENTIA FES Vol.02 梦歌音乐现场", "MOMENTIA FES Vol.2")); self.assertFalse(parser.is_the_one("天津 MOMENTIA FES Vol.2", "MOMENTIA FES Vol.21"))
        self.assertTrue(parser.is_the_one("Nemuless IDOL World 初日", "Nemuless IDOL World"))
        there = lambda what: parser.is_the_place(what, "福州某龙广场1层中庭舞台")
        self.assertEqual([there(x) for x in (". 福州 某龙中庭\n\n历史行程", "福州 某龙广场", "福州 某龙", "福州 万某中庭", "中庭舞台")], [True, True, False, False, False])
        self.assertEqual(parser.one_bill([parser.billed("天津 星映津湾 Vol.02"), parser.billed("天津 星映津湾 Vol.2")])[1], 2)

    def test_a_sentence_is_not_a_name(self):
        """「…的拼盘中包含某某的生日SP!请大家一起期待」「某某生日SP歌单&特典规则」：名字只到「生日SP」。"""
        read = lambda t, me="信号灯Joyful": [(e["title"], e["city"], e["venue"]) for e in feasts(t, dt.date(2026, 12, 25), me)]
        self.assertEqual(read("12月27日在红节奏LIVEHOUSE的拼盘中包含兜兜的生日SP!请大家一起期待吧——"), [("信号灯Joyful 兜兜的生日SP", "长沙", None)])
        self.assertEqual(read("🦷12.26 < 我的牙齿 >某某生日SP歌单&特典活动&特典规则🦷", "甲团"), [("甲团 某某生日SP", None, None)])
        self.assertEqual(read("12月27日 Luminous Idol Live 36.0~圣诞SP🎄Nero毕业SP🩵指名票票序来喽~", "甲团")[0][0], "Luminous Idol Live 36.0~圣诞SP Nero毕业SP")

    def test_a_hall_written_with_spaces(self):
        """「SD Livehouse(南馆) 某某生日SP」：场馆名中间有空格，也不留在演出名里。"""
        for row, hall in (("广州 SD Livehouse(南馆) 弱弱生日SP", "SD Livehouse 南馆"), ("弱弱生日SP 广州 MAO Livehouse", "MAO Livehouse"), ("广州·MAO LIVE HOUSE中大二号馆 弱弱生日SP", "MAO LIVE HOUSE中大二号馆"), ("广州 MAO 弱弱生日SP", "MAO Livehouse")):
            self.assertEqual([(e["title"], e["city"], e["venue"]) for e in feasts(f"近期行程\n1.7 {row}", dt.date(2026, 12, 29), "甲团")], [("甲团 弱弱生日SP", "广州", hall)], row)


class AutumnPosts(unittest.TestCase):
    """秋天的旧帖里挑出来的写法。"""

    def read(self, text, at=dt.datetime(2026, 11, 20, 12)):
        return parse_post(text, at, own=True, keep_schedule=True)

    def test_marks_behind_the_name(self):
        """团名后面的地区、限定、初披露、寿星；写了两遍的名字。"""
        for raw, want in (("@甲团Alpha (广)", "甲团Alpha"), ("@乙团_official (渝·限定回归)", "乙团"), ("@丙团Gamma_ (广·初披露)", "丙团Gamma"), ("@丁团Delta_Official (长沙)✨初披露", "丁团Delta"),
                          ("戊团(限定组合)", "戊团"), ("己团Zeta(莫莫🎂)", "己团Zeta"), ("庚辛社庚辛社", "庚辛社"), ("Lunar(2nd)", "Lunar(2nd)"), ("DokiDoki", "DokiDoki")):
            self.assertEqual(split_names(raw), [want], raw)

    def test_the_second_half_starts_from_one_again(self):
        """上半场最后一个是谁的生日SP，空一行「下半场:」重新从 1 编号。"""
        up, low = ["甲甲Alpha", "乙乙Beta", "丙丙Gamma", "丁丁Delta"], ["戊戊Eta", "己己Zeta", "庚庚Iota"]
        text = "某某之夜 Vol.9\n📅日期:2026.08.22(周六)\n⌛️入场时间 10:45\n⌛️开始时间11:00\n🎪地点:某某live house\n\n嘉宾名单(排名不分先后)\n上半场:\n" + "".join(f"{i}.{n}@{n} \n" for i, n in enumerate(up, 1)) + "5.【某某】莫莫生日SP@莫莫_zz \n\n下半场:\n" + "".join(f"{i}.{n}@{n} \n" for i, n in enumerate(low, 1)) + "\n🎭观演Free"
        self.assertEqual(self.read(text, dt.datetime(2026, 8, 18, 18))[0]["lineup"], up + low)

    def test_people_of_the_special_stage(self):
        """「SP环节特邀嘉宾」下面 @ 的是几位个人；「普通票 无料」也是一种票。"""
        text = "💙【8/08(六)】💙\n💫莫莫2026生誕祭🍾\n⏰OPEN 11:30/START 12:00\n🏟 MAO Livehouse(永庆坊)\n🎫TICKET\n【SVIP】¥598\n【普通票】无料(需购买0.1价格无料票)\n参演嘉宾💫\n@甲甲Alpha_official \n@乙乙Beta_Official \n@丙丙Gamma \nSP环节特邀嘉宾🍾🍾\n@小满Mio-丁丁 \n@小雨在睡觉 "
        e = self.read(text, dt.datetime(2026, 8, 2, 20))[0]
        self.assertEqual((e["lineup"], [(p["name"], p["price"]) for p in e["prices"]]), (["甲甲Alpha", "乙乙Beta", "丙丙Gamma"], [("SVIP票", 598), ("普通票", 0)]))

    def test_a_line_of_garlands_is_nobody(self):
        """阵容上下用「*･゜ﾟ･*:.｡..｡.:*･」这样的花边隔开：花边不是团名，场名两头的小图标去掉。"""
        lace = "*･゜ﾟ･*:.｡..｡.:*･'･*:.｡. .｡.:*･゜ﾟ･*"
        e = self.read(f"『🧧某某 FES 2026 🧧』\n\n⏰2026.12.5 20:40\n🗺️地点:某某艺术空间(mini厅)成都市武侯区某某路8号\n\n🎁本场活动🎡无料观演!!!\n{lace}\n各个团队摊位及活动以团队官方通知📢为准\n🎆参与团队:\nAlpha/Bravo/±Zero/甲甲青隙/丙丙Eos\n{lace}\n‼️本场活动禁止摄影摄像‼️")[0]
        self.assertEqual((e["title"], e["lineup"], e["start"]), ("某某 FES 2026", ["Alpha", "Bravo", "±Zero", "甲甲青隙", "丙丙Eos"], "20:40"))

    def test_when_she_is_on_is_not_when_it_starts(self):
        """「演出时间:13:10-13:30」下面写着穿什么、谁来：是她们几点上台，不是几点开演。"""
        text = "【某某Fes Vol.3】\n日期:12月19日\n地点:上海 某某LIVEHOUSE\n演出时间:13:10-13:30\n"
        self.assertEqual([e["start"] for e in self.read(text + "特典时间:16:30-18:00\n演出服装:运动服\n本场全员出席")], [None])

    def test_prices_with_a_count_or_cash(self):
        for line, want in (("普通票9.9(秀动\n摄影票9.9(限10", [("普通票", 9.9)]), ("票务 单人预售50.88 双人预售88 三人预售128 单人现场60.88(秀动)", [("单人预售票", 50.88), ("双人预售票", 88), ("三人预售票", 128), ("单人现场票", 60.88)]), ("普通票 1.31(周六)", []), ("【VIP票】30张 ￥258\n【普通票】100张 ￥98", [("VIP票", 258), ("普通票", 98)]), ("早鸟票:58\nVIP现金128", [("早鸟票", 58), ("VIP票", 128)])):
            self.assertEqual([(p["name"], p["price"]) for p in find_prices(normalize(line))], want, line)

    def test_on_the_shelf_means_on_sale(self):
        """「早鸟票将在25日14时上架」「票务:2026/09/28 18:30上架」是开票；「电切上架」不是。"""
        at = dt.datetime(2026, 9, 24, 12)
        for line, want in (("双端早鸟票将在25日14时上架", "2026-09-25T14:00"), ("🎟️票务:2026/09/28 18:30上架", "2026-09-28T18:30"), ("票后电切28日18:30上架", None)):
            self.assertEqual(find_sale_time(normalize(line), at), want, line)

    def test_halls_with_marks_and_accounts(self):
        for line, want in (("地点:ℹ️ 广州· 某某 Livehouse(二号馆)", "广州· 某某 Livehouse(二号馆)"), ("地点:@VOX武汉 武汉VOXLIVEHOUSE", "武汉VOXLIVEHOUSE"), ("地点:📍 地址:上海市某某路2-68号新世界城12F", "上海市某某路2-68号新世界城12F")):
            self.assertEqual(find_venue(normalize(line)), want, line)

    def test_names_with_a_remark(self):
        for raw, want in (("莫莫momo_休息中", "莫莫momo"), ("甲团(本场不参与特典)", "甲团")):
            self.assertEqual(clean_group(raw), want)
        self.assertEqual(split_names("X://ALPHA / 乙团 / 丙团"), ["X://ALPHA", "乙团", "丙团"]); self.assertEqual(split_names("DJ kumo/乙团/丙团"), ["乙团", "丙团"])
        self.assertEqual(split_names("LIVE偶像GUEST:甲团/乙团/丙团"), ["甲团", "乙团", "丙团"])
        self.assertEqual(split_names("甲团|乙团|丙团@莫莫_丙团 @琉璃_丙团|丁团"), ["甲团", "乙团", "丙团", "丁团"])

    def test_titles_with_more_than_the_name(self):
        for raw, want in (("12.26绍兴 某某LIVE1.0", "某某LIVE1.0"), ("甲团live情报", "甲团live"), ("❤️莫莫 · 2026生诞专场❤️", "莫莫 · 2026生诞专场")):
            self.assertEqual(clean_title(raw), want)

    def test_free_in_other_words(self):
        for line, want in (("🎫:无料", True), ("观演Free", True), ("VIP🎫:98\n普通🎫:🆓免费", True), ("普通票:免费+一杯饮料60", False)):
            self.assertEqual(is_free(normalize(line)), want, line)

    def test_moved_to_another_place_still_goes_on(self):
        """「演出地址变更通知」「由于不可抗力…地点变更为…」：换了地方，照常演。"""
        self.assertIsNone(find_status("演出地址变更通知\n由于不可抗力,原定11月28日的演出地点变更至某某广场")); self.assertEqual(find_status("演出时间变更通知"), "postponed")

    def test_one_place_for_both_days(self):
        """两天同一场，「地点」空一行单独写在最后：两天都在那儿。"""
        text = "【某某Fes Vol.3】\n\n11月21日\n开演 13:00\n阵容:甲团/乙团/丙团\n\n11月22日\n开演 14:00\n阵容:丁团/戊团/己团\n\n🏠地点:成都市某某路4号仓【某某剧场】"
        self.assertEqual([(e["date"], e["venue"]) for e in self.read(text)], [("2026-11-21", "成都市某某路4号仓【某某剧场】"), ("2026-11-22", "成都市某某路4号仓【某某剧场】")])

    def test_when_the_tickets_or_goods_go_on_sale(self):
        """「01/20(二) 20:00秀动上架」「开启时间:6月15日 20:00起」：不是演出那天。"""
        text = "✨【12/19(六)】✨\n「某某之约」莫莫2026生诞祭\n🕛OPEN 12:30 / START 13:00\n📍Mao Livehouse(永庆坊店)\n🎫普票75\n%s\n参演嘉宾\n@甲团_official\n@乙团_official\n@丙团_official"
        for line in ("🎫11/24(二) 20:00秀动上架 🔗见评论区", "掉落物品\n开启时间:11月25日 20:00起"):
            self.assertEqual([(e["date"], e["start"]) for e in self.read(text % line)], [("2026-12-19", "13:00")], line)

    def test_two_shows_on_one_day(self):
        """「午场|「某某」 v3」「晚场|…」：两场，午场的名单、票价不带到晚场；晚场无料。"""
        text = "「某某之花」 v3 ✖️ 「猫 倒影」琉璃生诞&毕业SP\n📅2026.12.19(六)\n📍某某俱乐部:北京市朝阳区某某街39号地下一层\n\n午场|「某某之花」 v3\n🕐OPEN 11:10\n🎤START 11:20\n🎫预售¥88|现场¥98\n🌺出演阵容\n@甲团_Official |@乙团_Official |@丙团_Official\n\n晚场|「猫 倒影」琉璃生诞&毕业SP\n🕐OPEN 15:40\n🎤START 15:50\n🎁无料入场"
        self.assertEqual([(e["title"], e["start"], e["lineup"], len(e["prices"])) for e in self.read(text)], [("某某之花 v3", "11:20", ["甲团", "乙团", "丙团"], 2), ("「猫 倒影」琉璃生诞&毕业SP", "15:50", [], 0)])

    def test_the_name_above_each_date(self):
        """三段里后两段是「活动:「某某 Vol.2」」「日期:…」，头一段另一种排法：名字跟着自己下面的日子；「门票:无料入场」不借别段的票价。"""
        text = "某某二周年OM情报公开!\n\n日期:2026年12月19日(六)\n时间:OPEN15:30 START 15:40\n地点:MAOLivehouse(某某店)\n门票:\nSVIP票 ¥328\nVIP票 ¥128\n\n---------------\n\n活动:「Idol Live Vol.19」\n日期:2026年12月12日(六)\n时间:OPEN 10:40 START 11:00\n地点:某某SPACE\n门票:酒水畅饮¥58\n参演嘉宾:\n@甲团\n@乙团\n@丙团\n\n---------------\n\n活动:「Idol Live Vol.20」\n日期:2026年12月19日(六)\n时间:OPEN 13:40 START 14:00\n地点:MAOLivehouse(某某店)\n门票:无料入场"
        self.assertEqual({(e["date"], e["start"]): (e["title"], len(e["prices"])) for e in self.read(text) if "Vol" in e["title"]}, {("2026-12-12", "11:00"): ("Idol Live Vol.19", 1), ("2026-12-19", "14:00"): ("Idol Live Vol.20", 0)})

    def test_each_day_from_when_to_when(self):
        """「入场:13:45」「Day1:14:00-17:30」：几点开演；「正式开催!」不是场名。"""
        text = "甲社 x 乙社 联合主办Live\n某某偶像日 Vol.2正式开催!\n\n日期:2026.12.19/20\n入场:13:45\nDay1:14:00-17:30\nDay2:14:30-16:00\n\n地点:武昌区某某路1号\n\n参演团体:\n@甲团_official\n@乙团_official\n@丙团_official"
        self.assertEqual([(e["date"], e["title"], e["open"], e["start"]) for e in self.read(text)], [("2026-12-19", "某某偶像日 Vol.2", "13:45", "14:00"), ("2026-12-20", "某某偶像日 Vol.2", "13:45", "14:30")])

    def test_one_number_for_each_day(self):
        """开头「某某 Vol.04」「某某 Vol.05」各占一行，下面两天，「🗺演出场地🗺」只写了一处。"""
        text = "甲社与乙社 idol live Vol.04\n甲社与乙社 idol live Vol.05\n\n🗓12月19日(六)\n⏰OPEN 11:00\n@甲团_Official\n@乙团_Official\n@明天见Dela\n\n🗓12月20日(日)\n⏰OPEN 11:15\n@丙团_Official\n@丁团_Official\n@戊团_Official\n\n🗺演出场地🗺\n沈阳市沈河区某某街 某某剧场Livehouse"
        out = self.read(text)
        self.assertEqual([(e["date"], e["title"]) for e in out], [("2026-12-19", "甲社与乙社 idol live Vol.04"), ("2026-12-20", "甲社与乙社 idol live Vol.05")]); self.assertIn("明天见Dela", out[0]["lineup"]); self.assertEqual(len({e["venue"] for e in out}), 1)

    def test_who_is_not_a_group(self):
        for raw, want in (("@甲团_Official (🎂SP)", ["甲团"]), ("@月团tsuki_7月26日月诞备战版", ["月团tsuki"]), ("甲团/乙团/丙团/@莫莫_甲团 生日SP", ["甲团", "乙团", "丙团"]), ("@甲团/@明天见Dela/@丙团", ["甲团", "明天见Dela", "丙团"])):
            self.assertEqual(split_names(raw), want, raw)

    def test_names_of_shows(self):
        for raw, want in (("某某日 Vol.2正式开催!", "某某日 Vol.2"), ("「某某计划」vol.2", "某某计划 vol.2"), ("某某企划|某某大典 杭州启幕", "某某企划|某某大典 杭州")):
            self.assertEqual(clean_title(raw), want, raw)

    def test_a_discount_and_a_folded_address(self):
        text = "【某某Fes Vol.3】\n日期:12月19日\n开演 13:00\n普通50|现场70|女性优惠25\n地址:浙江省 杭州市 钱塘区 某某路134号\n 某某街区负一楼B1-05\n Beach Bar\n阵容:甲团/乙团/丙团"
        e = self.read(text)[0]
        self.assertIn(("女性票", 25), [(p["name"], p["price"]) for p in e["prices"]]); self.assertTrue(e["venue"].startswith("某某街区负一楼B1-05 Beach Bar("), e["venue"])

    def test_see_the_comments_for_the_place(self):
        """「📌 具体地点及详情请看评论」不是场地；「某某乡(具体地址下单后客服发送)」只留地方名。"""
        text = "「某某 Vol.8」\n📆 12月27日(日)\n🪩 OPEN:11:00|START:11:10\n\n🎤 出席团体\n甲团|乙团|丙团|丁团\n\n🎫 TICKET:无料入场\n\n%s"
        for line, want in (("📌 具体详情请看评论", None), ("📌 具体地点及详情请看评论", None), ("地点:某某剧场", "某某剧场")):
            self.assertEqual([(e["date"], e["venue"]) for e in self.read(text % line)], [("2026-12-27", want)], line)
        self.assertEqual(parser.clean_venue("某某乡(具体地址下单后vd客服发送)"), "某某乡")

    def test_when_the_door_sale_opens(self):
        """「售票 今晚19.00开启」；「票价:」下面的「销售时间:12月24日 20:00 - …」。"""
        at = dt.datetime(2026, 12, 24, 12)
        for text, want in (("🎫售票 今晚19.00开启", "2026-12-24T19:00"), ("活动票价:\n甲组礼包:368元\n权益:优先入场\n销售时间:12月24日 20:00 - 12月26日 20:00", "2026-12-24T20:00"), ("周边\n销售时间:12月24日 20:00", None)):
            self.assertEqual(parser.find_sale_time(text, at), want, text)

    def test_two_groups_without_a_bar_between(self):
        """「丙团|甲团Alpha 乙团法则」：漏了竖线，两边都是认得的团就拆开；合起来是一个团的、有一边不认得的不拆。"""
        with mock.patch.object(parser, "_homes", return_value={parser.norm_name(n): "1" for n in ("甲团Alpha", "乙团法则", "Neo Pop", "Neo", "Pop")}):
            self.assertEqual(split_names("丙团|丁团|戊团|甲团Alpha 乙团法则|Neo Pop|甲团Alpha某 某某"), ["丙团", "丁团", "戊团", "甲团Alpha", "乙团法则", "Neo Pop", "甲团Alpha某 某某"])
            self.assertEqual(split_names("甲团Alpha 乙团法则"), ["甲团Alpha 乙团法则"])

    def test_two_brackets_behind_a_name(self):
        self.assertEqual(parser.clean_group("甲团新星 (重庆) (初披露)"), "甲团新星")

    def test_a_birthday_told_below(self):
        """「🎂本场设有莫莫生日sp、琉璃生日sp👑」、嘉宾一栏的「Momo Birthday Special」、票务那行「某某&某某 vol.5 莫莫生日SP」：都是生诞。"""
        text = "某某日 vol.5\n日期:2026年12月27日\nOPEN 10:25 START 10:30\n地点:某某剧场\n%s\n参演:\n甲团/乙团/丙团"
        for line, want in (("🎂本场设有莫莫生日sp、琉璃生日sp👑", ["生诞"]), ("票务:秀动\n北京·某某日&丁社 vol.5 莫莫生日SP", ["生诞"]), ("SPECIAL GUEST:甲团/乙团/Momo Birthday Special🎂", ["生诞"]), ("票务:秀动\n北京·某某日&丁社 vol.6 莫莫生日SP", []), ("祝莫莫生日快乐", [])):
            self.assertEqual([e["tags"] for e in self.read(text % line)], [want], line)

    def test_a_table_with_wave_dashes(self):
        """「14:30〜14:50|甲团」一行一组：名单和几点结束都从这里来。"""
        rows = "\n".join(f"{14 + (30 + 20 * i) // 60}:{(30 + 20 * i) % 60:02d}〜{14 + (50 + 20 * i) // 60}:{(50 + 20 * i) % 60:02d}|{n}" for i, n in enumerate(("甲团", "乙团", "丙团", "丁团", "戊团")))
        e = self.read(f"『某某信号 Vol.4』\n📅 2026.12.27(SUN)\n📍 某某剧场\nOPEN 14:15 / START 14:30\n\n🎤 TIME TABLE\n{rows}\n\n📸 特典会 16:25〜18:00")[0]
        self.assertEqual((e["lineup"], e["start"], e["end"]), (["甲团", "乙团", "丙团", "丁团", "戊团"], "14:30", "16:10"))

    def test_the_audience_then_the_stage(self):
        """「12:00-12:30 VIP入场」「12:30-12:40 无料观众入场」「12:40-14:10 A组演出」：几点开演。"""
        self.assertEqual(parser.find_times("流程安排:\n12:00-12:30 VIP入场\n12:30-12:40 无料观众入场\n12:40-14:10 A组演出、B组互动\n14:30-15:30 卡拉OK大赛", True), ("12:30", "12:40"))

    def test_links_and_rules_are_no_titles(self):
        for t in ("預約URL", "预约链接", "入场次序", "会场❗️昼・夜的场地是不同的,敬請注意"):
            self.assertTrue(parser.bad_title(normalize(t)), t)
        self.assertFalse(parser.bad_title("预约制生日会"))

    def test_a_singer_on_tour(self):
        """「某某,男。歌手,词曲作者…2026巡演」：一位歌手的巡演；写着地偶阵容的照收。"""
        text = "某某【夜航2.0】2026巡演-某市站\n某某。歌手,词曲作者,音乐制作人\n演出时间:12月27日20:00\n演出地点:某某剧场"
        self.assertTrue(parser.other_night("夜航2.0", text, []))
        self.assertFalse(parser.other_night("夜航2.0", text, ["甲团"])); self.assertFalse(parser.other_night("夜航2.0", text + "\n地下偶像", [])); self.assertFalse(parser.other_night("甲团巡演", "甲团2026巡演\n12月27日", []))

    def test_the_first_day_behind_a_label(self):
        """「日程:DAY1️⃣2026年5月3日」下一行「DAY2️⃣2026年5月4日」：两天都收，各有各的阵容。"""
        text = "「某某 Idol Live Vol.15&16 」开催!\n\n☀️日程:DAY1️⃣2026年12月30日(周三)\n DAY2️⃣2026年12月31日(周四)\n\n⏰OPEN 14:40 START 15:00\n\n地点:某某剧场\n\n🎫票务:单日酒水畅饮58元\n 双日酒水畅饮78元\n\n参演嘉宾:\n@甲团 \n@乙团 \n@丙团 (仅12.31)\n@丁团"
        got = self.read(text)
        self.assertEqual([(e["date"], e["day"], e["start"], e["lineup"]) for e in got], [("2026-12-30", "DAY1", "15:00", ["甲团", "乙团", "丁团"]), ("2026-12-31", "DAY2", "15:00", ["甲团", "乙团", "丙团", "丁团"])])
        self.assertIn({"name": "单日票", "price": 58}, got[0]["prices"])

    def test_titles_of_reminders(self):
        """「⏳ 倒计时2天|某某 POP Vol.10 即将开演!」「📋 某某 POP Vol.8 演出时间表发布」：只留演出名。"""
        for t, want in (("⏳ 倒计时2天|某某 POP Vol.10 即将开演!", "某某 POP Vol.10"), ("📋 某某 POP Vol.8 演出时间表发布", "某某 POP Vol.8"), ("某某 POP Vol.8", "某某 POP Vol.8")):
            self.assertEqual(parser.clean_title(t), want)
        name = lambda head: self.read(head + "\n\n📍地点:某某剧场\n⏰2026.12.27\nOPEN 14:00 / START 14:30\n出演:甲团、乙团")[0]["title"]
        self.assertEqual(name("某某观测日2026.12.27【某某 GALAXY Vol.01】"), "某某 GALAXY Vol.01")
        self.assertEqual(parser.find_title("📅12.27海口|甲团一日女仆咖啡活动\n📍地点:某某茶室\n\n🎫票务说明\n▪️限定套餐票(限量40份)"), "甲团一日女仆咖啡活动")
        got = self.read("本周活动情报\n\n12月26日(六) 广州\n💚莫莫2026生诞祭\n⏰OPEN 11:00 / START 11:30\n📍某某剧场\n\n12月27日(日) 广州\n🎸SUMMER GUANGZHOU\n🎶ALPHA 2ND ANNIVERSARY\n⏰ OPEN 10:40 / START 11:00\n📍某某剧场")
        self.assertEqual([e["title"] for e in got], ["莫莫2026生诞祭", "SUMMER GUANGZHOU ALPHA 2ND ANNIVERSARY"])

    def test_tickets_named_by_a_letter(self):
        """「【Normal】¥0.01」「【S】¥167」「【SS】¥310」「SVIP1权益 288」「观演票 9.9/人」。"""
        got = lambda t: [(p["name"], p["price"]) for p in parser.find_prices(normalize(t))]
        self.assertEqual(got("🎫票务:\n【Normal】¥0.01 \n(也包含抽奖名额)\n【S】¥167 \n(长袖T恤)\n【SS】¥310\n(S票福利)"), [("普通票", 0.01), ("S票", 167), ("SS票", 310)])
        self.assertEqual(got("▪️观演票 9.9/人(仅含入场)"), [("观演票", 9.9)])

    def test_small_labels(self):
        """「场地名称:」「地点:官博私信通知」「入场时间:2026.12.27 13:40」「特典时间:」下一行才是几点。"""
        self.assertEqual(parser.find_venue(normalize("📍场地名称:杭州某某饭店B1某某小剧场")), "杭州某某饭店B1某某小剧场")
        self.assertIsNone(parser.find_venue(normalize("时间:12月27日18:00\n地点:官博私信通知")))
        self.assertEqual(parser.find_times(normalize("🕐入场时间:2026.12.27 13:40\n🕑演出时间:2026.12.27 14:00"), True), ("13:40", "14:00"))
        self.assertEqual(parser.find_perk(normalize("演出时间:15:00-18:20\n📷特典时间:\n18:25-20:30"), "15:00", "18:20"), "20:30")
        self.assertEqual(parser.trips(normalize("【本周成员💖莫莫✈️飞行安排】:\n12.26 上海 某某剧场\n12.27 杭州 某某剧场"), dt.date(2026, 12, 20)), [])

    def test_ways_of_writing_from_the_third_exam(self):
        """「Open(入场) :18:50」「ADDR:」「正式开演」、只写通知方式的场地、分日的阵容、无料的那一天、团名后面的地区。"""
        e = self.read("🍬【某某回响 vol.02】\n🗓2027年10月24日 (周五)\n🕛Open(入场) :18:50 Start(开演) :19:00\n📍ADDR:某某商业中心 5F")[0]
        self.assertEqual((e["open"], e["start"], e["venue"]), ("18:50", "19:00", "某某商业中心 5F"))
        self.assertEqual(self.read("【某某偶像日 Vol.2】\n📅 日期:2027年6月26日\n⏰ 时间:19:30 正式开演\n📍 地址:某某商场")[0]["start"], "19:30")
        e = self.read("✨某某次元派对\n📆举办时间:\n2027年7月19日(周日)\n⏰14:00~20:00\n📍地点:\n某某live")[0]
        self.assertEqual((e["start"], e["end"]), ("14:00", "20:00"))
        self.assertIsNone(self.read("【甲团 x 乙团 2man LIVE】\n日期:2027-08-21\n入场时间:18:00 开演时间:18:30\n地址:將於出演前以電郵通知")[0]["venue"])
        self.assertEqual(self.read("【紧急开催‖某某一周年特别Live】\n2027.5.24\n地点:某某空间(某某店)@某某空间")[0]["venue"], "某某空间(某某店)")
        got = {e["date"]: e for e in self.read("『Moon Fes』先行解禁!\n📅DATE:2027年06月05日~06月07日\n📍ADDR:某某商业中心 5F\n🎫TICKET\n06.05:【 完 全 无 料 】\n06.06 :预售票¥68 // 现场票¥78\n06.07 :预售票¥58 // 现场票¥68\n🎵GUEST\n🍺 0605 - 「Moon Fes. 前夜祭」\n甲团Alpha(SH) // 乙团Beta //\n丙团Gamma\n\n👊 0606 - 「Moon Fes. Day1」\n甲团Alpha(SH) // 丁团Delta //\n戊团Epsilon // 乙团Beta\n\n☀️ 06.07 - 「Moon Fes. Day2」\n丙团Gamma // 丁团Delta //\n戊团Epsilon")}
        self.assertEqual({d[-2:]: e["lineup"] for d, e in got.items()}, {"05": ["甲团Alpha", "乙团Beta", "丙团Gamma"], "06": ["甲团Alpha", "丁团Delta", "戊团Epsilon", "乙团Beta"], "07": ["丙团Gamma", "丁团Delta", "戊团Epsilon"]})
        self.assertEqual([d[-2:] for d, e in got.items() if "免费" in e["tags"]], ["05"])
        e = self.read("『某某FESvol8.0(上海站) 』\n\n🗓️演出日程及会场:\n2027/12/06(土)\n【ME HUB·LIVE HOUSE】\n上海市某某区中长路869号\n\n12月7日周日和12月8日周一的票款,会由平台自动退回")
        self.assertEqual([(x["date"], x["title"], x["venue"]) for x in e], [("2027-12-06", "某某FESvol8.0(上海站)", "ME HUB·LIVE HOUSE")])
        self.assertEqual([clean_group(x) for x in ("Sora!Sora!(TH)", "某某团(FZ)", "@某某_Official (PM∞)", "@FAn甲- 蜜枣小分队", "EyesOnly.Official")], ["Sora!Sora!", "某某团", "某某", "FAn甲", "EyesOnly"])

    def test_ways_of_writing_from_the_fourth_exam(self):
        """「1.24莫莫生日sp」单独一行、两种票分开开售、礼包当门票、团名后面的钟点、话题不是场地、演出名前面的日子和城市。"""
        at = dt.datetime(2027, 1, 17, 11)
        e = self.read("❄️1.24相遇在冰雪消融之夜❄️\n💖全中文舞台来袭!\n\n🦚1.24莫莫Momo生日sp\n\n🌈地址:某某空间(某某店)\n❄️时间: 17:30开始入场 18:00演出开始\n🌊票价:早鸟票55 预售58", at)[0]
        self.assertEqual((e["title"], e["date"], e["open"], e["start"]), ("莫莫Momo生日sp", "2027-01-24", "17:30", "18:00"))
        text = "🎟️VIP 150元(11/22周日晚20:00开售)\n🎫普通 5元(11/21周六晚20:00开售)"
        self.assertEqual(find_sale_time(text, dt.datetime(2026, 11, 20, 12)), "2026-11-21T20:00")
        self.assertEqual(find_sale_time("开票时间:11/22 20:00\n普通票11/21 20:00开售", dt.datetime(2026, 11, 20, 12)), "2026-11-22T20:00")
        text = "※FC会员限量礼包:268(优先入+全体团体合影)⏰开售:12. 22 20:00\n\n※普通礼包:39.9⏰开售:待解禁"
        prices = parser.find_prices(text)
        self.assertEqual({p["name"]: p["price"] for p in prices}, {"普通票": 39.9, "FC会员限量礼包": 268})
        self.assertEqual(parser.sale_for(text, "2026-12-22T20:00", dt.datetime(2026, 12, 18, 13), prices, False), "FC会员限量礼包")
        self.assertEqual(clean_group("@甲团_Official 19:20-21:00"), "甲团")
        self.assertEqual(parser.find_venue(normalize("#某某livehouse演出预告#\n圣诞专场\n12.25 20:00|某某Livehouse\n在人声里上头")), "某某Livehouse")
        self.assertEqual([clean_title(x) for x in ("1225|某某中文派对长沙站", "深圳宝安|11月22日本周日某某Live Vol.01", "11月22日(周日)某某Live Vol.01")], ["某某中文派对长沙站", "某某Live Vol.01", "某某Live Vol.01"])


    def test_ways_of_writing_from_the_fifth_exam(self):
        """📌 后面是演出名、场贩票、100% 不是票价、谁几点结束特典不是散场、一个团上台的十几分钟不是整场开演。"""
        e = self.read("📌深圳【Some Candy Vol.01 ~ Other Candy 1st Anniversary Live Tour 1/4 ~】\n📅 26/12/27(日)\n📍广东省深圳市宝安区某某广场五楼某某club\n⏰OP/ST 14:00/14:10")[0]
        self.assertEqual((e["title"], e["venue"], e["start"]), ("Some Candy Vol.01 ~ Other Candy 1st Anniversary Live Tour 1/4 ~", "广东省深圳市宝安区某某广场五楼某某club", "14:10"))
        price = lambda t: {p["name"]: p["price"] for p in parser.find_prices(normalize(t))}
        self.assertEqual(price("年前封箱场,主办说入场100%送红包?!\n🎟早鸟 30(限量出售)\n预售 44.9 (售卖至24:00)\n场贩59.9(当日出售)"), {"早鸟票": 30, "预售票": 44.9, "现场票": 59.9})
        self.assertEqual(price("■ 料金\n60元(含指名票及现场投票权)"), {"票价": 60})
        self.assertIsNone(parser.find_end("OPEN 19:20 START 19:30\n特典时间:21:00\n*@莫莫_甲团 于21:40结束特典,@琉璃 于22:00结束特典。", "19:30"))
        self.assertEqual(parser.find_times("出席成员:🩵💙\n演出时间:15:00–15:15", True), (None, None))
        self.assertEqual(parser.find_times("演出时间:15:00-15:40", True)[1], "15:00")
        for raw, want in (("@甲团_official 训练生", "甲团 训练生"), ("镜花_公式", "镜花"), ("乙团Serenitas(按演出顺序排序)", "乙团Serenitas"), ("Some Some(曼谷)", "Some Some")):
            self.assertEqual(clean_group(raw), want)
        self.assertEqual(self.read("「打破界限,今夜重新认识一下。」\n甲团 FES.2 男装主题公演\n📍 地点:成都某某剧场\n📅 时间:12月27日 14:00")[0]["title"], "甲团 FES.2 男装主题公演")
        self.assertEqual(clean_title("甲团 × 乙团 』演出情报"), "甲团 × 乙团")
        self.assertEqual(parser.clean_venue("某市某区某路102号 某某乐园 免费停车"), "某市某区某路102号 某某乐园")
        self.assertEqual(parser.venue_city("布谷社(北新桥总店)"), "北京")


    def test_one_night_over_new_year(self):
        """「12.31-1.1」只上台一次、又是零点以后：是跨年那一晚，不是连着两天。"""
        text = "『12.31-1.1 in杭州 2026杭州某某年会』\n地点:杭州市某某区某某路1号\n舞台时间:{}\n本场特典时间为22:00-2:30"
        days = lambda t: [x[0] for x in parser.trip_rows(t, dt.date(2026, 12, 30))]
        self.assertEqual(days(text.format("24:40-24:55")), ["2026-12-31"])
        self.assertEqual(days(text.format("01:10-01:25")), ["2026-12-31"])
        self.assertEqual(days(text.format("14:40-14:55")), ["2026-12-31", "2027-01-01"])
        self.assertEqual(days(text.format("24:40-24:55\n第二天舞台时间:14:40-14:55")), ["2026-12-31", "2027-01-01"])

    def test_a_night_of_bands(self):
        """上台的一半以上写着自己是乐队，或者名字里写着乐队、通篇没提偶像：乐队的场。「现场偶像 × ACG 乐队」说的是有哪几类，不是阵容。"""
        band = parser.band_night
        self.assertTrue(band("某某ACG Live 3.0 术力口专场", ["甲甲", "乙乙"], "🎤本场演出嘉宾:\n甲甲\n乙乙\n⏰演出时间:2027.1.3 14:30-18:40"))
        self.assertFalse(band("术力口Only", ["甲团"], "地下偶像拼盘,特典会在二楼"))
        self.assertTrue(band("某某向上", ["甲甲乐队", "乙乙体验", "丙丙乐队-Protostar"]))
        self.assertTrue(band("某某同人乐队年终派对", [], "超30首经典歌曲现场演绎"))
        self.assertFalse(band("某某ACG乐队拼盘", [], "和地下偶像一起"))
        self.assertFalse(band("某某Festival", ["甲甲乐队", "甲团", "乙团", "丙团"]))
        self.assertFalse(band("某某Festival", ["ACG 乐队", "J-ROCK 乐队 ×", "甲团"]))
        e = self.read("某某协办|AuNova Festival Vol 03上海\n现场偶像 × ACG 乐队 × J-ROCK 乐队 × \nAfterparty\n▸ 时间|2026.12.25周五\n▸ 进场 15:30 开场 16:00\n▸ 场地|上海 MAO Livehouse")[0]
        self.assertEqual((e["title"], e["lineup"]), ("AuNova Festival Vol 03上海", []))
        e = self.read("夢雲海 J-pop & ACG Live\n时间:2026年12月28日\nOPEN 18:15 START 18:30\n【参演乐队】\n@Melora \n@Soul_Reset \n@某某27\n@某某弦Choream \n【门票信息】\n预售 68r")[0]
        self.assertEqual((e["title"], len(e["lineup"])), ("夢雲海 J-pop & ACG Live", 4))


    def test_ways_of_writing_from_the_sixth_exam(self):
        """购票平台后面的钟点是开票、上下两部各写各的票、「@ 场馆」下一行是地址、最后一段到几点未知、福利截止日不是演出日。"""
        e = self.read("某某 FES! × 『ECHO某某』莫莫2026生诞祭 活动情报正式解禁\n📅 2026.12.07(一)\n📍 MAO LIVE HOUSE · 中大二号馆\n⏰ OPEN 11:30 / START 12:00\n【VIP票】¥248\n【普通票】¥50\n🛒 秀动 12月2日 20:00 ")
        self.assertEqual([(x["title"], x["date"], x["sale_at"]) for x in e], [("某某 FES! × 『ECHO某某』莫莫2026生诞祭", "2026-12-07", "2026-12-02T20:00")])
        text = ("【Summer Fes. 1212】情报公开!\n🏠活动地点:广州·音乐唐人馆\n🗓活动日期:12月12日\n\n🥚「1212上部·某某之朏·莫莫生日Special」\nOPEN 11:40 START 12:00\n\n♠️「1212下部·某某のメロディー·琉璃生日Special」\nOPEN 15:45 START 16:00\n\n🎫TICKET\n"
                "上部预售票:¥55\n上部现场票:¥70\n上部VIP:¥85\n\n下部预售票:¥70\n下部现场票:¥85\n下部VIP:¥99\n\n全日通票:¥105\n全日VIP:¥145")
        e = self.read(text)[0]
        self.assertEqual((e["open"], e["start"], tuple(e["part"]), e["tags"]), ("11:40", "12:00", ("15:45", "16:00"), ["生诞"]))
        self.assertEqual({p["name"]: p["price"] for p in e["prices"]}, {"上部预售票": 55, "上部现场票": 70, "上部VIP票": 85, "下部预售票": 70, "下部现场票": 85, "下部VIP票": 99, "全日通票": 105, "全日VIP票": 145})
        e = self.read("*某某 vol. 4 “ENFORCER- STAGE”\n2026.12.06(sun)\n@ 某某Lanne Bar\n陕西省西安市/碑林区某某路/某某广场街区1层\nOPEN/START 14:00\nEND 21:00\n🎫前売り￥:49.9/当日￥:59.9\n\n【IDOL】:\n@甲团Alpha \n@乙团_Official \n@丙团 \n\n【DJ】:\n奶奶\nyabai\n\n【唱见】:\n@_某某宝_\n秋秋")[0]
        self.assertEqual((e["venue"], e["lineup"], {p["name"]: p["price"] for p in e["prices"]}), ("某某Lanne Bar(陕西省西安市/碑林区某某路/某某广场街区1层)", ["甲团Alpha", "乙团", "丙团"], {"预售票": 49.9, "当日票": 59.9}))
        e = self.read("某某游 vol.2\n时间: 2026年12月2号\nOpen 15:20|Start 15:30\n地址:成都MAO Livehouse二号馆\n团体演出时间:\n15:30-16:00 甲团\n16:00-16:30 乙团\n16:30-16:50 丙团 (初披露)\n16:50- ?? SP环节\n🎫票务:无料演出")[0]
        self.assertEqual((e["start"], e["end"]), ("15:30", None))
        e = self.read("某某周年公演\n·时间:2026年12月30日(周三)20:00\n今天起到12月29日发布微博带话题#某某#可享活动当天到店免费啤酒一瓶")
        self.assertEqual([x["date"] for x in e], ["2026-12-30"])
        e = self.read("【Shikisai Fes Vol.1.0】✨情报公开! \n🌟活动时间:2026年12月18日(星期五)\n🌟活动地点:广州·喜邻里商业中心五楼\n\n🌟活动嘉宾:\n🌟上部:甲团 / 乙团 / 丙团 / 丁团(初披露)/ 戊团\n\n🌟下部:己团 / 庚团 / 辛团 / Mirai Mirai\n\n🎫TICKET(已更新)\n早鸟票:9.9(需12:30前检票)\n预售票:68")[0]
        self.assertEqual(([clean_group(x) for x in e["lineup"]], {p["name"]: p["price"] for p in e["prices"]}), (["甲团", "乙团", "丙团", "丁团", "戊团", "己团", "庚团", "辛团", "Mirai Mirai"], {"早鸟票": 9.9, "预售票": 68}))
        e = self.read("🌌【游离态(Plankton) 】🪼\n@甲团_official x @乙团_Official 2Man Live\n🔸2026.12.26 (六)\n🔸入场:19:00\n🔸开演:19:30\n📍中大Mao LiveHouse(2号馆)")[0]
        self.assertEqual(e["lineup"], ["甲团", "乙团"])
        self.assertEqual(split_names("@甲团\n@乙团_Official\nTwin&Tree@莫莫 @琉璃-努力版\n@丙团\n@丁团"), ["甲团", "乙团", "Twin&Tree", "丙团", "丁团"])
        self.assertEqual(clean_title("@ JAM某某 POP Vol.6 观演指南&摄影区报名今日上线!"), "@ JAM某某 POP Vol.6")
        self.assertEqual(self.read("某某周年!\n📍 场地 / 某某现场(某某街1号某某商城二层)\n📅时间 / 2026.12.2(星期三) 入场 / 12:45 开场 / 12:55\n🎫 预售:78")[0]["venue"], "某某现场(某某街1号某某商城二层)")
        e = parse_post("☀️本周行程☀️\n时间:12月8日\n活动:「某某 2nd Anniversary Live」\n地点:广州·喜邻里\n\n时间:12月9日\n活动:「胧月 Fes」Vol.2\n地点:太古仓Mao Livehouse", dt.datetime(2026, 12, 1, 12), own=True, keep_schedule=True)
        self.assertEqual([x["title"] for x in e], ["某某 2nd Anniversary Live", "胧月 Fes Vol.2"])
        self.assertTrue(parser.band_night("秩序在尖叫 我们一周年", [], "·某某书乐队专场演出\n·时间:12月30日"))

    def test_whose_birthday_it_is(self):
        """「🗡莫莫MOMO2027生诞·「某某之夜」🗡」：名字不能只剩引号里的那一截。"""
        text = "甲甲甲\n🗡MOMO BIRTHDAY 2027·「某某之夜」🗡\n&\n🧜RURI BIRTHDAY 2027·「某某的海」🧜\n\n两日出演团体:\n@甲团Alpha\n@乙团Beta\n@丙团Gamma\n\n🗡莫莫MOMO2027生诞·「某某之夜」🗡\n🎂@莫莫MOMO_生诞版\n\n日期:2027年1月9日\n地点:昆明市盘龙区某某城空格现场\n⏰Open Time11:30\n📍Start Time12:00\n\n🧜琉璃RURI2027生诞·「某某的海」🧜\n🎂@琉璃RURI_生诞版\n\n日期:2027年1月10日\n地点:昆明市盘龙区某某城空格现场\n⏰Open Time11:30\n📍Start Time12:00"
        self.assertEqual([(e["date"], e["title"]) for e in parse_post(text, dt.datetime(2026, 12, 21, 12))], [("2027-01-09", "莫莫MOMO2027生诞·「某某之夜」"), ("2027-01-10", "琉璃RURI2027生诞·「某某的海」")])

    def test_a_group_after_its_agency(self):
        """「@某某事务所 甲团(限定组合)」：来的是后面那一家；后面不是认得的团，照原来的。"""
        with mock.patch.object(parser, "_homes", lambda: {"甲团alpha": "7"}):
            self.assertEqual(split_names("@乙团Beta\n@某某事务所 甲团Alpha(限定组合)\n@丙团Gamma"), ["乙团Beta", "甲团Alpha", "丙团Gamma"])
            self.assertNotIn("某某出演", split_names("@乙团Beta\n@某某事务所 某某出演\n@丙团Gamma"))


    def test_doors_warm_up_and_the_show(self):
        """「12:50 开场 / 13:00 金曲暖场 / 13:20 本番表演」：开场是进场，本番才是开演；场名最后那个成对的短横留着。"""
        got = self.read("甲甲企划×乙乙 Present\n\n🎇某某Fes -Happy New Year-🎇\n~甲团 出道100日記念~\n\n🗺演出地址:不歪艺术空间(mini厅)\n📅演出日期:2026年12月27日\n⏰演出时间:12:50 开场 / 13:00 金曲暖场 / 13:20 本番表演\n\n✨出演团体✨\n@甲团_official\n@乙团_official\n@丙团_official")[0]
        self.assertEqual((got["title"], got["open"], got["start"], got["lineup"]), ("某某Fes -Happy New Year-", "12:50", "13:20", ["甲团", "乙团", "丙团"]))

    def test_doors_are_not_sessions(self):
        """「VIP入场时间」「普通观众入场时间」是检票的先后，不是两场；「专场料金」是晚上那场自己的票；入场晚于开演是写错了。"""
        got = self.read("· ❤️莫莫 · 2026生诞专场❤️ ·\n『 只此一刻 』\n\n🕞演出时间\n2026.12.19(周六)┊Open 10:30 & Start 11:00\n\n🐹参演团体\n甲团\n乙团\n丙团\n\n📍演出地址\n某某Livehouse广州\n\n💰料金:\n🎫普通票:80\n🎫VIP:150(物贩优先进场)\n*VIP入场时间:10:30-10:45\n*普通观众入场时间:10:45-11:00\n\n💰专场料金:\n🎫普通票:免费入场\n🎫VIP:188(物贩优先)\n🎫SVIP:328(物贩最优先)\n*VIP入场时间:18:50-18:55\n*普通观众入场时间:18:55-19:00")
        self.assertEqual([(e["day"], e["open"], e["start"], [p["price"] for p in e["prices"]]) for e in got], [(None, "10:30", "11:00", [80, 150])])
        got = self.read("某某meet ~ \n\n📅 时间:12月12日(周六)\n📍 地点:又又中心聚一场6号馆\n⏰ 18:45入场|17:00正式开演\n💰普通:48元")[0]
        self.assertEqual((got["title"], got["open"], got["start"]), ("某某meet", None, "17:00"))

    def test_odd_ways_of_listing_trips(self):
        """场名和场地写在两天上面、简称连着城市写、先按年份列再一天天细说、去外地的才标✈️、本团不演只有两位去飞行。"""
        at = dt.date(2026, 12, 30)
        trips = lambda text: parser.trips(text, at, at)
        text = "元旦活动\n12月31日\n某某之夜\n聚8场\n演出时间20:40-21:00\n\n1月1日\n世界树\n演出时间17:00-17:20\n特典时间1740-1910 场外a\n\n@ 某某 POP Vol.1\n聚8场\n网页链接\n1月2日\n演出时间17:50-18:10\n特典时间1830-2000 f桌\n1月3日\n演出时间12:00-12:20\n特典时间1240-1410 c桌\n\n电🍎"
        self.assertEqual([x[::2] for x in trips(text)], [("2026-12-31", "聚一场8号馆"), ("2027-01-01", "新世界树剧场"), ("2027-01-02", "聚一场8号馆"), ("2027-01-03", "聚一场8号馆")])
        names = parser.outings(text, at)
        self.assertNotIn("POP", names[1, 1])
        self.assertIn("某某 POP Vol.1", names[1, 3])
        self.assertEqual(trips("行程\n1.3深圳HOU网页链接\n1月9日 上海-聚一场(新世界城)\n1.16 榆次 某某次元派对"), [("2027-01-03", "深圳", "HOU LIVE"), ("2027-01-09", "上海", "聚一场8号馆"), ("2027-01-16", "晋中", None)])
        self.assertEqual([x[0] for x in trips("元旦情报\n——* 2026 *——\n12.31(Thu.)【某某联合跨年专场】\n——* 2027 *——\n1.3(Sun.)【某某一周年】\n\n🎆 12.31\n【活动地点】西安·某某广场\n\n🎆 1.3\n【活动地点】陕西省西安市莲湖区某某街33号")], ["2026-12-31", "2027-01-03"])
        trip = "行程一览:\n12.31 新世界树\n1.2 mao\n1.9 长沙✈️\n1.10 长沙✈️\n1.16 ✈️\n1.21 新世界树\n1.23 新世界树"
        self.assertIn(("2027-01-02", "上海", "MAO Livehouse"), trips(trip))
        self.assertNotIn("2027-01-02", [x[0] for x in trips(trip.replace("✈️", ""))])
        self.assertEqual([x[0] for x in trips("本周情报\n参演:12.31🈚️本番💙💖✈️@某某团\n1.1💛💚\n🌸 12.31\n📍地点:成都胜记冰室\n🌸1.1\n📍地点:成都不歪艺术空间")], ["2027-01-01"])


    def test_two_places_of_one_name(self):
        """育音堂有两处：愚园路的音乐公园（YYTP）、昭化路的小镇（B 厅、C 厅，YYTC）。没写明的，跟哪一处都不冲突。"""
        for text, want in (("1.10 上海 @ YYTP", "音乐公园"), ("上海市长宁区愚园路1398号B1层(育音堂音乐公园)", "音乐公园"), ("长宁区昭化路658号B1层(育音堂小镇C厅)", "小镇C厅"), ("育音堂音乐小镇B厅", "小镇B厅"), ("10.6上海yytc", "小镇C厅"),
                           ("上海.育音堂C厅", "小镇C厅"), ("育音堂小镇 YYTOWN", "小镇"), ("1.9 yyt 某诞", ""), ("育音堂特典B", ""), ("育音堂音乐公园 → 育音堂小镇C厅", "")):
            with self.subTest(text):
                self.assertEqual((parser.stage_at(text), parser.wing(text)), (("育音堂", "上海"), want))
        for a, b, want in (("育音堂", "育音堂 音乐公园", True), ("育音堂 小镇", "育音堂 小镇C厅", True), ("育音堂 小镇B厅", "育音堂 小镇C厅", False), ("育音堂 音乐公园", "育音堂 小镇", False)):
            self.assertEqual(parser.at_hall(a, b), want)


    def test_a_bar_between_the_icon_and_the_words(self):
        """「🗓️|1月2日」「🏟️|马鞍山体育会展中心」「⏰|14:30-15:00」：图标后面隔着一竖；场馆名开头就是城市。"""
        at = dt.datetime(2027, 1, 1, 0, 37)
        for hall, want in (("马鞍山体育会展中心", ("马鞍山", None)), ("上海又又中心", ("上海", "又又中心"))):
            for icon in ("🏟️|", "🏟️ ", "📍|", "🏠"):
                text = f"🔎 对局·38🔎\n🗓️|1月2日\n{icon}{hall}\n⏰|14:30-15:00\n📷| 15:00-16:00\n👗| 蕾服"
                self.assertEqual([x[:3] for x in parser.trip_rows(text, at.date(), at.date(), False)], [("2027-01-02", *want)], icon)
        self.assertEqual([find_city(x) for x in ("芜湖国际会展中心", "马鞍山", "鞍山市体育馆", "过了马鞍山路口")], ["芜湖", "马鞍山", "鞍山", None])


    def test_a_slot_in_a_hall_nobody_knows(self):
        """团体自己写全了日子、场馆、几点上台、谁来：场馆图标是 🏟️、成员叫「雀娘」也算一场；「👗| 蕾服」是衣服，不是活动名。"""
        text = "🔎 对局·38🔎\n🗓️|1月2日\n%s|马鞍山体育会展中心\n⏰|14:30-15:00\n🕤| 13:30-14:10;15:00-16:00\n👗| 蕾服\n\n%s💗🧡💛"
        for pin in ("🏟️", "🏠", "📍"):
            for who in ("🀦出席雀娘🀦", "出席成员:"):
                (e,) = feasts(normalize(text % (pin, who)), dt.date(2027, 1, 1), "甲团")
                self.assertEqual([e[k] for k in ("date", "title", "city", "venue", "start", "end")], ["2027-01-02", "甲团 马鞍山体育会展中心演出", "马鞍山", "马鞍山体育会展中心", "14:30", "15:00"], (pin, who))
        self.assertEqual(feasts(normalize(text.replace("马鞍山体育会展中心", "待公布") % ("🏟️", "出席成员:")), dt.date(2027, 1, 1), "甲团"), [])

    def test_names_among_ornaments_and_hosts(self):
        """整行花边、「主催:某社 & @乙社 联合主办」都不是演出名；「◤ 某某之夜 in 北京 ◢」「✨某某共鸣✨ 二宣」是；句子里引的「可爱×重型」不是。"""
        end = "\n🗓️2026.12.5(六)\n📍广州·粤發LIVE\nOPEN 10:40 START 11:00\n🎫预售:75 现场:95"
        for head, want in (("✧･ﾟ:♬⋆♩⋆♬:･ﾟ✧\n✨甲色·群星共鸣✨ 二宣", "甲色·群星共鸣"), ("✨情报解禁✨\n主催:某社 & @乙社Official 联合主办\n2026莫莫Momo • 生诞祭", "2026莫莫Momo • 生诞祭"),
                           ("◤ 2026偶像之夜 in 北京 ◢\n今年最后一天也要将「可爱×重型」贯彻到底!", "2026偶像之夜 in 北京")):
            (e,) = self.read(head + end)
            self.assertEqual(e["title"], want)
        self.assertNotEqual(find_title("◤ 近期活动 ◢\n【某某 Idol Party Vol.31】" + end), "近期活动")

    def test_her_own_sp_at_the_foot_of_the_bill(self):
        """名单最后一行「莫莫某毕业SP」：场名里就是她的毕业场；「@小世_Alpha 生日SP」：她的团在名单里写作「甲風Alpha」。认不出是谁的照旧留着。"""
        text = "『某某 Fes 1.0~甲团莫莫某毕业场』\n日期:2026年12月3日\n时间: OPEN 12:45|START 13:05\n票价:预售128\n地点:未来剧场\n出演:\n乙团\n丙团\n丁团\n甲团\n%s"
        for foot, want in (("莫莫某毕业SP", ["乙团", "丙团", "丁团", "甲团"]), ("小藻某毕业SP", ["乙团", "丙团", "丁团", "甲团", "小藻某毕业SP"])):
            self.assertEqual(self.read(text % foot)[0]["lineup"], want)
        self.assertEqual(split_names("@小世sekai_AlphaNic 生日SP\n@乙团\n@丙团\n@甲風AlphaNic\n@丁团"), ["乙团", "丙团", "甲風AlphaNic", "丁团"])
        self.assertEqual(len(split_names("@小世sekai_AlphaNic 生日SP\n@乙团\n@丙团\n@戊团\n@丁团")), 5)

    def test_a_hall_without_a_label(self):
        """日子后面隔一竖、日子下面单独一行认得的场馆；「12月31日,来某某剧场和我们一起」；「第三枚坐标:【东 · 上海】」「集齐四站集章」是口号。"""
        for text, want in (("7.18|CAVE ART VENUE 洞穴艺术现场\nOPEN 18:45", "CAVE ART VENUE 洞穴艺术现场"), ("💠 08/24(月)\n🩵 CAVE ART VENUE\nOPEN 18:30", "CAVE ART VENUE"), ("2026/12/27(日)\n-深圳九序音乐中心\n-无料入场", "深圳九序音乐中心"),
                           ("12月31日,来幸会剧场和我们一起尽情享受吧!", "幸会剧场"), ("🧭 第三枚坐标:【东 · 上海】\n\n7.18|CAVE ART VENUE\n🗺️ 集齐四站集章,可兑换专辑。", "CAVE ART VENUE"),
                           ("7.18|甲团生日专场\nOPEN 18:45", None), ("08/24(月)\n世界树下的约定\nOPEN 18:30", None), ("12月31日,来看看和我们一起的朋友", None)):
            with self.subTest(text):
                self.assertEqual(parser.find_venue(normalize(text)), want)

    def test_when_each_ticket_goes_on_sale(self):
        """「优先票 ¥388」下面一行「【12.26 20:00~】」是开票时间，不是又一场；「【VIP票】268💰(20张)」是票价。"""
        (e,) = self.read("~大空~莫莫生日SP\n\n🧿01/03(土)\n📍CAVE ART VENUE\nOPEN17:30 / START18:00\n\n🎫门票🎫\n优先票 ¥388(优先入场)\n【12.26 20:00~】\n\n普通票 ¥48", dt.datetime(2026, 12, 25, 10))
        self.assertEqual([e[k] for k in ("date", "start", "sale_at")], ["2027-01-03", "18:00", "2026-12-26T20:00"])
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("优先票", 388), ("普通票", 48)])
        self.assertEqual([(p["name"], p["price"]) for p in find_prices(normalize("【普票】68💰\n【VIP票】268💰(20张)"))], [("普票", 68), ("VIP票", 268)])

    def test_a_table_with_only_a_space_between_the_hours(self):
        """「13:10 13:30 甲团」一行一家，上面单独一行「@世界树剧场」：排期读得出，剧场不是团。"""
        (e,) = self.read("🐎某某俱乐部 2.0🐎\n🕐2026.12.25\n@世界树剧场\n上海市黄浦区南京东路800号第一百货C馆7楼\n\n13:10 13:30 甲甲研究生\n13:30 13:50 @乙团FuwaFuwa\n13:50 14:10 @丙团Emotional_Official\n14:10 14:30 @丁团")
        self.assertEqual((e["date"], e["start"], e["lineup"]), ("2026-12-25", "13:10", ["甲甲研究生", "乙团FuwaFuwa", "丙团Emotional", "丁团"]))
        self.assertIn("世界树", e["venue"])

    def test_a_clock_emoji_right_behind_the_day(self):
        """「📆2026.12.27 🕥10:30 🕔我团17:00」：前一个是开演，后一个是自己上台。团名里带「!」的斜线名单；场名下面一行「某某生诞」。"""
        (e,) = self.read("甲团 线下活动来啦\n某某 IDOL Fes\n📆2026.12.27 🕥10:30 🕔我团17:00\n📍新世界城12楼6号馆新世界树剧场\n🎫秀动 💰78 摄影98")
        self.assertEqual((e["start"], e["venue"][:3]), ("10:30", "新世界"))
        (e,) = self.read("Yuii Fes ~某某~\n星は君の目にある\n莫莫Momo生诞\n💠 11/24(月)\nOPEN 18:30/ START18:40\n🧊甲团A/乙团B/丙团C/0n!ine/丁团D\n🎫预售:75 现场:95")
        self.assertEqual((e["lineup"], e["tags"]), (["甲团A", "乙团B", "丙团C", "0n!ine", "丁团D"], ["生诞"]))

    def test_a_show_that_starts_at_midnight(self):
        """「OPEN 01.09 23:30 / START 01.10 00:00」：前一晚入场，零点开演。"""
        (e,) = self.read("【 莫莫 生诞祭 】\n📅 2027.01.10(SUN)\n📍 NEO LIVE&BAR\n虹口区花园路128号\n🎙️ OPEN 01.09 23:30 / START 01.10 00:00\n🎫 开售时间:2027.01.05 20:00\nVIP票 ¥258 / 普票 ¥50", dt.datetime(2027, 1, 1, 1, 12))
        self.assertEqual([e.get(k) for k in ("date", "open", "start", "sale_at")], ["2027-01-10", None, "00:00", "2027-01-05T20:00"])
        (e,) = self.read("【 莫莫 生诞祭 】\n📅 2027.01.09(SAT)\n📍 NEO LIVE&BAR\n🎙️ OPEN 01.09 23:30 / START 01.10 00:00\n🎫 VIP票 ¥258 / 普票 ¥50", dt.datetime(2027, 1, 1, 1, 12))
        self.assertEqual([e.get(k) for k in ("date", "open", "start")], ["2027-01-09", "23:30", "24:00"])

    def test_names_behind_other_words(self):
        """场名前后的套话、场地、节日、主办署名，期数写在下一行，歌名写在引号里。"""
        at = dt.datetime(2026, 11, 20, 12)
        say = lambda head, more="": [e["title"] for e in self.read(head + "\n📅2026年12月5日\n入场 13:20 / 开演 13:30\n📍某某LiveHouse\n预售票 68\n参演团体:\n@甲团Alpha\n@乙团Beta\n@丙团Gamma" + more, at)]
        for head, want in (("✈️12.05-12.06 武汉·某某检查vol.1✈️", "某某检查vol.1"), ("中秋快乐!国庆某某二宣来啦!", "国庆某某"), ("「某某共生 vol.20 Momo 生日SP~", "某某共生 vol.20 Momo 生日SP"),
                           ("———█▓▒░ 2026.12.05 ░▒▓█———\n>> 某某汇聚,某某铸核。_", "某某汇聚,某某铸核。"), ("✧･ﾟ: ✧･ﾟ: 2026.12.05...12.06 :･ﾟ✧:･ﾟ✧\n “循着星轨,驶入同一片海。”", "循着星轨,驶入同一片海"),
                           ("【The Alpha Game X Betaworld X A.M.P联合主办!】\n「 ~莫莫生日SP&琉璃生日SP~Gamma初披露!」", "~莫莫生日SP&琉璃生日SP~Gamma初披露!"),
                           ("定档2026/12/05 【某某妇女节】\n《某某入侵 某某MusicLive 三八开箱》", "某某入侵 某某MusicLive 三八开箱"),
                           ("PoP Alpha Idol Festival Vol.3 ~ 🎈莫莫『热爱』&☁️琉璃『鴉の鳴き方』BirthdayMeeting", "PoP Alpha Idol Festival Vol.3"),
                           ("『某某瞬间 × Alpha』持续开催!\n————————\nVol.17 / 💜莫莫Momo生日SP\n————————", "某某瞬间 × Alpha Vol.17 莫莫Momo生日SP")):
            self.assertEqual({*say(head)}, {want}, head)
        (e,) = self.read("💕某某Fes -Perfect World-💕\n\n十一假期也请一起走下去吧\n\n🗺️演出地址:四川省成都市成华区某某·完美公园4号仓【某某剧场】\n📆演出日期:2026年12月5日\n⏰演出时间:13:50 开场 / 14:00 金曲暖场 / 14:30 本番表演\n‼️🆓无料入场🆓‼️", at)
        self.assertEqual((e["title"], e["start"]), ("某某Fes -Perfect World-", "14:30"))
        perks = self.read("PoP Alpha Festival Vol.3\n📆2026/12/05 (周六)\n📍某某live(某某中心)\n🎫预售 68 现场 78\n🎫VIP 168 (限量15)\n【优先入场/首轮优先见面/👚签名莫莫/琉璃生日 T恤*1】\n\n【见面会嘉宾】\n@甲团Alpha\n@乙团_Official PM∞\n@丙团Gamma", at)
        self.assertEqual([(e["title"], e["lineup"]) for e in perks], [("PoP Alpha Festival Vol.3", ["甲团Alpha", "乙团", "丙团Gamma"])])

    def test_every_day_has_its_own_name(self):
        """「DAY 1 / 「某某 Vol.19」」「DAY2 / 「某某 Vol.20」」；「DAY 1 & DAY 2」是两天；本季日程只排了日子；「拼盘信息稍后奉上」还不是一场。"""
        at = dt.datetime(2026, 11, 20, 12)
        both = self.read("DAY 1\n「某某 IDOL LIVE Vol.19~ 莫莫生诞sp」\n时间:2026年12月05日\n入场:11:15\n开演:11:30\n地点:甲甲Livehouse\n票务:无料演出,免费入场\n\nDAY2\n「某某 IDOL LIVE Vol.20~ 最后一场雨」\n时间:2026年12月06日\n入场:12:45\n开演:13:00\n地点:乙乙SPACE\n票务:无料入场+1Drink(28r)\n\n出席:\n@甲团Alpha\n@乙团Beta", at)
        self.assertEqual([(e["date"], e["title"], "生诞" in e["tags"], e["start"]) for e in both], [("2026-12-05", "某某 IDOL LIVE Vol.19~ 莫莫生诞sp", True, "11:30"), ("2026-12-06", "某某 IDOL LIVE Vol.20~ 最后一场雨", False, "13:00")])
        two = self.read("某某检查vol.1\n⏰ 活动时间\n2026年12月5日 - 12月6日\nDAY 1 & DAY 2 | 14:00 开演\n📍 活动地点\n某某幻界\n🎫 票务信息\n双日预售:¥149 | 单日预售:¥79\n现场票:¥89", at)
        self.assertEqual([(e["date"], e["start"], e["day"]) for e in two], [("2026-12-05", "14:00", None), ("2026-12-06", "14:00", None)])
        row = self.read("🎃 某某心动夜AlphaNight Vol.03~横移专场~\n📍 北京·某某 Space\n📆 2026年12月5日(六)\n⏰ 18:50入场/19:10开演\n🎫 无料入场\n✨ VIP套餐 28/份:优先入场、挂件兑换券1张\n✨ SVIP套餐 168/份:最优先入场、特典券任选2张\n\nVIP&SVIP 12.4 12:00开 🔗见评论\n\n📆 本季日程:\n12月5日(六)\n12月10日(四)\n12月17日(四)\n*有微调可能", at)
        self.assertEqual([(e["date"], e["title"], e["sale_at"]) for e in row], [("2026-12-05", "某某心动夜AlphaNight Vol.03~横移专场~", "2026-12-04T12:00"), ("2026-12-10", "某某心动夜AlphaNight", None), ("2026-12-17", "某某心动夜AlphaNight", None)])
        self.assertEqual([(p["name"], p["price"]) for p in row[0]["prices"]], [("VIP票", 28), ("SVIP票", 168)])
        (e,) = self.read("━━━━🐉 某某场 2026.12.05 🐉━━━━\n\n🐉出演团队:\n\n13:30~13:50 @甲团Alpha\n13:50~14:10 @乙团_Official\n14:10~14:30 @夢素Enhancer_Offcial\n14:30~14:50 @丙团Gamma(新披露)\n14:50~15:20 @莫莫Momo_夢素 生日sp\n\n🕒2026.12.05 13:30\n📍四川省成都市锦江区某某街18号 某某冰室\n\n2026.12.06~12.07拼盘信息稍后奉上\n\n🎫本场无料观演", at)
        self.assertEqual((e["date"], e["tags"], e["lineup"]), ("2026-12-05", ["免费"], ["甲团Alpha", "乙团", "夢素Enhancer", "丙团Gamma"]))

    def test_remarks_cut_from_the_names(self):
        """团名后面的说明、后缀，合着上台的两家，第几个上台，中场换气。"""
        for raw, want in (("@甲团Alpha_official (yurina 🎂sp)", ["甲团Alpha"]), ("@乙团_official (Momo生诞special~)", ["乙团"]), ("@丙团_official (出道首演!)", ["丙团"]), ("@丁团Delta(新披露)", ["丁团Delta"]),
                          ("@戊月XUAN官方", ["戊月XUAN"]), ("E_A己団(重庆)莫莫生日sp(11.16)", ["E_A己団"]), ("@甲团_official with @莫莫om", ["甲团", "莫莫om"]), ("甲团/乙团/丙团/Let's celebrate!/生日快乐/换气\\时间调整", ["甲团", "乙团", "丙团"]),
                          ("@甲团\n@乙团\n@庚庚猫猫_GYC\n@庚庚猫猫_GYC_狐狸 生日SP", ["甲团", "乙团", "庚庚猫猫_GYC"])):
            self.assertEqual(split_names(raw), want, raw)
        with mock.patch.object(parser, "_homes", lambda: {"莫莫子": "1", "甲团alpha": "2"}):
            self.assertEqual(split_names("甲团Alpha\n乙团Beta\n丙♡Ribbon(奶茉)&莫莫子\n丁团Delta"), ["甲团Alpha", "乙团Beta", "丙♡Ribbon", "莫莫子", "丁团Delta"])
        rows = "某某日mini Vol.9\n📅 日期:2026年12月5日\n⏰ 时间:12:40入场|13:00正式开演\n📍 地址:上海市黄浦区某某路2号\n🎤 演出排期:\n甲团|13:00-13:20\n乙团|13:20-13:40\n丙团|13:40-14:00\n丁团|14:00-14:20\n换气\\时间调整|14:20-14:40\n戊团|14:40-15:00"
        (e,) = self.read(rows)
        self.assertEqual((e["status"], e["lineup"]), (None, ["甲团", "乙团", "丙团", "丁团", "戊团"]))
        (e,) = self.read("某某日 Vol.7\n📅 日期:2026年12月5日\n📍 地址:郑州市某某区某某城1F\n1(甲团Uomi) 16:30-16:45\n2(乙团) 16:45-17:05\n3(Aurora Whisper) 17:05-17:30")
        self.assertEqual((e["start"], e["lineup"]), ("16:30", ["甲团Uomi", "乙团", "Aurora Whisper"]))
        (e,) = self.read("国庆某某\n时间:2026年12月5日\n地点:湖南 长沙 某某会展中心\n\n【特邀嘉宾】嘉宾签售时间公布!甲老师、Kva签售限号细则请查收~\n【人气地偶】@甲团Alpha 、@乙团Beta 、@丙团_Official ,小偶像舞台专场演出+特典会确定!\n门票 60元")
        self.assertEqual(e["lineup"], ["甲团Alpha", "乙团Beta", "丙团"])
        many = self.read("某某FESvol7.0\n🗓️2026/12/5(六)\n🗓️2026/12/6(日)\n🎫票务:\n普票:158\n地点:某某剧场\n\n参演团体\n\nAZ-ON(JP)\n甲团(成都)\n乙団人間(重庆)莫莫生日sp(12.6)\n丙团(重庆)")
        self.assertEqual([e["lineup"] for e in many], [["AZ-ON", "甲团", "乙団人間", "丙团"]] * 2)

    def test_tickets_in_plain_words(self):
        """酒水票、入场套餐、两日联票、单人双人；抽奖送的入场券不是票价；写着卖到哪天的不是开票。"""
        for text, want in (("🎫酒水票 💰58(含一张酒水票,可换一杯酒水)", [("酒水票", 58)]), ("入场套餐:88r\n(含成员主题甜品+饮品组合)", [("入场票", 88)]), ("🎫票务信息:¥58(仅当场现场票)", [("现场票", 58)]),
                           ("🎫 预售78 | 现场88 | 两日联票138", [("预售票", 78), ("现场票", 88), ("两日通票", 138)]), ("抽入场券3 偶活基金88\n单日预售:¥79\n现场票:¥89", [("单日预售票", 79), ("现场票", 89)]),
                           ("🎫 预售票单人69 双人129\n🎫 现场票单人89 双人169", [("预售单人票", 69), ("预售双人票", 129), ("现场单人票", 89), ("现场双人票", 169)]), ("1️⃣普票:无料\n2️⃣VIP:💰99", [("VIP票", 99)])):
            self.assertEqual([(p["name"], p["price"]) for p in find_prices(normalize(text))], want, text)
        for text in ("①入场无料\n②扩散福利", "地点 某某空间\n入场 免费\n演出团队", "1️⃣普票:无料\n2️⃣VIP:💰99"):
            self.assertTrue(is_free(normalize(text)), text)
        at = dt.datetime(2026, 2, 6, 18)
        self.assertIsNone(parser.find_sale_time(normalize("🎫 早鸟票票价 59\n(售票时间即日起至2月15日 24:00)"), at))
        self.assertEqual(parser.find_sale_time(normalize("VIP&SVIP 2.8 12:00开 🔗见评论"), at), "2026-02-08T12:00")
        self.assertEqual(parser.find_times(normalize("⏰演出时间:2026.3.29(周日)Open14:35Start14:45")), ("14:35", "14:45"))
        self.assertEqual(parser.find_times(normalize("时间 ENTRY 12:25 START 12:30")), ("12:25", "12:30"))
        self.assertEqual(find_venue(normalize("坐标定位:重庆·某某 Livehouse(已确认!)")), "重庆·某某 Livehouse")
        self.assertEqual(clean_venue("青岛市市南区某某路122号(某某站D口旁) 具体位置等过两天会发布 但是就在这个(某某广场)"), "青岛市市南区某某路122号(某某站D口旁)(某某广场)")

    def test_names_and_days_of_the_twentieth_round(self):
        """名字写在日子上面一行；上下半场各有名字；两个名字合办；中止的只是其中几天。"""
        two = self.read("📢『 甲乙 IDOL LIVE Vol.14 / Vol.15 』开催情报!\n\n『 甲乙 IDOL LIVE Vol.14 』\n📆12月5日(SAT.)\n🪩START:18:40\n🎤出席团体(按出席顺序排序)\n甲团Alpha|乙团Beta|丙团Gamma\n\n『 甲乙 IDOL LIVE Vol.15 』\n📆12月6日(SUN.)\n🪩START:16:00\n🎤出席团体(按出席顺序排序)\n甲团Alpha|丁团Delta\n\n🎫TICKET:无料入场\n\n📍某某商业中心5F")
        self.assertEqual([(e["date"], e["title"], e["start"], e["tags"]) for e in two], [("2026-12-05", "甲乙 IDOL LIVE Vol.14", "18:40", ["免费"]), ("2026-12-06", "甲乙 IDOL LIVE Vol.15", "16:00", ["免费"])])
        up, down = self.read("「甲乙之花v8」\n\n📍演出地点:某某俱乐部(北京市朝阳区某某路39号地下一层)\n⏰演出时间:2026.12.5(星期六) 11:00(入场) / 11:10(开场)\n🎫:早鸟票 ￥66 / 现场票 ￥86\n\n🌺出演阵容:\n甲团Alpha / 乙团Beta / 丙团Gamma\n\n下半场:「某某花灼」\n\n📍演出地点:某某俱乐部(北京市朝阳区某某路39号地下一层)\n⏰演出时间:2026.12.5(星期六) 15:50(入场) / 15:55(开场)\n🎫:免票入场\n\n🌺出演阵容:甲团Alpha&丁丁乐队")
        self.assertEqual([(e["title"], e["open"], e["start"], len(e["prices"]), e["lineup"]) for e in (up, down)], [("甲乙之花v8", "11:00", "11:10", 2, ["甲团Alpha", "乙团Beta", "丙团Gamma"]), ("某某花灼", "15:50", "15:55", 0, ["甲团Alpha", "丁丁乐队"])])
        self.assertNotEqual(up["day"], down["day"])
        (e,) = self.read("「甲乙之花·贰拾肆」&「再登楼·第四层」\n📍演出地点:某某俱乐部(北京市朝阳区某某路39号地下一层)\n⏰演出时间:2026.12.5(星期六) 10:50(入场) / 11:00(开场)\n🎫:无料入场")
        self.assertEqual(e["title"], "甲乙之花·贰拾肆 & 再登楼·第四层")
        off = self.read("亲爱的各位粉丝朋友:\n因突发不可抗力因素,12月5日、12月6日与12月7日的甲乙Fes vol 8.0相关活动,\n原定嘉宾已无法正常出席。\n我们遗憾的决定,12月6日与12月7日的演出活动决定中止举办。\n而12月5日在某某HUB的活动将会在阵容调整的情况下举办,网页链接\n对应票价也会有相应调整,请您注意来自秀动App的推送通知。\n【退票安排】\n12月5日周六已经购票的观众如取消观看行程需要在秀动平台上主动申请退款,\n会由秀动平台方面在7个工作日内自动退回\n某某偶像事务所\n2026年11月20日")
        self.assertEqual([(e["date"], e["title"], e["status"]) for e in off], [("2026-12-05", "甲乙Fes vol 8.0", None), ("2026-12-06", "甲乙Fes vol 8.0", "cancelled"), ("2026-12-07", "甲乙Fes vol 8.0", "cancelled")])
        (e,) = self.read("🎞️ FILE 002「七夕」\n✨ 甲乙 定期公演 · 未明观测室SP with @某某企划 ✨\n📅 12月5日(周六)\n📍 某某未来俱乐部\n⏰ OPEN 18:50 / START 19:00\n出演:\n♡ 甲团Alpha 19:00-19:20\n♡ 乙团Beta 19:20-19:40\n♡ 丙团Gamma 19:40-20:00\n♡ 丁团Delta 20:00-20:20\nSPECIAL STAGE\n2020~")
        self.assertEqual((e["title"], e["end"]), ("甲乙 定期公演 · 未明观测室SP", None))
        (e,) = self.read("【2026/12/5(六) 今年、某某なんだ开催决定!】\n预约page:网页链接\n今年、某某なんだ\n日期:2026.12.5 (Sat)\n时间:19:00 OPEN / 19:15 START\n票价:一般门票 200\n预约由现在起到2026年12月3日 23:59為止,有兴趣的人士请到以上链接进行预约")
        self.assertEqual((e["date"], e["title"]), ("2026-12-05", "今年、某某なんだ"))

    def test_halls_prices_and_names_of_the_twentieth_round(self):
        """地址下面一行才写场馆；几场共用的通票；【远征】这类备注；换个写法又 @ 一遍的是同一家。"""
        for text, want in (("地点:某某区某某路265号\nMAO Livehouse (永庆坊)\n票务:预售 88", "MAO Livehouse(永庆坊) 某某区某某路265号"), ("地点:天津·某某区某某广场三楼339(某某音乐现场) 地铁近一号桥站", "天津·某某区某某广场三楼339(某某音乐现场)"),
                           ("⏰12月5日 兰州某某艺术中心\n甲甲/乙乙 倾情出演", "兰州某某艺术中心"), ("时间:2026年12月5日 15:00~\n场地支持 深圳 - @某某梦幻城", "深圳·某某梦幻城")):
            self.assertEqual(find_venue(normalize(text)), want, text)
        self.assertEqual([(p["name"], p["price"]) for p in find_prices("活动票价亲民,预售票仅78元,现场票98元。")], [("预售票", 78), ("现场票", 98)])
        many = self.read("「甲乙 IDOL LIVE Vol.01」\n「甲乙 IDOL LIVE Vol.02」\n📅活动时间:12月5日&12月6日\n11:30 Open 12:00 Start\n📍活动地点:某某Live武汉店\n🎫票价信息:\n12.5 DAY1 88\n12.6 DAY2 78\n两日票 148\n\n出演团体:\n@甲团Alpha\n@乙团Beta\n@丙团Gamma")
        self.assertEqual([[p["price"] for p in e["prices"]] for e in many], [[88, 148], [78, 148]])
        self.assertEqual([clean_group(n) for n in ("甲团Alpha【远征】@甲团Alpha", "乙团Beta(二期结业)", "丙团Gamma(仅出演DAY2)", "@NoraNoa_Official某某俱乐部", "莫莫&琉璃毕业SP")], ["甲团Alpha", "乙团Beta", "丙团Gamma", "NoraNoa某某俱乐部", "莫莫&琉璃毕业SP"])
        self.assertEqual(split_names("umeumi · 某星纪 · 某花契(西安)· Elisa某约(呼和浩特)\n@某花契_OFFICAL\n@某星纪stella_official\n@Elisa_某约"), ["umeumi", "某星纪", "某花契", "Elisa某约"])
        self.assertEqual(split_names("@甲团Alpha /DoggyBoo @请给某某很多爱 /@乙团Beta /@丙团Gamma /@丁团Delta"), ["甲团Alpha", "DoggyBoo", "乙团Beta", "丙团Gamma", "丁团Delta"])
        (e,) = self.read("某某派对\n🎉派对时间🎉\n❄️12.5 18:00❄️\n🎊派对地点🎊\n某某 Show Live\n派对嘉宾\n甲团MainSO 乙团Hana Mistaki\n丙团OBo MoriMori Hello Two\n早鸟49.9")
        self.assertIn("Hello Two", e["lineup"])
        (e,) = self.read("某某现场 Vol.52 in 北京\n日期 / 2026.12.5(星期六)\n入场 / 12:00\n开场 / 12:05\n地点:某某现场(某某大街109号)\n参演嘉宾 / 甲团Alpha|乙团Beta|丙团Gamma\n请注意:嘉宾甲团Alpha仅参加平特,时间13:00-15:00 位置:场外商场公区")
        self.assertIsNone(e["perk"])
        self.assertEqual(parser.venue_city("合流Live"), "昆明")

    def test_own_words_of_the_twenty_first_round(self):
        """场馆号写「1122|「某某Fes」」、活动时间后面另写了舞台演出、派对的三栏、无料场。"""
        (e,) = self.read("#某某livehouse演出预告#\n1122|「某某Fes 08」地下偶像拼盘~莫莫生日SP~ \n多组偶像同台登场\n\n甲团 / 乙团 / 丙团Gamma / 丁团\n戊团 / 己团 / 庚团 / 辛团\n来线下一起打call,接住舞台上的星光!\n\n#某某Fes08 #长沙live##长沙#某某livehouse 长沙·某某livehouse")
        self.assertEqual((e["date"], e["title"], e["city"], e["venue"], e["lineup"]), ("2026-11-22", "某某Fes 08", "长沙", "某某livehouse", ["甲团", "乙团", "丙团Gamma", "丁团", "戊团", "己团", "庚团", "辛团"]))
        (e,) = self.read("✨某某偶像纪 vol.10✨\n📅日期:12月27日(周日)\n📍场地:某某音乐中心\n🚪Open 11:45 Start 12:00\n\n🎤出演团体\n甲团 / 乙团 / 丙团\n丁团 / 戊团 / 己团\n庚团 / 辛团\n\n📋时间表\n12:00-12:15 甲团")
        self.assertEqual(e["lineup"], ["甲团", "乙团", "丙团", "丁团", "戊团", "己团", "庚团", "辛团"])
        (e,) = self.read("某某家族小偶像\n 🍖🍖1127感恩派对🍗🍗\n🕰️派对时间:18:20 入场 18:30开场\n📍派对地点:某某Space(朝阳门店)\n 💃🏻派对嘉宾: @甲团Alpha_Official @乙团Beta_Official @丙团_Official")
        self.assertEqual((e["date"], e["title"], e["venue"], e["open"], e["start"], e["lineup"]), ("2026-11-27", "感恩派对", "某某Space(朝阳门店)", "18:20", "18:30", ["甲团Alpha", "乙团Beta", "丙团"]))
        (e,) = self.read("12月26日 某某 IDOL STAGE\n📍澳门科学馆会议中心\n⏰ 活动时间 12:00-19:00\n🎤 舞台演出 ~14:00-16:30\n🎀 物贩时间 ~17:00-18:30")
        self.assertEqual((e["start"], e["end"]), ("14:00", "16:30"))
        self.assertTrue(is_free("🎤演出团体:甲团\n🎫 无料场\n"))
        (e,) = self.read("🎡甲企划 x 乙事务所 Present\n🎇某某Fes Vol.3🎇\n时间:2026.12.5\n地点:某某剧场\n入场12:30 开演13:00\n演出阵容:@甲团 @乙团 @丙团")
        self.assertEqual(e["title"], "某某Fes Vol.3")

    def test_own_words_of_the_twenty_second_round(self):
        """阵容写在招呼话下面、按地方分着写、用竖线隔开；ADV / DOOR、「预28.8💰」、「当日券 ✙100HKD」；零点的场；凭第一部的票看第二部。"""
        (e,) = self.read("【某某Rock 11月情报公开!❄️】\n参演阵容现已公开!!🔥\nLet's rock together! 🤘\n\n@甲团Alpha \n@乙团Beta_offical Band Set🎸\n@丙团Gamma_Official \n\n◎11/21(周六) OPEN 11:30/START 11:55\n\n◎上海·MAO LIVEHOUSE\n\n◎VIP票280/预售票125")
        self.assertEqual(e["lineup"], ["甲团Alpha", "乙团Beta", "丙团Gamma"])
        (e,) = self.read("Jia_Official大连某某 IDOL FES “赶海”行动 VOL.6◈琉璃Ruri生日sp 【二宣更新了时间表】\n\n时间:2026.11.27 \n开演:13:30\n地点:大连某某空间\n\n参演团体:(该顺序不分先后)\n@甲团Alpha\n@-乙团- 【新披露】\n@丙团_official")
        self.assertEqual((e["title"], e["lineup"]), ("大连某某 IDOL FES “赶海”行动 VOL.6◈琉璃Ruri生日sp", ["甲团Alpha", "乙团", "丙团"]))
        (e,) = self.read("第二届「某某 Idol Fes」\n🎤 参演团体阵容揭晓:\n📍泰国:@甲团Alpha_OFFiCiAL \n📍上海:@乙团_Official\n @丙团_OFFICIAL\n📍北京:@丁团_official \n📍西安:@戊团_Official\n@己团_official \n\n🗓 日期:2026年11月27日 OPEN13:30 START14:00\n🏟 地点:西安市某某中心")
        self.assertEqual((e["city"], e["lineup"]), ("西安", ["甲团Alpha", "乙团", "丙团", "丁团", "戊团", "己团"]))
        (e,) = self.read("✨某某 Fes.2026✨\n事务所首次全员拼盘公演官宣❣️\n甲团Alpha|乙团|丙团|丁团♡CREAM\n \n 🌸全新打歌服 \n 全员合作曲舞台 \n\n📅时间:12月04日 \n📍地点:上海世界树剧场\n🎫入场:无料!")
        self.assertEqual(e["lineup"], ["甲团Alpha", "乙团", "丙团", "丁团♡CREAM"])
        fees = lambda t: [(x["name"], x["price"]) for x in self.read(f"【某某 vol.2 莫莫生日Special】\n📅 2026.11.27 Fri.\n📍 某某剧场\n⏰ OPEN 18:30 | START 19:00\n{t}\n演出嘉宾:@甲团 @乙团 @丙团")[0]["prices"]]
        self.assertEqual(fees("🎫 票价:\nADV:58元 \nDOOR:68元 \nVIP:168元(含优先入场)"), [("预售票", 58), ("现场票", 68), ("VIP票", 168)])
        self.assertEqual(fees("预28.8💰 \n现68.8💰\nV268💰"), [("预售票", 28.8), ("现场票", 68.8), ("VIP票", 268)])
        self.assertEqual(fees("票价:一般预售券 - 300HKD / 当日券 ✙100HKD"), [("一般预售券", 300), ("当日券", 400)])
        a, b = self.read("👑某某夜巡Vol.1👑\n⏰演出时间:2026.11.27\n▷第一部 OPEN 19:00 | START 19:30\n\n甲团 19:30-19:45\n乙团 19:45-20:00\n丙团 20:00-20:15\n\n▷第二部 START 20:40\n<凭第一部入场凭证【无料观演】>\n\n📍地址:上海市某某空间\n🎫票种\n▷普通票58\n▷VIP票98\n\n🎶演出团体:\n@甲团 \n@乙团 \n@丙团")
        self.assertEqual(([x["price"] for x in a["prices"]], a["tags"], b["start"], b["prices"], b["tags"]), ([58, 98], [], "20:40", [], ["免费"]))
        (e,) = self.read("【❗️💙@莫莫Momo-甲团 2026生日特别LIVE情报更新💙❗️】\n\n 🌗2026.11.28 START 0:00\n 📍上海·MAO Livehouse\n ALPHA GAME \n & \n 📡莫莫Momo Birthday Special🛸\n\n🌗OPEN 0:45 START 1:00\n1:00-1:30 乙团\n1:30-2:30 甲团 +莫莫生日SP\n3:00-5:00 莫莫特典会\n\n🛸GUEST \n@乙团_official \n\n🛸TICKET\nVIP票:¥160 优先入场\n普通票:¥100")
        self.assertEqual((e["date"], e["title"], e["open"], e["start"]), ("2026-11-28", "ALPHA GAME & 莫莫Momo Birthday Special", "00:45", "01:00"))
        (e,) = self.read("👑某某幻响 莫莫生诞sp👑\n\n⏰演出时间:2026.11.29\nOPEN 16:40 | START 17:00\n📍地址:上海市某某中心\n🎫票种\n▷预售票128\n\n🎶演出团体:\n@甲团 \n@乙团 \n@丙团 \n\n▷SP特邀嘉宾:\n彩虹Nikki@-彩虹Nikki- \n罐头Kiya@罐头Kiya ")
        self.assertEqual(e["lineup"], ["甲团", "乙团", "丙团"])
        got = self.read("某某乐团 \n\n最新活动预定:\n2026.11.22 三周年special event vol13.0「某某的星期日」 in 上海某处\n2026.12.04 「您已登入」vol14.0 in 上海某某天空Modern Lab. \n————————\n往期活动:\n2022.3.10 「某某的星期日」vol0.5 in 上海某某公园\n2022.10.5「某某之歌」vol1.0 in 上海某某公园")
        self.assertEqual([(e["date"], e["title"], e["city"], e["venue"]) for e in got], [("2026-11-22", "三周年special event vol13.0「某某的星期日」", "上海", None), ("2026-12-04", "您已登入 vol14.0", "上海", "上海某某天空Modern Lab.")])

    def test_the_whole_team_stays_home(self):
        """「由于行程安排原因,团队12/20无法前往无锡演出」：那天整个团不去。"""
        self.assertEqual(days_off("由于行程安排原因,团队12/20无法前往无锡演出,给大家带来不便深感遗憾,千万不要跑空哦", dt.date(2026, 12, 8)), {"2026-12-20": "无锡"})
        self.assertEqual(days_off("由于行程安排原因,莫莫12/20无法前往无锡演出", dt.date(2026, 12, 8)), {})

    def test_om_is_a_one_man(self):
        """「某某一周年OM」：自己的专场，日子写了就收；「OMG」不是。"""
        (e,) = self.read("2026.11.29\n甲团Alpha一周年OM\n因为、喜欢你。\n\n关➕🧱🍎抽\n团切*2\n甲团#starlink偶像计划#")
        self.assertEqual((e["date"], e["title"]), ("2026-11-29", "甲团Alpha一周年ONEMAN"))
        self.assertTrue(big_news("2026.11.29\n甲团Alpha一周年OM", dt.date(2026, 11, 20)))
        self.assertEqual(parser.normalize("生日OMG"), "生日OMG")

    def test_own_words_of_the_twenty_third_round(self):
        """第二十三轮盲测里主催帖子的写法。"""
        tail = "\n地点:某某LiveHouse\n入场时间:13:20\n开演时间:13:30\n"
        (e,) = self.read("💫「某某Fes 04」地下偶像拼盘×「甲团周年」\n\n时间:2026年11月29日(周日)\n场地:@某某livehouse长沙\n\n✨【Part 01】甲团周年\n@甲团\n※此部分无料入场\n开场12:35\n开演12:48\n\n✨【Part 02】地下偶像拼盘\n开场14:30\n开演14:40\n\n✨演出嘉宾团队:\n乙团 @乙团_Official\n丙团 @丙团_Official\n丁团 @丁团_Official")
        self.assertEqual((e["open"], e["start"], "Part" in e["title"], e["tags"]), ("12:35", "12:48", False, []))
        es = self.read("🎤【@ 某某 POP Vol.2 两日POP 舞台演出时间表】\n\n📍 演出地点:某某 LIVE(上海市闵行区虹许路731号)\n🎫 票务平台:秀动\n\n📅【POP 舞台开演时间安排】\n11月28日(周六):OPEN 11:00 / START 11:30\n11月29日(周日):OPEN 12:30 / START 13:00")
        self.assertEqual([(e["title"], e["start"]) for e in es], [("某某 POP Vol.2", "11:30"), ("某某 POP Vol.2", "13:00")])
        (e,) = self.read("ALPHA IDOL FES VOL.5 地下偶像×高校乐队\n时间:2026.11.29(日)" + tail + "参演团体:(排名不分先后)\n『高校乐队』\n淡水鱼\n南南队\n『地偶』\n@甲团_Official\n@乙团_official\n@丙团\n■待披露???")
        self.assertEqual(e["lineup"], ["甲团", "乙团", "丙团"])
        (e,) = self.read("Jia_Official大连ALPHA IDOL FES 行动VOL.8◎莫莫生日sp\n时间:2026.11.29(日)" + tail + "参演团队:\n@甲团\n@乙团\n@丙团 (金属核乐队)\n限定体制:丁团")
        self.assertEqual((e["title"], e["city"], e["lineup"]), ("ALPHA IDOL FES 行动VOL.8◎莫莫生日sp", "大连", ["甲团", "乙团", "丙团", "丁团"]))
        (e,) = self.read("【某某IDOLFES VOL6.0】\n⏰演出时间:\n2026.11.29(周日)|Open 11:45& Start 12:00\n📍演出地址:\n上海市长宁区愚园路1号某某空间\n🎫权益包:\n💰48:入场(附赠任意一团成员三寸无签一张)\n👤演出团体:\n@甲团\n@乙团\n@ALPHA偶像事务所\n@丙团")
        self.assertEqual(([p["price"] for p in e["prices"]], e["lineup"]), ([48], ["甲团", "乙团", "ALPHA", "丙团"]))
        (e,) = self.read("YYY IDOL Fes -11.29场-\n时间:2026.11.29(周日)" + tail + "票务信息:\n·上半场:无料入场\n·下半场:\n预售票:¥88\n当日票:¥108\n购票平台:秀动")
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("上部", 0), ("下部预售票", 88), ("下部当日票", 108)])
        (e,) = self.read("「甲甲之夜」——某某庆典\n📍演出地点:北京·某某STAGE\n⏰演出时间:2026.11.29(星期日) 11:30(入场) / 11:50(甲台开演) / 12:20(乙台开演)\n【票务信息】\n早鸟 未雨券127元 / 现场 现世券147元 / 餐饮 饕餮券187元")
        self.assertEqual((e["open"], e["start"], [p["price"] for p in e["prices"]]), ("11:30", "11:50", [127, 147]))
        (e,) = self.read("某某偶像日 Vol.01\n📆 2026年11月29日(周日)\n📍深圳 某某LIVE\n开场时间:10:00\n开演时间:10:30\n🎫 无料入场\n演出阵容:\n1030-1050甲团\n1050-1110乙团\n11:10-11:30 丙团\n1130-1150丁团\n11:50-12:10 戊团")
        self.assertEqual((e["start"], e["lineup"]), ("10:30", ["甲团", "乙团", "丙团", "丁团", "戊团"]))
        (e,) = self.read("【活动解禁】\n某某 vol.9\n时间2026.11.29\nOPEN 13:15\nSTART 13:30\n📍某某livehouse\n——————\n@甲团_Official\n@乙团_official\n@丙团\nStarAlpha\n\n排名不分先后\n——————\n设有:🎂\n莫莫生日sp\n")
        self.assertEqual((e["lineup"], e["tags"]), (["甲团", "乙团", "丙团", "StarAlpha"], ["生诞"]))
        (e,) = self.read("✨某某会议vol.45✨\n日期:11月29日(周日)\n入场:13:30|开演:14:00\n📍地点:天津市南开区中南道46号增1号负107\n甲甲live bar(老乒乓)\n🎫票务信息\n预售票:68R")
        self.assertEqual(e["venue"], "甲甲live bar(老乒乓)(天津市南开区中南道46号增1号负107)")
        (e,) = self.read("———⋆❄️ ⋆朝 雪⋆❄️ ———\n 🩵莫莫&琉璃 2026生诞祭🧡\n\n❄️活动日期:2026.11.29\n▫️OPEN:17:45\n▫️START:18:15\n🏰演出场地:上海市黄浦区南京西路1号某某剧场")
        self.assertEqual(e["title"], "朝雪 莫莫&琉璃 2026生诞祭")
        es = self.read("【“某某”行动vol.3】一宣\n时间:2026.11.29(日)\n地点:大连某某Live\n白场开演时间:13:30\n晚场开演时间:19:30\n参与团体(排名不分先后)\n@甲团\n@乙团\n@丙团")
        self.assertEqual([(e["day"], e["start"]) for e in es], [("日场", "13:30"), ("夜场", "19:30")])

    def test_name_split_over_two_lines(self):
        """「✦ JIA PRESENTS ✦」下一行才是「VOL.17」；「◉地 址:」中间空着；【主办名】后面才是场名。"""
        text = "━━━━━━━━\n ✦ JIA PRESENTS ✦\n━━━━━━━━\n VOL.17\n 莫莫Momo 2026生日SP\n 「某某重生」 — Reborn\n\n・・・・・・\n◉ 时 间\n 2026.11.29 |周日\n 09:45 入场 |10:00 开演\n\n◉ 阵 容\n\n @甲团_Official\n @乙团_official \n @丙团 \n\n◉地 址:\n\n上海市黄浦区南京西路1号某某城12楼6号馆 某某剧场\n\n◉ 票 务\n 预售 ￥68 | 现场 ￥88"
        (e,) = self.read(text)
        self.assertEqual((e["title"], e["venue"], e["open"], e["start"], e["lineup"]), ("JIA VOL.17 莫莫Momo 2026生日SP", "上海市黄浦区南京西路1号某某城12楼6号馆 某某剧场", "09:45", "10:00", ["甲团", "乙团", "丙团"]))
        (e,) = self.read(text.replace(" 莫莫Momo 2026生日SP\n 「某某重生」 — Reborn\n", " \n"))
        self.assertEqual(e["title"], "JIA VOL.17")
        (e,) = self.read("⚛️【某某源】宇宙的声音Vol.14-莫莫生日SP\n🕳️因为有你们,所以有了声音\n⏰演出时间:2026.11.29\n开场时间:11:45点 开演时间: 12:00\n🎫票务信息:预售票¥68 现场票¥88\n参演团队(排名不分先后):\n@甲团_official、 @乙团 、@丙团\n🅿️演出地点:安徽省合肥市蜀山区某某广场负一楼某某骑士@某某骑士Livehouse 。\n⚛️本场开设指名福利")
        self.assertEqual((e["title"], e["city"], e["venue"]), ("某某源 宇宙的声音Vol.14-莫莫生日SP", "合肥", "安徽省合肥市蜀山区某某广场负一楼某某骑士Livehouse"))

    def test_own_words_of_the_twenty_fourth_round(self):
        """第二十四轮盲测里主催帖子的写法。"""
        es = self.read("【某某Fes!Vol.03】\nDAY1:11月28日 OPEN 13:00 START 13:30\nDAY2:11月29日 OPEN 12:00 START 12:30\n\n📍演出地点\n11月28日:某某剧场(上海市黄浦区南京西路1号)\n11月29日:某某空间(上海市长宁区愚园路1号)\n\n🎫票务信息\n11月28日:\n预售票:68元\n现场票:88元\n11月29日:\n预售票:98元\n现场票:118元\n\n参演团体\n11月28日:\n@甲团_Official\n@乙团_Official\n@丙团_Official\n11月29日:\n@丁团_Official\n@戊团_Official\n@己团_Official")
        self.assertEqual([(e["date"], e["start"], [p["price"] for p in e["prices"]], e["lineup"]) for e in es], [("2026-11-28", "13:30", [68, 88], ["甲团", "乙团", "丙团"]), ("2026-11-29", "12:30", [98, 118], ["丁团", "戊团", "己团"])])
        self.assertEqual(["剧场" in es[0]["venue"], "空间" in es[1]["venue"]], [True, True])
        tail = "\n地点:上海 某某LiveHouse\nOPEN 13:20\nSTART 13:30\n"
        bill = "参演团体:\n@甲团_Official\n@乙团_Official\n@丙团_Official"
        fees = lambda t: [(p["name"], p["price"]) for p in self.read(f"【某某 vol.2】\n时间:2026.11.29(日){tail}{t}\n\n{bill}")[0]["prices"]]
        self.assertEqual(fees("🎫前区票\n三日通:698元\n单日:298元\n🎫普通票\n三日通:398元\n单日:168元"), [("前区三日通票", 698), ("前区单日票", 298), ("普通三日通票", 398), ("普通单日票", 168)])
        self.assertEqual(fees("S票・前方区域 ¥3,000\nA票・一般 ¥1,000")[0], ("S票(前方区域)", 3000))
        self.assertEqual(fees("票价:预售票68元 | 现场票88元 | 三人同行特惠票168元"), [("预售票", 68), ("现场票", 88), ("三人同行票", 168)])
        self.assertEqual([p for _, p in fees("【票务信息】29.9(含1d)")], [29.9])
        (e,) = self.read(f"甲团 × 乙团 TwoMan Live 解禁\n时间:2026.11.29(日){tail}{bill}")
        self.assertEqual(e["title"], "甲团 × 乙团 TwoMan Live")
        (e,) = self.read(f"由@甲企划 与@乙企划 联合主办的某某Fes!Vol.03 in 上海 盛大开催!\n时间:2026.11.29(日){tail}{bill}")
        self.assertEqual(e["title"], "某某Fes!Vol.03 in 上海")
        (e,) = self.read(f"【某某 vol.2】\n时间:2026.11.29(日){tail}{bill}\n\n11月25日(周三)20:00 抽2人送门票\n具体详情将于11月26日 正式公布")
        self.assertEqual(e["date"], "2026-11-29")
        es = self.read(f"【某某 vol.2】\n2026年11月28日(周六)\n2026年11月29日(周日)\nOPEN 13:00|START 13:30\n地点:上海 某某LiveHouse\n{bill}")
        self.assertEqual([(e["date"], e["open"], e["start"]) for e in es], [("2026-11-28", "13:00", "13:30"), ("2026-11-29", "13:00", "13:30")])
        es = self.read("【某某拼盘】\n活动时间:\n11月28日 13:30-20:00\n11月29日 13:30-20:00\n活动地点:天津某某Space\n参演团体:\n@甲团\n@乙团\n@丙团")
        self.assertEqual([(e["date"], "某某Space" in (e["venue"] or "")) for e in es], [("2026-11-28", True), ("2026-11-29", True)])

    def test_own_words_of_the_twenty_fifth_round(self):
        """第二十五轮盲测：场地一行没有「地点:」、楼上楼下两种票、嘉宾两个字贴着名字。"""
        e, = self.read("▪️2026.12.12甲乙MOTO vol.7▪️\n 🩻莫莫 生日SP拼盘🩻\n🪬无锡市梁溪区 某某MONO 负一楼舞台\n开演时间:13:30 特典时间:以各团时间表为准\n🆓无料\n参演阵容\n@甲团Alpha\n@乙团Beta")
        self.assertEqual((e["title"], e["city"], e["venue"], e["start"], sorted(e["tags"])), ("甲乙MOTO vol.7", "无锡", "无锡市梁溪区 某某MONO 负一楼舞台", "13:30", ["免费", "生诞"]))
        e, = self.read("▪️2026.12.12月甲乙·爬行天地间▪️\n ☠️莫莫生日SP拼盘☠️\n🪭上海市某某 洞穴秘社\n开演时间:16:45\n🎫门票:预售-68r 现场-78r")
        self.assertEqual((e["title"], e["tags"]), ("月甲乙·爬行天地间", ["生诞"]))
        e, = self.read("<Live Info>\n\n本周邀请了飞行成员( ´ ▽ ` )ﾉ\n❤️@莫莫_乙团 🐹\n\n11.28(Sat.)\n甲乙 Dream vol.02\n网页链接\n@ 四川省成都市锦江区东御街18号 某某冰室\nLIVE |18:00~18:15")
        self.assertEqual((e["title"], e["city"]), ("甲乙 Dream vol.02", "成都"))
        e, = self.read("12.12演出公告\n\n∅2026.12.12(周六)\n【甲乙in FUZHOU Vol.73】\n\n✟某某气流\n福建省福州市闽侯县上街镇某某中心2号楼二楼live厅 网页链接\n♾演出时间:16:50 - 17:15\n♾特典时间:18:50 - 21:00")
        self.assertEqual((e["city"], e["venue"]), ("福州", "某某气流(福建省福州市闽侯县上街镇某某中心2号楼二楼live厅)"))
        e, = self.read("甲乙 Festival Vol 01上海\n\n▸ 时间|2026.12.13 周日\n▸ 进场 16:30 开场 17:00\n▸ 场地|上海 MAO Livehouse\n▸ 票务|预售 ¥99(一楼站区)\n 二楼观演位 ¥129(含座位)\n\n参演嘉宾\n甲团\n乙团\n丙团")
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("预售票", 99), ("二楼观演位票", 129)])
        e, = self.read("无料入场❗\n【突如其来的 甲乙 偶像Live】\n⏰演出时间:\n2026.12.12(六)| START 19:00\n参演团体:甲团Alpha /嘉宾莫莫-乙团\n活动地址:福州宝龙广场2层某某舞台")
        self.assertEqual(e["lineup"], ["甲团Alpha", "莫莫-乙团"])
        e, = self.read("【甲乙Fes 03】\n2026.12.12\n地点:MAO Livehouse广州(MAOLivehouse太古仓店)\n开演:19:00")
        self.assertEqual(e["venue"], "MAO Livehouse广州(MAOLivehouse太古仓店)")

    def test_an_hour_of_her_own(self):
        """一周两场排在一起，每场都写自己的演出、特典、成员：其中一场长到一小时，也不是整场的起止。"""
        got = self.read("【本周末演出情报】\n\n📅日程:2026年12月12日\n🎧活动:甲乙偶像日 Vol.2\n📍地点:某某8号馆 上海市黄浦区南京西路2号\n🎤演出时间:15:45-16:10\n🕰️特典时间:16:30-18:20\n💃参演成员:全员\n\n📅日程:2026年12月13日\n🎧活动:甲乙之夜~莫莫生日sp~\n📍地点:某某Livehouse 上海市黄浦区重庆南路3号\n🎤演出时间:14:15-15:15\n🕰️特典时间:16:00-17:30\n💃参演成员:全员")
        self.assertEqual([(e["date"], e["start"], e["end"]) for e in got], [("2026-12-12", None, None), ("2026-12-13", None, None)])

    def test_own_words_of_the_twenty_sixth_round(self):
        """第二十六轮盲测：主催的各种写法。"""
        names = lambda e: [n for n in e["lineup"]]
        e, = self.read("╭🦌2026.12.12(Sat)🦌╮\n 某某 Time Vol.16 in 上海\n\n 莫莫 雨季🚏站台\n\n❀Time | 2026.12.12(周六)\nOPEN 11:30 START 11:40\n\n❀Group (演出顺序)\n@甲团_Official\n@乙团\n@丙团\n\n❀ ADD | 上海新世界 某某树剧场\n❀ 预售🎫58")
        self.assertEqual((e["venue"], e["start"]), ("上海新世界 某某树剧场", "11:40"))
        e, = self.read("「某某一周年系列活动其壹」\n\n跨越一千四百公里的距离。来自上海的@甲团_offical 与@乙团_official 首次2man共演,就在2026年12月25日,北京市朝阳区某路35号某某广场一层 Mask stage。\n\n特邀演出嘉宾:@丙团\nOPEN:19:20\nSTART:19:30\n🎫:免费入场")
        self.assertEqual((e["date"], e["city"], "Mask stage" in e["venue"], names(e)[:2], e["start"]), ("2026-12-25", "北京", True, ["甲团", "乙团"], "19:30"))
        e, = self.read("❄️甲甲FES!Vol.79 ~某某庆典~❄️\n⏰2026年12月24日 OPEN 18:30 START 19:00\n📍北京 · 某某LIVE乐游园(朝阳区某路35号)\n\n❄️参演团体(按出场顺序):\n甲团Alpha 19:00\n乙团Beta 19:20\n丙团Gamma 19:40\n冬日特别共演 20:45\n\n🎫票务详情:\n✨VIP 60元\n(🔗在评论区↓ 12.11 12:00开 )")
        self.assertEqual((names(e), e["sale_at"][:16]), (["甲团Alpha", "乙团Beta", "丙团Gamma"], "2026-12-11T12:00"))
        e, = self.read("「某某夜影」定期公演VOL.5\n甲团Alpha X 乙团Beta\n\n情绪的碰撞。\n演出地点:北京市朝阳区某路35号 Mask Stage\n演出时间:2026.12.29\n入场时间:19:30\n开演时间:19:45\n\n无需预约,直接免票进场即可")
        self.assertEqual((names(e), e["start"], "免费" in e["tags"]), (["甲团Alpha", "乙团Beta"], "19:45", True))
        e, = self.read("某焰家族小偶像\n又是一年中秋\n🥮1225 某某之夜~莫莫生日sp🌕\n🕰️派对时间:17:50 入场 18:00开场\n📍派对地点:某某Space(朝阳门店)\n 💃🏻派对嘉宾:@甲团_Official @乙团 @丙团\n祝@莫莫-丙团 生日快乐\n此次特调除成员提成外全部捐赠@某某日")
        self.assertEqual((e["date"], e["title"], names(e), e["tags"]), ("2026-12-25", "某某之夜~莫莫生日sp", ["甲团", "乙团", "丙团"], ["生诞"]))
        e, = self.read("1225|🔧某某协定Vol.02🔧 成都站\n\n地点:某某冰室\n参演团体:@甲团 @乙团 @丙团")
        self.assertEqual((e["date"], e["title"], e["city"]), ("2026-12-25", "某某协定Vol.02", "成都"))
        e, = self.read("EyesOnly\n🍞莫莫 2026生诞祭·「某某」🍞\n&\n👁甲团主催·【某某Fes Vol6】\n📅2026.12.19\n📍昆明 某某LiveHouse\n参演团体:\n@甲团\n@乙团\n@丙团")
        self.assertEqual(e["tags"], ["生诞"])
        e, = self.read("上周没爽到的必须得在这周爽到,12.12某某城偶活来袭!!\n地点:杭州某某Space\nOPEN 13:00 START 13:30\n入场:1Drink(38r)\n参演团体:\n@甲团\n@乙团\n@丙团")
        self.assertEqual((e["title"], [p["price"] for p in e["prices"]]), ("某某城偶活", [38]))
        e, = self.read("12.12地下偶像演出(无料)\n地点:成都 某某广场一楼舞台\n时间:14:00-18:00\n参演团体:@甲团 @乙团 @丙团")
        self.assertEqual((e["date"], e["title"], e["start"]), ("2026-12-12", "地下偶像演出", "14:00"))
        e, = self.read("【某某Fes】\n2026.12.12\n地点:长沙 某某LiveHouse\n\n乐队场\n丁乐队\n戊乐队\n\n偶像场\n甲团\n乙团\n丙团\n\n乐队场 13:00-17:00\n偶像场 18:30-21:00\n\n特调价格:49.9元/杯\n预售票:68元")
        self.assertEqual((names(e), e["start"], [p["price"] for p in e["prices"]]), (["甲团", "乙团", "丙团"], "18:30", [68]))
        e, = self.read("【某某Fes】\n2026.12.12\n地点:杭州 某某Space\n\n参演团体:\nCutieA❤bc!!! @CutieAobc_official\nKs♡AB @kissab_official\n@丙团")
        self.assertEqual([n for n in names(e) if "❤" in n], [])
        self.assertTrue(any("Ks♡AB" in n for n in names(e)))
        e, = self.read("【某某Live Vol.11】\n📅日期:2026.12.12(周六)\n⌛️开始时间14:00\n🎪地点:某某 live house(天津市河北区某街9-201)\n\n嘉宾名单(排名不分先后)\n4.甲团@甲团\n5.乙团@乙团\n6丙团@丙团_official\n7.丁团@丁团\n🎭演出为非盈利性质 观演Free🎭\n🍹场地入场低消🍸:58")
        self.assertEqual((names(e), "免费" in e["tags"]), (["甲团", "乙团", "丙团", "丁团"], True))


    def test_lineup_first_then_name_and_hall(self):
        text = "🔥 第三弾演出阵容发表 🔥\n\n甲甲团/ 乙乙团/丙丙团 / 丁丁团\n\n🎸RAGNA GUANGZHOU\n🎶ALPHA 2ND ANNIVERSARY\n📅2026.12.06\n🔥某某1号馆&2号馆\n更多详情COMING SOON......."
        out = self.read(text)
        self.assertEqual([(e["date"], e["title"], e["venue"]) for e in out], [("2026-12-06", "RAGNA GUANGZHOU ALPHA 2ND ANNIVERSARY", "某某1号馆&2号馆")])
        self.assertEqual(out[0]["lineup"], ["甲甲团", "乙乙团", "丙丙团", "丁丁团"])

    def test_the_sale_on_a_platform_is_not_a_show(self):
        out = self.read("--------「甲乙 SYNC」--------\n\n📅 2026.12.3(土)\n⏰ OPEN 17:40 START 18:00\n🚏 广州某某MAO LiveHouse 二号馆\n💥@甲甲团_official @乙乙团_Official @丙丙团_official 三团全新衣装初披露!\n\n票务:\n🔹VIP票:328\n\n🔹开票时间:\n秀动:2026年11月29日 19:00 (🔗见评)")
        self.assertEqual([(e["date"], e["start"], e["sale_at"], e["lineup"]) for e in out], [("2026-12-03", "18:00", "2026-11-29T19:00", ["甲甲团", "乙乙团", "丙丙团"])])

    def test_a_date_an_hour_and_a_hall_then_the_name(self):
        out = self.read("🎂 一场属于我们的生日庆典,即将启幕!\n11月26日 12:30,杭州某某LIVE\n甲厂0571联合生日SP 正式拉开帷幕!\n\n📍 活动信息\n· 时间:2026年11月26日(周四)12:00 入场\n· 地点:杭州市拱墅区某某LIVE\n· 普通票:158元")
        self.assertEqual([(e["title"], e["open"], e["start"], e["tags"]) for e in out], [("甲厂0571联合生日SP", "12:00", "12:30", ["生诞"])])

    def test_four_digits_before_the_name(self):
        out = self.read("星某家族小偶像\n当傲娇的兔子遇上误入旅途的你🐰\n一起享用下午茶吧🔮\n\n 幻梦茶会&1205【兔子小姐的下午茶】莫莫生日sp\n\n🕰️派对时间:12:50 入场 13:00开场\n📍派对地点:梓驿Space(朝阳门店)\n 💃🏻派对嘉宾:@甲甲团_official @乙乙团_official @丙丙团_official")
        self.assertEqual([(e["date"], e["title"], e["open"], e["start"]) for e in out], [("2026-12-05", "兔子小姐的下午茶 莫莫生日sp", "12:50", "13:00")])
        out = self.read("#某某livehouse演出预告#\n1214|ふわふわ幸せ魔法儀式 长沙 \nふわふわ幸せ魔法儀式🪄\n某某偶像日vol.25 莫莫生日SP\n长沙甜系偶像派对,赴一场粉色浪漫舞台之约\n\n某某livehouse#长沙##演出##偶像演出# 长沙·某某livehouse")
        self.assertEqual([(e["date"], e["title"]) for e in out], [("2026-12-14", "ふわふわ幸せ魔法儀式 某某偶像日vol.25 莫莫生日SP")])

    def test_groups_between_bars(self):
        out = self.read("#某某livehouse演出预告#\n1211|「某某Fes 06」地下偶像拼盘~莫莫&琉璃生日SP~\n✨某某Fes 06|长沙地下偶像拼盘来袭🎂\n8组偶像接力演出,甜酷舞台不间断\n甲甲团|乙乙团|丙丙团|丁丁团\n戊戊团|己己团|庚庚团|辛辛团……\n超多阵容一次性看够!\n\n某某livehouse#长沙##演出##偶像演出# 长沙·某某livehouse")
        self.assertEqual(out[0]["lineup"], ["甲甲团", "乙乙团", "丙丙团", "丁丁团", "戊戊团", "己己团", "庚庚团", "辛辛团"])

    def test_watching_is_free_and_only_the_meeting_costs(self):
        out = self.read("【活动情报】中秋特别场!\nIDOLDAY 某某偶像日20261125\n@某某厂 x @某某购物中心 联合主办!\n\n日期:2026.11.25\n时间:19:00\n地点:上海市闵行区某某路7388号某某购物中心3楼中庭\n\n🎫观演无料\n💰全场后特,特典会指名入场券98元(含各团队福利+小食)\n\n🎉演出阵容:\n\n19:00-19:15 甲甲团\n19:15-19:30 乙乙团\n19:30-19:50 丙丙团\n19:50-22:00 后特")
        self.assertEqual([(e["title"], e["prices"], e["tags"], e["lineup"]) for e in out], [("IDOLDAY 某某偶像日20261125", [], ["免费"], ["甲甲团", "乙乙团", "丙丙团"])])

    def test_names_in_odd_places(self):
        out = self.read("❣️本周#演出情报#~\n\n📍12月3日(四) 🌭偶像某某夜 Night Vol.07\n活动链接:网页链接\n地点:北京·梓驿 ZiYi Space\nOPEN 19:30 START 19:40\n\n📍12月5日(六)「她看了那朵花·贰拾玖」\n活动链接:网页链接\n地点:北京·DDC黄昏黎明俱乐部\n舞台时间:14:10-14:30\n特典时间:14:50-16:00(平特)")
        self.assertEqual([e["title"] for e in out], ["偶像某某夜 Night Vol.07", "她看了那朵花·贰拾玖"])
        out = self.read("🌀假期演出汇总🌀\n\n①26.12.02\nABCD FES VOL1.0 网页链接\n📍聚一场8号馆\n🎤15:05-15:30\n\n②🌀26.12.06🌀\n某某VORTEX 4TH ONEMAN LIVE ~某某临界::OMNI~with BANDSET PART\n网页链接\n📍MAO Livehouse\nOPEN 19:30 START 20:00")
        self.assertEqual([e["title"] for e in out], ["ABCD FES VOL1.0", "某某VORTEX 4TH ONEMAN LIVE ~某某临界::OMNI~"])
        out = self.read("【演出预告】\n\n12.18 「某某 IDOL LIVE.29\n 莫莫&琉璃生日SP」\n演出地址:重庆·蜚声LIVEHOUSE\n演出时间:16:20-16:40\n特典时间:终特")
        self.assertEqual([(e["title"], e["tags"]) for e in out], [("某某 IDOL LIVE.29 莫莫&琉璃生日SP", ["生诞"])])
        out = self.read("日期: 2026.11.21 星期六 无料入场\n\n地点:郑州市管城回族区某某城1F舞台处\n\n活动开始 :13:00\n(tt以文案为准)\n\n甲甲团 13:00-13:15\n乙乙团 13:15-13:35\n丙丙团 13:35-14:00\n\n特典会开始 14:40\n##某某偶像日##地下偶像##")
        self.assertEqual([(e["title"], e["start"]) for e in out], [("某某偶像日", "13:00")])

    def test_thanks_and_the_song_list(self):
        songs = "\n".join(f"{i}.某某歌{i}-甲团" for i in range(1, 9))
        self.assertEqual(self.read(f"🌙·甲团 1st Anniversary One-Man Live·🌙\n2026.11.20 at 某某剧场\n\n『感谢大家一年以来的陪伴』\n\n———セトリ———\n{songs}\n"), [])
        self.assertEqual(clean_group("@·甲甲ALPHA·"), "甲甲ALPHA")
        out = self.read("#甲团# 「甲团动物园重要活动日」\n\n💕2026.12.06 in 长沙某某LIVEHOUSE\n‼️无料入场‼️\n\n📍地点 某某LIVEHOUSE(湖南省长沙市岳麓区某某汇5F)\n🎵演出时间:15:00-15:30\n📷特典时间:16:00-18:00")
        self.assertEqual([e["venue"] for e in out], ["某某LIVEHOUSE(湖南省长沙市岳麓区某某汇5F)"])
    def test_a_pin_inside_the_name(self):
        """「单曲Momo2026生誕祭🗺️某某終電」下面才是「📍某某剧场」；「🚏场贩位置:」说的是卖东西的地方；「▽上海某某▽」「📍In 某某空间」去掉两头。"""
        self.assertEqual(find_venue("🎂2026.12.27 单曲Momo2026生誕祭🗺️某某終電\n📍广州音乐某某馆\n⏰11:40/12:00"), "广州音乐某某馆")
        self.assertIsNone(find_venue("🎶某某 2ND ANNIVERSARY\n🛒场贩信息\n📅 2026年12月6日 星期日\n🚏场贩位置:中大1号馆与2号馆检票入场处"))
        self.assertEqual(find_venue("📍In 某某空间TheSpace"), "某某空间TheSpace")
        self.assertEqual(find_venue("地点:▽上海某某 Livehouse▽"), "上海某某 Livehouse")

    def test_plain_ticket_free_and_vip_paid(self):
        names = lambda x: [(p["name"], p["price"]) for p in find_prices(x)]
        self.assertEqual(names("🎫票务信息\n【普通票务】无料\n【SVIP】349元"), [("普通票", 0), ("SVIP票", 349)])
        self.assertEqual(names("🎫:预售&现场￥39/1D".replace("￥", "¥")), [("预售票", 39), ("现场票", 39)])
        self.assertTrue(is_free("🎫票务信息\n无料\n📍某某中心"))
        out = self.read("💥 甲团三周年ONE MAN LIVE 💥\n\n ❤️‍🔥 BURNING CHAPTERS ❤️‍🔥\n \n ✨ 2026.11.26 ✨\n\n『 一瞬、全ての序章』\n\n🕖OPEN:19:15 / START:19:30\n\n📍In 某某空间TheSpace\n (北京市西城区某某胡同2号院1号楼2层01号)\n\n无料入场🆓")
        self.assertEqual([(e["title"], e["start"], e["tags"]) for e in out], [("甲团三周年ONE MAN LIVE「BURNING CHAPTERS」", "19:30", ["免费"])])

    def test_names_with_dates_and_two_lines(self):
        self.assertEqual(clean_title("某某場 2026.07.11~07.12"), "某某場")
        self.assertEqual(clean_group("乐队 Kill9"), "Kill9")
        out = self.read("#某某livehouse演出预告# \n1224|~約束のバブル~ Alpha x BetaBubble 双团演出 \n✨长沙双团Live|Alpha × BetaBubble Two Man Live\n\n🎫票务\n▫️VIP票 268r\n优先入场+双人拍立得合影\n▫️普通票 28r 仅入场\n\n#长沙livehouse# 长沙·某某livehouse")
        self.assertEqual([(e["date"], e["title"]) for e in out], [("2026-12-24", "~約束のバブル~ Alpha x BetaBubble")])
        name = "甲团 2nd Anniversary Oneman Live ~STILL WE RISE~ with BAND SET PART"
        self.assertEqual(find_title(f"2026/10/06\n\n{name}\n\n倒计时3天!"), name)
        out = self.read("「某某会番外篇其一 Anisong\n莫莫生誕祭 - Momo Birthday Special -」\n\n日期:2026.12.07\n地点:天津市南开区某某道46号 某某声空间\n时间:12:20入场 12:30开演\n\n阵容:\n@甲甲团 @乙乙团 @丙丙团")
        self.assertEqual([(e["title"], e["tags"]) for e in out], [("某某会番外篇其一 Anisong 莫莫生誕祭 - Momo Birthday Special -", ["生诞"])])

    def test_a_birthday_preview_with_a_theme(self):
        """「🦋 莫莫 🦋⏎「破 茧」⏎2026.12.09 SAT … 生日主题 … 更多演出情报,敬请期待」：生诞祭的头一张预告。"""
        rows = self.read("🦋 ┈┈┈ MOMO ┈┈┈ 🦋\n 「 破 茧 」\n 2026.12.09 WED\n「要怎样,才能唤醒一只蝴蝶呢?」\n🧱+👍抽生日主题切1张\n最先看见的,是你。\n🦋 @MOMO_甲团\n📅 2026年12月9日(水)\n✧ 更多演出情报,敬请期待。\n#甲团##starlink偶像计划#")
        self.assertEqual([(str(e["date"]), e["title"], e["tags"]) for e in rows], [("2026-12-09", "MOMO生诞祭「破茧」", ["生诞"])])
        self.assertEqual(self.read("🦋 MOMO 🦋\n「 破 茧 」\n2026.12.09 WED\n🧱+👍抽生日主题切1张\n最先看见的,是你。"), [])


    def test_two_accounts_in_a_row(self):
        """「@甲甲团_Official@乙乙团」：两个账号连着写，是两个团；「某地云朵LIVE@云朵现场(某区某路6号)」后面是它自己的账号。"""
        got = self.read("【某某Fes vol.3】\n日期:2026年12月26日\n时间:OPEN 13:00 START 13:30\n地点:大连云朵MOSH@云朵Live \n(某某区某某路6号一楼)\n参演阵容:\n@甲甲团_Official@乙乙团 @丙丙团_Official")[0]
        self.assertEqual(got["lineup"], ["甲甲团", "乙乙团", "丙丙团"])
        self.assertEqual(got["venue"], "大连云朵MOSH(某某区某某路6号一楼)")

    def test_rows_of_names_with_slashes(self):
        """一行六个团、斜杠两边都空着、正文里没写「阵容」：几毫秒就要读完（曾经一直试下去，扫描停在这条上）。"""
        t = "【某某Fes. 1226】情报公开!\n\n🏠活动地点:广州·某某里\n\n✨嘉宾:\n" + " / ".join(f"Alpha{c}eta" for c in "BCDFGHJKLMNPQRSTVWXZ") + " \n\n🎫TICKET\n早鸟票:¥18(需在11:00前兑票入场)\n预售票:¥58\n"
        slow = mock.patch.object(parser.log, "warning")
        with slow as said:
            self.read(t)
            self.read("💥" + "@甲团" * 60 + "\n12月26日 某某Fes")
            self.read("12月26日 某某Fes" + " " * 3000 + "\n" * 3000 + "广州")
        said.assert_not_called()

    def test_one_post_cannot_hold_up_the_rest(self):
        """一条帖子读太久就先跳过，后面的照常读；读完把闹钟还回去。"""
        import signal
        import time

        @parser.in_time(list, .05)
        def slow(text):
            time.sleep(2)
            return [text]

        was = signal.getsignal(signal.SIGALRM)
        with mock.patch.object(parser.log, "warning") as said:
            self.assertEqual(slow("12月26日 某某Fes"), [])
        said.assert_called_once()
        self.assertEqual((signal.getsignal(signal.SIGALRM), signal.getitimer(signal.ITIMER_REAL)[0]), (was, 0))
        self.assertEqual(parser.in_time(list)(lambda text: [text])("甲"), ["甲"])


    def test_two_days_by_four_digits(self):
        out = self.read("【Spring Fes. 1128/1129】情报公开!\n\n🏠活动地点:广州·喜邻里\n\n♥️「1128·绽放·莫莫生日Special」\n🧊「1129·~夢色~·琉璃生日Special」\n\n✨嘉宾:\n甲团 / 乙团 / 丙团\n\n🎫TICKET\n预售票:¥58\n现场票:¥78")
        self.assertEqual([(e["date"], e["title"], e["venue"], e["lineup"]) for e in out], [("2026-11-28", "Spring Fes. 绽放·莫莫生日Special", "广州·喜邻里", ["甲团", "乙团", "丙团"]), ("2026-11-29", "Spring Fes. ~夢色~·琉璃生日Special", "广州·喜邻里", ["甲团", "乙团", "丙团"])])

    def test_days_as_a_span_behind_the_account(self):
        out = self.read("【某某公演】\n12月2日-4日\nOPEN 14:00\n地点:成都市某某冰室\n出演团体:\n@甲团_official (12.2-3)\n@乙团\n@丙团_official (西安)(12.3-4)")
        self.assertEqual([(e["date"][8:], e["lineup"]) for e in out], [("02", ["甲团", "乙团"]), ("03", ["甲团", "乙团", "丙团"]), ("04", ["乙团", "丙团"])])

    def test_arrows_for_the_two_halves(self):
        e, = self.read("【某某 IDOL Fes -11.28 专场-】\n日期:2026年11月28日\n⬆️上部入场时间:13:40\n⬆️上部开演时间:14:00\n⬇️下部入场时间:17:40\n⬇️下部开演时间:18:00\n📍地点:上海市某某剧场\n🎫票价\n⬆️上部 无料入场\n⬇️下部 普通票:58元+1d")
        self.assertEqual((e["open"], e["start"], e["part"], [(p["name"], p["price"]) for p in e["prices"]]), ("13:40", "14:00", ("17:40", "18:00"), [("上部", 0), ("下部普通票", 58)]))

    def test_one_ticket_with_a_money_bag(self):
        e, = self.read("【某某FES vol.10】\n时间:2026年11月28号\nOPEN: 14:40|START: 15:00\n地点:成都市某某空间\n🎫:68💰\n转关评抽一位77💰偶活资金")
        self.assertEqual([p["price"] for p in e["prices"]], [68])

    def test_two_days_then_one_place(self):
        out = self.read("【某某FES vol.7、8】\n时间:2026年11月28号\nOPEN: 13:10|START: 13:20\n时间:2026年11月29号\nOPEN: 14:50|START: 15:00\n地点:成都市某某空间\n————————————\n\n🎫:48💰\n🎁票种福利:入场送特典券*1\n链接在评论区\n\n▼ 扩散福利\n转关评抽一位77💰偶活资金")
        self.assertEqual([(e["date"][8:], e["start"], e["venue"], [p["price"] for p in e["prices"]]) for e in out], [("28", "13:20", "成都市某某空间", [48]), ("29", "15:00", "成都市某某空间", [48])])

    def test_this_show_is_also_in_the_season_list(self):
        out = self.read("💞某某夜 2026 堂堂回归\n联合@某某空间 特别呈现——\n\n🌭某某夜IdolNight Vol.02~专场~✨\n📍北京·某某空间\n📆:2026年11月26日(四)\n⏰:18:50入场/19: 10开演/21:00特典\n💞本期特邀嘉宾团体:@甲团_Official 、@乙团_Official\n\n📆本季日程:\n11月26日(四)\n12月3日(四)\n12月10日(四)\n*有微调可能,以后续单场宣传为准")
        self.assertEqual([e["date"] for e in out], ["2026-11-26", "2026-12-03", "2026-12-10"])
        self.assertEqual((out[0]["title"], out[0]["open"], out[0]["start"], out[0]["lineup"]), ("某某夜IdolNight Vol.02~专场~", "18:50", "19:10", ["甲团", "乙团"]))
        self.assertEqual([e["start"] for e in out[1:]], [None, None])

    def test_the_hall_under_live(self):
        e, = self.read("【某某NIGHT Vol.01】\n🦖DATE:2026年11月28日\n🦖LIVE:某某LIVEHOUSE科学城店\n🦖OPEN 18:30 START 19:00\n🦖参演阵容:\n@甲团_Official (限定)\n@乙团_official_ 【Mini BandSet】\n@丙团")
        self.assertEqual((e["venue"], e["lineup"]), ("某某LIVEHOUSE科学城店", ["甲团", "乙团", "丙团"]))

    def test_a_party_named_after_a_day(self):
        e, = self.read("秋风渐起\n\n✨1128相约七夕🌙\n\n🕰️派对时间:18:30 入场 18:40开场\n📍派对地点:北京某某Space\n💃🏻派对嘉宾:@甲团_official @乙团_Official")
        self.assertEqual((e["date"], e["title"], e["open"], e["start"]), ("2026-11-28", "相约七夕", "18:30", "18:40"))

    def test_trimmings_around_a_name(self):
        for raw, want in (("【某某Rock新情报公开!】", "某某Rock"), ("『 👑某某の革命 Vol.17~光の軌跡 ✨·̩͙ 』", "某某の革命 Vol.17~光の軌跡")):
            e, = self.read(f"{raw}\n11/28(SAT)\nOPEN 13:45 / START 14:00\n会场:某某LIVEHOUSE\n参演团体\n甲团/乙团/丙团")
            self.assertEqual(e["title"], want)

    def test_two_teams_in_the_name_only(self):
        """没有另写名单的「甲 × 乙 Two Man」：就是这两家，至少一家是认得的。"""
        with mock.patch.object(parser, "_homes", lambda: {"甲团": "1"}):
            for raw, want in (("甲团 × 乙乙 2Man Live", ["甲团", "乙乙"]), ("丙丙x甲团 双团演出", ["丙丙", "甲团"]), ("《秋游》~甲团 X 乙乙 First 2man", ["甲团", "乙乙"]), ("丙丙 × 丁丁 Two Man Live", []), ("甲团 × 某某商场 新年演出", [])):
                out = self.read(f"【活动情报解禁】\n{raw}\n\n11 / 28\n⏰OP 18:30 / ST 19:00\n📍某某剧场\n\n⚠️本番环节禁止摄影录像录音")
                self.assertEqual([e["lineup"] for e in out], [want], raw)

    def test_two_halls_sell_their_own_tickets(self):
        """两个会场各卖各的票：票名带上是哪边的；两边通用的另算一种。"""
        head = "【某某Fes 9.0 双会场】\n时间:2026.11.28\n地址:\n上海市长宁区某某宫三楼 甲空间\n上海市长宁区某某路1号 乙馆\n🎫票务信息:\n"
        for raw in ("甲空间 预售 68¥ | 现场 ¥88\n乙馆 预售 58¥ | 现场 ¥78\n双会场 均 98¥", "甲空间预售🎫:💰68\n甲空间现场🎫:💰88\n乙馆预售🎫:💰58\n乙馆现场🎫:💰78\n双会场通票🎫:💰98"):
            e, = self.read(head + raw)
            self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("甲空间预售票", 68), ("甲空间现场票", 88), ("乙馆预售票", 58), ("乙馆现场票", 78), ("双会场通票", 98)])
        e, = self.read(head + "单人 预售 68¥ | 现场 ¥88\n双人 预售 128¥ | 现场 ¥168")
        self.assertEqual(len([p for p in e["prices"] if "空间" in p["name"]]), 0)

    def test_rounds_of_a_contest(self):
        """街舞赛的「检录」「海选」「晋级赛」是赛程，不是一个个团。"""
        rows = "📅时间:12.06\n13:00-14:30 HIPHOP少儿海选\n13:30-14:30 POPPING检录入场\n15:00-16:30 POPPING少儿海选\n16:30-20:00 晋级赛至决赛"
        self.assertEqual([e["lineup"] for e in parser.parse_post(rows, dt.datetime(2026, 12, 1, 12), None, (), True, False) if e["lineup"]], [])

    def test_only_here_on_that_day(self):
        """「@甲团_official (5.23)」「@乙团 (某地) 【11.21】」：只来标着的那一天；别的没标的两天都来。"""
        text = "【某某 LIVE Vol.01&Vol.02】\n🕰️活动时间:2026.11.21\nOpen: 11:30 Start: 11:40\n🕰️活动时间:2026.11.22\nOpen:12:00 Start:12:20\n📍活动地点:某某剧场\n🎶演出团体:\n@甲团_Official (上海)\n@乙团 (成都) 【11.21】\n@丙团_Official 【11.22】\n@丁团_official\n@戊团_official (11.21)\n@丁团_official 两周年sp(11.21)"
        self.assertEqual([e["lineup"] for e in self.read(text)], [["甲团", "乙团", "丁团", "戊团"], ["甲团", "丙团", "丁团"]])
        text = "某某音响展,我们联合某某为OTA们呈现秋日游乐园\n🗓11月21日 OPEN 19:20 START 19:30\n🗓11月22日 OPEN 17:50 START 18:00\n📍某某产业园\n参演团体:\n@甲团 (22)@乙团_official (21-22)@丙团_Official-(21)@丁团 (21-22)"
        self.assertEqual([(e["title"], e["lineup"]) for e in self.read(text)], [("秋日游乐园", ["乙团", "丙团", "丁团"]), ("秋日游乐园", ["甲团", "乙团", "丁团"])])

    def test_coupons_are_not_a_show(self):
        """「双11钜惠」「特典券使用期限:11月21日 至 1月24日」：卖券的，不是演出。"""
        text = "✨【某某双11狂欢钜惠】✨\n🎫某某通用券:50元/张\n🎫限购数量:共1111张\n参与团体:\n@甲团_Official\n@乙团_Official\n上架时间:2026年11月20日 20:00-2026年11月22日 12:00\n📌注:\n1、本次活动专属通用特典券使用期限:2026年11月22日 至 2027年1月24日\n2、本地可从11月22日之后场次进行手渡"
        self.assertEqual(self.read(text), [])

    def test_noon_and_night_by_name(self):
        """「午场|Open…」一段，「晚场|『某某』某某生日专场」又一段，地址写在最后：两场，名单只是午场的。"""
        for night in ("晚场|『某某手册』莫莫生日专场\nOpen 16:40 & Start 17:10\n注:VIP入场时间为16:40", "晚 场 莫莫生日『某某手册』专场\n演出时间:2026年11月28日 OPEN 16:40 START 17:10"):
            text = "【某某北京vol.41】\n⏰演出时间:\n2026.11.28(周六)\n午场|Open 11:00 & Start 11:15\n参演嘉宾名单:\n甲团/乙团/丙团/丁团\n\n🕑冷餐会时间:13:30-15:00\n📍冷餐会地点:某某屋顶花园\n\n" + night + "\n\n📍演出地址:\n某某剧场(北京市西城区某某街1号)\n开票平台:秀动"
            got = self.read(text)
            self.assertEqual([(e["day"], e["open"], e["start"], len(e["lineup"]), e["venue"]) for e in got], [("日场", "11:00", "11:15", 4, "某某剧场(北京市西城区某某街1号)"), ("夜场", "16:40", "17:10", 0, "某某剧场(北京市西城区某某街1号)")], night)
            self.assertIn("某某手册", got[1]["title"])

    def test_each_day_has_its_hall(self):
        """「演出时间:」下面两行日期，「演出地址:」下面「Day1:…」「Day2:…」：各在各的场地；「三人🎫:240」也是一档票。"""
        text = "【某某 GuangZhou Fes Vol.1】\n⏰演出时间:\n2026.11.21(周六)|Open 11:30 & Start 12:00\n2026.11.22(周日)|Open 11:30 & Start 12:00\n\n📍演出地址:\nDay1:某某剧场(太古仓店)\nDay2:某某剧场(中大店)\n\n🎫票务信息:\n普通🎫:90\n现场🎫:110\n三人🎫:240\n\n👤演出团体:\n甲团\n乙团\n丙团"
        got = self.read(text)
        self.assertEqual([(e["date"], e["venue"]) for e in got], [("2026-11-21", "某某剧场(太古仓店)"), ("2026-11-22", "某某剧场(中大店)")])
        self.assertEqual([p["price"] for p in got[0]["prices"]], [90, 110, 240])

    def test_what_it_costs_again(self):
        """价钱的几种写法：饮品含在票里、写在说明后面、两天两个价、日夜场的 VIP。"""
        head = "【某某 LIVE Vol.2】\n2026年11月28日(周六)\nOPEN 13:20 START 13:40\n地点:某某剧场\n"
        for line, want in (("🎫饮品自选1D 68元", [68]), ("优先票:优先入场+ 猫/犬头饰 ¥98\n普通票:可可爱爱 ¥58", [98, 58]), ("🎫票务信息:\n1️⃣普通票:无料\n2️⃣甲团&乙团特别票✨:💰88", [0, 88]), ("日场VIP票: 328元\n夜场VIP票: 258元", [328, 258])):
            self.assertEqual([p["price"] for p in self.read(head + line)[0]["prices"]], want, line)
        for line, free in (("票价:\n无料+1D", True), ("所有活动全部无料", True), ("应届考生可凭准考证(需核对身份信息)免费入场。\n开票平台:秀动", False)):
            self.assertEqual("免费" in self.read(head + line)[0]["tags"], free, line)
        text = "【某某企划VOL.17】\n11月21日 11月22日\n地点:某某剧场\n票价:\n预售\n¥78(DAY1)\n¥68(DAY2)\n阵容:\n甲团/乙团/丙团"
        self.assertEqual([[p["price"] for p in e["prices"]] for e in self.read(text)], [[78], [68]])

    def test_slogans_around_the_name(self):
        """「阵容第四弹|某某 2026嘉年华 优质团体参演扩容中!」「某某 vol.46 全场无料」：只留演出名；「关注 @某某,第一时间…」不是参演团体。"""
        rest = "\n日期:2026年11月28日\n地点:某某剧场\n参演团体:\n@甲团_official\n@乙团_official\n@丙团_official\n\n👉 关注 @某某_LIVE,第一时间获取阵容更新和观演攻略"
        for head, want in (("【阵容第四弹|ALPHA上海 2026夏日嘉年华 国内优质偶像团体参演扩容中!】", "2026夏日嘉年华"), ("#某某地下会议# vol.46 全场无料", "某某地下会议 vol.46"), ("🔔全场无料入场 周四某某地偶夜|521限定场", "周四某某地偶夜|521限定场"), ("🔔某某 LIVE Vol.01&Vol.02 正式官宣定档🔔", "某某 LIVE Vol.01&Vol.02"), ("🧸某某 · 六一Tea Time🧸紧急开催!", "某某 · 六一Tea Time")):
            e = self.read(head + rest)[0]
            self.assertTrue(e["title"].endswith(want), (e["title"], want)); self.assertNotIn("弹", e["title"]); self.assertEqual(e["lineup"], ["甲团", "乙团", "丙团"], head)

    def test_headings_and_staff_in_the_list(self):
        """「⭐ 特邀主持」「⭐ 现场 STAFF」下面是工作人员；「出席团体及出场顺序:」是小标题；「莫莫毕业SP@莫莫momo_丙团」是丙团的人。"""
        text = "【某某游园会】\n🕒活动时间:2026.11.28\n📍活动地点:某某剧场\n本次活动🔥免票入场🔥\n🎊本次到场阵容\n⭐ 特邀嘉宾\n甲团、乙团\n⭐ 特邀女团\n丙团、丁团\n⭐ 特邀主持\n莫莫\n⭐ 现场 STAFF\n阿甲、老乙、小丙"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲团", "乙团", "丙团", "丁团"])
        text = "【某某Tea Time】\n2026.11.28|OPEN 15:35 START 15:40\n📍某某剧场\n🍰出席团体及出场顺序:甲团/乙团/丙团/丁团\n🎫无料进场"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲团", "乙团", "丙团", "丁团"])
        text = "【某某 Live Vol.27】\n「 莫莫毕业SP 」\n⏰演出时间:2026年11月28日\n📍演出地点:某某剧场\n👤参演团体:\n甲团Alpha_(新)@甲团Alpha_\n乙团(限定团)\n丙团Gamma@丙团Gamma_official\n丁团@丁团_Official\n莫莫毕业SP@莫莫momo_丙团Gamma"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲团Alpha", "乙团", "丙团Gamma", "丁团"])

    def test_the_second_one_is_put_off(self):
        """一帖两场，后面那场「🗓️延期 📍某地·待定」：前面这场照常，票价、嘉宾都不是它的；「📍某地」下面才是演出名。"""
        text = "【@莫莫-甲团 2026生日特别LIVE情报公开】\n\n🗓️11/28(六)\n📍上海·某某广场L5\n甲团户外mini ONEMAN LIVE\n🎆~莫莫生诞前夜~🎆\nOPEN 18:30 START 19:00\n🎫入场无料\n\n🗓️延期\n📍上海·待定\n某某 GAME\n&\n莫莫 Birthday Special\nOPEN ???START???\nGUEST\n@乙团_official\n@丙团_official\nTICKET\nVIP票:¥160 优先入场\n普通票:¥100"
        e, = self.read(text)
        self.assertEqual((e["title"], e["venue"], e["prices"], e["lineup"], e["status"], "免费" in e["tags"]), ("甲团户外mini ONEMAN LIVE", "上海·某某广场L5", [], [], None, True))

    def test_doors_between_two_clocks(self):
        """「⏰️入场时间⏰️10:30地偶演出时间12:00」；前半场放歌跳舞、后半场才是演出：取后半场的；「🔗 购票:22:30 微店」是当晚。"""
        text = "【718双日无料信息】\n1️⃣11月28日:【某某动漫嘉年华】\n参演团体:@甲团_Official @乙团_Official\n⏰️入场时间⏰️10:30地偶演出时间12:00"
        self.assertEqual([(e["open"], e["start"], "免费" in e["tags"]) for e in self.read(text)], [("10:30", "12:00", True)])
        text = "#某某地下会议# vol.46\n日期:11月28日(周六)\n📍地点:某某剧场\n\n📢前半场|无料入场Anikura\n入场:12:30\n演出:13:00-14:00\n\n🌟后半场|无料Live演出\n入场:14:15\n开演:14:30\n🎤参演阵容\n甲团\n乙团\n丙团"
        self.assertEqual([(e["open"], e["start"]) for e in self.read(text)], [("14:15", "14:30")])
        text = "AfterLive 开催!\n📅时间:11月28日(周六):\n📍地点:某某剧场\n🎫入场券:50元/张\n🔗购票:22:30 微店"
        self.assertEqual(self.read(text)[0]["sale_at"], "2026-11-20T22:30")


class OldNotices(unittest.TestCase):
    """第三十一轮盲考里读错过的主催帖。"""

    def read(self, text, at=dt.datetime(2026, 11, 20, 12)):
        return parser.parse_post(text, at, None, (), True, True)

    HEAD = "【某某 LIVE Vol.2】\n2026年11月28日(周六)\nOPEN 13:20 START 13:40\n地点:某某剧场\n"

    def test_a_team_with_a_shout_in_its_name(self):
        """「甲团/Re:乙团!/丙团」：团名最后的感叹号不挡着整行名单；「/甲团广州)/」漏了左括号。"""
        self.assertEqual(self.read(self.HEAD + "甲团Alpha / 乙团 / 丙团 / Re:Beta! / 丁团 / 戊团")[0]["lineup"], ["甲团Alpha", "乙团", "丙团", "Re:Beta!", "丁团", "戊团"])
        self.assertEqual(self.read(self.HEAD + "参演团体:\n甲团/乙团广州)/丙团/丁团")[0]["lineup"], ["甲团", "乙团", "丙团", "丁团"])

    def test_notes_behind_the_team(self):
        """「甲团(仅15:00-16:00平特)」「【平特】」「(小分队)」「甲团毕业SP」「@Alpha-莫莫 生日sp」都不是另外一家。"""
        for rows, want in (("甲团(仅15:00-16:00平特)\n乙团 (平特 1300-1430)\n丙团\n丁团", ["甲团", "乙团", "丙团", "丁团"]),
                           ("@甲团_Official (小分队)\n@乙团_Official\n@丙团_Official", ["甲团", "乙团", "丙团"]),
                           ("甲团/乙团/丙团/丁团/甲团毕业SP/丁团 SP", ["甲团", "乙团", "丙团", "丁团"])):
            self.assertEqual(self.read(self.HEAD + "参演团体:\n" + rows)[0]["lineup"], want, rows)
        self.assertEqual(self.read("【某某 LIVE Vol.2】\n2026年11月28日(周六)\nOPEN 13:20 START 13:40\n地点:某某剧场\n@甲团_Official \n@乙团_Official \nGUEST.@丙团_Official @丁团_Official")[0]["lineup"], ["甲团", "乙团", "丙团", "丁团"])

    def test_what_the_ticket_costs(self):
        """「V I P🎫:💰198」「VIP💰188:含…」「女性/学生/新规:¥25」「🎫无料+赠送1D」「门票:现场售票58元」。"""
        for rows, want in (("V I P🎫:💰198\n普通票:💰68", [198, 68]), ("VIP💰188:含优先入场、拍立得*1\n普通💰58:普通入场", [188, 58]), ("普通票:¥50\n女性/学生/新规:¥25", [50, 25]), ("🎫无料+赠送1D\n🎫VIP 198", [0, 198]), ("门票:现场售票58元", [58])):
            self.assertEqual([p["price"] for p in self.read(self.HEAD + rows)[0]["prices"]], want, rows)
        e = self.read(self.HEAD + "🎫票价:\n穿着某某t恤入场无料(数量有限)【已完售】\n普通票 ¥100\nVIP票 ¥198")[0]
        self.assertNotEqual(e["status"], "soldout")
        self.assertIn("免费", self.read(self.HEAD + "无料演出,免费入场\n见面会入场,现场58R")[0]["tags"])

    def test_when_the_tickets_go_up(self):
        """「🛒 秀动 11月23日 20:00 上架」「🎫票务11/22 20:00上架秀动」「秀动 🔍 某某」下一行「上架时间 11月24日 18:00」；「预售时间」跨到第二行。"""
        for rows, want in (("🛒 秀动 11月23日 20:00 上架", "2026-11-23T20:00"), ("🎫票务11/22 20:00上架秀动", "2026-11-22T20:00"), ("秀动 🔍 某某 LIVE\n上架时间 11月24日 18:00", "2026-11-24T18:00")):
            self.assertEqual(self.read(self.HEAD + rows)[0]["sale_at"], want, rows)
        self.assertEqual([e["date"] for e in self.read(self.HEAD + "⏰预售时间:11月21日-21:00-\n~11月25日-12:00-")], ["2026-11-28"])

    def test_other_days_in_the_notice(self):
        """「转发评论抽12.14某某拼门票两张」「女性购票政策也从11.8开启」「十一月八日开票」：说的都不是哪天演出；「政策细则:」下面几行不是演出名。"""
        text = "【十一月二十日开票】\n 转发评论抽12.14某某拼门票两张\n女性购票政策也从11.21开启\n政策细则:\n女性购正价票可额外带另一名女性入场\n1️⃣要求同时入场,一同检票带手环。\n\n演出阵容:\n@甲团Alpha \n@乙团Beta \n@丙团Gamma \n\n演出时间:11月28日下午一点半\n\n地址:某某大家庭4楼"
        e, = self.read(text)
        self.assertEqual((e["date"], e["start"], e["lineup"]), ("2026-11-28", "13:30", ["甲团Alpha", "乙团Beta", "丙团Gamma"]))
        self.assertNotIn("女性", e["title"]); self.assertNotIn("政策", e["title"])

    def test_the_day_is_only_in_the_name(self):
        """「【某某 Fes. 1128】情报公开!」日子只写在名字里；「11月28日⏎▪️Day1 某某 Livehouse」「2026.11.28(六) 某某Livehouse」写的是场地。"""
        e, = self.read("【某某 Fes. 1128】情报公开!\nOPEN 13:20 START 13:40\n地点:某某剧场\n参演团体:\n甲团/乙团/丙团")
        self.assertEqual((e["date"], e["venue"]), ("2026-11-28", "某某剧场"))
        for rows in ("11月28日\n▪️Day1 某某 Livehouse", "2026.11.28(六) 某某 Livehouse"):
            self.assertEqual([(e["date"], e["venue"]) for e in self.read("【某某 LIVE Vol.2】\n" + rows + "\n参演团体:\n甲团/乙团/丙团")], [("2026-11-28", "某某 Livehouse")], rows)

    def test_each_day_has_its_own(self):
        """「2026.11.28 12:00⏎2026.11.29 12:30」一天一个开演；「「甲 x 乙 Live」&「某某 Vol.14」」DAY1、DAY2 各有各的名字；别的日子的生日不算这天的。"""
        got = self.read("【某某 LIVE Vol.2】\n演出时间:\n2026.11.28 12:00\n2026.11.29 12:30\n地点:某某剧场\n参演团体:\n甲团/乙团/丙团")
        self.assertEqual([(e["date"], e["start"]) for e in got], [("2026-11-28", "12:00"), ("2026-11-29", "12:30")])
        got = self.read("🎀「甲团 x 乙团 2man LIVE」&「某某检查点 Vol.14」情报公开!\n\nDAY1\n时间:2026年11月28日\nOPEN 13:00 START 13:30\n地点:某某剧场\n\nDAY2\n时间:2026年11月29日\nOPEN 14:00 START 14:30\n地点:某某俱乐部\n")
        self.assertEqual([(e["date"], e["title"]) for e in got], [("2026-11-28", "甲团 x 乙团 2man LIVE"), ("2026-11-29", "某某检查点 Vol.14")])

    def test_upper_and_lower_half(self):
        """「上部:「某某」莫莫生日SP」「下部:「某某」琉璃生日SP」各有名单、时间、票价，「上下部通票」两边都有；「11.28 上午场:「…」」「下午场」也是。"""
        text = "【双部连续开催】\n2026年11月28日\n地点:某某剧场\n\n❄️上部:「雪之章」莫莫生日SP\n入场12:00 开演12:30\n参演团体:甲团/乙团/丙团\n\n🐱下部:「猫之章」琉璃生日SP\n入场17:00 开演17:30\n参演团体:丁团/戊团/己团\n\n🎫票价\n【上部】\n预售票:68元\n\n【下部】\n预售票:88元\n\n上下部通票:128元"
        got = self.read(text)
        self.assertEqual([(e["day"], e["start"], e["lineup"], [p["price"] for p in e["prices"]]) for e in got], [("第一部", "12:30", ["甲团", "乙团", "丙团"], [68, 128]), ("第二部", "17:30", ["丁团", "戊团", "己团"], [88, 128])])
        got = self.read("【某某 LIVE Vol.2】\n2026年11月28日\n地点:某某剧场\n时间:OP 12:00 ST 12:30 (昼)\n时间:OP 17:30 ST 18:00 (夜)\n参演团体:\n甲团/乙团/丙团")
        self.assertEqual([(e["open"], e["start"]) for e in got], [("12:00", "12:30"), ("17:30", "18:00")])

    def test_only_a_bus_or_a_tour(self):
        """「某某交通指南正式发布」卖车票；「韩国远征行程汇总」是几个团各去哪：都不是一场演出。"""
        for head in ("【某某嘉年华交通指南正式发布】", "11.28~11.30韩国远征行程汇总"):
            self.assertEqual(self.read(head + "\n2026年11月28日\nOPEN 13:20 START 13:40\n地点:某某剧场\n参演团体:\n甲团/乙团/丙团"), [], head)

    def test_the_slogan_is_not_the_name(self):
        """「【两日演出时间表今日发布】」…「@ 某某 2026嘉年华(某地站)」：演出名在正文里；「某某演出11.28来啦」「本周某某无料地偶活动出炉」。"""
        rest = "\n2026年11月28日\nOPEN 13:20 START 13:40\n地点:某某剧场\n参演团体:\n甲团/乙团/丙团"
        for head, want in (("【两日演出时间表今日发布】\n距离 @ 某某 2026夏日嘉年华(某地站) 还有三天", "某某 2026夏日嘉年华(某地站)"), ("⭐11月28日 某某检查点SP4.0⭐\n莫莫&琉璃特别篇", "某某检查点SP4.0"), ("名称 : 〈某某花火之夜〉", "某某花火之夜")):
            self.assertEqual(self.read(head + rest)[0]["title"], want, head)

    def test_star_is_not_start(self):
        """「Chosen-Star」下一行「14:30-14:50 乙团」：不是 START 14:30；「13:15@某某酱 解散sp」还是那一家。"""
        e, = self.read("2026年11月28日 免费观演\n地点:某某剧场\n\n演出阵容:\n13:30-13:50 甲团\n14:10-14:30 Chosen-Star\n14:30-14:50 乙团\n14:50-15:10 丙团")
        self.assertEqual((e["start"] in (None, "13:30"), e["lineup"]), (True, ["甲团", "Chosen-Star", "乙团", "丙团"]))
        e, = self.read("【某某 LIVE Vol.2】\n2026年11月28日12:30开场\n地点:某某剧场\n 参演团队 \n12:45@甲团Alpha \n13:00@乙团_Beta \n13:15@某某甜辣酱 解散sp\n13:40@丙团_offical ")
        self.assertIn("某某甜辣酱", e["lineup"]); self.assertEqual(len(e["lineup"]), 4)

    def test_her_birthday_round(self):
        """「某某检查点vol.10⏎莫莫&琉璃生日回」：名单里「@莫莫1128生日sp加载中」「@琉璃Ruri_甲团」是这两位；「特别感谢」下面的不是参演；「生日LIVE & 周边情报」不是演出名。"""
        text = "11月28日 某某检查点vol.10\n莫莫&琉璃生日回\n[活动时间]\n2026年11月28日 OPEN 12:40 START 13:00\n[活动地点]\n某某剧场\n[参演团体]\n@甲团_Official @乙团_Official @莫莫1128生日sp加载中 @琉璃Ruri_甲团 @丙团_Official"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲团", "乙团", "丙团"])
        text = self.HEAD + "参演团体:\n甲团/乙团/丙团\n————\n🙏 特别感谢\n✨ 事务所:@某某社 \n参演艺人:@莫莫-某某社- 、@琉璃-某某社 \n"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲团", "乙团", "丙团"])
        for head, want in (("*☆.。|生日LIVE & 周边情报| ‧₊⁺\n 🪽莫莫Momo·2026生誕祭🪽", "莫莫Momo·2026生誕祭"), ("❦ \u08e8 Aesthetic Doll \u08e8 ❦莫莫2026生诞祭", "Aesthetic Doll 莫莫2026生诞祭"), ("某某偶像日K.F.C 【 Guangzhou Vol.17 中秋主题 】", "某某偶像日K.F.C Guangzhou Vol.17 中秋主题")):
            self.assertEqual(" ".join(self.read(head + "\n2026年11月28日\nOPEN 13:20 START 13:40\n地点:某某剧场")[0]["title"].replace("【", " ").replace("】", " ").split()), want, head)

    def test_over_and_next(self):
        """「某某Festival.VOL7⏎顺利结束!」下面只写着「下次战斗:⏎2027.1月2-3❓ 某地」：不是两场 VOL7；「统一在12月7日本场活动正式兑现」不是另一场。"""
        text = "本次由@甲团_Official 举办的\n 🪽莫莫2026生诞祭🪽\n &\n 👊🏻某某Festival.VOL7👊🏻\n \n顺利结束!\n\n感谢每一位观众的到场和热情应援!\n\n期待下次见面!\n\n下次战斗👊🏻:\n2026.12月❓\n2026.12.17🍞🎂\n2027.1月2-3❓🗡🎂 昆明"
        self.assertEqual(self.read(text), [])
        text = "【某某Echo Live Vol.19】\n13:50-14:00 入场\n14:00-14:20 甲团\n14:20-14:40 乙团\n14:40-15:00 丙团\n⏰演出时间:2026年11月28日\n📍演出地点:某某未来俱乐部\n📍指名投票福利规则\n✨所有排名福利,统一在12 月 7 日本场活动正式兑现呈现!"
        self.assertEqual([e["date"] for e in self.read(text)], ["2026-11-28"])

    def test_front_and_back(self):
        """同一天同一处两场，各有名字、时间：「前场参与嘉宾(按首字母顺序):…」「后场参与嘉宾(按首字母顺序):…」。"""
        text = "❀某某幼稚园❀\n2026年11月28日@某某俱乐部\n入场:10:45 开场:10:55\n前场参与嘉宾(按首字母顺序):甲团 / 乙团 / 丙团\n\n再登楼·第二层\n2026年11月28日@某某俱乐部\n入场:14:25 开场:14:35\n后场参与嘉宾(按首字母顺序):丁团 / 戊团 \n演出地点:某某街39号地下一层·某某俱乐部\n\n游园会时间:11:10 - 15:30\n\n票务链接:网页链接"
        self.assertEqual([(e["title"], e["day"], e["open"], e["start"], e["end"], e["lineup"]) for e in self.read(text)],
                         [("某某幼稚园", "第一部", "10:45", "10:55", None, ["甲团", "乙团", "丙团"]), ("再登楼·第二层", "第二部", "14:25", "14:35", None, ["丁团", "戊团"])])

    def test_two_halls_one_ticket(self):
        """「开场时间:⏎🌲13:15 某某剧场(一号馆)⏎☀️14:00 …(二号馆)」：按先开的算；「入场:2026年11月28日 13:15/开演:13:30」。"""
        for when in ("时间:2026.11.28(周六)\n\n开场时间:\n🌲13:15 某某剧场(一号馆)\n☀️14:00 某落剧场(二号馆)\n开演时间:\n🌲13:30 某某剧场(一号馆)\n☀️14:20 某落剧场(二号馆)", "🕰入场:2026年11月28日 13:15/开演:13:30"):
            e, = self.read("某某 IDOL Fes -11.28场-\n" + when + "\n地点:某某剧场\n预售票:78元")
            self.assertEqual((e["date"], e["open"], e["start"]), ("2026-11-28", "13:15", "13:30"), when)

    def test_two_days_before_a_bar(self):
        """「11.28-29|某某偶像日&某某IDOL LIVE」；「11.28日某某工厂与@某某bar 一起…」下面「派对时间:12:00入场 12:10开场」。"""
        got = self.read("#某某livehouse演出预告# \n11.28-29|某某偶像日&晚安IDOL LIVE \n偶像党速集合!两日场官宣啦🥳\n\n🔥阵容亮点\n甲团、乙团、丙团…\n地点:某某剧场")
        self.assertEqual([(e["date"], e["title"]) for e in got], [("2026-11-28", "某某偶像日&晚安IDOL LIVE"), ("2026-11-29", "某某偶像日&晚安IDOL LIVE")])
        e, = self.read("Hallo Autumn\n11.28日某某工厂与@某某bar 一起和你再过一遍秋天~\n\n🕰️派对时间:12:00入场 12:10开场\n📍派对地点:山东·青岛@某某bar\n💃🏻派对嘉宾:@甲团_official @乙团 @丙团-official")
        self.assertEqual((e["date"], e["open"], e["start"], e["lineup"]), ("2026-11-28", "12:00", "12:10", ["甲团", "乙团", "丙团"]))

    def test_the_shout_is_not_the_name(self):
        """「【宣喽宣喽】」「【11月28日!11月28日!】」下面才是「某某周常拼」「『某某之夜』」「暨莫莫生日拼盘」；下一行的馆名也要。"""
        rest = "演出时间:\n11月28日下午 13:00 \n🌎演出地址🌏\n某某中街某某百货大家庭4层\n整点现场某某.Livehouse\n参演团队:\n@甲团_Official \n@乙团 \n@丙团"
        for head, want in (("【宣喽宣喽】\n 转抽3张四月门票27号开 \n某某House周常拼\n暨莫莫生日拼盘\n", "某某House周常拼 暨莫莫生日拼盘"), ("【11月28日!11月28日!】\n 转评抽3张门票 \n某某House周常拼\n『倒数日:月圆之夜』\n暨莫莫Momo生日拼盘\n", "某某House周常拼「倒数日:月圆之夜」暨莫莫Momo生日拼盘")):
            e, = self.read(head + rest)
            self.assertEqual((e["title"], e["venue"], e["tags"]), (want, "整点现场某某.Livehouse(某某中街某某百货大家庭4层)", ["生诞"]))

    def test_small_things_around_the_name(self):
        """「某某 Vol.01 ✨ 演出情报」「\\\\甲团! 定期公演」「某某见面会11月28号场次来啦」「以「NEXUS」为名」「2026/11/28(六) ❤️莫莫2026生诞祭❤️」。"""
        rest = "\n2026年11月28日\nOPEN 13:20 START 13:40\n地点:某某剧场\n参演团体:\n甲团/乙团/丙团"
        for head, want in (("✨ Angel Land Vol.01 ✨ 演出情报", "Angel Land Vol.01"), ("【某某活动情报解禁】\n\n以「NEXUS」为名,\n连接声音与情绪的交汇点。\n\n某某 NEXUS LIVE Vol.01", "某某 NEXUS LIVE Vol.01"), ("某某地偶见面会11月28号场次来啦 \n宝子们,又是一个月不见", "某某地偶见面会")):
            self.assertEqual(self.read(head + rest)[0]["title"], want, head)
        e, = self.read("#甲团# 本周活动情报!♪\n2026/11/28(六) ❤️莫莫Momo 2026生诞祭 ❤️\n 『 爱上你万岁 』\n网页链接\n✳️ 广州· 某某 Livehouse")
        self.assertEqual(e["title"], "莫莫Momo 2026生诞祭「爱上你万岁」")
        e, = self.read("🤍莫莫2026生诞祭🤍\n 应援拍立得贩售启动\n\n 「某某梦舍」\n文/@莫莫Momo-甲团 \n喧嚣市井的幽深暗巷里,藏着梦舍。\n\n🗓️2026年12月20日\n🤍详情将在日后解禁…")
        self.assertEqual(e["title"], "莫莫2026生诞祭「某某梦舍」")

    def test_names_right_below(self):
        """「某某定期公演VOL.6」下一行「甲团 X 乙团」；「出演者|@甲团_Official 全员」；「11.29 in 某某幻界」下面一行一个 @。"""
        with mock.patch.object(parser, "_homes", lambda: {"甲团": "1"}):
            e, = self.read("「某某夜影」定期公演VOL.6\n甲团 X 乙团Beta \n开场嘉宾:小野\n\n演出地点:某某广场一层 某某剧场\n演出时间:2026.11.28\n入场时间:19:30\n开演时间:19:45")
        self.assertEqual(e["lineup"], ["甲团", "乙团Beta"])
        with mock.patch.object(parser, "_homes", lambda: {"甲团alpha": "1"}):
            e, = self.read("Angel Land Vol.01\n✨ 出演者|@甲团Alpha_Official 全员\n✨ 演出日期|2026.11.28\n✨ 入场时间|19:30 ✨ 开场时间|19:50\n✨ 演出地点|某某剧场")
        self.assertEqual(e["lineup"], ["甲团Alpha"])
        got = self.read("本周某某相关演出情报:\n网页链接\n11.28 in 武汉万达元气幻界\n@甲团公式 \n@乙团_official \n@丙团Xx \n\n11.29 in 武汉万达元气幻界\n@乙团_official \n@丙团Xx \n\n电切链接🔽🔽")
        self.assertEqual([(e["title"], e["lineup"]) for e in got], [("未命名场次", ["甲团公式", "乙团", "丙团Xx"]), ("未命名场次", ["乙团", "丙团Xx"])])

    def test_prices_the_other_way_round(self):
        """「268 VIP|优先入场」「普通入场|无料」；「🎫TICKET…」「🛒GOODS…」下面单独一段「⏰开售时间」。"""
        e, = self.read("某某 LIVE Vol.01\n2026年11月28日\n19:00 OPEN|19:20 START\n地点:某某剧场\n🎫票务信息\n268 VIP|优先入场 + 首场限定T恤\n普通入场|无料")
        self.assertEqual([(p["name"], p["price"]) for p in e["prices"]], [("VIP票", 268), ("普通票", 0)])
        e, = self.read("🔥「甲团 2nd Anniversary Live」情报公开🔥\n\n🗓活动日程:11月28日(SAT.)\n🏠活动地点:某某剧场\n\n🎫TICKET\n「VIP」128元\n1、优先入场\n\n🛒GOODS\n「2周年主题T恤」98元\n(其他周边敬请期待)\n\n⏰开售时间\n11月21日15:00-11月23日14:00\n\n🔗购买方式:某某小程序")
        self.assertEqual(e["sale_at"], "2026-11-21T15:00")

    def test_two_accounts_behind_one_name(self):
        text = "2026.12.5\n某某 Live Vol.16\n入场时间 13:20\n地点:北京某某剧场\n嘉宾名单(排名不分先后)\n1. 甲甲心动@莫子yuzu_\n2. 葵@葵_Alphalin\n3. 乙乙No1se@乙乙No1se_official\n4. Zzzteam*zzz@小糯nomi_zzz @饺饺-zzz\n5. 丙丙天使@丙丙天使Angel\n"
        with mock.patch.object(parser, "_homes", lambda: {"zzzteamzzz": "1", "丙丙天使": "2"}):
            got = self.read(text)[0]["lineup"]
        self.assertEqual(got, ["甲甲心动", "葵_Alphalin", "乙乙No1se", "Zzzteam*zzz", "丙丙天使"])

    def test_two_floors_with_their_own_hours_and_prices(self):
        text = "🎸ALPHAROCK 2ND ANNIVERSARY\n📅 2026年12月6日 星期日\n\n🚏某某 LiveHouse 广州中大店1号馆\n⏰ OPEN 11:40 START 12:00\n\n🚏某某 LiveHouse 广州中大店2号馆\n⏰ OPEN 10:40 START 11:00\n\n🎫门票:\n1&2号馆通票:198元\n1号馆普通票:138元\n1号馆VIP票:298元(优先入场)\n2号馆普通票:108元\n2号馆 VIP票:268元(优先入场)\n"
        got = self.read(text)[0]
        self.assertEqual((got["open"], got["start"], got["venue"]), ("10:40", "11:00", "某某 LiveHouse 广州中大店"))
        self.assertEqual({p["name"]: p["price"] for p in got["prices"]}, {"通票": 198, "1号馆普通票": 138, "1号馆VIP票": 298, "2号馆普通票": 108, "2号馆VIP票": 268})

    def test_guests_of_each_day_between_slashes(self):
        text = "『ALPHA WEEKEND』先行解禁!\n📅DATE:2026年12月05日~12月06日\n🎫TICKET\n12.05 :网页链接\n预售票 ¥58\n12.06 :网页链接\n预售票 ¥98\n\n🎵GUEST\n🍺 1205 - HYPER -\n甲甲 // 乙乙Misa // 丙丙(SH) //\n丁丁(SH)\n\n🦊 12.06 「 ALPHA~Day2 」\nRe:Alpha! // 甲甲 // 戊戊Beta //\n己己 // 丁丁(SH) //\n\n【关+转】本微博,抽2人\n"
        got = {e["date"][-2:]: e["lineup"] for e in self.read(text)}
        self.assertEqual(got, {"05": ["甲甲", "乙乙Misa", "丙丙", "丁丁"], "06": ["Re:Alpha!", "甲甲", "戊戊Beta", "己己", "丁丁"]})

    def test_the_doors_of_each_day_in_one_block(self):
        text = "【12.5&12.6】\n❤️暂休!顶点再见!!❤️\n⏰️入场时间⏰️\n12月5日13:30\n12月6日13:45\n🎫门票信息🎫\n预售88现场98\n🌏演出地点🌏\n某某现场\n沈阳市沈河区中街4层\n参演团体\n@甲甲Alpha\n@乙乙Beta\n@丙丙Gamma\n"
        self.assertEqual([(e["date"][-2:], e["open"], e["start"]) for e in self.read(text)], [("05", "13:30", None), ("06", "13:45", None)])

    def test_the_hour_on_the_first_line_is_the_start(self):
        text = "12月5日 12:35,杭州某某LIVE\n转发抽奖当日门票两位\n某某联合生日SP 正式拉开帷幕!\n📍 活动信息\n· 时间:2026年12月5日(周六)12:15 入场\n· 地点:杭州市拱墅区某某LIVE\n· 现场票:108元\n"
        got = self.read(text)[0]
        self.assertEqual((got["title"], got["open"], got["start"]), ("某某联合生日SP", "12:15", "12:35"))

    def test_prices_after_a_slash_and_sold_directly(self):
        head = "某某 GAME SPECIAL 2026\n活动时间:2026.12.25(五)\n活动地址:上海某某剧场\n"
        names = lambda t: {p["name"]: p["price"] for p in self.read(head + t)[0]["prices"]}
        self.assertEqual(names("☃️指名VIP票/300元(优先入场+合影)\n☃️普通票/58元(普通入场)\n☃️当日票/68元(普通入场)\n"), {"指名VIP票": 300, "普通票": 58, "当日票": 68})
        self.assertEqual(names("🎫TICKET\n直售38(赠酒水券*1)\n"), {"普通票": 38})

    def test_a_corner_of_the_show_is_no_group(self):
        text = "某某 RALLY Vol.18 正式官宣\n时间:2026.12.6(周日)12:00开演\n地点:天津某某Space\n参演阵容\n甲甲 @甲甲_Official\n乙乙Beta @乙乙Beta\n丙丙 @丙丙_Official\n▫️ 特别企划:48G SP 专属环节\n🎫 票务信息\n▪️ 预售票:68R\n"
        self.assertEqual(self.read(text)[0]["lineup"], ["甲甲", "乙乙Beta", "丙丙"])

    def test_titles_between_ornaments_and_dashes(self):
        self.assertEqual(parser.clean_title("✟⫘⫘ 金|冕•莫莫生誕祭⫘⫘✟"), "金|冕•莫莫生誕祭")
        text = "【AlphaToki in Xiamen-冬空焰火-】\n👉双日无料入场👈\n📅 日期: 2026.12.5(周六)\n📍 地点: 厦门市思明区某某中心 一楼中庭广场\n⏰ Start:15:00\n📅 日期: 2026.12.6(周日)\n📍 地点: 厦门市思明区某某广场2楼\n⏰ Start:14:00\n🔥 伙伴:\n@甲甲Alpha\n@乙乙Beta\n"
        self.assertEqual([e["title"] for e in self.read(text)], ["AlphaToki in Xiamen-冬空焰火-"] * 2)

    def test_this_weeks_shows_is_no_title(self):
        text = "▪️甲团EYE本周演出信息 ▪️\n·12.5 上海 某某8号馆网页链接\n 演出时间:13:40-14:00\n·12.6 南京 某某LiveHouse网页链接\n 演出时间:14:35-14:55\n"
        self.assertNotIn("甲团EYE本周演出信息", [e["title"] for e in self.read(text)])

    def test_songs_are_no_groups(self):
        text = ("💫11.28 某某公园一场不寒冷的雨💫\n——————\n\n🕘 TIME|13:00-13:15 (12:30开始演出)\n📍 PLACE:杭州迷笛\n🎫 指名票福利|手机合影\n"
                "🎸 阵容:@甲团Alpha-莫莫 @甲团Alpha-琉璃 等4人\n\n🎵 SET LIST:\n歌一 /Song Two/歌三/Diamond\n\n✨ 特典:平+终————(需前特请 DM)\n🔗 电切:网页链接\n")
        e, = self.read(text)
        self.assertEqual((e["title"], e["start"], e["venue"]), ("某某公园一场不寒冷的雨", "12:30", "杭州迷笛"))
        self.assertFalse({"歌一", "Song Two", "歌三", "Diamond"} & {*e["lineup"]})

    def test_a_title_behind_a_bar(self):
        for head in ("☠️11.28|Clash of 甲乙 宁波|☠️", "☠️11.28 宁波|Clash of 甲乙 宁波☠️"):
            e, = self.read(head + "\n\n🗓️\n2026.11.28\n观众入场: 12:00\n演出开始: 12:20\n📍\n场地: 宁波 Beach No.11\n")
            self.assertEqual((e["title"], e["open"], e["start"]), ("Clash of 甲乙 宁波", "12:00", "12:20"))

    def test_who_comes_is_no_title(self):
        text = "🐭11/28活动情报🐭\n \n🐭活动日期:2026年11月28日\n🐭活动地点:昆明108智库空间E栋某某酒吧\n🐭演出时间:17:30-18:00\n🐭出席成员:莫莫&神秘支援成员❓❓\n🐭出席衣装:私服\n"
        self.assertNotIn("莫莫", self.read(text)[0]["title"])

    def test_a_team_at_the_fair_all_day(self):
        """漫展舞台 13:00–17:00，团体说自己一整天都在展区：同一个漫展；另一座城市的、晚上另开的一场还是两场。"""
        a = {"title": "飞鸟动漫游戏嘉年华·广州站 地下偶像", "date": "2026-12-26", "city": "广州", "venue": "某某博览馆 4号馆活动舞台", "start": "13:00", "end": "17:00", "open": None, "lineup": ["甲团", "乙团"], "sources": []}
        b = {**a, "title": "飞鸟漫展", "venue": "某某博览馆 1-6号馆", "start": "09:00", "lineup": ["甲团"]}
        self.assertTrue(same_event(a, b) and same_event(b, a))
        self.assertFalse(same_event(a, {**b, "start": "18:30", "end": "21:00"}))
        self.assertFalse(same_event(a, {**b, "title": "白鹭漫展"}))

    def test_a_look_back_at_the_whole_year(self):
        """一月一号发的「🎥2026观影回放」「2026年度足迹」，下面从 1.1 列起，长帖只显示前半截：是去年演过的；行程表照旧。"""
        days = "1.1 某某Live in 北京\n1.2 北京 某某Vol.41\n1.9 上海\n"
        read = lambda head, ref: [x[0] for x in trips(head + days + "...全文", ref, ref)]
        new, old = dt.date(2027, 1, 1), dt.date(2026, 12, 30)
        for head in ("🎥2026观影回放\n", "2026足迹\n", "2026年度总结🎉\n"):
            self.assertEqual(read(head, new), [], head)
        for head, ref in (("2027行程\n", new), ("【2026新体制】\n", old), ("2026-2027冬季行程\n", new)):
            self.assertEqual(read(head, ref), ["2027-01-01", "2027-01-02", "2027-01-09"], head)

    def test_labels_in_any_dress(self):
        """「时间▶」「地点——」「【票价】」「日期｜」「演出地点 某某」「演 出 时 间:」「20270102」：标签后面跟什么都当冒号；只有英文栏目名的不算地方。"""
        plain = "「某某Fes Vol.3」\n演出日期:2026年12月26日\n演出地点:上海·某某剧场\nOPEN:13:30\nSTART:14:00\n阵容:甲甲团、乙乙团、丙丙团\n预售票:88元\n现场票:108元"
        row = lambda t: [(e["title"], e["date"], e["city"], e["venue"], e["open"], e["start"], sorted(e["lineup"]), [(p["name"], p["price"]) for p in e["prices"]]) for e in self.read(t)]
        want = row(plain)
        self.assertEqual([x[:2] + x[3:6] for x in want], [("某某Fes Vol.3", "2026-12-26", "上海·某某剧场", "13:30", "14:00")])
        label = r"(?m)^(演出日期|演出地点|阵容):"
        for sign in "▶", "➡️", "——", "-", "丨", "｜", "|", " ":
            self.assertEqual(row(re.sub(label, lambda m: m[1] + sign, plain)), want, sign)
        for t in (re.sub(label, r"【\1】", plain), re.sub(label, lambda m: " ".join(m[1]) + "：", plain), plain.replace("演出日期:2026年12月26日", "演出日期:20261226"), re.sub(r"(?m)^(OPEN|START|预售票|现场票):", r"\1➡️", plain)):
            self.assertEqual(row(t), want, t)

    def test_a_word_for_the_day_is_no_title(self):
        """「【1月1日·周五】【镜之日】」：自家给这一天起的叫法，不是活动名；「演出地址 I」换行、「OPEN 丨 8月3日」里的竖线不动。"""
        out = self.read("甲团本周行程\n\n【12月26日·周六】【镜之日】\n📍杭州某某银泰城1F中庭\n\n参演成员|🤍💜💙\n演出时间|15:00-15:20")
        self.assertNotIn("镜之日", str([e["title"] for e in out]))
        out = self.read("【活动情报】\n2026年12月26日 某某KINGDOM\n\n📍演出地址 I \n上海·某某STAGE(某某百货店 12F)\n\n🎤阵容:甲甲团、乙乙团、丙丙团")
        self.assertEqual([e["venue"] for e in out], ["上海·某某STAGE(某某百货店 12F)"])
        out = self.read("【活动情报】\n2026年12月26-27日 双日拼盘情报公开\n⭐️某某Party Vol.18 \n⭐️某某Party Vol.19\n\n📍地点:上海市某某区某某剧院\n🕐时间:12月26日 18:05 OPEN  丨  12月27日 12:55 OPEN\n🌟嘉宾(首字母顺):@甲甲团、@乙乙团、@丙丙团")
        self.assertEqual([(e["date"], len(e["lineup"])) for e in out], [("2026-12-26", 3), ("2026-12-27", 3)])

    def test_doors_and_tiers_in_boxes(self):
        """「【入场】12:00  【START】12:30」；「预售￥58 现场￥68 三人￥168」：三人也是一种票。"""
        out = self.read("✨某某派对 vol.4✨\n\n【日期】2026.12.26\n【入场】12:00  【START】12:30\n【地点】上海·某某剧场\n【门票】预售￥58 现场￥68 三人￥168\n【参演团体】\n@甲甲团\n@乙乙团\n@丙丙团")
        self.assertEqual([(e["open"], e["start"], [(p["name"], p["price"]) for p in e["prices"]], len(e["lineup"])) for e in out], [("12:00", "12:30", [("预售票", 58), ("现场票", 68), ("三人票", 168)], 3)])

    def test_talk_right_under_the_names(self):
        """名单下面不空行就接着说话：「新年红包放送」「一人一份哦~」「购买方式:秀动」「抽两个50偶活基金」都不是团。"""
        for tail in ("🧧新年红包放送🧧\n现场特别准备了新年红包,\n找工作人员即可领取,一人一份哦~", "一周年快乐!\n海风会继续吹,\n我们的故事未完待续~", "(排序不分先后)\n🔍购买方式:秀动", "抽两个50偶活基金"):
            out = self.read("「某某派对 vol.4」\n【日期】2026.12.26\n【地点】上海·某某剧场\n【参演团体】\n@甲甲团\n@乙乙团\n@丙丙团\n" + tail)
            self.assertEqual([e["lineup"] for e in out], [["甲甲团", "乙乙团", "丙丙团"]], tail)

    def test_the_pin_stands_before_the_name_of_the_show(self):
        """「【11月21日·周六】」下一行「📍武汉· 某某Live Vol.15」，隔几行才是「演出地点|某某路…」：图钉后面的是活动名，不是地方。"""
        out = self.read("甲团本周行程🌙\n\n【12月26日·周六】\n📍武汉· 某某Idol Live Vol.15 网页链接\n🔘参演成员|❤️💙🧡\n🔘演出时间|16:45-17:05\n🔘演出地点|武汉市某某区某某大道632号某某中心L6层\n\n【12月27日·周日】\n📍上海·YGG Fes网页链接\n🔘演出时间|17:15-17:30\n🔘演出地点|上海市某某路800号某某剧场")
        self.assertEqual([(e["date"], e["title"], e["city"]) for e in out], [("2026-12-26", "某某Idol Live Vol.15", "武汉"), ("2026-12-27", "YGG Fes", "上海")])

    def test_the_show_named_in_the_notice_is_off(self):
        """「原定…举行的「某某派对」不得已取消」「「某某派对」因场地原因无法如期举行」：没写「演出」「活动」两个字，说的也是整场。取消的是特典、限购、开票的不算。"""
        for text, want in (("原定2027.1.1在某某小镇举行的「第四届 星光 LIVE」不得已取消", "cancelled"), ("「某某派对 vol.4」(1.10 上海)因主办方行程冲突,很遗憾无法如期举行", "cancelled"), ("【重要通知】\n1月10日「某某派对」将不再举办", "cancelled"),
                           ("早些原定 1 月 23 日举办的最后一场活动,因成员行程安排存在冲突,经反复沟通后仍无法调整,遗憾只能取消。", "cancelled"), ("《某某派对》演出被取消", "cancelled"), ("「某某派对」因场地原因停办", "cancelled"),
                           ("「某某派对」因场地原因推迟至1月24日举行", "postponed"), ("原定1月10日举办的「某某派对」暂缓举办", "postponed"), ("因不可抗力,原定1月10日举办的「某某派对」将无法如期举行\n新的时间将另行通知", "postponed"),
                           ("若「某某派对」无法如期举行,将全额退款", None), ("「某某派对」因不可抗力无法如期举行的,主办方有权取消", None), ("「某某派对」成员莫莫的特典取消", None), ("原定今日的平特取消", None), ("「某某派对」取消入场抽签", None),
                           ("「某某派对」票价改为1.5倍", None), ("「某某派对」场地改为1.9号馆", None), ("「某某派对」开票时间改至12月20日", None), ("「某某派对」推迟10分钟开场", None), ("原定9.25/9.26两日的某地远征,因成员行程无法出演,改为9.26某地", None)):
            self.assertEqual(find_status(text), want, text)

    def test_the_other_show_is_off(self):
        """同一条里说「某某派对」取消了，下面是另一场的公告：取消的不是下面这场。"""
        b = "【乙乙祭 vol.2】\n时间:2027年1月10日\n地点:上海新世界树剧场\n预售票:58元\nOPEN 12:30 START 13:00\n参演团体:\n甲星Alpha\n乙团Beta\n"
        for text, want in (("「某某派对」不得已取消,改为以下活动:\n" + b, [None]), (b + "\n※上周的「某某派对」已取消,退票请私信", [None]), ("因场地原因,原定12月26日的「某某派对」取消,已购票全额退款。\n\n" + b, ["cancelled", None]), (b + "\n※「乙乙祭 vol.2」因场地原因停办", ["cancelled"])):
            self.assertEqual([e["status"] for e in self.read(text, dt.datetime(2026, 12, 20, 12))], want, text)

    def test_on_sale_beside_the_day_of_the_show(self):
        """一行里既有演出的日子、又有开票的日子：挨着「开票」的才是；时间一行、「秀动开票」另一行，是开票时间，不是另一场演出。"""
        at = dt.datetime(2026, 12, 20, 12); sale = lambda t: parser.find_sale_time(parser.normalize(t), at)
        for text in ("1月10日「霜降之夜」将于12月23日晚8点开票", "1月10日「霜降之夜」开票时间:12月23日20:00", "「霜降之夜」12月23日20:00开票,1月10日见", "1月10日「霜降之夜」开票时间更改为12月23日20:00", "「霜降之夜」\n⏰12月23日 20:00\n🎫秀动开票",
                     "「霜降之夜」⏰12.23 20:00\n正式开票", "「霜降之夜」\n定于12月23日20:00上架秀动", "1月10日「霜降之夜」12月23日 20:00开启售票"):
            self.assertEqual(sale(text), "2026-12-23T20:00", text); self.assertEqual([x for x in parser.parse_post(text, at, keep_schedule=True, own=True) if x["start"]], [], text)

    def test_a_short_name_with_the_full_account(self):
        """「Alpha@Alpha-zzZ」：简称查不到是谁，账号查得到，就用账号里的全称；简称自己就有主页的照旧。"""
        parser._twins()
        with mock.patch.object(parser, "_homes", lambda: {"甲团alphazzz": "1", "乙团": "2", "乙团beta": "3"}):
            self.assertEqual(parser.split_names("云灯|某某|甲团Alpha@甲团Alpha-zzZ |乙团@乙团Beta_official"), ["云灯", "某某", "甲团Alpha-zzZ", "乙团"])
            self.assertEqual(parser.split_names("甲团Alpha @甲团Alpha-zzZ\n云灯 @云灯某某"), ["甲团Alpha-zzZ", "云灯"])
        with mock.patch.object(parser, "_homes", lambda: {"kumokilig": "1", "乙团": "2"}):
            self.assertEqual(parser.split_names("kumo @kumo_kilig\n乙团"), ["kumo", "乙团"])



class SameTown(unittest.TestCase):
    def test_the_same_minute_at_the_same_mall(self):
        """小城市里同一处、同一分钟开演的是一场；大城市的商场里几个厅同时开演，名字不一样的照旧是两场。"""
        one = lambda title, city, venue, start="13:00": {"title": title, "date": "2027-02-16", "city": city, "venue": venue, "start": start, "lineup": []}
        for a, b, same in ((one("某某物语", "汕头", "汕头万达广场"), one("莫莫生日sp", "汕头", "汕头市万达广场2号门内舞台"), True), (one("某某物语", "上海", "上海万达广场"), one("霜降之夜", "上海", "上海市万达广场2号门内舞台"), False),
                           (one("某某物语", "汕头", "汕头万达广场"), one("霜降之夜", "汕头", "汕头市万达广场2号门内舞台", "13:30"), False)):
            self.assertEqual(bool(parser.same_event(a, b)), same, (a["title"], b["title"], a["city"]))

    def test_a_row_of_the_form_is_no_title(self):
        """「📍入侵地点:…」「👗服装:公式服2.0」：是哪一栏，不是演出名。"""
        self.assertEqual(parser.find_title("🛸-演出行程通知-❗\n\n📍入侵地点:某某广场2号门内舞台\n👗服装:公式服2.0\n🫂特典会:终演后特"), "未命名场次")

    def test_the_name_of_the_place_is_on_the_next_line(self):
        """「📍场地名称:」下一行才是地址；正文最后一行的地址后面粘着微博定位，只留前面的。"""
        v = lambda t: parser.find_venue(parser.normalize(t))
        self.assertEqual(v("【夏日来信】\n🗓6月27日 12:10 入场 12:30开演\n📍场地名称:\n某某路134号欢肆街区负一楼某某沙滩"), "某某路134号欢肆街区负一楼某某沙滩")
        self.assertEqual(v("【夏日来信】\n📍地点:某某路134号某某沙滩 杭州·某某宠物小镇"), "某某路134号某某沙滩")
        self.assertEqual(v("【秋日来信】\n📍11.14 广州·MAO某某坊"), "广州·MAO某某坊")

    def test_one_team_for_another_that_cannot_come(self):
        """「因乙团成员个人行程安排原因无法出席本次活动,出演团体更换为丙团」「原定乙团演出由丙团替代出演」：只有一对，「出演团体」不是团名。"""
        with mock.patch.object(parser, "_homes", lambda: {"丙团": "1", "乙团": "2"}):
            for t in ("抱歉通知大家,因乙团成员个人行程安排原因无法出席本次活动,出演团体更换为@丙团 ,本场tt已更新", "因团队自行内部调整,原定乙团演出由丙团替代出演。"):
                self.assertEqual(parser.swaps(t), [("乙团", "丙团")], t)


    def test_the_hall_behind_the_name(self):
        """「某某派对 Vol.3【二号厅】」：方括号里是在哪个厅，前面才是演出名。名字就写在方括号里的照旧。"""
        for row, want in (("01/16 周六 | 某某派对 Vol.3 【二号厅】", "某某派对 Vol.3"), ("01/16 周六 | 星星派对【二号厅】", "星星派对"), ("1.16(六) 广州·某某天地【云朵LIVE Vol.30】OPEN 18:50", "云朵LIVE Vol.30")):
            self.assertEqual(parser._block_title(row), want)

    def test_the_name_to_look_up_on_the_map(self):
        """「某街5号楼负1层(各大地图应用搜索"某市云朵"均可导航)」：场地叫「某市云朵」。"""
        self.assertEqual(parser.clean_venue('\ufe0e 武汉市某某区某某街5号楼负1层(各大地图应用搜索"武汉云朵"均可导航)'), "武汉云朵")
        self.assertEqual(parser.clean_venue('武汉市某某区某某街5号楼负1层(近地图大厦)'), "武汉市某某区某某街5号楼负1层(近地图大厦)")

    def test_the_page_of_a_hall_sells_no_ticket(self):
        """「演出详情(秀动)网页链接」指向的是场馆在秀动上的主页，不是哪一场的票页。"""
        text = "1月总览\n购票前请看须知\n演出详情(秀动)网页链接"
        self.assertEqual(parser.ticket_links(text, ["https://www.showstart.com/venue/3944"]), [])
        self.assertEqual(parser.ticket_links(text, ["https://www.showstart.com/event/1"]), ["https://www.showstart.com/event/1"])

    def test_a_hall_written_alone(self):
        """「1月17日:银河系」：只写了场地的名字，不写城市。名字里带这三个字的演出、事务所不是场地。"""
        text = "✈️行程汇总✈️\n12月12日:沈阳 银河系\n2027年\n1月1日:银河系\n1月17日:银河系\n1月30日:沈阳 某某动漫游戏嘉年华"
        got = parser.trip_rows(text, dt.date(2027, 1, 2), dt.date(2027, 1, 2))
        self.assertIn(("2027-01-17", "沈阳", "银河系LIVE"), [x[:3] for x in got])
        for name, want in (("沈阳中街某某商场内二楼银河系live", ["银河系LIVE"]), ("银河系·星屑FESTIVAL IDOL Live Vol.7", []), ("银河系偶像事务所", [])):
            self.assertEqual([*parser.stages(name)], want)
        row, = [x for x in parser.trip_rows("1月9日 长沙 某某空间\n1月16日 郑州🆕 TZ HOUSE 城市音乐会", dt.date(2027, 1, 2), dt.date(2027, 1, 2)) if x[0] == "2027-01-16"]
        self.assertEqual(row[1:3], ("郑州", "TZ HOUSE"))

    def test_a_hall_not_told_yet(self):
        """「场地:待披露」「稍后公布」「更新中」：还没定，不是场馆名；名字里碰巧有这些字的照常认。"""
        for hall, want in (("待披露", None), ("稍后公布", None), ("后续更新", None), ("主办方公布", None), ("更新中", None), ("晚点酒吧", "晚点酒吧"), ("后续LIVE", "后续LIVE")):
            e, = parse_post(f"「某某Fes」\n日期:2027年1月3日\n场地:{hall}\n时间:13:00\n出演:甲团 / 乙团 / 丙团", dt.datetime(2027, 1, 1, 20), "广州", keep_schedule=True, own=True)
            self.assertEqual((e["title"], e["venue"]), ("某某Fes", want), hall)


class SaidInOneSentence(unittest.TestCase):
    """整条都是一句句的话：哪天、几点、在哪、叫什么，都在「定于…举行」这一句里。"""

    def read(self, text, own=True):
        keys = ("title", "date", "start", "end", "city", "venue")
        return [tuple(e.get(k) for k in keys) for e in parser.parse_post(text, dt.datetime(2026, 12, 2, 16, 50), None, [], False, own)]

    def test_an_off_meeting(self):
        text = ("致各位甲团的支持者\n大家好。\n为感谢大家的支持,甲团定于2027年1月9日下午13点至当日 18:00 ,于北京某某美食学校(回龙观店)举行“甲团厨艺大会off会”。\n甲团出席成员:莫莫,琉璃;\n"
                "名额限制:最终名额请加入甲团微博群甲团27.07.16两周年om确认;\n活动支持者募集流程:\n一、2026年12月2日20:00于微店进行第一轮募集,对象为拥有50枚集章的支持者。\n二、2026年12月2日21:30于微店进行第二轮募集。")
        self.assertEqual(self.read(text), [("甲团厨艺大会off会", "2027-01-09", "13:00", "18:00", "北京", "北京某某美食学校(回龙观店)")])

    def test_other_ways_to_say_it(self):
        self.assertEqual(self.read("大家好。甲团将于1月20日在上海某某LiveHouse举办首次专场演出《星星与海》,届时请多多关照。"), [("「星星与海」首次专场演出", "2027-01-20", None, None, "上海", "上海某某LiveHouse")])

    def test_what_is_called_off_or_was_planned(self):
        for text in ("非常抱歉,原定于2027年1月9日在北京某某剧场举行的「甲团off会」因故无法如期进行。", "甲团定于2027年1月9日在北京某某剧场举行「甲团off会」,现因场地原因延期。"):
            self.assertFalse([e for e in self.read(text) if e[2] or e[5]], text)


if __name__ == "__main__":
    unittest.main()
