"""香港的场次：读售票站 Hz Event 和主办 Peacock 的商店公开的资料，再加上 hk.json 里核对过的场次。

Hz Event 的活动页带着 schema.org 的活动数据；Peacock 的商店有公开的商品列表，新场次自己会收进来。核对过的场次，购票页不登录就能看的，跟着页面更新。
只取日期、时间、场地、阵容、票价和海报，购票回到原页面。"""
from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.parse import unquote

from .hand import _TRAD
from .parser import _ASKED, _HE, _SHE, CITIES, is_other, is_overground, norm_name, same_event
from .sources import Blocked, http
from .store import Store, now

log = logging.getLogger("radar")
HZ = "https://www.hz-event.com"
IMG = "https://s1.hz-event.com/"  # 主办放在活动页上的海报
PEA, HOST = "https://peacockentertainmenthk.com", "Peacock Entertainment"
PIC = f"{PEA}/wp-content/uploads/"  # 商店里的图，海报和票种图都在这里
FULL = 50  # 一次最多列这么多件；没列满就是全部
GOODS = f"{PEA}/wp-json/wc/store/v1/products?category=ticket&per_page={FULL}&_fields=id,name,permalink,description,prices,images,brands,is_in_stock"
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; idol-calendar)"}
FIRST = 800000  # 编号从这里开始，和别处来的场次错开
ROOM = "茶豆 Chamame Livehouse（观塘道368号波顿科创中心1楼A室）"
MAIL = "地点在购票后以邮件通知"
_KIND = ((r"v+ip", None), (r"early|早[鳥鸟]", "早鸟票"), (r"door|walk|[當当]日|[現现][場场]", "当日票"), (r"priority|^[優优]先", "优先入场"), (r"referral", "推荐票"), (r"^(?:students?|[學学]生)票?$", "学生票"),
         (r"^(?:females?|lad(?:y|ies)|wom[ae]n|女性)票?$", "女性票"), (r"day\s*pass", "通票"), (r"normal|general|standard|regular|普通|一般|^(?:admission|tickets?)$", "普通票"))


def _get(url: str) -> str:
    return http(url, AGENT, timeout=15)[1].decode("utf-8", "replace")


def tidy(s: str) -> str:
    """标题里的花体字还原成平常的字，去掉花边和表情。"""
    s = "".join(c for c in unicodedata.normalize("NFKC", s) if unicodedata.category(c) not in ("Mn", "Me", "Cf", "Cs") and not "\ua490" <= c <= "\ua4cf" and not "\u0590" <= c <= "\u08ff" and (c < "\u2700" or unicodedata.category(c) != "So") and not "\U0001f000" <= c <= "\U0001fbff")
    s = re.sub(r"\s+", " ", re.sub(r"[♡❤♥☽☾₊⊹˚✩✦⋆]+(?=\s|】|$)|(?:^|(?<=[\s【]))[♡❤♥☽☾₊⊹˚✩✦⋆]+", "", s)).strip(" ·|｜")
    s = re.sub(r"【\s*(.*?)\s*】", r"【\1】", s)
    return s[1:-1] if re.fullmatch(r"【[^【】]*】", s) else s


def ticket(name: str) -> str:
    """票种的名字，写成简体中文。"""
    s = tidy(name)
    s = re.sub(r"(?i)(?<=\S)(?:\s*\b(?:admission|entry|tickets?))+$", "", s)
    return (next((zh or s.upper() for p, zh in _KIND if re.search(p, s, re.I)), s) if len(s) < 13 else s).translate(_TRAD)


def live(p: list, at: str) -> bool:
    """这种票现在还买得到。"""
    return not p[3] and (p[2] or at) >= at


def _time(s: str | None) -> str | None:
    return f"{int(m[1]):02d}:{m[2]}" if (m := re.search(r"(\d{1,2})[:：](\d\d)", s or "")) else None


# ---- 购票页上的活动说明
_T = r"(\d{1,2}:\d\d)"
_START, _OPEN = r"(?:start|show|[開开]演)(?:[時时][間间])?", r"(?:open|入[場场]|[開开][場场])(?:[時时][間间])?"
_DOOR = re.compile(rf"(?i)(?<![a-z])(v+ip|normal|general) *:? *{_T}|{_T} *\( *(v+ip|normal|general)")
_WHO = re.compile(r"(?i)^\W*(?:guests?|opening\s*act|嘉[賓宾]|出演者?|[陣阵]容)\s*:\s*(.*)$")
_KINDS = re.compile(r"^\s*[《【(\[]\s*([^》】)\]]*(?:(?<![a-z])(?:s*v+ip|normal|general|early|priority|referral|pass|door|photo)(?![a-z])|[攝摄撮]影|[門门]票|早[鳥鸟]|[學学]生|女性|前方|[優优]先|普通|一般)[^》】)\]]*)[》】)\]]\s*", re.I)
_PART = r"(?:day|night|part)?\s*\d*|[日夜昼晝午早晚](?:[場场部]|の部|公演)?|第?\s*[\d一二三四五]+\s*[部場场天日晚回夜]"  # 「DAY1」「第2部」「夜場」：说的是哪一场，留在演出名里
_OTHER = re.compile(rf"\s*《\s*((?!(?:{_PART})\s*》)[^》]{{1,24}}?)\s*》\s*(?=\S)", re.I)  # 票种表里认不出的，像「《SVIP》」「《2人套票》」
_TICK = re.compile(r"(?i)v+ip|normal|general|early|priority|referral|ticket|pass|seat|photo|チケット|[票券劵席套]|座位|[攝摄撮]影|排(?![練练])|早[鳥鸟]|[優优]先")  # 括号里有这些字的是票种
_STAGE = re.compile(r"(?i)祭|夜$|公演|演出|[周週]年|生[誕诞日]|live(?!\s*stream)|fes|party|tour|day$|anniversary")  # 有这些字的是演出名

_SOON = r"公[布佈]|[後后近日稍]+公[開开]|[発發发]表|期待|敬[請请]|[待未]定|\bto\s+be\b|announc|coming\s*soon|\btb[acd]\b|神秘|(?:secret|special|mystery)\s*guest|(?:シークレット|スペシャル)ゲスト"  # 还没公布时的客套话，不是名字，也不是场地
_YMD, _DMY = r"(20\d\d)\s*[年/.·・-]\s*(\d{1,2})\s*[月/.·・-]\s*(\d{1,2})", r"(\d{1,2})\s*[/.·・-]\s*(\d{1,2})\s*[/.·・-]\s*((?:20)?\d\d)"
_WEEK = re.compile(r"(?i)\(\s*(?:(?:星期|[週周])?([一二三四五六日天月火水木金土])|(mon|tue|wed|thu|fri|sat|sun))")
_MEET = re.compile(r"(?i)[見见]面[會会]|[撮攝摄]影[會会]|拍[攝摄照][會会]|影相[會会]|[寫写][真眞][會会]|合[照影][會会]|拍立得[會会]|握手[會会]|[簽签]名(?:[會会]|活[動动])|[簽签]售|サイン[會会]|チェキ[會会]|特典[會会]|粉[絲丝][會会]|茶[話话]?[會会]|[午晚]餐[會会]|聚餐|[飯饭]局|店[長长]|ファンミ|"
                   r"(?:photo|cheki)[\s-]*(?:session|shoot)|sign(?:ing)?\s*(?:event|session)|fan\s*(?:meet|gathering)|meet\s*(?:&|and)\s*greet")
