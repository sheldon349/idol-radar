"""一个团有谁，哪天谁来。"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import re
import time
import unicodedata
import zlib
from collections import Counter
from pathlib import Path

from .cameo import SONGS, invited, pairs
from .debut import said as first_day
from .parser import CITIES, _homes, billed, born, clean_group, close_up, days_off, fete, find_city, in_time, is_other, is_overground, mall_only, norm_name, one_night, outings, short_day, tighten, trip_rows, vowed
from .pics import notes, words
from .sources import Blocked, Locked
from .store import now
from .tt import _MANY, _SOLO, tonight, tt_rows, whose
from .who import _OFFICIAL, _ONE, _RUN, _bare, _fans, _key, star

# 应援色：爱心、说法 → 网页上写的颜色
HEARTS = {"❤": "红", "♥": "红", "🧡": "橙", "💛": "黄", "💚": "绿", "💙": "蓝", "🩵": "水", "💜": "紫", "🩷": "粉", "💗": "粉", "💖": "粉", "💕": "粉", "🤍": "白", "🖤": "黑", "🩶": "灰", "🤎": "棕"}
HEXES = {"红": "#ee5566", "橙": "#ff9a4d", "黄": "#ffd147", "绿": "#6fcf86", "蓝": "#4c78e8", "水": "#62cfe6", "紫": "#a67be0", "粉": "#f78fbf", "白": "#f4f2f7", "黑": "#5a4450", "灰": "#a9a7b3", "棕": "#a9785a",
         "银": "#c9ced8", "金": "#e6bd4f", "青": "#3fbfb0"}
_NAMED = [("水", "水蓝|浅蓝|天蓝|淡蓝|海盐蓝|冰蓝|冰川蓝|婴儿蓝|水|湖蓝|天空"), ("粉", "[草莓桃樱花玫蜜嫩浅果奶]*粉|桃|樱花?|(?<![红黑蓝白紫黄绿橙金银])玫瑰"), ("紫", "雪青|丁香|香芋|薰衣草|葡萄|[深浅淡]*紫"), ("红", "珊瑚珠?|酒红|草莓红|玫红|[赤朱绯]|红"), ("绿", "薄荷|抹茶|牛油果|[青深浅草嫩]*绿"), ("蓝", "绀青?|藏青|靛青?"), ("青", "浅葱|水浅葱|蒂芙尼蓝?|青"),
          ("黄", "奶黄|柠檬|鹅黄|黄"), ("橙", "橘|橙|蜜柑"), ("白", "棉花白|奶白|白|雪"), ("黑", "黑|玄"), ("蓝", "[深宝海]*蓝"), ("灰", "灰"), ("银", "银"), ("金", "金"), ("棕", "棕|咖啡|巧克力")]
_C = r"[\u4e00-\u9fff]{0,3}?[赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]"
_SAID = re.compile(rf"({_C})色?系?[^\s担的,，。赤红粉橙橘黄绿青蓝紫白黑灰]{{0,4}}?担(?:当|(?=\W|$))|" r"(?:^|[|丨/,，·\s])\W{0,3}(?!担当|应援|代表|印象)([\u4e00-\u9fff]{1,3}色)(?=\W|$)|(?:(?:担当|应援|代表|成员|印象)(?:色|颜色|カラー)?|(?<![A-Za-z])[Cc]olou?r(?=\s*[::]))\s*[::丨|]?\s*" rf"(?:(?:(?![{''.join(HEARTS)}])[^\w\s]\u200d?){{1,4}}\s*(?=(?!担当|应援|代表|印象|成员)[\u4e00-\u9fff]{{1,4}}?(?<!担)(?:色|\W|$)))?" r"([\u4e00-\u9fff]{1,5}|[^\w\s])|([\u4e00-\u9fff]{1,3})色担")

_FAN = re.compile(r"应援|后援|粉丝|[单激]推|bot|图站|招募|制作人|经纪|运营|staff|切录|纪念号|字幕|超话|动漫社|单推人|的狗$|的猫$|备用|小号|日常号", re.I)
_CREW = re.compile(r"博物|古董|工作室|手游|图频|偶像厨|只是.{0,8}(?:ota|粉丝)|(?:单|激|主)推[::]|普通ota|现役ota|不婚|摄影|coser(?!.*成员)", re.I)
_GONE = re.compile(r"毕业(?!SP|公演)|卒业|引退|已退[团圈]|退团|幕を閉じ|终止活动|停止活动|活动结束|(?<!午)前(?!线|往|进|世|台|排|方).{0,8}成员|旅程就?到这里|求职中|不做地偶|已?离开(?!了?这)|元(?!气|旦|宵).{0,8}(?:メンバー|成员)|已离[团队]|不再担任")
_NO_DM = re.compile(r"(?:dm|私信).{0,8}?(?:不[会能回]|🚫|只看|会看|允许|禁|関閉|关闭|無法|无法)|(?:🚫|禁止?)\s*dm", re.I)  # 「DM会看不回」是偶像才写的
_IN = re.compile(r"成员|担当|所属|研修生|偶像|\bdm\b|私信|特典", re.I)


_ENGLISH = {"red": "红", "orange": "橙", "yellow": "黄", "green": "绿", "blue": "蓝", "purple": "紫", "violet": "紫", "pink": "粉", "white": "白", "black": "黑", "gray": "灰", "grey": "灰", "silver": "银", "gold": "金"}
_WORDS_JP = {"ピンク": "粉", "ローズ": "粉", "レッド": "红", "オレンジ": "橙", "イエロー": "黄", "グリーン": "绿", "ミント": "绿", "ブルー": "蓝", "スカイブルー": "水", "アイスブルー": "水", "ライトブルー": "水", "パープル": "紫", "バイオレット": "紫", "ラベンダー": "紫", "ホワイト": "白", "ブラック": "黑", "グレー": "灰", "シルバー": "银", "ゴールド": "金",
         "空色": "水", "みずいろ": "水", "ももいろ": "粉", "きいろ": "黄", "みどり": "绿", "むらさき": "紫"}
_WORDS_JP_SAID = re.compile(r"(" + "|".join(sorted(_WORDS_JP, key=len, reverse=True)) + r")\s*担当")
_FAN_TI = str.maketrans("銀紅綠黃藍緋純淺紺擔當應顏飛見習黒緑桜紺鉄", "银红绿黄蓝绯纯浅绀担当应颜飞见习黑绿樱绀铁")


def hue(s: str) -> str:
    """「水蓝色」「樱花粉」「🩵」是哪一种颜色。"""
    s = (s or "").replace("\ufe0f", "").strip().translate(_FAN_TI)
    if s[:1] in HEARTS:
        return HEARTS[s[0]]
    s = re.sub(r"色$", "", s)
    return next((c for c, p in _NAMED if re.search(rf"(?:{p})$", s)), "") or next((c for c, p in _NAMED if re.match(rf"(?:{p})(?:色|$)", s)), "")


def colour(text: str) -> str:
    """简介、自我介绍里写的应援色。"""
    text = unicodedata.normalize("NFKC", text or "").replace("\ufe0f", "").translate(_FAN_TI)  # 「紺色擔當」
    for m in _SAID.finditer(text):
        if c := hue(next(filter(None, m.groups()), "")):
            return c
    if m := re.search(r"(?:^|[|丨/·,，\n])\s*(" + "|".join(_ENGLISH) + r")\s*(?=$|[|丨/·,，\n])", text, re.I):  # 「广州偶像团某某成员|RED|DM禁止」
        return _ENGLISH[m[1].lower()]
    if (m := re.search(r"担当\s*\(\s*(?:[A-Za-z]+\s+){0,2}([A-Za-z]+)\s*\)", text)) and m[1].lower() in _ENGLISH:  # 「雷色担当 (Electric yellow)」
        return _ENGLISH[m[1].lower()]
    if m := _WORDS_JP_SAID.search(text):  # 「コーラルオレンジ担当」
        return _WORDS_JP[m[1]]
    hearts = {HEARTS[x] for x in re.findall("[" + "".join(HEARTS) + r"](?=\s*担当)|(?<=担当)\s*[" + "".join(HEARTS) + "]", text) if x in HEARTS}
    return hearts.pop() if len(hearts) == 1 else ""


def sides(*names: str) -> set[str]:
    """一个团的几种写法：全名、中文那半、英文那半。「_NRNK」是成员账号后面的简称。"""
    out = set()
    for g in names:
        g = _OFFICIAL.sub("", unicodedata.normalize("NFKC", g or ""))
        out |= {s for s in (_key(g), *(_key(w) for w in _RUN.findall(g))) if len(s) >= (3 if g.startswith("_") or s == _key(g) else 4 if s.isascii() else 2)}
        out |= {_key(m[1] or m[2])} if (m := re.search(r"^([A-Z]{3})[-_·\s]+(?=[\u3040-\u30ff\u4e00-\u9fff])|[\u3040-\u30ff\u4e00-\u9fff][-_·\s]+([A-Z]{3})$", g)) else set()  # 「SCM-生草莓」的成员写「某某_SCM」
    return out - {"and", "the", "偶像", "团体", "official", "idol", "project", "组合", "女团", "偶像团体"}


def half(crew: list[dict], mine: set[str]) -> set[str]:
    """「知更Robin」的成员都写「某某-知更Robin」，账号写着「ROBIN-某某」的，多半是另一个同名的团。"""
    tags = {m["u"]: _key(split(unicodedata.normalize("NFKC", m["a"]), mine)[1]) for m in crew}
    top, n = Counter(t for t in tags.values() if t).most_common(1)[0] if any(tags.values()) else ("", 0)
    zh, en = (lambda s: re.findall(r"[^\x00-\x7f]+", s)), [s for s in mine if s.isascii() and len(s) > 3 and s in top]
    lone = lambda t: top not in t and zh(top) and not any(w in t for w in zh(top)) and any(re.search(rf"(?<![a-z]){re.escape(s)}\d*[a-z]{{3,}}", t) for s in en)  # 「虚影Shadow」搜出来的「某某_ShadowLover」
    return {u for u, t in tags.items() if t and t != top and (len(t) < len(top) and t in top or lone(t))} if n > 2 else set()


def briefs(names: list[str]) -> list[str]:
    """团名里能单独拿来搜的一半：「骸時鏡夢GaijiKyoumu」→ 骸時鏡夢、GaijiKyoumu。"""
    mine, full = sides(*names), {_key(n) for n in names[:1]}
    out = {_key(w): w for n in names for w in _RUN.findall(_OFFICIAL.sub("", unicodedata.normalize("NFKC", n))) if _key(w) in mine and _key(w) not in full}
    return sorted(out.values(), key=lambda w: w.isascii())[:2]


def called(s: str) -> tuple[str, str]:
    """「又又Coyuyu」→ (又又, Coyuyu)；只有一种写法的，后一个是空的。"""
    s = unicodedata.normalize("NFKC", s)
    if m := re.fullmatch(r"([\u3040-\u30ff\u4e00-\u9fff]{1,4})([A-Za-z]{3,})\s*[-_|/]\s*\w{3,}", s.strip()):  # 「羽璃neki-UFO宇宙无敌」：横线后面的不是名字
        return m[1], m[2]
    s = re.sub(r"[^\w\s'.·・ー〜~&]", "", s).strip(" _-.·")
    if re.fullmatch(r"[\u3040-\u30ff\u4e00-\u9fff]+[A-Za-z][\u3040-\u30ff\u4e00-\u9fff]+|[A-Za-z]+[桑酱醬君]", s):  # 「噗I噗」「YN桑」拆开就不是她了
        return s, ""
    if m := re.fullmatch(r"([\u3040-\u30ff\u4e00-\u9fff]{1,4})([A-Za-z]{3,})[\u3040-\u30ff\u4e00-\u9fff]{3,}", s):  # 「阳阳Muiki奶茶重度依赖」：后面那一串是装饰
        return m[1], m[2]
    cn = "".join(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]+", s))
    en = " ".join(re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\d'.]*", s))
    if cn and len(en) == 1:  # 「N小姐」：一个字母不是罗马字名
        return s, ""
    return (cn, en) if cn and en else (cn or en or s, "")


def _front(s: str) -> str:
    """「乐歌Nonoka_恋语怪兽纪念版」：名字和罗马字已经齐了，下划线后面是账号的后缀。"""
    a = re.split(r"[_\-]", s.strip("_- "), maxsplit=1)[0]
    return a if all(called(a)) else s


def plain(s: str) -> tuple[str, str]:
    """还没对上账号的名字：「天使用户6502」照原样写。"""
    n, r = called(s)
    return (n, r) if r or not re.search(r"\d", s) else (s, "")


def _has(s: str, raw: str) -> bool:
    """「Rever」不在「forever」里，「StarHoney」在「理理RiriStarHoney」里。"""
    if s not in _key(raw):
        return False
    if not s.isascii():
        return True
    at = [(i, c) for i, c in enumerate(raw) for _ in _key(c)]
    if "".join(_key(c) for _, c in at) != _key(raw):
        return True
    word = lambda a, b: a.isascii() and a.isalpha() and b.isascii() and b.isalpha() and not (a.islower() and b.isupper())
    for m in re.finditer(f"(?={re.escape(s)})", _key(raw)):
        i, j = at[m.start()][0], at[m.start() + len(s) - 1][0]
        if not (i and word(raw[i - 1], raw[i])) and not (j + 1 < len(raw) and word(raw[j], raw[j + 1])):
            return True
    return False


def split(name: str, mine: set[str]) -> tuple[str, str]:
    """「千璃Cheri-G-FO4CE」→ (千璃Cheri, G-FO4CE)。团名里也可能有横线，所以每个位置都试一下。"""
    if (m := re.fullmatch(r".{0,5}?(.+)的(\S{2,12})", name)) and any(_has(s, m[1]) for s in mine):  # 「触碰空色轨迹的Aina」
        return m[2], m[1]
    cuts = [(name[:m.start()], name[m.end():]) for m in re.finditer(r"[_\-—·丨|/ ]+", name) if name[m.end():]]
    if not any(_key(b) in mine for _, b in cuts) and (own := next((c for c in reversed(cuts) if _key(c[0]) in mine and re.search(r"[_\-—·丨|/ ]", c[0])), None)):  # 「Y-SNOVA-里奈Rina」：团名在前，团名里自己带横线
        return own[1], own[0]
    for a, b in cuts:
        if _key(b) in mine or any(_has(s, b) for s in mine) and not any(_has(s, a) for s in mine):
            return a, b
    for a, b in [*(c for c in cuts if _key(c[0]) in mine), *reversed(cuts)]:
        if _key(a) in mine or any(_has(s, a) for s in mine) and not any(_has(s, b) for s in mine):
            return b, a
    return name, ""


_PLAIN = {"idol", "idols", "official", "project", "group", "team", "member", "members", "studio", "girls", "live", "the", "and"}  # 跟在团名前后、不算另一个名字的词


def _away(u: dict) -> bool:
    """别的圈子的账号：资料、认证写着的；同学几个扮着玩的「某某_女团」也是。「前某某成员」说的是以前。"""
    return bool(re.search(r"[_\-·](?:女团|团体|偶像团体?)$", u["name"]) or "模拟女团" in (u.get("bio") or "")) or is_other(u["name"], f"{u.get('why')} {u.get('bio')}") or is_overground(re.sub(r"[前原]\s*\S+", "", u.get("why") or ""))


def roster(names: list[str], users: list[dict], met: set[str] = frozenset(), own: str = "") -> list[dict]:
    """搜团名搜到的账号里，哪些是现在的成员。账号都叫「成员名_团名」，认证写着「某某偶像团体成员」。met：官号 @ 过的账号。"""
    mine, out = sides(*names), []
    long = [s for s in mine if len(s) > 3]
    tiny = {s for s in mine if s.isascii() and len(s) < 4 or long and not s.isascii() and len(s) < 3}  # 「PON!」这样三个字母的、「暗夜MainSO」简写成「暗夜」的，容易重名：要认证、简介写了全名，或者官号 @ 过
    for u in users:
        name, why, bio = unicodedata.normalize("NFKC", u["name"]), u.get("why") or "", u.get("bio") or ""
        if u["uid"] == own or _OFFICIAL.search(name) or _FAN.search(name) or _away(u) or _GONE.search(f"{why} {bio} {name}") or "成员" not in why and (_CREW.search(f"{bio} {why}") and not (u["name"] in met and split(name, mine)[1]) or re.search(r"[_\-·. ](?:info|project|staff|studio)$", name, re.I)):
            continue
        her, team = split(name, mine)
        if team and tiny and not any(_has(s, team) for s in mine - tiny) and (_key(team) not in tiny and any(s.isascii() for s in tiny) or u["name"] not in met and not any(_has(s, why) for s in mine) and not any(_has(s, bio) for s in long)):
            continue
        ours = [s for s in mine if _has(s, why) or _has(s, re.sub(r"[^\w\s@-]", " ", bio))]
        if not team:
            if not ours or not ("成员" in why and any(_has(s, why) for s in mine) or u["name"] in met and "成员" in bio or colour(bio) and re.search(r"色\s*担当", bio)):
                continue
            her, *more = re.split(r"[_\-]", name.strip("_- "))
            if more and any(_key(x) in _key(f"{why} {bio}") for s in mine for x in (her + s, s + her)):  # 简介写「Harumeku_春意渐浓成员」，账号叫「Harumeku_柚希」
                her = more[0]
        elif not (u["name"] in met or ours and _IN.search(f"{why} {bio}") or "成员" in why
                  or _key(team) in mine and name.endswith(team) and all(called(her)) and u.get("sex") != "m" and (_fans(u.get("fans")) >= 80 or _NO_DM.search(bio)) and not re.search(r"(?<!动漫)博主|官方|微博|店", why)
                  or len(_key(team)) > 3 and _key(team) in mine and name.startswith(team) and u.get("sex") != "m" and _NO_DM.search(bio)):  # 「恋语心契_莲音」：团名写在前面，简介写着不看私信
            continue
        n, r = called(re.sub(r"(?<=\w)[_\-].*(?:\d{3}|备战|预约|生诞|生日|关心).*$", "", her).split("_")[0] or her)  # 「Riri-勇者赞歌270101预约中」
        if not n or len(n) > 14:
            continue
        out.append({"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{bio} {why}"), "p": u.get("face") or ""})
    return list({_key(m["n"] + m["r"]): m for m in reversed(out)}.values())[::-1]  # 大号小号都搜到了，留排在前面的


_HEART = "[" + "".join(HEARTS) + "]"
_DAY = re.compile(r"(?<![\d.])(?!(?<=服)\d\.\d[ \t]*(?:\n|$|[,，、)/&+]))(?![1-9]\s*·\s*(?:1[0-2]|0?[1-9])[./月]\s*\d)(?:(?<!\d:)|(?=(?:20\d\d\s*年\s*)?\d{1,2}\s*月))(?:(?:20)?2\d(0[1-9]|1[0-2])([0-2]\d|3[01])|(?:(?:20)?2\d\s*[年/.\-·]\s*)?(1[0-2]|0?[1-9])\s*[月/.·]\s*(3[01]|[12]\d|0?[1-9]))(?!\d|の|\s*[-~–—]\s*\d|\s*:\s*\d|\s*点)")  # 「1/24の人生」是演出名
_WHO = re.compile(r"^\W*(?!(?:演出|出演|参演|登场)阵容)(?:👩\S*|(?:本[场日次周]|(?:派对|活动)(?=(?:出席|参演|参加|参与)成员))?\s*(?:(?:本[场日次周]|今[日天晚]|当[日天]|活动|上场|在场|登台|表演|行动)(?=成员)|出席|出勤|出行(?=成员)|出演|参演|登场|出场|演出|到场|参加|参与)\s*(?:的?(?:活动)?(?:成员|名单|人员|阵容|メンバー))?|出席(?!情况|时间|地点|嘉宾|服装|衣装|衣裝|着装|人数|日期|安排|活动|场次|须知|名额|方式)[\u4e00-\u9fff]{2,3}|成员|メンバー|(?i:cast)(?:/\w{2,4})?)\s*[^\w\s@::()\[\]【】]{0,3}\s*[::﹕丨|]\s*(.*)$"
                  rf"|^\W*(?:课程|行程)安排\s*:\s*((?:{_HEART}[\s\ufe0f]*){{2,}})$"
                  r"|^\W*(?:本[场日次周])?\s*(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|メンバー)\s*[·・]\s*(\S.*)$"
                  rf"|^\W*(?:本[场日次周])?\s*(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|メンバー)\s*((?:{_HEART}[\s\ufe0f]*){{2,}}|@[\w·\-]+.*)$")
_DOTS_ONLY = re.compile(rf"^\W*(?:(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|メンバー)|(?:确[认定])?(?:出席|参演))\W{{0,2}}?((?:{_HEART}[\s\ufe0f]*){{2,}})(?!{_HEART})(.+)$|((?:{_HEART}[\s\ufe0f]*){{2,}})(?:成员)?(?:确[认定])?(?:出席|出勤|参演)(?!.*[::])(.*)$")  # 「出席成员 🩷💚❤️🤍 然后欢迎@某某」「在这里~🩷💚💙❤️出席~」
_EVERY = re.compile(r"(?:^|[^\w\s]|\s|本[场日次周])(?:全员|全体成员)都?(?:出席|出勤|出演|参演|到场|出动)")  # 「全员出席~」
_NO_COLON = re.compile(r"^\W*(?:出席|出勤|出演|参演|登场)(?:成员|人员|メンバー)\s+(\S.*)$")  # 「出席成员 甲 乙 丙」：每个都对得上人才算
_KEYS = r"(?:(?:出席|出勤|出演|参演|出行(?=成员))(?:成员|人员|[部队团]员)?|(?:演出|参与|参加)(?:成员|人员)|(?:(?:演出|舞台|公演|表演)\s?[&/+、和及与]?\s?特典会?|演出|舞台|公演|特典|[&/]特典)?(?:服装|衣装|着装|妆造|服饰|穿搭|演出服)|(?:演出|特典|上台|舞台)(?:时间|地点))[^\w\s@::]{0,3}\s*[::]"
_AWAY = re.compile(r"^\W*(?:本[场日次周])?\s*(?:缺席|请假|休演|缺勤|不出席)\s*(?:的?(?:成员|名单|人员))?\s*[::﹕丨|]\s*(.*)$")
_OUT = re.compile(r"缺席|请假|休演|来不了(?!的)|(?:无法|不能)(?:出席|出演|参加|到场)|不(?:出席|出演|参加|到场)|(?:不|无法(?!参与(?:后续|之后|今后|接下来|其他))|不能)参与(?=[^,，、。;；\n特切]{0,8}(?<!日常)(?:演出|活动|公演|舞台|行程|场次|live))|(?:暂时|活动)休止", re.I)
_FLY = re.compile(r"飞行(?:嘉宾|成员|参演)?|外派(?:成员|员工)|(?:特邀|神秘)?嘉宾|助演|客演|支援(?:成员|嘉宾|(?=\s*@))|✈️?|🛩️?")
_GUEST = re.compile(rf"^\W*(?:本[场日次周](?:演出|活动)?的?)?\s*(?:特邀|限定|特殊|特别)?(?:{_FLY.pattern}|兼任(?=(?:成员|研究员)@.*场次))\s*(?:(?:名单|阵容|一览)(?=\W*$|\s*[::﹕丨|]))?\s*[::﹕丨|]?\s*(.*)$")
_DRESS = r"(?:(?:本[场日次]|[当今两三]日|成员)\s*)?(?:(?:演出|表演|公演|出演|出席|登台|舞台|活动|场次|闪耀|见面|打歌|本番|主题|派对|庆典|ライブ|上台|任务|排练|年会|汇报|记录)\s*(?:(?:&|/|\+|、|及|和|与|and)?\s*(?:见面会?|特典会?|物贩)|&|及|(?<=演出)特)?|演特)?\s*(?:服装|衣装|着装|妆造|打歌服|衣着|衣服|衣裳|服饰|穿搭|穿着|造型|演出服)(?:主题|情报)?"
_ICON = r"(?:[\U0001F300-\U0001FAFF\u2600-\u27bf]\ufe0f?)"
_NO_DRESS = r"\W*(?:待|未定|[见看如请是]|放(?![学课課])|参考|详情|预告|情报|展示|更新|制作|交换|自备|保密|设计|好|真(?!夏)|也|会|查看|初次|初?披露|首[次披]|投票|大家|都[很是]|要求|规范|费用|不[限定]|随[意机]|严?禁|最[后近]|很|[超太][可好美帅]|道具|由|了|敬请|公开|已经?|还|准备|感谢|赞助|\.{3}|\d+月|\d{1,2}[:./]\d)"  # 「服装 见图」「衣装 预告」「衣装 初披露」：没说穿什么
_WEAR = re.compile(rf"^\W*(?:👗\s*(?!特典|[平终終前后後][特典]|[^\s:|@]{{0,6}}(?:时间|时段|地点|位置|区域)\s*[:|])[^\s:|@\d群]{{0,8}}|{_DRESS})\s*[::﹕丨|]\s*(.+)$")
_MEET_WEAR = re.compile(r"^\W*(?:(?:特典会?|见面会|祷告)(?:服装|衣装|着装|妆造|衣服|衣裳|服饰|衣着|穿搭)"  # 「羽饰衣装:…」「补习衣装:…」：自家的叫法
                        r"|(?![^\s::]*(?:新|旧|限定|周年|生日|毕业|联动|联名|[购售卖切寸套代款件各解男]|披露|原创|公开|下[次场回]))[\u4e00-\u9fff]{2,5}(?:服装|衣装))\s*[::﹕丨|]\s*(.+)$")
_PUT_ON = re.compile(r"^[^\w@👗👚👔]*[👗👚👔]\s*[•·]?\s*(?!特典)([^:|@\n]{2,24})$")  # 「👗 公式打歌服」「👚 • 圣诞衣装🎄」：只有图标，没有标签
_SECOND = re.compile(rf"^\W*(?!\W|特典|见面|签售|物贩|下[次场周回])[^\s:|@]{{1,8}}(?:服装|衣装|妆造)[ \t]+(?!{_NO_DRESS})[^\s:|@][^:|@]{{1,12}}$")
_AFTER_TIME = re.compile(r"^\W*(?:演出|上台)时间\s*:?\s*\d{1,2}:?\d\d\s*[-~–—]+\s*\d{1,2}:?\d\d\s+([^:@\d\s][^:@\n]{0,10}(?:服|衣装|T恤)[\d.]{0,4})\W*$")  # 「演出时间2040-2100 新打歌服」
_ALL = re.compile(r"全员|全体|\ball\b|全部成员", re.I)


def _apart(text: str) -> str:
    """「演出时间:14:30-14:45|特典时间:15:00-17:00」「全员出席~演出时间:…,特典时间:…」写在一行里的几样，拆成几行。「衣装|打歌服」是一样，不拆。"""
    text = re.sub(r"(?<=[!！。~～])[^\S\n]*(?=(?:1[0-2]|0?[1-9])[月./](?:3[01]|[12]\d|0?[1-9])日?\s*(?:出席|出勤|参演)(?:成员|人员)?\s*:)", "\n", text)  # 「全中文大紧张中!!1.10出席:全员」
    text = re.sub(rf"(?m)^(\W*(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])日?(?:\([^)\n]{{1,4}}\))?)\s*(?=(?:确[认定])?(?:出席|出勤|参演)(?!情况|时间|嘉宾|人数|场次)|(?:课程|行程)安排\s*:\s*{_HEART}|全员(?:出席|出勤|出演|参演|到场|出动))", r"\1\n", text)  # 「1.10出席:全员」「1.2课程安排:💜💙❤️💚」
    text = re.sub(rf"(?<=\S)[\s,，;；~～!！。]+(?=(?:出席|出演|参演)(?:成员|人员)\s*(?:@|{_HEART}))", "\n", text)  # 「和我们一起跨年吧 出席成员@甲 @乙」
    text = re.sub(rf"((?:(?<={_HEART[:-1]}:|])|(?<={_HEART}\ufe0f)){_HEART}\ufe0f?)(?=(?:飞行|特邀|支援)(?:嘉宾|成员)\s*[:|])", r"\1\n", text)  # 「参演成员|🤍💜💙飞行嘉宾:@某某」；行首的「💛飞行嘉宾:」，心只是项目符号
    text = re.sub(rf"(?<=\S)((?<=[A-Za-z])!(?=\s*\n))?[\s,，;；~～!！。]+(?=(?:(?!{_HEART})[^\w\s@:：()（）]){{0,3}}(?:本[场日次周])?{_KEYS})|(?<=[】\]])[^\w\n]{{0,4}}(?={_KEYS})", r"\1\n", text)  # 「演出衣装:IMiN!」下一行「特典衣装:…」：叹号是名字里的
    out = []
    for line in text.split("\n"):
        a, *more = line.split("|")
        for b in more:
            a += ("\n" if a.strip() and re.match(rf"\s*(?:{_KEYS}|[^\s\d::]{{2,8}}[::])", b) and not re.search(r"(?:[服衣着]装|妆造)\s*:\s*演出\s*$", a) else "|") + b  # 「衣装:演出|特典:打歌服」是一句
        out.append(a)
    return "\n".join(out)


def _absent(line: str) -> bool:
    """说有人演出来不了；只是不参加特典会、合切的不算。"""
    return bool(_OUT.search(line)) and (not re.search(r"特典|[平終终前后後]特|切|见面会", line) or bool(re.search(r"(?:演出|活动|公演|舞台|live)(?!的?(?:后|期间|当[日天])?的?特典)", line, re.I)))


_ONLY = re.compile(r"(?:演出|活动|公演|舞台|live)(?!(?:环节)?(?:(?:结束)?(?:之?后|期间|当[日天])的?[^,，。;；]{0,5}|的)(?:特典|切|见面会|物[贩販]))", re.I)


def missing(line: str, crew: list[dict]) -> list[str]:
    """这一行说谁演出来不了：只认写在「缺席」前面、同一句里的人；只是不参加特典的不算。"""
    out = []
    for m in _OUT.finditer(line):
        a = max(line.rfind(c, 0, m.start()) for c in ",，。;；!！(") + 1
        b = min([i for c in ",，。;；!！)" if (i := line.find(c, m.end())) >= 0], default=len(line))
        if re.search(r"特典|[平終终前后後]特|切|见面会", line[a:b]) and not _ONLY.search(line[a:b]):
            continue
        head = _key(re.split(r"[。;；!！]", line[:m.start()])[-1])
        named = lambda s: [x["u"] for x in crew if any(len(_key(k)) > 1 and _key(k) in s for k in {x["n"], x["n"] + x["r"], x["a"]})]
        said = re.split(r"[。;；!！]", line[:m.start()])[-1]
        out += [x["u"] for x in crew if re.fullmatch(r"[A-Za-z]{3,}", x["r"] or "") and [(y["r"] or "").lower() for y in crew].count(x["r"].lower()) == 1 and re.search(rf"(?<![A-Za-z]){x['r']}(?![A-Za-z])", said, re.I)]  # 「momo 和琉璃因身体原因,无法参加」：只写了罗马字的
        out += named(head) or (named(_key(line[m.end():b])) if re.match(r"\s*的?(?:成员|人员)", line[m.end():]) else [])  # 「(缺席成员莫莫Momo)」
    return list(dict.fromkeys(out))


_PART = re.compile(r"@([\w·\-]+)[^\n@]{0,12}?(?:[(\[【][^)\]】\n]{0,10}?|\*\s*|[)\]】\s](?=\S{2}成员\W*$))(兼任(?!队长|隊長|运营|主催|经纪|编舞)|飞行|支援|暂休|休养|休止|休团|(?<=[(\[【])[休✈🛫](?=\s*[)\]】]))")
_PARTS = re.compile(r"^\W*(?:现役|常驻|限定组?|固定)*(兼任|飞行|支援|暂休|休养)(?:(?:成员|研究员|メンバー)([^\w@]{0,8})(?=@|$)|([\s::】\])]{1,4}))(?=@|$)")


_BECOME = re.compile(r"(?:^|(?<=[\s、,，。:“「]))(?:成员)?\s*([^\W\d_][\w·]{0,19}?)(?:[」”]|\s)*(?:即日起|今日起|正式|将)*\s*(?:转为|转成|变更为|调整为|改为)\s*(?:本团的?|团体)?(飞行|兼任|支援)成员")


def parts(text: str) -> dict[str, str]:
    """官号的成员表上，谁是兼任、飞行、支援，谁在暂休：{账号: 哪一种}。「@某某 (兼任)」「飞行成员：@某某」，或者单独一行「飞行成员」，下面一行一位。"""
    out, now_in, some, near = {}, "", 0, 0
    icons = re.search(rf"(?m)@[\w·\-]+\s*(?!{_HEART}|[💤🎓])[\U0001F300-\U0001FAFF]\ufe0f?\s*$", text)  # 各人名字后面都有自己的图标：💤 也只是图标
    lines = unicodedata.normalize("NFKC", text).replace("\ufe0f", "").split("\n")
    for line, below in zip(lines, [*lines[1:], ""]):
        if not icons and (m := re.search(r"@([\w·\-]+)\s*(?:%s)?\s*💤\s*$" % _HEART, line)):  # 「@某某 🩵💤」
            out[m[1]] = "暂休"
        for m in _PART.finditer(line):
            if (x := re.match(r"\s*@([\w·\-]+)", line[m.end():])) and not any(len(k := _key(w)) > 1 and k in _key(x[1]) for w in re.split(r"[_\-]", m[1])[1:]):  # 「@甲_本团 *兼任@别的团」：在别的团才是兼任
                continue
            out[m[1]] = "暂休" if m[2][0] == "休" else "飞行" if m[2] in "✈🛫" else m[2]  # 「@某某 (休)」「@某某 (✈️)」
        if m := _PARTS.match(line) or re.match(rf"^\W*(暂休|休养)\s*:?\s*{_HEART}\s*(?=@)", line):  # 「暂休💙 @某某」
            now_in, some, near = "暂休" if m[1] == "休养" else m[1], 0, 2
        elif now_in and near and not some and "@" not in line and len(line) < 30 and re.search(r"担当", line):  # 「暂休成员」下一行「🌙某某 | 紫色担当」，再下一行才是账号
            near -= 1
        elif now_in and "@" not in line and len(line) < 24 and re.match(rf"\W*{_HEART}\s*\w[^:]*$", line) and re.match(r"\W*@\w", below):  # 「💜小葵」下一行才是账号，一位一位都这么写
            continue
        elif re.search(r"\w", line) and "@" not in line or some and not line.strip():
            now_in = ""
        for a in re.findall(r"@([\w·\-]+)", line) if now_in else ():
            out.setdefault(a, now_in)
            some += 1
        if m and m[0] != line.rstrip():  # 写在同一行的，只管这一行
            now_in = now_in if not re.search(r"@", line) else ""
    if (m := _WELCOME.search("\n".join(lines))) and m[2] and len(ats := {*re.findall(r"@([\w·\-]+)", "\n".join(lines))}) == 1:  # 「梨 @某某 / 欢迎梨作为飞行成员加入甲团」
        out.setdefault(ats.pop(), m[2])
    return out


_INTRO = re.compile(r"(?:成员|队长)\s*(?:公开|披露|解禁|介绍|档案|登场)|[档檔]\s*案\s*(?:公\s*[开開]|披\s*露|解\s*禁)|新体制|新视觉|公式照|アー写|昵称|(?:代表|担当|应援)色|(?<![a-z])colou?r\s*[:-]|カラー\s*:", re.I)


_BY_HEART = re.compile(rf"(?m)^\W*@([\w·\-]+)\W*\n\s*({_HEART})\s*:\s*(?!\d+\s*$)([^\n@#:]{{1,20}}?)\s*$\s*\2\s*:")  # 「@某某 / 💛:小满Man / 💛:小狐狸 / 💛:0925」：账号下面每行一颗心，第一行是名字


def _close(text: str) -> str:
    """「M E M B E R」「C O L O R」：字母之间空着写的，合起来。"""
    return re.sub(r"(?<![A-Za-z])(?:[A-Z] ){3,}[A-Z](?![A-Za-z])", lambda m: m[0].replace(" ", ""), text)


_WELCOME = re.compile(r"欢迎\s*@?([\w·]{1,16}?)\s*(?:作为|以)\s*(飞行|支援|兼任)?新?(?:正式)?成员的?(?:身份)?\s*加入")


_BYLINE = re.compile(r"(?mi)^[^\w\n@]*[^\W\d_]{0,6}(?:美工|海[报報]|[设設][计計]|[摄攝]影|[摄攝]像|拍[摄攝]|[后後]期|修[图圖]|[妆妝]造|化[妆妝]|造型|毛娘|[发發髮]型|画师|文案|排版|剪[辑輯]|制作|製作|协力|协助|鸣谢|感谢|photo|retouch|make\s?up|design|staff)[^\W\d_]{0,4}[ \t]*:[ \t]*@[^\n]*$")  # 介绍她的帖子最后署名的「髮色設計:@某某」「美工:@某某」


def introduced(text: str, bare: bool = False) -> tuple[str, str, str] | None:
    """官号一条只介绍一位成员：「新体制成员公开 2/7 @某某_甲团 担当色:紫」「飞行成员披露 昵称… 代表色 青色 成员微博:@某某」→ (账号, 颜色, 兼任、飞行还是空的)。"""
    text = re.sub(r"#[^#\n]{1,20}#", " ", _close(unicodedata.normalize("NFKC", text).replace("\ufe0f", "")))  # 话题里的「#水色担当#」不是说她
    text = _BYLINE.sub("", re.sub(r"(?:擔當|應援)(?=色)", lambda m: m[0].translate(_FAN_TI), text))  # 「擔當色:綠色」
    text = re.sub(r"(?:代表|应援|担当)色\s*[&/、和与+|]\s*(?=(?:代表|应援|担当)色)", "", text)  # 「代表色&应援色:樱花粉」
    if not _INTRO.search(text) or re.search(r"毕业|畢業|卒业|卒業|退团|离队|生日快乐|生日SP|更改|变更|暂休", text, re.I):
        return None
    ats = [a for a in dict.fromkeys(re.findall(r"@([\w·\-]+)", text)) if not _OFFICIAL.search(a) and not _STAFF.search(a)]
    if bare and not ats and (m := re.search(r"(?m)^\W*[\u4e00-\u9fff]{0,2}(?:名字|姓名|昵称|艺名|name)\W{0,3}[:\s]\s*([\w·\-]{2,20})\s*$", text, re.I)):  # 只写了艺名，没有 @
        ats = [m[1]]
    said = {next((c for n in range(len(w), 0, -1) if (c := hue(w[:n]))), "") if w else HEARTS[h] for h, w in [*_LABEL.findall(text), *(("", w) for w in re.findall(r"(?<![A-Za-z])[Cc](?:olou?r|OLOU?R)\s*[:-]\s*([\u4e00-\u9fff]{1,4})", text))]} | {hue(m[1]) for m in _ROLE.finditer(text)}
    if len(beat := {HEARTS[h] for h in re.findall(rf"({_HEART})\s*(?:カラー|[Cc]olou?r|颜色)\s*:", text)}) == 1:  # 「💜カラー:菖蒲色」：听那颗心的
        said = beat
    said = said or {hue(w) for w in re.findall(r"(?m)^\W*颜色\s*:\s*([\u4e00-\u9fff]{1,4})\s*$", text)}
    if not said and len(ats) == 1 and len(row := [m for l in text.split("\n") if (m := _HER_ROW.match(l)) and m[1]]) == 1:  # 「member one / 莫莫@莫莫-某团 / color:🩷」
        said = {HEARTS[row[0][1]]}
    kind = re.search(r"(兼任|飞行|支援)(?:成员|研究员|小?队长)|@\S+\s*\((兼任|飞行|支援)\)", text)
    if len(ats) == 1 and not said and re.search(r"(?:成员|队长)\s*(?:公开|披露|解禁|登场)|新(?:视觉|体制)\s*(?:公开|披露|解禁)", text) and len(beat := {*re.findall(_HEART, text)}) == 1 and re.search(rf"(?m)^\W*{_HEART}\s*@{re.escape(ats[0])}\W*$", text):
        said = {HEARTS[beat.pop()]}  # 「新成员披露 / ❤️@某团_妮妮」：整条只有这一颗心，就在她名字前面
    if len(ats) == 1 and not said and (m := _BY_HEART.search(text)):
        said = {HEARTS[m[2]]}
    if len(ats) == 1 and not said and (re.search(r"(?im)^\W*member\W*$", text) and re.search(r"(?i)(?<![a-z])colou?r\s*:\s*[a-z]", text)
                                       or re.search(r"(?<![\d/.])[1-9]\s*/\s*[2-9](?![\d/.])", text) and re.search(r"(?:成员|[档檔]\s*案)\s*(?:公\s*[开開]|披\s*露|解\s*禁)", text)):  # 「MEMBER @某某_甲团 COLOR:Citrine」「档案解禁 (3/6) @某某_甲团」：颜色叫不出，人还是她
        return ats[0], "", kind[1] or kind[2] if kind else ""
    if len(ats) == 1 and not said and (m := _WELCOME.search(text)):  # 「飞行成员公开 / 梨 @某某 / 欢迎梨作为飞行成员加入甲团」：没写颜色
        return ats[0], "", m[2] or ""
    return (ats[0], said.pop(), kind[1] or kind[2] if kind else "") if len(ats) == len(said) == 1 and "" not in said else None


def stage_name(text: str) -> str:
    """官号介绍她的时候写的名字：「Code Name:12」「艺名:小满」。账号里没写的，照这个叫。"""
    m = re.search(r"(?im)^\W*(?:code\s*name|stage\s*name|艺名|昵称|姓名|名字|名前|成员名)\s*[:】\]]\s*([^\n@#]{1,20}?)\s*$", unicodedata.normalize("NFKC", text).replace("\ufe0f", ""))
    if m := m or _WELCOME.search(text):
        return "" if re.fullmatch(r"\W*全文\W*", m[1]) else m[1]  # 正好断在「姓名:」后面：全文还没取到
    return m[3] if (m := _BY_HEART.search(unicodedata.normalize("NFKC", text).replace("\ufe0f", ""))) else ""


def misnamed(m: dict, said: str, mine: set[str]) -> tuple[str, str] | None:
    """册上的名字是从账号里猜的（「无情小某_XwX」），账号里没写团名，官号介绍的是另一个名字：该叫什么。"""
    if not said or any(s in _key(m["a"]) for s in mine) or _key(m["n"]) not in _key(m["a"]) or _key(said) in _key(m["a"]):
        return None
    n, r = called(re.sub(r"\s*[/|]\s*", " ", said))
    return (n, r) if n and len(n) < 15 and _key(n) not in _key(m["a"]) and (n, r) != (m["n"], m["r"]) else None


_REST = re.compile(r"暂休|活动休止|休止活动|(?:暂停|停止)(?:一切|所有|全部)?(?:偶像|演艺|演出|团体)?活动|(?:暂时)?(?:离开|告别)舞台一段时间|暂时离开舞台"
                   r"|暂停(?:参与|参加)?(?:一切|所有|全部|团体|舞台|演出|公开|及|与|和|的|相关)+[^,，。!\n]{0,8}?(?:活动|演出|行程)|(?:演出|活动|行程)[^,，。!\n]{0,8}?将?(?:全部)?暂停(?=\W|$)")
_MONTH_OFF = re.compile(r"(?:无法|不能|不)(?:参加|参与)[^,，。;!\n\d]{0,6}?(?:(20\d\d)\s*年\s*)?(1[0-2]|[1-9]|十[一二]?|[一二三四五六七八九])\s*月(?:份)?的?(?:所有|全部|一切)?的?(?:团体)?(?:活动|演出|行程|公演)")  # 「无法参加团队一月活动」
_BACK = re.compile(r"出勤日\s*:|结束暂休|暂休(?:期|活动)?(?:已|正式)?结束|复归|恢复活动|回归舞台|(?:正式|将)回归")


_MONTH = r"(?:(明年|20\d\d\s*年)\s*的?)?\s*(1[0-2]|0?[1-9]|十[一二]?|[一二三四五六七八九])\s*月(?:份)?\s*(初|上旬|中旬?|下旬|底|末)?(?!\s*[\d一二三十])"
_AGAIN = re.compile(rf"(?:回归|恢复|复归)(?:(?!暂休|前)[^,，。;!\n\d]){{0,14}}{_MONTH}|{_MONTH}(后?)(?:(?!暂休)[^,，。;!\n\d]){{0,4}}(?:回归|恢复|复归)")  # 「回归时间暂定为12月下旬」「预计将于1月份回归」
_MONTHS_OFF = re.compile(r"(?:为期|时长|期限|暂休|活动|拟定|未来的?)[^,，。;!\n\d]{0,6}?(\d|[一二两三四五六七八九])\s*个月")


_TILL = re.compile(rf"[至到]\s*{_MONTH}")


def _month(year: str | None, mon: str, at: dt.datetime) -> dt.date:
    n = int(mon) if mon.isdigit() else "一二三四五六七八九十".find(mon[-1]) + 1 + 10 * (len(mon) > 1)
    return dt.date(int(year[:4]) if year and year[:2] == "20" else at.year + (year == "明年" or not year and n < at.month), n, 1)


def _rest_end(line: str, at: dt.datetime) -> str:
    """「暂休至明年四月」「至12月底」：只写到月的，算到那个月的最后一天。早回来了，名单上会点她的名。"""
    if not (m := _TILL.search(line)) or re.match(r"\W*(?:正式)?(?:回归|恢复|复归)", line[m.end():]):  # 「暂休至1月份回归」说的是哪个月回来
        return ""
    first = _month(m[1], m[2], at)
    last = dt.date(first.year + first.month // 12, first.month % 12 + 1, 1) - dt.timedelta(days=1)
    return last.replace(day={"初": 5, "上": 10, "中": 15}.get((m[3] or "底")[0], last.day)).isoformat()


def _again(text: str, at: dt.datetime, start: dt.date) -> str:
    """公告里说哪天回来：「12月20日起恢复正常活动」「回归时间暂定为12月下旬」「为期两个月」→ 歇到前一天。没说的留空。"""
    for m in _DAY.finditer(text):
        if (d := _date(m, at)) and d > start and re.match(r"\s*(?:\([^)\n]{1,6}\)\s*)?[起将]?[^,，。;!\n\d]{0,8}?(?:恢复|回归|复归)", text[m.end():]):
            return (d - dt.timedelta(days=1)).isoformat()
    if m := _AGAIN.search(text):
        year, mon, part, late = (m[1], m[2], m[3], "") if m[2] else (m[4], m[5], m[6], m[7])
        first = _month(year, mon, at)
        day = first + dt.timedelta(days={"中": 14 if late else 9, "下": 19, "底": 19, "末": 19}.get((part or "初")[0], -1))
        return day.isoformat() if day > start else ""
    if m := _MONTHS_OFF.search(text):
        n = start.month - 1 + ("一二三四五六七八九".find(m[1].replace("两", "二")) + 1 or int(m[1]))
        return (dt.date(start.year + n // 12, n % 12 + 1, min(start.day, 28)) - dt.timedelta(days=1)).isoformat()
    return ""


def again(p: dict, crew: list[dict]) -> list[str]:
    """「本周放映预告」下面一行一位「🎞️@甲 💜」「🎞️@乙 ❤️」，再往下才是哪天在哪：这一周来的是这几位。旁边标着暂休、毕业的不算。"""
    text = unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "")
    if not (m := re.search(r"(?m)^[^\n@]{0,12}(?:[本这下]周|近期|接下来)[^\n@]{0,8}(?:预告|行程|日程|情报|安排|演出|活动)[^\n@]{0,6}$", text)) or ((p.get("made") or p["at"]) - p["at"]).days < -8:
        return []
    of, out = {norm_name(x["a"]): x["u"] for x in crew if x.get("a")}, []
    for l in filter(str.strip, text[m.end():].split("\n")):
        if not (x := re.fullmatch(rf"[^\w@]*@([^\s@]+)[^\w@]*", l)) or not (u := of.get(norm_name(x[1]))):
            break
        out += [] if re.search("[💤😴🛌]", l) else [u]
    return out if len(out) > 2 else []


@in_time(dict)
def resting(p: dict, crew: list[dict]) -> dict[str, list[str]]:
    """官号的暂休、回归通知：{uid: [哪天起, 哪天止]}，没写的留空。只说今天来不了的、成员表上的「(暂休)」不在这里。"""
    text, out = unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", ""), {}
    whole = [d for m in _DAY.finditer(text) if (d := _date(m, p["at"])) and d >= p["at"].date()]
    each = lambda l: x if (len(_REST.findall(l)) > 1 or "感谢" in l) and len(x := re.split(r"[;。]", l)) > 1 else [l]  # 「甲自11月29日起暂休至明年四月;乙自12月20日起暂休」：一句说一位；「感谢大家的支持。成员甲因学业…」：只看说她的那句
    named = lambda s: [m["u"] for m in crew if any(len(_key(k)) > 1 and _key(k) in s for k in {m["a"], m["n"] + m["r"], m["n"]})]
    head = "\n".join([l for l in text.split("\n") if re.search(r"\w", l)][:3])
    notice = re.search(r"暂休[^\n]{0,6}(?:公告|通知|通告|声明)|(?:公告|通知|通告|声明)[^\n]{0,40}暂休", head)
    for line in (x for l in text.split("\n") for x in each(l)):
        month = _MONTH_OFF.search(line)
        rest, back = _REST.search(line) or month, _BACK.search(line)
        if not rest and (m := re.match(r"\W*([^:\n]{2,24}):\s*预计[^。;!\n]*(?:恢复|回归|复归)", line)) and len(who := named(_key(m[1]))) == 1 and (till := _again(line, p["at"], p["at"].date())):
            out[who[0]] = [p["at"].date().isoformat(), till]  # 「闪闪Kiyori:预计明年一月中旬恢复活动」：没写暂休，也是到那时候才回来
            continue
        if not rest and not back or _PART.search(line) or re.search(r"缺席|请假|无法出席|不出席|特典券|往期|感谢|本次", line[:(rest or back).end()]) or rest and not re.search(r"(?:暂休|休止)(?!期间|前)", line[rest.start():]) and re.match("期间", line[rest.end():]):
            continue  # 「暂休期间仅参加1月16日的演出」：不是又歇一次
        if rest is month and month and (who := named(_key(line[:rest.start()][-70:]))) and len(who) < 3:
            first = _month(month[1], month[2], p["at"])
            out.update({u: [first.isoformat(), _again(line, p["at"], first) or (dt.date(first.year + first.month // 12, first.month % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()] for u in who})
            continue
        home_at = next((d for m in _DAY.finditer(line) if re.search(r"(?:恢复|回归|复归)[^,，。;!\n\d]{0,10}$", line[:m.start()]) and not re.search(r"暂休|前", re.split(r"恢复|回归|复归", line[:m.start()])[-1]) and (d := _date(m, p["at"]))), None) if rest else None  # 「暂休至1月中旬,计划恢复演出时间为2027年1月23日」：回来的那天，不是开始的那天
        days = [d for m in _DAY.finditer(re.sub(r"(出勤日\s*:\s*\d{1,2}[./]\d{1,2})\s*[-~–—].*", r"\1", line)) if (d := _date(m, p["at"])) and d != home_at]  # 「甲出勤日:12.11-12.12」：从头一天算
        if rest and not days and not home_at and p.get("pics") and re.match(r"的?(?:公告|通知|声明|说明)", line[rest.end():]):  # 「关于@甲 @乙 的暂休公告」：哪天起写在图上，图读完了再记
            continue
        if (h := re.search(rf"({_HEART})\s*(?:暂休|休止)前(?:的)?最后一[场次]", line)) and len(who := [m["u"] for m in crew if m["c"] and m["c"] == _heart(h[1])]) == 1:  # 「本场为❤️暂休前最后一场」
            if days or whole:
                out[who[0]] = [((days or whole)[0] + dt.timedelta(days=1)).isoformat(), ""]
            continue
        lone = named(_key(text[:text.find(line)] + line[:(rest or back).start()])) if notice else []  # 整篇说的就是一位：「Kuji从即日起暂停全部演出」，只写了英文名，全名在前一句
        who = named(_key(line[:(rest or back).start()][-70:])) or (lone if len(lone) == 1 and re.search(r"即日|今日起|将|自", line) else [])
        if not who or len(who) > 2 or not re.search(r"成员|@|即日|因|将|起|于|出勤日", line):
            continue
        if rest and (m := re.search(rf"[于在]\s*{_MONTH}(?:期间|内|整月|全月)[^,，。;!\n]{{0,6}}$", line[:rest.start()])):  # 「将于12月期间暂休」：就歇那一个月
            first = _month(m[1], m[2], p["at"])
            out.update({u: [first.isoformat(), (dt.date(first.year + first.month // 12, first.month % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()] for u in who})
            continue
        first = days[0] if days else _month(None, m[1], p["at"]) if (m := re.search(r"[将自从]\D{0,6}?(?:20\d\d年)?(1[0-2]|[1-9])月(?:份)?起", line)) else p["at"].date()  # 「将从8月起停止偶像活动」
        if back and not (rest and back.start() > rest.end()):  # 回来了：前一天为止
            out.update({u: ["", (first - dt.timedelta(days=1)).isoformat()] for u in who})
            continue
        after = re.search(r"(?:演出|公演|活动|场次|出演|live|sp(?![a-z])|生诞祭?|专场)(?:结束)?(?:之?后|完)|最后一[场次]", line[:rest.start()], re.I)
        start = first + dt.timedelta(days=bool(after and days))
        till = days[-1].isoformat() if days and days[-1] > start and re.search(r"[至到]|[-~–—]", line) else ""  # 「10月25日演出后,于10月26日至12月底暂休」：10月26日是开始的那天
        if till and _again(line, p["at"], start):
            till = ""  # 「自11月1日活动结束后进行短暂休息,12月20日起恢复正常活动」：后一个是回来的那天
        till = till or ((home_at - dt.timedelta(days=1)).isoformat() if home_at and home_at > start else "") or _rest_end(line, p["at"]) or _again(line, p["at"], start)
        if (was := out.get(who[0])) and was[0] != p["at"].date().isoformat() and (was[1] and not till or not days):
            continue  # 标题「关于甲暂休的通知」和正文说的是一件事，日子写在哪句听哪句
        out.update({u: [start.isoformat(), till] for u in who})
    for u, (a, b) in out.items() if len(out) == 1 else ():
        if a and not b:  # 只说一位的，回来的日子常常另写一句
            out[u] = [a, _again(text, p["at"], dt.date.fromisoformat(a)) or _rest_end((re.search(r"(?:暂休|休止|休养)(?:周期|期限|期|时间)(?!间)[^。\n]*", text) or [""])[0], p["at"])]
    return out


def anyway(p: dict, names: tuple = ()) -> list[str]:
    """暂休公告里写明的、歇着也照常来的几天：「暂休期间仅参加1月9-10日长沙远征及1月16日专场」；「莫莫未来场次」下面一行一天，names 是她的名字。"""
    text, out = unicodedata.normalize("NFKC", p["text"]), []
    who = "|".join(re.escape(n) for n in names if len(n) > 1)
    hers = re.finditer(rf"(?m)^[^\w\n]*(?:{who})[ \t]*的?(?:未来|剩余|后续|最后)的?(?:登台|参与|参演|演出|出席)?的?(?:场次|演出|行程)[^\w\n]*((?:\n[^\w\n]*(?:20\d\d[年./])?\d{{1,2}}[月.]\d{{1,2}}(?!\d)[^\n]*)+)", text) if who else ()
    for m in (*re.finditer(r"暂休期间[^。;!\n]{0,12}?(?:仅|仍|还|只)[^。;!\n]{0,6}?(?:参加|出席|出演|参演)([^。;!\n]*)", text), *(x for x in hers if not re.search("缺席|取消|不参加|不出席|不参与", x[1]))):
        for a, b, c in re.findall(r"(?<![\d.])(1[0-2]|0?[1-9])\s*[月.]\s*(3[01]|[12]\d|0?[1-9])(?:\s*[-~和&]\s*(3[01]|[12]\d|0?[1-9])(?![\d.月]))?", m[1]):
            first = _month(None, a, p["at"])
            for d in range(int(b), int(c or b) + 1):
                try:
                    out.append(first.replace(day=d).isoformat())
                except ValueError:
                    pass
    return sorted({*out})


def _with_guests(word: str, crew: list[dict], guests: list[str]) -> list[str]:
    """「两日出席人员:糖阳雨栗」，下面写着「飞行嘉宾:@阳阳Muiki @栗尼Rini @小灯」：一个字一位，成员和嘉宾混着写。字数正好对得上，才挑出是成员的。"""
    k = _key(word)
    one = {c: hit[0]["u"] for c in k if len(hit := [m for m in crew if _key(m["n"]).startswith(c)]) == 1}
    left = [c for c in k if c not in one]
    return [*one.values()] if one and re.fullmatch(r"[\u4e00-\u9fff]{2,8}", k) and len(left) == len(guests) and 2 * sum(any(c in _key(n) for n in guests) for c in left) > len(left) else []


def _twin_hearts(text: str) -> dict[str, str]:
    """成员表上「🩷@甲 … 💖@乙」：都是粉色，名单上靠哪一种粉心分得出是谁 → {账号: 那颗心}。"""
    text = unicodedata.normalize("NFKC", text).replace("\ufe0f", "")
    pairs_ = [*dict.fromkeys((a, h) for h, a in [*_TAG.findall(text), *re.findall(rf"(?m)^[^\w\n@]*?({_HEART})[^\n@]{{1,24}}@([\w·\-]+)[ \t]*$", text)] if h in HEARTS)]  # 「💖莫莫Momo🎀0326-@某某」
    kin = {c: {h for _, h in pairs_ if HEARTS[h] == c} for c in HEARTS.values()}
    return {a: h for a, h in pairs_ if len(kin[HEARTS[h]]) > 1 and len({b for b, x in pairs_ if x == h}) == 1}


def _short(word: str, crew: list[dict]) -> list[str]:
    """「猫七噗肘bu」一个字一位成员：每一段都得对上不同的人，三位起才算。"""
    k, out, lost = _key(word), [], 0
    if len(k) > 3 and not k.isascii():  # 「猪杏芯铥苏好莓桐」：连着写的，一个字就是一位，有一两位对不上也认得出来
        one = {c: hit[0]["u"] for c in k if len(hit := [m for m in crew if c == m.get("k")] or [m for m in crew if _key(m["n"]).startswith(c)] or [m for m in crew if c in _key(m["n"])]) == 1}
        last = len({*k}) == len(k) == len(crew) == len(one) + 1  # 四个字、四位成员，只差一位：「灵雨兔月」的「兔」就是她
        if len(set(one.values())) == len(one) >= (3 if last else max(4, len(k) - 1)):
            return [*one.values(), *(m["u"] for m in crew if last and m["u"] not in one.values())]
    while k:
        for n in range(min(len(k), 4), 0, -1):
            p = k[:n]
            left = [m for m in crew if m["u"] not in out]
            hit = [m for m in left if p == m.get("k")] or [m for m in left if _key(m["n"]).startswith(p) or n > 1 and _key(m["r"]).startswith(p)] or [m for m in left if n == 1 and p in _key(m["n"])]
            if len(hit) == 1 and (n > 1 or not p.isascii()):
                out.append(hit[0]["u"])
                k = k[n:]
                break
        else:
            if lost or k[0].isascii():
                return []
            k, lost = k[1:], 1  # 「猫季七莉bu听」：只有一位对不上，是后来走了的
    return out if len(out) > 2 + 2 * lost else []


def _within(a: str, b: str) -> bool:
    """a 的字母按顺序都在 b 里。"""
    rest = iter(b)
    return all(c in rest for c in a)


def _find(word: str, crew: list[dict]) -> dict | None:
    """名单里写的「ruka」「可可Koko」「雨沢」是谁。"""
    k = _key(re.sub(r"^(?:练习生|研修生|预备生|实习生|见习生|候补生)(?=\S)", "", word))
    if not k:
        return None
    full = [m for m in crew if k in (*map(_key, (m.get("k") or "").split("|")), _key(m["n"]), _key(m["r"]), _key(m["n"] + m["r"]), _key(m["r"] + m["n"]))]
    near = full or [m for m in crew if len(k) > 1 and (_key(m["n"]).startswith(k) or _key(m["r"]).startswith(k) or len(_key(m["n"])) > 1 and k.startswith(_key(m["n"])))]
    if not near and len(k) == 1 and not k.isascii():  # 「To 火 Mi」
        near = [m for m in crew if _key(m["n"]).startswith(k)]
    if not near and len(k) > 1 and not k.isascii():  # 「霜霜」是「黒川霜霜」；「雕雕」是也叫「白雕雕」的 Baidiaodiao
        near = [m for m in crew if any(_key(x).endswith(k) for x in (m["n"], *(m.get("k") or "").split("|")))] \
            or [m for m in crew if m["n"].isascii() and any(k in _key(x) for x in re.split(r"[_\-·]", m.get("a") or "")[1:]) and sum(k in _key(x.get("a") or "") for x in crew) == 1]  # 「咔嚓」是账号写作「kazami_一口咔嚓酱」的 kazami；几个人的账号里都有的是团名
    if not near and len(k) > 4 and k.isascii():  # 「kaguya」是账号写作「KKaguya」的那位
        near = [m for m in crew if k[0] + k in (_key(m["n"]), _key(m["r"]))]
    if not near and len(k) > 5 and not k.isascii():  # 「甲团CQ_Sweety莫小莫」：团名、罗马字都写在前面
        near = [m for m in crew if len(re.sub(r"[^\u4e00-\u9fff]", "", m["n"])) > 2 and k.endswith(_key(m["n"]))]
    if not near and 2 < len(k) < 5 and k.isascii() and k.isalpha():  # 「mmk」是 Momoka，「yyi」是 Yayoi：罗马字的缩写
        near = [m for m in crew if len(r := _key(m["r"])) > len(k) and r[0] == k[0] and _within(k, r)]
    return near[0] if len(near) == 1 else None


_SIMPLE = str.maketrans(*(Path(__file__).parent / "trad.txt").read_text("utf-8").split())  # 常见的繁体字和日文汉字 → 简体
_ALIKE = str.maketrans("ノ餃優諒蠱陽黒亜沢鳥烏間紙獄瀧瀬瀨熾結塩蛍栄純須薬藥氷栤", "丿饺优谅蛊阳黑亚泽鸟乌间纸狱泷濑濑炽结盐萤荣纯须药药冰冰")


_TWICE = {"咪": "mi", "米": "mi", "露": "ru lu", "噜": "ru lu", "娜": "na", "奈": "na", "莉": "ri li", "丽": "ri li", "可": "ko co", "妮": "ni", "琪": "ki qi", "诺": "no", "洛": "ro lo", "萝": "ro lo", "拉": "ra la", "啦": "ra la", "茜": "xi"}


def _plain_id(a: str) -> str:
    """账号名去掉大小写、简繁的差别：「丞奈nayo_LOVE浮遊中」就是「丞奈Nayo_LOVE浮游中」。"""
    return norm_name(unicodedata.normalize("NFKC", a)).translate(_ALIKE).translate(_SIMPLE)


def _nick(word: str, crew: list[dict]) -> dict | None:
    """名单上的小名：「优果」是「優果」，「小可」是「可可」，一个「咚」是「小熊咚咚」。只有一位对得上才算。"""
    if m := _find(word, crew):
        return m
    like = lambda s: _key(s).translate(_ALIKE)
    k = like(word)
    near = [m for m in crew if k and {k, k.lstrip("0123456789") or k} & {like(m["n"]), like(m["n"] + m["r"]), like(m["r"] + m["n"])} or len(k) > 1 and not k.isascii() and like(m["n"]).startswith(k)]
    if not near and not k.isascii():  # 「碓冰コミズ」是碓氷
        near = [m for m in crew if len(like(m["n"])) > 1 and k.startswith(like(m["n"]))]
    if not near and len(a := k.strip("0123456789")) > 3 and a.isascii():  # 「ASAGI150」
        near = [m for m in crew if a in (like(m["n"]), like(m["r"]))]
    if not near and not k.isascii() and (len(k) == 1 or len(k) == 2 and k[0] in ("小", k[1])):
        near = [m for m in crew if k[-1] in like(m["n"])]
    if not near and len(k) == 2 and k[0] == k[1] in _TWICE:  # 「咪咪」是実彌Mimi
        near = [m for m in crew if _key(m["r"]) in [x * 2 for x in _TWICE[k[0]].split()]]
    return near[0] if len(near) == 1 else None


_NICK = re.compile(r"(?:^|(?<=[\s、,，/&+()|:]))([\w·]{2,8})@([\w·\-]+)")
_NOT_NICK = re.compile(r"成[员員]|嘉宾|研[究修]|感谢|欢迎|担当|联动|邀请|来自|以及|[助客]演|支援|队长|老师|主[办催]|关注|转发|[的和与及跟由是请到于在位]$|^\d+$")


def _kin(heart: str, name: str, crew: list[dict]) -> dict | None:
    """「🧡莫莫猪」：这颗心只对得上「小莫」一位，两个名字又有同一个汉字，说的就是她。"""
    x = _by_heart(heart, crew)
    return x if x and {c for c in name if "\u4e00" <= c <= "\u9fff"} & {*x["n"]} - {*"小大阿"} else None


def _list(s: str, crew: list[dict], mine: set[str], got: dict, guest: bool = False) -> None:
    """一行名单：名字、@账号、应援色爱心混着写。"""
    s = re.sub(rf"({_HEART})?(\ufe0f?[ \t]*)(?P<n>[^\W\d_][\w·]{{0,9}})\(飞行(?!成员|嘉宾|参演)([^\s()@]{{2,12}})\)", lambda m: m[0][:m[0].rindex("(")] if (_find(m["n"], crew) or m[1] and _kin(m[1], m["n"], crew)) and not _find(m[4], crew) else m[0], s)  # 「🧡莫莫(飞行乙团)」：是她去乙团飞行，不是请来的
    s = re.sub(r"\[(?!飞行|兼任|支援|研修)[\u4e00-\u9fff]{1,8}\]", " ", s.replace("\ufe0f", ""))  # 微博表情「[猪头]」「[给你小心心]」
    s = re.sub(r"(\S)(?:\u200d\S)+|(🐦)[⬛🔥]|(🐈)⬛|(🐻)❄|(❤)[🔥🩹]", lambda m: next(filter(None, m.groups())), s)  # 「🐦‍⬛」「🐻‍❄️」是一个图标，微博常把中间的连接符去掉
    s = re.sub(r"[^\W\d_]", lambda m: m[0] if re.match(r"[A-Za-z\u00c0-\u024f\u0370-\u04ff\u3005-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]", m[0]) else " ", s)  # 花边「ʚɞ」「ৎ」「𐙚」
    s = re.sub(r"[^\w\s@(),、，+＋\ufe0f]\s*(?=\(@[\w·\-]+\s*(?:飞行|支援)[^)]*\))", "", s)  # 「🍐🥬🍊+🍬(@某某 飞行)」：🍬 说的是后面这位
    if len(re.findall(_HEART, s)) == s.count("@") == len(re.findall(rf"{_HEART}\s*[✈🛩]?\s*@", s)) > 1:
        s = re.sub(rf"{_HEART}\s*(?=[✈🛩]\s*@)", "", s)  # 「💙@甲 🩷@乙 💛✈️@某某」：一人一颗心，带飞机的那颗是客人的
    for x in re.finditer(rf"({_HEART})\ufe0f?[ \t]*([^\W\d_][\w·]{{0,9}})(@[\w·\-]+)", s):  # 「🧡莫莫@莫莫babe-甲团」：表上没有这个人，这颗心也不是现在同色的那一位
        if _key(x[2]) in _key(x[3]) and not _find(x[2], crew) and not _find(x[3][1:], crew):
            s = s.replace(x[0], x[3], 1)
    if not guest and (m := re.match(rf"[^\w\n]*?({_HEART})\ufe0f?[ \t]*[+＋➕][ \t]*([^\W\d_][\w·]{{0,11}})", s)) and (red := _by_heart(m[1], crew)) and (she := _find(m[2], crew)) and red is not she:  # 「❤️+莫莫」：红色的那位和莫莫
        got["here"].append(red["u"])
    if guest and (m := re.fullmatch(r"[^\w@]*([^\W\d_][\w·]{1,7})[ \t]+@([\w·\-]+)\W*", s)) and not _find(m[1], crew):  # 「飞行嘉宾:」下一行「安安 @某某」：一个人，前面是怎么称呼
        s = f"{m[1]}@{m[2]}"
    row = not guest and re.fullmatch(r"[^\w@]*[^\W\d_][\w·]{0,11}\s+@[^\W_]+[_\-]?\W*", s)  # 「莫莫 @今天也要早睡」：名单上一行一位，账号是她自己的
    for part, fly in _flights(s, guest):
        beats, paired = dict(reversed(x) for x in re.findall(rf"({_HEART})[^\w@]*@([\w·\-]+)", part)), len(re.findall(_HEART, part)) == part.count("@")  # 「🩷@甲 🤍@乙」：一人一颗心；「💙@琉璃今天也很困」是她的颜色、写着她的名字：改过名的也是她；「💙@琉璃_别的团」是客人
        for at in re.findall(r"@([\w·\-]+)", part):
            m = next((m for m in crew if norm_name(m.get("a") or "") == norm_name(at)), None) or next((m for m in crew if _key(at) in map(_key, filter(None, (m.get("k") or "").split("|")))), None) or not fly and next((m for m in crew if m["n"] and m["r"] and _key(at) == _key(m["n"] + m["r"]) or paired and m["c"] and m["c"] == HEARTS.get(beats.get(at)) and not re.search(r"[_\-](?!备战|决战|倒计时|生[日诞]|\d)\w", at) and any(len(k := _key(x)) > 1 and _has(k, at) for x in (m["n"], m["r"]))), None) or not fly and any(x in _key(at) for x in mine) and _find(split(unicodedata.normalize("NFKC", at), mine)[0], crew)
            if m:
                (got.setdefault("flew", []) if fly else got["here"]).append(m["u"])
            elif not _OFFICIAL.search(at):
                ours = not fly and (not crew or any(x in _key(at) for x in mine))
                (got["plus"] if ours else [] if row and not fly else got["guest"]).append(at)
                got.setdefault("at", []).append(at)
                if paired and not ours and not fly and len(beats) == part.count("@"):  # 「❤️@请来的某某」：这颗心是客人的，不拿去按颜色找自家的人
                    part = part.replace(beats[at], " ", 1)
        for nick, at in _NICK.findall(part) if fly else ():  # 「氿音@金枪鱼仙人拿哦」：账号没写名字的这一位叫氿音
            if at in got.get("at", ()) and not _NOT_NICK.search(nick) and not _find(nick, crew):
                part = part.replace(f"{nick}@{at}", " ")
                got.setdefault("nick", {})[at] = nick
        ats = re.findall(r"@[\w·\-]+", part)
        if len(ats) > 1:  # 「@甲 @乙 聚一场8号馆 我们不见不散」：账号写完以后的话，对得上人的才算名字
            a, b, c = part.rpartition("@")
            tail = re.sub(r"^[\w·\-]+", "", c)
            part = a + b + c[:len(c) - len(tail)] + " " + " ".join(w for w in re.split(r"[、,，/&+\s]+", tail) if re.fullmatch(rf"[\W_]+|{_HEART}.*", w) or _find(w, crew) or _FLY.search(w))
        part = re.sub(r"@[\w·\-]+", " ", part)
        if not fly:
            some = [m["u"] for x in re.findall(r"(?<=[\s、,，/])\(([\w·]{1,12})\)", part) if (m := _find(x, crew))]  # 「甲 乙 (丙) 丁」：丙来不来没说准
            got.setdefault("maybe", []).extend(some) if some else None
            if len(items := [x for x in re.split(r"[、,，/]", part) if x.strip()]) > 2 and all(re.fullmatch(rf"\W*{_HEART}\s*\w{{1,3}}\W*", x) for x in items) and sum(bool(re.search(r"\d", x)) for x in items) == len(items) and not any(_find(re.sub(r"\W", "", x), crew) for x in items):  # 「❤️66,💜99,💚小8」：颜色后面跟的是代号
                part = "".join(re.findall(_HEART, part))
            hearts = re.findall(_HEART, part)
            if len(hearts) > len(each := [x for x in re.split(r"[、,，/]", re.sub(r"\([^()]*\)", "", part)) if x.strip()]) > 1 and all(re.fullmatch(rf"\W*(?:{_HEART}\s*)+[\w·]+\W*", x) for x in each):  # 「💚💙甲、💛乙、🩷丙」：两颗心说的是同一个人
                hearts = []
            signs = [c for c in re.sub(rf"{_HEART}", "", part) if unicodedata.category(c) == "So" and c not in "✨🎄👩🎤🔔➕"] if re.fullmatch(r"[\W_]+", part.strip() or "x") else []
            if ats and len(hearts) + len(signs) <= len(ats) and len(hearts) < len(ats) or not ats and not hearts and len(signs) == 1 and got["here"]:  # 「❄️@甲」：账号前面的图标，说的就是她
                signs = []
                hearts = [] if ats else hearts
            if ats and len(hearts) == len(ats) and (len(ats) > 1 or re.match(rf"\W*{_HEART}\W*@", s)):  # 「🤍🧊@甲_某团」：她的颜色和小图标
                signs = []
            if len(signs) == len(hearts) > 2 and len(hearts) + len(signs) > len(crew) > 0:  # 「🩷💛💚🤎×🦭🐕🐈🐭」：同样几个人，各写了两遍
                signs = []
            got["dots"] += hearts + signs
        if re.search(r"。|将于|感谢", part):  # 「飞行研究员@某某 将于1月2日结束……」：一句话，只认写了账号的
            continue
        for x in re.finditer(r"(?<![\w\-])([^\W\d_][\w·]{0,23})-([^\W\d_][\w·]{0,23})(?![\w\-])", part) if fly else ():  # 「某某团-安安」「安安-某某团」：一个人，后面或前面是她的团
            if len(who := [w for w in x.groups() if norm_name(w) not in _homes()]) == 1:
                team = next(w for w in x.groups() if w != who[0])
                she = _find(who[0], crew)
                she = she if she and not any(n in _key(she.get("a") or "") for n in mine) else None  # 表上有她、账号不带自家团名：常来支援的那位；带自家团名的只是同名
                part = part.replace(x[0], f" {who[0]} " if she else " ", 1)
                got["guest"] += [] if she else [f"{who[0]}-{team}"]
        for w in re.split(r"[、,，/&+\s;；]+", re.sub(rf"{_HEART}|\([^)]*\)|[^\w\s、,，/&+·・ー'.]", " ", part)):
            if not fly and "切" in w[1:-1] and re.fullmatch(r"[\u4e00-\u9fff]{3,8}", w) and (some := _short(w, crew)):  # 「甲切乙丙」：有一位就叫切切
                got["here"] += some
                continue
            if "切" in w and (x := _find(w, crew)) and "切" in x["n"] and _key(x["n"]) in _key(w):  # 有一位就叫切切
                (got.setdefault("flew", []) if fly else got["here"]).append(x["u"])
                continue
            if not re.search(r"\w", w) or len(w) > 16 or _key(w) in mine or re.search(r"地下偶像|地下アイドル|starlink偶像|地偶$", w) or re.fullmatch(r"[\d.]+|\.*全文|网页链接|(?:研修|练习|预备|见习|实习|候补|训练)生|成员|嘉宾|的|和|以及|欢迎|感谢|SP|暂?无|没有|随机\S{0,3}|[待未][定公通]\S{0,3}|保密|神秘\S{0,3}|惊喜\S{0,3}|秘密|敬请期待|电切\S*|\S{0,4}(?:特典|切|演出|舞台|活动|时间|结束后?|开始|环节|到场|入场|合影|物贩)\S{0,4}|之?后|现场|均可|员|常驻|门票\S{0,4}|[\u4e00-\u9fff]{0,3}[红橙黄绿青蓝水紫粉白黑灰银金棕草]色|(?:一定|肯定)?(?:参加|到场)|\S+因\S{0,6}(?:原因|不适|行程|冲突|安排)\S*|\S*(?:不参[与加]|仅(?:参|限|出席))\S*", w) or crew and re.fullmatch(r"\S{2,}了[吧吗呢哦啦喔]|祝\S{3,}|\S{2,}快乐|一起\S{3,}|\S{5,}[吧啦呀哦]", w):
                continue
            w = _bare_name(w)
            if not fly and not _find(w, crew) and len(hs := re.findall(rf"({_HEART})\ufe0f?[ \t]*{re.escape(w)}(?!\w)", part)) == 1 and part.count(hs[0]) == 1 and (x := _kin(hs[0], w, crew)) and x["u"] not in got["here"]:  # 「🧡皮皮莫」：外号
                got["here"].append(x["u"])
                continue
            if fly and any(len(_key(w)) > 1 and _key(w) in _key(at) for at in got.get("at", ())):  # 「花枝@高级的花枝仙人」：同一个人
                continue
            m = _find(w, crew)
            m = m if not fly or m and len(_key(w)) > 1 and (_key(w) in map(_key, (m["n"], m["r"], m["n"] + m["r"])) or any(_key(x).endswith(_key(w)) for x in (m.get("k") or "").split("|"))) else None  # 飞行的那位正好是成员表上的，也是她
            (got.setdefault("flew", []) if fly else got["here"]).append(m["u"]) if m else got["guest" if fly else "plus"].append(w)


def _aside(line: str, crew: list[dict]) -> list[str]:
    """名单下面另起一行的研修生：去掉图标和括号，剩下的全是这个团的人。名单换了行、下一行只有一个名字的，也是。"""
    if re.fullmatch(r"\w{2,12}", line) and (m := _find(line, crew)) and _key(line) in (_key(m["n"]), _key(m["r"]), _key(m["n"] + m["r"])):
        return [m["u"]]
    if len(some := re.split(r"[\s、,，]+", line.strip())) > 1 and all(re.fullmatch(r"\w{2,12}", w) and (m := _find(w, crew)) and _key(w) in (_key(m["n"]), _key(m["r"]), _key(m["n"] + m["r"])) for w in some):  # 折到下一行的「莫莫 琉璃」，个个都是自家的人
        return [_find(w, crew)["u"] for w in some]
    if not re.search(r"\((?:研修|练习|预备|见习|候补|训练)", line):
        return []
    words = [w for w in re.split(r"[\W_]+", re.sub(r"\([^)]*\)", " ", line)) if w]
    got = [_find(w, crew) for w in words]
    return [m["u"] for m in got] if got and all(got) else []


def _bare_name(w: str) -> str:
    """「飞行成员小啊橙」「练习生小兔」→ 名字。"""
    return re.sub(rf"^(?:{_FLY.pattern}|练习生|研修生)(?=\w)", "", w)


_LENT = re.compile(r"[🈚无無]\s*本番\W{0,3}?\s*([^\n✈🛫🛩@]{1,40}?)\s*[✈🛫🛩]\s*@?([\w·\-]{2,24})")


def lent(p: dict, crew: list[dict]) -> list[tuple[str, list[str], str]]:
    """「12.31 成都 无本番 薄荷猫、七鱼✈️某团」「12.31🈚️本番💙💖✈️@某团」：自己团那天不演，这几位去了别的团 → [(哪天, 她们的账号, 哪个团)]。"""
    out = []
    for line in unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "").split("\n"):
        if not (m := _LENT.search(line)) or not (day := next((d for x in _DAY.finditer(line) if x.end() <= m.start() and (d := _date(x, p["at"]))), None)):
            continue
        hearts = {_heart(h) for h in re.findall(_HEART, m[1])}
        hearts = {h if any(x["c"] == h for x in crew) else next((x["c"] for x in crew if x["c"] and h and _near(x["c"], h)), h) for h in hearts}  # 水色的她排名单时用的是 💙
        her = [x["a"] for x in crew if x["a"] and (x["c"] in hearts if hearts else any(_key(n) in {_key(w) for w in re.split(r"[\s、,，/&+和]+", m[1])} for n in (x["n"], x["r"]) if n))]
        if len(her) == (len(hearts) or len([w for w in re.split(r"[\s、,，/&+和]+", m[1]) if w])):
            out.append((day.isoformat(), her, m[2]))
    return out


def _flights(s: str, guest: bool) -> list[tuple[str, bool]]:
    """把一行名单分成自家成员和飞行嘉宾两半。「粥舟(飞行)」只算这一个人。"""
    if guest:
        return [(_FLY.sub(" ", re.sub(r"(?<=\w)(?:仅|只|将|会)\S.*$", "", s) if "@" not in s else s), True)]  # 「支援成员可可仅参与演出环节」
    s = re.sub(r"[^\w\s、,+(]+\s*\(\s*\?\s*飞行[^)]{0,2}\)", " ", s)  # 「🍬(?飞行)」：还没定是谁
    out, rest = [], s
    for m in re.finditer(rf"(?:{_HEART})?((?:(?!{_HEART})[^、,，/\s()])+)\s*\(\s*(?:{_FLY.pattern}|支援)\s*\)|(?:{_HEART}\s*)?\(\s*(?!常驻|本|限定|特邀)([\w·]{{1,12}}?)\s*飞行(?:嘉宾|成员)?\s*\)|(?:(?<=[、,，/&+\s])|^)(@?[\w·\-]+)\s?[✈🛩](?=\s*(?:[、,，/&+]|$))", s):  # 「小舟(飞行)」「💜(小舟飞行)」「小舟✈️」
        out.append((next(filter(None, m.groups())), True))
        rest = rest.replace(m[0], " ")
    a = _FLY.split(rest, 1)
    return [(a[0], False), *((x, True) for x in a[1:]), *out]


_TRAD = {"成員": "成员", "參演": "参演", "飛行": "飞行", "嘉賓": "嘉宾", "服裝": "服装", "衣裝": "衣装", "無法": "无法", "請假": "请假", "王牌宇航员": "飞行"}


_SELL = re.compile(r"^\W*(?:\w{0,6}(?:上线|开售|预售|下架|上架|售卖|贩售|预约|预定|截止|开票|开奖|抽奖|交付|发货)\w{0,4}(?:时间|日期)?)\s*[:|]|^[^:]*(?:预约|预售|贩售|售卖)\W{0,3}(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}\s*日?\s*[-~–—至到]|^[^:]*截止?至?到?\W{0,3}(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}\s*[日号]?")
_BARE_DAY = re.compile(r"^\W*(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])\s*日?(?:\s*[&/]\s*\d{1,2})?\s*(?:\([^)]{1,4}\))?[^:@]{0,24}$")
_SPAN = re.compile(r"(?:(?<![\d.:])|(?<=(?<!\d)20\d\d[年./-]))(1[0-2]|0?[1-9])([./月])(3[01]|[12]\d|0?[1-9])\s*[-~–]\s*(3[01]|[12]\d|0?[1-9])(?=日|\s*$|\s+[^\d\s:]|[^\d\s.:点月/%张元米折人个小分h万])", re.M)  # 「1.1-2衣装预告」：1.1 和 1.2 两天
_LONE = re.compile(rf"^\W*{_HEART}[\s\ufe0f]*([\w·]{{1,14}})\s*(?:@[\w·\-]+)?[^\w]*$")  # 「🩶 起子Sonic」「🧡 绯绯Samiru @是绯绯啊w」
_PAIRS = re.compile(rf"\W*?(?:{_HEART}[\s\ufe0f]*[\w·]{{1,10}}[\s、,，/]*){{2,}}\W*")
_RULE = re.compile(r"[\W_]{4,}")
_RANGE = re.compile(r"^\W*((?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9]))\s*日?\s*[-~–—&、至到和]\s*((?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9]))\s*日?[^\w]*$")  # 「2027.1.1-1.2」单独一行：下面的名单两天都算
_ACROSS = re.compile(r"(?<![\d.:/])(1[0-2]|0?[1-9])([./月])(3[01]|[12]\d|0?[1-9])日?\s*[-~–—至到]\s*(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])(?:日|(?![\d.:]))")


def _each(m: re.Match, at: dt.datetime) -> str:
    """「12.31-1.1 in杭州」：两三天都写出来，后面的名单每天都算。隔得久的不是演出，照原样。"""
    try:
        a = dt.date(at.year, int(m[1]), int(m[3]))
        b = dt.date(at.year + (int(m[4]) < int(m[1])), int(m[4]), int(m[5]))
    except ValueError:
        return m[0]
    return "&".join(f"{x.month}{m[2]}{x.day}" for i in range((b - a).days + 1) if (x := a + dt.timedelta(days=i))) if 0 < (b - a).days < 4 else m[0]


_TRIP = re.compile(rf"^\W*(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d)日?[^:@🎂]*?((?:{_HEART}[\s\ufe0f+]*){{2,}})(?:[+✈🛩\ufe0f\s]+|网页链接\s*)?$")  # 行程表里的一行：「12.31武汉💙🖤🤍」「1.16上海🩷💜✈️」
_TRIP_ALL = re.compile(r"^\W*(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d)日?[^\S\n]*(?:\([^)\n]{1,4}\)[^\S\n]*)?(?!\d)[^\s:@🎂,，。!！?？][^:@🎂,，。!！?？]{0,15}[^\S\n]全员\s*$")  # 「1.1厦门 全员」
_MMDD = re.compile(rf"(?m)^([^\w\n]*)(0[1-9]|1[0-2])([0-2]\d|3[01])(?=[ \t]+(?:{'|'.join(CITIES)})|[ \t]*[^\W\d][^\n:,，。!！]{{0,16}}?(?:生[日诞]|毕业|周年)[ \t]*(?i:sp|祭|专场|限定|one ?man))")  # 「0101 温州 某某拼盘」「0102莫莫生日SP限定活动|特典说明」
_HEARTED = re.compile(rf"(?:[^\w@]*{_HEART}[^\w@]*@[\w·\-]+){{2,}}[^\w@]*")  # 「💗@甲 💜@乙」
_COUNT = "两三四五六七234567"
_ALL_DAYS = re.compile(r"(?m)^\W*(?:(?:本周|以上|这)?([两三四五六七2-7])[日天场]|(?:以上|本周)(?:所有|全部)?)(?:的?(?:行程|活动|演出|场次))?[均都皆][为是]?全员(?:出席|出勤|出演|参演|到场)")  # 「四日行程均全员出席」写在最后
_EVERY_DAY = re.compile(r"([^\s,，。;；!！?？、]{2,30}?)\s*(?:([两三四五六七2-7])[日天]|全程)都?全勤(?=[啦了哦喔噢呀咯]|\W|$)(?!\s*(?:\(|票|特典)|[^\n]{0,24}(?:可以?|领|换|除|奖|礼|福利|特典|票根)|[\s\S]{0,40}(?:获得|赠|送|兑|集齐|抽))")  # 「某团三日全勤」：全员那几天都来；「四天全勤可以获得团切」「三日全勤特典」说的是观众
_BOTH = re.compile(r"^\W*(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}\s*日?\s*[&、和]\s*(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}(?!\d)")
_DETAIL = re.compile(r"^\W*(?:(?:本[场日次周])?\s*(?:出席|参与|出勤|出演|参演|登场|演出|活动|特典|时间|地点|地址|场地|舞台|服装|飞行|缺席)|OPEN|START)|^\W{0,3}[📍🎤⏰📸👗👩👯🕐-🕧]", re.I)
_NICK_AT = re.compile(r"^\W*[\w·]{1,12}\s*@[\w·\-]+\W*$")  # 「鼠鼠@某某账号」
_TAGS_ONLY = re.compile(rf"^(?:\W{{0,4}}|{_HEART}\s*)@[\w·\-]+(?:[^\w@(]{{0,12}}(?:\([^)@]{{1,8}}\)[^\w@(]{{0,8}})?\(?@[\w·\-]+)*\W*(?:\([^)]{{1,8}}\))?\W*$")


_ON_STAGE = re.compile(r"(?:演出|表演|出演|舞台|登台|上台|排练)(?:时间)?\W{0,3}\d|🎤|⏰\W*\d")
_ONE_LIST = re.compile(r"^\W*(?:本周|派对|活动)?(?:(?:出席|出勤|出演|参演|(?<=派对|活动)(?:参加|参与)(?=成员)|(?<!派对|活动)(?:参加|参与)(?=(?:成员|人员)[^\w\s@::]{0,3}\s*[::]))(?:成员|人员|名单|メンバー)?|演出(?:成员|人员|名单|メンバー))[^\w\s@::]{0,3}\s*[::]\s*(.*)$")
_DAY_HEAD = re.compile(r"[^\w【《「『]*(?:day\s*\d\W*)?(?:[\u4e00-\u9fff]{0,4}(?:时间|日期)\W*)?", re.I)  # 「🗓12月26日」「🎤Day1演出时间:12月19日」：说的是哪天演出
_NOT_SHOW = re.compile(r"截止|预约|预售|上线|上架|下架|售|兑换|有效|生日快乐|🎂(?![^\n]*(?:[sS][pP](?![a-z])|祭|专场|[Ll][Ii][Vv][Ee]))|电切|宿题|暂休|毕业|往期|过往|领取|(?:信息|情报|行程|预告|安排|详情)\W*$")


_BEFORE = re.compile(r"(?:([在于为]\s*)|(?<![\d./]))(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月/.]\s*(?:3[01]|[12]\d|0?[1-9])(?![\d./])日?\s*(?:\([^)\n]{1,4}\))?\s*(?:(?:晚上?|早上?|下午|中午)?\s*\d{1,2}(?::\d\d|[点时]半?)\s*|(?(1)|(?!)))之?前(?![特场后往夜排半段])")


def _till(text: str) -> str:
    """「开放留切预约至」下一行「12.29 23:59」：说的是截止，不是哪天演出。「请在12.30 18:00前dm」也是。"""
    text = _BEFORE.sub(lambda m: m[1] or "", text)
    text = re.sub(r"(?m)^([^\n]*(?:预约|留切|电切|报名|购买)[^\n]*?(?:至|截止|截至)\W{0,3})(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月/.]\s*(?:3[01]|[12]\d|0?[1-9])日?\s*(?:\([^)\n]{1,4}\))?\s*\d{1,2}:\d\d[ \t]*$", r"\1", text)
    return re.sub(rf"(?m)^([^\n]*(?:至|截止|截至)\W*\n\W*)(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月/.]\s*(?:3[01]|[12]\d|0?[1-9])日?\s*(?:\([^)\n]{{1,4}}\))?\s*\d{{1,2}}:\d\d[ \t]*$", r"\1", text)


def _day_marks(text: str) -> str:
    """「🕕8.23-8.24 in 某馆」下面分「DAY1🎵」「DAY2🌈」两段，各写各的时间：给每段补上是哪天。"""
    span = [*re.finditer(r"(?<![\d.])(?:20\d\d[./年])?(\d{1,2})[./月](\d{1,2})日?[ \t]*[-~–—&][ \t]*(?:20\d\d[./年])?(\d{1,2})[./月](\d{1,2})日?(?![\d.])", text)]
    rows = [*re.finditer(r"(?mi)^[^\w\n]*day[ \t]*([1-3])[^\w\n]*$", text)]
    if len(span) != 1 or [m[1] for m in rows] != [str(i + 1) for i in range(len(rows))] or len(rows) < 2 or rows[0].start() < span[0].end():
        return text
    m = span[0]
    try:
        first, last = dt.date(2028, int(m[1]), int(m[2])), dt.date(2028, int(m[3]), int(m[4]))
    except ValueError:
        return text
    if (last - first).days != len(rows) - 1:
        return text
    who = m_[0] if (m_ := re.search(r"(?m)^[^\w\n]*(?:出席|出演|参演)(?:成员|人员)[ \t]*:[^\n]*\S[^\n]*$", text[:rows[0].start()])) and not re.search(r"(?:出席|出演|参演)(?:成员|人员)?[ \t]*:", text[rows[0].start():]) else ""  # 名单只在上面写了一次：两天都是她们
    for i, r in reversed([*enumerate(rows)]):
        d = first + dt.timedelta(days=i)
        text = text[:r.start()] + f"{d.month}.{d.day}" + (f"\n{who}" if who and i else "") + text[r.end():]
    return text


def _date_first(text: str, near) -> str:
    """一场一段、名单写在日期上面的（「演出名单:…」空一行「📅日期:12.25」，下一段又是名单、日期）：把日期提到名单上面。"""
    lines = text.split("\n")
    when = [i for i, l in enumerate(lines) if (m := _DAY.search(l)) and _DAY_HEAD.fullmatch(l[:m.start()]) and not _NOT_SHOW.search(l) and near(m)]
    wear = [i for i, l in enumerate(lines) if _WEAR.match(l.strip()) or _MEET_WEAR.match(l.strip())]
    if len(wear) > 1 and [i + 1 for i in wear] == when and all(not l.strip() or re.fullmatch(r"\W*[「『【][^\n]*[」』】]\W*", l) for l in (lines[i - 1] if i else "" for i in wear)):  # 「特典衣装:私服」下一行「活动时间:12月5日…」，隔一行又是一段
        for i in wear:
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
        return "\n".join(lines)
    who = [i for i, l in enumerate(lines) if (m := _ONE_LIST.match(l.strip())) and m[1].strip()]
    if len(who) != len(when) or len(who) < 2 or any(a > b for a, b in zip(who, when)) or any(b > a for a, b in zip(who[1:], when)):
        return text
    for a, b in zip(who, when):
        lines[a:b + 1] = [lines[b], *lines[a:b]]
    return "\n".join(lines)


_ICON_WEAR = re.compile(rf"(?m)^([ \t]*)(👗|🎀)\ufe0f?[ \t]*(?=打歌服[^\w\n]*$|(?!{_NO_DRESS}|{_DRESS}))(?![^\n]*(?:[Ll]ive|LIVE|sp\b|SP\b|团体|特典|[券切]|预约|返场|上线|宿题|周年|生日|生诞|活动|情报|全文))([^\s:|@【「][^\n:|@]{{1,11}}?)[ \t]*$")  # 「🎀中华风」：前后几行是「⏰出演…」「📍某某剧场」


def _labels(text: str) -> str:
    """把名单、衣装的各种标签写法理成「标签:内容」。"""
    text = re.sub(r"(?m)^(\W*)(?:(?:行动|派遣|值班|出动)(?:成员|人员|角色)|(?:出席|出演|参演|登场)角色)(?=\s*[:|\]】]|\s*\n\s*@)", r"\1出席成员", text)  # 「行动成员:」「[派遣人员] 全体出动」「出动角色:❤️🩵」
    text = re.sub(r"(?m)^([^\w\n]*(?:出席|出演|参演))[\u4e00-\u9fff]{0,3}(?:[乘船团组队店干]员|旅客|乘客|住民|学生|机组)(?=[ \t]*:)", r"\1成员", text)  # 「出席裂车乘员:」
    if not re.search(r"出席|出演|参演|(?:演出|表演|参与|参加|出勤)(?:成员|人员)", text):  # 「特典成员:Momo、Ruri」：没有别的名单，写的就是谁来
        text = re.sub(r"(?m)^([^\w\n]*)特典成员(?=[ \t]*:[ \t]*\S)", r"\1出席成员", text)
    text = re.sub(r"(?mi)^([^\w\n]*(?:演出|舞台)?(?:服装|衣装)[ \t]*:)[ \t]*\n[^\w\n]*part[ \t]*1[^\w\n]*(?=\w)", r"\1", text)  # 「演出服装:」下面「【Part 1】公式服」「【Part 2】…」：写第一套
    text = re.sub(r"(?mi)^([^\w\n]*(?:(?:20\d\d[./])?1?\d[./月][0-3]?\d日?[ \t]+)?)(?:(?:音乐|分享|沙龙|年会|派对|跨年|活动){1,3}(?:出席|出演|参演)|(?:出席|出演|参演|登场)[ \t]*(?!DJ|VJ|MC|time|date|live|band|guest|place|hall|day)[a-z]{2,10})(?=[ \t]*:[ \t]*\D)", r"\1出席成员", text)  # 「音乐沙龙出席:甲乙丙」「出演UMI:🪼🪸🐬」：自家成员有个统称
    text = re.sub(rf"(?m)^([^\w\n]*(?:(?:20\d\d[./])?1?\d[./月][0-3]?\d日?[ \t]+)?(?:出席|出演|参演)(?:成员)?:[ \t]*[\u4e00-\u9fff]{{2,8}})[ \t]*~+[ \t]*(?=[\u4e00-\u9fff])", r"\1\n", text)  # 「出席:甲乙丙~一起跨年吧!」
    text = re.sub(r"(?m)^\W*本[场次]\s*(?:活动|演出|公演)?\s*:?\s*([^\s:,，、|/][^\n:。]*?[,，、|/][^\n:。]*?)\s*[|,，、]?\s*(?:共?[一二两三四五六七八九十\d]+\s*[位人名]|全员)\s*(?:共同|一起)?(?:出席|出演|参演|参加|[参參][与與])\W*$", r"出席成员:\1", text)  # 「【本次活动A|B|C|三位参与】」
    if re.search(r"(?m)^\W*(?:⏰|🕐|🕒|⏱|🎤)[^\n]*\d:\d\d", text) and re.search(r"(?m)^\s*(?:📍|🏠|🚩|🗺)", text):
        text = _ICON_WEAR.sub(r"\1衣装:\3", text)
    text = re.sub(rf"(?m)^[^\w\n]*[🎤💃][^\w\n]*\n(?=[ \t]*(?:{_HEART}[ \t\ufe0f]*){{3,}}$)", "出席成员:", text)  # 「🎤 :」下一行「❤️🩵🩷」
    if "祷告" in text:  # 她们把特典叫「祷告」，「🪞小羊恶魔」那一行是穿什么
        text = re.sub(r"(?m)^([ \t]*)🪞\ufe0f?[ \t]*(?=[^\s:|@]{2,10}[ \t]*$)", r"\1衣装:", text)
    text = re.sub(r"(?m)^(\W*)排练(?=(?:名单|成员|人员)\s*[:|])", r"\1演出", text)  # 公开排练也是上台
    text = re.sub(r"(?m)^(\W*(?:任务|演出|舞台|特典))装备(?=\s*[:|])", r"\1服装", text)
    text = re.sub(r"(?mi)^(\W*)(?:行动(?:服装|衣装|装备)|costumes?|outfits?)\s*[:|∞]\s*", r"\1衣装:", text)  # 「Costume:新年红色系自搭」「行动衣装∞新年」
    text = re.sub(r"(?m)^([^\w\n]*)(?:行动|出击|作战|本次)编队[ \t]*[:|∞][ \t]*(?=\S)", r"\1出席成员:", text)  # 「行动编队∞莫莫Momo|琉璃Ruri|✈️某某(@某某 )」
    text = re.sub(rf"(?m)^(\W*特典(?:服装|衣装))\s*[为是]\s*(?!{_NO_DRESS})(?=\S)", r"\1:", text)  # 「*特典服装为新年私服1」
    text = re.sub(r"(?m)^\W*(?:本[场次日周])?(?:[上下]半场)?(?:(?:舞台|演出)\s*(?:[及和与&]\s*特典会?)?|特典会?)\s*[,，]?\s*将?[是为]\s*[『「《【]([^』」》】\n]{2,14})[』」》】]\s*主题(?:\W*$|[ \t]*\([^()\n]*\)\W*$)", r"衣装:\1主题", text)  # 「本场舞台及特典会,将是『小熊猫🐼』主题」
    text = re.sub(r"(?m)^\W*((?:全新|新款?)?[ \t]*(?:原创)?[^\s:|@,，、。!！?？\d]{0,8}(?:打歌服|衣装))[ \t]*(?:全新)?(?:初次?登场|初披露|首次(?:登场|亮相|披露))\W*$", r"衣装:\1", text)  # 「🦋全新原创打歌服初登场」
    if re.search(r"(?m)^\W*掉落书页\s*:", text):  # 「📖中华娘」「🔍掉落书页:甲、乙」：学院的团把穿什么写成翻到哪一页
        text = re.sub(r"(?m)^\W*📖\s*([^\W\d][^\n:|@]{1,10}?)\s*$", r"衣装:\1", text)
    text = re.sub(r"(?m)^(\W*(?:仅|只有)?\s*[平終终前后後]特)\s*\(([^()\n]{1,12}(?:服装|衣装|打歌服|私服|制服|常服))\)[ \t]*$", r"\1\n特典服装:\2", text)  # 「仅后特(麻将服装)」
    text = re.sub(r"(?m)^(\W*(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])日?(?:\([^)\n]{1,4}\))?)\s*(?=👗\s*[:|])", r"\1\n", text)  # 「12.26👗:圣诞系列」
    text = re.sub(r"(?m)^(\W*(?:本[周场日次])?(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|名单|阵容|メンバー)?)\s*\((?![^()\n]*(?:特典|切|缺|请假|除|飞行|\d[./月]))[^()\n]{1,14}\)\s*(?=[:|])", r"\1", text)  # 「出席(仅SP):」「出席成员(3人):」
    text = re.sub(r"(?mi)^([^\w\n]*)本[场日次周][^\n:@，。,]{0,24}?((?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员))(?:阵容|名单)?[ \t]*[为是有]?[ \t]*:[ \t]*(?=@)", r"\1\2:", text)  # 「本次某某团参演成员阵容为:@甲 @乙」
    text = re.sub(r"(?mi)(?<=[^\W_])[ \t]+(?:携手|联合|以及|还有|和|与|&|\+)[ \t]*(?:飞行|支援|support)[ \t]*(?:support|成员|嘉宾|members?|[ \t])*:?[ \t]*(?=@|\.\.\.全文|$)", "\n飞行嘉宾:", text)  # 「@甲 @乙 携手飞行Support members@丙 @丁」
    text = re.sub(rf"(?m)^(\W*(?:本[周场日次])?(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员|名单|阵容))[为是][ \t]*:?\s*(?!准)(?={_HEART}|@|\w)", r"\1:", text)  # 「出席成员为❤️💙」
    text = re.sub(rf"(?m)^([^\w\n]*?)[👥👯👭]\ufe0f?\s*[•·:|]?\s*(?=全员|{_HEART})", r"\1出席成员:", text)  # 「👥 • 全员」
    text = re.sub(r"(?<=[\w)])\s*[-–—]?\s*(?:所属)?团体\s*:\s*@[\w·\-]+", "", text)  # 「莫莫Momo -团体:@某某_Official」：@ 的是她所在的团
    text = re.sub(rf"(?m)^(\W*?)[\[【「『]\W*({_DRESS})\s*[】\]」』]\s*?[:|]?", r"\1\2:", text)  # 「【演出衣装】盛夏服」「本日衣装」
    text = re.sub(r"(?m)^([^\w\n]*👗[^\w\n]*)(演出|出演|表演|公演)[ \t]*:[ \t]*(?!\d)([^\s@][^\n@]*)(?:\n([^\w\n]*特典)[ \t]*:[ \t]*(?=[^\W\d][^\n:@]{0,12}$))?", lambda m: f"{m[1]}{m[2]}服装:{m[3]}" + (f"\n{m[4]}服装:" if m[4] else ""), text)  # 「👗演出:打歌服2」下一行「特典:私服」：说的是穿什么
    if re.search(r"妆造\s*:[^\n]*(?:@|老师|工作室)|(?:摄影|后期|修图|毛娘)\s*[:@]", text):  # 「妆造:@某某老师 摄影:@某某」：说的是谁给化的妆
        text = text.replace("妆造", "化妆")
    if re.search(r"出席|出演|参演", text):  # 「…支援成员@某某 服装 中华风 电切请dm」「出席成员:…|衣装💃新年|演出时间…」：先另起一行
        text = re.sub(rf"(?<=[^\s|])[ \t|]+(?=(?:{_DRESS})(?<!打歌服)(?:[ \t]+|{_ICON})(?!{_NO_DRESS})[^\s|@:]{{2}})", "\n", text)
    text = re.sub(rf"(?m)^([^\w\n]*(?:{_DRESS})(?<!打歌服))(?:[ \t]*{_ICON}{{1,2}}[ \t]*:[ \t]*|(?:[ \t]+|[ \t]*{_ICON}{{1,2}}[ \t]*|为[ \t]*:?[ \t]*)(?=[【「『]?[^\s|@:][^\s|@])(?!{_NO_DRESS}))[【「『]?((?:演出[ \t]*/[ \t]*特典[ \t]*:[ \t]*)?[^\s|@】」』]+)[】」』]?", r"\1:\2\n", text)  # 「服装 朋克女仆」「衣装👗:万圣」「演出/特典服装为扑克打歌服」「衣装 演出/ 特典:粉红」
    text = re.sub(rf"(?m)^(\W*(?:出席|出演|参演)?成员\s*:\s*(?:{_HEART}\ufe0f?\s*){{2,}})\((?![^()\n]*(?:初披露|仅|出席|出演|环节|飞行|特典|缺席|请假|除|研修|见习|人|待定|跟随|支援|兼任|回归|毕业|暂休|\d))([\w\s]{{2,10}})\)[ \t]*$", r"演出服装:\2\n\1", text)  # 「成员:🩷💙💛❤️(格蕾女仆)」：那天穿的
    return re.sub(rf"(?m)^(\W*(?:{_DRESS}|(?:本[场日次])?(?:特典会?|见面会?|祷告)(?:服装|衣装)))[ \t]*[:|]?[ \t]*\n(?![^\w\n]*\d{{1,2}}\s*[./月]\s*\d(?!\s*(?:版|代|号|原创|限定)*(?:打歌|公式|演出|训练|制|私|常)服))(?!\W*\w{{0,4}}(?:阵容|成员|人员|名单|时间|地[点址]|场[地馆]|票价|购票)\W*$)(?=[^:|@\n\[【]{{2,24}}$)", r"\1:", text)  # 「⌖ 演出服装」下一行才写「打歌服」


_ROUND = dict(zip("🔴🟠🟡🟢🔵🟣⚫⚪🟤🟥🟧🟨🟩🟦🟪⬛⬜🟫", "红橙黄绿蓝紫黑白棕" * 2))


def _dress(raw: str) -> str:
    """当天穿什么：去掉图标；只写了图标的「🎄🎀」原样留着；太长的在括号、空格那里断开。"""
    if re.fullmatch(r"\W*全[员員体體]\W*", raw) or re.match(r"\s*图[ \t]*\d[^、,，\n]{1,8}[、,，][ \t]*图[ \t]*\d", raw):  # 「出席成员:❤️💙(全员)」；「图2莫莫、图3琉璃」：说的是看哪张图
        return ""
    if re.fullmatch(r"\W*🆕\W*|\W*(?:new|新(?:衣装|服装)?)\W*", raw, re.I):  # 「演出服装:🆕」
        return "新衣装"
    raw = re.sub(r"(?<=中华)🀄\ufe0f?", "", raw)  # 「中华🀄️麻将」
    raw = re.sub(r"^\s*((?:[Pp]|图)\s*\d{1,2})\s*\([^()]*\)\s*$", r"\1", raw)  # 「P8(演出和特典都是这一套)」：说的是看第几张图
    raw = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+[Pp]\d{1,2}\s*$", "", re.sub(r"^\s*全[员員](?:变身|身着|换上|穿着?)[ \t]*(?=\S)", "", raw))  # 「中华风 P1」「全员变身某某打歌服」
    if m := re.fullmatch(rf"\s*({_HEART})\ufe0f?[ \t]*(主题|系列?)\s*", raw):  # 「服装关键词:💛主题」
        return f"{HEARTS[m[1]]}色{m[2]}"
    raw = re.sub(r"\s*\(\s*图[^()]{0,10}\)|(?<=\S)\s*[,，、&+/]\s*sp\W*(?:$|(?=(?:特典|物贩)(?:服装|衣装)))", "", re.sub(r"^\s*-\s+(\S.*?)\s*-\s*$", r"\1", raw), flags=re.I)  # 「某某(图放于plq)」「- 某某 -」「公式服,sp&特典服装为私服」
    raw = re.sub(r"^\s*(?:舞台|演出|本番)\s*[|/&+]\s*(?:特典|[平前]特)(?:\s*:\s*|\s+)|\(\s*(?:如|见|同|参考|详见?)*\s*(?:p|图|成员|微博)[^()]{0,4}\)|\(\s*(?:走廊|场[内外]|[A-Z一二三四五六]\s*[区楼])[^()]{0,4}\)|[\[【(]\s*(?:new|新)\W*$|^\W*[-–—―─]{2,}\W*$", "", raw, flags=re.I)  # 「演出|特典:打歌服」「打歌服(p1)」「打歌服(走廊F)」「运动服(NEW!)」
    raw = re.sub(r"^\s*演出\s*(?=[^\s:,，/、]{2,}\s*[,，/、]\s*(?:特典\s*\S+|\S+特典)\s*$)|(?<=\S)\s*[,，/、]\s*[^\s,，/、]+特典\s*$", "", raw)  # 「演出黑金打歌服,私服特典」
    raw = re.sub(r"(^|/)\s*(?:\d\s*m(?:an)?\s*|本番|专场|sp\s*)?(?:主题)?(?:服装|衣装)[ \t]+(?=\S)", r"\1", re.sub(r"\s*\(\s*(?:不特|[无没]有?特典?)\s*\)", "", raw), flags=re.I)  # 「中华风(不特)」另一场「3m主题服装 红色系」
    raw = re.sub(r"^\s*[“\"「『]([^”\"」』]{2,14})[”\"」』]\s*(?:新?衣装|新?服装)?\s*初?(?:次)?披露\W*$", r"\1", raw)  # 「“侠义衣装”初披露!」
    if m := re.match(r"\s*([^\s()]+)\s*\((?:live|演出|舞台|本番)\)|\s*([^()\n/]{2,20}?)\s*\((?:live|演出|舞台|本番)\)\s*(?=/|$)", raw, re.I):  # 「居家服(LIVE)自搭(特典)」「〔 某某 〕(本番)」
        raw = m[1] or m[2]
    raw = re.split(r"(?<=[^\s#])\s*#(?=[^\s#\d])|(?<=\S)\s*。\s*(?=\S)|(?<=\S)\s+(?=[^\s:/|&+]{2,6}:)|(?<=\S)\s*[,，。;；\s]\s*(?=电切|线上|预约)", raw)[0]  # 转发语是一整行：「服装:喜庆的衣服#某某#」「服装:毛绒绒 远征福利:…」「芭蕾,电切已上」
    raw = re.sub(r"\s*[,，;；、]\s*(?:具体|详情)?(?:详?见|请?看|参考)[^,，;；、]{0,8}(?:微博|动态|主页|置顶)\W*$", "", raw)  # 「私服,见各成员微博」
    raw = re.sub(r"(?<=\S)\s*[,，;；、]\s*(?:入特|特典|入场|今日|当日|本场|远征|日常)?(?:福利|赠送|抽奖).*$", "", raw)  # 「打歌服4.0,入特福利:无签拍立得×1」
    raw = re.sub(r"(?<=\S)\s*[,，、;；]\s*[^,，、;；\s]{0,6}?sp环节.*$", "", raw, flags=re.I)  # 「公式服,莫莫sp环节为私服」
    raw = re.sub(r"\s*\([^()]*(?:详情|详见|[请具]体?见)[^()]*\)", "", raw)  # 「cosplay(详情见成员个人微博)」
    raw = re.sub(r"(?<=\S)[ \t]*\([ \t]*(?:特典会?|[平終终前后]特|物贩)[ \t]*(?:时)?[:为穿]?[ \t]*[^()\n]{0,8}[服装裙衫衣][ \t]*\)[ \t]*$", "", raw)  # 「某某黑外套 (特典私服)」
    raw = re.sub(r"@([\w·\-]+?)[_\-]?(?:official|公式)(?![a-z])", r"\1", raw, flags=re.I)  # 「@甲团_Official 打歌服」
    raw = re.sub(r"(?<=\w)[\[【「『](?=\w)", " ", raw)  # 「一木胡桃[杏花疏影]」：牌子和款式分开
    raw = re.sub(r"(?<=\w)\s*[✖✕]\ufe0f?\s*(?=\w)", "×", raw)  # 两家的联名
    raw = re.sub(rf"\s*\(\s*{_MD}[日号號]?\s*\)", "", raw)  # 「职业主题(12.19号)」：说的是哪天穿
    if re.fullmatch(rf"\s*{_HEART}\ufe0f?之\w{{1,6}}\s*", raw):  # 「🧡之夜」：这颗心是名字里的字
        return raw.strip()
    if "🀄" in raw:  # 「🔴🀄🈶⚫」：红中有黑
        raw = "".join(_ROUND.get(c) or HEARTS.get(c) or {"🀄": "中", "🈶": "有"}.get(c, c) for c in raw if c != "\ufe0f")
    if re.fullmatch(r"[\s\ufe0f🔒🔐🔏㊙❓❔?？]+|\s*(?:1[0-2]|0?[1-9])[/月](?:3[01]|[12]\d|0?[1-9])日?\s*(?:特典会?|演出)?\s*", raw):  # 还没公开；「👔 11/20 特典会」：是日子
        return ""
    if re.search(r"[区路街道镇]\S{0,6}\d+(?:弄|号)(?!线)|\d+号[馆楼厅]|\d+楼\S*[室厅]", unicodedata.normalize("NFKC", raw)):  # 「主题衣装:聚一场5号馆长宁区长宁路823号」：填错了栏
        return ""
    w = re.split(r"[|]|(?:演出|特典)(?:服装|衣装)", re.sub(r"^\s*(?:舞台|演出|本番)(?:\s*[:为]\s*|\s+)(?=\w)", "", raw))[0]  # 「舞台:寂静岭jk|特典:私服」「本番 中华风(不特)」
    if re.search(r"\.{3}\s*全文\W*$", w):  # 「焦糖 ...全文」：后半截没取到
        return ""
    if re.fullmatch(rf"(?:{_HEART}|[\s\ufe0f➕+&/、])+", w):  # 「服装关键词:❤️➕🤍」「❤️❤️❤️」：说的是颜色；三种以上的多半是谁来
        return f"{hues[0]}色系" if len(hues := list(dict.fromkeys(HEARTS[h] for h in re.findall(_HEART, w)))) == 1 else "/".join(hues) if len(hues) == 2 else ""
    if (c := list(dict.fromkeys(re.sub(r"[\s\ufe0f]", "", w)))) and all(x in _ROUND for x in c) and len(c) < 3:  # 「衣装:🔴」「🔴⚪️」
        return "/".join(_ROUND[x] for x in c) if len(c) > 1 else f"{_ROUND[c[0]]}色系"
    w = re.sub(r"(?<=\S)\s*(?:[/&+➕,，、]\s*|\s)(?:特典\S*|[^\s/&+➕,，、]*[服装搭T]特典?)$|(?<=服)特典\S+$", "", w)  # 「打歌服1.0&私服特」「打歌服➕特典私服」：只写台上穿的
    w = re.sub(r"(?<=服)演出$", "", w)
    icons = re.sub(rf"\s|{_HEART}", "", w)
    w = "/".join(dict.fromkeys(re.findall(r"\w+", w))) if re.fullmatch(r"\s*(?:[^\w\s.&/+·、,~()\[\]【】「」『』《》-]+\s*\w+\s*){2,}", w) else re.sub(r"[^\w\s.&/+·×、,~()!:%-]|(?<![A-Za-z])%|(?<![A-Za-zァ-ヶー])!|(?<![A-Za-z]):|(?<!iLiFE)(?<![ァ-ヶー])!(?=[\w!])|:(?![A-Za-z])", "", w).strip()  # 「🧿马卡龙🩸黑白」：一人一身；「IMiN!」「RE:BLUE」的符号是名字里的
    if w in ("", "主题", "特辑", "服装", "衣装") and any(unicodedata.category(c) == "So" for c in icons) and len(icons) < 9 and not re.search("[⬇⬆👇👆⬅➡👉🔗]", icons):
        return m[1] if (m := re.fullmatch(r"(.\ufe0f?)\1+", icons)) else icons
    w = re.sub(r"(?<!代目)(?<!特殊)(?<!特别)(?<!限定)(?<!新)(?<!生日)(?<!生诞)(?<!周年)(?:服装|衣装)$", "", w).strip() if not re.search(r"\s", w) else w
    if w in ("T", "t"):
        return "T恤"
    if re.match(r"主题\w", w) and (first := re.match(rf"\W*?({_ICON})(?=\s*主题)", raw)):  # 「❄️主题私服」：图标就是主题
        w = (f"{HEARTS[h]}色" if (h := first[1].rstrip("\ufe0f")) in HEARTS else first[1]) + w
    if re.match(r"(?:服装|衣装)/", w) and (first := re.match(rf"\W*?({_ICON})(?=\s*(?:服装|衣装))", raw)):  # 「🍓衣装/睡衣」：去掉图标就看不出是哪一套了
        w = first[1] + w
    if re.match(r"的\w", w) and (first := re.search(r"([^\w\s\ufe0f「『【\[(]\ufe0f?)[」』】\])]?\s*的", raw)):  # 「「❀」的套装」
        w = first[1] + w
    if w == "主题" or re.fullmatch(_DRESS, f"{w}衣装" if w in ("当日", "本日", "本场", "演出") else w) and not w.endswith("打歌服") or re.fullmatch(r"[见如]?\s*(?:[Pp]|图)\s*[\d一二三四]*|[见如]?下?图|(?:暂|还|尚)?(?:待|未)(?:定|议|更新?|公[开布]|补充?|确[认定]|编辑?|通知|告知|发布|披露|揭晓|解禁|官?宣|[\u4e00-\u9fff]{1,4}公[开布])中?|(?:稍后|晚[点些]|之后|后续)(?:再?(?:公[开布]|更新?|补充?|编辑|通知|发布|揭晓|说))|(?:编辑|更新|确认)中|暂定|TB[AD]|保密|网页链接|(?:服装|衣装|着装)(?:详?见|请看|参考)\S{0,8}|\W+", w, re.I):
        return ""
    if _wide(w) > 20 and w.partition("(")[0].strip():
        w = w.partition("(")[0].strip()
    if _wide(w) > 20:
        cut = next(i for i in range(len(w), 0, -1) if _wide(w[:i]) <= 20)
        at = max(w.rfind(c, 0, cut + 1) for c in " ·、,/&+")
        w = w[:at if at >= min(4, cut // 2) else cut]
    return re.sub(r"\s*·\s*", "·", re.sub(r"\(\s*\)", "", w)).strip(" ,、~&+/·")


def _but(who: str, crew: list[dict]) -> tuple[str, list[str]]:
    """「全员(除琉璃)」「❤️💙(云羽请假)」→ 去掉括号的名单、来不了的人。"""
    gone = []
    for b in re.findall(r"\([^()\n]*\)", who):
        if m := re.match(r"\(\s*除了?(.+?)(?:以外|之外|外)?\s*\)", b):
            gone += [x["u"] for x in crew if any(len(_key(k)) > 1 and _key(k) in _key(m[1]) for k in (x["n"], x["n"] + x["r"]))]
        elif _OUT.search(b):
            gone += missing(b[1:-1], crew)
        else:
            continue
        who = who.replace(b, " ")
    for b in re.split(r"[,，;；]", who)[1:]:  # 「出席成员:💛🩵🩷,💜hina因行程原因不参与本次活动」
        if _absent(b) and (m := re.match(rf"\W*?({_HEART})?\ufe0f?\s*([A-Za-z]{{2,}}|[\u4e00-\u9fff]{{1,6}}?)?\s*(?=因|由于|将|无法|不|请假|缺席)", b)) and (m[1] or m[2]):
            one = [x["u"] for x in crew if m[1] and x["c"] == HEARTS[m[1]] or m[2] and _key(m[2]) in map(_key, (x["n"], x["r"]))]
            if len(one) == 1:
                gone += one
                who = who.replace(b, " ")
    return who, gone


def _more_days(line: str, at: dt.datetime) -> set[str]:
    """「缺席27/30/31/1.2的演出」：前面几个只写了几号的。「缺席本月24日与26日」「12月24日至26日」「26号」「本周六」：都是哪几天。"""
    got = [(m.start(), m.end(), x) for m in _DAY.finditer(line) if (x := _date(m, at))]
    for m in re.finditer(r"(?:(?<![\d.:/第月])|(?<=本月))(3[01]|[12]\d|0?[1-9])(?=\s*(?:[日号號]|[、,&和与及]\s*\d{1,2}\s*[日号號]))(?!\s*[日号號][^\s,，]{0,2}(?:馆|厅|线))", line):
        if any(a < m.end() and m.start() < b for a, b, _ in got):
            continue
        n, last = int(m[1]), next((x for a, b, x in reversed(got) if b <= m.start()), None)
        for i in range(32):  # 前面写过月份的跟着它，没写的是往后最近的那天，「本月」就是这个月
            x = (at.date().replace(day=1) if line[:m.start()].endswith("本月") else last or at.date() - dt.timedelta(days=1)) + dt.timedelta(days=i)
            if x.day == n:
                got.append((m.start(), m.end(), x))
                break
        got.sort()
    out = {x.isoformat() for _, _, x in got}
    for (_, b, x), (a, _, y) in zip(got, got[1:]):
        if re.fullmatch(r"\s*[日号號]?\s*[至到~–—-]\s*", line[b:a]) and 0 < (y - x).days < 11:
            out |= {(x + dt.timedelta(days=i)).isoformat() for i in range((y - x).days)}
    if not got:
        for m in re.finditer(r"(本|这|下)?(?:周|星期)([一二三四五六日天])", line):
            n = "一二三四五六日".index(m[2].replace("天", "日"))
            out.add((at.date() + dt.timedelta(days=(7 - at.weekday() + n) if m[1] == "下" else (n - at.weekday()) % 7)).isoformat())
    return out | _bare_days(line, at)


def _bare_days(line: str, at: dt.datetime) -> set[str]:
    out, taken = set(), [m.span() for m in _DAY.finditer(line)]
    for m in re.finditer(r"(?<![\d./月:\-])((?:(?:1[3-9]|2\d|3[01])[/、,])+)(?=(?:1[0-2]|0?[1-9])[./月]\d)", line):
        if not any(a < m.end(1) and m.start(1) < b for a, b in taken):
            for n in map(int, re.findall(r"\d+", m[1])):
                y, mon = (at.year, at.month) if n >= at.day else (at.year + at.month // 12, at.month % 12 + 1)
                try:
                    out.add(dt.date(y, mon, n).isoformat())
                except ValueError:
                    pass
    return out


_CROSS = re.compile(r"(?<![\d.:])((?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9]))\s*日?\s*[-~–—至到]\s*(?:20\d\d\s*[年./-]\s*)?((?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9]))(?![\d:.])日?")
_ROW_DAY = re.compile(r"(?m)^([^\w\n]*)(3[01]|[12]\d|0?[1-9])([日号號])?(?=\s*(出席|出勤|参演)?)(?=\s*(?:%s|[^\d\s.,:/月·\-~–—年%%人张元点个場场期]))" % _HEART)


_ICON_THEN = re.compile(r"(时间|時間|时段|日期|日程|地[点址]|位置|场地|区域|成员|衣装|服装)[ \t]*[\u2300-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff\ufe0f]{1,4}[ \t]*:")  # 标签和冒号中间夹着小图标


_TIMED = re.compile(r"时间|时段|特典|物[贩販]|[平終终前后後]特|上台|舞台|登台|演出|出演|本番|开场|开演|入场|见面|互动|汇报|live|[🎤🎶🎵🎙⏰⏱⏲⌚⌛⏳🕐-🕧📷📸]", re.I)
_FOUR = re.compile(r"(?<!\d)(?<!\d[.:/])([01]\d|2\d)([0-5]\d)([ \t]*[-~–—至到]+[ \t]*)([01]\d|2\d)([0-5]\d)(?![\d.:/年月日元])")
_OCLOCK = re.compile(r"((?:上午|中午|下午|傍晚|晚上?)?)[ \t]?(?<!\d)(?<!\d[.:/])(?<![^\d\s点點时時分半][至到])([01]?\d|2[0-9])(?:[点點時时]([0-5]\d)分?|[点點](半)|[点點]整?(?![\d个位数钟要]))")
_HOURS = {**{c: i for i, c in enumerate("一二三四五六七八九十", 1)}, "两": 2, "十一": 11, "十二": 12}
_SPELT = re.compile(r"(?:(?<=上午)|(?<=中午)|(?<=下午)|(?<=凌晨)|(?<=傍晚)|(?<=晚上))(十[一二]?|[一二两三四五六七八九])[点點](?:钟|整)?|(?<![\d以这几下一二两三四五六七八九十第])(?!一[点點](?![钟整半]|准时))(十[一二]?|[一二两三四五六七八九])[点點](?:[钟整]|(?<=[至到-]..)(?![\w])|(?<=[至到-]...)(?![\w])|(?=半|[ \t]*(?:准时|开始|开启|开演|上台|登台|结束|截止|[-~–—至到])))")  # 「四点开始平特」「三点结束」「九点半」；「晚一点」「注意两点」不是钟点
_LABELLED = re.compile(r"((?:时间|时段|特典会?|物[贩販]|[平終终前后後]特|[⏰🕐-🕧📷📸])\ufe0f?[】」\]]?[ \t]*[:|]?[ \t]*(?:(?:预计|大约|约)为?|[于为是~-])?[ \t]*)(1\d|2\d|00)[.]?([0-5]\d)(?![\d.:/年月日元%])")  # 「特典时间:1630」「终特17.00」

_DOTTED = re.compile(r"(?<![\d¥￥])(?<!\d[.:/])(?:(1[3-9]|2[0-5]|00)[.]([0-5]\d)|(1[0-2]|0[1-9])[.](00|3[2-9]|[45]\d))(?![\d.:/年月日%]|[ \t]*(?:元|块|rmb|r(?![a-z])))", re.I)  # 「平特16.20开始」「后特00.30」：不会是日子的


def _noon(m: re.Match) -> str:
    """「20:30-10:00」：后一个是晚上十点。"""
    return f"{m[1]}:{m[2]}{m[3]}{int(m[4]) + 12}:{m[5]}" if 0 < (int(m[4]) + 12) * 60 + int(m[5]) - int(m[1]) * 60 - int(m[2]) <= 240 else m[0]


def _same_hours(text: str) -> str:
    """钟点先写成一样的：看不见的字符去掉；写着时间、特典的那几行里，「1820-1950」「18点20分」「晚上8点半」「18:20至19:50」都写成 18:20-19:50。"""
    text = re.sub("[\u200b-\u200d\u2060\ufeff](?![\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff])", "", re.sub("\r\n?|[\u2028\u2029]", "\n", text)).replace("\xa0", " ")
    out, timed = [], False
    for line in text.split("\n"):
        if _TIMED.search(line) or timed and re.match(r"[^\w\n]*(?:\d|[平終终前后後]特)", line):  # 「演出时间:」单独一行，几点写在下一行
            line = _FOUR.sub(lambda m: m[0] if m[1] + m[2] in ("2026", "2027", "2028") else f"{m[1]}:{m[2]}-{m[4]}:{m[5]}", line)
            if re.search(r"\d:\d\d", line) or len(re.findall(r"\d:\d\d", text)) < 3:  # 「平特开始啦 至八点半」下面另有一张写数字的时间表：照表
                line = _SPELT.sub(lambda m: f"{_HOURS[m[1] or m[2]]}点", line)
            line = re.sub(r"(下午|傍晚|晚上?)[ \t]*(0?[1-9]|1[01])(?=[ \t]?[:：][ \t]?[0-5]\d(?!\d))", lambda m: str(int(m[2]) + 12), line)  # 「下午6:30-晚上8:30」
            line = re.sub(r"(?<![\d點点時时分半])([至到])[ \t]?(?:(1?\d|2[0-3])[點点](?:(半)|([0-5]\d)分?)?|(1\d|2[0-3])([0-5]\d))(?=[ \t]*(?:左右|前)?[ \t]*(?:结束|截止|为止|收|准时|开始|开启|$|[~～!！,，。哦喔噢啦呀]))", lambda m: f"{m[1]}{m[2] or m[5]}:{m[4] or m[6] or ('30' if m[3] else '00')}", line)  # 「特典在某某门口,到八点半结束~」
            line = _OCLOCK.sub(lambda m: f"{' ' * (m[0][0] in ' ' + chr(9))}{int(m[2]) + 12 * (m[1][:1] in ('下', '傍', '晚') and int(m[2]) < 12)}:{m[3] or ('30' if m[4] else '00')}", line)
            line = re.sub(r"(?<=:[0-5]\d)[ \t]*[至到][ \t]*(?=\d{1,2}:[0-5]\d)", "-", re.sub(r"(?<!\d)(?<!\d[.:/])([01]?\d|2\d)[ \t]?:[ \t]?([0-5]\d)(?![\d:])", r"\1:\2", line))
            line = re.sub(r"(?<!\d)([01]?\d|2\d):([0-5]\d)([ \t]*[-~–—]+[ \t]*)([01]\d|2\d)([0-5]\d)(?![\d:.年])", r"\1:\2\3\4:\5", line)  # 「19:05-1925」漏了一个冒号
            line = _DOTTED.sub(lambda m: f"{m[1] or m[3]}:{m[2] or m[4]}", line)
            line = re.sub(r"(?<!\d)(?<!\d[.:/])(1[0-2]|0[1-9])[.]([0-5]\d)(?=[ \t]*[-~–—至到]+[ \t]*(?:1\d|2\d|0\d):[0-5]\d)", r"\1:\2", line)  # 「12.15-15.15」：后一个是钟点，前一个也是
            line = _LABELLED.sub(lambda m: m[0] if m[2] in "10 11 12" and 0 < int(m[3]) < 32 or m[2] + m[3] in ("2026", "2027", "2028") else f"{m[1]}{m[2]}:{m[3]}", line)
            line = re.sub(r"(?<!\d)(?<!\d:)(1[3-9]|2[0-3]):([0-5]\d)([ \t]*[-~–—]+[ \t]*)(0?[1-9]|1[01]):([0-5]\d)(?![\d:])", _noon, line)
        timed = bool(re.search(r"时间[^\w\n]*$", line)) or timed and not line.strip()
        out.append(line)
    return "\n".join(out)


_BULLET = re.compile(r"(?m)^[ \t]*([^\w\s【「『\[(《])\ufe0f?[ \t]*(?=(?:出席|参演|出演|演出|特典|活动|公演|舞台|上台|登台|电切)?(?:&|和|及)?(?:特典)?(时间|地[点址]|成员|[服衣]装|链接|票价|日期))")
_PERK_BELOW = re.compile(r"(?m)^([^\w\n]*特典会?时间)[ \t]*:[ \t]*\n[ \t]*(?=\d{1,2}:[0-5]\d|[平終终前后後]特|[平終终前]\W|(?:演出|终演|表演)(?:结束)?之?[后後])")  # 「特典时间」单独一行，几点写在下一行
_BARE_LABEL = re.compile(r"(?m)^([^\w\n]*?)[「【『\[(<〈《]?[ \t]*((?:本[场次日周])?(?:出席|出勤|参演|出演|参加|参与|到场|登场|上场|演出)(?:成员|人员)|(?:特典会?|演出|上台|舞台|登台|出演)时间)(?:[ \t]*[」】』\])>〉》][ \t]*:?|[ \t]+(?=[^\s:|])|[ \t]*$)")  # 「【出席成员】❤️💙」「特典时间 终特」：少写了冒号
_BARE_DRESS = re.compile(rf"(?m)^(?![^\w\n]*👗[^\w\n:]*:)([^\w\n]*?)[「【『\[(<〈《]?[ \t]*((?:(?:演出|舞台|公演|见面会?|特典会?|祷告|主题|活动|本[场次日])[ \t]?[&/+、和及与]?[ \t]?){{0,3}}(?:服装|衣装))(?:[ \t]*[」】』\])>〉》][ \t]*:?|[ \t]+(?=[^\s:|])|[ \t]*$)(?!\s*{_NO_DRESS})")  # 「【特典衣装】中华风」「特典衣装 中华风」
_LONG_SPAN = re.compile(r"(?<![\d.:/\-])(?:20)?2\d\s*([./-])\s*(1[0-2]|0?[1-9])\s*\1\s*(3[01]|[12]\d|0?[1-9])\s*[-~–—]+\s*(?:(?:20)?2\d\s*\1\s*)?(1[0-2]|0?[1-9])\s*\1\s*(3[01]|[12]\d|0?[1-9])(?![\d:.]|\s*[-~–—]\s*\d)")  # 「2026.12.31-2027.1.1」「2026-12-31~2027-01-01」


_OWN_WORD = re.compile(r"(?m)^(\W*)([\u4e00-\u9fff]{2,4}?)(?=时[间段]\s*[:|]?\s*(\d{1,2}):(\d\d)\s*[-~–—]+\s*(\d{1,2}):(\d\d)(?!\d))")
_PLAIN_WORD = re.compile(r"传单|派单|特典|[平终前后]特|物[贩販]|见面|电切|留切|预约|[预贩開开出销]售|特调|排练|彩排|[入进]场|开[场放门]|检票|集合|签售|截止|下架|上架|营业|直播|活动|演|舞台|登台|上台|本番|闪耀|汇报|庆典|开始|结束|休息|抽|兑|领|换")


def _own_word(m: re.Match) -> str:
    """「入侵时间:17:15~17:30」「探索时间」：自己起的叫法，一刻钟到半小时的就是上台。"""
    long = (int(m[5]) * 60 + int(m[6]) - int(m[3]) * 60 - int(m[4])) % 1440
    return f"{m[1]}演出" if 10 <= long <= 35 and not _PLAIN_WORD.search(m[2]) else m[0]


_MD = r"(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?"
_CLOCK = r"\d{1,2}:\d\d(?:[ \t]*[-~–—至到]+[ \t]*\d{1,2}:\d\d)?"
def _row_a_day(m: re.Match) -> str:
    """「参演成员」下面「10.3-6全员」「10.7💗❤️💜」：一天一行，或者几天写在一起。"""
    out = []
    for r in re.finditer(rf"(?m)^[^\w\n]*?(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])日?(?:[ \t]*[-~–—][ \t]*(3[01]|[12]\d|0?[1-9])日?)?[ \t]*:?[ \t]*(\S[^\n]*)$", m[1]):
        a, b = int(r[2]), int(r[3] or r[2])
        out += [f"{int(r[1])}.{d}\n出席成员:{r[4]}" for d in range(a, b + 1)] if a <= b < a + 7 else [r[0]]
    return "\n".join(out) + "\n"


_HER_QUEUE = r"(?m)^[^\w\n]*(?P<n>(?:成员)?[^\W\d_][\w·]{0,11}?)(?:因为?|由于)[^\s\d,，]{0,8}(?:原因|安排)[,，]?[ \t]*(?:将?[于在到至])?[ \t]*(?P<t>\d{1,2}:\d\d)[ \t]*(?:截(?:止)?(?:队列?|排队)|(?:队列|排队)截止)[^\w\n]*$"


def _row_by_day(m: re.Match) -> str:
    """「参演:12.19🩷💜12.20💚💙」：几天写在一行里，拆成一天一行。"""
    rows = re.findall(rf"({_MD})日?[ \t]*(?:团休[ \t]*)?((?:(?:{_HEART}|{_ICON})\ufe0f?[ \t]*)+)", m[2])
    return "\n".join(f"{day}\n出席成员:{hearts}" for day, hearts in rows)


def _clock_face(m: re.Match) -> str:
    """「🕒 15:45-16:00」单独一行，同一段下面又有「⏰ 特典:16:30-19:30」：是上台的时间。"""
    a, b = re.findall(r"\d{1,2}:\d\d", m[2])
    before, after = m.string[:m.start()].rstrip().rpartition("\n")[2], re.split(r"\n\s*\n|\n[^\w\n]*【", m.string[m.end():])[0]
    if not 5 <= _mins(b) - _mins(a) <= 45 or re.search(r"(?:演出|上台|出演|表演)时间|:\W*$|特典|物[贩販]|见面|入场|排队|售|切", before) or re.search(r"(?:演出|上台|出演|表演)时间", m.string) or not re.search(r"特(?:典会?)?(?:时间)?\W{0,3}\d{1,2}:\d\d", after):
        return m[0]
    return f"{m[1]}演出时间:{m[2]}"


def _first_hour(m: re.Match) -> str:
    """「@莫莫 仅参与前1h特典」：下面写着「物贩:12:55-14:25」，她到 13:55。"""
    below = m.string[m.end():]
    below = below[:x.start()] if (x := re.search(rf"(?m)^[^\w\n]*(?:20\d\d[年.])?{_MD}|\n[^\n]*20\d\d\.{_MD}", below)) else below
    above = m.string[max((x.start() for x in re.finditer(rf"(?m)^[^\w\n]*(?:20\d\d[年.])?{_MD}", m.string[:m.start()])), default=0):m.start()]
    if not (x := next((x for s in (below, above) if (x := re.search(r"(?:特典?(?:会|时间)*|物[贩販](?:时间)?)[ \t]*:?[ \t]*(\d{1,2}:\d\d)[ \t]*[-~–—]", s))), None)):
        return m[0]
    till = _mins(x[1]) + (30 if m[1] == "半" else int(m[1]) * 60)
    return f"特典于{till // 60:02d}:{till % 60:02d}结束"


def _spelled(m: re.Match) -> str:
    """简称后面一个个 @ 的：比简称多出来的最后一位，是飞行的那位。"""
    ats = re.findall(r"@[^\s@]+", m[3])
    return f"{m[1]}{' '.join(ats[:-1])}\n飞行成员:{ats[-1]}" if len(ats) == len(m[2]) + 1 else m[1] + m[3]


def _wear_a_day(m: re.Match) -> str:
    """「出席成员:甲甲 乙乙⏎服装主题:9月5日 私服⏎9月6日 中华风」：名单两天共用，衣服一天一套。"""
    who = m["who"] or ""
    return f"{m['d1']}\n{who}{m['label']}:{m['w1']}\n{m['d2']}\n{who}{m['label']}:{m['w2']}"


def _four_digits(m: re.Match) -> str:
    """一行一天「1114 💜💛✈️ y2k私服」「1011 某某南馆 牛郎风」：日子写成 11月14日，最后面的衣装另起一行。"""
    out = []
    for line in m[0].split("\n"):
        if x := re.match(r"([^\w\n]*)(\d\d)(\d\d)[ \t]*(.*)$", line):
            rest = x[4].strip()
            if y := re.match(rf"(.*(?:{_HEART}|[✈🛩])\ufe0f?)[ \t]+([^\W\d_][^\n:]{{1,11}})$", rest) or re.match(r"((?:.*[ \t])?)([^\s:]{1,9}(?:服|装|风|系|配色|主题|裙|JK|jk))(?:[ \t]+[^\n]{0,8}[!~])?$", rest):
                rest = f"{y[1].strip()}\n演出服装:{y[2]}"
            line = f"{x[1]}{int(x[2])}月{int(x[3])}日 {rest}"
        out.append(line)
    return "\n".join(out)


def _dressed_part(m: re.Match) -> str:
    """「(前特)服装为某某女仆装」下一行「12:00-2:00」「5:00-8:00」：下午的钟点按十二小时写的。"""
    a, b = int(m[3]), int(m[5])
    a, b = a + 12 * (a < 10), b + 12 * (b < 10)
    return f"{m[1]}时间:{a}:{m[4]}-{b}:{m[6]}\n特典服装:{m[2]}"


def _our_booth(m: re.Match) -> str:
    """「甲团今天在这里噢~平特R~」下一行「前特19:00-19:30➕终特20:10-21:40」：没有哪一段是平特，平特R 是摊位，两段都在那儿。"""
    timed = lambda k: re.search(rf"{k}[^\n\d]{{0,4}}\d{{1,2}}:\d\d", m.string)
    kinds = [k for k in ("前特", "终特") if k in m[3] and timed(k)]
    return m[1] + m[3] + "".join(f"\n{k}地点:{m[2]}区" for k in kinds) if kinds and not timed("平(?:行特典|特)") else m[0]


def _han_day(m: re.Match) -> str:
    """「十二月十九日」→「12月19日」。"""
    n = lambda s: ("一二三四五六七八九".find(s[0]) + 1 or 1) * 10 * ("十" in s) + ("一二三四五六七八九".find(s[-1]) + 1) if "十" in s else "一二三四五六七八九".find(s) + 1
    return f"{n(m[1])}月{n(m[2])}日"


def _planes(m: re.Match) -> str:
    """「1.2 🩷💚🤍✈️」下一行「出席成员:甲甲、乙乙、丙丙、丁丁」：画着飞机的那几位是飞行的。"""
    marks, names = re.findall(rf"{_HEART}|✈", m[2]), [n for n in re.split(r"[ \t]*[、,，/][ \t]*|[ \t]+", m[4].strip()) if n]
    if len(marks) != len(names) or re.search(r"[@(:]", m[4]):
        return m[0]
    return m[1] + "\n" + m[3] + "、".join(n for x, n in zip(marks, names) if x != "✈") + "\n飞行嘉宾:" + "、".join(n for x, n in zip(marks, names) if x == "✈")


def _her_own_span(m: re.Match) -> str:
    """「*成员莫莫💛因行程安排,特典时间为15:00-16:00(检票口)」：她一个人的一段，在上台以前的是前特。"""
    up = re.findall(r"演出时间\W{0,3}(\d{1,2}:\d\d)", m.string[:m.start()])
    return f"{m[1]}{'前' if up and m[2].zfill(5) < up[-1].zfill(5) else '平'}特:{m[2]}-{m[3]}"


def _ones_day(m: re.Match) -> str:
    """「11月14日 某某服」「11月15日 某某服」下面一份「出席成员:甲甲💚 乙乙💙」「(乙乙💙仅出席14日)」：拆成一天一份名单。"""
    whole = m[0]
    row = re.search(rf"(?m)^([^\w\n]*(?:出席|出演|参演)(?:成员|人员)[ \t]*:)[ \t]*\n?((?:[ \t]*[^\W\d_]\w{{0,7}}[ \t]*{_HEART}\ufe0f?){{3,}})[^\w\n]*\n[ \t]*\(((?:[ \t]*[^\W\d_]\w{{0,7}}?[ \t]*{_HEART}\ufe0f?)+)仅(?:出席|参加|参与)(\d{{1,2}})日\)[^\n]*$", whole)
    days = [*dict.fromkeys((int(a), int(b)) for a, b in re.findall(r"(?m)^[^\w\n]*(\d{1,2})月(\d{1,2})日", whole[:row.start()] if row else ""))]
    if not row or len(days) < 2 or int(row[4]) not in [d for _, d in days]:
        return whole
    each = lambda t: re.findall(rf"[^\W\d_]\w{{0,7}}?[ \t]*{_HEART}\ufe0f?", t)
    some = {re.sub(r"\s|\ufe0f", "", x) for x in each(row[3])}
    lists = [f"{a}月{b}日\n{row[1]}" + " ".join(x for x in each(row[2]) if b == int(row[4]) or re.sub(r"\s|\ufe0f", "", x) not in some) for a, b in days]
    return whole[:row.start()] + "\n".join(lists) + whole[row.end():]


def _guests_each_day(m: re.Match) -> str:
    """「出席成员:/9月25日莫莫 琉璃/9月26日…」「飞行嘉宾:/9月25日 某某/9月26日…」：并成一天一段。"""
    rows = [dict(re.findall(rf"(?m)^[ \t]*({_MD}日?)[ \t]*([^\n]+?)[ \t]*$", x)) for x in m.groups()]
    return "".join(f"{d}\n出席成员:{w}\n" + (f"飞行嘉宾:{'、'.join(rows[1][d].split())}\n" if d in rows[1] else "") for d, w in rows[0].items()) if {*rows[1]} <= {*rows[0]} else m[0]


def _minutes_after(m: re.Match) -> str:
    """「平特时间:下台后20分钟开始」：同一天前面写了几点下台，就算得出几点开始。"""
    last = None
    for x in re.finditer(rf"(?m)(?:{_MD}日?)|(?:演出|上台|出演|表演)时间[ \t]*:[^\n\d]{{0,4}}\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*(?P<h>\d{{1,2}}):(?P<i>[0-5]\d)", m.string[:m.start()]):
        last = x
    if not last or not last["h"]:
        return m[0]
    t = int(last["h"]) * 60 + int(last["i"]) + int(m[2])
    return f"{m[1]}{t // 60}:{t % 60:02}-"


def _worn_after(m: re.Match) -> str:
    """「衣装:某某服【甲/乙】(10.31号)🆕/公式服(11.1号)」：日子写在后面，换成写在前面的。"""
    rows = re.findall(rf"[^\w()]*([^()]+?)[ \t]*\(({_MD})[号日]?\)", re.sub(r"【[^】\n]*】", "", m[2]))
    return m[1] + ";".join(d + w for w, d in rows) if len(rows) > 1 else m[0]


def _counted_days(m: re.Match) -> str:
    """「DAY1 …出席日期:9.25」「DAY2 …」「DAY3 …」只有第一天写了日子：后面的顺着往下数。"""
    text = m[0]
    rows = [*re.finditer(r"(?m)^[^\w\n]*DAY[ \t]*(\d)(?!\d)[^\n]*$", text)]
    if [int(x[1]) for x in rows] != [*range(1, len(rows) + 1)] or not 1 < len(rows) < 5:
        return text
    parts = [text[a.start():b.start() if b else len(text)] for a, b in zip(rows, [*rows[1:], None])]
    said = [re.findall(r"(?m)^[^\w\n]*(?:出席|演出|活动)?日期[ \t]*:[ \t]*(\d{1,2})[./月](\d{1,2})日?[^\w\n]*$", p) for p in parts]
    if len(said[0]) != 1 or any(said[1:]) or not all(re.search(r"\d{1,2}:\d\d", p) for p in parts):
        return text
    try:
        first = dt.date(2026, int(said[0][0][0]), int(said[0][0][1]))
    except ValueError:
        return text
    days = [first + dt.timedelta(days=i) for i in range(len(rows))]
    return text[: rows[0].start()] + parts[0] + "".join(p.replace(r[0], f"{r[0]}\n出席日期:{d.month}.{d.day}", 1) for r, p, d in zip(rows[1:], parts[1:], days[1:]))


def _hue_theme(m: re.Match) -> str:
    """「本场演出及特典会,将是『❤️🖤🤍』主题」：三种颜色的心也是说穿什么。"""
    hues = [_heart(h) for h in re.findall(_HEART, m[1])]
    return "演出服装:" + ("/".join(hues) if hues and all(hues) and not re.search(r"[^\W_]", m[1]) else m[1])


def _welcome(m: re.Match) -> str:
    """「本周有一个@莫莫-乙团 飞行✈️嘉宾哦~」「欢迎🧡~」，下面某一天的「参与成员:💛💚🧡」里有她那颗心：她是那天来的。"""
    text, rows = m[0][:m.start(1)] + m[0][m.end(1):], rf"(?m)^[^\w\n]*(?:参与|出席|参演)成员[ \t]*:[^\w\n@]*$"
    has = [m[3] in x[0] for x in re.finditer(rows, text)]
    return text if not any(has) or all(has) and len(has) > 1 else re.sub(rows, lambda x: f"{x[0].replace(m[3], '', 1)}\n飞行嘉宾:@{m[2]}" if m[3] in x[0] else x[0], text)


def _sold_for(m: re.Match) -> str:
    """一栏写着从哪天卖到哪天：整行去掉。「物贩时间:12.31 22:00-1.1 02:00」只差一天的，是跨夜的特典。"""
    a, b = (dt.date(2000, *map(int, re.findall(r"\d+", x)[-2:])) if re.findall(r"\d+", x)[-2:] != ["2", "30"] else None for x in (m[2], m[4]))
    if m[1][0] == "物" and (not a or not b or (b - a).days % 366 < 2 or re.search(r"\d:\d\d[ \t]*$", m[3]) and not re.search(r"20\d\d|月", m[4])):
        return m[0]
    return ""


def _welcome_all(m: re.Match) -> str:
    """「本周有两个@甲-乙团 @乙-乙团 飞行嘉宾哦~」「欢迎🧡和✨~」，下面哪天的「参与成员:」里有那两个记号，哪天就有她们。"""
    who, marks = re.findall(r"@[\w·\-]+", m[1]), [x.replace("\ufe0f", "") for x in re.findall(_ICON, m[2])]
    if len(who) != len({*marks}):
        return m[0]

    def row(x: re.Match) -> str:
        came = [(a, h) for a, h in zip(who, marks) if h in x[0]]
        s = x[0]
        for _, h in came:
            s = re.sub(rf"{h}\ufe0f?", "", s, count=1)
        return f"{s}\n飞行嘉宾:{'、'.join(a for a, _ in came)}" if came else s
    return re.sub(r"(?m)^[^\w\n]*(?:参与|出席|参演)成员[ \t]*:[^\w\n@]*$", row, m[0][:m.start(1)] + m[0][m.end(1):])


_BY_DAY = rf"[^\w\n]*(?:{_MD})日?[ \t]*[^\s:][^\n]*"
_FIELD = re.compile(rf"(?m)^[^\w\n]*([^\W\d_]{{2,6}})[ \t]*:[ \t]*({_BY_DAY}(?:\n{_BY_DAY})+)$")
_SAME_FIELD = re.compile(r"(?m)^[^\w\n]*((?:(?:演出|特典|当日|活动)?(?:服装|衣装)|(?:出席|参演|出演|参与)成员)[ \t]*:[ \t]*[^\s:][^\n]*)$")


def _by_field(text: str) -> str:
    """「登台时间:6月13日 12:10-12:30⏎6月14日 15:20-15:40」「特典时间:6月13日平行特典⏎6月14日终演后特」：一栏里面一天一行。换成一天一段；没写日子的「演出服装:」两天都是。"""
    got = [(m, [(x[1], x[2].strip()) for l in m[2].split("\n") if (x := re.match(rf"[^\w\n]*({_MD})日?[ \t]*(.*)$", l))]) for m in _FIELD.finditer(text)]
    days = [d for d, _ in got[0][1]] if got else []
    if len(got) < 2 or not any("时间" in m[1] for m, _ in got) or len({*days}) != len(days) or any([d for d, _ in r] != days for _, r in got):
        return text
    a, b = got[0][0].start(), got[-1][0].end()
    rest = _SAME_FIELD.findall(_FIELD.sub("", text[a:b]))
    if re.search(r"\S", _SAME_FIELD.sub("", _FIELD.sub("", text[a:b]))):
        return text
    return text[:a] + "\n\n".join("\n".join([d, *(f"{m[1]}:{dict(r)[d]}" for m, r in got), *rest]) for d in days) + text[b:]


def _two_wears(m: re.Match) -> str:
    """「活动时间:10.18/10.24」「特典衣装:18号蓝色系/24号王道女仆」：两天各穿什么。"""
    days = {str(int(re.split(r"\D+", d.strip("日"))[1])): d for d in (m[2], m[3])}
    return "\n".join(f"{days[n]}{m[4]}:{w}" for n, w in ((m[5], m[6]), (m[7], m[8]))) if {m[5], m[7]} == {*days} else m[0]


def _by_weekday(m: re.Match) -> str:
    """「12.10(周四)北京」「12.11(周五)北京」下面一份名单，「@莫莫_甲团(周四不在)」「周四诚邀飞行成员:」：星期几换成那天的日子。"""
    text, days = m[0], {}
    for d, w in re.findall(rf"(?<![\d.])({_MD})日?[ \t]*\(?(?:周|星期)([一二三四五六日天])", text):
        days.setdefault(w.replace("天", "日"), set()).add(d)
    if len(days) < 2 or any(len(x) > 1 for x in days.values()):
        return text
    days = {w: next(iter(x)) for w, x in days.items()}
    rest = lambda w: "、".join(d for k, d in days.items() if k != w)
    text = re.sub(r"(@[\w·\-]+)[ \t]*\((?:周|星期)([一二三四五六日天])(?:不在|缺席|不出席|请假|不参[加与])\)", lambda x: f"{x[1]}(仅{rest(w)})" if (w := x[2].replace("天", "日")) in days else x[0], text)
    for m in reversed([*re.finditer(r"(?m)^[^\w\n]*(?:周|星期)([一二三四五六日天])(?:诚邀|特邀|邀请)?飞行(?:成员|嘉宾)[ \t]*:[^\n]*(?:\n[^\w\n]*@[^\n]+)*", text)]):  # 挪到那天那一行下面
        who, day = re.findall(r"@[\w·\-]+", m[0]), re.search(rf"(?m)^[^\w\n]*{re.escape(days.get(m[1].replace('天', '日'), '-'))}(?!\d)[^\n]*$", text[:m.start()])
        if who and day:
            text = f"{text[:day.end()]}\n飞行嘉宾:{' '.join(who)}{text[day.end():m.start()]}{text[m.end():]}"
    return text


def _hearts_by_day(m: re.Match) -> str:
    """「参演:❤️💙💛26号❤️💙27号」：一天一份名单，写在一行里。"""
    days = {d: f"{x[1]}.{d}" for d in re.findall(r"(\d{1,2})[号日]", m[2]) if (x := re.search(rf"(?<!\d)(1[0-2]|0?[1-9])[月./]0?{int(d)}(?!\d)", m.string))}
    rows = re.findall(rf"((?:{_HEART}\ufe0f?[ \t]*)+)(\d{{1,2}})[号日]", m[2])
    return "\n" + "\n".join(f"{days[d]}出席成员:{h}" for h, d in rows) + "\n" if all(d in days for _, d in rows) else m[0]


def _wears_by_day(m: re.Match) -> str:
    """「衣装:应援色打歌服(26号)/樱色信笺(27号)」：写在一行里，括号里是哪天穿。"""
    got = [(x[1], w, d) for w, d in ((m[2], m[3]), (m[4], m[5])) if (x := re.search(rf"(?<!\d)(1[0-2]|0?[1-9])[月./]0?{int(d)}(?!\d)", m.string))]
    return "\n" + "\n".join(f"{a}.{d}演出服装:{w.strip()}" for a, w, d in got) + "\n" if len(got) == 2 else m[0]


def _named_first(text: str) -> str:
    """「本周【莫莫】请假」「特邀飞行嘉宾:」下面几个账号，都写在日期前面，全文只说一天：挪到日子后面。"""
    days = [*re.finditer(rf"(?m)^[^\n]*{_MD}[^\n]*$", text)]
    if not days or len({tuple(map(int, d)) for d in re.findall(r"(?<![\d.:])(1[0-2]|0?[1-9])[月./](3[01]|[12]\d|0?[1-9])(?![\d:])", text)}) != 1:
        return text
    head, moved = text[:days[0].start()], []
    for m in re.finditer(r"(?m)^[^\w\n]*(?:(?:特邀|诚邀|邀请)飞行(?:嘉宾|成员)[ \t]*:[^\n]*(?:\n[^\w\n]*@[\w·\-]+[^\w\n]*$)*|本[周次场][^\w\n]*[\w ]{1,16}[^\w\n]*(?:请假|缺席)[^\n]{0,10}$)", head):
        moved.append(re.sub(r"(请假)[,，][ \t]*缺席(?:本[场次周])?(?:演出|活动)", r"\1", re.sub(r"(?:特邀|诚邀|邀请)(?=飞行)", "", m[0])).strip())
    return "\n".join([text[:days[0].end()], *moved]) + text[days[0].end():] if moved else text


def _begins_at(m: re.Match) -> str:
    """「今天4:00开始平特,就在某某门口~」：几点开始；后半句写着在哪的，另起一行。"""
    spot = re.match(r"(?:[就都]|我们|大家)*(?:在|位于)([^\s,，。!！在][^\n,，。!！]{1,15}?)[哦喔噢啦哟呀咯欧]*[^\w\n]*$", m[4])
    return f"{m[1]}今日{m[3]}:{m[2]}开始" + (f"\n{m[3]}位置:{spot[1]}" if spot else "")


_ON_MARK, _OFF_MARK = "[✅✔☑⭕🙆]\ufe0f?", "[❌❎🙅✖✕]\ufe0f?"
_TICKED = re.compile(rf"(?m)(?:^[^\w\n]*(?:(?:{_ON_MARK}|{_OFF_MARK})[ \t]*[^\s\d:,，✅✔☑⭕🙆❌❎🙅✖✕]{{1,16}}|[^\s\d:,，✅✔☑⭕🙆❌❎🙅✖✕]{{1,16}}[ \t:]*(?:{_ON_MARK}|{_OFF_MARK}))[^\w\n]*(?:\n|$)){{2,}}")
_TICKED_ROW = re.compile(rf"(?m)^[^\n]*{_ON_MARK}[^\n]*{_OFF_MARK}[^\n]*$|^[^\n]*{_OFF_MARK}[^\n]*{_ON_MARK}[^\n]*$")


def _ticked(text: str) -> str:
    """「莫莫✅⏎琉璃❌」「❤️✅💙❌」：打叉的那位不来。"""
    def rows(m: re.Match) -> str:
        on, off = [], []
        for l in m[0].splitlines():
            (off if re.search(_OFF_MARK, l) else on).append(re.sub(rf"{_ON_MARK}|{_OFF_MARK}|[\s:]+$", "", l).strip())
        return "\n".join([*on, *(f"{x}缺席" for x in off)]) + "\n" if on and off else m[0]

    def row(m: re.Match) -> str:
        off = [x.strip(" :") for x in re.findall(rf"([^\s:,，、✅✔☑⭕🙆❌❎🙅✖✕]+)[ \t]*{_OFF_MARK}", m[0])]
        line = re.sub(rf"[^\s:,，、✅✔☑⭕🙆❌❎🙅✖✕]+[ \t]*{_OFF_MARK}|{_ON_MARK}", " ", m[0])
        return "\n".join([line, *(f"{x}缺席" for x in off if re.search(r"\w", x))])

    return _TICKED_ROW.sub(row, _TICKED.sub(rows, text)) if re.search("出席|出勤|出演|参演|拼盘", text) else text


_CLOCKS_TO = r"(?<!\d)(?<!\d[:：])\d{1,2}[:：]\d\d[ \t]*[-~—～–][ \t]*\d{1,2}[:：]\d\d(?![\d:：])"
_THEN_NOW = re.compile(rf"(?m)^([^\n]*?){_CLOCKS_TO}[ \t]*(?:→|➜|➡|->|=>|»)\ufe0f?[ \t]*(?={_CLOCKS_TO})")


def _then_now(m: re.Match) -> str:
    """「终特时间:19:00-20:00→20:00-21:00」：改了时间，只留后面的；一行写着两样（演出 → 特典）的不动。"""
    return m[1] if len(re.findall(r"演出|出演|表演|上台|登台|[平终前后晚]特|特典", m[1])) == 1 else m[0]


_REWORD = [(re.compile(a), b) for a, b in (  # 同一个意思的另一种写法，换成常见的那种
    (r"全員", "全员"),
    (r"[由从]?[ \t]*(?<!\d)(?<!\d:)\d{1,2}:\d\d(?:[ \t]*[-~—～–][ \t]*\d{1,2}:\d\d)?[ \t]*(?:临时)?(?:(?:调整|更改|变更|推迟|延后|延迟|提前|改)[为成至到])(?=\W{0,3}\d{1,2}:\d\d)", lambda m: ":" if re.search(r"(?:时间|特|演出|出演|上台|登台)[ \t]*$", m.string[max(0, m.start() - 8):m.start()]) else ""),  # 「终特由19:00-20:00改为20:00-21:00」
    (r"(?s)\A(?=.*[❌❎🙅✖✕]).*\Z", lambda m: _ticked(m[0])),
    (r"((?:出席|出勤|出演|参演)(?:成员|人员|名单))(?:临时)?(?:变更|更改|调整|改|更新)[为成]?[ \t]*(?=:)", r"\1"),  # 「今日出席成员变更为:」
    (r"(?m)^([^\w\n]*今[日天晚])[ \t]*缺席(?:成员|人员)?[ \t]*:[ \t]*([^\n]{1,40})$", r"\1\2缺席"),  # 「今日缺席:莫莫」
    (r"(?:将|也)?不会(?=出席|出演|参加|到场|登台|上台|登场|演出)", "不"),  # 「(💙因个人行程将不会出席此次活动)」
    (r"(?<![仅只若如])(?:不|无法|不能)(?:登台|上台|登场|演出)(?![的者]|[^\n]{0,12}(?:[仅只](?:参|出席|[有平终特])|特典(?:会)?(?:照常|正常|照旧)))", "无法出席"),  # 「莫莫因为特殊情况今日不演出,特典待定」
    (r"(?<=[日天晚])休息一[天日]|(?:暂停|停止)出席|(?<=[日天晚])(?:的)?(?:活动缺勤|行程取消)", "缺席"),
    (r"(?:取消|退出)([今当][日天])的?(?:出席|演出|活动|行程)", r"缺席\1演出"),
    (r"(?s)\A(?=(?:[^\n]*\n){0,5}[^\n]*(?:宿题|主题切)[^\n]{0,8}上架)(?!.*(?:演出|特典|出演|上台|live)[ \t]*时间).*\Z", ""),  # 「【圣诞主题/宿题】上架通知」「上架时间12.1 18:30」「参与成员:💛🩷」：卖的东西，不是哪天的演出
    (r"(?mi)^([^\w\n]*(?:live|演出|表演|上台)[ \t]*时间)[ \t]*\([^()\n\d]*\)(?=[ \t]*:)", r"\1"),  # 「live时间(含莫莫生日sp):15:50-16:40」
    (rf"(?s)\A.*?(?:本周|这周|本次|本场)[^\n@]{{0,4}}有[一1]?[个位]?([ \t]*@([\w·\-]+)[ \t]*飞行[^\w\s]*(?:嘉宾|成员)[^\n]*\n?[^\w\n]*欢迎({_HEART})[^\w\n]*).*\Z", _welcome),
    (r"(?m)^([^\w\n]*(?:演出|本番|舞台)(?:时间)?[ \t]*:?[ \t]*\d{1,2}:?\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:?\d\d)[ \t]+([^\s()\d:@][^\s()@:]{0,12}?(?:服|裙|装)(?:\d(?:\.\d)?)?)[ \t]*$", r"\1\n演出服装:\2"),  # 「演出1130-1150 打歌服1.0」
    (rf"(?m)^([^\w\n]*活动时间[ \t]*:[ \t]*({_MD}日?)[ \t]*[/、&][ \t]*({_MD}日?))[ \t]*\n[^\w\n]*((?:演出|特典)?(?:衣装|服装))[ \t]*:[ \t]*(\d{{1,2}})[号日]([^\s/\d]{{2,12}})[ \t]*[/、][ \t]*(\d{{1,2}})[号日]([^\s/\d]{{2,12}})[ \t]*$", _two_wears),
    (rf"(?m)^([^\w\n]*{_MD}日?[ \t]*)((?=[^\s\-:@()]*[A-Za-z]{{3}})[^\s\-:@()]{{3,20}})-([\u4e00-\u9fff]{{1,4}}(?:[ \t]+[\u4e00-\u9fff]{{1,4}})*)[ \t]*$", lambda m: m[1] + " ".join(f"{n}({m[2]})" for n in m[3].split())),  # 飞行嘉宾下面「10月5日 乙团Beta-莫莫 琉璃」
    (r"(?m)^[^\w\n]*(?:开售|下单|截单|预约|贩售)时间[ \t]*:[^\n]*截止[^\w\n]*$", ""),  # 「开售时间:12.12中午12:00截止」
    (r"(?m)^([^\w\n]*)[A-Za-z\u4e00-\u9fff][\w ]{1,16}[ \t][一二三四五六七八九十\d]{1,2}人全员出席[^\w\n]*$", r"\1出席成员:全员"),  # 「🧸 甲团 7人全员出席」
    (r"(?s)\A(?=.*(?:周|星期)[一二三四五六日天](?:不在|缺席|不出席|请假|不参|诚邀|特邀|邀请)).*\Z", _by_weekday),
    (r"(?m)^([^\w\n]*@[\w·\-]+)[ \t]+in[ \t]*曲目?[ \t]*[^\n]*$", r"\1"),  # 「@某某_乙团 in 曲目Some Song」
    (r"(?m)^([^\w\n]*@[\w·\-]+(?:[ \t]*\([^()\n]*\))?)[ \t]*「[\u4e00-\u9fff]{1,3}」[ \t]*$", r"\1"),  # 「🎱@莫莫_甲团 「队长」」
    (rf"(?m)^([^\w\n]*(?:出席|出演|参演)(?:成员|人员))[ \t]*(?!{_HEART})[^\w\s:()@]{{1,3}}[ \t]*$(?=\n[^\w\n]*@)", r"\1:"),  # 「·出席成员👾」下面一行一位
    (r"(?m)(?<=[室楼馆厅店层场])平特区(?=[ \t]*$)", ""),  # 「特典位置:某某二楼活动室平特区」
    (_HER_QUEUE, r"\g<n>特典至\g<t>"),  # 「成员莫莫因为行程原因17:00截止队列」
    (r"延直(?=[ \t]*\d{1,2}:\d\d)", "延至"),  # 打错的字
    (r"(?i)\b(?:this[ \t]*night|tonight)\b", "今晚"),
    (r"限时(?=[平終终前后後]特)", ""),  # 「特典时间:限时终特」
    (r"(\d{1,2}:)-(?=[0-5]\d(?![\d:]))", r"\1"),  # 「15:50-16:-10」：多打了一横
    (r"✈\ufe0f?[ \t]*(?=(?:远征|遠征)(?:福利|特典|活动|礼))", ""),  # 「✈️远征福利」：不是来飞行的人
    (r"(?mi)^([^\w\n]*)DRESS(?:ING|[ \t]*CODE)?[ \t]*(?=:)", r"\1衣装"),  # 「DRESSING:〔某某〕(本番)」
    (r"(?m)^([^\w\n]*)拟态[ \t]*(?=:[ \t]*[^\s\d])", r"\1衣装"),
    (r"(?m)^([^\w\n]*)演[ \t]*[/&+、和][ \t]*特[ \t]*(?=(?:服装|衣装)[ \t]*:)", r"\1演出"),  # 「演/特服装:🩷」
    (rf"(?m)^([^\w\n]*)({_CLOCK})[ \t]*[于在][ \t]*([^\s\d,，。:][^\s,，。:]{{0,7}}?)[ \t]*([平終终前后後]特)(?:典会?)?[^\w\n]*$", r"\1\4:\2(\3)"),  # 「19:45-21:45于B区终特」
    (rf"(?m)^([^\w\n]*(?:【[^】\n]{{1,10}}】)?[ \t]*{_MD}[ \t]*[^\s\d:@|][^\n:@|]{{1,14}}?)[ \t]*((?:出席|参演|出演)(?:成员|人员)[ \t]*:)", r"\1\n\2"),  # 「11.7南京某某出席成员:❤️💙」
    (r"(?m)^([^\w\n]*(?:演出|特典)?(?:服装|衣装)(?:主题)?)[ \t]*:[^\w\n]*[两三四]日[均都皆][为是][ \t]*([^\n,，。]{2,16}?)(?=[,，。』」\n]|$)[^\n]*", r"两日服装主题:\2"),  # 「服装主题:『三日均为限定主题,…』」
    (r"(?m)^(?=[^\n]*(?:打车|地铁|公交|步行)[至到])([^\w\n]*(?:演出|特典)[^\n:]{0,8}):", r"\1的地方,"),  # 「演出:打车至【某某】,…上四楼」：指路，不是名单
    (r"(?m)^([^\w\n]*)地点[于在][ \t]*(?=[^\s\d:,，。][^\n:,，。]{2,16}[^\w\n]*$)", r"\1特典地点:"),  # 「终特于晚上19:00结束」下一行「地点于某某门口」
    (rf"(?m)^([^\w\n]*)出席(?!成员|人员|名单|情况|活动|演出|阵容)[\u4e00-\u9fff]{{1,3}}(?:\1)?(?=[^\w\n:]*(?:{_HEART}\ufe0f?[ \t]*){{2,}}[^\w\n]*$)", r"\1出席成员:"),  # 「🀦出席雀娘🀦💗🧡」：自家对成员的叫法，两边画的是花边
    (r"([平前]特(?:典会?)?)[ \t]*\([ \t]*(\d{1,2}:\d\d)[ \t]*[之以]?前[ \t]*\)(?:[ \t]*(?:区域|位置|地点)[ \t]*:?)?", r"\1 至\2 "),  # 「平特(2:00前)区域:甲;终特(2:00后)区域:乙」
    (r"([终后]特(?:典会?)?)[ \t]*\([ \t]*(\d{1,2}:\d\d)[ \t]*[之以]?后[ \t]*\)(?:[ \t]*(?:区域|位置|地点)[ \t]*:?)?", r"\1 \2 "),
    (rf"(?m)^([^\w\n]*{_MD}(?:[ \t]*[-~–—&][ \t]*{_MD})?)[^\w\n]*快?来?见面吧[^\w\n]*\n[^\w\n]*?((?:{_HEART}\ufe0f?[ \t]*){{2,}})[^\w\n]*$", r"\1\n出席成员:\2"),  # 「12.19-12.20·来见面吧!」下一行只有几颗心
    (r"(?:本场|本次|今[日天晚])?演出降临[ \t]*(?=:)", "出席成员"),  # 「🪐本场演出降临:@莫莫」
    (rf"(?m)^([^\w\n]*)演出时间[ \t]*[&+/、和与][ \t]*(?:出席|参演|出演)成员[ \t]*:[ \t]*\n?[ \t]*({_CLOCK})[ \t]*(?=[^\s\d])", r"\1演出时间:\2\n出席成员:"),  # 「演出时间&出席成员:」下一行「12:50-13:10 ❤️💙」
    (r"(?m)^([^\w\n]*(?:演出|表演|舞台|上台)(?:时间)?[ \t]*[:|][ \t]*\d{1,2}:\d\d)[ \t]*左右(?:[ \t]*[,，(][ \t]*[以按][^\d\n]{0,14}(?:为准|调整))?[^\w\n]*$", r"\1"),  # 「演出:15:30左右,以实际为准」
    (rf"(?m)^([^\w\n]*特典(?:时间)?[ \t]*[:|][ \t]*{_CLOCK})[ \t]*\n([^\w\n]*(?:演出)?(?:服装|衣装)[ \t]*[:|][^\n()]*)\((走廊[A-Z]\d?)区?\)[ \t]*$", r"\1(\3)\n\2"),  # 「特典|21:20-22:50」下一行「服装|红色(走廊A)」：括号里的是特典的地方
    (r"\(?([^\W\d_][\w·]{0,11}?)将?[会要]?随同?[ \t]*@?([^\s\d()（）,，。:]{2,24}?)(?:一起|一同|单独)?(?:进行|参[与加])(?:单人|个人)?特典会?[^\w\n()]*\)?(?=[^\w]|$)", r"\n\1特典跟随\2\n"),  # 「13:15-14:40(莫莫将随乙团进行单人特典)」
    (rf"(?m)全员出席[哦啦呀噢]?[^\w\n]*({_MD})[ \t]*(?:{'|'.join(CITIES)})[ \t]*[,，][ \t]*(?:演出)?(?:服装|衣装)[为是]([^\n,，。!！~]{{2,20}}?)[^\w\n]*$", r"\n\1\n出席成员:全员\n衣装:\2"),  # 「下一周演出全员出席哦!12.26某地,衣装为女仆主题」
    (r"(?m)^[^\w\n]*(?:\d\ufe0f?\u20e3\ufe0f?[ \t]*)?20\d\d(0[1-9]|1[0-2])([0-3]\d)(?=[ \t]*:)", r"\1.\2"),  # 「舞台衣装:」下面「1⃣️20260523:打歌服」
    (r"(?m)^[^\w\n]*\d\ufe0f?\u20e3\ufe0f?[ \t]*(?=(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])(?!\d)日?[ \t]*:)", ""),  # 「2️⃣5.24:某某服」：前面那个是序号
    (rf"(?m)^([^\w\n]*{_MD}(?:[ \t]*[-~–—&][ \t]*{_MD})?[ \t]*[\u4e00-\u9fff]{{2,4}})[ \t]*\(全员(?::[^()\n]*)?\)\W*$", r"\1\n出席成员:全员"),  # 「5.30-6.1上海 (全员:甲乙丙)」
    (rf"(?m)^([^\n]*(?:出席|参演|出演|登场)(?:成员|人员)?[ \t]*:[ \t]*)((?:(?:{_HEART}|{_ICON})\ufe0f?[ \t]*|(?:研[修究]|练习|预备|见习|候补)(?:生|成员))+)$", lambda m: m[1] + re.sub(r"[\u4e00-\u9fff]+", "", m[2])),  # 「出席成员:💜✉️研修生💙」：中间夹着的是身份
    (rf"([平终前后]特(?:典会?)?)[ \t]*[/&+、和][ \t]*([平终前后]特(?:典会?)?)[ \t]*\([ \t]*({_CLOCK})[ \t]*[/&+、和][ \t]*({_CLOCK})[ \t]*\)", r"\1:\3 \2:\4"),  # 「前特/终特(19:30/21:30)」：按顺序一对一
    (rf"(?m)^([^\w\n]*{_CLOCK}[ \t]*)[^\W\d][^\s:+]{{1,12}}\+[ \t]*(?=特典(?:互动|会)?\W*$)", r"\1"),  # 「19:00-23:00 吧台值班+特典互动」
    (rf"(?m)^(?P<who>[^\w\n]*(?:出席|参演|出演)成员[ \t]*:[^\n]*\S[^\n]*\n)?[^\w\n]*(?P<label>(?:演出|特典)?(?:服装|衣装)(?:主题)?)[ \t]*:[ \t]*(?P<d1>{_MD})[ \t]*(?P<w1>[^\W\d][^\n:]{{0,15}})\n[^\w\n]*(?P<d2>{_MD})[ \t]*(?P<w2>[^\W\d][^\n:]{{0,15}})$", lambda m: _wear_a_day(m)),
    (rf"(?m)^([^\n]*?)[ \t]*((?:{_HEART}\ufe0f?[ \t]*){{2,}}(?:✈\ufe0f?[ \t]*)+)\n([^\w\n]*(?:出席|参演|出演)成员[ \t]*:[ \t]*)([^\n]+)$", lambda m: _planes(m)),
    (r"(?m)^([^\w\n]*)演出前特典?[ \t,，;；]+(?:本番)?(?:演出)?(?:结束)?之?后平特(?:[ \t,，;；]*无终特)?[^\w\n]*$", r"\1前特+平特"),  # 「*演出前特典 本番演出后平特 无终特」
    (r"(?<=\w)[\U0001F300-\U0001FAFF\u2600-\u27bf]\ufe0f?[ \t]*(?=(?:演出|特典)?(?:服装|衣装)[ \t]*:)", "\n"),  # 「1.3在此见面💧服装:水母」
    (r"(?m)([平前]特(?:典会?)?[^\w\n]{1,3}终特(?:典会?)?)[ \t]*截[止至]到?[ \t]*(?=\d{1,2}:\d\d[^\w\n]*$)", r"\1至"),  # 「平特+终特截止19:00」
    (rf"[/|][ \t]*[A-Za-z\u4e00-\u9fff]{{1,6}}线[ \t]*:[ \t]*(?={_HEART})", " "),  # 「出席成员:💚💙/if线:💙💛」：另一套阵容的叫法，不是谁的名字
    (r"(?m)^([^\w\n]*(?:演出|特典|当[日天]|本[场次日])?的?(?:服装|衣装))[ \t]*是[ \t]*(?!什么|哪|谁|啥|怎|由|的)(?=[^\s\n:,，。!！?？][^\n:,，。!！?？]{1,13}[^\w\n]*$)", r"\1:"),  # 「服装是格纹猫猫」
    (r"\d{1,2}:\d\d[ \t]*[-~–—至到][ \t]*\d{1,2}:\d\d[ \t]*[为是](?:优先)?团切(?:时间|环节|时段)?", "团切时间"),  # 「19:10-19:30为团切时间,期间优先拍摄团切」：特典几点开始还是照原来的
    (r"\A\W*(?=[^\n]{4,70}\W*\Z)(?![^\n]*(?:\d|今[日天晚]|明[日天晚]|昨|[本下]周|本场|以后|之后|接下来))(?=[^\n]*不参[与加]的?[平終终前后後]特)", "今日"),  # 临时通知只有一句「因个人行程原因@某某 不参与平特,仅终特」：说的是今天
    (r"\A(?![\s\S]*(?:\d{1,2}[./月]\d{1,2}|今[日天晚]|明[日天晚]|昨|周[一二三四五六日天]|全文\W*\Z))(?=\W*[^\n:]{0,16}特典会?(?:场地|位置|地点)(?:指[引路示])?[^\w\n]*\n)", "今日"),  # 「某团特典场地指引」下一行写在哪，没写哪天：是今天
    (r"(今[日天晚][^\n:]{0,16}?特典会?(?:场地|位置|地点))(?:指[引路示])?[^\w\n]*\n[^\w\n]*(?=[^\W\d_]|\d{1,2}(?![.:月/\d]))", r"\1:"),
    (r"(?m)^(\W*(?:今[日天晚]|本[日场])?的?(?:特典会?|[平終终前后後]特)(?:正式|现在|已经?)*(?:开始|开启)[了啦咯]?)[^\w\n]{0,4}(?:位置|地点)[ \t]*:?[ \t]*(?:在|位于)?[ \t]*(?=\w)", r"\1 在"),  # 「今日前特开始,位置:舞台正对面」「平特开始啦~位置入口左手边」
    (r"(?m)^(\W*(?:特典会?|[平終终前后後]特)(?:场地|位置|地点|地址))(?:指[引路示])?[^\w\n]*\n(?=[^\w\n]*[^\W\d][^\n:]{1,40}$)(?![^\n]*(?:时间|成员|待定|特典|特会|服装|衣装|网页链接|如图|见图))[^\w\n]*", r"\1:"),  # 「特典位置:」下一行写在哪
    (r"([!！。~])[ \t]*(?=今[日天晚][^\W\d]{0,8}特典会?(?:场地|位置|地点)(?:指[引路示])?[ \t]*[,，:])", r"\1\n"),  # 「零点再来见面叭!今日特典场地指引,进门左手边」
    (r"(特典会?(?:场地|位置|地点))指[引路示][ \t]*[,，][ \t]*(?=\w)", r"\1:"),  # 「今日特典场地指引,进门左手边哦」
    (r"(?m)((?:平行?|[終终前后後])特(?:典?会)?|特典会?)[ \t]*(?:现在|已经?)?(?:开始|启动)[啦了咯喽]?[^\w\n]*\n[^\w\n]*(?=在[^\n,，。]{2,14}$)", r"\1\n特典位置"),  # 「今日前特开始啦」下一行「在六号馆里噢」
    (r"[「『【\[(][ \t]*(?:特殊|特别|惊喜|限定|临时)(飞行|支援)(?:成员|嘉宾)?[ \t]*[」』】\])]", r"(\1)"),  # 「@某某_乙团 「特殊飞行」」
    (r"平特(?:会|时间)?(?:已经?|全部|都|正式)*(?:结束|完毕)[了啦咯]?[,，。!！~～\s]*(?:我们)?(?:[终後后]特[再]?见[!！~～。,，\s]*)?(?=[终後后]特)|[平终]特(?:会|时间)?取消[了啦咯]?[,，。!！~～\s]*(?=[平终]特(?:会|时间)?(?:延长|推迟|提前|\W{0,2}\d))", ""),  # 「平特已结束,终特见!终特时间23:30-01:00」：说的只有后一种
    (r"特典会?[ \t]*(\d{1,2}:[0-5]\d(?:左右)?(?:到场|赶到|才[能会]?到|到达))", r"\1"),  # 「莫莫在路上了,特典会18:00到场」：她几点到，不是几点开始
    (r"[,，、;；| \t]*[(\[【]?[ \t]*(?<!\d)\d{1,2}:[0-5]\d[ \t]*(?:截(?:止)?队列?|队列截止)(?![^\n]{0,4}\d)[^\n\d)\]】]*(?:[)\]】]?(?=\n|$)|】(?=[ \t]+[^\W\d]))", ""),  # 「19:20-21:20,21:05截队列」：不再排队的钟点
    (r"(?:如)?图[示中上][ \t]*(?=[A-Za-z一二三四五六][ \t]*区)", ""),  # 「特典在图示 R 区域哟」
    (r"((?:特典会?|[平終终前]特)[^\n\d券切]{0,8})(?:大概|大约|预计|约)(?:在|于)?[ \t]*(?=\d{1,2}:[0-5]\d)", r"\1"),
    (r"(?<=:[0-5]\d)[ \t]*左右[ \t]*(?=开始|开启|结束)", ""),
    (r"((?:特典会?|[平終终前]特)(?:时间)?)[^\S\n]*(?:将|会)?(?:推迟|推遲|延迟|延后|顺延|提前|改)[ \t]*[到至为于][ \t]*(?=\d{1,2}:[0-5]\d[ \t]*(?:准时)?(?:开始|开启|[,，。!！~～\s]|$))", lambda m: m[0] if re.match(r"\d{1,2}:\d\d[ \t]*[-~–—至到]", m.string[m.end():]) else f"{m[1]}开始时间:"),  # 「特典推迟到18:30开始」：是开始，不是结束
    (r"(?m)((?:特典会?|[平終终前]特)(?:典会?)?)开始(?:时间)?[ \t]*:[ \t]*(\d{1,2}:[0-5]\d)[^\w\n]*\n[^\w\n]*(?:(?:特典会?|[平終终前]特)(?:典会?)?的?)?结束(?:时间)?[ \t]*:[ \t]*(\d{1,2}:[0-5]\d)", r"\1时间:\2-\3"),
    (r"((?:特典会?|[平終终前]特)(?:典会?)?)的?结束时间[ \t]*[:为是在]{0,2}[ \t]*(\d{1,2}:[0-5]\d)(?![ \t]*[-~–—]+[ \t]*\d)[ \t]*[~～]*", r"\1至\2结束 "),  # 「特典结束时间20:30 ~」
    (r"(?m)^([^\n]*(?:特典会?|[平終终前]特)[^\n]*?[,，~～!！ \t])([^\s\d,，:][^\s,，:]{0,10}?(?:[区桌口楼廊厅]|场[内外][A-Za-z]?\d?))见[^\w\n]*$", r"\1在\2"),  # 「终特18:30开始,场外B区见~」
    (r"((?:特典会?|[平終终]特)[^\n\d券切]{0,16}\d{1,2}:[0-5]\d)[ \t]*(?:准时)?(?:开始|开启|起)[ \t]*[,，、;；]?[ \t]*(?:一直|持续|直)?[到至]?[ \t]*(\d{1,2}:[0-5]\d)[ \t]*(?:左右|准时)?结束", r"\1-\2"),  # 「今天特典18:30开始,到20:30结束」
    (r"((?:特典会?|[平終终]特)[^\n\d券切]{0,16}[到至][ \t]*\d{1,2}:[0-5]\d)[ \t]*(?:截止|为止)", r"\1结束"),  # 「特典到20:30截止」
    (r"(?m)^([^\w\n]*(?:今[日天晚]|本[日场])[^\n\d:,，。券切]{0,8}特(?:典会?)?)(?:将?[于在])?(?:截止|结束)(?:时间)?[ \t]*[到至于为是:]*[ \t]*(?=\d{1,2}:[0-5]\d(?![ \t]*[-~–—]))", r"\1至"),  # 「今日特典截止至20:30」
    (r"(?m)^([^\w\n]*(?:今[日天晚]|本[日场])[^\n\d:,，。券切]{0,8}特(?:典会?)?)(?:将?[于在])?[ \t]*(\d{1,2}:[0-5]\d)[ \t]*(?:截止|结束)(?=[^\w\n]|$)", r"\1至\2"),  # 「今日特典22:00截止」
    (r"(?m)^([^\w\n]*(?:今[日天晚]|本[日场])?)特典(?:区域|位置|地点)[^\w\n]*\n((?:[^\n]*\n){1,14}?)[^\w\n]*在([^\n,，。:]{2,14}(?:区域?|桌|走廊|场[内外]))[^\w\n]*$", r"\1\n\2特典位置:\3"),  # 「今日特典区域」写在第一行，在哪写在最后一行「在某某一楼图3区域」
    (r"(?m)^(\W*特典(?:位置|区域|地点)\W{0,3}[^\n]*[楼层厅])[看见如]?图[ \t]*[\d一二三四](?:的?(?:区域|位置))?[^\w\n]*$", r"\1"),  # 「某某一楼图3区域」：图上才看得到是哪一块，写到几楼
    (r"(?m)^(\W*(?:今[日天晚]|本[日场]))的?特典[ \t]*:[ \t]*(?=[^\n\d:,，。]{0,12}(?:场[内外]|[区桌楼口层]|走廊|过道)\W*$)", r"\1特典位置:"),  # 「今日特典:聚八场场内」
    (r"(?m)^(\W*(?:今[日天晚]|本[日场])[^\n\d:,，。]{0,10}特(?:典会?)?)[,，][ \t]*位置[ \t]*(?=就?在|位于|[:为是])", r"\1\n特典位置"),  # 「今日特典改平特,位置在五楼D区」
    (r"([~～,，。!！;；])[ \t]*(?=特典会?(?:位置|地[点址]|区域)(?:就?在|位于|[:为是]|[ \t]?[A-Z](?![A-Za-z])))", "\n"),  # 「甲团今天在这里哦~特典位置A」
    (r"(?mi)^([^\w\n]*)(?!(?:meet|photo|after|talk|chat|sign|cheki|goods|open|start|door|end|event|sale)[a-z]*[ \t])(?:[a-z]{3,14}[ \t]+)?time[ \t]*[:|][ \t]*(\d{1,2}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:[0-5]\d)(?:[ \t]*\([^()\n]*(?:开始|开演|开场)[^()\n]*\))?(?=[^\w\n]*$)",
     lambda m: f"{m[1]}演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0]),  # 「Shining Time:21:30-21:45」「Card Time:0:15-0:30」：各家自己的叫法；「TIME|14:50–15:10(12:20开始演出)」
    (r"(?mi)^([^\w\n]*)(?!(?:meet|photo|after|talk|chat|sign|cheki)[a-z]*[ \t])[a-z]{3,14}[ \t]+dress[ \t]*:", r"\1演出服装:"),
    (r"(?m)^([^\w\n]*)阵容[ \t]*[:|](?=[ \t]*@)([^\n]*)$", lambda m: f"{m[1]}出席成员:{m[2]}" if re.search(r"@(?:[\w·]*[_\-](?!(?i:offi|proj|idol))([\w·]{3,})|([\w·]{3,})[_\-][\w·]*)(?![\w·\-])[^\n]*@(?:[\w·]*[_\-]\1|\2[_\-][\w·]*)(?![\w·\-])", m[2]) else m[0]),  # 「阵容:@某某团-莫莫 @某某团-琉璃」：@ 的都是同一个团的人，不是几个团
    (r"(?m)((?:特典会?|物[贩販])时间)(?=\S)(?:的?(?:安排|调整|更改|变更|变动|更新|改动))?(?:更?改?[为是]|如下)?[ \t]*:?[ \t]*((?:[平終终前后後]特(?:典会?)?)?)(?<!时间)(?<!时间:)[ \t]*:?[^\w\n]*\n[^\w\n]*(?=\d{1,2}:[0-5]\d[ \t]*[-~–—]+[ \t]*\d{1,2}:[0-5]\d(?![^\n]*(?:演出|上台|出演|舞台|(?i:live|stage))))", r"\1:\2"),  # 「特典时间安排为前特:」下一行「🕗 20:00-22:30」
    (r"(?m)(特典(?:会|时间)[ \t]*:)[ \t]*\n[^\w\n]*(?=(?:全部|所有|全场)?(?:演出|公演|舞台|LIVE)(?:全部|全场)?结束(?:之?后)?[^\w\n]*$)", r"\1"),  # 「特典时间:」下一行「全部演出结束后」
    (r"(?m)^(\W*)(今[日天晚]|本日)的?((?:出席|出演|参演|登场)(?:成员|人员))(?:有|是|为)?[ \t]*:?[ \t]*(?=\S)", r"\1\2\n\3:"),  # 「今日出席成员:❤️💙」「今天的出席成员有莫莫 琉璃」
    (r"(?m)^(\W*)(?:live|演出|舞台)罐(?:\s*[&/+]\W*特典罐)?\s*:", r"\1演出服装:"),  # 「🎤 live罐&📷特典罐:中华👊」：罐就是穿的
    (r"(?m)^(\W*(?:演出|舞台|表演))(服装|衣装)\s*[&/+、和及与]\s*(?:见面会?|特典会?)(?:服装|衣装)(?=\s*[:|])", r"\1\2"),  # 「演出服装与特典服装:公式服」
    (r"(?m)^(\W*)(?:演出|舞台|表演)\s*/\s*特典(服装|衣装)\s*:\s*([^/:|\n]{2,20})/\s*[^/:|\n]{2,20}$", r"\1演出\2:\3"),  # 「演出/特典服装:打歌服/私服」：前一样是台上穿的
    (r"[,，。;；]\s*(?:本[场次日]|[今当]日)的?(?:演出)?(服装|衣装)[为是](?=[^\s,，。;；!！~]{2,12}(?:[\s,，。;；!！~]|$))", r"\n演出\1:"),  # 「终特19:00-22:00,本场服装为中华风。」
    (r"(?m)(?<=[平終终前后後]特)([A-Z]\d?)?[ \t]*[,，][ \t]*([\u4e00-\u9fffA-Za-z]{1,8}(?:风|服|系|主题|私服|jk|JK))[ \t]*(?:\[[\u4e00-\u9fff]{1,6}\])?[ \t]*$", lambda m: f"{m[1] or ''}\n演出服装:{m[2]}"),  # 「📷:22:30-1:00 前特H,中华风[锦鲤附体]」
    (r"[,，;；][ \t]*(?=特典会?(?:区域|地[点址]|位置)\s*:)", "\n"),  # 「特典时间:19:00-22:00(前特),特典区域:场外前特L」
    (rf"(?<=[!！。~～…\s])出席[ \t]*(?=(?:{_HEART}\ufe0f?[ \t]*)?@\w)", r"\n出席成员:"),  # 「冰红茶二度远征驾到!!!! 出席💚@某某 🩷@某某」
    (r"(?i)[ \t]+(?=(?:歌单|曲目|set[ ]?list)(?:[ \t]*:|[ \t]))", "\n"),  # 「飞行❤️@某某 歌单 1.…」
    (rf"飞飞(?=[ \t]*{_HEART}\ufe0f?[ \t]*@(?!\S*飞飞))", "飞行"),  # 「飞飞❤️@某某」：飞行的
    (r"[ \t]*\|[ \t]*((?:出席|参演|飞行)成员|(?:演出|特典)?(?:服装|衣装|时间|地点))[ \t]*[\U0001F300-\U0001FAFF\u231a-\u23f3\u2600-\u27bf]\ufe0f?[ \t]*(?=\S)", r"\n\1:"),  # 「出席成员:@甲 |衣装💃新年|演出时间⏰20:15-20:30|特典时间🕰️平特…」：写成一行，图标就是冒号
    (r"(?m)(?<=特)[ \t]*\((?:电切|团切|留切)[^()\n]*\)[ \t]*$", ""),  # 「平特17:30开始+终特(电切时间另行通知)」
    (r"(?m)^([^\w\n]*)特邀成员[ \t]*:", r"\1飞行成员:"),  # 「特邀成员:」下面 @ 的不是自家的人
    (r"(?m)(@[\w·\-]*[^\W_])[ \t]+-{2,}[ \t]*[^\s@:\d][^\n@:]{0,12}[ \t]*$", r"\1"),  # 「@莫莫_甲团 ------帕恰狗」：那天扮的是谁
    (r"(?m)^([^\w\n]*)[終终]演特典会?(?=时间)", r"\1终特"),  # 「终演特典时间:20:40开始」
    (r"(?m)^([^\w\n]*(?:[平终終前后後]特|特典)(?:典?会)?(?:时间)?[ \t]*:[^\n,，;；]*\d:\d\d[^\n,，;；]*)[,，;；][^\n\d]*(?:截止|排队)[^\n\d]*$", r"\1"),  # 「终特时间:20:40开始,队列截止时间以现场通知为准」
    (r"(?m)^([^\w\n]*(?:特典(?:会|时间)?[^\w\n]{0,3})?)(?:全场|全部)?(?:演出|公演|活动)(?:全部)?结束(?:之?后)?(?:即|再)?开始特典会?(?=[^\w\n]*$)", r"\1终特"),  # 「【特典时间】全场演出结束后开始特典」
    (r"(?m)^([^\w\n]*)(?:时间[ \t]*:[ \t]*)?(\d{1,2}:\d\d)[ \t]*\((?:演出|live)\)[ \t]*[+/][ \t]*\(([^()\n]*特[^()\n]*)\)", r"\1演出时间:\2\n特典时间:\3"),  # 「时间:12:55(演出)+(平特+终特)」
    (r"(?m)(特典(?:会|时间)*[^\w\n]*(?:\n[^\w\n]*)?)平特[ \t]*[+/&和、][ \t]*[终終]特[ \t]*:?[ \t]*(\d{1,2}:\d\d)[ \t]*(?:[之以]?后|起|开始|~)?[^\w\n]*$", r"\1平特\2+终特"),  # 「平特+终特 12:40后」
    (r"(?m)^([^\w\n]*特典会?时间[ \t]*:[^\n]*\d:\d\d[^\n]*)\n[^\w\n]*物[贩販]时间[ \t]*:[^\n]*$", r"\1"),  # 「特典时间:终特15:40~」下一行「物贩时间:15:20~」：两样分开写的，物贩是开卖
    (r"(?m)^[^\w\n]*物[贩販]时间[ \t]*:[^\n]*\n([^\w\n]*特典会?时间[ \t]*:[^\n]*\d:\d\d)", r"\1"),
    (r"(?m)^(?=[^\n]*(?:线下不设|不设线下)(?:物贩|特典))[^\n]*$", "无特典"),  # 「仅开放线上留切,线下不设物贩」
    (rf"(?m)^([^\w\n]*{_MD}[ \t]*(?:\([^()\n]{{1,4}}\))?)[ \t]*全员((?:[ \t]*[+➕][ \t]*[\w·]{{1,10}})?)(?:[ \t]+(?=[^\s:\d][^\n]{{3,}}$)|[ \t]*$)(?![^\n]*(?:宿题|开售|上架|预约|休))", r"\1\n出席成员:全员\2\n"),  # 「🌟8.29 全员+莫莫 某某计划 vol.3」
    (r"(?<=\w)飞行中(?=[ \t]*(?:\n|$|@))", ""),  # 「@莫莫Momo飞行中」是账号的名字
    (rf"(?m)^[^\w\n]*?({_HEART}\ufe0f?[ \t]*[^\W\d_][\w·]{{0,11}}?)的?个人行程[^\w\n]*$", r"出席成员:\1"),  # 「💜莫莫个人行程:」：那天只有她
    (r"(特典(?:会|时间)?\s*[:|]\s*)[終终]演(?:之?后)?的?特典(?:会)?(?=[^\w\n]*(?:\n|$))", r"\1终特"),  # 「特典时间:终演特典」
    (r"(特典(?:会|时间)?\s*[:|]\s*)(?:live|演出|表演|公演)(?:全部)?结束(?:之?后)?的?(?=[終终]特)", r"\1"),  # 「特典时间:live结束后终特」
    (r"(特典(?:会|时间)?\s*[:|]\s*)平[、/&和与]?[終终]特?(?:皆|均|都)(?:可|有)", r"\1平特+终特"),  # 「特典时间|平终皆可」
    (r"(?m)^[^\w\n]*(?:演出|活动|出演)[ \t]*:[ \t]*(?:待更新|待公布|待定|TBA|TBD)[^\w\n]*$", ""),  # 「演出:待更新」不是人名
    (r"(?m)^([^\w\n]*特典(?:服装|衣装))(?:描述|说明|主题)?(?:为|是|[ \t]*:)[ \t]*(?=\S)", r"\1:"),  # 「*特典服装为12月私服」「特典服装描述:…」
    (rf"[ \t]*\([^()\w\n]*({_HEART}\ufe0f?)[^()\n]{{0,16}}(?:不参[加与]|不出席|无法出席|缺席|请假)\W*\)", ""),  # 「💜🩵(🤍因为行程原因不参加)」：括号里的那位不来
    (r"(?m)^([^\w\n]*(?:演出|上台|出演|表演)时间[ \t]*:[ \t]*)([3-8]):([0-5]\d)([ \t]*[-~–—]+[ \t]*)([3-9]):([0-5]\d)(?=[^\w\n]*(?:\n|$))", lambda m: f"{m[1]}{int(m[2]) + 12}:{m[3]}{m[4]}{int(m[5]) + 12}:{m[6]}"),  # 「演出时间:5:30-5:45」是傍晚
    (r"(?m)^([^\w\n]*(?:出席|出勤|参[演加与])成员[ \t]*:)([^\W\d_]{2,8})[ \t]*[+➕][ \t]*[✈🛩]\ufe0f?[ \t]*[^\W\d_]{1,12}(?=@[^\n]*@)([^\n]*)$",
     lambda m: _spelled(m)),  # 「参与成员:甲乙丙+✈️丁@某某_甲 @某某_乙…」：简称后面又一个个 @ 了
    (r"(?m)^[^\w\n]*(?:本[场次日])?(?:演出|特典)?[为是]([平前])特[ \t]*[+＋➕&][ \t]*([平终])特[^\n]*\n([^\w\n]*特典时间)[为是:]*[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*[+/&、,，][ \t]*(?=\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", r"\3:\1特\4 \2特"),  # 「本场演出为前特+终特」下一行「特典时间为12:30~13:30+15:50~17:20」：按顺序各是一种
    (r"(?m)^([^\n]*特典时间[^\n]*\d:\d\d[^\n|]*)\|[ \t]*(摊位[ \t]*[A-Z]\d{0,2}区?|[A-Z]\d{0,2}[区桌]|场[内外][^\n|]{0,8})[^\w\n]*$", r"\1\n特典位置:\2"),  # 「特典时间|17:50开始终特|摊位L区」
    (rf"(?m)^([^\w\n]*{_MD}日?)[ \t]*((?:演出|特典)?(?:服装|衣装))[ \t]*:(?=[ \t]*\S)", r"\1\n\2:"),  # 「12.31服装:黑色主题」下一行「12.31时间:15:15-15:30」
    (r"(?m)^(\W*)连接航线[ \t]*:", r"\1出席成员:"),  # 「连接航线:❤️甲💛乙」「装备:红色主题」：自家的叫法
    (r"(?m)^(\W*)装备[ \t]*:(?=[ \t]*\S)", r"\1演出服装:"),
    (r"(?m)^(\W*)公开排练(服装|衣装)(?=[ \t]*[:|])", r"\1演出\2"),
    (r"(?m)^([^\w\n]*)本场(?:仅|只有|为|是)?[ \t]*([平終终])特[^\w\n]*$", r"\1特典时间:\2特"),  # 「🎄本场终特」单独一行
    (rf"(?mi)^([^\n]*(?<![a-z])off[ \t]*会[^\w\n]*\n)[^\w\n]*(?:活动)?时间[ \t]*:(?![^\n]*{_MD})[^\n]*", r"\1"),  # 「②Off会」下一行「时间:18:30~20:00」：不是上台
    (rf"(?m)^[^\w\n]*初(?:舞台|披露|登场)(?:成员|阵容)?[^\w\n]*\n(?=(?:[^\w\n]*{_HEART}\ufe0f?[ \t]*@[^\n]+(?:\n|$)){{2}})", "出席成员:"),  # 「初舞台⭐」下面一行一位「❤️@某某」
    (rf"(?m)^[^\w\n]*{_MD}(?:[ \t]*\([^()\n]{{1,4}}\)|[ \t]*(?:周|星期)[\u4e00-\u9fff])?[ \t]*:?\s*(?:[休無无]|休[息演]|(?:没有|[無无])(?:演出|行程|活动)|(?i:off))[^\w\n]*$", ""),  # 「12.26」下一行「休」：那天没有演出
    (r"(?m)^((?:[^\w\n]*|[^\d\n:]{0,8}时间\W{0,3})(?:1[0-2]|0?[1-9])\.(?:3[01]|[12]\d|0?[1-9]))[~～](?=\d{1,2}:[0-5]\d[ \t]*[-–—][ \t]*\d{1,2}[:.][0-5]\d)", r"\1 "),  # 「出席时间:1.1~12:25-12:50」下一行「1.2~12:00-12:25」
    (r"(\d{1,2}:[0-5]\d[ \t]*)[-–—]{2,}(?=[ \t]*\d{1,2}:[0-5]\d)", r"\1-"),  # 「19:25--19:45」
    (r"(?<![\d.:])(1[12]:[0-5]\d[ \t]*[-~–—]+[ \t]*12)\.(?=[0-5]\d(?![\d.]))", r"\1:"),  # 「12:00-12.25」
    (r"(?m)(特[^\n]*\d{1,2}:\d\d[ \t]*\n[^\w\n]*)(?:0?0|24):[0-5]\d(?:大?合影|倒数|终演)(?:之?后)?[ \t]*[-~–—]+[ \t]*(?=\d{1,2}:\d\d)", r"\1终特至"),  # 「平特23:30-23:50」下一行「00:00大合影后-1:30」
    (r"(?m)^([^\w\n]*(?:演出|上台|排练|表演|出演)时间[ \t]*:[ \t]*)\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*\n?[^\w\n]*(?:延迟|推迟|延后|顺延|调整|更改|改)(?:了?(?:半个?小时|[一1]个?小时|\d{1,3}[ \t]*(?:分钟?|min)))?[至到为]?[^\w\n]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\)?", r"\1\2"),  # 「演出时间:12:45-13:00」下一行「(→延迟半小时13:15-13:30)」
    (r"(?m)^([^\w\n]*)\([1-9]/\d{1,2}\)(?=\S)", lambda m: m[0] if re.search(r"(?i)出席|出演|演出|特典|公演|live|见面会|专场", m.string) else m[1]),  # 「(1/6)“……”」：六份档案里的第一份，不是一月六号
    (rf"(?m)^[^\w\n]*(?:参演|出席|出演)成员[^\w\n]*\n(?:[^\w\n]*\n)*((?:[^\w\n]*?{_MD}(?:[ \t]*[-~–—][ \t]*(?:3[01]|[12]\d|0?[1-9])日?)?[ \t]*:?[ \t]*(?:全员|(?:{_HEART}\ufe0f?[ \t]*)+)[^\w\n]*(?:\n|$))+)", _row_a_day),  # 「参演成员」下面「10.3-6全员」「10.7💗❤️💜」
    (r"(?m)^([^\w\n]*[\U0001F550-\U0001F567⏰⏱⌚][^\w\n]*)(\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d)(?=[^\w\n]*$)", _clock_face),
    (r"(?m)^([^\w\n]*[【\[][^】\]\n\d]{2,12}[】\]])[ \t]*(?=1?\d[./月][0-3]?\d日?[ \t]*(?:出席|出演|参演))", r"\1\n"),  # 「【本周行程】10.17出席成员:🩷💜」
    (rf"(?m)^([^\w\n]*{_MD}日?)[ \t]*([\u4e00-\u9fff]{{2,3}}?)[ \t]*演出(?:[/&+、和与及]?特典会?)?(服装|衣装)[ \t]*:", r"\1 \2\n演出\3:"),  # 「9.11上海演出特典服装:打歌服」
    (r"(?mi)^([^\w\n]*(?:演出|出演|公演))[ \t]*:[ \t]*(?:st|start|op|open)\b[ \t:]*(?=\d{1,2}:\d\d[^\w\n]*$)", r"开演:"),  # 「🎤演出:ST 12:00」：整场几点开始
    (rf"(?m)^[^\w\n]*(?:售卖|贩售|预售|开售|接单|预约|截单)(?:时间|日期|期间)?[ \t]*:?[ \t]*{_MD}[^\n]*$", ""),  # 「售卖时间12.15-12.25」下面「参与成员:」是拍切的人
    (r"(?m)^[^\w\n]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*在[ \t]*([^\s\d:,，。]{0,6}(?:[A-Za-z]\d?|[一二三四五六]楼|场[内外])区?)[ \t]*([平終终前后後])特(?:典会?)?[^\w\n]*$", r"\3特:\1 \2"),  # 「14:50—15:30在E区平特」
    (r"(?m)^([^\w\n]*)前物[贩販]会?[ \t]*/[ \t]*([^\n\d:/]{2,12}?)[ \t]*:?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\w\n]*$", r"\1前特:\3(\2)"),  # 「前物贩/户外舞台处 16:30-17:00」：在舞台那边卖，不是上台
    (r"(?m)^(?=[^\n]*(?:电切|留切))([^\n]*?)全员(?:出席|参加|参与)", r"\1"),  # 「另外开了电切…全员出席!!」说的是电切
    (rf"(?m)(福利[^\w\n]*){_MD}[ \t]*[-~–—]+[ \t]*{_MD}[^\w\n]*$", r"\1"),  # 「返切福利✨10.1-11.1」：优惠到哪天，不是演出
    (r"(?mi)^(\W*)(?:特邀|特别|神秘|惊喜)?[ \t]*guests?[ \t]*:", r"\1特邀嘉宾:"),  # 「特邀guest:」
    (r"[ \t]*\([^()\n]{0,4}(?:作为|以)(?:飞行|特邀)?(?:嘉宾|成员)(?:的?身份)?(?:出席|参加|参演|前往|加入)[^()\n]*\)", ""),  # 「出席成员:莫莫(将作为飞行嘉宾出席乙团)」：去别的团飞行的是她
    (r"(?m)^[^\w\n]*(?:以下[为是]?)?(?:本团|我团)?成员的?(?:个人)?飞行(?:行程|安排|情报)[^\w\n]*$", ""),  # 「——✈️以下为成员飞行行程✈️——」
    (r"(?m)^([^\w\n]*)本[场次](?:演出|活动)?[为是](平行|[終终]演后)的?特典会?(?=[^\w\n]|$)[^\n]*$", lambda m: f"{m[1]}特典时间:{'平特' if m[2] == '平行' else '终特'}"),  # 「本场演出为平行特典,请注意演出及特典时间」
    (r"(?m)^([^\w\n]*)[A-Za-z][A-Za-z0-9]{2,13}[ \t]*(?=(?:演出|舞台|表演|特典会?)(?:服装|衣装)[ \t]*:)", r"\1"),  # 「JOYFUL特典衣装:黄色主题私服」
    (r"(?m)^([^\w\n]*)[A-Za-z][A-Za-z0-9]{2,13}[ \t]*(?=(?:演出|舞台|表演|特典)[ \t]*[&+/、和及与][ \t]*(?:特典|演出|见面会?)(?:服装|衣装)[ \t]*:)", r"\1"),  # 「JOYFUL演出+特典衣装:」前面是自己的团名
    (rf"(?m)^([^\w\n]*{_MD}日?[ \t]*)(?:{'|'.join(CITIES)})[ \t]*(?=(?:出席|出演|参演|出勤)(?:成员|人员)[ \t]*:)", r"\1\n"),  # 「7.31上海出席成员:🩷💜」
    (r"(?mi)^([^\w\n]*)(?!live|off|cos|new)[A-Za-z][A-Za-z0-9]{2,13}[ \t]*(服装|衣装)[ \t]*:(?=[ \t]*\S)", r"\1演出\2:"),  # 「ALPHA衣装:白色花嫁」前面是自己的团名
    (rf"(?m)^([^\w\n]*(?:线上)?(?:[电留团]切)(?:预约|通话)?(?:时间|日期)[ \t]*:[ \t]*)(?:20\d\d[年.])?{_MD}日?[ \t]*(?:\([^()\n]{{1,4}}\))?[ \t]*(?=\d{{1,2}}:\d\d)", lambda m: m[1] if len(_DAY.findall(m.string)) > 1 else m[0]),  # 「电切时间:7月25日(周六)16:00-17:00」：演完第二天打电话，不是演出那天
    (r"(?m)(?<=\S)([ \t]*(?:本场|[当今][日天]|今晚)?[ \t]*(?:缺席|请假|不出席|无法出席))[,，][ \t]*(?=[^,，\n]*特)", r"\1\n"),  # 「@莫莫 本场缺席,@琉璃 仅参与前1h特典」：两个人两件事
    (r"(?m)^([^\w\n]*)(?:特典|见面)会?时间[ \t]*:[ \t]*(?:舞台|演出|公演)[ \t]*[+＋&和及][^\n\d:]{2,10}(?:结束)?之?后[^\w\n]*$", r"\1特典时间:终特"),  # 「见面会时间:舞台+某某拍摄结束后」
    (r"(?m)^([^\w\n]*[平終终前后後]特(?:典会?)?(?:时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\(全员(?:[ \t]*[/、,，][ \t]*([^()\n]+))?\)", lambda m: f"{m[1]}{f'({m[2]})' if m[2] else ''}" + ("" if re.search(r"(?:出席|出演|参演|参与|参加|出勤)(?:成员|人员|名单)", m.string) else "\n出席成员:全员")),  # 「后特典时间 20:00-21:30(全员/平行A)」
    (rf"(?m)^[^\w\n]*((?:{_HEART}\ufe0f?[ \t]*)?)(?:本场[无没]有?团切[ \t]*[,，]?[ \t]*)?(?:成员)?(?P<n>(?!今[日天]|本[场次]|当[日天]|全[员員])[^\W\d_][\w·]{{0,9}}?)(?P<on>(?:今[日天晚]|本[场次]|当[日天])?)(?:[仅只](?:上台|演出|参演|参[与加]演出(?:环节)?|登台)|(?:演出|下台)后(?:即|先)[走离][开场]?|(?=不特典|不参[与加]个人特典))[ \t]*[,，、]?[ \t]*(?:不(?:参[与加])?(?:个人)?特典(?:会|环节)?)?[^\w\n]*$", r"\1\g<n>\g<on>不参与特典"),  # 「本场无团切 莫莫不参与个人特典🩵」「莫莫今日只上台不特典」
    (rf"((?:{_HEART}\ufe0f?[ \t]*)?)(?P<n>[^\W\d_][\w·]{{0,9}})[ \t]*[仅只](?:参演|演出|上台|参加演出)[,，]?[ \t]*(?=不参[与加][^\s,，。]{{0,4}}特典)", r"\1\g<n>"),  # 「莫莫仅参演不参加特典环节」
    (rf"(?m)^([^\w\n]*(?:参演|出席|出演)(?:成员)?)[ \t]*:[ \t]*((?:{_MD}日?[ \t]*(?:团休[ \t]*)?(?:{_HEART}\ufe0f?[ \t]*){{2,}}(?:{_ICON}[ \t]*)*(?:参[加与演][^\W\d][^\n\d]{{0,12}}?(?:(?i:sp)|生诞|专场)[^\w\n]*)?){{2,}})$", _row_by_day),  # 「参演:12.19🩷💜12.20团休💚💙参加某某sp」：几天写在一行里
    (rf"(?m)^([^\n]*?{_MD}日?)[ \t]*(?:演出)?(?:服装|衣装)预告[^\w\n]*\n[^\w\n]*([^\s:]{{1,10}}(?:主题|风|系|服|装))[^\w\n]*$", r"\1\n演出服装:\2"),  # 「12.20衣装预告」下一行「毛衣主题」
    (r"(?m)^([^\w\n]*)(?:服装|衣装)[ \t]*(?:演出?[ \t]*[/&+、和与][ \t]*特典?|特典?[ \t]*[/&+、和与][ \t]*演出?)[ \t]*:", r"\1演出服装:"),  # 「衣装演/特:圣诞衣装」
    (r"(?m)(?<=\S)([ \t]*(?:的?(?:见面|特典)会?)(?:时间)?)(?:将?[于在])?(?:[仅只]?[到至])[ \t]*(\d{1,2}:\d\d)[ \t]*(?:提前)?结束", r"特典至\2"),  # 「@莫莫 见面会时间至16:00结束」
    (r"(?m)^([^\w\n]*(?:日時|日时|日期|日程)[ \t]*:[^\n:]*\d)[ \t]*\n[^\w\n]*(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*$", lambda m: f"{m[1]}\n演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0]),  # 「日時:2026.12.16」下一行「20:30-21:00」
    (r"(?m)^([^\w\n]*)(?:(?:今[日天晚]|我们|大家)[ \t]*)*(?:将会?|会)?在?[ \t]*(\d{1,2}:\d\d)[ \t]*(?:正式)?开始(特典会?|[平終终前后後]特(?:典会?)?)(?=[^\w\n]|[哦喔噢啦哟呀咯欧]|$)[哦喔噢啦哟呀咯欧]*[^\w\n]*([^\n\d]*)$", _begins_at),  # 「我们将在2:40开始特典哦」
    (r"(?m)(?:^|(?<=[\n:,，;；]))[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*[是为](?![^\n,，。;；]*(?:特典|见面|演出|舞台))[^\n,，。;；]{1,16}环节[ \t]*[,，;；]?", "\n"),  # 「17:00-19:00是特典环节,19:00-20:30是吃饭环节,20:00-21:30是特典环节」
    (r"[ \t]*[,，;；]?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*[是为](?:特典|见面)会?环节[ \t]*[,，;；~～]?", r"\n特典时间:\1\n"),
    (r"(?m)^([^\w\n]*(?:特典|见面)[^\n|]*?(?:平行|[平前])特(?:典会?)?[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*[|｜][ \t]*(?:[終终]演后?特典会?|[終终后後]特)[^\w\n]*$", r"\1/终特"),  # 「特典时间:平行特典18:00-19:00|终演后特典」
    (rf"(?mi)^([^\n]*(?<![a-z])off[ \t]*会[^\n:]*\n[^\w\n]*)(?:活动)?时间[ \t]*:[ \t]*\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*\d{{1,2}}:\d\d[ \t]*((?:{_HEART}\ufe0f?[ \t]*){{2,}})$", r"\1出席成员:\2"),  # 「12.26 某某OFF会 in 某地」下一行「时间:20:00-21:30💜❤️」：不是上台
    (r"([平終终前后後](?:行|演后?)?特(?:典会?)?)(?:正式|现在|已经?)*开[始启][了啦咯]?[^\w\n]*\n[^\w\n]*(?:特典)?时间[ \t]*:[ \t]*(?=\d{1,2}:\d\d)", r"\1:"),  # 「甲团平行特典开始啦!」下一行「时间:13:00-14:00」
    (r"(?m)(特典(?:会|时间)*[^\w\n]*:[^\w\n]*(?:\n[^\w\n]*)?)(\d{1,2}:\d\d)(?:左右)?[ \t]*(?:演出|公演|活动|全部演出)(?:全部)?结束之?后[^\w\n]*$", r"\1终特\2"),  # 「特典时间:」下一行「18:20演出结束后」
    (r"[ \t]*[+＋➕][ \t]*从[^\s+＋➕]{2,14}?借来的(?=[^\s+＋➕@])", "\n飞行嘉宾:@"),  # 「29出席❤️+莫莫+从某某团借来的琉璃」
    (r"(?m)^(?![\s\S]*(?:服装|衣装)[ \t]*:)([^\w\n]*[平終终前后後]特(?:典会?)?(?:时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d[^\n()]*)\([ \t]*([^\s()\d:]{2,12}?)(?:服装|衣装)[ \t]*\)[^\w\n]*$", r"\1\n特典服装:\2"),  # 「后特:20:30(某某服装)」，别处没写穿什么
    (rf"(?m)^([^\w\n]*(?:演出)?(?:服装|衣装)[ \t]*:)[ \t]*([^()\n]{{2,14}})\([ \t]*({_MD})[号號]?[ \t]*\)[^\w\n]*([^\s()\d][^()\n]{{1,13}})\([ \t]*({_MD})[号號]?[ \t]*\)[^\w\n]*$", r"\3\n\1\2\n\5\n\1\4"),  # 「衣装:毛绒主题(12.5号)/公式服1.0(12.6)」：一天一套
    (r"(?m)[ \t]*\([ \t]*([^\W\d_][\w·]{0,11}?)[是为]([平終终前后後]特)(?:典会?)?[ \t]*[,，][ \t]*时间[是为:]*[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\)", r"\n\1\2:\3"),  # 「特典:19:00(莫莫为平特,时间为14:00~16:00)」：那一段只有她
    (r"[仅只]特[ \t]*(半|[一1]|[两2])个?小时[哦喔噢哟呀啦]?", lambda m: f"仅参与特典{dict(zip('半一1两2', (30, 60, 60, 120, 120)))[m[1]]}分钟"),  # 「成员@莫莫 今天只特一小时哦」
    (r"(?:的)?特典(?:会|时间)*[是为](?:特典会?)?开始后?的?[ \t]*(半|[一1]|[两2])个?小时(?:内)?", lambda m: f"仅参与特典{dict(zip('半一1两2', (30, 60, 60, 120, 120)))[m[1]]}分钟"),  # 「成员@莫莫 因身体不适特典时间为开始后一小时」
    (r"[ \t]*[(（]([^()（）\n]{0,24}[仅只])参([与加])本[场次日]([平終终前后後]特)(?:典会?)?[)）]", r"\n\1参\2\3"),  # 「特典时间:平特15:00-16:30/终特(莫莫因个人行程安排只参与本场平特)」
    (r"(?m)^[^\n]*主持人?[^\n]*(?:登场|出场|上场|登台)时间[^\n]*$", ""),  # 「主持人甲&乙登场时间:1400-1405」：不是团体上台
    (r"[于在][ \t]*(\d{1,2}:\d\d)[ \t]*(?:左右)?[ \t]*为大家(?:献上|带来|呈现)[^\n,，。]{0,8}?(?:演出|表演|舞台)", r"\n演出时间:\1\n"),  # 「将与@某某 一同于19:00为大家献上演出」
    (r"(?mi)^([^\n]*(?<![a-z])off[ \t]*会[^\n]*\n)[^\w\n]*(?:活动)?时间[ \t]*:?[ \t]*(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)(?=[^\d\n]*$)", lambda m: m[1] if (_mins(m[3]) - _mins(m[2])) % 1440 >= 90 else m[0]),  # 「12.27 某某 off会 in 某地」下一行「时间 12:40-17:40 包含演出 桌游」：整场从几点到几点
    (r"(特典)(?=[一二三四五六七八1-9][层楼F]特典区)", r"\1在"),  # 「甲团今日终演后特典四层特典区,时间22:00-24:00」
    (r"(?m)^(?=[\s\S]*列车员)([^\w\n]*)进站时间(?=[ \t]*:[ \t]*\d{1,2}:\d\d)", r"\1演出时间"),  # 「※列车员:💛🩵🩷」「※进站时间:12:40」：把演出说成列车进站
    (r"(今[日天晚])[^\n,，。:]{0,10}?(?:演出|表演|公演)(?:全部)?结束后[ \t]*[,，]?[ \t]*(?:将|会|再)*(?:进行|举行|开始|有)[^\n,，。:特平]{0,12}特典(?:会|互动)?", r"\n\1特典时间:终特\n"),  # 「今晚在码头演出结束后,将进行约30分钟特典互动」
    (r"(?m)^([^\w\n]*)[终終]演特典会?(?:时间)?[ \t]*:?[ \t]*(?=\d{1,2}:\d\d)", r"\1终特时间:"),  # 时间表里的「终演特典 19:00 - 19:45」
    (rf"(?m)^([^\w\n]*[^\W\d][^\n:()]{{0,24}}?[ \t]+{_CLOCK})[ \t]*\([^()\n]*(?:首次|披露|新曲)[^()\n]*\)[^\w\n]*$", r"\1"),  # 「甲团 21:00-21:30(新曲首次披露)」
    (r"(?m)^([^\w\n]*)(?:物[贩販]|特典会?)(?:时间)?[ \t]*:[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\(([平终終])特?\)[ \t]*([^\s\d:()][^\n:()]{0,14}?(?:[A-Za-z]区?|桌|馆|场|楼|区))[^\w\n]*$", r"\1\3特时间:\2\n特典地点:\4"),  # 「物贩时间:21:00-22:30(平) 某某场五号馆B桌」
    (r"(?m)^([^\w\n]*(?:演出|庆典|上台|出演|表演)时间[ \t]*:)[ \t]*(?:[一二三上下]部[ \t]*)?(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*((?:\n[ \t]*(?:[一二三上下]部[ \t]*|(?<=[ \t]))\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*$)+)", lambda m: "\n".join(f"{m[1]}{x}" for x in (m[2], *re.findall(r"\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d", m[3])))),  # 「演出时间:一部 18:10-18:25」下一行「 二部 20:00-20:15」
    (rf"[ \t]*[【\[][ \t]*(?!本|今|全|成员|特典|当|开|该|此|均|都)([^\W\d_][\w·]{{0,11}}?)[ \t]*(?:{_HEART}\ufe0f?)?[ \t]*[仅只][ \t]*([平終终前后後]特)(?:典会?)?[】\]]", r"\n\1只参与\2"),  # 「平特时间:14:30-18:00【momo 🩷仅平特】」
    (r"(?m)^([^\w\n]*)本场(?:演出|活动|特典会?)[为是]([平終终前后後])特(?:典会?)?(?:\(([^()\n]{2,20})\))?(?:[ \t]*[,，][^\n\d:]*)?$", lambda m: f"{m[1]}特典时间:{m[2]}特" + (f"\n特典地点:{m[3]}" if m[3] else "")),  # 「本场特典为终特(某某天街1F中庭),请注意演出及特典时间」
    (r"(?m)^([^\w\n]*(?:衣服|当日服装|当日衣装|演出服装|服装|衣装)(?:情报)?[ \t]*:[ \t]*)(?:演[ \t]*[+＋][ \t]*特[ \t]+|(?:舞台|演出)[ \t]*[/\-](?!特典)[ \t]*(?=[^\s\d]))([^\n|]*?)(?:[ \t|]+特典[ \t]*[/\-][^\n]*)?$", r"\1\2"),  # 「衣服情报:演+特 某某风」「舞台/原创1|特典/私服」「当日服装:演出-水手服 特典-私服」
    (r"(?m)^([^\w\n]*[^\n:]{0,8}(?:服装|衣装)[ \t]*:[ \t]*[^\s\d:➕+][^\n:➕+]{1,12})➕(?=[^\s\d:➕+][^\n:➕+]{1,12}$)", r"\1+"),  # 「特典服装:某某主题➕私服」
    (r"(?m)^([^\w\n]*(?:出席|出演|参演)(?:成员|人员|名单)?[ \t]*:[ \t]*)((?:[🟥🟧🟨🟩🟦🟪⬛⬜🟫]\ufe0f?[ \t]*)+)", lambda m: m[1] + "".join(dict(zip("🟥🟧🟨🟩🟦🟪⬛⬜🟫", "❤🧡💛💚💙💜🖤🤍🤎")).get(c, "") for c in m[2])),  # 「出席人员:🟦⬛️⬜️」
    (r"(?m)^(?![\s\S]*(?:出席|出演|参演)(?:成员|人员|名单)[ \t]*:)([^\w\n]*)(?:缺席|请假|缺勤|未出席)(?:成员|人员)?[ \t]*:[ \t]*(?:[无無]|暂无|没有)[^\w\n]*$", r"\1出席成员:全员"),  # 只写「缺席成员:无」
    (r"(?m)^([^\w\n]*)[^\W\d][^\n:@]{0,10}专场(?=(?:出演|出席|参演)成员[ \t]*:)", r"\1"),  # 「二周年专场出演成员:」
    (rf"(?m)^([^\w\n]*{_MD}日?[ \t]*(?:\([^()\n]{{1,6}}\))?)[ \t]+[仅只][ \t]*([^\W\d_][\w·&、]{{0,14}}?)[ \t]*(?:出席|出演|参演)[^\w\n]*$", r"\1\n本场出席成员:\2"),  # 「8月23日(周日) 仅momo出席」
    (r"(?m)^([^\w\n]*(?:📷|📸)[^\w\n]*(?:时间)?[ \t]*:?[ \t]*)([平终終后後前])(?=[A-Z]区[^\w\n]*$)", r"\1\2特 "),  # 「📷时间:终M区」
    (r"([平终終])演?特(?:典会?)?(?:时间)?[ \t]*:[ \t]*(?:时间)?以现场(?:时间)?为准[ \t]*(?=[A-Z]区)", r"\1特 "),  # 「终演特典:以现场为准C区」
    (r"(?m)^[^\w\n]*本场(?:演出|活动)?[ \t]*(?:無|无|没有|🈚)\ufe0f?[ \t]*特典会?[^\w\n]*\n(?=[^\w\n]*转场)", ""),  # 下一行「转场至 …」，那边有特典
    (r"(?m)^([^\w\n]*)特典[ \t]*[|:][ \t]*([^\s\d:,，|][^\n:,，|]{2,12}?)[ \t]*[,，][ \t]*(?:预计|大约|约)?[ \t]*(\d{1,2}:\d\d)(?:左右)?开始[^\w\n]*$", r"\1特典时间:\3-\n特典地点:\2"),  # 「特典| 某某空间五楼,预计16:20开始」
    (r"(?m)^([^\w\n]*)今日特典区[ \t]+(?=[^\s\d:][^\n:]{2,16}$)", r"\1今日\n特典地点:"),  # 「今日特典区 场地二楼C桌」
    (r"(?<=\d)[ \t]*\(并行(?:特典)?\)", "(平行特典)"),
    (r"(?m)^([^\w\n]*(?:出席|出演|参演)成员[ \t]*:[^\n]*?)[ \t]*(?:本次|本场|当天|当日|另)?有飞行(?:嘉宾|成员)[ \t]*:?[ \t]*(?=@)", r"\1\n飞行嘉宾:"),  # 「出席成员:🩷❤️💜本次有飞行嘉宾@琉璃_乙团」
    (r"(?m)^[^\n]*\d:\d\d[^\n]*\((?:整场|全场)(?:演出|活动)时间\)[^\w\n]*$", ""),  # 「LIVE:19:20-20:40(整场演出时间)」
    (r"(\d{1,2})\.(\d)(?=[ \t]*号?馆)", r"\1-\2"),  # 「国家会展中心 8.1号馆」不是八月一日
    (r"(?m)^([^\w\n]*)(?:演出|舞台)[ \t]*[➕+&/][ \t]*(?:留切|电切)[ \t]*(?=(?:服装|衣装))", r"\1演出"),  # 「演出➕留切衣装:原创一」
    (r"(?<![\d.])(?:20)?2[5-9]\.(\d{1,2}\.\d{1,2})[ \t]*([-~–—&])[ \t]*(?=\d{1,2}\.\d{1,2}(?![\d.]))", r"\1\2"),  # 「日程:26.8.15~8.16」
    (r"(?m)((?:特典|物[贩販])(?:会|时间)*[^\w\n]*:[ \t]*)(\d{1,2}:\d\d)[ \t]*结束之?后[^\w\n]*$", r"\1\2-"),  # 「特典时间:18:00结束后」
    (r"([平終终][^\s\d:|]{0,2}特典会?)[ \t]+([A-Z])[ \t]*\|", r"\1\2 |"),  # 「平行特典会 C|15:30-17:00」
    (r"((?:开票|开售|开奖|抽奖)(?:时间|日期)?[ \t]*:[ \t]*)(?:20\d\d[年./])?\d{1,2}[月./]\d{1,2}[日号號]?[ \t]*(?=\d{1,2}:\d\d)", r"\1"),  # 「开票时间:8月24号19:00」：不是演出那天
    (r"(?m)^[^\n]*合影时间[ \t]*:[ \t]*\d{1,2}:\d\d[^\n]*$", ""),  # 「VIP舞台 & WIDE合影时间:18:00-18:40」
    (r"(?m)^([^\w\n]*特典(?:位置|地点|区域)[ \t]*:[ \t]*)([平终終])([A-Z])区?[^\w\n]*$", r"\1\2特\3区"),  # 「特典位置:平A」
    (r"\([仅只]?([平終终]特)(?:典会?)?[,，][ \t]*位[于在][ \t]*([^()\n]{2,20})\)", r"(\1)\n特典地点:\2"),  # 「特典时间:13:00-15:00(仅平特,位于某某bar)」
    (r"(?m)^([^\w\n]*(?:演出|特典|舞台|/)*(?:服装|衣装)[^\w\n]*:[^\n()]{2,16})\([^()\n]*(?:欢迎|庆祝|恭喜|感谢)[^()\n]*\)[^\w\n]*$", r"\1"),  # 「衣装:紫色主题私服(一起欢迎莫莫回归)」
    (r"(?m)^[^\w\n]*\((?:支援|飞行)(?:成员|嘉宾)[^()\n]*(?:详情|移步)[^()\n]*\)[^\w\n]*$", ""),  # 「🩵(支援成员琉璃电切详情可移步至官博@乙团)」
    (rf"(?m)^([^\w\n]*前(?:物[贩販]|特)[^\n]*\d:\d\d[^\n]*)\n([^\w\n]*{_MD}日?[ \t]*OPEN[^\n]*)$", r"\2\n\1"),  # 「前物贩:18:30-19:10」写在「8月19日 OPEN/START 19:10/19:20」上面
    (r"(?mi)^[^\w\n]*(?:GUESTS?|(?:特邀|飞行)?嘉宾)[ \t]*:[^\w\n]*(?:\n[^\w\n]*@[\w·\-]+[ \t]*$)+(?=(?:[\s\S]*?\n[^\w\n]*[^\W\d][^\n:]{0,20}[ \t]\d{1,2}:\d\d[ \t]*-[ \t]*\d{1,2}:\d\d){3})", ""),  # 「GUEST:」下面几个 @ 后面都排着自己的时段：是来同台的团
    (r"(?m)^([^\w\n]*(?:\d{1,2}[./月]\d{1,2}日?)?)[ \t]*(?:演出|舞台)(?:特典)?(?:服|衣)?装[ \t]*(?:(?:→|->)[ \t]*[\"“「『]?|:[ \t]*[\"“「『])([^\"“”「」『』\n]{2,20})[\"”」』]?([^\W\d_]{0,6})[^\w\n]*$", r"\1\n演出服装:\2\3"),  # 「演出特典装:“红格”打歌服」「11.30演出服装→“睡衣主题私服”」
    (r"(?m)^([^\w\n]*)演出[ \t]*[&+/][ \t]*特典[ \t]*:[ \t]*(?=[^\s\d:][^\n\d:]{0,14}(?:服|装|旗袍|裙|JK|女仆|泳衣|浴衣|T恤)[^\w\n]*$)", r"\1演出服装:"),  # 「演出&特典:新年旗袍!」
    (r"(?m)^([^\w\n]*)[^\W\d_:]{0,4}衣着[ \t]*:[ \t]*(?=\S)", r"\1演出服装:"),  # 「某某衣着:恶魔系」
    (r"(?m)^([^\w\n]*(?:特典(?:会|时间)*|[平终終后後前]特(?:典会?)?)(?:时间)?[ \t]*:?[^\n]*\d:\d\d[^\n]*\n[^\w\n]*)地[点址](?=[ \t]*:[ \t]*[^\n:]{0,16}(?:[A-Z][ \t]*[桌区]?|\d号?桌)[^\w\n]*$)", r"\1特典地点"),  # 「平特:13:50-15:20」下一行「地点:七楼咖啡店D桌」
    (r"([前后後]区)[ \t]*\d{1,3}\.\d(?![\d.])", r"\1"),  # 「后区9.8」是票价
    (r"(?<=\d)[ \t]*\((?:平行|仅平行?特?)\)", "(平行特典)"),  # 「特典时间:13:30-16:00(平行)」
    (r"平行特典(?:会)?[ \t]*\([无無][终終]特\)", "平行特典"),
    (r"(?m)^[^\n]*物[贩販][^\n]*\d:\d\d[^\n]*\([仅只](?:售卖|出售|贩售|领取)[^()\n]*(?:周边|领取)[^()\n]*\)[^\w\n]*$", ""),  # 「前物贩15:00-15:30(仅售卖生日周边&领取生日T恤)」
    (r"(?m)^[^\w\n]*👤[^\w\n]*\n(?=[^\w\n]*@)", "出席成员:\n"),  # 「👤」下面一行一个账号
    (r"(?m)(^[^\w\n]*(?:出席|出演|参演)成员[ \t]*:[^\w\n]*(?:\n[^\w\n]*@[^\n]*)+)\n+[^\w\n]*(?:研修生|练习生|见习生|候补生)[ \t]*:[^\w\n]*(?=\n[^\w\n]*@)", r"\1"),  # 名单下面空一行「研修生:」，再是几个账号：也来
    (r"(?ms)^[^\w\n]*(?:已完成|已结束|过往行程|往期行程|历史行程)(?:行程|场次)?[^\w\n]*$.*\Z", ""),  # 行程博下半截「已完成:」
    (r"(?s)\A(?=.*(?:这是|今晚|本次)[^\n]{0,4}直播预告)(?!.*(?:特典|物贩|入场|Livehouse|livehouse)).*\Z", ""),  # 「这是一条直播预告」
    (r"(?ms)^[^\w\n]*(?:本周|下周|本期|近期)?(?:成员|个人)飞行(?:行程|预告|情报|安排)?[^\w\n]*\n.*?(?=^[^\w\n]*(?:本周|下周|本期|近期)|\Z)", ""),  # 「✧本周成员飞行✧」下面是她一个人去的
    (r"(?m)^([^\w\n]*)整场演出[ \t]*\d{1,2}:\d\d[ \t]*(?:开场|开始|开演)", r"\1"),
    (r"(?m)^(?P<a>[^\w\n]*(?:·[ \t]*)?<[^<>\n]{1,20}>)[ \t]*整场演出[ \t]*\d{1,2}:\d\d[ \t]*(?:开场|开始|开演)", r"\g<a>"),  # 「·<某某om>整场演出16:00开场」：不是她们几点上台
    (r"(?<!\d)(?:20\d\d年)?\d{1,2}月\d{1,2}日[ \t]*(?=\d{1,2}:\d\d[ \t]*(?:在)?(?:秀动|大麦|猫眼|票务|开票|开售))", ""),  # 「门票购买方式·4月25日20:00秀动APP」
    (r"(?m)^([^\w\n]*)(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*[终終]演[后後](?:特典会?|物[贩販])[^\w\n]*(?:\(\d+[ \t]*min\))?[^\w\n]*$", r"\1终特时间:\2"),  # 时间表最后一行「21:25-22:30 終演後特典会(65min)」
    (r"(?m)^([^\w\n]*(?:出席|出演|参演|演出)(?:成员|人员)[ \t]*:[ \t]*[^\s:@][^\n:@]*)\n[ \t]*([^\W\d_]{2,6})[ \t]*\((兼任|支援)[^()\n]*不(?:参[与加]|出席)[^()\n]*特典[^()\n]*\)[ \t]*$", r"\1 \2\n\2不参加特典"),  # 名单第二行「梨子(兼任 …,不参与本团特典)」
    (r"(?m)^[^\w\n]*成员[ \t]*@([\w·\-]+)[^\n]{0,20}(?:无法|不能|没法|不)(?:参[与加]|出席)特典会?[^\w\n]*$", r"\1不参加特典"),  # 「成员@某某 由于期末原因无法出席特典会。」
    (r"(下午|晚上|傍晚)([一二两三四五六七八九十])点(半)?(?=[^\n]{0,6}(?:开|准时|特典|物贩|上台))", lambda m: f"{'一二三四五六七八九十'.index(m[2].replace('两', '二')) + 13}:{'30' if m[3] else '00'}"),  # 「特典会会在下午一点准时开启」
    (r"(?m)^([^\w\n]*)(?:初次|首次)?特典会+在(\d{1,2}:\d\d)准?时?开[启始][^\n\d]*$", r"\1特典时间:\2-"),
    (r"(?m)^(特典会开始[^\n]{0,4}\n[^\w\n]*)今天在([^\s,，\n:]{2,16}?)[噢哦喔啦呀~]*[ \t]*🔚[ \t]*(\d{1,2}:\d\d)[^\n]*$", r"\1特典地点:\2\n特典时间:至\3"),  # 当场发的「特典会开始啦~ 今天在五楼噢 🔚16:20」
    (rf"(?m)(?:^[^\w\n]*{_MD}[^\W\d_]{{0,4}}(?:(?:{_HEART}|✈)\ufe0f?[ \t]*)*[^\w\n]*$\n?){{4,}}", lambda m: re.sub(rf"(?m)^([^\w\n]*{_MD}[^\W\d_]{{0,4}}?)[ \t]*((?:{_HEART}\ufe0f?[ \t]*){{2,}})[^\w\n]*$", r"\1\n本场出席成员:\2", m[0])),  # 行程博里一行一天「12.12💙💚🩷」「1.10待定」
    (r"(?m)(?:^[^\w\n]*(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])(?:[ \t]*[^\w\n]*(?=\n)|[ \t]*[^\d\s:][^\n]*)\n){5,}", _four_digits),  # 行程博里一行一天「1114 💜💛✈️ y2k私服」「1231 华丽王子系」
    (r"(?:20\d\d年)?\d{1,2}月\d{1,2}日[ \t]*\d{1,2}:\d\d[ \t]*(?:停止|截止)(?:预约|预[定订]|下单|接单|购买)", ""),  # 「12月26日20:00停止预约」
    (r"(?m)^[^\w\n]*(?:[一二]部特典)?\(?([前后後平終终]特)(?:典会?)?\)?的?(?:服装|衣装)[为是:][ \t]*([^\n:]{2,16}?)[^\w\n]*\n[^\w\n]*(\d{1,2}):(\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}):(\d\d)[^\w\n]*$", _dressed_part),  # 「一部特典(前特)服装为某某女仆装」下一行「12:00-2:00」
    (r"(?m)^([^\w\n]*)(?:物[贩販]|特典)(?:会)?时间[ \t]*:[ \t]*[^\n:\d]{0,14}[后後]的?([平終终]特)[^\w\n]*$", r"\1特典时间:\2"),  # 「物贩时间:演出结束半小时后平特」
    (r"(?m)^([^\w\n]*🎵[^\n]*\n[^\w\n]*)🎀[ \t]*([^\n:]{2,20}?)[^\w\n]*$", r"\1衣装:\2"),  # 「🎵 某某歌」下面「🎀 红格制服」
    (r"(?m)(^[^\n]*特典会?(?:现在|正式|已经?)?开始[^\n]*\n(?:[^\n]*\n)??)([^\W\d_]{2,6}?)不在[哦噢喔啦了呢~!]*(?=[ \t\n]|\Z)", r"\1\2不参加特典"),  # 「特典会开始啦~」下面「莫莫不在哦」
    (r"(?m)^([^\n]*)(?<![\u4e00-\u9fff]有)([平終终前后後]特)(?:典会?)?[哦噢喔啦呀~!]+[^\w\n]*\n[^\w\n]*时间(?=[ \t]*:[ \t]*\d)", r"\1\n\2时间"),  # 「某某sp结束后还有后特哦!」下一行「时间:16:00-17:00」
    (r"(?m)^([^\n]*有)([平終终前后後]特)(?:典会?)?[哦噢喔啦呀~!]+[^\w\n]*\n[^\w\n]*时间(?=[ \t]*:[ \t]*\d)", r"\1\n\2时间"),
    (r"(?m)^([^\w\n]*)地[点址]([ \t]*:[ \t]*[^\n:]*[A-Z]\d?桌)[^\w\n]*\n([^\w\n]*)时间(?=[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*$)", r"\1特典地点\2\n\3特典时间"),  # 「地点:某某中心b3 A桌」下一行「时间: 17:25-18:45」
    (r"(?m)^[^\w\n]*本[场次日](?:活动|演出)?(?:暂)?(?:不设置?|没有|无|取消)(?:签售|特典|物[贩販])环节[^\n]*$", "无特典"),  # 「*本场活动不设置签售环节」
    (r"(?m)^([^\w\n]*)签售会?(?=时间[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", r"\1特典"),  # 「签售时间:18:30-20:00」
    (r"(?<![\u4e00-\u9fff\d])(十[一二]?|[一二三四五六七八九])月(二十[一二三四五六七八九]?|三十一?|十[一二三四五六七八九]?|[一二三四五六七八九])[日号]日?", _han_day),  # 「十二月十九日」
    (rf"(?m)^([^\w\n]*{_MD}日?[^\n📖]*?)[ \t]*📖[ \t]*([^\n:📖]{{2,16}}?)[ \t]*(?:网页链接)?[ \t]*$", r"\1\n演出服装:\2"),  # 「⏳12.24 某某剧场 📖红绿系主题」
    (r"“(?![^“”]*(?:特典|演出|出席))[^“”\d]*今[晚日天][^“”\d]*”", ""),  # 「“但今晚,或许我们可以一起互道晚安。”」：一句诗
    (rf"(?m)^([^\w\n]*(?:本[次场])?(?:出场|出席|参演|出演)(?:成员)?[ \t]*:[ \t]*(?:{_HEART}\ufe0f?[ \t]*)+)\n[ \t]*({_HEART}\ufe0f?[ \t]*@[\w·\-]+)[ \t]*$", r"\1\2"),  # 「本次出场:🩵」下一行「🧡@某某」
    (r"\A([^\n]*[本下]周[^\n]{0,6}(?:安排|行程|情报|预告|活动)[^\w\n]*\n\s*)((?:[^\w\n]*@(?![^\n]*\([\d.,、/]+\))[^\n]+\n){2,})(?![^\w\n]*@)(?=\s*\S)(?![\s\S]*(?:出席|出演|参演|参与|出勤)(?:成员|人员|名单)?[ \t]*:)", r"\1出席成员:\n\2"),  # 「本周课程安排」下面先列了一遍账号
    (rf"(?m)^([^\w\n]*{_MD}日?[^\d\n:@]{{0,14}}?(?:{_HEART}\ufe0f?[ \t]*){{4,}})[🐀-🐿🦀-🦿]\ufe0f?[ \t]*$", r"\1"),  # 「12.26 🩷🧡🤍🩵💛🐹」：最后一位没有颜色
    (r"(?m)^([^\w\n]*)LIVE[ \t]*\n[ \t]*(?=\d{1,2}:\d\d[ \t]*[-~–—])", r"\1演出时间:"),  # 「LIVE」「MEET」「UNIFORM」三个小标题，内容写在下一行
    (r"(?m)^([^\w\n]*)MEET[ \t]*\n[ \t]*(?=\d{1,2}:\d\d[ \t]*[-~–—])", r"\1特典时间:"),
    (r"(?m)^([^\w\n]*)UNIFORM[ \t]*\n[ \t]*(?=\S)", r"\1演出服装:"),
    (r"(?m)^(1[0-2]|0?[1-9])\.([0-3]?\d)(202[5-9])(?=[^\d\s.])", r"\1.\2 \3"),  # 「11.12027某某生诞祭」：11 月 1 日，后面是演出名
    (r"(?m)^[^\w\n]*[贩販]售日期[^\n]*至[^\n]*$", ""),  # 「贩售日期2026年11月10日20:00至2026年11月12日00:00」
    (r"(?m)^[^\w\n]*(?:最终)?解释权[归歸][^\n]*所有[^\n]*$(?:\n[ \t]*#[^#\n]{1,20}#[ \t]*$)?", ""),
    (rf"(?m)^[^\w\n]*平特时间[^\n]*\n(?=[^\w\n]*平特成员[ \t]*:[ \t]*{_HEART}\ufe0f?(?![ \t]*{_HEART}))", ""),  # 「平特成员:💜」：只有她一位的平特
    (r"(?m)^([^\w\n]*(?:演出|特典))皮肤(?=[ \t]*:)", r"\1服装"),
    (rf"(?m)^([^\w\n]*(?:演出|特典)?(?:服装|衣装))[ \t]+(?={_ICON}[ \t]*$)", r"\1:"),  # 「服装 🎃」
    (r"(?m)^([^\w\n]*飞行(?:成员|嘉宾)[ \t]*:[ \t]*[^\s@:][^\n@:]{0,14}?)[ \t]*\n[ \t]*(?=@[\w·\-]+[ \t]*\n[^\w\n@]*[^\s@:]{2,8}[ \t]*:)", r"\1、"),  # 「飞行成员:莫莫」下一行「@琉璃_乙团」
    (r"(?m)^([^\w\n]*飞行(?:成员|嘉宾)[ \t]*:[ \t]*@[\w·\-]+)[ \t]*\n[^\w\n]*飞行(?:成员|嘉宾)不(?:跟随|参加|参与)[^\n]{0,24}特典[^\w\n]*$", r"\1(不参与特典)"),
    (r"(?m)^[^\w\n]*[^\n:]{0,8}物[贩販][ \t]*/[ \t]*兑换时间[ \t]*:[^\n]*$", ""),
    (r"(?m)(特典时间[ \t]*:[ \t]*\d{1,2}:\d\d)开始[ \t]*[,，][ \t]*前[^\n]{1,6}为?团切[^\n]*$", r"\1"),  # 「特典时间:18:30开始,前半小时为团切时间」
    (r"(?m)^[^\w\n]*([^\W\d_]{2,6}?)因[^\n:,，。]{2,12}[,，]?[ \t]*将?不参[与加](?:现场|本[场次]|当[日天])?的?特典会?[^\w\n]*$", r"\1不参与特典"),  # 「*莫莫因航班时间冲突,将不参与现场特典」
    (r"(?m)^[^\w\n]*上架时间[ \t]*:?[ \t]*\d[^\n]*$", ""),  # 「上架时间12月16日 20:00」：卖东西的时间
    (r"(?m)^[^\w\n]*(?:飞行|特邀)?嘉宾[ \t]*:?[ \t]*(?:解禁中|待解禁|待公[布开])[^\w\n]*$", ""),
    (rf"(?m)^([^\w\n]*{_MD})[ \t]*\([仅僅只][ \t]*([^()\n\d]{{2,14}}?)[ \t]*(?:出演|出席|参演|參演)[^()\n]*\)[^\w\n]*$", r"\1\n出席成员:\2"),  # 「8.30(僅 Momo 出演)」
    (rf"(?m)^([^\w\n]*{_MD})[ \t]*\(全[员員体體](?:出演|出席|参演|參演)[^()\n]*\)[^\w\n]*$", r"\1\n出席成员:全员"),  # 「9.6(全體出演,本體制最終場)」
    (r"(?m)^([^\w\n]*(?:特典|物[贩販])时间[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\(([^()\n:]{1,10}舞台)\)[^\w\n]*$", r"\1\n特典地点:\2"),  # 「特典时间:21:00~22:30(2号馆舞台)」
    (rf"(?m)^[^\w\n]*({_HEART}\ufe0f?[ \t]*[^\s,，。:]{{1,12}}?)因(?:为|其他|个人|自身)?[^\n,，。]{{0,8}}不(?:参与|参加)(?:本[次场]|当[日天])?的?特典[^\w\n]*$", r"\1不参与特典"),  # 「❗💙莫莫因其他行程不参与本次特典❗」
    (r"(?m)^([^\w\n]*[^\n:]{0,8}(?:服装|衣装)[^\n:]{0,4}:[^\n(]+)\([^()\n]*下[周次][^()\n]*\)", r"\1"),  # 「演出衣装:某某JK(🏥下周穿哦~)」
    (r"(?m)^((?:\d{1,2}[./]\d{1,2}[ \t]*[、,，][ \t]*)*\d{1,2}[./]\d{1,2})及后续(?:活动|演出)的?成员变[动更]为[ \t]*", r"\1 出席成员:"),
    (r"(?m)^[^\n『』:]*演出[^\n『』:]{0,10}是『([^』\n]{2,16})』主题[^\w\n]*$", _hue_theme),  # 「🌟本场演出及特典会,将是『某某打歌服』主题」
    (r"(?s)\A.*\Z", _ones_day),
    (rf"(?m)^[^\w\n]*成员([^\s,，。:]{{1,8}}?)(?:{_HEART}\ufe0f?)?因[^\n,，]{{0,10}}[,，]特典时间为[ \t]*(\d{{1,2}}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{{1,2}}:\d\d)[^\n]*$", _her_own_span),
    (r"(?m)^([^\w\n]*特典时间[ \t]*:[ \t]*)前特\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*\n[^\w\n]*\([^()\n]*前特仅[^()\n]{2,20}(?:参与|参加)\)[ \t]*$", r"\1"),  # 「前特12:00-12:30」下一行「(因行程原因前特仅某某参与)」
    (r"(?m)^([^\w\n]*飞行(?:成员|嘉宾)[ \t:]*[^\n()]{1,12})\(特典\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d\)", r"\1"),  # 「飞行嘉宾 某某(特典19:30-20:30)」
    (r"(?is)\A(?=.*女仆营业)(?!.*(?:演出|舞台|登台|出演|特典)).*\Z", ""),  # 女仆咖啡的营业时段
    (r"(?m)^[^\w\n]*(?:20)?2\d(?:0[1-9]|1[0-2])\d\d/\d\d[ \t]*活动[^\w\n]*$", ""),  # 「261121/22活动」下面先写谁来，再一天一段
    (r"(?m)^([^\w\n]*演出)[ \t]*\|[ \t]*(?i:start)[ \t]*(?=\d)", r"开演 "),
    (r"(?m)^([^\w\n]*(?:见面|演出|登台)时间[ \t]*:[ \t]*)\([A-Za-z]{3,20}\)[ \t]*(?=\d)", r"\1"),  # 「见面时间:(alpha) 16:00-16:15」
    (rf"(?m)\A([^\n]*特典[^\n]*)\n([^\w\n]*)时间([ \t]*:[ \t]*{_CLOCK}[ \t]*[-~–—]+[ \t]*{_CLOCK})[^\w\n]*\n([^\w\n]*)地点(?=[ \t]*:)", r"\1\n\2特典时间\3\n\4特典地点"),  # 「今日特典开始了呀」「时间:14:30~16:30」「地点:某某空间进门第一间」
    (r"(?s)(「[^」\n]*活动预告」.*?)\n[^\w\n]*「[^」\n]*电切预告」.*\Z", r"\1"),  # 上面是当天的活动，下面是哪几天可以下单电切
    (r"(?s)\A(?=.*(?:演出|出演|参演)(?:阵容|团体))(?=.*排名不分先后).*\Z", lambda m: re.sub(r"(?m)^([^\w\n]*入场[ \t]*:?[ \t]*\d{1,2}:\d\d)[ \t]*[/|]?[ \t]*开演[ \t]*:?[ \t]*\d{1,2}:\d\d", r"\1", m[0])),  # 一场拼盘几点开演，不是这一家几点上台
    (rf"(?m)^([^\w\n]*(?:演出|特典)?(?:服装|衣装)(?:主题)?[ \t]*:?[ \t]*\n(?:[ \t]*\n)?)[^\w\n]*({_MD}日?)[ \t]*[&/、和+][ \t]*({_MD}日?)[ \t]+([^\n:]{{2,20}})$", r"\1\2 \4\n\3 \4"),  # 「服装主题:」下一行「9月25日&9月26日 某某风主题」
    (r"(?m)^([^\w\n]*)场次[ \t]*:[ \t]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]+(?=[^\W\d])", r"\1日期:\2.\3\n场次:"),  # 「◆场次:0926 某某Vol.19 in 某某live」
    (r"(?m)^([^\w\n]*)平[ \t]*(?=\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)([^\n]*)\n([^\w\n]*)终[ \t]*(\d{1,2}:\d\d)[^\w\n]*(?=\(|\n|\Z)", r"\1平特\2\n\3终特\4-"),  # 「✨ 平19:00-20:00」下一行「终 21:10————(需前特请 DM)」
    (r"(?m)^[^\w\n]*(?:[评转关赞砖🧱🍎🫙][ \t]*[+➕][ \t]*){1,3}[评转关赞砖🧱🍎🫙][ \t]*(?:\n[^\w\n]*抽[^\n]{1,16})?$", ""),  # 「🧱+评+关」「抽两人送门票」
    (r"(?m)^([ \t]*[—–\-─━]{3,}[ \t]*\n)[^\w\n]*[^\s:@]{1,10}(?:生日|生[诞誕])[ \t]*(?i:sp)[^\w\n]*$", r"\1"),  # 嘉宾下面隔了一条线，「某某生日sp」是环节
    (r"(?m)^[^\n]*[,，](?:今[日天]|本[场次])?([^\W\d_]{1,8}?)(?:的)?特典会?[^\n。:]{0,10}[,，]?至(\d{1,2}:\d\d)(?:提前)?结束[^\n]*$", r"\1特典至\2"),  # 「因…原因,今日莫莫特典会将尽早开始,至12:50结束」
    (r"(?m)^([^\n]*(?:出席|出演|参演)(?:成员)?[^\n()]*)\((?:特典会?)[ \t]*([^\s()]{1,10}?)(?:不出席|不参[加与]|缺席)\)", r"\1\n\2不参加特典"),  # 「出席成员 莫莫 琉璃(特典会 琉璃不出席)」
    (r"(?m)^([^\n,，:]{2,24}?[仅只](?:参[与加])?[平終终前后後]特[,，][ \t]*约?\d{1,2}:\d\d(?:左右)?开始)[,，][^\n]*券[^\n]*$", r"\1"),  # 「莫莫仅终特,约20:50开始,服装为生日服,生日限定券参与买十送一」
    (r"(?m)\((?:成员)?因?([^\s()因]{1,10}?)(?:因[^()\n,，]{2,10})?(?:行程|个人|身体)[^()\n,，]{0,6}原因不参[加与]终特[,，](\d{1,2}:\d\d)开始平特\)", r"\n\1仅参加平特"),  # 「终特15:30-17:30(因莫莫行程原因不参加终特,13:45开始平特)」
    (r"(?m)\((?:成员)([^\s()因]{1,10}?)因[^()\n]{2,24}平特[,，]?(?:时间为?)?[ \t]*:?[ \t]*\d{1,2}:\d\d[^()\n]*\)", r"\n\1仅参加平特"),  # 「(成员莫莫因行程问题将在演出结束后场内平特,时间为15:30-16:30)」
    (r"17:01(?=[ \t]*open[ \t]*space)", "1701"),  # 场馆的名字
    (r"特典会?拍切开始时间[ \t]*:[ \t]*(\d{1,2}:\d\d)", r"特典时间:\1-"),
    (r"(?m)^[^\w\n]*开演[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]+(?=特典[ \t]*:)", ""),  # 「开演:14:00 特典:16:00」：整场几点开演
    (r"(?m)^([^\w\n]*)重磅(?:飞行)?嘉宾(?=[ \t]*:)", r"\1飞行嘉宾"),
    (r"(?m)^([^\w\n]*出席成员[ \t]*:[ \t]*)([^\s,，:@]{1,16}?)因[^\s,，]{1,10}原因(?:缺席|请假|无法出席)[^\S\n]*[,，]?[^\S\n]*(✈\ufe0f?[ \t]*(?=@))?", lambda m: f"{m[1]}全员\n{m[2]}缺席" + ("\n飞行嘉宾:" if m[3] else "")),  # 「出席成员:莫莫因学业原因缺席,✈️@某某_乙团」
    (rf"(?m)^([^\w\n]*(?:20\d\d年)?{_MD}日?(?:\([^()\n]*\))?[ \t]*[\u4e00-\u9fff]{{0,3}})[ \t]+仅([^\s仅]{{1,8}}?)参[加与][^\n]{{1,14}}(?:生日|生[诞誕]|毕业)[ \t]*(?i:sp)[ \t]*([有无無])特典[^\w\n]*$", lambda m: f"{m[1]}\n出席成员:{m[2]}" + ("\n无特典" if m[3] != "有" else "")),  # 「2026年9月26日(六)某地 仅莫莫参加琉璃生日SP 无特典」
    (r"(?m)^[^\w\n]*全场(?:演出)?结束后[ \t]*[终終]特[^\w\n]*$", "终特:全场演出结束后"),
    (r"(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)(\(\d{1,2}:\d\d截[^()\n]*\))[ \t]*([平终終]特)[ \t]*([A-Z]\d?)?(?=[ \t]*$|[ \t]*\n)", lambda m: f"{m[3]}{m[1]}{m[2]}" + (f"\n特典地点:{m[4]}" if m[4] else "")),  # 「特典时间:15:00-17:00(16:30截队列)平特E」
    (r"(?m)^([^\w\n]*出席成员[ \t]*:[^\n()]*)\(([^()\n]{1,8}?因[^()\n]{0,6}(?:缺席|请假))[^()\n]*$", r"\1(\2)"),  # 括号只有半边：「(💚因受伤缺席首演」
    (r"(?m)^[^\w\n]*([^\W\d_]{1,8}?)本?[场次日][ \t]*不随[^\s,，。()]{1,16}?特典(?:会)?[^\w\n]*$", r"\1不参加特典"),  # 「(莫莫本场不随甲团特典)」
    (rf"(?m)^[^\w\n]*({_HEART}\ufe0f?)[ \t]*(?:不开特|不特典)[^\n]*$", r"\1不参加特典"),  # 「🤍不开特也不留下合影」
    (rf"(?m)^([^\w\n]*(?:出席|出演|参演)(?:成员|人员)?[ \t]*:[ \t]*(?:{_ICON}[ \t]*)+)\([^()\n@]{{0,3}}飞行(?:嘉宾|成员)[^\w\n@]*(@[\w·\-]+)[ \t]*\)", r"\1\n飞行嘉宾:\2"),  # 「出席成员:🖤🍓🥒(SP飞行嘉宾👿@某某_乙团 )」
    (r"(?mi)^[^\w\n]*(?:guest|(?:特邀|飞行)?嘉宾|参演(?:团体|阵容)?|阵容)[ \t]*(?:\([^()\n]*\))?[ \t]*:[^\w\n]*\n((?:[^\w\n]*@[^\n]+\n?){3,})", lambda m: "" if len(re.findall(r"(?i)[_\-\w]official\b", m[1])) > 1 else m[0]),  # 自家主催的「Guest:」下面一串官号：来同台的团
    (r"(?m)^([^\w\n]*)演奏(时间|地点|成员|日期)(?=[ \t]*:)", r"\1演出\2"),
    (r"(?m)^[^\w\n]*(?:演出|特典)?(?:服装|衣装)[ \t]*:[ \t]*(?:根据|以|详?见)[^\n]{0,12}(?:公布|转发|为准)[^\w\n]*$", ""),  # 「演出服装:根据成员转发公布」
    (r"(?s)\A.*DAY[ \t]*1(?!\d).*\Z", _counted_days),
    (rf"(?m)^([^\w\n]*(?:线上)?电切时间[ \t]*:[ \t]*\d{{1,2}}:\d\d[^\n()]*)\([^()\n]*演出[^()\n]*\)", r"\1"),  # 「电切时间:16:30-17:30(仅莫莫演出前一小时进行电切)」
    (r"[ \t]*[^\w\s]?\ufe0f?[ \t]*出席成员[ \t]+(?=@[\w·\-]+[ \t]+@)", "\n出席成员:"),  # 整条挤在一行：「特典时间:20:30-22:00 💗出席成员 @甲团-莫莫 @甲团-琉璃」
    (rf"(?m)^([^\w\n]*)出席(?!成员|人员|名单|阵容|团体|情况)[\u4e00-\u9fff]{{2}}[^\w\n]*\n[ \t]*(?=(?:{_HEART}\ufe0f?[ \t]*){{2,}}$)", r"\1出席成员:"),  # 「✧ 出席使魔」下一行「🩷💚💛」
    (rf"(?m)^([^\w\n]*)(\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*\d{{1,2}}:\d\d)[ \t]*演出[^\w\n]*$", r"\1演出时间:\2"),  # 当天的一行「16:35-16:55演出🎤」
    (r"(?m)^([^\w\n]*(?:📷|📸|特典)\ufe0f?[ \t]*时间[ \t]*:[ \t]*)([平終终前])(?=[ \t]*\d{1,2}:\d\d)", r"\1\2特"),  # 「📷时间:终16:30-18:00」
    (r"(?m)^([^\w\n]*)(?:📷|📸|特典)\ufe0f?[ \t]*时间[ \t]*:[ \t]*([平終终前])[ \t]+([A-Z]\d?)[^\w\n]*$", r"\1特典时间:\2特\n特典地点:\3"),  # 「📷时间:终 C」
    (r"\((?:仅|只)(?:参[与加])?(?:演出|上台)(?:环节)?\)", "(不参与特典)"),  # 「出席成员:莫莫(仅演出) 琉璃 云羽」
    (r"(?m)^([^\w\n]*)[【\[「]?活动时间[】\]」]?[ \t]*:?[ \t]*\n[^\w\n]*(?=\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*$)", r"\1活动时间:"),  # 「【活动时间】」下一行「14:00-17:40」：整场的
    (r"(?m)^([^\w\n]*[平終终前]特[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*\n[^\w\n]*)地点(?=[ \t]*:)", r"\1特典地点"),  # 「终特:16:30-18:00」下一行「地点:B3特典区域」
    (r"(?m)^([^\w\n]*[平終终前]特)[ \t]*:[ \t]*([^\d\n:🔒]{1,8})\n([^\w\n]*)地点[ \t]*:[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\w\n]*$", r"\1:\4\n\3特典地点:\2"),  # 两栏写反了：「终特:店内」下一行「地点:20:20-21:00」
    (r"(?m)^([^\w\n]*)⏰\ufe0f?[ \t]*:?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\([終终]演[後后]特典会?\)[^\w\n]*$", lambda m: f"{m[1]}演出时间:{m[2]}\n特典时间:终特" if (lambda a, b: _mins(b) - _mins(a) <= 45)(*re.findall(r"\d+:\d+", m[2])) else f"{m[1]}特典时间:{m[2]}终特"),  # 「⏰:15:40-16:00(终演后特典)」：二十分钟的是上台
    (r"(?m)^([^\w\n]*)⏰\ufe0f?[ \t]*:?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\((\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)\)[^\w\n]*$", r"\1演出时间:\2\n特典时间:\3"),  # 「⏰:17:20-17:40 (18:30-20:00)」
    (r"(?m)^([^\w\n]*特典时间[ \t]*:[ \t]*)\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*\((?!场|全员|团)[\u4e00-\u9fff]{2,5}前特\)[^\w\n]*\n[ \t]*(?=\d{1,2}:\d\d)", r"\1"),  # 「特典时间:12:30-12:50 (莫莫前特)」下一行「16:00-18:00(后特)」
    (r"(?m)^[^\w\n]*(\d{1,2}:\d\d)[ \t]*(?:开始)?[ \t]*(特典会?|[平終终前]特)[^\w\n]*$", lambda m: f"{'特典' if m[2][1] == '典' else m[2]}时间:{m[1]}-"),  # 流程最后一行「⏰21:40特典会」「19:30 终特」
    (r"(本[场次]缺席)[ \t]*[、,，][ \t]*(?=@)", r"\1\n"),  # 「⚠️@甲团-莫莫 本场缺席、@-琉璃 本场不参与特典」
    (r"(?m)^([^\w\n]*(?:特典|物[贩販])[^\n]*\d{1,2}:?\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:?\d\d)[ \t]*[|]?[ \t]*((?i:meet[ \t]*)?(?:[里外]|[Bb]\d-)?[A-Z]\d?)[^\w\n]*$", r"\1\n特典地点:\2"),  # 「物贩:17:20-18:50 Meet B」「特典信息:16:49-17:49 里C」「平特 16:55-18:25 |B3-C」
    (r"(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)\((场[内外][^()\n,，]{0,8})[,，][ \t]*([^\s()\n,，]{1,10}?仅参[与加][至到]\d{1,2}:\d\d)\)", lambda m: f"{m[1]}({m[2]})\n({re.sub('参[与加]', '特典', m[3])})"),  # 「特典时间:20:00-21:30(场外走廊B,莫莫仅参加至21:00)」
    (rf"(?m)^[^\w\n]*下单(?:时间|日期)[ \t]*:?[ \t]*{_MD}日?[ \t]*(?:[-~–—至到]+[ \t]*{_MD}日?)?[^\w\n]*$", ""),  # 「下单时间11.1-11.7」
    (r"(?m)^([^\w\n]*)仅?参演[ \t]*(?i:sp)[ \t]*成员[ \t]*(?=:)", r"\1出席成员"),  # 「仅参演SP成员:莫莫 琉璃」
    (r"(?<![\d.])2[67](1[0-2]|0[1-9])(3[01]|[12]\d|0[1-9])(?=[\u4e00-\u9fff])(?![年月日号点])", r"\1.\2 "),  # 「甲团 261212莫莫生日场·限定团切」
    (r"(?m)^([^\w\n]*特典时间)[ \t]*[|:][ \t]*([^|\n\d:]{1,4}[一二三四五六七八九十\d]?楼?[A-Z]?\d?)[ \t]*\|[ \t]*([平終终前]特)[^\w\n]*$", r"\1:\3\n特典地点:\2"),  # 「特典时间|某某五楼A|终特」
    (r"(?m)^([^\w\n]*(?:演出)?)(服装|衣装)特典(?=[ \t]*:)", r"\1特典\2"),  # 「演出服装特典:💙」
    (r"(?m)^([^\w\n]*[【\[「]?特典(?:会|时间)?[】\]」]?)[ \t]*:?[ \t]*不(?:开设|设置?|开)特典会?[^\w\n]*$", "无特典"),  # 「【特典时间】不开设特典」
    (rf"(?m)^([^\w\n]*)((?:演出|上台|出演|表演)时间)[ \t]*:[ \t]*(20\d\d年[ \t]*{_MD}日?(?:[ \t]*\([^()\n]{{1,6}}\))?)[ \t,]*\n?[ \t]*(?=\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*\d{{1,2}}:\d\d)", r"\1\3\n\2:"),  # 「演出时间:2026年12月26日(周六) 17:00-17:30」
    (r"(?<![平終终前后後])(?:[仅只]能?)?(?<![平終终前后後])特到[ \t]*(\d{1,2})(?:[:.](\d\d)|[点时](半)?)", lambda m: f"仅特典到{m[1]}:{m[2] or ('30' if m[3] else '00')}"),  # 「特典时间:18:15-19:45(莫莫仅特到19:15)」
    (r"(不参[加与])(?:终演|演出|公演)(?:结束)?之?后的?特典会?", lambda m: m[1] + ("终特" if re.search(r"[平前]特", m.string) else "特典")),  # 「※ 成员莫莫因工作需要,不参加终演后特典会」
    (r"(?m)^[^\w\n]*(?:生日|生诞)(?:会|环节|舞台)?时间[ \t]*:?[ \t]*\d{1,2}:\d\d[^\n]*$", ""),  # 「演出时间:16:00~16:20」下一行「生日时间:17:20~17:50」：是她一个人的环节
    (r"((?:演出|上台|出演|表演)时间[ \t]*:[^\n\d]{0,4}\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\((?![^()\n]*特)[^()\n]*\d{1,2}:\d\d[ \t]*开始[^()\n]*\)", r"\1"),  # 「演出时间:15:20-15:40(地偶表演环节13:40开始,以现场为准)」
    (r"(?m)^([^\w\n]*(?:(?:特典会?(?:时间)?[^\w\n]{0,4})?[平前后]特(?:典会?)?|特典会?)(?:时间)?[^\w\n]{0,4})(?:约?于?(?![^\s\d]*[平前后终]特)[^\s\d]{0,12}?)?(?:下台|下场|演出|表演|本番)(?:结束)?之?后[ \t]*(\d{1,2})[ \t]*(?:分钟?|(?i:mins?))(?:左右)?(?:即?开始)?(?:特典)?", lambda m: _minutes_after(m)),  # 「演出时间:20:18-20:43」「平特时间:下台后20分钟开始」
    (rf"(?m)^([^\w\n]*(?:20\d\d年)?{_MD}日?)[ \t]*(?=(?:演出|特典){{1,2}}(?:服装|衣装)[ \t]*:)", r"\1\n"),  # 「11.21演出特典服装:某某服」
    (rf"(?m)^([^\w\n]*{_MD}日?[^\n:]{{0,16}}?)(?:衣装|服装)预告[^\w\n]*\n[^\w\n]*([^\n:]{{2,14}}?主题)[^\w\n]*$", r"\1\n衣装:\2"),  # 「11.28某某Fes衣装预告」下一行「🤍水手服主题🤍」
    (r"(?m)^([^\n:]{0,16}:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\(([平終终])\)", r"\1(\2特)"),  # 「14:50-16:20(平)」
    (r"(?m)^[^\w\n]*([^\s\d:]{1,8}?)本[场次]特典会?截止时间[为是:]?[ \t]*(\d{1,2})[:.](\d\d)[^\w\n]*$", r"(\1仅特典至\2:\3)"),  # 「⚠️莫莫本场特典截止时间为19.10⚠️」
    (r"特别(?=飞行(?:成员|嘉宾))", ""),
    (r"(?m)^([^\w\n]*)(?:惊喜|神秘)(?:飞行)?嘉宾(?=[ \t]*:[ \t]*[^\s?？🔒])", r"\1飞行嘉宾"),  # 「惊喜嘉宾:某某」
    (r"(?m)^([^\w\n]*[^\n:]{0,6}(?:服装|衣装)[^\n:]{0,4}:[ \t]*[^\n?？]{2,20})[?？][ \t]*[\u4e00-\u9fff][^\n]{0,8}(?:欢迎|大家|你们|期待|快来|见面)[^\n]*$", r"\1"),  # 「主题服装:执事or女仆?总之欢迎回家」
    (r"(?m)^[^\w\n]*[^\n:]{1,8}期间[ \t]*:[ \t]*20\d\d[./年\-][^\n]*\d[^\n]*[-~–—至到][^\n]*$", ""),  # 「出道月期间:2026.12.31~2027.01.31」
    (r"(?m)^([^\n]*特典[^\n]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\w\n]*(?:没有?|[无無🈚])\ufe0f?[ \t]*[終终]特[^\w\n]*$", r"\1"),  # 「特典时间:19:00-20:30 无终特」
    (rf"(?m)^[^\w\n]*出席成员[ \t]*:?[ \t]*\n(?:[ \t]*\n)?((?:[ \t]*{_MD}日?[ \t]*[^\n:]{{1,40}}\n){{2,4}})(?:[ \t]*\n)?[^\w\n]*飞行(?:嘉宾|成员)[ \t]*:?[ \t]*\n((?:[ \t]*{_MD}日?[ \t]*[^\n:]{{1,40}}(?:\n|\Z)){{1,4}})", _guests_each_day),  # 「出席成员:」下面一天一行，「飞行嘉宾:」下面又一天一行
    (r"(?m)^([^\w\s]+)[ \t]*(1[0-2]|[1-9])([0-2]\d|3[01])[ \t]*\1(?=[^\n]{0,6}\n(?:[^\n]*\n)*?\1[ \t]*\d{1,2}\.\d{1,2}[ \t]*\1)", r"\1\2.\3\1"),  # 「🌸915🌸」，后面几天写的是「🌸9.19🌸」
    (r"(?m)^([^\w\n]*(?:服装|衣装)[ \t]*:)[ \t]*🎤\ufe0f?[ \t]*([^\n📸📷]{1,16}?)[ \t]*[📸📷][^\n]*$", r"\1\2"),  # 「服装:🎤某某服 📸私服」：台上穿的
    (r"(?m)^([^\w\n]*(?:服装|衣装)[ \t]*:)[ \t]*(?:演出|舞台|本番)[ \t]*\(([^()\n]{2,16})\)[ \t,，/|]*(?:特典会?|物贩)[ \t]*\([^()\n]*\)[^\w\n]*$", r"\1\2"),  # 「服装:演出(某某打歌服)特典(私服)」
    (r"(?m)^([^\w\n]*特典(?:时间)?[ \t]*:?[ \t]*\d{1,2}:?\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:?\d\d(?:[ \t]*[(]?[平終终前后後]特[)]?)?)[ \t]+([^\s:@()]{0,8}(?:[^\s\d]服|衣装|水手服|[Jj][Kk]|女仆装)\d{0,2}(?:\.\d)?)[^\w\n]*$", r"\1\n衣装:\2"),  # 「特典时间2230-2400 后特 运动服」
    (r"(?:⬛|◼|🖤)\ufe0f?[ \t]*(?:⬜|◻|🤍)\ufe0f?[ \t]*(?=格|条纹)", "黑白"),  # 「衣装:⬛️⬜️格」
    (r"(?m)^([^\n]*\d[ \t]*\([平前]特\))[^\w\n]*\n[^\w\n]*(\d{1,2})[:.](\d\d)[ \t]*[-~–—]+[ \t]*\(([終终后後])特?\)", r"\1\n\4特:\2:\3"),  # 「14:20-16:00(平)」下一行「17.00-(终)」
    (r"(?m)^([^\w\n]*)特典(?:会|时间)?[ \t]*:?[ \t]*([平前]特)[ \t]*:?[ \t]*(\d{1,2}:\d\d(?:[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)?)[ \t,，+/|]+([終终]特)[ \t]*:?[ \t]*(?:全场|全部)?(?:演出|公演|活动)?(?:全部)?(?:结束)?之?后[^\w\n]*$", r"\1特典:\2 \3\n特典:\4"),  # 「特典:平特15:30 终特:全场演出结束后」
    (r"(?<=特典)([ \t]*\d\d:[0-5]\d):(?=\d\d:[0-5]\d(?![\d:]))", r"\1-"),  # 「平行特典13:15:17:00」
    (r"(?m)^([^\w\n]*特典)[ \t]+(?=[平終终前后後]特[^\w\n]*(?:$|\())", r"\1:"),  # 「特典 终特」
    (r"(?m)^([^\w\n]*(?:特典(?:时间)?[ \t]*:[ \t]*)?[平終终前后後]特)[ \t]*\(([^\W\d_][\w·]{0,11}?)不(?:参[与加]|出席|特典)[^()\n]*\)", r"\1\n(\2不参与特典)"),  # 「特典 终特(莫莫不参与,仅留切)」
    (r"(?m)^[^\w\n]*(?:成员)?@?([^\W\d_][\w·\-]{0,23}?)[ \t]*因[^\n,，。:]{0,12}(?:原因|安排|冲突)[,，]?[ \t]*[仅只](?:参[与加]|出席)(?:演出|开场|开演|上台)之?前的?特典会?[,，:]?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\w\n]*$", r"\1前特:\2"),  # 「*成员@莫莫_甲团 因个人行程原因仅参加演出前特典,12:00-12:35」
    (r"(\d:\d\d)[ \t]*\(([^\W\d_][\w·]{0,11}?)[ \t]*(?:跟随|跟着|随)[ \t]*@?([^\s()（）,，。:]{2,20}?)特典会?\)", r"\1\n\2特典跟随\3\n"),  # 「特典时间:20:00-21:30(莫莫跟随乙团特典)」
    (r"(?m)^[^\w\n@]*(@[\w·\-]+)[ \t]*(?:将|会|也)*(?:作为|以)(?:我们的|本团的?)?(?:飞行|特邀|助演|支援)(?:嘉宾|成员)(?:的?身份)?(?:参[加与]|出演|登场|加入|出席)(?:本[场次]|当[天日]的?)?(?:演出|公演|活动)?[^\w\n]*$", r"飞行嘉宾:\1"),  # 「* @某某 将作为飞行嘉宾参加演出」
    (r"(?m)^[^\w\n]*(?:助演|飞行|特邀)?嘉宾[ \t]*:[ \t]*[^\s:@]{1,10}(?:应援[衫服]|打歌服|公式服|制服|私服|衣装)[^\w\n]*$", ""),  # 「演出服装:」下面「助演嘉宾:莫莫应援衫」：客人穿的
    (r"(?m)^[^\w\n]*(?:寿星|主役|主角|生日主役)(?:限定)?前特[^\n]*\d[^\n]*$", ""),  # 「寿星前特:12:30~13:30」：她一个人的
    (r"(?m)^[^\w\n]*(?:击掌|撃掌|签到|检票)(?:会|环节)?时间[ \t]*:[^\n]*$", ""),
    (r"(?mi)^([^\w\n]*(?:演出|舞台|上台|live)时间[ \t]*:[^\n]*\n(?:[^\n]*\n)?)[^\w\n]*(?:排练|彩排)时间[ \t]*:[^\n]*$", r"\1"),
    (r"(?mi)^[^\w\n]*(?:排练|彩排)时间[ \t]*:[^\n]*\n(?=[^\w\n]*(?:演出|舞台|上台|live)时间[ \t]*:)", ""),  # 只写了「排练时间」的是公开排练，那就是上台的时间
    (r"(?m)^[^\w\n]*前特(?:时间)?[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*\((?![^()\n]*(?:场|全|团|楼|层|区|桌|厅|口|馆|室|截|限|每|结束|开始))[\u4e00-\u9fff]{2,4}\)[^\w\n]*$", ""),  # 「前特时间:14:30~15:30(甲乙丙)」：只有这几位的
    (rf"(?m)^([^\w\n]*(?:演出|特典|[/&、])*(?:衣装|服装)[ \t]*:)[ \t]*([^\n]*?\({_MD}[号日]?\)[^\n]*?[^\n()]\({_MD}[号日]?\))[^\w\n]*$", _worn_after),  # 「衣装:某某服【…】(10.31号)🆕/公式服(11.1号)」
    (r"全员\([^()\n]{0,12}成员仅特[^()\n]*\)", "全员"),  # 「全员(某某活动成员仅特30min)」
    (rf"(?m)^([^\w\n]*(?:出席|参与|参演)成员[ \t]*:[ \t]*)((?:{_HEART}\ufe0f?[ \t]*){{2,}})((?:@[\w·\-]+[ \t]*)+)$", lambda m: f"{m[1]}{m[2]}\n飞行嘉宾:{m[3]}" if len(re.findall(_HEART, m[2])) != m[3].count("@") and len({re.split(r"[_\-]", x.strip("_-"))[-1] for x in re.findall(r"@([\w·\-]+)", m[3])}) > 1 else m[0]),  # 「出席成员:🤍💜@某某-乙团 @某某-丙团 @某某」：前面两颗心是自己人；@ 的都是同一个团的，就是自己人
    (rf"(?m)^([^\w\n]*(?:出席|参与|参演)成员[ \t]*:[ \t]*(?:{_ICON}[ \t]*)+?){_ICON}[ \t]*\((?:sp|SP)?飞行(?:嘉宾|成员)\)[^\w\n]*$", r"\1"),  # 「出席成员:🖤🥒👿(飞行嘉宾)」：来客没写名字
    (r"(?m)^([^\w\n]*)(?:限定)?飞行(?!嘉宾|成员|时间|地点|情报|信息)[\u4e00-\u9fff]{1,4}[ \t]*:[ \t]*(?=\n?[^\w\n]*[^\W\d_])", r"\1飞行嘉宾:"),  # 「🛩️限定飞行小动物:」下一行「Kanon🐱 Maruru🐻」
    (r"(?m)^([^\w\n]*)演出[ \t]*:[ \t]*([^|\n]*[^\W\d][^|\n]*?)[ \t]*\|[ \t]*特典[ \t]*:[ \t]*[^\d\n:]*$", r"\1衣装:\2"),  # 「👚 • 演出:生日T恤|特典:生日衣装 / 私服」
    (r"(?m)^[^\w\n]*(?:衣装|服装)[:为是在]{1,3}[^\n]*基础上[^\n]*$", ""),  # 「衣装是在p2基础上做加法哦」
    (r"(?m)^([^\w\n]*(?:演出|出演)时间[ \t]*:)[ \t]*(\d{1,2})[:.](\d\d)[ \t]*[\u4e00-\u9fff]{2,8}[ \t]*\n[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", r"\1\2:\3\n\1\4"),  # 「演出时间:14.00六楼某某」下一行「15:00~15:20(某某剧场)」
    (r"(?m)^[^\w\n]*\(?[ \t]*(?:其中)?([^\s\d():,，]{1,8}?)特典会?(?:将?[于在])?[ \t]*(\d{1,2}:\d\d)[ \t]*(?:就|准时)?结束[^\w\n]*$", r"(\1仅特典至\2)"),  # 「(其中莫莫特典18:00结束🔚)」
    (rf"(?m)^[^\w\n]*(?:因|由于)[^\n,，:]{{1,14}}[,，][ \t]*({_HEART}\ufe0f?|[^\s\d():,，]{{1,8}}?)[ \t]*将?(?:会|[于在])*[ \t]*(\d{{1,2}}:\d\d)[ \t]*(?:提前)?(?:结束特典会?|离场)[^\w\n]*$", r"(\1仅特典至\2)"),  # 「⚠️因个人行程,💜将于14:40结束特典」
    (r"(?m)^([^\w\n]*)特典(?:详情|信息)[ \t]*:[ \t]*([^\s,，:\d]{0,8}[A-Za-z]?\d{0,2}[桌区台])(?=[,，][^\n\d]*$)[^\n]*$", r"\1特典地点:\2"),  # 「📷特典详情:中庭A桌,转场情况详见当日通知」
    (r"(?m)^[^\w\n]*(今[日天晚]|本[场次日]|当[日天]|此次)?(?:活动|演出|现场)?(?:[因由][^\n@:,，。]{0,12}(?:时间|行程|场地|安排|原因|档期|冲突|天气|限制)[^\n@:,，。]{0,4}[,，]?[ \t]*)?(?:将|暂)?不(?:再)?(?:开放|开设|进行|举[办行]|开展|开启)(?:现场|线下)?特典(?:会|环节|活动)?(?:[,，]?[ \t]*[仅只](?:参[与加]|有)?(?:演出|舞台|表演)(?:环节)?)?[^\w\n]*$", r"\1无特典"),  # 「本场由于成员时间安排不开放特典仅参与演出环节」
    (r"(?m)^[^\w\n]*(今[日天晚]|本[场次日])?(?:全[员員团體体]|[本我]团)(?:成员)?(今[日天晚]|本[场次日])?(?:均|都|将)?不参[与加](?:今[日天晚]|本[场次日]|当[日天])?的?(?:线下)?特典(?:会|环节|活动)?[^\w\n]*$", r"\1\2无特典"),  # 「我团本场不参与特典会」
    (r"(?m)^[^\w\n]*(今[日天晚]|本[场次日])?的?特典(?:会|环节|活动|时间)?[^\w\n]{0,3}(?:(?:因|由于)[^\n@:,，。]{1,10}?[,，]?[ \t]*)?(?:将|已|无|(?:临时)?取消)[ \t]*(?:取消)?(?:举[办行])?[^\w\n]*$", lambda m: f"{m[1] or ''}无特典" if re.search(r"取消|无", m[0]) else m[0]),  # 「【特典时间】无」「今日特典会因故取消」
    (r"(?m)^[^\w\n]*特典(?:会|时间)?[ \t]*:[ \t]*(?=[^\n\d]*(?:不参[与加]特典|[无無]特典))[^\n\d]*$", "无特典"),  # 「特典时间:仅留切|不参与特典」
    (r"(?m)^[^\w\n]*@?([^\W\d_][\w·]{0,11}?)(?:由于|因)[^\n,，:]{1,12}[,，][ \t]*(?:将|会)?(?:开放|开启|开设|提供)?(?:单人|个人)?(?:队列|摊位)?前特[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\n]*$", r"\1前特:\2"),  # 「‼️莫莫由于赶车,开放单人队列前特14:00-16:30,后特仅参与团切环节。」
    (r"(?m)(特典(?:预计)?时间[ \t]*:[ \t]*(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)(?!\d)[^\n]*(?:\n[^\n]*){0,3}?\n[^\n\d]*团切[ \t]*:[ \t]*\2[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*)\n[^\w\n]*特典[ \t]*:[ \t]*\4[ \t]*[-~–—]+[ \t]*\3[^\w\n]*$", r"\1"),  # 「特典预计时间:17:30-20:30」下面又拆成「团切:17:30-17:50」「特典:17:50-20:30」
    (r"(?m)^([^\w\n]*(?:演出|公演|本番)[ \t]*[&/+、和及][ \t]*特典(?:时)?(?:衣装|服装|着装|服)[ \t]*:[ \t]*[^\n&]*?[^\s&])[ \t]*&[ \t]*(?:私服|团[tT]|便服|常服)(?=[^\w\n]*$)", r"\1"),  # 「演出&特典衣装:打歌服 & 私服」：两样一一对应，台上是前一样
    (r"(?m)^([^\w\n]*特典(?:会)?(?:时间)?[ \t]*:[^\n【】]*?)[ \t]*【[ \t]*((?:成员)?[^\n【】,，]{1,24}?(?:因|由于)[^\n【】,，]{2,16}[,，][^\n【】]{0,8}特典[^\n【】]*)】", r"\1\n\2"),  # 「特典时间:16:15-18:15【成员莫莫由于身体原因,特典会将于17:00结束,只进行拍照】」
    (r"((?:因|由于)[^\n,，。:@]{2,12}?原因)[,，]?[ \t]*(今[日天晚])?(?:的?特典(?:会)?(?:时间)?)(?:调整|缩短|改)[为至到成][ \t]*([一两二12])[ \t]*(?:个[ \t]*)?小时(?:之?后[截停][止]?队列?)?", lambda m: f"{m[1]}{m[2] or ''}仅特典{60 * (1 if m[3] in '一1' else 2)}分钟"),  # 「*成员莫莫、琉璃因身体原因特典调整为一小时后截队列」
    (rf"(?m)^[^\w\n]*(?:(?:由于|因)(?:[^\n,，。@:\d]{{1,10}}?(?:原因[,，]?|[,，])|(?=成员|@))[ \t]*)?(?:成员)?[ \t]*(?P<n>(?!因|由于|今[日天晚]|本[日场次]|全[体员])(?:@[\w·\-]{{2,24}}|[^\W\d_]{{1,10}}?)(?:[ \t]*(?:[、&/和]|(?=@))[ \t]*(?:@[\w·\-]{{2,24}}|[^\W\d_]{{1,10}}?)){{0,3}})(?P<w>(?=[ \t]|因|由于|突发|今[日天晚]|本[日场次]|身体|演出)[^\n。;；:@]{{0,44}}?)(?:(?:无法|不能|不便|难以|不再|缺席|不参[与加])(?:继续|坚持|正常|再)*(?:参[与加]|出席)?(?:今[日天晚]|本[日场次]|后续|接下来|之后|剩余|演出(?:结束)?后|终演后|的)*特典(?:会|环节|活动)?(?:[,，]将?缺席特典(?:会|环节)?)?|特典(?:会|环节|活动)?(?:缺席|请假))", lambda m: m[0] if re.search(_MD, m[0]) or not re.search(r"今[日天晚]|本日|突发|坚持|后续", m[0]) or re.search(r"(?:无法|不能|缺席|不)[^,，]{0,8}(?:演出(?!后|结束)|上台|参演)", m["w"]) else f"{m['n']} 不参与{'今日的' if re.search(r'今[日天晚]|本日', m[0]) or not re.search(_MD, m.string) else ''}特典"),  # 「@莫莫_甲团 今日演出后突发身体不适,经评估无法坚持参与后续的特典环节」「莫莫身体不适,无法参与今日特典」
    (r"(?m)^[^\w\n]*(?:成员)?[ \t]*((?:@[\w·\-]+[ \t、,，&和]*){1,6})[^\n@:]{0,16}?缺席(?:本[场次])?的?特典(?:会|环节|部分)?[^\n]*$", lambda m: "\n".join(f"{n}不参加特典" for n in re.findall(r"@([\w·\-]+)", m[1]))),  # 「※ 成员@甲 @乙 因个人原因缺席特典环节」
    (r"(?m)^([^\w\n]*特典(?:时间)?[ \t]*:[ \t]*平特?)\([^()\n\d]{1,20}\)(?=[ \t]*[+&、/➕][ \t]*终)", r"\1"),  # 「特典时间:平特(莫莫)+终特」
    (r"[【(\[][ \t]*(?:本场)?[仅只]有?平(?:行(?:特典?)?|特)[ \t]*[/|、,，][ \t]*平特[ \t]*([A-Z]\d?区?)[ \t]*[】)\]]", r" 平特 \1"),  # 「14:15-16:15【本场仅平行特典/平特B区】」
    (r"(?m)^([^\w\n]*特典(?:会)?(?:时间)?[ \t]*[|:][ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\|[ \t]*(?=(?:[Bb负]?\d{1,2}[层楼Ff]|[A-Z]\d?区)[^\w\n]*$)", r"\1 "),  # 「特典时间|19:30-21:00|B3层」
    (r"(?m)^([^\w\n]*(?:(?:特典|物[贩販])(?:会)?(?:时间)?[ \t]*:[ \t]*)?(?:演出后)?平特[ \t]*:[ \t]*\d{1,2}:\d\d)[ \t]*[-~–—][ \t]*(终特)[^\w\n]*$", r"\1\n\2"),  # 「平特:15:00-终特」
    (r"(?m)^([^\w\n]*特(?:典)?[ \t]*:[ \t]*\d{1,2}[:.]\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}[:.]\d\d)[ \t]*[❥»>|]?[ \t]*(?=[^\w\n]*$)(?=(?:[^\w\n]*[\u2764\U0001F300-\U0001FAFF]){2})", r"\1\n出席成员:"),  # 「特:13:00-14:30 ❥❤️💙💛」
    (r"(?m)^([^\w\n]*演出时间)[ \t:]*(\d{1,2}:?\d\d-\d{1,2}:?\d\d)[ \t]+((?:打歌|公式|常|私|制|校)服[\w.]{0,6}|(?i:cos(?:play)?))[^\w\n]*$", r"\1:\2\n演出服装:\3"),  # 「演出时间18:40-19:00 cosplay」
    (r"(?m)^([^\w\n]*特典时间)[ \t:]*(\d{1,2}:?\d\d-\d{1,2}:?\d\d)[ \t]+(?:(?:打歌|公式|常|私|制|校)服[\w.]{0,6}|(?i:cos(?:play)?))[ \t]+(?:物[贩販]|特典)?([A-Za-z])区?[^\w\n]*$", lambda m: f"{m[1]}:{m[2]} {m[3].upper()}区"),  # 「特典时间1910-2040 cosplay 物贩a」
    (r"(?m)^[^\w\n]*可(?:购买|选择?|下单|兑换)的?(?:成员|对象)(?:为)?[ \t]*:[^\n]*(?:\n[^\n:]*(?=\n|\Z))?", ""),  # 「可购买成员为:⏎莫莫、琉璃」：券卖谁的，不是谁来
    (r"(?<![\d/.])(\d{1,2})/(\d{1,2})仅((?:[ \t]*@[\w·\-]+)+)[ \t]*(?:出演|出席|参演)[,，;；][ \t]*(\d{1,2})((?:[ \t]*@[\w·\-]+)+)[ \t]*(?:出演|出席|参演)", lambda m: _few_days(m)),
    (r"(@[\w·\-]+?)_(?:\d{3,4})?(?:生[诞誕]|生日|月诞|周年)[^\s@_]{0,5}版(?![\w·\-])", r"\1"),  # 「@莫莫_Momo_0808生诞版」：账号名临时加的
    (rf"(?m)^([^\w\n]*(?:出席|参与|参演|出演)成员[ \t]*:[ \t]*)(@[\w·\-]+[ \t]*(?:{_HEART})\ufe0f?[ \t]*@[^\n]+)$", lambda m: m[1] + re.sub(rf"(@[\w·\-]+)[ \t]*(?:{_HEART})\ufe0f?[ \t]*", r"\1 ", m[2])),  # 「出席成员:@莫莫 💙@琉璃 🩷(飞行成员)」：心跟在名字后面，不是另外的人
    (r"(?m)^([^\w\n]*)(?:演出)?时间[ \t]*:[ \t]*(\d{1,2}):[ \t]?(\d\d)[ \t]*🎤\ufe0f?[ \t]*[/|、][ \t]*(\d{1,2}):[ \t]?(\d\d)[ \t]*(?:📸|📷)\ufe0f?[^\w\n]*$", r"\1演出时间:\2:\3\n特典时间:\4:\5-"),  # 「时间: 19: 10🎤/21:00📸」
    (r"(?m)^([^\w\n]*)特典(?:会)?时间[ \t]*[|:][ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\|[ \t]*([平前后後终終])特[ \t]*([A-Za-z]\d{0,2}[区區]?)[^\w\n]*$", r"\1\3特时间:\2\n\3特位置:\4"),  # 「特典时间|18:00-19:00|平特C区」
    (r"(?m)^([^\w\n]*[^\W\d]{0,4}(?:服装|衣装)[ \t]*:[ \t]*[^\n()]{1,24}?)[ \t]*\(同[^()\n]{2,24}\)[^\w\n]*$", r"\1"),  # 「出席衣装:运动服(同乙团)」
    (r"(?m)^([^\w\n]*)特典时间([ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*特典(?:位置|地点)[ \t]*:[ \t]*(?:[终終](?:演[后後])?特典?|演[后後]特典?)[^\w\n]*$", r"\1终特时间\2"),  # 「特典位置:终演后特典」
    (r"(?m)^([^\w\n]*([平终終])特时间[ \t]*:[^\n]*\d:\d\d[^\n]*\n(?:[^\n]*\S[^\n]*\n){0,3}?)[^\w\n]*(?:(?:本场|本日|当天|今天)仅有?|特典(?:时间)?[ \t]*:[ \t]*)\2特(?:典会?)?[^\w\n]*$", r"\1"),  # 上面写了平特几点，下面又说一句「本场仅平特。」
    (r"(?m)^([^\w\n]*)(?:当日|当天|本场|本日)?(?:服装|衣装)[ \t]*:[ \t]*演出(?:服装|衣装)[ \t]*[-–—:][ \t]*([^\n:]{2,24}?)[ \t/,，;；]+特典(?:服装|衣装)[ \t]*[-–—:][ \t]*([^\n:]{2,24}?)[ \t]*$", r"\1演出服装:\2\n特典服装:\3"),  # 「当日服装:演出服装- 打歌服 特典服装-私服」
    (r"(?m)^([^\w\n]*演出时间[ \t]*:[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*)活动时间([ \t]*:[ \t]*(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*)(?=\n|\Z)(?!(?:\n[^\n]*\S[^\n]*){1,3}特典)", lambda m: m[0] if _mins(m[4]) < _mins(m[2]) or _mins(m[5]) - _mins(m[4]) < 60 else f"{m[1]}特典时间{m[3]}"),  # 「演出时间:14:00-14:15」下一行「活动时间:16:40-18:40」：下了台的那两小时
    (r"(?m)^[^\w\n]*(?:(?:周|星期)[一二三四五六日天][ \t]*)?(\d{1,2}[./]\d{1,2})[ \t]*([^\s\d:()]{2,10}?)[ \t]*(?=(?:出席|参与|参演|出演)成员[ \t]*:)", r"\1 \2\n"),  # 「周六6.27某地出席成员:🩷💜🧡」
    (rf"(?m)^[^\w\n]*(物[贩販]|贩售|开?售卖?|预约|下单|购买)(?:时间|日期)[ \t]*:[ \t]*\n?[^\w\n]*((?:20\d\d[./年])?{_MD})([^\n]*?)\n?[ \t]*[-~–—至到]+[ \t]*((?:20\d\d[./年])?{_MD})[^\n]*$", lambda m: _sold_for(m)),  # 「物贩时间:2027.01.01 18:00~2027.01.31」「开售时间:⏎11月18日晚上24:00⏎~11月21日中午12:00」：卖到哪天，不是哪天演出
    (r"[ \t]*\([^()\n]{0,8}(?:鸣谢|致谢|感谢)[^()\n]*\)", ""),  # 「演出服装:机能作战服(服装特别鸣谢某某工作舱)」
    (r"(?m)^([^\w\n]*[平前后後终終]特[】\])]?[ \t:]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*(?:\d{1,2}:\d\d|待定)[ \t]*[A-Z]\d?区?)[ \t]*:[^\n:]*$", r"\1"),  # 「【前特】16:30-17:30 D区:机能作战服」：冒号后面是穿什么
    (r"(?m)^([^\w\n]*(?:演出|上台|登台|出演)时间[ \t]*:)[^\w\n]*((?:\n[^\w\n]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*(?=\n|$)){2,})", lambda m: "\n".join(f"{m[1]}{t}" for t in re.findall(r"\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d", m[2]))),  # 「演出时间:」下面一行一段「18:00-18:05」「18:25-18:45」
    (r"[ \t]*\([^()\n\d]*提前(?:截止|结束)[^()\n\d]*\)", ""),  # 「终特21:20 (队列结束时可能提前截止特典,敬请留意)」
    (r"(?m)^([^\w\n]*)演出[、,/&和+ ]*特典[、,/&和及与+ ]*(?:宿题|电切|留切)(?:服装|衣装)(?=[ \t]*:)", r"\1演出服装"),  # 「演出、特典及电切服装:格纹猫咪」
    (r"(?m)^([^\w\n]*终演[后後](?:物[贩販]|特典)(?:会)?)[ \t]*[,，;；][^\n\d:]*$", r"\1"),  # 「终演后物贩,位置更新」
    (r"(?mi)^([^\w\n]*)特典[ \t]*(?:start|开始)(?:时间)?[ \t]*:[^\n\d:]*?([终終]特)[^\n\d:]*$", r"\1特典时间:终特"),  # 「特典start:全场活动结束后开始终特」
    (r"(?m)^[^\w\n]*本周[^\w\n@]*(?:支援|飞行|兼任)?(?:成员)?[^\w\n@]*@([\w·\-]+)[ \t]*(?:休息?|请假)[^\w\n]*$", r"@\1 缺席本周演出"),  # 「🦭本周支援成员@某某 休!」
    (r"\([ \t]*(?:成员)?[ \t]*([\u4e00-\u9fff]{1,6})[A-Za-z]{0,16}[ \t]*[平终終]特(?:典会?)?(?:将?[于在到至])?[ \t]*(\d{1,2}:\d\d)[ \t]*(?:提前)?(?:截止|结束)[ \t]*\)", r"(\1仅特典至\2)"),  # 「平行特典时间:13:25-15:25(成员莫莫Alpha平特于14:25截止)」
    (r"(?m)^([^\w\n]*打歌服)[ \t]*[·・][ \t]*(?=[^\W\d][^\n:·]{0,15}$)", r"\1:"),  # 「💖打歌服·人鱼公主」
    (r"(?m)^[^\w\n]*(?:特别|本日|当日|今日)(?:衣装|服装)[^\w\n:]*\n[^\w\n]*([^\W\d][^\n:@]{1,18})$", r"演出服装:\1"),  # 「♪💙特别衣装💕♪」下一行「某某·爱神」
    (rf"(?s)\A.*?(?:本周|这周)[^\n@]{{0,4}}有[两二2三3][个位]?((?:[ \t]*@[\w·\-]+){{2,3}})[ \t]*飞行[^\w\s]*(?:嘉宾|成员)[^\n]*\n?[^\w\n]*欢迎((?:{_ICON})(?:[ \t]*[和与、&]?[ \t]*{_ICON}){{1,2}})[^\w\n]*.*\Z", lambda m: _welcome_all(m)),
    (r"(?m)^[^\w\n]*[─━—\-–= \t]{2,}[^\w\n]*(?i:guests?|飞行嘉宾|特邀嘉宾)[^\w\n]*[─━—\-–= \t]{2,}[^\w\n]*\n((?:[^\w\n]*@[\w·\-]+[^\w\n]*(?:\n|$)){1,8})", lambda m: "".join(f"飞行嘉宾:{'、'.join(who)}\n" for who in [re.findall(r"@[\w·]+[_\-][\w·\-]*\w", m[1])] if who)),  # 「──── Guest ────」下面一行一个 @：带着团名后缀的是人
    (r"(?<=[!！~,，。;；])[ \t]*(?=[终終]特(?:典会?)?将?[在于][^\s\d])", "\n"),  # 「…平特!开始时间4:00~终特在某某层」：后半句另起一行
    (r"(?m)^([^\n]*?)在([^\s,，!！。:\d][^\n,，!！。:]{1,14}?)(?:进行|开始|开启)([平终終前])特(?:典会?)?[!！。,，~ \t]*(?:开始)?时间[ \t为是:]*(\d{1,2}:\d\d)[ \t]*[-~–—]*[^\w\n]*$", r"\1\n\3特位置:\2\n\3特时间:\4-"),  # 「1.1在某某入口外进行平特!开始时间4:00~」
    (rf"(?m)^([^\w\n]*)平特[ \t]*[&+/和、][ \t]*(?:终演后特典|终特)会?[ \t]*:[ \t]*(?={_HEART})", r"\1特典时间:平特+终特\n\1特典参与成员:"),  # 「平特&终演后特典:❤️💙(可可特典跟随某某)」
    (r"(?m)^([^\w\n]*(?:演出|本番|舞台|live)(?:时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*\(([^()\n:]{1,14}(?:服|裙|装)(?:\d(?:\.\d)?)?)\)[^\w\n]*$(?![\s\S]*(?:服装|衣装)[ \t]*:)", r"\1\n演出服装:\2"),  # 「演出:15:45-16:05(新原创打歌服)」
    (r"(?m)^([^\w\n]*)(?:出演者|出席者|(?:出席|参演|出演)(?:成员|人员))[ \t]*[:|][ \t]*@[\w·\-]+[ \t]*全[员員]", r"\1出席成员:全员"),  # 「出演者|@甲团_Official 全员」
    (r"(?m)^([^\w\n]*(?:派遣|出动|出击|参战|出席)(?:人员|成员)[^\w\n]*)全(?:体|部)[\u4e00-\u9fff]{0,4}(?:人员|队员|成员)(?:派遣|出动|出击|集合|参战)?[^\w\n]*$", r"\1全员"),  # 「[派遣人员]全体战斗人员派遣」
    (rf"(?m)^([^\w\n]*(?:日程|日期)[ \t]*:[ \t]*(?:20\d\d[年./-])?{_MD}日?(?:[ \t]*\([^()\n]{{1,4}}\))?)[ \t]+(\d{{1,2}}):(\d\d)([ \t]*[-~–—]+[ \t]*)(\d{{1,2}}):(\d\d)[^\w\n]*$(?![\s\S]*(?:演出|上台|出演|登台|live)[ \t]*(?:时间)?[ \t]*:[ \t]*\d)", lambda m: f"{m[1]}\n演出时间:{m[2]}:{m[3]}-{m[5]}:{m[6]}" if 10 <= int(m[5]) * 60 + int(m[6]) - int(m[2]) * 60 - int(m[3]) <= 35 else m[0]),  # 「日程:2026年8月9日 15:30-15:50」：一刻钟、二十分钟的是她们上台
    (rf"(?m)^([^\w\n]*(?:参演|出席|出演)(?:成员)?[ \t]*:[ \t]*)((?:(?:{_HEART}\ufe0f?[ \t]*)+\d{{1,2}}[号日][ \t]*){{2,4}})$", _hearts_by_day),
    (r"(?m)^([^\w\n]*(?:演出|特典)?(?:服装|衣装)[ \t]*:[ \t]*)([^()\n/]{2,16})\((\d{1,2})[号日]\)[^\w\n]*/[ \t]*([^()\n/]{2,16})\((\d{1,2})[号日]\)[^\w\n]*$", _wears_by_day),
    (r"(?m)^([^\w\n]*特典(?:场地|地点|位置)[ \t]*:[^\n]+)\n([^\w\n]*(?:演出|上台|出演)时间[ \t]*:[^\n]*\d[^\n]*)\n([^\w\n]*特典(?:开始)?时间[ \t]*:[^\n]*)$", r"\2\n\3\n\1"),  # 特典在哪写在几点上台前面的
    (r"(?m)^([^\n:]{0,12}今[天日]在[这這][里裡儿]?[哦噢喔呀啦]?[^\w\n]*)平特[ \t]*([A-Z])[区區桌]?[^\w\n]*(\n[^\n]*\d{1,2}:\d\d[^\n]*)$", _our_booth),
    (r"(?<![\u4e00-\u9fff])平特(?:典会?)?(?:时间)?[ \t]*:?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)[ \t]*;[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", lambda m: f"平特{m[1]}\n平特{m[2]}" if re.search(r"[终終]特[^\n\d]{0,6}\d{1,2}:\d\d", m.string) else m[0]),  # 「平特16:30-18:00;18:30-20:30」，终特另有一行：两段都是平特
    (r"(?<=\))[ \t]*(?=(?:[平終终前后後]特|特典)(?:位置|地点|场地)[ \t]*:)", "\n"),  # 「平特时间:15:20-17:20(16:50截队列)平特位置:某某门口」
    (r"\([ \t]*((?:限定|特邀|特别)?飞行)小?(?:动物|伙伴|朋友|可爱|偶像|精灵|天使|猫咪?|兔子?)[ \t]*\)", r"(\1)"),  # 「Kanon🐱(飞行小动物)」
    (r"(?m)^([^\w\n]*)(?:限定|特邀|特别)?飞行小[动伙][物伴][ \t]*:", r"\1飞行嘉宾:"),  # 「限定飞行小动物:」
    (r"(@[\w·\-]+)[ \t]*\((?:初参战|初次?登场|首次(?:参战|登场)|首秀|新成员)[^\w()\n]*\)", r"\1"),  # 「🤍 @莫莫_甲团(初参战✨)」
    (r"(?m)^([^\w\n]*飞行(?:嘉宾|成员)[ \t]*:)[ \t]*\n[^\w\n]*([^\W\d]\w{0,11})[^\w\n()]*(\((?:不参[与加]?|[无没]有?)特典会?\))[^\w\n]*$", r"\1\2\3"),  # 「飞行嘉宾:」下一行「卡农🐱(不参与特典会)」
    (r"(?s)\A.*\Z", lambda m: _named_first(m[0])),
    (r"(?m)^([^\w\n]*)共[鸣鳴]者[ \t]*:", r"\1出席成员:"),  # 粉丝叫「共鸣者」以外，也有团把登台的人叫共鸣者：「共鸣者:甲,乙,丙」
    (r"(?m)^([^\w\n]*(?:参与|出席|参演|出演)成员[ \t]*:[^\n]*\n(?:[^\n]*(?:飞行|支援|助演)[^\n]*\n)?)([^\w\n]*(?:演出|活动)?(?:时间|日期)[ \t]*:[ \t]*(?:20\d\d年)?\d{1,2}月\d{1,2}日[^\n]*\n)", r"\2\1"),  # 「参与成员:🩷💙」写在「时间:10月31日」上面一行
    (r"(?m)^([^\w\n]*特典(?:会)?(?:时间)?[ \t]*:[ \t]*)(?:演出|终演)(?:结束)?后?[ \t]*[-~–—至到]+[ \t]*(\d{1,2}:\d\d)[ \t]*(?:\(([^()\n\d]{0,8}?)(终特|平特)\))?[^\w\n]*$", lambda m: f"{m[1]}{m[4] or ''}到{m[2]}结束" + (f"\n特典地点:{m[3]}" if m[3] else "")),  # 「特典时间:演出结束-23:00(场内终特)」：23:00 是结束
    (r"(?m)^([^\w\n]*)(?:舞台|演出|本番)[ \t]*:[ \t]*(?=[^\n]*(?:服|衣|裙|恤|水手|女仆|风|系|(?i:jk)))([^\n:\d]{2,20})\n([^\w\n]*)特典[ \t]*:[ \t]*(?=[^\n]*(?:服|衣|裙|恤|水手|女仆|风|系|(?i:jk)))([^\n:\d]{2,20})$", r"\1演出服装:\2\n\3特典服装:\4"),  # 「舞台:打歌服&T恤」「特典:T恤」
    (r"(?m)^([^\w\n]*)(?:演出|舞台|本番)[ \t]*[+➕&/和][ \t]*特典[ \t]*:[ \t]*([^\n:\d][^\n:]{1,15})$(?<!待定)(?<!待公布)", r"\1演出服装:\2"),  # 「演出➕特典:中华风」
    (r"(?m)^[^\w\n]*日期[ \t]*:[ \t]*(\d{1,2})([.月])(\d{1,2})日?[ \t]*[/&、][ \t]*(?:\1\2)?(\d{1,2})日?[^\w\n]*\n([^\w\n]*(?:演出)?(?:服装|衣装)[ \t]*:[^\n]+)$", lambda m: f"{m[1]}{m[2]}{m[3]}\n{m[5]}\n{m[1]}{m[2]}{m[4]}\n{m[5]}" if int(m[3]) < int(m[4]) < 32 else m[0]),  # 「日期:6.27/28」下面「服装:…」：两天都穿这一套
    (r"(?m)^([^\w\n]*(?:[平终後后]特|特典(?:会)?)(?:时间)?[ \t]*:[ \t]*\d{1,2}:\d\d)[ \t]*(?:开始|起|后)[ \t]+((?:新歌|场[内外])?\d?\d楼[^\s:,，]{1,10})[^\w\n]*$", r"\1\n特典地点:\2"),  # 「特典时间:22:00开始 新歌5楼A」
    (r"(?m)^[^\w\n]*[“\"「『][^”\"」』\n]{2,40}(?i:anniversary|周年|one[ ]?man)[^”\"」』\n]{0,20}[”\"」』][^\w\n]*$(?<!\d月)", ""),  # 名单下面单独一行「“某某1st Anniversary 無限”」是专场的名字
    (r"(?m)^[^\w\n]*祝(?:贺)?[^\n:@]{1,30}(?:生日|毕业|出道)快乐[^\w\n]*$", ""),  # 「㊗️莫莫,琉璃生日快乐~」
    (r"(?m)^[^\w\n]*因(?:为)?([^\W\d_]{2,6}?)(?:还在|仍在|尚在|正在|由于)[^\n:,，。]{2,10}[,，]?[ \t]*将?不参[与加](?:此次|本次|本场|当日|现场)?(?:活动|演出)?的?特典[^\n:]{0,8}$", r"\1不参与特典"),  # 「因莫莫还在处罚期,不参与此次活动特典及电切」
    (r"(?m)^[^\w\n]*(?:活动|演出)?时间[ \t:]*\d{1,2}:\d\d[ \t]*入场[ \t,，/|]*\d{1,2}:\d\d[ \t]*开演[^\w\n]*$", ""),  # 「时间 14:00入场 14:05开演」：整场的，不是这个团几点上台
    (r"(?m)^(\W*(?:成员)?[^\n,，。:]{1,16}?因[^\n,，。:\d]{2,14})[,，][ \t]*((?:今[日天晚]|本[场日次])的?特典)会?(?:时间)?(?:将会?|会)?[在于到至]?[ \t]*(\d{1,2}:\d{2})[ \t]*(?:结束|截止|为止)", r"\1\2到\3结束"),  # 「成员莫莫因体调不良,今日特典会将在21:30结束」
    (r"(?m)^([^\w\n]*特典(?:会|會)?(?:时间|時間)[ \t]*:)[ \t]*(?:[因由][^\n,，:\d]{2,14}?原因[ \t]*[,，]?[ \t]*)?([^\n:\d。;；]{1,40}?[、,，&+/和][^\n:\d。;；]{1,30}?)[ \t]*[仅僅只][参參][与加與]([平终終前])特[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—至到][ \t]*\d{1,2}:\d\d)[ \t]*(?:\(([^()\n]{2,16})\))?[^\w\n]*$", lambda m: f"{m[1]}{m[3]}特{m[4]}\n" + (f"特典地点:{m[5]}\n" if m[5] else "") + f"{m[2]}仅参与{m[3]}特"),  # 「特典时间:因成员行程原因莫莫、琉璃仅参与平特14:00-16:00(场外卡座区域)」：钟点是整个团的
    (r"(?m)(^|[。;；!！])([^\w\n]*[^\n,，。:、;；!！]{1,16}?)(的特典)?(?:[将將也会會都]{1,3})?[在到去][ \t]*@?((?![^\n摊攤]*(?:[楼层场場区區馆厅门桌号]|本[团團]|自己|我|任意|现场|[对隔旁]))[^\s,，。:@\d]{2,16}?)的?(?:摊位?|攤位?)(?:处|上|那边)?(?:进行|進行|[参參][与加與])(?(3)|(?:[平终終前]特|特典(?:会|會)?))[^\w\n]*(?=$|[。;；!！])", r"\1\2仅参与「\4」特典会"),  # 「莫莫将在乙团摊位参与终特」「莫莫的特典也将在乙团摊位进行」
    (r"(?m)^\W*(今[日天晚])(?:会|將|将)?[等在]?(?:全场|全部)?(?:演出|公演|活动)(?:全部)?(?:结束|完)之?后(?:会|将|再|才|还|都|有|是|来|开始|进行)*[終终]特(?:典会?)?(?=[哦噢喔欧啦了哟~!,，。\s]|$)(?!\W*取消)", r"\1特典时间:演出后终特"),  # 「今天等演出结束后终特,不过…」
    (r"(?s)\A.*\Z", lambda m: _by_field(m[0])),
)]


_BY_THEN = re.compile(rf"(?:20\d\d[年.])?{_MD}日?[ \t]*(?:\d{{1,2}}(?::\d\d|点)点?)?[ \t]*((?:之|以)?前(?:下单|购买|购入|付款|拍下|预[约定订]))")  # 「12月14日14:00点前下单的指名票」：不是演出那天
_HER_TRIP = re.compile(rf"(?m)^[^\w\n]*?{_HEART}\ufe0f?[ \t]*[^\W\d_][\w·]{{0,11}}?的?个人行程[^\w\n]*$")


def _without_hers(text: str) -> str:
    """「11月21日」下面写完大家的，又另起一段「❤️莫莫个人行程:」写她自己那场的几点上台、几点特典：那一段不是这个团的。"""
    for m in reversed([*_HER_TRIP.finditer(text)]):
        day = max((x.start() for x in _DAY.finditer(text[:m.start()])), default=0)
        if re.search(rf"(?:出席|出演|参演|参与)(?:成员|人员)?[^\w\n]*[^\n]*(?:{_HEART}[^\n]*){{2}}", text[day:m.start()]):
            end = next((x.start() for x in re.finditer(r"(?m)^[^\w\n]*$|^.*$", text[m.end():]) if _DAY.search(x[0]) or re.fullmatch(r"[^\w\n]{4,}", x[0].strip())), len(text) - m.end())
            text = text[:m.start()] + text[m.end() + end:]
    return text


def _few_days(m: re.Match) -> str:
    """「某某无法出演12.25/26/27三天的演出,25/27仅@甲 @乙 出演,26@甲 @乙 @丙 出演」：一天一行。"""
    month = next((x[1] for x in reversed([*re.finditer(r"(?<![\d./])(1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])(?!\d)", m.string[:m.start()])])), None)
    return "\n" + "\n".join(f"{month}月{d}日\n出席成员:{who.strip()}" for d, who in sorted([(int(m[1]), m[3]), (int(m[2]), m[3]), (int(m[4]), m[5])])) + "\n" if month else m[0]


def _reword(text: str) -> str:
    if re.search(r"(?m)^\W*MEET\s*:", text) and re.search(r"(?m)^\W*(?:MEMBERS?|TIME)\s*:", text):  # 「TIME:」「COST:」「MEET:」「MEMBER:」：整条都用英文标签
        for a, b in (("TIME", "演出时间"), ("COST(?:UME)?", "演出服装"), ("MEET", "特典时间"), ("MEMBERS?", "出席成员")):
            text = re.sub(rf"(?m)^(\W*){a}\s*:", rf"\1{b}:", text)
    for a, b in _REWORD:
        text = a.sub(b, text)
    return text


_TYPO = re.compile(r"((?:演出|出演|表演|上台|登台)时间\s*:\s*)(\d{1,2}):(\d\d)(\s*[-~–—]+\s*(\d{1,2}):(\d\d))(?!\d)")  # 「演出时间:16:05 - 15:25」：钟点多写了一，是 15:05


_SIGNED = re.compile(r"\n[^\w\n]*(?=20\d\d[ \t]*[./年\-])[\d \t./年月日\-]+\s*$")


_ON_DUTY = re.compile(rf"(?m)(?:^[^\w\n]*(?:{_HEART}\ufe0f?[ \t]*[^\W\d][\w·]{{0,15}}[ \t]*){{2,}}(?:\n|$)){{1,4}}")  # 「甲团、本周出勤!」最后写着「💜 小玉Yuu 🩷 Amiii」「❤️ 兔理 🩵 Misaki」


_NTH_DAY = re.compile(r"(?i)(?<![a-z\d])day[ \t]*([12])(?!\d)[ \t]*:?[ \t]*")
_BOTH_DAYS = re.compile(rf"[\[【(]?(?<![\d.:/\-])({_MD})[ \t]*[-~–—&、/][ \t]*({_MD})(?![\d.:/])[\]】)]?")
_WEEK_ROW = re.compile(r"(?m)^([^\w\n]*)(?:周|星期)([一二三四五六日天])(?=[ \t]+[^\W\d][^\n]*\d{1,2}:\d\d)[^\n]*")
_TILL_DAY = re.compile(r"(?<!每)本周([一二三四五六])[ \t]*[至到\-~–—][ \t]*(?:本?周)?([二三四五六日天])(?![\u4e00-\u9fff]{0,2}(?:截|止|前))")


def _day_one_two(text: str, at: dt.datetime) -> str:
    """「day1 18:10-18:30」「day2 15:50-16:10」，是几号只在最后「双日电切:【12.19-12.20】」里写了一次：换成那两天。「本周五至日都有演出」：一天天写开。"""
    if {m[1] for m in _NTH_DAY.finditer(text)} == {"1", "2"} and len(both := _BOTH_DAYS.findall(text)) == 1:
        a, b = (_date(_DAY.search(x), at) if _DAY.search(x) else None for x in both[0])
        rest = _BOTH_DAYS.sub(" ", text)
        if a and b and (b - a).days == 1 and not _DAY.search(rest):
            text = _NTH_DAY.sub(lambda m: f"{(d := (a, b)[int(m[1]) - 1]).month}.{d.day} ", rest)
    if m := _TILL_DAY.search(text):
        a, b = ("一二三四五六日".index(x.replace("天", "日")) for x in m.groups())
        if at.weekday() <= a < b:
            days = [at.date() + dt.timedelta(days=i - at.weekday()) for i in range(a, b + 1)]
            text = text[:m.start()] + "\n".join(f"{d.month}.{d.day}" for d in days) + " " + text[m.end():] + ("\n以上行程均全员出席" if re.search(r"全员(?:出席|出勤|出演|参演)", text) and not re.search(r"(?:出席|出演|参演)(?:成员|人员|名单)", text) else "")
    if len(rows := [m for m in _WEEK_ROW.finditer(text) if not _DAY.search(m[0])]) > 1:  # 上面写着「12.25北京」「12.26 北京」，下面「周五 某某Live(演出 18:45-19:00)」一段一天
        near: dict[int, set] = {}
        for x in filter(None, (_date(m, at) for m in _DAY.finditer(text))):
            near.setdefault(x.weekday(), set()).add(x)
        put = [near.get("一二三四五六日".index(m[2].replace("天", "日")), ()) for m in rows]
        if all(len(x) == 1 for x in put):
            for m, x in [*zip(rows, put)][::-1]:
                d = next(iter(x))
                text = f"{text[:m.start()]}{m[1]}{d.month}.{d.day} {text[m.end(2):]}"
    return text


_HER_END = re.compile(r"(?:成员)?[ \t]*([^\W\d_][\w·]{0,11}?)(?:因为?|由于)[^\s\d,，。]{0,8}(?:原因|安排)[^。\n]{0,24}?[平終终]特(?:典会?)?(?:时间)?[到至][ \t]*(\d{1,2}):(\d\d)(?:[ \t]*(?:提前)?(?:结束|为止|截止))?")
_NIGHT_OVER = re.compile(r"本?(?:周|星期)([一二三四五六日天])跨(?:本|下)?(?:周|星期)?([一二三四五六日天])[^\w\n]*\n?[^\w\n]*0?([0-4]):(\d\d)[ \t]*[-~–—]+[ \t]*0?([0-4]):(\d\d)")
_DOT_SPAN = re.compile(r"(?<![\d.:])(\d{1,2})\.([0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{1,2})\.([0-5]\d)(?![\d.:])")
_DAY_LIST = re.compile(r"(?m)^[^\w\n]*(?:出席|参演|出演)(?:成员|人员)?[ \t]*:?[ \t]*((?:3[01]|[12]?\d)[日号]?[ \t]+[^\W\d][^\n:]*(?:\n[^\w\n]*(?:3[01]|[12]?\d)[日号]?[ \t]+[^\W\d][^\n:]*)+)$")


def _by_the_clock(text: str, at: dt.datetime) -> str:
    """几种要看今天是几号、现在几点才读得懂的写法。"""
    if not _DAY.search(text):
        text = _HER_END.sub(lambda m: f"\n今日\n({m[1]}仅特典到{int(m[2]) + 12 * (int(m[2]) < 12 and int(m[2]) + 12 >= at.hour - 1 and at.hour > 11)}:{m[3]})\n", text)  # 「成员莫莫由于行程原因,现在开20分钟前特,平特时间到4:40结束」
        if (m := _NIGHT_OVER.search(text)) and (n := "一二三四五六日".index(m[1].replace("天", "日"))) >= at.weekday() and "一二三四五六日".index(m[2].replace("天", "日")) == (n + 1) % 7:  # 「本周五跨周六 00:10~00:30」：周五夜里
            d = at + dt.timedelta(days=n - at.weekday())
            text = f"{text[:m.start()]}{d.month}.{d.day}\n演出时间:{int(m[3]) + 24}:{m[4]}-{int(m[5]) + 24}:{m[6]}{text[m.end():]}"
    if re.search(r"特典(?:会|时间)", text) and (rows := [*_DOT_SPAN.finditer(text)]) and any(int(x) > 31 for m in rows for x in (m[2], m[4])) and all(0 < (int(m[3]) - int(m[1])) * 60 + int(m[4]) - int(m[2]) < 180 for m in rows):  # 「特典时间2.45-3.40,以及4.30-5.30」：是钟点
        text = re.sub(r"((?:演出|上台|舞台)时间)[是为在于:]*[ \t]*(下午|晚上|傍晚|中午)([一二两三四五六七八九十]{1,2})点(半)?钟?[哦喔噢呀啦]?", lambda m: f"{m[1]}:{'零一二三四五六七八九十'.find(m[3].replace('两', '二')) + 12 * (m[2] != '中午')}:{'30' if m[4] else '00'}" if len(m[3]) == 1 else m[0], text)
        late = 12 * (":1" in text or "下午" in text or at.hour > 11 and not _DAY.search(_DOT_SPAN.sub("", text)))
        text = _DOT_SPAN.sub(lambda m: "-".join(f"{int(a) + late * (int(a) < 10)}:{b}" for a, b in ((m[1], m[2]), (m[3], m[4]))), text)
        text = re.sub(r"(-\d{1,2}:\d\d)[ \t]*[,，]?[ \t]*(?:以及|还有|和|与)[ \t]*(?=\d{1,2}:\d\d-)", r"\1 & ", re.sub(r"(?<=[^\s])[,，][ \t]*(?=特典时间)", "\n", text))
    if (m := _DAY_LIST.search(text)) and len(rows := re.findall(r"(?m)^[^\w\n]*(\d{1,2})[日号]?[ \t]+(.+)$", m[1])) > 1:  # 「10.31日 11.1日…」下面「出席成员 31 甲 乙」「1 甲 乙 丙」
        said = {x.day: x for d in _DAY.finditer(text[:m.start()]) if (x := _date(d, at))}
        if all(int(d) in said for d, _ in rows):
            text = text[:m.start()] + "\n".join(f"{(x := said[int(d)]).month}.{x.day}\n出席成员:{who}" for d, who in rows) + text[m.end():]
    if len(icons := {m[1] for m in re.finditer(rf"(?m)^[ \t]*({_ICON})[ \t]*(?:服装|衣装)[ \t]*:", text)}) == 1:  # 前面写「💓衣装:某某」，下一天只写「💓某某」
        text = re.sub(rf"(?m)^([^\w\n]*{_MD}[^\n]*\n[ \t]*){re.escape(next(iter(icons)))}[ \t]*(?=[^\s\W\d][^\n:@]{{1,13}}$)", r"\1衣装:", text)
    return text


_PAIR = re.compile(r"([^\W\d_][^@\n:|、,，/()]{0,18}?)[ \t]*[(\[【]?[ \t]*@([\w·\-]{3,30})")


def paired(posts: list[dict], k: str, home: str) -> list[str]:
    """名单上写「莫莫」，账号却叫「某某某Momo-甲团」：官号写过「🤍莫莫もも@某某某Momo-甲团」，或者两个以上的人都这么写，就是她。返回 [账号, 名字, 罗马字]。"""
    by: dict[str, set[str]] = {}
    said: dict[str, list[str]] = {}
    for p in posts if len(k) > 1 and not k.isascii() else ():
        for m in _PAIR.finditer(unicodedata.normalize("NFKC", p["text"])):
            n = re.match(r"[^\u3040-\u30ffA-Za-z \t]+|[\u3040-\u30ff]+", m[1])
            if n and _key(n[0]) == k and re.fullmatch(r"[\u3040-\u30ffA-Za-z \t]*", tail := m[1][n.end():]) and not _OFFICIAL.search(m[2]) and not _FAN.search(m[2]):
                by.setdefault(m[2], set()).add(home if str(p["uid"]) == home else str(p["uid"]))
                said.setdefault(m[2], [n[0], tail.strip() if tail.isascii() else ""])
    sure = [a for a, who in by.items() if home in who] or [a for a, who in by.items() if len(who) > 1]
    return [sure[0], *said[sure[0]]] if len(sure) == 1 else []


_BAR = re.compile(r"[ \t]*\|(?=[^\w\n|]*(?:(?:出席|参演|出演|演出|特典|[平终終前]特|电切|飞行|派对|地点|场地)[^|:\n]{0,8}|衣装|服装|时间|日期):)")


def _bars(m) -> str:
    """「出席成员:甲乙+飞行|演出衣装&特典衣装:JK制服|演出时间:18:20-18:40」：转发里把几栏写成一行，一栏一行分开。"""
    return _BAR.sub("\n", m[0]) if len(_BAR.findall(m[0])) > 1 else m[0]


def _last_week(text: str, at: dt.datetime) -> str:
    """「11.28(六)」下面又写「11.22(日)」：照抄上周的，忘了改日子，说的是下一天那个周日。"""
    day = None
    for m in [*re.finditer(r"(?m)^[^\w\n]*(\d{1,2})[./月](\d{1,2})日?[ \t]*\((?:周|星期)?([一二三四五六日天])\)", text)]:
        try:
            d = dt.date(at.year, int(m[1]), int(m[2]))
        except ValueError:
            continue
        if day and d < at.date() and d.weekday() == "一二三四五六日".index(m[3].replace("天", "日")) and 0 <= (d - day).days + 7 <= 2:
            d += dt.timedelta(days=7)
            text = text.replace(m[0], m[0][:m.start(1) - m.start()] + f"{d.month}.{d.day}" + text[m.end(2):m.end()], 1) if text.count(m[0]) == 1 else text
        day = d if d >= at.date() else None
    return text


_ITEM = r"(?:(?:演出|上台|登台|登场|出演|舞台|特典会?|物[贩販]|[平终終前后後]特|本番|表演|活动|开演|入场)(?:时间|時間|地[点點]|位置|场地|場地|服[装裝]|衣[装裝])|(?:出席|参演|出演|演出|参与|登场|到场|飞行)(?:成[员員]|嘉宾|人[员員])|日期|时间|地点|地址|服装|衣装)"
_ITEM_SIGN = re.compile(rf"(?m)^([^\w\n]*{_ITEM})[ \t]*(?:[—–]{{1,3}}|-{{1,3}}|[▶►➤➜➡→⇒»≫>丨]{{1,3}}\ufe0f?|[|｜])[ \t]*(?=[^\s\-—–:：|｜])(?!{_ITEM})")
_ITEM_GAP = re.compile(rf"(?m)^([^\w\n]*(?![^\W\d_]{{0,2}}[服衣]){_ITEM})[ \u3000]+(?=[^\s:：|｜\-—–~])(?!{_ITEM})(?=(?:[^\n:：]|(?<=\d)[:：](?=\d))*$)")
_ITEM_BOX = re.compile(rf"(?m)^([^\w\n【]*)【[ \t]*({_ITEM})[ \t]*】[ \t]*[:：]?[ \t]*(?=[^\s:：【])")
_PLAIN_ITEM = str.maketrans("時間點裝員會販與參見開", "时间点装员会贩与参见开")
_ITEM_WIDE = re.compile(r"(?m)^([^\w\n]*)([\u4e00-\u9fff](?:[ \u3000][\u4e00-\u9fff]){1,4})(?=[ \t]*(?:[:：|]|$))")


_IN_A_LINE = re.compile(r"(?m)^([^\n\d]{0,16}(?:特典会?|[平終终前]特|物[贩販])(?:位置|地[点址點]|场地|区域|时间)[ \t]*[:：]?)[ \t]*(\d{1,2}[:：]\d\d[ \t]*[-~～–—][^\n]*)$")
_SPAN_THERE = re.compile(r"\d{1,2}[:：]\d\d[ \t]*[-~～–—]+[ \t]*\d{1,2}[:：]\d\d[ \t]*[^\s\d:：特\-~～–—][^\n特]*")


def _in_a_line(m: re.Match) -> str:
    """转发时几行压成了一行：「平特位置: 13:20-16:00在某某门外 16:00-18:00某某馆1楼」，一段一行地拆开。每一段都写着在哪才拆。"""
    rows = re.split(r"[ \t]+(?=\d{1,2}[:：]\d\d[ \t]*[-~～–—])", m[2])
    head = re.sub(r"(?:位置|地[点址點]|场地|区域|时间)[ \t]*[:：]?$", "时间:", m[1])
    return "\n".join(head + r for r in rows) if len(rows) > 1 and all(_SPAN_THERE.fullmatch(r) for r in rows) else m[0]


_CROSSED = re.compile(r"(?m)^([^\w\n]*(?:特典会?|物[贩販]|见面会?)(?:时间|時間)[ \t]*[:：|｜][ \t]*)([^\n]{2,40})\n([^\w\n]*(?:特典会?|物[贩販]|见面会?)(?:地[点址點]|位置|场地)[ \t]*[:：|｜][ \t]*)(\d{1,2}[:：][0-5]\d[ \t]*[-~～–—][^\n]*)$")


def _uncrossed(m: re.Match) -> str:
    """「特典时间:某某7F大舞台附近」「特典地点:15:30-17:00+终特」：两行的内容写反了，换过来。"""
    return m[0] if re.search(r"\d[ \t]*[:：点點时時]|[平終终前后後]特|特典|[之以]?[后後前]$|待|未定", m[2]) else f"{m[1]}{m[4]}\n{m[3]}{m[2]}"


def _unnumbered(text: str) -> str:
    """「①26.10.01」「②18:20-18:40」：带圈的编号拿掉，不然换成半角就跟后面的数字连在一起了。「出席成员▶甲乙」「演出时间——14:00」「出 席 成 员:」都当作冒号、连着写的。"""
    text = re.sub(r"(?m)^([^\w\n]*(?:演出|特典會?|特典会|出演|物[販贩]|登台|表演|舞台|見面會?|出席|參與|參演|开演|開演)[&+/、和及與]?(?:特典)?)(時間|地點|服裝|衣裝|成員)(?=[ \t]*[:：|｜])", lambda m: m[0].translate(_PLAIN_ITEM), text)
    text = re.sub(r"(?m)^([^\w\n]*)(?:到场|登场|出勤|登台|上场|出战)成员(?=[ \t]*[:：|｜])", r"\1出席成员", text)
    text = re.sub(r"(?m)^([^\w\n]*)出番(?:时间|時間)?[ \t]*[:：|｜]?[ \t]*(?=\d{1,2}[:：]\d\d)", r"\1演出时间:", text)
    text = re.sub(r"(?m)^([^\w\n]*)见面会?时间[ \t]*[:：|｜][ \t]*(?=(?:平行|[平终終前后]特|终演))", r"\1特典时间:", text)
    text = re.sub(r"(?im)^([^\w\n]*)(?:today.?s?[ ]?)?members?[ \t]*[:：|｜][ \t]*(?=(?:[^\w\s:：@|]\ufe0f?[ \t]*){2,}$)", r"\1出席成员:", text)  # 「MEMBER:💚🩷🩵🤍」
    text = _ITEM_WIDE.sub(lambda m: m[1] + x if re.fullmatch(_ITEM, x := re.sub(r"\s", "", m[2])) else m[0], text)
    text = _ITEM_GAP.sub(r"\1:", _ITEM_SIGN.sub(r"\1:", _ITEM_BOX.sub(r"\1\2:", text)))
    text = re.sub(r"(?<!\d)(?<!\d[:：])(\d{1,2}[:：][0-5]\d)[:：](?=\d{1,2}[:：][0-5]\d(?![\d:：]))", r"\1-", text)  # 「特典时间:16:40:20:40」：横线打成了冒号
    text = re.sub(r"(?m)^([^\w\n]*(?:特典会?|活动|演出)?地[点點])[ \t]*[\u2600-\u27bf\U0001F300-\U0001FAFF]\ufe0f?[ \t]*(?=[^\W_])", r"\1:", text)  # 「地点🎈某某2楼」
    text = _THEN_NOW.sub(_then_now, text)
    if not re.search("变更|更改|调整|改[为到至]|推迟|延后|提前", text):  # 「14:00→14:20」；「时间变更:14:00→14:30」说的是改了
        text = re.sub(r"(?<!\d)(?<!\d[:：])(\d{1,2}[:：]\d\d)[ \t]*[→➡➜▶]\ufe0f?[ \t]*(?=\d{1,2}[:：]\d\d(?!\d))", r"\1-", text)
    text = re.sub(r"(?im)^([^\w\n]*)stage(?:[ ]?time)?[ \t]*[:：|][ \t]*(?=\d{1,2}[:：]\d\d)", r"\1演出时间:", text)
    text = re.sub(r"(\d{1,2}[:：][0-5]\d[ \t]*[-~～–—]+[ \t]*\d{1,2}[:：]0)(?=[^\d\s.…]|[ \t]*\n)", r"\g<1>0", text)  # 「15:30-17:0+终特」：少打了一个零
    text = _CROSSED.sub(_uncrossed, text)
    text = _IN_A_LINE.sub(_in_a_line, text)
    return re.sub(r"(?m)^([^\w\n]*)[\u2460-\u2487\u24f5-\u24fe\u2776-\u2793][ \t]*(?=\d)", r"\1", text)


def _this_week(text: str, at: dt.datetime) -> str:
    """整条只写了星期几：「周六在某某会议中心⏎出席成员:🩷💜」「本周六演出行程。出席成员:甲甲/乙乙」，换成那天的日子。"""
    if _DAY.search(text) or re.search(r"[今明后昨][天日晚]|开售|上架|抽奖|中奖|报名", text) or not re.search(r"(?:出席|出演|参演|参与)成员[ \t]*:", text):
        return text
    heads = [*re.finditer(r"(?m)^[^\w\n]*(?:本|这)?(?:周|星期)([一二三四五六日天])(?=[ \t]*(?:在|的?(?:演出)?(?:行程|情报|预告)|[:|,，。]|$))[ \t]*(?:在[ \t]*)?(?:的?(?:演出)?(?:行程|情报|预告)[ \t]*)?[:|,，。]?", text)]
    if not heads or len({m[1].replace("天", "日") for m in heads}) < len(heads):
        return text
    for m in reversed(heads):
        day = at.date() + dt.timedelta(days=("一二三四五六日".index(m[1].replace("天", "日")) - at.weekday()) % 7)
        text = f"{text[:m.start()]}{day.month}.{day.day}\n{text[m.end():].lstrip(' ')}"
    return re.sub(r"(?m)(?<=[^\n])((?:出席|出演|参演|参与)成员[ \t]*:[^\n。]*)。", r"\n\1\n", re.sub(r"(?m)^((?:出席|出演|参演|参与)成员[ \t]*:[^\n。]*)。(?=[^\n])", r"\1\n", text))


def _now_and_next(text: str, at: dt.datetime) -> str:
    """「因个人行程原因@莫莫_甲团 今日与明日特典都到20:30结束」：一句话说的是今明两天，一天写一遍。"""
    if len(text) > 140 or _DAY.search(text) or not (m := re.search(r"今(?:[日天][ \t]*[与和、&及/+][ \t]*)?明(?:两?[日天])(?:的|都|均)*", text)) or not re.search(r"特典|[平終终前后後]特|缺席|不参[与加]|出席", text):
        return text
    body = re.sub(r"(?<=特典)[都均]|(?<=特典会)[都均]", "", text[:m.start()] + text[m.end():]).strip()
    return "\n".join(f"{d.month}.{d.day}\n{body}" for d in (at.date(), at.date() + dt.timedelta(days=1)))


def _small_note(text: str, at: dt.datetime) -> str:
    """一条很短的特典通知：「平行特典在某某处⏎时间16:30-18:00」「📍某某5F(终特B)⏎⏰20:30~22:00」，写着的时段就是特典；「特典会已开始⏎⏰16:00」，还没到的那个钟点是几点结束。"""
    bare = re.sub(r"网页链接|#[^#\n]+#|@\S+|\S+的微博视频", "", text)
    if len(bare) > 160 or len([1 for l in bare.split("\n") if l.strip()]) > 6 or re.search(r"演出|上台|舞台|登台|表演|公演|开演|本番|[入开]场|时间表|电切|打歌|出番|生日|生诞|抽|售|明[日天]|live", bare, re.I):
        return text
    says = re.sub(r"(?:不|无|没有|没|未)[^\n,，。\d]{0,6}(?:特典|[平終终前后後]特)[^\n,，。]*", "", bare)
    kinds = {k[0].replace("終", "终").replace("后", "终").replace("後", "终") for k in re.findall(r"平行特典|[平終终前后後]特", says)}
    if not kinds and "特典" not in says:
        return text
    word, clocks = f"{[*kinds][0]}特" if len(kinds) == 1 else "特典", re.findall(r"(?<!\d)(?<!\d:)\d{1,2}:[0-5]\d(?!\d|:\d|[ \t]*[以之]?[后後前])", bare)
    if len(clocks) == 2 and len(kinds) < 2:
        text = re.sub(r"(?m)^[^\w\n]*(\d{1,2}:[0-5]\d[ \t]*[-~–—]+[ \t]*\d{1,2}:[0-5]\d)[ \t]+([^\n\d:]{2,12}?)[ \t,，]+(?:今[日天])?(?:特典会?|[平終终前后後]特)[^\w\n]*$", rf"{word}时间:\1\n特典地点:\2", text)  # 「18:30-20:30 场外 平特!」
        text = re.sub(r"(?m)^(?![^\n]*特)[^\w\n]*(?:时间)?[ \t]*:?[ \t]*(?=\d{1,2}:[0-5]\d[ \t]*[-~–—]+[ \t]*\d{1,2}:[0-5]\d)", f"{word}时间:", text)
        if f"{word}时间:" in text:
            text = re.sub(r"(?m)^[^\w\n]*[📍📌🚩][^\w\n]*([^\n():]{2,16}?)[ \t]*\((?:平行特典|[平終终前后後]特)[ \t]*([A-Za-z]?\d{0,2})(区?)\)[ \t]*$", lambda m: f"特典地点:{m[1]}{' ' + m[2].upper() + '区' if m[2] else ''}", text)  # 「📍某某·5F (终特B)」
            text = re.sub(r"(?m)^([^\w\n]*)(地[点址]|位置)(?=[ \t]*:)", r"\1特典\2", text)
    if len(clocks) == 1 and re.search(rf"特(?:典会?)?(?:现在|现已|已经|已|正式)*开始[了啦咯喽]?[^\w\n]*(?:{clocks[0]}|\n|$)", says):
        h, m = map(int, clocks[0].split(":"))
        if 25 <= (h * 60 + m - at.hour * 60 - at.minute) % 1440 <= 240:
            return re.sub(rf"(?m)(?:^[^\w\n]*(?:特典(?:会)?)?(?:时间)?[ \t]*:?|(?<=开始)[了啦咯喽]?[^\w\n]*)[ \t]*{clocks[0]}(?=[^\w\n]*(?:$|[ \t]\S+的微博视频|[ \t]+[^\s·]{{2,4}}·))", lambda x: ("" if x.start() == 0 or text[x.start() - 1] == "\n" else "\n") + f"{word}至{clocks[0]}结束", text)  # 「特典会开始啦!」下一行「特典时间:16:15」，或同一行「开始啦——💜18:00 北京·某某」
    return text


def _even(text: str, at: dt.datetime) -> str:
    """两种读法先做的整理：全角换半角，「〜」当「~」；「12.25-27」下面只写几号的「25❤️💛」「28出席:❤️」，补上月份。"""
    text = unicodedata.normalize("NFKC", _same_hours(unicodedata.normalize("NFKC", tighten(_unnumbered(text))))).replace("﹕", ":").replace("∶", ":").replace("\u301c", "~").replace("〖", "【").replace("〗", "】")
    text = _small_note(_now_and_next(_this_week(text, at), at), at)
    text = re.sub(r"❥[\ufe0e\ufe0f]?", " ", text)  # 花样，不是谁的颜色
    text = re.sub(rf"(?m)^[^\w\n]*(?:预约|预售|[贩販]售|报名|购买|下单|征集)(?:截止|结束)(?:时间|日期)?[^\w\n]*(?:20\d\d[./年-])?{_MD}[^\n]*$", "", text)  # 「【预约截止时间】 12.11 18:00」：不是哪天演出
    text = re.sub(r"(?m)^[^\n|]*\|[^\n]*$", _bars, text)
    text = _last_week(_by_the_clock(_day_one_two(_day_marks(text), at), at), at)
    text = re.sub(r"(?m)^([^\w\n]*)[(\[【][1-4][)\]】][ \t]*(?=\d{1,2}:\d\d|本番|SP\b|[^\W\d][^\n:]{0,12}:)", r"\1", text)  # 「特典时间:」下面「(1)12:30-14:00」「(2)16:00-17:30」：只是编号
    text = re.sub(r"[ \t]*「(?:演出)?(?:服装|衣装)[ \t]*:?[ \t]*([^」\n]{1,16})」", r"\n衣装:\1\n", text)  # 「(演出 18:45-19:00)「服装银」(平特19:20-20:50)」
    text = _TYPO.sub(lambda m: f"{m[1]}{int(m[2]) - 1:02d}:{m[3]}{m[4]}" if 10 <= int(m[5]) * 60 + int(m[6]) - int(m[2]) * 60 - int(m[3]) + 60 < 60 else m[0], text)
    said = set(_BULLET.findall(text))
    if bullets := {c for c, _ in said if len({k for x, k in said if x == c}) > 2}:  # 「⌖ 演出时间」「⌖ 出演成员」「⌖ 演出服装」：每一栏都用的项目符号，不是谁的记号
        text = _BULLET.sub(lambda m: "" if m[1] in bullets else m[0], text)
    text = re.sub(r"(?m)^([^\w\n]*)([演特电])[ \t]*[:|](?=[ \t]*\d{1,2}[:.]\d\d)", lambda m: f"{m[1]}{ {'演': '演出', '特': '特典', '电': '电切'}[m[2]] }:".replace(" ", ""), text)  # 「演:15:40-16:00」「特:17:40-19:10」
    text = _reword(_without_hers(_BY_THEN.sub(r"\1", text)))
    if re.search(r"本[周日场]出勤", text) and not re.search(r"(?:出席|参演|出演|出勤)(?:成员|人员|名单)|(?:出席|出演|出勤)[ \t]*:|全员", text) and len({m[0] for m in _DAY.finditer(text)}) == 1:
        text = _ON_DUTY.sub(lambda m: "出席成员:" + " ".join(m[0].split()) + "\n", text, count=1)
    text = _OWN_WORD.sub(_own_word, _PERK_BELOW.sub(r"\1:", _BARE_DRESS.sub(r"\1\2:", _BARE_LABEL.sub(r"\1\2:", text))))
    text = _LONG_SPAN.sub(lambda m: f"{int(m[2])}.{int(m[3])}-{int(m[4])}.{int(m[5])} ", text)
    text = re.sub(r"(?m)(?<![\d\-])((?:20)?2\d)-(0?[1-9]|1[0-2])-(3[01]|[12]\d|0?[1-9])(?=\s*(?:\([^)\n]{1,5}\)|(?:星期|周).)?\s*$)", r"\1.\2.\3", text)  # 「Date/时间:26-12-31」单独一行；「特典时间:2027-1-1 00:00-02:00」说的是零点以后
    text = re.sub(r"(?<=\d) :(?=\d\d)", ":", _ICON_THEN.sub(r"\1:", text))  # 「20 :10」；「特典时间⏰:」
    line = rf"(?m)[ \t]*(\d{{1,2}}:\d\d\s*[-~–—]\s*\d{{1,2}}:\d\d)[ \t]*\|[ \t]*({_ICON})[ \t]*([^\W\d][^\n:|@]{{1,14}}?)[ \t]*$"
    if len(rows := re.findall(line, text)) > 1 and len({a for _, a, _ in rows}) == 1 and any(_CLOTHES.search(b) or b.endswith("主题") for *_, b in rows):  # 「15:40-16:00|🪶 小羊主题私服」，每天一行，都是这个图标：几点上台、穿什么
        text = re.sub(line, r"\n演出时间:\1\n衣装:\3", text)
        text = re.sub(rf"(?m)(?<=\S)[ \t]*\|[ \t]*{re.escape(rows[0][1])}[ \t]*([^\W\d][^\n:|@]{{1,14}}?)[ \t]*$", r"\n衣装:\1", text)  # 有一天还没写几点「12.27 MAO|🪶 Cla系衣装」
        text = re.sub(r"(?m)^[^\w\n]*[✒✏🖋🖊📝][^\w\n]*(?=\d{1,2}:\d\d\s*[-~–—]\s*\d{1,2}:\d\d)", "特典时间:", text)
    text = re.sub(r"(\d{1,2}:\d\d\s*[-~–—]\s*\d{1,2}:\d\d)[ \t]*[&、][ \t]*(\d{1,2}:\d\d\s*[-~–—]\s*\d{1,2}:\d\d)[ \t]*([\[(【]\s*前特?[^\])】\n]{0,8}[\])】])", r"\1\3 & \2\3", text)  # 「22:15-23:45 & 24:30-25:30[前特J]」：后一段是前特，前一段更是
    text = re.sub(r"(?<![\u4e00-\u9fff])([平終终前后後]特)(?:时间)?(?:待[定公]|未定)[^\w\n]{0,3}(?=[平終终前后後]特(\W{0,3}\d)?)", lambda m: f"{m[1]}{'待定' + chr(10) if m[2] else '+'}", text)  # 「特典时间:平特待定➕终特」
    text = re.sub("[◢◣◤◥]", "-", text)  # 「◢◤◢◤◢◤」：分隔线
    text = re.sub(r"特点(?=(?:会|服装|衣装|时间|区域|地点|位置))", "特典", short_day(text))  # 「特点时间1500~1700」：打错的字
    if (m := _SIGNED.search(text)) and re.search(r"[今明][日天晚]|本[日场]", text[:m.start()]) and not _DAY.search(text[:m.start()]) and (d := _DAY.search(text, m.start())) and _date(d, at) == at.date():
        text = text[:m.start()]  # 「某某因身体原因,无法参加今日的活动。」最后一行署名底下的「2026.12.31」：是哪天写的，不是另起一天
    if not _DAY.search(text):  # 「2026年的最后一天也和我们一起度过吧」：全文没有别的日期，说的就是 12 月 31 日
        text = re.sub(r"(?:(20\d\d)\s*年?|今年)的?最后一(?:天|[夜晚](?!的?[^\w\n]*歌))|(?<![\w])跨年(?:夜|当晚|演出(?:情报|安排|信息))", lambda m: f" {m[1] or at.year}.12.31 " if m[1] or at.month > 10 else m[0], text, count=1)
        text = re.sub(r"(?:(20\d\d)\s*年?|新年)的?第一天", lambda m: f" {m[1] or at.year + (at.month > 6)}.1.1 ", text, count=1) if not _DAY.search(text) else text
        if at.hour > 5 and not re.search(r"[今本昨后][天日晚]|当天", text) and not _DAY.search(text):  # 「明日活动行程如下图」下面写着几点上台、几点特典、谁来
            text = re.sub(r"(?mi)^([^\w\n]*)明[天日晚]的?(?=[^\w\n]*(?:的|在|[A-Za-z\u4e00-\u9fff]{0,4})?(?:活动|行程|演出|公演|情报|信息|安排|特典|平特|live))", lambda m: f"{m[1]}{(d := at + dt.timedelta(days=1)).month}.{d.day} ", text, count=1)
    if (m := re.search(rf"截止?(?:时间)?[至到]?\W{{0,2}}(?:20\d\d[年.])?({_MD})\W{{0,3}}(\d{{1,2}}):(\d\d)", text)) and len(_DAY.findall(text)) == 1 and (x := re.search(r"(?m)^\W*(?:演出|上台|出演)(?:时间)?\W{1,3}(\d{1,2}):(\d\d)", text)) and 0 <= int(x[1]) * 60 + int(x[2]) - int(m[2]) * 60 - int(m[3]) <= 360:  # 「演出时间:16:30」「电切截止至12月26日14:00」，没写是哪天：上台前才截止，就是那一天
        text = f"{m[1]}\n{text}"
    text = re.sub(r"(?m)(@[\w·\-]+[^\n@\d]{0,8}?)(?:🎂|🥚|🐣|诞生日|生日)\s*:?\s*(?:1[0-2]|0?[1-9])\s*[./月]\s*(?:3[01]|[12]\d|0?[1-9])\s*日?(?=\s*$)", r"\1", text)  # 成员表上「@某某 🎂01.19」：生日，不是哪一场
    text = re.sub(r"(?<!\d)(20\d\d\.(?:1[0-2]|0?[1-9])):(?=[0-3]\d(?![\d:]))", r"\1.", text)  # 「2026.12:19」
    text = re.sub(r"(?m)^[^\n\d:]{0,16}?(1[0-2]|0?[1-9])(?:\.|(?<=\d\d)(?=\d\d(?!\d)))(3[01]|[012]?\d)[ \t]*特典(?:会)?(?:时间|安排)?[^\w\n]*\n[^\w\n]*(\d{1,2}:?\d\d[ \t]*[-~–—][ \t]*\d{1,2}:?\d\d)[^\w\n]*$(?:\n[^\w\n]*([平終终前后後]特)[ \t]*(场[内外][^\s,，。]{0,6}|[A-Z]\d{0,2}[区桌]?)[^\w\n]*$)?", lambda m: f"{int(m[1])}.{int(m[2])}\n特典时间:{m[3]}" + (f"({m[4]} {m[5]})" if m[4] else ""), text)  # 「某团1231特典」下一行「2000 - 2200」，再下一行「平特场外C桌」
    text = re.sub(r"[\[【](0[1-9]|1[0-2])([0-2]\d|3[01])[\]】]", r"\1月\2日", text)  # 「[1226]」
    if len(rows := [m for m in re.finditer(r"(?m)^[ \t]*(0[1-9]|1[0-2])([0-2]\d|3[01])[ \t]*$", text) if (x := _date(_DAY.search(f"{int(m[1])}.{int(m[2])}"), at)) and 0 <= (x - at.date()).days < 14]) > 1:  # 「1031」「1101」各占一行
        for m in rows[::-1]:
            text = f"{text[:m.start()]}{int(m[1])}.{int(m[2])}{text[m.end():]}"
    if not _DAY.search(text) and re.search(r"(?:演出|特典)(?:会|时间)", text):  # 「本周活动」下面「24日」「25日」各占一行，没写几月
        near = {(x := at.date() + dt.timedelta(days=i)).day: x for i in range(10)}
        text = re.sub(r"(?m)^([^\w\n]*)(3[01]|[12]\d|0?[1-9])[日号](?=[ \t]*(?:\([^()\n]{1,4}\)|(?:周|星期)[\u4e00-\u9fff])?[^\w\n]*$)", lambda m: f"{m[1]}{x.month}.{x.day}" if (x := near.get(int(m[2]))) else m[0], text)
    text = _two_days(text, at)
    days = {int(d): m[1] for m in _SPAN.finditer(text) if 0 < int(m[4]) - int(m[3]) < 7 for d in range(int(m[3]), int(m[4]) + 1)}
    rows = [m for m in _ROW_DAY.finditer(text) if int(m[2]) in days or m[4] or m[3] and re.match(rf"\s*{_HEART}", text[m.end():])]
    if len({m[2] for m in rows if not m[4]}) < 2:
        rows = [m for m in rows if m[4]]
    for m in rows[::-1]:
        mon = days.get(int(m[2])) or next((x.month for i in range(11) if (x := at.date() + dt.timedelta(days=i)).day == int(m[2])), None)
        if mon:
            text = f"{text[:m.end(1)]}{mon}.{int(m[2])} {text[m.end():]}"
    if not _DAY.search(text) and not re.search(r"[今明昨][日天晚]|当[日天]", text) and len({*(w := re.findall(r"(?<!每)本?周([一二三四五六日天])(?![一二三四五六日天期边\d])", text))}) == 1 and "本周" + w[0] in text and (n := "一二三四五六日天".index(w[0]) % 7 if w[0] != "天" else 6) >= at.weekday():  # 「本周五特典活动于21:55-22:55在某处」：周四发的，说的是第二天
        d = at + dt.timedelta(days=n - at.weekday())
        text = text.replace("本周" + w[0], f"{d.month}.{d.day} ", 1)
    return re.sub(rf"(?m)^([^\w\n]*(?:20\d\d[年.])?{_MD}日?(?:[ \t]*\([^()\n]{{1,4}}\))?)[ \t]*(?:出席|参演|出演)[ \t]*(?=(?:{_HEART}\ufe0f?[ \t]*)+(?:[+➕]|[^\w\n]*$))", r"\1\n出席成员:", text)  # 「11.28出席❤️💙」


_WEEK = re.compile(r"[ \t]*[【\[(]?[ \t]*(?:周|星期)(六|日|天)[ \t]*[】\])]?[ \t]*:?[ \t]*")
_TWO_DATES = re.compile(rf"^\W*(?:日期|时间|(?:演出|活动)日期)\s*:\s*((?:20\d\d[年.])?{_MD})\s*[;；]\s*((?:20\d\d[年.])?{_MD})\W*$")


def _two_days(text: str, at: dt.datetime) -> str:
    """两天写成一份的，拆成一天一段：「【1.2-3】时间:【周六】17:50-18:10【周日】16:10-16:30」；「日期:1.2;1.3」「演出时间:14:00-14:20;13:20-13:40」。"""
    lines = text.split("\n")
    if (i := next((i for i, l in enumerate(lines) if _TWO_DATES.match(l)), None)) is not None and not _DAY.search("\n".join(lines[i + 1:])):
        halves = [re.split(r"[ \t]*[;；][ \t]*", l) if re.search(r"\S[;；][ \t]*\S", l) and len(re.findall("[;；]", l)) == 1 else None for l in lines[i + 1:]]
        if any(h and re.search(r"\d:\d\d", h[0]) and re.search(r"\d:\d\d", h[1]) for h in halves):
            out = [*lines[:i]]
            for k, day in enumerate(_TWO_DATES.match(lines[i]).groups()):
                out += ["", day]
                for l, h in zip(lines[i + 1:], halves):
                    head, colon, rest = l.partition(":")
                    out.append(l if not h else re.sub(r"(?i)(^|:)[ \t]*day[ \t]*\d[ \t]*", r"\1", (f"{head}:" if k else "") + h[k] if colon else h[k]))
            return "\n".join(out)
    marked = [i for i, l in enumerate(lines) if _WEEK.search(l)]
    if len(marked) < 2 or not (when := [(i, m) for i, l in enumerate(lines) for m in (*_SPAN.finditer(l), *_DAY.finditer(l))]) or len({i for i, _ in when}) != 1 or when[0][0] > marked[0]:
        return text
    top = when[0][0]
    if not (span := _SPAN.search(lines[top])) or int(span[4]) - int(span[3]) != 1 or not (first := _date(_DAY.search(f"{span[1]}{span[2]}{span[3]}"), at)) or first.weekday() != 5:
        return text
    out = lines[:top]
    for name, day in (("六", first), ("日天", first + dt.timedelta(days=1))):
        out += ["", f"{day.month}.{day.day}"]
        label = ""
        for l in lines[top + 1:]:
            if not (cuts := [*_WEEK.finditer(l)]):
                out.append(l)
                label = ""
                continue
            head = l[:cuts[0].start()]
            label = head if head.strip() else label
            for m, end in zip(cuts, [*(m.start() for m in cuts[1:]), len(l)]):
                if m[1] in name:
                    out.append(label + l[m.end():end])
                    break
            else:
                out += [head] if re.search(rf"\w|{_HEART}", head) and not head.rstrip().endswith(":") else []
    return "\n".join(out)


_HER_DAY = re.compile(r"参演\s*@?([^\W\d_][\w·]{0,11}?)\s*的?(?:生日|生诞)\s*(?:sp|special)", re.I)  # 「本场💜参演莫莫生日sp环节」：这一场有她的生诞环节
_SOME_PERK = re.compile(r"\s*(?:本场|当天|当日|今[日天晚])?[仅只]能?参[与加]\s*(?P<t>团切|团体合影)|\s*(?:本场|当天|当日|今[日天晚])?[仅只]能?(?:参[与加]|出席)?\s*(?P<k>平行特典|平特|前特|[终終][演]?[后後]?特|[后後]特)(?:典)?(?:会|环节|部分)?(?!\s*[和与及&、+/])|\s*的?特典会?[将会]*[于在]\s*(?P<a>\d{1,2}:\d{2})\s*(?:[之以]?前)?\s*(?:提前)?结束|\s*(?:今[日天晚]|本场|当[日天])?[将会]*[于在]?\s*(?P<b>\d{1,2}:\d{2})\s*(?:[之以]?前)?\s*(?:提前)?(?:结束|终止)[平終终]?特(?:典会?)?|\s*(?:在[^\s\d,，。:]{2,16}的|的)?[仅只]?(?:特典会?|[平終终]特)(?:时间)?(?:[仅只]?[到至]|截[止至]?[到至]?)\s*(?P<c>\d{1,2}:\d{2})|\s*的?特典(?:会|时间)[仅只]?[为是]\s*\d{1,2}:\d{2}\s*[-~–—]+\s*(?P<d>\d{1,2}:\d{2})|\s*[仅只](?:参[与加]|出席)?[到至]\s*(?P<e>\d{1,2}:\d{2})(?=\s*(?:[)），,。;；!！]|$))|\s*(?:今[日天晚])?(?:因[^\s,，。:]{0,10}?)?[仅只](?:参[与加])?特典\s*(?P<n>\d{2,3})\s*分钟")
_ELSE = re.compile(r"\s*[仅只](?:参[与加]|在|出席)?\s*[「『【《\[“\"]\s*@?([^「」『』【】《》\[\]“”\"\n]{2,24})\s*[」』】》\]”\"]\s*的?特典")
_ELSE_BARE = re.compile(r"\s*[仅只](?:参[与加]|出席)\s*(?![本我当今该此前平终終后後第全部线團团])@?([^\W\d_][^\s\d,，。;；!！:()「」『』【】场轮部段次]{2,15}?)的?特典会")
_FOLLOW = re.compile(r"\s*的?\s*特典会?\s*(?:跟随|跟着)\s*@?([^\s()（）,，、。;；:]{2,24}?)(?=(?:一起|进行|走)?\s*(?:[()（）,，、。;；]|$))")
_CLOTHES = re.compile(r"[服装裙衫衣袍恤]|cos|制服|造型|女仆|搭|jk", re.I)


def _long_perk(text: str) -> bool:
    """只写了「特典|16:00-19:00」没说平特终特、又有两小时以上的：平特接着终特。"""
    return any((int(m[3]) * 60 + int(m[4]) - int(m[1]) * 60 - int(m[2])) % 1440 >= 120 for m in re.finditer(r"特典(?:会|时间)*\W{1,4}(\d{1,2}):(\d\d)\s*[-~–—]+\s*(\d{1,2}):(\d\d)", text))


def _these(s: str, crew: list[dict], mine: set[str]) -> list[str]:
    """「*莫莫、琉璃仅参与…」前面连着写的几位是谁：从紧挨着的那位往前数，到认不出的为止。"""
    out, one = [], lambda w: _find(split(re.sub(r"^\W*(?:因为?|由于)[^,，。\n]{0,8}?(?:原因|安排|冲突|问题)|^\W*(?:注\W+)?(?:" + _MD + r"日?[ \t]*)?(?:本[场日]|今[日天晚]的?)?(?:演出|支援|飞行|兼任)?(?:成员|队员|嘉宾)?", "", w), mine)[0].strip("-_ "), crew)
    while m := re.search(r"([^\s、/&+,，。!！;；*@:「」]{1,40})\s*$", s):
        some = [one(w) for w in re.split("[和与及]", m[1]) if w]
        if not all(some := some if len(some) > 1 and all(some) else [one(m[1])]):
            break
        out += [x["u"] for x in some]
        if not re.search(r"[、/&+]\s*@?\s*$|@\S+\s*@$", s[:m.start()]):  # 「@莫莫 @琉璃」也是连着写的
            break
        s = re.sub(r"[、/&+]?\s*@?\s*$", "", s[:m.start()])
    return out


_REASON = re.compile(r"\s*(?:本[场次日]|[当今][天日晚])?(?:(?:因为?|由于)[^,，。:;；\n@]{0,20}|会?(?:晚到|迟到|早退|提前离[场开]))[,，]?\s*$")


def _whose_word(before: str, crew: list[dict], mine: set[str]) -> list[str]:
    """「……不参与特典」前面说的是谁：「莫莫本场由于个人行程安排冲突,」；「特典时间:16:50-19:20(因行程原因莫莫&琉璃」只看括号里的。"""
    if before.count("(") > before.count(")"):
        head, _, inner = before.rpartition("(")
        before = inner if re.search(rf"\w|{_HEART}", inner) else re.split(r"[\s、,，/]+", head.strip())[-1]  # 「@琉璃_甲团 (不参与特典)」：紧挨着括号的那位
    if (hs := re.findall(_HEART, before)) and not re.search(r"\w", before):  # 「(💙今日21:00结束平特)」「❤️💛不参与特典」：只画着爱心
        return [m["u"] for m in some] if all(some := [_by_heart(h, crew) for h in hs]) else []
    return _these(before, crew, mine) or _these(_REASON.sub("", before), crew, mine)


_OWN_LABEL = re.compile(r"(?m)^\W*(?!出席|出勤|出行|出演|参演|登场|出场|演出|到场|参加|参与|飞行|客演|助演|兼任|支援|常驻|特邀|邀请|外派|缺席|请假|休演|暂休|毕业|离团|退[出团]|前成员|研[修究]|练习|预备|候补|正式|现役|在籍|公开|新增|新|原|旧|团队|全体|其他|其余|剩余|未|不|限定|[平终前后]特|特典|电切|宿题|作业|主题|合影|默契|生日|生诞|寿星|记录|出镜|[中获开]奖|工作|演职)[\u4e00-\u9fff]{1,4}成员\s*[::|]\s*(\S.*)$")  # 「沙龙成员:🩷🤍」「振翼成员:甲 乙」：团里自己的叫法，后面全是自己人才算


_ONLY_ON = re.compile(rf"(@[\w·\-]+|(?<![\w·\-])[\w·\-]+)[ \t\ufe0f]*(?:{_HEART}\ufe0f?[ \t]*)?\([ \t]*(?:(?:仅|只)[ \t]*((?:{_DAY.pattern}|[、,，/&和 ])+)日?[ \t]*(?:出席|出演|参演|参加|参与|到场|在场)?|((?:{_DAY.pattern}|[、,，/&和 ])+)日?[ \t]*(?:仅|限定|出席|出演|参演|参加|参与|到场|在场)+)[ \t]*\)")  # 「@某某 (1.1出席)」：几天共用的名单里，她只来那一天
_HER_ONLY = re.compile(rf"\([ \t]*([^\W\d][\w·]{{0,11}})[ \t\ufe0f]*(?:{_HEART}\ufe0f?[ \t]*)?[仅只](?:出席|参加|参与|参演)[ \t]*(3[01]|[12]?\d)[日号][ \t]*\)")  # 「(莫莫💜仅出席21日)」单独一行
_NTH_WEAR = re.compile(rf"(?im)^\W*{_DRESS}[ \t]*:?[ \t]*(?=day[ \t]*1(?!\d))((?:[ \t,，;；、/|·\W]*\n?[ \t\W]*day[ \t]*\d(?!\d)[^\n]*?(?=day[ \t]*\d|\n|$)){{2,5}})")  # 「服装主题:day1『甲』⏎day2『乙』」


def _only_on(text: str, at: dt.datetime, crew: list[dict]) -> tuple[str, dict[str, set]]:
    """名字后面括号里写着只来哪天的：把括号去掉，免得日期被当成另起一天；记下她来的是哪几天。"""
    only: dict[str, set] = {}

    def note(m: re.Match) -> str:
        if not (her := _find(m[1].lstrip("@"), crew)) or not (when := {x.isoformat() for d in _DAY.finditer(m[0][len(m[1]):]) if (x := _date(d, at))}):
            return m[0]
        only.setdefault(her["u"], set()).update(when)
        return m[1]
    said = {x.day: x for d in _DAY.finditer(text) if (x := _date(d, at))}
    text = _HER_ONLY.sub(lambda m: f"{m[1]}({said[int(m[2])].month}.{int(m[2])}出席)" if int(m[2]) in said else m[0], text)
    return _ONLY_ON.sub(note, text), only


def _nth_wear(text: str, at: dt.datetime) -> tuple[str, dict[str, str]]:
    """「服装主题:day1『甲』⏎day2『乙』」：day1、day2 是几号，看正文里「Day 1」那一段写的日期；没有分段的，按先后数。"""
    if not (m := _NTH_WEAR.search(text)):
        return text, {}
    rest = text[:m.start()] + text[m.end():]
    says = {int(x[1]): w for x in re.finditer(r"(?is)day[ \t]*(\d)(.*?)(?=day[ \t]*\d|$)", m[1]) if (w := _dress(re.sub(r"^[\s:·\-]+|[\s,，;；、/|]+$", "", x[2])))}
    heads = [x for x in re.finditer(r"(?im)^\W*day[ \t]*(\d)(?!\d)", rest)]
    when = {int(h[1]): x for h, z in zip(heads, [*(h.start() for h in heads[1:]), len(rest)]) if (d := _DAY.search(rest, h.end(), z)) and (x := _date(d, at))}
    if not {*says} <= {*when}:
        flat = _SPAN.sub(lambda m: " ".join(f"{m[1]}{m[2]}{d}" for d in range(int(m[3]), int(m[4]) + 1)) if 0 < int(m[4]) - int(m[3]) < 4 else m[0], rest)  # 「12.19-20」
        days = sorted({x for d in _DAY.finditer(flat) if (x := _date(d, at)) and -2 <= (x - at.date()).days <= 40})
        when = dict(enumerate(days, 1)) if len(days) == len(says) else {}
    return (rest, {when[k].isoformat(): w for k, w in says.items()}) if {*says} <= {*when} else (text, {})


_MUTE = re.compile(r"(?m)^[^\n]*?(?:嘉宾|飞行|支援)[^\n]*?[仅只](?:参[加与])?(?:演出|上台)(?:环节)?[,， ]*(?:不|无|没有)[^\s\d,，。]{0,4}特典[^\n]*$")


_THEN_OFF = r"\W*(?:现|故|因此|所以|目前|特此?|[需将会要]|暂时?|先|向[^\s,，]{0,4})*(?:请假|缺席|无法(?:出席|参加|出演|到场))"
_PERK_FIRST = re.compile(r"([平終终后後前]特)(?:典会?)?[ \t,，]*([^\W\d_][\w·]{0,11}?)[将会]?(不参[加与])(?=\W|$)")  # 「今晚终特莫莫不参加」
_WAIT_SEE = re.compile(r"(?<=[。;；])[^。;；\n]*(?:视|看|根据)[^。;；\n]*(?:再[定议决]|是否|而定)[^。;；\n]*")


_BY_MARK = re.compile(rf"(?m)^([^\w\n]*(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员))[ \t]*((?:{_ICON}[ \t]*){{2,}})(?=\||$)")
_ROW_MARKS = re.compile(rf"^\W*(?:20\d\d\s*[年./-]\s*)?(?:1[0-2]|0?[1-9])\s*[月./]\s*(?:3[01]|[12]\d|0?[1-9])(?!\d)日?[^\n:@🎂\d][^\n:@🎂()]{{0,24}}[(「『【\[][ \t]*((?:{_ICON}[ \t]*)+)[)」』】\]]\s*$")


def _ours(hues: set[str], tint: set[str]) -> bool:
    """这几颗心是不是这个团的：都对得上；或者认识的几位都在、只多出一种颜色，那是还没找到账号的一位。"""
    twin = {"蓝": "水", "水": "蓝"}  # 水色那位写成 💙，蓝色那位写成 🩵
    hues = {twin[h] if h in twin and h not in tint and twin[h] in tint - hues else h for h in hues}
    return hues <= tint or 1 < len(tint) == len(hues) - 1 and tint < hues


def _own_marks(s: str, crew: list[dict], some: bool = False) -> list[str]:
    """这一串是不是各人自己的小图标：有一个对不上谁，就都不算。some：行程表里「1.9郑州『🍚🍫🦈』」，对上的过半就算，剩下的是还没介绍的新人。"""
    own = {x for m in crew for x in (m.get("s"), *re.findall(_ICON, m.get("k") or "")) if x}
    got = [x.replace("\ufe0f", "") for x in re.findall(_ICON, s)]
    if len({*got}) != len(got):
        return []
    return got if {*got} <= own else hers if some and len(hers := [x for x in got if x in own]) > max(1, len(got) / 2) else []


_DAY_MARKS = re.compile(rf"(?m)^([^\w\n]*(?:20\d\d[年.])?{_MD}日?[号號]?)[ \t]*(?:出席)?((?:{_ICON}[ \t]*){{2,}})$")
_BARE_MARKS = re.compile(rf"(?m)^([^\w\n]*(?:3[01]|[12]\d|0?[1-9])[日号號])[ \t]*((?:{_ICON}[ \t]*){{2,}})$")  # 「28號🧿🩸」


def _marked(text: str, crew: list[dict]) -> str:
    """「参与成员🐧🪼🐬|特典时间…」：标签后面直接跟着小图标，少一个冒号；「11.22號🧿🩸」单独一行。"""
    text = _DAY_MARKS.sub(lambda m: f"{m[1]}\n出席成员:{m[2]}" if _own_marks(m[2], crew) else m[0], text)
    return _BY_MARK.sub(lambda m: f"{m[1]}:{m[2]}" if _own_marks(m[2], crew) else m[0], text)


def _told_above(text: str, crew: list[dict]) -> str:
    """「莫莫因身体抱恙,已住院。」后一句（或者下一行）「现先请假31日和1日。2日、3日视恢复情况再定」：请假的是前面说的那位；再定的那两天不算。"""
    text = _PERK_FIRST.sub(lambda m: f"{m[2]}{m[3]}{m[1]}" if _find(m[2], crew) else m[0], text)
    lines = text.split("\n")
    for i, l in enumerate(lines):
        up = lines[i - 1] if i and re.match(_THEN_OFF, l) else l if re.search("。" + _THEN_OFF, l) else ""
        if up and not _OUT.search(up if up is not l else l.partition("。")[0]) and re.search(r"因|由于|抱恙|受伤|生病|发烧|住院|不适", up) and any(len(_key(k)) > 1 and _key(k) in _key(up) for m in crew for k in (m["n"], m["a"])):
            k = re.search("。" + _THEN_OFF, l).start() if up is l else 0
            lines[i] = l[:k].replace("。", ",") + "," + l[k + 1:] if up is l else re.sub(r"[。\s]+$", "", up).replace("。", ",") + "," + re.sub(r"^\W+", "", l)
            lines[i] = _WAIT_SEE.sub("", lines[i])
            if up is not l:
                lines[i - 1] = ""
    return "\n".join(lines)


_SOONER = re.compile(r"(?m)[ \t]*(?:特典(?:会|时间)*|[平終终前后後]特)?[将会]*提前[ \t]*(半个?小时|[一1]个?小时|[两2]个?小时|\d{2}[ \t]*(?:分钟?|min))[ \t]*结束(?:特典会?)?(?=[^\w\n]*$)")
_LEAVES = re.compile(r"[于在]\s*\d{1,2}:\d\d\s*(?:提前)?结束特典|[仅只]特典?[到至]\s*\d{1,2}:\d\d|特典会?[将会]*[于在]\s*\d{1,2}:\d\d\s*(?:提前)?结束")


def _sooner(text: str) -> str:
    """「特典时间:14:00-16:00」下面「*🩵莫莫因个人行程特典时间提前一小时结束」：她到 15:00。"""
    def till(m: re.Match) -> str:
        ends = re.findall(r"(?:特|时间)[^\n]*?\d{1,2}:\d\d\s*[-~–—]+\s*(\d{1,2}):(\d\d)", text[:m.start()])
        if not ends or not re.search(r"\w", text[text.rfind("\n", 0, m.start()) + 1:m.start()]):
            return m[0]
        less = 30 if m[1][0] == "半" else 60 if m[1][0] in "一1" and "时" in m[1] else 120 if "时" in m[1] else int(m[1][:2])
        end = (int(ends[-1][0]) * 60 + int(ends[-1][1]) - less) % 1440
        return f"于{end // 60:02d}:{end % 60:02d}结束特典"
    return _SOONER.sub(till, text)


_PERK_DATED = re.compile(r"(?m)^([^\w\n]*(?:(?:特典会?|物[贩販])(?:时间)?|[平終终前后後]特)[^\w\n]*(?:[平終终前后後]特[^\w\n]*)?)(?:20\d\d[ \t]*[年./][ \t]*)?(?:1[0-2]|0?[1-9])[ \t]*[./月][ \t]*(?:3[01]|[12]\d|0?[1-9])[ \t]*[日号]?[ \t]*(?=\d{1,2}:\d\d)")


_WEAR_EACH = re.compile(rf"(?m)^(\W*{_DRESS}[ \t]*:)[ \t]*\n((?:[^\w\n]*[^\W\d_][\w·]{{0,11}}?[ \t]*[-:][^\n]+(?:\n|$)){{2,}})")  # 「演出服装:」下面一人一行「莫莫-某某女仆装」


def _worn_by_us(m: re.Match, mine: set[str]) -> str:
    """「演出服装:」下面「甲团:某某打歌服」「乙团:某某打歌服」一团一行：取自己那一行。"""
    for l in m[2].split("\n"):
        if (x := re.match(r"[^\w\n]*([^\W\d_][\w·]{3,11}?)[ \t]*:[^\w\n]*(\S.*?)[ \t]*$", l)) and any(_key(x[1]) in k for k in mine):
            return f"{m[1]}{x[2]}\n"
    return m[0]


def _worn_each(m: re.Match, crew: list[dict]) -> str:
    """一人一行的衣装并成一行「红格子/蓝格子」；写不下的只留都有的那个牌子；下面不是人名的行照旧。"""
    lines, out = m[2].split("\n"), []
    while lines and (x := re.match(r"[^\w\n]*([^\W\d_][\w·]{0,11}?)[ \t]*[-:][^\w\n]*(?:(?i:new)\b)?[^\w\n]*(\S.*?)[ \t]*$", lines[0])) and _find(x[1], crew):
        out.append(x[2])
        lines.pop(0)
    if out and lines and (x := re.match(r"[^\w\n]*其[他余](?:的?成员|人)?[ \t]*[-:][^\w\n]*(\S.*?)[ \t]*$", lines[0])):  # 「莫莫:生日衣装」下一行「其他成员:圣诞主题」：大家穿的是后面这样
        return f"{m[1]}{x[1]}\n" + "\n".join(lines[1:])
    look = "/".join(dict.fromkeys(out))
    if _wide(look) > 16:
        look = next((x for n in range(len(out[0]), 0, -1) if all(w.startswith(x := out[0][:n]) for w in out) and _wide(x) >= 3), out[0])
    return f"{m[1]}{look}\n" + "\n".join(lines) if len(out) > 1 else m[0]


_HER_FLIGHT = re.compile(r"[^\d]{0,60}?成员(?P<who>[^\n\d]{1,24}?)(?:个人)?飞行(?:安排|行程|情报|预告|日程)")


def _flown_mark(text: str) -> str:
    """「🩵@莫莫_甲团」…「🕰️@某某 【飞行成员】」，接着「1.1北京·某某」「1.3北京某某」，最后一行「──🩵🩷💚💙🕰️──」：这几天来的都是这些人，🕰️ 是飞行的。"""
    bare = lambda x: x.replace("\ufe0f", "")
    icons = [bare(x) for x in re.findall(rf"(?m)^[^\w\n@]*?({_ICON})[ \t]*@[\w·\-]+", text)]
    if len(icons) < 3 or not (hit := re.search(rf"(?m)^[^\w\n@]*?({_ICON})[ \t]*@([\w·\-]+)[ \t]*[【\[(（][ \t]*飞行(?:成员|嘉宾)?[ \t]*[】\])）]", text)):
        return text
    if not (m := re.search(rf"(?m)^((?:[^\w\n]*{_MD}[^\n:：@]{{2,24}}\n+){{1,4}})([^\w\n]+)$", text[hit.end():])) or bare(hit[1]) not in (marks := [x for x in map(bare, re.findall(_ICON, m[2])) if x in icons]) or len(marks) < 3:
        return text
    who = f"\n出席成员:{''.join(x for x in marks if x != bare(hit[1]))}\n飞行嘉宾:@{hit[2]}"
    return text[:hit.end()] + text[hit.end():][:m.start()] + "\n".join(x + who for x in m[1].split("\n") if x.strip()) + text[hit.end():][m.end():]


_THEN_ON = re.compile(rf"[ \t,，;；。]*((?:(?:20\d\d[年./])?{_MD}日?(?:\([^()\n]{{1,4}}\))?[ \t]*[、,，和&/与及]?[ \t]*){{1,4}})的?(?:演出|活动|场次)?(?:均|都|将|会|则|仍|还是|依[旧然]|可以?)*(?:正常|照常|如期|照旧)(?:出席|参加|参与|演出|出演|登场|参演|活动|进行)")


def _but_then(text: str, at: dt.datetime, crew: list[dict]) -> tuple[str, dict[str, list[str]]]:
    """「莫莫将缺席12.31的活动,1.1、1.2将正常演出」：缺的只有前面那天，后面几天她在。"""
    back, out = {}, []
    for line in text.split("\n"):
        for m in [*_THEN_ON.finditer(line)][::-1]:
            if _OUT.search(line[:m.start()]) and _DAY.search(line[:m.start()]) and (hers := missing(line[:m.start()], crew)):
                back.update({d.isoformat(): hers for x in _DAY.finditer(m[1]) if (d := _date(x, at))})
                line = line[:m.start()] + line[m.end():]
        out.append(line)
    return "\n".join(out), back


def _run_of_marks(text: str, crew: list[dict]) -> str:
    """「出席成员:🖤🫐🍓🥒」四个记号只认得一个：不能当成只来了一位。「【某某Fes】🤍💜🎀🩵🩷参演」：个个都对得上人，就是名单。"""
    signs = {x: m for m in crew if (x := (m.get("s") or "").replace("\ufe0f", ""))}

    def whose(x: str, rest: list[dict]) -> dict | None:
        few = [m for m in rest if m["c"] and m["c"] == _heart(x)] or [m for m in rest if (_heart(x) or "?") in _LIKE.get(m["c"] or "", "")]
        return signs.get(x) or (few[0] if len(few) == 1 else None)

    def look(m: re.Match) -> str:
        marks = [x.replace("\ufe0f", "") for x in re.findall(_ICON, m["run"])]
        if len({*marks}) < len(marks):
            return m[0]
        if m["a"]:
            odd = [x for x in marks if x not in HEARTS and x not in signs]
            return "出席成员:" if 1 < len(odd) == len(marks) - 1 else m[0]
        rest = [x for x in crew if x not in [signs[k] for k in marks if k in signs]]
        who = [whose(x, rest) for x in marks]
        return "\n出席成员:" + "、".join(x["n"] for x in who) if all(who) and len({x["u"] for x in who}) == len(who) else m[0]
    return re.sub(rf"(?m)(?P<a>^[^\w\n]*(?:出席|出演|参演)(?:成员|人员)?[ \t]*:[ \t]*)?(?P<run>(?:{_ICON}[ \t]*){{3,}})(?(a)(?=[ \t]*(?:\(|$))|(?:参演|出席|出演)[^\w\n]*$)", look, text)


def _renamed(text: str, crew: list[dict]) -> str:
    """「出席:甲甲、乙乙、@新起的账号名 momo」「乙乙、momo@新起的账号名」：名字对得上自家成员，账号不认识、也没带别的团名：是改了账号名的她，不是另一位。"""
    known = {norm_name(x["a"]) for x in crew if x.get("a")}
    text = re.sub(r"@([^\W\d_][\w·]{1,14}?)[_\-](?=\w*\d)\w*(?i:anniversary|one_?man|周年|生[诞誕])\w*", lambda m: f"@{her['a'] or her['n']}" if (her := _find(m[1], crew)) else m[0], text)  # 「@莫莫Momo_530甲团1stAnniversary」：为周年临时改的账号名

    def tell(m: re.Match) -> str:
        name, a = m["n"] or m["n2"], m["a"] or m["a2"]
        her = _find(name, crew)
        return m["pre"] + her["n"] if her and norm_name(a) not in known and not re.search(r"[_\-·]", a) and not _find(a, crew) and m.string.count(her["n"], m.string.rfind("\n", 0, m.start()) + 1, m.end()) == 0 else m[0]
    return re.sub(r"(?m)(?P<pre>[、,，][ \t]*)(?:@(?P<a>[\w·\-]+)[ \t]+(?P<n>[^\W\d_][\w·]{1,11})|(?P<n2>[^\W\d_][\w·]{1,11})@(?P<a2>[\w·\-]+))(?=[ \t]*(?:$|[、,，]))", tell, text)


_TEAM_HEARTS = re.compile(rf"(?m)^[^\w\n@]*@([\w·\-]{{2,24}})[ \t]*:?[ \t]*((?:{_HEART}\ufe0f?[ \t]*){{2,}})[^\w\n]*$")


def _our_hearts(text: str, mine: set[str]) -> str:
    """「参与成员:」下面「@甲团 💛🩵🤍」「@乙团 🤍🩷💜」：几个团一起的活动，只算自己那一行。"""
    rows = [*_TEAM_HEARTS.finditer(text)]
    own = [m.start() for m in rows if _ours_too(m[1], mine)]
    return _TEAM_HEARTS.sub(lambda m: f"出席成员:{m[2]}" if m.start() == own[0] else "", text) if len(rows) > 1 and len(own) == 1 else text


_SHOP = re.compile(r"(?:[开預预发發贩販]售|售卖|上架|接单|预约)(?:时间|日期|期间)|(?:微店|[vV]店|[淘网]店)|\d{1,2}:\d\d[ \t]*(?:在[^\s,，。]{1,8})?(?:开售|上架|发售|开卖)|(?:开售|上架|发售|开卖)[^\w\n]{0,4}\d{1,2}[:/.月]\d")
_HELD_SOMEWHERE = re.compile(r"出席|出演|登台|演出(?:地点|场地|时间|[服衣]装)|(?<!购买)(?<!领取)(?<!兑换)(?:地[点址]|场地|会场|場所)|📍|(?i:open|start)\W{0,4}\d|入场时间|开演|(?:演出|表演|上台|舞台|本番|特典|物[贩販]|[平終终前后後]特)(?:时间|会)*\W{0,3}\d{1,2}[:.]?\d\d")


@in_time(dict)
def seats(text: str, at: dt.datetime, crew: list[dict], names: list[str]) -> dict[str, dict]:
    """官号的演出情报：哪一天谁出席、谁缺席、请了哪位飞行嘉宾、穿什么。"""
    text = _renamed(_run_of_marks(_flown_mark(text), crew), crew)
    text, back = _but_then(_told_above(_sooner(_marked(one_night(_even(_BARE_MARKS.sub(lambda m: f"{m[1]}出席{m[2]}" if _own_marks(m[2], crew) else m[0], text), at)), crew)), crew), at, crew)
    if re.search(r"(?:演出|公演|本番)[ \t]*[/&、和][ \t]*特典(?:时)?(?:服装|衣装)", text):  # 同一条里别的几天写「演出/特典服装为…」，这一天只写「特典服装为…」：台上穿什么还没说
        text = re.sub(r"(?m)^[^\w\n]*特典(?:时)?(?:服装|衣装)[ \t]*(?:为|是|:)[^\n]*$", "", text)
    whole = text
    text = _PERK_DATED.sub(lambda m: m[1] if _DAY.search(whole[:m.start()]) else m[0], text)  # 「后特:2027年1月1号00:30-01:30」：还是前一晚那一场的，不是另起一天
    if re.search(r"库存\s*\d|限购|售完即止", text) and not re.search(r"出席|出演|演出(?:地点|场地|时间)|(?:演出|表演|上台|舞台|本番|特典)(?:时间|会)?\W{0,3}\d{1,2}[:.]\d\d", text):  # 「主题切:本次参与成员 甲 乙 / ⏰12.25 12:00 / 库存10」：开售时间，不是演出
        return {}
    if re.search(r"(?m)^[^\w\n]*[^\n]{0,24}成员(?:变动|变更|调整)(?:公告|通知|说明)", text) and re.search(r"后续(?:登台|出演|演出)(?:场次|行程|安排)", text) and not re.search(r"(?m)^[^\w\n]*(?:出席成员|演出时间)[ \t]*:", text):
        return {}  # 「成员变动公告」「莫莫后续登台场次⏎11.21某地」：只说了她一个人还来哪几场，不是那天的名单
    if _SHOP.search(text) and re.search(r"宿题|主题切|限定切|签绘|拍立得", text) and not _HELD_SOMEWHERE.search(text) and not re.search(r"(?m)^[^\w\n]*(?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])[日号]?[^\n\d:]{1,12}主题[^\w\n]*$(?s:.*)[电電]切", text):  # 「⏰12.14 12:30在微店开售」「参与成员:💙@莫莫 …」「圣诞宿题切价格90/张」：网上卖的切，不是哪天的演出
        return {}
    if re.search(r"(?:兑奖|兑换)条件|福利(?:使用)?期限|兑奖时间", text) and not re.search(r"(?:出席|出演|参演)(?:成员|人员|名单)|(?:演出|表演|上台|舞台|本番|特典)(?:时间|会)?\W{0,3}\d{1,2}[:.]\d\d", text):  # 「参与活动成员:甲、乙 / 兑奖条件:10.7-10.18前往特典摊位…」：福利规则，不是哪天的演出
        return {}
    if (m := _HER_FLIGHT.match(text)) and (her := next((x for w in re.findall(r"[^\W\d_][\w·]*", m["who"]) if (x := _find(w, crew))), None)):  # 「【本周成员💖莫莫✈️飞行安排】」下面一天一段：去的只有她
        text = "\n".join(f"{l}\n出席成员:{her['n']}" if (d := _DAY.search(l)) and not re.search(r"\w", l[:d.start()]) else l for l in text.split("\n"))
    mine = {_key(n) for n in names} - {""}
    text = _bare_list(_no_bill(_our_hearts(text, mine), crew, mine), crew)
    text = re.sub(r"(?m)^[^\w\n]*(\S[^\n()]*?)[ \t]*\((?:演出)?(?:衣装|服装)[ \t]*:[ \t]*([^()\n]{2,16})\)[^\w\n]*$", lambda m: f"演出服装:{m[2]}" if _key(m[1]) in mine else m[0], text)  # 「演出团体:」下面「甲团Alpha(衣装:绿色系)」
    text = re.sub(r"[ \t]*[仅只](?:参[与加]|出席)前[ \t]*(\d|半)[ \t]*个?(?:h|H|小时)的?特典会?", _first_hour, text)
    text, only = _only_on(_initials(_all_above(_by_number(_shared(_beside(_for_every_day(_week_guests(text, at), at)), at), at), at), crew), at, crew)
    text = re.sub(r"(?m)^\W*【\s*((?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9]))日?\s*([^\W\d][^】\n\d,，:]{0,8}主题)\s*】\W*$", r"\1\n衣装:\2", text)  # 「【1.3日洋装主题】」
    text = re.sub(r"(?m)^([^\n]*特[^\n]*)\((?P<n>[^\W\d_][\w·]{0,11}?)的?特典(?:会|时间)*\W{0,2}[为是]?[^()\n]*[-~–—][ \t]*(\d{1,2}:\d\d)\)", lambda m: f"{m[1]}\n*{m[2]}特典于{m[3]}结束" if _find(m[2], crew) else m[0], text)  # 「(莫莫特典时间为前特16:30-17:30+平特18:40-19:30)」
    text = re.sub(rf"({_HEART})\s*\(\s*(?:✈|🛩|🛫)\ufe0f?\s*\)", lambda m: m[1] if _by_heart(m[1], crew) else "", text)  # 「🩵💙💚🩷💛(✈️)」：最后一位是来飞行的，自家没有这个颜色
    rides = rf"(?:飞行|支援|客演)(?:成员|嘉宾)[ \t]*(@[\w·\-]{{2,24}}|[^\W\d_]{{2,6}}?)[ \t]*(?:{_MD}日?[ \t]*)?(?:会|将)?(?:跟随|随)(?:本团|我们|[^\s,，。;；]{{2,10}}?特典)"
    if len(names_ := {*re.findall(rides, text)}) == 1:  # 名单上「🥕(飞行)」，下面写着「飞行成员莫莫跟随本团特典」「飞行嘉宾@莫莫_乙团 10月18日跟随甲团特典」
        text = re.sub(r"[ \t]*[^\w\s@()]\ufe0f?[ \t]*\(飞行\)", f" 飞行成员{names_.pop()}", re.sub(rides, "", text))
    text = _WEAR_EACH.sub(lambda m: _worn_by_us(m, mine), text)
    text = _WEAR_EACH.sub(lambda m: _worn_each(m, crew), text)
    text = _one_more(text, crew)
    text, nth = _nth_wear(text, at)
    text, both = _both_days(text, at, crew, names)
    out = _so_many(_seats(text, at, crew, names), text, crew)
    if re.match(r"(?:[^\n]*\n){0,2}?[^\n]*(?:(?:活动|演出|偶活)(?:记录|总结|结算)|(?:年度|全年|活动|演出|观[影演]|偶活|20\d\d年?)(?:回[顾放]|盘点|总结|足迹))\W*(?:\n|$)", text):  # 「守护者活动记录」下面写着前天的出席、歌单：已经演完的
        out = {d: g for d, g in out.items() if d >= at.date().isoformat()}
    for d, g in both.items():
        out[d] = {**g, **out.get(d, {})}
    for d, w in nth.items():
        if d in out:
            out[d]["wear"] = w
        elif out or dt.date.fromisoformat(d) >= at.date():
            out[d] = {"wear": w}
    for d, g in out.items():
        if off := {u for u, when in only.items() if d not in when} & {*g.get("here", ())}:
            g["here"] = [u for u in g["here"] if u not in off]
    for d, two in _twice(text, at, crew, names).items():
        if d in out:
            out[d]["two"] = two
    for m in _MUTE.finditer(text):  # 「特邀嘉宾只演出不特典」：哪一天的嘉宾
        d = next((x.isoformat() for y in reversed([*_DAY.finditer(text[:m.start()])]) if (x := _date(y, at))), None)
        if some := (out.get(d) or {}).get("guest"):
            out[d]["mute"] = [n for n in some if n in m[0]] or list(some)
    for m in re.finditer(r"(?m)^(?:[^\n@]*@|[^\w\n]*(?:飞行|支援|特邀)(?:嘉宾|成员)[ \t]*:?[ \t]*)([\w·\-]+)[ \t]*\(([^()\n]*)\)", text):  # 「@某某_别的团 (仅参与演出环节,不参与特典)」「飞行嘉宾 某某(不出席特典)」：名单里的这一位客人只上台
        if re.search(r"(?:不(?:参[与加]|出席)?|无)[^\s\d,，。]{0,4}特典", m[2]) and (d := next((x.isoformat() for y in reversed([*_DAY.finditer(text[:m.start()])]) if (x := _date(y, at))), None)) and m[1] in (out.get(d) or {}).get("guest", ()):
            out[d]["mute"] = [*dict.fromkeys([*out[d].get("mute", ()), m[1]])]
    for m in re.finditer(rf"(?m)^[^\w\n]*特典成员[ \t]*:[ \t]*(?:{_HEART}\ufe0f?[ \t]*){{2,}}$", text):  # 「演出成员:…」「飞行成员:@某某」下面「特典成员:💜💚🩵」：请来的只上台
        d = next(((x.isoformat(), y.end()) for y in reversed([*_DAY.finditer(text[:m.start()])]) if (x := _date(y, at))), ("", 0))
        if (some := (out.get(d[0]) or {}).get("guest")) and re.search(r"演出成员[ \t]*:", text[d[1]:m.start()]) and re.search(r"(?:飞行|支援)(?:成员|嘉宾)[ \t]*:", text[d[1]:m.start()]):
            out[d[0]]["mute"] = [*dict.fromkeys([*out[d[0]].get("mute", ()), *some])]
    for m in re.finditer(r"(?m)^[^\w\n]*([^\W\d_]{2})[^\n:@()]{0,24}?不(?:参[与加]|出席)[^\n:@()]{0,10}特典\W*$", text):  # 名单下面「(莫莫因行程冲突不参与20日特典)」，莫莫是请来的
        d = next((x.isoformat() for y in reversed([*_DAY.finditer(text[:m.start()])]) if (x := _date(y, at))), None)
        if some := [n for n in (out.get(d) or {}).get("guest", ()) if n.startswith(m[1])]:
            out[d]["mute"] = [*dict.fromkeys([*out[d].get("mute", ()), *some])]
    for d, half in _only_half(text, at, crew).items():
        if (g := out.get(d)) and (on := {*g.get("here", ())} or {x["u"] for x in crew} - {*g.get("away", ())}) and (rest := {u: k for u, k in half.items() if u in on}):
            g["else"] = {**rest, **g.get("else", {})}
    if any(g.get("all") for g in out.values()) and len(hers := _each_named(text, crew)) > 1:
        for g in out.values():
            if g.get("all"):
                g["come"] = [*dict.fromkeys([*g.get("come", ()), *(u for u in hers if u not in g.get("away", ()))])]
    for d, hers in back.items():
        g = out.setdefault(d, {})
        g["come"] = [*dict.fromkeys([*g.get("come", ()), *(u for u in hers if u not in g.get("away", ()))])]
    return out


_BILL = re.compile(r"(?m)^[^\w\n]*(?:本次|本场)?(?:出演|演出|参演)(?:团体|阵容)?[ \t]*:[ \t]*\n?[ \t]*([^\n:]+/[^\n:]*(?:(?<=/)[ \t]*\n[^\n]+)?|(?:\n[^\w\n]*@[^\n]*){3,})")


def _bare_list(text: str, crew: list[dict]) -> str:
    """「▷莫莫,琉璃,云羽,可可」：前面没有标签、只有一个箭头，一行都是名字，三位以上、里面有自己的成员：就是谁来。"""
    if re.search(r"(?:出席|出演|参演|参与|演出)(?:成员|人员|名单)", text):
        return text

    def tell(m: re.Match) -> str:
        items = [x.strip() for x in re.split(r"[,，、]", m[2])]
        hers = {x["u"] for w in items if (x := _find(w, crew))}
        return f"{m[1]}出席成员:{m[2]}" if len(items) > 2 and len(hers) > 1 and len(hers) * 3 >= len(items) else m[0]
    return re.sub(r"(?m)^([^\w\n]*[▷▶►][^\w\n]*)([^\W\d_][\w·]{0,11}(?:[ \t]*[,，、][ \t]*[^\W\d_][\w·]{0,11}){2,})[^\w\n]*$", tell, text)


def _no_bill(text: str, crew: list[dict], mine: set[str]) -> str:
    """「■出演:甲团/乙团/丙团」：里面有自己的团名，或者四家以上、没有一个是自己的成员，是同台的团，不是谁来。双人场「甲团出席成员:」「乙团出席成员:」各写一份的，只看自己那份。"""
    def drop(m: re.Match) -> str:
        items = [x.strip() for x in (re.split(r"/", m[1]) if "/" in m[1] and "@" not in m[1] else re.findall(r"@([^\s@]+)", m[1])) if x.strip()]
        hers = sum(bool(_find(split(x, mine)[0], crew)) for x in items)
        return "" if len(items) > 2 and any(_key(x) in mine for x in items) and hers * 3 < len(items) or len(items) > 3 and not hers and "@" not in m[1] and re.search(r"料金|OPEN|入场|开场|票", text) else m[0]
    text = _BILL.sub(drop, text)
    text = re.sub(r"(?m)^([^\w\n]*)([^\W\d][^\s:@]{1,20}?)[ \t]*(?=(?:演出|特典|[平终終]特)时间[ \t]*:)", lambda m: m[1] if _key(m[2]) in mine else m[0], text)  # 「甲团演出时间:」
    rows = [*re.finditer(r"(?m)^[^\w\n]*(?P<t>[^\s:@][^\n:@]{1,20}?)[ \t]*(?=(?:出席|出演|参演)(?:成员|人员)?[ \t]*:)", text)]
    if ours := [m for m in rows if _key(m["t"]) in mine]:
        for m in reversed(rows):
            end = text.find("\n", m.end()) % (len(text) + 1)
            if m in ours:
                text = text[:m.start()] + text[m.end():]
            elif not re.search(r"本|当|今|次|场|日|天|周|月|\d|成员|特典|飞行|支援|团", m["t"]):
                text = text[:m.start()] + text[end:]
    return text


_LISTED = re.compile(r"(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|名单|阵容|メンバー)\s*(?::|\n)")


_ROSTER = re.compile(r"(?m)^[^\w\n]*(?:出席|出勤|参演|出演|演出|参与|参加)(?:成员|人员|名单)[ \t]*[:|][ \t]*(?:([^\s:][^\n:]*(?:\n[^\w\n]*@[\w·\-]+[^\w\n]*(?=\n|$))*)(?=\n|$)|\n((?:[^\w\n]*@[\w·\-]+[^\w\n]*(?:\n|$)){2,}))")


def _day_heads(text: str, at: dt.datetime, start: int = 0) -> dict[dt.date, int]:
    """一天一段的那几行开头：哪天 → 那一行写到哪。「-011📢- 2026.05.23」前面的编号不碍事；「10.5 电切下架」「10.5:某某」说的是别的。"""
    days: dict[dt.date, int] = {}
    for line in re.finditer(r"(?m)^[^\n]*$", text[start:]):
        if (d := _DAY.search(line[0])) and not re.search(r"\w", re.sub(r"(?i)day[ \t]*\d|^\W*\d{1,3}\W{1,6}$", "", line[0][:d.start()])) and not re.search(r"[电電]切|售|[上下]架|截止|网页链接", line[0]) and not re.match(r"日?[ \t]*:[ \t]*\S", line[0][d.end():]) and (x := _date(d, at)):
            days.setdefault(x, start + line.end())
    return days


def _week_guests(text: str, at: dt.datetime) -> str:
    """「本周…」「限定飞行成员@莫莫_乙团」写在最上面，下面一天一段、没再提她：这几天她都来。"""
    days = _day_heads(text, at)
    if len(days) < 2 or "本周" not in (head := text[:text.rfind("\n", 0, min(days.values())) + 1]):
        return text
    m = re.search(r"(?m)^[^\w\n@]*(?:本周)?[^\w\n@]*(?:限定|特邀)?飞行(?:成员|嘉宾)[ \t]*:?[ \t]*((?:@[\w·\-]+[ \t、,，&和]*){1,3})[^\w\n]*$", head)
    if not m or re.search(r"飞行|✈|🛩|🛫", text[len(head):]):
        return text
    for i in sorted(days.values(), reverse=True):
        text = f"{text[:i]}\n飞行嘉宾:{'、'.join(re.findall(r'@[^@ 、,，&和]+', m[1]))}{text[i:]}"
    return text[:m.start()] + text[m.end():]


def _for_every_day(text: str, at: dt.datetime) -> str:
    """「国庆LIVE安排」下面先列一份「出席成员:」，再一天一段；「8月8日 &8月9日」下面「演出成员:…」，再一天一段：这份名单几天都算。"""
    if len(pair := [*re.finditer(r"(?m)^[^\w\n]*(?:出席|演出|出演|参演)成员[ \t]*:[ \t]*[^\s:][^\n:]*\n([^\w\n]*(?:飞行|支援)(?:成员|嘉宾)[ \t]*:[ \t]*[^\s:][^\n:]*)\n", text)]) == 1 == len(re.findall(r"(?:飞行|支援)(?:成员|嘉宾)", text)) and len(days := _day_heads(text, at, pair[0].end())) > 1 and not _DAY.search(text[:pair[0].start()]):
        for i in sorted(days.values(), reverse=True):  # 「演出成员:…」下面一行「飞行成员:…」，再一天一段：飞行的也是每天都来
            text = text[:i] + "\n" + re.sub(r"(?m)^([^\w\n]*)(?:出席|演出|出演|参演)成员", r"\1出席成员", pair[0][0].strip()) + text[i:]
        return text[:pair[0].start()] + text[pair[0].end():]
    if len(got := [*_ROSTER.finditer(text)]) != 1 or len(re.findall(r"(?:出席|出勤|参演|出演|演出|参与|参加|飞行|支援|缺席)(?:成员|人员|名单)", text)) != 1 or re.search("缺席|请假|不出席|无法|暂休", text):
        return text
    m = got[0]
    days = _day_heads(text, at, m.end())
    early = {x for d in _DAY.finditer(text[:m.start()]) if (x := _date(d, at))}
    if len(days) < 2 or len(early) == 1 or not early <= {*days}:  # 名单上面已经写着是哪一天的，就只是那一天的
        return text
    who = " ".join(l.strip() for l in (m[1] or m[2]).split("\n") if l.strip())
    wear = [w for w in re.finditer(r"(?m)^[^\w\n]*演出(?:服装|衣装)[ \t]*:[ \t]*\S[^\n]*$", text)]
    worn = f"\n{wear[0][0].strip()}" if len(wear) == 1 and m.end() <= wear[0].start() < min(days.values()) and not re.search(r"\n[ \t]*\n", text[m.end():wear[0].start()].strip(" \t")) else ""  # 名单下面紧跟着「演出服装:公式服1.0」，也是几天都穿
    for i in sorted(days.values(), reverse=True):
        text = text[:i] + f"\n出席成员:{who}{worn}" + text[i:]
    return text[:m.start()] + text[m.end():]


def _beside(text: str) -> str:
    """没有另写「出席成员」的：「🌟12.25 全员 某某祭」写在日期那一行；「特典:13:00-14:30 🩷💜」写在特典时间后面。"""
    if _LISTED.search(text):
        return text
    text = re.sub(rf"(?m)^([^\w\n]*{_MD}(?:[ \t]*\([^()\n]{{1,4}}\)|[ \t]*(?:周|星期)[\u4e00-\u9fff])?)[ \t]*全员(?=[ \t]|$)(?![^\n]*(?:宿题|开售|上架|预约|生日|毕业|休))([^\n]*)$", r"\1\2\n全员出席", text)
    rows = list(re.finditer(rf"(?m)^([^\w\n]*[平終终前后後]?特典?(?:会|时间)?[ \t]*:[ \t]*\d{{1,2}}[:.]\d\d\s*[-~–—]+\s*\d{{1,2}}[:.]\d\d)[ \t]*((?:{_HEART}\ufe0f?[ \t]*){{2,}})$", text))
    return f"{text[:rows[0].end(1)]}\n出席成员:{rows[0][2]}{text[rows[0].end():]}" if len(rows) == 1 else text


_ONLY_THESE = re.compile(r"(?:特典会?|物贩|[平終终前后後]特)[^\n()]{0,24}\([ \t]*(?!全|场|走廊)([\u4e00-\u9fff]{3,7})[ \t]*\)[^\w\n]*$")


def _shared(text: str, at: dt.datetime) -> str:
    """「场次服装:」下面一天一行，写完了才有一份「出席成员:…」：是这几天共用的。「(莫莫仅出席21日)」：别的几天没有她。"""
    if len(re.findall(r"(?m)^[^\w\n]*(?:出席|参演|出演)(?:成员|人员|名单)", text)) != 1 or not (m := re.search(rf"(?m)^[^\w\n]*[^\W\d]{{0,4}}(?:服装|衣装)[^\w\n]*\n((?:[^\w\n]*{_MD}日?[ \t]*[^\s\d:@][^\n:@]*\n){{2,4}})(?:[^\w\n]*\([^()\n]*\)[^\w\n]*\n)*[^\w\n]*\n[^\w\n]*(?:出席|参演|出演)(?:成员|人员|名单)[ \t]*:[ \t]*\n?([^\n]*\S[^\n]*)", text)):
        return text
    days = [x for d in _DAY.finditer(m[1]) if (x := _date(d, at))]
    few = {x[1]: int(x[2]) for x in _HER_ONLY.finditer(text)}
    if len(days) != len({*days}) or not all(any(x.day == n for x in days) for n in few.values()):
        return text
    who = lambda x: re.sub("|".join(rf"{re.escape(n)}[ \t\ufe0f]*(?:{_HEART})?" for n, d in few.items() if d != x.day) or r"(?!)", "", m[2])
    return text[:m.start(2)] + "\n" + "\n".join(f"{x.month}.{x.day}\n出席成员:{who(x)}" for x in days) + "\n" + _HER_ONLY.sub("", text[m.end(2):])


def _by_number(text: str, at: dt.datetime) -> str:
    """最上面一行一位「@甲 💜」「@乙 🩵(25.26)」「@丙 💚(27)」，下面 12.25、12.26、12.27 一天一段：括号里是她来的那几号，没写的几天都来。"""
    if _LISTED.search(text) or not (block := re.search(r"(?m)(?:^[^\w\n]*@[\w·\-]+[^\w\n(]*(?:\(\d{1,2}(?:[.、,，/& ]+\d{1,2})*\))?[^\w\n]*(?:\n|$)){2,}", text)):
        return text
    who = [(m[1], {int(x) for x in re.findall(r"\d+", m[2] or "")}) for m in re.finditer(r"@([\w·\-]+)[^\w\n(]*(?:\(([\d.、,，/& ]+)\))?", block[0])]
    lines, days = (text[:block.start()] + text[block.end():]).split("\n"), {}
    for i, l in enumerate(lines):
        if (m := _DAY.search(l)) and not re.search(r"\w", l[:m.start()]) and (x := _date(m, at)) and x >= at.date() - dt.timedelta(days=2):
            days.setdefault(x.day, i)
    said = {n for _, on in who for n in on}
    if not said or len(days) < 2 or not said <= {*days}:
        return text
    for n, i in sorted(days.items(), key=lambda x: -x[1]):
        lines.insert(i + 1, "出席成员:" + " ".join(f"@{a}" for a, on in who if not on or n in on))
    return "\n".join(lines)


def _so_many(out: dict, text: str, crew: list[dict]) -> dict:
    """「阵容:@莫莫_甲团 @琉璃_甲团 等4人」：只点了几位的名。剩下的刚好这么多，就是都来；多出来的说不准。"""
    rows = re.findall(r"(?m)^[^\n]*@[\w·\-]+[ \t]*等[ \t]*([2-9两三四五六七八九])[ \t]*[人位名][^\w\n]*$", text)
    if len(rows) != 1 or len(had := [g for g in out.values() if g.get("here")]) != 1:
        return out
    g, n = had[0], int(rows[0]) if rows[0].isdigit() else "两三四五六七八九".index(rows[0]) + 2
    rest, short = [m["u"] for m in crew if m["u"] not in {*g["here"], *g.get("away", ())}], n - len({*g["here"]})
    if 0 < short <= len(rest):
        g.update({"here": [*g["here"], *rest]} if short == len(rest) else {"more": short, "maybe": [*g.get("maybe", ()), *rest]})
    return out


def _one_more(text: str, crew: list[dict]) -> str:
    """「🩷❤️💚+飞行🩵」「🩷🤍💛+研修生」「🤍💜🩷💛➕」（后面的微博表情没取到）：自家只有一位对得上，说的就是她。名单下一行「研修生:🔴」接到名单后面。"""
    text = re.sub(rf"(?m)^(\W*(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员)\s*:[^\n:]*\S)[ \t]*\n[^\w\n]*(?:研[修究]生|练习生|候补生)\s*:[ \t]*(?=(?:{_ICON}[ \t]*)+$)", r"\1 ", text)
    text = re.sub(r"(?m)^(\W*(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员)\s*:[^\n:]*\w[^\n:]*?)[ \t]*\n[^\w\n]*(?:研[修究]生|练习生|候补生|训练生|预备生)\s*:[ \t]*(?![^\n]*(?:待定|招[募新]|募集|时间|暂无|特典))(?=@?[^\W\d][\w·\-]{0,14}(?:[ \t]*[、,，/ ][ \t]*@?[^\W\d][\w·\-]{0,14}){0,5}[^\w\n]*$)", r"\1、", text)  # 「研修生:甲、乙」：同一天的，也来

    def her(m: re.Match) -> str:
        line, heart = m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()], (m["h"] or "").replace("\ufe0f", "")
        if len(re.findall(_HEART, line)) < 2:
            return m[0]
        one = [x for x in crew if x["c"] == HEARTS.get(heart)] if heart else [x for x in crew if x.get("as") == "飞行"] if not m["k"] else [x for x in crew if not x["c"] and not x.get("as")]
        return m[0] if len(one) != 1 or heart and heart in line or f"@{one[0]['a']}" in line else heart or f" @{one[0]['a']}"
    return re.sub(rf"(?m)(?<=\S)[ \t]*[+➕][ \t]*(?:(?:神秘)?(?:飞行|支援)(?:成员|嘉宾)?[ \t]*(?P<h>{_HEART})|(?P<k>研[修究]生)|)(?=[ \t]*$)", her, text)


def _all_above(text: str, at: dt.datetime) -> str:
    """「本周的活动情报 某某全员出席」写在最上面，下面只有一场、没再写谁来：说的就是那一场。"""
    lines = text.split("\n")
    on = [(i, d) for i, line in enumerate(lines) for m in _DAY.finditer(line) if (d := _date(m, at)) and d >= at.date()]
    if len({d for _, d in on}) == len({i for i, _ in on}) > 1 and any(re.search(r"(?i)(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员)\s*:\s*(?:全员|全体成员|all)\W*$", l) for l in lines[:on[0][0]]) and not re.search(r"(?:出席|出勤|出演|参演|参加|参与|飞行|支援|缺席)\S{0,4}\s*:|缺席|请假|无法|不出席", "\n".join(lines[on[0][0]:])):  # 「…参与成员:ALL」写在最上面，下面一天一段都没再写谁来：每一天都是
        for i in sorted({i for i, _ in on}, reverse=True):
            lines.insert(i + 1, "全员出席")
        return "\n".join(lines)
    if len({d for _, d in on}) != 1 or re.search(r"(?:出席|出勤|出演|参演|参加)(?:成员|人员|名单|阵容)?\s*:", text):
        return text
    if not re.search(r"(?m)(?:服装|衣装)(?!\W*$)|服装\W*:", text) and len(own := [i for i, l in enumerate(lines) if (m := re.fullmatch(r"\W+([\w·]{2,10}?)(?:衣装|服装)\W+", l)) and not re.search(r"演出|特典|舞台|本场|当[天日]|成员|公开|披露|主题$|^新$|打歌$", m[1])]) == 1:  # 「🍚新年中华衣装🍚」单独一行，全文只讲一场：那天穿的
        lines.insert(on[0][0] + 1 + (own[0] < on[0][0]), "衣装:" + re.sub(r"^\W+|\W+$", "", lines[own[0]]))
    if any(re.search(r"(?<![非除])全员(?:出席|出勤|出演|参演)\W*$", line) for line in lines[:on[0][0]]):
        lines.insert(on[0][0] + 1, "全员出席")
    return "\n".join(lines)


_HALF_MEET = re.compile(r"^\W*(?:平行|(?P<k>[前平終终后後])(?:演[后後]?)?|(?P<any>))特(?:典会?|(?<=[行前平終终后後演]特))(?:时间)?\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d(?:\s*[(\[]\s*(?:[前平終终后後]特(?=[仅只]))?(?P<how>[仅只]有?|没有|无)\s*(?P<who>[^()\[\]\n]{1,40}))?")


_LAST_ONLY = re.compile(r"[^\w\n]*特典(?:会|时间)*[ \t]*:[^\n()終终后後]{0,16}?\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\n()終终后後\d]{0,12}[終终后後](?:演[后後]?)?特(?:典会?)?(?:时间)?\W{0,3}\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*\((?:[終终后後]特(?:典会?)?)?[仅只][有限]?[ \t]*([^()\n\d]{1,30}?)[ \t]*(?:参[与加]|出席)?\)\W*$")  # 「特典时间:D区 17:10-19:10,终演特典 20:50-22:50(终特仅莫莫)」


def _by_heart(s: str, crew: list[dict]) -> dict | None:
    """一颗心只对得上一位，就是她。"""
    hit = [x for x in crew if x["c"] and x["c"] == _heart(s)] if re.fullmatch(_HEART, s) else []
    return hit[0] if len(hit) == 1 else None


def _by_mark(s: str, crew: list[dict]) -> dict | None:
    """应援色的心，或者她自己的图标「🐲」。"""
    return _by_heart(s, crew) or (hit[0] if len(hit := [x for x in crew if (x.get("s") or "").replace("\ufe0f", "") == s]) == 1 else None)


_HEARTS_APART = re.compile(rf"(?m)^([^\w\n]*(?:(?P<k>[平前終终后後])特|特典)(?:典?会)?(?:时间)?[ \t]*:?[ \t]*)(?:{_HEART}\ufe0f?[ \t]*){{2,}}(\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*\d{{1,2}}:\d\d)[ \t,，、/|;；]*(?P<few>(?:{_HEART}\ufe0f?[ \t]*)+)(?P<a>\d{{1,2}}:\d\d)[ \t]*[-~–—]+[ \t]*(?P<b>\d{{1,2}}:\d\d)")  # 「前特💙💚💜20:30-21:30 🤍20:30-21:00」


_SOME_MEET = re.compile(rf"^(?P<who>(?:[^\w\n]*[^\W\d_][\w·]{{0,9}}){{1,6}}?)[ \t]+(?P<k>平行?|[終终][演]?[后後]?|[前后後])特典?(?:会|时间)*\W{{0,3}}\d{{1,2}}:\d\d")  # 「💜莫莫💛琉璃 平行特典:16:00-17:40(检票处)」：这一段只有这几位


def _second_list(text: str) -> str:
    """「参与成员:❤️💙💛」「演出时间:…」「特典时间:…」，紧接着又一行「参与成员:❤️💛」：后面这行是谁参加特典。"""
    rows, had = re.sub(r"(🐦)[⬛🔥]|(🐈)⬛|(🐻)❄|(❤)[🔥🩹]", lambda m: next(filter(None, m.groups())), text).split("\n"), False
    for i, line in enumerate(rows):
        if _DAY.search(line):
            had = False
        if m := re.match(rf"([^\w\n]*)(?:参与|参加|出席|出演|参演)(?:成员|人员)([ \t]*:[ \t]*(?:{_ICON}[ \t]*)+)$", line):
            if had and i and re.match(r"[^\w\n]*[平前終终后後]?特(?:典会?)?(?:时间)?[ \t]*:?[ \t]*\d{1,2}:\d\d", rows[i - 1]):
                rows[i] = f"{m[1]}特典成员{m[2]}"
            had = True
    return "\n".join(rows)


def _only_half(text: str, at: dt.datetime, crew: list[dict]) -> dict[str, dict[str, str]]:
    """「前特时间:19:20-20:50(仅莫莫 琉璃参加 剧场门口)」「后特时间:21:35-23:05(无莫莫 琉璃 A桌)」：谁只参加哪一段。"""
    said, day, out = {}, None, {}
    text = _second_list(text)
    text = re.sub(rf"(?m)(特(?:典会?)?(?:时间)?\W{{0,3}}\d{{1,2}}:\d\d\s*[-~–—]+\s*\d{{1,2}}:\d\d)[^\S\n]*\n?[^\S\n]*\([^\S\n]*((?:{_HEART}\ufe0f?[^\S\n]*)+)[仅只]?(?:参[与加](?:本场)?特典|开特典?)\)?", lambda m: f"{m[1]}(只 {' '.join(re.findall(_HEART, m[2]))} 参加)", text)  # 「特典时间:20:50-22:50」下一行「(❤️🩵🤍🩷参与特典」
    text = re.sub(r"(?m)^([^\w\n]*(?:平行?|[终終][演]?[后後]?|[前后後])特(?:典?会?)?(?:时间)?\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d[ \t]*\()([^()\n\d]{1,40})(?=\)[^\w\n]*$)", lambda m: f"{m[1]}仅{m[2]}参加" if (w := re.findall(r"[^\W_]+", m[2])) and len(w) < len(crew) and all(_find(x, crew) for x in w) else m[0], text)  # 「平行特典时间:17:30-18:30(莫莫 琉璃)」
    for line in text.split("\n"):
        if m := _DAY.search(line):
            day = x.isoformat() if (x := _date(m, at)) else None
        elif day and (m := re.match(rf"[^\w\n]*(?:特典(?:会|参与|参加)?{'' if re.search('[平前]特', text) else '|[終终]特'})成员[ \t]*:[ \t]*((?:{_ICON}[ \t]*)+)$", line)) and all(who := [_by_mark(h.replace("\ufe0f", ""), crew) for h in re.findall(_ICON, m[1])]):  # 「演出成员:」四位，「特典成员:💜🩵」「终特成员:🐲」：别的几位只上台
            out.update({day: {**out.get(day, {}), **rest}} if (rest := {x["u"]: "" for x in crew if x not in who}) else {})
        elif day and (m := re.match(r"[^\w\n]*特典(?:会|时间)*[ \t]*:[ \t]*平特[ \t]*[+&/、和][ \t]*[終终后後]特[ \t]*\([仅只]限?([^()\n]{1,30}?)(?:参[与加])?\)\W*$", line) or _LAST_ONLY.match(line)) and (who := {x["u"] for w in re.split(r"[\s、,，/&+]+", m[1]) if w and (x := _find(w, crew) or _by_mark(w, crew))}):  # 「特典时间:平特+终特(仅莫莫)」
            out.setdefault(day, {}).update({x["u"]: "~平特" for x in crew if x["u"] not in who})
        elif day and (m := _HEARTS_APART.match(line)):
            for x in filter(None, (_by_heart(h, crew) for h in re.findall(_HEART, m["few"]))):
                out.setdefault(day, {})[x["u"]] = f"~{ {'平': '平特', '前': '前特', None: '特典'}.get(m['k'], '终特') } {m['a'].zfill(5)}-{m['b'].zfill(5)}"
        elif day and (m := _HALF_MEET.match(line)):
            who = {x["u"] for w in re.split(r"[\s、,，/&+]+|参[加与]", m["who"] or "") if w and (x := _find(w, crew) or _by_heart(w, crew))}
            if m["any"] is not None and not said.get(day) and who and (m["how"] or "")[:1] == "只" and len(re.findall(r"[特贩販](?:典会?)?(?:时间)?\W{0,3}\d", text)) == 1:  # 「特典时间:16:10-17:30(❤️🩵开特)」：只有这一段，别人只上台
                out.setdefault(day, {}).update({x["u"]: "" for x in crew if x["u"] not in who})
            if m["any"] is None or said.get(day):  # 前面写过「平特时间」，后面的「特典时间」是终特
                said.setdefault(day, []).append(("终特" if m["any"] is not None else {"平": "平特", "前": "前特", None: "平特"}.get(m["k"], "终特"), m["how"] and m["how"][0] in "仅只", who))
        elif day and (m := re.match(r"[^\w\n]*([^\W\d_][\w·]{0,11}?)的?([平前終终后後])特(?:典会?)?(?:时间)?\W{0,3}(\d{1,2}:\d\d)\s*[-~–—]+\s*(\d{1,2}:\d\d)", line)) and (x := _find(m[1], crew)):  # 「平特:20:00-20:50」下面「💕莫莫平特:19:20-20:50」：她一个人早一点开始
            out.setdefault(day, {})[x["u"]] = f"~{ {'平': '平特', '前': '前特'}.get(m[2], '终特') } {m[3].zfill(5)}-{m[4].zfill(5)}"
        elif day and (m := _SOME_MEET.match(line)) and len(who := {x["u"] for w in re.findall(r"[^\W\d_][\w·]*", m["who"]) if (x := _find(w, crew))}) == len(re.findall(r"[^\W\d_][\w·]*", m["who"])):
            said.setdefault(day, []).append(({"平": "平特", "前": "前特"}.get(m["k"][0], "终特"), "仅", who))
        elif day and (m := re.search(r"([^\W\d_][\w·]{0,11}?)[仅只]参[与加][\w·]{0,8}?(团切|团体合影)", line)) and (x := _find(re.sub(r"^(?:本场|当[天日]|今[天日])", "", m[1]), crew)):  # 「⚠️本场莫莫仅参与团切⚠️」
            out.setdefault(day, {})[x["u"]] = "~" + m[2]
    for d, rows in said.items():
        if len({k for k, _, _ in rows}) == len(rows) > 1 and any(who for _, _, who in rows):
            for u in (x["u"] for x in crew):
                on = [k for k, only, who in rows if not who or (u in who) == bool(only)]
                if len(on) == 1:
                    out.setdefault(d, {})[u] = "~" + on[0]
    return out


def _initials(text: str, crew: list[dict]) -> str:
    """「两日出席人员:甲乙丙丁」是四位各取一个字，下面逐个列着「🔮@甲甲_某团」「飞行成员:」「🌧️@乙乙」：换成没标着飞行、支援的那几个账号。"""
    known, rows = {norm_name(x["a"]) for x in crew if x.get("a")}, []
    for m in [*re.finditer(r"(?m)^(\W*(?:[两二三四2-4]\s*[天日]|本[场次日周])?\s*(?:出席|出勤|出演|参演|参与|参加)(?:成员|人员|名单|阵容)\s*:)[ \t]*([\u4e00-\u9fff]{3,8}?)(?=[ \t]*[+➕][ \t]*(?:飞行|支援)|\W*$)", text)][::-1]:
        ats, ours, extra = [], [], False
        for l in text[m.end():].partition("\n")[2].split("\n"):
            extra = extra or bool(_GUEST.match(l.strip()))
            ats += (now_ := [a for a in re.findall(r"@([\w·\-]+)", l) if not _OFFICIAL.search(a)])
            ours += [] if extra else now_
        hit = {next(iter(who)) for c in m[2] if len(who := {a for a in ats if c in a}) == 1}
        if ours and len({*ats}) == len(m[2]) and len(hit) >= len(m[2]) - 1 and not _find(m[2], crew):
            text = text[:m.start()] + m[1] + " ".join(f"@{a}" for a in dict.fromkeys(ours)) + re.sub(r"^[ \t]*[+➕][ \t]*(?=(?:飞行|支援))", "\n", text[m.end():])
            rows.append({*ours})
        elif len(hit) == len(m[2]) and all(norm_name(a) in known for a in hit) and not _find(m[2], crew):  # 「1.3 参与成员:甲乙丙」，全文最后「参加成员:」下面 @ 了四位：那天来的是这三位
            text = text[:m.start()] + m[1] + " ".join(f"@{a}" for a in dict.fromkeys(ats) if a in hit) + text[m.end():]
            rows.append(hit)
    runs = re.compile(r"(?m)^([^\w\n]*(?:出席|出勤|出演|参演|参与|参加)(?:成员|人员|名单)[ \t]*:[ \t]*)([\u4e00-\u9fff]{3,9})(?:[ \t]*((?:@[\w·\-]+[ \t]*){3,}))?$")
    who = {c: a for m in runs.finditer(text) if m[3] and len(ats := re.findall(r"@[\w·\-]+", m[3])) == len({*m[2]}) == len(m[2]) and sum(c in a for c, a in zip(m[2], ats)) > len(ats) // 2 for c, a in zip(m[2], ats)}
    if who:  # 「参与成员:甲乙丙丁@甲甲_某团 @小乙乙 @丙丙 @丁丁」：一字一位，照顺序对上；同一条里别的几天只写「参与成员:甲丙丁」
        text = runs.sub(lambda m: m[1] + (m[3] or " ".join(who[c] for c in m[2])) if m[3] or {*m[2]} <= {*who} else m[0], text)
    for m in [*re.finditer(r"(?m)^(\W*(?:出席|出勤|出演|参演|参与|参加)(?:成员|人员|名单|阵容)[ \t]*:)[ \t]*([\u4e00-\u9fff]{4,9})(?=[ \t]*(?:[+＋][^\n]*|[、,，]?[ \t]*[✈🛩🛫][^\n]*)?$)", text)][::-1]:  # 「参与成员:甲乙丙丁戊」：每个字都是一个人名字里的字，有一两个对不上的是已经走了的
        if some := _short(m[2], crew):  # 「狐美咬蓝特」：成员资料里有各人的一个字，一个不差
            if "切" in m[2]:  # 「参与成员:切甲乙丙」：头一位就叫切切，不是团切、电切
                text = text[:m.start()] + m[1] + " ".join(x["n"] for x in crew if x["u"] in some) + text[m.end():]
            continue
        each = [[x for x in crew if c == x.get("k")] or [x for x in crew if c in x["n"]] for c in m[2]]
        lost = sum(not x for x in each)
        if lost and (lost, len(crew) - len(each) + lost) != (1, 1) and len({*m[2]}) == len(m[2]) and sum(len(x) == 1 for x in each) >= max(3, len(each) // 2 + 1) and max(map(len, each)) < 2 and not _find(m[2], crew) and len({x[0]["u"] for x in each if x}) == sum(map(len, each)):
            text = text[:m.start()] + m[1] + " ".join(x[0]["n"] for x in each if x) + text[m.end():]
    if len(rows) > 1 and any(x != rows[0] for x in rows) and (m := re.search(r"(?m)^\W*(?:出席|出勤|出演|参演|参与|参加)(?:成员|人员|名单|阵容)\s*:?[ \t]*\n((?:[^\w\n]*@[^\n]+\n?|\s*\n){2,})", text)) and {*re.findall(r"@([\w·\-]+)", m[1])} == {a for x in rows for a in x}:
        text = text[:m.start()] + text[m.end():]  # 几天各写了谁来，最后又合起来列一遍：不是最后那天的名单
    return text


def _each_named(text: str, crew: list[dict]) -> list[str]:
    """「全员出席」下面一行一位「💿@甲」：点到的是哪几位。带着「支援」「暂休」这些字的行不算。"""
    of = {norm_name(n): m["u"] for m in crew if (n := m.get("a"))}
    return [*dict.fromkeys(u for l in text.split("\n") if "@" in l and not re.search(r"\w", re.sub(r"@[^\s@,，、:：/|]+", "", l)) for n in re.findall(r"@([^\s@,，、:：/|]+)", l) if (u := of.get(norm_name(n))))]


_EACH_DAY = re.compile(r"(?m)^\W*(?:连续)?([两二三四2-4])\s*[天日]\s*(?:均|都|的)?\s*(?=(?:出席|出勤|出演|参演|登场|参加)(?:成员|人员|名单|阵容)\s*:)")


def _both_days(text: str, at: dt.datetime, crew: list[dict], names: list[str]) -> tuple[str, dict[str, dict]]:
    """前面一天一段写了时间、场地，最后写「两日出席人员:甲乙丙」「飞行嘉宾:@丁」：两天都是这些人 → (去掉这一段的正文, {哪天: 名单})。"""
    if not (m := _EACH_DAY.search(text)):
        return text, {}
    days = sorted({x for d in _DAY.finditer(text[:m.start()]) if (x := _date(d, at)) and x >= at.date()})
    if len(days) != {"两": 2, "二": 2, "三": 3, "四": 4}.get(m[1]) and str(len(days)) != m[1]:
        return text, {}
    got = {d.isoformat(): g for d in days if (g := _seats(f"{d.month}.{d.day}\n{text[m.end():]}", at, crew, names).get(d.isoformat()))}
    return (text[:m.start()], got) if len(got) == len(days) else (text, {})


_NOT_YET = re.compile(r"(?im)^\W*(?:演出|上台|登台|出演|活动|探索|live)?时间\s*[:|]\s*(?:\?{2,}|待定|待公布|待解禁|未定|未公布|tb[ad]\b)")


def _twice(text: str, at: dt.datetime, crew: list[dict], names: list[str]) -> dict[str, list]:
    """同一天赶两场，各写了几点上台、谁来、穿什么：分开记 → {哪天: [[几点上台, 那一场的名单], …]}。有一场写着「时间:???」的，几点上台记 -1。"""
    lines, heads = text.split("\n"), []
    for i, l in enumerate(lines):
        if len(days := {x.isoformat() for m in _DAY.finditer(l) if (x := _date(m, at)) and x >= at.date()}) == 1:
            if (d := days.pop()) and not (heads and heads[-1][1] == d and i - heads[-1][0] < 3 and not any(re.search(r"\d:\d\d", x) for x in lines[heads[-1][0]:i])):  # 「10月31日 周六」下一行「某某Fes -10.31场-」：同一场的标题
                heads.append((i, d))
        elif heads and (m := re.match(r"[^\w\n①②③]*(?:第([一二三])场|([①②③]))", l)):  # 「12.20」下面「第一场」「第二场」：日期只写了一次
            if (m[1] or m[2]) in "一①":
                heads[-1] = (i, heads[-1][1])
            else:
                heads.append((i, heads[-1][1]))
    heads, whole = [], heads
    for (i, d), end in zip(whole, [*(i for i, _ in whole[1:]), len(lines)]):  # 「🎀甲团 演出时间 服装 出席成员」空一行「🎸甲团小分队 演出时间 服装 出席成员」：同一天两段
        heads.append((i, d))
        at_, put, on = ([k for k in range(i, end) if re.match(p, lines[k])] for p in (r"\W*(?:演出|上台)时间\W{0,3}\d{1,2}:\d\d", rf"\W*{_DRESS}\s*:", r"\W*(?:出席|出演|参演)(?:成员|人员)?\s*:"))
        if len(at_) == len(put) == 2 and len(on) in (0, 2) and (cut := max((k for k in range(at_[0], at_[1]) if not lines[k].strip()), default=0)) and max([put[0], *on[:1]]) < cut < min([put[1], *on[1:]]):
            heads.append((cut + 1, d))
    out: dict[str, list] = {}
    if len(heads) == len({d for _, d in heads}):
        return out
    for (i, d), end in zip(heads, [*(i for i, _ in heads[1:]), len(lines)]):
        ends: dict[str, dict] = {}
        part = "\n".join(lines[i:end])
        part = part if _DAY.search(lines[i]) else f"{int(d[5:7])}.{int(d[8:])}\n{part}"
        stands(part, at, names, ends)
        g = _seats(part, at, crew, names).get(d) or {}
        out.setdefault(d, []).append([int(next(iter(ends[d]))) if len(ends.get(d, ())) == 1 else -1 if d not in ends and _NOT_YET.search(part) and re.search(r"(?m)^\W*\w{0,4}(?:地[点址]|场地)\W", part) else None, {k: x for k, x in g.items() if k != "fete"}])
    same, listed = lambda g: json.dumps(g, sort_keys=True, ensure_ascii=False), lambda g: bool(g.keys() & {"here", "plus", "dots", "all"})
    return {d: l for d, l in out.items() if len(l) > 1 and all(a is not None and g for a, g in l) and len({listed(g) for _, g in l}) == 1 and len({a for a, _ in l}) == len(l) and len({same(g) for _, g in l}) > 1}


def _day_rows(text: str) -> str:
    """「参演:12.31💙💖✈️@某团」下面接着「1.1💛💚」「1.2💛💚」：一天一行，第一天挨着标签写。「衣装:jk(12.31)」下面接着「私服(1.1)」：日子写在后面。"""
    text = re.sub(r"(?:🈚|[无無])\ufe0f?\s*本番(?=[^\n]*(?:✈|🛩|飞行))", " ", text)  # 本团不演，这几位去别的团飞行：名单照样是她们
    text = re.sub(rf"(?m)^(\W*(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员|名单)?\s*:)[ \t]*(?={_MD}[^\n]*\n\W*{_MD}[^\n]*{_HEART})", r"\1\n", text)
    row = rf"[^\W\d][^\n()]{{0,20}}\({_MD}\)[^\w\n]*"
    return re.sub(rf"(?m)^(\W*{_DRESS}\s*:)[ \t]*({row}(?:\n[^\w\n]*{row})+)$", lambda m: m[1] + ";".join(re.sub(rf"^\W*(.*?)\(({_MD})\).*$", r"\2\1", l) for l in m[2].split("\n")), text)


def _legend(text: str, at: dt.datetime) -> str:
    """「1.1 参与成员:甲乙」「1.2 参与成员:甲丙」写完了，最后又一行「参加成员:」下面一个个 @：是这几天合起来的，不是 1.2 那天的。"""
    lines = text.split("\n")
    days = [i for i, l in enumerate(lines) if (m := _DAY.search(l)) and not re.search(r"\w", l[:m.start()]) and _date(m, at)]
    lists = [i for i, l in enumerate(lines) if re.match(r"\W*(?:出席|出勤|出演|参演|参加|参与)(?:成员|人员|名单)\s*[:|]", l)]
    if len(days) < 2 or len(late := [i for i in lists if i > days[-1]]) < 2 or not any(days[0] < i < days[-1] for i in lists) or lines[late[-1]].partition(":")[2].strip():
        return text
    end = next((i for i in range(late[-1] + 1, len(lines)) if not lines[i].strip().startswith("@")), len(lines))
    return "\n".join(lines[:late[-1]] + lines[end:]) if end - late[-1] > 2 else text


def _seats(text: str, at: dt.datetime, crew: list[dict], names: list[str]) -> dict[str, dict]:
    mine, out, day, more, gap, full = sides(*names), {}, None, None, False, {_key(n) for n in names} - {""}
    near = lambda x: at.date() - dt.timedelta(days=2) <= x <= at.date() + dt.timedelta(days=40)
    text = _legend(re.sub("|".join(_TRAD), lambda m: _TRAD[m[0]], _even(text, at)), at)
    text = _day_rows(_labels(_till(text)))
    text = re.sub(rf"(?m)^(\W*(?:出席|出勤|出演|参演|参加)(?:成员|人员)\s*:)\s*[两二三四]\s*[日天](?:都是|均为?)?(?=\W*{_HEART})", r"\1", text)  # 「出席成员:三日💛🩵」：三天都是她们
    text = _MMDD.sub(lambda m: f"{m[1]}{int(m[2])}月{int(m[3])}日", text) if not _DAY.search(text) or len(_MMDD.findall(text)) > 1 else text  # 别处写着日期的，单独一个「1230 上海 开场」是钟点
    text = re.sub(r"(?m)^(\W*?)[\[【]\s*((?:出席|出勤|出演|参演|登场|参加|参与|缺席)(?:成员|人员|メンバー))\s*[】\]]\s*?[:|]?|^(\W*(?:出席|出勤|出演|参演|登场|参加|参与)(?:成员|人员|メンバー))[ \t]*\n(?=[ \t]*(?:" + _HEART + r"|@))",
                  lambda m: f"{m[1] or ''}{m[2] or m[3]}:", text)  # 「【出席成员】甲、乙」「⌖ 出演成员」下一行才是名单：补上冒号
    text = re.sub(rf"(?m)^(\W*(?:本[场日次周])?(?:出席|出勤)(?:阵容|名单))[ \t]*(?=\n[ \t]*(?:{_HEART}|@))", r"\1:", text)  # 「🎤本次出席阵容」下面一行一位
    text = re.sub(r"(?m)^(\W*(?:演出|舞台|上台)时间)[ \t]*[&和与/][ \t]*((?:出席|参演|出演)成员)[ \t]*:?[ \t]*\n?[ \t]*(\d{1,2}:\d\d\s*[-~–—]\s*\d{1,2}:\d\d)[ \t]*(?=\S)", r"\1:\3\n\2:", text)  # 「演出时间&出席成员:」下一行「12:50-13:10 🩷❤️💚+飞行🩵」
    text = _OWN_LABEL.sub(lambda m: f"出席成员:{m[1]}" if len(ws := re.sub(rf"{_ICON}|\ufe0f", " ", m[1]).split()) > 1 and all(_find(w, crew) for w in ws) or not ws and len(re.findall(_HEART, m[1])) > 1 else m[0], text)
    text = _date_first(_apart(text), lambda m: (x := _date(m, at)) and near(x))
    text = "\n".join(l if _RANGE.match(l) or _SELL.match(l) else _ACROSS.sub(lambda m: _each(m, at), l) for l in text.split("\n")) if (across := _ACROSS.search(text)) else text
    text = _SPAN.sub(lambda m: "&".join(f"{m[1]}{m[2]}{d}" for d in range(int(m[3]), int(m[4]) + 1)) if 0 < int(m[4]) - int(m[3]) < 4 else m[0], text) if (span := bool(across or _SPAN.search(text))) else text
    if not _DAY.search(text) and (m := re.search(r"本日|今[天日晚]|明[天日晚]", text)):
        day = (at.date() + dt.timedelta(days=m[0][0] == "明")).isoformat()
    elif not day and not _DAY.search(text) and at.hour > 5 and len(text) < 240 and (_OPEN.search(text) or _LEAVES.search(text)):  # 「特典会开始啦」下面「成员:甲、乙」；「莫莫因身体原因将在16:00结束特典」
        day = at.date().isoformat()
    pair: dict[str, list] = {}
    fly = pairs = False
    wears = ""  # 「两日服装主题」：每一天都是这一身
    worn = None  # 哪天、第几行说了穿什么
    last, run, sold, head, heads = False, set(), False, False, False  # 挨着的几行都只有日期、城市：是行程表，不是哪一天的情报
    block, prev, days = "", "", []  # block：「出席成员：」「服装主题：」单独一行，下面一天一行；days：每一行说的是哪天
    fresh = lambda: {"here": [], "away": [], "plus": [], "guest": [], "dots": []}
    tint = {m["c"] for m in crew if m["c"]}
    trips, off = {}, []
    for line in text.split("\n"):
        if (m := _TRIP.match(line.strip())) and len(hs := re.findall(_HEART, m[1])) == len(set(hs)) and _ours({HEARTS[h] for h in hs}, tint) or _TRIP_ALL.match(line) and not _NOT_SHOW.search(line):
            for d in filter(None, (_date(x, at) for x in _DAY.finditer(line))):
                trips.setdefault(d.isoformat(), {"dots": hs} if m else {"all": 1})
        elif (m := _ROW_MARKS.match(line)) and (hs := _own_marks(m[1], crew, True)):  # 「1.30福州某某祭(🍑🐟)」：只有这一天是这两位
            more = len(re.findall(_ICON, m[1])) - len(hs)  # 还没介绍的新人：对不上是谁，只算进人数
            for d in filter(None, (_date(x, at) for x in _DAY.finditer(line))):
                trips.setdefault(d.isoformat(), {"dots": hs, **({"more": more} if more else {})})
    for line in text.split("\n"):
        line = line.strip()
        days.append(day)
        if block and (m := _DAY.search(line)) and not re.search(r"\w", line[:m.start()]) and (x := _date(m, at)) and near(x) and (block != "look" or _CLOTHES.search(line, m.end())) and _row(re.sub(r"^日?\s*(?:\([^)]{1,4}\)|(?:周|星期).)?\s*:?\s*", "", line[m.end():]), block, crew, mine, own := out.get(x.isoformat()) or fresh()):
            out[x.isoformat()] = own
            continue
        block = "who" if (m := _WHO.match(line)) and not next(filter(None, m.groups()), "").strip() else "wear" if re.fullmatch(rf"\W*{_DRESS}\s*:?\s*", line) else "look" if re.fullmatch(rf"\W*{_DRESS}(?:预告|公开)\W*", line) else block if not line else ""  # 「服装公开」下面也可能是「12.26 广州某某祭」：写着是什么衣服的才算
        dates = [(m.start(), x) for m in _DAY.finditer(line) if (x := _date(m, at))]
        if re.match(r"\W*🎂", line) and not re.search(r"sp(?![a-z])|祭|专场|live|出席|演出", line, re.I):  # 「🎂1月21日」：生日，不是演出
            dates = []
        if _BARE_DAY.match(line) and not ((len(dates) > 1 or _ACROSS.search(line)) and re.search(r"(?:行程|安排|情报|预告|信息)\W*$", line)):  # 「4.4-4.6日行程安排」是总标题
            run = {x for _, x in dates} if len(dates) == 1 and dates[0][1] in run and heads else run | {x for _, x in dates}  # 「1.1/1.3 某某指引位置」是总标题，下面「「01.01」某某拼盘」才是一天一段
            heads = len(dates) > 1
        elif re.search(r"\w", line) or _RULE.fullmatch(line):
            if len(run) > 1 and not _DETAIL.match(line) and not (any(g.keys() & {"all"} or g["here"] or g["dots"] for g in out.values()) and next((bool(_WHO.match(l.strip())) for l in text.split("\n")[len(days) - 1:] if _DAY.search(l) or _WHO.match(l.strip())), False)):  # 「1.2」「???」「1.3」「某某见面会」下面写着「参与成员:全员」：前几天也是这样一天一段的，这一段还是 1.3
                day, more = None, None
            run = set()
        if (m := _RANGE.match(line)) and all(ends := [_DAY.search(x) and _date(_DAY.search(x), at) for x in m.groups()]) and near(ends[0]) and 0 < (ends[1] - ends[0]).days < 4:
            day, more, sold = ends[0].isoformat(), None, False
            pair[day] = [(ends[0] + dt.timedelta(days=i + 1)).isoformat() for i in range((ends[1] - ends[0]).days)]
        elif (d := next((x for _, x in dates if near(x)), None)) and not _OUT.search(line.split(":")[0]):
            if _SELL.match(line) or re.match(r"\W*时间\s*:", line) and re.search(r"预售|开售|上架|发售|售卖", prev):  # 卖东西的起止：说的还是原来那天
                more, sold = None, True
                continue
            day, more, sold = d.isoformat(), None, False
            days[-1] = day
            pair.pop(day, None) if {x for _, x in dates} == {d} else None  # 「12.24~12.25福利」下面又一天一段：各说各的
            if (_BOTH.match(line) and not re.search(r"(?:信息|情报|行程|预告|安排|详情)\W*$", line) or span and re.search(r"\d&\d", line) and not re.search(r"(?:信息|情报|行程|(?<![衣服]装)预告|安排|详情)\W*$", line)) and len(dates) > 1 and dates[0][1] == d and 0 < (dates[1][1] - d).days < 3:  # 「1.9&1.10长沙某某见」
                pair[day] = [x.isoformat() for _, x in dates[1:4] if 0 < (x - d).days < 4]
            elif len(dates) > 1 and dates[0][1] == d and all(re.match(r"日?\s*(?:\([^)\n]{1,4}\))?\s*在[^,，;；\n]{1,14}?\d{1,2}:\d\d", line[m.end():]) for m in _DAY.finditer(line)):  # 「1.2在聚8场12:00,1.3在新世界树11:00」下一行「出席成员:全员」：说的是每一天
                pair[day] = [x.isoformat() for _, x in dates[1:4] if 0 < (x - d).days < 4]
        elif dates and not d and len(re.findall(r"\w", line[:dates[0][0]])) == 0:  # 「7.25 上海 又又中心」：说的是别的日子了
            day, more = None, None
        prev = line or prev
        for m in re.finditer(r"(?:\s*(?:今[日天晚]|本场|当[日天]))?将?(?:演出(?:结束)?[后後])?\s*不(?:参[与加]|出席)(?:本场|本日|当天|当日|今[日天晚]|(?P<of>[^\W\d_]{2,14}?)(?=的?特典))?(?:演出(?:结束)?[后後])?的?特典|(?:\s*(?:今[日天晚]|本场|当[日天]))?将?\s*[仅只](?:参[与加]|出席)\s*(?:[「『【]?[\w.!·\- ]{2,24}?[」』】]?的?)?(?:演出|舞台|表演)(?:演出)?(?:环节|部分|(?=\s*(?:[,，。;；!！~)]|$)))(?!(?!\s*[,，]?\s*不).{0,6}特典)", line) if day else ():  # 「@某某 不参与本场特典环节」「*支援成员莫莫仅参与甲团演出环节」：她会上台
            if (not m["of"] or (own := _key(m["of"].translate(_SIMPLE))) in full or any(x in own for x in mine)) and (hers := _whose_word(line[:m.start()], crew, mine)):  # 「🩷莫莫因行程原因不参与特典环节」；「不参与平特特典」「不参与乙团特典」：另说
                got = out.setdefault(day, {"here": [], "away": [], "plus": [], "guest": [], "dots": []})
                got["come"], got["else"] = [*got.get("come", ()), *hers], {**got.get("else", {}), **dict.fromkeys(hers, "~团切" if re.match(r"(?:典?会)?\s*[,，]\s*[仅只](?:参[与加])?团切", line[m.end():]) else "")}
        for m in (m for m in _SOME_PERK.finditer(line) if not m["e"] or len(re.findall(rf"{_SORTED}(?:时间)?\W{{0,3}}\d{{1,2}}:\d\d", text)) < 2) if day else ():  # 「成员莫莫仅参与平特环节」「@琉璃 于01:00结束特典」：来了，特典只参加一段（前面加「~」记下）
            before = line[:m.start()]
            if hers := _whose_word(before, crew, mine) or (x := re.search(rf"[,，;；。][ \t]*({_MD})?[ \t]*([^\s,，;；。]+)$", before)) and (not x[1] or f"{_date(_DAY.search(x[1]), at)}" == day) and _these(x[2], crew, mine):  # 「两日均仅有平特,1.2成员莫莫的平特时间截止13:00」
                got, till = out.setdefault(day, fresh()), m["a"] or m["b"] or m["c"] or m["d"] or m["e"]
                got["come"], got["else"] = [*got.get("come", ()), *hers], {**got.get("else", {}), **dict.fromkeys(hers, "~" + (m["t"] or f"特典{int(m['n'])}分钟" if m["t"] or m["n"] else till.zfill(5) if till else {"平": "平特", "前": "前特"}.get(m["k"][0], "终特")))}
        for m in re.finditer(r"\s*(?:今[日天晚]|本场|当[日天])?\s*不参[与加](?:本场|本日|当天|当日|今[日天晚])?的?([平終终后後前])特(?:典会?)?(?![\w券])", line) if day else ():  # 「*因个人行程安排,莫莫不参与后特」：那天只有这一段的，她只上台
            kinds = {_sorts(k) for k in re.findall(_SORTED, text.replace(m[0], ""))} - {_sorts(m[1] + "特")} or ({"平"} if m[1] in "終终后後" and _long_perk(text) else set())
            if not kinds and len(re.findall(_SORTED, text)) == 1 and not re.search(r"特典|物[贩販]", text):  # 临时通知只有一句「今日莫莫不参与终特」，没说还有哪一种：参加的是另一种
                kinds = {"平"} if m[1] in "終终后後" else {"终"}
            if len(kinds) < 2 and (hers := _whose_word(line[:m.start()], crew, mine)):
                got = out.setdefault(day, fresh())
                got["come"], got["else"] = [*got.get("come", ()), *hers], {**got.get("else", {}), **dict.fromkeys(hers, "".join("~" + {"平": "平特", "前": "前特"}.get(k, "终特") for k in kinds))}
        if day and (m := _ONLY_THESE.search(line)) and len(few := _short(m[1], crew)) > 2:
            out.setdefault(day, fresh())["only"] = few
        if day and (m := _HER_DAY.search(line)):
            out.setdefault(day, fresh())["fete"] = m[1]
        for m in _FOLLOW.finditer(line) if day else ():  # 「终演后特典:🩵❤️💚(莫莫特典跟随乙团)」：她的特典在另一个团那边
            if hers := _these(re.split(r"[(（]", line[:m.start()])[-1], crew, mine):
                got = out.setdefault(day, fresh())
                got["come"], got["else"] = [*got.get("come", ()), *hers], {**got.get("else", {}), **dict.fromkeys(hers, m[1].strip())}
        for m in (*_ELSE.finditer(line), *_ELSE_BARE.finditer(line)) if day else ():  # 「*莫莫仅参与「乙团」特典会」：她会上台，特典在另一个团那边；写的是本团就没有别的意思，只盖掉先前说的（None）
            if not _sorts(f"{m[1]}特") and not re.search(r"演出|场|部|轮|\d\s*[:点日月]", m[1]) and (hers := _these(line[:m.start()], crew, mine)):
                got, ours = out.setdefault(day, fresh()), any(x in _key(m[1]) for x in mine)
                got["come"], got["else"] = [*got.get("come", ()), *(() if ours else hers)], {**got.get("else", {}), **dict.fromkeys(hers, None if ours else m[1].strip())}
        if _absent(line) and re.search(r"本周(?:的|所有|全部|[两三四]?[日天场]?)*(?:演出|活动|公演|行程)", line):
            off += missing(line, crew)
        if _absent(line) and not re.search(r"起|(?<![日号號\d])\s*至|至(?!\s*\d)", line) and (when := _more_days(line, at)) - {day}:  # 「12月25日 琉璃因身体不适无法出席」写在一行里
            for x in when:
                out.setdefault(x, {"here": [], "away": [], "plus": [], "guest": [], "dots": []})["away"] += missing(line, crew)
            continue
        if sold and re.match(r"\W*参与", line):  # 「下架时间:1月5日 / 参与成员:」：说的是拍立得，不是演出
            more = None
            continue
        got = out.setdefault(day, {"here": [], "away": [], "plus": [], "guest": [], "dots": []}) if day else None
        if got is None:
            continue
        if head and not _absent(line) and len(some := [x for x in re.split(r"\s*[/、,，&]\s*", re.sub(r"\s*[+＋].*$", "", line)) if x]) > 1 and all(_find(x, crew) for x in some):  # 「2026年12月31日」下一行「甲/乙/丙+✈️」
            got["here"] += [_find(x, crew)["u"] for x in some]
            head = False
            continue
        head = bool(_BARE_DAY.match(line)) or head and not line
        if re.search(rf"{_HEART}[\s\ufe0f+]*(?:[✈🛩]\ufe0f?\s*)+$", line):  # 「参演成员 💜💛✈️」：那天有人来飞行，是谁写在别处
            got["plane"] = 1
        if last and line and not re.search(r"[::]", line) and (kin := _aside(line, crew)):  # 「💃成员:🩷💙💛」下一行「🍪一仔(研修生)🍪小羽(研修生)」
            got["here"] += kin
            continue
        last = False
        if m := _AWAY.match(line):
            tmp = {"here": [], "plus": [], "guest": [], "dots": []}
            _list(m[1], crew, mine, tmp)
            got["away"] += tmp["here"]
            more = None
        elif (m := _GUEST.match(line)) and not _DAY.match(m[1]) and not (re.match(r"\W*[✈🛩]", line) and "@" not in line and find_city(m[1])):  # 「✈️12.19北京」「✈️杭州 某某公演」是行程，不是嘉宾
            for x in {x.isoformat() for _, x in dates if near(x)} | {day} if "场次" in line else {day}:  # 「余下演出场次为2026.12.31、2027.01.02」
                _list(m[1], crew, mine, own := out.setdefault(x, {"here": [], "away": [], "plus": [], "guest": [], "dots": []}), guest=True)
                if x and "成员" in line[:m.start(1)] and re.fullmatch(rf"(?:{_ICON}\s*){{1,3}}", m[1].strip()) and not any(h[0] in HEARTS or _whose_sign(h[0], crew) for h in re.findall(_ICON, m[1])):  # 「飞行成员:🐶」：没写名字，也不认识这个图标，记着多来了一位
                    own["more"] = len(re.findall(_ICON, m[1]))
            more = None if line.count(")") > line.count("(") else "guest" if not m[1].strip() else "fly" if _TAGS_ONLY.match(m[1]) or _NICK_AT.match(m[1]) else None
        elif m := _WHO.match(line):
            who, gone = _but(next(filter(None, m.groups()), ""), crew)
            if clock := re.match(r"\W*\d{1,2}[:.]\d\d(?:\s*[-~–—至到]+\s*\d{1,2}[:.]\d\d)?", who):  # 「演出:13:30-13:50💜❤️ 特典:平特 C」：时间、特典都不是名字
                who = re.split(r"(?:特典|物[贩販])\w{0,3}\s*:", who[clock.end():])[0]
            got["away"] += gone
            if _ALL.search(who):
                got["all"] = 1
            had = len(got["plus"])
            _list(_ALL.sub(" ", re.sub(r"全[员体][^\s+＋&、,，/]{0,4}", " ", re.sub(r"(?<=全[员体])\s*\([^()@]*(?:披露|新成员|新人)[^()@]*\)", " ", who))), crew, mine, got)  # 「全员(有新成员披露哦~)」
            if clock:  # 「演出:15:30左右,以实际为准」：时间后面的话，对得上人的、写了账号的才算名字
                got["plus"][had:] = [w for w in got["plus"][had:] if w in got.get("at", ())]
            more, last = None if re.fullmatch(r"\(.*\)\W*", line) else "tags" if who.strip() or clock else "here", bool(who.strip())  # 「(出席成员:…)」写在括号里，下面 @ 的是同台的别的团
            pairs, fly = bool(_PAIRS.fullmatch(who.strip())), bool(got.get("all") and _FLY.search(who))
        elif _EVERY.search(line) and not re.search(r"[非除]全员|[?？]", line):
            got["all"], more = 1, None
            got["away"] += _but(line, crew)[1]
            if m := _FLY.search(line):  # 「全员出席,飞行嘉宾@某某」
                _list(line[m.start():], crew, mine, got, guest=True)
        elif (m := _DOTS_ONLY.search(line)) and not re.search(r"缺席|请假|不出席", line):
            tail = m[2] or m[4] or ""
            back = {c for x in re.findall(r"([\u4e00-\u9fff])色", tail) if "@" in tail and (c := hue(x))}  # 「欢迎我们的白色回家串门@某某」：🤍 说的是她
            _list("".join(h for h in re.findall(_HEART, m[1] or m[3]) if HEARTS[h] not in back), crew, mine, got)
            if ats := re.findall(r"@[\w·\-]+", tail):
                _list(" ".join(ats), crew, mine, got, guest=True)
            more = None
        elif (m := _NO_COLON.match(line)) and all(_find(w, crew) for w in re.split(r"[、,，/&+\s]+", m[1].strip())):
            _list(m[1], crew, mine, got)
            more = None
        elif len(two := list(_DAY.finditer(line))) > 1 and (_WEAR.match(line) or all(re.match(r"日?\s*穿(?!搭)", line[x.end():]) for x in two)):  # 「衣装:1.1打歌服;1.2私服」「1.1穿图上麻将旗袍,1.2穿公式服」
            for a, b in zip(two, two[1:] + [None]):
                if (x := _date(a, at)) and (w := re.sub(r"[^\w\s.&/+·、,~()-]", "", re.sub(r"^日?\s*穿(?:图[上中]的?)?", "", line[a.end():b.start() if b else len(line)])).strip(" ,、~-")):  # 「1.1-制服1.2-团T」
                    out.setdefault(x.isoformat(), {"here": [], "away": [], "plus": [], "guest": [], "dots": []}).setdefault("wear", _dress(w))
            more = None
        elif m := _WEAR.match(line) or _PUT_ON.match(line) or _AFTER_TIME.match(line):
            if w := _dress(m[1][:next((i for i in range(1, len(m[1])) if _key(m[1][i:]) in full), None)]):  # 「妆造:中华风 甲团Alpha」：写在最后面的团名不是衣装
                got.setdefault("wear", w)
                if re.match(r"\W*[两三]日", line):
                    wears = w
                worn = (day, len(days)) if got["wear"] == w else None
            elif re.search(r"待|未定|见|图", m[1]):  # 「演出服装:待定」：下面「特典服装」说的是另一身
                got["later"] = ""
            more = None
        elif m := _MEET_WEAR.match(line):  # 只写了「特典服装」的，那天穿的就是它；写了演出服装的，听演出那句
            got.setdefault("later", _dress(m[1]))
            more = None
        elif worn == (day, len(days) - 1) and _SECOND.match(line) and not re.search(r"\(\s*(?:sp|特典?)(?:\s*[+/&、]\s*(?:sp|特典?))*\s*\)\W*$", line, re.I) and (w := _dress(line)):  # 「演出服装:本番 中华风」下一行「3m主题服装 红色系」：一天两身
            got["wear"], more = f"{got['wear']}/{w}", None
        elif _absent(line):
            got["away"] += missing(line, crew)
        elif more == "fly":  # 「飞行成员:@甲」下面一行还是一个 @
            if _TAGS_ONLY.match(line) or _NICK_AT.match(line):
                _list(line, crew, mine, got, guest=True)
            else:
                more = None
        elif more == "tags":  # 「出席成员:@甲」下面一行一个 @
            if fly and (m := _LONE.match(line)) and not _find(m[1], crew) and not any(x in _key(line) for x in mine):  # 「出席成员:全员+飞行成员」下面，自家的写完了，再写飞行的几位
                _list(re.sub(r"(?<=\w)\s+@", "@", re.sub(_HEART, " ", line)), crew, mine, got, guest=True)
            elif _TAGS_ONLY.match(line) or pairs and _PAIRS.fullmatch(line):
                _list(line, crew, mine, got)
            elif line:
                more = None
        elif more == "here" and re.fullmatch(r"\W*(?:全员|全体成员|全部成员)\W*", line):  # 「出席成员:」下一行「🍬全员💕」
            got["all"], more = 1, None
        elif more and line and not re.search(r"[::]", line):
            if gap and got.get("here" if more == "here" else "guest") and not re.search(rf"@|{_HEART}", line) and not any(_find(w, crew) for w in re.split(r"[、,，/&+\s]+", line)):  # 名单写完空了一行，下面说别的了
                more = None
            else:
                _list(line, crew, mine, got, guest=more == "guest")
        elif not line or re.search(r"[::]", line):
            more = None if line else more
        gap = not line
    for x, rest in pair.items():
        for y in rest if out.get(x) else ():
            if not any(out.get(y, {}).get(k) for k in ("here", "plus", "dots", "all")):
                own = out.get(y, {})
                out[y] = {**{k: list(v) if isinstance(v, list) else v for k, v in out[x].items() if k != "wear"}, **{k: v for k, v in own.items() if k == "wear"}, "gone": own.get("away", [])}
    for x in out.values():  # 「支援成员可可仅参与…」：名单里也写了她，是同一位
        x["plus"] = [n for n in x["plus"] if _key(n) not in map(_key, x["guest"])]
    lines, told = text.split("\n"), lambda x: any(x.get(k) for k in ("here", "plus", "dots", "all"))
    spot = [i for i, l in enumerate(lines) if _ONE_LIST.match(l)]
    when = [(i, x) for i, l in enumerate(lines) if not _NOT_SHOW.search(l) and (first := _DAY.search(l)) and _DAY_HEAD.fullmatch(l[:first.start()]) and not re.search(r"特典|物[贩販]", l[:first.start()]) for m in _DAY.finditer(l) if l[m.end():m.end() + 1] != "の" and (x := _date(m, at)) and near(x) and x >= at.date()]
    if spot and any((m := _DAY.search(l)) and _DAY_HEAD.fullmatch(l[:m.start()]) and (x := _date(m, at)) and not near(x) for l in lines[:spot[0]]) and all(i > spot[0] for i, _ in when):  # 置顶里先是演完的一天和那天的名单，后面几天还没写
        spot = []
    if spot and re.match(r"\W*(?:本周)?(?:参与|参加)", lines[spot[0]]) and not _ON_STAGE.search(text):  # 「参与成员:」也可能是主题切、宿题的，有演出时间才算
        spot = []
    if len(spot) == 1 and len({x for _, x in when}) < 8 and len({i > spot[0] for i, _ in when}) == 1:  # 几天只写了一份名单，写在最前面或者最后面：哪天都是她们
        got, i = {"here": [], "away": [], "plus": [], "guest": [], "dots": []}, spot[0]
        who = _ONE_LIST.match(lines[i])[1]
        if not who.strip() and (len({x for _, x in when}) == 1 or {i - 1, i - 2} <= {j for j, _ in when}) and i + 1 < len(lines) and not re.search(r"[::]", lines[i + 1]) and not _DAY.search(lines[i + 1]) and not _TAGS_ONLY.match(lines[i + 1].strip()):  # 「💗派对参与成员:」下面一行才是「🐰甲 🐹乙」；上面一天一行、写的是各天穿什么，也一样
            i += 1
            who = lines[i]
        if _ALL.search(who):
            got["all"] = 1
        _list(_ALL.sub(" ", re.sub(r"全[员体][^\s+＋&、,，/]{0,4}", " ", who)), crew, mine, got)
        while (i := i + 1) < len(lines) and _TAGS_ONLY.match(lines[i].strip()):
            _list(lines[i].strip(), crew, mine, got)
        i += i + 1 < len(lines) and not lines[i].strip()
        if i < len(lines) and (i > max(j for j, _ in when) or len({x for _, x in when}) == 1) and (m := _GUEST.match(lines[i].strip())) and not _DAY.search(lines[i]):  # 共用的名单下面「飞行成员:@某某」：也是每一天都来
            _list(m[1], crew, mine, got, guest=True)
            while not m[1].strip() and (i := i + 1) < len(lines) and _TAGS_ONLY.match(lines[i].strip()):  # 「飞行成员」单独一行，下面一行一个
                _list(lines[i].strip(), crew, mine, got, guest=True)
        for x in {x.isoformat() for _, x in when} if told(got) else ():
            if not told(own := out.get(x, {})):
                out[x] = {**{k: list(v) if isinstance(v, list) else v for k, v in got.items()}, **{k: v for k, v in own.items() if v}}
    if len(only := {x.isoformat() for _, x in when}) == 1 and told(own := out.get(next(iter(only)), {})) and not own.get("wear") and not own.get("later") and len(ws := {w for l in lines[:next(i for i, l in enumerate(lines) if _DAY.search(l))] if (m := _WEAR.match(l.strip()) or _MEET_WEAR.match(l.strip())) and (w := _dress(m[1]))}) == 1:
        own["wear"] = ws.pop()  # 「出席成员:甲、乙 / 服装:中华风」写在日期前面
    if len(on := [d for d, x in out.items() if told(x)]) > 1 and [d for d, x in out.items() if x.get("wear") or x.get("later")] == [max(on)] and len(put := [i for i, l in enumerate(lines) if _WEAR.match(l.strip()) or _MEET_WEAR.match(l.strip())]) == 1:
        part = "\n".join(l.strip() for l in lines[:put[0] + 1]).split("\n\n")  # 一天一段、段里都写了谁来，最后另起一段「演出衣装:不良JK」：这几天都穿它
        if not _DAY.search(part[-1]) and sum(bool(_DAY.search(x) and re.search(r"(?m)^\W*(?:出席|出演|参演|参与)(?:成员|人员)", x)) for x in part) == len(on):
            for d in on:
                out[d].update({k: out[max(on)][k] for k in ("wear", "later") if k in out[max(on)]})
    if crew and not all(told(out.get(x, {})) for x in filter(None, days)):
        for d, x in _crewed(lines, days, crew, mine, at).items():
            if not told(own := out.get(d, {})):
                out[d] = {**fresh(), **own, **x, "guest": [*own.get("guest", ()), *x["guest"]]}
    if crew and len(rows := [i for i, l in enumerate(lines) if _HEARTED.fullmatch(l) or re.fullmatch(r"\s*(?:@[\w·\-]+\s*){2,}", l)]) == 1 and len({x for _, x in when}) == 1 and (row := next((i for i, _ in when if i == rows[0] + 1), 0)) and any("📍" in l for l in lines[row:row + (1 if _HEARTED.fullmatch(lines[row - 1]) else 5)]) and not re.search(r"缺席|请假|不[能会]?(?:参加|出席|到场|来)|开奖", text) and not any(told(x) for x in out.values()):
        _list(lines[row - 1], crew, mine, got := fresh())  # 只说一天，「💗@甲 💜@乙」紧接着「1.2📍郑州」：那天来的就是她们
        if 1 < len(set(got["here"])) < len(crew) and not got["plus"] and not got["guest"]:
            x = when[0][1].isoformat()
            out[x] = {**got, **{k: v for k, v in out.get(x, {}).items() if v}}
    if (m := _EVERY_DAY.search(text)) and (_key(m[1]) in mine or re.fullmatch(r"\W*全[员体](?:成员)?", m[1])) and len(whole := {x.isoformat() for _, x in when}) in ((_COUNT.index(m[2]) % 6 + 2,) if m[2] else (1, 2, 3, 4, 5)):
        for x in whole:
            if not told(own := out.get(x, {})):
                out[x] = {**fresh(), **own, "all": 1}
    if (m := _ALL_DAYS.search(text)) and len(whole := {x.isoformat() for l in lines if not re.search(r"截止|预约|[预开发]售|[上下]架|电切", l) and (y := _DAY.search(l)) and _DAY_HEAD.fullmatch(l[:y.start()]) and (x := _date(y, at)) and near(x)}) in ((_COUNT.index(m[1]) % 6 + 2,) if m[1] else (2, 3, 4, 5)):
        for x in whole:
            if not told(own := out.get(x, {})):
                out[x] = {**fresh(), **own, "all": 1}
    for x in out if off else ():  # 「@某某 由于个人行程原因,将不参与本周演出」写在最后：这几天都不来
        if 0 <= (dt.date.fromisoformat(x) - at.date()).days < 8:
            out[x]["away"] = [*out[x].get("away", ()), *(u for u in off if u not in out[x].get("here", ()))]
    if wears:
        for x in {x.isoformat() for _, x in when} | {*filter(None, days)}:
            out.setdefault(x, fresh()).setdefault("wear", wears)
    for a in _visits(text) if any(x.get("plane") for x in out.values()) else ():  # 「出席成员:❤️💙✈️」，前面写过「本周邀请到@某某作为飞行嘉宾」
        for x in out.values():
            x["guest"] += [a] * bool(x.get("plane") and not x["guest"])
    if not any(told(x) for x in out.values()) and (who := _visits(text)) and len(when := [x for l in lines if re.search(r"场次|出席", l) and "@" not in l and len(xs := [y for m in _DAY.finditer(l) if (y := _date(m, at)) and near(y)]) > 1 for x in xs] or _their_days(lines, at, near)):  # 「支援成员增加 @某某」下面「目前支援场次:12.12 12.19」
        for x in when:
            (own := out.setdefault(x.isoformat(), fresh()))["guest"] += [a for a in who if a not in own["guest"]]
    if len(trips) > 1 or trips and re.search(rf"(?m)^[^\n]*行程[^\n]*$(?:\n[^\w\n]*\([^\n]*\)[ \t]*$)?(?=(?:\n[^\n]*){{0,3}}(?:\n[^\w\n]*{_MD}[^\w\n]*$){{2}})", text):  # 「近期行程」下面只有第一天写了谁来，后两天空着
        for d, hs in trips.items():
            if (near(x := dt.date.fromisoformat(d)) or 40 < (x - at.date()).days < 63) and not any(out.get(d, {}).get(k) for k in ("here", "plus", "dots", "all")):
                out[d] = {"here": [], "away": [], "plus": [], "guest": [], **out.get(d, {}), **hs}
    for x in out.values():
        x.pop("plane", None)
        if few := x.pop("only", None):  # 「演出:…❤️💙🩷💜」下面「特典:18:30-20:30平特C(莫琉云)」：没写到的那位只上台
            there = {*x["here"], *(who[0] for h in x["dots"] if h in HEARTS and len(who := [m["u"] for m in crew if m["c"] == HEARTS[h]]) == 1)}
            if {*few} < there:
                x["come"], x["else"] = [*x.get("come", ()), *(rest := [m["u"] for m in crew if m["u"] in there - {*few}])], {**dict.fromkeys(rest, ""), **x.get("else", {})}
        if off := {*x.get("away", ())} & {*x.get("come", ())}:  # 「缺席成员:莫莫」下面「*莫莫仅参与「乙团」特典会」：那天来是来，去的是乙团，这边她缺席
            x["come"], x["else"] = [u for u in x["come"] if u not in off], {u: k for u, k in (x.get("else") or {}).items() if u not in off}
        if (w := x.pop("later", "")) and not x.get("wear"):
            x["wear"] = w
        if flew := x.pop("flew", None):  # 飞行成员哪几天来：有名单的那天算进名单，没有名单的只多她一位
            x["here" if x["here"] or x["plus"] or x["dots"] or x.get("all") else "guest"] += flew if x["here"] or x["plus"] or x["dots"] or x.get("all") else [m["a"] for m in crew if m["u"] in flew]
    return {d: g for d, x in out.items() if (g := {k: list(dict.fromkeys(v)) if isinstance(v, list) and k != "dots" else v for k, v in x.items() if v})}


def _row(s: str, kind: str, crew: list[dict], mine: set[str], got: dict) -> bool:
    """「出席成员：」「服装主题：」下面一天一行的「12月5日 莫莫 琉璃」「12月5日 女仆主题」：记下来；说的是别的，就不算。"""
    if kind != "who":
        s = re.sub(r"^\S*(?:室|剧院|剧场|馆|厅|live|space|楼)\s+", "", s, flags=re.I)  # 「25某某冰室 🎄圣诞自搭」：前面是场地
        if not (w := _dress(s)) or re.search(r"[:@]", s) or _wide(s) > 24:
            return False
        got.setdefault("wear", w)
        return True
    tmp = {"here": [], "plus": [], "guest": [], "dots": []}
    if _ALL.search(s) and len(s) < 12:
        got["all"] = 1
        return True
    _list(s, crew, mine, tmp)
    if len(tmp["here"]) + len(tmp["dots"]) + len(tmp.get("flew", ())) < max(1, len(tmp["plus"])) or not re.search(rf"@|{_HEART}", s) and len(tmp["here"]) < 2:
        return False
    for k, v in tmp.items():
        got[k] = [*got.get(k, ()), *v] if isinstance(v, list) else v
    return True


_NOT_LIST = re.compile(r"情况|切|宿题|贩|售|特典|飞行|嘉宾|休|毕业|退团|缺席|请假|生日|生诞|寿星|MC|队长|C位|抽|歌|曲|唱|限定|队列|应援|担当|颜?色|约|新(?!年|春|世界|的一[年天])|签|价|券|周边|衣|服|装|妆|谢|制作|编舞|词|摄|工作|主[办催]|联系|客服|关注|微博|介绍|信息|了解|指路|资料|目录|昵称|兼任|支援|养|礼|福利|名额|合影|电|团体|(?<!^)阵容|账号|solo|sp(?![a-z])|^(?:全体|所属|现役|当前)?(?:成员|members?)(?:表|列表)?$", re.I)


def _crewed(lines: list[str], days: list, crew: list[dict], mine: set[str], at: dt.datetime) -> dict[str, dict]:
    """没有「出席」两个字的名单：「振翼成员:莫莫 琉璃」「※列车员:❤️💙」「值班管理员」下一行「莫莫 琉璃」，或者那一天下面单独一行「❤️💙💛」。
    一段里整行都是自家的人、两位以上才算；有一位对不上，这一段就不算。卖东西、唱歌、过生日的标签，成员表，演完的歌单都不算。"""
    text = "\n".join(lines)
    if re.search(r"结课|结算", text) or (songs := next((i for i, l in enumerate(lines) if re.search(r"歌单|set ?list", l, re.I)), None)) is not None and any(d and d <= at.date().isoformat() for d in days):
        return {}
    lines = lines[:songs]  # 提前几天发的，下面附上要唱什么：听到歌单为止
    tint = Counter(m["c"] for m in crew if m["c"])
    stage = (_ON_STAGE.search(text) or re.search(r"\d:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d", text)) and not re.search(r"宿题|主题切", text)
    blocks, now_, clock = [], None, False

    def start(day, label="", line=""):
        nonlocal now_
        now_ = {"day": day, "label": label, "ok": not _NOT_LIST.search(label) and not (not label and re.search("切|售|¥|券", line)) and bool(stage or not re.search("参与|参加", label)), "here": [], "dots": [], "guest": [], "rows": 0}
        blocks.append(now_)

    for line, day in zip(lines, days):
        line = line.strip().replace("\ufe0f", "")
        if not day or _DAY.search(line):
            start(day)
            continue
        if not re.search(rf"\w|{_HEART}", line):
            continue
        if _absent(re.sub(r"\([^)]*\)", " ", line)):  # 「甲、乙因病缺席」：点的是来不了的；「缺席成员:」下面一行也是
            start(day, "" if ":" not in line and missing(line, crew) else "缺席")
            continue
        m = re.match(r"^\W*([^\W\d][\w ]{0,11}?)\s*[:∞|]\s*(.*)$", line)
        body = (m[2] if m else line).replace("|", "、")
        fliers = re.findall(r"([\w·]+)\s*\((?:飞行|支援)[^)]*\)", body)  # 「莫莫 琉璃 可可(飞行)」
        body = re.sub(r"[\w·]+\s*\((?:飞行|支援)[^)]*\)", " ", body)
        hearts, ats = re.findall(_HEART, body), re.findall(r"@([\w·\-]+)", body)
        words = [w for w in re.split(r"[\W_]+", re.sub(r"@[\w·\-]+|\([^)]*\)", " ", body)) if w and not any(_key(w) in _key(a) for a in ats)]
        known = [x for x in (_nick(w, crew) for w in words if len(w) < 16 and (not re.search("切|券", w) or any("切" in x["n"] and _key(x["n"]) == _key(w) for x in crew))) if x]
        ours = [x for a in ats if (x := next((x for x in crew if norm_name(x.get("a") or "") == norm_name(a)), None))]
        if hearts and not (m or words or ats) and clock:  # 「特典 16:05-17:35」下一行「🩷💜🧡💛」：说的是这一天有谁
            start(day, "", line)
        clock = bool(m and re.search(r"特典 ?\d|^(?:物[贩販]|[平前终終后後]特|特典)(?:典?会)?(?:时间)?$", m[1]) and re.search(r"\d:\d\d", line))
        if m or not hearts and not known and not ats:  # 新的一段
            start(day, m[1].strip() if m else re.sub(r"[\W_]", "", line) if len(line) < 14 and not re.search(r"\d|[,，。!！?？~～]", line) else "", line)
        if not (hearts or known or ats):
            continue
        if now_ is None:  # 哪一天是从别处知道的，第一行就是名单
            start(day, "", line)
        listed = re.fullmatch(rf"\W*(?:{_HEART}\W*@?[\w·\-]+\W*)+", line)  # 「💜甲 🩷乙」
        if len(words) - len(known) > (len(known) > 3 and bool(m)):
            if listed:
                now_["ok"] = False
            elif not m:
                start(day, "", line)
            continue
        now_["rows"] += len(ats) == 1 and len(hearts) == 1
        if ats:
            now_["here"] += [x["u"] for x in ours]
            away = [a for a in ats if a not in {x.get("a") for x in ours} and norm_name(a) not in {norm_name(x.get("a") or "") for x in ours}]
            now_["guest"] += [a for a in away if not _OFFICIAL.search(a)]
            now_["ok"] &= not away or bool(now_["label"]) and not any(x in _key(a) for x in mine for a in away)
        elif known:
            now_["here"] += [x["u"] for x in known]
            now_["guest"] += fliers
            now_["ok"] &= len(known) > 1 or bool(now_["label"])
        elif len(set(hearts)) == len(hearts) and (all(tint[c] >= n for c, n in Counter(HEARTS[h] for h in hearts).items()) or _ours({HEARTS[h] for h in hearts}, {*tint})) and (now_["label"] or len(hearts) * 2 >= len(crew) and len(hearts) > 1):
            now_["dots"] += [h for h in hearts if h not in now_["dots"]]
    out, many = {}, lambda x: x["day"] and x["ok"] and (len({*x["here"]}) > 1 or len(x["dots"]) > 1) and not (x["rows"] > 2 and not re.search(r"成员|编队|人员|线", x["label"]))  # 一行一位、没有标签的，是成员表
    sure = {x["day"] for x in blocks if many(x)}
    for x in blocks:
        if many(x) or x["day"] in sure and x["ok"] and x["label"] and x["here"]:  # 「主线:」四位、「隐藏路线:」一位
            got = out.setdefault(x["day"], {"here": [], "dots": [], "guest": []})
            for k in got:
                got[k] += [v for v in x[k] if v not in got[k]]
    return out


def _their_days(lines: list[str], at: dt.datetime, near) -> list[dt.date]:
    """「参与场次:」下面一行一天「12.31成都」「1.1 成都」。"""
    i, out = next((i for i, l in enumerate(lines) if re.fullmatch(r"\W*(?:本次|目前|后续|飞行|支援|[参出]演?|参与|参加|出席)*\s*(?:场次|行程|日程)\W*", l)), len(lines)), []
    for l in lines[i + 1:i + 9]:
        if (m := _DAY.search(l)) and not re.search(r"\w", l[:m.start()]) and (x := _date(m, at)) and near(x) and len(l) < 30:
            out.append(x)
        elif re.search(r"\w", l):
            break
    return out


def _visits(text: str) -> list[str]:
    """全帖写明的飞行、支援是哪几位：「本周邀请到@某某 作为飞行嘉宾」「支援成员增加」下一行「@某某」。"""
    got = re.findall(r"@([\w·\-]+)\s*(?:将?作为|担任|是)\s*(?:本[周场次日]的?)?(?:特邀|限定)?(?:飞行|支援|神秘)(?:嘉宾|成员)", text)
    for m in re.finditer(r"(?m)^\W*(?:(?:本[周场次日])?(?:还|也)?(?:邀请|迎来|请来)[了到]*(?:限定|特邀)?(?:飞行|支援)(?:嘉宾|成员)[^@\n]{0,20}\n?|(?:限定|特邀)?(?:飞行|支援)(?:嘉宾|成员)[^@\n:]{0,6}:?)[^\w@]*((?:@[\w·\-]+[^\w@\n]*)+)$", text):
        got += re.findall(r"@([\w·\-]+)", m[1])
    return list(dict.fromkeys(got))


_CAME_IN = re.compile(r"(?m)^(?=.{0,60}$)[^@\n]*(?:支援|飞行)(?:成员|嘉宾)[ \t]*(?:解禁|披露|公开|介绍|加入|增加)")
_HER_NAME = re.compile(r"(?m)^[^\w@#]*(?:(?:名字|昵称|姓名|艺名|代号)[ \t]*[::]?[ \t]*([^\W\d_][^\n@:,，。]{0,24}?)|([\u4e00-\u9fff]{1,6}[ \t]*[A-Za-z]+(?:[ \t][A-Za-z]+)?))\W*(?:@[^\n]*)?$")


def came_in(text: str, mine: set[str] = frozenset()) -> dict[str, tuple[str, str]]:
    """官号介绍来支援、来飞行的人：账号 → 名字。账号「我是某某」跟艺名对不上，名单里又只写艺名的，靠这个认。一位一段，中间有分隔线。"""
    text = unicodedata.normalize("NFKC", text)
    if not (head := _CAME_IN.search(text)):
        return {}
    text = text[head.end():]
    parts_ = [text] if len(set(re.findall(r"@([\w·\-]+)", text))) == 1 else re.split(r"(?m)^[^\w\n]{6,}$", text)
    return {who.pop(): called(names.pop()) for x in parts_ if len(who := set(re.findall(r"@([\w·\-]+)", x))) == 1 and len(names := {n for a, b in _HER_NAME.findall(x) if (n := (a or b).strip()) and _key(n) not in mine}) == 1}


def _ours_alone(text: str, mine: set[str]) -> bool:
    """「因身体不适不参加 1 月 2 日甲团的演出和特典」：点明了是哪个团的，说的只是自己团这一场。"""
    return any(re.search(r"缺席|无法|不参加|不参与|不能|不出席|不出演|取消", x) and any(_key(m[1]).endswith(tuple(mine)) for m in re.finditer(r"(\S[^的]{1,40})的\s*(?=演出|特典|舞台|表演|出演|活动|公演|live)", x, re.I))
               for x in re.split(r"[\n。!?;,]", unicodedata.normalize("NFKC", text))) if mine else False


def own_words(p: dict) -> dict | None:
    """官号自己说的话。转发自己的行程说「某某今天来不了」，看转发时写的；没写日期就是原帖说的那天。转发别人的不算。"""
    if not (s := p.get("said")):
        return None if p.get("via") else p
    if norm_name(s["author"]) != norm_name(p["author"]):
        return None
    text, *more = re.split(r"//\s*@", s["text"])
    soon = r"本日|今[天日晚]|明[天日晚]"
    if not re.search(soon, unicodedata.normalize("NFKC", text)) and (own := [said for x in more for who, _, said in [unicodedata.normalize("NFKC", x).partition(":")] if norm_name(who) == norm_name(s["author"]) and not re.search(soon, said)]):  # 「给大家添麻烦了//@甲团:莫莫将缺席12.31的演出」：前一次转发时说的也是自己的话
        text = "\n".join([*own[::-1], text])
    if not _DAY.search(unicodedata.normalize("NFKC", text)) and not re.search(r"本日|今[天日晚]|明[天日晚]", text):
        days = {m[0] for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"]))}
        left = {d for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"])) if (d := _date(m, s["at"])) and d >= s["at"].date()}  # 原帖里还写着「请在 12.30 18:00 前报名」：转发的时候已经过去了
        text = f"{days.pop()}\n{text}" if len(days) == 1 else f"{(d := left.pop()).month}.{d.day}\n{text}" if len(left) == 1 else text
    return {**p, "text": text, "at": s["at"], "url": s["url"]}


_SAYS = re.compile(rf"(?:课程|行程)安排\s*:\s*{_HEART}|" r"(?:出席|出勤|出演|参演|出行)(?:成员|人员|\s*[::])|全员|缺席|特典(?:时间|地点)|(?:演出|上台)时间|(?:服装|衣装|着装|妆造|服饰|穿搭)\s*[::]|出席", re.I)


_COMES = re.compile(r"(?:@[\w·\-]+)?\s*(?:将|会|都|也|一起|即将|确认|确定)*(?:(?:降临|参战|登场|出没)(?![的时过榜])|(?:在|来到?)(?:这里|现场)(?:出现|等|见)|确认\W*$)")  # 「甲、乙、丙降临确认~」：紧跟在名字后面


_BEGUN = re.compile(r"(?:特典会?|物[贩販])(?:已经?|正式|现在)*(?:开始(?!时间|于|\s*[:\d]|[^\n]{0,4}(?:预[约订售]|[售贩]卖|发售|上架|报名|抽))|中(?=\W|$))")


def echoed(p: dict, home: str, days: set[str], crew: list[dict] = ()) -> dict | None:
    """官号转发主办的海报，自己写了「出席成员…|特典时间…」，或者点了两位以上成员的名「甲、乙、丙降临确认」：当成她们自己的一条。没写日期的，就是被转的那场；days 是那条说的、她们又要去演的日子。"""
    s = p.get("said") or p.get("echo")
    if not s or p["uid"] == home or s["uid"] != home:
        return None
    text = _apart(unicodedata.normalize("NFKC", re.split(r"//\s*@", s["text"])[0]))
    if not _SAYS.search(text):
        for line in text.split("\n"):
            her = [m["n"] or m["r"] for m in crew if any(len(k := _key(x)) > 1 and _has(k, line) for x in (m["n"], m["r"]))]
            if len(her) > 1 and _COMES.match(re.split("|".join(re.escape(x) for m in crew for x in (m["n"], m["r"]) if len(_key(x)) > 1), line, flags=re.I)[-1]) and not re.search(r"生日|毕业|联动|嘉宾|助演|飞行|不|没|取消|请假|[?？]", line):
                text += "\n出席成员:" + "、".join(her)
                break
        else:
            return None
    if not any(_date(m, s["at"]) for m in _DAY.finditer(text)):
        if (at := s["at"].date().isoformat()) in days and _BEGUN.search(text):  # 「特典开始，平行特典时间:19:30~21:00」：正在办的就是今天这场
            days = {at}
        elif _BEGUN.search(text) and days and at < min(days):  # 还没到那天就说「特典开始」：说的是别的场
            return None
        if len(days) == 1:  # 「本周日…明日通知」：被转的只有一场，就是那天
            text = f"{int(min(days)[5:7])}月{int(min(days)[8:])}日\n{text}"
        elif not re.search(r"本日|今[天日晚]|明[天日晚]", text):
            return None
    return {"id": f"echo:{s['url']}", "uid": home, "author": s["author"], "text": text, "at": s["at"], "made": s["at"], "url": s["url"], "pics": [], "links": [], "long": False, "mentions": re.findall(r"@([\w·\-]+)", text)}


def first_words(p: dict) -> dict | None:
    """官号转发了自己的行程：底下那条原文。"""
    if not (s := p.get("said")) or norm_name(s["author"]) != norm_name(p["author"]):
        return None
    return {k: v for k, v in p.items() if k not in ("said", "via")}


_MEMBERS = re.compile(r"(?:成员|メンバー|\bmembers?)[^\n@]{0,6}(?:档案|名单|介绍|一览|阵容|指路|微博|账号|公开|披露|解禁|リスト|集结)|(?:正式|现役|团体|全体)成员|现体制|(?m:^\W*成员\W*$)", re.I)  # 成员表的标题
_ROLL = re.compile(r"成员\s*(?:微博|介绍|名单|一览|账号|阵容)|现(?:役|体制)|メンバー|\bmembers?\b", re.I)


_STAFF = re.compile(r"official|offical|公式|官方|剧场|摄影|摄像|抽奖|live\s*house|studio|工作室|事务所|会社|企划", re.I)


@in_time(list)
def roll(p: dict, crew: list[dict]) -> list[str]:
    """官号置顶的「成员微博」：一行一位，前面是应援色。现在在团的就是这几位，休养的、研修的不在里面。"""
    by, out, on = {_key(m["a"]): m["u"] for m in crew}, [], False
    for line in unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "").split("\n"):
        ats = re.findall(r"@([\w·\-]+)", line)
        if not ats:
            on = bool(_ROLL.search(line)) or on and not (line.strip() and out)
        elif on and re.search(_HEART, line):
            out += [by[k] for a in ats if (k := _key(a)) in by]
    return list(dict.fromkeys(out)) if len(set(out)) > 2 else []


_NOT_NOW = re.compile(r"毕业|畢業|卒业|卒業|退[团圈]|离队|往期|过去|曾经|前成员|感谢|鸣谢|制作|合作|事务所|运营|主催|招募|招新|嘉宾|出席|出勤|出演|参演|海报|摄影|视觉(?!\s*(?:公开|披露|解禁))|编舞|作[词曲]|演出情报|转发|抽奖")
_NOT_HERS = re.compile(r"[✈🛫🛩]|🎓\s*$|飞行|嘉宾|助演|客演|毕业|卒业|退团")
_LEFT_ROW = re.compile(r"^.{1,24}\((?:已|于)?[^)\n]{0,8}(?:毕业|畢業|卒业|退团)\)\s*$")
_MORE_ROW = re.compile(r"^\W*(?:固定|常驻|限定)?(?:(?:飞行|兼任|见习|研修|暂休)(?:成员|研究员|メンバー)|(?:练习|预备|研修|见习|实习|候补)生(?:成员|メンバー)?(?:\W{1,3}(?:练习|预备|研修|见习|实习|候补)生)*)\W*$")
_FLIES = re.compile(r"@[\w·\-]+[^\n@]{0,12}?\([^)\n]{0,8}?飞行(?!嘉宾)[^)\n]{0,8}\)")  # 「💜@某某 (常驻飞行)」：是这个团的飞行成员，也算在表上


_LIKE = {"青": "绿蓝水", "银": "白灰", "金": "黄橙"}  # 没有自己那颗心的颜色，名单上用哪几种心
_BEAT = {"绿": "💚", "蓝": "💙", "水": "🩵", "白": "🤍", "灰": "🩶", "黄": "💛", "橙": "🧡"}


def _unlogo(text: str) -> str:
    """「💖🤍🧠@甲 / 💖💜🔔@乙 / 💖💚🌱@丙」：每一行打头的都是同一颗心，那是团标，去掉再认。"""
    rows = re.findall(rf"^\s*({_HEART})\s*({_HEART})[^\w@\n]{{0,6}}@", text, re.M)
    return re.sub(rf"^(\s*){rows[0][0]}(?=\s*{_HEART}[^\w@\n]{{0,6}}@)", r"\1", text, flags=re.M) if len(rows) > 2 and len({x for x, _ in rows}) == 1 and len({x for _, x in rows}) > 2 else text


_TABLE = re.compile(r"\W*(?:团体|团队|全体|现役|正式|新体制|训练生|研修生)?(?:成员(?:名录|名单|介绍|一览|微博|账号|信息)?|members?)\W*", re.I)  # 「【团体成员】」：单独一行，下面一行一位


_IN_ORDER = re.compile(r"(?m)^([^\w\n@]{0,6})其([一壹二貳贰三參叁弎四肆五伍六陸陆七柒八捌九玖])[^\w\n@]{0,3}@([\w·\-]+)[^\w\n@]*$")
_ORDINAL = {x: i for i, l in enumerate(("一壹", "二貳贰", "三參叁弎", "四肆", "五伍", "六陸陆", "七柒", "八捌", "九玖")) for x in l}


def _by_turn(text: str, mine: set[str]) -> list[tuple[str, str, str]]:
    """「🩸其壹@甲 / 🫧其貳@乙_某团 / 📟其弎@丙_某团」：从一数起，一行一位，多半写着团名的，也是成员表。"""
    rows = [*_IN_ORDER.finditer(text)]
    if len(rows) < 3 or [_ORDINAL[m[2]] for m in rows] != [*range(len(rows))] or any(text[a.end():b.start()].strip() for a, b in zip(rows, rows[1:])) or 2 * sum(any(s in _key(m[3]) for s in mine) for m in rows) <= len(rows):
        return []
    return [(m[3], "", next((x for x in m[1] if unicodedata.category(x) == "So" and x not in _HEART), "")) for m in rows]


def enrolled(text: str, mine: set[str] = frozenset()) -> list[tuple[str, str, str]]:
    """官号置顶的成员表，一行一位：「💛@甲_某团」「红色担当🔮@乙」「丙(粉色):@丙_某团」，或者上一行写「丁|桃色担当」下一行是账号 → [(账号, 颜色, 小图标)]。
    颜色有三种以上，或者三位以上的账号里都写着团名（mine），才算一张表，不是随手点名；上面一行写着「成员名录」「成员」的，没有颜色也算。飞行成员写在表里、有自己颜色的也算；嘉宾、毕业了的不在里面。"""
    above = ""
    lines, best, run, pend, off, blank, head, show = _unlogo(unicodedata.normalize("NFKC", text).replace("\ufe0f", "")).split("\n"), [], [], "", False, 0, "", re.search(r"(?:演出|出演|表演|上台|特典|开场|开演|本番)(?:时间)?\W{0,3}\d{1,2}[:.]\d\d|\A(?:[^\n]*\n){0,2}[^\n]*(?:宿题|[抽开]奖|抽\S{0,3}[位名人])", unicodedata.normalize("NFKC", text))  # show：说的是某一场、宿题切、抽奖，「成员:」下面写的只是这回的几位
    for line in [*lines, "#", "#"]:
        line = re.sub(r"^\W*(?:no\.?\s*)?\d{1,2}\s*[|.、:]\s*(?=@)", "", line, flags=re.I)  # 「⟢ No.01|@甲_某团」
        line = re.sub(r"(@\S+\s*)[*(\[【]?\s*(?:兼任|所属)\s*:?\s*@[\w·\-]+\s*[)\]】]?", r"\1", line)  # 「@甲 *兼任@别的团」
        ats = re.findall(r"@([\w·\-]+)", line)
        if not ats and re.match(r"\W*(?:诞生日|生日|MBTI|身高)\s*:", line, re.I):
            continue
        if run and not ats and (_LEFT_ROW.search(line) or _MORE_ROW.match(line)):  # 夹在表中间的「002 某某(已毕业)」「飞行成员」，表还没完
            pend, blank = "", 0
            continue
        tint = re.search(r"\(([\u4e00-\u9fff]{1,6}色)\)\s*:?\s*@", line) or (m if (m := re.match(r"\W*(?:[【\[(『「](?=[^\s】\])』」]+[】\])』」])|(?=[^\s@]+色\s*@))([\u4e00-\u9fff]{1,6})(?=[】\])』」\s@])", line) or re.match(r"\W*([\u4e00-\u9fff]{1,2})(?=(?:[^\w\s@:,、/()]\u200d?){1,6}\s*@)", line)) and hue(m[1]) else None)  # 「黄👑🐰@甲_某团」
        role, hearts = _ROLE.search(line.translate(_FAN_TI)), {_heart(h) for h in re.findall(_HEART, line)}
        c = hue((role or tint)[1]) if role or tint else ""
        above = "" if not run and not pend else above
        beat = hearts.pop() if len(hearts) == 1 else ""
        c = c or beat
        heart = _BEAT.get(beat, "") if c in _LIKE and beat in _LIKE[c] else ""  # 「青色担当💙」：排名单的时候用的是那颗心
        if len(ats) > 1 and len(two := _TAG.findall(line)) == len(ats):  # 一行好几位，各带一颗心
            run, pend, blank = [*run, *((a, HEARTS[h], "") for h, a in two if not off)], "", 0
            continue
        if len(ats) == 1 and re.search(r"@\S+\s*(?:所属|旗下)", line):  # 「@某事务所 所属北京团体」
            continue
        listed = _TABLE.fullmatch(head) and not (blank and run) and not _NOT_NOW.search(line.partition("@")[0]) and not re.search(r"后期|修图|妆|经纪|工作|客服|周边", line.partition("@")[0])
        if len(ats) == 1 and not (blank and run and not c and not tint and not any(s in _key(ats[0]) for s in mine)):  # 空了一行才写的「📷@某某」是工作人员
            blank = 0
            sign = next((x for x in line.partition("@")[0] if unicodedata.category(x) == "So" and x not in _HEART and x not in "✨⭐🌟👩📖☁🎤💃✈🛫🛩"), "")
            if not sign and (m := re.search(r"@[\w·\-]+\s*(\S)\W*$", line)) and unicodedata.category(m[1]) == "So" and m[1] not in _HEART and m[1] not in "✨⭐🌟👩📖☁🎤💃✈🛫🛩🎂🍰🎉🆕🔥":  # 「💚银针@银针_某团 🌱」：小图标写在账号后面
                sign = m[1]
            sign = heart or sign or above
            above = ""
            if not off and (not _NOT_HERS.search(said := re.sub(r"@\S+", "", line)) or _FLIES.search(line) or re.match(r"\W*飞行成员\W*$", said) and c) and not _OFFICIAL.search(ats[0]) and not _STAFF.search(ats[0]) and (c or pend or sign or tint or not line.partition("@")[0].strip() or (len(line.partition("@")[0].strip()) < 3 or listed) and any(s in _key(ats[0]) for s in mine)):
                run.append((ats[0], c or pend, sign))
            pend = ""
            continue
        if c and not ats and len(line) < 40 and not _NOT_NOW.search(line):
            pend, blank, above = c, 0, next(iter(emblems(line)), "") or (m[1] if (m := re.match(r"\s*([^\w\s])[ \t]*[^\W\d]", line)) and unicodedata.category(m[1]) == "So" and m[1] not in _PLAIN_ICON + "⭐" and not re.match(_HEART, m[1]) else "")  # 「🧸 莫莫 Momo|桃色担当」，下一行是账号
            continue
        blank += 1
        if blank and not re.search(r"\w", line) and any(unicodedata.category(x) == "So" for x in line):
            blank -= 1  # 单独一行的小图标「🍋」，不算空行
        if re.search(r"\w", line) or blank > 1:  # 说别的了，这张表到这里为止
            ours = sum(any(s in _key(a) for s in mine) for a, *_ in run)
            if (len({x[1] for x in run} - {""}) > 2 or ours > 2 and ours >= .6 * len(run) and (4 * sum(not (x[1] or x[2]) for x in run) <= len(run) or not show and _TABLE.fullmatch(head))) and len(run) > max(2, len(best)):
                best = run
            run, pend, head = [], "", line if re.search(r"\w", line) else head
            off = bool(_NOT_NOW.search(line)) and len(re.sub(r"\W", "", line)) < 13 if re.search(r"\w", line) else off
    return list({x[0]: x for x in best}.values()) or _by_turn(unicodedata.normalize("NFKC", text).replace("\ufe0f", ""), mine)


def titles(text: str) -> dict[str, str]:
    """成员表里写在账号前面的中文名：{账号: 名字}。大半行都这样写、各不相同的才算；账号里自己有中文名的都对得上，才知道那一栏写的是名字，不是角色、分工。"""
    zh = r"[\u3040-\u30ff\u4e00-\u9fff]"
    lines = [l for l in _unlogo(unicodedata.normalize("NFKC", text).replace("\ufe0f", "")).split("\n") if len(re.findall(r"@[\w·\-]+", l)) == 1]
    out = {m[2]: m[1] for l in lines if (m := re.match(rf"[\W_]*({zh}{{2,5}})(?!\w)[^@]*@([\w·\-]+)", l)) and not re.search(r"[色担]$|成员|队长|[研练]习生|研修|飞行|支援|兼任|嘉宾|担当|暂休|毕业|主催|运营|官方|摄影|场地|主页|微博|店|群", m[1])}
    team = {x for x, k in Counter(x for a in out for x in {*re.split(r"[_\-]", a)}).items() if k > 1}  # 几个账号里都有的那一截是团名
    own = {a: x for a in out if re.search(zh, x := "".join(x for x in re.split(r"[_\-]", a) if x not in team))}
    if len(out) < 3 or len(out) <= .5 * len(lines) or len(set(out.values())) < len(out) or not own or any(out[a] not in x for a, x in own.items()):
        return {}
    return {norm_name(a): n for a, n in out.items()}


def unlisted(text: str, crew: list[dict]) -> list[tuple[str, str]]:
    """官号的成员表没写账号，只写「💗 莫莫Momo 🍉」，一行一位：大半都认得，剩下那位我们还没收进来 → [(猜她的账号「小丙Hei_甲团」, 颜色)]。"""
    text, rows, head = unicodedata.normalize("NFKC", text).replace("\ufe0f", ""), [], False
    tails = Counter(m[1] for x in crew if (m := re.search(r"[_\-]([^_\-]{2,})$", x["a"])))
    team = next((t for t, k in tails.most_common(1) if k > 2 and k > .6 * len(crew)), "")
    for line in text.split("\n") if team else ():
        if m := re.fullmatch(rf"\s*({_HEART})[^\w\n@]*([^\W\d_]{{2,16}}(?:[ \t·]+[A-Za-z]{{2,12}})?)[^\w\n@]*", line):
            rows.append((m[1], re.sub(r"\s", "", m[2]))) if head else None
        elif re.search(r"\w", line.replace("网页链接", "")):
            head = not rows and bool(re.search(r"资.{0,2}料|成员|メンバー|members?|现体制|档案|全体", line, re.I)) and not _NOT_NOW.search(line) or head and bool(rows)
            if rows and len(rows) < 4:
                rows, head = [], False
    known = [bool(_nick(n, crew) or _find(n, crew)) for _, n in rows]
    if len(rows) < 4 or sum(known) < max(3, .6 * len(rows)) or len({_heart(h) for h, _ in rows}) < 3 or re.search(r"出席|出勤|参演|(?:演出|特典)(?:时间)?\W{0,3}\d{1,2}:\d\d", text):
        return []
    return [(f"{n}_{team}", _heart(h) or "") for (h, n), ok in zip(rows, known) if not ok]


_NO_TABLE = re.compile(r"(?:从|自|由)?(?:(?:20)?(\d\d)[年.])?(1[0-2]|0?[1-9])月(?:(3[01]|[12]\d|0?[1-9])[日号])?(?:起|开始|以后|之后)[^。;\n]{0,24}?(?:不再?|暂停|停止)[ \t]*(?:开设|参与|参加|开放|设|进行)?[^。;\n]{0,4}特典")


def no_table(text: str, crew: list[dict], at: dt.datetime) -> dict[str, str]:
    """「某某决定将于1月23日毕业,且从27年1月开始仅参与预定演出不开设特典环节」：{谁: 从哪天起只上台、没有特典}。"""
    for part in re.split(r"[。;\n]", unicodedata.normalize("NFKC", text)):
        if (m := _NO_TABLE.search(part)) and len(who := [x["u"] for x in crew if len(_key(x["n"])) > 1 and _key(x["n"]) in _key(part)]) == 1:
            try:
                year = 2000 + int(m[1]) if m[1] else at.year + (int(m[2]) < at.month - 6)
                return {who[0]: dt.date(year, int(m[2]), int(m[3] or 1)).isoformat()}
            except ValueError:
                pass
    return {}


def still_named(text: str, today: str, at: dt.datetime) -> str:
    """成员表里写着名字、又没标「已毕业」的那些行。写了哪天才毕业、那天还没到的，也算还在。"""
    out, off = [], False
    for line in unicodedata.normalize("NFKC", text).split("\n"):
        ahead = any((d := _date(m, at)) and d.isoformat() >= today for m in _DAY.finditer(line))
        gone = re.search(r"毕业|畢業|卒业|卒業|退团|离队", line) and not ahead
        off = bool(gone) if "@" not in line and re.search(r"\w", line) else off and bool(line.strip())
        out += [] if gone or off else [line if ahead else re.sub(r"[\w·]{2,}(?<!最)终场(?=\W|$)", "", line)]  # 「成都…(💙某某终场)」：那天是她的最后一场
    return "\n".join(out)


_SIGNS = {"🍐": "梨 黎", "🫐": "蓝莓", "🍓": "草莓 莓", "🍑": "桃", "🍊": "橘 橙", "🍋": "柠", "🍇": "葡", "🍒": "樱桃", "🍎": "苹果", "🍵": "茶", "🐰": "兔", "🐇": "兔", "🐱": "猫", "🐈": "猫", "🦊": "狐", "🐻": "熊", "🐶": "狗 犬", "🐟": "鱼", "🦌": "鹿", "🐑": "羊", "🐺": "狼", "🐦": "鸟", "🌸": "樱", "🦈": "鲨 鯊", "❄": "雪", "🌙": "月", "🌧": "雨", "🔥": "火", "🧊": "冰", "🎐": "风", "🍠": "芋 薯", "🥬": "菜", "🍬": "糖", "🥟": "饺 餃", "🍄": "菇", "🌻": "葵", "🦋": "蝶", "🍁": "枫 楓", "🐳": "鲸 鯨", "🐸": "蛙"}

_KIN_SIGNS = {x: g.replace(x, "") for g in ("🐰🐇", "🐱🐈", "🐶🐕🐩", "🐟🐠", "🐑🐏", "🐯🐅", "🐮🐄", "🐷🐖", "🐭🐁🐀", "🐴🐎", "🐵🐒", "🐲🐉", "🐳🐋", "🌙🌛🌜", "⭐🌟", "🐤🐥🐣") for x in g}  # 成员表上是「🐇」，名单上写「🐰」：同一位


def _whose_sign(h: str, crew: list[dict]) -> list[str]:
    """名单上的小图标是谁的。自己登记的就是它；没人登记的，看有没有人用着同一种动物的另一个写法。"""
    if hit := [m["u"] for m in crew if h in (m.get("k") or "") or h == m.get("s") or any(x in m["n"] + m["r"] for x in _SIGNS.get(h, "").split())]:
        return hit
    return [m["u"] for m in crew if h in _KIN_SIGNS and (m.get("s") or "-") in _KIN_SIGNS[h]]


def _near(a: str, b: str) -> bool:
    """名单上排同一颗心的两种叫法：「青色」排 💚 或 💙，蓝和水常常混着用。"""
    return a == b or a in _LIKE.get(b, "") and a != "" or b in _LIKE.get(a, "") and b != "" or {a, b} == {"蓝", "水"}


def _heart(h: str) -> str | None:
    """名单上的心是什么颜色。💝 平常只是点缀，排在名单里就是另一位粉色。"""
    return HEARTS.get(h) or ("粉" if h in "💝💞💓💘" else None)


_AT = r"(?<!\d)([01]?\d|2[0-7]) ?: ?([0-5]\d)(?!\d)(?<!: \d\d(?=:\d))"  # 「甲团0 : 17:00-17:25」：0 是团名里的
_WHEN = re.compile(rf"{_AT}(?:\s*(?:[-~–—]+|[至到])\s*{_AT})?|(?<!\d)(?<!\d[.:/\-])([01]\d|2[0-4])([0-5]\d)\s*[-~–—]+\s*([01]\d|2[0-7])([0-5]\d)(?![\d:])")
_MEET = re.compile(r"祷告|平行(?=\s*:)|(?<!电切)(?<!线上)(?:平行特典?|[平终終前后後]特(?:典会?)?|(?:终演后)?特典会?)|(?<!周边)(?<!周边前)物[贩販]|见面会(?!日期|地点|服装)|📸|📷|(?<![\w])特(?=\s*:)|(?:FAN\s*MEETING|MEET\s*TIME)(?=\s*:)|(?:(?<![\u4e00-\u9fff])|(?<=成员))签售会?(?=\s*:)")  # 漫展上「签售:14:30~17:00📍二楼」就是她们的特典；「画师签售」「嘉宾签售」不是
_SHOW = re.compile(r"出演|本番|汇报(?=时间)|(?:演出|表演)(?!(?:结束)?之?后)|开演|闪耀|上台|登场|登台|舞台|STAGE\s*TIME(?=\s*:)|见面(?!会|时间)|音乐分享(?=时间)|庆典(?=时间)|日期|💃|LIVE(?=\W*(?:时间|time)?\W*$)|⏰|🕐|🕰|🪩|🎶|🎤|🎵|(?<![\u4e00-\u9fff])时间(?=\W*$)", re.I)
_ONTO = re.compile(r"(?:活动|排练|部活|观测|行动)(?:时间|时段)|[A-Z]{4,} ?TIME(?=\s*:)")  # 各团自己的叫法，一小时以内的才是上台；「活动时间:12:00-19:00」是整场
_TRADE = re.compile(r"券|(?<!次)元(?!旦)|¥|预约|预定|截止|排队|切|抽|价|贩售|[发开]售|领取|[上下]架")
_SPOT = re.compile(r"(?:[Mm]eet[ \t]*)?[里外]?[A-Za-z]\d{0,2}(?:-[A-Za-z]\d{0,2})?(?:区|桌|台|摊位?)?|[\u4e00-\u9fff]{2,10}\d{1,2}[Ff]|谷多星\S{0,8}|(?:[\u4e00-\u9fff]{2,6}[ \t]+)?[\u4e00-\u9fff]{2,5}[A-Z]\d{0,2}|\d{1,2}[Ff](?:[ \t]?(?![^\n]*[请看找来见])[\u4e00-\u9fff]{2,8})?|.*(?:走廊|门廊|舞房|场[内外]|[内外][场部]|馆|楼|层|厅|中庭|室|店|区|桌|附近|隔壁|门口|广场|舞台|对面|检票[处口]|过道|包[间厢]|卡座|俱乐部|\d房间?|[\u4e00-\u9fff]房间|(?:电梯|楼梯|入|出)口).*|[\w ]{2,16}(?:[Bb]ar|BAR|[Cc]afe|CAFE|酒吧|咖啡)|新歌\d{1,2}[Ff](?:[ ]?[A-Z]\d{0,2})?|.*[\w)](?:处|里面|旁边?|[内外左右]侧|外|[左右]手?边)|后台.*|[\u4e00-\u9fff]{0,6}[前后]场|[\w ]{0,16}(?:控台|舞台|大屏幕?|吧台|前台|楼梯|电梯)(?:正?前方?|面前|后方?|旁边?|下方?|[左右两]侧)|.*[\w)]靠?[里裡](?:面|边|侧)|[\u4e00-\u9fff]{0,6}麻[将將]桌|[\u4e00-\u9fff]{0,10}[零壹贰貳叁肆伍陆柒捌玖拾]{1,3}(?:星|号|座|间|房|院)?")
_WHERE = re.compile(r"^(?:\W*|\W*\S{0,12}?(?:今[日天晚]|本[日场次])\S{0,8}?)(?:特典会?|物[贩販]|[平终前后]特)\s*(?:地[点址]|位置|区域|场地|场所|摊位|展位)(?:\s*(?:在|是|为|位于)|\W+|(?=[\u4e00-\u9fffA-Z\d]{2}|[A-Z][A-Za-z]{2}|[A-Z]\W*$))\s*(.+)$")
_THERE = re.compile(r"(?:平行特典会?|特典会?|物贩|[平终前]特|见面(?=(?:区域|地点|位置)[^,，。\n特]{3,14}(?:[,，。!！~]|$)))的?(?:场地|地点|位置|区域)?(?:(?:正式|现在|已经?)*(?:开始|开启)[了啦咯]?)?[^\w,，。(]{0,4}\(?(?:位置|地点)?(?:已经?|还是|就|都)*(?:在|位于|设在|in(?![A-Za-z])|于(?!\s*\d{1,2}[:点时.]))\s*([^,，。!！;；~()\[\n]{1,34})")  # 当天的一句话：「特典会开始了💧在场外B区」「终特在场内喔」
_OPEN = re.compile(r"(?:特典会?|物贩|[平终前]特)[^\w,，。]{0,2}(?:正式|现在)?(?:开始|开启)[了啦咯]")
_KIND = re.compile(r"(?:^\W*|[/|]\s*)(?:📷|📸|特典会?|物[贩販])(?:时间|安排|信息|情报|类型|形式)?\W*[:|]\W*(?:仅|全员|自由)?((?:[平终終前后後](?:演后)?(?:特[典会]*)?\W*)+)(?:(?<=\()(?![^()\n]*(?:取消|暂停|没有))[^()\n\d]{1,16}\)\W*)?$")  # 「特典时间:平➕终(有需求DM官号)」
_SORTED = r"(?:[平终前后]特(?:典会?)?|平行(?:特(?:典会?)?|物贩)|终演后(?:特(?:典会?)?|物贩)?|前物贩)(?!券|切)"
_LABELED = re.compile(rf"^\W*(?:(?:📷|📸|特典会?|物贩)\s*(?:(?:开始|预计|大致|大概)?(?:时间|安排|信息|情报|类型|形式|详情))?\s*(?:[^\w\s]{{0,3}}[:|】\]」][^\w(]*|[为是])|[📷📸]\s*)(.*)$")
_AFTER = r"(?:本番(?=演出)|(?:演出|下台|表演|出演|本番)(?:结束)?之?后|场[内外]|仅|全员|自由|限定)*"
_KINDS = re.compile(rf"\W{{0,2}}{_AFTER}\W{{0,2}}({_SORTED}(?:\W{{0,3}}[加和与及]?\W{{0,3}}{_AFTER}{_SORTED})*)(?!\W*(?:取消|没有|暂停|不开))(.*)$")  # 「演出后终特」「平特加终特」「终特E」「前特,具体时间待定」
_DOTS = re.compile(r"(?<![\d.])([01]?\d|2[0-4])\.([0-5]\d)\s*[-~–—]+\s*([01]?\d|2[0-7])\.([0-5]\d)(?![\d.])")
_SORT = re.compile(r"[平终終前后後](?=特|行特)|终演后|平(?=行(?:物贩|\s*:))|前(?=物贩)")


def _sorts(s: str) -> str:
    """平特、终特还是前特；两样都写了的，说不准。"""
    kinds = {{"終": "终", "后": "终", "後": "终"}.get(k[0], k[0]) for k in _SORT.findall(s)}
    return kinds.pop() if len(kinds) == 1 else ""


_HERE_AT = re.compile(r"(?:位置|地点|场地|区域|信息)[ \t]*(?:就?在|位于|[为是:])+|(?:(?<![现正])在|位于|(?<!\w)来)(?![线哪此])")


def _hereabouts(text: str) -> str:
    """当天的短通知里说的特典在哪：「在门口b桌噢」「地点:某某馆4F会议室」「某某场外D桌」。说不准的是空的。"""
    text = re.sub(r"因[^\n,，。]{0,6}原因[,，]?[^\n,，。]{0,8}(?:不|停止|暂停)(?:售卖|贩售|出售)[^\n]*", "", text)  # 「因特殊原因,暂时不售卖5寸」：跟在哪没有关系
    if _wide(text) > 220 or not re.search(r"特典(?!券)|[平終终前后後]特|物[贩販]|见面", text) or re.search(r"嘉宾|飞行|助演|歌单|预售|门票|开票|下[架单]|转场|排练|演出时间|原因|不(?:参加|参与|进行|开)|取消|全文\W*$|(?:演出|活动|见面|出现)(?:地[点址]|场地)", text):
        return ""
    told = False
    for part in re.split(r"[,，。!！;；\n()（）]|[~～]", text):
        m = next(_HERE_AT.finditer(part), None)
        said = re.split(r"已经?|开始|正在|进行|举行|举办|见(?:面|我们|你)|(?<=[\u4e00-\u9fffA-Z])即|[喔哦噢啦哟呀噜咯]|等[你着待大]", part[m.end():] if m else part)[0]
        said = re.sub(r"(?<=\w)平行特典区域?$", "", said)
        if m or told or re.fullmatch(r"\W*[\w ]{0,14}?(?:[A-Za-z]\d{0,2}[桌区]|\d{1,2}号桌)\W*", said):
            if spot := _spot_of(said) or (_spot_of(x[0]) if (x := re.match(r"[\w ]{2,14}?(?:门口|门外|对面|旁边|[左右]手边|[A-Za-z]\d{0,2}[桌区])", said.strip())) else ""):
                return spot
        told = bool(m or told and not part.strip() or re.search(r"特典信息\W*$", part))
    return ""


_NOT_ON = re.compile(r"结束|取消|谢|辛苦|推迟|延|抽|售罄|[?？]")


def _wide(s: str) -> float:
    """有多宽：汉字算一个，字母、数字算半个。"""
    return sum(1 if c > "\u2e7f" else .5 for c in s)


def _spot_of(s: str) -> str:
    """「 (又又6号馆D)」「前特场外走廊I」里的地方；不像地方的是空的。"""
    s = re.sub(r"^(?:[^\n,，。:]*?(?:改|换|搬|挪|转移|转|移|调整|变更)[到至为在]|[^\n]*?(?:→|➡\ufe0f?|->))[ \t]*(?=\w{2})", "", s) if not re.search(r"\d:\d\d", s) else s  # 「特典改到场外B区」「从A区换到场外B区」「A区→B区」
    s = re.sub(r"^\s*[(\[【]\s*(?:平行特典?|[平終终前后後]特(?:典会?)?)\s*[)\]】]\s*(?=\w)", "", s)  # 「(平特)场外C」
    s = re.sub(r"^\s*([(\[【])\s*(?:仅|只有?)?(?:平行特典?|[平終终前后後]特(?:典会?)?)\s*[,，、/|]\s*(?=[^\s()\[\]【】,，]{1,12}[)\]】])", r"\1", s)  # 「(仅平特,B区)」
    s = re.sub(r"^\W*[^()\n]{2,24}\(([^()\n]{1,4}馆)\)\s*(?=[\u4e00-\u9fff]{2})", r"\1", s)  # 「某某House(二号馆)休闲厅」
    s = re.sub(r"^\W*[^()\n]{2,24}\([^()\n]{1,8}店\)\s*(?=\w{2})", "", s)  # 「某某现场 (太古仓店)二楼走廊」
    s = re.sub(r"(?<=[楼层馆厅区口桌号台内外])[ \t]*[~～]+[ \t]*(?![\d一二三四五六七八九十]|[A-Za-z]\d{0,2}(?:区|桌|$))[^\s~～\d]{2,}[^\n]*$", "", s)  # 「在某某四楼~甲团」：后面是落款
    s = re.sub(r"(?<=\w)\([^()\n]{1,16}\)[ \t]*(?=\d{1,2}号?桌)", "", s)  # 「地下一层B128号(某某棋牌)2号桌」
    s = re.sub(r"\([^()]*$", "", re.split(r"[)\]】,;，；。、|\[!！]|\s{2,}|\d{1,2}:\d\d|[喔哦啦哟呀噢](?=\W|$)|来?[和与跟](?:大家|你|我们|各位)|来[找玩看]|欢迎|[~～]\W*特典(?:会|时间)", re.sub(r"^[\s/,，(\[【:~–—\-]+", "", s))[0])
    s = re.sub(r"^(?:[仅只]有?|没有|无)[^\n]{1,30}?(?:参[加与]\s*|\s(?=特典区))(?:特典区域?\s*(?=\w{2}))?", "", s)  # 「仅莫莫 琉璃参加 特典区域剧场门口」
    s = re.sub(r"^(?:详情|信息|安排)?\W*演出(?:结束)?之?后\W*", "", s)  # 「特典详情:演出后6号馆19:30-20:50」
    s = re.sub(r"^[\u4e00-\u9fff]{2,10}[路街道]\d+号\s*(?=\w{2})", "", s)  # 「某某南路286号某某会馆4F会议室」
    s = re.sub(r"(?<=\w)[ \t]+(?:现在|已经?|正在|马上|即将|稍后|目前)[^\n]*$", "", s)  # 「在某某靠里面的位置 现在已经开始特典」
    s = re.sub(r"(?<=\w)[ \t]*(?:如[下上]?图|图中)(?:所示)?(?:的?(?:区域|位置|地方))?[^\w\n]*$|(?<=[\u4e00-\u9fff])的位置$", "", s)  # 「商场三楼如图所示区域」「靠里面的位置」
    s = re.sub(r"(?<=[\w)])(?:的)?(?:这里|这边|这儿|这块|那边)$", "", s.rstrip(" ~～"))  # 「在二楼捌星这里哦」「A区这边」
    s = re.sub(r"(?<=口)位置$|(?<=\w[馆店厅区楼])(?<!楼店)(?:里面?|内)$", "", s)  # 「入口位置」「在六号馆里」；「4楼店内」照写
    s = re.sub(r"^(?:特典会?)?(?:位置|地点)[ \t]*(?:[为是在]|就在|位于|:)[ \t]*(?=\S)", "", s)  # 「平特时间2000-2100,地点为二楼走廊」
    s = re.sub(r"^图[中里示]的?[ \t]*(?=[A-Za-z]\d{0,2}(?:区|桌|台)?(?:\W|$))", "", s)  # 「位置为图中的H」
    s = re.sub(r"^(?:位置|地点)[ \t]*(?=场[内外]|[A-Z]\d{0,2}(?:区|桌|台|$))", "", s)  # 「终特时间23:30-01:00 位置场外C」
    s = re.sub(r"(?<=[\w)])(?<![楼层馆])特典区域?\s*([A-Za-z]\d{0,2})$", lambda m: f"{' ' * (not '一' <= m.string[m.start() - 1] <= '鿿')}{m[1].upper()}区", s)  # 「某某星特典区域A」「某某comedy特典区H」
    s = re.sub(r"特典区域?\s*(?=[A-Za-z]\d{0,2}$)", "", s)  # 「特典区J」
    s = re.sub(r"^(?:区域?)?(?:今[日天晚]|本[日场])?(?:就?在|位于|设在|于)[ \t]*(?=\S)", "", s)  # 「特典区在某某B区」「特典地点:今日于D桌」
    s = re.sub(r"平行特典?|[平终終前后後]特(?:典会?)?|终演后|特典会?(?!区)", "", s)
    s = re.sub(r"区域[ \t]*([A-Za-z]\d{0,2})$", r"\1区", s)  # 「平特区域B」
    s = re.sub(r"区域?(\d)(?!\d|[楼层F区桌])", r"\1区", re.sub(r"区域(?=在|是|为|位于)", "", s)).replace("走廊区域", "走廊").replace("区域", "区").strip(" /+-:~–—")
    s = re.sub(r"[^\w)]+$", "", re.sub(r"^(?:全员)?(?:指示|指引|信息(?!\w)|详情(?!\w))?\W*(?:(?:场地|位置|地点)?(?:就?在|位于|设在|是))?\s*", "", s))  # 「位置在某某门口」
    s = re.sub(r"(?<![A-Za-z])[a-z](?=\d{0,2}(?:区|桌|台|馆|厅)?(?:$|\s))", lambda m: m[0].upper(), s)
    head, _, tail = s.partition(" ")
    if tail and _SPOT.fullmatch(head) and (_wide(s) > 20 or not _SPOT.fullmatch(tail)):  # 「场外C 打歌服1.0」
        s = re.sub(r"[^\w)]+$", "", head)
    return s if _wide(s) <= 20 and _SPOT.fullmatch(s) and s not in ("区", "特典区") and not re.search(r"成员|全员|结束|开始|待定|小时|注意|时间|[如见看下附]图|图\s?[一二三四\d]|所示|详?见\s*[Pp]\s*\d", s) and not _TRADE.search(s) else ""


_WHY = re.compile(r"(?:因为?|由于)[^,，。;；!！]{0,8}(?:行程|个人|身体|体[调調]|感冒|发烧|生病|过敏|受伤|不适|学业|课业|工作|私人|私事|家)[^,，。;；!！]{0,6}[,，]?|(?:临时|突然)有(?:点|急)?事[,，]?")


def _alone(s: str) -> bool:
    """「莫莫因行程原因特典时间为16:05-16:35」说的是她一个人；「由于行程原因,本场特典改为…」说的是整个团。"""
    if re.search(r"不参[与加](?:线下|本场|当日)?[平终前]?特", s := re.split(r"[。;；!！]", s)[-1]):
        return True
    if not (m := _WHY.search(s)):
        return False
    named = lambda x: bool(re.search(r"\w", x := re.sub(r"本[场次日周]的?|今[日天晚]的?|明[日天晚]的?|当[日天]的?|全员|全体|我们|大家|团体|演出|活动|场地|调整|时间|将[于在]?|改[为到]|提前|推迟|[平终前后]?特典?会?|物贩|[于在为到至:]|\d", "", x))) and len(x) < 24
    return named(re.split(r"[,，]", s[:m.start()])[-1]) or named(s[m.end():])


_TITLE = re.compile(r"\W*\S{0,4}?(?:时间|安排|信息)\W*")


_TWO_DAYS = re.compile(r"(?m)^(\W*(?:平行|终演后|[平终前]?特典?会?|特典会?|物贩|见面会?|演出|上台|出演|本番)(?:时间|时段)?\W{0,3})((?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?)\s*[/&、和]\s*((?:1[0-2]|0?[1-9])[./月](?:3[01]|[12]\d|0?[1-9])日?)(?!\d)[^\w\n]*?(?=(\d{1,2}:[0-5]\d[^\n]*)$)\4")  # 「特典时间:1.1/1.2~20:00-23:00」：两天都是


def _title(line: str) -> str | None:
    """单独一行的「特典时间：」「演出时间：」：下一行写的是哪一种。"""
    return None if not _TITLE.fullmatch(line) else "meet" if _MEET.search(line) else "show" if _SHOW.search(line) or _ONTO.search(line) else None


_LAP = re.compile(rf"^[^\w\n]*({_AT})\s*(?:[-~–—]+|至|到)\s*({_AT})\s*[|丨]\s*(.+)$")


def _laps(text: str) -> str:
    """生日特典一轮一行：「⏰16:40-17:20|莫莫 首轮特典会」下一行「门廊平特,全程限1券」：理成「📸16:40-17:20(平特)门廊」。「转场」以后的，在新地方。"""
    lines, hall = text.split("\n"), ""
    rows = [(i, m) for i, l in enumerate(lines) if (m := _LAP.match(l))]
    if not any(re.search(r"轮\s*特典", m[7]) for _, m in rows):
        return text
    for i, m in rows:
        note = next((l for l in lines[i + 1:i + 3] if l.strip()), "")
        note = "" if _LAP.match(note) else re.split(r"[,，。;；(]", note.strip())[0]
        if x := re.search(r"转场(?:[至到去]\s*)?([^\s,，。;；()|/]{2,12})$", m[7].strip()) or "转场" in m[7] and re.match(r"\W*(?:转场)?(?:[至到去]\s*)?([^\s/]{2,12})$", note):
            hall = x[1]
        sort = "终" if "终轮" in m[7] else _sorts(m[7]) or _sorts(note)
        lines[i] = f"📸{m[1]}-{m[4]}" + (f"({sort}特)" if sort else "") + (_spot_of(note) or hall) if re.search(r"轮\s*特典", m[7]) else ""  # 别的几行是拍五寸、转场，不是上台
    return "\n".join(lines)


def _which(mine: list, kind: str) -> list | None:
    """「特典地点:平特D区」写在两段时间后面：是平特那一段的，不是最后那一段的。没写哪一种的，算最后一段。"""
    return next((v for v in mine[::-1] if not kind or v[2] in ("", kind)), None)


_THEN = r"[\s,，、|/;；]*(\d{1,2}:[0-5]\d\s*[-~–—至到]+\s*\d{1,2}:[0-5]\d)\s*\(?(?:([平终后前])特(?!调|别)|特调)(?:会|典)?\)?"


_NEXT_DAY = re.compile(r"((?:1[2-9]|2\d)[:.]\d\d[ \t]*[-~–—至到]+[ \t]*)(?=\D|\d{1,4}[./月年]|0?\d点)(?:(?:20\d\d[ \t]*[./年])?[ \t]*(?:1[0-2]|0?[1-9])[ \t]*[./月][ \t]*(?:3[01]|[12]\d|0?[1-9])(?:[ \t]*[日号][ \t]*|[ \t]+))?(?:\(?(?:次日|翌日|隔日|隔天|第二天|跨年后|凌晨)\)?[ \t]*){0,2}(0?[0-6])(?:[:.](\d\d)|点(?:(半)|(?=\D|$)))(?!\d)")  # 「22:35-次日1:00」「22:35-1月1日凌晨1点」


_AT_DESK = re.compile(r"(?m)^(\W*)(?:([\u4e00-\u9fff]{2,6})[ \t]*:[ \t]*)?(场[外内]\S{0,3}?[A-Za-z]\d?区?)[ \t]*:?[ \t]*(\d{1,2}:\d\d)(?=(\s*[-~–—]+\s*(\d{1,2}):(\d\d))\W*$)")  # 「课后补习:场外走廊D 18:40~20:10」：标签是团自己取的名字，在桌边待一个多钟头的就是特典


# 「演出地址:」下面一天一行，后面另起一行「特典时间:平特+终特」没写是哪天：每天都是
_MEET_EACH = re.compile(r"(?m)^[^\n\d]*(?:地[点址]|场地)[^\n\d]*:[^\n\d]*\n((?:[^\w\n]*\d{1,2}[./月]\d{1,2}(?![\d.])[^\n:]*\n){2,4})(?:[^\w\n]*(?:\([^\n]*\))?[^\w\n]*\n){0,3}[^\w\n]*((?:特典会?|物贩)(?:时间|安排)?\W{0,2}:)[^\w\n]*([^\n\d][^\n]*)(?=\n(?!\W*\d{1,2}[./月]\d)|\Z)")


def _day_by_day(m: re.Match) -> str:
    """每天一行「日期 演出时间:… 特典时间:…」；几点上台在前面「演出时间:」底下按天写着的，一起带上。"""
    head, out = m.string[:m.start()], []
    head = head[head.rfind("演出时间"):] if "演出时间" in head else ""
    for d in re.findall(r"(?m)^[^\w\n]*(\d{1,2}[./月]\d{1,2})", m[1]):
        on = re.search(rf"(?m)^[^\w\n]*{re.escape(d)}[ \t日]+(\d{{1,2}}:\d\d[ \t]*[-~–—]+[ \t]*\d{{1,2}}:\d\d)[^\w\n]*$", head)
        out += [f"{d} 演出时间:{on[1]}", f"{m[2]}{m[3]}"] if on else [f"{d} {m[2]}{m[3]}"]
    return "\n".join(out)


_FROM_TILL = re.compile(r"(\d{1,2}:[0-5]\d)[ \t]*\(((?:特典会?|[平终終前]特|物[贩販])(?:开始)?)\)[^\w\n]{0,5}(\d{1,2}:[0-5]\d)[ \t]*\((?:特典会?|[平终終前]特|物[贩販])?(?:结束|結束|截止)\)")  # 「20:45(演出) / 22:00(特典) / 23:30(特典结束)」


def _two(name: str) -> list[str]:
    """名单上写的「绯绯Samiru」：中文名、罗马名分开写。"""
    x = called(name)
    return [*x] if x[1] and _key("".join(x)) == _key(name) else [name, ""]


def _group_only(text: str, crew: list[dict]) -> str:
    """「📸平特:20:00-20:50」下一行「💕Noa平特:19:20-20:50」：后一行说的是她一个人，不是整个团几点开始。"""
    text = _unnumbered(text)
    text = re.sub(r"[ \t]*\([^()\w\n@]{0,4}@[^\s@()]{2,24}[ \t]*的?特典[^()\n]*\d:\d\d[^()\n]*\)", "", unicodedata.normalize("NFKC", text))  # 「(⚠️@莫莫_甲团 特典至22:00)」
    if (m := re.search(r"(?m)^[^\n]{0,24}?成员[ \t]*@?(?P<n>[^\W\d_][\w·\-]{0,19}?)[ \t]*(?:本周|本次|今[日天晚]|当[日天]|将|会|应邀|受邀)+[^\w\n]*(?:前往|去)?飞行[ \t]*(?:于|到|至)?[ \t]*@?[^\W\d]", text)) and _find(m["n"], crew) and not re.search(r"(?:出席|参演|出演)(?:成员|人员)|全员", text):
        return ""  # 「甲团 成员莫莫本周受邀飞行 乙团」下面的时间：去的只有她，不是整个团
    if len(crew) > 1 and (m := re.match(r"\W*(?:今[日天晚]|本[场次])(?:的|成员)?[ \t]*@?(?P<n>[^\W\d_][\w·]{0,15}?)的?(?:平行|[平終终前后後]特)?特?(?:典会?)?(?:现在|已经?|正式)*开始[了啦咯喽]?[^\w\n]*\n", text)) and _find(m["n"], crew):
        return ""  # 「今日莫莫特典会开始啦~」下面的时间、地点：今天只有她一个人在
    hers = lambda m: "" if _find(re.sub(r"^\W*(?:注\W*)?(?:本场)?(?:演出|出席)?(?:成员)?", "", m["n"]), crew) else m[0]
    if len(re.findall(r"(?:特典|见面|物[贩販]|[平終终前后後]特)[^\n\d]{0,8}\d{1,2}:\d\d", unicodedata.normalize("NFKC", text))) > 1:
        text = re.sub(r"(?m)^[^\w\n]*(?P<n>[^\W\d_][\w·]{0,11}?)的?见面会(?:时间)?\W{0,3}\d{1,2}:\d\d[^\n]*$", hers, unicodedata.normalize("NFKC", text))  # 「见面会时间:12:00-14:00」下面「💛莫莫见面会时间:15:30-17:30」
        text = re.sub(r"(?m)^[^\w\n]*(?:生日|生诞)?前特(?:典会?)?(?:时间)?\W{0,3}\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[ \t]*\([仅只]?(?P<n>[^\W\d_][\w·]{0,11}?)\)[^\w\n]*$", hers, text)  # 「生日前特:13:30~14:30(莫莫)」
    text = re.sub(r"\((?P<n>[^\W\d_][\w·]{0,11}?)的?特典(?:会|时间)*\W{0,2}[为是]?[^()\n]*\d:\d\d[^()\n]*\)", hers, unicodedata.normalize("NFKC", text))  # 「18:40-20:10+终特(莫莫特典时间为前特16:30-17:30+平特18:40-19:30)」
    text = re.sub(r"[ \t]*[,，、;；+][ \t]*\d{1,2}:\d\d[ \t]*[-~–—][ \t]*\d{1,2}:\d\d[ \t]*\((?P<n>[^\W\d_][\w·]{0,11}?)的?[前平終终后後]特\)", hers, text)  # 「16:30-18:00,14:00-15:00(莫莫前特)」
    text = re.sub(r"(?m)(?<![^\n:,，。;；!！❗ \t\ufe0f])(?P<n>[^\n:,，。;；()]{1,16}?)[仅只](?:参[与加]|出席)[前平終终后後]特[ \t]*\([^()\n]*\d:\d\d[^()\n]*\)", hers, text)  # 「演出成员莫莫仅参与前特(14:00-15:00)」
    text = re.sub(r"(?m)^(?P<n>[^\n,，。;；!！]{2,40}?)[ \t]*(?:今[日天晚])?不参[与加]的?[平終终前后後]特(?:典会?)?(?:[ \t]*[,，][ \t]*[仅只](?:参[与加]|有)?[平終终前后後]特(?:典会?)?)?[^\w\n]*$", lambda m: "" if missing(m["n"] + "缺席", crew) else m[0], text)  # 「因个人行程原因@莫莫 不参与平特,仅终特」：说的是她一个人
    text = re.sub(r"(?P<n>(?:成员)?[^\n:,，。;；!！()\]】]{1,16}?)的?特典(?:会|时间)*[ \t]*[为是:][^\n,，。;；]*\d[ \t]*[,，;；。][ \t]*(?=其[他余](?:的?成员)?的?(?:特典)?(?:会|时间)*(?:不变|照[常旧]|正常|按))", hers, text)  # 「成员莫莫特典时间为19:10-19:30,其他成员特典时间不变」
    text = re.sub(r"(?m)^\W*(?:成员)?(?P<n>[^\W\d_][\w·]{0,11}?)的?(?:特典会?|物贩)[^\s,，。!！:]{0,8}?(?:转场|转移|挪|搬|移)(?:至|到)[^\n]*$", hers, text)  # 「莫莫特典会将于现在转场至某处」：只有她换了地方
    text = re.sub(r"[ \t]*\([ \t]*(?P<n>[^\W\d_][\w·]{0,11}?)[是为][平終终前后後]特(?:典会?)?[ \t]*[,，][ \t]*时间[^()\n]*\d:\d\d[^()\n]*\)", hers, text)  # 「特典:19:00(莫莫为平特,时间为14:00~16:00)」
    text = re.sub(_HER_QUEUE, hers, text)  # 「成员莫莫因为行程原因17:00截止队列」：别人还排着
    text = re.sub(rf"(?m)^[^\w\n]*成员(?P<n>[^\s,，。:]{{1,8}}?)(?:{_HEART}\ufe0f?)?因[^\n,，]{{0,10}}[,，]特典时间为[^\n]*$", hers, text)  # 「*成员莫莫💛因行程安排,特典时间为15:00-16:00」
    text = re.sub(rf"(?m)^[^\w\n]*(?:今[日天][ \t]*)?(?:成员)?[ \t]*@?(?P<n>[^\s,，。:@]{{1,16}}?)(?:{_HEART}\ufe0f?)?[ \t]*(?:因为?|由于)[^\n,，:]{{1,20}}[,，][ \t]*(?:其|她的?)(?:个人)?特典(?:会|开始)*时间[^\n]*\d{{1,2}}:\d\d[^\n]*$", hers, text)  # 「成员莫莫因突发过敏,其特典时间将在18:20开始」
    text = re.sub(r"(?m)^[^\w\n]*[^\n:,，。]{1,16}?(?:由于|因)[^\n:,，。]{0,12}只特典(?:至|到)\d{1,2}:\d\d[^\w\n]*$", "", text)  # 「莫莫和琉璃由于需要赶车只特典至19:00」
    text = re.sub(r"(?m)^[^\n]*[,，](?:今[日天]|本[场次])?(?P<n>[^\W\d_]{1,8}?)的?特典会?[^\n。:]{0,10}[,，]?至\d{1,2}:\d\d(?:提前)?结束[^\n]*$", hers, text)  # 「因…原因,今日莫莫特典会将尽早开始,至12:50结束」
    text = re.sub(r"(?m)^[^\w\n]*(?:成员)?@?(?P<n>[^\W\d_][\w·\-]{0,23}?)[ \t]*因[^\n,，。:]{0,12}(?:原因|安排|冲突)[,，]?[ \t]*[仅只](?:参[与加]|出席)(?:演出|开场|开演|上台)之?前的?特典会?[,，:]?[ \t]*\d{1,2}:\d\d[^\n]*$", hers, text)  # 「*成员@莫莫_甲团 因个人行程原因仅参加演出前特典,12:00-12:35」
    text = re.sub(r"(?m)^[^\w\n]*@?(?P<n>[^\W\d_][\w·]{0,11}?)(?:由于|因)[^\n,，:]{1,12}[,，][ \t]*(?:将|会)?(?:开放|开启|开设|提供)?(?:单人|个人)?(?:队列|摊位)?前特[ \t]*\d{1,2}:\d\d[^\n]*$", hers, text)  # 「莫莫由于赶车,开放单人队列前特14:00-16:30,后特仅参与团切环节。」
    text = re.sub(r"(?m)^[^\w\n]*(?:成员)?@?(?P<n>[^\W\d_][\w·、和&]{0,23}?)(?:今[日天晚]|本[场次])?的?[ \t]*[仅只]?特典(?:会|时间)?[仅只]?(?:至|到)\d{1,2}:\d\d(?:为止|结束|止)?[^\w\n]*$", lambda m: "" if all(_find(x, crew) for x in re.split(r"[、和&]", m["n"])) else m[0], text)  # 「莫莫特典到17:45」
    text = _HEARTS_APART.sub(lambda m: m[1] + m[3], text)  # 「前特💙💚💜20:30-21:30 🤍20:30-21:00」：后一段只有一位
    if re.search(r"(?m)^[^\w\n]*[平終终后後]特", text):
        text = re.sub(r"(?m)^[^\w\n]*[前平終终后後]特(?:典会?)?[ \t]*\([仅只]限?(?P<n>[^\W\d_][\w·]{0,11}?)\)[ \t]*:[^\n]*(?:\n|$)", hers, text)  # 「前特(仅莫莫):13:30-15:30」「后特(全员):18:30-待定」
    text = re.sub(r"(?m)^(?P<head>[^\w\n]*特典(?:会|时间)?[^\w\n]*)(?P<n>[^\W\d_][\w·]{0,9}?)前特(?:典会?)?[ \t]*:?[ \t]*\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\n\d]*\n[ \t]*(?=(?:全[员體体]的?)?[平終终后後]特)", lambda m: m["head"] if _find(m["n"], crew) else m[0], text)  # 「【特典时间】莫莫前特17:40—19:40 F区」下一行「全员后特20:20—22:00」：前特是她一个人的
    rows = [(m, _find(m[1], crew) if m[1] else None) for m in re.finditer(r"(?m)^[^\w\n]*([^\W\d_][\w·]{0,11}?)?的?[ \t]*(?:特典(?:会|时间)?[ \t]*:[ \t]*(?=平行|[平終终前后後]特))?(?:平行特典|[平終终前后後]特|特典会?)(?:时间)?\W{0,3}\d{1,2}[:.]\d\d[^\n]*$", unicodedata.normalize("NFKC", text))]
    return text if not any(x for _, x in rows) or all(x for _, x in rows) else "\n".join(l for l in unicodedata.normalize("NFKC", text).split("\n") if l not in {m[0] for m, x in rows if x})


_BARE_STAGE = re.compile(rf"(?m)^([^\w\n]*[^\w\s][^\w\n]*(?:20\d\d[年.])?{_MD}日?[ \t]*(?:\([^()\n]{{1,4}}\)|周[一二三四五六日天]晚?)?)[ \t]+(\d{{1,2}}:\d\d)[ \t]*[-~–—][ \t]*(\d{{1,2}}:\d\d)[ \t]*$")


_ON_SALE = re.compile(r"(?:开售|发售|开票|[上下]架|售卖|截止)(?:时间|日期)?\W*$")


_ONLY_DAY = re.compile(rf"日?\W*(?:(?:周|星期)[一二三四五六日天]|(?i:mon|tue|wed|thu|fri|sat|sun)[a-z]*)?\W*(?:{'|'.join(CITIES)})?\W*")  # 一行里除了日子，只写了星期几、在哪座城市


def _mins(clock: str) -> int:
    return int((x := clock.replace(".", ":").split(":"))[0]) * 60 + int(x[1])


_HERE_TILL = re.compile(r"\W*\S{0,12}?(?:今[天日晚]|我们)(?:我们)?[ \t]*(?:就|都|还)?在[ \t]*(?P<a>这里|这儿|此处|[^\s,，。!！:\d]{0,8}?(?:区|桌|台|摊位?|房|[楼层]))(?P<b>[^\d\n]{0,16}\n?[^\w\n]*)(?P<c>(?:[01]?\d|2[0-4]):?[0-5]\d)[ \t]*[-~—–]+[ \t]*(?P<d>(?:[01]?\d|2[0-4]):?[0-5]\d)(?![\d:])[^\n]{0,24}\W*")  # 「今天在某某C区🌿1215-1415(1345截列)」
_WE_ARE = re.compile(r"\W*\S{0,12}?(?:今[天日晚]|我们|转场)(?:我们)?[ \t]*(?:就|都|还)?在[ \t]*([^\s,，。]{0,8}?(?<![A-Za-z])[A-Za-z]\d{0,2}(?:区|桌|台|摊位?|房))[ \t]*[哦喔哟啦噢呀]?\W*(?:\n[ \t]*\S{2,20}\s*)?")  # 「拾某某今天在场外走廊G摊位哦」「我们在c区」

_MOVED = re.compile(r"\W*(?:[^\s,，。!！]{2,24}[ \t]+)?[^\s,，。!！]{0,14}?(?:转场(?:至|到|去)?|(?:转移|挪|搬|(?:特典会?|物贩|见面会?)移)(?:至|到))[ \t]*([^\s,，。!！~()]{2,24}?)[哦喔哟啦噢呀咯了]*(?:\([^()\n]*\))?\W*(?:\n[ \t]*\S{2,20}\s*)?")  # 「某某转场至剧场右手边红墙处」「今天特典移到里面小房间咯~」

def _this_day(text: str, at: dt.datetime) -> bool:
    """没写日子，或者写的只有今天：「【12.27】平特开始啦」、末尾一句「2026年的最后一天」。日子前后都有钟点的是一天一段的行程。"""
    days = [(m, _date(m, at)) for m in _DAY.finditer(text)]
    if not any(x for _, x in days):
        return not re.search(r"公开排练地[点址]", text) or bool(re.search(r"今[日天晚]|本日", text))  # 「公开排练地点:某某」哪天都没写：多半提前一两天发的
    clocks = lambda s: re.search(r"\d{1,2}[:：]?\d\d\s*[-~–—:]|\d:\d\d", s)
    return all(x in (None, at.date()) for _, x in days) and not (clocks(text[:days[0][0].start()]) and clocks(text[days[-1][0].end():]))


def _gone_by(text: str, now: int) -> bool:
    """哪天都没写、说的又是还没到的一场（「下一站」「具体时间暂定」），可写的钟点今天都已经过了：不是今天。"""
    if _DAY.search(text) or re.search(r"今[日天晚]|本日|现在|正在|已经?开始|开始[了啦咯]", text):
        return False
    clocks = [int(h) * 60 + int(m) for h, m in re.findall(r"(?<!\d)(?<!\d:)(\d{1,2}):([0-5]\d)", text)]
    if re.search(r"下单备注|电切[ \t]*:[ \t]*网页链接", text) and clocks and 540 <= min(clocks) and max(clocks) < now - 180:
        return True  # 晚上十点发的预告，写着下单约电切，台上的钟点却是下午：说的是后面哪一天
    if re.search(r"当日舞台", text):  # 「🎤当日舞台|12:00-12:30」，晚上九点发的
        return bool(clocks) and 660 <= min(clocks) and max(clocks) < now - 90
    return bool(re.search(r"下一站|暂定|待通知|另行通知|即将到来|预定", text)) and len(clocks) > 2 and 360 < min(clocks) < now - 15


_CARD_ROW = re.compile(r"(?m)^([^\w\n]*)(\d{1,2}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:[0-5]\d)[ \t|]+(?:\d{1,2}[ \t.、]*)?([^\W\d][^\n:()]{1,30}?)(?:[ \t]*(?:Part|PART|part|STAGE|Stage|演出))?[^\w\n]*(?:\([^()\n]*\))?[^\w\n]*$")


def _ours_too(name: str, mine: set[str]) -> bool:
    """「甲团乙丙Φ-Order」开头就是自己的团名「甲团乙丙」，后面多写了外文：也是自己。"""
    k = _key(name)
    return k in mine or any(len(n) > 3 and not n.isascii() and k.startswith(n) and re.fullmatch(r"[^\u4e00-\u9fff]+", k[len(n):]) for n in mine)


def _own_row(text: str, names: list[str]) -> str:
    """时间表里自己那一行：「20:00-20:30 甲团Alpha」「20:55-21:20 ⑥甲团」「12:00-12:25 甲团 Part」→ 演出时间。三行以上、自己只占一行的才算。"""
    named = re.compile(r"(?m)^([^\w\n]*)([^\W\d][^\n|:]{1,30}?)[ \t]*\|[ \t]*(\d{1,2}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:[0-5]\d)[^\w\n]*$")
    if len(named.findall(text)) > 2:  # 「甲团|14:00-14:20」
        text = named.sub(r"\1\3-\4 \2", text)
    mine = {_key(x) for n in names if n for x in (n, re.sub(r"[ _\-]*(?:Official|offical|official|OFFICIAL|官方|偶像团体)$", "", n))} - {""}
    for m in reversed([*re.finditer(r"(?m)^[^\w\n]*(?:演出|上台|出演|表演)(?:时间|安排|顺序)[ \t]*:[^\w\n]*\n((?:(?![^\n:]*(?:时间|特典|物[贩販]|电切))[^\w\n]*[^\W\d][^\n:@]{0,24}?[ \t]*:?[ \t]*\d{1,2}:[0-5]\d[ \t]*[-~–—]+[ \t]*\d{1,2}:[0-5]\d[^\w\n]*(?:\n|$)){2,})", text)]):  # 「演出时间:」下面「乙团:16:00-16:20」「甲.团 : 17:20-17:40」
        got = [x for x in re.finditer(r"(?m)^[^\w\n]*([^\W\d][^\n:@]{0,24}?)[ \t]*:?[ \t]*(\d{1,2}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:[0-5]\d)", m[1]) if _ours_too(x[1], mine)]
        if len(got) == 1 and 5 <= (_mins(got[0][3]) - _mins(got[0][2])) % 1440 <= 60:
            return f"{text[:m.start()]}演出时间:{got[0][2]}-{got[0][3]}\n{text[m.end():]}"
    rows = [*_CARD_ROW.finditer(text)]
    ours = [m for m in rows if _key(m[4]) in mine]
    if len(rows) < 3 or len(ours) != 1 or not 5 <= (_mins(ours[0][3]) - _mins(ours[0][2])) % 1440 <= 60:
        return text
    m = ours[0]
    text = f"{text[:m.start()]}{m[1]}演出时间:{m[2]}-{m[3]}{text[m.end():]}"
    return re.sub(r"(?mi)^[^\w\n]*(?:OPEN|START|开场|开演|入场)[ \t:]*\d{1,2}:\d\d(?:[ \t]*/[ \t]*(?:START|开演)[ \t:]*\d{1,2}:\d\d)?[^\w\n]*$", "", text)  # 整场的开场、开演，不是她们几点上台


_NOW_AT = re.compile(r"(?:^|[\s,，。!！~～]|(?<=[A-Za-z])|现在|延[长長])(?P<k>平行特典|[平終终前]特|特典)(?:典?[会會])?(?:的?(?:位置|地[点點]))?(?:就|都|还)?(?:在|位于)(?P<p>[^\s,，。!！~～:：?？]{3,20}?)(?:[進进]行|等(?:你|您|大家)[^\s,，。!！]*)?[哦喔噢呀啦]?(?=[\s,，。!！~～]|$)")


_RIGHT_HERE = re.compile(r"[^\n,，。:()]{0,20}?(?P<k>平行特典|[平終终前]特|特典)(?:典?[会會])?(?:的?(?:位置|[场場]地|地[点點]|区域))?(?:就|都|还)?在[这這](?:里|裡|儿|边)?[^\w()]{0,8}\((?P<p>[^()\n]{3,20})\)\W*")  # 「甲团今日特典场地在这~」「(演出场地上二楼直走直达)」


def _on_the_spot(text: str) -> str:
    """现场随手发的一句，没写今天：「平特在演出场地出来楼梯下方,稍等一下就开!」「终特在某某城12楼电梯下摊位哦,约00.55开始」。改成照常写的样子；不是这种的是空的。"""
    bare = re.sub(r"#[^#\n]+#|网页链接|\S+的微博视频", "", unicodedata.normalize("NFKC", text))
    bare = re.sub(r"(?<!\d)(\d{1,2})\.([0-5]\d)(?=[ \t]*(?:左右)?开始)", r"\1:\2", bare).strip()
    if (m := _RIGHT_HERE.fullmatch(bare)) and (spot := _spot_of(m["p"].translate(_SIMPLE))):
        return f"现在{m['k'].replace('終', '终')}在{spot}"
    if len(bare) > 80 or _DAY.search(bare) or not (m := _NOW_AT.search(bare)) or re.search(r"[今明后昨][天日晚]|本[日场]|周|抽|售|券|缺席|不参|原因|预[约计]|下[次场]|报名|结束|截|\d{4}|[一二两三四五六七八九十\d]点", bare) or len(re.findall(r"\d:\d\d", bare)) > 1 or not re.search(r"现在|稍等|马上|[正进]在|开始|[進进]行|已经?开|[哦喔噢呀啦](?:\W|$)", bare):
        return ""
    spot = _spot_of(m["p"].translate(_SIMPLE).replace("麥當勞", "麦当劳"))
    clock = re.search(r"(?<!\d)(?<!\d:)(\d{1,2}:[0-5]\d)(?=[ \t]*(?:左右)?开始)", bare)
    if not clock and re.search(r"\d:\d\d", bare):
        return ""
    return spot and (f"今日{m['k'].replace('終', '终')}时间:{clock[1]}开始\n特典地点:{spot}" if clock else f"现在{m['k'].replace('終', '终')}在{spot}")


@in_time(dict)
def stands(text: str, at: dt.datetime, names: list[str] = (), ends: dict[str, dict] | None = None) -> dict[str, list]:
    """官号的演出情报里，自己哪天几点到几点特典：[开始, 结束, 平/终/前, 在哪, 几点上台]，没写的留空；只写了「终特」的，开始也是空的。names 是这个团的名字。ends：给一个空的，记下哪天几点上台的、几点下台。"""
    text = _unnumbered(text)
    if len(text) < 48 and (m := _WE_ARE.fullmatch(unicodedata.normalize("NFKC", text))):
        text = f"特典会在{m[1]}"
    elif len(text) < 80 and (m := _MOVED.fullmatch(unicodedata.normalize("NFKC", text))) and _spot_of(m[1]):
        text = f"特典会在{m[1]}"
    elif len(text) < 80 and (m := _HERE_TILL.fullmatch(unicodedata.normalize("NFKC", text))) and not re.search(r"演出|出演|上台|登台|直播|排练|营业|[开閉闭]场", text):
        text = "特典时间:" + "-".join(x if ":" in x else f"{x[:-2]}:{x[-2:]}" for x in (m["c"], m["d"])) + (f"\n特典地点:{m['a']}" if not re.match("这|此", m["a"]) else "")
    elif len(text) < 160 and (now := _on_the_spot(text)):
        text = now
    text = re.sub(r"(?m)^([^\w\n]*)([\w·\-]{2,24}?)?出场时间(?=[ \t]*[::])", lambda m: f"{m[1]}演出时间" if not m[2] or names and _key(m[2]) in sides(*names) else m[0], text)  # 「甲团Alpha出场时间:16:40-17:00」
    out: dict[str, list] = {}
    day = on = off = said = None  # off：几点下台；said：上一行只写了「特典时间：」，时间在这一行
    ahead, place = False, ""  # ahead：先写特典、后写上台的写法；place：先写了特典地点
    keep = None  # 上一行「终特 1.1 20:00-22:00」，这一行只写「1.2 19:40-22:00」：说的是同一件事
    if (w := {x for x in re.findall(r"(?m)^\W*本?(?:周|星期)([一二三四五六日天])[ \t]*(?=(?:特典会?|[平終终前后後]特)(?:时间|位置|地点)\W{0,2}(?:\d|$))", text)}) and len(w) == 1 and not _DAY.search(text):  # 「周日特典时间:」「周日特典位置:」：接下来的那个周日
        that = at.date() + dt.timedelta(days=("一二三四五六日".index(w.pop().replace("天", "日")) - at.weekday()) % 7)
        text = f"{that.month}.{that.day}\n" + re.sub(r"(?m)^\W*本?(?:周|星期)[一二三四五六日天][ \t]*(?=(?:特典|[平終终前后後]特))", "", text)
    if (at.month, at.day) in ((12, 31), (1, 1)) and not _DAY.search(text):
        text = re.sub(r"跨年夜(?:晚上?)?的?(?=[平前终后]?特)", "今晚" if at.month == 12 else "现在", text)  # 「跨年夜特典在聚八场门口a桌」
    if at.hour <= 5 and not _DAY.search(text) and re.search(r"现在|已经?开始|开始[啦了咯]|正在|进行中", text) or at.hour <= 5 and not _DAY.search(text) and re.search(r"今[日天晚]", text) and (t := [int(x) for x in re.findall(r"(?<!\d)(?<!\d:)(\d{1,2}):[0-5]\d", text)]) and all(x < 5 or x > 21 for x in t):  # 过了零点说「特典在二楼,现在已经开始了」：还是前一晚那一场
        at = dt.datetime.combine(at.date() - dt.timedelta(days=1), dt.time(23, 59))
    text = _NEXT_DAY.sub(lambda m: f"{m[1]}{m[2]}:{m[3] or ('30' if m[4] else '00')}", _laps(_till(_even(close_up(text), at).replace("\ufe0f", ""))))  # 「22:35-次日1:00」
    if len(only := {x for m in _DAY.finditer(text) if (x := _date(m, at)) and x >= at.date()}) == 1:  # 「物贩:当日(17:30-18:30)」：全文只说了一天，就是那天
        text = re.sub(r"当[日天](?=\W{0,3}\d{1,2}:\d\d)", f"{min(only).month}.{min(only).day} ", text)
    text = re.sub(r"(?m)^([^\n:]{0,12}(?:特典会?|[平終终前]特|物[贩販])[^\n:]{0,2}(?:位置|地[点址])[ \t]*:?[ \t]*)[^()\n:]{2,24}\((?:([^()\n]{1,4}馆)|[^()\n]{1,8}店)\)[ \t]*(?=[\u4e00-\u9fff]{2})", lambda m: m[1] + (m[2] or ""), text)  # 「特典位置:某某House(二号馆)休闲厅」「某某Live(太古仓店)二楼走廊」
    text = _own_row(text, names)
    text = re.sub(rf"(?m)(?:{'|'.join(re.escape(unicodedata.normalize('NFKC', n)) for n in names)})(?:的微博视频)?[ \t]*$", "", text) if any(names) else text  # 写在最后面的自己的名字
    if short := "|".join(sorted({re.escape(w) for n in names for w in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{4,}", unicodedata.normalize("NFKC", n))}, key=len, reverse=True)):  # 「采梦特典位置:特典A桌」：前面是自己的名字
        text = re.sub(rf"(?mi)(?<=[\u4e00-\u9fff])[ \t]*(?:{short})(?:[ _·×X\-]*(?:{short}))*[ \t]*$", "", text)  # 「特典位置在舞台正下方甲团_Alpha」：最后面是落款
        text = re.sub(rf"(?mi)^([^\w\n]*)(?:{short})(?:[ _·×X\-]*(?:{short}))*[ \t]*:?[ \t]*(\d{{1,2}}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{{1,2}}:[0-5]\d)(?=[^\w\n]*$)", lambda m: f"{m[1]}演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0], text)  # 「甲团 21:00-21:15」单独一行：几点上台
        text = re.sub(rf"(?mi)^([^\w\n]*)(\d{{1,2}}:[0-5]\d)[ \t]*[-~–—]+[ \t]*(\d{{1,2}}:[0-5]\d)[ \t|]+(?:{short})(?:[ _·×X\-]*(?:{short}))*(?=[^\w\n]*$)", lambda m: f"{m[1]}演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0], text)  # 时间表里的「14:00-14:20 甲团」
        text = re.sub(rf"(?mi)^(\W*)(?:{short})[ \t]*(?=(?:特典|[平終终前]特|物[贩販])\S{{0,2}}(?:地[点址]|位置|区域|场地|时间))", r"\1", text)
    text = re.sub(r"(?m)^([^\w\n]*)场外特典(?:活动|会)?\W*\n\W*(?=(?:20\d\d\s*[年./-]\s*)?\d{1,2}\s*[月./]\s*\d{1,2}\s*日?\s*\d{1,2}:\d\d)([^\n]*)", r"\1特典时间:\2(场外)", text)  # 「场外特典活动」下一行「12 月 31 日 21:30—22:00」
    text = re.sub(r"(?m)^([^\n]*特典[^\n]*?)(?:[(（][^()（）\n,，;；\d]*|(?<=[\s:,，;；])[^()（）\s,，;；\d]*)不(?:参加|参与)[^()（）\n,，;；]{0,9}[平終终前后後]特[^()（）\n,，;；]*[)）]?", r"\1", text)  # 「特典时间:(由于转场行程暂不参加21:00前特)」
    text = re.sub(r"[(（][^()（）\n\d]{0,8}不(?:含|包括|包含)[^()（）\n\d]*特[^()（）\n\d]*[)）]", " ", text)  # 「並行物販 21:40-22:25(注:不含终演后特典)」
    text = re.sub(rf"[(（]\s*(?:{_HEART}|[^\W\d][\w·]{{0,11}}?)[ \t]*[仅只]特典?[到至]\s*\d{{1,2}}:\d\d\s*[)）]", "", text)  # 「(莫莫仅特典到16:40)」：说的是她一个人
    text = re.sub(r"(特典(?:会)?的?(?:位置|地点|场地|区域))[在为是]?[ \t]*(?:如图|见图)[ \t]*([A-Z])(?![A-Za-z\d])区?[,，]?", r"\1:\2区\n", text)  # 「特典位置如图H,特典时间为19:00-21:00」
    text = re.sub(r"(?m)([平终終前]特(?:典会?)?)[ \t]*-?[ \t]*位置在([^,，\n()]{2,20}?)(?:\([^()\n]{1,8}\))?[,，][ \t]*时间[为是:]?[ \t]*(\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", r"\1:\3(\2)", text)  # 「平特-位置在天台四楼电梯口(如图1),时间为15:40-17:00」
    text = re.sub(r"(?m)^([^\w\n]*)地[点址](?=\W{0,3}:[^\w\n]*(?:场[内外])?特典(?:区|台|桌|处))", r"\1特典地点", text)  # 「平特:16:30-18:00」下一行「地点:场外特典区域」
    if not re.search(r"特典(?!券)|物[贩販]|[平终終前]特", text):  # 「⏰|14:30-15:00」下一行「🕤|13:30-14:10;15:00-16:00」：一行上台，一行特典
        text = re.sub(r"(?m)^([^\w\n]*⏰[^\w\n]*(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*\n)[^\w\n]*[🕐-🕧][^\w\n]*(?=\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d)", lambda m: f"{m[1]}特典时间:" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0], text)
    if re.search(r"特典(?!券)|物[贩販]|[平终前]特", text) and not re.search(r"(?:演出|上台|出演|表演|舞台|登台|出席|live|stage)(?:时间)?\W{0,3}\d{1,2}[:.]\d", text, re.I):  # 「🕒2026.06.14 15:55-16:15」单独一行，特典写在别处：几点上台
        text = _BARE_STAGE.sub(lambda m: f"{m[1]}\n演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 and not re.search(r"(?:特典|物[贩販]|特)\S{0,4}\W*\n?\W*$", text[max(0, m.start() - 24):m.start()]) else m[0], text)
    text = re.sub(rf"(?m)^[^\w\n]*(?:活动)?时间[^\w\n]{{0,4}}((?:20\d\d[年./])?{_MD}日?[ \t]*(?:\([^()\n]{{1,4}}\))?)[ \t]*(\d{{1,2}}:\d\d)[ \t]*[-~–—][ \t]*(\d{{1,2}}:\d\d)[^\w\n]*$", lambda m: f"{m[1]}\n演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 40 else m[0], text)  # 「【时间】2026年12月31日 20:25-20:40」：只有一刻钟，是她们自己的
    text = re.sub(rf"(?m)^([^\w\n]*(?:20\d\d[年./])?{_MD}日?(?:[ \t]*\([^()\n]{{1,4}}\))?)[ \t]*[|·•,， \t][ \t]*([^\n:|]{{2,24}}?)[ \t]*[| \t][ \t]*(\d{{1,2}}:\d\d)[ \t]*[-~–—][ \t]*(\d{{1,2}}:\d\d)[^\w\n]*$", lambda m: f"{m[1]}\n演出时间:{m[3]}-{m[4]}" if 5 <= _mins(m[4]) - _mins(m[3]) <= 40 and not re.search(r"特|物[贩販]|团切|排练|见面|摄影|售|直播|录制|签|互动|(?i:sp)", m[2] + text[max(0, m.start() - 12):m.start()]) else m[0], text)  # 「💖1月3日|又又中心B1聚一场|17:20-17:40」
    if re.search(r"(?m)^[^\n]*特典[ \t]*:", text) and not re.search(r"(?:特典(?!券)|[平终前后]特|物[贩販])[^\n\d]{0,8}\n?[^\n\d]{0,4}\d{1,2}:\d\d|(?:演出|上台|出演|表演|舞台|登台)(?:时间)?\W{0,3}\d{1,2}:\d\d", text):  # 「🕒 18:46-18:58」单独一行，下面「⏰ 特典:平特」没写几点：上台
        text = re.sub(r"(?m)^([^\w\n]*[🕐-🕧⏰⏱][^\w\n]*)(\d{1,2}:\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}:\d\d)[^\w\n]*$", lambda m: f"演出时间:{m[2]}-{m[3]}" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 else m[0], text)
    if not re.search(r"特典(?!券)|物[贩販]|[平终前后]特|见面(?:会|时间)|互动", text):  # 「💃 14:10-14:30」下一行「活动时间:15:00-17:00」，别处没提特典：下了台的那一段
        text = re.sub(r"(?m)^([^\n]*(?<!\d)(\d{1,2}[:.]\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}[:.]\d\d)[^\w\n]*\n[^\w\n]*)活动(?:时间)?(?=[ \t]*:[ \t]*(\d{1,2}[:.]\d\d)[ \t]*[-~–—]+[ \t]*(\d{1,2}[:.]\d\d))", lambda m: m[1] + ("特典时间" if 5 <= _mins(m[3]) - _mins(m[2]) <= 45 and 0 <= _mins(m[4]) - _mins(m[3]) <= 120 and 45 <= _mins(m[5]) - _mins(m[4]) <= 150 else m[0][len(m[1]):]), text)
    text = _FROM_TILL.sub(r"\1-\3(\2)", text)
    text = re.sub(r"(?m)^([^\n]*)特典[ \t]*[-—–:|·][ \t]*([平终終前]特)([^\w\n]*\n[^\w\n]*)特典(?=时间)", r"\1\2\3\2", text)  # 「今日特典-前特」下一行「特典时间:20:30-22:00」
    text = re.sub(r"((?:下台|下场|演出|表演|公演)(?:结束)?之?后)(?:的|即?可|开始)?(?:特典会?)?\s*(?:[-~–—]+|[至到])\s*(?=\d{1,2}:\d\d)", r"\1至", text)  # 「【特典时间】下台后特典-17:00」：17:00 是几点结束
    if re.search(r"入场(?:时间)?\W{0,3}\d{1,2}:\d\d", text) and re.search(r"(?:参演|出演|演出)(?:团体|团队|组合|阵容)[^\n]*(?:\n[^\n]*@[^\n]*){3}", text):  # 「入场时间:13:30」「开演时间:14:00」下面列着十个团：整场的
        text = re.sub(r"开演时间(?=\W{0,3}\d{1,2}:\d\d)", "OPEN", text)
    if re.search(r"(?:地偶|演出|出演|参演|嘉宾)阵容\W{0,3}[^\n]*?[、,，/|][^\n]*?[、,，/|]", text):  # 「⏰开始时间:13:30」下面列着九组：整场几点开始，不是她们几点上台
        text = re.sub(r"(?:活动|演出)?开始时间(?=\W{0,3}\d{1,2}:\d\d)", "OPEN", text)
    text = re.sub(r"(?:演出|表演|公演)时间(?=\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d\s*\(全场\))", "OPEN", text)
    if "畅饮" in text:  # 「⏰ 畅饮活动:17:40~19:40」：这一场的特典就叫这个名字，那一段里没有另外写特典几点
        text = "\n\n".join(re.sub(r"(?m)^([^\w\n]*)畅饮(?:活动)?(?:时间)?(?=\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)", r"\1特典时间", x) if not re.search(r"(?:特典会?|[平終终前后後]特|物[贩販])(?:时间|會)?\W{0,3}\d", x) else x for x in re.split(r"\n[ \t]*\n", text))
    text = re.sub(r"[終终]演[後后]", "终演后", re.sub(r"[並并]行(?=特|物)", "平行", text.replace("販", "贩").replace("時間", "时间").replace("時段", "时段").replace("行動", "行动")))
    text = re.sub(r"終(?=特)", "终", re.sub(r"後(?=特)", "后", text))
    text = _SPAN.sub(lambda m: "&".join(f"{m[1]}{m[2]}{d}" for d in range(int(m[3]), int(m[4]) + 1)) if 0 < int(m[4]) - int(m[3]) < 4 else m[0], text)  # 「12月26-27日」
    text = _CROSS.sub(lambda m: m[0] if (_date(_DAY.search(m[2]), at) or at.date()) - (_date(_DAY.search(m[1]), at) or at.date()) != dt.timedelta(days=1) else f"{m[1]}日" if re.match(r"1\D+1$", m[2]) else f"{m[1]}&{m[2]}", text)  # 「12月31~1.1日」：跨年那一场，算在 31 日
    text = re.sub(r"(?<!\d)(?<!\d[:.])([12]) (\d:[0-5]\d\s*[-~–—]\s*[12]\d:)", r"\1\2", text)  # 「1 5:20-15:40」
    text = _TWO_DAYS.sub(r"\1\2 \4\n\1\3 \4", text)
    text = re.sub(r"(?<![\d.:])(\d{1,2}\.\d{1,2}):(?=\d{1,2}:[0-5]\d)", r"\1 ", text)  # 「终特 1.1:20:00-22:00」
    text = re.sub(r"(?<!\d)(?<!\d[.:])(2[0-3]:[0-5]\d[ \t]*[-~–—]+[ \t]*)12(?=:[0-5]\d(?!\d))", r"\g<1>24", text)  # 「22:45-12:15」：夜里十二点多，按十二小时写的
    text = re.sub(r"(?m)^([^\w\n]*(?:开场前|开演前|演出前|(?:演出|公演|终演)(?:全部)?(?:结束)?之?后)的?(?:物贩|特典)[^\n\d:()]{0,8}?)[^\w\n]*\n[^\w\n]*时间(?=\W{0,3}\d{1,2}:\d\d)", lambda m: re.sub(r"(物贩|特典)\S*$", r"\1时间", m[1]), text)  # 「▼开场前物贩」下一行「时间:18:00-19:00」：不是几点上台
    text = re.sub(r"(?m)^([^\n]*\S特典会(?![^\w\n]{0,3}(?:\d|时间|地[点址]))[^\n:\d]*\n(?:(?![^\n]*(?:特典|物贩|演出时间|上台|出演时间))[^\n]*\n){0,5}?[^\w\n]*)时间(?=\W{0,3}(?:第?[一二1-3]部[ \t]*:?[ \t]*)?\d{1,2}:\d\d\s*[-~–—])", r"\1特典时间", text)  # 「活动:冬日大特典会 … 时间:一部 17:00-18:30|二部 19:00-21:00」：整场就是特典
    text = re.sub(r"(?m)^([^\n]*(?:特典(?:时间|会)?|物贩(?:时间)?)\W{0,3})(?=第?[1一]部)([^\n]*)$", lambda m: m[1] + re.sub(r"(^|[\s|/、,，&+])第?[1-3一二三]部[ \t]*:?[ \t]*(?=\d{1,2}:[0-5]\d\s*[-~–—]+\s*\d{1,2}:[0-5]\d)", r"\1", m[2]), text)  # 「特典时间:一部 17:00-18:30|二部 19:00-21:00」
    text = re.sub(r"(?m)^([^\w\n]*)第?[1-3一二三]部[ \t]*:?[ \t]*(?=\d{1,2}:[0-5]\d\s*[-~–—]+\s*\d{1,2}:[0-5]\d)", r"\1", text)  # 「物贩时间:」下面「1部 17:00-18:30」「2部 19:00-21:00」
    text = re.sub(r"(?m)^([^\n:\d]{0,14}特典)(?:会)?(?:信息|情报|安排)[来公更][了啦咯布新][^\w\n]*\n[^\w\n]*(?:特典)?时间(?=\W{0,3}\d{1,2}:\d\d)", r"\1时间", text)  # 「特典信息来啦」下一行「时间:21:00-22:20」
    text = re.sub(r"(?m)^([^\w\n]*)时间(\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)[^\w\n]*\n[^\w\n]*(?:场地|地点|位置)\W{0,3}(?=[平終终前]特)", r"\1特典时间\2\n特典位置:", text)  # 「时间:13:00-14:30」下一行「场地:平特D」
    text = _DOTS.sub(lambda m: f"{m[1]}:{m[2]}-{m[3]}:{m[4]}" if (int(m[3]) - int(m[1])) * 60 + int(m[4]) - int(m[2]) >= 10 else m[0], text)
    text = re.sub(r"(?<![\d.])(?<!\d:)(1[3-9]|2[0-4])\.([0-5]\d)(?=\s*[-~–—]+\s*(?:1[3-9]|2[0-7]):[0-5]\d)", r"\1:\2", text)  # 「18.40-20:10」
    text = re.sub(r"(?<![\d.])((?:1\d|2[0-4]):[0-5]\d\s*[-~–—]+\s*)(1[3-9]|2[0-7])\.([0-5]\d)(?![\d.])", r"\1\2:\3", text)
    text = _MEET_EACH.sub(_day_by_day, text)
    text = re.sub(r"(?m)^([^\n]*(?:特典(?!券)|[平终前后]特|物[贩販])(?:时间)?\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)[ \t]*\n[ \t]*(?=\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d[ \t]*$)", r"\1 & ", text)  # 「特典时间:20:45-22:00」下一行只写「00:00-00:30」：第二段
    text = re.sub(r"(\d{1,2}:\d\d)\s*(?:开始|起)\s*[-~–—至到]+\s*(?:最[晚迟]\s*)?(?=\d{1,2}:\d\d)", r"\1-", text)  # 「特典时间:20:15开始—最晚21:00」
    if (m := re.search(r"(?m)^[^\w\n]*见面时间\W{0,3}(\d{1,2}):(\d\d)\s*[-~–—]+\s*(\d{1,2}):(\d\d)[^\w\n]*$", text)) and 0 < (int(m[3]) - int(m[1])) * 60 + int(m[4]) - int(m[2]) <= 25 and re.search(r"舞台|(?:演出|舞台)(?:服装|衣装)", text):  # 「出现地点:某某广场一楼舞台」「见面时间:17:00-17:20」：二十分钟，是上台
        text = text[:m.start()] + m[0].replace("见面", "上台") + text[m.end():]
    text = re.sub(r"见面(?=时间)", "上台" if re.search(r"(?:特典(?!券)|[平終终前]特|物[贩販]|📷|📸)[^\d\n]{0,12}(?:\d{1,2}[:.]\d\d|[平終终前]特)", text) else "特典", text) if "闪耀时间" not in text else text.replace("见面时间", "特典时间")
    text = re.sub(r"\b(?:after\s*meet(?:ing)?|meet(?:ing)?\s*time)\b(?=\W{0,3}\d{1,2}[:.]\d\d)", "特典", text, flags=re.I)  # 「After Meet 17:10~18:40 A桌」
    if not re.search(r"特典(?!券)|[平终前后]特|物[贩販]|见面", text):  # 「⏰演出:17:40-18:00」下一行「🎁互动:18:15-19:45」：换个说法的特典
        text = re.sub(r"(?m)^([^\n]*(?:(?:演出|表演)(?:时间)?|(?<!\w)时间)\W{0,3}\d{1,2}:\d\d[^\n]*?(?:\n(?:[^\n]*地[点址][^\n]*\n)?|[ \t])[^\w\n]*)互动(?=(?:时间|环节)?\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)", r"\1特典", text)
    text = re.sub(rf"(?m)^([^\d\n]*)((?:{_THEN}){{2,}})[ \t]*$", lambda m: m[1] + " ".join(f"{x[2]}特{x[1]}" for x in re.finditer(_THEN, m[2]) if x[2]), text)  # 「22:45-23:00特调 23:05-23:55平特 0:30-2:30终特」：哪一种写在时间后面
    text = re.sub(r"(?m)^(\W*(?:特典会?|物贩)(?:时间)?\W{1,3})(?=.*[平终前后]\s*\(\s*\d)([^\n]*)$", lambda m: m[1] + re.sub(r"([平终前后])(?=\s*\(\s*\d{1,2}:\d\d)", r"\1特", m[2]), text)  # 「特典:平(21:10-22:00C区)+后(0:30-2:30)」
    text = _AT_DESK.sub(lambda m: f"{m[1]}特典:{m[3]} {m[4]}" if 45 <= (int(m[6]) * 60 + int(m[7]) - int(m[4][:-3]) * 60 - int(m[4][-2:])) % 1440 <= 240 and not re.search(r"特|[贩販]|演|舞|台|场|门", m[2] or "") else m[0], text)
    text = re.sub(r"(?m)^([^\n]*(?:📷|📸|特典|[平终前后]特|物[贩販])[^\n]*\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)[ \t]*\n[ \t]*\(((?:场[内外]|\w{0,8}(?:走廊|舞房))[^()\n]{0,8})\)[ \t]*$", r"\1(\2)", text)  # 「📷时间:仅平特19:00~20:30」下一行「(场内二楼C)」
    text = re.sub(r"(?m)^(\W*)时间[到至][ \t]*(?=\d{1,2}:\d\d)", r"\1特典时间:~", text) if re.search(r"特典会?[^\w\n]{0,3}(?:已经?|正式|现在)*开始", text) else text  # 「今日特典会已开始」下一行「时间到20:10」
    text = re.sub(r"今[日天晚]时刻表(?=\W{0,3}\d{1,2}:\d\d[ \t]*[-~–—]+[ \t]*\d{1,2}:\d\d[^\w\n]*(?:\n|$))", "特典时间", text)  # 「今日看板娘~@莫莫」下一行「今日时刻表:23:00-01:30」
    text = re.sub(r"(?:平行?|[终終][演]?[后後]?|[前后後])特(?:典?会?)?(?:时间)?\W{0,3}\d{1,2}:\d\d[ \t]*[-~–—至到]+[ \t]*\d{1,2}:\d\d[ \t]*[(\[【]?(?:已|因故|临时)?取消[)\]】]?", "", text)  # 「终特22:00-24:10 取消」
    text = re.sub(r"(?m)^(?=[^\n]*(?:特典(?:会|时间)?暂停|暂停特典))[^\n]*\d{1,2}:\d\d[ \t]*[-~–—至到]+[ \t]*\d{1,2}:\d\d[^\n]*$", "", text)  # 「23:45-00:05为场内跨年SP时间 特典暂停」：中间停的那一会儿
    text = re.sub(r"(?m)^([^\n]*特典(?:会|时间|安排)[^\n\d:]{0,10}?)(?:为|是|:)?[ \t]*((?:仅|只有)?[平终前]特)?[ \t]*:?[ \t]*\n[^\w\n]*活动时间(?=\W{0,3}\d{1,2}:\d\d\s*[-~–—]+\s*\d{1,2}:\d\d)", lambda m: f"{m[1]}\n{m[2] or '特典'}时间", text)  # 「今晚特典时间安排为前特:」下一行「活动时间:20:00-22:30」
    if re.search(r"💃\W*\d", text):  # 「💃 20.00-20.20」下一行「🕒 20.20-22.20」：一行上台，一行特典
        text = text.replace("🕒", "📷")
    today = len(text) < 240 and at.hour > 5 and not re.search(r"明[天日晚]|昨[天日晚]|下周", re.sub(r"(?m)^[^\d\n]*明[天日晚][^\d\n]*$", "", text) if re.search(r"[今本][日天晚][^\n]{0,6}特", text) else text) and _this_day(text, at)
    if today:
        day = at.date().isoformat()  # 当天发的「特典时间 16:10-18:10」，不写日期就是今天
    clock_now = at.hour * 60 + at.minute
    if today and _gone_by(text, clock_now):
        return {}

    def clock(h: str, m: str) -> int:
        t = int(h) * 60 + int(m)
        if today and at.hour > 11 and h[0] != "0" and int(h) < 12 and (int(h) < 6 or t < clock_now - 180) and clock_now - 90 <= t + 720 <= clock_now + 480:  # 下午发的「平特时间4:30-6:10」
            return t + 720
        return t + (1440 if int(h) < 6 else 0)
    near_by = lambda x: x and at.date() - dt.timedelta(days=2) <= x <= at.date() + dt.timedelta(days=40)
    other = any(near_by(_date(m, at)) and not _ON_SALE.search(text[:m.start()].rpartition("\n")[2]) for m in _DAY.finditer(text))  # 除了几号下架，还写了别的日子
    week: dict[int, set] = {}
    for m in _DAY.finditer(text):
        if near_by(x := _date(m, at)):
            week.setdefault(x.weekday(), set()).add(x.isoformat())
    stage: dict[str, int] = {}  # 「演出时间：」下面一天一行的，各天几点上台
    acts: list[list] = []  # 连着写的几次上台：[哪天, 几点, 后面写过特典了]
    rows: list[str] = []  # 写在一起的几天，下面没写日期的是说每一天
    opened, meet, bare, there, sort = "", False, None, "", ""  # opened：「特典会开始啦」；meet：上一行写了特典几点；bare：没有标签的一小段时间；there、sort：今天在哪、是哪一种

    def put(a, b, kind: str, spot: str, alone: bool = False) -> None:
        if not kind and a and on and out.get(day) and out[day][-1][2] == "前" and (a >= on or b and b <= on):  # 前特后面又有一段，在上台以后的是终特；「【演出前特典】22:15-23:45/00:30-01:30」三点多才上台，两段都是前特
            kind = "终" if a >= on else "前"
        then = [t for d, t, _ in acts if d == day and a and t <= a] if len(acts) > 1 and on == acts[-1][1] and kind != "前" else []  # 「演出时间:一部 18:10 / 二部 20:00」下面「特典时间:一部 19:10 / 二部 21:40」：跟着前面最近的那一次
        if acts:
            acts[-1][2] = True
        for d in rows if len(rows) > 1 and not alone else [day]:
            out.setdefault(d, []).append([a, b, kind, spot, (max(then) if then else on) if d == day and on is not None else stage.get(d)])
    for line in re.sub(r"(场次?\s*\d)\s*:", r"\1 ", text).split("\n"):
        dated, inside = False, False
        if m := next((m for m in _DAY.finditer(line) if line[m.end():m.end() + 1] != "の" and near_by(_date(m, at)) and not (_ON_SALE.search(line[:m.start()]) if other else re.search(r"(?:开售|发售|开票)(?:时间|日期)?\W*$", line[:m.start()]))), None):  # 流程中间夹着一行「门票开售时间:12月29日20:00」「下架时间:12月17日20:00」
            d = _date(m, at)
            if (d - dt.timedelta(days=1)).isoformat() in out and _MEET.search(line[: m.start()]) and re.match(r"\D{0,6}(?:2[4-7]|0?[0-5]):[0-5]\d", line[m.end():]):
                d -= dt.timedelta(days=1)  # 「特典会时间:1.1 24:00-2:00(凌晨)」：是 12 月 31 日那场演完以后的
            dated = True
            if said and not re.search(r"\w", line[:m.start()]) and _WHEN.search(line, m.end()):  # 「特典时间:」下面一天一行
                inside, day, ahead, place = True, d.isoformat(), False, ""
                on, rows = stage.get(day), [*rows, *([day] if day not in rows else ())]
                line = re.sub(r"^日?\s*(?:\([^)\n]{1,4}\)|(?:周|星期).)?\s*", "", line[m.end():])
            else:
                held = stage if _MEET.search(line[:m.start()]) or keep and not re.search(r"\w", line[:m.start()]) else {}
                day, said, ahead, place = d.isoformat(), None, False, ""
                on, stage, rows = held.get(day), held, list(dict.fromkeys(x.isoformat() for x in (_date(m, at) for m in _DAY.finditer(line)) if near_by(x) and 0 <= (x - d).days < 4)) if _BOTH.match(line) else []
        elif (m := _DAY.search(line)) and not re.search(r"\w", line[:m.start()]) and not re.match(r"\s*[寸元倍折¥のh小]", line[m.end():]) and (d := _date(m, at)) \
                and (not -15 < (d - at.date()).days <= 40 or any(out.values()) and _ONLY_DAY.fullmatch(line[m.end():])):  # 「11.20 北京」：说的是别的日子了；行程改了几回、前几天的「【12月26日 星期六】」还留在上面
            day, on, said, ahead, place, rows = None, None, None, False, "", []
        elif m := re.match(r"\W*(?:day\s*\d|(?:周|星期)([一二三四五六日天]))", line, re.I):  # 「day2 平特…」：是哪一天要往上对，不猜；「周日 …」上面只写过一个周日的，就是那天
            same = week.get("一二三四五六日".index(m[1].replace("天", "日")), ()) if m[1] else ()
            rows = []
            if len(same) != 1:
                day = None
            elif day != min(same):
                day, on, said, ahead, place = min(same), None, None, False, ""
        if not day:
            said = _title(line) if line.strip() else said  # 「⌖ 演出时间」下一行「12.20 18:45-19:00」
            continue
        mine = out.setdefault(day, [])
        if today:
            line = re.sub(r"\[[\u4e00-\u9fff]{1,6}\]", " ", line)  # 微博表情
        if today and (m := re.search(rf"改[为成]({_SORTED})", line)):  # 「今日平特取消,改为终特」
            sort = _sorts(m[1])
        elif today and not opened and not _NOT_ON.search(line) and (m := _OPEN.search(line) or not _WHEN.search(line) and re.search(rf"[今本][日天晚][^,，。\s不]{{0,10}}?(?:{_SORTED}|特典|见面会)(?!券)", line)):
            opened = f"{_sorts(m[0])}特"
        if m := _WHERE.match(line):
            each = {_sorts(x): _spot_of(x) for x in re.split(r"[|、/;]", m[1])}
            if len(each) > 1 and all(k and v for k, v in each.items()) and len(each) == len(re.split(r"[|、/;]", m[1])) and mine and not ahead:  # 「场外前特K|场外平特D」：各在各的地方
                for v in mine:
                    v[3] = v[3] or each.get(v[2], "")
                continue
            spot, kind = _spot_of(m[1]), _sorts(m[1]) or _sorts(line[:m.start(1)])
            if kind == "终" and spot and not ahead and mine and all(v[2] in ("平", "前") and (v[0] is not None or v[3]) for v in mine) and not _WHEN.search(line):  # 平特写完了，只说终特在另一处
                put(None, None, kind, spot)
                continue
            if (v := _which(mine, kind)) and not v[3] and not ahead and not place and spot:  # 写在时间后面的
                v[3], v[2] = spot, v[2] or kind
                if not kind and len(mine) == 2 and v is mine[1] and v[0] is None and mine[0][0] is not None and not mine[0][3]:  # 「特典时间:15:30-17:00+终特」下面只写了一个地点：两段都在那里
                    mine[0][3] = spot
            elif v and not ahead and not place and re.fullmatch(r"[A-Z]\d?[桌区]?", v[3]) and re.search(r"(?:[楼层Ff厅馆宫店]|大厦)$", spot):  # 「特典时间:19:55-21:25(D桌)」下面「特典地点:某某路1250号某某宫5楼」
                v[3] = f"{spot}{v[3]}"
            else:
                place = m[1] if _sorts(m[1]) or not kind else f"{kind}特{m[1]}"
            if today and spot and re.search(r"[今本][日天晚]|在|位于", line[:m.start(1)]):
                there = there or f"{kind and kind + '特'}{spot}"
            if not _WHEN.search(line):
                continue
        elif today and (m := _THERE.search(line) or opened and re.search(r"^\W*(?:我们)?在\s*([^,，。!！;；~()\[\n]{2,20}?)\s*(?:等|恭候)(?:着|待)?(?:大家|你)", line)) and (spot := _spot_of(re.split(r"已|开始|正在|进行|举行|[喔哦啦哟呀~]", m[1])[0])):
            there = f"{_sorts(m[0])}特{spot}" if _sorts(m[0]) else spot
            if _sorts(m[0]) == "终" and mine and all(v[2] in ("平", "前") and (v[0] is not None or v[3]) for v in mine) and not _WHEN.search(line):
                put(None, None, "终", spot)
                continue
            if (v := _which(mine, _sorts(m[0]))) and not v[3]:
                v[3], v[2] = spot, v[2] or _sorts(m[0])
            else:
                place = there
        elif today and (opened or meet) and (m := re.match(r"\W*(?:📍|(?:地[点址]|位置|区域)\s*:)\s*(.+)$", line)) and _spot_of(m[1]):  # 「特典会开始啦」下一行「📍场外走廊D」「地点:场外走廊J」
            there = m[1]
            if mine and not mine[-1][3]:
                mine[-1][3], mine[-1][2] = _spot_of(m[1]), mine[-1][2] or _sorts(m[1])
            else:
                place = m[1]
            continue
        line = re.sub(r"(?<=演出|公演)完(?:毕|成)?(?:之?后)?(?=\W?(?:终特|特典|物贩)|\W*$)", "结束后", line) if re.search("特典|物贩|终特", line) else line  # 「物贩时间:演出完终特」
        line = re.sub(r"(特典\S{0,4}?\W{1,3})(?:全部|所有|全场)?(?:演出|公演|LIVE|舞台(?=全部|全场)|(?<=全部)舞台|(?<=所有)舞台|(?<=全场)舞台)(?:全部|全场)?结束(?:之?后)?", r"\1终特", line)  # 「特典：演出结束后」
        line = re.sub(r"(特典\S{0,4}?[:|】]\W{0,2})(?:演出|公演)之?后(?:特典会?)?(?=\W*$)", r"\1终特", line)  # 「特典时间:演出后特典」
        times, end, last = list(_WHEN.finditer(line)), 0, None
        rest = re.sub(r"(?:20)?\d\d[年./-](?=\d{1,2}[月./]\d)", "", line[:times[0].start()]) if times else ""
        same = keep if keep and len(times) == 1 and _DAY.search(rest) and re.fullmatch(r"\W*", _DAY.sub("", rest).replace("日", "")) and not re.search(r"\w", line[times[0].end():]) else None
        keep = None
        met, more = False, []  # more：「平特17:00开始+终特」里没写几点的那一段
        for i, m in enumerate(times):
            after = line[m.end():times[i + 1].start() if i + 1 < len(times) else len(line)]
            before = re.sub(r"^\s*[(\[【][^)\]】]*[)\]】]", "", line[end:m.start()]) if end else line[:m.start()]
            whole = line[:m.start()]
            end, note = m.end(), "".join(re.findall(r"^\s*[(\[【]([^)\]】]{1,16})[)\]】]", after))
            meets = [(x.end(), "meet") for x in _MEET.finditer(before)]
            marks = sorted(meets + [(x.end(), "show") for x in _SHOW.finditer(before) if x[0] != "时间" or not meets])  # 「平特在某某门口 时间18:00-19:30」
            near = marks[-1] if marks and len(before) - marks[-1][0] <= 14 else None
            a, b = (clock(m[5], m[6]), clock(m[7], m[8])) if m[5] else (clock(m[1], m[2]), clock(m[3], m[4]) if m[3] else None)
            b = b + 1440 if b is not None and b < a else b
            if re.search(r"OPEN\W{0,3}$", before, re.I) or re.search(r"START\W{0,3}$", before, re.I) and re.search(r"OPEN.*START", line, re.I):  # 「⏰OPEN 19:15 START 19:30」：整场的，不是她们几点上台
                last = None
                continue
            if re.search(r"(?:无|没有|不含(?!终)|不设)[^,，]{0,3}特典", note) or i and on is not None and last == "show" and re.match(r"\s*\(?SP(?![A-Za-z])", after, re.I):  # 「23:05-23:30(无特典环节)」「13:40-14:00 / 15:20-15:50 SP」
                last = "show" if on is None else None
            elif _MEET.search(note) or re.search(r"舞台(?!附近|旁|边|前|侧|对面|下|左|右|处)|演出|live", note, re.I):  # 「16:00-17:00(B1舞台附近)」说的是在哪
                last = "meet" if _MEET.search(note) else "show"
            elif opened and re.fullmatch(r"\W*(?:(?:开始)?时间[为是]?)?\W*", before):  # 「特典会开始了」下一行「时间:17:30-21:00」
                last = "meet"
            elif near:
                last = near[1]
            elif b is not None and b - a <= 60 and (x := _ONTO.search(before)) and len(before) - x.end() <= 3:
                last = "show"
            elif (m[3] or m[5]) and (tag := re.match(r"\s*[(\[【]?(?:进行|全员|场[内外])*(?:([平終终前后後]特|特典会?)(?!券)|演出|上台|LIVE)", after, re.I)):  # 「17:30-19:30 特典」
                last = "meet" if tag[1] else "show"
            elif re.fullmatch(r"\W*", before) and re.fullmatch(r"\s*特典会\W*", after):  # 流程里的一行「22:00 特典会」
                last = "meet"
            elif same:
                last = same[0]
            elif not (last and re.fullmatch(r"[\s、/&,，;；和+|]*", before)):
                last = said if said and (re.fullmatch(r"\W*", before) or said == "show" and names and b is not None and b - a <= 60 and (x := re.fullmatch(r"\W*([\w\s.·\-]{2,24}?)\s*:?\s*", before)) and _key(x[1]) in sides(*names)) else None  # 「演出时间:」下一行「甲团Alpha : 17:00-17:25」
            if last is None and not i and meet and (b - a >= 40 if b is not None else re.match(r"\s*[-~–—]", after)) and re.fullmatch(r"\W*", before) and re.fullmatch(r"\W*(?:\([^)]*\)|场[内外]\w{0,3}|[A-Z]\d?区?)?\W*", after):  # 「物贩时间:19:00-20:30(🩵💙)」下一行「19:30-21:00(🤍)」；「21:30-22:30 A区」下一行「00:20- 场内」
                last = "meet"
            if last is None and b is not None and not re.search(r"入场|开场|OPEN|START|票|切|截|集合", line, re.I):
                if bare is not None and bare[0] == day and 60 <= b - a <= 240 and re.fullmatch(r"\W*", before) and re.search(r"走廊|[区桌]|场[内外]|号馆", x := _spot_of(after)) and not mine:  # 没有标签：「12.24 某剧场 17:00-17:15」下面「✒️ 17:20-19:00 场外走廊A」
                    last, on = "meet", bare[1] if on is None else on
                elif dated and 10 <= b - a <= 45:
                    bare = day, a
            if last == "meet" and _TRADE.search(before[marks[-1][0] if marks else 0:] + (after if m[3] is None and m[5] is None else "")):
                last = None
            if last == "show" and b is not None and b - a >= 180 and re.fullmatch(r"[^\w]*(?:活动)?时间\W*", before):  # 「活动时间:21:00-00:30」：整场从几点到几点
                last = None
            if last == "show" and re.search(r"(?:[开发]售|开票|[上下]架|售卖)(?:时间|日期)", line):  # 「🕐下架时间:12月19日15:00」
                last = None
            if len(times) == 1 and last and _DAY.search(rest):
                keep = last, same[1] if same else _sorts(before)
            if last == "show" and on is not None and re.search(r"(?<![a-z])sp(?![a-z])", before, re.I) and not any(len(x) > 1 and x in _key(before) for x in sides(*(n for n in names if not re.search(r"sp\W*$", n, re.I)))):
                continue  # 「某团演出时间:15:50-16:10」下面「莫莫sp演出时间:19:50-20:10」：自己还是 15:50 上台
            if last == "show":
                on, off = a, b
                acts[:] = [*(acts if acts and acts[-1][0] == day and not acts[-1][2] else ()), [day, a, False]] if b and b - a <= 60 else []
                for d in (rows if len(rows) > 1 and not inside else [day]) if ends is not None and b and b - a <= 240 else ():
                    ends.setdefault(d, {})[str(a)] = b
                stage.update({x: a for x in ([day] if inside or len(times) == 1 and _DAY.search(rest) else rows if len(rows) > 1 else ())})
                for v in mine[::-1] if ahead or mine and mine[-1][4] is None else ():  # 先写的特典，后写的上台
                    if v[4] is not None:
                        break
                    v[4], ahead = a, True
                if ahead:
                    on = None
            if last != "meet" or _alone(whole):
                continue
            if b is None and (re.search(r"(?:[:?？起]|现在|目前)\s*[-~–—]+\s*$|(?:[到至]|最晚)\s*$", before) or re.match(r"\s*(?:之?前)?(?:结束|截止|为止)", after)):  # 「特典时间:~18:45」：写的是几点结束
                if met:
                    if (k := _sorts(before)) and k != mine[-1][2]:  # 「平特17:20-18:50+终特至20:00」
                        put(None, a, k, "", inside)
                    elif mine[-1][1] is None and mine[-1][0] is not None and 20 <= a - mine[-1][0] <= 360 and re.fullmatch(r"\s*(?:开始)?\W*(?:[到至]|最晚)\s*", before):  # 「20:15-最晚21:00」
                        mine[-1][1] = a
                    continue
                if len(both := [_sorts(k) for k in re.findall(_SORTED, before)]) == 2 and both[0] != both[1] == "终" and re.search(rf"{_SORTED}\s*[到至]\s*$", before):  # 「平特+终特至 19:00」
                    put(None, None, both[0], "", inside)
                    put(None, a, "终", _spot_of(after), inside)
                    met = True
                    continue
                a, b = off if on is not None and re.search(r"(?:下台|下场)后[至到]\s*$", before) else None, a  # 「下台后至17:00」：11:30 演完就开始
            if a is not None and b is not None and not 20 <= b - a <= (420 if b > 1500 or _sorts(before) == "平" else 360):  # 「终轮 20:30-03:00」开到后半夜的
                continue
            tail, mid, kind = after if i + 1 == len(times) else note or (x[1] if before.rstrip().endswith("(") and (x := re.match(r"\s*([^()\n]{1,12})\)", after)) else ""), (x[1] if (x := re.search(r"(?<![+&/、和])(场[内外])[平終终前后後]特$", before[:near[0]])) else "") + before[near[0]:] if near else "", _sorts(before)  # 「场外平特D 13:20」「平特(21:10-22:00C区)+后特(0:30-2:30)」
            if not kind and (x := re.search(rf"({_SORTED})\s*[(\[【]\W*$|[(\[【]\s*({_SORTED})(?:时间)?\W*$", before)):  # 「终演后特&平行特典(14:20-15:40)」「平特➕终特(平特时间16:40-18:00)」
                kind = _sorts(x[1] or x[2])
                more += [(k, "") for k in dict.fromkeys(_sorts(y) for y in re.findall(_SORTED, before)) if k != kind]
            elif not kind and (x := re.search(rf"[,，;；。]\s*({_SORTED})(?:时间)?\W{{0,2}}$", before)):  # 「更改为平特➕终特,平特时间2000-2100」
                kind = _sorts(x[1])
            if i + 1 == len(times) and (x := re.match(rf"([^+➕/]*?)\s*(?:[+➕]|(/))\W{{0,2}}{_AFTER}({_SORTED})(.*)$", after)) and (kind or not x[2]):  # 「平特 12:00-14:00 / 终特」「13:45-15:45 二楼+终演后特典」
                tail, note = x[1], note if note in x[1] else ""
                more.append((_sorts(x[3]), _spot_of(x[4])))
            tail = re.sub(r"^\s*(?:正式)?(?:开始|起)\s*(?=[(\[【])", "", tail)  # 「终特16:00开始 (B1舞台附近)」
            spot = _spot_of(tail) or (lambda x, y: y if x in y else x)(_spot_of(re.sub(r"^\s*(?:开始)?(?:时间|时段)\s*\W?\s*", "", mid)), _spot_of(place)) or (x[1] if i and i + 1 == len(times) and (x := re.search(r"\(([A-Z]\d?)\)\s*$", after)) else "")
            spot = spot or (_spot_of(x[1]) if i + 1 < len(times) and (x := re.match(r"[ \t]*[,，][ \t]*(?:特典)?(?:地点|位置)[ \t]*(?:[为是在:]|位于)[ \t]*([^,，。;；\n]{2,16})[,，。;；]", after)) else "")  # 「平特时间2000-2100,地点为二楼走廊,终特时间…」
            kind = kind or _sorts(note or tail) or (x[1] if (x := re.match(r"\s*([平终前])\W*$", tail)) else "") or _sorts(place) or (same[1] if same else "") or _sorts(opened)
            if not kind and i and mine and mine[-1][0] is not None and re.fullmatch(r"\s*[&、]\s*", before):  # 「平行物贩 20:00-21:00 & 21:40-22:25」：两段是同一种
                kind = mine[-1][2]
            if not kind and mine and mine[-1][0] is mine[-1][1] is None and mine[-1][2] and mine[-1][4] == on and sum(v[4] == on for v in mine) == 1:  # 「特典预计时间:终特」下面才写「特典:17:00-19:00」
                mine[-1][:2], mine[-1][3] = [a, b], mine[-1][3] or spot
            elif kind and not inside and (x := next((v for v in mine or () if v[0] is v[1] is None and v[2] == kind and v[4] == on), None)):  # 「特典时间:平特+终特」下面才写「平特:场外B区 14:00-15:30」
                x[:2], x[3] = [a, b], x[3] or spot
            else:
                put(a, b, kind, spot, inside)
            place, met = "", True
        for k, spot in more:
            put(None, None, k, spot, inside)
        if m := _KIND.search(line.strip()) or re.match(r"\W*(?:📷|📸)时间\W*([平終终前])\W*$", line) or re.match(r"\W*([平终終前])特(?:典会?)?(?:时间)?\W*(?:[视待以]|稍后|另行)", line):  # 只写了「终特」，没写几点
            for k in dict.fromkeys({"終": "终", "后": "终", "後": "终"}.get(k, k) for k in re.findall(r"[平终終前后後]", re.sub("终演后", "终", m[1]))):
                put(None, None, k, "")
        elif not met and (got := _untimed(re.sub(r"^\s*(?:开始|左右)", "", line[end:]) if times else re.sub(r"^\W*日?\s*(?:\([^)\n]{1,4}\))?", "", line[line.find(m[0]) + len(m[0]):]) if dated and (m := _DAY.search(line)) and not re.search(r"\w", line[:m.start()]) else line, bool(times))):
            if len(got) == 1 and mine and mine[-1][0] is not None and not mine[-1][2] and not times:  # 上一行写了几点，这一行「特典为终特」
                mine[-1][2], mine[-1][3] = got[0][0], mine[-1][3] or got[0][1]
            else:
                for k, spot in got:
                    put(None, None, k, spot or _spot_of(place))
                place = ""
        elif today and not sort and (m := re.search(rf"(?:今[日天晚][^,，。\s不没]{{0,8}}?|[仅只](?:有|参加|参与|开)?)({_SORTED})", line)) and not _NOT_ON.search(line):  # 「甲团今日终特哦!」
            sort = _sorts(m[1])
        if said == "meet" and not times and (x := _KINDS.match(line.strip())) and re.fullmatch(r"\W*|\([^()\n]*\)", x[2]) and not any(v[2] == _sorts(x[1]) for v in mine):  # 「特典安排:」下一行「仅后特(某某服装)」
            put(None, None, _sorts(x[1]), "")
        said, meet = said if inside and (met or last == "show") or not line.strip() else None, met or meet and not line.strip()
        said = _title(line) if not times and _TITLE.fullmatch(line) else said
    if today and (got := out.setdefault(day, [])) is not None:  # 当天只说了在哪、是平特还是终特
        spot, sort = _spot_of(there), sort or _sorts(there) or _sorts(opened)
        if not got and (spot or sort) and not re.search(r"全文\W*$", text):
            got.append([None, None, sort, spot, on])
        elif len(got) == 1:
            got[0][2], got[0][3] = got[0][2] or sort, got[0][3] or spot
        elif spot and not _sorts(there) and {v[3] for v in got} == {"", spot}:  # 「特典会开始了,在E区」下面分着写平特、终特几点：两段都在那里
            for v in got:
                v[3] = spot
        if day and not any(v[3] for v in got) and len({v[2] for v in got}) < 2 and (spot := _hereabouts(text)):  # 当天的一句话，说法不拘：「特典会开始啦!!某某场A桌哟~」
            got += [] if got else [[None, None, sort or _sorts(text), "", on]]
            for v in got:
                v[3] = spot
    if (x := re.search(r"两[天日场](?:的)?(?:特典[^\n]*?)?特典会?场?地[点址]?(?:在|为|位于|:)\s*([^,，。;；\n]+)", text)) and (spot := _spot_of(x[1])):  # 「本次两天特典会都不进行终特,…特典会场地在某某馆1楼」：每一天都是
        for v in (v for x in out.values() for v in x):
            v[3] = v[3] or spot
    halls = {_key(m[1]): clock(m[2], m[3]) for m in re.finditer(rf"(?<![\w:])([A-Za-z\u4e00-\u9fff][\w]{{1,11}})\s*:\s*{_AT}\s*[-~–—]", text) if not re.search(r"特|演出|时间|出演|物贩|SP", m[1], re.I)}
    if len(halls) > 1:  # 「tk360:20:00-20:30 大上海:22:10-22:30」「终特(tk360)」：一天两处，特典在哪一处
        for m in re.finditer(rf"({_SORTED})\s*\(([^()\n]{{2,12}})\)", text):
            for x in out.values():
                for v in [v for v in x if v[4] is None and v[2] == _sorts(m[1]) and _key(m[2]) in halls]:
                    v[4] = halls[_key(m[2])]
                    x += [[None, None, "无", "", a] for k, a in halls.items() if k != _key(m[2])] if len(x) == 1 else []  # 另一处没有
    for v in out.values():
        if len(v) == 3 and not v[0][2] and v[0][1] is None and v[1][2] == "平" and v[1][0] is None and v[0][0] and v[1][1] == v[2][0] and v[2][2] == "终":  # 「特典时间24:40~」下面「平特(2:00前);后特(2:00后)」：平特就是从 24:40 开始
            v[:2] = [[v[0][0], v[1][1], "平", v[1][3] or v[0][3], v[0][4]]]
        if len(v) == 2 and v[0][2] == "平" and not v[1][2] and v[0][1] and v[1][0] and v[1][4] is not None and v[1][4] == v[0][4] and v[1][0] - v[0][1] >= 60:  # 「平特时间:16:20-17:30」下面又写「特典时间:20:50-22:50」：隔了很久的那一段是终特；另一次上台以后的不算
            v[1][2] = "终"
    for m in _NO_PERK.finditer(text) if any(out.values()) else ():  # 一天两场，「第二场 / 演出时间:22:15-22:30 / 特典时间:无特典」：没有特典的是后面那一场
        d = next((x.isoformat() for y in reversed([*_DAY.finditer(text[:m.start()])]) if (x := _date(y, at))), None)
        on = re.findall(r"(?m)^\W*(?:演出|上台|出演|本番)(?:时间)?\W{0,3}(\d{1,2}):([0-5]\d)", text[:m.start()])
        if on and out.get(d) and None not in (had := [v[4] for v in out[d]]) and (a := clock(*on[-1])) not in had:
            out[d].append([None, None, "无", "", a])
    for d, rows in out.items():  # 「前特 07:35~08:25 演出 09:15」：全落在上午、还有早于九点的，是晚上，按十二小时写的
        if (ts := [t for v in rows for t in (v[0], v[1], v[4]) if t is not None and 60 <= t < 1440]) and 360 <= min(ts) < 540 and max(ts) < 720:
            for v in rows:
                v[0], v[1], v[4] = (t + 720 if t is not None and 60 <= t < 1440 else t for t in (v[0], v[1], v[4]))
            if d in (ends or {}):
                ends[d] = {str(int(a) + 720): b + 720 for a, b in ends[d].items()}
    for v in [v for x in out.values() for v in x if v[0] is None and v[1] is not None and v[4] is not None and 180 <= v[1] < 720 <= v[4] < v[1] + 720]:
        v[1] += 720  # 「开演时间:17:30」「终特到 06:30 结束」：按十二小时写的
    for d, a in _lone_starts(text, at).items():  # 「表演时间:15:00」「特典时间:15:30」
        if out.get(d) and d not in (ends or {}) and all(v[4] in (None, a) and (v[0] is None or (v[0] > a) != (v[2] == "前")) for v in out[d]):
            out[d] = [[*v[:4], a] for v in out[d]]
    return {**{d: [[None, None, "无", "", int(next(iter(on))) if len(on := (ends or {}).get(d, ())) == 1 else _lone_start(text, at, d)]] for d in _no_perk(text, at) if not out.get(d)}, **{d: [x for i, x in enumerate(v) if x not in v[:i]][:4] for d, v in out.items() if v}}


_NO_PERK = re.compile(r"(?m)^(?![^\n]*(?:平特|终特|后特|场外|物贩|特典[券卡]))[^\n]*?(?:(?:[🈚無无]|不设|没有)\ufe0f?[ \t]*特典(?:会|环节|活动)?|不再?(?:设置?|安排)(?:现场|线下)*特典(?:会|环节|活动)?)(?![\w券卡])[^\n]*$")


_MEET_OFF = re.compile(r"(?m)^[^\n]*?(?:(?P<a>平行特典|[平终終前后晚]特)(?:会|时间|环节|部分)?[ \t]*(?:临时|已|全部|将)*取消(?!顺延)|(?:[🈚無无]|没有|不设(?:置)?|不开设?|取消)\ufe0f?[ \t]*(?:本[场次日]|今[日天]|当[日天])?的?(?P<b>平行特典|[平终終前后晚]特)(?:会|时间|环节|部分)?)(?![\w券卡])[^\n]*$")


def _cut_meets(text: str, at: dt.datetime, got: dict[str, list], crew: list[dict] = ()) -> dict[str, list[str]]:
    """后来另发一条「今日平特取消」「本场无终特」：先前那条写的那一段不算了 → {日期: ["平"]}。这条自己写了那一段几点的、说的是某一位的（「莫莫无终特」）不算。"""
    hers = [n for m in crew for n in (m.get("n") or "", m.get("r") or "") if len(n) > 1]
    text = "\n".join("" if _MEET_OFF.match(l) and (re.search(_HEART, l) or any(n in l for n in hers)) else l for l in text.split("\n"))
    out: dict[str, list[str]] = {}
    for kind in {"终" if k in "终終后晚" else k for m in _MEET_OFF.finditer(text) if (k := (m["a"] or m["b"])[0])}:
        for d in _no_perk(text, at, re.compile(_MEET_OFF.pattern.replace("平行特典|[平终終前后晚]特", {"平": "平行特典|平特", "前": "前特", "终": "[终終后晚]特"}[kind]))):
            if not any(v[2] == kind and v[0] is not None for v in got.get(d, ())):
                out.setdefault(d, []).append(kind)
    return out


def _no_perk(text: str, at: dt.datetime, rule: re.Pattern = _NO_PERK) -> set[str]:
    """「特典|因成员行程冲突,无特典」「注意本次线下活动🈚特典会」：是哪几天。写在某一天下面的是那一天，前面没有日期、或者说的是「本次」的，写到的几天都是。"""
    if not (hits := [*rule.finditer(text)]):
        return set()
    days = [(m.start(), x.isoformat()) for m in _DAY.finditer(text) if (x := _date(m, at)) and x >= at.date()]
    if not days and not _DAY.search(text) and any(re.search(r"今[日天晚]", m[0]) for m in hits):
        return {at.date().isoformat()}  # 「今日特典会取消」
    if not days and len(on := {int(x) for x in re.findall(r"(?<![\d.:/月])([0-3]?\d)[号日](?!线)", text)}) == 1:  # 「同步27号活动的相关安排 … 当日现场不再设置线下特典环节」：全文只提到这一天，没写几月
        days = [(0, x.isoformat()) for i in range(10) if (x := at.date() + dt.timedelta(days=i)).day in on]
    out = set()
    gone = [m.start() for m in _DAY.finditer(text) if (x := _date(m, at)) and x < at.date()]
    for m in hits:
        if gone and (last := max((i for i in gone if i < m.end()), default=-1)) >= 0 and not any(last < i < m.end() for i, _ in days) and not re.search(r"本次|全|均|都", m[0]):
            continue  # 「10月1日 某某漫展 (无特典环节)」：说的是已经过去的那一天
        mine = [d for i, d in days if i < m.start() or m.start() <= i < m.start(0) + re.search(r"[🈚無无不没取]", m[0]).start()]
        if mine and len(two := [i for i, d in days if d == mine[-1]]) > 1 and len({text.count("\n", 0, i) for i in two}) > 1 and len(re.findall(r"(?m)^[^\w\n]*(?:📍|(?:演出)?(?:地[点址]|场地)[ \t]*:)", text)) >= len({text.count("\n", 0, i) for i, _ in days}) and not re.search(r"本次|全|均|都", m[0]):
            continue  # 同一天两场分开写的，只有其中一场没有特典
        out |= {d for _, d in days} if not mine or re.search(r"本次|两[天日场]|全[程部]|均|都", m[0]) else {mine[-1]}
    return out


def _lone_start(text: str, at: dt.datetime, day: str) -> int | None:
    """「演出:15:30」没写几点下台，这天又没有特典：几点上台。"""
    now_on, got = None, set()
    for line in text.split("\n"):
        if m := _DAY.search(line):
            now_on = (x := _date(m, at)) and x.isoformat()
        if now_on == day and (m := re.match(r"[^\w\n]*(?:演出|表演|上台|登台)(?:时间)?[ \t]*[:|]?[ \t]*(\d{1,2}:\d\d)(?![\d:])", line)):
            got.add(_mins(m[1]))
    return got.pop() if len(got) == 1 else None


_STARTS_AT = re.compile(r"[^\w\n]*(?:演出|出演|表演|舞台|上台|登台|出场)时间[^\w\n]*(\d{1,2}:[0-5]\d)[ \t]*(?:左右|开始|起)?[^\w\n]*")


def _lone_starts(text: str, at: dt.datetime) -> dict[str, int]:
    """「表演时间:15:00」没写几点下台：哪天几点上台。那一段里写着几点入场、卖什么票的，是整场几点开演，不算。"""
    days = [(m.start(), x.isoformat()) for m in _DAY.finditer(text) if (x := _date(m, at)) and x >= at.date() and not re.search(r"\w{6}", text[text.rfind("\n", 0, m.start()) + 1:m.start()])]
    out = {}
    for (i, d), (j, _) in zip(days, [*days[1:], (len(text), "")]):
        part = text[i:j]
        if not re.search(r"入场|进场|检票|[门早预现]票|票[价种]|(?<![a-z])open(?![a-z])", part, re.I) and len(on := {m[1] for l in part.split("\n") if (m := _STARTS_AT.fullmatch(l))}) == 1 and sum(d == x for _, x in days) == 1:
            out[d] = _mins(on.pop())
    return out


def _untimed(line: str, tail: bool = False) -> list[tuple[str, str]]:
    """没写几点的特典：「【特典时间】下台后平特」「物贩时间:场内后特」「*演出后平特➕终特」→ [(平/终/前, 在哪)]。tail：前面写了上台几点。"""
    if m := (_LABELED.search(re.sub(r"^\s+", "", line)) if tail or line else None):
        if not (x := _KINDS.match(m[1])) or re.match(r"[\w]*(?:券|切)", x[2]):
            return []
    elif m := re.match(rf"\W*{_AFTER}\W{{0,2}}({_SORTED})\s*(?:[】\])]\s*:?|:)\s*(?:(?:{_HEART}\s*){{2,}}|演出(?:全部)?结束之?后).*$", line):  # 「终演后特典:❤️💙」「【终演后特典】演出结束后~」
        return [(_sorts(m[1]), "")]
    elif not (x := re.fullmatch(rf"\W*{_AFTER}\W{{0,2}}({_SORTED}(?:\W{{0,3}}[加和与及]?\W{{0,3}}{_SORTED})*)(\W*)", line)):
        return []
    kinds = list(dict.fromkeys(_sorts(k) for k in re.findall(_SORTED, x[1])))
    here = re.match(r"\W*(场[内外])", line[line.find(x[0]):] if m else line)
    return [(k, _spot_of(x[2]) or here[1] if len(kinds) == 1 and (here or _spot_of(x[2])) else "") for k in kinds]


def _bare_stage(v: list, on: dict[str, int]) -> list[list]:
    """一天赶两场，一场写了特典、另一场只写了几点上台：那一场也记下几点上台。"""
    had = {x[4] for x in v}
    return [[None, None, "", "", int(a)] for a, b in on.items() if int(a) not in had and b - int(a) <= 60 and all(abs(int(a) - h) >= 120 for h in had)] if len(on) == 2 and None not in had and len(had) == 1 else []


def only_on(v: list) -> bool:
    """只说了几点上台，没提特典。"""
    return v[0] is v[1] is None and not v[2] and not v[3]


_BARE_HALL = re.compile(r"\W*(?:聚一?场?)?([五六八568])(?:号?[馆场]|号)[里内]?\W*")


def _closer(new: str, old: str) -> str:
    """特典在哪听后说的；后说的只是前面那处的一个大概（「六号馆」「场外」对「聚六场D区」「场外D桌」），用写得细的。"""
    if not new or not old:
        return new or old
    a, b = _key(new), _key(old)
    if a != b and (b.endswith(a) or len(a) > 1 and a in b):
        return old
    num = lambda s: {x.translate(str.maketrans("五六八", "568")) for x in re.findall(r"(?:聚一?场?|(?<![\d一二三四五六七八九十]))([五六八568])(?=号馆|场)", s)}
    return old if (m := _BARE_HALL.fullmatch(new)) and num(old) == {m[1].translate(str.maketrans("五六八", "568"))} and len(b) > len(a) else new


def joined(new: list[list], old: list[list]) -> list[list]:
    """当天又发了一条「特典 16:10-18:10」：时间听新的，几点上台、在哪办，新的没写就用原来的；没提到的那一段照留。"""
    far = lambda v, rows: v[2] == "无" and v[4] is not None and (on := [o[4] for o in rows if o[4] is not None]) and all(abs(v[4] - a) >= 60 for a in on)  # 一天两场，没有特典的是另外那一场
    if none := [v for rows, rest in ((new, old), (old, new)) for v in rows if far(v, rest)]:
        rest = [[v for v in rows if v not in none] for rows in (new, old)]
        return [*joined(*rest)[:3], *none][:4]
    if old and new and any(v[2] == "无" for v in (*new, *old)):  # 说了这天没有特典、后来又写了时间，或者倒过来：听后发的
        return new if any(v[2] == "无" for v in new) or not all(map(only_on, new)) else old
    if old and new and all(map(only_on, new)):  # 后来的一条只说了几点上台：原来只有一场的，特典照旧，上台听新的
        return [[*o[:4], new[0][4]] for o in old] if len(new) == 1 and len({o[4] for o in old}) == 1 else old
    if old and new and all(map(only_on, old)):  # 特典那条没写几点上台的，用先前说的
        return [[*v[:4], old[0][4] if v[4] is None and len(old) == 1 else v[4]] for v in new]
    late, out = lambda v: v[1] or v[0] + 120, [list(v) for v in new]
    for o in old:
        same = next((v for v in out if v[2] == o[2] != "" or None in (v[0], o[0]) and "" in (v[2], o[2]) or None not in (v[0], o[0]) and v[0] < late(o) and o[0] < late(v)), None)
        if not same:
            out.append(o)
        elif same[0] is None and o[0] is not None:
            same[:2] = [o[0], same[1] or o[1]]
        if same:
            same[2:] = [_closer(x, y) if i == 1 else x if x not in ("", None) else y for i, (x, y) in enumerate(zip(same[2:], o[2:]))]
    return sorted(out, key=lambda v: (v[0] is None, v[0] or 0))[:4]


def pieces(x: dict | None) -> dict[str, dict]:
    """记着的某一天，是哪几条帖子拼出来的：{网址: {"at", "v", "z"}}。"""
    return {x.get("k", ""): {"at": x.get("at", ""), "v": x["v"], "z": x.get("z", {}), **({"cut": x["cut"]} if x.get("cut") else {}), **x.get("own", {})}, **x.get("more", {})} if x else {}


def _less_cut(rows: list[list], cut: list[str]) -> list[list]:
    """后来说了「终特取消」的那一段拿掉；几点上台照旧。"""
    left = [o for o in rows if o[2] not in cut]
    return left or [[None, None, "", "", a] for a in dict.fromkeys(o[4] for o in rows if o[4] is not None)]


def pieced(parts: dict[str, dict]) -> dict:
    """几条说的是同一天：听后发的，它没提到的从前面几条补。各条自己说了什么另外留着（own、more），哪条改了只换它那一份。"""
    line = sorted(parts.items(), key=lambda x: x[1]["at"], reverse=True)[:4]
    v, z = [], {}
    for _, x in reversed(line):
        v, z = joined(x["v"], _less_cut(v, x["cut"]) if x.get("cut") else v), {**z, **x["z"]}
    (k, x), more = line[0], dict(line[1:])
    return {"at": x["at"], "v": v if more else x["v"], "k": k, **({"cut": x["cut"]} if x.get("cut") else {}), **({"z": z} if z else {}), **({"own": {"v": x["v"], "z": x["z"]}, "more": more} if more else {})}


_KIN_HUES = {"💙": "蓝水青", "🩵": "蓝水青", "🩶": "灰银"}
_SNOW = {"🍀": "绿", "☘": "绿", "❄": "白水蓝", "☃": "白", "⛄": "白", "☁": "白", "🕊": "白", "🧊": "水蓝白"}  # 没登记过是谁的图标，看得出颜色的几种


def row_signs(text: str, crew: list[dict]) -> dict[str, str]:
    """官号的出席名单一行一位「❄️@莫莫_甲团」「🍧@琉璃_甲团」：图标就是她的。三位以上、各用各的才算 → {账号: 图标}。"""
    by, got = {_key(m["a"]): m["u"] for m in crew if m.get("a")}, {}
    for line in unicodedata.normalize("NFKC", text).replace("\ufe0f", "").split("\n"):
        m = re.search(r"(?<![\u200d\U0001f3fb-\U0001f3ff])([^\w\s@])[ \t]*@([\w·\-]+)[ \t]*$", line)
        if m and unicodedata.category(m[1]) == "So" and unicodedata.category(line[m.start() - 1:m.start()] or " ") != "So" and m[1] not in HEARTS and _key(m[2]) in by:
            got.setdefault(by[_key(m[2])], set()).add(m[1])
    one = {u: next(iter(x)) for u, x in got.items() if len(x) == 1}
    return one if 2 < len(one) == len(got) == len({*one.values()}) else {}


def finish(g: dict, crew: list[dict], now_in: set[str] = frozenset(), idle: set[str] = frozenset()) -> dict:
    """名单对到人：h 出席，x 缺席，q 说不准的，p 还没有账号的名字，g 飞行嘉宾，u 只上台、不参加特典的嘉宾，o 上台、特典却不在这个团的（写着在哪个团，没写是空的），n 一共几位，hue 顺便推出来的应援色。now_in 是官号写明现在在团的，idle 是那天还在暂休的。"""
    by = {m["u"]: m for m in crew}
    g = {**g, "guest": [*g.get("guest", ()), *(a for a in g["fly"] if _key(a) not in map(_key, g.get("guest", ())))]} if g.get("fly") else g
    if secret := [h for h in g.get("dots", ()) if h in "❓❔"]:  # 「🍐🍇🍊+❓」：还有一位没公开
        g = {**g, "dots": [h for h in g["dots"] if h not in secret], "more": g.get("more", 0) + len(secret)}
    full = [u for u in by if (not now_in or u in now_in or u in g.get("come", ())) and u not in idle]
    here, away, plus, hue_, left = [u for u in g.get("here", ()) if u in by], [u for u in g.get("away", ()) if u in by], [], {}, []
    for n in g.get("plus", ()):
        if few := [m["u"]] if (m := next((m for m in crew if norm_name(m.get("a") or "") == norm_name(n)), None) or _nick(n, crew)) else _short(n, crew) or _with_guests(n, crew, g.get("guest", ())):  # 听的时候还没有成员表，记下的是账号
            here += few
        else:
            plus.append(n)
    if len(plus) == 1 and len(cs := {_heart(h) for h in g.get("dots", ())} - {None}) == len(here) + 1 == len(g.get("dots", ())) and len(odd := cs - {by[u]["c"] for u in here}) == 1 and len(hit := [m["u"] for m in crew if m["c"] == next(iter(odd)) and m["u"] not in here]) == 1:  # 「卿牧💚 甲❤️ 乙💛」：别人都对上了，剩下的名字和剩下的颜色是同一位
        here, plus = [*here, *hit], []
    dots = g.get("dots", []) if len(here) + len(plus) < len(g.get("dots", ())) else []  # 名字前面的小心心只是点缀
    dots = list(dict.fromkeys(dots))
    signs = {h: hit[0] for h in dots if h not in HEARTS and len(hit := _whose_sign(h, crew)) == 1}  # 「🍐」是梨夏
    if signs:
        here += signs.values()
        dots = [h for h in dots if h not in signs]
        own = [m["u"] for m in crew if m["u"] not in here and any(x in m["n"] + m["r"] for v in _SIGNS.values() for x in v.split())]
        away += own if len(crew) - len(own) == len(here) + len(dots) else []  # 蓝莓有自己的 🫐，没写、人数又正好对上：她没来
    for h in dots:
        same = [m["u"] for m in crew if m["c"] and m["c"] == _heart(h)] or [m["u"] for m in crew if m.get("s") == h]
        if len(same) > 1 and len(few := [u for u in same if h in (by[u].get("s"), by[u].get("h")) or h in (by[u].get("k") or "")]) == 1:  # 成员表上一位是 🩷、一位是 💖
            here += [u for u in few if u not in here]
            continue
        if 1 < len(same) <= sum(_heart(x) == _heart(h) for x in dots):  # 「🩷💝」两种粉心、两位粉色成员：都来了
            here += [u for u in same if u not in here]
            continue
        if len(same) > 1 and h in HEARTS and len(few := [u for u in same if not by[u].get("s")]) == 1:  # 两位粉色，一位平常写 🍑：🩷 是另一位
            same = few
        same = same if len(same) < 2 else [u for u in same if u in full] if h in HEARTS else []  # 两位都是水色：看现在在团的是哪一位
        here.append(same[0]) if len(same) == 1 else left.append(h)
    for h in [h for h in left if h in _KIN_HUES and not any(m["c"] == HEARTS[h] for m in crew)]:  # 团里没有蓝色、只有一位水色：💙 就是她；没有灰色、只有一位银色：🩶 就是她
        if len(kin := [m["u"] for m in crew if m["c"] in _KIN_HUES[h] and m["u"] not in here and m["u"] not in away]) == 1:
            here += kin
            left.remove(h)
    icons = signs or len([1 for m in crew if m.get("s") in g.get("dots", ()) and m["u"] in here]) > 1
    for h in [h for h in left if h in "🍀☘" or icons and h in _SNOW]:  # 「🍀💜」：四叶草只会是绿色的那位； 「❄️🌻🔮💠」：别的图标都对上了，剩下的人里只有一位白色的，❄️ 是她
        if len(few := [m["u"] for m in crew if m["c"] in _SNOW[h] and m["u"] not in here and m["u"] not in away]) == 1:
            here += few
            left.remove(h)
    if icons and len(left) == 1 and left[0] not in HEARTS and len(few := [m["u"] for m in crew if not m.get("s") and m["u"] not in here and m["u"] not in away]) == 1 and len(here) > 2:  # 别的图标都认得，只剩一个图标、一位没有图标的人
        here, left = [*here, *few], []
    if left and not (plus or g.get("guest")) and not any(map(_heart, left)) and len(here) + len(left) == len(up := [u for u in full if u not in away]) > 2 and {*here} <= {*up}:  # 「参与成员:🧸❄️🕊️🎐」：不知道哪个图标是谁，现在在团的正好四位
        here, left = up, []
    if signs and all(m.get("s") for m in crew if m["u"] not in here and m["u"] not in away):  # 剩下的人都有自己的图标，那「🕷」是来飞行的
        odd, left = [h for h in left if h not in HEARTS], [h for h in left if h in HEARTS]
    else:
        odd = []
    blank = [m["u"] for m in crew if not m["c"] and m["u"] not in here and m["u"] not in away]
    if len(left) == len(blank) == 1:  # 只剩一个人、一颗心
        here += blank
        hue_ = {blank[0]: HEARTS[left[0]]} if left[0] in HEARTS else {}
        left = []
    here += [u for u in g.get("come", ()) if u in by and (here or plus)]  # 只说了不参加特典的，也上台
    more = left and all(h in HEARTS for h in left) and {*full} - {*away} <= {*here}  # 认识的都到了，还多出一颗心：是成员表上还没有的那一位，记着一共几人
    if g.get("all") or left and not more and len(here) + len(left) >= len(crew) - len(away) > 1 and (any(not _heart(h) for h in left) or all(not m["c"] or m["u"] in here or m["u"] in away for m in crew)) or away and not (here or plus or dots):  # 应援色知道、她那颗心又没写的，不算来
        here, left, rest = [u for u in by if (u in full or u in here) and u not in away], [], [u for u in by if u not in full]  # 写了「全员」：不在现役名单里的，来不来说不准
    else:
        rest = []
    gone = [u for u in g.get("gone", ()) if u in by]
    here, away = [u for u in dict.fromkeys(here) if u not in gone], [*away, *gone]
    kin = {_key(x) for u in here for m in (by[u],) for x in (m["a"], m["n"], m["r"], m["n"] + m["r"], *(m.get("k") or "").split("|"))} - {""}
    guest = [n for n in g.get("guest", ()) if _key(n) not in kin and not (n in g.get("fly", ()) and any(_key(by[u]["n"] + by[u]["r"]) in _key(n) or len(_key(n)) > 5 and _key(by[u]["a"]).startswith(_key(n)) for u in here))]  # 颜色点出来的、名单上写着的是同一位；公告里 @ 的是她改名前的账号
    maybe = [m["u"] for m in crew if m["u"] not in here and m["u"] not in away and (m["u"] in rest or m["u"] in g.get("maybe", ()) or left and (not m["c"] or m["c"] in {_heart(h) for h in left} or any(not _heart(h) for h in left)))]
    out = {"h": here, "x": [u for u in dict.fromkeys(away) if u not in here], "q": maybe, "p": plus, "g": guest, "n": len(here) + len(plus) + len(left) + len(odd) + g.get("more", 0) if left or here and (odd or g.get("more")) else 0, "w": _dress(g.get("wear") or ""), "hue": hue_, "u": [n for n in guest if n in g.get("mute", ())], "o": {u: t for u, t in g.get("else", {}).items() if u in by and u not in away and (u in here or not here) and t is not None}}
    return {k: v for k, v in out.items() if v}


def _date(m: re.Match, at: dt.datetime) -> dt.date | None:
    mon, day = int(m[1] or m[3]), int(m[2] or m[4])
    if (y := re.search(r"(?<!\d)(20\d\d)\s*[年./-]\s*$", m.string[:m.start(1 if m[1] else 3)])) and int(y[1]) < at.year - (at.month < 3):  # 「2025.12.22 初披露」是去年的事；年初常把年份写错，照算
        return None
    for y in (at.year, at.year + 1, at.year - 1):  # 元旦说的「12.31」是昨天
        try:
            if abs(((d := dt.date(y, mon, day)) - at.date()).days) < 180:
                return d
        except ValueError:
            pass
    return None


_NAMED_TAG = re.compile(rf"({_HEART})\s*([\w·]{{1,12}})\s*:?\s*@([\w·\-]+)")
_TAG = re.compile(rf"({_HEART})(?:\s*[(（]?[\u4e00-\u9fff]{{1,2}}色?[)）]?)?[^\w@\n]{{0,6}}(?:(?:研修生|微博|weibo)\s*[:：]?\s*)?@([\w·\-]+)", re.I)


_LABEL = re.compile(rf"(?<!副)(?:应援|担当|代表|印象|成员|[档檔]案(?:标识|標識|表示)|推し|メンバー)\s*(?:代表|应援|担当)?(?:色|颜色|花色|カラー)[\s】\]>》」|::·・—\-–=~是为]*[^\w\s]{{0,3}}?\s*(?:({_HEART})|([\u4e00-\u9fff]{{1,12}}))")
_ROLE = re.compile(rf"((?:(?![的是属我们])[\u4e00-\u9fff]){{0,4}}?[赤红粉橙橘黄绿青蓝水紫白黑灰银金棕桃銀紅綠黃藍]|薄荷|珊瑚珠?)(?:色?系?|色[^\w\s]{{1,3}}[\u4e00-\u9fff]{{0,4}})担(?:当|成员|研修|(?=\W|$))")
_HER_ROW = re.compile(rf"^\W*(?:[\u4e00-\u9fff]{{0,6}}色|colou?r|颜色)\s*:\s*(?:({_HEART})|([\u4e00-\u9fff]{{1,5}}))", re.I)  # 官号一条介绍一位：「秘聞等級色:🤍」「Color:❤️朱殷#B93A26」
_NOT_ME = re.compile(r"想[当做成]|一[天日]|今[天日]的|不是|曾|[前原]|毕业|喜欢|推|如果|假如|变成|临时|代班|哪|什么|双|恭喜|生日快乐|应该|适合")


_KANA = {"みどり": "绿", "みずいろ": "水色", "あおいろ": "蓝色", "きいろ": "黄色", "むらさき": "紫色", "ももいろ": "粉色", "ピンク": "粉色", "あかいろ": "红色", "オレンジ": "橙色", "しろいろ": "白色", "くろいろ": "黑色", "黒": "黑"}


def self_shade(p: dict, me: dict, crew: list[dict]) -> str:
    """她自己写的：「应援色:银白色」「@某某团 的红色担当」。说别人的、说笑的不算；一条里写了几种的也不算。"""
    if p.get("via"):
        return ""
    text, got = re.sub("|".join(_KANA), lambda m: _KANA[m[0]], unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "")), set()
    others = [x for m in crew if m["u"] != me["u"] for x in (_key(m["n"]), _key(m["r"])) if len(x) > 1 and x not in _key(me["a"])]
    for line in text.split("\n"):
        if any(x in _key(line) for x in others) or re.match(r"\W*[元前原旧曾]\S{0,2}\W*@|.*飞行", line):  # 以前那个团、客串那个团的颜色
            continue
        line = line.translate(_FAN_TI)  # 「應援色:緑💚」
        if re.fullmatch(r"\W*🎨\W*", line) and len(hearts := set(re.findall(_HEART, line))) == 1:  # 「🎨🐥🐣💛」
            got.add(HEARTS[hearts.pop()])
        for m in _LABEL.finditer(line):
            word = m[2] or ""
            got.add(HEARTS[m[1]] if m[1] else next((c for n in range(len(word), 0, -1) if (c := hue(word[:n]))), ""))
        for m in _ROLE.finditer(line):
            front, after = line[:m.start()], line[m.end():m.end() + 6]
            called_me = any(len(x) > 1 and x in _key(line) for x in (_key(me["n"]), _key(me["r"])))
            if not _NOT_ME.search(re.sub(r"@\S+", " ", front)[-12:] + m[1]) and not re.match(r"称号|就好|的话|吗|哪|\W*(?:生日|毕业)", after) and (called_me or re.search(r"@[^\s@]{2,40}\W{0,3}(?:所属|旗下|成员)?\W{0,3}的?\W{0,3}$|@\S+.{0,10}也是$|(?:所属|我是|我们的?|队内|来自\S{0,20}的?|本人)\W{0,3}的?$|我是[^\s,。]{2,20}的$|\w\s*[/|]\s*$", front) or len(k := _key(re.split(r"\W", front.strip())[-1])) > 3 and k in _key(me["a"]) or len(re.sub(r"\W", "", line)) <= 10 or not re.search(r"\w", front) and HEARTS.get(after[:1]) == hue(m[1])):
                got.add(hue(m[1]))
    got.discard("")
    return got.pop() if len(got) == 1 else ""


_LOOSE = {"💕", "💖", "💗", "❤", "♥"}  # 平常也拿来点缀，单独一颗不算数


def listed(text: str, crew: list[dict]) -> dict[str, tuple[str, bool]]:
    """官号的成员表：「💜-皇帝-甲」「🔮@乙 占星师💛」「出席成员:🩷丙、❤丁」「@戊 奶油黄💛」。
    一段里正好一位成员、一种颜色才算 → {账号: (颜色, 这颗心是不是紧挨着名字)}。前后写得不一样的不要。"""
    out: dict[str, set] = {}
    near: dict[str, bool] = {}
    names = [(m["a"], {x for x in (_key(m["a"]), _key(m["n"]), _key(m["r"])) if len(x) > 1}) for m in crew]
    for line in text.split("\n"):
        if re.search(r"飞行|嘉宾|生日快乐|毕业", line):
            continue
        for seg in re.split(r"[、,，/;；]", line):
            k = _key(seg)
            who = [a for a, xs in names if any(x in k for x in xs)]
            hearts = re.findall(_HEART, seg)
            kinds = {HEARTS[h] for h in hearts}
            if len(who) > 1 and len(hearts) == len(who):  # 「❤甲 💙乙」一颗心一个名字挨着排，或者几颗心排在前面、几个 @ 排在后面
                at = sorted((min(i for x in xs if (i := _spot(seg, x)) >= 0), a) for a, xs in names if a in who and any(_spot(seg, x) >= 0 for x in xs))
                if len(at) == len(who):
                    for (_, a), h in zip(at, hearts):
                        out.setdefault(a, set()).add(HEARTS[h])
                continue
            if len(who) != 1 or len(kinds) > 1:
                continue
            c = kinds.pop() if kinds else hue(next(iter(re.findall(r"[【(（]([\u4e00-\u9fff]{1,4})色[】)）]", seg)), ""))
            if c:
                out.setdefault(who[0], set()).add(c)
                near[who[0]] = bool(hearts) and not set(hearts) & _LOOSE and len(re.sub(r"@\S+|\W", "", seg)) <= 16
    return {a: (cs.pop(), near.get(a, False)) for a, cs in out.items() if len(cs) == 1}


def tint(w: str) -> str:
    """「湖水绿」「百合白」：不认识的叫法，看最后那个字。"""
    return hue(w) or next((c for n in range(1, len(w)) if (c := hue(w[-n:]))), "")


def bio_shade(bio: str, me: dict, crew: list[dict], other=lambda s: False) -> str:
    """她简介里写的「某某团白色担当」「❤️担」「这里是甲💙」。那一段写着别的团（other）的不算；写了几种的不算。"""
    text, got = re.sub("|".join(_KANA), lambda m: _KANA[m[0]], unicodedata.normalize("NFKC", bio or "").replace("\ufe0f", "")), set()
    for part in re.split(r"[\n|丨]|/{2,}|(?<=\S)\s{2,}", text):
        if other(part) or re.search("飞行|客串|兼任", part):
            continue
        got |= {tint(m[1]) for m in _ROLE.finditer(part) if not _NOT_ME.search(part[max(0, m.start() - 6):m.start()] + m[1])}
        got |= {HEARTS[h] for h in re.findall(rf"(?<![推单])({_HEART})\s*担(?=当|\W|$)", part)}
        got |= {tint(w) for w in re.findall(r"([\u4e00-\u9fff]{1,4})色[\u4e00-\u9fff]{0,3}担当", part) if not _NOT_ME.search(w)} if not got - {""} else set()  # 「橙色小丑担当」「紫苑色担当」
        if len(tag := re.split(r"[_\-]", unicodedata.normalize("NFKC", me.get("a") or ""))[-1]) > 3:  # 账号「言沐_某某团」，简介「某某团青🩵」
            got |= {tint(w) for w in re.findall(rf"{re.escape(tag)}\s*([\u4e00-\u9fff]{{1,3}})\s*{_HEART}(?!\s*{_HEART})", part, re.I)}
        got |= {tint(w) for w in re.findall(r"(?:代表|应援|担当)色\s*[:是为]\s*([\u4e00-\u9fff]{2,4})(?=\W|$)", part)} if not got - {""} else set()  # 「代表色是百合白」
    got.discard("")
    return got.pop() if len(got) == 1 else "" if got or other(text) else self_shade({"text": text}, me, crew) or signed("\n".join(l for l in text.split("\n") if re.search("我是|这里|叫我", l)), me)


def signed(text: str, me: dict) -> str:
    """她自我介绍里挨着自己名字的那颗心：「💙姓名:乌贼Ika」「这里是kozue💙」「可以叫我pp🤍」。"""
    names, got = {x for x in (_key(me["n"]), _key(me["r"])) if len(x) > 1}, set()
    for line in text.split("\n"):
        if len(line) > 60 or not (any(x in _key(line) for x in names) and re.search(r"我是|这里是?|叫我|name|姓名|名[字称]|担当|所属|^\W*\S{2,16}\W*$", line, re.I)):
            continue
        hearts = set(re.findall(_HEART, line))
        if len(hearts) == 1 and not hearts & {"💕", "💖"}:
            got.add(HEARTS[hearts.pop()])
    return got.pop() if len(got) == 1 else ""


def _spot(raw: str, x: str) -> int:
    """归一化后的名字 x 在原文的第几个字。"""
    at = [i for i, c in enumerate(raw) for _ in _key(c)]
    j = _key(raw).find(x)
    return at[j] if 0 <= j < len(at) else -1


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKC", s).lower()


_TINTED = re.compile(r"(?:应援|担当|代表|印象|成员)\s*(?:代表|应援|担当)?(?:色|颜色|カラー)\s*[】\])》」|:]\s*(.+)$")


def carded(p: dict, crew: list[dict], home: str) -> tuple[str, str] | None:
    """官号单独介绍一位的资料卡：「名字:甲 / 代表色:Sky Blue 水色🩵」→ (她的 uid, 颜色)。一条里说到两位、写了两种颜色的不算。"""
    if str(p["uid"]) != home or p.get("via") or p.get("said"):
        return None
    lines = unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "").split("\n")
    said = [m[1] for l in lines if (m := _TINTED.search(l))]
    if len(said) != 1 or re.search(r"飞行|兼任|支援|限定|毕业|卒业|[变更]更", p["text"]):
        return None
    names = {_key(m[1]) for l in lines if (m := re.search(r"(?i)(?:^|[\W_])(?:名字|姓名|艺名|昵称|成员名|(?<![a-z])name)\s*[】\])》」|:]\s*([^\n@#]{1,20}?)\s*(?:@.*)?$", l))} - {""}
    ats = {_key(a) for a in re.findall(r"@([\w·\-]+)", "\n".join(lines))}
    her = {m["u"] for m in crew if _key(m["a"]) in ats or names & {_key(x) for x in (m["n"], m["r"], m["n"] + m["r"], m["r"] + m["n"]) if x}}
    word, beat = "".join(re.findall(r"[\u4e00-\u9fff]+", said[0])), {HEARTS[h] for h in re.findall(_HEART, said[0])}
    c = tint(word) if word else ""
    c = c or (beat.pop() if len(beat) == 1 else "")
    return (her.pop(), c) if len(her) == 1 and len(names) < 2 and c else None


_REPAINT = re.compile(rf"(?:变更|更换|更改|调整|改|换)(?:为|成|至|到)[ \t]*(?:({_HEART})\ufe0f?|[浅淡深]?([赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]|[\u4e00-\u9fff]{{1,3}}(?=色))色?)[ \t]*(?:担当|应援色|代表色)")


def repainted(p: dict, crew: list[dict], home: str) -> dict[str, str]:
    """官号写的「即日起莫莫将变更为💚担当」「莫莫的应援色由白色更换为绿色担当」：{她的 uid: 新颜色}。一句里说到一位、一种颜色的才算；写着以后哪天才换的，到那天再说。"""
    out = {}
    if str(p["uid"]) != home or p.get("via") or p.get("said"):
        return out
    for line in unicodedata.normalize("NFKC", p["text"]).split("\n"):
        for m in _REPAINT.finditer(line):
            before = re.split(r"[。;；!！]", line[:m.start()])[-1]
            if any((d := _date(x, p["at"])) and d > p["at"].date() for x in _DAY.finditer(before)):
                continue
            hers = {x["u"] for x in crew if any(len(_key(k)) > 1 and _key(k) in _key(before) for k in (x["n"], x["n"] + x["r"], x["a"]))}
            if len(hers) == 1 and (c := HEARTS[m[1]] if m[1] else tint(m[2])):
                out[hers.pop()] = c
    return out


def _ranks(text: str) -> list[tuple[str, str]]:
    """「🩷❤🩵💚 / 成员: / @甲 @乙 / @丙 @丁」：几颗心、几个 @，一样多就按顺序对上。"""
    lines, out = [l.strip() for l in text.split("\n") if l.strip()], []
    for i, l in enumerate(lines):
        hearts = re.findall(_HEART, l)
        if len(hearts) < 3 or len(set(hearts)) < len(hearts) or re.search(r"\w", re.sub(r"^\W*(?:出席)?成员\s*:?", "", l)):
            continue
        ats, j = [], i + 1 + bool(re.fullmatch(r"\W*\w{0,2}成员\w{0,2}\W*", (lines + [""])[i + 1] if i + 1 < len(lines) else ""))
        while j < len(lines) and (got := re.findall(r"@([\w·\-]+)", lines[j])) and not re.sub(r"@[\w·\-]+|\W", "", lines[j]):
            ats, j = ats + got, j + 1
        if len(ats) == len(hearts):
            out += [(a, HEARTS[h]) for a, h in zip(ats, hearts)]
    return out


def shades(p: dict, crew: list[dict], home: str) -> list[tuple[str, str, int]]:
    """一条微博里，谁是什么颜色：(账号, 颜色, 几票)。官号和本人写的算三票。"""
    text = _unlogo(unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", ""))
    n = 3 if str(p["uid"]) == home or any(m["u"] == str(p["uid"]) for m in crew) else 1
    by = {_key(m["a"]): m["a"] for m in crew}
    tags = _TAG.findall(text)
    out = [(by.get(_key(a), a), HEARTS[h], n) for h, a in tags] if len({h for h, _ in tags}) > 1 or n > 1 else [(by.get(_key(a), a), HEARTS[h], 1) for h, a in tags if h not in "❤♥"]  # 单独一颗红心多半只是喜欢
    if len(out) == 1 and n > 1 and str(p["uid"]) != home and _key(tags[0][1]) != next((_key(m["a"]) for m in crew if m["u"] == str(p["uid"])), ""):
        out = [(a, c, 1) for a, c, _ in out]  # 队友随手点名：「🩷🤍@乙」
    if n == 3 and (rows := _ranks(text)):
        out += [(by.get(_key(a), a), c, 3) for a, c in rows]
    named = _NAMED_TAG.findall(text)
    if len({x[0] for x in named}) > 1:  # 「💙TOTO@TOTO-某某团」，一行一位，各有各的颜色
        out += [(by.get(_key(a), a), HEARTS[h], n) for h, x, a in named if len(_key(x)) > 1 and _key(x) in _key(a)]
    ours = {a: c for a, c, _ in out if _key(a) in by}
    if len(ours) > 2 and len(set(ours.values())) == len(ours):  # 把一个团三位以上排在一起，一人一个颜色：这是成员表，不是随手点缀
        out = [(a, c, 3 if a in ours else k) for a, c, k in out]
    me = next((m for m in crew if m["u"] == str(p["uid"])), None)
    if me and (c := self_shade(p, me, crew) or not p.get("via") and signed(text, me)):
        out.append((me["a"], c, 3))  # 自我介绍里写的「应援色:🤍」
    for line in text.split("\n") if n == 3 else ():  # 成员表一行一位：「🌈小染,生日3.31,应援色:丁香紫(A182D8)@小染_某团」
        if len(ats := re.findall(r"@([\w·\-]+)", line)) == len(said := _LABEL.findall(line)) == 1 and _key(ats[0]) in by and (c := HEARTS[said[0][0]] if said[0][0] else tint(said[0][1])):
            out.append((by[_key(ats[0])], c, 3))
    for line in text.split("\n") if not me else ():  # 「今天是紫色担当@甲 的生日」
        who, said = [m["a"] for m in crew if re.search(rf"@{re.escape(_plain(m['a']))}(?![\w-])", _plain(line))], [m for m in _ROLE.finditer(line) if "担当" in m[0]]
        if len(who) == len(said) == 1 and line.count("@") < 3 and not _NOT_ME.search(line[max(0, said[0].start() - 6):said[0].end()]) and (c := hue(said[0][1])):
            out.append((who[0], c, 3))
    if str(p["uid"]) == home and not p.get("via") and (one := introduced(p["text"])) and one[1]:  # 官号一条介绍一位，写了「担当色:紫色」
        out = [*((a, c, 1) for a, c, _ in out if _key(a) != _key(one[0])), (by.get(_key(one[0]), one[0]), one[1], 3)]
    ats = {by.get(_key(a)) for a in re.findall(r"@([\w·\-]+)", text) if not _OFFICIAL.search(a) and not _STAFF.search(a)}
    if str(p["uid"]) == home and not p.get("via") and len(ats) == 1 and None not in ats and len(rows := [m for l in text.split("\n") if (m := _HER_ROW.match(l))]) == 1 and (c := HEARTS[rows[0][1]] if rows[0][1] else tint(rows[0][2])) and (one := (ats.pop(), c, 3)) not in out:
        out.append(one)
    if n < 3 and not p.get("via") and not _OFFICIAL.search(p.get("author") or "") and len(hers := {by[k] for a in re.findall(r"@([\w·\-]+)", text) if (k := _key(a)) in by}) == 1 and sum(bool(re.search(k, text, re.I)) for k in ("生日|诞生日", "星座|mbti", "家乡|身高|昵称|姓名|名字|粉丝名")) > 1 \
            and len(tints := {HEARTS[h] if h else tint(w) for h, w in _LABEL.findall(text)}) == 1 and "" not in tints:  # 应援会写的成员资料卡：「生日… 星座… 微博:@某团-甲 应援色:粉色」
        out.append((hers.pop(), tints.pop(), 3))
    seen = {a for a, _, _ in out}
    table = {a: x for a, x in listed(text, crew).items() if a not in seen} if len(crew) > 1 else {}
    kinds, official = [c for c, _ in table.values()], str(p["uid"]) == home
    if len(kinds) > (1 if official else 2) and len(set(kinds)) >= len(kinds) - (len(kinds) > 3):  # 一人一种颜色，是成员表
        out += [(a, c, 3) for a, (c, _) in table.items()]
    elif len(table) == 1 and official:  # 官号一条只介绍一位
        (a, (c, close)), = table.items()
        said = {next((x for i in range(len(w), 0, -1) if (x := hue(w[:i]))), "") if w else HEARTS[h] for h, w in _LABEL.findall(text)}
        out += [(a, c, 3 if said == {c} else 2)] if close else []
    for m in crew if "担" in text or n > 1 and re.search(_HEART, text) else ():
        for name in {m["n"], m["r"]} - {""}:
            x = re.escape(name)
            if len(name) > 1 and (z := re.search(rf"({_C})色?系?[^\s担的,，。赤红粉橙橘黄绿青蓝紫白黑灰]{{0,6}}?担当[\W_]{{0,3}}(?:的|是)?(?:{x})|(?:{x})[^\n,，。@]{{0,12}}?({_C})色?担", text, re.I)) and (c := hue(z[1] or z[2])) and not re.search(r"想[当做成]|不是|如果|假如|变成|临时|代班", text[max(0, z.start() - 5):z.end()]):
                out.append((m["a"], c, n + 1))
                break
            if n > 1 and len(name) > 1 and (z := re.search(rf"(?:{x})(?:{re.escape(m['r'] or m['n'])})?\s*({_HEART})(?!{_HEART})", text, re.I)):
                out.append((m["a"], HEARTS[z[1]], 1))
                break
    return out


_LEAVE = re.compile(r"(?:毕业|畢業|卒业|卒業)\s*(?:典礼|公演|演出|live|sp(?![a-z])|专场|公告|通知|仪式|式)|(?:生日|生诞|生誕)\W{0,2}(?:既|即|兼|暨|及|x)?\W{0,2}(?:毕业|卒业)|关于[^\n]{0,24}(?:毕业|卒业|退团|离队|脱退)|(?:即日起|正式)[^\n]{0,16}(?:毕业|卒业|退团|离队|退出|脱退)|即日起?[^\n,，。]{0,40}(?:退团|离队|脱退|除名|解约)|成员[ \t]*(?:脱退|退团|离队|除名|解约)(?:处理)?[ \t]*(?:公告|通知|通告|声明|说明)|关于[^\n]{0,24}(?:除名|解约|解除(?:合约|合同|签约))|不再具备[^\n,，。]{0,12}成员(?:身份|资格)|(?:将|决定)(?:于|在|从)[^\n]{0,24}(?:毕业|卒业|退团|离队|脱退)|结束[^\n,，。]{0,24}(?:兼任|飞行|支援(?:成员|活动)|研修)|研修期?(?:终了|結束|结束)|不再(?:担任|作为|是)[^\n,，。]{0,16}成员|(?:将|决定|正式)[^\n。]{0,40}(?:移籍|转籍)", re.I)

_FOLD = re.compile(r"(?:正式|并|将|决定|宣布|即日起)[^\n。!！,，]{0,14}解散(?!后|的|以前)|(?:终止|停止|结束)(?:现体制|现行体制|现体制的?|现行体制的?|团体|全部|一切)[^\n。!！,，]{0,6}(?:活动|演出|运营)|结束现行?体制|现体制(?:正式)?(?:终了|結束|结束)|(?:正式|将|决定|[于在])[^\n。!！,，]{0,14}全(?:员|体(?:成员)?)(?:毕业|畢業|卒业|卒業)(?!后|後|的|以前|公告|通知)")
_ENDS = re.compile(r"毕业|畢業|卒业|卒業|移籍|转籍|不再(?:担任|作为|是)[^\n,，。]{0,16}成员|结束研修|研修期?(?:终了|結束|结束)|结束[^\n,，。]{0,20}支援成员")
_NOTICE = re.compile(r"公告|通知|声明|告知|毕业|畢業|卒业|卒業|解散|暂休|休止")


_FADE = re.compile(r"将[^\n。!！,，]{0,24}(?:画上[^\n。,，]{0,6}(?:句[点號号]|休止符)|落下帷幕|正式落幕|迎来终[点章])")


def folding(p: dict) -> str:
    """「某团将在1月17日封箱演出结束后停止现体制活动」「将于1月1日进行最后一场演出并解散」：全团到哪天为止。换新体制继续的、各人去向不同的不算。"""
    text = unicodedata.normalize("NFKC", p["text"])
    if re.search(r"新体制|继续(?:活动|前行|以)|重新出发|移籍|转籍", text):  # 写了各人去向的，按各人的来
        return ""
    for line in text.split("\n"):
        for s in re.split(r"(?<=[。!！])", line):
            if not (_FOLD.search(s) or (m := _FADE.search(s)) and _key(s[:m.start()]).endswith(tuple(sides(p.get("author") or "")))) or re.search(r"特典券|退款|邮寄|兑换|(?<!全员)(?<!全体)(?<!全体成员)毕业|畢業|卒业|卒業|退团|离队|退出|暂休|休养|(?<!全体)(?<!全)(?<!所有)(?<!所有现役)(?<!全体现役)成员\s*@?[^\s,，]{1,16}?[^,，]{0,30}(?:因|将)", s):
                continue  # 「某某将从某团毕业，结束团体偶像活动」：说的是一个人
            days = [d for m in _DAY.finditer(s) if (d := _date(m, p["at"]))] or re.search("当[日天]|届时", s) and [d for m in _DAY.finditer(line) if (d := _date(m, p["at"]))]
            if days and max(days) >= p["at"].date():
                return max(days).isoformat()
    return ""


def unwrap(lines: list[str]) -> str:
    """图上读出来的字：一句话排成了几行的接回一行。"""
    size = lambda l: sum(1 if c.isascii() else 2 for c in l)  # 汉字占两格：「TENKI 支援成员 Asano 将于 2027 年 1 月」字多，其实不比别的行长
    out, wide = "", max(map(size, lines), default=0)
    for l in lines:
        out += l + ("" if size(l) >= 0.75 * wide and not re.search(r"[。!！:：;；]\s*$", l) or re.search(r"[,，、]\s*$", l) else "\n")
    return re.sub(r"(?<=\d) +(?=[年月日])|(?<=[年月]) +(?=\d)", "", out)


_TURN = re.compile(r"(?:毕业|畢業|卒业|卒業|(?:退出|离队)[^\s,，。;；]{0,20})(?:[\s,，;；、]|并|且|以?后续?|之后|今后|将|会|继续|仍|改)*(?:以|作为|转为|转成|改为|变更为|成为)\s*(飞行|支援|兼任)(?:成员|(?=身份|的?形式))")  # 中间换了人、换了话题的不算


def turned(p: dict, crew: list[dict]) -> dict[str, str]:
    """「依诺即日起从某团毕业，以飞行成员身份参与后续演出」：人还来，只是换了身份。{uid: 哪一种}"""
    return {u: m[1] for line in unicodedata.normalize("NFKC", p["text"]).split("\n") if (m := _TURN.search(line)) for u in _leaving(line, crew)}


_UNSET = re.compile(r"(?:毕业|畢業|卒业|卒業|退团|离队)[^\n]{0,24}?(?:日期|时间|日子|日程)[^\n]{0,24}?(?:(?:暂时?|尚|还)?未(?:能)?(?:最终)?(?:确定|敲定|定|公布|公开)|待[定公]|另行(?:公告|公布|通知)|无法确定)")  # 「具体的毕业日期暂未确定」；「毕业周边另行公告」说的不是日子


@in_time(dict)
def leavers(p: dict, crew: list[dict], home: str) -> dict[str, str]:
    """「飘飘Fuwari生日毕业典礼」「关于成员某某毕业的通知」：谁、哪天毕业的，{uid: 日期}。还没到的那天也先记下。"""
    text, out, last = unicodedata.normalize("NFKC", p["text"]), {}, {}
    said = lambda s: [d for c in re.split(r"[。;；!！]", s) if not re.search(r"特典券|退款|退换|邮寄|兑换|补差|到付", c) for m in _DAY.finditer(c) if not re.match(r"\s*(?:r\b|元|rmb|¥)", c[m.end():], re.I) and (d := _date(m, p["at"]))]  # 特典券用到哪天，不是毕业那天；「将于1月2日毕业。请尽量于本场完成兑换」只有后一句不算
    days = [d for s in text.split("\n") for d in said(s)]
    names = lambda m: "|".join(re.escape(x) for x in {m["n"] + m["r"], m["n"], m["r"]} if len(_key(x)) > 1)
    when = {m["u"]: max(d) - dt.timedelta(days=bool(re.search(r"起(?:正式)?(?:移籍|转籍)", s))) for s in text.split("\n") if _ENDS.search(s) and (d := said(s)) for m in crew if names(m) and re.search(names(m), s, re.I)}  # 一条里写了几位，各有各的日子：以写着她的那一行为准
    day = None
    for s in text.split("\n") if when or len(days) > 1 else ():  # 后面还列着剩下几场谁来：「2027年1月17日」下一行「甲/乙/丙」，最后一场也在的，到那天为止
        if d := [x if x > p["at"].date() - dt.timedelta(days=300) else x + dt.timedelta(days=365) for x in said(s)]:  # 十二月写的「2026年1月17日」，说的是下个月
            day = max(d) if len(re.sub(r"[\W\d年月日]", "", s)) < 14 else None
        elif not re.search(r"\w", s):
            day = None
        elif day:
            last.update({m["u"]: max(day, last.get(m["u"], day)) for m in crew if names(m) and re.search(names(m), s, re.I)})
    unset = [s for s in re.split(r"\n|[。;；!！](?!\s*\()", text) if _UNSET.search(s) and not re.search("即日|[今本][日天]", text)]  # 还没定哪天的
    sure = any(said(s) for s in text.split("\n") if _ENDS.search(s) or re.search("最[后後终終]", s))  # 那一行说的就是最后一天；后面附的近期行程不算
    moving = {m["u"] for s in text.split("\n") if re.search("移籍|转籍", s) for m in crew if names(m) and re.search(names(m), s, re.I)}  # 1月4日起去别的团，1月17日那场还在名单上：到那一场为止
    end = lambda u: (u in moving and u in when and max(when[u], last.get(u, when[u])) or when.get(u) or last.get(u) or (p["at"].date() if when else max(days, default=p["at"].date()))).isoformat()
    ours, cut = str(p["uid"]) == home, bool(days and re.search(r"(?:\.{3}|…)\s*全文\s*$", text))  # 还没展开：「1.16 i ...全文」后面多半还有几天
    fold = folding(p) if ours else ""
    if fold:
        out = {m["u"]: fold for m in crew}
    if not days and not ours or not _LEAVE.search(text):
        return out
    for line in text.split("\n"):
        if ours and (to := re.search(r"(?:移籍|转籍)[至到去\s]*@?([^\s,，。;；]{2,30})", line)) and ("本团" in to[1] or any(len(n) > 1 and n in _key(to[1]) for n in sides(p["author"]))):
            continue  # 「某某从别的团移籍至本团」：是来，不是走
        if ours and (gone := _leaving(line, crew)):
            here = [d for m in _DAY.finditer(line) if (d := _date(m, p["at"]))] if re.search("兼任|飞行|支援", line) else []  # 「12月31日演出后结束在某团的兼任」
            out.update({u: max(here).isoformat() if here else end(u) for u in gone})
            continue
        for m in crew if re.search(r"毕业|畢業|卒业|卒業|退团|离队", line) else ():
            name = names(m)
            if name and (re.search(rf"(?:{name})[^\n,，。、!！和与]{{0,12}}?(?:毕业|畢業|卒业|卒業|退团|离队)(?!快乐|后|後)", line, re.I) and not re.search(rf"(?:{name})[^\n]{{0,12}}?(?:大学|高中|出席|参加|助演)", line, re.I)):
                out[m["u"]] = end(m["u"])
    stay = turned(p, crew) if ours else {}
    return {u: d for u, d in out.items() if u not in stay and not (cut and not fold and u not in when) and (fold or u in when or not unset or (sure or u in last) and not any(re.search(names(m), s, re.I) for m in crew if m["u"] == u and names(m) for s in unset))}  # 不拿发帖那天、别人的那天当她的毕业日


def undated(p: dict, crew: list[dict]) -> set[str]:
    """官号的公告写明了她要毕业、哪天还没定：「举办毕业SP。(日期暂时未定)」。没展开的不算。"""
    text = unicodedata.normalize("NFKC", p["text"])
    if not re.search(r"关于[^\n]{0,40}(?:毕业|退团|离队)的(?:通知|公告|通告)", text) or not _UNSET.search(text) or re.search(r"(?:\.{3}|…)\s*全文\s*$", text):
        return set()
    return {u for line in text.split("\n") for u in _leaving(line, crew)}


_HER_LAST = re.compile(r"[(\[【「]\s*([^()\[\]【】「」\n]{1,20}?)\s*的?\s*(?:最[终後后終]一?[场次]|终场|毕业场)\s*[)\]】」]")
_GOES_ON = re.compile(rf"\(\s*(?:将?[于在])?\s*({_DAY.pattern})\s*[日号]?\s*(?:正式|将)?(?:毕业|畢業|卒业|卒業)\s*\)")  # 成员名单上「💿@甲甲 (1.17毕业)」


def last_show(p: dict, crew: list[dict]) -> dict[str, str]:
    """官号的行程里、名单后面括号写着「(某某最终场)」「(💙某某终场)」：那天是她的最后一场，{uid: 日期}。"""
    text, day, out = unicodedata.normalize("NFKC", p["text"]), None, {}
    for line in text.split("\n"):
        if when := [d for m in _DAY.finditer(line) if (d := _date(m, p["at"]))]:
            day = max(when)
        for m in _HER_LAST.finditer(line) if day else ():
            name = _key(re.sub(rf"{_HEART}|\ufe0f", "", m[1]))
            tint = _heart(h[0]) if not name and (h := re.search(_HEART, m[1])) else ""
            who = [x["u"] for x in crew if name and name in {_key(x["n"]), _key(x["r"]), _key(x["n"] + x["r"]), _key(x["a"])} or tint and x["c"] == tint]
            if len(who) == 1:
                out[who[0]] = day.isoformat()
        for m in _GOES_ON.finditer(line):
            head = _key(line[:m.start()])
            who = [x["u"] for x in crew if any(len(_key(n)) > 1 and _key(n) in head for n in (x["a"], x["n"], x["n"] + x["r"]))]
            if len(who) == 1 and (d := _date(_DAY.search(m[1]), p["at"])):
                out[who[0]] = d.isoformat()
    return out


def _leaving(line: str, crew: list[dict]) -> list[str]:
    """公告里的一句话说的是谁：「成员@甲 、成员@乙 将于8月29日……正式从某团毕业」「成员丙和丁，因个人原因，即日起退出」。只认离「毕业」最近的那几位。"""
    out, spot = [], []
    for m in crew:
        name = "|".join([rf"@?{re.escape(unicodedata.normalize('NFKC', m['a']))}(?![\w-])", *(rf"(?<![a-z]){re.escape(x)}(?![a-z])" for x in sorted({m["n"] + m["r"], m["n"], m["r"]}, key=len, reverse=True) if len(_key(x)) > 1)])
        spot += [(x.start(), x.end(), m["u"]) for x in re.finditer(name, line, re.I)]
    for end in re.finditer(r"(?:毕业|畢業|卒业|卒業|退团|离队|退出|脱退)(?!快乐|后|後|的|照|季)|不再(?:担任|作为|是)[^\n,，。]{0,16}成员|解除[^\n,，。]{0,30}合作|(?<!未)(?:除名|解约|解除[^\n,，。]{0,8}(?:合约|合同|签约))(?!金|后|的(?!公告|通知|通告|声明|决定))|结束[^\n,，。]{0,20}(?:兼任|飞行|支援|研修)|研修期?(?:终了|結束|结束)|(?:移籍|转籍)(?!后|後|的|公告|通知|通告|以来|快乐|不|并|\W*$)", line):
        at = None
        if end[0][:2] == "解除" and "合作" in end[0]:  # 「即日起解除与成员@某某的合作」：说的是中间那一位
            out += [u for a, b, u in spot if end.start() < a and b < end.end()]
            continue
        for a, b, u in sorted((x for x in spot if x[1] <= end.start()), key=lambda x: -x[1]):
            if at is None:
                gap = re.sub(r"^(?:[\s、,，和与及&/]*(?:成员|\S{1,3}担当)?\s*@[\w·\-]+)+", "", line[b:end.start()])  # 一起毕业的另一位，还没收进来
                gap = re.sub(r"(?:公司|事务所|团队|运营组?|我们)?(?:充分|十分|完全)?(?:理解|尊重|支持|听取|征得|征求)(?:并(?:且)?(?:理解|尊重|支持))?(?:了?)(?:该|其|各位)?成员[^,，。;；@]{0,12}[,，]?|(?:公司|事务所|团队|运营组?|我们)?[和与同跟]成员(?:本人|们)?(?=[^,，。;；@]{0,14}(?:商|沟通|讨论|协|交流|谈))", "", gap)  # 「公司理解并尊重成员的意愿,运营组和成员经过多次商讨,将于1.24毕业」：没有说到别人
                if len(gap) > 70 or re.search(r"成员|@|大学|高中|学校|参加|助演|[。!！]", gap) or not re.search(r"因|由于|经|决定|将|于|即日|正式|兼任|不再(?:担任|作为|是)", line):
                    break
            elif b > at or not re.fullmatch(r"[\s、,，和与及&/]*(?:成员|以及)?[\s@]*", line[b:at]):
                if b > at:
                    continue  # 同一处认了两遍：账号和名字
                break
            at = a
            out.append(u)
    return out


_PLAIN_ICON = "☀✨🌟💫🎂🎉🎊🎈🎀🎁🔥📢📣🎤🎙🔔🎵🎶➕👩🎄📖☁💃✈🛫🛩🆕📌📍📸📷"  # 谁都爱用的点缀，不是哪一位的图标
_EMBLEM = tuple(re.compile(x) for x in (
    r"([^\w\s@#])[ \t]*[^\s\W]{0,4}[ \t]*[&、]?[ \t]*(?<![\u4e00-\u9fff])(?:[浅淡深]?[赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]色)担当",  # 「✖️ 乘号&橙色担当」
    r"[赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]色?[^\s@,，。:]{0,4}?([^\w\s@#,，。:、&/|()\[\]【】「」!！~～*+\-])[^\s@,，。:]{0,4}?担当",  # 「水色雪花❄️担当」「浅粉色🐾熊熊担当」
    r"[赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]色[^\s@,，。:]{0,6}?担当[ \t]*([^\w\s@#])",  # 「红色梅花担当♣️」
    r"担当(?:花色|颜色|色)?[ \t]*:[ \t]*[^\s@,，。:]{0,2}[赤红粉橙橘黄绿青绀蓝水紫白黑灰银金棕]色?[ \t]*([^\w\s@#])"))  # 「应援担当花色:粉色🐾」


def emblems(text: str) -> set[str]:
    """介绍她的话里，跟「某色担当」写在一起的小图标。"""
    text = unicodedata.normalize("NFKC", text).replace("\ufe0f", "")
    return {x for r in _EMBLEM for x in r.findall(text) if unicodedata.category(x) == "So" and x not in _PLAIN_ICON and not re.match(_HEART, x)}


def settle(votes: list[tuple[str, str, int]]) -> dict[str, str]:
    """几条微博说法不一样的，听多数。"""
    got: dict[str, dict[str, int]] = {}
    for a, c, n in votes:
        got.setdefault(a, {}).setdefault(c, 0)
        got[a][c] += n
    return {a: best for a, x in got.items() if x[(best := max(x, key=x.get))] > sum(x.values()) / 2}


_VIDEO = re.compile(r"([^\s@#]{2,24})的微博视频")
EAR = 20  # 名单的读法改进了就加一，读过的行程重新读一遍
EAR_AT = "2026-12-31T11:26"  # 这一版是什么时候上线的：那以前看过的线索帖、听过的长帖，快要演的再来一遍
FACE_AT = "2027-01-01T08:33"  # 找人的办法什么时候改进的：那以前没找着的，这几天就要来的再找一次
_PLAN = re.compile(r"出席|缺席|出勤|飞行|请假|休演|成员\s*[:：﹕]|👩|全员|(?:本周|近期|今日|活动|演出)(?:行程|情报|信息|预告|安排)|schedule", re.I)


def once(posts: list[dict], uid: str, mine: set[str]) -> str:
    """账号改了怪名字的，以前发的视频还写着「白银Hakugin_BoopyBite的微博视频」：那才是她的艺名。"""
    for p in sorted((p for p in posts if p["uid"] == uid and not p.get("via")), key=lambda p: p["at"], reverse=True):
        for m in _VIDEO.finditer(unicodedata.normalize("NFKC", p["text"])):
            her, team = split(m[1], mine)
            if team:
                return her
    return ""


_TWO = r"[\u3040-\u30ff\u4e00-\u9fff]{1,4}\s*[A-Za-z][a-z]{1,11}"  # 「暮雨kureame」「鳩九(Hatoku)」
_STAGE = (re.compile(rf"({_TWO}|[\w·]{{2,8}})的?(?:个人|本周|近期)行程", re.I), re.compile(rf"^\W*({_TWO})\W*$", re.I | re.M), re.compile(rf"(?:姓名|艺名|名字|name)\s*:\s*\W?({_TWO}|[\w·]{{2,8}})\W*$", re.I | re.M))


_NOT_HER = re.compile(r"周[一二三四五六日天]|星期|今[天日晚]|明[天日]|本周|\d月|^(?:所属|来自|隶属|成员|前|现|喜欢|合作|商务|禁止|关闭|关注|感谢|每天|颜值|圣诞|元旦|新年|生日|我|你|这|那)|(?:live|livehouse|fes|vol|idol|idols|day|sp|bgm|ootd|vlog|cos|dm|merry|happy|project|studio|博主|达人|作者|主播|模特|摄影师?|画师|爱好者|coser)$", re.I)


def stage(u: dict, posts: list[dict], taken=lambda name: False) -> tuple[str, str]:
    """账号起了怪名字的，她的艺名叫什么：认证写着「Lumina偶像团体成员唯一Yuii」，「忧郁的俊狐」发在「暮雨Kureame」超话。简介和「叫我某某」可能是换过的、随口的名字，不算。"""
    flat = lambda s: re.sub(r"(?<=[\u3040-\u30ff\u4e00-\u9fff])\s*\(\s*([A-Za-z]+)\s*\)", r"\1", unicodedata.normalize("NFKC", s or "")).replace("\ufe0f", "")
    good = lambda s: s and not taken(s) and not _NOT_HER.search(s) and _key(s) != _key(u["name"])
    pair = {_key(a + b) for p in posts for a, b in re.findall(r"([\u3040-\u30ff\u4e00-\u9fff]{1,4})\s*[((]\s*([A-Za-z]+)\s*[))]", p["text"])}
    if (m := re.search(r"成员\s*[:·]?\s*([\w·'.]{2,16})$", flat(u.get("why")).strip())) and good(m[1]):
        return called(m[1])
    own = [p for p in posts if str(p["uid"]) == u["uid"] and not p.get("via")]
    halls = [flat(x).strip() for p in own for x in p.get("hall") or ()]
    if any(_key(x) == _key(u["name"]) for x in halls):  # 账号名就是艺名
        return "", ""
    if hall := Counter(x for x in halls if re.fullmatch(_TWO, x, re.I) and good(x) and _key(x) != _key(team_of(u.get("why")))):
        return called(hall.most_common(1)[0][0])
    if all(called(u["name"])):  # 「糖糖Tokiho」这样的已经像个艺名，只听认证和超话的
        return "", ""
    mine = [flat(p["text"]) for p in own]
    for i, rule in enumerate(_STAGE):
        hits = Counter(_key(x) for t in mine for x in dict.fromkeys(m[1] for m in rule.finditer(t)) if good(x))
        if hits and (i != 1 or hits.most_common(1)[0][0] in pair):  # 单独一行的，「鳩九(Hatoku)」这样写才算
            best = hits.most_common(1)[0][0]
            said = next(x for t in mine for m in rule.finditer(t) if _key(x := m[1]) == best)
            full = next((x for t in mine for x in re.findall(_TWO.replace(r"\s*", r"[\s_]*"), t, re.I) if _key(x).startswith(best)), said)  # 「叫我银溪」，别处写「银溪_Yix」
            n, r = called(full)
            return n, r[:1].upper() + r[1:]
    return "", ""


def _team_in(m: dict) -> str:
    """账号「莫莫_甲团」「甲团_莫莫」里的团名：不是她名字的那一半。"""
    a, _, b = re.sub(r"[_\-]", "\n", unicodedata.normalize("NFKC", m["a"]), count=1).partition("\n")
    return a if b and _key(b) in {_key(x) for x in (m["n"], m.get("r") or "", m["n"] + (m.get("r") or "")) if x} else b


def team_of(why: str) -> str:
    """认证写着「極夜NightFell女子偶像团体成员」→ 極夜NightFell。"""
    m = re.match(r"\s*(\S{2,24}?)(?:女子|地下)*偶像(?:团体|组合)?成员", why or "")
    return m[1] if m else ""


HUE = 3  # 找应援色的办法改进了就加一，没颜色的重新找一遍
WAY = 2  # 团体行程的读法（parser.trips）改进了就加一，见 Cast._path
_ROW = ("u", "a", "n", "r", "c", "p", "no", "k", "s")  # cast.json 里每个人依次写的，k 是官号写名单时用的别称，s 是代表她的小图标


def _told(what: str) -> bool:
    """行程那一行除了在哪，还写了是什么活动、谁的生诞、谁主办的。"""
    return bool(billed(what)[0] or re.search(r"[🎂🥚]|生[日诞誕]|主[办辦催]", what.split("\n")[0]))


def _tour(p: dict) -> list[tuple[str, str, str | None, str]]:
    """官号这一条里写的行程。没给修改时间的，不知道后来改没改过。"""
    return trip_rows(p["text"], p["at"].date(), now().date(), p.get("made", p["at"]) == p["at"])


_IN_TALK = re.compile(r"(?m)^[^\n]*(?:特典|[平终前]特)[^\n]{0,16}(?:评论|留言)[^\n]*$")
_MEET_AT = re.compile(r"(?:特典|[平终前]特)[^\n]{0,24}\d{1,2}[:.]\d\d|^\W*\d{1,2}:\d\d\s*[-~–—至到]+\s*\d{1,2}:\d\d")


_TOWER = {"又又中心", "聚一场5号馆"}  # 5号馆就在又又中心里，说的是一处


def _tower(h: str) -> str:
    return "又又中心" if h in _TOWER else h


class Cast:
    """每个团有谁、哪天谁来。随程序带的 cast.json 是核对过的第一份，之后自己更新。"""

    def __init__(self, store, homes, book: Path = Path(__file__).with_name("cast.json")):
        self.store, self.homes = store, homes
        homes.peers = self.starring
        self.book = json.loads(book.read_text("utf-8")) if book.exists() else {}
        self.out = set(self.book.pop("out", ()))  # 核对过，已经不在或者从来不在这个团的：「团|成员」
        self.roles = {h: dict(x) for h, x in self.book.pop("parts", {}).items()}  # 核对过的：「团」→ 成员 → 兼任、飞行、支援
        self.rest = self.book.pop("rest", {})  # 核对过的暂休：「团|成员」→ [哪天起, 哪天止, [这几天照常来], 记下的时间（可以不写）]
        self.hues = self.book.pop("hues", {})  # 核对过的应援色，别处读到什么都不改：「团|成员」→ 颜色
        self.look = self.book.pop("look", {})  # 账号头像是卡通图、玩偶的，用官号公式照上的脸：uid → 图的编号_左_上_边长（千分之几）
        self.aka = self.book.pop("aka", {})  # 账号名看不出是谁、核对过艺名的：uid → [名字, 罗马字, 知道的话还有应援色]
        self.at: dict[str, tuple[str, str]] | None = None  # 账号 → (团, uid)
        self.at_day = None  # 上面这张表是哪天排的
        self.teams: set[str] = set()
        self.soon: dict[str, dict] = {}
        self.fresh, self.told = 0.0, dt.datetime.min  # 什么时候听到了今天要演的团新说的特典时间、出席；正在听的这条是几点写的
        self.shows: dict[str, set] = {}  # 主页 → 接下来哪天、哪一场
        self.tags: dict[str, list[str]] = {}
        self.near: dict[str, list[str]] = {}
        self.often: set[str] = set()
        self.met: dict[str, set[str]] = {}
        self.uids: dict[str, str] = {}
        self.read: dict[str, list[dict]] = {}
        self.also = lambda p: None  # 读到官号的行程，别处也要用
        self.hosts = lambda: ()  # 名单里算主催、自己也上台的团
        self.herald = lambda wb, posts: None  # 自己主页上说的周年、专场、生诞
        self.loose = lambda p, linked=False: None  # 没写成场次、图上可能有特典时间的
        self.from_: dict[str, list[tuple[str, set[str]]]] = {}  # 哪条微博说的是哪几天、哪几个团的演出
        self.echo: list[dict] = []  # 刚翻过的官号，转发主办的海报时自己写的
        self.mates: dict[tuple[str, str], set[str]] = {}  # (团, 哪天) → 同一场的团
        self.solo: dict[str, dict] = {}  # 最近有生日 SP 的人：uid → 哪几天
        self.names: dict[str, list[tuple[str, str]]] = {}  # 名字 → 哪个团的谁
        self.bye: dict[str, str] = {**json.loads(store.meta("bye") or "{}"), **self.book.pop("bye", {})}  # 「团|成员」→ 哪天毕业
        if self.book and store.meta("cast-book") != (v := str(zlib.crc32(json.dumps(self.book, sort_keys=True).encode()))):
            self._merge()
            store.meta("cast-book", v)

    def _merge(self) -> None:
        """核对过的名单换了新的：以前自己找到的留着，缺的补上，名字和颜色照核对过的写；官号的成员表上读到的、后来公告换过的颜色不动。"""
        for home, rows in self.book.items():
            if not (raw := self.store.meta(f"crew:{home}")):
                continue
            had, new = {m["u"]: m for m in json.loads(raw)}, [dict(zip(_ROW, x)) for x in rows]
            off = json.loads(self.store.meta(f"off:{home}") or "[]")  # 官号的成员表上已经没有的
            told = self.on(home) if "#5" in (self.store.meta(f"top:{home}") or "") else ()
            card = {u: {"c": x[0]} for u, x in self._load(f"card:{home}").items() if f"{home}|{u}" not in self.hues}  # 官号后来写过「即日起变更为💚担当」
            kept = lambda m: ("" if had.get(m["u"], {}).get("k") == m["n"] else "nr") + ("c" if m["c"] and m["u"] not in told else "")  # 账号「甲甲」、官号后来写的是「莫莫」：名字听官号的
            self.keep(home, [*({**m, **{k: v for k, v in had.pop(m["u"], {}).items() if v and k not in mine}, **card.get(m["u"], {})} for m, mine in [(m, kept(m)) for m in new if m["u"] not in off or m["u"] in had]), *had.values()])

    # ---- 存取
    def _load(self, k: str) -> dict:
        return json.loads(self.store.meta(k) or "{}")

    def _save(self, k: str, x: dict) -> None:
        kind, _, u = k.partition(":")
        if not self.fresh and kind in ("stand", "seat") and now() - self.told < dt.timedelta(hours=2) and (day := now().date().isoformat()) in self.soon.get(u, {}).get("days", ()):
            said = lambda d: {a: b for a, b in (d.get(day) or {}).items() if a not in ("at", "t", "k", "own", "more")}
            self.fresh = time.time() * (said(x) != said(self._load(k)))
        self.store.meta(k, json.dumps(x, ensure_ascii=False, separators=(",", ":")))

    def rows(self, home: str) -> list[dict]:
        got = json.loads(raw) if (raw := self.store.meta(f"crew:{home}")) else [dict(zip(_ROW, x)) for x in self.book.get(home, ())]
        own = {x[0]: x[8] for x in self.book.get(home, ()) if len(x) > 8}
        got = [{**m, "s": own.get(m["u"], "")} for m in got] if len(got) > 2 and len({m.get("s") for m in got}) == 1 else got  # 成员表每一行开头都是「🎙️」：不是哪一位的图标，用核对过的
        got = [{**m, "n": x[0]} if len(m["n"]) > 4 and m.get("r") and (x := called(m["a"]))[1] == m["r"] and x[0] != m["n"] and m["n"].startswith(x[0]) else m for m in got]  # 以前把账号后面的装饰也当成了名字
        got = [{**m, **self._own_half(home, m)} if not m.get("r") and len(m["a"]) > len(m["n"]) > 2 and m["a"].startswith(m["n"]) and m["a"][len(m["n"])] in "-_·|/ " else m for m in got]
        return [{**m, "c": c} if (c := self.hues.get(f"{home}|{m['u']}")) else m for m in got]

    def _own_half(self, home: str, m: dict) -> dict:
        """来兼任的「乙团-莫莫」：前半截是她本来的团，名字是后半截；那边的成员表上怎么写就怎么写。"""
        k, rest = norm_name(m["n"]), m["a"][len(m["n"]) + 1:]
        if len(k) < 3 or not isinstance(self.homes.known, dict) or self.homes.of(rest) == home:  # 「莫莫_甲团」：后半截是这个团
            return {}
        for h in {h for x, h in self.homes.known.items() if x.startswith(k)} - {home, m["u"]}:
            if hit := next(((x["n"], x.get("r") or "") for x in self.rows(h) if x["u"] == m["u"] and x["n"] != m["n"]), None):
                return {"n": hit[0], "r": hit[1]}
        return {}

    def crew(self, home: str) -> list[dict]:
        return [m for m in self.rows(home) if not self.left(home, m["u"])]

    def left(self, home: str, uid: str) -> bool:
        """毕业那天过了，就是以前的成员了。"""
        return f"{home}|{uid}" in self.out or self.bye.get(f"{home}|{uid}", "9") < now().date().isoformat()

    def part(self, home: str) -> dict[str, list]:
        """这个团里谁是兼任、飞行、支援，谁在暂休：成员 → [哪一种, 哪条微博写的, 哪天写的]。"""
        return {u: x for u, x in {**{u: [k, "", ""] for u, k in self.roles.get(home, {}).items()}, **self._load(f"part:{home}")}.items() if x[0]}

    def sort(self, p: dict) -> None:
        """官号的成员表写了谁是兼任、飞行。同一条后来改了，照新的写。"""
        home, had = str(p["uid"]), self._load(f"part:{p['uid']}")
        crew = {norm_name(unicodedata.normalize("NFKC", a)): m["u"] for m in self.crew(home) for a in (m.get("k"), m["a"]) if a}  # k：她改过名，旧的那个
        late = lambda a: next(iter(hit)) if len(a) > 5 and len(hit := {u for x, u in crew.items() if x.startswith(a)}) == 1 else None  # 表上 @ 的是「羽璃neki-UFO」，她后来在后面加了几个字
        said = {u: k for a, k in parts(p["text"]).items() if (u := crew.get(norm_name(a)) or late(norm_name(a)))}
        for who, k in _BECOME.findall(unicodedata.normalize("NFKC", p["text"])):  # 「二、洛洛Raku转为飞行成员」
            if len(hit := {m["u"] for m in self.crew(home) if _key(who) in {_key(m["n"]), _key(m.get("r") or ""), _key(m["n"] + (m.get("r") or ""))} - {""}}) == 1:
                said.setdefault(hit.pop(), k)
        day = p["at"].date().isoformat()
        new = {**{u: x if x[1] != p["url"] or u in said else ["", *x[1:]] for u, x in had.items()}, **{u: [k, p["url"], day] for u, k in said.items() if had.get(u, ("", "", ""))[2] <= day}}
        if new != had:
            self._save(f"part:{home}", new)
        if len(crew) > 2 and p["text"].count("@") > 3 and len(rows := enrolled(p["text"], mine := sides(p["author"], *self.soon.get(home, {}).get("names", ())))) > 3 and self._load(f"lost:{home}").get("t", "") <= day:
            have = {_plain_id(a) for a in crew}
            some = [(a, c) for a, c, _ in rows if _plain_id(a) not in have]
            names = [[*called(re.split(r"[_\-]", split(unicodedata.normalize("NFKC", a), mine)[0].strip("_- "))[0]), c] for a, c in some]
            if len(names) < len(rows) / 2 and (names or self._load(f"lost:{home}")) and {"t": day, "m": names} != self._load(f"lost:{home}"):
                self._save(f"lost:{home}", {"t": day, "m": names})
            if some and len(names) < len(rows) / 2 and p["at"] > now() - dt.timedelta(days=60):
                self._seek_later(home, some, mine if (p.get("made") or p["at"]) > now() - dt.timedelta(days=21) else set())
        if not p.get("via") and (new := {k: [a, n, r] for a, (n, r) in came_in(p["text"], sides(p["author"])).items() for k in {_key(n), _key(r), _key(n + r), *map(_key, r.split())} if len(k) > 1}) and {**(had := self._load(f"came:{home}")), **new} != had:
            self._save(f"came:{home}", {**had, **new})
        self._seek_named(home, p)

    def _seek_named(self, home: str, p: dict) -> None:
        """官号的出席名单里 @ 了自家的账号「甲团_小丙」，我们还没收进来：是新来的，记下来去找她。"""
        mine, have, book = sides(p["author"], *self.soon.get(home, {}).get("names", ())), {_plain_id(m["a"]) for m in self.rows(home)}, self._load("lost")
        new = {a for d, g in self._load(f"seat:{home}").items() if d >= now().date().isoformat() and g.get("k") == p["url"] for a in g.get("at", ()) if a in g.get("plus", ()) and any(s in _key(a) for s in mine) and _plain_id(a) not in have}
        known = self._load(f"lost:{home}").get("m", ())  # 成员表上写着她是什么颜色
        if len(have) > 1 and (want := {f"{home}|{a}": [next((c for n, _, c in known if n and n in a), ""), 0, (now() - dt.timedelta(days=2)).isoformat()] for a in new if not any(_plain_id(k.partition("|")[2]) == _plain_id(a) for k in book if k.startswith(f"{home}|"))}):
            self._save("lost", {**book, **want})

    def _seek_later(self, home: str, some: list[tuple[str, str]], mine: set[str] = frozenset()) -> None:
        """成员表上有、我们还没收进来的：近期的出席名单里也有她那颗心，表上别人又都不是这个颜色，说明她还在，记下来去找她的账号。
        mine：这张表是最近才发的，账号名里又带着这个团的名字，不用等出席名单。"""
        said = {_heart(h) for d, g in self._load(f"seat:{home}").items() if d >= (now().date() - dt.timedelta(days=1)).isoformat() for x in (g, *(y for _, y in g.get("two", ()))) for h in x.get("dots", ())}
        held, book = {m["c"] for m in self.crew(home)}, self._load("lost")
        want = {f"{home}|{a}": [c, 0, (now() - dt.timedelta(days=2)).isoformat()] for a, c in some if (any(s in _key(a) for s in mine) or c and c in said and c not in held and sum(x == c for _, x in some) == 1) and not any(_plain_id(k.partition("|")[2]) == _plain_id(a) for k in book if k.startswith(f"{home}|"))}
        if want:
            self._save("lost", {**book, **want})

    def farewell(self, p: dict) -> None:
        """路过的微博里写了谁毕业，记下是哪天。"""
        if new := no_table(p["text"], self.rows(str(p["uid"])), p["at"]):
            had = self._load("no-table")
            self._save("no-table", {**had, **{f"{p['uid']}|{u}": d for u, d in new.items()}})
        final = last_show(p, self.rows(str(p["uid"]))) if any(r.search(unicodedata.normalize("NFKC", p["text"])) for r in (_HER_LAST, _GOES_ON)) else {}
        if not final and not any(r.search(p["text"]) for r in (_LEAVE, _FOLD, _FADE)):
            return self.notice(p)
        home, day = str(p["uid"]), p["at"].date().isoformat()
        if (now_as := turned(p, self.rows(home))) and any(self._load(f"part:{home}").get(u, ("", "", ""))[2] < day for u in now_as):
            had = self._load(f"part:{home}")
            self._save(f"part:{home}", {**had, **{u: [k, p["url"], day] for u, k in now_as.items() if had.get(u, ("", "", ""))[2] < day}})
        said, at, stays = self._load("bye-said"), p["at"].isoformat(), self._load("stays")
        if back := {f"{home}|{u}": at for u in now_as if at >= said.get(f"{home}|{u}", "") and stays.get(f"{home}|{u}") != at}:  # 早先记下的毕业不算数了，更早的预告再读到也不加回来
            self._save("bye-said", {**said, **back})
            self._save("stays", {**stays, **back})
            if [self.bye.pop(k) for k in back if k in self.bye]:
                self._save("bye", self.bye)
                self.at = None
        near = {x[0] for a in (*(p.get("mentions") or ()), p.get("author") or "") if (x := self.who(a))} | {str(p["uid"])}
        lines = [norm_name(l) for l in p["text"].split("\n") if re.search(r"毕业|畢業|卒业|卒業", l)]
        said = {h for a in p.get("mentions") or () if len(n := norm_name(clean_group(a))) > 2 and any(n in l for l in lines) and (h := self.homes.of(a))}  # 「REIDOL 杏崎毕业SP」：只 @ 了团，团名和人名写在同一行
        found = {f"{h}|{u}": d for h in near | said if len(near) <= 4 or h in said for u, d in leavers(p, self.rows(h), h).items()}
        said, at = self._load("bye-said"), p["at"].isoformat()
        if not re.search(r"即日|[今本当][日天]|今晚", p["text"]) and all(_date(m, p["at"]) != p["at"].date() for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"]))):  # 没写哪天的，算在发帖那天：先前写明了是以后哪天的，照先前的
            found = {k: d for k, d in found.items() if d != day or self.bye.get(k, "") <= day}
        found = {**{f"{home}|{u}": d for u, d in final.items() if u not in now_as}, **found}
        if own := {k: at for k in found if k.startswith(f"{p['uid']}|") and at >= said.get(k, "")}:  # 一页微博新的在前：后来改过日子的，不让早先那条又改回去
            own.items() <= said.items() or self._save("bye-said", {**said, **own})
        if not found:
            self.notice(p)
        if back := [k for u in undated(p, self.rows(home)) if (k := f"{home}|{u}") in self.bye and k not in found and at >= said.get(k, "")]:  # 早先记了日子，公告里写的是还没定哪天
            for k in back:
                del self.bye[k]
            self._save("bye", self.bye)
            self.at = None
        new = {k: d for k, d in found.items() if d != self.bye.get(k) and (k in own or not k.startswith(f"{p['uid']}|") and d > self.bye.get(k, "") and k not in self._load("stays"))}  # 毕业 SP 之后常常还有最后一场：官号说的为准，别人说的只取更晚的
        if new:
            self.bye.update(new)
            self._save("bye", self.bye)
            self.at = None

    def notice(self, p: dict) -> None:
        """官号只写了「运营公告」四个字，内容都在图上：先记下是哪几张，图读完了再看说的是谁。"""
        said = re.sub(r"#[^#\n]+#|@[\w·\-]+|网页链接|分享图片|\W", "", p["text"])
        if p.get("via") or p.get("said") or not p.get("pics") or len(said) > 60 or not _NOTICE.search(p["text"]) and (len(p["pics"]) > 1 or norm_name(said) not in sides(p["author"])) or p["at"] < now() - dt.timedelta(days=60) or not self.crew(str(p["uid"])):
            return
        had = self._load("notices")
        if p["url"] not in had or had[p["url"]]["p"] != p["pics"][:4] and had[p["url"]]["t"] < p["at"].isoformat():  # 公告改过、图换了一张：再读一遍
            had[p["url"]] = {"t": p["at"].isoformat(), "u": str(p["uid"]), "a": p["author"], "x": p["text"], "p": p["pics"][:4]}
            self._save("notices", dict(sorted(had.items(), key=lambda x: x[1]["t"])[-60:]))

    def heed(self, read) -> None:
        """公告上的图读完了：把图上的字当成正文，再听一遍谁毕业、谁暂休。read：一张图上写的字，没读过是 None。"""
        had = self._load("notices")
        for url, x in had.items():
            if x.get("d") or not (got := [w for q in x["p"] if (w := read(q)) is not None]) or len(got) < len(x["p"]) and x["t"] > (now() - dt.timedelta(days=2)).isoformat():
                continue
            text = "\n".join([x["x"], *map(unwrap, got)])
            p = {"id": url, "uid": x["u"], "author": x["a"], "text": text, "at": dt.datetime.fromisoformat(x["t"]), "url": url, "mentions": re.findall(r"@([\w·\-]+)", text), "pics": []}
            x["d"] = 1
            self.farewell(p)
            self.nap(p)
        if had != self._load("notices"):
            self._save("notices", had)

    def nap(self, p: dict) -> None:
        """官号发的暂休、回归通知。"""
        home, had = str(p["uid"]), self._load("naps")
        if p.get("via") or p.get("said"):
            return
        at, eve = p["at"].isoformat(), (p["at"].date() - dt.timedelta(days=1)).isoformat()
        if back := {f"{home}|{u}" for u in again(p, self.rows(home)) if (z := had.get(f"{home}|{u}")) and not z[1] and z[0] <= eve and dt.datetime.fromisoformat(z[3]) < p["at"] - dt.timedelta(days=7)}:  # 没说歇到哪天，一周以后的预告里又有她
            had = {k: [z[0], eve, *z[2:]] if k in back else z for k, z in had.items()}
            self._save("naps", had)
        if not (got := resting(p, self.rows(home))):
            return
        new, still = dict(had), anyway(p, next(((m["n"], m.get("r") or "") for m in self.rows(home) if m["u"] in got), ())) if len(got) == 1 else []
        for u, (a, b) in got.items():
            old = new.get(f"{home}|{u}")
            if old and old[3] > at:
                continue
            if a:
                new[f"{home}|{u}"] = [a, b, still, at]
            elif (off := self.napping(home, u) or old) and (not off[1] or b < off[1]) and off[0] <= b:  # 正歇着：说好了哪天回来，或者比说好的早
                new[f"{home}|{u}"] = [off[0], b, [], at]
        if new != had:
            self._save("naps", new)

    def napping(self, home: str, uid: str) -> list | None:
        """[哪天起, 哪天止, [这几天照常来], 记下的时间]：核对过的、官号发过通知的，再是成员表上标着「暂休」的。"""
        k, x = f"{home}|{uid}", self.part(home).get(uid, [""])
        if k in self.rest or (z := self._load("naps").get(k)) and not (z[1] and x[0] == "暂休" and x[2] > z[1]):  # 通知里说的日子过了，后来改的成员表上还标着暂休：没回来
            mine, heard = self.rest.get(k), self._load("naps").get(k)
            later = mine and heard and (mine[3:] and heard[3] > mine[3] or not mine[1] and heard[0] == mine[0] < min(heard[1], heard[3]))
            return heard[:3] if not mine or later else mine  # 核对过以后官号又发了通知的，照后来的；核对时没说歇到哪天、歇着的时候说了哪天回来的，也是
        return [x[2], "", []] if x[0] == "暂休" else None

    def keep(self, home: str, crew: list[dict]) -> None:
        named = [(_key(m["n"]), _key(m.get("r") or "")) for m in crew]
        crew = [m for i, m in enumerate(crew) if not all(named[i]) or named[i] not in named[:i]]  # 一个团里中文名、英文名都一样的两个号，是同一个人：留先收进来的
        if crew != self.crew(home):
            self._save(f"crew:{home}", crew)
            self.at = None

    def who(self, account: str) -> tuple[str, str] | None:
        """这个账号是哪个团的谁。"""
        if self.at is None or self.at_day != now().date():  # 过了零点，昨天毕业的就不在名单里了
            self.at_day = now().date()
            self.teams = {norm_name(n) for n, c in self.store.counts().items() if c > 1}  # 见过不止一次的团名
            homes = dict.fromkeys([*self.book, *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))])
            self.at, self.names = {}, {}
            for h in homes:
                for m in self.crew(h):
                    self.at.setdefault(norm_name(m["a"]), (h, m["u"]))  # 在两个团的，算先收进来的那个
                    for k in {_key(m["n"]), _key(m["r"])} - {""}:
                        self.names.setdefault(k, []).append((h, m["u"]))
        return self.at.get(norm_name(account))

    def one_of(self, uid: str) -> str | None:
        """这个账号是某个团的成员自己的：哪个团。成员代替官号的团不算。"""
        self.who("")
        hs = {h for h, u in self.at.values() if u == uid}
        return next(iter(hs)) if hs and uid not in hs and not self.rows(uid) else None

    def her(self, uid: str) -> dict | None:
        self.who("")
        h = next((h for h, u in self.at.values() if u == uid), None)
        return next((m for m in self.crew(h) if m["u"] == uid), None) if h else None

    def whose(self, title: str, among: list[str] | None = None) -> list[str]:
        """「四一Kokona生诞祭」「波子汽水二周年」：没写阵容，也知道是哪个团。她的两种名字都写着、只有一个团对得上的才算。
        among：主办自己旗下的团，只写了一种名字也行，只要旗下就她一个叫这个。"""
        if _MANY.search(title) or not (who := fete(title)):
            return []
        hers: dict[frozenset, set] = {}
        for h in dict.fromkeys([*self.book, *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))]):
            for m in self.crew(h):
                if m["n"] and m["r"] and m["n"] in title and len(w := fete(f"{m['n']}{m['r']}生诞").get(True, ())) > 1 and w <= who.get(True, set()):
                    hers.setdefault(frozenset(w), set()).add(h)
        if not hers and among and len(her := who.get(True, set())) == 1:
            near = [h for h in dict.fromkeys(map(self.homes.of, among)) if h and any({norm_name(x) for x in (m["n"], m["r"]) if x} & her for m in self.crew(h))]
            hers = {frozenset(her): set(near)} if len(near) == 1 else {}
        homes, teams, seen = {h for x in hers.values() for h in x}, {}, self.store.counts()
        if any(len(x) > 1 for x in hers.values()):
            return []
        for n in sorted(seen, key=seen.get, reverse=True):  # 见得最多的写法
            if (homes or who.get(False) and fete(f"{n} 1周年").get(False) == who[False]) and (h := self.homes.of(n)) and (h in homes or not homes):
                teams.setdefault(h, n)
        return list(teams.values()) if homes or len(teams) == 1 else []

    def marks(self, home: str) -> dict[str, str]:
        """行程里代表哪位成员的记号：她的小图标，和只有她一个人用的那种颜色的心。{"🍚": "饭饭Hina", "💙": "可可Koko"}"""
        crew, out = self.crew(home), {}
        name = lambda m: m["n"] + (r if (r := m.get("r") or "") and not re.fullmatch(r"([a-z])\1+", r) else "")  # 「sss」是凑账号的
        for h, c in HEARTS.items():
            if h not in "💗💖💕" and len(hers := [m for m in crew if m["c"] == c]) == 1 and hers[0]["n"]:
                out[h] = name(hers[0])
        for m in crew:
            if (s := m.get("s")) and unicodedata.category(s[0]) == "So" and sum(x.get("s") == s for x in crew) == 1 and m["n"]:
                out["🍀" if s[0] == "☘" else s[0]] = name(m)
        return out

    def stranger(self, who: set[str], home: str) -> bool:
        """寿星是别的团的：名字对得上别的团的成员，这个团自己的资料里没有她。自己的资料不到三位的，说不准。"""
        self.who("")
        ours = {k for m in self.rows(home) for k in (_key(m["n"]), _key(m.get("r") or ""), _key(m["a"])) if k} | {_key(w) for x in self._load(f"lost:{home}").get("m", ()) for w in x[:2]}
        return len(self.crew(home)) > 2 and any(self.names.get(w) for w in who) and not any(w in k or len(k) > 1 and k in w for w in who for k in ours)

    # ---- 该看谁
    def plan(self, events: list[dict], near: set[str] = frozenset(), days: int = 35) -> dict[str, dict]:
        """最近一个月要演的团：主页 → 怎么写的、最近是哪天、是不是要推送的城市。"""
        today, self.soon, self.solo, self.from_ = now().date(), {}, {}, {}
        self.mates, self.shows, there = {}, {}, []
        for e in sorted(events, key=lambda e: (e["date"], e.get("start") or "")):
            if e["date"] > (today + dt.timedelta(days=days)).isoformat() or e.get("status") == "cancelled":
                continue
            rows = [r[0] for r in tt_rows(self.store, e["id"])]
            acts = list(dict.fromkeys([*rows, *tonight(e)])) or json.loads(self.store.meta(f"bill:{e['id']}") or "[]") or self.whose(e["title"], e.get("plan")) or [*(e.get("came") or ())]  # 阵容只写在海报上的
            for s in e.get("sources") or ():
                self.from_.setdefault(s["url"].rpartition("/")[2], []).append((e["date"], {h for n in acts if (h := self.homes.of(n))}))
            here = {h for n in acts if (h := self.homes.of(n))}
            there.append((e, here))
            for h in here:
                self.mates.setdefault((h, e["date"]), set()).update(here)
                self.shows.setdefault(h, set()).add((e["date"], e.get("title") or ""))
            for n in acts:
                if _SOLO.search(n) and (u := self.homes.of(n) or self.homes.hers(n, e["id"])) and not self.crew(u):
                    x = self.solo.setdefault(u, {"name": star(n), "days": [], "with": set(), "near": False})
                    x["near"] |= e.get("city") in near
                    x["days"] += [e["date"]] * (e["date"] not in x["days"])
                    x["with"] |= {h for a in acts if (h := self.homes.of(a))}
                elif (u := self.homes.of(n)) and (not _SOLO.search(n) or whose(n) != n and self.homes.of(whose(n)) == u and self.crew(u)):  # 「甲团 & 莫莫SP」：甲团也在台上
                    n = whose(n)
                    x = self.soon.setdefault(u, {"names": [], "days": [], "near": False, "at": f"{e['date']} {e.get('start') or '99'}"})
                    n = _bare(n).rstrip(" _-") or n
                    x["names"] += [n] * (n not in x["names"])
                    x["nick"], x["own"] = self.store.meta(f"nick:{u}") or "", self.store.meta(f"own:{u}") or ""
                    x["days"] += [e["date"]] * (e["date"] not in x["days"])
                    x["near"] |= e.get("city") in near
        for k, name in self._load("fetes").items():  # 来演的团写了「参演莫莫生日sp环节」，莫莫是同场另一个团的成员：这一场有生诞
            hit = [e for e, here in there if e["date"] == k[-10:] and k[:-11] in here and any(name in (m["n"], m["r"]) for h in here - {k[:-11]} for m in self.crew(h))]
            told = [e for e, _ in there if e["date"] == k[-10:] and any(name in n and re.search(r"(?i)生日|生[诞誕]|SP", n) for n in e.get("lineup") or ())]
            if len(told) == 1 and len(hit) == 1 and told != hit:  # 同一天下一场的阵容里单列着「莫莫生日SP」：是那一场，以前贴错的拿掉
                if "生诞" in (hit[0].get("tags") or []) and not born(hit[0].get("title") or ""):
                    self.store.patch(hit[0]["id"], tags=[t for t in hit[0]["tags"] if t != "生诞"])
                hit = told
            if len(hit) == 1 and "生诞" not in (hit[0].get("tags") or []):
                hit[0]["tags"] = [*(hit[0].get("tags") or []), "生诞"]
                self.store.patch(hit[0]["id"], tags=hit[0]["tags"])
        for x in self.soon.values():
            x["names"] += [n for k in ("nick", "own") if (n := x.pop(k)) and n not in x["names"]]
            if m := re.fullmatch(r"((?:[^\W_]*[\u4e00-\u9fff]){3}[^\W_]*)_(?:[^\W_]*[\u4e00-\u9fff]){3}[^\W_]*", unicodedata.normalize("NFKC", (x["names"] or [""])[0])):  # 「某某頌歌_某某颂歌」：同一个名字写了两遍，合在一起什么都搜不到
                x["names"].insert(0, m[1])
        for u in self.soon:
            if (raw := self.store.meta(f"seat:{u}")) and (new := {d: {k: [_bare_name(n) for n in v] if k in ("guest", "plus") else v for k, v in g.items()} for d, g in json.loads(raw).items()}) != json.loads(raw):
                self._save(f"seat:{u}", new)  # 以前读的时候把「飞行成员」也当成了名字
        if self.store.meta("cast-tidy") != today.isoformat():  # 每天理一遍：名字相近的团，成员别记串了
            for u, x in self.soon.items():
                mine, sure = sides(*x["names"]), {*self.on(u), *self.part(u), *(r[0] for r in self.book.get(u, ()))}  # 官号成员表上的、核对过的不动：叫 Astra 的团有两个
                self.keep(u, [m for m in self.crew(u) if m["u"] in sure or not self._elsewhere(m["a"], u, mine)])
            self.store.meta("cast-tidy", today.isoformat())
        return self.soon

    def due(self) -> list[tuple[str, str]]:
        """这一轮做哪几件：先看今明两天谁出席，再补成员，再补应援色和嘉宾的账号。"""
        t, today = now(), now().date()
        old = lambda k, h: (self.store.meta(k) or "") < (t - dt.timedelta(hours=h)).isoformat()
        line = sorted(self.soon, key=lambda u: (not self.soon[u]["near"], self.soon[u]["at"]))
        far = lambda u: min((dt.date.fromisoformat(d) - today).days for d in self.soon[u]["days"])
        fresh = lambda u: self.store.meta(f"ear:{u}") == str(EAR)
        seat = [u for u in line if far(u) <= 3 and self.crew(u) and (old(f"hear-at:{u}", (4, 9, 20, 30)[max(0, far(u))]) or not fresh(u))]  # 听法改进以后，快要演的都重听一遍
        vague = [u for u in line if far(u) <= 1 and not self.store.meta(f"top:{u}") and any(d >= today.isoformat() and finish(g, self.crew(u), self.up(u)).get("q") for d, g in self._load(f"seat:{u}").items())]  # 有人来不来说不准：马上去看官号置顶的成员名单
        seat.sort(key=lambda u: (far(u) > 1, not self.soon[u]["near"], self.soon[u]["at"]))
        seat += [u for u in line if far(u) <= 3 and not self.crew(u) and self.store.meta(f"crew-at:{u}") and old(f"hear-at:{u}", 20)]  # 搜不到成员的团，看官号怎么写名单
        find = [u for u in sorted(line, key=lambda u: bool(self.crew(u)) and not self._short(u)) if old(f"crew-at:{u}", 20 if self._short(u) else 24 * (6 if self.crew(u) else 3))]
        lone = [m["u"] for u in line for m in self.crew(u) if not m["c"] and (not (self.store.meta(k := f"hue-try:{m['u']}") or "").endswith(f"#{HUE}") or old(k, 24 * (4 if far(u) < 8 else 12)))]
        sign = [f"{u}|{m['u']}" for u in line if far(u) <= 3 and self.odd_marks(u) and any(d >= today.isoformat() and finish(g, self.crew(u), self.up(u)).get("q") for d, g in self._load(f"seat:{u}").items()) for m in self.crew(u) if not m.get("s") and old(f"sign-try:{m['u']}", 24 * 9)]
        again_ = lambda k, u: old(k, 24 * 4) or far(u) <= 3 and (self.store.meta(k) or "") < FACE_AT
        face = [f"{u}|{n}" for u in line for n in self._unknown(u) if self._raw(n.lstrip("+@")) or again_(f"her-on:{u + '|' if n[0] == '+' and not self.crew(u) or self._told(u, n) else ''}{norm_name(n.lstrip('+@'))}", u)]
        logo = [u for u in [*line, *self.solo] if u.isdigit() and self._faceless(u) and old(f"logo-at:{u}", 24 * 20)]
        song = [u for u, x in self.solo.items() if min((dt.date.fromisoformat(d) - today).days for d in x["days"]) < 3 and u not in self._load("songs") and old(f"song-at:{u}", 7)]
        sing = [f"{u}|@{a}" for u, ss in self._load("songs").items() if u in self.solo for a in ss[-1]["a"] if not self.face(a) and old(f"her-on:{norm_name(a)}", 24 * 4)]
        song.sort(key=lambda u: not self.solo[u]["near"])
        late = [u for u in line if u.isdigit() and (self.crew(u) or self.store.meta(f"crew-at:{u}")) and "#5" not in (self.store.meta(f"top:{u}") or "")]  # 每个团先看一次官号的成员表
        late.sort(key=lambda u: bool(self.store.meta(f"hear-at:{u}")))  # 一次都没听过的先听：初披露是哪天，常常早早就说了
        part = [u for u in line if u.isdigit() and self.crew(u) and old(f"bye-at:{u}", 24 * 9)]
        part.sort(key=lambda u: bool(self.store.meta(f"bye-at:{u}")))  # 刚认出成员的团，先看有没有已经毕业的
        ear = lambda u: int(self.store.meta(f"ear:{u}") or 0)
        seat.sort(key=lambda u: (far(u) > 1, any(d in self.soon[u]["days"] for d in self._load(f"seat:{u}")), fresh(u), ear(u), not self.soon[u]["near"], self.soon[u]["at"]))  # 还没有名单的先听
        again = [u for u in sorted(line, key=lambda u: (far(u) > 3, ear(u))) if not fresh(u) and any(d >= today.isoformat() and "weibo.com/" in (g.get("k") or "") for k in ("seat", "stand") for d, g in self._load(f"{k}:{u}").items())]
        path = [u for u in line if u.isdigit() and ("wb:" in (self.store.meta(f"top:{u}") or "") or (self.store.meta(f"shut:{u}") or "") >= t.isoformat()) and ((had := (self.store.meta(f"way:{u}") or "|").split("|"))[0] != str(WAY) or (self.store.meta(f"shut:{u}") or "") >= t.isoformat() and had[1] < (t - dt.timedelta(days=5 if self._ahead(u) else 1)).isoformat())]  # 行程的读法改进以后，置顶的那条再读一遍；主页锁着的，每五天搜一次，一直不知道往后去哪的天天搜
        path.sort(key=lambda u: (bool(self.store.meta(f"way:{u}")), bool(self.store.meta(f"trip:{u}"))))  # 一次都没搜过、也不知道她们要去哪的先来
        tour = [u for u in self.hosts() if u not in self.soon and self.crew(u) and ((had := (self.store.meta(f"way:{u}") or "|").split("|"))[0] != str(WAY) or had[1] < (t - dt.timedelta(days=5)).isoformat())]  # 自己也办演出的团，近期一场都没排到：不去看，就一直不知道她们要去哪
        lost = [x for x, (_, n, at) in self._load("lost").items() if x.partition("|")[0] in self.soon and n < 6 and at < (t - dt.timedelta(days=(1, 1, 2, 4, 8, 8)[n])).isoformat()]
        lone = [*(u for u in line if self._doubt(u) and old(f"hue-try:{u}", 24 * 9)), *lone]
        guest = [v for u in line if far(u) <= 3 for v in self._visitors(u) if not (self.store.meta(f"hue-try:{v}") or "").endswith(f"#{HUE}") or old(f"hue-try:{v}", 24 * 20)]
        lone = list(dict.fromkeys([*[v for v in guest if not self.store.meta(f"hue-try:{v}")][:1], *lone, *guest]))  # 一次都没找过的嘉宾，每轮先找一位：排在后面就总也轮不到
        seat = dict.fromkeys([*late[:1], *list(dict.fromkeys([*vague, *seat]))[:3 if len(seat) < 40 else 6], *late[:3]])  # 成员表一次都没看过的，每轮先看一个：排在后面就总也轮不到
        lanes = [[(k, x) for x in xs] for k, xs in (("ear", again[:8]), ("seat", seat), ("path", path[:3]), ("tour", tour[:1]), ("lost", lost[:2]), ("song", song[:1]), ("crew", find[:2]), ("bye", part[:2]), ("face", [*sing[:3], *face][:4]), ("logo", logo[:6]), ("hue", lone[:3]), ("sign", sign[:3])) if xs]
        first = [x for row in itertools.zip_longest((("ear", u) for u in again[:8]), (("seat", u) for u in seat)) for x in row if x and far(x[1]) <= 1][:3]  # 今明两天谁来最要紧。要重听的跟没看过的轮着来
        k = (t.hour * 60 + t.minute) // 5 % max(1, len(lanes))  # 一轮做不完这么多：几类活轮着来，每轮换一类打头
        return [*first, *(x for row in itertools.zip_longest(*lanes[k:], *lanes[:k]) for x in row if x and x not in first)]

    def _ahead(self, home: str) -> bool:
        """她的行程里还有三天以后的日子。"""
        return max(self._load(f"trip:{home}").get("days", ()), default="") > (now().date() + dt.timedelta(days=3)).isoformat()

    def _faceless(self, home: str) -> bool:
        """还没认出成员的团，先用官号自己的头像。"""
        return not self.crew(home) and not (self.her(home) or {}).get("p")

    def _logo(self, wb, home: str, rest) -> int:
        self.store.meta(f"logo-at:{home}", now().isoformat())
        return self._badge(home, wb.profile(home))

    def _mark(self, home: str, have) -> str | int:
        m = self._load(f"logo:{home}")
        return m["p"] if m and have(m["p"]) else 0

    def _also(self, home: str, u: dict) -> str:
        """阵容里写「伊甸审判」，官号叫「TrialOfEden」：成员账号、公告里写的多半是后一个，也算团名。事务所的号不算，底下有好几个团；「冰冰_某某」是哪一个人的号，也不算。"""
        own, names = clean_group(u.get("name") or ""), self.soon.get(home, {}).get("names") or ()
        if len(own) < 3 or not names or re.search(r"[_\-]", own.strip("_-")) or re.search(r"事[务務]所|工作室|公司|企[划劃]|厂牌|经纪|studio|旗下", f"{u['name']} {u.get('why') or ''} {u.get('bio') or ''}", re.I) or sides(own) & sides(*names) or self._shared(home, own):
            return ""
        return own

    def _badge(self, home: str, u: dict) -> int:
        if home in self.soon and (own := self._also(home, u)) and own not in self.soon[home]["names"]:
            self.store.meta(f"own:{home}", own)
            self.soon[home]["names"].append(own)
        if u.get("face") and not _away(u):
            self._save(f"logo:{home}", {"p": u["face"]})
            self.store.meta(f"logo-at:{home}", now().isoformat())
        return 0

    def _raw(self, name: str) -> bool:
        """以前照账号名存下来的嘉宾，艺名还没找过。"""
        x = self._load(f"her:{norm_name(name)}") or self._load(f"face:{norm_name(name)}")
        return bool(x) and x.get("s") != 2 and x["u"] not in self.aka and not re.search(r"[_\-]", x["a"].strip("_-"))

    def _unknown(self, home: str) -> list[str]:
        """名单里写了、还不知道账号的人。"""
        out, today = [], now().date().isoformat()
        for d, g in self._load(f"seat:{home}").items():
            if d >= today:
                f = finish(g, self.crew(home), self.up(home))
                out += ["+" * (k == "p") + "@" * (n in g.get("at", ())) + n for k in "pg" for n in f.get(k, ()) if not (self.face(n, home) if k == "g" or self.crew(home) or n in g.get("at", ()) else self._load(f"her:{home}|{norm_name(n)}")) or self._raw(n)]  # + 是自家成员，@ 是写了账号的
        return list(dict.fromkeys(out))

    # ---- 路过的微博
    def learn(self, p: dict) -> None:
        """谁都会 @ 成员：前面的爱心就是她的应援色。"""
        self.farewell(p)
        self.nap(p)
        self.songs(p)
        self._card(p)
        if (home := str(p["uid"])) in self.soon and not p.get("via") and (signs := row_signs(p["text"], crew := [dict(m) for m in self.crew(home)])) and any(m.get("s") != signs.get(m["u"], m.get("s")) for m in crew):
            plain = [l for l in p["text"].split("\n") if "@" not in l]  # 「☀️ 演出时间」：原来记着的只是每行开头的点缀
            self.keep(home, [{**m, "s": signs[m["u"]]} if m["u"] in signs and (not m.get("s") or any(m["s"] in l for l in plain)) else m for m in crew])
        homes = {x[0] for a in p.get("mentions") or () if (x := self.who(a))}
        if "担当" in p["text"]:
            for h in {*homes, *([str(p["uid"])] if str(p["uid"]) in self.soon else ())} if len(homes) < 2 else ():
                self._emblem(h, [p])
        for h in homes if len(homes) <= 6 else ():
            crew = self.crew(h)
            blank = {m["a"]: m for m in crew if not m["c"]}
            if votes := [v for v in shades(p, crew, h) if v[0] in blank]:
                self._vote(h, crew, votes)

    def odd_marks(self, home: str) -> set[str]:
        """近来的名单上用过、还不知道是谁的小图标。"""
        since, crew = (now().date() - dt.timedelta(days=9)).isoformat(), self.crew(home)
        used = {h for d, g in self._load(f"seat:{home}").items() if d >= since for h in g.get("dots") or () if h not in HEARTS and unicodedata.category(h[0]) == "So"}
        return {h for h in used if crew and not _whose_sign(h, crew)}

    def _emblem(self, home: str, posts: list[dict], her: str = "") -> int:
        """名单上写的是「♣️⭐️🍀」：从她自己的介绍、官号单独介绍她的那条里认是谁。一个图标只归一位，已经有的不改。"""
        if not (odd := self.odd_marks(home)):
            return 0
        crew = [dict(m) for m in self.crew(home)]
        by, got = {_key(m["a"]): m for m in crew}, {}
        for p in posts:
            if p.get("via") or p.get("said"):
                continue
            who = next((m for m in crew if m["u"] == str(p["uid"])), None)
            if not who and str(p["uid"]) == home:
                ats = {_key(a) for a in re.findall(r"@([\w·\-]+)", unicodedata.normalize("NFKC", p["text"])) if not _OFFICIAL.search(a) and not _STAFF.search(a)}
                who = (by.get(next(iter(ats))) or next((m for m in crew if m["u"] == her and len(m["n"]) > 1 and _key(m["n"]) in next(iter(ats))), None)) if len(ats) == 1 else None  # 账号后来改过名的
            if not who or who.get("s"):
                continue
            own = unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "") if who["u"] == str(p["uid"]) and "担当" in p["text"] else ""
            wrap = {h for h in odd if any(len(n) > 1 and re.search(rf"{re.escape(h)}\s*{re.escape(n)}[^\n]{{0,12}}{re.escape(h)}", own, re.I) for n in (who["n"], who["r"]))}  # 自我介绍里「❄️莫莫Momo❄️」
            if len(x := (emblems(p["text"]) | wrap) & odd) == 1:
                got.setdefault(x.pop(), set()).add(who["u"])
        for x, us in got.items():
            if len(us) == 1:
                next(m for m in crew if m["u"] in us)["s"] = x
        left, none = odd - {m.get("s") for m in crew}, [m for m in crew if not m.get("s")]
        if len(left) == len(none) == 1 and len(crew) > 3:  # 别的都认出来了，剩一个图标、一个人
            none[0]["s"] = left.pop()
        self.keep(home, crew)
        return len(got)

    def _sign(self, wb, x: str, rest) -> int:
        home, _, uid = x.partition("|")
        self.store.meta(f"sign-try:{uid}", now().isoformat())
        if not (m := next((m for m in self.crew(home) if m["u"] == uid), None)):
            return 0
        if (bio := (wb.profile(uid) or {}).get("bio") or "") and self._emblem(home, [{"uid": uid, "text": bio}]):
            return 1
        rest()
        return self._emblem(home, wb.search(f"{m['a']} 担当"), uid)

    def _card(self, p: dict) -> None:
        """官号单独介绍她的资料卡写着颜色：还空着的照它填；跟记下的不一样、旧的那种卡上提都没提，是换过了，听最新一张。"""
        home, at = str(p["uid"]), p["at"].isoformat()
        if (new := repainted(p, crew := [dict(m) for m in self.crew(home)], home)) and p["at"] > now() - dt.timedelta(days=120):  # 「即日起莫莫将变更为💚担当」
            had = self._load(f"card:{home}")
            new = {u: c for u, c in new.items() if had.get(u, ("", ""))[1] < at and f"{home}|{u}" not in self.hues}
            if new:
                self._save(f"card:{home}", {**had, **{u: [c, at] for u, c in new.items()}})
                self.keep(home, [{**m, "c": new.get(m["u"], m["c"])} for m in crew])
            return
        if p["at"] < now() - dt.timedelta(days=120) or not (got := carded(p, crew := [dict(m) for m in self.crew(home)], home)):
            return
        m, c = next(m for m in crew if m["u"] == got[0]), got[1]
        had = self._load(f"card:{home}")
        if m["c"] == c or had.get(m["u"], ("", ""))[1] >= at or f"{home}|{m['u']}" in self.hues:
            return
        dots = {_heart(h) for g in self._load(f"seat:{home}").values() for h in g.get("dots") or ()}
        if m["c"] and (_near(m["c"], c) or m["c"] in {HEARTS[h] for h in re.findall(_HEART, p["text"].replace("\ufe0f", ""))} or re.search(f"[{m['c']}][^\\n]{{0,3}}[色{c}]", p["text"]) or m["c"] in dots and c not in dots):
            return
        m["c"] = c
        self._save(f"card:{home}", {**had, m["u"]: [c, at]})
        self.keep(home, crew)

    def _vote(self, home: str, crew: list[dict], votes: list[tuple[str, str, int]]) -> None:
        for m in crew:
            if not m["c"] and (new := [v for v in votes if v[0] == m["a"]]):
                k = f"hue:{m['u']}" + f"@{home}" * ((self.who(m["a"]) or (home,))[0] != home)  # 在两个团的，各记各的
                box = [tuple(v) for v in json.loads(self.store.meta(k) or "[]")] + new
                self.store.meta(k, json.dumps(box[-12:], ensure_ascii=False))
                if sum(v[2] for v in box) >= 3 and (c := settle(box).get(m["a"])):
                    m["c"] = c
        self.keep(home, crew)

    def first(self, p: dict) -> None:
        """官号自己说了哪天是这个团的初披露。改期的听后发的。"""
        home = str(p["uid"])
        if p.get("via") or p.get("said") or not (d := first_day(p["text"], (p.get("made") or p["at"]).date(), {*self.soon.get(home, {}).get("names", ()), _bare(p["author"])})):
            return
        had = self._load(f"debut:{home}")
        if not had or p["at"].isoformat() > had["at"]:
            self._save(f"debut:{home}", {"d": d.isoformat(), "at": p["at"].isoformat(), "k": p["url"]})

    def debuts(self) -> dict[str, str]:
        """官号 → 初披露那天。"""
        return {k.partition(":")[2]: self._load(k)["d"] for k in self.store.meta_keys("debut:")}

    def before(self, home: str, day: str) -> bool:
        """这个团在这天之前就有演出名单了。"""
        return any(d < day for k in ("seat", "stand") for d in self._load(f"{k}:{home}"))

    def stale(self, p: dict) -> bool:
        """同一条帖改过，新的那一版已经听过了：主页锁着的，搜索里还会一直搜到旧的那一版。"""
        u, url, at = p["uid"], p.get("url"), p["at"].isoformat()
        return bool(url) and (any(x[2] == url and x[3] > at for x in self._load(f"trip:{u}").get("days", {}).values())
                              or any(x["at"] > at for v in self._load(f"stand:{u}").values() for k, x in pieces(v).items() if k == url)
                              or any(x.get("k") == url and (x.get("of") or x.get("t") or "") > at for x in self._load(f"seat:{u}").values()))  # of：有人临时来不了的，名单自己是什么时候发的

    def hear(self, p: dict, names: list[str] = ()) -> int:
        """官号发的演出情报：哪天谁出席。同一天听最新的一条。"""
        home, crew = p["uid"], self.crew(p["uid"])
        self.first(p)
        if (deep := first_words(p)) and not p.get("long"):  # 转发自己的行程：原文先听一遍，再听转发时说了什么
            self.hear(deep, names)
        self.told = p["at"]
        if not crew and home not in self.soon and not self.homes.has(home) or (p := own_words(p)) is None or now() - p["at"] > dt.timedelta(days=40) or self.stale(p):
            return 0
        p = self.named(p)
        self.route(p)
        ends: dict[str, dict] = {}
        stood = self._load(f"stand:{home}")
        cut = bool(re.search(r"全文\W*$", p["text"]) or _IN_TALK.search(p["text"]))  # 特典时间写在评论里的：这回没看到评论，上回听到的留着
        says = stands(_group_only(p["text"], crew), p["at"], [p["author"], *self.soon.get(home, {}).get("names", ())], ends)
        kept = lambda d: cut and any(not only_on(v) for v in pieces(stood.get(d)).get(p["url"], {}).get("v", ()))  # 只看到半截、特典那句没显示出来：上回听全了的留着
        cuts = _cut_meets(_even(_group_only(p["text"], crew), p["at"]), p["at"], says, crew)
        if (new := {d: {"at": p["at"].isoformat(), "v": v, **({"cut": cuts[d]} if d in cuts else {}), "z": {str(x[4]): ends[d][str(x[4])] for x in v if str(x[4]) in ends.get(d, ())}} for d, v in {**{d: [] for d in cuts if not kept(d)}, **{d: [[None, None, "", "", a]] for d, a in _lone_starts(_even(_group_only(p["text"], crew), p["at"]), p["at"]).items() if d not in ends and not kept(d)}, **{d: [[None, None, "", "", int(a)]] for d, z in ends.items() for a in z if len(z) == 1 and z[a] - int(a) <= 60 and not kept(d)}, **{d: [*v, *_bare_stage(v, ends.get(d, {}))] for d, v in says.items()}}.items()}) or not cut and any(p["url"] in pieces(x) for x in stood.values()):
            days = {}
            for d in sorted({*stood, *new}):
                rest = {k: x for k, x in pieces(stood.get(d)).items() if k != p["url"] or cut and d not in new}  # 同一条重读，已经不说这一天了的，去掉；整条改成「特典时间:待更新」的也是
                if d >= (now().date() - dt.timedelta(days=1)).isoformat() and (parts := {**({p["url"]: new[d]} if d in new else {}), **rest}):
                    days[d] = pieced(parts)
            self._save(f"stand:{home}", days)
        names = [*names, *self.soon.get(home, {}).get("names", ()), p["author"]]
        part = self.part(home)
        got, book = seats(p["text"], p["at"], [{**m, "as": part.get(m["u"], [""])[0]} for m in crew], names), self._load(f"seat:{home}")
        for g in got.values():  # 「嘉宾: 甲团|乙团|丙团」：请来的是几个团，不是谁来飞行
            if len(teams := [n for n in g.get("guest", ()) if n not in g.get("at", ()) and str(self.homes.of(n) or "").isdigit()]) > 1:
                g["guest"] = [n for n in g["guest"] if n not in teams]
                _ = g["guest"] or g.pop("guest")
        at, today, n = p["at"].isoformat(), (now().date() - dt.timedelta(days=1)).isoformat(), 0
        if feted := {f"{home}|{d}": name for d, g in got.items() if (name := g.pop("fete", "")) and d >= today}:
            self._save("fetes", {**{k: x for k, x in self._load("fetes").items() if k[-10:] >= today}, **feted})  # 是哪一场，见 plan
        for d, her, team in lent(p, crew):
            if d >= today and (h := self.homes.of(clean_group(team))) and h != home:
                got.pop(d, None)
                there = self._load(f"seat:{h}")
                was = there.get(d) or {"t": at, "k": p["url"]}
                there[d] = {**was, "fly": {**was.get("fly", {}), **dict.fromkeys(her, p["url"])}}
                self._save(f"seat:{h}", there)
        bare = lambda g: not g.keys() & {"here", "plus", "dots", "all", "guest"}  # 只说谁来不了，没有列名单
        whole = not re.search(r"全文\W*$", p["text"])
        for d, g in got.items():
            if (off := g.pop("else", {})) and (off := {u: t for u, t in off.items() if t == "" or t and (t[0] == "~" or self.homes.of(t)) or t is None and u in (book.get(d) or {}).get("else", {})}):  # 「仅参与「A区」特典」写的不是哪个团
                g["else"] = off
            if not g or not crew and not 1 < len(g.get("plus", ())) < 13:  # 还不知道成员的团，写了两个以上的名字才算；穿什么照记
                if not g.get("wear"):  # 只说了那天去别人的生诞环节的，也不用记
                    continue
                g = {"wear": g["wear"]}
            had, new = book.get(d), {**g, "t": at, "k": p["url"]}
            if d < today:
                continue
            only = lambda x: not x.keys() - {"wear", "t", "k", "fly", "mute"}  # 先听到的是「请来了谁」：后听到的名单照记
            fly = {a: x for a, x in ((had or {}).get("fly") or {}).items() if x != p["url"]}  # 飞行嘉宾的公告里只说了请来谁、来哪几场：跟名单放在一起
            if not g.keys() - {"wear", "guest", "at", "nick", "mute"} and g.get("guest"):
                fly |= dict.fromkeys(g["guest"], p["url"])
                new = {**(had or {**{k: v for k, v in new.items() if k not in ("guest", "at", "nick")}}), "fly": fly, **({"mute": g["mute"]} if g.get("mute") else {})}
                if had and at > had["t"] and g.get("wear"):
                    new["wear"] = g["wear"]
                if new != had:
                    book[d], n = new, n + 1
                continue
            if had and only(had) != only(g) and (had["k"] != p["url"] or not whole):  # 有一条只说了穿什么：名单听另一条的，衣装听后发的
                last = had if at < had["t"] else g
                new = {**(had if only(g) else new), "wear": last.get("wear") or had.get("wear") or g.get("wear")}
            elif had and not only(g) and bare(had if at < had["t"] else g):  # 临时有人来不了：在名单上划掉她，其他人照旧
                less = [u for u in (*had.get("gone", ()), *(had if at < had["t"] else g).get("away", ())) if at < had["t"] or u not in g.get("come", ())]  # 「1.1 将正常演出」：说了照常来的，不再划掉
                new = {**(new if at < had["t"] else had), "gone": list(dict.fromkeys(less)), "t": max(at, had["t"]), "of": at if at < had["t"] else had.get("of") or had["t"]}
            elif had and had.get("of") and had["k"] == p["url"] and had["of"] <= at < had["t"]:  # 名单那条重读一遍：公告里说来不了的人照旧划掉
                new = {**new, "gone": had.get("gone", []), "t": had["t"], "of": at}
            elif had and at < had["t"]:
                if had.get("wear") or not g.get("wear"):
                    continue
                new = {**had, "wear": g["wear"]}  # 早先那条说了穿什么，后来的名单没提
            elif had and had.get("gone") and had.get("k") == p["url"]:  # 名单那条又改了别处，说过来不了的人照旧写在上面：还是来不了
                was = finish({k: v for k, v in had.items() if k != "gone"}, crew, self.on(home)).get("h", ())
                new["gone"] = [u for u in had["gone"] if u in was]
            if had and had.get("wear") and not new.get("wear") and _dress(had["wear"]):  # 新名单没提穿什么：照先前说的
                new["wear"] = had["wear"]
            if had and (had["k"] != p["url"] or g.get("else")):  # 谁的特典在别处，另一条说过的也留着
                a, b = (g, had) if at < had["t"] else (had, g)
                new = {**new, **({"come": list(dict.fromkeys([*a.get("come", ()), *b.get("come", ())]))} if a.get("come") or b.get("come") else {}), **({"else": {**a.get("else", {}), **b.get("else", {})}} if a.get("else") or b.get("else") else {})}
            if had and at > had["t"] and had["k"] != p["url"] and had.get("guest") and len(got) > 1 and not {k for k, v in g.items() if v} - {"all", "dots"}:  # 后发的行程表上只有一句「1.1厦门 全员」：先前写明的飞行嘉宾照旧
                fly = {**dict.fromkeys(had["guest"], had["k"]), **fly}
            if fly:
                new["fly"] = fly
            if d >= today and bare(g) and g.get("away") and re.search(r"身体|生病|发烧|感冒|受伤|不适|就医|住院", p["text"]):
                self._ill(home, d, g["away"], at, p["url"], _ours_alone(p["text"], sides(p["author"], *names)))
            if new != had:
                book[d], n = new, n + 1
                if not g.get("all") and (back := [u for u in finish(g, crew, self.up(home)).get("h", ()) if (z := self._load("naps").get(f"{home}|{u}")) and z[0] <= d and not z[1] and z[3] < at]):  # 点了名来的，暂休结束了
                    self._save("naps", {k: [z[0], (dt.date.fromisoformat(d) - dt.timedelta(days=1)).isoformat(), *z[2:]] if k in {f"{home}|{u}" for u in back} else z for k, z in self._load("naps").items()})
                for u, c in finish(g, crew, self.up(home)).get("hue", {}).items():
                    self._vote(home, crew, [(m["a"], c, 3) for m in crew if m["u"] == u])
        self._save(f"seat:{home}", {d: g for d, g in sorted(book.items()) if d >= today and (d in got or g["k"] != p["url"] or not whole)})  # 同一条重读，已经不说这一天了的，去掉
        return n

    def _ill(self, home: str, day: str, who: list[str], at: str, url: str, alone: bool = False) -> None:
        """「琉璃_甲团_乙团 因身体原因无法出席」：甲团说的，乙团那天也来不了。乙团后来的名单上有她的，听名单。
        alone：点明了「不参加 1 月 2 日甲团的演出」，乙团那边照旧；先前照它划掉的收回来（乙团自己说过来不了的有 of，不动）。"""
        for h in dict.fromkeys([*self.book, *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))]):
            if h == home or not (her := [m["u"] for m in self.crew(h) if m["u"] in who]):
                continue
            there = self._load(f"seat:{h}")
            if alone:
                if (was := there.get(day)) and was.get("k") == url:
                    self._save(f"seat:{h}", {d: g for d, g in there.items() if d != day})
                elif was and {*was.get("gone", ())} & {*her} and not was.get("of") and was["t"] <= at:
                    self._save(f"seat:{h}", {**there, day: {k: v for k, v in {**was, "gone": [u for u in was["gone"] if u not in her]}.items() if k != "gone" or v}})
                continue
            was = there.get(day) or {"away": her, "t": at, "k": url}
            if was["t"] <= at and not {*her} <= {*was.get("gone", ()), *was.get("away", ())}:
                was = {**was, "gone": [*dict.fromkeys([*was.get("gone", ()), *her])]}
            if was != there.get(day):
                self._save(f"seat:{h}", dict(sorted({**there, day: was}.items())))

    def named(self, p: dict) -> dict:
        """「【某某之夜】某剧场 / 出席成员:… / 特典时间:…」，通篇没有日期：这个团接下来只有一天的演出叫这个名字的，说的就是那天。"""
        t = unicodedata.normalize("NFKC", p["text"])
        if _DAY.search(short_day(t)) or re.search(r"今[天日晚]|本日|明[天日晚]|昨[天日晚]|最后一[天夜晚]|跨年夜|第一天", t):
            return p
        told = bool(stands(t, p["at"].replace(hour=12), [p["author"]]) or re.search(r"(?:出席|出演|参演)(?:成员|人员)|(?m:^)\W*全员(?:出席|出演|参演)", t))
        for m in re.finditer(r"[【《「『\[]([^】》」』\]\n]{4,40})[】》」』\]]", t):
            k = _key(m[1])
            days = {d for d, n in self.shows.get(p["uid"], ()) if len(k) > 4 and (k in _key(n) or len(_key(n)) > 4 and _key(n) in k) and d >= p["at"].date().isoformat()}
            if len(days) == 1:
                d = dt.date.fromisoformat(days.pop())
                q = {**p, "text": f"{t[:m.start()]}\n{d.month}.{d.day} {t[m.start():]}"}
                if told or any(len(g.get("here", ())) > 1 or len(g.get("dots", ())) > 1 for g in seats(q["text"], p["at"], self.crew(p["uid"]), [p["author"]]).values()):  # 「振翼成员:莫莫 琉璃」：名单用了自家的叫法
                    return q
        if told and re.search(r"最后一场|(?:本|这|此|下一?)场(?!地)", t) and re.search(r"(?m)^\W*全员(?:出席|出演|参演)|(?:出席|出演|参演)(?:成员|人员)\s*:", t):  # 「今年在北京的最后一场了！全员出席！」：接下来四天只有一天有演出的，就是那天
            soon = {d for d, _ in self.shows.get(p["uid"], ()) if 0 <= (dt.date.fromisoformat(d) - p["at"].date()).days < 5}
            if len(soon) == 1:
                d = dt.date.fromisoformat(soon.pop())
                return {**p, "text": f"{d.month}.{d.day}\n{t}"}
        return p

    def route(self, p: dict) -> None:
        """记下官号的行程：哪天、在哪座城市、哪个场地。几个团都写着同一处，主催还没官宣的，见 engine.converge。"""
        if p.get("said") or p.get("via") or self.stale(p):
            return
        k, today, book = f"trip:{p['uid']}", now().date().isoformat(), self._load(f"trip:{p['uid']}")
        got, had, wings, new = {}, book.get("days", {}), book.get("wing", {}), {}
        for d, c, h, w in _tour(p):
            x = got.setdefault(d, [c, h, p["url"], p["at"].isoformat()])
            x += [h] * (h != x[1])  # 「1.9²(聚8➕新世界)」：第二个场地记在最后面
            if w:
                new.setdefault(d, {})[h] = w  # 哪家店、哪个馆：「中大二号馆」
        whole = not re.search(r"全文\W*$", p["text"])
        days = {d: x for d, x in had.items() if d >= today and (d in got or x[2] != p["url"] or not whole)}  # 改过的行程里没有这一天了
        names, said = book.get("what", {}), outings(p["text"], p["at"].date()) if got else {}
        bare = set(book.get("bare", [d for d, x in had.items() if x[1] in (None, "新世界树剧场") and mall_only(names.get(d))]))  # 这几天只写了商场「新世界」
        only = {d for d in got if mall_only(said.get((int(d[5:7]), int(d[8:]))))}
        vague = bare | only
        alias = self._alias(p["uid"], {d: x for d, x in got.items() if d in had and had[d][0] == x[0] and had[d][2] != x[2]}, had, only, bare)
        for d, x in got.items():
            if d in days and not whole and x[2] == (o := days[d])[2] and x[0] == o[0] and {*filter(None, (x[1], *x[4:]))} < {*filter(None, (o[1], *o[4:]))}:  # 同一条帖子，这回只看到半截，第二个场地在后半截里
                continue
            if d in days and x[2] != (o := days[d])[2] and x[0] == o[0]:  # 一天赶两处：一条把两处都列了，另一条只说其中一场的，听列全了的那条
                here, there = ({*map(_tower, filter(None, (s[1], *s[4:])))} for s in (x, o))
                if here and here < there:
                    continue
                if there and there < here:
                    days = {k: v for k, v in days.items() if k != d}
            if d >= today and (d not in days or x[3] >= days[d][3] and (x[1] or not days[d][1] or x[0] != days[d][0]) or x[1] and not days[d][1]):
                wings = {**wings, d: {**(wings.get(d, {}) if d in had and had[d][0] == x[0] else {}), **new.get(d, {})}}  # 后来只写「MAO」的，前面写明过哪个馆就还是那个
                days[d], bare = x, bare | {d} if d in only else bare - {d}
        bare &= {*days}
        if alias:
            days = {d: [x[0], alias, *x[2:]] if d in bare else x for d, x in days.items()}
        wings = {d: w for d, x in days.items() if (w := {h: v for h, v in wings.get(d, {}).items() if h in (x[1], *x[4:])})}

        def kept(d: str, w: str) -> bool:
            """还听原来那句：同一天的几条帖子，写了活动名的比只写城市的准，差不多的听那天在哪也听了的那一条；没显示全的不算。"""
            same = lambda x: x[0] == days[d][0] and (d in vague or not (x[1] and days[d][1]) or bool({x[1], *x[4:]} & {days[d][1], *days[d][4:]}))
            if not same(got[d]):  # 说的是别的地方，比记着的那条旧
                return True
            old = names.get(d) if d in had and same(had[d]) else None
            if not old or (cut := re.search(r"\W*全文\W*$", w)) and old.startswith(w[:cut.start()]):
                return bool(old)
            edited = days[d][2] == had[d][2] and days[d][3] > had[d][3]
            return _told(old) and not edited if _told(old) != _told(w) else days[d][2] != p["url"]

        what = {**{d: w for d, w in names.items() if d in days}, **{d: w for d in got if d in days and (w := said.get((int(d[5:7]), int(d[8:])), "").strip()) and not kept(d, w)}}
        vows = book.get("host", {})  # 点了主办是谁、没写在哪座城市的：{日子: [写的什么, 哪条]}
        host = {d: x for d, x in {**{d: x for d, x in vows.items() if x[1] != p["url"] or not whole}, **{d: [w, p["url"]] for d, w in vowed(p["text"], p["at"].date()).items()}}.items() if d >= today and d not in days}
        gone, away = book.get("off", {}), {d: [c, p["url"], p["at"].isoformat()] for d, c in days_off(p["text"], p["at"].date()).items()}  # 「1.16 武汉【身体原因遗憾缺席】」：主催名单里有她们也不来
        off = {d: x for d, x in {**{d: x for d, x in gone.items() if x[1] != p["url"] or not whole}, **away}.items() if d >= today and not (d in days and days[d][3] > x[2])}
        days = {d: x for d, x in days.items() if d not in off}
        if off != gone or days != had or what != names or wings != book.get("wing", {}) or bare != {*book.get("bare", ())} or host != vows:
            self._save(k, {"name": p["author"], "days": days, **({"what": what} if what else {}), **({"wing": wings} if wings else {}), **({"bare": sorted(bare)} if bare else {}), **({"host": host} if host else {}), **({"off": off} if off else {})})

    def _alias(self, uid: str, got: dict, had: dict, only: set[str], bare: set[str]) -> str | None:
        """同一个号说同一天，一条只写「新世界」，另一条写明了是哪个馆：两天都对得上，她写的「新世界」就是那里，只管她这一个号。"""
        old, both = self._load(f"alias:{uid}"), {d: (y := had[d] if d in only else x)[1:2] + y[4:] for d, x in got.items() if (d in only) != (d in bare)}
        seen = {**old, **{d: h for d, hs in both.items() if (h := hs[0] if len(hs) == 1 else next((h for h in hs if h == "新世界树剧场"), None))}}  # 「聚8➕新世界」：写成两个地方的，「新世界」就不是聚8
        if seen != old:
            self._save(f"alias:{uid}", dict(sorted(seen.items())[-6:]))
        return next(iter(seen.values())) if len(seen) > 1 and len({*seen.values()}) == 1 else None

    # ---- 专门去看
    def do(self, wb, what: str, x: str, rest=lambda: None) -> int:
        return {"seat": self._seat, "ear": self._ear, "song": self._song, "crew": self._crew, "hue": self._hue, "face": self._face, "logo": self._logo, "bye": self._bye, "sign": self._sign, "path": self._path, "tour": self._path, "lost": self._lost}[what](wb, x, rest)

    def _path(self, wb, home: str, rest) -> int:
        """官号的行程：置顶的照记下的编号再取一次；主页锁着、看不到置顶的，搜「团名 行程」「团名 2027」「团名」；开着、但置顶的不是行程表的，搜一次「团名 行程」。"""
        names = self.soon.get(home, {}).get("names") or sorted((k for k, u in self.homes.known.items() if u == home), key=len, reverse=True) or [""]
        done, had, name = f"{WAY}|{now().isoformat()}", self.store.meta(f"way:{home}") or "", re.sub(r"[!！](?!\w)|(?<=\S\S)_.*", "", names[0])  # 「某团_另一种写法」只搜前半
        self.store.meta(f"way:{home}", done)
        try:
            if home not in self.soon and (self.store.meta(f"shut:{home}") or "") < now().isoformat():  # 近期没排到演出的，没人去看过她的主页开不开着
                try:
                    if top := next((p for p in wb.timeline(home) if p["uid"] == home and not p.get("said")), None):  # 最上面那条就是置顶
                        self.route({**top, **{k: v for k, v in wb.full_text(top).items() if k == "text"}} if top["long"] else top)
                except Locked:
                    self.store.meta(f"shut:{home}", (now() + dt.timedelta(days=3)).isoformat())
                rest()
            known = False
            for i, m in enumerate([*re.finditer(r"wb:(\d+):", self.store.meta(f"top:{home}") or "")][:2]):
                if i:
                    rest()
                if (p := wb.original(f"https://weibo.com/{home}/{wb.bid(m[1])}")) and p["uid"] == home:
                    self.route(p)
                    known |= bool(_tour(p))
            shut = (self.store.meta(f"shut:{home}") or "") >= now().isoformat()
            if name and (shut or not known and home in self.soon):
                there, days = {}, lambda p: sum(d >= now().date().isoformat() for d, *_ in _tour(p))
                for q in (f"{name} 行程", f"{name} {(now() + dt.timedelta(days=20)).year}", name)[:1 + 2 * shut]:  # 导航帖几个月前就发了、一直在改，「行程」有时搜不到它，里面的「2027.01.16 杭州 迷笛」搜年份就有
                    rest()
                    there |= {p["id"]: p for p in wb.search(q) if p["uid"] == home and not p.get("said") and not p.get("via") and (now() - p["at"] < dt.timedelta(days=60) or _tour(p))}
                    if any(days(p) > 2 for p in there.values()):
                        break
                full = [p["id"] for p in sorted((p for p in there.values() if p["long"]), key=lambda p: (days(p), p["at"] - p.get("made", p["at"]) > dt.timedelta(days=14), bool(re.search("行程|日程|预定|schedule", p["text"], re.I)), p["at"]), reverse=True)[:3]]  # 没显示全的，最像行程表的三条才去取全文；发了很久还在改的，多半是置顶
                for p in sorted(there.values(), key=lambda p: p["at"]):
                    if p["long"] and p["id"] not in full:
                        continue
                    if p["long"]:
                        rest()
                        p = {**p, **{k: v for k, v in wb.full_text(p).items() if k in ("text", "mentions")}}
                    self.route(p)
                    self.learn(p)
        except Exception:
            if self.store.spare(f"path:{home}:{WAY}", 3):  # 没取到，下回再来
                self.store.meta(f"way:{home}", had)
            raise
        return 0

    def _echo(self, p: dict, home: str) -> dict | None:
        said = p.get("said") or p.get("echo") or {}
        dates = lambda t: {d.isoformat() for m in _DAY.finditer(unicodedata.normalize("NFKC", t)) if (d := _date(m, p["at"]))}
        days = {d for d, hs in self.from_.get(p["url"].rpartition("/")[2], ()) if home in hs} or dates(p["text"]) & {*self.soon.get(home, {}).get("days", ())}
        if ((at := (said.get("at") or p["at"]).date().isoformat()) in dates(p["text"]) or _BEGUN.search(said.get("text") or "")) and any(at in self._load(f"{k}:{home}") for k in ("seat", "stand")):  # 两天的海报，第一天转的（写着「特典开始」，就算长帖截断了看不到日期）：到了第二天再看，别当成说的是第二天
            days = {*days, at}
        if not (got := echoed(p, home, days, self.crew(home))) and said.get("uid") == home:
            book = self._load(f"seat:{home}")
            if wrong := {d for d, g in book.items() if g.get("k") == said["url"]} - days - dates(f"{p['text']}\n{said['text']}"):  # 以前听成了哪天、两边其实都没写这一天
                self._save(f"seat:{home}", {d: g for d, g in book.items() if d not in wrong})
        book = self._load(f"stand:{home}") if got else {}
        if wrong := {d for d, g in book.items() if g.get("k") == said.get("url")} - dates(got["text"] if got else ""):  # 说的其实是另一天：那天换回她们自己别的帖子写的时间
            back = lambda g: {**g["more"][k], "k": k, **({"more": left} if (left := {x: y for x, y in g["more"].items() if x != k}) else {})} if (k := max(g.get("more") or {}, key=lambda x: g["more"][x]["at"], default="")) else None
            self._save(f"stand:{home}", {d: x for d, g in book.items() if (x := back(g) if d in wrong else g)})
        return got

    def _own(self, wb, home: str, words: list[str], rest) -> list[dict]:
        """官号自己发的微博。主页锁着的，用搜索找。"""
        self.echo = []
        if (self.store.meta(f"shut:{home}") or "") < now().isoformat():
            try:
                posts = wb.timeline(home)
                for p in posts:
                    if p["uid"] != home:  # 转发了别人的图，可能是大家的特典时间
                        self.loose(p)
                        self.echo += filter(None, [self._echo(p, home)])
                        if s := p.get("said"):  # 转发拼盘时写的「某团初披露演出1.2在聚8场」
                            self.first({"uid": home, "author": s["author"], "text": re.split(r"//\s*@", s["text"])[0], "at": s["at"], "url": s["url"]})
                mine = [p for p in posts if p["uid"] == home and own_words(p)]
                there = {p["id"] for p in mine if not p.get("said")}
                return [*mine, *{d["id"]: d for p in mine if (d := first_words(p)) and d["id"] not in there}.values()]
            except Locked:
                self.store.meta(f"shut:{home}", (now() + dt.timedelta(days=3)).isoformat())
                rest()

        def mine(word: str) -> list[dict]:
            posts = wb.search(f"{words[0]} {word}")
            self.echo += [x for p in posts if (x := self._echo(p, home))]
            return [p for p in posts if p["uid"] == home and own_words(p)]
        out = mine(words[1])
        if words[1] == "出席成员" and not any(now() - p["at"] < dt.timedelta(days=8) for p in out):  # 行程里不写「出席成员」的团
            rest()
            out += mine("特典")
            days = {*self.soon.get(home, {}).get("days", ())}
            if not any(days & seats(p["text"], p["at"], self.crew(home), [words[0]]).keys() for p in out):  # 还没找到要演那几天的名单：也有写「出演成员」的
                rest()
                out += mine("出演成员")
        return out

    def below(self, wb, p: dict, rest) -> dict:
        """「特典时间:以此帖评论区公告为准」：快演的时候去评论区看官号补的那句，接在原处。"""
        text = unicodedata.normalize("NFKC", p["text"])
        if p.get("said") or p.get("via") or p.get("long") or not (m := _IN_TALK.search(text)) or (self.store.meta("talk_rest") or "") > now().isoformat() or not any((d := _date(x, p["at"])) and 0 <= (d - now().date()).days <= 1 for x in _DAY.finditer(text)):
            return p
        rest()
        try:
            says = wb.comments(p)
        except Blocked:  # 只是评论看不了，帖子照听
            self.store.meta("talk_rest", (now() + dt.timedelta(hours=1)).isoformat())
            return p
        said = [t for c in sorted(says, key=lambda c: c["at"]) if (t := unicodedata.normalize("NFKC", c["text"]).strip()) and _MEET_AT.search(t)]
        return {**p, "text": text[:m.start()] + (said[-1] if re.search(r"特典|[平终前]特", said[-1]) else f"特典时间:{said[-1]}") + text[m.end():]} if said else p

    def _seat(self, wb, home: str, rest) -> int:
        self.store.meta(f"hear-at:{home}", now().isoformat())
        name = re.sub(r"[!！](?!\w)", "", self.soon[home]["names"][0])
        every = self._own(wb, home, [name, "出席成员"], rest)
        first, mine, when = every[:1], sides(*self.soon[home]["names"]), lambda p: p["said"]["at"] if p.get("said") else p.get("made") or p["at"]
        if (shut := (self.store.meta(f"shut:{home}") or "") >= now().isoformat()) and "#5" not in (self.store.meta(f"top:{home}") or ""):  # 主页锁着，看不到置顶：搜一次
            rest()
            more = [p for p in wb.search(f"{name} 成员 置顶") if p["uid"] == home and not p.get("said")]
            first = [p for p in [*more, *every] if enrolled(p["text"], mine)][:1] or [p for p in more if p.get("long")][:1] or first
        elif not shut and len(every) > 2 and not every[1].get("said") and when(every[1]) < when(every[2]):  # 第二条比下一条还旧：也是置顶的
            first = every[:2]
        self._pinned(wb, home, first, rest, {a for p in every[1:] for a in p.get("mentions") or () if not p.get("said")})
        for p in every:
            self.songs(p)
            self.first(p)
            self.route(p)
        self.herald(wb, every)
        ahead = lambda p: any((d := _date(m, p["at"])) and d.isoformat() in self.soon[home]["days"] for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"])))  # 早就写好的，说的是还没演的那天
        says = lambda p: bool(_OUT.search(t := own_words(p)["text"]) or not p.get("said") and _PLAN.search(t) or stands(t, own_words(p)["at"], [p["author"], *self.soon[home]["names"]]))  # 「平特开始啦,在五楼B区」也要听
        named = lambda p: any(g.keys() & {"here", "dots", "all"} for g in seats(p["text"], p["at"], self.crew(home), self.soon[home]["names"]).values())  # 「掉落书页:小纺、小棉」：没有那几个词，名单认得出来的也算
        posts = [p for p in every if (says(p) or not p.get("said") and named(p) or not p.get("said") and _INTRO.search(_close(unicodedata.normalize("NFKC", p["text"]))) or p["long"] and not p.get("said") and re.search(r"派对|活动|演出|公演|live|sp(?![a-z])", p["text"], re.I)) and (now() - own_words(p)["at"] < dt.timedelta(days=9) or not p.get("said") and (p in first or ahead(p)))]  # 长文前半截没提名单的，也展开看看
        n, left, hers = 0, 0, []
        read = json.loads(self.store.meta(f"heard:{home}") or "[]")
        for p in sorted(posts, key=lambda p: (now() - own_words(p)["at"] < dt.timedelta(days=9), bool(re.match(r"\W*(?:重要)?(?:通知|公告)", p["text"]) or re.search(r"剩余(?:的)?场次", p["text"])), says(p), p["at"]), reverse=True):
            if p["long"] and not p.get("said"):
                if (mark := f"{p['id']}~{EAR}") in read or left >= 3:
                    continue
                left += 1
                rest()
                if (got := wb.full_text(p)) is p and re.search(r"全文\W*$", p["text"]) and self.store.spare(f"full:{mark}", 6):  # 没取到全文，下回再看
                    continue
                p = {**p, **{k: v for k, v in got.items() if k in ("text", "mentions", "raw")}}
                read.append(mark)
                self.route(p)
            if one := not p.get("said") and introduced(p["text"]):
                self._admit(wb, home, [(*one[:2], stage_name(p["text"]))], rest)
            elif not p.get("said") and not p.get("via") and len(self.crew(home)) > 1:  # 没置顶的成员表
                self.roll(wb, {**p, "long": False}, rest)
            if says(p) or named(p):
                hers.append(p)
            else:
                self.learn(p)
        for p in sorted(hers, key=lambda p: own_words(p)["at"]):  # 从早到晚听，后面补充的才对得上前面的名单
            n += self.hear(p := self.below(wb, p, rest))
            self.learn(p)
            if not p.get("said") and not p.get("via"):
                self.sort(p)
            self.also(p)
            there, own = {d.isoformat() for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"])) if (d := _date(m, p["at"])) and d >= now().date()}, self._load(f"stand:{home}")
            if p.get("pics") and any(d in there and not any(v[0] is not None for v in own.get(d, {}).get("v", ())) for d in self.soon[home]["days"]):
                self.loose(p, True)  # 写了那天演、没写特典几点：看看图上有没有
        for p in sorted(self.echo, key=lambda p: p["at"]):
            if now() - p["at"] < dt.timedelta(days=30):
                n += self.hear(p)
                self.learn(p)
        self.store.meta(f"heard:{home}", json.dumps(read[-40:]))
        self.store.meta(f"ear:{home}", str(EAR))
        return n

    def _ear(self, wb, home: str, rest) -> int:
        """听法改进以后：知道名单写在哪几条里的，直接翻出来重听，不用再搜一遍。"""
        n, miss, today = 0, False, now().date().isoformat()
        top = [f"https://weibo.com/{home}/{wb.bid(m[1])}" for m in re.finditer(r"wb:(\d+)", self.store.meta(f"top:{home}") or "")][:1] if home.isdigit() else []  # 置顶那条常写着往后几场谁来
        for i, url in enumerate(dict.fromkeys([*top, *[*dict.fromkeys(g["k"] for d, g in sorted([*self._load(f"seat:{home}").items(), *self._load(f"stand:{home}").items()], key=lambda x: x[0]) if d >= today and "weibo.com/" in (g.get("k") or ""))][:3]])):
            if i:
                rest()
            p = wb.original(url)
            miss |= not p
            if p and p["uid"] != home:
                n += self.hear(x) if (x := self._echo(p, home)) else 0
            elif p:
                n += self.hear(p := self.below(wb, {**p, "url": url, "long": False}, rest))
                self.learn(p)
                self.sort(p)
                self.also(p)
        if not miss or not self.store.spare(f"ear~{home}~{EAR}", 3):  # 有一条没取到：过会儿再来，最多三回
            self.store.meta(f"ear:{home}", str(EAR))
        return n

    def times(self, e: dict, events: list[dict]) -> list[list]:
        """这一场的团自己写的特典时间：[团名, 开始, 结束, 平/终/前, 几点上台, 那天是不是只有这一场, 几点下台]。"""
        out = []
        for n in e["lineup"]:
            if (u := self.homes.of(n)) and (x := self._load(f"stand:{u}").get(e["date"])):
                sole = sum(n in o["lineup"] for o in events if o["date"] == e["date"]) < 2
                out += [[n, a, b, k, on, sole, x.get("z", {}).get(str(on))] for a, b, k, _, on in x["v"] if k != "无" and not only_on([a, b, k, _])]
        return out

    def stages(self, e: dict, events: list[dict]) -> dict[str, tuple[bool, list[tuple[int, int | None]]]]:
        """这一场的团自己写的几点上台：{团名: (那天是不是只有这一场, [(几点上台, 几点下台)])}。没写特典的也算。"""
        out = {}
        for n in e["lineup"]:
            if (u := self.homes.of(n)) and (x := self._load(f"stand:{u}").get(e["date"])):
                on = {int(a): b for a, b in (x.get("z") or {}).items() if str(a).isdigit()} | {v[4]: (x.get("z") or {}).get(str(v[4])) for v in x["v"] if v[4] is not None}
                if on:
                    out[n] = sum(n in o["lineup"] for o in events if o["date"] == e["date"] and o.get("status") != "cancelled") < 2, sorted(on.items())
        return out

    def _pinned(self, wb, home: str, first: list[dict], rest, met: set[str] = frozenset()) -> None:
        """置顶的那条常写着现在的成员。改过才重看一次；它不是成员表，才看第二条，那条要有「成员微博」这样的标题。"""
        if not first:
            self.store.meta(f"top:{home}", "-#5")
        marks = [f"{p['id']}@{p['at'].isoformat()}#5" for p in first]
        seen = [m for m in (self.store.meta(f"top:{home}") or "").split() if m in marks]
        for p, mark in zip(first, marks):
            if p["long"] and not p.get("said") and p["at"] > now() - dt.timedelta(days=60) and mark in seen and self.store.is_new(f"trip:{p['id']}"):  # 早先看过、没记下行程的
                rest()
                self.route({**p, **{k: v for k, v in wb.full_text(p).items() if k == "text"}})
            if mark in seen or mark != marks[0] and self._load("roll").get(home, {}).get("t") == first[0]["at"].isoformat():
                continue
            half = False
            if p["long"]:
                rest()
                if half := (got := wb.full_text(p)) is p and bool(re.search(r"全文\W*$", p["text"])):  # 没取到全文：半截的成员表会把后面几位当成走了的
                    if self.store.spare(f"full:{mark}", 6):
                        continue
                p = {**p, **{k: v for k, v in got.items() if k in ("text", "mentions")}}
            seen.append(mark)
            self.store.meta(f"top:{home}", " ".join(seen))
            if half:
                continue
            self.sort(p)
            self.route(p)
            self.store.is_new(f"trip:{p['id']}")
            us = (mark == marks[0] or _ROLL.search(p["text"])) and self._enrol(wb, home, p, met, rest)
            here = {norm_name(m["a"]) for m in self.crew(home)}
            if p["at"] > now() - dt.timedelta(days=60) and (some := parts(p["text"])) and any(norm_name(a) in here for a in re.findall(r"@([\w·\-]+)", unicodedata.normalize("NFKC", p["text"]))):
                self._admit(wb, home, [(a, next((HEARTS[h] for h, b in _TAG.findall(unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "")) if b == a), "")) for a in some][:6], rest) and self.sort(p)
            us and self.sort(p)  # 刚收进来的也标上兼任、飞行
            us = us or mark == marks[0] and roll(p, self.crew(home))
            if us:
                self._save("roll", {**self._load("roll"), home: {"t": p["at"].isoformat(), "u": us}})

    def _enrol(self, wb, home: str, p: dict, met: set[str], rest) -> list[str]:
        """成员表听官号的：颜色照它写，没收进来的补上，表上没有、官号最近也没提过的，是以前的成员。"""
        names = [*self.soon.get(home, {}).get("names", ()), p["author"]]
        rows = enrolled(p["text"], mine := sides(*names))
        if not rows:
            return []
        crew, us, lost, old, later, twin = [dict(m) for m in self.crew(home)], [], [], p["at"] < now() - dt.timedelta(days=60), {}, _twin_hearts(p["text"])
        since = [{*map(_heart, g["dots"])} for d, g in self._load(f"seat:{home}").items() if d >= now().date().isoformat() and len(g.get("dots") or ()) > 1 and g["t"] > p["at"].isoformat()]
        for a, c, sign in rows:
            sign = sign or twin.get(unicodedata.normalize("NFKC", a), "")
            m = next((m for m in crew if norm_name(m["a"]) == norm_name(a)), None) or _find(split(unicodedata.normalize("NFKC", a), mine)[0], crew)
            if old:  # 两个月没改过的表，拿来补还不知道的颜色，再看看谁不在上面
                if m:
                    m["c"] = m["c"] or c
                    us.append(m["u"])
                continue
            if m and len(us) < 20 and norm_name(m["a"]) != norm_name(a) and m["a"] not in met:  # 早先按「团名 菜菜」搜来的，可能是个陌生人：表上 @ 的那个账号真有，就换成她
                rest()
                if (u := next(iter(self._look(wb, a, rest)), None)) and u["uid"] != m["u"] and norm_name(u["name"]) == norm_name(a):
                    crew.remove(m)
                    self.store.meta(f"odd:{home}", json.dumps(sorted({*json.loads(self.store.meta(f"odd:{home}") or "[]"), m["u"]})))
                    m = None
            else:
                u = None
            if not m and len(us) < 20:
                if not u:
                    rest()
                    u = next(iter(self._look(wb, a, rest)), None)
                if not u:
                    lost.append(c)  # 表上的账号搜不到：多半是改了名字，也可能刚建不久
                    later[f"{home}|{a}"] = [c, 0, now().isoformat()]
                if not u or _away(u) or self.left(home, u["uid"]) and not self._back(home, u["uid"], p["at"]):
                    continue
                m = next((m for m in crew if m["u"] == u["uid"]), None)  # 改了名字的老成员
                if not m and c and len(since) > 1 and all(c not in x and not any(b in _LIKE.get(c, "") for b in x) for x in since) and not re.search(rf"@{re.escape(a)}[^\n@]*休", p["text"]):
                    continue  # 表写好以后公布的出席名单，场场都没有她那颗心：多半毕业了，表还没改
                if not m:
                    n, r = called(re.split(r"[_\-]", split(unicodedata.normalize("NFKC", u["name"]), mine)[0].strip("_- "))[0])
                    n = re.split(r"(?:决战|备战|倒计时|生日|毕业)?\d{3,}|(?:决战|备战|倒计时)", n)[0] or n  # 「某某备战1220某某版」
                    m = {"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{u.get('bio')} {u.get('why')}"), "p": u.get("face") or ""}
                    if not n or len(n) > 14:
                        continue
                    crew.append(m)
            if m:
                if c and m["c"] in _LIKE and c in _LIKE[m["c"]]:  # 自我介绍里写的「青色💚」，表上只放了 💚
                    c, sign = "", _BEAT[c]
                m.update({k: v for k, v in (("c", c), ("s", sign), ("h", twin.get(unicodedata.normalize("NFKC", m["a"])))) if v})  # h：两位粉色，名单上用哪一种粉心
                us.append(m["u"])
        for m in crew if not old else ():  # 账号只有罗马字的，表上写着中文名：「🌙🩷 苺音 ——「爱」@Aine_某团」
            if m["u"] in us and (n := titles(p["text"]).get(norm_name(unicodedata.normalize("NFKC", m["a"])))) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", m["n"] + m["r"]):
                m.update(n=n, r=m["n"])
        if re.search(rf"(?:出席|出勤|出演|参演)(?:成员|人员|名单)\s*:?[^\w@]*{re.escape('@' + rows[0][0])}", unicodedata.normalize("NFKC", p["text"])):  # 某一场的出席名单：不在上面的，只是那天不来
            self.keep(home, crew)
            return []
        if (had := self._load("lost")) or later:
            self._save("lost", {**{k: x for k, x in had.items() if k.partition("|")[0] != home}, **{k: had.get(k, x) for k, x in later.items()}})
        said = _key(still_named(p["text"], now().date().isoformat(), p["at"]))  # 只写了名字的（暂休、见习），也还是这个团的
        here = {u for d, g in self._load(f"seat:{home}").items() if d >= now().date().isoformat() for u in g.get("here", ())}
        gone = [m for m in crew if m["u"] not in us and m["u"] not in here and m["a"] not in met and not any(k in said for k in (_key(m["a"]), _key(m["n"] + m["r"]), _key(m["n"])) if len(k) > 1)]
        gone = [m for m in gone if not lost or "" not in lost and m["c"] and m["c"] not in lost]
        if old:  # 不在表上，自己也很久不提这个团了，才是以前的成员；后来加入的会一直提
            quiet = [m for m in gone[:5] if self._still(wb, m["u"], mine, rest) == ""] if len(us) > 2 and len(gone) <= len(us) else []
            if quiet:
                self.bye.update({f"{home}|{m['u']}": p["at"].date().isoformat() for m in quiet})
                self._save("bye", self.bye)
                self.at = None
            self.keep(home, [m for m in crew if m not in quiet])
            return []
        if len(us) > 2 and len(gone) <= len(us):
            crew = [m for m in crew if m not in gone]
            self.store.meta(f"off:{home}", json.dumps(sorted({*json.loads(self.store.meta(f"off:{home}") or "[]"), *(m["u"] for m in gone)} - {*us})))
        self.keep(home, crew)
        return us

    def roll(self, wb, p: dict, rest=lambda: None) -> int:
        """新团、主页锁着的团：路过的微博里正好是官号自己写的成员表，直接照它收进来。一条只介绍一位的「成员解禁 粉色担当 @某某」，她还不在册的也收。"""
        home = str(p["uid"])
        if not (p.get("via") or p.get("said")) and home in self.soon and now() - p["at"] < dt.timedelta(days=45) and (one := introduced(p["text"])):
            mine = sides(*self.soon[home].get("names", ()))
            if not any(norm_name(m["a"]) == norm_name(one[0]) and m["c"] and (one[1] in ("", m["c"]) or m["u"] not in self.part(home)) and not misnamed(m, stage_name(p["text"]), mine) for m in self.crew(home)) and self.store.is_new(f"roll:{p['id']}"):
                try:
                    return self._admit(wb, home, [(*one[:2], stage_name(p["text"]))], rest)
                except Exception:  # 被拦了：下回再说
                    self.store.forget(f"roll:{p['id']}")
                    self.store.meta(f"seek:{home}|{norm_name(one[0])}", "")
            return 0
        if not (p.get("via") or p.get("said") or p.get("long")) and home in self.soon and (some := unlisted(p["text"], self.crew(home))):
            self._seek_later(home, some, sides(*self.soon[home].get("names", ()), p["author"]) if (p.get("made") or p["at"]) > now() - dt.timedelta(days=21) else set())
        if p.get("via") or p.get("said") or p.get("long") or home not in self.soon or len(rows := enrolled(p["text"], sides(*self.soon[home].get("names", ()), p["author"]))) < 3:
            return 0
        if len(crew := self.crew(home)) > 1:  # 名单里才两三位、官号的成员表上还有一大半没收进来：也照表补齐。一两位没收的，等出席名单里见到了再找
            have = {_plain_id(a) for m in crew for a in (m["a"], m.get("k")) if a} | {_key(m["n"] + (m.get("r") or "")) for m in crew}
            need = [a for a, *_ in rows if _plain_id(a) not in have and _key(re.split(r"[_\-]", a)[0]) not in have]
            if len(need) * 2 < len(rows) or now() - p["at"] > dt.timedelta(days=45) or not _MEMBERS.search(p["text"][:p["text"].find("@")]):
                return 0
        if not self.store.is_new(f"roll:{p['id']}"):
            return 0
        try:
            return len(self._enrol(wb, home, p, set(), rest))
        except Exception:  # 被拦了：下回再说
            self.store.forget(f"roll:{p['id']}")
            return 0

    def _admit(self, wb, home: str, rows: list[tuple], rest) -> int:
        """官号一条一位介绍的、成员表下面单列的兼任、飞行、支援、暂休：还没收进来的，查到账号就补上。rows：[(账号, 颜色, 介绍里写的名字)]"""
        crew, mine, new, met = [dict(m) for m in self.crew(home)], sides(*self.soon.get(home, {}).get("names", ())), 0, set()
        for a, c, *said in rows:
            k = f"seek:{home}|{norm_name(a)}"
            m = next((m for m in crew if norm_name(m["a"]) == norm_name(a)), None)
            met |= {m["u"]} if m and said else set()
            if m and m["c"] and c in _LIKE and m["c"] in _LIKE[c]:  # 介绍里写的是「青色💚」
                m["s"], m["c"], new = _BEAT[m["c"]], c, new + 1
            elif m and c and (not m["c"] and all(x["c"] != c for x in crew) or c != m["c"] and self.part(home).get(m["u"], [""])[0] in ("飞行", "兼任", "支援")):  # 来支援的「担当色-白色」：她在自己团里是粉色
                m["c"], new = c, new + 1
            if m and said and (name := misnamed(m, said[0], mine)):
                (m["n"], m["r"]), new = name, new + 1
            if m or (self.store.meta(k) or "") > (now() - dt.timedelta(days=9)).isoformat():
                continue
            self.store.meta(k, now().isoformat())
            rest()
            u = next(iter(self._look(wb, a, rest)), None)
            if not u or u["uid"] == home or _away(u) or _STAFF.search(u["name"]) or self.left(home, u["uid"]):
                continue
            if m := next((m for m in crew if m["u"] == u["uid"]), None):
                m["c"] = m["c"] or c
                continue
            first = re.split(r"[_\-]", split(unicodedata.normalize("NFKC", u["name"]), mine)[0].strip("_- "))
            n, r = called(first[0] or first[-1])
            if said and said[0] and not any(s in _key(u["name"]) for s in mine) and _key(said[0]) not in _key(u["name"]):  # 账号「妖妖妖r」里没写团名，官号介绍的是「Code Name:12」
                n, r = called(re.sub(r"\s*[/|]\s*", " ", said[0]))
            if n and len(n) < 15:
                crew.append({"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": c or colour(f"{u.get('bio')} {u.get('why')}"), "p": u.get("face") or ""})
                new += 1
                if said:
                    met.add(u["uid"])
                    if as_ := next((x for s in mine for x in re.findall(rf"{re.escape(s)}[\W_]*(飞行|兼任|支援)成员", unicodedata.normalize("NFKC", u.get("bio") or "").lower())), ""):  # 简介「某团.飞行成员12」
                        self._save(f"part:{home}", {u["uid"]: [as_, "", now().date().isoformat()], **self._load(f"part:{home}")})
        if new:
            self.keep(home, crew)
        if met - {*(old := json.loads(self.store.meta(f"intro:{home}") or "[]"))}:  # 官号自己介绍过的，账号里没写团名也不用再找佐证
            self.store.meta(f"intro:{home}", json.dumps(sorted(met | {*old})))
        return new

    def _lost(self, wb, x: str, rest) -> int:
        """官号的成员表上有、那时搜不到的账号：刚建的常常要过几天才搜得到，隔几天再找一次。x：「团|账号」"""
        home, _, a = x.partition("|")
        book = self._load("lost")
        if x not in book:
            return 0
        self.store.meta(f"seek:{home}|{norm_name(a)}", "")
        new = self._admit(wb, home, [(a, book[x][0])], rest)
        her = next((m["u"] for m in self.crew(home) if _plain_id(m["a"]) == _plain_id(a)), None)
        if her:
            book.pop(x)
            if (r := self._load("roll")).get(home):
                r[home]["u"] = [*dict.fromkeys([*r[home]["u"], her])]
                self._save("roll", r)
        else:
            book[x] = [book[x][0], book[x][1] + 1, now().isoformat()]
        self._save("lost", book)
        return new

    def _back(self, home: str, uid: str, at: dt.datetime) -> bool:
        """毕业半个月以后改过的成员表上又有她：是回来了。"""
        k = f"{home}|{uid}"
        if k in self.out or self.bye.get(k, "9") > (at - dt.timedelta(days=15)).date().isoformat():
            return False
        self.bye.pop(k)
        self._save("bye", self.bye)
        self.at = None
        return True

    def _faded(self, wb, home: str, rest) -> dict[str, str]:
        """没发公告、悄悄离开的：近来点名的场次都没有她，账号名、简介、认证里也去掉了团名（同团别人都带着）。再看两个月里的出席名单，三个星期、六场以上一次也没提她，才算。"""
        crew, mine, part = self.crew(home), sides(*self.soon[home]["names"]), self.part(home)
        told = [{*g["here"]} for g in self._load(f"seat:{home}").values() if g.get("here") and not g.get("all")]
        ours = lambda *s: any(x in _key(" ".join(filter(None, s))) for x in mine)
        out, away = {}, [m for m in crew if len(told) > 1 and not any(m["u"] in t for t in told) and m["u"] not in part and not self.napping(home, m["u"])]
        if not away or sum(ours(m["a"]) for m in crew if m not in away) * 2 < len(crew) - len(away) or len(away) == len(crew):
            return {}
        for m in away:
            rest()
            she = wb.profile(m["u"]) or {}
            if not she.get("name") or ours(she["name"], she.get("bio"), she.get("why")):
                continue
            rest()
            days = {}
            for p in wb.search(f"{self.soon[home]['names'][0]} 出席成员"):
                if str(p["uid"]) == home and not p.get("via") and p["at"] > now() - dt.timedelta(days=75):
                    for d, g in seats(p["text"], p["at"], crew, self.soon[home]["names"]).items():
                        days.setdefault(d, set()).update(g.get("here") or (), [m["u"]] if g.get("all") else ())
            days = {d: x for d, x in days.items() if x}
            if len(days) > 5 and not any(m["u"] in x for x in days.values()) and dt.date.fromisoformat(max(days)) - dt.date.fromisoformat(min(days)) > dt.timedelta(days=20):
                out[m["u"]] = min((dt.date.fromisoformat(min(days)) - dt.timedelta(days=1)), now().date() - dt.timedelta(days=1)).isoformat()
        return out

    def _bye(self, wb, home: str, rest) -> int:
        """官号发过的毕业公告：几个月前发的、主页锁着的，搜得到。毕业以后又回来的不算。"""
        self.store.meta(f"bye-at:{home}", (now() - dt.timedelta(days=8)).isoformat())  # 搜到一半被拦了：明天再来
        names, crew, got, today, said = self.soon[home]["names"], self.rows(home), {}, now().date(), self._load("bye-said")
        found = wb.search(f"{names[0]} 毕业 公告")
        rest()
        if own := self.store.meta(f"own:{home}"):  # 官号叫的是另一个名字
            found += wb.search(f"{own} 毕业")
            rest()
        found += wb.search(f"{names[0]} 暂休")
        rest()
        ago = (today - dt.timedelta(days=21)).isoformat()
        for m in [m for m in crew if (z := self._load("naps").get(f"{home}|{m['u']}")) and not z[1] and z[0] < ago and not self.left(home, m["u"])][:2]:  # 公告没说歇到哪天，过了三个星期：看官号后来有没有说她回来了
            found += [p for p in wb.search(m["a"]) if str(p["uid"]) == home and (p.get("long") or _BACK.search(unicodedata.normalize("NFKC", p["text"])))]
            rest()
        for p in {(p["id"], p["text"]): p for p in [*found, *wb.search(f"{names[0]} 解散")]}.values():
            ours = str(p["uid"]) == home or bool(_LEAVE.search(p["text"])) and "公告" in p["text"] and any(self.homes.of(clean_group(a)) == home for a in p["mentions"])  # 事务所代发的，写明是哪个团
            if str(p["uid"]) == home:
                self.notice(p)
            if not ours or p.get("said") or not (_LEAVE.search(p["text"]) or _REST.search(p["text"]) or _FOLD.search(p["text"]) or _BACK.search(unicodedata.normalize("NFKC", p["text"]))):
                continue
            if p["long"]:
                rest()
                p = {**p, **{k: v for k, v in wb.full_text(p).items() if k in ("text", "mentions")}}
            if str(p["uid"]) == home and p["at"] > now() - dt.timedelta(days=240):  # 没说回来的，半年多以前的公告也还算数
                self.nap(p)
            for u, d in leavers(p, crew, home).items():
                if p["at"].isoformat() >= said.get(f"{home}|{u}", "") and (d >= today.isoformat() or not self.left(home, u)):  # 官号后来又发过公告的，照后来的；已经算毕业的，写明是以后哪天才改回来
                    got[u] = max(d, got.get(u, ""))
        self.store.meta(f"bye-at:{home}", now().isoformat())
        seats = {u: d for d, g in sorted(self._load(f"seat:{home}").items()) for u in g.get("here", ())}
        for u, d in [*got.items()]:
            if d < today.isoformat() and (u in self.on(home) or seats.get(u, "") > d or d < (today - dt.timedelta(days=60)).isoformat() and self._still(wb, u, sides(*names), rest, since=d)):
                got.pop(u)
        got = {**self._faded(wb, home, rest), **got}
        if new := {f"{home}|{u}": d for u, d in got.items() if self.bye.get(f"{home}|{u}") != d}:
            self.bye.update(new)
            self._save("bye", self.bye)
            self.at = None
        return len(new)

    def on(self, home: str) -> set[str]:
        """官号写明的现在的成员。两个月以前发的名单，不当真。"""
        x = self._load("roll").get(home) or {}
        return set(x["u"]) if x and x["t"] > (now() - dt.timedelta(days=60)).isoformat() else set()

    def up(self, home: str) -> set[str]:
        """现在能上台的：成员表上单列在「暂休成员」下面的不算，写「全员」说的不是她们。"""
        return self.on(home) - {u for u, x in self.part(home).items() if x[0] == "暂休"}

    # ---- 生日 SP 的嘉宾
    def songs(self, p: dict) -> None:
        """本人或者她的官号发的歌单、嘉宾名单：记下是哪条、哪几张图，图读完了就知道请了谁。"""
        if not self.solo or p.get("via") or not SONGS.search(p["text"]):
            return
        had = self._load("songs")
        for u, x in self.solo.items():
            m = self.her(u)
            home, names = self.who(m["a"])[0] if m else "", {_key(x["name"]), *((_key(m["n"]), _key(m["r"])) if m else ())} - {""}
            hers = any(re.search(r"生日|生诞|生誕|\bsp\b|歌单|セトリ|(?:song|set)\s*list", line, re.I) and (str(p["uid"]) == u or any(n in _key(line) for n in names)) for line in p["text"].split("\n"))
            if str(p["uid"]) not in (u, home) or not hers or not any(0 <= (dt.date.fromisoformat(d) - p["at"].date()).days <= 21 for d in x["days"]):
                continue
            ats, said = invited(p["text"])
            new = {"t": p["at"].isoformat(), "k": p["url"], "p": (p.get("pics") or [])[:4], "a": [a for a in dict.fromkeys(ats) if not _STAFF.search(a) and (self.who(a) or ("", ""))[1] != u and (not m or norm_name(a) != norm_name(m["a"]))][:30], "n": said}
            old = [s for s in had.get(u, ()) if s["k"] == new["k"]]
            if (new["a"] or said or new["p"]) and (not old or len(new["a"] + said) > len(old[0]["a"] + old[0]["n"])):  # 先看到的是没展开的，展开了再记一次
                had[u] = sorted([*(s for s in had.get(u, ()) if s not in old), new], key=lambda s: s["t"])[-3:]
                self._save("songs", {k: v for k, v in had.items() if v[-1]["t"] > (now() - dt.timedelta(days=30)).isoformat()})

    def _song(self, wb, uid: str, rest) -> int:
        self.store.meta(f"song-at:{uid}", now().isoformat())
        m = self.her(uid)
        for x in dict.fromkeys([self.who(m["a"])[0] if m else uid, uid]):
            for p in self._own(wb, x, [m["n"] if m else self.solo[uid]["name"], "歌单"], rest):
                if p["long"] and SONGS.search(p["text"]):
                    rest()
                    p = {**p, **{k: v for k, v in wb.full_text(p).items() if k in ("text", "mentions")}}
                self.songs(p)
            rest()
        return 1

    def _called(self, name: str, team: str, home: str, near: set[str] = frozenset()) -> str | None:
        """歌单上的「暮暮 Fr.Diamond」是谁：名字和团都对得上；写的是事务所的，在寿星自己团里找；没写团的，再看这一场还有哪些团。"""
        hits, t = self.names.get(_key(name), []), _key(team)
        its = lambda a: any(len(s) > 2 and (s in t or len(t) > 2 and t in s) for s in map(_key, re.split(r"[_\-]", a)[1:]))
        for some in ([u for h, u in hits if h == self.homes.of(team)], [u for h, u in hits if its(self.her(u)["a"])], [u for h, u in hits if h == home], [u for h, u in hits if h in near]):
            if len(set(some)) == 1:
                return some[0]
        return None

    def guests(self, uid: str) -> tuple[list[dict], str]:
        """她的生日 SP 请了谁，写在哪条微博里。发过几张歌单的，看最新的、写了嘉宾的那张。"""
        for x in reversed(self._load("songs").get(uid) or []):
            if got := self._guests(uid, x):
                return got, x["k"]
        return [], ""

    def _guests(self, uid: str, x: dict) -> list[dict]:
        me = self.her(uid)
        home = self.who(me["a"])[0] if me else ""
        self.who("")
        got = pairs([w for p in x["p"] for w in words(notes(self.store, p)) or ()], set(self.names))
        near = self.solo.get(uid, {}).get("with") or set()
        said = [(n, "") for n in x["n"]] if 2 * sum(bool(self._called(n, "", home, near)) for n in x["n"]) >= len(x["n"]) else []  # 多半是认识的人，才当成名单
        out, seen, sure = [], Counter(_key(n) for n, _ in [*got, *said, *said]), set()
        for name, team in [*((a, "") for a in x["a"]), *said, *got]:
            u = "" if name in x["a"] else self._called(name, team, home, set() if team else near)
            m = self.face(self.her(u)["a"] if u else name) if u or name in x["a"] else None
            sure |= {_key(name)} if m or u else set()
            if m and m["u"] != uid:
                out.append({**m, "t": "" if home and (self.who(m["a"]) or [""])[0] == home else m["t"]})
            elif not u and seen[_key(name)] > 1 and 1 < len(name) < 13:  # 读错的名字不会错得一模一样
                out.append({"u": "", "n": name, "t": ""})
        return list({m["u"] or _key(m["n"]): m for m in out if m["u"] or _key(m["n"]) not in sure}.values())

    def _short(self, home: str) -> bool:
        """出席名单上的爱心比认得的人还多：册子上少了人。"""
        today = now().date().isoformat()
        return bool(crew := self.crew(home)) and any(d >= today and len({c for h in g.get("dots", ()) if (c := _heart(h))}) > len(crew) for d, g in self._load(f"seat:{home}").items())

    def _spare(self, home: str) -> set[str]:
        """出席名单上排了那颗心，册子上却没有人是那个颜色。"""
        today, crew = now().date().isoformat(), self.crew(home)
        want = {c for d, g in self._load(f"seat:{home}").items() if d >= today for h in g.get("dots") or () if (c := _heart(h))}
        return {c for c in want if not any(_near(c, m["c"]) for m in crew)}

    def _fill(self, wb, home: str, name: str, rest) -> None:
        """几个月前的「新体制公开」成员表、一条一位的介绍：只收名单上那几颗没人认的心，别的可能已经离开了。"""
        mine = sides(*self.soon.get(home, {}).get("names", ()))
        rest()
        for p in sorted(wb.search(f"{name} 公开"), key=lambda p: p["at"], reverse=True):
            if not (spare := self._spare(home)):
                return
            if str(p["uid"]) != home or p.get("via") or p.get("said") or p["at"] < now() - dt.timedelta(days=200):
                continue
            if p.get("long"):
                rest()
                p = {**p, **{k: v for k, v in wb.full_text(p).items() if k == "text"}}
            one = introduced(p["text"])
            self._admit(wb, home, [r for r in [(a, c) for a, c, _ in enrolled(p["text"], mine)] or ([(*one[:2], stage_name(p["text"]))] if one else []) if r[1] in spare], rest)

    def _crew(self, wb, home: str, rest) -> int:
        """这个团现在有谁：搜团名，看名字和认证。"""
        self.store.meta(f"crew-at:{home}", now().isoformat())
        names, had = self.soon.get(home, {}).get("names") or [""], self.crew(home)
        name = re.sub(r"[!！](?!\w)", "", names[0])
        if self._short(home):  # 官号一条一位介绍过的，兼任的那几位账号里写的是别的团
            rest()
            for p in wb.search(f"{name} 担当"):
                if str(p["uid"]) == home:
                    self.roll(wb, p, rest)
            if self._short(home):
                self._fill(wb, home, name, rest)
            had = self.crew(home)
        if len(had) < 4:  # 新团「成员解禁 (2/6)」一条介绍一位：账号还搜不到，官号的帖子先搜得到
            rest()
            for p in wb.search(f"{name} 解禁"):
                if str(p["uid"]) == home:
                    self.roll(wb, p, rest)
            had = self.crew(home)
        if len(had) < 3:  # 「新公式照披露」一行一位、带着各自的心：最近那一条上的人，账号里现在还写着团名的
            rest()
            mine, shots = sides(*names), []
            for p in wb.search(f"{name} 公式照"):
                if str(p["uid"]) == home and not (p.get("via") or p.get("said")) and p["at"] > now() - dt.timedelta(days=200):
                    if p.get("long"):
                        rest()
                        p = {**p, **{k: v for k, v in wb.full_text(p).items() if k == "text"}}
                    if rows := [(a, c) for a, c, _ in enrolled(p["text"], mine) if split(unicodedata.normalize("NFKC", a), mine)[1]]:
                        shots.append((p["at"], rows))
            if shots:
                self._admit(wb, home, max(shots, key=lambda x: x[0])[1], rest)
                had = self.crew(home)
        users = wb.users(f"{name} 偶像团体成员")
        if len(users) < 4 or len(roster(names, users, own=home)) < 3:
            rest()
            users += wb.users(name)
        for w in [*briefs(names), name][:2]:  # 「骸時鏡夢GaijiKyoumu」的成员账号里只写「骸時鏡夢」：用短的团名再搜
            if len(roster(names, users, own=home)) < 5:
                rest()
                if not (more := wb.users(f"{w} 成员")) and w != name and len(w) > 2 and not self._shared(home, w):  # 加了「成员」反而什么都搜不到：只搜团名
                    rest()
                    more = wb.users(w)
                users += more
        me = next((u for u in users if u["uid"] == home), None)
        if not me and len(roster(names, users, own=home)) < 3:  # 阵容里写「伊甸审判」，官号和成员的账号写的都是「TrialOfEden」：先看官号叫什么，再拿那个名字搜
            rest()
            if (me := wb.profile(home)) and (w := self._also(home, me)):
                rest()
                users += wb.users(w)
        if me:
            self._badge(home, me)
        if me and self._alone(me, names):
            self.keep(home, [m for m in had if m["u"] == home])  # 单独登台的，只有她自己
            return 0
        own = me["name"] if me else ""
        for a in [a for a in self._tags(wb, home, [*names, own], rest) if a not in {u["name"] for u in users}][:9]:  # 搜索只给几个，没给全的按 @ 过的账号补
            rest()
            users += self._look(wb, a, rest)
        met = {m["a"] for m in had} | self.met.get(home, set())
        users, look = list({u["uid"]: u for u in users}.values()), lambda us: {m["u"]: m for m in roster([*names, own], [u for u in us if self.homes.of(u["name"]) != u["uid"] or self._alone(u, [])], met, home) if not self._elsewhere(m["a"], home, sides(*names, own))}
        names = [*dict.fromkeys([*names, *self.soon.get(home, {}).get("names", ())])]
        away = {u["uid"] for u in users if self._sworn(u, home, sides(*names, own))}
        had, users = [m for m in had if m["u"] not in away], [u for u in users if u["uid"] not in away]
        got = look(users)
        if len({*got, *(m["u"] for m in had)}) < 3:  # 账号名里都不写团名的：官号发出席成员、应援色时 @ 的那几个
            for a in [a for a in self.near.get(home, ()) if a not in {u["name"] for u in users}]:
                rest()
                users += (new := self._look(wb, a, rest))
                got |= look(new)
                for u in new:
                    if u["uid"] not in got and not _away(u) and not _GONE.search(f"{u['why']} {u['bio']}") and not _CREW.search(f"{u['bio']} {u['why']}"):
                        first, *rest_ = re.split(r"[_\-]", unicodedata.normalize("NFKC", u["name"]).strip("_- "))
                        n, r = called(rest_[0] if rest_ and (self.homes.of(first) and not self.homes.of(rest_[0]) or sum(a.startswith(first) for a in self.near[home]) > 1) else first)  # 「鲸鱼汽水_花音」「Harumeku_柚希」是团名写在前面的
                        if n and len(n) < 15:
                            got[u["uid"]] = {"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{u['bio']} {u['why']}"), "p": u.get("face") or ""}
        for u in self._kin(home, [*names, own], users, got):
            got.pop(u)
        sure = {u["uid"] for u in users if "成员" in f"{u['why']} {u['bio']}"}
        vouched = self.on(home) | set(self.part(home)) | {*json.loads(self.store.meta(f"intro:{home}") or "[]")}  # 官号成员表上的、写明了兼任飞行的，不用再找佐证
        mine, no = sides(*names, own), [u for u in json.loads(self.store.meta(f"odd:{home}") or "[]") if u not in vouched]
        known = {m["u"] for m in had}
        for u in [u for u in got if self.left(home, u)]:
            got.pop(u)
        namesake = half([*got.values(), *(m for m in had if m["u"] not in got)], mine)
        full, team = {_key(_OFFICIAL.sub("", unicodedata.normalize("NFKC", n))) for n in [*names, own]} - {""}, lambda m: _key(split(unicodedata.normalize("NFKC", m["a"]), mine)[1])
        for u in [u for u, m in got.items() if u not in known | vouched and u not in namesake and (t := team(m)) not in mine | {""} and any(s in t for s in mine) and not any(s in t for s in full)]:
            if u in no or not (her := self._still(wb, u, full, rest)):  # 「采梦计划」「myuto_order」只沾了半个团名：微博里提过全名的才算
                got.pop(u)
                no += [u] * (u not in no and her == "")
        wide = full | {s for s in mine if not s.isascii()}  # 同名团的，提到全名或者中文那半才算
        badge = {u["uid"] for u in users if "成员" in u["why"] and any(_has(s, u["why"]) for s in (wide if u["uid"] in namesake else mine))}
        for u in [u for u in got if u not in known | vouched and got[u]["a"] not in self.near.get(home, ())] if len(known) > 2 else ():  # 人已经差不多齐了，又冒出来一个：账号两个月没动静的，是以前的
            if u in no or not self._awake(wb, u, rest):
                got.pop(u)
                no += [u] * (u not in no)
        for u in [u for u, m in got.items() if u not in vouched and not (u in known and u in badge) and (u in namesake or not split(unicodedata.normalize("NFKC", m["a"]), mine)[1])]:  # 名字里没写团名的，看看最近还提不提这个团
            if got[u]["a"] in self.near.get(home, ()) and (got[u]["a"] in self.often or u in sure) or u not in namesake and u in sure and any(s in _key(got[u]["a"]) for s in mine):  # 「阿飯KuMo-1227ReRaom」也写了团名
                continue
            her = "" if u in no or len(no) > 40 else self._still(wb, u, wide if u in namesake else mine, rest, next((x for x in users if x["uid"] == u), None))
            if her is None and u in known:  # 主页锁着看不到的老成员，先留着
                continue
            if not her:
                got.pop(u)
                no += [u] * (u not in no)
                had = [m for m in had if m["u"] != u]
            elif her != "1":
                got[u]["n"], got[u]["r"] = called(her)
        self.store.meta(f"odd:{home}", json.dumps(no))
        seen, firm = {u["uid"] for u in users}, {x[0] for x in self.book.get(home, ()) if x[4]} | self.on(home)
        crew, part = [], lambda a: split(unicodedata.normalize("NFKC", a), mine)[0]
        for m in had:
            new = got.pop(m["u"], None)
            if not new and m["u"] in seen - vouched:  # 搜到了账号，可是已经不像成员了
                if (u := next(u for u in users if u["uid"] == m["u"])) and (u["name"] != m["a"] or _GONE.search(f"{u['why']} {u['bio']}")) and not split(unicodedata.normalize("NFKC", u["name"]), mine)[1]:
                    continue
                new = {**m, "p": u["face"] or m["p"]}
            crew.append({**m, **{k: v for k, v in (new or {}).items() if v and (not m["c"] or m["u"] not in firm if k == "c" else k not in "nr" or part(m["a"]) != part(new["a"]))}} if new else m)  # 核对过的、官号的成员表上的应援色，不听简介的；账号里她的名字没变，照原来的写
        off = json.loads(self.store.meta(f"off:{home}") or "[]") if self.on(home) else []  # 官号的成员表上已经没有的
        self.keep(home, crew := [m for m in [*crew, *got.values()] if m["u"] not in off or m["a"] in met])
        read = self.read.pop(home, ())
        self._vote(home, crew, [v for p in read for v in shades(p, crew, home)])  # 翻过的微博里顺便看看应援色
        self._emblem(home, read)
        return len(crew)

    def _posts(self, wb, u: dict) -> list[dict]:
        try:
            return wb.timeline(u["uid"])
        except Locked:
            return wb.search(u["name"])

    def _awake(self, wb, uid: str, rest) -> bool:
        """这个账号还在用：两个月里发过三条以上。主页锁着看不到的，当作还在用。"""
        rest()
        try:
            return sum(now() - p["at"] < dt.timedelta(days=60) for p in wb.timeline(uid)) > 2
        except Locked:
            return True

    def _still(self, wb, uid: str, mine: set[str], rest, u: dict | None = None, since: str = "") -> str | None:
        """最近一个半月还提到这个团的，才算在团；顺便找出她的艺名。写了 since 的只看那天以后她自己写的，转发不算。"""
        rest()
        try:
            posts = wb.timeline(uid)
        except Locked:
            return None
        said = [p for p in posts if any(s in _key(p["text"] + " ".join(p["mentions"])) for s in mine) and not re.search(r"毕业|卒业|退团", p["text"]) and not (since and (p.get("via") or p["at"].date().isoformat() <= since))]
        if not any(now() - p["at"] < dt.timedelta(days=30 if p.get("via") else 45) for p in said):
            return ""
        return once(posts, uid, mine) or u and not all(called(u["name"])) and "".join(stage(u, posts, lambda s: bool(self.homes.of(s)))) or "1"

    def _doubt(self, home: str) -> set[str]:
        """官号写的出席爱心正好一人一颗，却有一种颜色全团没有人认：有人的颜色记错了。返回那几种颜色。"""
        crew = self.crew(home)
        for g in self._load(f"seat:{home}").values() if len(crew) > 1 and all(m["c"] for m in crew) else ():
            want = [_heart(h) for h in g.get("dots") or ()]
            if len({*want}) == len(want) == len(crew) and all(want) and any(not any(_near(c, m["c"]) for m in crew) for c in want):
                return {*want}
        return set()

    def _recolour(self, wb, home: str, want: set[str], rest) -> int:
        """有人的颜色记错了：一位一位看她自己怎么写。自己写的算数，跟她重了的让出来；只剩一位、一种颜色的，就是她的。"""
        crew, sure = [dict(m) for m in self.crew(home)], {}
        for m in crew:
            rest()
            said = {bio_shade((wb.profile(m["u"]) or {}).get("bio") or "", m, crew)}
            try:
                posts = [p for p in wb.timeline(m["u"]) if str(p["uid"]) == m["u"] and not p.get("said") and not p.get("via")]
            except Locked:
                posts = []
            for p in posts:
                said |= {c for a, c, n in shades(p, crew, home) if a == m["a"] and n > 2}
                said |= {HEARTS[h[0]] for l in p["text"].split("\n") if "所属" in l and len(h := re.findall(_HEART, l.replace("\ufe0f", ""))) == 1 and h[0] not in "❤♥"}  # 「所属 @某团官号 🩷」
            if len(said := (said - {""}) & want) == 1:
                sure[m["u"]] = said.pop()
        for m in crew:
            m["c"] = sure.get(m["u"]) or ("" if m["c"] in sure.values() or not any(_near(m["c"], c) for c in want) else m["c"])
        left, free = [m for m in crew if not m["c"]], {c for c in want if not any(_near(c, m["c"]) for m in crew)}
        if len(left) == len(free) == 1:
            left[0]["c"] = free.pop()
        if sure:
            self.keep(home, crew)
        return 1

    def _visitors(self, home: str) -> list[str]:
        """这个团今天起的名单上，请来的人、还没进成员表的人里，知道账号、还不知道颜色的。"""
        out, today = [], now().date().isoformat()
        for d, g in self._load(f"seat:{home}").items():
            if d >= today:
                f = finish(g, self.crew(home), self.up(home))
                some = [(self.face(n, "") or self.face(n, home), n) for k in "gp" for n in f.get(k, ())]
                out += [x["u"] for x, _ in some if x and x.get("u") and not x.get("c") and not self.her(x["u"])]
        return list(dict.fromkeys(out))

    def _visitor(self, wb, uid: str, rest) -> int:
        """不在任何一个团的成员表上的人（请来的嘉宾、练习生）：看她的简介、她自己写的话，找应援色。只有一种颜色、她自己写过的才算。"""
        keys = [k for k in self.store.meta_keys("her:") if self._load(k).get("u") == uid]
        if not keys or not (she := wb.profile(uid)):
            return 0
        m = {**self._load(keys[0]), "a": she["name"], "u": uid}
        c = bio_shade(she.get("bio") or "", m, [m]) or colour(f"{she.get('bio') or ''} {she.get('why') or ''}")
        for look, x in () if c else ((wb.timeline, uid), (wb.search, f"{she['name']} 应援色"), (wb.search, f"{she['name']} 担当")):
            rest()
            try:
                posts = look(x)
            except Locked:
                continue
            hint = lambda p: re.search(r"[担擔][当當]|應援|应援|代表色|自我介绍|自我介紹|初次见面", unicodedata.normalize("NFKC", p["text"]))
            for i in [i for i, p in enumerate(posts) if p.get("long") and str(p["uid"]) == uid and not p.get("said") and hint(p)][:2]:
                rest()
                posts[i] = wb.full_text(posts[i])
            votes = Counter(v[1] for p in posts if not p.get("said") for v in shades(p, [m], "") if v[0] == m["a"] and v[2] > 2)
            if len(votes) == 1:
                c = next(iter(votes))
                break
        for k in keys if c else ():
            self._save(k, {**self._load(k), "c": c})
        return 1

    def _hue(self, wb, uid: str, rest) -> int:
        self.store.meta(f"hue-try:{uid}", f"{now().isoformat()}#{HUE}")
        if want := self._doubt(uid):
            return self._recolour(wb, uid, want, rest)
        if not (m := self.her(uid)):
            return self._visitor(wb, uid, rest)
        home = self.who(m["a"])[0]
        rows = {h: x for h in dict.fromkeys([home, *self.book, *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))]) for x in self.crew(h) if x["u"] == uid}
        if m["c"]:  # 在两个团的，找还没有颜色的那个团
            home, m = next(((h, x) for h, x in rows.items() if not x["c"]), (home, m))
        crew = self.crew(home)
        named = lambda s, ours: any((u == home) == ours and (ours or len(rows) < 2 or u in rows) and len(k := norm_name(n)) > 2 and k in norm_name(s) for n, u in self.homes.known.items())
        fits = lambda s: len(rows) < 2 or named(s, True) and not named(s, False)  # 两个团的颜色多半不一样：写明是这个团的才算
        if (she := wb.profile(uid)) and fits(she.get("bio") or "") and (c := bio_shade(she.get("bio") or "", m, crew or [], lambda s: named(s, False))):  # 简介里就写着
            self._vote(home, crew, [(m["a"], c, 3)])
            if next((x["c"] for x in crew if x["u"] == uid), ""):
                return 1
        rest()
        for look, x in ((wb.timeline, uid), *((wb.search, f"{m['a']} {w}") for w in ("担当", "应援色", "代表色")), (wb.search, m["a"])):  # 先看她自己置顶的自我介绍，再找以前写过的「某色担当」、官号的成员介绍，再看别人怎么写
            try:
                posts = look(x)
            except Locked:
                posts = []
            posts = posts if len(rows) < 2 else [p for p in posts if fits(p["text"])]
            hint = lambda p: bool(re.search(r"[担擔][当當]|應援|应援|代表色|印象色|自我介绍|自我介紹|初次见面|成员|成員|所属|所屬|colou?r|name", unicodedata.normalize("NFKC", p["text"]), re.I))
            cut = [i for i, p in enumerate(posts) if p.get("long") and (hint(p) or str(p["uid"]) == uid and not p.get("said") and not p.get("via"))]
            for i in sorted(cut, key=lambda i: (not hint(posts[i]), str(posts[i]["uid"]) != uid))[:3]:  # 只露出开头的长帖：展开再找，读到了就停
                rest()
                posts[i] = wb.full_text(posts[i])
                if any(v[0] == m["a"] for v in shades(posts[i], crew, home)):
                    break
            said = [x for p in posts if str(p["uid"]) == home and (x := introduced(p["text"], True)) and (norm_name(x[0]) == norm_name(m["a"]) or len(m["n"]) > 1 and m["n"] in x[0])]  # 官号单独介绍她的那条，账号后来可能改过名
            self._vote(home, crew, [v for p in posts for v in shades(p, crew, home) if v[0] == m["a"]] + [(m["a"], x[1], 3) for x in said if x[1]])
            if next((x["c"] for x in crew if x["u"] == uid), ""):
                break
            rest()
        return 1

    def face(self, name: str, home: str = "") -> dict | None:
        x = self._known(name, home)
        return {**x, **dict(zip("nrc", self.aka[x["u"]]))} if x and x["u"] in self.aka else x

    def mate(self, name: str, home: str, day: str) -> dict | None:
        """名单上只写了艺名的嘉宾：姐妹团、当天同一场的团里正好有一位叫这个名字，就是她。当天没有，再看前后几场跟她们同台的团：名字三个字以上、正好就是艺名的才算。"""
        self.who("")
        mine, near = sides(*self.soon.get(home, {}).get("names", ())), self.mates.get((home, day), set())
        find = lambda near: {u: h for h, u in self.names.get(_key(name), ()) if h != home and (h in near or mine & sides(*self.soon.get(h, {}).get("names", ())))} if len(_key(name)) > 1 else {}
        hits = find(near) or {u: h for u, h in find({h for (own, _), some in self.mates.items() if own == home for h in some}).items() if len(_key(name)) > 2 and _key((self.her(u) or {}).get("n") or "") == _key(name)}
        if not hits and re.fullmatch(r"[\u4e00-\u9fff]{3,}", name) and len(all_ := {u: h for h, u in self.names.get(_key(name), ())}) == 1:  # 三个汉字以上的艺名，所有团里只有一位这么叫
            hits = {u: h for u, h in all_.items() if h != home and _key((self.her(u) or {}).get("n") or "") == _key(name)}
        if len(hits) != 1:
            return None
        (u, h), = hits.items()
        return {**m, "t": next(iter(self.soon.get(h, {}).get("names", ())), "")} if (m := self.her(u)) else None

    def starring(self, who: str, teams: list[str]) -> str | None:
        """「早川生日SP」是谁的：同场各团的名单上叫这个名字的那一位。「某团-周周生日SP」只看那个团；「某团周年SP」是整个团的。"""
        x, homes = _key(who), {h: sides(t) for t in teams if (h := self.homes.of(t))}
        for h, names in homes.items():
            if k := next((k for k in sorted(names, key=len, reverse=True) if len(k) > 2 and x.startswith(k)), None):
                if not (x := re.sub(r"^[一二三四五六七八九十\d]{0,3}周年$|^(?:oneman|专场)$", "", x[len(k):])):
                    return h
                homes = {h: names}
                break
        hers = {m["u"] for h in homes for m in self.crew(h) if len(x) > 1 and x in {_key(m["n"]), _key(m.get("r") or ""), _key(m["n"] + (m.get("r") or ""))}}
        return hers.pop() if len(hers) == 1 else None

    def _known(self, name: str, home: str) -> dict | None:
        """名单里的名字、@ 的账号是谁：先看认识的成员，再看以前查过的。写了 home 的是这个团自己的人。"""
        if home and (x := self._load(f"her:{home}|{norm_name(name)}")):
            return x
        if home and (y := self._load(f"came:{home}").get(_key(name))) and norm_name(y[0]) != norm_name(name):  # 官号介绍过她是哪个账号：别的团里同名的不是她
            x = self._known(y[0], "")
            return {**x, **(dict(zip("nr", y[1:])) if _key(name) not in _key(x["n"] + (x.get("r") or "")) else {})} if x else None
        if x := self.who(name):
            m = self.her(x[1])
            return {**m, "t": next(iter(self.soon.get(x[0], {}).get("names", ())), "") or _team_in(m)}
        x = self._load(f"her:{norm_name(name)}")
        if not x and len(_key(name)) > 4 and (old := self._load(f"face:{norm_name(name)}")) and _key(old["a"]).startswith(_key(name)):  # 以前查的，名字对得上才接着用
            x = old
        if x and _NOT_HER.search(x.get("n") or ""):  # 以前把「动漫博主」这样的身份当成了艺名
            x = {**x, **dict(zip("nr", called(x["a"])))}
        if x and not x.get("r") and x.get("n") and x.get("u") not in self.aka and (y := called(x["a"]))[1] and _key(x["n"]).startswith(_key("".join(y))):  # 以前把「漓音Ruri」整个当成了艺名
            x = {**x, **dict(zip("nr", y))}
        if x and not x.get("t") and (t := next((t for t in re.split(r"[_\-]", unicodedata.normalize("NFKC", x.get("a") or ""))[1:] if len(_key(t)) > 2 and (h not in (home, x.get("u")) if isinstance(h := self.homes.of(t), str) else norm_name(t) in self.teams)), "")):  # 认证没写，账号名后半写着是哪个团的
            x = {**x, "t": t}
        if x and (m := self.her(x.get("u") or "")) and not self.who(x["a"]) and (y := self.who(m["a"])):  # 以前查的那个账号后来改了名，人已经在另一个团的成员表上
            return {**m, "t": next(iter(self.soon.get(y[0], {}).get("names", ())), "") or x.get("t") or ""}
        return self.face(x["a"]) if x and norm_name(x["a"]) != norm_name(name) and self.who(x["a"]) else x or None

    def _elsewhere(self, name: str, home: str, mine: set[str]) -> bool:
        """「小星Hoshi_ZeroWonder」是 Zero Wonder 的，不是「Zero」的。"""
        name = re.sub(r"(?:研[修究]|预备|見習|见习|候补|练习)生$", "", unicodedata.normalize("NFKC", name))
        first, *rest = re.split(r"[_\-—·丨|/ ]+", name.strip("_- "))
        if (team := split(name, mine)[1]) and self.homes.of(team) not in (None, home):
            return True
        if _key(first) in mine or not any(_has(s, first) for s in mine) or any(_has(s, x) for s in mine for x in rest):
            return False
        return any(self.homes.of(x) not in (None, home) for x in rest)  # 「黑猫Zero_電流過載」也不是「Zero」的

    def _sworn(self, u: dict, home: str, mine: set[str]) -> bool:
        """认证写着「永昼Eternal女子偶像团体成员」、账号名里也没有这个团的，是那个团的，不是「永恆劇場_ETERNAL」的；「A2O MAY成员」不是「MAY」的。"""
        if split(unicodedata.normalize("NFKC", u["name"]), mine)[1] or u["uid"] in self.on(home) | set(self.part(home)) | {x[0] for x in self.book.get(home, ())}:
            return False
        m = re.match(r"\W*(.{2,30}?)[\s·]*(?:(?:女子|地下|偶像|女团|团体|组合|官方|现役)[\s·]*)*(?<!前)成员", unicodedata.normalize("NFKC", u["why"]))
        if not m or (there := self.homes.of(m[1])) == home:
            return False
        for run in re.findall(r"[A-Za-z0-9]+(?: +[A-Za-z0-9]+)+", m[1]):  # 我们的团名只是人家全名里的一个词：「A2O MAY」「Nova Heart」（写在前面的那个词可能是公司，团名只有三个字母的才算）
            w = [_key(x) for x in run.split()]
            if _key(run) not in mine and any(x in mine and (w[i + 1:] and w[i + 1] not in mine | _PLAIN or len(x) < 4 and i and w[i - 1] not in mine | _PLAIN) for i, x in enumerate(w)):
                return True
        return bool(there) or len(_key(m[1])) > 4 and not any(_has(s, f"{u['why']} {u.get('bio')}") for s in mine)  # 那个团还没有主页记录，可是认证、简介都没提这个团的，也是那边的

    def _kin(self, home: str, names: list[str], users: list[dict], got: dict) -> list[str]:
        """「一骑当千OneKiss」「一骑当千HiSpark」的成员账号都写「一骑当千-某某」：简介里写着另一个团，或者已经在那边的，不算这边的。"""
        mine, said = sides(*names), {u["uid"]: _key(f"{u['why']} {u['bio']}") for u in users}
        kin = {h: s for h, v in self.soon.items() if h != home and (s := sides(*v["names"])) & mine}
        both = {x for s in kin.values() for x in s & mine}
        away = {x for s in kin.values() for x in s - mine if len(x) > 3 and not any(x in y for y in mine)}
        return [u for u, m in got.items() if _key(split(unicodedata.normalize("NFKC", m["a"]), mine)[1]) in both and not any(s in said.get(u, "") for s in mine - both)
                and (any(s in said.get(u, "") for s in away) or any(u == m2["u"] for h in kin for m2 in self.crew(h)))] if both else []

    def _shared(self, home: str, word: str) -> bool:
        """「叶明hakumei」的后一半也是「薄明HAKUMEI」的名字，「電波TOXIC」的前一半「電波退廃記録」也有：单拿它去搜，搜到的是另一个团。"""
        k = _key(word)
        return any(h != home and h.lstrip("-") != home and k in n for n, h in self.homes.known.items()) or any(h != home and k in sides(*v["names"]) for h, v in self.soon.items())

    def _alone(self, u: dict, names: list[str]) -> bool:
        """个人偶像、单独登台的成员，主页是她自己的，不是团的。"""
        name, full = unicodedata.normalize("NFKC", u["name"]).strip("_- "), {_key(n) for n in names}
        if re.search(r"歌手|唱作人", u["bio"]) and not re.search(r"偶像|团|組合|组合|成员", f"{name} {u['why']} {u['bio']}"):  # 唱作歌手：搜到的「某某_同名」是别的团的
            return True
        rest = re.split(r"[_\-—丨|]+", name)[1:]
        if any(_key(x) in full for x in rest) or _key(name) in full and not _ONE.search(u["why"]) and "个人" not in u["why"] + u["bio"]:
            return False
        if not _OFFICIAL.search(name) and any(len(k := _key(x)) > 3 and any(_key(n).startswith(k) for h, v in self.soon.items() if h != u["uid"] for n in v["names"]) for x in rest):  # 「星河kira_爱恋契约」：爱恋契约是另一个团，她是那边的成员
            return True
        return bool(_ONE.search(u["why"]) or re.search(r"个人(?:势|偶像)", f"{u['why']} {u['bio']}")) or any(self.homes.of(x) not in (None, u["uid"]) for x in rest if len(x) > 2)

    def _look(self, wb, name: str, rest) -> list[dict]:
        """准确的账号名 → 这个账号。搜不到的，看她自己发的微博或者直接打开主页。"""
        found = wb.users(name)
        if u := [u for u in found if u["name"] == name][:1]:
            return u
        if len(u := [u for u in found if _plain_id(u["name"]) == _plain_id(name)]) == 1:  # 表上 @ 的是「LOVE浮遊中」，她的账号写「LOVE浮游中」
            return u
        if len(near := [u for u in found if len(_key(name)) > 5 and _key(u["name"]).startswith(_key(name))]) == 1:  # 后来在名字后面又加了字
            return near
        cut = lambda s: [x for x in re.split(r"[_\-]", unicodedata.normalize("NFKC", s)) if _key(x)]
        if not found and len(cut(name)) == 2:  # 「洛珩Roen_某团」整个搜不出来，只搜「洛珩Roen」就有
            for x in cut(name):
                rest()
                more = wb.users(x)
                if u := [u for u in more if u["name"] == name][:1]:
                    return u
                her, team = map(_key, cut(name))
                if len(her) > 3 and len(team) > 2 and len(near := [u for u in more if _key(cut(u["name"] + "_x")[0]) == her and _has(team, f"{u.get('why') or ''} {u.get('bio') or ''}")]) == 1:  # 「漓央Rio_甲团」后来改成「漓央Rio_乙团」，简介里还写着甲团
                    return near
        if len(old := cut(name)) == 2 and len(near := [u for u in found if len(new := cut(u["name"])) == 2 and any(_key(old[i]) == _key(new[i]) and len(_key(old[1 - i])) > 2 and _has(_key(old[1 - i]), new[1 - i]) for i in (0, 1))]) == 1:  # 「某团_Hinata」后来改成「某团_小菟Hinata」
            return near
        rest()
        if uid := self.uids.get(name) or next((p["uid"] for p in wb.search(name) if p["author"] == name and str(p["uid"]).isdigit()), None):  # 搜用户搜不到，她自己发的微博搜得到
            return [u] if (u := {**wb.profile(uid), "uid": str(uid)}).get("name") == name else []
        rest()
        if uid := wb.resolve(name):
            rest()
            if (u := {**wb.profile(uid), "uid": uid}).get("name") == name:
                return [u]
        return []

    def _nick(self, home: str, mine: set[str], hers: list[dict]) -> str:
        """NoraNeko 的成员都叫「某某_NRNK」：官号 @ 过的账号多半是同一个结尾，那就是团名的简称。"""
        c = Counter(m[1] for a in dict.fromkeys(unicodedata.normalize("NFKC", a) for p in hers for a in p.get("mentions") or ()) if not _OFFICIAL.search(a) and (m := re.search(r"[_\-]([^\s_\-]{3,16})$", a)))
        if not c or c.most_common(1)[0][1] < 3 or c.most_common(1)[0][1] * 2 < sum(c.values()):
            return ""
        w = c.most_common(1)[0][0]
        return "" if any(_has(s, w) for s in mine) or self.homes.of(w) not in (None, home) else "_" + w

    def _tags(self, wb, home: str, names: list[str], rest) -> list[str]:
        """官号和观众 @ 过的「成员名_团名」，提得多的在前。"""
        if home not in self.tags:
            name, mine = re.sub(r"[!！](?!\w)", "", names[0]), sides(*names)
            rest()
            posts = self._own(wb, home, [name, "出席成员"], rest)
            rest()
            posts = list({p["id"]: p for p in [*posts, *wb.search(name)]}.values())
            if sum(bool(split(unicodedata.normalize("NFKC", a), mine)[1]) for a in {a for p in posts for a in p.get("mentions") or ()}) < 2:
                rest()
                posts = list({p["id"]: p for p in [*posts, *wb.search(f"{name} 成员")]}.values())
            said = Counter(a for p in posts if now() - p["at"] < dt.timedelta(days=60) for a in dict.fromkeys([p["author"], *(p.get("mentions") or ())]))
            self.read[home] = posts
            hers = [p for p in posts if p["uid"] == home]
            if nick := self._nick(home, mine, hers):
                self.store.meta(f"nick:{home}", nick)
                self.soon.get(home, {}).get("names", []).append(nick)
                mine |= sides(nick)
            row = Counter(a for p in hers for a in dict.fromkeys(a for l in p["text"].split("\n") if re.search(rf"{_HEART}|出席|出勤|成员|看板", l) for a in p.get("mentions") or () if f"@{a}" in l))
            self.uids |= {p["author"]: p["uid"] for p in posts if p["author"]}
            by = Counter(a for a, _ in dict.fromkeys((a, p["uid"]) for p in posts for a in p.get("mentions") or () if a != p["author"]))
            self.met[home] = {a for p in hers for a in p.get("mentions") or ()} | {a for a, n in by.items() if n > 1}  # 观众自己也会起「某某_团名」：官号 @ 过，或者好几个人都 @ 过的才算
            self.often |= {a for a, n in row.items() if n > 1}
            self.near[home] = [a for a, _ in row.most_common() if not _OFFICIAL.search(a) and not _FAN.search(a) and _key(a) not in mine and not self.who(a)][:9]
            self.tags[home] = [a for a, _ in said.most_common() if not _OFFICIAL.search(a) and not _FAN.search(a) and _key(a) not in mine and split(unicodedata.normalize("NFKC", a), mine)[1]]
        return self.tags[home]

    def _told(self, home: str, name: str) -> list[str]:
        """官号介绍过她是哪个账号：[账号, 艺名, 罗马字]。"""
        return [] if "@" in name else self._load(f"came:{home}").get(_key(name.lstrip("+")), [])

    def _face(self, wb, x: str, rest) -> int:
        """名单里提到、还不认识的人。@ 的账号照着找，不管现在叫什么、毕业了没有；只写了名字的，同名的陌生人很多，要对得上团才算。"""
        home, _, name = x.partition("|")
        flag, name = re.match(r"\+?@?", name)[0], name.lstrip("+@")
        own, at = "+" in flag, "@" in flag
        told, *full = self._told(home, x.partition("|")[2]) or [""]
        key = f"{home}|{norm_name(name)}" if own and not self.crew(home) or told else norm_name(name)
        self.store.meta(f"her-on:{key}", now().isoformat())
        names = self.soon.get(home, {}).get("names") or [""]
        users = self._look(wb, told or name, rest) if at or told else []
        u = {**users[0], **(dict(zip("nr", full)) if told else {})} if users else None
        if told and not u:
            return 0
        pair: list[str] = []
        near = [] if u or len(_key(name)) < 3 or "|" in key else [m for h in self.soon for m in self.crew(h) if _key(name) in (_key(m["n"] + m["r"]), _key(m["r"] + m["n"]), _key(m["a"]))]
        if len({m["u"] for m in near}) == 1:
            u = {"uid": near[0]["u"], "name": near[0]["a"], "face": near[0]["p"], "why": "", "bio": "", "n": near[0]["n"], "r": near[0]["r"]}
        if not u:
            mine, k = sides(*names), _key(name)
            self._tags(wb, home, names, rest)
            near, hit = {home, *(m["u"] for m in self.crew(home))}, lambda a: len(k) > 1 and k in _key(a) and not _OFFICIAL.search(a) and not _FAN.search(a)

            def tagged(posts: list[dict]) -> set[str]:
                """官号、队友，或者两个以上的人 @ 过的账号里，名字对得上的。一条里还 @ 了官号、队友两个以上的，一个人说的也算。"""
                ours = {norm_name(a) for a in (*names, *(m["a"] for m in self.crew(home)))}
                with_us = lambda p: len(p.get("mentions") or ()) < 9 and sum(norm_name(a) in ours or self.homes.of(a) == home for a in p["mentions"]) > 1
                by = [(a, home if with_us(p) else str(p["uid"])) for p in posts for a in p.get("mentions") or () if hit(a) and a != p["author"]]
                return {a for a, u in by if u in near or len({v for b, v in by if b == a}) > 1}
            said, more = tagged(self.read.get(home, ())) | set(filter(hit, self.met.get(home, ()))), []
            if not said and len(k) > 1:
                rest()
                said = tagged(more := wb.search(f"{names[0]} {name}"))
            pair = paired([*self.read.get(home, ()), *more], k, home) if own and not said else []
            if pair and (m := next((m for m in self.crew(home) if norm_name(m["a"]) == norm_name(pair[0])), None)):  # 早就收进来了，只是账号上写的是另一个名字
                self.keep(home, [{**x, "n": pair[1], "k": "|".join(dict.fromkeys(filter(None, [*(x.get("k") or "").split("|"), x["n"]])))} if x["u"] == m["u"] else x for x in self.crew(home)])
                return 1
            said = said or {*pair[:1]}
            u = next(iter(self._look(wb, said.pop(), rest)), None) if len(said) == 1 else None
            if u and pair:
                u = {**u, "n": pair[1], "r": pair[2] or called(re.split(r"[_\-]", split(unicodedata.normalize("NFKC", u["name"]), mine)[0].strip("_- "))[0])[1]}
            for x in [x.partition("|")[2] for x in self.bye if x.startswith(f"{home}|")][:5] if own and not u and len(k) > 1 else ():  # 从这个团毕业了的人又回来帮忙：账号还是那个，名字多半改过
                rest()
                if (v := wb.profile(x)) and v.get("uid") and _key(v["name"]).startswith(k):
                    u = v
                    break
            if u and not pair and not split(unicodedata.normalize("NFKC", u["name"]), mine)[1]:  # 账号叫「某某某某世界Koe」，名单里写的是 koe
                her = called(re.split(r"[_\-]", u["name"].strip("_-"))[0])
                u = {**u, **dict(zip("nr", her if k in map(_key, her) and len(her[0]) < 6 else plain(name)))}
        if not u:
            short = min((s for w in names for s in _RUN.findall(w) if _key(s) in mine), key=len, default=names[0])
            users += [v for a in self._tags(wb, home, names, rest) if k in _key(a) for v in self._look(wb, a, rest)] or wb.users(f"{short}-{name}") + wb.users(f"{name} 偶像") + (wb.users(name) if all(called(name)) else [])
            fit = {}
            for v in users:
                her, team = split(unicodedata.normalize("NFKC", v["name"]), mine)
                hers = {_key(s) for s in (*called(re.split(r"[_\-]", her)[0]), re.split(r"[_\-]", her)[0])} - {""}
                if k in hers and not _away(v) and (team or len(k) > 4 and all(called(name)) or not own and len(k) > 2 and re.search(r"偶像\S{0,4}成员|担当|特典", f"{v['why']} {v['bio']}")):
                    fit[v["uid"]] = (bool(team), v)
            best = [v for ok, v in fit.values() if ok] or [v for _, v in fit.values()]
            u = best[0] if len(best) == 1 else None
            u = u or self._by_tag(wb, name, rest)
        if not u or _away(u):
            return 0
        her, team = split(unicodedata.normalize("NFKC", u["name"]), sides(*names))
        n, r = (u["n"], u["r"]) if "n" in u else called(re.split(r"[_\-]", her)[0]) if team or re.search(r"[_\-]", u["name"].strip("_-")) else (u["name"].strip("_-"), "")
        odd = "n" not in u and not team and not re.search(r"[_\-]", u["name"].strip("_-"))
        if odd:
            rest()
            a, b = stage(u, self._posts(wb, u), lambda s: bool(self.homes.of(s)))
            n, r = (a, b) if a else (n, r)
        had = self._load(f"her:{key}")
        self._save(f"her:{key}", {"s": 2, "u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{u['bio']} {u['why']}") or (had.get("c") or "" if had.get("u") == u["uid"] else ""), "p": u.get("face") or "", "t": team_of(u["why"])})
        crew = self.crew(home)
        if own and u["uid"] not in {m["u"] for m in crew} and (team or pair):  # 名单里有她，账号也写着这个团，或者官号介绍过这是她：补进成员
            self.keep(home, [*crew, {"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{u['bio']} {u['why']}"), "p": u.get("face") or ""}])
            if pair:
                self._vote(home, self.crew(home), [v for p in [*self.read.get(home, ()), *more] for v in shades(p, self.crew(home), home)])  # 介绍她的那一行写着她的颜色
        return 1

    def _by_tag(self, wb, name: str, rest) -> dict | None:
        """账号名跟艺名对不上，自己的帖子却总带着「#人生就是某某又某某#」：认证是偶像团体成员、两条以上都带着写有这个名字的话题，又只有一位，就是她。"""
        rest()
        said: dict[str, set[str]] = {}
        for p in wb.search(f"{name} 特典") if len(_key(name)) > 1 else ():
            if not p.get("via") and any(_key(name) in _key(t) for t in re.findall(r"#([^#\n]{2,30})#", p["text"])):
                said.setdefault(str(p["uid"]), set()).add(p["url"])
        some = []
        for u in [u for u, urls in said.items() if len(urls) > 1 and not isinstance(self.homes.of(u), str)][:3]:
            rest()
            if (v := wb.profile(u)) and re.search(r"偶像\S{0,4}成员", v.get("why") or "") and not _OFFICIAL.search(v["name"]):
                some.append({**v, **dict(zip("nr", plain(name)))})
        return some[0] if len(some) == 1 else None

    # ---- 给网页
    def tell(self, homes: dict[str, str], have=lambda pid: True, shown: dict[str, int] = {}) -> dict:
        """网页要的：每个团有谁，哪天谁来。"""
        row = lambda m: [m["u"], m["n"], m.get("r") or "", m.get("c") or "", next((p for p in (self.look.get(m["u"]), m.get("p")) if p and have(p)), 0)]
        out, today = {}, (now().date() - dt.timedelta(days=1)).isoformat()
        also, quiet = self._both(homes, shown), self._load("no-table")
        for h in dict.fromkeys(homes.values()):
            crew, named = self.crew(h), any(d >= today and g.get("plus") for d, g in self._load(f"seat:{h}").items())
            sure = len(crew) == 1 and len(self.book.get(h, ())) and any(r[0] == crew[0]["u"] for r in self.book[h]) and not self.her(h)  # 核对过是一个团，暂时只查到一位
            if len(crew) < 2 and not sure and not (named and not self.her(h)):
                if m := self.her(h):  # 「某某生日SP」是她一个人的
                    came, link = self.guests(h)
                    more = [[*row(g), g.get("t") or ""] if g["u"] else ["", g["n"], "", "", 0, ""] for g in came]
                    s = {d: {"h": [0], "p": more, "k": link, "sp": 1} for d in self.solo.get(h, {}).get("days", ())} if more else {}
                    for d, g in self._load(f"seat:{h}").items():  # 一个人的也写了穿什么
                        if d >= today and (w := _dress(g.get("wear") or "")):
                            s[d] = {"h": [0], "k": g["k"], **s.get(d, {}), "w": w}
                    out[h] = {"m": [row(m)], **({"s": s} if s else {})}
                    out[h]["m"][0][4] = out[h]["m"][0][4] or self._mark(h, have)
                else:  # 一个成员都不知道，或者只知道其中一位：放团自己的头像
                    s = {d: {"w": w, "k": g["k"]} for d, g in self._load(f"seat:{h}").items() if d >= today and (w := _dress(g.get("wear") or ""))}
                    if (p := self._mark(h, have)) or s:
                        out[h] = {"m": [], "l": p, **({"s": s} if s else {})}  # l：官号的头像
                continue
            days = {}
            book = {d: g for d, g in self._load(f"seat:{h}").items() if d >= today}
            kin = {k: m for g in book.values() for n in (*g.get("guest", ()), *g.get("fly", ())) if (m := self.face(n)) for k in {_key(m["n"]), _key(m.get("r") or "")} if len(k) > 1}  # 这天只写了名字的嘉宾，别的几天写着账号
            for d, g, a in [(d, x, a) for d, g in book.items() for x, a in ((g, None), *(({**{k: g[k] for k in ("t", "k", "gone", "come", "else", "nick", "at") if k in g}, **x}, a) for a, x in g.get("two", ())))]:
                then = [m for m in crew if self.bye.get(f"{h}|{m['u']}", "9") >= d or m["u"] in g.get("here", ())]  # 那天以前就毕业了的，名单上的颜色说的不是她
                off = {m["u"] for m in crew if (z := self.napping(h, m["u"])) and z[0] <= d and (not z[1] or d <= z[1]) and d not in (z[2:] or [[]])[0] and not (g.get("all") and z[0] == z[1] and z[3:] and g.get("t", "") > z[3])}  # 只记了那一天不来的，官号后来又说「全员」：来
                f = finish(g, then if len(then) >= len(g.get("dots") or ()) else crew, (on := self.up(h)) and on | {u for u, x in self.part(h).items() if x[0] == "支援" and self.bye.get(f"{h}|{u}", "") >= d}, off)  # 「支援成员@某某将于1月3日结束支援」：到那天为止，写「全员」也有她
                f["q"] = [u for u in f.get("q", ()) if not (g.get("all") and self.part(h).get(u, "")[:1] == ["飞行"]) and u not in off]  # 正在暂休的，网页上写「暂休」，不算说不准
                if g.get("all"):  # 「全员出席」：暂休的不在里面，点了名的才算来
                    f["h"] = [u for u in f.get("h", ()) if u not in off or u in g.get("here", ())]
                if shy := {u for u in f.get("h", ()) if quiet.get(f"{h}|{u}", "9") <= d} - {*f.get("o", ())}:  # 从那天起只上台、没有特典
                    f["o"] = {**(f.get("o") or {}), **dict.fromkeys(shy, "")}
                ix = {m["u"]: i for i, m in enumerate(crew)}
                if f.get("h"):  # 名单上 @ 的是她的另一个账号、改过的名字：不是客人
                    same = {n: m["u"] for n in f.get("g", ()) if (m := self.face(n)) and m["u"] in ix}
                    f["h"], f["g"] = [*dict.fromkeys([*f["h"], *(u for u in same.values() if u not in f.get("x", ()))])], [n for n in f.get("g", ()) if n not in same]
                    f["q"] = [u for u in f["q"] if u not in f["h"]]
                x = {k: [ix[u] for u in f[k]] for k in "hxq" if f.get(k)}
                ours = lambda n: self.face(n, h) if crew or n in g.get("at", ()) else self._load(f"her:{h}|{norm_name(n)}")
                nick = lambda n, x: [x[0], *_two(alias), *x[3:]] if (alias := (g.get("nick") or {}).get(n)) and x[0] not in self.aka and not self.who(n) and (_key(alias) not in _key(x[1] + x[2]) or re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", _key(x[1] + x[2]).replace(_key(alias), "", 1))) else x  # 名单上写了怎么称呼她：「小兔@有事呼叫小兔」是小兔，「可可@可可Koko」照账号写
                lost = {k: x for x in self._load(f"lost:{h}").get("m", ()) for k in (_key(x[0]), _key(x[1]), _key(x[0] + x[1])) if len(k) > 1}  # 官号的成员表写了、账号还没搜到的
                more = lambda n, own=False: nick(n, [*row(m), m.get("t") or ""]) if (m := ours(n) if own else self.face(n)) else ["", *x, 0, ""] if own and (x := lost.get(_key(n))) else [*row(m), m["t"]] if (m := self.mate((g.get("nick") or {}).get(n, n), h, d)) else [*row(m), m.get("t") or ""] if (m := kin.get(_key((g.get("nick") or {}).get(n, n)))) else ["", x, "", "", 0, ""] if (x := (g.get("nick") or {}).get(n)) else ["", *plain(_front(split(unicodedata.normalize("NFKC", n), sides(*(k for k, v in homes.items() if v == h)))[0])), "", 0, ""]
                x |= {k: [more(n, k == "p") for n in f[k]] for k in "pg" if f.get(k)} | ({"o": {ix[u]: t for u, t in f["o"].items()}} if f.get("o") else {}) | ({"u": [f["g"].index(n) for n in f["u"] if n in f["g"]]} if f.get("u") else {})
                x |= {k: f[k] for k in "nw" if f.get(k)}
                if a is None:
                    days[d] = x | {"k": g["k"]}
                else:  # 同一天的两场，各是谁来（m：[[几点上台, 名单], …]）
                    days[d].setdefault("m", []).append([a, x])
            z = {i: x[:3] for i, m in enumerate(crew) if (x := self.napping(h, m["u"])) and not (x[3:] and x[0] == x[1] and i in days.get(x[0], {}).get("h", ()))}  # z：暂休到哪天
            b = {i: d for i, m in enumerate(crew) if (d := self.bye.get(f"{h}|{m['u']}"))}  # b：哪天毕业，之后的场次不再列她
            out[h] = {"m": [[*row(m), *(["", *also[h][m["u"]]] if m["u"] in also.get(h, ()) else [])] for m in crew], **({"z": z} if z else {}), **({"b": b} if b else {}), **({"g": 1, "l": self._mark(h, have)} if len(crew) < 2 else {}), **({"s": days} if days else {})}  # g：是一个团，只是还没认全
        for h in dict.fromkeys(homes.values()):  # t：自己写的特典时间
            if t := {d: v for d, x in self._load(f"stand:{h}").items() if d >= today and (v := [[*v, *([z] if (z := x.get("z", {}).get(str(v[4]))) else [])] for v in x["v"] if v[0] is not None or v[2] or v[3] or only_on(v) and v[4] is not None])}:  # 只知道几点截止的，网页上没法列；第六项是几点下台
                out.setdefault(h, {"m": []})["t"] = t
        return out

    def _both(self, homes: dict[str, str], shown: dict[str, int] = {}) -> dict[str, dict[str, list[str]]]:
        """团 → 成员 → [另一个团, 在这个团算什么]：在两个团的，在兼任、飞行的那边写「所属哪个团」，在自己团这边写「兼任哪个团」。"""
        name, at, live, seen = {}, {}, set(homes.values()), self.store.counts()
        for n in sorted({**seen, **dict.fromkeys(homes, 0)}, key=lambda n: (bool(re.search(r"\+|sp$|生[诞誕]", n, re.I)), -shown.get(n, 0), n not in homes, -seen.get(n, 0), n)):  # 出现最多的那种写法，「某某+解散SP」排在后面
            if h := homes.get(n) or self.homes.of(n):
                name.setdefault(h, n)
        for h in dict.fromkeys([*self.book, *homes.values(), *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))]):
            for m in self.crew(h) if h in name else ():
                if m["u"] != h:
                    at.setdefault(m["u"], {})[h] = m
        out, mine, same = {}, {h: sides(n) for h, n in name.items()}, {}
        for teams in at.values():
            for p in itertools.permutations(teams, 2):
                same[p] = same.get(p, 0) + 1
        part = {h: {u: x[0] for u, x in self.part(h).items() if x[0] != "暂休"} for h in name}
        for u, teams in at.items():
            for h, m in teams.items():
                role, rest = part[h].get(u, ""), [x for x in teams if x != h]
                if not role:  # 官号没有写，只看两边眼下都有场次的；好几位成员都一样的，分不出哪边是主
                    rest = [x for x in rest if x in live]
                wears = lambda x: any(_has(s, unicodedata.normalize("NFKC", m["a"])) for s in mine[x])  # 账号名里写着哪个团
                home = next((x for x in rest if not part[x].get(u)), None)
                if not role and home and same[h, home] < 3 and wears(home) and not wears(h):
                    role = "兼任"
                tag = lambda m: re.split(r"[_\-]", unicodedata.normalize("NFKC", m["a"]))[-1]
                if not role and not home and not wears(h) and (x := self.homes.of(tag(m))) and x not in (h, u) and not part[h].get(u) and any(y["u"] == u for y in self.crew(x)) and sum(self.homes.of(tag(y)) == x for y in self.crew(h)) < 3:
                    out.setdefault(h, {})[u] = [name.get(x) or tag(m), "兼任"]  # 她的账号写着另一个团，那个团的名单上也有她，只是近期没有场次
                    continue
                if role:
                    if not home:  # 那个团还没收进来：账号名写着，又认得的才写
                        tail = re.split(r"[_\-]", unicodedata.normalize("NFKC", m["a"]))[-1]
                        home = x if (x := self.homes.of(tail)) and x != h and x in name else None
                    out.setdefault(h, {})[u] = [name[home] if home else "", role]
                elif x := next((x for x in rest if part[x].get(u, "兼任") == "兼任"), None):
                    out.setdefault(h, {})[u] = [name[x], ""]
        return out

    def faces(self) -> list[str]:
        """最近几天要用的头像，近的在前。"""
        out, mug = [], lambda some: [p for m in some if m for p in (self.look.get(m.get("u")), m.get("p")) if p]
        for u in sorted(self.soon, key=lambda u: (not self.soon[u]["near"], self.soon[u]["at"])):
            out += mug(self.crew(u))
            for g in self._load(f"seat:{u}").values():
                out += mug(self.face(n, u) for n in [*g.get("guest", ()), *g.get("fly", ()), *g.get("plus", ())])
            if len(self.crew(u)) < 2 and (m := self._load(f"logo:{u}")):  # 只知道其中一位的，网页上放的也是团自己的头像
                out.append(m["p"])
        for u in self.solo:
            out += mug([self.her(u) or {} if (self.her(u) or {}).get("p") else self._load(f"logo:{u}"), *self.guests(u)[0]])
        return list(dict.fromkeys(out))
