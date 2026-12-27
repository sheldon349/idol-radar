"""一个团有谁，哪天谁来。"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from pathlib import Path

from .parser import is_other, norm_name
from .sources import Locked
from .store import now
from .tt import _SOLO, tt_rows
from .who import _OFFICIAL, _RUN, _fans, _key

# 应援色：爱心、说法 → 网页上写的颜色
HEARTS = {"❤": "红", "🧡": "橙", "💛": "黄", "💚": "绿", "💙": "蓝", "🩵": "水", "💜": "紫", "🩷": "粉", "💗": "粉", "💖": "粉", "💕": "粉", "🤍": "白", "🖤": "黑", "🩶": "灰", "🤎": "棕"}
HEXES = {"红": "#ee5566", "橙": "#ff9a4d", "黄": "#ffd147", "绿": "#6fcf86", "蓝": "#4c78e8", "水": "#62cfe6", "紫": "#a67be0", "粉": "#f78fbf", "白": "#f4f2f7", "黑": "#4a4450", "灰": "#a9a7b3", "棕": "#a9785a",
         "银": "#c9ced8", "金": "#e6bd4f", "青": "#3fbfb0"}
_NAMED = [("水", "水蓝|浅蓝|天蓝|淡蓝|海盐蓝|冰蓝|水|湖蓝|天空"), ("粉", "[草莓桃樱花玫蜜嫩浅果奶]*粉"), ("紫", "香芋|薰衣草|葡萄|[深浅淡]*紫"), ("红", "酒红|草莓红|玫红|[赤朱绯]|红"), ("绿", "薄荷|抹茶|牛油果|[青深浅草嫩]*绿"), ("青", "青"),
          ("黄", "奶黄|柠檬|鹅黄|黄"), ("橙", "橘|橙|蜜柑"), ("白", "棉花白|奶白|白"), ("黑", "黑"), ("蓝", "[深宝海]*蓝"), ("灰", "灰"), ("银", "银"), ("金", "金"), ("棕", "棕|咖啡|巧克力")]
_C = r"[\u4e00-\u9fff]{0,3}?[赤红粉橙橘黄绿青蓝水紫白黑灰银金棕]"
_SAID = re.compile(rf"({_C})色?系?[^\s担的,，。赤红粉橙橘黄绿青蓝紫白黑灰]{{0,4}}?担(?:当|(?=\W|$))|" r"(?:^|[|丨/,，·\s])\W{0,3}(?!担当|应援|代表|印象)([\u4e00-\u9fff]{1,3}色)(?=\W|$)|(?:担当|应援|代表|成员|印象)(?:色|颜色|カラー)?\s*[::丨|]?\s*([\u4e00-\u9fff]{1,5}|[^\w\s])|([\u4e00-\u9fff]{1,3})色担")

_FAN = re.compile(r"应援|后援|粉丝|[单激]推|bot|图站|招募|制作人|经纪|运营|staff|切录|纪念号|字幕|超话|动漫社|单推人|的狗$|的猫$|备用|小号|日常号", re.I)
_CREW = re.compile(r"博物|古董|工作室|手游|图频|偶像厨|只是.{0,8}(?:ota|粉丝)|(?:单|激|主)推[::]|普通ota|现役ota|不婚|摄影|coser(?!.*成员)", re.I)
_GONE = re.compile(r"毕业(?!SP|公演)|卒业|引退|已退[团圈]|退团|幕を閉じ|终止活动|停止活动|活动结束|(?<!午)前(?!线|往|进|世|台|排|方).{0,8}成员|旅程就?到这里|求职中|不做地偶|已?离开(?!了?这)|元(?!气|旦|宵).{0,8}(?:メンバー|成员)|已离[团队]|不再担任")
_IN = re.compile(r"成员|担当|所属|研修生|偶像|\bdm\b|私信|特典", re.I)
_BAN = re.compile(r"(?:禁止|不要|请勿|不可|谢绝|🚫).{0,12}(?:搬运|盗图|转载|二传|二改)|(?:搬运|盗图|转载|二传).{0,6}(?:禁止|🚫|❌|达咩)")


def hue(s: str) -> str:
    """「水蓝色」「樱花粉」「🩵」是哪一种颜色。"""
    s = (s or "").replace("\ufe0f", "").strip()
    if s[:1] in HEARTS:
        return HEARTS[s[0]]
    s = re.sub(r"色$", "", s)
    return next((c for c, p in _NAMED if re.search(rf"(?:{p})$", s)), "") or next((c for c, p in _NAMED if re.match(rf"(?:{p})(?:色|$)", s)), "")


def colour(text: str) -> str:
    """简介、自我介绍里写的应援色。"""
    text = unicodedata.normalize("NFKC", text or "").replace("\ufe0f", "")
    for m in _SAID.finditer(text):
        if c := hue(next(filter(None, m.groups()), "")):
            return c
    hearts = {HEARTS[x] for x in re.findall("[" + "".join(HEARTS) + r"](?=\s*担当)|(?<=担当)\s*[" + "".join(HEARTS) + "]", text) if x in HEARTS}
    return hearts.pop() if len(hearts) == 1 else ""


def sides(*names: str) -> set[str]:
    """一个团的几种写法：全名、中文那半、英文那半。"""
    out = set()
    for g in names:
        g = _OFFICIAL.sub("", unicodedata.normalize("NFKC", g or ""))
        out |= {s for s in (_key(g), *(_key(w) for w in _RUN.findall(g))) if len(s) >= (4 if s.isascii() else 2)}
    return out - {"偶像", "团体", "official", "idol", "project", "组合", "女团", "偶像团体"}


def called(s: str) -> tuple[str, str]:
    """「又又Coyuyu」→ (又又, Coyuyu)；只有一种写法的，后一个是空的。"""
    s = re.sub(r"[^\w\s'.·・ー〜~&]", "", unicodedata.normalize("NFKC", s)).strip(" _-.·")
    cn = "".join(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]+", s))
    en = " ".join(re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\d'.]*", s))
    return (cn, en) if cn and en else (cn or en or s, "")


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
    cuts = [(name[:m.start()], name[m.end():]) for m in re.finditer(r"[_\-—·丨|/ ]+", name)]
    for a, b in cuts:
        if _key(b) in mine or any(_has(s, b) for s in mine) and not any(_has(s, a) for s in mine):
            return a, b
    for a, b in reversed(cuts):
        if _key(a) in mine or any(_has(s, a) for s in mine) and not any(_has(s, b) for s in mine):
            return b, a
    return name, ""


def roster(names: list[str], users: list[dict], met: set[str] = frozenset(), own: str = "") -> list[dict]:
    """搜团名搜到的账号里，哪些是现在的成员。账号都叫「成员名_团名」，认证写着「某某偶像团体成员」。met：官号 @ 过的账号。"""
    mine, out = sides(*names), []
    for u in users:
        name, why, bio = unicodedata.normalize("NFKC", u["name"]), u.get("why") or "", u.get("bio") or ""
        if u["uid"] == own or _OFFICIAL.search(name) or _FAN.search(name) or is_other(u["name"], f"{why} {bio}") or _GONE.search(f"{why} {bio} {name}") or _CREW.search(f"{bio} {why}") and "成员" not in why:
            continue
        her, team = split(name, mine)
        ours = [s for s in mine if _has(s, why) or _has(s, re.sub(r"[^\w\s@-]", " ", bio))]
        if not team:
            if not ours or "成员" not in why or not any(_has(s, why) for s in mine):
                continue
            her = re.split(r"[_\-]", name)[0]
        elif not (u["name"] in met or ours and _IN.search(f"{why} {bio}") or "成员" in why
                  or _key(team) in mine and name.endswith(team) and all(called(her)) and u.get("sex") != "m" and _fans(u.get("fans")) >= 80 and not re.search(r"(?<!动漫)博主|官方|微博|店", why)):
            continue
        n, r = called(re.split(r"_", her)[0] or her)
        if not n or len(n) > 14:
            continue
        out.append({"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{bio} {why}"), "p": u.get("face") or "", **({"no": 1} if _BAN.search(bio) else {})})
    return list({_key(m["n"] + m["r"]): m for m in reversed(out)}.values())[::-1]  # 大号小号都搜到了，留排在前面的


_HEART = "[" + "".join(HEARTS) + "]"
_DAY = re.compile(r"(?<![\d.])(?<!\d:)(?:(?:20)?2\d(0[1-9]|1[0-2])([0-2]\d|3[01])|(?:(?:20)?2\d\s*[年/.\-]\s*)?(1[0-2]|0?[1-9])\s*[月/.]\s*(3[01]|[12]\d|0?[1-9]))(?!\d|\s*[-~–—]\s*\d|\s*[:点])")
_WHO = re.compile(r"^\W*(?:👩\S*|(?:本[场日次周])?\s*(?:出席|出勤|出演|参演|登场|出场|演出|到场|参加|参与)\s*(?:的?(?:成员|名单|人员|阵容|メンバー))?|成员|メンバー)\s*[::﹕丨|]\s*(.*)$")
_AWAY = re.compile(r"^\W*(?:本[场日次周])?\s*(?:缺席|请假|休演|缺勤|不出席)\s*(?:的?(?:成员|名单|人员))?\s*[::﹕丨|]\s*(.*)$")
_OUT = re.compile(r"缺席|请假|休演|无法(?:出席|出演|参加|到场)|不(?:出席|出演|参加|到场)|(?:暂时|活动)休止")
_FLY = re.compile(r"飞行(?:嘉宾|成员|参演)?|(?:特邀|神秘)?嘉宾|助演|客演|支援(?:成员|嘉宾)|✈️?|🛩️?")
_GUEST = re.compile(rf"^\W*(?:本[场日次周])?\s*(?:特邀|限定)?(?:{_FLY.pattern})\s*[::﹕丨|]?\s*(.*)$")
_WEAR = re.compile(r"^\W*(?:👗|(?:演出|舞台|活动|闪耀|见面|当日|打歌|本场)?(?:&(?:见面|特典))?\s*(?:服装|衣装|服裝|打歌服))\s*[::﹕丨|]\s*(.+)$")
_ALL = re.compile(r"全员|全体|\ball\b|全部成员", re.I)


def _find(word: str, crew: list[dict]) -> dict | None:
    """名单里写的「ruka」「可可Koko」「雨沢」是谁。"""
    k = _key(word)
    if not k:
        return None
    full = [m for m in crew if k in (_key(m["n"]), _key(m["r"]), _key(m["n"] + m["r"]), _key(m["r"] + m["n"]))]
    near = full or [m for m in crew if len(k) > 1 and (_key(m["n"]).startswith(k) or _key(m["r"]).startswith(k) and len(k) > 2 or len(_key(m["n"])) > 1 and k.startswith(_key(m["n"])))]
    return near[0] if len(near) == 1 else None


def _list(s: str, crew: list[dict], mine: set[str], got: dict, guest: bool = False) -> None:
    """一行名单：名字、@账号、应援色爱心混着写。"""
    s = s.replace("\ufe0f", "")
    for part, fly in _flights(s, guest):
        for at in re.findall(r"@([\w·\-]+)", part):
            m = next((m for m in crew if norm_name(m.get("a") or "") == norm_name(at)), None) or not fly and any(x in _key(at) for x in mine) and _find(split(unicodedata.normalize("NFKC", at), mine)[0], crew)
            if m:
                got["here"].append(m["u"])
            elif not _OFFICIAL.search(at):
                (got["plus"] if any(x in _key(at) for x in mine) and not fly else got["guest"]).append(at)
        part = re.sub(r"@[\w·\-]+", " ", part)
        if not fly:
            got["dots"] += re.findall(_HEART, part)
            got["dots"] += [c for c in re.sub(rf"{_HEART}", "", part) if unicodedata.category(c) == "So" and c not in "✨🎄👩🎤🔔"] if re.fullmatch(r"[\W_]+", part.strip() or "x") else []
        for w in re.split(r"[、,，/&+\s;；]+", re.sub(rf"{_HEART}|\([^)]*\)|[^\w\s、,，/&+·・ー'.]", " ", part)):
            if not re.search(r"\w", w) or len(w) > 16 or re.fullmatch(r"\d+|成员|嘉宾|的|和|以及|SP", w):
                continue
            m = None if fly else _find(w, crew)
            got["here"].append(m["u"]) if m else got["guest" if fly else "plus"].append(w)


def _flights(s: str, guest: bool) -> list[tuple[str, bool]]:
    """把一行名单分成自家成员和飞行嘉宾两半。「粥舟(飞行)」只算这一个人。"""
    if guest:
        return [(_FLY.sub(" ", s), True)]
    out, rest = [], s
    for m in re.finditer(rf"([^、,，/\s()]+)\s*\(\s*(?:{_FLY.pattern})\s*\)", s):
        out.append((m[1], True))
        rest = rest.replace(m[0], " ")
    a = _FLY.split(rest, 1)
    return [(a[0], False), *((x, True) for x in a[1:]), *out]


def seats(text: str, at: dt.datetime, crew: list[dict], names: list[str]) -> dict[str, dict]:
    """官号的演出情报：哪一天谁出席、谁缺席、请了哪位飞行嘉宾、穿什么。"""
    mine, out, day, more = sides(*names), {}, None, None
    text = unicodedata.normalize("NFKC", text).replace("﹕", ":")
    if not _DAY.search(text) and (m := re.search(r"本日|今[天日晚]|明[天日晚]", text)):
        day = (at.date() + dt.timedelta(days=m[0][0] == "明")).isoformat()
    for line in text.split("\n"):
        line = line.strip()
        if (d := next((x for m in _DAY.finditer(line) if (x := _date(m, at)) and at.date() - dt.timedelta(days=2) <= x <= at.date() + dt.timedelta(days=40)), None)) and not _OUT.search(line.split(":")[0]):
            day, more = d.isoformat(), None
        if _OUT.search(line) and not re.search(r"特典|切|见面会|[至起]", line) and (when := {x.isoformat() for m in _DAY.finditer(line) if (x := _date(m, at))} - {day}):  # 「12月25日 琉璃因身体不适无法出席」写在一行里
            for x in when:
                out.setdefault(x, {"here": [], "away": [], "plus": [], "guest": [], "dots": []})["away"] += [m["u"] for m in crew if any(len(k) > 1 and k in _key(line) for k in (_key(m["n"]), _key(m["n"] + m["r"])))]
            continue
        got = out.setdefault(day, {"here": [], "away": [], "plus": [], "guest": [], "dots": []}) if day else None
        if got is None:
            continue
        if m := _AWAY.match(line):
            tmp = {"here": [], "plus": [], "guest": [], "dots": []}
            _list(m[1], crew, mine, tmp)
            got["away"] += tmp["here"]
            more = None
        elif m := _GUEST.match(line):
            _list(m[1], crew, mine, got, guest=True)
            more = None if m[1].strip() else "guest"
        elif m := _WHO.match(line):
            if _ALL.search(m[1]):
                got["all"] = 1
            _list(_ALL.sub(" ", re.sub(r"全[员体]\S{0,4}", " ", m[1])), crew, mine, got)
            more = None if m[1].strip() else "here"
        elif m := _WEAR.match(line):
            if w := re.sub(r"(?:服装|衣装)$", "", re.sub(r"[^\w\s.&/+·、,~()-]", "", m[1]).strip()).strip():
                got.setdefault("wear", w[:16])
            more = None
        elif _OUT.search(line) and not re.search(r"特典|切|见面会", line):
            got["away"] += [x["u"] for x in crew if any(len(k) > 1 and k in _key(line) for k in (_key(x["n"]), _key(x["n"] + x["r"])))]
        elif more and line and not re.search(r"[::]", line):
            _list(line, crew, mine, got, guest=more == "guest")
        elif not line or re.search(r"[::]", line):
            more = None if line else more
    return {d: g for d, x in out.items() if (g := {k: list(dict.fromkeys(v)) if isinstance(v, list) and k != "dots" else v for k, v in x.items() if v}).keys() - {"wear"}}


def own_words(p: dict) -> dict | None:
    """官号自己说的话。转发自己的行程说「某某今天来不了」，看转发时写的；没写日期就是原帖说的那天。转发别人的不算。"""
    if not (s := p.get("said")):
        return None if p.get("via") else p
    if norm_name(s["author"]) != norm_name(p["author"]):
        return None
    text = re.split(r"//\s*@", s["text"])[0]
    if not _DAY.search(unicodedata.normalize("NFKC", text)) and not re.search(r"本日|今[天日晚]|明[天日晚]", text):
        days = {m[0] for m in _DAY.finditer(unicodedata.normalize("NFKC", p["text"]))}
        text = f"{days.pop()}\n{text}" if len(days) == 1 else text
    return {**p, "text": text, "at": s["at"], "url": s["url"]}


def finish(g: dict, crew: list[dict]) -> dict:
    """名单对到人：h 出席，x 缺席，q 说不准的，p 还没有账号的名字，g 飞行嘉宾，n 一共几位，hue 顺便推出来的应援色。"""
    by = {m["u"]: m for m in crew}
    here, away, plus, hue_, left = [u for u in g.get("here", ()) if u in by], [u for u in g.get("away", ()) if u in by], [], {}, []
    for n in g.get("plus", ()):
        here.append(m["u"]) if (m := _find(n, crew)) else plus.append(n)
    dots = g.get("dots", []) if len(here) + len(plus) < len(g.get("dots", ())) else []  # 名字前面的小心心只是点缀
    for h in dots:
        same = [m["u"] for m in crew if m["c"] and m["c"] == HEARTS.get(h)]
        here.append(same[0]) if len(same) == 1 else left.append(h)
    blank = [m["u"] for m in crew if not m["c"] and m["u"] not in here and m["u"] not in away]
    if len(left) == len(blank) == 1:  # 只剩一个人、一颗心
        here += blank
        hue_ = {blank[0]: HEARTS[left[0]]} if left[0] in HEARTS else {}
        left = []
    if g.get("all") or left and len(here) + len(left) >= len(crew) - len(away) > 1 or away and not (here or plus or dots):
        here, left = [u for u in by if u not in away], []
    gone = [u for u in g.get("gone", ()) if u in by]
    here, away = [u for u in dict.fromkeys(here) if u not in gone], [*away, *gone]
    maybe = [m["u"] for m in crew if left and m["u"] not in here and m["u"] not in away and (not m["c"] or m["c"] in {HEARTS.get(h) for h in left} or any(h not in HEARTS for h in left))]
    out = {"h": here, "x": [u for u in dict.fromkeys(away) if u not in here], "q": maybe, "p": plus, "g": g.get("guest", []), "n": len(here) + len(plus) + len(left) if left else 0, "w": g.get("wear", ""), "hue": hue_}
    return {k: v for k, v in out.items() if v}


def _date(m: re.Match, at: dt.datetime) -> dt.date | None:
    mon, day = int(m[1] or m[3]), int(m[2] or m[4])
    for y in (at.year, at.year + 1):
        try:
            if abs(((d := dt.date(y, mon, day)) - at.date()).days) < 180:
                return d
        except ValueError:
            pass
    return None


_TAG = re.compile(rf"({_HEART})(?:\s*[(（]?[\u4e00-\u9fff]{{1,2}}色?[)）]?)?[^\w@\n]{{0,6}}(?:(?:研修生|微博|weibo)\s*[:：]?\s*)?@([\w·\-]+)", re.I)


def shades(p: dict, crew: list[dict], home: str) -> list[tuple[str, str, int]]:
    """一条微博里，谁是什么颜色：(账号, 颜色, 几票)。官号和本人写的算三票。"""
    text = unicodedata.normalize("NFKC", p["text"]).replace("\ufe0f", "")
    n = 3 if str(p["uid"]) == home or any(m["u"] == str(p["uid"]) for m in crew) else 1
    by = {_key(m["a"]): m["a"] for m in crew}
    tags = _TAG.findall(text)
    out = [(by.get(_key(a), a), HEARTS[h], n) for h, a in tags] if len({h for h, _ in tags}) > 1 or n > 1 else [(by.get(_key(a), a), HEARTS[h], 1) for h, a in tags if h != "❤"]  # 单独一颗红心多半只是喜欢
    for m in crew:
        for name in {m["n"], m["r"]} - {""}:
            x = re.escape(name)
            if len(name) > 1 and (z := re.search(rf"({_C})色?系?[^\s担的,，。赤红粉橙橘黄绿青蓝紫白黑灰]{{0,6}}?担当[\W_]{{0,3}}(?:的|是)?(?:{x})|(?:{x})[^\n,，。@]{{0,12}}?({_C})色?担", text, re.I)) and (c := hue(z[1] or z[2])):
                out.append((m["a"], c, n + 1))
                break
            if n > 1 and len(name) > 1 and (z := re.search(rf"(?:{x})(?:{re.escape(m['r'] or m['n'])})?\s*({_HEART})(?!{_HEART})", text, re.I)):
                out.append((m["a"], HEARTS[z[1]], 1))
                break
    return out


def settle(votes: list[tuple[str, str, int]]) -> dict[str, str]:
    """几条微博说法不一样的，听多数。"""
    got: dict[str, dict[str, int]] = {}
    for a, c, n in votes:
        got.setdefault(a, {}).setdefault(c, 0)
        got[a][c] += n
    return {a: best for a, x in got.items() if x[(best := max(x, key=x.get))] > sum(x.values()) / 2}


_VIDEO = re.compile(r"([^\s@#]{2,24})的微博视频")
_PLAN = re.compile(r"出席|缺席|出勤|飞行|请假|休演|成员\s*[:：﹕]|👩|全员|(?:本周|近期|今日|活动|演出)(?:行程|情报|信息|预告|安排)|schedule", re.I)


def once(posts: list[dict], uid: str, mine: set[str]) -> str:
    """账号改了怪名字的，以前发的视频还写着「白银Hakugin_BoopyBite的微博视频」：那才是她的艺名。"""
    for p in sorted((p for p in posts if p["uid"] == uid and not p.get("via")), key=lambda p: p["at"], reverse=True):
        for m in _VIDEO.finditer(unicodedata.normalize("NFKC", p["text"])):
            her, team = split(m[1], mine)
            if team:
                return her
    return ""


def team_of(why: str) -> str:
    """认证写着「極夜NightFell女子偶像团体成员」→ 極夜NightFell。"""
    m = re.match(r"\s*(\S{2,24}?)(?:女子|地下)*偶像(?:团体|组合)?成员", why or "")
    return m[1] if m else ""


class Cast:
    """每个团有谁、哪天谁来。随程序带的 cast.json 是核对过的第一份，之后自己更新。"""

    def __init__(self, store, homes, book: Path = Path(__file__).with_name("cast.json")):
        self.store, self.homes = store, homes
        self.book = json.loads(book.read_text("utf-8")) if book.exists() else {}
        self.at: dict[str, tuple[str, str]] | None = None  # 账号 → (团, uid)
        self.soon: dict[str, dict] = {}

    # ---- 存取
    def _load(self, k: str) -> dict:
        return json.loads(self.store.meta(k) or "{}")

    def _save(self, k: str, x: dict) -> None:
        self.store.meta(k, json.dumps(x, ensure_ascii=False, separators=(",", ":")))

    def crew(self, home: str) -> list[dict]:
        if raw := self.store.meta(f"crew:{home}"):
            return json.loads(raw)
        return [dict(zip(("u", "a", "n", "r", "c", "p", "no"), x)) for x in self.book.get(home, ())]

    def keep(self, home: str, crew: list[dict]) -> None:
        if crew != self.crew(home):
            self._save(f"crew:{home}", crew)
            self.at = None

    def who(self, account: str) -> tuple[str, str] | None:
        """这个账号是哪个团的谁。"""
        if self.at is None:
            homes = dict.fromkeys([*self.book, *(k.partition(":")[2] for k in self.store.meta_keys("crew:"))])
            self.at = {norm_name(m["a"]): (h, m["u"]) for h in homes for m in self.crew(h)}
        return self.at.get(norm_name(account))

    def her(self, uid: str) -> dict | None:
        self.who("")
        h = next((h for h, u in self.at.values() if u == uid), None)
        return next((m for m in self.crew(h) if m["u"] == uid), None) if h else None

    # ---- 该看谁
    def plan(self, events: list[dict], near: set[str] = frozenset(), days: int = 8) -> dict[str, dict]:
        """最近几天要演的团：主页 → 怎么写的、最近是哪天、是不是要推送的城市。"""
        today, self.soon = now().date(), {}
        for e in sorted(events, key=lambda e: (e["date"], e.get("start") or "")):
            if e["date"] > (today + dt.timedelta(days=days)).isoformat() or e.get("status") == "cancelled":
                continue
            rows = [r[0] for r in tt_rows(self.store, e["id"])]
            for n in dict.fromkeys([*rows, *(e.get("lineup") or ())]):
                if not _SOLO.search(n) and (u := self.homes.of(n)):
                    x = self.soon.setdefault(u, {"names": [], "days": [], "near": False, "at": f"{e['date']} {e.get('start') or '99'}"})
                    x["names"] += [n] * (n not in x["names"])
                    x["days"] += [e["date"]] * (e["date"] not in x["days"])
                    x["near"] |= e.get("city") in near
        return self.soon

    def due(self) -> list[tuple[str, str]]:
        """这一轮做哪几件：先看今明两天谁出席，再补成员，再补应援色和嘉宾的账号。"""
        t, today = now(), now().date()
        old = lambda k, h: (self.store.meta(k) or "") < (t - dt.timedelta(hours=h)).isoformat()
        line = sorted(self.soon, key=lambda u: (not self.soon[u]["near"], self.soon[u]["at"]))
        far = lambda u: min((dt.date.fromisoformat(d) - today).days for d in self.soon[u]["days"])
        seat = [u for u in line if far(u) <= 3 and self.crew(u) and old(f"seat-at:{u}", (4, 9, 20, 30)[max(0, far(u))])]
        seat.sort(key=lambda u: (far(u) > 1, not self.soon[u]["near"], self.soon[u]["at"]))
        find = [u for u in sorted(line, key=lambda u: bool(self.crew(u))) if old(f"crew-at:{u}", 24 * (6 if self.crew(u) else 3))]
        lone = [m["u"] for u in line for m in self.crew(u) if not m["c"] and old(f"hue-at:{m['u']}", 24 * 12)]
        face = [f"{u}|{n}" for u in line for n in self._unknown(u) if old(f"face-at:{norm_name(n)}", 24 * 4)]
        return [*(("seat", u) for u in seat[:3]), *(("crew", u) for u in find[:2]), *(("face", x) for x in face[:1]), *(("hue", u) for u in lone[:1])]

    def _unknown(self, home: str) -> list[str]:
        """名单里写了、还不知道账号的人。"""
        out, today = [], now().date().isoformat()
        for d, g in self._load(f"seat:{home}").items():
            if d >= today:
                f = finish(g, self.crew(home))
                out += [n for n in [*f.get("p", ()), *f.get("g", ())] if not self.face(n)]
        return list(dict.fromkeys(out))

    # ---- 路过的微博
    def learn(self, p: dict) -> None:
        """谁都会 @ 成员：前面的爱心就是她的应援色。"""
        homes = {x[0] for a in p.get("mentions") or () if (x := self.who(a))}
        for h in homes if len(homes) <= 6 else ():
            crew = self.crew(h)
            blank = {m["a"]: m for m in crew if not m["c"]}
            if votes := [v for v in shades(p, crew, h) if v[0] in blank]:
                self._vote(h, crew, votes)

    def _vote(self, home: str, crew: list[dict], votes: list[tuple[str, str, int]]) -> None:
        for m in crew:
            if not m["c"] and (new := [v for v in votes if v[0] == m["a"]]):
                box = [tuple(v) for v in json.loads(self.store.meta(f"hue:{m['u']}") or "[]")] + new
                self.store.meta(f"hue:{m['u']}", json.dumps(box[-12:], ensure_ascii=False))
                if sum(v[2] for v in box) >= 3 and (c := settle(box).get(m["a"])):
                    m["c"] = c
        self.keep(home, crew)

    def hear(self, p: dict, names: list[str] = ()) -> int:
        """官号发的演出情报：哪天谁出席。同一天听最新的一条。"""
        home, crew = p["uid"], self.crew(p["uid"])
        if not crew or (p := own_words(p)) is None or now() - p["at"] > dt.timedelta(days=12):
            return 0
        names = [*names, *self.soon.get(home, {}).get("names", ()), p["author"]]
        got, book = seats(p["text"], p["at"], crew, names), self._load(f"seat:{home}")
        at, today, n = p["at"].isoformat(), (now().date() - dt.timedelta(days=1)).isoformat(), 0
        bare = lambda g: not g.keys() & {"here", "plus", "dots", "all", "guest"}  # 只说谁来不了，没有列名单
        for d, g in got.items():
            had, new = book.get(d), {**g, "t": at, "k": p["url"]}
            if d < today:
                continue
            if had and bare(had if at < had["t"] else g):  # 临时有人来不了：在名单上划掉她，其他人照旧
                less = [*had.get("gone", ()), *(had if at < had["t"] else g).get("away", ())]
                new = {**(new if at < had["t"] else had), "gone": list(dict.fromkeys(less)), "t": max(at, had["t"])}
            elif had and at < had["t"]:
                continue
            if new != had:
                book[d], n = new, n + 1
                for u, c in finish(g, crew).get("hue", {}).items():
                    self._vote(home, crew, [(m["a"], c, 3) for m in crew if m["u"] == u])
        self._save(f"seat:{home}", {d: g for d, g in sorted(book.items()) if d >= today})
        return n

    # ---- 专门去看
    def do(self, wb, what: str, x: str, rest=lambda: None) -> int:
        return {"seat": self._seat, "crew": self._crew, "hue": self._hue, "face": self._face}[what](wb, x, rest)

    def _own(self, wb, home: str, words: list[str], rest) -> list[dict]:
        """官号自己发的微博。主页锁着的，用搜索找。"""
        if (self.store.meta(f"shut:{home}") or "") < now().isoformat():
            try:
                return [p for p in wb.timeline(home) if p["uid"] == home and own_words(p)]
            except Locked:
                self.store.meta(f"shut:{home}", (now() + dt.timedelta(days=3)).isoformat())
                rest()
        return [p for p in wb.search(f"{words[0]} {words[1]}") if p["uid"] == home and own_words(p)]

    def _seat(self, wb, home: str, rest) -> int:
        self.store.meta(f"seat-at:{home}", now().isoformat())
        name = re.sub(r"[!！]", "", self.soon[home]["names"][0])
        posts = [p for p in self._own(wb, home, [name, "出席成员"], rest) if (_OUT if p.get("said") else _PLAN).search((q := own_words(p))["text"]) and now() - q["at"] < dt.timedelta(days=9)]
        n, left, hers = 0, 0, []
        read = json.loads(self.store.meta(f"read:{home}") or "[]")
        for p in sorted(posts, key=lambda p: p["at"], reverse=True):
            if p["long"] and not p.get("said"):
                if p["id"] in read or left >= 2:
                    continue
                left += 1
                rest()
                p = {**p, **{k: v for k, v in wb.full_text(p).items() if k in ("text", "mentions")}}
                read.append(p["id"])
            hers.append(p)
        for p in sorted(hers, key=lambda p: own_words(p)["at"]):  # 从早到晚听，后面补充的才对得上前面的名单
            n += self.hear(p)
            self.learn(p)
        self.store.meta(f"read:{home}", json.dumps(read[-12:]))
        return n

    def _crew(self, wb, home: str, rest) -> int:
        """这个团现在有谁：搜团名，看名字和认证。"""
        self.store.meta(f"crew-at:{home}", now().isoformat())
        names, had = self.soon.get(home, {}).get("names") or [""], self.crew(home)
        name = re.sub(r"[!！]", "", names[0])
        users = wb.users(f"{name} 偶像团体成员")
        if len(users) < 4 or len(roster(names, users, own=home)) < 3:
            rest()
            users += wb.users(name)
        own = next((u["name"] for u in users if u["uid"] == home), "")
        users = list({u["uid"]: u for u in users}.values())
        got = {m["u"]: m for m in roster([*names, own], users, {m["a"] for m in had}, home)}
        mine, no = sides(*names, own), json.loads(self.store.meta(f"odd:{home}") or "[]")
        known = {m["u"] for m in had}
        for u in [u for u, m in got.items() if u not in known and not split(unicodedata.normalize("NFKC", m["a"]), mine)[1]]:  # 名字里没写团名的，看看最近还提不提这个团
            if u in no or len(no) > 40 or not (her := self._still(wb, u, mine, rest)):
                got.pop(u)
                no += [u] * (u not in no)
            elif her != "1":
                got[u]["n"], got[u]["r"] = called(her)
        self.store.meta(f"odd:{home}", json.dumps(no))
        seen = {u["uid"] for u in users}
        crew = []
        for m in had:
            new = got.pop(m["u"], None)
            if not new and m["u"] in seen:  # 搜到了账号，可是已经不像成员了
                if (u := next(u for u in users if u["uid"] == m["u"])) and (u["name"] != m["a"] or _GONE.search(f"{u['why']} {u['bio']}")) and not split(unicodedata.normalize("NFKC", u["name"]), mine)[1]:
                    continue
                new = {**m, "p": u["face"] or m["p"]}
            crew.append({**m, **{k: v for k, v in (new or {}).items() if v and (k not in "nr" or m["a"] != new["a"])}} if new else m)
        self.keep(home, [*crew, *got.values()])
        return len(self.crew(home))

    def _still(self, wb, uid: str, mine: set[str], rest) -> str:
        """最近一个半月还提到这个团的，才算在团；顺便找出她的艺名。"""
        rest()
        try:
            posts = wb.timeline(uid)
        except Locked:
            return ""
        said = [p for p in posts if any(s in _key(p["text"] + " ".join(p["mentions"])) for s in mine) and not re.search(r"毕业|卒业|退团", p["text"])]
        if not any(now() - p["at"] < dt.timedelta(days=30 if p.get("via") else 45) for p in said):
            return ""
        return once(posts, uid, mine) or "1"

    def _hue(self, wb, uid: str, rest) -> int:
        self.store.meta(f"hue-at:{uid}", now().isoformat())
        if not (m := self.her(uid)):
            return 0
        home, crew = self.who(m["a"])[0], None
        crew = self.crew(home)
        self._vote(home, crew, [v for p in wb.search(m["a"]) for v in shades(p, crew, home) if v[0] == m["a"]])
        return 1

    def face(self, name: str) -> dict | None:
        """名单里的名字、@ 的账号是谁：先看认识的成员，再看以前查过的。"""
        if x := self.who(name):
            m = self.her(x[1])
            return {**m, "t": next(iter(self.soon.get(x[0], {}).get("names", ())), "") or (re.split(r"[_\-]", m["a"], maxsplit=1) + [""])[1]}
        x = self._load(f"face:{norm_name(name)}")
        return self.face(x["a"]) if x and norm_name(x["a"]) != norm_name(name) and self.who(x["a"]) else x or None

    def _face(self, wb, x: str, rest) -> int:
        """名单里提到、还不认识的人。@ 的账号照着找，不管现在叫什么、毕业了没有；只写了名字的，要对得上团或者偶像身份。"""
        home, _, name = x.partition("|")
        self.store.meta(f"face-at:{norm_name(name)}", now().isoformat())
        names = self.soon.get(home, {}).get("names") or [""]
        users = wb.users(name)
        u = next((u for u in users if u["name"] == name), None)
        if not u:
            rest()
            if uid := wb.resolve(name):
                rest()
                u = {**wb.profile(uid), "uid": uid}
                u = u if u.get("name") == name else None
        if not u and (near := [n for h in self.soon for m in self.crew(h) if (n := _find(name, [m]))]) and len({m["u"] for m in near}) == 1 and len(_key(name)) > 2:
            u = {"uid": near[0]["u"], "name": near[0]["a"], "face": near[0]["p"], "why": "", "bio": "", "n": near[0]["n"], "r": near[0]["r"]}
        if not u:
            rest()
            mine, k = sides(*names), _key(name)
            users += wb.users(f"{name} {re.sub(r'[!！]', '', names[0])}") + wb.users(f"{name} 偶像")
            fit = {}
            for v in users:
                her, team = split(unicodedata.normalize("NFKC", v["name"]), mine)
                hers = {_key(s) for s in (*called(re.split(r"[_\-]", her)[0]), re.split(r"[_\-]", her)[0])} - {""}
                if k in hers and not is_other(v["name"], f"{v['why']} {v['bio']}") and (team or re.search(r"偶像\S{0,4}成员|担当|特典", f"{v['why']} {v['bio']}")):
                    fit[v["uid"]] = (bool(team), v)
            best = [v for ok, v in fit.values() if ok] or [v for _, v in fit.values()]
            u = best[0] if len(best) == 1 else None
        if not u or is_other(u["name"], f"{u.get('why')} {u.get('bio')}"):
            return 0
        n, r = (u["n"], u["r"]) if "n" in u else called(re.split(r"[_\-]", u["name"])[0]) if re.search(r"[_\-]", u["name"].strip("_-")) else (u["name"], "")
        self._save(f"face:{norm_name(name)}", {"u": u["uid"], "a": u["name"], "n": n, "r": r, "c": colour(f"{u['bio']} {u['why']}"), "p": u.get("face") or "", "t": team_of(u["why"]), **({"no": 1} if _BAN.search(u["bio"]) else {})})
        return 1

    # ---- 给网页
    def tell(self, homes: dict[str, str], have=lambda pid: True) -> dict:
        """网页要的：每个团有谁，哪天谁来。"""
        row = lambda m: [m["u"], m["n"], m.get("r") or "", m.get("c") or "", m["p"] if m.get("p") and not m.get("no") and have(m["p"]) else 0]
        out, today = {}, (now().date() - dt.timedelta(days=1)).isoformat()
        for h in dict.fromkeys(homes.values()):
            crew = self.crew(h)
            if len(crew) < 2:
                if m := self.her(h):  # 「某某生日SP」是她一个人的
                    out[h] = {"m": [row(m)]}
                continue
            days = {}
            for d, g in self._load(f"seat:{h}").items():
                if d < today:
                    continue
                f = finish(g, crew)
                ix = {m["u"]: i for i, m in enumerate(crew)}
                x = {k: [ix[u] for u in f[k]] for k in "hxq" if f.get(k)}
                more = lambda n: [*row(m), m.get("t") or ""] if (m := self.face(n)) else ["", *called(split(unicodedata.normalize("NFKC", n), sides(*(k for k, v in homes.items() if v == h)))[0]), "", 0, ""]
                x |= {k: [more(n) for n in f[k]] for k in "pg" if f.get(k)}
                days[d] = x | {k: f[k] for k in "nw" if f.get(k)} | {"k": g["k"]}
            out[h] = {"m": [row(m) for m in crew], **({"s": days} if days else {})}
        return out

    def faces(self) -> list[str]:
        """最近几天要用的头像，近的在前。"""
        out = []
        for u in sorted(self.soon, key=lambda u: (not self.soon[u]["near"], self.soon[u]["at"])):
            out += [m["p"] for m in self.crew(u) if m.get("p") and not m.get("no")]
            for g in self._load(f"seat:{u}").values():
                out += [m["p"] for n in [*g.get("guest", ()), *g.get("plus", ())] if (m := self.face(n)) and m.get("p") and not m.get("no")]
        return list(dict.fromkeys(out))