_LIVE = re.compile(r"(?i)(?<![a-z])(?:live(?!\s*house)|fes|tour|one\W?man)|ライブ|ワンマン|祭|公演|演出|生[誕诞日][會会]|[對対对][盤盘]")
_OFF, _MOVE = r"取消(?!限|年[齡龄])|中止|cancell?ed", r"延期|改期|[順顺]延|延[後后]|推[遲迟]|postponed|rescheduled"
_LATE = rf"(?:{_MOVE})(?![至到]?\s*(?:[約约]|晚上?|下午)*\s*(?:\d{{1,2}}\s*(?::\d|[時时點点分]|小[時时]|min)|半|[一兩两]小))"  # 「延後30分鐘」「延後至20:00」只是晚一点开演
_TIX = r"([a-z]*v+ip|normal|general|early|door|普通|一般|早[鳥鸟])|(?<![影典照場场])[票券劵席]|チケット|截止|售"
_GAP = r"(?:(?!活[動动]|公演|演出|整[場场]|生[誕诞]|[及與与和、,&+・/])[^【】《》\[\]()]){0,7}"
_ONE = rf"(?:{_TIX}|[優优]惠|折扣|嘉[賓宾]|特典|物[販贩]|周[邊边]|[攝摄撮]影|合照|入[場场]|[開开][場场]|[時时][間间]){_GAP}"  # 写在这些字后面的，说的只是那种票、嘉宾、特典、入场时间
_TAG = re.compile(rf"[【《\[(][^【《\[(】》\])]*(?:{_OFF}|{_MOVE})[^】》\])]*[】》\])]\s*", re.I)
_SHOW = r"(?:(?:[本此該该][次場场]?|this|the)?\s*(?:活[動动]|公演|演出|[場场]次|生[誕诞]祭|live|event|show)|[本此該该][次場场])"
_NOTE = r"(?:[【\[(][^】\])如若倘]*[】\])]|(?:重要|[緊紧]急|最新)*(?:公告|通告|通知|消息|更新|notice))"
_WHY = r"(?:因|由[於于]|受|[鑑鉴鑒][於于])(?:(?![不如若未])[^,。:;]){1,16}"
_REST = r"(?:[舉举][行辦办]|[並并\d一二兩两三].*|の?(?:お知らせ|ご案内)|公告|通知|[至到].*|:(?!.*[如若倘]).*|(?:[,。!(~*]|\s(?!\s*(?:[/或及]|if|when|unless|in\s+case))).*)?"
_SAID = re.compile(rf"\W*(?:{_NOTE}\W*)*(?:{_WHY}[,\s]*)?(?:{_SHOW}\s*(?:[已將将會会]|[經经]已|因故|{_WHY}|宣[佈布]|被迫|has\s+been|is|was|\s)*(?:{_OFF}|{_LATE}){_REST}|(?:因故)?(?:{_OFF}|{_LATE})(?:公告|通知|[至到].*)|(?<=[【\[])\s*(?:{_OFF}|{_LATE})\s*[】\]].*)\W*", re.I)  # 单独一行「活動延期」「因颱風關係，活動取消。」「延期至…」；「如遇颱風」开头的是说明规矩，不算
_ZH = rf"(?!大连排道|南昌[一荟社]|日本城)(?:{'|'.join(c for c in CITIES if c != '香港')}|(?<![舞平露阳天月吧柜])台[湾中南东]|新北市|桃园|新竹|嘉义|高雄|西门町|(?:天河|越秀|荔湾|海珠|番禺|福田|罗湖|南山|宝安|龙岗|龙华)区|日本|东京|大阪|京都|名古屋|横滨|福冈|札幌|神户|秋叶原|涩谷|新宿|池袋|新加坡|泰国|曼谷|韩国|首尔|马来西亚|吉隆坡|伦敦|巴黎|纽约)(?!街|道(?!顿)|大厦|商业银行|同乡|人|(?<=长沙)湾|(?<=南昌)[站邨]|(?<=珠海)[学书]院|(?<=中山)纪念|(?<=宁波)公学)"  # 上海街、北京道、长沙湾都在香港
_EN = r"(?<![a-z])(?:maca[uo]|taiwan|taipei|taichung|tainan|kaohsiung|japan|tokyo|osaka|kyoto|nagoya|yokohama|fukuoka|sapporo|shibuya|shinjuku|akihabara|singapore|thailand|bangkok|korea|seoul|malaysia|kuala\s*lumpur|guangzhou|shenzhen|shanghai|beijing|zhuhai|foshan|dongguan|hangzhou|nanjing|chengdu|chongqing|wuhan|london|paris|new\s*york)(?![a-z])(?!\s*(?:st|street|rd|road|mansions?|plaza|ferry)(?![a-z]))"
_FROM = r"(?!日本|台湾|[泰韩]国|马来|japan|taiwan|thailand|korea|malaysia)"  # 「甲甲（日本）」说的是从哪里来
_AWAY = re.compile(f"(?i){_ZH}|{_EN}")
_TOUR = re.compile(rf"(?i){_ZH}\s*(?:站|场|专场|巡演|(?:单独)?公演(?!\W*(?:壮行|凯旋|决定|报告|归来))|live(?!\s*house))|(?<!made in ){_EN}\s+live(?!\s*house)|(?<![a-z])(?<!made )in\s+{_EN}|"
                   rf"(?:@\s*|(?<![a-z])tour\W*(?:20\d\d)?\W*)(?:{_ZH}|{_EN})|[【\[(]\s*{_FROM}(?:{_ZH}|{_EN})\s*[】\])]")
_VERSUS = re.compile(r"(?i)[×&]|(?<![a-z])(?:x|vs)(?![a-z])|对盘|(?:2|two|3|three)\W?man")
_BASED = re.compile(rf"(?i)(?<![\s×&])(?<!live)(?<!man)(?<!公演)(?<!专场)(?<!祭)\s*\(\s*(?:{_ZH}|{_EN})\s*\)")  # 「甲 × 乙（廣州）2MAN」：说的是乙从哪里来
_THERE = re.compile(rf"{_ZH}(?:市.*|[\s,]*[^\s,、(|/]*)")  # 「深圳葵涌」「上海 中環廣場」：跟在外地城市后面的，是那边的地方
_HOME = re.compile(r"(?i)香港|来港|九龙(?!湖)|新界|港岛|观塘|牛头角|蓝田|油塘|旺角|尖沙咀|尖东|油麻地|佐敦|大角[咀嘴]|深水[埗步]|石[硤硖]尾|长沙湾|荔枝角|美孚|葵[涌芳兴青]|青衣|荃湾|屯门|元朗|天水围|粉岭|沙田|火炭|大埔|西贡|将军澳|新蒲岗|钻石山|黄大仙|土瓜湾|红[磡墈]|何文田|湾仔|中环|上环|西环|西营盘|坚尼地城|兰桂坊|铜锣湾|炮台山|北角|[鰂鲗]鱼涌|西湾河|筲箕湾|柴湾|黄竹坑|香港仔|鸭[脷]洲|数码港|大屿山|东涌|"
                   r"hong\s*kong|kowloon|kwun\s*tong|mong\s*kok|tsim\s*sha\s*tsui|yau\s*ma\s*tei|sham\s*shui\s*po|lai\s*chi\s*kok|kwai\s*(?:chung|fong|hing)|tsuen\s*wan|san\s*po\s*kong|wan\s*chai|sheung\s*wan|causeway\s*bay|north\s*point|chai\s*wan|fo\s*tan|chamame|茶豆")
