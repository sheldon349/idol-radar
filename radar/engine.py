"""调度：轮询各源 → 解析 → 合并 → 推送。"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import itertools
import json
import logging
import os
import random
import re
import statistics
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, deque
from functools import lru_cache, partial

from pathlib import Path

from . import hand, pics, sources
from .cast import _TOWER, EAR, EAR_AT, WAY, Cast, pieces
from .debut import marked
from .parser import MINI, PARTLY, TALK, _NOT_ACT, _blank, apart, at_hall, at_hall_page, bad_title, band_night, based, beside, big_news, billed, born, fair_name, fairs, hosted, fete, clean_group, clean_title, clean_venue, days_said, find_city, feasts, feted, find_cam, find_djs, find_event_dates, find_guests, find_shop, find_solo, find_status, find_venue, hall_at, helpers, his_names, idol_score, is_band, is_band_account, is_goods, is_hers, is_organizer_bio, is_sale, is_other, is_overground, is_the_one, is_the_place, maybe_show, moved_days, new_days, named_in, norm_name, normalize, one_bill, only_goods, own_bill, parse_approval, parse_plan, parse_post, parse_roundup, same_event, shop_url, show_status, split_names, to_fair, stage_at, stages, ticket_links, tt_talk, venue_city, wing
from .parser import _FROM_TO, _RUNS, only_span, swaps, their_part, find_prices, find_sale_time, find_times, find_venue, is_fair, is_free, meetup, to_come, other_night
from .hk import Desk
from .pics import posted
from .pool import Pool, people_in
from .store import CST, MEND, WATCHED, Store, finer, fits, hall, mend, next_sale, now, own_words, redrawn, shown, unsaid
from .tt import all_of_us, match, playing, quitters, gathered, quitting, tt_rows, whose
from .who import Homes

log = logging.getLogger("radar")

_BLOCK = re.compile(r"([\u4e00-\u9fffA-Za-z]{2,4})\s*(\d{1,2})\s*(号楼|栋|幢)")  # 哪个园区、几号楼

ROLES = ("主催", "揭示板", "团体", "场地")
MAX_ACCOUNTS = 500

# 各团自己发的情报里最常见的说法，按时间搜一次就听到好几个团，主页锁着的也在里面。后三个带上演出最多的那几天
NEARBY = ("特典 演出", "电切 链接", "starlink偶像计划", "出席成员 特典", "行程 特典", "特典券 活动", "成员 特典 地点", "本周演出情报", "地下偶像")
NEARDAY = ("{} 特典时间", "{} 平特", "{} 演出时间")
# 专门用来发现新主催的搜索词，每轮换一个。前几个是实测最容易搜出新账号的
DISCOVER = ["偶像拼盘 参演团体", "idol live 特典会 时间表", "live情报 偶像 购票", "偶像 生诞祭 OPEN", "偶像 live 无料", "PIKA Festival 偶像", "主催 报名私信 地偶"] + [
    f"{c} 地下偶像 拼盘" for c in "上海 北京 广州 深圳 成都 重庆 武汉 长沙 杭州 南京 西安 郑州 天津 沈阳 长春 哈尔滨 大连 "
    "济南 青岛 合肥 福州 厦门 南宁 昆明 贵阳 南昌 苏州 太原 石家庄 兰州 海口 温州".split()]

# 小城市的地偶演出常常不上秀动，只在微博上带「#某地地偶#」的话题
LOCAL = [f"#{c}地偶#" for c in "苏州 天津 南京 杭州 武汉 长沙 成都 深圳 上海 北京 广州 绍兴 江苏 浙江 沈阳 长春 哈尔滨 大连 吉林 东北 石家庄 保定 唐山 太原 山西 呼和浩特 内蒙古 包头 济南 青岛 烟台 潍坊 临沂 山东 徐州 南通 常州 无锡 扬州 合肥 芜湖 安徽 宁波 温州 金华 台州 嘉兴 "
         "福州 厦门 泉州 福建 南昌 赣州 江西 洛阳 郑州 河南 宜昌 襄阳 荆州 湖北 衡阳 岳阳 湖南 佛山 东莞 珠海 惠州 中山 汕头 湛江 广东 南宁 桂林 柳州 广西 海口 三亚 海南 绵阳 南充 四川 重庆 贵阳 遵义 贵州 昆明 大理 云南 "
         "拉萨 西安 汉中 陕西 兰州 甘肃 西宁 银川 宁夏 乌鲁木齐 新疆 香港 澳门 台湾".split()] + ["茶豆Chamame"]

DEFAULTS = {
    "host": "127.0.0.1", "port": 8787, "access_key": "",
    "weibo": {
        "cookie": "",
        "interval": 60,      # 有 Cookie：关注流多久看一次（秒）
        "gap": 8,            # 任意两次微博请求的最小间隔（秒）
        "accounts": [
            {"name": "地下偶像相关揭示板", "uid": "7716940453", "role": "揭示板"},
            {"name": "眠梦莉丝IDOLworks", "uid": "9020801408", "role": "主催"},
            {"name": "MOMENTIA", "uid": "7848449494", "role": "主催"},
            {"name": "七韵IdolProductions", "uid": "9005908525", "role": "主催"},
        ],
        "auto_follow": True,  # 揭示板提到的主催自动加入名单
        "keywords": ["live演出情报", "偶像 OPEN START 参演团体", "地下偶像 预售票"],
    },
    "approvals": {
        "interval": 1800,
        "sources": [
            {"name": "上海市文旅局", "city": "上海", "match": "getDocumentinfobyId",
             "url": "http://wsbs.wgj.sh.gov.cn/shwgj_ywtb/core/web/welcome/index!toResultNotice.action?flag=1"},
            {"name": "广东省文旅厅", "city": "", "match": "营业性演出准予许可",
             "url": "https://whly.gd.gov.cn/audit_newspjggg/index.html"},
        ],
        # 主催报批时用的公司全称。知道一个就填一个，命中即视为地偶场。
        "organizer_companies": [],
    },
    "showstart": {"interval": 600, "keywords": ["偶像", "idol", "地下偶像"]},
    "push": {"bark_key": "", "bark_server": "https://api.day.app", "ntfy_url": "", "cities": [], "groups": []},
}


MET = "拼"  # 照着几个团的行程占的位
SCAN = "购票码见原帖评论"
OWN = ("微博任务", "开票提醒")  # 本机版自己的活，也列在「信息源状态」里；不是抓取来源，不写上次成功的时间，网页顶上「多久前刚巡逻完」不算它们
_POSTED = re.compile(r"\W*(?:(?:\d{1,2}[./月]\d{1,2}日?\W*)?票[务務](?:信息|链接|二维码|直通车)?|(?:来[咯了啦]|终于|现|已经?|正式|正在|\W)*(?:[开開上售]票(?:[了啦咯喽]|码|链接)?|票来[了啦咯]))\W*(?:查看图片|图片评论|网页链接|见图|如图|在[此这]里?)?\W*")  # 评论里贴购票码时就配这么一句：「来咯来咯上票咯」「票务🔗」；「明晚8点开票」「票务问题加群」都不是
_SIDE = re.compile(r"特典|抽奖|开奖|签售|签名|签绘|合影|直播|物[贩販]|周边|预约|互动|福利|拍立得|[电寸团]切|投票|应援|报名|点单|订单|资格|开[票售][^,]{0,8}(?:取消|延|改)|取消[^,]{0,8}(?:开[票售]|预售)|照常|如期|正常(?:进行|举|演)")  # 说的不是整场演出
_CAUSE = re.compile(r"(?:因|由于|受)(?!故)[^\n。!;…,]{0,20}?(?:原因|不可抗力|缘故|影响|问题)(?:原因|影响|因素|等|的)*")


def _says(end: str, more: str = "") -> re.Pattern:
    """一句话从头到尾说的就是整场演出：「接主办通知,因故,原定于1月2日的演出」+ end。夹了别的词的都不算：「本场取消限购」「乙团演出取消」「上次活动取消的」。"""
    return re.compile(rf"(?:^|,|\s(?=[本此该原接因]))(?:[\W\d_年月日号很非常十分将现要的已经定于於原本后後]|(?:周|星期)[一二三四五六日天]|[今明后当][天日晚]|[上下]午|晚上|通知|公告|重要|紧急|接到?|[主举][办辦]方?|场地方?|遗憾|抱歉|对不起|因故|因此|所以|导致(?=[本此该原\d])|协商|沟通|商议|我们|我方|决定|不得不|不得已|只能|宣布|确[认定]|临时|突发|被迫|正式|全[部场]|均|都|[此该这][场次場]|[本整][场次个場]|演出|公演|活动|活動|场次|专场|生诞祭?|live|day{more})*{end}", re.I)


_OFF = _says(r"(?:取消|中止)[了啦]?(?:举[办行]|进行|[本此该这][场次場]|\d+[./月]\d+日?|原定|的|演出|公演|活动|活動|场次|专场|公告|通知|のお知らせ)*(?<!的)(?=$|\W|并|请|敬|给|非常|感谢|后续)(?!\s*:)")
_PUT_OFF = _says(r"(?:延期|改期|推迟)(?!\W{0,3}[至到]?\s*(?:今[晚天日]|晚上|[上下]午)?\s*\d{1,2}\s*(?::\d\d|点))(?![^\n]{0,6}(?:分钟|小时|\d分))(?=$|\W|[至到]|举[办行]|[了啦]|进行|公告|通知|另行|\d+[./月]\d)")
_SOLD = _says(r"(?:售罄|完售|SOLD\s*OUT)", "|门票|票[务種种档]?|预售|所有|线上")
_TO = r"(?:(?:变更|调整|更改|更换|修改|推迟|延后|延迟|顺延|提前|迁移|转移|[改换挪移])(?:至|到|为|成|在|师)|[→➡➜]\ufe0f?|->)"  # 「变更为」「改到」「→」
_KIND = "|变更|更改|调整|更换|时间|日期|场馆|地点|地址|温馨|提示|更正|说明"  # 跟 _says 里已有的词不能重，重了会越试越慢
_NEW_TIME = _says(rf"(?P<k>入场|进场|检票|open|开演|开场|开始|start)?(?:时间)?(?:[^\w,]|将|会|已|现|由|从|临时|整体|统一|原定?|\d{{1,2}}:\d{{2}}){{0,12}}?{_TO}[^\w,]{{0,4}}(?P<t>\d{{1,2}}:\d{{2}})(?:\s*[-~–—]\s*(?P<e>\d{{1,2}}:\d{{2}}))?", _KIND)
_CLOCKS = re.compile(r"(?<![\w])(?P<k>open|start|入场|进场|检票|开场|开演|开始)(?:时间)?[^\w\n]{0,4}(?P<t>\d{1,2}:\d{2})(?!\s*(?:[-~–—→➜➡]|调|改|变|更|推|延|提))|(?<![\d:\-~–—])(?P<u>\d{1,2}:\d{2})\s*(?:准时|正式)?(?P<j>入场|进场|开场|开演|开始)(?!\s*[→➜➡])", re.I)
_HALL_WORD = r"(?:场[地馆]|地[点址]|会场|举办地)"
_NEW_PLACE = (_says(rf"{_HALL_WORD}(?:[^\n,]{{0,40}}?{_TO}|更换|变更)\W*(?P<v>[^\n,]{{3,60}})", _KIND),
              re.compile(rf"(?:原定|本[场次]|演出|公演|活动)[^\n,]{{0,40}}?{_HALL_WORD}[^\n,]{{0,40}}?{_TO}\W*(?P<v>[^\n,]{{3,60}})"),
              _says(rf"(?:变更|调整|更[换改]|[改换])(?:演出|活动|公演)?{_HALL_WORD}(?:至|到|为|成)\W*(?P<v>[^\n,]{{3,60}})"),
              _says(r"(?:改[在至到]|移[至到师]|转移[至到]|迁移?[至到])\W*(?P<v>[^\n,\d][^\n,]{2,50}?)(?:举[办行]|进行|开展|上演)"),
              re.compile(rf"(?:新|(?:变更|更改|调整|更换)后)的?(?:演出|活动|公演)?{_HALL_WORD}\s*(?:为|是|:)\W*(?P<v>[^\n,]{{3,60}})"))


def _new_place(said: str) -> str | None:
    said = re.sub(r"(?:举[办行]|进行|开展|上演)\W*$", "", re.split(r"\s*(?:以下|如下|详[情见]|请)", said)[0]).strip()
    return None if re.search(r"另行|待定|通知|公告|变更|更[改换]|调整|见图|如图|\d:\d|\d月|时间|室[内外]|户外", said) else find_venue("地点:" + said)


def revised(text: str, title: str, lineup: list[str]) -> dict:
    """主办另发一条说「某某派对开演时间改为14:30」「场地变更至某某LiveHouse」：{改了的那几项: 新的}。说的是哪个团几点上台、特典在哪，不算。"""
    out, name = {}, r"\s*".join(map(re.escape, re.sub(r"\s", "", normalize(title))))
    text = re.sub(rf"(\d{{1,2}}:\d{{2}})[ \t]*(入场|开场|开演|开始)[ \t]*(?:{_TO}|:)[ \t]*(\d{{1,2}}:\d{{2}})[ \t]*\2", r"\2时间\1→\3", normalize(text))  # 「13:00开演 → 13:30开演」
    told = len(text) < 300 and re.search(r"时间(?:有所|发生)?(?:变更|调整|更改|更正|变动)|(?m:^\W*(?:更正|勘误)(?:公告|通知|说明)?\W*$)|(?:入场|开场|开演|演出|活动)(?:时间)?(?:将|会|整体|统一|\s)*(?:提前|推迟|延后|延迟)", text)
    for line in re.split(r"[\n。!;…]", text):
        if len(line := re.sub(r"(\W)\1+", r"\1", line)) > 150:
            continue
        line = _CAUSE.sub("因故", re.sub(r"\((?:[^()\n]*(?:\d[./月]\d|(?:周|星期)[一二三四五六日天])[^()\n]*|[^()\n]{2,3})\)", " ", re.sub(rf"[「『《【\[\"“]?\s*{name}(?!\s*\d)\s*[」』》】\]\"”]?", "本场", line, flags=re.I)))
        if _SIDE.search(line) or _IFFY.search(line) or re.search(r"成员|队员|各团|团体|顺序|候场|彩排|可能|大约|左右|暂定|预计", line) or any(len(n) > 1 and norm_name(n) in norm_name(line) for n in lineup):
            continue
        for m in _NEW_TIME.finditer(line):
            if m["k"] or re.search(r"演出|公演|活动|本场|时间|开始", line):
                out.update({"open" if re.match("入|进|检|open", m["k"] or "", re.I) else "start": m["t"].zfill(5)}, **({"end": m["e"].zfill(5)} if m["e"] else {}))
        if told and not re.search(r"原[来本定先]?|预售|票", line):
            for m in _CLOCKS.finditer(line):
                out.setdefault("open" if re.match("入|进|检|open", m["k"] or m["j"], re.I) else "start", (m["t"] or m["u"]).zfill(5))  # 「演出时间变更通知」下面只写「开演13:30」
        for pat in _NEW_PLACE:
            if "venue" not in out and (m := pat.search(line)) and (v := _new_place(m["v"])):
                out["venue"] = v
    if "venue" not in out and (h := re.search(rf"{_HALL_WORD}\W{{0,2}}(?:变更|更[改换]|调整)(?:通知|公告|说明)?\W*(?:\n|$)", text)) and (m := re.search(rf"(?m)^[^\w\n]*(?:演出|活动|公演)?{_HALL_WORD}\s*:(?P<v>[^\n]{{3,60}})$", normalize(text[h.end():]))) and (v := _new_place(m["v"])):
        out["venue"] = v  # 「场地变更通知」下面只写「演出地点:某某LiveHouse」
    return out


_IFFY = re.compile(r"\?|吗|谣|误传|传[言闻]|网传|玩笑|骗你|须知|规则|不退不换|其[他余它][^\n]{0,8}(?:照常|正常|不变|继续)|第[一二三\d][部场]|(?:[昼夜早晚午]|(?<![\d今明当])日)[场場]|(?:不会|没有|并未|别)[^\n,]{0,6}取消|(?:如(?![期约图下上此])|若|倘|万一|一旦|要是|除(?!夕))[^\n]{0,24}(?:取消|中止|延期|改期|推迟)")  # 问句、辟谣、购票须知、只说其中一部的
_MEETING = re.compile(r"(?:见面|特典|签售|握手)会\W*(?:vol\W*\d+)?\W*$", re.I)
_AGAIN = re.compile(r"(?:演出|公演|活动|本场)[^\n,。]{0,8}(?:照常|如期|恢复|继续(?:举|进))|([加补放余]票|追加[^\n,。]{0,6}[票张]|票[^\n,。]{0,4}(?:追加|回流))")  # 演出照常；又有票了


def same_org(a: str, b: str) -> bool:
    """秀动和微博的写法常不一样：「七韵」和「七韵IdolProductions」、「绮丽偶像日KFC」和「绮丽偶像日KileFestivalCity」。"""
    x, y = sorted((norm_name(a), norm_name(b)), key=len)
    if len(x) >= 2 and (y.startswith(x) or (len(x) >= 4 and x in y)):
        return True
    p, q = (re.match(r"[\u4e00-\u9fff]{3,}", s) for s in (x, y))
    return bool(p and q and p[0] == q[0])


_ALONE = re.compile(r"(?i)one[\s-]?man|two[\s-]?man|ワンマン|专场|off\s*会")  # 只有一两个团的场，别的团不会在这里
_BYE = re.compile(r"(?i)(?:毕业|畢業|卒[业業])\s*(?:sp(?![a-z])|公演)|[最终終]{2}[场場]|封箱$")  # 「某某毕业SP」「某团 最终场」「某团 封箱」


def _named(x: dict, text: str) -> bool:
    """帖子里写着这一场的名字。更正.txt 里改过名字的，原来的名字也算。text：整理好的写法。"""
    return any(len(n := norm_name(t)) >= 4 and n in text for t in (x["title"], hand.before(x, "title")))


def _lit(rows: list[dict]) -> list[dict]:
    """重复的删掉了一条，说的就是留着的那条；都藏着的才算藏着的（见 更正.txt）。"""
    return [x for x in rows if not x.get("hide")] or rows


_ONCE = re.compile(r"(?:vol|(?<![a-z])no|#|第)\W*\d+|\d+(?:st|nd|rd|th|周年)(?![a-z])|第[一二三四五六七八九十百]+[期回弹届场]", re.I)  # 写着第几期、几周年：同一个名字只有这一场


def _solo(x: dict) -> bool:
    """团体自己预告的「某某生日SP」「某某毕业SP」，时间没定：多半是当天那场拼盘里的一段。写了在咖啡厅之类的，是自己办的。"""
    return bool(str(x.get("act") or "").isdigit() and x.get("plan") and (born(x["title"]) or _BYE.search(x["title"]) and not re.search(r"巡[演回]|tour", x["title"], re.I)) and (not x.get("venue") or stages(x["venue"]) and not re.search(r"冰室|咖啡|餐厅|酒馆|女仆|茶", x["venue"]))) and not (x.get("start") or x.get("open") or x.get("ticket_url") or x.get("status") == "cancelled" or _ALONE.search(x["title"]))


_MODERN = str.maketrans("員裡裏這見無獎參與來們號會緣遺請觀", "员里里这见无奖参与来们号会缘遗请观")
_COMING = re.compile(r"全员|(?<!不)(?:出席|出勤|[出参]演|参[加与])|(?:来|跟|和)我们一起|在这[里儿]|(?<![再罕少])见面(?!会)|(?:[日号天晚六]|不|现场|来|live|mao)见(?![证識识过闻习到不])|本番|(?:演出|上台|特典)时间(?!表)", re.I)  # 官号转发一场的原帖时说的：「12.31 全员出席」「周六在这里~」「26号见!」
_ON_STAGE = re.compile(r"出席|出勤|[出参]演|登台|上台|特典|(?:演出|汇报|舞台|表演)时间")
_NOT_COMING = re.compile(r"抽|奖|恭喜|祝贺|评委|主持|观演|围观|助阵|助演|捧场|[去来]看|看看|取消|无法|无缘|缺席|(?:不|没|未)[能会再]?(?:出席|[出参]演|参[加与]|到场)|不在|退出|[延改]期|遗憾|抱歉|招募|报名|后援|粉丝|返图|感谢.{0,6}(?:到场|来)|圆满|昨[天日晚]|已?结束了|完售"
                         r"|没[^\W_]{1,3}(?:出席|[出参]演|参[加与]|到场|见)|不[能会克便][^\W_]{0,5}(?:出席|[出参]演|参[加与]|到场|见)|见不[到了]|[退辞缺休停]演|欠席|缺勤|请假|休息|(?:[去来]不了|不[去来]了?)(?!的)|(?:可能|也许|或许)[^\W_]{0,3}(?:出席|[出参]演|参[加与]|来|去)"  # 「没办法参加」「可能出席」
                         r"|转让|转票|[收出]票|[帮代]转|招聘|(?:特别|个人|个人名义|飞行)(?:出席|[出参]演|参[加与])|作为(?:观众|嘉宾|特邀)", re.I)  # 抽奖、道贺、去看演出、来不了的；只有一位成员去的
_POLITE = re.compile(r"祝[^\n,。!~]{0,20}?(?:顺利|成功|快乐)|(?:链接|票|单|表|图|详情|信息|指路|预约|周边|视频)[^\w\n]{0,2}[都就也全]?在这[里儿]|在这[里儿]\s*(?:祝|感谢|谢|向|给大家|[和跟]大家说)|(?:欢迎|想要?|快来|踊跃|有意向?|各位|大家来?)[^\W_]{0,4}(?:出席|[出参]演|参[加与])|(?:出席|[出参]演|参[加与])(?:的(?:大家|各位|朋友|老师|团|姐妹)|名单(?:在这[里儿])?|团体)"
                    r"|(?:观众|大家|[求给])全员|全员(?:[送赠免转可都签看])|(?:下[次回场]|改天|过[两几]天|有[机缘]会?|以后|将来)[^\n,。!]{0,8}见|(?:去年|往年|上[次回]|上一?场)[^\n。!]{0,12}|[和跟]我们一起[^\W_]{0,3}(?:支持|应援|关注|期待|转发|助力|给|为)", re.I)  # 说的不是自己来演：「祝某某首次出演顺利」「购票链接在这里」「欢迎大家参加」「下次见面」
_SEE_YOU = re.compile(r"[^\n,，。!！?？;；~～]*(?:再|下[次场回])[^\n,，。!！?？;；~～]{0,10}(?:见|相[聚遇会])[^\n,，。!！?？;；~～]*")  # 「…无法出席本场活动，只能3号再跟大家见面了」：3 号是会来的那天
_BIG = {"成都", "武汉", "杭州"}  # 一天不止一场的城市
_OWN_DAY = re.compile(r"周年|生[诞日]|birthday|anniversary", re.I)  # 一家自己的好日子，只写了自己：同城另外十来个团的行程，另占一个位
_SINGERS = {"6033592700"}  # 唱作歌手：行程里是自己的专场和飞行
_SINGS = re.compile(r"歌手|唱作人")
_NUMBER = re.compile(r"[\W_]*(?:vol|no|ver|第)?\W*(?:\d|[一二三四五六七八九十廿壹贰貳叁肆伍陆柒捌玖拾零]+\s*(?:$|[期场场回弹层夜]|\W))", re.I)  # 「某某·叁拾贰」「某某 Vol.12」：系列名后面的期数
_IDOL = re.compile(r"偶像|地偶|idol|女团|主催|团体", re.I)
_PLACE = re.compile("粤[发發]live")  # 粤发LIVE 就在喜邻里




_DAY_WORD = re.compile(r" \d{1,2}\.\d{1,2}$")  # 「甲团 12.31」


def _by_day(word: str, posts: list[dict]) -> list[dict]:
    """按日子搜到的长帖，摘要里看不见日子，全文里也有。"""
    return [{**p, "dated": True} for p in posts] if _DAY_WORD.search(word) else posts


def _half(name: str) -> list[str]:
    """「时隙TIMESLOT」：正文里常常只写中文那一半，搜全名漏掉一多半，用这一半再搜。"""
    n = unicodedata.normalize("NFKC", name)
    x = max(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]{2,}", n), key=len, default="")
    return [f"{x} 特典时间", f"{x} 出席成员"] if x and re.search("[A-Za-z]{3}", n) else []


def _one_place(spots: dict[str, list], there: list[str] = ()) -> dict[str, list]:
    """同一天，有的写「MAO Livehouse 中大二号馆」，有的只写「MAO Livehouse」：没写明的算到写明的那一处。那天写明的不止一处（there：已经有的场次写在哪），说不准是哪一处，就先不算。"""
    out = {s: [*us] for s, us in spots.items()}
    for s in sorted(spots, key=len):
        if more := [t for t in {*out, *filter(None, map(hall_at, there))} if len(t) > len(s) and stages(s) == stages(t) and at_hall(s, t)]:
            us = out.pop(s)
            if all(at_hall(a, b) for a in more for b in more):
                out.setdefault(max(more, key=lambda t: (len(t), t)), []).extend(us)
    if min(len(out.get(s, ())) for s in _TOWER) > 1:  # 几个团写大楼，几个团写里面的馆：是一场
        out["聚一场5号馆"] += out.pop("又又中心")
    return out


def same_spot(a: dict, b: dict) -> bool:
    v, w = (_PLACE.sub("喜邻里", norm_name(e.get("venue"))) for e in (a, b))
    return bool(v and w) and (v in w or w in v)


def called(x: dict, plan: dict) -> bool | None:
    """日程里已经写了名字的：跟 x 是不是同一场。两边都写明是谁的生诞、却不是同一位的，是 False；看不出来是 None。"""
    if "名字待公布" in plan["title"]:
        return None
    plan = {**plan, "city": None} if plan.get("base") else plan
    who, by, same = plan["plan"][0], [norm_name(clean_group(s["author"])) for s in x["sources"] if s["kind"] == "主催"], feted(x["title"], plan["title"])
    if same_event({**x, "plan": None}, {**plan, "plan": None}) and (same or not by or any(same_org(b, who) for b in by) or same_spot(x, plan)):
        return True
    return False if same is False and not (who in by and (plan.get("of") or 1) == 1) else None  # 自己当天只排了一场的，改了名字也还是它


def covers(x: dict, plan: dict) -> bool:
    """日程里还没有名字的这一场，是不是就是 x：同一天同城，是同一家办的（合办的看旗下团体来了多少），或者场地相同又不像别家的。日程没写城市的（base，存的是主催常驻的那座）不比城市：在别处也算，只认同一家办的、名字对得上的。"""
    away = (x.get("city") or plan["city"]) != plan["city"]
    if x.get("plan") or x["date"] != plan["date"] or away and not plan.get("base"):
        return False
    who, team = plan["plan"][0], [n for n in plan["plan"][1:] if len(n) >= 3]
    ours = any(norm_name(clean_group(s["author"])) == who for s in x["sources"])
    if not x.get("city") and not (plan.get("base") and ours):
        return bool(called(x, plan))
    if (named := called(x, plan)) is not None:
        return named
    ours = ours or any(same_org(h, who) for h in x.get("hosts") or [])
    if away:
        return ours and "名字待公布" in plan["title"]
    if ours or any(n in norm_name(x["title"]) for n in [*team, *[who] * (len(who) > 1)]):  # 「勝联举盃,夏至入蜀」：跟夏至合办，是另一家发的公告
        return True
    names = [n for n in map(norm_name, x["lineup"]) if len(n) >= 3]
    if len(mine := {norm_name(clean_group(n)) for n in plan["lineup"]}) > 4 and len(mine & {norm_name(clean_group(n)) for n in x["lineup"]}) * 10 >= len(mine) * 8:  # 照各团的行程，那天要来的差不多全在这一场里
        return True
    ours = sum(any(n in m or m in n for m in team) for n in names)
    if same_spot(x, plan):
        return ours > 0 or not (len(names) >= 3 or x.get("hosts") or any(s["kind"] == "主催" for s in x["sources"]))
    return ours >= 3 and ours * 10 >= len(names) * 3


def told_by(plan: dict, events: list[dict]) -> dict | None:
    """日程里的这一场后来公布成了哪一场。一天排了几场的，按场地认；全公布了，场地对不上的也算换过了。"""
    hits = [x for x in events if covers(x, plan)]
    here = [x for x in hits if called(x, plan)] or [x for x in hits if same_spot(x, plan)]
    return here[0] if here else hits[0] if len(hits) >= (plan.get("of") or 1) else None


def merge_config(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = merge_config(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def add_builtin_accounts(cfg: dict) -> int:
    """把核实过的主催名单并进配置。每版名单只并一次，用户移除的不会每次启动又冒出来。"""
    book = json.loads((Path(__file__).parent / "organizers.json").read_text("utf-8"))
    w = cfg["weibo"]
    if w.get("builtin", 0) >= book["version"]:
        return 0
    uids, names = {a.get("uid") for a in w["accounts"]}, {norm_name(a["name"]) for a in w["accounts"]}
    new = [{"name": a["name"], "uid": a["uid"], "role": a["role"], "auto": True} for a in book["accounts"]
           if a["uid"] not in uids and norm_name(a["name"]) not in names]
    w["accounts"] += new
    w["builtin"] = book["version"]
    return len(new)


RELOOK = 6  # 规则改进后，一轮最多重取几条以前没认出来的长文
PARSER = 56  # 解析规则的版本，改进后加一，旧场次会重读原帖


def pics_of(p: dict) -> dict:
    """帖子里的图，编辑过的记下最后一次编辑的时间。没图也记下空的，表示看过了。"""
    edited = p.get("made") and p["at"] > p["made"]
    still = {"still": 1 if len({e["title"] for e in read_post(p, "主催")}) == 1 else 2} if p.get("still") else {}  # 视频的封面：1 是这条只说了一场，没有海报时先拿它顶上
    return {"pics": p["pics"][:9], **({"pics_at": p["at"].isoformat()} if edited else {}), **still} if "pics" in p else {}


def cam_of(p: dict, day: str, kind: str) -> dict:
    """帖子里写的能不能拍。没写也记下空的，表示看过了；只取到前半截的不算看过。"""
    if "text" not in p or re.search(r"(?:\.{3}|…)\s*全文\s*$", p["text"]):
        return {}
    return {"cam": find_cam(p["text"], day, (p.get("made") or p["at"]).date(), kind != "团体"), **({"dj": dj} if (dj := find_djs(p["text"])) else {}), **({"one": 1} if kind == "团体" and find_solo(p["text"]) else {}), **({"new": new} if kind != "团体" and (new := marked(p["text"])) else {}), **({"host": hosting(p)} if kind == "团体" else {})}


_GUEST = re.compile(r"[我本]团|小分队|(?:出演|出场|上台|登场)时间(?!表)|(?:出演|参演|出席|出勤|登场)(?:成员|人员)|特典(?:会)?时间|带来[^\n]{0,8}(?:演出|表演|舞台)|全员(?:出席|参演|出演)|[受应][^\n,。]{0,12}邀|邀请我|远征", re.I)  # 去别人那里演的团才这么写
_BOARD = re.compile(r"[本这下]周|周末|行程|日程|schedule|(?:活动|演出)(?:资讯|预告|安排|一览)|置顶|导航|汇总", re.I)  # 把去过、要去的几场写在一起的


def hosting(p: dict) -> int:
    """名单里算「团体」的号发的，是不是自己主办那一场的完整公告：只讲一天，写了票价或时间表，没有一句像是去别人那里演的。写明「主办：自己」的给 2，别的给 1（还要看她在不在阵容里，见 Engine._runs）。"""
    text, me = normalize(p["text"]), norm_name(clean_group(p.get("author") or ""))
    if _GUEST.search(text) or _BOARD.search(text) or len({d for _, d in find_event_dates(text, (p.get("made") or p["at"]).date())}) != 1 or not (find_prices(text) or is_free(text) or len(re.findall(_FROM_TO, text)) >= 5):
        return 0
    by = [norm_name(clean_group(m[1])) for m in re.finditer(r"(?m)^[^\w\n]*(?:主[办辦催]|承办|协办|出品)(?:方|单位|团体)?[^\w\n@]*[:|][^\w\n]*\n?[^\w\n]*([^\n]{2,30})", text)] + [norm_name(clean_group(m[1])) for m in re.finditer(r"@?([\w·\-]{2,24})\s*主[办辦催](?![方单])", text)]
    ours = [bool(me) and me in x for x in by]
    return 0 if ours and not any(ours) else 2 if any(ours) else 1


def meets(e: dict, p: dict) -> bool:
    """团体自己办的 OFF会、见面会：名字里有她们，或者是她们自己在招呼人来（见 hosting）。别家的见面会请了她们，不算。"""
    return meetup(e, p["text"], (p.get("made") or p["at"]).date()) and (norm_name(clean_group(p["author"])) in norm_name(e["title"]) or hosting(p) > 0)


_OF_DAY = ("rows", "spots", "ends", "uni", "slot", "cam", "dj", "one", "new", "host", "bill")  # 来源上只说某一天的：同一条帖子里的另一天不能照搬


def voices(p: dict) -> list[tuple[str, str]]:
    """一条微博里谁说了什么。转发的只看转发时说的话，「//@某某:」后面是某某说的。"""
    if not (s := p.get("said")):
        return [(p["author"], p["text"])]
    head, *rest = re.split(r"//\s*@", s["text"])
    return [(s["author"], head), *((m[1], m[2]) for r in rest if (m := re.match(r"([^\s:：]{2,30})\s*[:：](.*)", r, re.S)))]


def read_post(p: dict, kind: str) -> list[dict]:
    """编辑过的帖子照发帖那天来读：「今晚」说的是那天，演完的头几天也还认得。最后只留没过去的。"""
    made = p.get("made") or p["at"]
    ref = made if p["at"] - made <= dt.timedelta(days=60) else p["at"]  # 一直置顶、反复改的旧帖除外
    since = (p["at"].date() - dt.timedelta(days=1)).isoformat()
    return [e for e in parse_post(p["text"], ref, p.get("city_hint"), p.get("links"), keep_schedule=kind in ("主催", "手动"), own=kind in ("主催", "团体", "手动")) if e["date"] >= since]


def by_hand(url: str | None) -> set[str]:
    """核对过原帖、整场写在更正表里的那几天。"""
    return {k[:10] for k, x in MEND.get((url or "").split("?")[0].rpartition("/")[2], {}).items() if x.get("add", {}).get("title") and "act" not in x["add"]}


LEADS = json.loads((Path(__file__).parent / "leads.json").read_text("utf-8"))  # 别处找到、还没轮到看的原帖：[网址, 身份]。读法改好了要再看一遍的，添上或者换掉第三格的记号；记号是「重读」开头的，场次也当新帖再读一遍；「拆开」开头的，是以前并错了场，先从那一场里拿出来再读