_MAIL = re.compile(rf"(?i)[電电]郵|邮件|e-?mail|通知|{_SOON}")

_BOY = (rf"(?:{_HE.pattern}|(?<!女)男(?:生|仔|性)?(?:[组組]合|[团團])|全男班|男性アイドル|(?:メンズ|ボーイズ)(?:グループ|ユニット)|(?<![a-z])(?:boys?|male)[ -]?(?:group|band|idol)s?)"
        r"(?: ?(?:偶像|[组組]合|[团團]?[体體]|[团團]|アイドル|ユニット|グループ|成[員员]|メンバー|idols?|units?|groups?))*")
_DO = r"翻[跳唱]|反串|模仿|致敬|扮|cover|カバー|コピー"
_ACT = re.compile(rf"(?:{_DO})[^\n,。、!;:]{{0,8}}?{_BOY}|{_BOY}\s*[的の之]?\s*(?:{_DO}|コス|に?[変變变]身)", re.I)  # 「翻跳男團舞」「男團Cover之夜」：女团表演的内容
_SKIN = re.compile(rf"{_BOY}\s*[的の之]?\s*(?:[風风舞曲]|歌(?!手)|主[題题]|造型|企[劃划画畫](?=\s*(?:$|[」』】》)!]|live|day|night|之夜|公演|[專专][場场])))", re.I)  # 「男團企劃」「男團舞之夜」：男团自己办的也这么写，要看请的是不是女团
_LAD = re.compile(r"(?<![a-z])(?:boy[sz]|boy's|men's)(?![a-z])|(?<![ァ-ヺー])(?:ボーイズ|メンズ)|イケメン|美少年|男(?:子|生|性)限定|男(?:子|の子|性)アイドル|男偶|男[仔生]偶像|男子?祭", re.I)  # 演出名里写着是男的
_LASS = re.compile(r"女|(?<![a-z])(?:girl|lad(?:y|ies)|wom[ae]n)|ガール|レディース", re.I)
_MARK = re.compile(r"[(（]\s*(?:男(?:子|性|生|偶)?|メンズ|ボーイズ|boy[sz]?|men(?:'s)?|male)\s*[)）]", re.I)  # 「BLAZE（メンズ）」
_CAST = re.compile(rf"{_BOY}\s*(?:大?集[結结合]|大集合|[陣阵]容|活[動动]|[輪轮]流|出演)|[\d一二三四五六七八九十兩两幾几]+\s*[组組隊队支]\s*{_BOY}|(?:出演者?|[陣阵]容|本次活[動动][為为是])[^\w\n]*{_BOY}", re.I)  # 说明里写着上台的是男团
_HELD = re.compile(rf"{_BOY}[^\n,。!;]{{0,20}}主[辦办催]|主[辦办催](?:方|者|[單单]位)?[^\w\n]*(?:由|是|係|為|为|香港|本地|人[氣气])*{_BOY}", re.I)  # 说明里写着男团主办
_ALL = re.compile(rf"^[^與与和跟同題题×&+\n]*?{_BOY} ?(?:[對対对][盤盘]|拼[盤盘]|[專专][場场]|祭|fes|live|公演)", re.I | re.M)  # 说明里写着整场是男团的
_BIO = r"[^\w\n。!?;、×&+]*(?:(?:[係系是為为の]|is|are|an?|the|香港|hong\s*kong|本地|地下|人[氣气]|新[晉晋]?|[\d一二三四五六七八九十]+人)[^\w\n。!?;、×&+]*)*"  # 「BLAZE 係香港人氣男團」中间的字
_BLANK = re.compile(rf"{_BOY}|{_SHE.pattern}|" r"20\d\d年?|\d+(?:st|nd|rd|th)|第?[\d一二三四五六七八九十]*[周週]年(?:[記紀纪]念)?|(?<![a-z])(?:live|fes(?:tival)?|tour|party|one\W?man|anniversary|birthday|presents?|night|day|vol|debut|special|new\s*year|final|concert|show|stage|idols?|hong\s*kong|in|at|the)(?![a-z])|香港|合同|[聯联]合|生[誕诞日][祭會会]?|[對対对][盤盘]|拼[盤盘]|公演|演出|演唱[會会]|音[樂乐楽][會会]|巡演|[專专][場场]|[單单][獨独]|主[辦办催]|首次|特[別别]|新[年春]|アイドル|ライブ|ワンマン|祭|初", re.I)  # 演出名里不是名字的字


def plain(page: str) -> str:
    """网页写成一行一行的字，段落之间空一行。"""
    s = re.sub(r"<br\s*/?>\n?", "\n", page.replace("\r", ""))
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|div|li|h\d)>\n?", "\n\n", s)))


def flat(s: str) -> str:
    """全角和花体写成平常的字，「7:30pm」「晚上7:30」写成 19:30。"""
    noon = lambda m: f"{int(m[1]) % 12 + 12}:{m[2] or '00'}" if int(m[1]) < 13 else m[0]
    s = re.sub(r"(?i)(?<!\d)(?<!\d:)(\d{1,2})(?::(\d\d)[^\S\n]*p\.?m|[^\S\n]*p\.?m(?!\.?[^\S\n]*\d))(?![a-z])\.?", noon, unicodedata.normalize("NFKC", s))
    return re.sub(r"(?i)(?:下午|午[後后]|晚上?|(?<![a-z\d])p\.?m\.?)[^\S\n]*(\d{1,2}):(\d\d)", noon, s)


def meet(title: str) -> bool:
    """见面会、签售、拍摄会、聚餐这类活动。一起办演出的还是演出。"""
    return bool(_MEET.search(title)) and not _LIVE.search(title)


def far(where: str, title: str) -> bool:
    """办在外地的：看地点；地点看不出来的，演出名认「广州站」「【广州】」「TOUR 2027 广州」「in Taipei」这种写法。写着香港地区名的就是香港。"""
    where, title = (flat(s).translate(_TRAD) for s in (where, title))
    if _VERSUS.search(title):
        title = _BASED.sub("", title)
    return not _HOME.search(_THERE.sub(" ", where)) and bool(_AWAY.search(where) or _TOUR.search(title) and not _HOME.search(title))


def state(title: str, text: str) -> str | None:
    """演出取消了，还是延期了：写在演出名里，或者说明里单独写了一行。"""
    said = [s for s in re.split(r"注意事[項项]", text)[0].split("\n") if _SAID.fullmatch(s.strip()[:60])]
    return next((k for k, w in (("cancelled", _OFF), ("postponed", _LATE)) if any(re.search(w, s, re.I) for s in [*said, re.sub(f"{_ONE}(?:{w})", "", title, flags=re.I)])), None)


def men(s: str) -> bool:
    """说的是男团、男偶像。翻跳男团这类，说的是表演的内容，不算。"""
    return bool(re.search(_BOY, s := _ACT.sub("", s), re.I)) and not _SHE.search(_ASKED.sub(" ", s))


def _iso(m: re.Match) -> str | None:
    y, mo, d = m.groups() if len(m[1]) == 4 else (f"20{m[3][-2:]}", m[2], m[1])
    try:
        return dt.date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def day_of(s: str) -> str | None:
    """「19/01/2027（二）」「02·10·2026（Fri）」「2026年10月4日（星期日）」。不止一天的、跟星期对不上的，读不准，不要。"""
    m = re.search(_YMD, s) or re.search(_DMY, s)
    if not m or not (day := _iso(m)) or re.search(r"\d", re.sub(_T, "", s[:m.start()] + s[m.end():])):
        return None
    w = _WEEK.search(s)
    if w and dt.date.fromisoformat(day).weekday() != ("一二三四五六日月火水木金土天".index(w[1]) % 7 if w[1] else "mon tue wed thu fri sat sun".split().index(w[2].lower())):
        return None
    return day


def bill(text: str) -> tuple[list[str], str]:
    """写嘉宾的几行，和说演出自己的字：「特别嘉宾：」后面说的是嘉宾，去掉。"""
    out, rest, on, more = [], [], 0, False
    for line in text.split("\n"):
        if m := _WHO.match(line):
            line = m[1]
            on = 1 if line.strip() else 2  # 2：名字另起一行写，一行一个也行
        elif not on or not line.strip() or re.search(r"(?i)[:$]|^\s*[《【◤*-]|^\W*(?:ticket|票|[門门]票)", line) or on == 1 and not more and not re.search(r"[、/|,]", line):
            on = 0
            rest.append(line)
            continue
        more = bool(re.search(r"[、/|,]\s*$", line))
        out.append(line)
    return out, re.sub(r"(?im)^[^:\n]{0,12}(?:guest|ゲスト|嘉[賓宾]|opening\s*act|友情)[^:\n]{0,8}:[^\S\n]*\n?.*$", "", "\n".join(rest))


def guests(text: str) -> list[str]:
    """「Guests：甲、乙 @某团」和接着往下写的几行。"""
    out = [n for line in bill(text)[0] for n in re.split(r"[、/|,]", re.sub(r"\([^()]*(?:排名|不分先[後后]|順不同|敬称)[^()]*\)", "", line))]
    out = [re.sub(r"\s+[x×]\s+", " × ", n).strip() for n in out]
    return list(dict.fromkeys(n for n in out if len(n) < 40 and re.search(r"\w", n) and not re.search(rf"(?i){_SOON}|^\W*(?:(?:and\s*)?more|secret)\W*$", n)))


def notice(text: str, today: str, title: str = "") -> dict | None:
    """活动说明里写的日期、入场、开演、地点、嘉宾，没写的空着。已经过去的、一段话说着两场的，是 None；日期、开演时间读不出来的，报错。"""
    text = flat(text)
    days = [d for p in (_YMD, _DMY) for m in re.finditer(p, text) if (d := _iso(m))]
    text = re.split(r"注意事[項项]", text)[0]
    line = m[1] if (m := re.search(r"(?im)^\W*(?:date|日期|日時) *:? *(.+)$", text)) else ""
    day = day_of(line)
    if (day or max(days, default=today)) < today:
        return None
    after = re.search(rf"(?i){_START} *[:|]? *{_T}", text)  # 时间写在「START」的后面还是前面
    clock = lambda word: sorted(set(map(_time, re.findall(rf"(?i){word} *[:|]? *{_T}" if after else rf"(?i){_T} *{word}", text))))
    start, place = clock(_START), re.search(r"(?im)^\W*(?:venue|地[點点]|[場场]地|[會会][場场])\s*:[^\S\n]*(.*)\n?([^\n:]*)$", text)
    where = (place[1].strip() or place[2].strip()) if place else ""
    if len(start) > 1:
        return None
    if not day or not start or day > (dt.date.fromisoformat(today) + dt.timedelta(days=367)).isoformat():  # 一年以后的，多半是把年份写在了前面
        raise ValueError("日期或开演时间读不出来")
    eve = lambda t: x if t < "12:00" and (x := f"{int(t[:2]) + 12}{t[2:]}") <= start[0] else t  # 「Open 7:00｜Start 7:30pm」：入场也是晚上
    doors = {"VIP" if (a or d)[0] in "vV" else "普通票": t for a, b, c, d in _DOOR.findall(text) if (t := eve(_time(b or c))) <= start[0]}
    opens = [*doors.values(), *(t for t in map(eve, clock(_OPEN)) if t <= start[0])]
    y, mo, d = day.split("-")
    return {"date": day, "alt": f"{y}-{d}-{mo}" if d < "13" and not _WEEK.search(line) else None, "start": start[0], "open": min(opens, default=None), "doors": doors, "names": guests(text), "say": bill(text)[1],
            "venue": "" if _MAIL.search(where) else where, "away": far(where, title)}


def star(title: str) -> list[str]:
    """「音羽ゆあ2027初生誕祭「…」」→ 音羽ゆあ。「合同」「三人」「1月」不是谁的名字。"""
    s = re.sub(r"[「『【《(][^」』】》)]*[」』】》)]|20\d\d年?|合同|[聯联]合", " ", unicodedata.normalize("NFKC", title))
    m = re.match(r"(?i)\s*([^\s|:]{2,16}?)\s*(?:初|\d+(?:st|nd|rd|th))?\W{0,2}(?:生誕|生诞|生日|birthday)", s)
    return [n for n in re.split(r"[&+×]", m[1]) if n and not re.fullmatch(r"(?:[\d一二三四五六七八九十]+月[組组]?|[\d一二三四五六七八九十兩两雙双]+人|全[員员]|メンバー)", n)] if m else []


def heads(title: str) -> list[str]:
    """演出名里的主角：寿星，或者去掉「1周年」「LIVE」这些以后剩下的字。"""
    s = unicodedata.normalize("NFKC", title)
    find = lambda s: re.findall(r"[a-z][a-z0-9!.'♡☆★*-]{2,}|[\u3040-\u30ff\u4e00-\u9fff々]{2,}", _BLANK.sub(" ", s), re.I)
    return star(s) or find(re.sub(r"[「『【《(][^」』】》)]*[」』】》)]", " ", s)) or find(s)


def poster(goods: list[tuple[str, list[dict]]], old: str = "") -> str:
    """几种票共用的那张是海报；每种票自己的那张是票种图，都是正方形。只剩一种票的，上次认出的那张还在就用它，不然取不是正方形的那张。"""
    pics = [(k, i) for k, images in goods for i in images if i["src"].startswith(PIC)]
    tall = lambda i: any(a != b for a, b in re.findall(r"-(\d+)x(\d+)\.\w+ ", i.get("srcset") or ""))
    kinds = {}
    for k, i in pics:
        kinds.setdefault(i["src"], set()).add(k)
    return next((i["src"] for _, i in pics if len(kinds[i["src"]]) > 1), None) or (old if old in kinds else "") or next((i["src"] for _, i in pics if tall(i)), "")