def own_guests(post: dict, e: dict, homes, crew: list[dict]) -> bool:
    """自己的场，「嘉宾:」下面只列了客人：「莫莫2025生诞祭」莫莫是自家的，或者「甲团某某二周年ONEMAN」写着自己。写「演出团体」的是全部名单，不补。"""
    me, title = clean_group(post["author"]), norm_name(e["title"])
    if any(norm_name(n) == norm_name(me) or homes.of(n) == post.get("uid") for n in e["lineup"]) \
            or not re.search(r"(?mi)^[^\w\n]*(?:特邀|参演|助演)?(?:嘉宾|guests?)(?:团[队体])?[ \t]*(?::?[^\w\n]*$|:?[ \t]*@)", normalize(post["text"])):
        return False
    hers = [x for m in crew for x in (norm_name(m["n"]), norm_name(m["r"])) if len(x) > 1] if born(e["title"]) else []
    short = norm_name("".join(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", me)))  # 「甲团某某INFINITE」场名里只写前半截
    return any(x in title for x in hers) or len(short) > 2 and short in title and bool(re.search(r"周年|anniversary|毕业|(?:one|1)\s*-?\s*man", e["title"], re.I))


_WE_PLAY = re.compile(r"(?m)^[^\w\n]*(?:出演|出席|参演|登场)(?:成员|人员|阵容)[^\w\n@]*(.*(?:\n.*@.*)*)")


def we_play(post: dict) -> bool:
    """自己发的演出，「出演成员:」底下 @ 的都是自己团的人，「出演团体:」另外写着来帮忙的团：自己也在台上。"""
    me = norm_name(clean_group(post["author"]))
    m = _WE_PLAY.search(normalize(post["text"]))
    return bool(m) and len(me) > 2 and sum(norm_name(a).endswith(me) and norm_name(a) != me for a in re.findall(r"@([^\s@]+)", m[1])) >= 2


class Engine:
    public = False  # 结果会不会公开出去（GitHub 版）

    def __init__(self, cfg: dict, store: Store, save_config=lambda: None):
        self.cfg, self.store, self.save_config = cfg, store, save_config
        self.homes = Homes(store, cfg["weibo"]["accounts"])
        self.cast = Cast(store, self.homes)
        self.cast.also, self.cast.loose, self.cast.herald = self.follow, self.loose, self.herald
        self.cast.hosts = lambda: [a["uid"] for a in self.cfg["weibo"]["accounts"] if a["role"] == "主催" and a.get("uid") in self.homes.known.values()]
        self.home: dict[str, str] = {}     # 主催常驻的城市（GitHub 版）
        self.health: dict[str, dict] = {}
        self.delays: deque[float] = deque(maxlen=50)
        self.stop = threading.Event()
        self._warned: set[str] = set()
        self.slips: dict[str, str] = {}  # 这次运行里哪几步出过错
        self.spent: Counter = Counter()  # 这次运行里每一步用了几秒
        self.locked: dict[str, float] = {}  # 主页要登录才能看的账号 → 发现时间
        self.word_no: dict[str, int] = {}
        self.login: sources.Weibo | None = None  # 只拿来看锁着的主页的小号（GitHub 版）
        self.fed: dict[str, float] = {}    # uid → 上次在小号的关注流里见到的时间
        self.feed_ok = False               # 这次读到了关注流，而且跟上次接得上
        self.near: list[str] = []           # 成员资料先补哪些城市（GitHub 版）
        self.prefer: set[str] = set()       # 这些账号（uid）看得更勤：每轮都看，排在最前
        self.batch, self.login_left, self.by_login = 8, 0, set()  # 一轮轮流看几个账号；还能用小号看几个锁着的主页，留给哪几个
        self.peeked: dict[str, float] = {}  # uid → 上次用小号看它主页的时间；rest → 小号歇到什么时候
        self.round_no = 0
        self.relook = RELOOK
        self.more: list[tuple[str, str]] = []  # 单独补看的原帖：(网址, 谁发的)
        self.checked: dict[str, int] = {}   # 账号 → 上次在第几轮看过
        self.access: dict[str, str] = {}    # uid → open 能看主页 / search 只能靠搜索 / blind 都看不到
        self.helped, self.helping, self.tape = False, None, None  # 有帮手分担；自己就是帮手（哪些活归自己）；正照着谁的记录做（见 mate.py）
        self._pool: tuple | None = None
        self.idle = False                   # 搜索歇着，这个账号这次没去看
        self.pages: deque[int] = deque(maxlen=200)  # 看过的主页各有几条帖子
        self.listed: list[int] = []         # 秀动上看过的城市各有几场
        self.hand_raw: bytes | None = None  # 更正.txt 上次读到的样子（本机版）

    def pool(self) -> Pool:
        """团名池：每个团一个正确写法。搭一次要小半秒，名字没有变就接着用。"""
        key = self.store.counts(), self.store.meta("people"), len(self.homes.known)
        if not self._pool or self._pool[0] != key or time.time() - self._pool[1] > 60:
            self._pool = key, time.time(), Pool(key[0], self.homes.of, json.loads(key[1] or "[]"))
        return self._pool[2]

    def meet(self, posts: list[dict]) -> None:
        """路过的微博里提到的成员名，记下来，好校正图上读出来的。"""
        had, pool = json.loads(self.store.meta("people") or "[]"), self.pool()
        new = {x for p in posts if not self._other(p) for x in people_in(p["text"], [p.get("author") or "", *(p.get("mentions") or ())], pool)} - {*had}
        if new:
            self.store.meta("people", json.dumps([*had, *sorted(new)][-3000:], ensure_ascii=False))

    def prune(self) -> int:
        """规则收紧后，把以前误收的（天偶、48 系、怀旧演唱会、歌手巡演、卖年卡的）清掉，认错的城市改对。收藏过的和主催、揭示板发过的不动。"""
        if anew := self.store.meta("rules") != str(PARSER):
            self.store.meta("rules", str(PARSER))
            self.store.meta("rules_at", now().isoformat())  # 这之前看过却没认出演出的帖子，再看一遍
        self.store.forget_groups(his_names())
        groups, orgs, n, off = self.store.groups(), {a["name"] for a in self._on_list() if a["role"] == "主催"}, 0, []
        pool, known = self.pool(), self.homes.of
        right = lambda m: x if not known(m) and known(x := pool.right(m)) else m  # 秀动上「SKStern」打成了「SKStem」：改对了，才知道是哪一家
        for e in (all_ := self.store.events()):
            kinds = {s["kind"] for s in e["sources"]}
            if lent := {s["url"] for s in e["sources"] if s.get("fresh")} & {s["url"] for x in all_ if x is not e and x["date"] == e["date"] for s in x["sources"] if not s.get("fresh")}:
                e["sources"] = [s for s in e["sources"] if s["url"] not in lent]  # 同一天另一场的时间表，早先贴错了地方
                self.store.patch(e["id"], sources=e["sources"], tt_note=None)
                self.store.drop_meta([f"tt:{e['id']}"])
            tidy = {k: v for k, v in (("title", clean_title(e["title"])), ("venue", clean_venue(e.get("venue"))), ("lineup", list(dict.fromkeys(map(right, split_names("\n".join(e["lineup"]))))))) if k not in hand.fixed(e)}
            if any(e.get(k) != v for k, v in tidy.items()):
                e.update(tidy)
                self.store.patch(e["id"], **tidy)
            city = venue_city(e.get("venue")) or (None if e.get("city") else find_city(e.get("venue")))
            if city and e.get("city") != city and "city" not in hand.fixed(e):
                e["city"], was = city, e.get("city")
                twin = next((x for x in all_ if x is not e and same_event(x, e)), None)
                if twin:  # 改对后发现早就有这一场
                    self.store.absorb(twin, e)
                    e["date"] = ""
                    n += 1
                    continue
                self.store.patch(e["id"], city=city, **({"told": False} if was else {}))  # 以前当成别的城市，没推过
            odd = {"prices": []} if any(p["price"] in (1, 2, 3, 4) for p in e["prices"]) else {}  # 「SVIP1权益」曾被认成 1 元
            if len(tiers := [p for p in e["prices"] if "摄影" not in p["name"]]) < len(e["prices"]):  # 摄影票不能单独入场
                self.store.patch(e["id"], prices=tiers)
                e["prices"] = tiers
            if re.fullmatch(r"(?:演出|活动)?(?:地址|地点|场地)", e.get("venue") or ""):
                odd["venue"] = None
            if at_hall_page(e.get("ticket_url")):
                self.store.patch(e["id"], ticket_url=None)
            if not e.get("retried") and (odd or e.get("detailed") and not (e.get("start") or e.get("open") or e["prices"])):
                own = next((s["url"] for s in e["sources"] if s["kind"] == "主催" and "weibo.com/" in (s["url"] or "")), None)
                self.store.patch(e["id"], detailed=False, retried=True, detail_url=e.get("detail_url") or own, **odd)  # 当时没认对原帖的写法，再读一次
            if e.get("pv") != PARSER and e.get("detailed") and e.get("detail_url") and kinds == {"揭示板"}:
                self.store.patch(e["id"], detailed=False, pv=PARSER)  # 以前没读懂详情帖的，用新规则再读一次
            text = " ".join([e["title"], *(e.get("hosts") or [])])
            loose = kinds <= {"秀动"} and not self._mixed(e["lineup"]) and (idol_score(text, e["lineup"], groups, orgs, e["title"])[0] < 2 or not is_hers(text, e["lineup"], groups, self._vetted()))
            own = {s["author"] for s in e["sources"] if s["kind"] not in ("揭示板", "秀动", "获批")}
            other = is_other(names=e["lineup"], title=f"{e['title']} {e.get('venue') or ''}") or any(map(is_other, own | set(e.get("hosts") or []))) \
                or bool(e["sources"]) and all((m := re.search(r"weibo\.com/(\d+)/", s["url"] or "")) and m[1] in _SINGERS for s in e["sources"])
            if not e.get("starred") and not e.get("hand") and "手动" not in kinds and (loose or other or is_overground(e["title"]) or is_goods(e["title"])
                                                                         or (band_night(e["title"], e["lineup"]) or "揭示板" not in kinds and bool(own) and all(map(self._band, own))) and not self._hers(e["lineup"])):
                off.append(e["id"])
        if self._too_many(len(off), len(all_), anew):
            off = []
        for i in off:
            self.store.delete(i)
        n += len(off) + self.settle_plans()
        self.dedupe()
        self.tell_news()
        return n

    def _too_many(self, off: int, total: int, anew: bool = False) -> bool:
        """平时一轮最多清掉一两场。一次要清掉六场以上的，多半是名录写错了：先不删，说一声。anew：规则刚改进过，本来就会多清一些，三成以上才拦。"""
        if off < 6 or anew and off * 10 < total * 3:
            self.store.drop_meta(["halt"])
            return False
        log.warning("要清理的太多，先不删：%d 场里的 %d 场", total, off)
        if not self.store.meta("halt") and not self.push("清理已暂停", f"有 {off} 场会被当成不收的演出删掉（一共 {total} 场），先没有删。\n刚改过 radar/others.json 的，请检查是不是写错了；真要去掉的，在 更正.txt 里写「屏蔽 名字」。",
                                                             f"https://github.com/{repo}/commits/main" if (repo := os.environ.get("GITHUB_REPOSITORY")) else "", urgent=True):
            self.store.meta("halt", now().isoformat())
        return True

    def settle_plans(self) -> int:
        """跑到不动为止：把来的团补进去以后，她们行程里写的场地、她们自己的预告，又能跟着对上。"""
        n, was = 0, self.store.shape()
        for _ in range(4):
            k = self._settle()
            n, had, was = n + k, was, self.store.shape()
            if not k or was == had:  # 手写定死的那几项，补多少遍都还是原样：存档没变就不用再跑
                break
        return n

    def _settle(self) -> int:
        """日程里先占位的场次，正式公布了就换成正式的那条，收藏跟着过去。"""
        n = 0
        with self.store.lock:
            all_ = self.store.events()
            for e in all_:
                if e.get("plan") and e.get("act") != MET and (x := self.hers(all_, e) if e.get("act") else told_by(e, [x for x in all_ if x["date"] == e["date"] and (x.get("city") or not (at := self.towns(x)) or e["city"] in at)])):
                    self._yield(e, x)
                    n += 1
            solid = [x for x in all_ if not x.get("plan") and (x.get("start") or x.get("open") or x.get("venue") or x.get("lent"))]
            for e in all_:  # 团体先发的生日预告，只说了哪天：正式的拼盘出来了，就并进去
                if not e.get("plan") and e not in solid and born(e["title"]) and {s["kind"] for s in e["sources"]} == {"团体"} and e["lineup"] and not e.get("ticket_url") and not e["prices"] \
                        and (x := self.hers(solid, {**e, "act": self.homes.of(e["lineup"][0]) or "?"})):
                    self.store.absorb(x, e)
                    n += 1
        return n + self.converge()

    def _yield(self, e: dict, x: dict) -> None:
        x["was"] = list(dict.fromkeys([*(x.get("was") or []), *(e.get("was") or []), f"{e['id']}|{e['first_seen']}"]))
        self.store.patch(x["id"], was=x["was"], **({"starred": True} if e.get("starred") else {}), **({} if x.get("city") and not x.get("base") or not e.get("city") or e.get("base") else {"city": e["city"], "base": None}))
        self.store.delete(e["id"])

    def _days_off(self) -> None:
        """团的行程里写着「1.16 武汉【身体原因遗憾缺席】」：那天那座城市，主催名单里有她们的，记成来不了；行程又改回来的，撤掉。"""
        shows = [e for e in self.store.events() if e.get("status") != "cancelled" and not e.get("plan")]
        for k in self.store.meta_keys("trip:"):
            book = json.loads(self.store.meta(k) or "{}")
            off, mine = book.get("off", {}), {x[2] for x in book.get("days", {}).values()} | {x[1] for x in book.get("off", {}).values()}
            for e in shows:
                if (x := off.get(e["date"])) and e.get("city") in (None, x[0]):
                    if (me := self._me(book.get("name") or "", names := [*e["lineup"], *(e.get("came") or ())], strict=True) or next((n for n in names if self.homes.of(n) == k[5:]), None)) and norm_name(me) not in norm_name(e["title"]):
                        self._gone(e, [me], {"url": x[1], "at": dt.datetime.fromisoformat(x[2])})
                elif e["date"] in book.get("days", {}) and (back := [n for n, u in (e.get("out") or {}).items() if u in mine and self.homes.of(n) == k[5:]]):
                    e["out"] = {n: u for n, u in e["out"].items() if n not in back} or None
                    self.store.patch(e["id"], out=e["out"])

    def _in_time(self, u: str, x: dict) -> bool:
        """她自己写的上台时间，正好在这一场开演以后、结束以前。"""
        if not x.get("start") or x.get("status") == "cancelled":
            return False
        a = int(x["start"][:2]) * 60 + int(x["start"][3:])
        z = int(x["end"][:2]) * 60 + int(x["end"][3:]) if x.get("end") else a + 180
        said = json.loads(self.store.meta(f"stand:{u}") or "{}").get(x["date"], {}).get("v", ())
        return any(v[4] is not None and a <= v[4] < (z if z > a else z + 1440) for v in said)

    def _moved_on(self, u: str, x: dict, w: tuple) -> bool:
        """她现在的行程表（写了好几天的那种）上，这一天只写着别的场馆；别的帖子也没说过这天在这里。"""
        if not w[1] or any(not stage_at(s) or at_hall(s, x["venue"]) for s in (w[1], *w[4:])) or not self.homes.known:
            return False
        days = json.loads(self.store.meta(f"trip:{u}") or "{}").get("days", {})
        said = json.loads(self.store.meta(f"stand:{u}") or "{}").get(x["date"], {})
        return sum(v[2] == w[2] for v in days.values()) > 1 and {said.get("k"), *said.get("more", {})} <= {None, w[2]}

    def _both_told(self, u: str, x: dict, w: tuple) -> bool:
        """写了在这里的那一条，几点上台也写了（一天赶两个场地的，各写了一个）：这一场的阵容早就公布了，也还是有她。"""
        return not x.get("start") and x.get("status") != "cancelled" and "lineup" not in hand.fixed(x) and any(len(self._on_at(u, x["date"], k)) == len({w[1], *w[4:]}) for k in ((w[2], None) if w[4:] else (w[2],)))  # 两处分开两条写的，合起来数

    def _on_at(self, u: str, day: str, url: str | None = None) -> set[int]:
        """她那天几点上台：写在 url 这一条里的；没给 url，就是那天写过的全部。"""
        said = json.loads(self.store.meta(f"stand:{u}") or "{}").get(day, {})
        parts = {said.get("k"): said.get("own") or said, **said.get("more", {})}
        return {int(t) for p in ([said, *parts.values()] if url is None else [parts.get(url) or {}]) for t in [*(v[4] for v in p.get("v", ()) if v[4] is not None), *p.get("z", ())]}

    def converge(self) -> int:
        """官宣以前，几个团的行程里都写着同一天、同一个地方：那里多半有一场，先占个位，公布了就换掉。那里已经有一场、还没公布阵容的，把写了要去的团补进去。"""
        today, said, want, n, known, named, twice, wings, vows, tag, pool = now().date().isoformat(), {}, {}, 0, {}, {}, set(), {}, {}, {}, None
        uid_of = lru_cache(maxsize=None)(self.homes.of)  # 这一遍里不会变，同一个名字不反复去查
        self._days_off()
        fresh, guess = (now() - dt.timedelta(days=30)).isoformat(), set()  # guess：场地是我们照惯例推断的，不是她们写明的
        for x in sorted(self.store.names(), key=lambda x: (len(x), x)):
            if (u := uid_of(x)) and x == clean_group(x):
                known.setdefault(u, x)
        teams = {*self.homes.known.values()}
        host = {a["uid"]: norm_name(clean_group(a["name"])) for a in self.cfg["weibo"]["accounts"] if a["role"] == "主催" and a.get("uid") and a["uid"] not in teams and not self.cast.crew(a["uid"])}  # 只办演出、自己不上台的主催，行程里写的是它办的场，不是去演
        runs = {a["uid"] for a in self.cfg["weibo"]["accounts"] if a["role"] == "主催" and a.get("uid")}
        held = {(x["date"], s["url"]) for x in self.store.events(hidden=True) if not x.get("plan") and x["lineup"] and len({s["author"] for s in x["sources"] if s["kind"] == "主催"}) == 1 for s in x["sources"] if s["kind"] == "主催"} if runs & teams else set()  # 旗下的团没有自己的主页、用的是主催的账号：那条帖子办的是别人的拼盘，已经收成一场了，不是她们的行程
        for k in self.store.meta_keys("trip:"):
            if k[5:] in host or k[5:] in _SINGERS or self.cast.one_of(k[5:]):  # 成员自己的主页，她的团自己会写
                continue
            book = json.loads(self.store.meta(k) or "{}")
            page, book["name"] = book.get("name") or "", self.cast.soon.get(k[5:], {}).get("names", [known.get(k[5:]) or book.get("name")])[0]  # 官号没了、由成员代发的，写团名
            tag[k[5:]] = page if norm_name(book["name"]) in norm_name(page) else book["name"]  # 「黑匣星_SKStern」：起名用账号上的写法，跟她们自己的预告一样叫「黑匣星 昼生日SP」
            if book.get("name") and split_names(clean_group(book["name"])) and not is_other(book["name"]) and not self._band(book["name"]):  # 「某某偶像事务所」不是上台的团
                guess |= {(day, k[5:]) for day in book.get("bare", ())}
                for day, (city, spot, url, at, *more) in book["days"].items():
                    if day >= today and not (k[5:] in runs and (day, url) in held):
                        said.setdefault((day, city), {})[k[5:]] = (book["name"], spot, url, at, *more)  # more：一天跑两处的，另一个场地
                        wings |= {(day, k[5:], h): f"{h} {w}" for h, w in book.get("wing", {}).get(day, {}).items()}  # 写明了是哪个馆：「MAO Livehouse 中大二号馆」
                        named[day, k[5:]], _, _ = (what := book.get("what", {}).get(day, "")).partition("\t")
                        if len(stages(what)) > 1:  # 那天写了两个场馆
                            twice.add((day, k[5:]))
                vows.update({(day, k[5:]): (book["name"], line) for day, what in {**book.get("what", {}), **{d: x[0] for d, x in book.get("host", {}).items()}}.items() for line in what.split("\n")[:1] if day >= today and re.search("主[办催]", line)})
        for x in self.store.events():  # 团体自己发的「1.16 某某生日SP」也是一条行程
            if _solo(x) and x.get("city") and not x.get("base"):
                her = said.setdefault((x["date"], x["city"]), {}).setdefault(x["act"], (x["plan"][0], None, x["sources"][0]["url"], x["sources"][0]["at"]))
                if not her[1] and (at := next((s for s, c in stages(x.get("venue")).items() if c == x["city"]), None)):
                    said[x["date"], x["city"]][x["act"]], wings[x["date"], x["act"], at] = (her[0], at, *her[2:]), f"{at} {wing(x['venue'], at)}".strip()
        for x in self.store.events():  # 「毕业sp设在1月10号」没写城市：平时只在一座小城市演，那天常跟她们同台的团也写着在那里，就是那里
            if _solo(x) and not x.get("city") and len(at := self.towns(x)) == 1 and at[0] not in ("上海", "北京", "广州", "深圳", *_BIG) and self._together(x["act"], {*said.get((x["date"], at[0]), {})} - {x["act"]}, at[0]):
                said[x["date"], at[0]].setdefault(x["act"], (x["plan"][0], None, x["sources"][0]["url"], x["sources"][0]["at"]))
        with self.store.lock:
            self._to_fairs((day, named[day, u].strip().split("\n")[0], u, clean_group(name), url) for (day, _), who in said.items() for u, (name, _, url, *_) in who.items() if named.get((day, u)))  # 漫展的节目比她们的行程晚收到的，也接上
        same_team = lambda ns: {uid_of(n) or norm_name(n) for n in ns}  # 「空色轨迹」「空色軌跡」是同一个团，不为换个写法反复改
        with self.store.lock:
            live = self.store.events(hidden=True)  # 更正.txt 里删掉的也在内：来的团有了去处，不用再占一个位
            for x in live:  # 以前把主催自己当成一个团补进去的
                if off := {m for m in x.get("met") or () if norm_name(m) in host.values() or not split_names(m)}:
                    x["lineup"], x["met"] = [m for m in x["lineup"] if m not in off], [m for m in x["met"] if m not in off]
                    self.store.patch(x["id"], lineup=x["lineup"], met=x["met"])
                    n += 1
                if x.get("act") != MET and stages(x.get("venue")) and "lineup" not in hand.fixed(x) and (off := {m for m in x.get("met") or () if (u := uid_of(m)) and (w := said.get((x["date"], x.get("city")), {}).get(u)) and self._moved_on(u, x, w)}):
                    x["lineup"], x["met"] = [m for m in x["lineup"] if m not in off], [m for m in x["met"] if m not in off]  # 「1.9²(聚8➕新世界)」改成了「1.9(聚8)」：照旧行程并进来的，跟着去新写的那一处
                    self.store.patch(x["id"], lineup=x["lineup"], met=x["met"])
                    n += 1
                if (came := x.get("came")) and (rest := [m for m in x["lineup"] if m not in came]) and (off := {m for m in came if (u := uid_of(m)) and any(uid_of(o) == u for o in rest) or self._me(m, rest, strict=True)}):  # 自己说要来的，主办后来用另一种写法列上了：留主办写的
                    x["lineup"], x["came"] = [m for m in x["lineup"] if m not in off], {m: v for m, v in came.items() if m not in off}
                    self.store.patch(x["id"], lineup=x["lineup"], came=x["came"])
                    n += 1
                if x["lineup"] and str(x.get("act")).isdigit() and not x.get("plan") and (me := next((clean_group(s["author"]) for s in x["sources"] if f"/{x['act']}/" in s["url"]), "")) and norm_name(me) in norm_name(x["title"]) and not self._me(me, [*x["lineup"], *(x.get("out") or ())]):
                    x["lineup"] = [*x["lineup"], me]  # 从她们自己的生日预告来的那一场，后来公布的名单只写了别的团
                    self.store.patch(x["id"], lineup=x["lineup"])
                    n += 1
                if x.get("met") and {*x["lineup"]} <= {*x["met"]} and (hers := [m for m in self.cast.whose(x["title"], x.get("plan")) if m not in x["lineup"]]):  # 寿星自己的团一定在
                    x["lineup"] = [*hers, *x["lineup"]]
                    self.store.patch(x["id"], lineup=x["lineup"])
                    n += 1

            def usual(names: list[str]) -> list[str]:
                """写进存档的，用跟网页上一样的写法。"""
                nonlocal pool
                pool = pool or self.pool()
                return list(dict.fromkeys(map(pool.usual, names)))

            def join(x: dict, new: list[str], sure: bool = False) -> None:
                """sure：她们自己点了这一场的名字，不是照着日子和地方猜的。"""
                nonlocal n
                if "lineup" in hand.fixed(x):
                    return
                new, had = usual(new), x["lineup"] or self.cast.whose(x["title"], x.get("plan"))
                x["lineup"] = [*had, *(m for m in new if m not in had)]
                x["met"] = list(dict.fromkeys([*(x.get("met") or []), *(new if not sure else ())]))
                self.store.patch(x["id"], lineup=x["lineup"], met=x["met"])
                bill[x["id"]] = [*x["lineup"], *bill[x["id"]]]
                n += 1

            def less(w: tuple, done) -> tuple | None:
                """一天跑两处的，这一处说定了（done），还剩另一处；只去一处的，就没有了。"""
                done = {*done} | (_TOWER if _TOWER & {*done} else set())
                left = [s for s in (w[1], *w[4:]) if s and s not in done]
                return (w[0], left[0], *w[2:4], *left[1:]) if 0 < len(left) < len(w) - 3 else None
            lone = set()  # 只有一个团写了的占位
            mine = {(hand.before(x, "date"), hand.before(x, "city"), " ".join(filter(None, (next(iter(stages(at := hand.before(x, "venue"))), at), x.get("wing") or wing(at)))) or None): x for x in live if x.get("act") == MET}
            bill = {x["id"]: [*x["lineup"], *(x.get("came") or ()), *self._drawn(x["id"])] for x in live}
            team = {x["id"]: {u for m in bill[x["id"]] if (u := uid_of(m))} | ({x["act"]} if str(x.get("act") or "").isdigit() else set()) for x in live}

            def place(x: dict) -> str | None:
                """这一场在哪。只写着「MAO Livehouse」的，看名单上的团行程里写的是哪个馆。"""
                at = [*_one_place({w: [] for m in bill[x["id"]] if (u := uid_of(m)) for s in stages(x.get("venue")) if (w := wings.get((x["date"], u, s)))})]
                return at[0] if len(at) == 1 and at_hall(at[0], x["venue"]) and len(wing(at[0])) > len(wing(x["venue"])) else x.get("venue")

            def borrow(x: dict) -> dict:
                """主办还没说在哪，来的团的行程里连场地也写了：「12.31(1933)」。那天还有别的场、写了两个场馆的团不算，几个团说得不一样的不算。只记在 lent，网页上先写着，海报和主办说了就听他们的。"""
                told = {u: wings.get((x["date"], u, w[1]), w[1]) for u, w in said.get((x["date"], x.get("city")), {}).items() if w[1] and not w[4:] and (x["date"], u) not in twice and [x["id"]] == [y["id"] for y in _lit([y for y in live if y["date"] == x["date"] and (y is x or y.get("act") != MET) and u in team[y["id"]]])]}
                top = (Counter(filter(wing, told.values())).most_common(1) or [("", 0)])[0]
                if x.get("act") != MET and top[1] > 2 and "lineup" not in hand.fixed(x) and (off := {m for m in x.get("met") or () if (s := told.get(uid_of(m))) and stages(s) == stages(top[0]) and not at_hall(s, top[0])}) and top[1] > 2 * len(off):
                    x["lineup"], x["met"] = [m for m in x["lineup"] if m not in off], [m for m in x["met"] if m not in off]  # 同一家场馆的两个厅各办各的：十来个团写「Pro厅」，照日子并进来的一个写「mini厅」，她去的是另一场
                    self.store.patch(x["id"], lineup=x["lineup"], met=x["met"])
                    bill[x["id"]], team[x["id"]] = [m for m in bill[x["id"]] if m not in off], team[x["id"]] - {*map(uid_of, off)}
                    told = {u: s for u, s in told.items() if at_hall(s, top[0])}
                at = {*told.values()} if x.get("act") != MET or len(told) > 1 else ()  # 几个团凑出来的「某地 拼盘演出」：至少两个团写了同一处才算
                at = next(iter(at)) if len(at := _one_place({s: [] for s in at})) == 1 else None
                x["venue"], new = at, {"lent": at} if at != x.get("lent") else {}
                x.update(new)
                return new

            for x in live:
                new = {}
                if (her := _solo(x) and x.get("base")) or x.get("base") or not x.get("city"):  # 官宣没写在哪座城市（或者只是照主催常在的城市猜的），来的团自己的行程里写了
                    if len(at := {city for (day, city), who in said.items() if day == x["date"] and ({x["act"]} if her else team[x["id"]]) & {*who}}) == 1:
                        x.update(new := {"city": at.pop(), "base": None})
                if x.get("status") != "cancelled" and x.get("city") and not x.get("venue") and (x.get("act") != MET or not x.get("base")):
                    new |= borrow(x)
                if new:
                    self.store.patch(x["id"], **new)
                    n += 1
            for (day, u), (who, say) in vows.items():  # 「12.31 夏至×宫灯百合联合主办🌿出道场」：点了主催的名字，那天这家主催正好排着一场
                at = find_city(say)
                if len(there := _lit([x for x in live if x["date"] == day and x.get("plan") and not x.get("act") and x.get("status") != "cancelled" and len(x["plan"][0]) > 1 and x["plan"][0] in norm_name(say) and x["plan"][0] != norm_name(clean_group(who)) and (not at or x.get("base") or x["city"] == at)])) == 1:
                    x, name = there[0], re.match(r".*?主[办催]", billed(say)[0])
                    if name and "名字待公布" in x["title"] and not re.search("联合|共同|×", x["title"]) and re.search("联合|共同|×", name[0]):
                        x["title"] = re.sub(r"\s*((?:联合|共同)主)", r" \1", name[0]) + "（名字待公布）"
                        self.store.patch(x["id"], title=x["title"])
                        n += 1
                    she = lambda m: uid_of(m) == u or norm_name(clean_group(m)) == norm_name(clean_group(who))
                    if any(map(she, x.get("met") or ())):  # 早先是照日子猜的，现在她们自己写明了
                        x["met"] = [m for m in x["met"] if not she(m)]
                        self.store.patch(x["id"], met=x["met"])
                    if not any(map(she, bill[x["id"]])):
                        join(x, [clean_group(who)], sure=True)
            towns = {}

            def maybe(x: dict, city: str) -> bool:
                """在这座城市，或者没写城市、也看不出多半在别处的。"""
                if not x.get("city") and x["id"] not in towns:
                    towns[x["id"]] = self.towns(x)
                return x.get("city") == city or not x.get("city") and (city in towns[x["id"]] or not towns[x["id"]])
            for (day, city), who in sorted(said.items()):
                near = [x for x in live if day in (x["date"], hand.before(x, "date")) and x.get("act") != MET and not _solo(x)]  # 更正.txt 里改了日期的，团的行程里还写着原来那天：去的就是它
                here = [x for x in near if x.get("city") in (city, None)]
                on = lambda uid, x: x.get("act") == uid or any(uid_of(m) == uid or norm_name(m) == norm_name(clean_group(who[uid][0])) for m in bill[x["id"]])
                free, spots = {}, {}
                for u, w in who.items():
                    for x in near:
                        if w and on(u, x):  # 另一条写着她当天还赶去别处，几点上台也写了的，那一处还在
                            also = w[1] and not w[4:] and (halls := stages(x.get("venue"))) and not any(at_hall(w[1], h) for h in halls) and self._on_at(u, day, w[2]) and len(self._on_at(u, day)) > 1
                            w = w if also else less(w, stages(x.get("venue")))
                    free |= {u: w} if w else {}
                for x in here:  # 一个团只写了自己几点在哪上台（见 _hold），别的团写了那天那里办的是什么：就是这一场，用那个名字；只写了时间地点的那个团，是照场馆推断的
                    slot = hand.before(x, "title")
                    if x.get("plan") and x.get("start") and str(x.get("act") or "").isdigit() and slot.endswith("演出") and (city in slot or (x.get("venue") or city) in slot) and (at := stage_at(x.get("venue"))) \
                            and (name := one_bill([billed(named.get((day, u), "")) for u, w in who.items() if [at[0]] == [s for s in (w[1], *w[4:]) if s]])[0]) and name != slot and not any(y is not x and y.get("city") == city and named_in(name, y["title"]) for y in near):
                        go = [u for u, w in free.items() if w[1] == at[0] and not w[4:]]
                        if x["title"] == slot:  # 更正.txt 里写了名字的，名字不动，团照样补进来
                            x["title"], x["met"], n = name, list(dict.fromkeys([*x["lineup"], *(x.get("met") or ())])), n + 1  # 重读过她那条的，也还是照场馆推断的
                            self.store.patch(x["id"], title=name, met=x["met"])
                        for sure in (True, False):
                            if new := [clean_group(free[u][0]) for u in go if is_the_one(named.get((day, u), ""), name) == sure]:
                                join(x, new, sure)
                        free = {u: w for u, w in free.items() if u not in go}
                hosts = _lit([x for x in here if x.get("plan") and x.get("city") == city and self._open(x, bill[x["id"]])])
                if len(hosts) == 1:  # 事务所预告了自己办的一场，旗下的团行程里也写着那天去那座城市：去的就是这一场
                    x, kin = hosts[0], same_team(hosts[0]["plan"])
                    if new := [u for u, w in free.items() if u in kin and not (w[1] and x.get("venue") and not any(at_hall(wings.get((day, u, s), s), place(x)) for s in (w[1], *w[4:])))]:
                        join(x, [clean_group(free[u][0]) for u in new])
                        free = {u: v for u, w in free.items() if (v := less(w, stages(x.get("venue"))) if u in new else w)}
                    if city not in ("上海", "北京", "广州", "深圳", *_BIG) and not any(y is not x and y.get("city") == city and y.get("status") != "cancelled" for y in here) and (new := [u for u, w in free.items() if not w[1] and not w[4:] and w[3] >= fresh and not named.get((day, u), "").count("漫展")]):
                        join(x, [clean_group(free[u][0]) for u in new])  # 小城市当天只有这家主催排着一场，只写了城市的，去的也是这里（拿旧帖对过，九成以上是）；算推断的，官宣了时间地点就照官宣
                        free = {u: w for u, w in free.items() if u not in new}
                for u in list(free):  # 行程里写了活动的名字：「参与年会汇报成员」，去的就是那天的年会
                    if len(there := _lit([x for x in here if x.get("city") == city and x.get("status") != "cancelled" and "名字待公布" not in x["title"] and not _ALONE.search(x["title"]) and not born(x["title"]) and clean_group(free[u][0]) not in (x.get("out") or ()) and (is_the_one(named.get((day, u), ""), x["title"]) or is_the_place(named.get((day, u), ""), x.get("venue")))])) == 1 and not on(u, there[0]):  # 早就在这一场里的，剩下的是当天另一处
                        w = free.pop(u)
                        join(there[0], [clean_group(w[0])], sure=True)
                        team[there[0]["id"]].add(u)
                        if there[0].get("lent") or not there[0].get("venue"):  # 她们在哪演，也就是这一场在哪
                            new = borrow(there[0])
                            if new:
                                self.store.patch(there[0]["id"], **new)
                        free |= {u: v} if (v := less(w, stages(there[0].get("venue")))) else {}
                for u, w in free.items():
                    for s in (w[1], *w[4:]) if w[1] else ():
                        spots.setdefault(wings.get((day, u, s), s), []).append(u)
                spots = _one_place(spots, [place(x) for x in here])
                spots = dict(sorted(spots.items(), key=lambda s: not any(at_hall(s[0], place(x)) for x in here)))  # 已经有场次的先对：一天跑两处的，才知道还剩哪一处
                most = max((len({*us}) for us in spots.values()), default=0)
                for spot, us in spots.items():
                    if not (us := [u for u in dict.fromkeys(us) if u in free]):
                        continue
                    there = _lit([x for x in here if at_hall(spot, place(x))])
                    if there := [x for x in there if x["date"] == day] or there:  # 更正.txt 里搬走的那场，跟留在那天的比，先算留下的
                        x = there[0]
                        if len(there) == 1 and stage_at(x["venue"]) and all(at_hall(s, spot) for s in spots if at_hall(s, place(x))):  # 几个团分在两个馆、这一场没写是哪个馆的，说不准
                            if new := us if self._open(x, bill[x["id"]]) or self._on_shelf(x, bill[x["id"]]) else [u for u in us if len(bill[x["id"]]) < 4 and self._in_time(u, x) or self._both_told(u, x, said[day, city].get(u, free[u]))]:
                                join(x, [clean_group(free[u][0]) for u in new])
                            elif _ALONE.search(x["title"]) and "lineup" not in hand.fixed(x):  # 那天那家场馆只排着别家的专场，名单上没有她：不能算她有了去处，跟只写了城市的一起算
                                continue
                    elif len(us) > 1 and city in _BIG and sum(not w[1] for w in free.values()) >= 3 * most:  # 一两个团说在某馆，另外十几个团只说在这座城市：先合成一条，等官宣
                        continue
                    elif len(us) > 1:
                        if len(spots) == 1 and city not in ("上海", "北京") and not any(x["city"] == city for x in here):  # 那天全城没有别的演出：只写了城市的，去的多半也是这里
                            us = [*us, *(u for u, w in free.items() if not w[1])]
                        want[day, city, spot] = [free[u] for u in us]
                    elif len(spots) == 1 and not any(x["city"] == city for x in here) and city not in ("上海", "北京", "广州") and (more := [u for u, w in free.items() if not w[1]]) and not (len(more) > 2 and city in _BIG):  # 那天全城还没有别的演出，一个写了场地、一个只写了城市
                        want[day, city, spot] = [free[u] for u in (*us, *more)]
                        us = [*us, *more]
                    elif (name := one_bill([billed(named.get((day, us[0]), ""))])[0]) and not free[us[0]][4:] and not any(named_in(name, x["title"]) for x in live if x["date"] == day and x.get("act") != MET) \
                            and not any(x.get("city") == city and not stages(x.get("venue")) and not str(x.get("act") or "").isdigit() and self._open(x, bill[x["id"]]) for x in here):  # 同城还有没说在哪、也没公布阵容的，说不准是不是同一场。只有一个团写着，日子、场馆、活动名都全：「2027年1月3日 星映津湾 Vol.02 梦歌音乐现场」
                        want[day, city, spot] = [free[us[0]]]
                        lone.add((day, city, spot))
                    elif (at := stage_at(spot)) and at[1] in (city, None) and not (at[0] in _TOWER and _TOWER & {*spots} - {at[0]}) and (w := free[us[0]])[3] >= fresh and not w[4:] and (day, us[0]) not in guess | twice and (city in ("上海", "北京") or sum(not w[1] for w in free.values()) < 3 and (city == "广州" or not any(x["city"] == city and not (x.get("venue") and (fair_name(x) or len(bill[x["id"]]) < 2 and _ALONE.search(x["title"]))) for x in here))) and not any(maybe(x, city) and not place(x) and not str(x.get("act") or "").isdigit() and self._open(x, bill[x["id"]]) and not (x.get("city") and born(x["title"]) and {s["kind"] for s in x["sources"]} == {"团体"}) for x in here):  # 只有一个团写着，可哪天、哪个场馆写得明明白白：「2027.1.22上海 新世界树」。那天好几个团只写了城市的（上海、北京以外），多半就是同一场，不另占
                        want[day, city, spot] = [w]
                        lone.add((day, city, spot))
                    else:
                        continue
                    free = {u: v for u, w in free.items() if (v := less(w, stages(spot)) if u in us else w)}
                if len(pit := [k for k in want if k[:2] == (day, city) and k[2] and k not in lone]) == 1 and not any(self._open(x, bill[x["id"]]) or self._on_shelf(x, bill[x["id"]]) for x in here if x.get("status") != "cancelled"):
                    busy = [t for w in want[pit[0]] for u, o in who.items() if o[0] == w[0] for t in self._on_at(u, day)]  # 写了几点上台、场地还没写的：城里别的场都公布了，只有这里没有，她的时间又正好是空着的
                    if len(busy) >= 3 and (new := [u for u, w in free.items() if not w[1] and not w[4:] and len(on_at := self._on_at(u, day)) == 1 and all(min(busy) - 60 <= t <= max(busy) + 60 and min(abs(t - b) for b in busy) >= 10 for t in on_at)]):
                        want[pit[0]] += [free[u] for u in new]
                        free = {u: w for u, w in free.items() if u not in new}
                lost = {} if city in ("上海", "北京") else {u: w for u, w in free.items() if w[1]}  # 只有她一个写了场地，别家在不在一处说不准
                free = {u: w for u, w in free.items() if not w[1]}  # 写了场地的，说的是那个场地
                sp = {x["act"] for x in live if _solo(x) and x["date"] == day and x.get("city") == city} & {*free}  # 小地方同一天两家过生日，多半在同一场
                full = city not in ("上海", "北京", "广州", "成都") and any(x.get("city") == city and x.get("status") != "cancelled" and len({*x["lineup"]}) >= 5 for x in here)  # 那天城里已经有一场阵容齐的拼盘：多出来一两家只写了城市的，多半也是去那里
                if len(free) >= (5 if city in ("上海", "北京") else 3 if city in ("广州", "深圳", "成都", "武汉", "杭州") and len(sp) < 2 else 2) + 2 * full and (len(free) > 7 and city in _BIG or not any(k[:2] == (day, city) and k not in lone for k in want)) and not any(self._open(x, bill[x["id"]]) or not bill[x["id"]] and not _ALONE.search(x["title"]) for x in here if not str(x.get("act") or "").isdigit() and not (x.get("plan") and len(free) > 3) and not (len(free) > (4 if city == "广州" else 7) and city in ("广州", *_BIG) and (bill[x["id"]] and _OWN_DAY.search(x["title"]) or {s["kind"] for s in x["sources"]} == {"团体"} and not (x.get("start") or x.get("open") or x["prices"]))) and not (x.get("venue") and fair_name(x) and city in ("上海", "北京", "广州", *_BIG)) and (x["city"] or any(on(u, x) or any(f"/{u}/" in s["url"] for s in x["sources"]) for u in who) or not bill[x["id"]] and city in self.towns(x))):  # 只写了城市的，多几个团才算；同城还有没公布阵容的，说不准是不是那一场（一个团自己的生日预告不算；事务所预告的自家场次，别家来了四个团以上的，多半是另一场；大城市的漫展是另一处；没写城市的，看是不是要来的团发的、发的人平时在不在这里）
                    want[day, city, None] = [*free.values(), *lost.values()]
            for (day, city, at), who in want.items():
                spot, part = (stage_at(at) or (None,))[0], wing(at)  # 「MAO Livehouse 中大二号馆」：场馆、哪个馆分开记
                who = sorted(who, key=lambda w: w[3], reverse=True)
                names = [clean_group(w[0]) for w in who]
                here = {u: named.get((day, u), "") for u, o in said[day, city].items() if any(w[0] == o[0] for w in who) and (not o[4:] or spot in stages(named.get((day, u))))}
                name, k = one_bill([*map(billed, here.values())])
                if _ALONE.search(name) and k < len(who) or any(y["date"] == day and y.get("city") in (city, None) and y.get("act") != MET and named_in(name, y["title"]) and named_in(y["title"], name) for y in live):
                    name = ""  # 一家自己的专场，不拿来叫几家一起的
                if name and _ALONE.search(name) and len(who) == 1 and norm_name(names[0]) not in norm_name(name):
                    name = f"{names[0]} {name}"
                title = name or f"{spot or city} 拼盘演出（名字待公布）"
                fold = sorted(x["id"] for x in live if _solo(x) and x["date"] == day and x.get("city") == city and x["act"] in said[day, city] and any(w[0] == (o := said[day, city][x["act"]])[0] and (not o[4:] or at_hall(at, x.get("venue"))) for w in who))  # 寿星自己发的预告，说的就是这一场：网页上合成一条；一天跑两处的，只算她写的那一处
                party = [(u, f["title"]) for u, w in said[day, city].items() if not w[4:] and any(w[0] == o[0] for o in who) and all(x["act"] != u for x in live if x["id"] in fold) for f in self._feasts(f"{int(day[5:7])}.{int(day[8:])} " + named.get((day, u), "").partition("\n")[0], dt.date.fromisoformat(day), tag.get(u) or w[0], u) if not any(o[0] != w[0] and norm_name(clean_group(o[0])) in norm_name(f["title"]) for o in who)]  # 「1.10 上海 新世界树 生日sp」：行程里就写着是谁的什么场；写着别的团名的，过生日的是她们
                feast, stars = [t for _, t in party], {u for u, _ in party} | {x["act"] for x in live if x["id"] in fold}
                low = [clean_group(o[0]) for w in who for u, o in said[day, city].items() if o[0] == w[0] and u not in stars and not any(is_the_one(here.get(u, ""), t) for t in (*feast, *(x["title"] for x in live if x["id"] in fold)))] if stars else []  # 并进别人生诞的：除了寿星那几个团，都是照日子和地方推断的
                near = {*map(norm_name, names)}
                hours = {t for w in here.values() if re.search(r"open|入场|开场", w, re.I) and all(t := find_times(w))}  # 「OPEN 12:00/START 12:30」：整场的入场、开演，有团写了就带上
                gate = dict(zip(("open", "start"), next(iter(hours)))) if len(hours) == 1 else {"open": None, "start": None}
                k = (day, city, at) if (day, city, at) in mine else next((k for k in mine if k[:2] == (day, city) and k not in want and len({*map(norm_name, mine[k]["lineup"])} & near) > (0 if at and k[2] and at.startswith(k[2]) else 1)), None)  # 先前只写了「育音堂」，现在写明是音乐公园：还是那一条
                if k and k[2] and at and k[2] != at and k[2].startswith(at):  # 以前写明过是南馆，这回的行程里只写了「SD Livehouse」：还是南馆
                    at, part = k[2], wing(k[2])
                if (x := mine.pop(k, None)) and k[2] != at:  # 场地刚知道的，还是那一场
                    self.store.patch(x["id"], venue=spot, wing=part)
                src = {"kind": "团体", "author": who[0][0], "url": who[0][2], "at": who[0][3], "delay": 0}
                if x and k[2] == at and x["title"] == title and (same_team(x["lineup"]) == same_team(names) or x["lineup"] == usual(names)) and x["sources"][0]["url"] == src["url"] and (x.get("fold") or []) == fold and (x.get("feast") or []) == feast:
                    if any(x.get(k) != v for k, v in gate.items()):
                        self.store.patch(x["id"], **gate)
                    if same_team(x.get("near") or []) != same_team(low) and (x.get("near") or []) != usual(low):
                        self.store.patch(x["id"], near=[m for m in x["lineup"] if same_team([m]) <= same_team(low)] or None)
                    continue
                names, low = usual(names), usual(low)
                if not x:
                    x = self.store.upsert(_blank(title=title, date=day, city=city, venue=spot, wing=part, lineup=names, plan=names, act=MET, **gate), src)[2]
                    n += 1
                self.store.patch(x["id"], title=title, lineup=names, plan=names, fold=fold, feast=feast, near=low or None, **gate, of=1, act=MET, pv=PARSER, told=True, sources=[src])  # 正式公布的时候再推送
            for (day, city, at), x in mine.items():
                same = lambda y: at_hall(at, place(y)), lambda y: len({*map(norm_name, x["lineup"])} & {*map(norm_name, bill[y["id"]])}) >= min(2, len(x["lineup"]))
                if y := next((y for f in same for y in live if y["date"] == day and y.get("act") != MET and y.get("city") in (city, None) and f(y)), None):
                    self._yield(x, y)
                else:
                    self.store.delete(x["id"])
                n += 1
            for x in live:  # 一个团只写了自己几点在哪上台，别的团写明了那天那里是谁的生诞：是同一场，网页上合成一条
                if x.get("plan") and x.get("start") and str(x.get("act") or "").isdigit():
                    both = sorted(y["id"] for y in live if x["title"].endswith("演出") and _solo(y) and not y.get("start") and y["act"] != x["act"] and y["date"] == x["date"] and y.get("city") == x.get("city") and (same_spot(x, y) or at_hall(x.get("venue"), y.get("venue"))))
                    if both != (x.get("fold") or []):
                        self.store.patch(x["id"], fold=both or None)
                        n += 1
            for x in live:  # 主办的日程里那天写着「南宁🎂」，来的团自己也预告了「01/16 南宁 ???🎂」：是同一场
                if x.get("plan") and not x.get("act") and x.get("city") and "生诞" in (x.get("tags") or ()) and x.get("status") != "cancelled":
                    hers = {u for m in bill[x["id"]] if (u := uid_of(m))}
                    both = sorted(y["id"] for y in live if _solo(y) and not y.get("start") and y["act"] in hers and y["date"] == x["date"] and y.get("city") == x["city"] and (not x.get("venue") or not y.get("venue") or same_spot(x, y) or at_hall(x["venue"], y["venue"])))
                    if both != (x.get("fold") or []):
                        self.store.patch(x["id"], fold=both or None)
                        n += 1
            for x in live:  # 有名字的场次里，哪几个团只是照着同一天、同一个地方推断的（near）：正文、海报、时间表、她们自己都没说
                if x.get("act") != MET and (x.get("met") or x.get("near")):
                    low = self._near(x, said.get((x["date"], x.get("city")), {}), lambda u: named.get((x["date"], u), ""))
                    at = lambda m, day=said.get((x["date"], x.get("city")), {}), hall=place(x): any(at_hall(wings.get((x["date"], u, s), s), hall) for u in (uid_of(m),) if u in day for s in (day[u][1], *day[u][4:]) if s)
                    there = [m for m in low if x.get("venue") and at(m)]  # 连场馆都写的是这里：这一场的时间地点公布了，也还列着
                    if (low, there) != (x.get("near") or [], x.get("there") or []):
                        self.store.patch(x["id"], near=low or None, there=there or None)
        return n

    def _together(self, her: str, others: set[str], city: str) -> bool:
        """这几个团里，有没有在这座城市跟她们同台过三次以上的。"""
        met = Counter(u for e in (self.store.events("") if others else ()) if e.get("city") == city and e.get("act") != MET for us in [{self.homes.of(n) for n in e["lineup"]}] if her in us for u in us & others)
        return any(n > 2 for n in met.values())

    def _near(self, x: dict, said: dict, what) -> list[str]:
        """这一场里没有依据、只是照行程推断的团。写了同一个活动名的、旗下的团连场馆都对得上的，算有依据。"""
        me = x["plan"] if str(x.get("act") or "").isdigit() and len(x.get("plan") or ()) == 1 else ()  # 照她自己的行程占的位：是谁的主页记在 act 里，账号上的写法认不出也知道是她
        key, title, met = lambda m: x["act"] if m in me else self.homes.of(m) or norm_name(clean_group(m)), norm_name(x["title"]), x.get("met") or ()
        sure = {*map(key, [*(x.get("came") or ()), *self._drawn(x["id"]), *self.cast.whose(x["title"], x.get("plan")), *(m for m in x["lineup"] if m not in met), *(s["author"] for s in x["sources"] if s["kind"] == "团体" and not x.get("plan"))])}
        sure |= {u for u in said if "名字待公布" not in x["title"] and is_the_one(what(u), x["title"])}
        if x.get("plan") and not x.get("act"):
            kin, at = {*map(key, x["plan"])}, {*stages(x.get("venue"))}
            sure |= {u for u, w in said.items() if u in kin and {w[1], *w[4:]} & at}
        return [m for m in x["lineup"] if m in met and key(m) not in sure and not (len(k := norm_name(clean_group(m))) > 2 and k in title)]

    @staticmethod
    def _open(x: dict, bill: list[str]) -> bool:
        """这一场的阵容还没公布全。"""
        return "lineup" not in hand.fixed(x) and not (x.get("start") or x.get("open")) and x.get("status") != "cancelled" and len({*bill} - {*(x.get("met") or ()), *(x.get("came") or ())}) < 3 and not _ALONE.search(x["title"])

    @staticmethod
    def _on_shelf(x: dict, bill: list[str]) -> bool:
        """拼盘的票先上了架，几点开演写着，来的只列了一两个：主办还没发公告。"""
        return "lineup" not in hand.fixed(x) and {s["kind"] for s in x["sources"]} == {"秀动"} and x.get("status") != "cancelled" and len({*bill} - {*(x.get("met") or ()), *(x.get("came") or ())}) < 3 \
            and bool(re.search(r"拼盘|fes(?:tival)?(?![a-z])|party", x["title"], re.I)) and not _ALONE.search(x["title"]) and not born(x["title"])

    def _planned(self, e: dict, post: dict) -> int | None:
        """主催自己发的正式公告，说的是日程里占着位的哪一场。"""
        day = [x for x in self.store.events(e["date"]) if x["date"] == e["date"]]
        mine = [x for x in day if x.get("plan") and x.get("act") != MET and x["sources"][0]["author"] == post["author"]]
        mine = sorted((x for x in mine if x["city"] == e["city"] or x.get("base")), key=lambda x: x["city"] != e["city"]) if e["city"] else mine if len(mine) == 1 else []
        if not mine or any(same_event(x, e) for x in day) or any(x.get("hide") and any(s["url"] == post["url"] for s in x["sources"]) and same_event(hand.undo(x)[0], e) for x in self.store.events(e["date"], hidden=True)):  # 更正.txt 里删掉的那条就是这条帖子写的，再读到也还是它
            return None
        e = {**e, "sources": [{"kind": "主催", "author": post["author"]}]}
        mine = [x for x in mine if called(e, x) is not False and (e["city"] in (None, x["city"]) or covers(e, x))]
        name = norm_name(e["title"])
        if here := [x for x in mine if called(e, x)] or [x for x in mine if same_spot(x, e)] or [x for x in mine if len(norm_name(x["title"])) >= 3 and norm_name(x["title"]) in name]:
            return here[0]["id"]
        open_ = [x for x in mine if not x.get("venue")] if max((x.get("of") or 1 for x in mine), default=1) > 1 else mine
        return next((x["id"] for x in open_ if (x.get("of") or 1) == 1 or "名字待公布" in x["title"]), None)

    def _shift(self, found: list[dict], post: dict, kind: str, src: dict, silent: bool) -> tuple[list[dict], list[dict]]:
        """改期：「原定1月16日的演出延期至1月17日」，或者早先只说延期、现在定了新日子。原来那条挪过去，不另起一条。"""
        out, text, at = [], norm_name(post["text"]), post["at"].isoformat()
        made = (post.get("made") or post["at"]).isoformat()  # 改期以后又去编辑旧帖（加一句话、换张图），写着的还是老日子
        only = lambda e: {**e, "start": None, "open": None, "venue": None, "lineup": []}  # 隔着日子认是不是同一场，只看演出名：每周都是那几个团、同一个场地
        with self.store.lock:
            for e in found:  # 改期以前的旧帖又读到一遍，还是按新日子算
                if y := next((y for y in self.store.events(hidden=True) if e["date"] in (y.get("moved") or ()) and (made < y["moved_at"] or e["status"] == "postponed") and same_event({**only(hand.undo(y)[0]), "date": e["date"]}, only(e))), None):
                    e.update({k: hand.before(y, k) for k in ("start", "open", "venue")}, date=y["date"], status=None)
            ours = lambda x: any(s["author"] == post["author"] for s in x["sources"]) and (kind == "主催" or all(s["kind"] != "主催" for s in x["sources"]))
            pairs = moved_days(post["text"], post["at"].date())
            for a, b in pairs:
                found = [e for e in found if e["date"] != a]
                new = next((e for e in found if e["date"] == b), None)
                was = _lit([x for x in self.store.events("", hidden=True) if a in (x["date"], hand.before(x, "date")) and ours(x) and (not new or None in (new["city"], hand.before(x, "city")) or new["city"] == hand.before(x, "city"))])
                named = [x for x in was if _named(x, text) or new and same_event({**hand.undo(x)[0], "date": b, "start": None}, new)]
                was = named or [x for x in was if x.get("plan")] or (was if new is None else [])
                if len(was) == 1:
                    out.append(self._move(was[0], b, post, src, silent))
                if new and new.get("status") == "postponed":
                    new["status"] = None
            for e in found if not pairs else ():
                was = _lit([x for x in self.store.events(hidden=True) if x.get("status") == "postponed" and x["date"] != e["date"] and ours(x) and e["status"] is None and same_event({**only(hand.undo(x)[0]), "date": e["date"]}, only(e))])
                if len(was) == 1 and at > max((s.get("at") or "" for s in was[0]["sources"]), default=""):
                    out.append(self._move(was[0], e["date"], post, src, silent))
        return found, out

    def _now(self, x: dict) -> dict:
        """这一场在库里现在是什么样。"""
        return next((e for e in self.store.events("", hidden=True) if e["id"] == x["id"]), x)

    def _move(self, x: dict, day: str, post: dict, src: dict, silent: bool) -> dict:
        self.store.redate(x["id"], day)
        self.store.patch(x["id"], status=None, off=None, moved=list(dict.fromkeys([*(x.get("moved") or []), hand.before(x, "date"), x["date"]])), moved_at=post["at"].isoformat())
        ev = self._now(x)
        if twin := next((y for y in self.store.events(day) if y["date"] == day and y["id"] != x["id"] and same_event(y, ev)), None) if not x.get("hide") else None:  # 新日子上早就有了
            ev = self.store.absorb(ev, twin)
        elif all(s["url"] != src["url"] for s in x["sources"]):
            self.store.patch(x["id"], sources=[*x["sources"], src])
        if not x.get("hide") and (not silent or x.get("told")):
            self.notify_event("updated", [f"日期：{x['date']} → {day}"], ev, src)
        return ev

    def _take_plan(self, lines: list[dict], post: dict, src: dict, silent: bool) -> list[dict]:
        """主催的日程：一行一场。改过或重新发过的，以新的为准，换了日期、场地的跟着改，去掉的行也去掉。"""
        for e in lines:  # 没写城市的，先存主催常驻的那座、记下是推断的（base）：对场次、归类用它，网页上空着（见 cloud.fold）
            at = e["city"] or venue_city(e.get("venue")) or (stage_at(e.get("venue")) or (None, None))[1]
            e["city"], e["base"] = at or self.home.get(norm_name(post["author"])), None if at else 1
            e["date"] = self.store.day_of(e, src["url"])
        if not all(e["city"] for e in lines):
            return []
        live, today, out = self.store.events(hidden=True), now().date().isoformat(), []  # 更正.txt 里删掉的也在内，改了期也还藏着
        old = [x for x in live if x.get("plan") and x["plan"][0] == lines[0]["plan"][0]]
        if any(s["url"] != src["url"] and (s.get("at") or "") > src["at"] for x in old for s in x["sources"]):
            return []  # 已经有更新的日程了
        whole = not re.search(r"全文\s*$", post["text"])
        first, last, cities = min(e["date"] for e in lines), max(e["date"] for e in lines), {e["city"] for e in lines}
        apart = lambda x, e: abs((dt.date.fromisoformat(x["date"]) - dt.date.fromisoformat(e["date"])).days)
        same = lambda x, e: norm_name(x.get("venue")) == norm_name(e.get("venue"))
        name = lambda x: norm_name(x["title"])
        vague = lambda x, e: x["date"] == e["date"] and any("名字待公布" in y["title"] for y in (x, e))
        town = lambda x: hand.before(x, "city")  # 更正.txt 里改过城市的，跟原来写的那座对
        near = lambda x, e: town(x) == e["city"] or bool(x.get("base") or e["base"]) and (name(x) == name(e) or vague(x, e) or feted(x["title"], e["title"]) is True)  # 有一回没写城市（存的是常驻的那座）：名字对得上的还是那一场，不另起一条
        away = lambda x, e: "名字待公布" not in x["title"] and name(x) != name(e) and any(y is not e and name(y) == name(x) for y in lines)  # 它自己那一行写在别处：这一行说的是另一场
        kept = lambda e: any(not x.get("hide") and x["date"] == e["date"] and near(x, e) and not away(x, e) and ((e.get("of") or 1) == 1 or e.get("venue") and same(x, e)) for x in old)  # 占着位的这条还在网页上：重复的两条，删掉的是另一条
        new = [e for e in lines if e["date"] >= today and not told_by(e, [x for x in live if x["date"] == e["date"] and not (x.get("hide") and kept(e))])]
        dropped = lambda x: first <= x["date"] <= last and town(x) in cities or whole and x["sources"][0]["url"] == src["url"]  # 新的日程里没有这一行了

        def moved(x: dict, e: dict) -> bool:
            """新的日程里换了日子的，是不是这一场。藏着的要认得准才跟着搬：名字一样、只有这一行对得上。认错了，新的一场就没人看得到。"""
            if not same(x, e) or apart(x, e) > 14:
                return False
            if not x.get("hide"):
                a, b = ("" if "名字待公布" in y["title"] else name(y) for y in (x, e))  # 整份换成下一周的：「5日霜降祭」「7日立冬祭」变成「12日霜降祭」「14日立冬祭」，名字各对各的
                return a in b or b in a or feted(x["title"], e["title"]) is True
            alike = lambda y: norm_name(hand.before(x, "title")) == norm_name(y["title"]) and same(x, y) and near(x, y) and apart(x, y) <= 14
            low, high = sorted((x["date"], e["date"]))  # 原来那天还写着、中间还夹着同名的一场，那是每周都有的，去掉过了的、添上新的一期
            soon = apart(x, e) < 7  # 前后不到一周的，不会是下一周的那一期
            ours = any(s["url"] == src["url"] for s in x["sources"])  # 编辑的就是写过它的那条帖子
            named = "名字待公布" not in e["title"]
            once = named and bool(_ONCE.search(normalize(e["title"])) or born(e["title"]))  # 写着第几期、谁的生诞：只有这一场
            return alike(e) and (soon or once or (dropped(x) or whole and ours) and (named or ours)) and sum(map(alike, new)) == 1 and not any(y is not e and alike(y) and low <= y["date"] <= high for y in lines)

        def put(e: dict, x: dict | None = None) -> None:
            state, changes, ev = self.store.upsert(e, src, x and x["id"])
            if x and x["date"] != e["date"] and not x.get("hide"):
                state, changes = "updated", [f"日期：{x['date']} → {e['date']}", *changes]
            self.store.patch(ev["id"], plan=e["plan"], of=e["of"], pv=PARSER, title=e["title"], city=e["city"], base=e["base"],  # 起名的办法改了、名字后面添上了是谁的生诞，早先占的跟着改
                             tags=[t for t in ev.get("tags") or [] if t != "生诞" or t in (e.get("tags") or []) or len(ev["sources"]) > 1])  # 这一行改成了别的一期，不再是谁的生诞
            out.append(ev)
            if state != "same" and not silent:
                self.notify_event(state, changes, ev, src)

        def rank(x: dict, e: dict) -> int:
            """同一天有显示着的、有藏着的：先给显示着的。写明了是藏着的那场的名字，才给藏着的。"""
            called = lambda y: norm_name(hand.before(y, "title")) == name(e)
            return 1 if not x.get("hide") else 0 if called(x) and not any(called(y) and not y.get("hide") for y in old if y["date"] == x["date"]) else 2

        for fit in (lambda x, e: x["date"] == e["date"] and same(x, e), lambda x, e: x["date"] == e["date"], moved):
            for e in list(new):
                if x := min((x for x in old if near(x, e) and fit(x, e)), key=lambda x: (apart(x, e), rank(x, e), name(x) != name(e), town(x) != e["city"]), default=None):
                    if e["base"] and not x.get("base") and town(x) != e["city"]:
                        e["city"], e["base"] = town(x), None  # 上一回写明过在别处
                    if x["date"] != e["date"]:
                        self.store.redate(x["id"], e["date"])
                    put(e, x)
                    new.remove(e)
                    old.remove(x)
        for e in new:
            put(e)
        for x in old:
            if dropped(x):
                self.store.delete(x["id"])
        return out

    def _feasts(self, text: str, ref: dt.date, author: str, u: str | None, stale: bool = False) -> list[dict]:
        """行程里写明了是什么场的那几天：谁的记号、寿星是不是自己团的，查存着的成员资料。ref：写的那天，stale 见 parser.trip_rows。"""
        return feasts(text, ref, author, self.cast.marks(u or ""), lambda who: self.cast.stranger(who, u or ""), max(ref, now().date()), stale)

    def _hold(self, rows: list[dict], post: dict, src: dict, silent: bool) -> list[dict]:
        """团体行程里写明是谁的生诞、哪天是最终场的那几行：还没有正式公告的，先占个位。改过行程的，跟着改。"""
        out, live = [], self.store.events()
        old = {x["date"]: x for x in self.store.events(hidden=True) if x.get("plan") and x.get("act") and x["act"] == post.get("uid")}  # 更正.txt 里删掉的也在内，改了期也还藏着
        for e in rows:
            e["date"] = self.store.day_of(e, src["url"])
        whole, days = not re.search(r"全文\s*$", post["text"]), {e["date"] for e in rows}
        knows = lambda x, e: {"city": e["city"], "base": None} if e["city"] and not e["base"] and (x.get("base") or all(s["author"] == src["author"] for s in x["sources"])) else {}  # 早先没写城市、照常驻的算的，或者全是她们自己写的：听这回写明的
        if any(s["url"] != src["url"] and s["author"] == src["author"] and (s.get("at") or "") > src["at"] for x in old.values() for s in x["sources"]):
            return []  # 已经有更新的行程了
        free = Counter((e["title"], e["city"]) for e in rows if e["date"] not in old)
        for e in rows:
            if free[e["title"], e["city"]] == 1 and e["date"] not in old and (was := next((d for d, x in old.items() if x.get("hide") and hand.before(x, "title") == e["title"] and (None in (at := (None if x.get("base") else hand.before(x, "city"), e["city"])) or at[0] == at[1])
                    and (not e.get("slot") or any(s["url"] == src["url"] for s in x["sources"])) and all(d != r["date"] and not (r["title"] == e["title"] and min(d, e["date"]) < r["date"] < max(d, e["date"])) for r in rows)), None)):  # 「某团 某某剧场演出」每周都这么写，编辑原来那条帖子换的日子、中间没有夹着同名的，才算改期
                self.store.redate(old[was]["id"], e["date"])
                old[e["date"]] = old.pop(was)
            x = old.pop(e["date"], None)
            home = self.home.get(norm_name(post["author"]))
            e["city"], e["base"] = e["city"] or home, 1 if home and not e["city"] else None
            slot, guest, mine = e.pop("slot", None), e.pop("guest", None), [*e["lineup"]]
            y = next((y for y in live if not slot and y.get("plan") and str(y.get("act") or "").isdigit() and y["act"] != post.get("uid") and y["date"] == e["date"] and (None in (y.get("city"), e["city"]) or y.get("base") or e["base"] or y["city"] == e["city"])
                      and feted(y["title"], e["title"]) and (guest or norm_name(clean_group(y["lineup"][0])) not in norm_name(y["title"]))), None)
            if y:  # 几个团的行程里写着同一位别家成员的生诞（名字前面没写团名）：是同一场，几个团都去，名字用写得全的
                x = self.store.absorb(y, x) if x and not x.get("hide") else y  # 自己那条在更正.txt 里删掉了的，只看留着的这条
                e["lineup"] = [*x["lineup"], *(n for n in e["lineup"] if norm_name(n) not in {*map(norm_name, x["lineup"])})]
                e["title"] = max(*((x["title"], e["title"]) if guest else (e["title"], x["title"])), key=lambda t: len(norm_name(t)))
                if guest:
                    self.store.upsert({**e, "plan": x["plan"]}, src, x["id"])
                    self.store.patch(x["id"], title=e["title"], lineup=e["lineup"], **knows(x, e))
                    continue
            elif x and norm_name(e["lineup"][0]) not in norm_name(x["title"]) and any(s["url"] != src["url"] for s in x["sources"]) and feted(x["title"], e["title"]) and len(norm_name(x["title"])) > len(norm_name(e["title"])):
                e["title"] = x["title"]  # 另一条帖子里写了那场演出自己的名字，比行程里的「某某生日SP」全
            elif x and e["title"].endswith("封箱") and "封箱" not in x["title"] and any(s["url"] != src["url"] for s in x["sources"]):
                e["title"] = x["title"]  # 先说了是谁的生诞、最终场，行程里又写「1.17杭州(封箱)」：封箱只说是年前最后一场
            if slot and x and x["title"].endswith("拼盘演出") and same_spot(x, e):
                e["title"] = x["title"]  # 别的团也写了在这里上台，早就不只是她们一家的了
            if slot and not x and (y := next((y for y in live if y.get("plan") and y.get("start") and str(y.get("act") or "").isdigit() and y["date"] == e["date"] and y.get("city") == e["city"] and same_spot(y, e)), None)):
                if not {norm_name(n) for n in e["lineup"]} <= {norm_name(n) for n in y["lineup"]}:  # 另一个团也写了在这里上台：是同一场
                    y["lineup"], y["start"] = [*y["lineup"], *e["lineup"]], min(y["start"], e["start"])
                    self.store.patch(y["id"], lineup=y["lineup"], start=y["start"], title=f"{e['city']} {next(iter(stages(y['venue'])), None) or y['venue']} 拼盘演出")
                continue
            if not x and (self.hers([y for y in live if y["date"] == e["date"]], {**e, "act": post.get("uid")}) or slot and any(y["date"] == e["date"] and y.get("city") == e["city"] for y in live)):
                continue  # 只写了自己几点在哪上台的：那座城市当天已经有场次，多半就是那一场
            moved = {"lineup": e["lineup"]} if slot and x and x.get("venue") and not same_spot(x, e) else {}  # 她换了地方上台：原来同一处的别的团没有跟着去
            state, changes, ev = self.store.upsert({**e, "plan": mine}, src, x and x["id"])
            self.store.patch(ev["id"], **moved, plan=mine, of=1, act=post.get("uid"), pv=PARSER, title=e["title"], tags=[t for t in ev.get("tags") or () if t != "生诞" or t in e["tags"] or born(e["title"])], **{"base": e["base"] if ev.get("city") == e["city"] else ev.get("base"), **knows(ev, e)})
            out.append(ev)
            if state != "same" and not silent:
                self.notify_event(state, changes, ev, src)
        her = lambda m: self.homes.of(m) == post.get("uid") or norm_name(clean_group(m)) == norm_name(clean_group(post["author"]))
        for x in live if whole else ():  # 改过的行程里没有这一天了：别的团也写着去的，只去掉她们自己；没有别人的，整条去掉
            if not x.get("plan") or not str(x.get("act") or "").isdigit() or x["date"] in days or all(s["url"] != src["url"] for s in x["sources"]):
                continue
            if (rest := [s for s in x["sources"] if s["url"] != src["url"]]) and (left := [m for m in x["lineup"] if not her(m)]):
                self.store.patch(x["id"], sources=rest, lineup=left, plan=left, act=(self.homes.of(left[0]) or x["act"]) if x["act"] == post.get("uid") else x["act"])
            elif x["act"] == post.get("uid") and x["sources"][0]["url"] == src["url"]:
                self.store.delete(x["id"])
        return out

    def hers(self, events: list[dict], held: dict) -> dict | None:
        """占着位的这一场，正式公布成了哪一场：名字里是同一位的生诞，或者同一天同城、阵容里有她们。"""
        me, at = held["plan"][0] if held.get("plan") else held["lineup"][0], None if held.get("base") else held.get("city")
        near = [x for x in events if not x.get("plan") and x["date"] == held["date"] and x.get("status") != "cancelled" and (not x.get("city") or not at or x["city"] == at)]
        if same := [x for x in near if feted(x["title"], held["title"])]:
            return same[0]
        ours = lambda x: any(norm_name(clean_group(n)) == norm_name(me) or self.homes.of(n) == held["act"] for n in [*x["lineup"], *(r[2] for s in x["sources"] for r in s.get("rows") or () if len(r) > 2), *(self._drawn(x["id"]) if x.get("id") else ())])  # 阵容只印在海报上的也算
        last = lambda x: "封箱" in x["title"] and "封箱" in held["title"] and ours(x)  # 「过小年包饺子(某某马年封箱)」和她们写的「1.30北京 马年封箱」
        if host := next((x for x in events if x.get("plan") and not x.get("act") and x["date"] == held["date"] and x.get("status") != "cancelled" and (not x.get("city") or x.get("base") or not at or x["city"] == at) and (feted(x["title"], held["title"]) or last(x))), None):
            return host  # 主办的日程里已经写了同一位的生诞，就是那一场
        them = {norm_name(clean_group(n)) for n in held["lineup"]}
        like = lambda x: norm_name(x["title"]) == norm_name(held["title"]) or len(them & {norm_name(clean_group(n)) for n in x["lineup"]}) > 1  # 照着几家的行程占的位：名字一样，或者有两家在
        there = lambda x: bool(held.get("plan") and held.get("start") and same_spot(x, held) and x.get("start"))  # 她们几点在这里上台，那天这里正好有一场
        return next((x for x in near if ours(x) or like(x) or there(x) or len(norm_name(me)) >= 4 and norm_name(me) in norm_name(x["title"])), None)

    def dedupe(self) -> int:
        """资料补齐、规则改进以后，再对一遍有没有同一场分成两条的。"""
        with self.store.lock:  # 对的时候别让另一边改
            n = self._dedupe()
            self.store.evenings()
            self._one_pass()
            return n

    def _one_pass(self) -> None:
        """漫展连开几天，是同一个购票页：后来才收的那一天，跟着别的天带上链接。"""
        days = [e for e in self.store.events() if is_fair(e["title"]) and "免费" not in (e.get("tags") or [])]
        for e in days:
            if e.get("ticket_url") or e.get("hand"):
                continue
            near = lambda x: x["title"] == e["title"] and x.get("city") == e.get("city") and abs((dt.date.fromisoformat(x["date"]) - dt.date.fromisoformat(e["date"])).days) <= 3
            if x := next((x for x in days if near(x) and shop_url(x.get("ticket_url")) not in (None, "秀动") and {s["url"] for s in x["sources"]} & {s["url"] for s in e["sources"]}), None):
                self.store.patch(e["id"], ticket_url=x["ticket_url"], shop=x.get("shop"))

    def _drawn(self, i: int) -> list[str]:
        """只写在时间表、海报上的阵容。"""
        rows = json.loads(self.store.meta(f"tt:{i}") or "{}").get("rows") or ()
        return [n for n in (*(r[0] for r in rows), *json.loads(self.store.meta(f"bill:{i}") or "[]")) if not _NOT_ACT.search(n)]

    def _dedupe(self) -> int:
        days: dict[str, list[dict]] = {}
        for e in self.store.events():
            days.setdefault(e["date"], []).append(e)
        n, told = 0, lambda e: {**e, "lineup": e["lineup"] or self._drawn(e["id"])}
        for day in days.values():
            kept: list[dict] = []
            for e in day:
                i = next((i for i, x in enumerate(kept) if same_event(x, e) or not (x["lineup"] and e["lineup"]) and same_event(told(x), told(e))), None)
                if i is None:
                    kept.append(e)
                else:
                    kept[i] = self.store.absorb(kept[i], e)
                    n += 1
            for e in kept:
                if not e.get("starred") and len(host := self._hosts_of(e, kept)) == 1:
                    self.store.absorb(host[0], e)
                    n += 1
        return n

    def to_reread(self) -> list[dict]:
        """解析规则改进后，资料全来自一条原帖的旧场次值得重读一遍。"""
        out = []
        for e in self.store.events():
            own = [s for s in e["sources"] if s["kind"] != "揭示板"]
            lack = not (e.get("lineup") and e.get("prices") and e.get("venue") and (e.get("start") or e.get("open")))
            if e.get("pv") != PARSER and not e.get("plan") and not e.get("moved") and self._own_post(e) and not any(e["date"] in by_hand(s["url"]) for s in own) and (len(own) == 1 or lack or bad_title(e["title"]) or any(s["kind"] == "秀动" for s in own)
                    or len({s["author"] for s in own if s["kind"] == "主催"}) > 1):
                out.append(e)
        return sorted(out, key=lambda e: (not bad_title(e["title"]), e.get("city") not in self.cfg["push"]["cities"], bool(e.get("city")), e["date"]))  # 名字一看就不对的先读

    def no_pics(self) -> list[tuple[dict, dict]]:
        """以前收的、还不知道有没有海报的原帖：(场次, 来源)，推送的城市在前，日子近的在前。"""
        out = [(e, s) for e in self.store.events() for s in e["sources"] if s["kind"] in ("主催", "团体", "微博", "场地") and "weibo.com/" in (s["url"] or "") and "pics" not in s]
        return sorted(out, key=lambda x: (x[0].get("city") not in self.cfg["push"]["cities"], any(s.get("pics") for s in x[0]["sources"]), x[0]["date"], x[1]["kind"] != "主催"))

    def no_cam(self) -> list[str]:
        """还没看过写没写能不能拍的原帖，日子近的在前。"""
        return list(dict.fromkeys(s["url"] for e in sorted(self.store.events(), key=lambda e: e["date"]) for s in e["sources"] if s["kind"] in ("主催", "团体", "微博", "场地") and "weibo.com/" in (s["url"] or "") and "cam" not in s))

    def keep_pics(self, posts: list[dict]) -> None:
        """看主页、关注流、搜索时，旧帖的图也一起带回来了，顺手记到场次上。"""
        got = {p["url"].rpartition("/")[2]: p for p in posts if p.get("url") and "pics" in p}

        def look(s: dict, p: dict) -> dict:
            if not p["pics"] and "pics" in s:
                return s
            new = pics_of(p)
            if "still" in new and "still" in s and s.get("pics") == new["pics"] and re.search(r"(?:\.{3}|…)\s*全文\s*$", p["text"]):
                new["still"] = s["still"]  # 只拿到前半截正文，照读过全文的算
            return {**{k: v for k, v in s.items() if k != "still"}, **redrawn(s, new)}
        with self.store.lock:
            for e in self.store.events() if got else ():
                new = [{**look(s, p), **cam_of(p, e["date"], s["kind"])} if s["kind"] != "揭示板" and (p := got.get((s["url"] or "").rpartition("/")[2])) else s for s in e["sources"]]
                if new != e["sources"]:
                    self.store.patch(e["id"], sources=new)

    def ask_pics(self, wb: sources.Weibo, url: str) -> int:
        self._rest(0.6, 1.4)
        try:
            p = wb.original(url)
        except sources.Blocked:
            raise
        except Exception:
            if self.store.spare(f"pics:{url}", 3):
                raise
            p = None  # 试了三回都打不开
        p = p or {"at": now(), "text": "", "pics": []}
        self.keep_pics([{**p, "url": url, "text": re.sub(r"(?:\.{3}|…)\s*全文\s*$", "", p["text"])}])
        return 0

    @staticmethod
    def _own_post(e: dict) -> dict | None:
        """最该读的那条原帖：主催的优先，其次团体。"""
        posts = [s for s in e["sources"] if s["kind"] in ("主催", "团体", "微博", "场地") and "weibo.com/" in (s["url"] or "")]
        return min(posts, key=lambda s: ("主催", "团体").index(s["kind"]) if s["kind"] in ("主催", "团体") else 2, default=None)

    def reread(self, wb: sources.Weibo, ev: dict) -> int:
        self.store.patch(ev["id"], pv=PARSER)  # 先标记，原帖被删也不会反复去取
        src = self._own_post(ev)
        self._part_ways(wb, ev, src)
        n = self._read_again(wb, ev, src)
        later = max((s for s in ev["sources"] if (s["kind"], s["author"]) == (src["kind"], src["author"]) and "weibo.com/" in (s["url"] or "")), key=lambda s: s.get("at") or "")
        return n + self._read_again(wb, ev, later) if later["url"] != src["url"] else n  # 票价、时间常常写在后来那条里

    def _part_ways(self, wb: sources.Weibo, ev: dict, src: dict) -> None:
        """几家主催用同一个名字，同一天各在一个场馆办的，早先并成了一场：各归各的。"""
        others = [s for s in ev["sources"] if s["kind"] == "主催" and s["author"] != src["author"] and "weibo.com/" in (s["url"] or "")]
        if src["kind"] != "主催" or not others or len(ev["lineup"]) < 10:
            return
        said = []
        for s in [src, *others]:
            self._rest(0.6, 1.4)
            try:
                p = wb.original(s["url"])
            except sources.Blocked:
                self.store.patch(ev["id"], pv=ev.get("pv"))
                raise
            said.append([e for e in read_post(p, s["kind"]) if e["date"] == ev["date"]] if p else [])
        mine, away = said[0], []
        for s, theirs in zip(others, said[1:]):
            if mine and theirs and all(apart(a, b) for a in mine for b in theirs):
                away.append((s, theirs))
        if away:
            left = [s for s in ev["sources"] if s["url"] not in {x["url"] for x, _ in away}]
            self.store.patch(ev["id"], sources=left, **{k: mine[0].get(k) for k in ("day", "open", "start", "end", "perk", "venue", "prices", "lineup")})
            for s, theirs in away:
                for e in theirs:
                    self.store.upsert({**e, "pv": PARSER}, s)

    def _read_again(self, wb: sources.Weibo, ev: dict, src: dict) -> int:
        self._rest(0.6, 1.4)
        try:
            p = wb.original(src["url"])
        except sources.Blocked:  # 被限流不算读过，下次再读
            self.store.patch(ev["id"], pv=ev.get("pv"))
            raise
        with self.store.lock:  # 取原帖要好几秒，秀动那边可能刚给这一场配上编号，所以重新读一遍
            ev = next((e for e in self.store.events() if e["id"] == ev["id"]), None)
            if p and ev and self._other(p) and not ev.get("starred"):
                self.store.delete(ev["id"])
                return 0
            return self._reread(p, ev, src) if p and ev else 0

    def _dated(self, p: dict) -> dict:
        """正文没写哪天、日子只在海报上的：图上读出来的那天补在前面（见 _undated）。"""
        day = self.store.meta(f"dated:{(p.get('url') or '').split('?')[0].rpartition('/')[2]}")
        return {**p, "text": f"日期:{day}\n{p['text']}"} if day and not find_event_dates(normalize(p["text"]), p["at"].date()) else p

    def _undated(self, p: dict) -> None:
        """主催的原帖写了几点、在哪、有谁，就是没写哪天：记下来，等海报读出来再补。"""
        if not p.get("pics") or p.get("via") or now() - p["at"] > dt.timedelta(days=6) or find_event_dates(normalize(p["text"]), p["at"].date()):
            return
        some = read_post({**p, "text": f"日期:{p['at'].date() + dt.timedelta(days=1)}\n{p['text']}"}, "主催")
        if len(some) == 1 and (some[0]["start"] or some[0]["open"]) and some[0]["venue"] and len(some[0]["lineup"]) > 2:
            box = json.loads(self.store.meta("undated") or "{}")
            self.store.meta("undated", json.dumps({**box, p["url"].rpartition("/")[2]: [p["url"], p["pics"][:3], p["at"].date().isoformat()]}))
            self.loose(p, True)

    def _own_bill(self, found: list[dict], post: dict) -> None:
        """团体自己的专场、生诞祭，没写阵容的：就是她们自己。"""
        team = post.get("uid") in self.homes.known.values() or bool(self.cast.crew(post.get("uid") or ""))
        host = not team and any(a["role"] in ("主催", "场地") and a.get("uid") == post.get("uid") for a in self.cfg["weibo"]["accounts"])  # 主办、场馆：自己不上台
        for e in found if host else ():  # 场馆替她们发的「甲团两周年ONEMAN LIVE来啦!@甲团」
            if not e["lineup"] and re.search(r"(?<![a-z\d])(?:one|1)\s*-?\s*man(?![a-z])|专场|周年|anniversary|生[诞誕]|生日", e["title"], re.I):
                e["lineup"] = [*dict.fromkeys(n for a in re.findall(r"@([^\s@]{2,30})", post["text"]) if len(k := norm_name(n := clean_group(a))) > 1 and k in norm_name(e["title"]) and k != norm_name(clean_group(post["author"])) and self.homes.of(n))]
        for e in found if not host and len(found) == 1 and not found[0]["lineup"] and (big_news(post["text"], post["at"].date()) or hosted(post["author"], found[0]["title"]) or meets(found[0], post) and hosting(post) < 2) else ():  # 写着「主办：自己」的见面会，来的是哪几个团要等公布
            e["lineup"], e["title"] = own_bill(post["text"], clean_group(post["author"]), e["title"], self.pool().near)
        for e in found:
            if not e["lineup"] and re.search("漫展|动漫节|动漫嘉年华", e["title"]):  # 自己说要去的漫展：别家去不去没写，她们是去的
                e["lineup"] = [clean_group(post["author"])]
            elif not e["lineup"] and (e.get("city") == "日本" or re.search(r"远征\W{0,3}(?:解禁|情报|决定|公演)", post["text"])):
                e["lineup"] = [clean_group(post["author"])]  # 「JADX首次日本远征解禁」：别家办的，她们去
            elif not host and not e["lineup"] and re.search(r"(?<![a-z\d])(?:one|1)\s*-?\s*man(?![a-z])|周年|anniversary|生[诞誕]|生日|birthday|路演", e["title"], re.I) and norm_name(clean_group(post["author"])) in norm_name(e["title"]):
                e["lineup"] = [clean_group(post["author"])]  # 名字里写着自己团名的专场，写了好几天的也算：至少有自己
            elif not e["lineup"] and len(found) == 1:
                e["lineup"] = beside(post["text"], post["author"])
        if len(found) == 1 and "路演" in found[0]["title"] and len(found[0]["lineup"]) == 1 and not found[0]["end"]:
            found[0]["end"] = only_span(post["text"], found[0]["start"])  # 「🕐时间:20:30-21:10」：就她们一组，下台就是结束
        aid = helpers(post["text"], post["at"].date()) if re.search("助演|guest", post["text"], re.I) else []
        for e in found if aid else ():
            if (me := clean_group(post["author"])) not in aid and e["lineup"] in ([me], aid):  # 自己的周年，「助演团队:@某团」：来助演的也上台，主角是自己
                e["lineup"] = [me, *aid]
        for e in found:
            if not host and e["lineup"] and len(k := norm_name(me := clean_group(post["author"]))) > 2 and k in norm_name(e["title"]) and re.search(r"(?<![a-z\d])(?:one|1)\s*-?\s*man(?![a-z])|周年|anniversary|生[诞誕]|生日|birthday|毕业|封箱", e["title"], re.I) and all(self.homes.of(n) != post.get("uid") and norm_name(n) != k for n in e["lineup"]):
                e["lineup"] = [*e["lineup"], me]  # 「某某企划 & 甲团 小夜生日sp / 参演团体:…」只点了来帮忙的团：过生日的自己也在
        for e in found if not host and len(found) == 1 else ():  # 自己办的场，名单只写了客人：「@甲团 主催」「参演嘉宾」，或者「@甲团」单独一行、下面「特邀嘉宾:」
            if e["lineup"] and all(norm_name(n) != norm_name(clean_group(post["author"])) for n in e["lineup"]) and re.search(rf"(?m)^[^\w\n@]*@{re.escape(post['author'])}[ \t]*(?:主[催办])?\W*$", post["text"]) and re.search(r"(?mi)^[^\w\n]*(?:特邀|参演|助演)?(?:嘉宾|guests?)[^\w\n]*$", post["text"]):
                e["lineup"] = [clean_group(post["author"]), *e["lineup"]]
            elif team and e["lineup"] and re.search(r"(?m)^[^\w\n]*(?:特邀|助演)?嘉宾(?:团[队体])?[ \t]*:[ \t]*[^\W\d]", normalize(post["text"])) and all(norm_name(n) != norm_name(clean_group(post["author"])) for n in e["lineup"]) \
                    and (say := re.search(r"(?m)^[^\w\n]*本场[ \t]*[|:]([^\n]+)", normalize(post["text"]))) and norm_name(clean_group(post["author"])) in norm_name(say[1]):
                e["lineup"] = [clean_group(post["author"]), *e["lineup"]]  # 「本场|某某系列 & 甲团的期末考」「嘉宾: 乙团|丙团」：主角是自己
            elif team and e["lineup"] and own_guests(post, e, self.homes, self.cast.crew(post.get("uid") or "")):
                e["lineup"] = [clean_group(post["author"]), *e["lineup"]]
            elif team and e["lineup"] and we_play(post) and all(norm_name(n) != norm_name(clean_group(post["author"])) and self.homes.of(n) != post.get("uid") for n in e["lineup"]):
                e["lineup"] = [clean_group(post["author"]), *e["lineup"]]

    def _reread(self, p: dict, ev: dict, src: dict) -> int:
        self.keep_pics([{**p, "url": src["url"]}])
        p, had = self._dated({**p, "url": src["url"]}), ev["sources"]
        ev["sources"] = [{**{k: v for k, v in s.items() if k not in ("rows", "slot", "for", "uni", "bill")}, **redrawn(s, pics_of(p)), **cam_of(p, ev["date"], s["kind"])} if s["url"] == src["url"] else s for s in had]
        own = [s for s in ev["sources"] if s["kind"] != "揭示板"]
        board = len(own) < len(ev["sources"])  # 揭示板总表写过的，日期和演出名听总表的
        posts = [s for s in own if s["kind"] != "秀动"]
        found = read_post(p, src["kind"])
        for e in found:
            e["date"] = ev["date"] if e["date"] == hand.before(ev, "date") and sum(x["date"] == e["date"] for x in found) == 1 else self.store.day_of(e, src["url"])
        if src["kind"] == "团体":
            bare = len(found) == 1 and not found[0]["lineup"]
            self._own_bill(found, p)
            if bare and ev["lineup"] and found[0]["date"] == ev["date"]:  # 原帖里没有单列阵容，当时怎么认的还怎么算
                found[0]["lineup"] = ev["lineup"]
        same = sorted((e for e in found if e["date"] == ev["date"]), key=lambda e: (not same_event({**ev, "start": None}, {**e, "start": None}), e["day"] != ev.get("day"), e["start"] != ev.get("start")))
        if same:
            e = same[0]
            said = own_words(e, src)
            ev["sources"] = [{**s, **said} if s["url"] == src["url"] else s for s in ev["sources"]]
            if ev["sources"] != had:
                self.store.patch(ev["id"], sources=ev["sources"])
            took = {k: e[k] for k in ("start", "open", "end", "venue", "prices", "lineup", "sale_at", "status")}
            took["status"] = took["status"] or (ev.get("off") or {}).get("st")  # 取消、延期只写在评论里的
            if len(posts) == 1 < len(own):  # 一条原帖加秀动：开票时间和状态只有帖子会写；时间以主催写的为准
                keep = {"sale_at", "status"} | ({"start", "open"} if src["kind"] == "主催" and e["start"] and e["open"] else set())
                took = {k: v for k, v in took.items() if k in keep or v and (not ev.get(k) and fits({**ev, **took}, k, v) or k == "lineup" and len(v) >= len(ev[k]) or k == "prices" and len(v) > len(ev[k]))}
            elif len(own) > 1:  # 几家都写过的，只补缺的；秀动把入场时间填成开演、只写了起售价的，也听主催的
                if src["kind"] == "主催" and e["start"] and e["open"] and ev.get("start") == e["open"]:
                    ev.update(start=None, open=None)
                ev["prices"] = [] if [x["name"] for x in ev["prices"]] == ["起售价"] and any("VIP" not in x["name"] for x in e["prices"]) else ev["prices"]
                took = {k: v for k, v in took.items() if v and k != "status" and (not ev.get(k) and fits(ev, k, v) or k == "lineup" and len(v) > len(ev[k]))}
            if ev.get("guests") and "lineup" in took:  # 原帖里还没有写的那几弹
                took["lineup"] = [*took["lineup"], *(n for n in ev["guests"] if norm_name(n) not in set(map(norm_name, took["lineup"])))]
            if not e["ticket_url"] and ev.get("ticket_url") in (p.get("links") or []) and (len(own) == 1 and "网页链接" in p["text"] or len(found) > 1 and "免费" in [*e["tags"], *(ev.get("tags") or [])] and not ev["prices"] or ev["ticket_url"] not in ticket_links(p["text"], p["links"])):
                took.update(ticket_url=None, shop=e["shop"])  # 链接是同一条帖子里另一场的，或者卖的是周边
            if e["end"]:
                took["end"] = e["end"]
            if e.get("perk") and src["kind"] in ("主催", "团体"):
                took["perk"] = e["perk"]
            for k in ("day", "ticket_hint"):
                if e[k] and not ev.get(k):
                    took[k] = e[k]
            if e["venue"] and finer(ev.get("venue") or "", e["venue"]):
                took["venue"] = e["venue"]
            if e["city"] and (ev.get("base") or not ev.get("city")):
                took.update(city=e["city"], base=None)
            if e["prices"] and "prices" not in took and (left := [x for x in ev["prices"] if x in e["prices"] or not re.search(rf"(?<!\d){x['price']}\s*积分", p["text"])]) != ev["prices"]:
                took["prices"] = left  # 「普通票2000积分兑换」曾被认成 2000 元
            if "免费" not in e["tags"] and any(x["price"] and "VIP" not in x["name"] for x in took.get("prices") or ev["prices"]):
                took["tags"] = [t for t in ev.get("tags") or [] if t != "免费"]
            ours = len(posts) == 1 and norm_name(ev["title"]) in norm_name(p["text"])  # 名字本来就是从这条帖子里读的，按新的读法来
            alike = norm_name(ev["title"]) == norm_name(e["title"])  # 只差符号、空格的，写法按原帖的
            self.store.patch(ev["id"], **took, **({} if board and not alike or len(own) > 1 and not ours and not bad_title(ev["title"]) else {"title": e["title"]}), **({"met": unsaid(ev, e["lineup"])} if ev.get("met") and e["lineup"] is not ev["lineup"] else {}), **({} if "city" in took else {"city": ev.get("city") or e["city"]}))
        elif len(own) == 1 and not ev.get("starred") and not ev.get("hand"):  # 这条帖子里没有这一天的演出，是以前认错的
            if board and {ev["date"]} >= {d.isoformat() for _, d in find_event_dates(normalize(p["text"]), (p.get("made") or p["at"]).date())}:
                pass  # 总表链接过来的，正文只写了「详见下图」：日期在图上，还是这一场
            elif board:
                self.store.patch(ev["id"], start=None, open=None, prices=[], lineup=[], sources=[s for s in ev["sources"] if s["kind"] == "揭示板"])
            else:
                self.store.delete(ev["id"])
        for e in found:
            if (not same or e is not same[0]) and e["date"] >= now().date().isoformat() and not is_overground(e["title"], src["author"]):
                self.store.upsert({**e, "pv": PARSER}, {**{k: v for k, v in src.items() if k not in _OF_DAY}, **cam_of(p, e["date"], src["kind"])})
        self.dedupe()
        return len(found)

    # ------------------------------------------------------------ 回头看：时间表换没换，票在哪买

    def heed(self, posts: list[dict]) -> None:
        """团体或主催说「周六 TT 有调整」：记到那一场上，并马上回头去看主催的原帖。"""
        for p in posts:
            self.soft("转发的话", self._hearken, p)

    def _hearken(self, p: dict) -> None:
        s = p.get("said") or p
        if p.get("said"):
            self.cast.hear(p)
            if s.get("uid") in self.cast.soon and (hers := self.cast._echo(p, s["uid"])):  # 转发主办的海报时自己写的「出席成员…服装…」：当场就听，不等轮到她
                self.cast.hear(hers)
            self._comes(p)
            self._takes_back(p)
        for who, words in voices(p):
            if kind := tt_talk(words):
                self._heed(who, words, kind, s, p)
            if say := quitting(gathered(their_part(words, self._invited(who)) if "取消" in words else words)):
                self._quit(who, say, s, p)
            if new := swaps(normalize(words)):
                self._swapped(who, words, new, s, p)
            if (p.get("said") or len(words) < 160 and days_said(words, s["at"].date())) and (cam := find_cam(words)):
                self._lens(who, words, cam, s, p)

    def _takes_back(self, p: dict) -> None:
        """转发自己的公告说「接主办通知，因不可抗力，本场活动取消」：跟写在自己评论里的一样，交给 _called_off。转发别人的不算。"""
        s = p["said"]
        says = [{"text": w, "at": s["at"], "url": s["url"]} for who, w in voices(p)[::-1] if norm_name(who) == norm_name(p["author"]) and re.search(r"取消|中止|延期|改期|推迟|照常|如期|恢复|继续", w)]  # 「照常 //@自己:取消」：后面那句说得早
        if says and s.get("uid") == p["uid"]:
            with self.store.lock:
                self._called_off(p, p["url"], says, self._spans(p, p["url"]))
        if s.get("uid") == p["uid"] and norm_name((mine := voices(p)[0])[0]) == norm_name(p["author"]):  # 「⚠️场地变更至某某LiveHouse //@自己」
            with self.store.lock:
                kind = next((x["kind"] for e in self.store.events() for x in e["sources"] if x["url"] == p["url"]), "")
                if kind in ("主催", "团体") and (x := self._revision({"text": mine[1], "author": p["author"], "at": s["at"], "url": s["url"]}, kind, p["url"])):
                    self._revise(*x, {"kind": kind, "author": p["author"], "url": s["url"], "at": s["at"].isoformat(), "delay": 0}, now() - s["at"] > dt.timedelta(days=1))

    def _spans(self, p: dict, url: str) -> set[str]:
        """这条帖子写过的日子，过了的、改掉的也算。"""
        return {d for e in self.store.events("") if any(s["url"] == url for s in e["sources"]) for d in (e["date"], *(e.get("moved") or ()))} | {d.isoformat() for _, d in find_event_dates(normalize(p["text"]), (p.get("made") or p["at"]).date())}

    def _comes(self, p: dict) -> None:
        """官号转发这一场的原帖，写着「12月31日全员出席」「在这里见」：就是来演的，阵容里没有的补上，手写的场次也一样（见 store.mend）。"""
        s, u, say = p["said"], p["said"].get("uid"), normalize(voices(p)[0][1]).translate(_MODERN)
        book = json.loads(self.store.meta(f"trip:{u}") or "{}")
        trip, wings = book.get("days", {}), book.get("wing", {})  # 什么也没说、只是转发：她自己的行程写着那天在那座城市，去的就是这一场
        told = bool(_COMING.search(_POLITE.sub(" ", say)))
        if u == p["uid"] or now() - s["at"] > dt.timedelta(days=21) or not told and not trip or _NOT_COMING.search(say) or "事务所" in s["author"] or is_other(s["author"]) \
                or u not in self.homes.known.values() and u not in self.cast.soon or self.cast.one_of(u) or self.role_of(s) == "主催" and len(self.cast.crew(u)) < 2:
            return
        days = {d.isoformat() for d in days_said(say, s["at"].date())}
        with self.store.lock:
            mine = [e for e in self.store.view("") if any((x["url"] or "").split("?")[0] == p["url"] for x in e["sources"])]
            if not told:
                mine = [e for e in mine if (t := trip.get(e["date"])) and t[0] == e.get("city") and not (t[1] and stages(e.get("venue")) and not at_hall(f"{t[1]} {wings.get(e['date'], {}).get(t[1], '')}", e["venue"]))]
            for day in {e["date"] for e in mine if e["date"] in days or not days and len(mine) == 1}:
                here = [e for e in mine if e["date"] == day >= now().date().isoformat() and e.get("status") != "cancelled" and not _ALONE.search(e["title"])]
                names = {n: e for e in here for n in [*e["lineup"], *(e.get("came") or ()), *(e.get("out") or ()), *self._drawn(e["id"])]}
                if any(self.homes.of(n) == u for n in names) or self._me(s["author"], [*names], strict=True):
                    continue
                if len(here) > 1:  # 一条帖子同一天有两场：说了在哪个场地才知道是哪场
                    here = [e for e in here if at_hall(say, e.get("venue"))]
                if len(here) == 1:
                    name = self.cast.soon.get(u, {}).get("names", [clean_group(s["author"])])[0]
                    self.store.patch(here[0]["id"], came={**(here[0].get("came") or {}), name: s["url"]})

    def _at_fair(self, p: dict) -> None:
        """漫展里的地偶节目，主办常常只写了一部分团。别的团自己的行程里写着那天去这个漫展的，算上她。"""
        u = p.get("uid")
        if p.get("said") or p.get("via") or p.get("long") or now() - p["at"] > dt.timedelta(days=45) or u not in self.homes.known.values() and u not in self.cast.soon or not (rows := fairs(p["text"], p["at"].date())) or self.cast.one_of(u) or "事务所" in p["author"] or self._other(p) or self._band(p["author"], p["text"]):
            return
        with self.store.lock:
            for e in self.store.events():  # 早先算到前一天去的
                if (off := [n for n, at in (e.get("came") or {}).items() if at == p["url"] and self.homes.of(n) == u]) and len(k := fair_name(e)) >= 2 and not any(day == e["date"] and to_fair(words, k, e["city"]) for day, words in rows):
                    self.store.patch(e["id"], came={n: at for n, at in e["came"].items() if n not in off}, lineup=[n for n in e["lineup"] if n not in off])
            self._to_fairs((day, words, u, self.cast.soon.get(u, {}).get("names", [clean_group(p["author"])])[0], p["url"]) for day, words in rows)

    def _to_fairs(self, rows) -> None:
        """[(哪天, 行程里那天写的, 哪个团, 团名, 哪条帖子)]：写的是我们收着的哪个漫展，就算上她。「1月1日 萤火虫【广州】」只写了漫展的简称，也认得。"""
        here = [(k, e) for e in self.store.events() if len(k := fair_name(e)) >= 2 and e["lineup"] and e.get("status") != "cancelled"]
        for day, words, u, name, url in rows if here else ():
            mine = [e for k, e in here if e["date"] == day and to_fair(words, k, e["city"]) and find_city(words) in (None, e["city"])]
            if len(mine) == 1 and not _NOT_COMING.search(words) and not self._me(name, mine[0]["lineup"], strict=True) and all(self.homes.of(n) != u for n in [*mine[0]["lineup"], *(mine[0].get("out") or ())]):
                came = {**(mine[0].get("came") or {}), name: url}
                self.store.patch(mine[0]["id"], came=came)
                mine[0]["lineup"], mine[0]["came"] = [*mine[0]["lineup"], name], came

    def _by_title(self, p: dict) -> None:
        """「『2026某某文化年会』/ 出席成员… / 舞台时间…」：团自己的情报写着我们收着的某一场的全名，那天也对得上，阵容里没有她的，算上她。"""
        u = p.get("uid")
        if p.get("said") or p.get("via") or p.get("long") or now() - p["at"] > dt.timedelta(days=45) or u not in self.homes.known.values() and u not in self.cast.soon or self.cast.one_of(u) or self._other(p) or self._band(p["author"], p["text"]):
            return
        text = to_come(p["text"])
        lines = [(norm_name(x), x) for x in text.split("\n")]
        with self.store.lock:
            here: dict[str, list[dict]] = {}
            for e in self.store.view(p["at"].date().isoformat()):
                if e.get("status") != "cancelled" and len(re.sub(r"\d|年|月|日", "", k := norm_name(shown(e["title"])))) >= 6 and k not in norm_name(e.get("venue") or ""):
                    here.setdefault(k, []).append(e)
            days = None
            for k, (e, *more) in here.items():
                said = [x for n, x in lines if re.search(re.escape(k) + r"(?!\d|vol|第)", n)]
                if not said and text != p["text"] and (off := [n for n, at in (e.get("came") or {}).items() if at == p["url"] and self.homes.of(n) == u]):  # 早先把历史行程里同名的那场当成了这一场
                    self.store.patch(e["id"], came={n: at for n, at in e["came"].items() if n not in off}, lineup=[n for n in e["lineup"] if n not in off])
                if more or not said or any(_NOT_COMING.search(x) for x in said):  # 同名的有几场：分不清是哪一场
                    continue
                if days is None:
                    days = {d.isoformat() for d in days_said(text, p["at"].date())}
                if e["date"] not in days and (days or not _ON_STAGE.search(text) or e["date"] > (p["at"].date() + dt.timedelta(days=10)).isoformat()):  # 通篇没写日期的，要写着几点上台、谁出席，说的是这几天的事
                    continue
                name = self.cast.soon.get(u, {}).get("names", [clean_group(p["author"])])[0]
                name = short if (short := re.sub(r"(?:地下)?偶像(?:事务所|团体)$", "", name)) and self.homes.of(short) == u else name  # 「某某偶像事务所」是团自己的号
                names = [*e["lineup"], *(e.get("came") or ()), *(e.get("out") or ()), *self._drawn(e["id"])]
                if names and not self._me(name, names, strict=True) and all(self.homes.of(n) != u for n in names) and all(s["author"] != p["author"] for s in e["sources"]):
                    self.store.patch(e["id"], came={**(e.get("came") or {}), name: p["url"]})

    def _heard_off(self, p: dict) -> None:
        """「原定1.1在某地举行的「某某 LIVE」不得已取消」：来演的团在自己主页写着那一场的名字，说整场不办了，主办还没有说。主办、别的团在那以后又发过这一场的，听后来的。只说自己原定的那场取消了的，算她们不来。"""
        if p.get("said") or p.get("via") or p.get("long") or now() - p["at"] > dt.timedelta(days=14) or not re.search("取消|中止", p["text"]):
            return
        text, at = normalize(p["text"]), p["at"].isoformat()
        with self.store.lock:
            hit = []
            for e in self.store.events(max(p["at"], now()).date().isoformat()):
                title = re.sub(r"\s", "", normalize(shown(e["title"])))
                if e.get("status") == "cancelled" or e.get("plan") or len(norm_name(title)) < 5 or not any(self.homes.of(n) == p["uid"] for n in e["lineup"]) or any(s["at"] > at and s["author"] != p["author"] for s in e["sources"]) or at <= max(e.get("moved_at") or "", (e.get("off") or {}).get("at") or ""):
                    continue
                name = re.compile(r"[「『《【\[\"“]?\s*" + r"\s*".join(map(re.escape, title)) + r"(?!\s*vol|\s*\d)\s*[」』》】\]\"”]?", re.I)
                for line in re.split(r"[\n。!;…]", text):
                    if not name.search(line) or _IFFY.search(why := _CAUSE.sub("因故", line)):
                        continue
                    days = {d.isoformat() for d in days_said(line, p["at"].date()) or days_said(text, p["at"].date())}
                    held = re.sub(r"(?:在[^,\n]{1,40}?)?(?:举[行办]|开催)的?(?=本场)", "", bare := name.sub("本场", why))
                    if _OFF.search(held) and (not days or e["date"] in days):
                        hit.append((e, held != bare))
                        break
            if len(hit) != 1:  # 同名的有几场：分不清是哪一场
                return
            (e, whole), = hit
            if not whole:
                return self._gone(e, [n for n in e["lineup"] if self.homes.of(n) == p["uid"]], p)
            self.store.patch(e["id"], status="cancelled", off={"st": "cancelled", "at": at})
            if now() - p["at"] < dt.timedelta(days=1) or e.get("told"):
                self.notify_event("updated", ["状态：取消"], {**e, "status": "cancelled"}, {"kind": "团体", "url": p["url"]})

    def _retimed(self, p: dict) -> None:
        """时间表改了，主办没有另外发：来演的团自己写的上台时间跟表上差了几十分钟，又比那张表写得晚。连图一起记到那一场上，两个团说的一样、有团附了新表，网页就照新表（见 pics.retold）。"""
        u = p.get("uid")
        if not u or p.get("said") or p.get("via") or p.get("long") or "pics" not in p or now() - p["at"] > dt.timedelta(days=21):
            return
        with self.store.lock:
            for day, x in json.loads(self.store.meta(f"stand:{u}") or "{}").items():
                on = {v[4] for v in (pieces(x).get(p["url"]) or {"v": ()})["v"] if v[4] is not None}
                for e in self.store.events(day) if day >= now().date().isoformat() and len(on) == 1 else ():
                    if e["date"] != day or e.get("status") == "cancelled" or any(s.get("rows") for s in e["sources"]) or len(rows := tt_rows(self.store, e["id"])) < 8:  # 主办用文字写明的表更准：图没换，只在评论里说「加一组，后面顺延25分钟」，来演的团照旧图抄
                        continue
                    n, at, had = self._me(p["author"], [r[0] for r in rows], strict=True), posted(e), json.loads(self.store.meta(f"tt:{e['id']}"))
                    if len(old := [r[1] for r in rows if r[0] == n]) != 1 or not 5 <= abs(old[0] - (new := min(on))) <= 60 or p["at"].isoformat() <= min((at.get(q, "~") for q in had.get("pics") or ()), default="~"):
                        continue
                    src = next((s for s in e["sources"] if s["url"] == p["url"]), None)
                    now_ = {**redrawn(src, pics_of(p)), "turn": [n, new, p["at"].isoformat()]} if src else {"kind": "团体", "author": p["author"], "url": p["url"], "at": p["at"].isoformat(), "delay": 0, **pics_of(p), "turn": [n, new, p["at"].isoformat()]}
                    if not src or src["kind"] == "团体" and (src.get("turn") or [0, 0])[:2] != now_["turn"][:2]:
                        self.store.patch(e["id"], sources=[{**s, **now_} if s is src else s for s in e["sources"]] if src else [*e["sources"], now_])

    def _rehoused(self, p: dict) -> None:
        """临演前换了楼，主办没有另外发公告，来演的团各自改了情报：「首章新所1号楼」都写成「3号楼」。两个团写的一样、都比主办那条新，就改过来（见 store.mend）。"""
        if p.get("said") or p.get("via") or p.get("long") or now() - p["at"] > dt.timedelta(days=21) or not (new := _BLOCK.search(find_venue(text := normalize(p["text"])) or "")):
            return
        if len(days := {d.isoformat() for _, d in find_event_dates(text, p["at"].date())}) != 1:
            return
        with self.store.lock:
            for e in self.store.events(max(*days, now().date().isoformat())):
                old = _BLOCK.search(e.get("venue") or "")
                if e["date"] not in days or not old or old[3] != new[3] or not (old[1].endswith(new[1]) or new[1].endswith(old[1])) or not any(self.homes.of(n) == p["uid"] for n in e["lineup"]):
                    continue
                said = json.loads(self.store.meta(key := f"block:{e['id']}") or "{}")
                said[p["uid"]] = [new[2], p["at"].isoformat()]
                self.store.meta(key, json.dumps(said))
                since = max((s["at"] for s in e["sources"] if s["kind"] == "主催"), default="")
                if new[2] != old[2] and sum(n == new[2] and at > since for n, at in said.values()) > 1 and not any(n != new[2] and at > max(a for m, a in said.values() if m == new[2]) for n, at in said.values()):
                    was = e["venue"]
                    self.store.patch(e["id"], block=[f"{old[2]}{old[3]}", f"{new[2]}{new[3]}"])
                    if (e := self._now(e))["venue"] != was:
                        self.notify_event("updated", [f"场地：{was} → {e['venue']}"], e, {"kind": "团体", "url": p["url"]})

    def _quit(self, who: str, say: str, said: dict, p: dict) -> None:
        """「Aunova 因不可抗力无法出席本场活动」：主催或那个团自己说的，记到那一场上。"""
        name, day, old = clean_group(who), said["at"].date(), now() - said["at"]
        whole = next((w for x, w in voices(p) if x == who and quitting(w) == say), say)
        if old > dt.timedelta(days=7):
            return
        with self.store.lock:
            todo = []
            for e in self.store.events(max(day, now().date()).isoformat()):
                if e.get("status") == "cancelled":
                    continue
                names = list(dict.fromkeys([*e["lineup"], *(e.get("came") or ()), *(whose(r[0]) for r in tt_rows(self.store, e["id"]))]))
                host = any(s["kind"] not in ("揭示板", "秀动", "团体") and norm_name(clean_group(s["author"])) == norm_name(name) for s in e["sources"])
                me = self._me(who, names, strict=True)
                if gone := [n for n in quitters(say, names, me) or ([me] if me and p.get("said") and all_of_us(whole) else []) if (host or n == me) and norm_name(n) not in norm_name(e["title"])] if host or me else []:
                    todo.append((e, gone))
            this = lambda e: any(s["url"] == p["url"] for s in e["sources"])
            if days := {d.isoformat() for d in days_said(_SEE_YOU.sub(lambda m: m[0] if quitting(m[0]) else " ", say), day)}:
                todo = [x for x in todo if x[0]["date"] in days]
            else:
                there = {d.isoformat() for _, d in find_event_dates(normalize(p["text"]), p["at"].date())} if p.get("said") else set()
                todo = [x for x in todo if this(x[0])] or ([x for x in todo if x[0]["date"] in there] if there else todo)
                if len(todo) > 1:
                    return  # 没说是哪一场，不下结论
            for d in {e["date"] for e, _ in todo}:  # 同一天有两场的，写了演出名才知道是哪场
                if len(same := [x for x in todo if x[0]["date"] == d]) > 1:
                    text = norm_name(say + p["text"])
                    sure = [x for x in same if this(x[0])] or [x for x in same if norm_name(x[0]["title"]) in text]
                    todo = [x for x in todo if x not in same or len(sure) == 1 and x is sure[0]]
            for e in self.store.events(max(day, now().date()).isoformat()) if todo else ():  # 同一句话以前记到别的场次上的，撤回来
                if wrong := [n for n, u in (e.get("out") or {}).items() if u == said["url"] and not any(x["id"] == e["id"] for x, _ in todo)]:
                    self.store.patch(e["id"], out={n: u for n, u in e["out"].items() if n not in wrong} or None)
            for e, gone in todo:
                self._gone(e, gone, said)

    def _swapped(self, who: str, words: str, new: list[tuple], said: dict, p: dict) -> None:
        """主办说「乙团更换为丙团」「由丙团顶替」：换下去的记成不来，换上来的补进阵容。说的是哪一场：转发的那条就是它的公告，或者写着名字、日子；都没写的，只有一场请了换下去的那个团（或者同一条里刚说了谁不来）才算。"""
        day, text = said["at"].date(), norm_name(words)
        if now() - said["at"] > dt.timedelta(days=7):
            return
        with self.store.lock:
            mine = [e for e in self.store.events(max(day, now().date()).isoformat()) if e.get("status") != "cancelled" and not e.get("plan") and not hand.added(e) and any(s["kind"] == "主催" and s["author"] == who for s in e["sources"])]
            here = lambda e, x: next((n for n in e["lineup"] if x and norm_name(n) == norm_name(x)), None)
            days = {d.isoformat() for d in days_said(words, day)} | ({day.isoformat()} if re.search(r"今[天日晚]", words) else set())
            hit = [e for e in mine if p.get("said") and any(s["url"] == p["url"] for s in e["sources"])] or [e for e in mine if _named(e, text)]
            hit = [e for e in hit or mine if e["date"] in days] if days else hit or [e for e in mine if any(here(e, x) for x, _ in new) or said["url"] in (e.get("out") or {}).values()]
            if len(hit) == 1:
                for x, y in new:
                    if (was := here(hit[0], y)) and was not in (hit[0].get("guests") or ()):
                        continue  # 两个团本来都在，只是换了先后
                    if out := here(hit[0], x):
                        self._gone(hit[0], [out], said)
                    self._joined(hit[0], [y])

    def _joined(self, e: dict, new: list[str]) -> None:
        """后来加进来的团补到阵容里；再读原来那条公告，也还留着。"""
        if new := [x for x in new if norm_name(x) not in set(map(norm_name, e["lineup"])) and not is_other(x)]:
            e["lineup"], e["guests"] = [*e["lineup"], *new], [*(e.get("guests") or []), *new]
            self.store.patch(e["id"], lineup=e["lineup"], guests=e["guests"])

    def _gone(self, e: dict, gone: list[str], said: dict) -> None:
        had = e.get("out") or {}
        if new := [n for n in gone if n not in had]:
            e["out"] = {**had, **dict.fromkeys(new, said["url"])}
            self.store.patch(e["id"], out=e["out"])
            if now() - said["at"] < dt.timedelta(days=1):
                self.notify_event("updated", [f"阵容变更：{'、'.join(new)} 取消出演"], e, {"kind": "主催", "url": said["url"]})

    def _runs(self, e: dict, p: dict, src: dict, names: list[str]) -> bool:
        """名单里算团体的发帖人，是不是这一场的主办：发的是自己主办的完整公告（见 hosting），场地、时间都写了，别的号没发过这一场，她也不在阵容里。写明「主办：自己」的，自己上不上台都算。"""
        host = (src.get("host") if p.get("long") else hosting(p)) if src["kind"] == "团体" and e.get("venue") and (e.get("start") or e.get("open")) else 0
        return host == 2 or host == 1 and bool(names) and not self._me(p["author"], [n.split("@")[0] for n in names])

    def _hers_to_call(self, e: dict, who: str) -> bool:
        """名字里写明是她们自己的专场、周年、哪位成员的生诞：请了别的团来，她们说取消还是整场取消。主催、场馆也发了这一场的，听那边的。"""
        if any(s["kind"] in ("主催", "场地") and s["author"] != who for s in e["sources"]) or not re.search(r"专场|派对|周年|anniversary|one[\s-]?man|ワンマン", e["title"], re.I) and not born(e["title"]):
            return False
        if any(len(norm_name(x)) >= 2 and re.search(rf"(?<![A-Za-z]){re.escape(x.strip())}(?![A-Za-z])", normalize(e["title"]), re.I) for x in _RUNS.findall(clean_group(who))):
            return not re.search(r"[×&+]|\bx\b|two[\s-]?man", e["title"], re.I)  # 「甲团×乙团 双专场」：两家的
        stars = fete(e["title"]).get(True, set())  # 「小红Red生诞祭」：没写团名，寿星是自己的成员
        return bool(stars) and any(norm_name(n) in stars for m in self.cast.crew(self.homes.of(who) or "") for n in (m["n"], m["r"]) if n)

    def _called_off(self, p: dict, url: str, says: list[dict], there: set[str]) -> None:
        """发帖人在自己评论里、转发自己这条时补的「接主办通知，因不可抗力，本场活动取消」：记到这条帖子的那一场上。来演的团说的，只算她们不来；这一场只有她们、也只有这一条来源，才是整场取消。

        there：这条帖子写过的日子，过了的也算。有几天的，要写明是哪天。"""
        verdict: dict[int, tuple] = {}
        ours = sorted({t for e in self.store.events("") if any(s["url"] == url for s in e["sources"]) and len(t := normalize(e["title"]).strip()) > 2}, key=len, reverse=True)
        meet = bool(ours) and all(_MEETING.search(t) and not re.search(r"live|公演|演出|拼盘|fes", t, re.I) for t in ours)  # 这一场本身就是见面会：「本次特典会取消」说的是整场
        for c in sorted(says, key=lambda c: c["at"]):
            text, dated = normalize(c["text"]), lambda t: {d.isoformat() for d in days_said(t if re.search(r"[今明后][天日晚]的?\W*(?:演出|公演|活动|场|live|拼盘)", t, re.I) else re.sub(r"[今明后][天日晚]", "", t), c["at"].date())}  # 「今天接到通知」说的不是今天的演出
            for t in ours:  # 「某某偶像祭取消了」：写的是这一场的名字
                text = text.replace(t, "本场")
            text = re.sub(r"(?<=本[次场])(?:粉丝)?(?:特典|见面|签售|握手)会", "活动", text) if meet else text
            for i, line in enumerate(lines := re.split(r"[\n。!;…]", text)):
                if _IFFY.search(why := _CAUSE.sub("因故", line)):
                    continue
                bare = ",".join(x for x in why.split(",") if not _SIDE.search(x))
                quits, again = bool(quitting(bare)), _AGAIN.search(line)
                st, m = next(((k, m) for k, pat, need in (("cancelled", _OFF, r"演出|公演|活[动動]|[场場](?!地)|生诞|live|因故"), ("postponed", _PUT_OFF, r"演出|公演|活[动動]|[场場](?!地)|生诞|live"), ("soldout", _SOLD, "票|🎫|🎟")) if (m := pat.search(bare)) and re.search(need, m[0], re.I)), (None, None))
                if st == "cancelled" and re.search("延期|改期|推迟", bare[m.end():]):  # 「原定1.2的演出取消,改期至1.9」
                    st = "postponed"
                if st == "postponed" and p["at"] > c["at"] or st == "soldout" and (re.search(r"还有|余票|现场|[加补]票|追加|候补", text) or not find_status(p["text"] + "\n" + bare)):
                    st = None  # 后来又改过原帖的，听原帖的；还有现场票的，不算售罄
                if not (st or quits or again):
                    continue
                said = bare[: m.end()] if st else line  # 「延期至1月9日」「取消,1月9日的照常」：后面写的是别的日子
                on = days & there if (days := dated(said)) else x if len(x := dated("\n".join([*(l for l in lines[:i] if not re.search("照常|如期", l)), said])) & there) == 1 else there if len(there) == 1 and p["at"] <= c["at"] and not re.search(r"(?<![\d.:/])\d{1,2}\s*[./月]\s*\d{1,2}(?![\d.:/])|(?<!\d)\d{1,2}号", said) else set()
                hit = [e for e in self.store.events() if on & {e["date"], hand.before(e, "date")} and not e.get("plan") and e.get("status") != "cancelled" and c["at"].isoformat() > max(e.get("moved_at") or "", (e.get("off") or {}).get("at") or "") and any(s["url"] == url for s in e["sources"])]  # 上回看过、算过的评论不再算一遍
                for e in hit if len({hand.before(e, "date") for e in hit}) == len(hit) else ():  # 同一天有两场的，没说是哪一场
                    src, had = next(s for s in e["sources"] if s["url"] == url), (verdict.get(e["id"]) or [(e.get("off") or {}).get("st")])[0]
                    names = list(dict.fromkeys([*e["lineup"], *(whose(r[0]) for r in tt_rows(self.store, e["id"]))]))
                    me, others = self._me(p["author"], names, strict=True), any(s["author"] != src["author"] and s["kind"] not in ("揭示板", "秀动", "获批") for s in e["sources"])
                    own = bool(_ALONE.search(e["title"]) or hosted(p["author"], e["title"]) or born(e["title"]))
                    alone = me and len(names) == 1 and not others and (len(e["sources"]) == 1 or own)
                    runs = not others and self._runs(e, p, src, names)
                    whole = alone or runs or bool(me) and src["kind"] == "团体" and self._hers_to_call(e, p["author"]) or src["kind"] in ("主催", "场地") and not (me and others)
                    gone = quitters(bare, names, me) if quits else []
                    hers = re.search("成员|队长|@", line) or any(n in line and norm_name(n) not in norm_name(e["title"]) for m_ in self.cast.crew(self.homes.of(p["author"]) or "") for n in (m_["n"], m_["r"]) if n)  # 来不了的是一位成员
                    if gone and not alone:
                        self._gone(e, [n for n in gone if whole or n == me], c)
                    elif gone or st and not hers and not any(normalize(n) in bare[: m.start()] for n in names if n != me):  # 「乙团,演出取消」说的只是乙团
                        if whole and not (st == "soldout" and (had or e.get("status"))):
                            verdict[e["id"]] = ("cancelled" if gone else st, c, src, [me, c["url"]] if alone and not own and src["kind"] == "团体" else [p["author"], c["url"], 1] if runs else None)
                        elif me and st == "cancelled":
                            self._gone(e, [me], c)
                    elif again and whole and had and (had == "soldout") == bool(again[1]) and not re.search(r"无法|不能|未能|没能|[不没无][^\n,]{0,4}(?:[加补放余]票|追加)", line):
                        verdict[e["id"]] = (None, c, src, None)
        for e in [e for e in self.store.events() if e["id"] in verdict]:
            st, c, src, by = verdict[e["id"]]
            self.store.patch(e["id"], status=st, off={"st": st, "at": c["at"].isoformat(), **({"by": by} if by and st == "cancelled" else {})})  # 原帖里没有写，以后重读原帖也照这个来；by：只凭她们一个团说的，见 store._rejoin
            if e.get("status") != st and (now() - c["at"] < dt.timedelta(days=1) or e.get("told")):
                self.notify_event("updated", ["状态：" + {"cancelled": "取消", "postponed": "延期或变更", "soldout": "售罄"}.get(st, "照常")], {**e, "status": st}, {"kind": src["kind"], "url": url})

    def _me(self, who: str, names: list[str], strict: bool = False) -> str | None:
        """这些名字里哪个是 who。名字只是像、却各有各的主页的，是两个团：永昼Eternal、永恆劇場_ETERNAL。"""
        name, home = clean_group(who), self.homes.of(who)
        while n := match(name, names, strict):
            if not home or norm_name(clean_group(n)) == norm_name(name) or self.homes.of(n) in (None, home):
                return n
            names = [x for x in names if x != n]
        return None

    def _lens(self, who: str, words: str, cam: list[list], said: dict, p: dict) -> None:
        """「2Man 就在明天，本番最后一首歌&sp环节可以摄影」：转发原帖补的一句，记到那一场上，网页照新说的写。"""
        if now() - said["at"] > dt.timedelta(days=7):
            return
        name, days = clean_group(who), {d.isoformat() for d in days_said(words, said["at"].date())}
        with self.store.lock:
            mine = [e for e in self.store.events(said["at"].date().isoformat()) if e.get("status") != "cancelled" and (not days or e["date"] in days)]
            hit = [e for e in mine if p.get("said") and any(s["url"] == p["url"] for s in e["sources"])] or [e for e in mine if any(s["kind"] not in ("揭示板", "秀动", "团体") and norm_name(clean_group(s["author"])) == norm_name(name) for s in e["sources"]) or e.get("lineup") and len(e["lineup"]) < 4 and self._me(who, e["lineup"], strict=True)]
            if len({e["date"] for e in hit}) == 1 == len(hit):  # 说不准是哪一场的，不动
                e, had = hit[0], hit[0].get("lens") or {}
                if said["at"].isoformat() > had.get("at", ""):
                    self.store.patch(e["id"], lens={"at": said["at"].isoformat(), "url": said["url"], "v": cam})

    def _heed(self, who: str, words: str, kind: str, said: dict, p: dict) -> None:
        name, day, old = clean_group(who), said["at"].date(), now() - said["at"]
        if old > dt.timedelta(days=7):
            return
        with self.store.lock:
            mine = [e for e in self.store.events(max(day, now().date()).isoformat()) if e.get("status") != "cancelled"
                    and (any(s["kind"] != "揭示板" and norm_name(clean_group(s["author"])) == norm_name(name) for s in e["sources"]) or self._me(who, [*e["lineup"], *(whose(r[0]) for r in tt_rows(self.store, e["id"]))]))]
            if days := {d.isoformat() for d in days_said(words, day)}:
                here = [e for d in sorted(days) for e in self.store.events(d) if e["date"] == d and e.get("status") != "cancelled" and any(s["url"] == p["url"] for s in e["sources"])] if p.get("said") else []
                hit = here or [e for e in mine if e["date"] in days]  # 转发的就是那天某一场的原帖：说的是那一场，不是她那天的另一场
            else:
                there = {d.isoformat() for _, d in find_event_dates(normalize(p["text"]), p["at"].date())} if p.get("said") else set()
                hit = [e for e in mine if any(s["url"] == p["url"] for s in e["sources"])] or ([e for e in mine if e["date"] in there] if there else mine)  # 转发的是 24 日的表，就不关 31 日的事
                if len({e["date"] for e in hit}) > 1:
                    kind, hit = "new", hit[:4]  # 没说是哪一天：不下结论，几场都回头看一眼
            if not hit or not self.store.is_new(f"tt:{said['url'].rpartition('/')[2]}:{norm_name(name)}"):
                return
            self.store.drop_meta([f"visit:{s['url'].rpartition('/')[2]}" for e in hit for s in e["sources"] if s.get("url")])
            says = parse_post(p["text"], p["at"], links=p.get("links")) if not p.get("said") and p.get("pics") else []
            for e in hit:
                about = [x for x in says if x["date"] == e["date"] and not bad_title(x["title"])]
                if about and not any(same_event(e, x) for x in about):
                    continue  # 说的是同一天的另一场
                if not p.get("said") and p.get("pics") and all(s["url"] != p["url"] for s in e["sources"]):  # 自己贴了新的时间表
                    self.store.patch(e["id"], sources=[*e["sources"], {"kind": "团体", "author": p["author"], "url": p["url"], "at": p["at"].isoformat(), "delay": 0, "fresh": True, **pics_of(p)}])
                done = json.loads(self.store.meta(f"tt:{e['id']}") or "{}").get("at") or ""  # 新表已经对比过、通知过了
                had, note = e.get("tt_note") or {}, {"by": who, "at": said["at"].isoformat(), "url": said["url"]}
                if kind == "moved" and note["at"] > had.get("at", "") and done < (said["at"] - dt.timedelta(hours=12)).isoformat():
                    self.store.patch(e["id"], tt_note=note)
                    if old < dt.timedelta(days=1) and (not had or said["at"] - dt.datetime.fromisoformat(had["at"]) > dt.timedelta(hours=12)):  # 几个团前后脚都在说，提醒一次
                        self.notify_event("updated", [f"时间表已调整：以 {who} 的微博为准"], e, {"kind": "团体", "url": said["url"]})

    def _new_leads(self) -> None:
        """线索表里新加的、换了记号的那几条：以前看过也不算，照现在的读法再看一遍。"""
        book, had = ["~".join((u.rpartition("/")[2], *mark)) for u, _, *mark in LEADS], json.loads(self.store.meta("lead-book") or "null")
        if new := [b for b in book if b not in (book[:-15] if had is None else had)]:
            self.store.drop_meta(["visit:" + b.partition("~")[0] for b in new])
            self.store.meta("lead-book", json.dumps(book))

    def to_visit(self) -> list[tuple[tuple, str, str]]:
        """该回头看的原帖。今明两天的看时间表换没换，还没有购票链接的看评论区贴了没有；快开票的看得最勤。"""
        first = lambda u: (bool(self.store.meta(f"visit:{u.rpartition('/')[2]}")), min((k[:10] for k in (*MEND.get(u.rpartition("/")[2], {}), *self.cast.soon.get(u.split("/")[3], {}).get("days", ())) if k[:10] >= now().date().isoformat()), default="9"))  # 从没看过的先看，然后是越快要演的
        self._new_leads()
        near = {u for u, x in self.cast.soon.items() if any(d <= (now() + dt.timedelta(days=4)).date().isoformat() for d in x.get("days", ()))}
        seen = lambda u, k: (at := self.store.meta(f"visit:{u.rpartition('/')[2]}")) and not (k == "团体" and at < EAR_AT and u.split("/")[3] in near)
        t, out = now(), {u: ((far, -1e9, first(u)), u, k) for far, some in ((True, json.loads(self.store.meta("leads") or "[]")), (True, LEADS), (False, self.more)) for u, k, *_ in some if not seen(u, k)}
        have, hour = {(s["url"], e["date"]) for e in self.store.events() for s in e["sources"]}, (t - dt.timedelta(hours=1)).isoformat()
        for u, k, *_ in LEADS:  # 整场写在更正表里的，库里却没有：再看一遍
            if (self.store.meta(f"visit:{u.rpartition('/')[2]}") or "") < hour and any(d >= t.date().isoformat() and (u, d) not in have for d in by_hand(u)):
                out[u] = ((True, -1e9, first(u)), u, k)
        for e in self.store.events():
            if e.get("plan") or e.get("status") == "cancelled":
                continue
            ticket = not sources.showstart_id(e) and not shop_url(e.get("ticket_url")) and "免费" not in (e.get("tags") or [])
            soon = e["date"] <= (t.date() + dt.timedelta(days=1)).isoformat()
            mine = not self.cfg["push"]["cities"] or e.get("city") in self.cfg["push"]["cities"]
            rush = ticket and e.get("sale_at") and -1 < (dt.datetime.fromisoformat(e["sale_at"]) - t).total_seconds() / 3600 < 3
            every = 8 if rush else (20 if mine else 60) if soon else (30 if mine else 360) if ticket else 1440  # 隔几分钟看一次。买得到票的也一天看一眼：取消、延期常常只补在评论里
            own = sorted((s for s in e["sources"] if s["kind"] in ("主催", "团体", "微博", "场地") and "weibo.com/" in (s["url"] or "")), key=lambda s: s["kind"] != "主催")
            for s in own[:3]:
                last = self.store.meta(f"visit:{s['url'].rpartition('/')[2]}")
                late = (t - dt.datetime.fromisoformat(last or s.get("at") or t.isoformat())).total_seconds() / 60 / every if last or every == 1440 else 1e6 + bool(ticket and (e.get("sale_at") or "") > t.isoformat()) - (e["date"] > t.date().isoformat())
                if late >= 1:
                    out[s["url"]] = min(out.get(s["url"], ((2,), "", "")), ((not (mine or rush), -late), s["url"], s["kind"]))
        return sorted(out.values())

    def follow(self, p: dict) -> None:
        """团体的行程里，「网页链接」指的就是主催的原帖：还没收到的，记下来去看。"""
        if now() - p["at"] > dt.timedelta(days=10) or not (links := sources.Weibo.points_to(p.get("raw", ""))) or self._other(p):
            return
        if not (p["uid"] in self.homes.known.values() or self.homes.of(p["author"]) == p["uid"] or self.role_of(p) == "团体") or not any(d >= now().date() for _, d in find_event_dates(normalize(p["text"]), p["at"].date())):
            return
        self.lead([u for u in links if u.split("/")[3] != p["uid"]])

    def lead(self, links: list[str]) -> None:
        have = {s["url"].rpartition("/")[2] for e in self.store.events("") for s in e["sources"] if s.get("url")}
        want = [x for x in json.loads(self.store.meta("leads") or "[]") if not self.store.meta(f"visit:{x[0].rpartition('/')[2]}")]
        roles = {a.get("uid"): a["role"] for a in self.cfg["weibo"]["accounts"]}
        new = [[u, roles.get(u.split("/")[3], "微博")] for u in links if u.count("/") == 4 and u.rpartition("/")[2] not in have and not self.store.meta(f"visit:{u.rpartition('/')[2]}")]
        self.store.meta("leads", json.dumps([*want, *(x for x in new if x not in want)][-60:]))

    def loose(self, p: dict, linked: bool = False) -> None:
        """没写成场次的图：只写了「分享图片」的帖子，或者团体行程里链接过去的（linked）。说不定是那天各团的特典时间，有空读一读。"""
        if not p.get("pics") or now() - p["at"] > dt.timedelta(days=6) or not linked and len(re.sub(r"分享图片|网页链接|\W", "", p["text"])) > 16:
            return
        if any(s["url"] == p["url"] for e in self.store.events() for s in e["sources"]):
            return
        since = (now() - dt.timedelta(days=9)).isoformat()
        had = {k: v for k, v in json.loads(self.store.meta("loose") or "{}").items() if v > since}
        if new := {x: p["at"].isoformat() for x in p["pics"][:5] if x not in had}:
            self.store.meta("loose", json.dumps(dict(sorted({**had, **new}.items(), key=lambda x: x[1])[-90:])))

    def _split(self, p: dict, url: str, kind: str) -> list[str]:
        """这条帖子说的是另外一场，以前并错了：从那一场里拿出来，它带过去的购票方式、标签也拿掉。返回它原来的编号。"""
        out = []
        with self.store.lock:
            for e in self.store.events():
                own, rest = ([s for s in e["sources"] if (s["url"] == url) == x] for x in (True, False))
                if not own or not rest or e.get("plan"):
                    continue
                its = [mend({**x, "sources": own}) for x in read_post(p, kind) if x["date"] == e["date"]]
                self.store.patch(e["id"], sources=rest, was=(e.get("was") or [])[:-1], tags=[t for t in e.get("tags") or [] if not any(t in (x.get("tags") or ()) for x in its)],
                                 **{k: None for k in ("ticket_hint", "ticket_url", "shop") if e.get(k) and any(x.get(k) == e[k] for x in its)})
                out += (e.get("was") or [])[-1:]
        return out

    def visit(self, wb: sources.Weibo, url: str, kind: str) -> int:
        """回头看一条原帖：改过的重读一遍，再看发帖人自己在评论区补了什么。"""
        had = self.store.meta(key := f"visit:{url.rpartition('/')[2]}")
        self.store.meta(key, now().isoformat())
        self._rest(0.6, 1.4)
        try:
            p = wb.original(url)
        except Exception as ex:
            if not had and getattr(ex, "code", 0) not in (400, 404) and "不是数据" not in str(ex) and self.store.spare(f"visit:{url}", 6):  # 头一回就没读到，又不是被删了：下次再读
                self.store.drop_meta([key])
            raise
        if not p:
            return 0
        p.update(long=False, url=url)
        self.store.meta("seeded:visit", "1")
        there = {d for e in self.store.events("") if any(s["url"] == url for s in e["sources"]) for d in (e["date"], *(e.get("moved") or ()))}
        if {d for d in by_hand(url) if d >= now().date().isoformat()} - there or not there and (not had or self.store.meta(f"dated:{url.rpartition('/')[2]}")):  # 核对过有这一场、或是头一次专门来看，库里却没有：当新帖读
            self.store.forget(p["id"])
        if (mark := next((x[2] for x in LEADS if x[0] == url and x[2:] and x[2][:2] in ("重读", "拆开")), None)) and self.store.is_new(f"again:{url}~{mark}"):
            self.store.forget(p["id"])
        else:
            mark = None
        was = self._split(p, url, kind) if mark and mark.startswith("拆开") else []
        met = self.store.met(p["id"])
        if p.get("echo"):  # 要看的是她转发时自己写的那句：「非常抱歉因故无法出席演出」
            self.heed([{**p, "said": p["echo"]}])
        self._take_posts(wb, [p], "visit", lambda _: kind)
        if was and len(new := [e for e in self.store.events() if any(s["url"] == url for s in e["sources"])]) == 1:  # 收藏、推送链接还按原来的编号认
            self.store.patch(new[0]["id"], was=[*(new[0].get("was") or []), *was])
        for i in [e["id"] for e in self.store.events() if any(s["url"] == url and s["kind"] == kind for s in e["sources"]) and not e.get("plan") and not e.get("act")] if mark and not mark.startswith("拆开") else ():  # 早先照旧读法收下的那几场，名字、阵容也照新的来
            with self.store.lock:
                if e := next((e for e in self.store.events() if e["id"] == i), None):
                    self.soft("重读", self._reread, p, e, next(s for s in e["sources"] if s["url"] == url and s["kind"] == kind))
        if met and kind == "团体":  # 早就看过的不会再当新帖读，出席成员和特典时间照新的读法再听一遍
            self.soft("重听", self.cast.hear, p)
            self.soft("重听", self._by_title, p)
            self.soft("重听", self._at_fair, p)
            p.get("via") or p.get("said") or self.soft("重听", self.cast.sort, p)
        self.loose(p, True)
        says = []
        if p.get("talk") and (self.store.meta("talk_rest") or "") < now().isoformat():
            self._rest(0.6, 1.4)
            try:
                says = wb.comments(p)
            except sources.Blocked as ex:  # 只是评论看不了，别的照看
                self.store.meta("talk_rest", (now() + dt.timedelta(hours=1)).isoformat())
                log.warning("评论暂时看不了：%s", ex)
        for c in says:
            if (what := tt_talk(c["text"])) and c["at"] - p["at"] > dt.timedelta(hours=6):  # 刚贴出来就补的一句，说的就是这张图
                self._heed(p["author"], c["text"], what, c, p)
        with self.store.lock:
            if says:
                self._called_off(p, url, says, self._spans(p, url))
            rows = [e for e in self.store.events() if any(s["url"] == url for s in e["sources"])]
            if more := [(c["pics"][0], c["at"].isoformat()) for c in says if c["pics"]]:
                for e in rows:
                    self.store.patch(e["id"], sources=[{**s, "more": more[:4]} if s["url"] == url else s for s in e["sources"]])
            if shop := find_shop("\n".join([p["text"], *(c["text"] for c in says)])):
                for e in rows:
                    e.get("shop") or self.store.patch(e["id"], shop=shop)
            if len(rows) == 1 and (code := next((m[0] for t in (p["text"], *(c["text"] for c in says)) for l in t.split("\n") if (m := MINI.search(l)) and not only_goods(l) and (is_sale(t) or len(t) < 60)), None)):
                self.store.patch(rows[0]["id"], mini=code)
            if len(rows) == 1 and not rows[0].get("sale_at") and "免费" not in (rows[0].get("tags") or []) and "sale_at" not in hand.fixed(rows[0]) and (at := next((t for c in says if (t := find_sale_time(c["text"], c["at"].replace(tzinfo=None), True)) and t > c["at"].isoformat()[:16]), None)):
                self.store.patch(rows[0]["id"], sale_at=at)  # 「晚上22:00开票」只写在评论里
                if at > now().isoformat():
                    self.notify_event("updated", [f"开票时间：{at.replace('T', ' ')}"], {**rows[0], "sale_at": at}, {"kind": kind, "author": p["author"], "url": url})
            links = {u: c["text"] for c in says[::-1] if now() - c["at"] < dt.timedelta(days=120) for u in ticket_links(c["text"], c["links"]) if shop_url(u) and not (only_goods(p["text"]) and only_goods(p["text"] + c["text"]))} | {u: "" for u in ticket_links(p["text"], p.get("links")) if shop_url(u)}
            new = {u for x in (*says, p) for u in x.get("links") or [] if now() - x["at"] < dt.timedelta(days=1)}
            self._sell(rows, links, {"kind": kind, "url": url}, new)
            asks = re.search(r"(?:票|🎫|🎟|🔗|链接|购买)[^\n。]{0,10}(?:见|在|看|戳)[^\n。]{0,4}评论", p["text"])
            for c in says if kind != "手动" else ():  # 购票的小程序码贴在评论里：扫码买，没有链接可以点
                if c["pics"] and not ticket_links(c["text"], c["links"]) and (asks or re.search(r"[门购买]票|🎫|🎟", c["text"]) or len(c["text"]) < 40 and _POSTED.fullmatch(c["text"])) and not only_goods(c["text"]):
                    days = {d.isoformat() for d in days_said(re.sub(r"[今明][天日晚]", "", c["text"]), now().date())}  # 「今晚十点开」说的是开票
                    for e in self.store.events():
                        if any(s["url"] == url for s in e["sources"]) and (e["date"] in days or not days and len(rows) == 1) and "免费" not in (e.get("tags") or []) and not e.get("ticket_url") and e.get("ticket_hint") in (None, "", TALK) and not e.get("plan"):
                            self.store.patch(e["id"], ticket_hint=SCAN)
        if kind == "团体":
            self.cast.route(p)  # 还不知道成员的团，行程也要记
        self.cast.hear(p)  # 早就收过的来源帖不会再走一遍收帖：当时还不认识成员、后来改进了听法的，顺手再听
        self._heard_off(p)
        return len(says)

    def _sell(self, rows: list[dict], links: dict[str, str], src: dict, new: set[str]) -> None:
        """原帖或评论区里的购票链接，配到各场上。一条帖子有几场的，看链接旁边写的日期，或按顺序。new：一天内刚贴的，才推送。"""
        ids = {i for e in rows if (i := sources.showstart_id(e))}
        links = {u: t for u, t in links.items() if all(u != e.get("ticket_url") for e in rows) and sources.showstart_id({"ticket_url": u, "sources": []}) not in ids}
        days = {u: {d.isoformat() for d in days_said(t, now().date())} for u, t in links.items()}
        plain = [u for u in links if not days[u]]
        for i, e in enumerate(rows):
            if sources.showstart_id(e) or shop_url(e.get("ticket_url")) or len(rows) > 1 and "免费" in (e.get("tags") or []):
                continue
            url = next((u for u in links if e["date"] in days[u]), None) or (plain[0] if len(plain) == 1 or plain and len(rows) == 1 else plain[i] if len(plain) == len(rows) else None)
            if url:
                self.store.patch(e["id"], ticket_url=url, shop=shop_url(url), **({"ticket_hint": None} if e.get("ticket_hint") in (SCAN, TALK) else {}))
                if url in new:
                    self.notify_event("updated", [f"购票链接：{shop_url(url)}"], {**e, "ticket_url": url, "shop": shop_url(url)}, src)

    # ------------------------------------------------------------ 入库

    def ingest_post(self, post: dict, kind: str, silent: bool = False, into: int | None = None) -> list[dict]:
        """一条微博 → 0..n 个场次。silent 用于首次扫描旧帖，只入库不推送。into 表示这是某一场的详情帖。"""
        delay = max(0, int((now() - post["at"]).total_seconds()))
        if kind == "微博" and post.get("uid") in self.homes.known.values() and big_news(post["text"], post["at"].date()):
            kind = "团体"  # 名单以外的团说自己的专场、生诞，主催转发了、或者搜到的
        src = {"kind": kind, "author": post["author"], "url": post["url"], "at": post["at"].isoformat(), "delay": delay, **({"born": post["born"].isoformat()} if post.get("born") else {}), **pics_of(post)}
        if band := kind != "手动" and self._band(post["author"], post["text"]):
            post, kind = self._dated(post), kind if kind != "微博" else "团体"
        if kind != "手动" and self._other(post) or band and not any(self._hers(e["lineup"]) for e in read_post(post, kind)):
            if into and any(e["id"] == into and not e.get("starred") for e in self.store.events("")):  # 总表里的这一行，看过原帖才能归类
                self.store.delete(into)
            return []
        post = self._dated(post)
        fixed = MEND.get((post.get("url") or "").split("?")[0].rpartition("/")[2], {})
        found = [e for e in read_post(post, kind) if not fixed.get(e["date"], {}).get("gone")]  # 更正过，那天没有这一场
        gone = {a for a, _ in moved_days(post["text"], post["at"].date())} if kind in ("主催", "团体") else ()
        wrote = {id(e): e["date"] for e in found}  # 帖子里写的就是这一天
        for e in found:
            if e["date"] not in gone:  # 「原定1月3日的演出延期至1月10日」：留给 _shift 去对
                e["date"] = self.store.day_of(e, post["url"], kind == "团体" and bool(e["start"]) and not e["open"])
        if kind == "主催" and not found:
            self._undated(post)
        if kind != "手动":
            found = [e for e in found if not is_overground(e["title"], post["author"]) and (not (band or (is_band(e["title"]) if kind == "团体" else band_night(e["title"], e["lineup"], post["text"]))) or self._hers(e["lineup"]))
                     and not is_other(names=e["lineup"], title=f"{e['title']} {e['venue'] or ''}") and not other_night(e["title"], post["text"], e["lineup"])
                     and (kind == "团体" or not is_fair(e["title"]) and not is_fair(post["author"]) or self._hers(e["lineup"]) or re.search(r"地下偶像|地偶|小偶像|偶像拼盘", post["text"]))]  # 漫展天天发帖，讲模玩区、签售的不是演出
        if kind == "团体":
            fresh = self.role_of(post) == "微博"  # 名单以外的团，是在她们自己的主页上看到的：自己的大场才另算一场，别家办的只给已经有的补资料
            mine = big_news(post["text"], post["at"].date())
            kept = fresh and not mine and len(found) == 1 and any(any(s["url"] == post["url"] for s in x["sources"]) and same_event({**x, "date": found[0]["date"], "start": None, "detail_url": None}, found[0]) for x in self.store.events())  # 收过的这一条，改了日期
            found = [e for e in found if not fresh or mine or kept or self._matches_known(e) or meets(e, post) or hosted(post["author"], e["title"]) or (e["prices"] or "免费" in e["tags"]) and e["venue"]]
            self._own_bill(found, post)
        if kind == "主催" and all(e["date"] < now().date().isoformat() for e in found) and (lines := parse_plan(post["text"], post["at"], post["author"], post.get("mentions", []))):
            with self.store.lock:
                found = self._take_plan(lines, post, src, silent)
            if found:
                self._discover(post, kind, trusted=bool(into) or self._is_board(post.get("via")), titles=[e["title"] for e in found])
            return found
        if kind in ("微博", "场地") and not into and not self._is_board(post.get("via")):  # 搜索和场地号里混着普通演出
            groups, orgs = self.store.groups(), {a["name"] for a in self._on_list() if a["role"] == "主催"}
            maybe = [e for e in found if idol_score(post["text"], e["lineup"], groups, orgs, e["title"])[0] >= 2]
            found = [e for e in found if idol_score(post["text"], e["lineup"], groups, orgs, e["title"])[0] >= 2
                     and (self._matches_known(e) or is_hers(f"{post['author']} {post.get('bio', '')} {post['text']}", e["lineup"], groups, self._vetted()))]
            if maybe and not found and post.get("author") and not is_other(post["author"], post.get("bio") or ""):  # 像地偶演出，却看不出是哪边的：账号留在候选里，等人看
                self.store.suggest(post["author"], post.get("uid") or None)
        if kind in ("微博", "场地") and not self._is_board(post.get("via")) and len({e["title"] for e in found}) > 2:  # 场馆的月度总览，乐队、歌手、地偶场排在一张表里：整条里写着「Idol Live」、哪一场的票页找到了这条，说的都只是其中一行
            groups, orgs = self.store.groups(), {a["name"] for a in self._on_list() if a["role"] == "主催"}
            found = [e for e in found if self._matches_known(e) or self._hers(e["lineup"]) or idol_score(e["title"], e["lineup"], groups, orgs, e["title"])[0] >= 2 or self._ran(e["title"])]
        bid = post["url"].split("?")[0].rpartition("/")[2]
        hers = kind == "团体" or kind == "微博" and post.get("uid") in self.homes.known.values() and now() - post["at"] < dt.timedelta(days=45)  # 名单以外的团，搜到的行程也算数：这里看过了，翻主页时就不会再看（见 herald）
        held = self._feasts(post["text"], post["at"].date(), post["author"], post.get("uid"), post.get("made", post["at"]) == post["at"]) if hers and not into else []
        for when, fix in MEND.get(bid, {}).items():  # 日子只写在图上的：核对过，直接写在更正表里
            if (x := fix.get("add")) and when >= now().date().isoformat():
                e = _blank(**{**x, "date": when})
                if not x.get("title"):
                    continue
                if "act" in x:
                    held = [h for h in held if h["date"] != when] + [e]
                elif all(h["date"] != when for h in found):
                    found, held = [*found, e], [h for h in held if h["date"] != when]
        if kind in ("主催", "团体"):
            found, told = self._shift(found, post, kind, src, silent)
            if told and not found:
                return told
            if not into and (x := self._revision(post, kind)):
                if not found:
                    return [self._revise(*x, src, silent)]
                for e in found:
                    if e["date"] == x[0]["date"] and same_event({**x[0], "start": None, "venue": None}, {**e, "start": None, "venue": None}):
                        self._revise(*x, src, silent)
                        e.update(x[1], status=None if e["status"] == "postponed" else e["status"])
        out = []
        target = next((e for e in self.store.events("") if e["id"] == into), None) if into else None
        if target and kind in ("主催", "团体") and len(found) == 1 and found[0]["date"] != target["date"] \
                and same_event({**hand.undo(target)[0], "date": found[0]["date"], "start": None, "detail_url": None}, found[0]):
            # 总表把日期写错了，以主催原帖为准
            twin = next((x for x in self.store.events(found[0]["date"]) if x["id"] != into and same_event(x, found[0])), None)
            if twin:  # 正确的日期上早就有这一场，并过去
                self.store.absorb(twin, target)
                self.store.patch(twin["id"], detail_url=target.get("detail_url"), detailed=True, redated=True, astray=list(dict.fromkeys([*(target.get("astray") or []), hand.before(target, "date"), target["date"]])))
                target = into = None
            else:
                self.store.redate(into, found[0]["date"])
                target = self._now(target)
        if len(found) == 1 and kind in ("主催", "团体") and not into:  # 原帖改了日期，还是那一场，不是又多一场
            new = found[0]["date"]
            was = _lit([x for x in self.store.events(hidden=True) if next((s["url"] for s in x["sources"] if s["kind"] != "揭示板"), None) == post["url"] or kind == "主催" and any(s["url"] == post["url"] for s in x["sources"])])
            if len(was) == 1 and (was[0]["date"] != new or wrote.get(id(found[0])) == new != hand.before(was[0], "date")) and same_event({**hand.undo(was[0])[0], "date": new, "start": None, "detail_url": None}, found[0]) \
                    and not any(x["date"] == new and x["id"] != was[0]["id"] and same_event(x, found[0]) for x in self.store.events(new)):
                self.store.redate(was[0]["id"], new)
                if was[0].get("status") == "postponed" and was[0].get("off"):  # 评论里先说了延期，现在原帖写上了新日子
                    self.store.patch(was[0]["id"], status=None, off=None)
                if was[0]["date"] != new and not was[0].get("hide") and (not silent or was[0].get("told")):
                    self.notify_event("updated", [f"日期：{was[0]['date']} → {new}"], self._now(was[0]), src)
        day = [e for e in found if target and e["date"] == target["date"]]
        mine = next((e for e in day if same_event({**target, "start": None, "detail_url": None}, e)), day[0] if day else None)  # 一条帖子里同一天有两场，只并对得上的那场
        for e in found:
            e["pv"], heard = PARSER, {**src, **cam_of(post, e["date"], kind)}
            day = [x for x in ({**hand.undo(x)[0], "date": x["date"], "hide": x.get("hide")} for x in self.store.events(e["date"], hidden=True)) if x["date"] == e["date"] and x.get("city") in (None, e["city"])]  # 跟更正.txt 改之前的样子对，删掉的也在内
            alone = not target and sum(x["date"] == e["date"] for x in found) == 1
            if kind == "团体" and e["start"] and not e["open"] and not any(same_event(x, e) for x in day):  # 团体写的是自己几点上台，不是另一场
                host = _lit([x for x in day if x.get("start") and x["start"] < e["start"] and same_event({**x, "start": None}, {**e, "start": None})])
                e["start"] = None if len(host) == 1 else e["start"]
            edited = re.fullmatch(r"wb:\w+:[1-9]\d*", post.get("id") or "")
            was = _lit([x for x in day if x["title"] != e["title"] and not x.get("plan") and (edited and [s["url"] for s in x["sources"]] == [post["url"]] or not x.get("hide") and {s["author"] for s in x["sources"]} == {post["author"]}
                   and not (x.get("start") or x.get("open")) and e["start"] and x.get("venue") and e["venue"] and (hall(x["venue"]) in hall(e["venue"]) or hall(e["venue"]) in hall(x["venue"])))])
            same = _lit([x for x in day if same_event(x, e)])  # 这一场早就收过，那预告过的就是同一天的另一场
            other = bool(was) and (was[0].get("hide") and any(not x.get("hide") for x in same) or any(post["author"] in {s["author"] for s in x["sources"]} or post["url"] not in {s["url"] for s in was[0]["sources"]} for x in same))
            if alone and len(was) == 1 and was[0] not in same and not other:  # 编辑原帖、或后来的详情帖里才定下演出名，还是预告过的那一场
                self.store.patch(was[0]["id"], True, title=e["title"])
                _, changes, ev = self.store.upsert(e, heard, was[0]["id"])
                state, changes = "same" if ev.get("hide") else "updated", [*([] if "title" in hand.fixed(ev) else [f"演出名：{e['title']}"]), *changes]
            else:
                state, changes, ev = self.store.upsert(e, heard, into if e is mine else self._planned(e, post) or (self._listed(e, post, kind) if alone and kind in ("主催", "团体") else None))
            self.store.learn_groups(e["lineup"])
            out.append(ev)
            if state != "same" and (not silent or ev.get("told") and any(c.startswith("状态") for c in changes)):  # 说过的场次取消了，多晚看到都要说
                self.notify_event(state, changes, ev, src)
        if target and all(ev["id"] != into for ev in out):  # 原帖没解析出这一天，至少把主催原帖挂上去
            blank = {k: ([] if isinstance(v, list) else None) for k, v in target.items() if k not in ("id", "first_seen", "updated", "sources", "starred")}
            self.store.upsert({**blank, "title": target["title"], "date": target["date"]}, src, into)
        if kind == "主催" and not any(e["lineup"] for e in found) and (who := find_guests(normalize(post["text"]))):
            self._guests(post, who)
        if hers and not into:
            have = {x["date"] for x in self.store.events() if x.get("act") == post.get("uid")} if held else ()  # 翻她主页时已经占了位的那几天，搜索又看到同一条：留着，不当成行程里去掉了
            out += self._hold([h for h in held if all(h["date"] != e["date"] for e in found) and (kind == "团体" or not h.get("slot") or h["date"] in have)], post, {**src, "kind": "团体"}, silent)
        if found:
            if not silent and delay < 6 * 3600:
                self.delays.append(delay)
            self._discover(post, kind, trusted=bool(into) or self._is_board(post.get("via")), titles=[e["title"] for e in found])
        elif len(post.get("mentions", [])) >= 30:  # 「官博指路」这类名录，用来认团体名
            self.store.learn_groups([clean_group(n) for n in post["mentions"]])
        elif kind in ("主催", "团体") and (st := find_status(said := their_part(post["text"], self._invited(post["author"]))) or find_status(self._quoted({**post, "text": said}))):
            self._loose_status(post, src, kind, st, silent)
        elif kind in ("主催", "团体"):
            self._on_sale(post, src, silent)
        return out

    def _guests(self, post: dict, who: list[str]) -> None:
        """后来一弹一弹公布的、追加的演出团体，补到这家自己办的、名字和日子都对得上的那几场里；没写日子的，名字只对得上一场才算。"""
        text, days = norm_name(post["text"]), {d.isoformat() for _, d in find_event_dates(normalize(post["text"]), post["at"].date())}
        mine = [e for e in self.store.events() if (not days or e["date"] in days) and len(n := norm_name(e["title"])) >= 4 and n in text and any(s["author"] == post["author"] for s in e["sources"])]
        for e in mine if days or len(mine) == 1 else ():
            if not hand.added(e):
                self._joined(e, who)

    def _on_sale(self, post: dict, src: dict, silent: bool) -> None:
        """「某某 Vol.9 开票啦」这类短帖：没写日期，只有演出名和购票链接，配到自己发过的那一场上。"""
        links = {u: "" for u in ticket_links(post["text"], post.get("links")) if shop_url(u)}
        if not links or not is_sale(post["text"]):
            return
        text = norm_name(post["text"])
        rows = [e for e in self.store.events() if any(s["author"] == post["author"] for s in e["sources"]) and len(n := norm_name(e["title"])) >= 4 and re.search(re.escape(n) + r"(?!\d|vol)", text)]
        if len({norm_name(e["title"]) for e in rows}) > 1:  # 「某某 LIVE」和「某某 LIVE 夜场」都对得上，说的是写得最全的那个
            most = max(len(norm_name(e["title"])) for e in rows)
            top = [e for e in rows if len(norm_name(e["title"])) == most]
            rows = top if all(norm_name(e["title"]) in norm_name(top[0]["title"]) for e in rows) else []
        self._sell(rows, links, src, set() if silent or now() - post["at"] > dt.timedelta(days=1) else set(links))

    def _listed(self, e: dict, post: dict, kind: str) -> int | None:
        """总表或秀动先收了这一场，帖子第一行写的却是「某某主催活动解禁」：正文里有那个演出名，就是它。团体的帖子大标题写的是「某某 BIRTHDAY」，下面引号里才是同一处当天那场的名字，也是它。"""
        text, day = norm_name(post["text"]), [x for x in self.store.events(e["date"]) if x["date"] == e["date"]]
        hits = [x for x in day if {s["kind"] for s in x["sources"]} <= {"揭示板", "秀动"} and (x.get("city") == e["city"] or None in (x.get("city"), e["city"]))
                and len(n := norm_name(x["title"])) >= 5 and n in text and (not x.get("start") or x["start"] in (e["start"], e["open"]))]
        if not hits and kind == "团体" and e["venue"] and not e["start"]:
            quoted = {norm_name(t) for t in re.findall(r"[「『《]([^「」『』《》\n]{2,30})[」』》]", post["text"])}
            hits = [x for x in day if not x.get("plan") and x.get("status") != "cancelled" and x.get("city") == e["city"] and norm_name(x["title"]) in quoted and (same_spot(x, e) or at_hall(x.get("venue"), e["venue"]))]
        if not hits and kind == "团体":
            hits = self._hosts_of({**e, "sources": [{"kind": kind, "author": post["author"]}]}, day)
        return hits[0]["id"] if len(hits) == 1 and not any(same_event(x, e) for x in day) else None

    def _hosts_of(self, e: dict, day: list[dict]) -> list[dict]:
        """团在自己的行程里写「活动:跨年夜 地点:某某 演出时间:21:15-21:30」：那天在那里、名单里有她们的那一场。自己的专场、生诞，写了开演和票价的，不算。
        新歌预告末尾带一句「2027.01.02|无锡」、没说在哪的：她们自己早就发过这天在那座城市的一场拼盘，说的就是那场。"""
        who = {s["author"] for s in e["sources"]}
        if {s["kind"] for s in e["sources"]} != {"团体"} or len(who) > 1 or e.get("plan") or any(e.get(k) for k in ("start", "open", "prices", "status")) or born(e["title"]) or _ALONE.search(e["title"]):
            return []
        me = norm_name(clean_group(who := who.pop()))
        if me in norm_name(e["title"]) or any(norm_name(n) != me for n in e["lineup"]):
            return []
        if not e.get("venue") and (not e.get("city") or re.search(r"[昼夜晚早午][场部公]|第[二三]场", e["title"])):
            return []
        mine = lambda x: any(s["kind"] == "团体" and s["author"] == who for s in x["sources"])
        return [x for x in day if x.get("id") != e.get("id") and not x.get("plan") and x.get("status") != "cancelled" and x.get("city") == e["city"] and len(bill := [*x["lineup"], *self._drawn(x["id"])]) > 2 and self._me(who, bill, True)
                and (mine(x) if not e.get("venue") else same_spot({"venue": (at := x.get("venue") or x.get("lent") or pics.place(x, self.store))}, e) or at_hall(at, e["venue"]))]  # 场地只写在海报上的，也认得出；一家写「某馆(mini厅) - 某路8号」，一家写「某路8号某馆.Mini厅」

    def _revision(self, post: dict, kind: str, of: str = "") -> tuple[dict, dict] | None:
        """主办另发的「开演时间改为…」「场地变更至…」「某日几点开票」说的是哪一场、改成了什么。名字、日子都对不上，或者对得上几场的，不猜。团体只算自己办的场。of：转发的是自己哪一条公告，说的就是那里面的场次。"""
        if not re.search(rf"{_TO}|{_HALL_WORD}\W*(?:变更|更[改换]|调整)|(?:变更|更[改换]|调整)后|时间(?:有所|发生)?(?:变更|调整|更改|更正|变动)|更正|勘误|提前|推迟|延后|延迟|票价|降价|现场票|当日票|免费|[无無]料|[加补放余]票|追加|重新上架|开票|开售|开抢|发售|售票|上票|上架(?:秀动|大麦|猫眼)", post["text"]) or len(post["text"]) > 900:
            return None
        text, days = norm_name(post["text"]), {d.isoformat() for _, d in find_event_dates(normalize(post["text"]), post["at"].date())} - {post["at"].date().isoformat()}
        mine = [e for e in self.store.events() if e.get("status") != "cancelled" and not e.get("plan") and not hand.added(e) and any(s["author"] == post["author"] and s["url"] != post["url"] for s in e["sources"])
                and (kind == "主催" or self._hers_to_call(e, post["author"])) and (not of or any(s["url"] == of for s in e["sources"]))]
        named = [e for e in mine if _named(e, text)]
        hit = [e for e in named or mine if e["date"] in days] if days else named or of and mine or [e for e in mine if e["date"] == post["at"].date().isoformat() and re.search("今[日天晚]|本场", post["text"])]
        if len(hit) != 1:
            return None
        sale = find_sale_time(normalize(post["text"]), post["at"]) if hit[0] in named or of else None  # 「某某派对 1月3日20:00开票」
        had, short = hit[0]["prices"], hit[0] in named and len(post["text"]) < 200
        told = re.search(r"票价?[^\n]{0,24}(?:[→➜➡]|->|降价|[下上]调|调[整至到为]|改[为成至到]|更[改正]|变更|现价)", post["text"])
        door = {} if told or not short else {p["name"]: p["price"] for p in find_prices(normalize(post["text"])) if p["name"] in ("现场票", "当日票") and p["price"] not in {x["price"] for x in had}}  # 「预售票已售罄,现场票80元」
        fees = {p["name"]: p["price"] for p in find_prices(normalize(post["text"]))} if told else door
        if fees and had and ({*fees} <= {p["name"] for p in had} if told else not {*fees} & {p["name"] for p in had}):  # 「预售票由58元调整为48元」：别的票种照旧
            fees = {"prices": [*({**p, "price": fees.get(p["name"], p["price"])} for p in had), *({"name": n, "price": v} for n, v in door.items())]}
        elif had and short and any(re.search(r"(?:改|更改|调整|变更)(?:为|成)\W{0,3}(?:免费|[无無]料)", x) and not _SIDE.search(x) for x in re.split(r"[\n,，。;；!！]", post["text"])):
            fees = {"prices": [], "tags": ["免费"]}
        else:
            fees = {}
        if short and kind == "主催" and hit[0].get("status") == "soldout" and re.search(r"[加补放余]票|追加[^\n,，。]{0,6}[票张]|重新(?:上架|开[票售])", post["text"]) and not re.search(r"(?:不再?|没有|无|不设|不会)[^\n,，。]{0,4}(?:[加补放余]票|追加)", post["text"]):
            fees["again"] = True  # 卖完以后又放出来一些
        new = {**revised(post["text"], hit[0]["title"], hit[0]["lineup"]), **fees, **({"sale_at": sale} if sale and now().isoformat() < sale < hit[0]["date"] + "T24" else {})}
        return (hit[0], new) if (new := {k: v for k, v in new.items() if v != hit[0].get(k)}) else None

    def _revise(self, e: dict, new: dict, src: dict, silent: bool) -> dict:
        blank = {k: ([] if isinstance(v, list) else None) for k, v in e.items() if k not in ("id", "first_seen", "updated", "sources", "starred")}
        fees, free, again = new.get("prices"), new.get("tags"), new.pop("again", None)
        state, changes, ev = self.store.upsert({**blank, "title": e["title"], "date": e["date"], "city": e.get("city"), **new, "prices": []}, src, e["id"])
        if fees or free:  # 票价改了：票种没多没少，合并的时候看不出来
            was = {x["name"]: x["price"] for x in ev["prices"]}
            say = "、".join(f"{x['name']} {was[x['name']]} → {x['price']}" if x["name"] in was else f"{x['name']} {x['price']}" for x in fees if x["price"] != was.get(x["name"])) or "改为免费入场"
            state, changes = "updated", [*changes, "票价：" + say]
            ev.update(prices=fees, tags=list(dict.fromkeys([*(ev.get("tags") or []), *(free or [])])))
            self.store.patch(e["id"], prices=fees, tags=ev["tags"])
        if again:
            state, changes, ev["status"] = "updated", [*changes, "又有票了"], None
            self.store.patch(e["id"], status=None)
        if state != "same" and (not silent or ev.get("told")):
            self.notify_event(state, changes, ev, src)
        return ev

    def _quoted(self, post: dict) -> str:
        """「霜降之夜 Vol.3因场地原因无法如期举行」：名字没加括号的，照自己发过的场次补上，认得出说的是哪一场。"""
        text = post["text"]
        if re.search(r"取消|中止|停办|无法|不再|延期|延后|推迟|顺延|暂缓|暂停|改[至到为]", text):
            for t in {shown(e["title"]) for e in self.store.events(hidden=True) if any(s["author"] == post["author"] for s in e["sources"])}:
                if len(norm_name(t)) >= 4:
                    text = re.sub(r"(?<![「『《【“\"])" + r"\s*".join(map(re.escape, re.sub(r"\s", "", t))) + r"(?![」』》】”\"]|\s*\d)", lambda m: f"「{m[0]}」", text, flags=re.I)
        return text

    def _invited(self, author: str) -> list[str]:
        """这个号发过的、还没演的场次里请了哪些团；写进演出名的、她自己不算。"""
        return list(dict.fromkeys(n for e in self.store.events(now().date().isoformat()) if len(e["lineup"]) > 1 and any(s["author"] == author for s in e["sources"]) for n in e["lineup"] if norm_name(n) not in norm_name(e["title"]) and norm_name(n) != norm_name(clean_group(author))))

    def _loose_status(self, post: dict, src: dict, kind: str, st: str, silent: bool) -> None:
        """「某某公演因故取消」这类短帖：认得出是哪一场的，记到那一场上；认不出的，原话照推。团体只算自己办的场，自己不去了不算取消。"""
        out = re.search(r"出演\W*取消|取消\W*(?:出演|参演|登场)|(?:无法|不能|不再)(?:参加|出演|参演|登场|出席|到场)|缺席|退出", post["text"])
        rest = re.sub(r"(?:特典|抽奖|预约|签售)[^\n,，。!！]{0,8}(?:一并|一同|同步|同时|也|均|都)[^\n,，。!！]{0,4}取消|凭票[^\n。!！]{0,12}退", "", post["text"])  # 「演出取消，特典会也一并取消，请凭票退款」：说的是整场
        part = out or PARTLY.search(normalize(post["text"])) or re.search(r"照常|(?<!无法)(?<!不能)(?<!未能)(?<!没能)如期|正常(?:进行|举|演)|凭票|代替|特典|抽奖|预约", rest)  # 只是一部分取消，或者说的是别的场：不下结论，原话照推
        mine = [e for e in self.store.events(hidden=True) if any(s["author"] == post["author"] for s in e["sources"])
                and (kind == "主催" or all(s["kind"] != "主催" for s in e["sources"]) and not out)]
        text, days = norm_name(post["text"]), {d.isoformat() for _, d in find_event_dates(normalize(post["text"]), post["at"].date())}
        named = _lit([e for e in mine if _named(e, text)])
        hit = _lit([e for e in named or mine if days & {e["date"], hand.before(e, "date")}]) or named  # 更正.txt 里改了日期的，帖子里写的是原来那天
        off = st == "cancelled" or bool(named) and show_status(said := self._quoted(post)) == "postponed" and bool(re.search(r"延期|改期|推迟|延后|顺延|暂缓|暂停举|改[至到为]|(?:调整|变更)[至到为]", said)) and all(post["at"].isoformat() > (e.get("moved_at") or "") for e in named)  # 只说延期、还没有新日子的；定了新日子以后才读到的旧公告不算
        if off and st == "postponed" and len(named) == 1 and not part and len(to := new_days(post["text"], post["at"].date())) == 1 and not named[0].get("plan") and (kind == "主催" or self._hers_to_call(named[0], post["author"])):  # 「某某派对因场地原因延期至1月24日」：新日子写明了，原来那天没写
            if (day := min(to)) != named[0]["date"]:
                self._move(named[0], day, post, src, silent)
            return
        sold = st == "soldout" and kind == "主催" and bool(named) and len(post["text"]) < 200 and not re.search(r"还有|仍有|余票|[加补]票|追加|候补|少量", post["text"])  # 「某某 Vol.3 门票已全部售罄」
        if (off or sold) and len(hit) == 1 and not part and days <= {hit[0]["date"], hand.before(hit[0], "date"), post["at"].date().isoformat()}:
            if kind == "团体" and not self._hers_to_call(hit[0], post["author"]) and not any(s["author"] == post["author"] and s.get("host") == 2 for s in hit[0]["sources"]) and (me := self._me(post["author"], names := hit[0]["lineup"], strict=True)) and (len(names) > 1 or any(s["author"] != post["author"] and s["kind"] not in ("揭示板", "秀动", "获批") for s in hit[0]["sources"])):
                return self._gone(hit[0], [me], post) if st == "cancelled" else None  # 来演的团说取消，只算她们不来
            blank = {k: ([] if isinstance(v, list) else None) for k, v in hit[0].items() if k not in ("id", "first_seen", "updated", "sources", "starred")}
            state, changes, ev = self.store.upsert({**blank, "title": hit[0]["title"], "date": hit[0]["date"], "status": st}, src, hit[0]["id"])
            if state != "same":
                self.notify_event(state, changes, ev, src)
        elif not silent and not (hit and hit[0].get("hide")) and (kind == "主催" or mine and st == "cancelled"):
            self._notify_loose_status(post, st)

    def _is_board(self, name: str | None) -> bool:
        return bool(name) and any(a["role"] == "揭示板" and a["name"] == name for a in self.cfg["weibo"]["accounts"])

    def _band(self, author: str, text: str = "") -> bool:
        """乐队的账号。认出来一次就记住，它别的帖子没打标签也算。"""
        if is_band_account(author, text):
            self.store.meta(f"band:{norm_name(author)}", "1")
        return bool(self.store.meta(f"band:{norm_name(author)}"))

    def _hers(self, names: list[str]) -> list[str]:
        """阵容里认得的地偶团：乐队办的场，请了她们来就收。"""
        hers = set(self.homes.known.values()) - _SINGERS
        return [n for n in names if self.homes.of(n) in hers and not self.store.meta(f"band:{norm_name(n)}")]

    def _ran(self, title: str) -> bool:
        """办过的系列又办一期：「某某派对 Vol.09」，以前收过 Vol.07。"""
        key = lambda t: norm_name(m[1]) if (m := re.match(r"(.{4,}?)\W*(?:vol|no|第)\W*\d", unicodedata.normalize("NFKC", t), re.I)) else ""
        return bool(k := key(title)) and any(key(e["title"]) == k for e in self.store.view(""))

    def _mixed(self, names: list[str]) -> bool:
        """跟乐队的合演，四个里至少有一个是认得的地偶团。"""
        return 1 < len(names) <= 4 * len(self._hers(names))

    @staticmethod
    def _other(post: dict) -> bool:
        bio = post.get("bio") or ""
        return post.get("uid") in _SINGERS or bool(_SINGS.search(bio)) and not _IDOL.search(f"{post.get('author')} {bio}") or is_other(post.get("author", ""), bio, post["text"], post.get("mentions", ()))

    def _vetted(self) -> set[str]:
        return {a["name"] for a in self._on_list() if a["role"] in ("主催", "团体")}

    def _on_list(self) -> list[dict]:
        """名单上的账号，更正.txt 里屏蔽的也在内：只是不看、不显示，别的场次该怎么认还怎么认。"""
        return [*self.cfg["weibo"]["accounts"], *self.cfg["weibo"].get("off", ())]

    def herald(self, wb: sources.Weibo, posts: list[dict]) -> None:
        """名单以外的团，在自己主页上说的大场（周年、专场、生诞）：读成员资料的时候顺手收进来。"""
        new = [p for p in posts if not p.get("said") and self.role_of(p) == "微博" and now() - p["at"] < dt.timedelta(days=45) and (big_news(p["text"], p["at"].date()) or self._feasts(p["text"], p["at"].date(), p["author"], p.get("uid")) or self._sells(p)) and not self._other(p)]
        if new:
            self._take_posts(wb, new[:4], "herald", lambda _: "团体")

    @staticmethod
    def _sells(p: dict) -> bool:
        """自己卖票的：派对、专场，票价和地点都写明了。自己办的免费公演、公开排练，写明了几点在哪的也算。"""
        return maybe_show(p["text"]) and any(((e["prices"] or "免费" in e["tags"] and len(e["lineup"]) > 2) and e["venue"] or "免费" in e["tags"] and e["venue"] and (e["start"] or e["open"]) and re.search(r"公开排练|公演|路演|专场|one[\s-]?man", e["title"], re.I) or meets(e, p)) and e["date"] >= now().date().isoformat() for e in parse_post(p["text"], p["at"], own=True))  # 商场里的免费拼盘也是自己办的

    def rota(self) -> list[str]:
        """名单以外的团也轮流翻一翻主页：自己办的派对、专场，常常只在那里说。"""
        return [u for two in itertools.zip_longest(*self._rota()) for u in two if u]

    def pressing(self) -> list[str]:
        """这两天就要演、又有三个小时没翻过的团：每次扫描先看几个。出席成员、特典时间多半是演出前一两天才发，跟别的活一起轮，要大半天才轮到一回。"""
        near = self._rota()[0]  # 帮手隔多久翻一次，_rota 里已经挑过
        due = near if self.helping else [u for u in near if (self.store.meta(f"glance:{u}") or "") < (now() - dt.timedelta(minutes=180)).isoformat()]
        return due if self.helping else due[:4 if now().hour in range(8, 24) else 2]

    def _busy(self) -> set[str]:
        """手上有演出的，还有这个月刚办完的：刚办完一场，常常接着官宣下一场。"""
        today = now().date()
        return {s["author"] for e in self.store.events((today - dt.timedelta(days=30)).isoformat()) for s in e["sources"] if e["date"] >= today.isoformat() or s["kind"] in ("主催", "场地")}

    def _today(self, u: str) -> bool:
        """今天就要演的。"""
        return now().date().isoformat() in self.cast.soon.get(u, {}).get("days", ())

    @staticmethod
    def _pace(today: int, near: int, all_: int) -> tuple[float, float, float]:
        """帮手隔几分钟翻一遍主页：今天就演的、两天内演的、其余的。位置、请假、改时间都是当天才说，翻得最勤；演出多的日子排不过来，一起放慢。"""
        a, b, c = 4, 7, 20
        slow = max(1, (today / a + (near - today) / b + (all_ - near) / c) / 70)  # 四台一分钟能看一百来个，留三成给主催、搜索和打开原帖
        return a * slow, b * slow, c * slow

    def _rota(self) -> tuple[list[str], list[str]]:
        """（这两天就要演的，其余的），都是越久没翻的越前。"""
        far = [(now() + dt.timedelta(hours=h)).isoformat() for h in (26, 3.1, 1.1)]  # 以前锁着的主页一放就是三天，昨天没动静的放到今天、今天正好要演：当作没翻过
        at = lambda u: "" if (x := self.store.meta(f"glance:{u}") or "") > far[2 if self._today(u) else bool(self._this_close(u))] else x
        mine = {a.get("uid") for a in self.cfg["weibo"]["accounts"]} | Desk(self.store).weibo
        ours = [u for u in {*self.homes.known.values(), *self.cast.soon} - mine - _SINGERS - hand.BLOCK if u.isdigit()]
        edge = (now() + dt.timedelta(days=2)).date().isoformat()
        close = {u for u in ours if any(d <= edge for d in self.cast.soon.get(u, {}).get("days", ()))}
        today, two, idle = (now() - dt.timedelta(minutes=m) for m in self._pace(sum(map(self._today, close)), len(close), len(ours)))
        due = lambda u: at(u) < ((today if self._today(u) else two) if self.helping else now() - dt.timedelta(minutes=90)).isoformat()
        line = sorted((u for u in ours if due(u) and not self.cast.one_of(u)), key=lambda u: at(u) or f"{int(u not in self.cast.soon)}")  # 一次都没翻过的里面，近期有演出的在前
        near = [u for u in line if u in close]  # 这两天就要演的：特典时间、临时改动都在这时候说，跟别的团一半一半地看
        rest = [u for u in line if u not in close and (not self.helping or at(u) < idle.isoformat())]
        return near, rest

    def glance(self, wb: sources.Weibo, u: str) -> int:
        """翻一个团的主页，锁着的用搜索找。很久没有动静的过一天再来；今天就演的过一小时、这两天要演的过三小时：早上什么都没搜到，下午才发特典在哪。"""
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        mark = lambda **later: self.store.meta(f"glance:{u}", (now() + dt.timedelta(**later)).isoformat())
        mark()
        self._rest(0.4, 1)
        try:
            posts = self._home_posts(wb, u, mark)
            if not any(now() - p["at"] < dt.timedelta(days=21) for p in posts):
                mark(hours=1 if self._today(u) else 3 if self._this_close(u) else 24)
        except Exception as ex:
            return self._unheard(u, ex)
        return self._listen(wb, u, self._reopen(wb, u, posts))

    def _reopen(self, wb: sources.Weibo, u: str, posts: list[dict]) -> list[dict]:
        """主页锁着、只能搜到的：搜索里一直是改之前的那一版（「🏠地址:????」早就填上了）；主页开着的，后来又发了十几条，写着行程的那条就不在第一页了，再改也看不见。
        这两天的行程、特典、出席写在哪条里，隔三小时（帮手隔一小时，今天就演的隔半小时）打开原帖看一眼；往后两星期的，帮手隔六小时看一眼。"""
        t, read = now(), lambda k: json.loads(self.store.meta(f"{k}:{u}") or "{}")
        days, seen, said = read("trip").get("days", {}), read("open"), [read("stand"), read("seat")]
        told = lambda d: [(v.get(d) or {}).get("k") or "" for v in said]  # 特典、出席是听哪条说的；别人帖子里说的不算
        which = lambda d: [x for x in ((days.get(d) or ["", None, ""])[2], *told(d)) if x and (x not in told(d) or f"weibo.com/{u}/" in x)]
        near = [(t.date() + dt.timedelta(days=i)).isoformat() for i in range(15 if self.helping else 3)]
        soon = {x for d in near[:3] for x in which(d)}
        locked, here = (self.store.meta(f"shut:{u}") or "") > t.isoformat(), {p["url"] for p in posts}
        urls = self.tape.asked("original") if self.tape else [x for x in dict.fromkeys(x for d in near for x in which(d)) if locked or x not in here]
        rest = lambda x: dt.timedelta(minutes=180 if not self.helping else 30 if x in which(near[0]) else 60 if x in soon else 360)
        for url in [x for x in urls if self.tape or seen.get(x, "") < (t - rest(x)).isoformat()][:2]:
            self.store.meta(f"open:{u}", json.dumps(seen := {**{k: v for k, v in seen.items() if k in urls}, url: t.isoformat()}))
            self._rest(0.4, 1)
            try:
                p = wb.original(url)
            except Exception as ex:
                log.debug("原帖这回没打开 %s：%r", url, ex)
                continue
            if p and p.get("uid") == u and not p.get("via") and not p.get("said"):
                posts = [{**p, "long": False}, *(q for q in posts if q["url"] != p["url"])]
        return posts

    def _unheard(self, what: str, ex: Exception) -> int:
        ours = isinstance(ex, (LookupError, TypeError, AttributeError))
        log.log(logging.WARNING if ours else logging.INFO, "团体主页下次再翻：%s %s", what, repr(ex), exc_info=ours)
        if not ours:
            self.store.meta("home_rest", (now() + dt.timedelta(hours=1)).isoformat())
        return 0

    def nearby(self) -> list[str]:
        """换着说法搜，最久没搜的先来：一个个翻主页，几百个团要大半天才轮一遍。这两天演出多的时候，再加上演出最多的那几天。"""
        t = now().date()
        days = Counter(d for x in self.cast.soon.values() for d in x.get("days", ()) if t.isoformat() <= d <= (t + dt.timedelta(days=2)).isoformat())
        busy, asked = sum(days.values()) >= 10, json.loads(self.store.meta("near-at") or "{}")
        words = [*NEARBY, *(w.format("{0[1]}.{0[2]}".format([int(x) for x in d.split("-")])) for d, _ in days.most_common(3 if self.helping else 2) for w in NEARDAY if busy)]
        ago = (now() - dt.timedelta(minutes=5 if self.helping and busy else 10)).isoformat()
        due = sorted((w for w in words if asked.get(w, "") < ago), key=lambda w: asked.get(w, ""))
        return due if self.helping else due[:3 if busy and now().hour in range(8, 24) else 1]

    def overhear(self, wb: sources.Weibo, word: str) -> int:
        """按情报里常用的词搜，是认识的团发的就跟翻主页一样听，是名单里的主催发的就跟看主页一样收。"""
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        old = (now() - dt.timedelta(days=1)).isoformat()
        self.store.meta("near-at", json.dumps({**{w: t for w, t in json.loads(self.store.meta("near-at") or "{}").items() if t > old}, word: now().isoformat()}, ensure_ascii=False))
        self._rest(0.4, 1)
        hosts = {a["uid"] for a in self.cfg["weibo"]["accounts"] if a.get("uid") and a["role"] == "主催"} - hand.BLOCK
        teams, new = ({*self.homes.known.values(), *self.cast.soon} | hosts) - _SINGERS - hand.BLOCK, {}
        try:
            for p in self._find(wb, word):
                if p["uid"] in teams and not p.get("said") and self.store.is_new(f"near:{p['id']}"):
                    new.setdefault(p["uid"], []).append(p)
        except Exception as ex:
            return self._unheard(word, ex)
        return sum(self._take_posts(wb, posts, f"uid:{u}", self.role_of) if u in hosts else self._listen(wb, u, posts) for u, posts in new.items())

    def _edition(self, u: str, at: dt.datetime) -> str:
        """这条长帖按哪一版读法听过了。四天内就要演的团，这一周发的帖，听法每改进一次都再听一遍；听的时候还不知道成员的，成员查到以后再听一遍。"""
        edge = (now() + dt.timedelta(days=4)).date().isoformat()
        return f"{PARSER}.{EAR}" + "~" * (u in self.cast.soon and not self.cast.crew(u)) + f".{EAR_AT}" * (now() - at < dt.timedelta(days=7) and any(d <= edge for d in self.cast.soon.get(u, {}).get("days", ())))

    def _listen(self, wb: sources.Weibo, u: str, posts: list[dict]) -> int:
        """一个团自己发的几条帖：长的取全文，出席成员、特典时间、行程都听一遍，自己办的大场收进来。"""
        if self.tape and self.tape.told:
            return 0
        try:
            left = 3  # 读法改进以后长帖要重取一遍，分几回取完
            pin = {*re.findall(r"wb:\d+", self.store.meta(f"top:{u}") or "")}  # 置顶那条常写着往后的行程，写了多久都要读
            for i, p in enumerate(posts):
                fresh = now() - p["at"] < dt.timedelta(days=21) and (maybe_show(p["text"]) or p.get("dated") or u in self.cast.soon and now() - p["at"] < dt.timedelta(days=7))  # 近期要演的团：开头是一片花边、一句招呼，哪天、谁出席写在后面
                key = f"glance:{p['id']}#{self._edition(u, p['at']) if fresh else f'w{WAY}'}"
                if left and p["long"] and (fresh or p["id"].rpartition(":")[0] in pin) and self.store.is_new(key):
                    left -= 1
                    self._rest(0.4, 1)
                    try:
                        got = wb.full_text(p)
                    except Exception as ex:  # 眼下取不到：这一条下回再取，别的几条照听。删掉了的不用再取
                        if getattr(ex, "code", 0) not in (400, 404):
                            self.store.forget(key)
                            self._unheard(u, ex)
                            left = 0
                        continue
                    if got is not p:
                        posts[i] = {**p, **{k: v for k, v in got.items() if k in ("text", "links", "mentions", "raw")}, "long": False}
                    elif self.store.spare(f"glance:{p['id']}:x", 4):  # 没拿到全文：下回再取
                        self.store.forget(key)
        except Exception as ex:
            return self._unheard(u, ex)
        for p in posts:  # 谁出席、几点特典、谁毕业，也常常只在这里说
            self.cast.learn(p)
            self.cast.route(p)
            if not p["long"]:
                self.cast.hear(self.cast.below(wb, p, lambda: self._rest(0.4, 1)) if p.get("talk") else p)
                self._rehoused(p)
                self._at_fair(p)
                self._by_title(p)
                self._heard_off(p)
                self._retimed(p)
                self.cast.roll(wb, p, lambda: self._rest(0.4, 1))
                p.get("via") or p.get("said") or self.cast.sort(p)
        self.herald(wb, posts)
        return len(posts)

    def _home_posts(self, wb: sources.Weibo, u: str, mark) -> list[dict]:
        """这个团自己发的帖。主页要登录才能看的，按团名搜，记住管用的搜法。"""
        def own(posts: list[dict]) -> list[dict]:
            if self.tape and self.tape.told:
                return [p for p in posts if p["uid"] == u and not p.get("said")]
            said, new = [p for p in posts if p.get("said") and p["said"]["uid"] == u], lambda p: now() - p["said"]["at"] < dt.timedelta(days=3)
            self.heed([p for p in said if new(p)])  # 转发原帖补的一句：「最后一首歌可以摄影」「TT 有调整」
            for p in said:
                new(p) or (self._comes(p), self._takes_back(p))
            return [p for p in posts if p["uid"] == u and not p.get("said")]

        fresh = lambda posts: any(now() - p["at"] < dt.timedelta(days=21) for p in posts)
        soon = bool(self._this_close(u))  # 谁出席、几点特典都在这时候发
        apart = 30 if self._today(u) else 60 if soon else 120  # 搜一回隔多少分钟再来
        if self.tape and (words := self.tape.asked("search")):  # 照记录做：帮手搜了哪几个词就用哪几个，两边各自轮到哪个搜法不要紧
            if self.tape.asked("timeline"):
                self.store.meta(f"shut:{u}", (now() + dt.timedelta(days=3)).isoformat())
            mark(minutes=apart)
            got = [(w, _by_day(w, own(wb.search(w)))) for w in words]
            if w := next((w for w, posts in got if fresh(posts) and not _DAY_WORD.search(w)), None):
                self.store.meta(f"word:{u}", w)
            self.store.meta(f"words:{u}", str(int(self.store.meta(f"words:{u}") or 0) + 1))
            return sorted({p["id"]: p for _, posts in got for p in posts}.values(), key=lambda p: p["at"], reverse=True)
        if self.tape and self.tape.asked("timeline") or (self.store.meta(f"shut:{u}") or "") < now().isoformat():
            try:
                return own(wb.timeline(u))
            except sources.Locked:
                self.store.meta(f"shut:{u}", (now() + dt.timedelta(days=3)).isoformat())
                self._rest(0.4, 1)
        mark(minutes=apart)
        name = [*self.cast.soon.get(u, {}).get("names", ()), *sorted((k for k, v in self.homes.known.items() if v == u), key=len, reverse=True)][0]
        tried, best, call = set(), [], name
        for word in ("{} 特典", self.store.meta(f"word:{u}") or "{}", "{}", None, "{} 特典", "{} 出席成员", "{} 行程", "{} 偶像", *_half(name)):  # 每周的演出情报、置顶帖里都有「特典」，比只搜团名多搜到一半
            if word is None and tried:  # 名单里的简称搜不到，用账号的全名；往下也照她们自己的写法搜：阵容上写「甲团100%」，账号叫「甲团百分百」
                self._rest(0.4, 1)
                word = wb.profile(u)["name"]
                call = clean_group(word) or name
            if (word := (word or "").replace("{}", call)) and word not in tried:
                if tried:
                    self._rest(0.4, 1)
                tried.add(word)
                posts = own(wb.search(word))
                if fresh(posts):
                    self.store.meta(f"word:{u}", word)
                    best = posts
                    break
                best = best or posts
        self._rest(0.4, 1)
        if soon and call not in tried:  # 特典写成「物贩」「见面会」的，带着「特典」搜不到：只搜团名，出来的是最新的几条
            tried.add(call)
            best = [*{p["id"]: p for p in [*own(wb.search(call)), *best]}.values()]
            self._rest(0.4, 1)
        return self._other_words(best, u, name, tried, lambda w: _by_day(w, own(wb.search(w))))

    def _other_words(self, posts: list[dict], u: str, name: str, tried: set[str], find) -> list[dict]:
        """同一个搜法每回搜到的都是那几条：每回再换一个说法。先找说过日子、正式公告还没见到的那一场。"""
        t = now().date()
        due = [f"{name} {int(e['date'][:4])}.{int(e['date'][5:7])}.{int(e['date'][8:])}" for e in self.store.events() if e.get("plan") and e["date"] <= (t + dt.timedelta(days=60)).isoformat()
               and any(f"/{u}/" in (s["url"] or "") for s in e["sources"])]
        words = [*dict.fromkeys(due), *_half(name), name, *(f"{name} {w}" for w in ("演出", "行程", "解禁", "出席成员", "远征")), name, *(f"{name} {w}" for w in ("电切", "时间表", "无料", "门票", "Live行程"))]  # 只搜团名的，新帖最多，一轮搜两次
        days = [f"{name} {w}" for w in self._days_ahead(u)]  # 隔一回按日子搜：「甲团 12.31」。只写了日子和场地的置顶帖，别的说法都搜不到
        words = [w for i, x in enumerate(words) for w in (x, *days[i % len(days):][:1])] if days else words
        if close := self._this_close(u):  # 这两天就要演的，三回里有两回搜这几个：情报多半这么写
            close = [f"{name} {w}" for w in ("演出", *close, "出席成员")]
            words = [w for i, x in enumerate(words) for w in (close[2 * i % len(close)], close[(2 * i + 1) % len(close)], x)]
        turn = int(self.store.meta(f"words:{u}") or 0)
        turn = next((turn + i for i in range(len(words)) if words[(turn + i) % len(words)] not in tried), turn) % len(words)
        self.store.meta(f"words:{u}", str(turn + 1))
        more = find(words[turn])
        return sorted({p["id"]: p for p in [*more, *posts]}.values(), key=lambda p: p["at"], reverse=True)

    def _this_close(self, u: str) -> list[str]:
        """今明后三天里这个团要演的日子，写成「12.31」。"""
        t = now().date()
        return [f"{d.month}.{d.day}" for x in sorted(self.cast.soon.get(u, {}).get("days", ())) if t <= (d := dt.date.fromisoformat(x)) <= t + dt.timedelta(days=2)]

    def _days_ahead(self, u: str) -> list[str]:
        """往后一周里这个团要演的日子、周末和跨年，最近的三天，写成「12.31」。"""
        t = now().date() + dt.timedelta(days=now().hour > 20)
        days = {d for n in range(8) if (d := t + dt.timedelta(days=n)).weekday() > 4 or (d.month, d.day) in ((12, 31), (1, 1), (5, 1), (10, 1))}
        days |= {d for x in self.cast.soon.get(u, {}).get("days", ()) if t <= (d := dt.date.fromisoformat(x)) < t + dt.timedelta(days=8)}
        return [f"{d.month}.{d.day}" for d in sorted(days)[:3]]

    def _discover(self, post: dict, kind: str, trusted: bool, titles: list[str]) -> None:
        """发了场次的账号就是潜在主催。揭示板收录过的、简介写明是主办方的直接加入名单，其余放进候选。"""
        if kind == "团体" or is_fair(post["author"]):  # 漫展的号什么都发，不用守着；请了地偶的那条，搜索和来演的团会带到
            return
        accounts = self.cfg["weibo"]["accounts"]
        known = {norm_name(a["name"]) for a in accounts}
        author = post["author"]
        if author and kind != "手动" and not hand.blocked(author, post.get("url")) and not is_overground(author) and norm_name(author) not in known and post.get("uid", "") not in {a.get("uid") or "?" for a in accounts}:
            is_group = norm_name(clean_group(author)) in self.store.groups()
            key = norm_name(clean_group(author))
            named = len(key) >= 3 and any(key in norm_name(t) for t in titles)  # 「TiARA FES」是 TiARA_Official 办的
            trusted = trusted or named or is_organizer_bio(post.get("bio", ""))
            if trusted and post.get("uid") and self.cfg["weibo"]["auto_follow"] and len(accounts) < MAX_ACCOUNTS:
                accounts.append({"name": author, "uid": post["uid"], "role": "团体" if is_group else "主催", "auto": True})
                self.save_config()
            elif not is_group:
                self.store.suggest(author, post.get("uid") or None)

    def ingest_roundup(self, lines: list[dict], post: dict, silent: bool, wb: sources.Weibo | None = None) -> int:
        """揭示板总表。首次整张入库；之后每次编辑只推新增的行，并先取原帖把阵容票价补齐再推。"""
        src = {"kind": "揭示板", "author": post["author"], "url": post["url"], "at": post["at"].isoformat(),
               "delay": max(0, int((now() - post["at"]).total_seconds()))}
        n, bid = 0, lambda u: sources.Weibo.bid((u or "").split("?")[0].rstrip("/").split("/")[-1])  # 总表的链接里写的是一长串数字
        lines = [{**e, "date": self.store.day_of(e)} for e in lines]
        links, named = Counter((e["date"], bid(e["detail_url"])) for e in lines), {(e["date"], norm_name(e["title"])) for e in lines}
        for e in lines:
            if e["date"] < now().date().isoformat() or is_overground(e["title"]) or is_goods(e["title"]) or is_other(title=e["title"]):
                continue
            if is_band(e["title"]):  # 总表只写了名字：先去看原帖，请了地偶的才收
                self.lead([e["detail_url"]] if e["detail_url"] else [])
                continue
            key = bid(e["detail_url"])  # 这一行链接的原帖早就收过，就是那一场，名字写得不一样也不算新的
            twin = [x["id"] for x in sorted(self.store.events(e["date"]), key=lambda x: not same_event(x, e)) if key and links[e["date"], key] == 1 and x["date"] == e["date"]
                    and (x.get("city") == e["city"] or not x.get("city") or not e["city"]) and any(bid(s["url"]) == key for s in x["sources"])]
            moved = _lit([x for x in self.store.events(hidden=True) if key and x["date"] != e["date"] and bid(x.get("detail_url")) == key and norm_name(hand.before(x, "title")) == norm_name(e["title"])
                          and all(s["url"] == post["url"] for s in x["sources"]) and (x["date"], norm_name(e["title"])) not in named])
            if len(moved) == 1 and not twin:  # 总表把日期改对了，还是那一场
                self.store.redate(moved[0]["id"], e["date"])
                if not moved[0].get("hide") and (not silent or moved[0].get("told")):
                    self.notify_event("updated", [f"日期：{moved[0]['date']} → {e['date']}"], self._now(moved[0]), src)
                continue
            state, _, ev = self.store.upsert(e, src, twin[0] if twin else None)  # 一条原帖写了几个场馆的，对上最像的那场
            if state != "new":
                continue
            n += 1
            if not silent:
                if wb and n <= 5:
                    try:
                        self.fill_detail(wb, ev)
                    except Exception as ex:  # 补不到详情也要先把新场次推出去
                        log.warning("未取到原帖，先推送总表信息：%s", ex)
                    self.dedupe()  # 总表里只写了「偶像之夜」，看了原帖才知道早就收过
                    ev = next((x for x in self.store.events() if x["id"] == ev["id"]), None)
                    if not ev:  # 总表日期写错，已经并进正确的那场，或者其实已经演完了
                        continue
                self.notify_event("new", [], ev, src)
        return n

    def fill_detail(self, wb: sources.Weibo, ev: dict) -> int:
        """顺着总表里的链接取主催原帖，补上时间、场地、票价、阵容。"""
        self.store.patch(ev["id"], detailed=True)  # 先标记，原帖被删也不会反复去取
        self._rest(1, 2.5)
        try:
            p = wb.original(ev["detail_url"])
        except Exception as ex:
            if getattr(ex, "code", 0) not in (400, 404) and "不是数据" not in str(ex) and self.store.spare(f"detail:{ev['detail_url']}", 6):  # 没读到，不是被删了：下次再读
                self.store.patch(ev["id"], detailed=False)
            raise
        return len(self.ingest_post(p, self.role_of(p), silent=True, into=ev["id"])) if p else 0

    def _notify_loose_status(self, post: dict, status: str) -> None:
        """「公演延期」这类没写日期的短帖：解析不出场次，但不能漏。"""
        label = {"cancelled": "取消", "postponed": "延期/变更", "soldout": "售罄"}[status]
        self.push(f"主催动态 · {label}", f"{post['author']}：{post['text'][:120]}", post["url"], urgent=True)

    def ingest_approval(self, doc: dict, url: str, src_name: str, city: str, silent: bool) -> list[dict]:
        organizers = {a["name"] for a in self._on_list() if a["role"] == "主催"}
        organizers |= set(self.cfg["approvals"]["organizer_companies"])
        text = " ".join(str(doc.get(k) or "") for k in ("title", "organizer", "venue"))
        score, why = idol_score(text, doc["performers"], self.store.groups(), organizers)
        out = []
        for d in doc["dates"]:
            if d < now().date().isoformat():
                continue
            e = {"title": doc["title"], "day": None, "date": d, "open": None, "start": None,
                 "city": doc.get("city") or city or None, "venue": doc.get("venue"), "prices": [],
                 "lineup": [], "tags": [], "sale_at": None, "ticket_url": None, "ticket_hint": None, "status": None,
                 "approval": {"doc_no": doc.get("doc_no"), "organizer": doc.get("organizer"), "url": url, "from": src_name}}
            if (score < 2 or not is_hers(text, doc["performers"], self.store.groups(), organizers)) and not self._matches_known(e):
                continue
            src = {"kind": "获批", "author": src_name, "url": url, "at": now().isoformat(), "delay": 0, "why": why}
            state, changes, ev = self.store.upsert(e, src)
            out.append(ev)
            if not silent and state != "same":
                self.notify_event(state, changes, ev, src)
        return out

    def _matches_known(self, e: dict) -> bool:
        return any(same_event(x, e) for x in self.store.events(e["date"]) if x["date"] == e["date"])

    def ingest_showstart(self, item: dict, silent: bool, into: int | None = None) -> dict | None:
        e = {"title": item["title"], "day": None, "date": item["date"], "open": None, "start": item["start"],
             "city": item["city"], "venue": clean_venue(item["venue"]), "status": None, "sale_at": None,
             "prices": [{"name": "起售价", "price": item["price"]}] if item["price"] is not None else [],
             "lineup": item["lineup"], "tags": [], "ticket_url": item["url"], "ticket_hint": None, "on_sale": True}
        if item["date"] < now().date().isoformat() or not into and not self._is_idol(item) and not self._matches_known(e):
            return None
        src = {"kind": "秀动", "author": "秀动", "url": item["url"], "at": now().isoformat(), "delay": 0}
        state, changes, ev = self.store.upsert(e, src, into)
        if not silent and state != "same":
            self.notify_event(state, changes, ev, src)
        return ev

    def _is_idol(self, item: dict) -> bool:
        groups = self.store.groups()
        return not is_goods(item["title"]) and not is_other(names=item["lineup"], title=f"{item['title']} {item['venue']}") and not is_overground(item["title"]) and (self._mixed(item["lineup"]) or idol_score(item["title"], item["lineup"], groups, set())[0] >= 2
            and is_hers(item["title"], item["lineup"], groups, self._vetted()))

    def take_listings(self, items: list[dict], seeded: bool) -> list[tuple[dict, str]]:
        """秀动上架的演出跟已知场次对一遍：对上的配上购票页和编号，没见过的地偶场收进来。返回新配上或新收的。"""
        linked: dict[str, list[dict]] = {}
        for e in self.store.events(hidden=True):  # 更正.txt 里删掉的也在内，改了期也还藏着
            for sid in {m for s in [{"url": e.get("ticket_url")}, *e["sources"]] if (m := sources.showstart_id({"sources": [s]}))}:
                linked.setdefault(sid, []).append({**e, "alone": {s["kind"] for s in e["sources"]} == {"秀动"} and len(e["sources"]) == 1})
        out = []
        for i in items:
            i = {**i, "date": self.store.day_of(i)}
            have = _lit(linked.get(i["id"][3:], []))
            if have and have[0].get("hide") and self._matches_known(i):  # 重复的两条删掉了这一条：购票页给留着的那条
                have = []
            e = next((x for x in have if x["date"] == i["date"]), None)
            if have and not e:
                if len(have) == 1 and have[0]["alone"]:  # 资料只来自秀动这一页的，它改期就跟着改
                    e = have[0]
                    self.store.redate(e["id"], i["date"])
                    if not e.get("hide"):
                        self.notify_event("updated", [f"日期：{e['date']} → {i['date']}"], self._now(e), {"kind": "秀动", "url": i["url"]})
                continue
            if e and e.get("hide"):
                continue
            if e and i["price"] is not None and [(p["name"], p["price"] != i["price"]) for p in e["prices"]] == [("起售价", True)]:
                self.store.patch(e["id"], prices=[{"name": "起售价", "price": i["price"]}])
            if e and e.get("on_sale") and not (e["alone"] and (e.get("start"), e.get("venue")) != (i["start"], clean_venue(i["venue"]))):
                continue
            known = bool(e) or self._matches_known(i)
            if not known and not (self._is_idol(i) and self.store.is_new("in:" + i["id"])):  # 阵容后来才补上的也认得出；一个编号只收一次
                continue
            if ev := self.ingest_showstart(i, silent=not (known or seeded), into=e and e["id"]):
                out.append((ev, i["url"]))
        return out

    # ------------------------------------------------------------ 推送

    def wants(self, ev: dict) -> tuple[bool, bool]:
        """(要不要推, 是不是重点)。没设城市就全推；关注的团体不受城市限制。"""
        p = self.cfg["push"]
        fav, hit = {norm_name(clean_group(g)) for g in p["groups"]}, bool(ev.get("starred"))
        if fav and not hit:  # 阵容里有她们，或者是她们自己发的；同一个团换了写法的，看是不是同一个主页
            who = [*ev["lineup"], *(s["author"] for s in ev["sources"] if s["kind"] == "团体")]
            home = {u for g in p["groups"] if (u := self.homes.of(g))}
            hit = any(norm_name(clean_group(n)) in fav or home and self.homes.of(n) in home for n in who)
        return hit or not p["cities"] or not ev.get("city") or ev["city"] in p["cities"], hit

    def notify_event(self, state: str, changes: list[str], ev: dict, src: dict) -> None:
        changes = self._was(state, changes, ev)
        if state == "updated" and not changes:
            return
        ok, urgent = self.wants(ev)
        if ok:
            self.push(*self.message(state, changes, ev, src), urgent=urgent)

    def towns(self, ev: dict) -> list[str]:
        """帖子没写城市的：同一家场地别的场次写过就照它，再按主催常驻的城市；团体自己的专场，按她们平时在哪演：演过四场以上，八成在同一个城市。"""
        if len(v := hall(ev.get("venue") or "")) > 3 and len(there := {e["city"] for e in self.store.events("") if e.get("city") and not e.get("base") and hall(e.get("venue") or "") == v}) == 1:
            return list(there)
        at = list(dict.fromkeys([*self._crowd(ev), *(c for s in ev["sources"] if (c := self.home.get(norm_name(s["author"]))))]))
        mine = {norm_name(clean_group(s["author"])) for s in ev["sources"] if s["kind"] == "团体"}
        if at or not mine or len(ev["lineup"]) > 2:
            return at
        same = {e["city"] for e in self.store.events(ev["date"]) if e["date"] == ev["date"] and e["id"] != ev.get("id") and e.get("city") and not e.get("base") and any(norm_name(clean_group(n)) in mine for n in e["lineup"])}
        if len(same) == 1:  # 「某某跨年off会」「地点购票后通知」：她们当天在那座城市还有一场
            return list(same)
        seen = Counter(e["city"] for e in self.store.events("") if e.get("city") and not e.get("base") and any(norm_name(clean_group(n)) in mine for n in [*e["lineup"], *(s["author"] for s in e["sources"] if s["kind"] == "团体")]))
        often = [c for c, n in seen.most_common(1) if n >= 4 and n >= 0.8 * sum(seen.values())]
        went = Counter(v[0] for u in self._selves(ev) for v in (json.loads(self.store.meta(f"trip:{u}") or "{}").get("days") or {}).values() if v[0])
        if not often and len(went) == 1 and sum(went.values()) >= 5:  # 往年出远门多，现在公布的行程五天以上都在同一座城市
            often = [*went]
        base = [c for c in dict.fromkeys(self.store.meta(f"base:{u}") for u in self._selves(ev)) if c and c[0] != "-"][:1]
        return often or [c for c in base if seen[c] >= 0.8 * sum(seen.values())]  # 到处跑的团，简介里的城市说明不了什么

    def _selves(self, ev: dict) -> list[str]:
        """哪几个团自己发的这一场。"""
        return list(dict.fromkeys(m[1] for s in ev["sources"] if s["kind"] == "团体" and (m := re.match(r"https://weibo\.com/(\d+)/", s["url"] or ""))))

    def baseless(self) -> list[str]:
        """自己发的场次没写城市、平时在哪演也看不出来的团：看一次官号的简介，简介没写的看自我介绍的帖子。"""
        day = now().date().isoformat()
        return list(dict.fromkeys(u for e in self.store.events() if e["date"] >= day and not e.get("city") and len(e["lineup"]) < 3 and not self.towns(e) for u in self._selves(e) if (self.store.meta(f"base:{u}") or "-") == "-"))

    def find_base(self, wb: sources.Weibo, u: str) -> int:
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        self._rest(0.4, 1)
        try:
            who = wb.profile(u)
            if who.get("name") or not self.store.spare(f"base:{u}:x", 4):  # 什么都没给的，过后再问几次
                here = based(who.get("bio"))
                if not here and who.get("name"):
                    self._rest(0.4, 1)
                    try:
                        posts = wb.timeline(u)
                    except sources.Locked:
                        posts = wb.search(who["name"])
                    said = {based(l) for p in posts if p["uid"] == u and not p.get("said") for l in p["text"].splitlines() if re.search("我们是|这里是|常驻|坐标|根据地", l)} - {None}  # 「我们是广州新派偶像『某某』」
                    here = said.pop() if len(said) == 1 else None
                self.store.meta(f"base:{u}", here or "--")
        except Exception as ex:
            log.info("简介下次再看：%s %s", u, repr(ex))
            if not isinstance(ex, (LookupError, TypeError, AttributeError)):
                self.store.meta("home_rest", (now() + dt.timedelta(hours=1)).isoformat())
        return 0

    def gateless(self) -> dict[str, str]:
        """名单以外的主办（漫展、场地），正式公告里没写在哪买票：别的帖子里多半写了。{uid: 账号名}"""
        t, mine = now().date(), {a.get("uid") for a in self.cfg["weibo"]["accounts"]}
        out = {}
        for e in self.store.events():
            if t.isoformat() <= e["date"] <= (t + dt.timedelta(days=45)).isoformat() and not (e.get("ticket_url") or e.get("plan") or "免费" in (e.get("tags") or []) or sources.showstart_id(e)):
                for s in e["sources"]:
                    if s["kind"] in ("主催", "场地") and (m := re.match(r"https://weibo\.com/(\d+)/", s["url"] or "")) and m[1] not in mine and (self.store.meta(f"gate:{m[1]}") or "") < now().isoformat():
                        out.setdefault(m[1], s["author"])
        return out

    def find_gate(self, wb: sources.Weibo, u: str, name: str) -> int:
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        self.store.meta(f"gate:{u}", (now() + dt.timedelta(days=2)).isoformat())
        met, where = set(), {}
        for word in ("购票平台", "会员购", "门票"):
            self._rest(0.4, 1)
            for p in sorted((p for p in wb.search(f"{name} {word}") if p["uid"] == u and p["id"] not in met and now() - p["at"] < dt.timedelta(days=60)), key=lambda p: p["at"], reverse=True):
                met.add(p["id"])
                if p.get("long"):
                    self._rest(0.4, 1)
                    p = {**p, **wb.full_text(p)}
                days, text = {d.isoformat() for _, d in find_event_dates(normalize(p["text"]), p["at"].date())}, norm_name(p["text"])
                rows = [e for e in self.store.events() if e["date"] in days and any(f"/{u}/" in (s["url"] or "") for s in e["sources"]) and ((e.get("city") or "?") in p["text"] or norm_name(e["title"]) in text)]
                if rows and (links := {x: "" for x in ticket_links(p["text"], p.get("links")) if shop_url(x)}):
                    self._sell(rows, links, {"kind": "主催", "url": p["url"]}, set())
                    return 1
                where |= {e["id"]: shop for e in rows if (shop := find_shop(p["text"]))}
        for i, shop in where.items():  # 只写了在哪个平台卖
            self.store.patch(i, shop=shop)
        return 0

    def _crowd(self, ev: dict) -> list[str]:
        """来的团平时大多在哪个城市演：三个以上的团说得清、八成是同一个城市，才算。主催去外地办的也看得出来。"""
        names = {norm_name(clean_group(n)) for n in ev["lineup"] or json.loads(self.store.meta(f"bill:{ev.get('id')}") or "[]")}
        if len(names) < 3:
            return []
        seen: dict[str, Counter] = {}
        for e in self.store.events(""):
            for n in names & {norm_name(clean_group(n)) for n in e["lineup"]} if e.get("city") else ():
                seen.setdefault(n, Counter())[e["city"]] += 1
        votes = Counter(c for x in seen.values() for c, n in x.most_common(1) if n >= 2 and n >= 0.7 * sum(x.values()))
        return [c for c, n in votes.most_common(1) if n >= 3 and n >= 0.8 * sum(votes.values())]

    def _was(self, state: str, changes: list[str], ev: dict) -> list[str]:
        """改之前是什么，记在这一场里，网页上划掉给人看。返回要说的变化：日期手写改过的，网页上不跟着原帖变，就不说。"""
        if any(c.startswith("日期：") for c in changes) and "date" in hand.fixed(self._now(ev)):
            changes = [c for c in changes if not c.startswith("日期：")]
        keys = {**{v: k for k, v in WATCHED.items()}, "日期": "date"}
        if state == "updated" and (was := {keys[m[1]]: m[2] for c in changes if (m := re.match(r"(.+?)：(.+) → ", c)) and m[1] in keys}):
            with self.store.lock:
                had = next((e for e in self.store.events("") if e["id"] == ev["id"]), {}).get("old") or {}
                self.store.patch(ev["id"], old={**had, **was})
        return changes

    def ticket_link(self, ev: dict) -> str | None:
        sid = sources.showstart_id(ev)
        return self.app_link(sid) or sources.ticket_link(ev)

    def app_link(self, sid: str | None) -> str | None:
        """直接进秀动 App 那一场的链接。一天半没确认过的不用，免得点开只到首页。"""
        at = sid and self.store.meta(f"app-at:{sid}")
        return self.store.meta(f"app:{sid}") if at and now() - dt.datetime.fromisoformat(at) < dt.timedelta(hours=36) else None

    def message(self, state: str, changes: list[str], ev: dict, src: dict, days: list[dict] = ()) -> tuple[str, str, str, str]:
        """一场演出的推送：标题、正文、点开去哪、长按复制什么（秀动编号）。days：连演几天、说的是同一件事，合成一条。"""
        was, ev, days = ev, hand.bare({**ev, "title": shown(ev["title"])}), sorted(map(hand.bare, days), key=lambda e: e["date"])
        days = days or [ev]
        if any(s.get("url") == src["url"] and hand.blocked(s["author"], s["url"]) for s in was.get("sources") or ()):  # 点开别去屏蔽了的那一家
            src = {**src, "url": ev["sources"][0]["url"]}
        changes = sorted(changes, key=lambda c: not c.startswith("状态"))  # 取消、延期写在最前面
        on = lambda e: "{0.month}.{0.day}".format(dt.date.fromisoformat(e["date"]))
        head = "已获批" if state == "new" and src["kind"] == "获批" else "新场次" if state == "new" else changes[0].split("：")[0]
        city = ev.get("city") or next(iter(self.towns(ev)), None)
        title = f"{head}｜{' '.join(x for x in ('、'.join(dict.fromkeys(map(on, days))), city, ev['title'], ev.get('day') if len(days) < 2 else None) if x)}"
        bits = []
        if state == "updated":
            bits.append("；".join(c for c in changes if c != head))  # 标题里已经写了的不重复
        clock = [" / ".join(x for x in (e.get("open") and e["open"] + " 入场", e.get("start") and e["start"] + " 开演") if x) for e in days]
        times = clock[0] if len(set(clock)) < 2 else "\n".join(f"{on(e)} {c}" for e, c in zip(days, clock) if c)
        names = list(dict.fromkeys(n for e in days for n in playing(e)))
        free = ["免费入场"] if "免费" in (ev.get("tags") or []) else []
        bits += [times, ev.get("venue") or "", " ".join(free + [f"{p['name']}{p['price']}日元" if p.get("cur") == "日元" else f"{p['name']} {p['cur']}{p['price']}" if p.get("cur") else f"{p['name']}{p['price']}" for p in ev["prices"][:4]])]
        if state == "new" and not times and not ev.get("venue"):
            bits.append("时间、地点待公布")
        if names:
            bits.append("、".join(names[:4]) + (f" 等 {len(names)} 组" if len(names) > 4 else ""))
        sale_at, kinds = next_sale(ev)
        if sale_at and state == "new":
            bits.append(" ".join(("、".join(kinds) + "开票", sale_at[5:].replace("T", " "))))
        if src["kind"] == "获批":
            bits.append("批文已公示，等待主催官宣")
        sid = sources.showstart_id(ev)
        if sid:
            bits.append(f"秀动编号 {sid}，长按可复制")
        post = state == "updated" and all(c.startswith(("时间表", "阵容变更")) for c in changes)  # 说的是时间表、谁不来了，点开就看那条微博
        return title, "\n".join(b for b in bits if b), src["url"] if post else self.ticket_link(ev) or src["url"], sid or ""

    def push(self, title: str, body: str, url: str = "", copy: str = "", urgent: bool = False, extra: dict | None = None) -> list[str]:
        p, errors = self.cfg["push"], []
        jobs = []
        url = re.sub(r"^https?://(?:www\.)?weibo\.com/\d+/(\w+)$", r"https://m.weibo.cn/status/\1", url)  # 手机上点开直接进微博 App 的那一条
        if p["bark_key"]:
            jobs.append((p["bark_server"].rstrip("/") + "/push", {
                "device_key": p["bark_key"], "title": title, "body": body, "url": url, "group": "地偶雷达",
                "level": "active", **({"copy": copy} if copy else {}), **(extra or {})}))
        if p["ntfy_url"]:
            base, _, topic = p["ntfy_url"].rstrip("/").rpartition("/")
            jobs.append((base, {"topic": topic, "title": title, "message": body, "click": url, "priority": 5 if urgent else 3}))
        for u, payload in jobs:
            try:
                req = urllib.request.Request(u, json.dumps(payload).encode(), {"Content-Type": "application/json; charset=utf-8"})
                try:
                    urllib.request.urlopen(req, timeout=10).close()
                except OSError as ex:  # 网络抖一下就再发一次；编号相同，手机上还是一条
                    if "id" not in payload or getattr(ex, "code", 500) < 500:
                        raise
                    time.sleep(2)
                    urllib.request.urlopen(req, timeout=10).close()
            except Exception as ex:  # 推送失败不能拖垮抓取
                why = ""
                if isinstance(ex, urllib.error.HTTPError):  # 服务器会说明原因，例如钥匙不对
                    with contextlib.suppress(Exception):
                        why = "，" + ex.read(300).decode("utf-8", "replace")
                errors.append(f"{type(ex).__name__}: {ex}{why}".replace(p["bark_key"] or "\0", "***"))
                log.warning("推送失败 %s", errors[-1])
        if not jobs:
            errors.append("尚未设置推送")
        return errors

    @staticmethod
    def wavers(e: dict) -> str:
        """公布过延期、变更的，开票照不照旧说不准。"""
        return "演出已公布延期或变更，开票安排请以主办公告为准" if e.get("status") == "postponed" else ""

    def remind_sales(self, lead: int = 600) -> None:
        """开票前 lead 秒内提醒，每场一次。"""
        t, said = now(), set()
        for ev in self.store.events():
            ev["sale_at"], kinds = next_sale(ev)
            if not ev["sale_at"] or ev.get("status") == "cancelled":
                continue
            left = (dt.datetime.fromisoformat(ev["sale_at"]) - t).total_seconds()
            if 0 < left <= lead and self.store.is_new(f"remind:{ev['id']}:{ev['sale_at']}") and self.wants(ev)[0]:  # 存档是公开的，不推的也记一笔
                sid = sources.showstart_id(ev)
                if (key := (norm_name(ev["title"]), ev["sale_at"], sid)) in said:  # 两天的演出一起开票，提醒一次
                    continue
                said.add(key)
                if self.push(f"{max(1, round(left / 60))} 分钟后开票｜{shown(ev['title'])}",
                             "\n".join(x for x in (kinds and "、".join(kinds) + " " + ev["sale_at"][11:16] + " 开票", self.wavers(ev), ev.get("ticket_hint") or ("点按直达购票页" if self.ticket_link(ev) else f"购票平台：{ev['shop']}" if ev.get("shop") else "点按查看微博原文"), sid and f"秀动编号 {sid}，长按可复制") if x),
                             self.ticket_link(ev) or ev["sources"][0]["url"], sid or "", urgent=True, extra={"id": hashlib.sha256(f"开票{key}".encode()).hexdigest()[:16]}):
                    self.store.forget(f"remind:{ev['id']}:{ev['sale_at']}")  # 没发出去，下次再提醒

    # ------------------------------------------------------------ 轮询

    def _mark(self, name: str, ok: bool, msg: str = "", n: int = 0) -> None:
        h = self.health.setdefault(name, {"fails": 0, "last_ok": None})
        h.update(ok=ok, msg=msg, at=now().isoformat())
        if ok:
            h.update(fails=0, last_ok=None if name in OWN else now().isoformat(), n=n)
            self._warned.discard(name)
        else:
            h["fails"] += 1
            if h["fails"] >= 5 and name not in self._warned and self._warn(name, h):
                self._warned.add(name)

    def _warn(self, name: str, h: dict) -> bool:
        """发出去了才算说过，没发成的下次再说。"""
        title, what = (f"{name}出错了", "出错") if name in OWN else (f"信息源异常：{name}", "获取失败")
        return not self.push(title, f"连续 {h['fails']} 次{what}：{h['msg']}", urgent=True)

    strict = False  # 测试时打开：错了就停下来

    def soft(self, what: str, fn, *a, back=None):
        """一步出错不连累后面的：记下来，跳过它接着做。连着好几次运行都错的，才说。"""
        began = time.perf_counter()
        try:
            return fn(*a)
        except Exception as ex:
            if self.strict:
                raise
            at = traceback.extract_tb(ex.__traceback__)[-1]
            self.slips[f"扫描·{what}"] = f"{type(ex).__name__}（{Path(at.filename).name} 第 {at.lineno} 行）"  # 存档是公开的，只写错在哪里
            log.warning("%s 出错，先跳过：%s", what, self.slips[f"扫描·{what}"])
            log.debug(traceback.format_exc())
            return back
        finally:
            self.spent[what] += time.perf_counter() - began

    def _guard(self, name: str, fn) -> float:
        """跑一次采集，返回失败后需要额外等多久（指数退避，最多 30 分钟）。"""
        try:
            self._mark(name, True, n=fn() or 0)
            return 0
        except Exception as ex:
            self._mark(name, False, str(ex) or type(ex).__name__)
            log.warning("%s 失败：%s", name, ex)
            log.debug(traceback.format_exc())
            return min(1800, 60 * 2 ** (self.health[name]["fails"] - 1))

    def _take_posts(self, wb: sources.Weibo, posts: list[dict], channel: str, kind_of) -> int:
        """首次看到某个频道时只建档不推送，否则一启动就会被旧帖刷屏。"""
        if self.tape and self.tape.told:
            return 0
        seeded, since = self.store.meta(f"seeded:{channel}"), self.store.meta("rules_at") or ""
        n = again = 0
        limited = False
        self.soft("旧帖的图", self.keep_pics, posts)
        self.heed(posts)
        teams = {*self.homes.known.values(), *self.cast.soon}
        left, heard = 3 * channel.startswith("uid:"), lambda p: f"glance:{p['id']}#{self._edition(p['uid'], p['at'])}"
        for i, p in enumerate(posts):
            if left and p["long"] and p["uid"] in self.cast.soon and self.store.met(p["id"]) and now() - p["at"] < dt.timedelta(days=21 if maybe_show(p["text"]) else 7) and self.store.is_new(heard(p)):  # 早就看过的长帖，读法改进以后再取一遍全文听
                left -= 1
                self._rest(0.4, 1)
                try:
                    if (got := wb.full_text(p)) is not p:
                        self.soft("听长帖", self.cast.hear, {**p, **{k: v for k, v in got.items() if k in ("text", "links", "mentions", "raw")}, "long": False})
                except Exception as ex:  # 眼下取不到，下回再取；删掉了的不用再取
                    left = 0
                    if getattr(ex, "code", 0) not in (400, 404):
                        self.store.forget(heard(p))
                        log.info("长帖下回再听 %s：%s", p["url"], ex)
            self.soft("认主页", self.homes.learn, p)
            self.soft("认成员", self.cast.learn, p)
            if p["uid"] in teams:  # 主页锁着、只能搜到的，早就看过的那条也要记下行程
                self.soft("记行程", self.cast.route, p)
                if p["uid"] in self.cast.soon and not p["long"] and self.store.met(p["id"]):  # 新的一条下面会听；早就看过的，听法改进以后也要再听
                    self.soft("听帖", self.cast.hear, p)
        self.soft("记名字", self.meet, posts)
        for p in reversed(posts):
            if p.get("made") and p["at"] - p["made"] > dt.timedelta(days=1) and not self.store.met(p["id"]):
                p = {**p, "born": p["made"]}  # 早就发了、最近才改过的，头一次看到也不算新消息
            cut, old = False, not self.store.is_new(p["id"])
            if old:
                plans = re.search(r"(?:日程|活动|演出)(?:预告|安排|一览)", p["text"])  # 一条里写了好多场的，不用排队
                if again >= 8 or p["long"] and self.relook <= 0 and not plans or not self.store.again(p["id"], since) or not self._missed(p):  # 一次最多重看八条，免得耽误新帖
                    continue
                again += 1
                self.relook -= bool(p["long"])  # 长文要另外去取，一轮只重取几条
            n += not old
            quiet = old or not seeded or now() - p["at"] > dt.timedelta(hours=12)
            if p["long"]:
                try:
                    if limited:
                        raise sources.Blocked("触发限流，下次再取")
                    self._rest(1, 2.5)
                    if (got := wb.full_text(p)) is p:
                        raise RuntimeError("返回内容缺少全文")
                    p = {**p, **{k: v for k, v in got.items() if k in ("text", "links", "mentions", "raw")}}
                    self.store.is_new(heard(p))  # 这一遍就是照现在的读法听的
                except Exception as ex:
                    cut = limited or now() - p["at"] < dt.timedelta(days=3) or self.store.spare(f"long:{p['id']}", 6)  # 旧帖多试几次就算了
                    limited = limited or "HTTP " in str(ex)
                    log.warning("取长文失败，先用摘要：%s", ex)
            try:
                self.follow(p)
                if not cut:
                    self.cast.hear(p)
                    self._rehoused(p)
                    self._at_fair(p)
                    self._by_title(p)
                    self._heard_off(p)
                    self._retimed(p)
                    self.cast.roll(wb, p, lambda: self._rest(0.4, 1))
                    p.get("via") or p.get("said") or self.cast.sort(p)
                kind = kind_of(p)
                if kind == "揭示板" and (lines := parse_roundup(p.get("raw", ""), now().date())):
                    self.ingest_roundup(lines, p, quiet, wb)
                else:
                    self.ingest_post(p, kind, silent=quiet)
                    self.homes.tagged(p)
                    if p.get("via") or kind in ("主催", "场地", "团体"):
                        self.loose(p)
            except Exception as ex:  # 一条出错不连累其他的；撤销「看过」，下轮重试
                log.warning("处理失败，下轮重试 %s：%s", p["url"], ex)
                log.debug(traceback.format_exc())
                cut = True
            if cut:  # 只看到摘要的，下轮再取一次全文
                self.store.forget(p["id"])
        self.store.meta(f"seeded:{channel}", "1")
        return n

    def _missed(self, p: dict) -> bool:
        """以前看过、没认出演出，但里面提到了日期或演出；或者是一份日程，规则改进后还没重读过。"""
        return maybe_show(p["text"]) and now() - p["at"] < dt.timedelta(days=60) and all(e.get("plan") and e.get("pv") != PARSER for e in self.store.events("") if any(s["url"] == p["url"] for s in e["sources"]))

    def role_of(self, post: dict) -> str:
        for a in self.cfg["weibo"]["accounts"]:
            if (a.get("uid") and a["uid"] == post["uid"]) or norm_name(a["name"]) == norm_name(post["author"]):
                return a["role"]
        return "微博"

    def awaited(self) -> set[str]:
        """这几天就要演、却还没见到主催原帖的场次，办过同系列前几场的主催。它们的主页多看几次，官宣一发就接得上。"""
        rows, until, name = self.store.events(""), (now() + dt.timedelta(days=5)).date().isoformat(), lambda e: norm_name(_NUMBER.split(e["title"])[0])
        bare = {k for e in rows if now().date().isoformat() <= e["date"] <= until and all(s["kind"] != "主催" for s in e["sources"]) and len(k := name(e)) >= 4}
        return {m[1] for e in rows if name(e) in bare for s in e["sources"] if s["kind"] == "主催" and (m := re.search(r"weibo\.com/(\d+)/", s["url"] or ""))} if bare else set()

    def weibo_jobs(self, wb: sources.Weibo):
        """无限产出 (名字, 任务)，每轮以 (None, None) 结束。

        每轮必看：关注流（登录后）、话题搜索、揭示板、你手动加的账号。自动发现的主催很多，轮流看。"""
        checked = self.checked
        while True:
            round_no, self.relook = self.round_no, RELOOK
            c = self.cfg["weibo"]
            c = {**c, "accounts": [a for a in c["accounts"] if not hand.blocked(a["name"], f"https://weibo.com/{a.get('uid')}/")]}  # 更正.txt 里屏蔽的不去看
            if wb.logged_in:
                yield "微博关注流", lambda: self._take_posts(wb, wb.following(), "following", self.role_of)
            words = c["keywords"][:1] + ([c["keywords"][1 + round_no // 4 % (len(c["keywords"]) - 1)]]
                                         if len(c["keywords"]) > 1 and round_no % 4 == 0 else [])
            for w in words:
                yield f"微博搜索·{w}", lambda w=w: self._take_posts(wb, wb.search(w), f"kw:{w}", self.role_of)
            if c["auto_follow"]:
                w = DISCOVER[round_no % len(DISCOVER)]
                yield "微博搜索·找新主催", lambda w=w: self._take_posts(wb, wb.search(w), f"kw:{w}", self.role_of)
                w = LOCAL[round_no % len(LOCAL)]
                yield "微博搜索·各地", lambda w=w: self._take_posts(wb, wb.search(w), f"kw:{w}", self.role_of)
            # 关注流里能看到的不用再去主页，隔一阵补看一次防漏；这次没读到关注流就照常全看
            fed = {u for u, t in self.fed.items() if time.time() - t < 7 * 86400} if self.feed_ok else set()
            self.soft("排期", self.cast.plan, self.store.events(), set(self.near if self.public else self.cfg["push"]["cities"]))  # 谁快要演了，排队之前就要知道
            lost = {u for _, s in self.no_pics() if (u := s["url"].split("weibo.com/")[1].split("/")[0]) and not self.store.meta(f"album:{u}")}  # 缺海报的先看一次主页
            edge = (now() + dt.timedelta(days=2)).date().isoformat()
            near = {u for u, x in self.cast.soon.items() if any(d <= edge for d in x.get("days", ()))}  # 这两天就要演的：禁摄规则、临时改动都在这时候说
            accounts = [a for a in c["accounts"] if a["role"] == "揭示板" and not a.get("auto") or a.get("uid") not in fed or a.get("uid") in lost
                        or round_no - checked.get(a["name"], -99) >= (12 if a.get("uid") in self.prefer | near else 36)]
            pinned = [a for a in accounts if not a.get("auto") and (a["role"] == "揭示板" or not wb.logged_in)]
            rest = sorted((a for a in accounts if a not in pinned),
                          key=lambda a: -999 * (a.get("uid") in lost) + checked.get(a["name"], -99) + (6 if a["role"] in ("团体", "场地") else 0))
            # 要推送的城市的主催每轮都看，排在最前；其余的按多久没看排，最近办过演出的多看几次
            busy = self._busy()
            first_of = self.prefer | self.awaited()
            mine, others = [a for a in rest if a.get("uid") in first_of], [a for a in rest if a.get("uid") not in first_of]
            others.sort(key=lambda a: -(round_no - checked.get(a["name"], -99)) * (4 if a.get("uid") in near else 2 if a["name"] in busy else 1) - 999 * (a.get("uid") in lost))
            batch = (mine + others)[:2 if wb.logged_in else self.batch]
            # 小号看多了会被拦一个小时，所以每轮只看几个：越久没用小号看过的越先，mine 的多看几次。轮不到的走搜索
            wait = lambda a: (time.time() - self.peeked.get(a["uid"], 0)) * (6 if a["uid"] in first_of else 1)
            self.by_login = {a["uid"] for a in sorted((a for a in pinned + batch if a.get("uid") in self.locked), key=wait, reverse=True)[:self.login_left]}
            first = len(pinned) + max(min(5, len(batch) // 3), min(len(mine), len(batch)))
            # 要推送的城市，过一会儿再看一遍：关注流里有的，直接看公开主页，不多用小号；近一半的帖子定时在整点、半点发，这时候全都再看
            hot = now().minute % 30 < 5
            began, twice = time.time(), [a for a in c["accounts"] if a.get("uid") in first_of - self.locked.keys() and (hot or a["uid"] in fed)] if now().hour in range(9, 24) else []
            chores, spent = self.chores(wb, lost), 0.0  # 补资料比看主页多用了多少秒
            for i, a in enumerate([*pinned, *batch, None]):
                if twice and i > first and (not a or time.time() - began > 90):
                    for b in twice:
                        yield f"微博·{b['name']}", lambda b=b: self._poll_account(wb, b)
                    twice = []
                while i >= first and (not a or spent <= 0) and (job := next(chores, None)):  # 跟看主页轮着来，各用一半时间：谁排在后面，谁就每次到点都轮不到
                    at = time.time()
                    yield job
                    spent += 1 + time.time() - at
                if not a:
                    break
                checked[a["name"]], at = round_no, time.time()
                yield f"微博·{a['name']}", lambda a=a: self._poll_account(wb, a)
                spent -= (1 + time.time() - at) * (i >= first) * (2 if now().hour in range(1, 8) else 1)  # 后半夜很少有人发帖，补资料多做一些
            # 秀动有、但还没见到主催原帖的场次：拿演出名去微博反查，顺便认出是谁办的
            soon, ago = (now() + dt.timedelta(days=5)).date().isoformat(), (now() - dt.timedelta(hours=8)).isoformat()  # 快演了还没见到的，隔几个小时再查一次
            for ev in sorted((e for e in self.store.events() if {s["kind"] for s in e["sources"]} == {"秀动"} and (not e.get("traced") or e["date"] <= soon and (e.get("traced_at") or "") < ago)), key=lambda e: bool(e.get("traced")))[:1]:
                yield "微博反查主办", lambda ev=ev: self._trace(wb, ev)
            self.round_no += 1
            yield None, None

    def chores(self, wb: sources.Weibo, lost: set):
        """看主页以外的活。前几样最要紧，先做完；后面几样每样做一件、轮着来，时间不够也样样都有进展。"""
        def each(rows, fn):
            for x in self.soft("排活", rows, back=[]):  # 轮到了再排，前面做的可能又多了几场
                yield "补全详情", partial(fn, wb, *x)

        def details() -> list:
            todo = [e for e in self.store.events() if e.get("detail_url") and not e.get("detailed")]
            return [(e,) for e in sorted(todo, key=lambda e: (e.get("city") not in self.cfg["push"]["cities"], e["date"]))[:2]]

        def leads() -> list:
            look = self.to_visit()
            if self.helping:  # 分开看：最急的扫描自己看，别的归帮手
                return [x[1:3] for x in look if x[0][0]]
            if self.helped:
                return [x[1:3] for x in [*[x for x in look if not x[0][0]][:6], *[x for x in look if x[0][0] and x[0][1] == -1e9][:3]]]
            first3 = [x for x in look if not x[0][0]][:3]  # 要推送的城市和快开票的先看，也给别处留一个
            late = [x for x in look if x[0][0] and -1e9 < x[0][1] < -2][:2]  # 要再看一遍的线索多的时候，拖得最久的两场也先看
            return [x[1:3] for x in [*first3, *late, *(x for x in look if x[0][0] and x not in late)][:7 if any(x[0][1] == -1e9 for x in look) else 5]]

        def homes() -> list:
            self.homes.lack = None  # 这一轮又多了几场
            return [(k,) for k in self.homes.due()[:3]]

        def pics() -> list:
            urls = dict.fromkeys(s["url"] for _, s in self.no_pics() if s["url"].split("weibo.com/")[1].split("/")[0] not in lost)  # 主页第一页翻不到的，单独问
            return [(u,) for u in [*list(urls)[:4 if lost else 10], *self.no_cam()[:6]]]

        if self.helping:  # 自己就是帮手：主催的主页、就要演的团、别的活，三样轮着来。先挑出归自己的，再取前面几件
            ours = lambda rows, n: list(itertools.islice((x for x in rows if self.helping(x)), n))
            looks = [each(lambda: ours([(u,) for u in self.hosts_due()], 99), self.peek), each(lambda: ours([(u,) for u in self.pressing()], 99), self.glance)]
            rest = [each(lambda: ours(leads(), 12), self.visit), each(lambda: ours([(w,) for w in self.nearby()], 9), self.overhear), each(lambda: ours(self.unplaced(), 4), self.ask_host), each(lambda: ours([(u,) for u in self._rota()[1]], 24), self.glance)]
            turns = [*looks, (job for row in itertools.zip_longest(*rest) for job in row if job)]
            return (yield from (job for row in itertools.zip_longest(*turns) for job in row if job))
        yield from each(details, self.fill_detail)
        yield from each(leads, self.visit)
        if not self.helped:  # 帮手都来了的，这几样归帮手
            yield from each(lambda: [(w,) for w in self.nearby()], self.overhear)
            yield from each(lambda: [(u,) for u in self.pressing()], self.glance)
            yield from each(lambda: self.unplaced()[:2], self.ask_host)
        yield from each(homes, self.find_home)
        soon = (now() + dt.timedelta(days=10)).date().isoformat()
        yield from each(lambda: [(e,) for e in self.to_reread() if e.get("date", "") <= soon][:5], self.reread)  # 规则刚改进过：快要演的先重读，别跟着后面几样慢慢轮
        cast = each(self.cast_due, self.find_cast)  # 成员资料的活最多，每一圈做两件
        turns = [cast, each(lambda: [] if self.helped else [(u,) for u in self.rota()[:12]], self.glance), cast, each(lambda: [(e,) for e in self.to_reread()[:5]], self.reread), each(pics, self.ask_pics),
                 each(lambda: [(u,) for u in self.baseless()[:2]], self.find_base), each(lambda: list(self.gateless().items())[:2], self.find_gate)]
        yield from (job for row in itertools.zip_longest(*turns) for job in row if job)

    def hosts_due(self) -> list[str]:
        """帮手要去看的主催主页：越久没看的越先。小号关注流里有的，隔一个小时补看一次就好（关注流读不到的时候，照常四分钟一次）；锁着的归扫描自己看。"""
        t, fed = now(), {u for u, x in self.fed.items() if time.time() - x < 7 * 86400} if self.health.get("微博关注流", {}).get("ok") else set()
        at = lambda u: self.store.meta(f"peek:{u}") or ""
        rows = [a["uid"] for a in self.cfg["weibo"]["accounts"] if a.get("uid") and a["role"] != "揭示板" and time.time() - self.locked.get(a["uid"], 0) > 86400 and not hand.blocked(a["name"], f"https://weibo.com/{a['uid']}/")]
        return sorted((u for u in rows if at(u) < (t - dt.timedelta(minutes=60 if u in fed else 4)).isoformat()), key=at)

    def peek(self, wb: sources.Weibo, uid: str) -> int:
        """看一家主催的主页。跟自己轮着看是一样的，看过了就不用再排在前面。"""
        a = next((a for a in self.cfg["weibo"]["accounts"] if a.get("uid") == uid), None)
        if not a:
            return 0
        try:
            posts = wb.timeline(uid)
        except sources.Locked:
            self.locked[uid] = time.time()
            return 0
        self.locked.pop(uid, None)
        self.store.meta(f"peek:{uid}", now().isoformat())
        n = self._take_posts(wb, posts, f"uid:{uid}", self.role_of)
        self.checked[a["name"]] = self.round_no
        self.store.meta(f"album:{uid}", "1")
        self._mark(f"微博·{a['name']}", True, n=n)
        return n

    def find_home(self, wb: sources.Weibo, k: str) -> int:
        """团体的微博主页。找不到不要紧，被拦了就歇一个小时。"""
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        self._rest(0.4, 1)
        try:
            return self.homes.seek(wb, k)
        except Exception as ex:
            ours = isinstance(ex, (LookupError, TypeError, AttributeError))
            log.log(logging.WARNING if ours else logging.INFO, "团体主页下次再找：%s %s", k, repr(ex), exc_info=ours)
            if not ours:
                self.store.meta("home_rest", (now() + dt.timedelta(hours=1)).isoformat())
            return 0

    def cast_due(self) -> list[tuple[str, str]]:
        """最近要演的团，还差哪些资料。"""
        self.cast.plan(self.store.events(), set(self.near if self.public else self.cfg["push"]["cities"]))
        return self.cast.due() if (self.store.meta("cast_rest") or "") < now().isoformat() else []

    def find_cast(self, wb: sources.Weibo, what: str, x: str) -> int:
        """团里有谁、哪天谁来。找不到不要紧，被拦了就歇一个小时。"""
        if (self.store.meta("cast_rest") or "") > now().isoformat():
            return 0
        self._rest(0.4, 1)
        try:
            return self.cast.do(wb, what, x, lambda: self._rest(0.4, 1))
        except Exception as ex:
            ours = isinstance(ex, (LookupError, TypeError, AttributeError))  # 这一个团没读明白，别的团照常找
            log.log(logging.WARNING if ours else logging.INFO, "成员资料下次再找：%s %s", x, repr(ex), exc_info=ours)
            if not ours and not isinstance(ex, sources.Locked):
                self.store.meta("cast_rest", (now() + dt.timedelta(hours=1)).isoformat())
            return 0

    def unplaced(self) -> list[tuple[str, str]]:
        """（uid，账号名）：自己写了这十天要去哪座城市，网页上那天却没有她在的场。主办多半还不在名单里，宣传帖里都会 @ 她们，拿账号名一搜就有。每个团隔半天再问一次。
        后面跟着别的团，四天问一次：专场常常提前一个多月官宣，那条早就不在主页第一页了。"""
        t = now(); first, last, ago = t.date().isoformat(), (t + dt.timedelta(days=10)).date().isoformat(), (t - dt.timedelta(hours=12)).isoformat()
        ours, line = {a.get("uid") for a in self.cfg["weibo"]["accounts"] if a["role"] == "主催"} | _SINGERS | hand.BLOCK, []
        on = {(e["date"], u) for e in self.store.events() if e.get("act") != MET and not _solo(e) for m in [*(e.get("lineup") or ()), *(e.get("came") or ()), *self._drawn(e["id"])] if (u := self.homes.of(m))}
        named = {}  # 没写过行程的团，用主页表里最短的叫法
        for k, u in sorted(self.homes.known.items(), key=lambda x: (len(x[0]) < 3, len(x[0]), x[0])):
            named.setdefault(u, k)
        for u in {*named, *(k[5:] for k in self.store.meta_keys("trip:"))}:
            book = json.loads(self.store.meta(f"trip:{u}") or "{}")
            days, name = sorted(d for d in book.get("days", ()) if first <= d <= last and (d, u) not in on), book.get("name") or named.get(u)
            if not name or not u.isdigit() or u in ours or is_other(name) or self.cast.one_of(u):
                continue
            if (at := self.store.meta(f"asked:{u}") or "") < (ago if days else (t - dt.timedelta(days=4)).isoformat()):
                line.append((not days, at, days[:1], u, name))
        return [x[3:] for x in sorted(line)]

    def ask_host(self, wb: sources.Weibo, u: str, name: str) -> int:
        """谁办的那一场：搜这个团的账号名，加上宣传帖里都有的词，两种说法轮着来。"""
        if (self.store.meta("home_rest") or "") > now().isoformat():
            return 0
        word = (str((now() + dt.timedelta(days=10)).year), "入场")[now().hour // 12]
        self._rest(0.4, 1)
        try:
            found = [p for p in self._find(wb, f"{name} {word}") if now() - p["at"] < dt.timedelta(days=45) and maybe_show(p["text"])]
        except Exception as ex:
            return self._unheard(name, ex)
        self.idle or self.store.meta(f"asked:{u}", now().isoformat())
        own = [p for p in found if p["uid"] == u and not p.get("said") and self.store.is_new(f"near:{p['id']}")]
        return (self._listen(wb, u, own) if own else 0) + self._take_posts(wb, [p for p in found if p["uid"] != u], "hosts", self.role_of)

    def _trace(self, wb: sources.Weibo, ev: dict) -> int:
        self.store.patch(ev["id"], traced=True, traced_at=now().isoformat())
        word = re.sub(r"[^\w\s.]+", " ", ev["title"]).strip()[:30]
        try:
            found = wb.search(word)
        except Exception:
            if self.store.spare(f"trace:{ev['id']}", 6):  # 没搜成，不算查过
                self.store.patch(ev["id"], traced=False)
            raise
        return self._take_posts(wb, found, f"trace:{ev['id']}", self.role_of)

    def _poll_account(self, wb: sources.Weibo, a: dict) -> int:
        if not a.get("uid"):
            uid = wb.resolve(a["name"])
            if not uid:
                raise RuntimeError("找不到该微博账号，请在设置中填写 uid")
            a["uid"] = uid
            self.save_config()
            time.sleep(self.cfg["weibo"]["gap"])
        posts = self._account_posts(wb, a)
        self.store.meta(f"peek:{a['uid']}", now().isoformat())
        self.store.meta(f"album:{a['uid']}", "1")
        return self._take_posts(wb, posts, f"uid:{a['uid']}", self.role_of)

    def _account_posts(self, wb: sources.Weibo, a: dict) -> list[dict]:
        """先看主页；主页要登录才能看的，改用公开搜索找本人发的帖。锁着的主页每天重试一次。"""
        uid = a["uid"]
        if time.time() - self.locked.get(uid, 0) > 86400:
            try:
                posts = wb.timeline(uid)
                self.locked.pop(uid, None)
                self.access[uid] = "open"
                self.pages.append(len(posts))
                return posts
            except sources.Locked:
                self.locked[uid] = time.time()
                self._rest()
        if self.login and (uid in self.by_login or self.login_left > len(self.by_login)) and (posts := self._locked_posts(uid)) is not None:
            return posts
        name, posts = a["name"], {}
        words = list(dict.fromkeys([name, clean_group(name), name + " 偶像", clean_group(name) + " 演出"]))  # 常见词当名字的，加「偶像」才搜得到本人
        best = self.word_no.get(uid, 0) % len(words)
        others = [(best + k) % len(words) for k in range(1, len(words))]
        turn = int(time.time() // 900) % len(others)
        for k, i in enumerate([best, *others[turn:], *others[:turn]]):  # 管用的搜法先用；一种搜法常漏掉新帖，每次再轮着换一种
            if k:
                self._rest()
            found = self._find(wb, words[i])
            if self.idle:
                return []
            last = max((p["at"] for p in posts.values()), default=dt.datetime.min)
            posts.update((p["id"], p) for p in found if p["uid"] == uid)
            if any(p["at"] > last for p in posts.values()):
                self.word_no[uid] = i
            if posts and k:
                break
        self.access[uid] = "search" if posts else "blind"
        return list(posts.values())

    def _find(self, wb: sources.Weibo, word: str) -> list[dict]:
        return wb.search(word)

    def _locked_posts(self, uid: str) -> list[dict] | None:
        """用小号看锁着的主页。小号一出问题，这次运行就不再用它，退回搜索。"""
        self.by_login.discard(uid)
        self.login_left, self.peeked[uid] = self.login_left - 1, time.time()
        try:
            posts = self.login.timeline(uid)
        except sources.Locked:
            return None
        except Exception as ex:
            self.login = None
            if isinstance(ex, sources.Blocked):
                self.peeked["rest"] = time.time() + 2700
            self._mark("微博小号", False, str(ex) or type(ex).__name__)
            log.warning("小号读取主页失败：%s", ex)
            self._rest()
            return None
        self._mark("微博小号", True, n=len(posts))
        self.access[uid] = "login"
        return [p for p in posts if p.get("public", True)] if self.public else posts  # 仅粉丝可见的不能公开出去

    def _poll_feed(self, wb: sources.Weibo) -> int:
        """小号的关注流：请求一次就能看到所有关注的主催。结果会公开，所以只取名单内账号的公开帖，别的关注不碰也不记。"""
        last, self.last["feed"] = self.last.get("feed", 0), time.time()
        raw = self.login.following()
        posts = [p for p in raw if p.get("public", True) and self.role_of(p) != "微博"]
        self.fed.update({p["uid"]: time.time() for p in posts if not p.get("via")})  # 别人转发的，不代表关注了原作者
        # 一页只有最近的帖：最旧的一条都比上次读的时间新，说明中间漏了一段
        own = [p["at"] for p in raw if not p.get("via")]  # 转发的旧帖不能说明接得上
        self.feed_ok = bool(own) and min(own).replace(tzinfo=CST).timestamp() <= last
        return self._take_posts(wb, posts, "following", self.role_of)

    def _connect(self, cookie: str) -> sources.Weibo:
        """换了登录状态，之前「主页锁着」的判断全部作废，马上重新看。"""
        self.locked.clear()
        self.access.clear()
        return sources.Weibo(cookie)

    def weibo_loop(self) -> None:
        cookie, wb, jobs, started = None, None, None, 0.0
        while not self.stop.is_set():
            c = self.cfg["weibo"]
            if cookie != c["cookie"]:
                cookie = c["cookie"]
                wb = self._connect(cookie)
                jobs = self.weibo_jobs(wb)
                started = time.time()
            job = []
            if self._guard("微博任务", lambda: job.extend(next(jobs))):  # 排下一件事时出的错：等一分钟，从下一轮重新排
                self.round_no += 1
                jobs = self.weibo_jobs(wb)
                self._sleep(60)
                continue
            name, fn = job
            if name is None:
                wait = max(c["gap"], c["interval"] - (time.time() - started)) if wb.logged_in else c["gap"]
                self._sleep(wait * random.uniform(0.9, 1.1))
                started = time.time()
                continue
            extra = self._guard(name, fn)
            # 单个账号出错接着看下一个；整体被限流才停下来等
            blocked = extra and ("HTTP" in self.health[name]["msg"] or "登录" in self.health[name]["msg"])
            self._sleep(extra if blocked else c["gap"] * random.uniform(0.9, 1.3))

    def approvals_loop(self) -> None:
        while not self.stop.is_set():
            extra = 0
            for src in self.cfg["approvals"]["sources"]:
                extra = max(extra, self._guard(f"批文·{src['name']}", lambda src=src: self._poll_approvals(src)))
                self._sleep(3)
            self._sleep(max(self.cfg["approvals"]["interval"], extra))

    def _poll_approvals(self, src: dict) -> int:
        links = sources.fetch_approval_list(src)
        if not links:
            raise RuntimeError("公示页未找到批文链接，网页可能已改版")
        key = f"seeded:approval:{src['name']}"
        seeded, n = self.store.meta(key), 0
        for l in links:
            if not self.store.is_new(l["id"]):
                continue
            time.sleep(random.uniform(1.5, 3))
            try:
                doc = parse_approval(sources.fetch_approval_doc(l["url"]))
            except Exception as ex:  # 没取到的下次再读
                self.store.forget(l["id"])
                log.warning("批文获取失败：%s", ex)
                continue
            if doc and doc["dates"]:
                self.ingest_approval(doc, l["url"], src["name"], src["city"], silent=not seeded)
                n += 1
        self.store.meta(key, "1")
        return n

    def showstart_loop(self) -> None:
        while not self.stop.is_set():
            extra = 0
            for w in self.cfg["showstart"]["keywords"] + self.cfg["push"]["groups"]:
                extra = max(extra, self._guard(f"秀动·{w}", lambda w=w: self._poll_showstart(w)))
                self._sleep(random.uniform(4, 7))
            self._sleep(max(self.cfg["showstart"]["interval"], extra))

    def _poll_showstart(self, word: str) -> int:
        seeded = self.store.meta(f"seeded:ss:{word}")
        got = self.take_listings(sources.showstart_search(word), bool(seeded))
        self.store.meta(f"seeded:ss:{word}", "1")
        for ev, url in got:
            self._check_hosts(ev, url)
        return len(got)

    def _poll_showstart_city(self, city: str) -> int:
        """一个城市在秀动上架的全部演出。"""
        items = sources.showstart_city(city)
        self.listed.append(len(items))
        got = self.take_listings(items, bool(self.store.meta(f"seeded:sscity:{city}")))
        self.store.meta(f"seeded:sscity:{city}", "1")
        return len(got)

    def _poll_showstart_all(self, pages: int = 5) -> int:
        """全国的演出，每次接着上回往后翻几页，翻完从头再来。小城市没有单独的城市代码可查，靠它。"""
        n, got = int(self.store.meta("ss:page") or 1), 0
        for _ in range(pages):
            items = sources.showstart_all(n)
            got += len(self.take_listings(items, bool(self.store.meta(f"seeded:ssall:{n}"))))
            self.store.meta(f"seeded:ssall:{n}", "1")
            n = n + 1 if len(items) >= 50 else 1
            self.store.meta("ss:page", str(n))
            if n == 1:
                break
            self._sleep(1)
        return got

    def _check_hosts(self, ev: dict, url: str) -> None:
        """秀动写明了主办方。拿它跟名单对一遍，对不上的列进「可能漏掉的主催」。"""
        self._sleep(random.uniform(2, 4))
        try:
            hosts = sources.showstart_hosts(url)
        except Exception as ex:
            log.warning("主办方读取失败：%s", ex)
            return
        kinds, hosts = hosts, [h for h, k in hosts.items() if k != "venue"]  # 写的是场馆自己的，不算主办
        acts = {norm_name(clean_group(n)) for n in ev["lineup"]}
        for h in hosts:
            if norm_name(clean_group(h)) not in acts and not is_overground(h) and not is_other(h) and not any(same_org(h, a["name"]) for a in self.cfg["weibo"]["accounts"]):
                self.store.suggest(h, None)
        self.store.patch(ev["id"], hosts=hosts)
        if any(map(is_other, kinds)) and not ev.get("starred"):
            self.store.delete(ev["id"])

    def hand_notes(self) -> list[tuple[int, str, str]]:
        """更正.txt 里没生效的行：第几行、怎么回事、说过没有按哪几个字认。"""
        seen = self.store.faces() | {hand.plain(a["name"]) for a in self._on_list()} if hand.NAMES else set()
        return sorted([*self.store.notes, *hand.strange(seen)])

    def tell_news(self) -> None:
        """更正.txt 里写着的场次，后来改期了、原帖又改了写着的那一项：告诉站长一次，同一个新值只说一次。"""
        news, said = self.store.hand_news(), json.loads(self.store.meta("hand-news") or "[]")
        if new := [x for x in news if x[2] not in said]:
            lines = sorted({n for n, *_ in new})
            title = f"更正.txt 第 {lines[0]} 行写的演出，原帖又改了" if len(lines) == 1 else f"更正.txt 有 {len(lines)} 行写的演出，原帖又改了"
            url = f"https://github.com/{repo}/edit/main/{urllib.parse.quote('更正.txt')}" if (repo := os.environ.get("GITHUB_REPOSITORY")) else ""
            if self.push(title, "\n".join(f"第 {n} 行：{s}" for n, s, _ in new[:8]), url, urgent=True):
                new = []  # 没发成，下次再说
        keys = {l["key"] for l in hand.LINES}
        if (now_ := [k for k in [*said, *(k for *_, k in new)] if k.partition("\t")[0] in keys]) != said:
            self.store.meta("hand-news", json.dumps(now_, ensure_ascii=False))

    def heed_hand(self) -> None:
        """本机版：更正.txt 改过就重新读，不用重开。没生效的行写在「信息源状态」里。"""
        try:
            raw = hand.FILE.read_bytes() if hand.FILE.exists() else b""
            if raw != self.hand_raw:
                with self.store.lock:
                    hand.load(raw)
                    self.store.by_hand()
                self.hand_raw = raw
            self.tell_news()
            bad = "；".join(f"第 {n} 行{s}" for n, s, _ in self.hand_notes()[:3])
        except Exception as ex:  # 记事本正在存的时候读不到，下次再读
            bad = f"没有读成：{ex}"
        self.health["更正.txt"] = {"ok": not bad, "msg": bad, "fails": 0, "last_ok": None, "at": now().isoformat()}

    def reminder_loop(self) -> None:
        while not self.stop.is_set():
            self.heed_hand()
            self.stop.wait(60 if self._guard("开票提醒", self.remind_sales) else 30)

    def breathe(self) -> None:
        """照着记录做的时候，临时又去问微博，前面照样等一等。"""
        was, self.tape = self.tape, None
        try:
            self._rest()
        finally:
            self.tape = was

    def _sleep(self, sec: float) -> None:
        self.stop.wait(sec)

    def _rest(self, low: float = 0, high: float = 0) -> None:
        """两次微博请求之间歇一会儿。"""
        if self.tape:
            return
        time.sleep(random.uniform(low, high)) if high else self._sleep(self.cfg["weibo"]["gap"])

    def start(self) -> None:
        for fn in (self.weibo_loop, self.approvals_loop, self.showstart_loop, self.reminder_loop):
            threading.Thread(target=fn, daemon=True, name=fn.__name__).start()

    def median_delay(self) -> int | None:
        return int(statistics.median(self.delays)) if self.delays else None