class Desk:
    """整理好的场次放在 store 的 meta 里：hk 是场次，hk-id 是编号。"""

    def __init__(self, store: Store, book: Path = Path(__file__).with_name("hk.json")):
        self.store, b = store, json.loads(book.read_text("utf-8"))
        self.hosts, self.shows = {norm_name(h) for h in b["hosts"]}, b["shows"]
        self.groups = {norm_name(n): (g[0], g[1], g[2]) for g in b["groups"] for n in (g[0], *g[3:])}
        self.book = json.loads(store.meta("hub-hk") or "{}")  # 资料站名册里香港的团和个人：名字 → 编号
        self.weibo = set(b.get("weibo", ()))  # 在微博也有主页的港台团体
        self.pages = json.loads(store.meta("hk-page") or "{}")  # 购票页上读到的：核对过的场次记着页面上新写的几项，「pk:」开头的是商店里自己找到的整场，「hz:」开头的是售票站上写着延期的那场原来是哪天
        self.bad = self.shut = ""  # 售票站、商店这一遍出了什么错
        self.same = []  # 同一场在两处的编号

    # ---- 认团
    def team(self, name: str) -> tuple[str, str, str]:
        name = tidy(re.split(r"\s*[@＠]", name)[0]).strip(" 、/")
        return self.groups.get(norm_name(name)) or (name, self.book.get(norm_name(name), ""), "")

    def his(self, x: dict, old: list[str] = ()) -> bool:
        """男团的场次：演出名写着，说明里写着主角或主办是男团，或者请的一半是男团。认得的女团自己的专场，男嘉宾不过半的照收。old：上次的阵容，这次少了一半以上的是没读全，不看名单。"""
        title, names = norm_name(x["title"]), [re.split("[@＠]", n)[-1] for n in x["names"]]
        t, say = (_ACT.sub("", x[k]) for k in ("title", "say"))
        boys = [norm_name(re.sub(r"[(（].*", "", n)) for n in names if is_other(names=[n], title=_ACT.sub("", n)) or men(n) or _MARK.search(n)]
        ours = {g for g in self.groups if g in title}
        hers = [n for n in map(norm_name, names) if n in self.groups and n not in boys]
        most = len(hers) > 1 and len(hers) * 2 > len(names)  # 请的多半是认得的女团
        own = any(norm_name(re.split(r"(?i)feat\.?|with|嘉[賓宾]|ゲスト|guest", x["title"])[0]).startswith(g) for g in ours if len(g) > 1)  # 演出名开头就是认得的女团
        if most or own:
            t, say = _SKIN.sub("", t), _SKIN.sub("", say)
        elif _LAD.search(t) and not _LASS.search(t) or len(hers) * 2 <= len(names) and (_CAST.search(say) or any(re.match(rf"{_BOY}[\s:]", n, re.I) for n in names)):  # 「出演：男團 甲、乙、丙」：后面几个也是
            return True
        lead = "|".join(re.escape(w) + "(?![a-z])" * w[-1].isascii() for w in heads(x["title"]) if not any(norm_name(w) in g for g in ours))
        # 「男子組合 BLAZE」「BLAZE 係香港男團」：说的正好是演出名里的那位
        named = lead and re.search(rf"(?i){_BOY}[^\w\n。!?,;、×&+]*(?:[^\n,。]{{1,16}}?(?:成[員员]|メンバー)[^\w\n]*)?(?:{lead})|(?<![a-z])(?:{lead}){_BIO}{_BOY}(?![^\w\n]*(?!live)[a-z\u3040-\u30ff])", f"{t}\n{say}")
        if named or is_overground(x["title"]) or is_other(title=t):
            return True
        if {norm_name(n) for n in [*names, *x["brands"], *star(x["title"])]} & ours and not any(b and b in title for b in boys) and len(boys) * 2 <= len(names) + 1:  # 寿星、女团自己常常没写进名单，多算一位
            return False
        return men(t) or bool(_HELD.search(say) or not star(x["title"]) and _ALL.search(say)) or len(names) * 2 >= len(old) and 0 < len(names) <= len(boys) * 2

    def ours(self, host: str, names: list[str]) -> bool:
        """主办核对过，或者出演的团有三分之一核对过。"""
        return norm_name(host) in self.hosts or sum(norm_name(n) in self.groups for n in names) * 3 >= max(1, len(names))

    def make(self, slug: str, title: str, date: str, open_: str | None, start: str | None, venue: str, prices: list[dict], lineup: list[str], url: str, shop: str, host: str, hint: str = "", status: str | None = None, end: str | None = None) -> dict:
        teams = list(dict.fromkeys(self.team(n) for n in lineup if n.strip()))
        room = bool(re.search(r"(?i)chamame|茶豆", venue))
        mailed = not venue or re.search(r"[電电]郵|邮件|email", venue, re.I)
        title, day = tidy(title), re.search(r"(?i)\s*[-–|]?\s*(day)\s*(\d)\b", title)
        return {"slug": slug, "title": tidy(re.sub(r"[《【(\[]\s*[》】)\]]", " ", title.replace(day[0], ""))) if day else title, "day": f"DAY{day[2]}" if day else None, "date": date, "open": open_, "start": start, "end": end, "city": "香港",
                "venue": ROOM if room else None if mailed else tidy(venue), "spot": None, "prices": prices, "lineup": [t[0] for t in teams], "ticket_url": url, "ticket_hint": hint or (MAIL if mailed and not room else None), "shop": shop,
                "status": status, "tags": [], "detail_url": None, "sources": [{"kind": "主催", "author": tidy(host), "url": url, "at": "", "delay": 0}], "starred": False, "poster": "", "card": "",
                "slugs": {t[0]: t[1] for t in teams if t[1]}, "ig": {t[0]: f"https://www.instagram.com/{t[2]}/" for t in teams if t[2]}}

    # ---- 售票站
    def hz(self, old: dict[str, dict], today: str) -> list[dict]:
        page = _get(f"{HZ}/events").replace('\\"', '"')
        when = {p: (dt.datetime.fromisoformat(t[:19]) + dt.timedelta(hours=8)).date().isoformat() for p, t in re.findall(r'"event_path":"([\w%-]+)".{0,600}?"event_start_date":"([\d:T-]+)', page)}
        if not when:
            raise ValueError("列表读不懂")
        todo = [p for p, d in when.items() if d >= today] + [s[3:] for s in old if s[3:] not in when]

        def one(p: str) -> dict | None:
            try:
                m = re.search(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", _get(f"{HZ}/events/{p}"))
                return self.hz_event(p, json.loads(m[1]), old.get(f"hz:{p}")) if m else None
            except Exception as ex:
                log.warning("香港场次没读到：%s", type(ex).__name__)
                return old.get(f"hz:{p}")
        with ThreadPoolExecutor(3) as pool:
            return [e for e in pool.map(one, todo[:20]) if e]

    def hz_event(self, path: str, d: dict, was: dict | None = None) -> dict | None:
        names, host = [p["name"] for p in d.get("performer") or [] if p.get("name")], (d.get("organizer") or {}).get("name") or ""
        title, where, slug, day = unicodedata.normalize("NFKC", html.unescape(d["name"])), (d.get("location") or {}).get("name") or "", f"hz:{path}", d["startDate"][:10]
        status, title = next((k for k in ("cancelled", "postponed") if (d.get("eventStatus") or "").lower().endswith(k)), None) or state(title, ""), _TAG.sub("", title).strip() or title
        if self.his({"title": title, "names": names, "brands": [], "say": ""}) or not self.ours(host, names) or meet(tidy(title)) or far(where, title):
            return None
        if (m := re.match(r"(.{1,12}?)\s*(?:20\d\d)?\s*初?(?:生誕|生诞|生日)", tidy(title))) and norm_name(m[1]) in self.groups and self.team(m[1]) not in map(self.team, names):
            names.insert(0, m[1])  # 出演名单里常常只写嘉宾，寿星在演出名里
        if norm_name(host) == norm_name(HOST) and not any(norm_name(n) in self.groups for n in names):  # Peacock 也办别的演出，跟商店里一样，要有认得的团
            return None
        clock = lambda t: t[:16] if t else ""
        prices = [{"name": ticket(o["name"]), "price": int(o["price"]), "cur": "HK$", "from": clock(o.get("validFrom")), "to": clock(o.get("validThrough")), **({"out": 1} if (o.get("availability") or "").endswith("SoldOut") else {})}
                  for o in d.get("offers") or [] if o.get("price") is not None]
        if status == "postponed":  # 换上新日子以后就是照常，记着原来是哪天
            late = self.pages.get(slug, {}).get("late") or (was or {}).get("date") or day
            self.pages[slug], status = {"date": day, "late": late}, status if day == late else None
        else:
            self.pages.pop(slug, None)
        made = self.make(slug, title, day, _time((d.get("doorTime") or "")[10:]), _time(d["startDate"][10:]), where, prices, names, f"{HZ}/events/{path}", "Hz Event", host, status=status)
        art = d.get("image")
        return made | ({"poster": art, "card": art} if isinstance(art, str) and art.startswith(IMG) else {})

    # ---- Peacock 的商店
    def good(self, p: dict, today: str) -> dict | None:
        """一件商品是哪一场的什么票。周边、摄影券、见面会、签售、试放的商品和过期的不要；读不懂的报错。"""
        name, text, till = unicodedata.normalize("NFKC", html.unescape(p["name"])), flat(plain(p["description"])), ""
        if (m := _TAG.match(name)) and (_KINDS.match(rest := name[m.end():]) or _OTHER.match(rest) or not _KINDS.match(name)):  # 「【延期】《VIP》音羽…」
            name = rest + m[0]
        m = _KINDS.match(name) or _OTHER.match(name)
        if m and not _TICK.search(m[1]) and (_STAGE.search(m[1]) or m.re is _OTHER and (len(m[1]) > 12 or norm_name(name) in norm_name(text))):  # 「《新春祭》2027」、说明里也这样写的，是演出名
            m = None
        kind, title = m[1] if m else "", re.sub(r"^\s*\d{1,2}/\d{1,2}\s+", "", name[m.end():] if m else name).strip()
        if re.search(r"(?i)[攝摄撮]影|photo", kind) or re.search(r"(?i)\(copy\)|^\W*test|オフ会|off\s?[會会]|集資", title) or meet(title):
            return None
        if not (got := notice(text, today, title)):
            return None
        if m := re.search(rf"截止日期\s*[為为]?\s*(\d{{1,2}})/(\d{{1,2}})/(20\d\d)\s*{_T}?", text):
            till = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}T{_time(m[4]) or '23:59'}"
        door = re.search(r"[現现][場场埸][門门]票[為为]?\s*\$\s*(\d{1,3}(?:,\d{3})+|\d+)", text)
        fee = int(p["prices"]["price"]) // 10 ** p["prices"]["currency_minor_unit"]
        one = re.search(_OFF, kind, re.I) or (m := re.search(f"(?:{_TIX}){_GAP}(?:{_OFF})", title, re.I)) and (not m[1] or ticket(m[1]) == ticket(kind or "普通票"))  # 取消写在哪种票上，就只是那种票不卖了；不然是整场不办了
        status, title = state(title, text), _TAG.sub("", title).strip() or title
        kind = ticket(re.sub(rf"(?i)\s*票?\s*(?:{_OFF}|{_LATE})", "", kind)) or "普通票"
        return {**got, "title": title, "lineup": got["names"], "status": status, "ids": {str(p["id"]): got["date"]}, "links": [p["permalink"]], "brands": [b["name"] for b in p.get("brands") or []],
                "goods": [(kind, p["images"])], "prices": [[kind, fee, till if till[:10] <= got["date"] else "", int(bool(one) or not p["is_in_stock"])]], "door": int(door[1].replace(",", "")) if door else 0}

    def shop(self, today: str) -> None:
        """商店里在卖的场次。登记过的那场跟着更新，编号不变；没登记过的，有核对过的团出演才收。"""
        goods, read, lost = {str(p["id"]): p for p in json.loads(_get(GOODS))}, [], set()
        for i in sorted(goods, key=int):
            try:
                read += filter(None, [self.good(goods[i], today)])
            except (AttributeError, KeyError, TypeError, ValueError):
                lost.add(i)
        if not goods or lost and not read:
            raise ValueError("商品列表读不懂")
        known = [{**s, **self.pages.get(s["slug"], {})} for s in self.shows] + [o for k, o in self.pages.items() if k.startswith("pk:")]
        had = {i for o in known if o["date"] >= today for i in o.get("ids", ())} & goods.keys()
        found, shows, done, book, at = [], [], set(), {s["slug"]: s for s in self.shows}, now().isoformat()[:16]
        gone = lambda o: bool(o.get("ids")) and not goods.keys() & o["ids"].keys() and (len(goods) < FULL or min(map(int, goods)) < min(map(int, o["ids"])))  # 撤下了。列满了的，比最旧那件还旧的看不到，不算
        for e in read:
            self.turn(e, known + [o for o in read if not o["alt"]])
            if x := next((x for x in found if same_event(x, e)), None):  # VIP、Normal 是同一场的两件商品
                self.join(x, e)
            else:
                found.append(e)
        for x in found:
            if xs := next((xs for xs in shows if all(self.pair(o, x) for o in xs)), None):
                xs.append(x)
            else:
                shows.append([x])
        for xs in shows:
            ids, who = [i for x in xs for i in x["ids"]], star(xs[0]["title"])
            left = {k: {**book.get(k, {}), **self.pages.get(k, {})} for k in [*book, *(k for k in self.pages if k.startswith("pk:"))] if k not in done}
            rules = (lambda k, o: k in book and any(self.fits(book[k], x) for x in xs),
                     lambda k, o: who and who == star(o["title"]) and o["date"] >= today and gone(o),  # 同一位的生诞，原来的商品全撤了：是撤了重新上架
                     lambda k, o: k not in book and o["ids"].keys() & ids,
                     lambda k, o: k not in book and any(same_event(o, x) for x in xs))
            k = next((k for f in rules for k, o in left.items() if f(k, o)), None) or next((f"pk:{i}" for i in ids if f"pk:{i}" not in self.pages), f"pk:{ids[0]}")
            s, slug, was = book.get(k), f"my:{k}" if k in book else k, self.pages.get(k, {})
            if any(x["away"] for x in xs) or not s and any(self.his(x, was.get("lineup", ())) for x in xs):  # 看出是外地的、男团的：自己收进来过的那一场也撤下
                if not s and (was.get("ids", {}).keys() & ids or was.get("date") in [x["date"] for x in xs]):
                    del self.pages[k]
                continue
            if not (x := self.agree(xs, {**(s or {}), **was})) or not s and not self.idols(x, was):
                continue
            rows = sorted(zip(x["links"], x["prices"]), key=lambda r: not live(r[1], at))  # 同名的票，先看还在卖的那件
            x["shop"], x["art"], x["url"] = "Peacock", poster(x["goods"], was.get("art", "")), next((u for u, p in rows if p[0] == "普通票"), rows[0][0])
            x["prices"] = [next(p for _, p in rows if p[0] == n) for n in dict.fromkeys(p[0] for p in x["prices"])] + ([["当日票", x["door"]]] if x["door"] else [])
            self.pages[k] = self.wear(s, x) if s else {"open": None, "venue": "", **self.put(was, x), "slug": k, "host": HOST, "title": x["title"], "lineup": x["lineup"]}
            done.add(k)
            for n in [n for n, o in self.pages.items() if n.startswith("pk:") and n != k and o["ids"].keys() & ids]:  # 这几件商品归了这一场；一件都不剩的那条，是日期写错时多出来的
                self.pages[n]["ids"] = {i: d for i, d in self.pages[n]["ids"].items() if i not in ids}
                if not self.pages[n]["ids"]:
                    del self.pages[n]
                    self.same.append((slug, n))
        for o in self.pages.values():  # 下架了的买不到了，场次留到演完
            if gone(o):
                o["prices"] = [p if p[0] == "当日票" else [p[0], p[1], min(p[2] or at, at), *p[3:]] for p in o["prices"]]
        if had & lost and not had & {i for e in read for i in e["ids"]}:
            raise ValueError("在卖的几场都读不懂了")

    @staticmethod
    def turn(e: dict, known: list[dict]) -> None:
        """没写星期的日期，日和月对调过来正好是认得的那一场：是写反了。"""
        if e["alt"] and not any(same_event(e, o) for o in known if o is not e) and any(same_event({**e, "date": e["alt"]}, o) for o in known if o is not e):
            e["date"] = e["alt"]
            if "ids" in e:
                e["ids"] = dict.fromkeys(e["ids"], e["alt"])

    @staticmethod
    def join(x: dict, e: dict) -> None:
        """两件商品是同一场，合成一条。"""
        for k in ("links", "brands", "goods", "prices"):
            x[k] += e[k]
        for k in ("ids", "doors"):
            x[k] = {**x[k], **e[k]}
        x |= {"open": min(filter(None, (x["open"], e["open"])), default=None), "venue": x["venue"] or e["venue"], "names": list(dict.fromkeys(x["names"] + e["names"])), "door": x["door"] or e["door"], "status": min(filter(None, (x["status"], e["status"])), default=None), "say": f"{x['say']}\n{e['say']}", "away": x["away"] or e["away"]}

    @staticmethod
    def pair(x: dict, e: dict) -> bool:
        """演出名或寿星一样、只差日期，票又正好是一套（VIP 和普通票）：是同一场，店里有一件没改过来。"""
        same = any(a and a == b for a, b in ((f(x["title"]), f(e["title"])) for f in (norm_name, star)))
        return same and x["away"] == e["away"] and (x["status"] == "cancelled") == (e["status"] == "cancelled") and not {p[0] for p in x["prices"]} & {p[0] for p in e["prices"]}

    def agree(self, xs: list[dict], was: dict) -> dict | None:
        """几件商品写的日期不一样，算哪一天。买不到的那件没人去改，不看它；还在卖的几件没改成一样以前，照原来的日期，过了一整天还不一样才照改过的那件。原来没有这一场的，等它们一样了再收。"""
        x, at = xs[0], now().isoformat()[:16]
        if len(xs) > 1:
            sale = [x for x in xs if any(live(p, at) for p in x["prices"])] or xs
            new = [x for x in sale if any(was.get("ids", {}).get(i, x["date"]) != x["date"] for i in x["ids"])]
            if len(sale) > 1:
                since = was.get("split") or at
                if len(new) == 1 and since <= (now() - dt.timedelta(days=1)).isoformat()[:16]:
                    sale = new
                elif sale := [x for x in sale if x["date"] == was.get("date")]:
                    sale[0]["split"] = since if new else None
            if not sale:
                return None
            x, ids = sale[0], sale[0]["ids"]
            for o in xs:
                if o is not x:
                    self.join(x, o)
            x["ids"] = ids  # 日期不一样的那件，还记着它原来写的日期
        return x

    def idols(self, x: dict, was: dict) -> bool:
        """这一场有没有认得的团，顺便把阵容补全：寿星和团名常常只写在演出名里。嘉宾没读到的、一下子少了一半以上的，阵容照上次的。已经收下的照样更新；嘉宾一个都不认得的生诞，看商品挂着哪个团。"""
        known = lambda n: norm_name(n) in self.groups
        title, brands, old = norm_name(x["title"]), list(dict.fromkeys(x["brands"])), was.get("lineup", [])
        names = x["names"] + [g for n in x["names"] for g in re.split(r"\s*@\s*", n)[1:]]
        x["lineup"] = list(dict.fromkeys(self.team(n)[0] for n in [*star(x["title"]), *(b for b in brands if norm_name(b) in title), *(x["names"] or brands)]))
        if old and (not x["names"] or len(x["lineup"]) * 2 < len(old)):
            x["lineup"] = old
        return bool(x["lineup"]) and self.ours(HOST, x["names"]) and (bool(was) or any(map(known, [*names, *x["lineup"]])) or bool(star(x["title"])) and any(map(known, brands)) and not men(x["say"]))

    # ---- 核对过的
    def fits(self, s: dict, x: dict) -> bool:
        """购票页说的是不是登记的这一场。改了日子的，要还没演、演出名对得上，商品也得是上次认过的，或者网址就是登记的那个、只登记过一场。"""
        was, path = self.pages.get(s["slug"], {}), lambda u: unquote(u).rstrip("/")
        mine, e = bool({path(s["url"]), path(was.get("url", s["url"]))} & set(map(path, x["links"]))), {**s, **was}
        if e["date"] == x["date"]:
            return mine or same_event(e, x)
        blank = {"date": x["date"], "open": None, "start": None}
        return bool(was.get("ids", {}).keys() & x.get("ids", {}).keys() or mine and sum(o["url"] == s["url"] for o in self.shows) == 1) and min(e["date"], x["date"]) >= now().date().isoformat() and same_event({**e, **blank}, {**x, **blank})

    @staticmethod
    def put(was: dict, x: dict, venue: str = "", note: str = "") -> dict:
        """换上购票页上这次写的，没写的照旧。写着延期的，日子换成新的以后就是照常；late 是说延期时原来的日子。VIP 和普通票不是同时入场的，写清楚。venue、note：登记时写的场地和提示；提示里的入场时间，页面上读到过的就听页面的。"""
        out = {**was, **{k: x[k] for k in ("date", "open", "start", "venue", "prices", "url", "shop", "art") if x.get(k)}, "status": x.get("status")}
        if x.get("ids"):
            out["ids"] = {**was.get("ids", {}), **x["ids"]}  # 撤下的那件也记着：换个日期重新上架，还是这一场
        if x["open"]:
            kept = {k: t for k, t in was.get("doors", {}).items() if k not in [p[0] for p in x.get("prices", ())]} if x["doors"] and x["start"] == was.get("start") else {}  # 撤掉的那种票，入场时间也照上次的
            out["doors"] = {**kept, **x["doors"]}
            out["open"] = min(x["open"], *out["doors"].values()) if out["doors"] else x["open"]
        d, place, where = out.get("doors", {}), out.get("venue") or venue, re.compile("地点|通知")
        hint = [f"{k} {d[n]} 入场" for k, n in (("VIP 票", "VIP"), ("普通票", "普通票"))] if len(set(d.values())) > 1 else []
        hint += [n for n in note.split("，") if n and not ("doors" in out and re.search(r"\d:\d\d 入场", n) or out.get("venue") and where.search(n))]
        late = (was.get("late") or was.get("date") or x["date"]) if x.get("status") == "postponed" else None
        if late and x["date"] != late:
            out["status"] = None
        out |= {"split": x.get("split"), "late": late, "hint": "，".join(hint + [MAIL] * bool(hint and not place and not where.search("".join(hint))))}
        return {k: v for k, v in out.items() if v or k not in ("split", "late")}

    def wear(self, s: dict, x: dict) -> dict:
        """登记过的一场，换上购票页上写的。阵容上次页面上还有、这次没了的，是不来了。"""
        was = self.pages.get(s["slug"], {})
        out = self.put({"date": s["date"], **was}, x, s["venue"], s.get("hint", ""))
        on = list(dict.fromkeys(next((b for b in s["lineup"] if self.twin(b, n)), self.team(n)[0]) for n in x["names"]))
        if on and len(on) * 2 >= len(was.get("on", ())):
            off = sorted({*was.get("on", ()), *was.get("off", ())} - set(on))
            out |= {"on": on, "off": off, "lineup": [n for n in s["lineup"] if n not in off] + [n for n in on if n not in s["lineup"]]}
        return out

    def twin(self, a: str, b: str) -> bool:
        """两种写法是不是同一位：「星宮ひめ」和「星宮hime」，姓一样，名字一边是假名、一边是罗马字。"""
        a, b = (norm_name(self.team(n)[0]) for n in (a, b))
        m = re.match(r"[\u4e00-\u9fff]{2,}", a)
        x, y = (a[m.end():], b[m.end():]) if m and b.startswith(m[0]) else ("", "")
        return a == b or bool(x and y) and x.isascii() != y.isascii()

    def forms(self, today: str) -> None:
        """别处的购票页，不登录就能看的照着更新；要登录的、读不到的跳过，留着原来的。"""
        todo, stop = {}, time.time() + 20
        for s in self.shows:
            if self.pages.get(s["slug"], s).get("date", s["date"]) >= today and not s["url"].startswith((PEA, HZ)):
                todo.setdefault(s["url"], []).append(s)

        def one(url: str) -> dict | None:
            try:
                page = _get(url) if time.time() < stop else ""
                title, text = (html.unescape(m[1]) if (m := re.search(rf'<meta[^>]+property="og:{k}"[^>]+content="([^"]*)"', page)) else "" for k in ("title", "description"))
                return {**x, "title": _TAG.sub("", title), "status": state(title, flat(text)), "lineup": x["names"], "links": [url]} if (x := notice(text, today, title)) and not x["away"] else None
            except Exception as ex:
                log.debug("购票页没读到：%s", type(ex).__name__)
                return None
        with ThreadPoolExecutor(3) as pool:
            for (url, shows), x in zip(todo.items(), pool.map(one, todo)):
                for s in shows if x else ():
                    self.turn(e := {**x}, [{**s, **self.pages.get(s["slug"], {})}])
                    if self.fits(s, e):
                        self.pages[s["slug"]] = self.wear(s, e)

    def listed(self) -> list[dict]:
        out = []
        for s in [{**s, **self.pages.get(s["slug"], {}), "slug": f"my:{s['slug']}"} for s in self.shows] + [o for k, o in self.pages.items() if k.startswith("pk:")]:
            prices = [{"name": n, "price": p, "cur": "HK$", "from": s["date"] if n == "当日票" else "", "to": to[0] if to else "", **({"out": 1} if any(to[1:]) else {})} for n, p, *to in s["prices"]]
            e = self.make(s["slug"], s["title"], s["date"], s["open"], s["start"], s["venue"], prices, s["lineup"], s["url"], s.get("shop", "Google 表单"), s["host"], hint=s.get("hint", ""), status=s.get("status"), end=s.get("end"))
            out.append({**e, "poster": s.get("art", ""), "card": s.get("art", "")})
        return out

    def refresh(self) -> int:
        """读一遍，返回有几场是新的或者变了。售票站读不到，就用上次的。"""
        had = json.loads(self.store.meta("hk") or "{}").get("events", [])
        old, today = {e["slug"]: e for e in had}, (now() - dt.timedelta(days=1)).date().isoformat()
        fresh = {s: e for s, e in old.items() if e["date"] >= today and s.startswith("hz:")}
        try:
            rows = self.hz(fresh, today)
        except Exception as ex:
            log.warning("香港场次没读到：%s", type(ex).__name__)
            self.bad = type(ex).__name__
            rows = list(fresh.values())
        try:
            self.shop(today)
        except (OSError, HTTPException, Blocked) as ex:  # 场次照上次的
            code = getattr(ex, "code", 0)
            self.shut = f"{'地址没有了，可能改版了' if code in (404, 410) else '连不上'}：{f'HTTP {code}' if code else str(ex) if isinstance(ex, Blocked) else type(ex).__name__}"
            log.warning("Peacock 商店%s", self.shut)
        except Exception as ex:
            self.shut = f"读不懂，可能改版了：{type(ex).__name__}"
            log.warning("Peacock 商店%s", self.shut)
        self.forms(today)
        for e in self.listed():
            if not (x := next((x for x in rows if same_event(e, x)), None)):
                rows.append(e)
                continue
            self.same.append((x["slug"], e["slug"]))
            if not x["poster"]:
                x |= {"poster": e["poster"], "card": e["card"]}
        booked = {s["slug"]: s["date"] for s in self.shows}  # 改早了的场次，登记的日期还没到就先记着，不然演完又照登记的冒出来
        self.store.meta("hk-page", json.dumps({k: o for k, o in self.pages.items() if max(o.get("date", today), booked.get(k, "")) >= today}, ensure_ascii=False, separators=(",", ":")))
        nums, born = json.loads(self.store.meta("hk-id") or "{}"), (now() - dt.timedelta(days=0 if had else 2)).isoformat(timespec="seconds")  # 第一次整张导入的，不算新增
        new, seen, out = lambda: 1 + max(nums.values(), default=FIRST - 1), {e["id"]: e["first_seen"] for e in had}, []
        for a, b in self.same:  # 换了来源的同一场（原来是 b，现在放的是 a），编号照旧，不会又当成新场次
            if a not in old and b in nums and (b in old or a not in nums):
                nums[a] = nums[b]
            nums.setdefault(b, nums.setdefault(a, new()))
        for e in sorted(rows, key=lambda e: (e["slug"] not in old, e["date"], e["slug"])):
            if e["date"] >= today:
                if nums.get(e["slug"]) in (None, *(o["id"] for o in out)):
                    nums[e["slug"]] = new()
                n = nums[e["slug"]]
                out.append({**e, "id": n, "first_seen": old.get(e["slug"], {}).get("first_seen") or seen.get(n, born)})
        out.sort(key=lambda e: (e["date"], e["slug"]))
        self.store.meta("hk-id", json.dumps(nums, ensure_ascii=False))
        self.store.meta("hk", json.dumps({"events": out}, ensure_ascii=False, separators=(",", ":")))
        return sum(old.get(e["slug"]) != e for e in out)

    def shopped(self) -> int:
        """商店单独记一笔：售票站好好的，也看得出商店已经一整天没读成了。"""
        if self.shut:
            raise OSError(self.shut)
        return sum(k.startswith("pk:") for k in self.pages)


def today(e: dict) -> dict:
    """票价按现在算：停售的种类不列，全停了就说售罄。"""
    at = now().isoformat()[:16]
    left = [p for p in e["prices"] if not p.get("to") or p["to"] >= at]
    live = [p for p in left if not p.get("out")]
    on = [p for p in live if p.get("from", "") <= at] or [{}] * e.get("live", 0)  # live：在售，票价要到购票页看
    pre = [p for p in live if p not in on and p["name"] != "当日票"]
    gone = bool(e["prices"]) and not on and not pre
    door = [p for p in left if p["name"] == "当日票" and not p.get("out")]
    shown = live or left or e["prices"]
    hint = "，".join(x for x in ("预售已截止" if gone and (door or not any(p.get("out") for p in e["prices"])) else "已售罄" if gone else "", e.get("ticket_hint") or "") if x)
    return {**e, "prices": [{k: p[k] for k in ("name", "price", "cur")} for p in shown], "on_sale": bool(on) or gone, "sale_at": min(p["from"] for p in pre) if pre and not on else None, "sell": int(bool(on)), "ticket_hint": hint or None}
