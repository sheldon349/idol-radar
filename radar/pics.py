"""海报和时间表：图片取回来存一份，图上的字读一次就记住。"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from . import sources
from .parser import CITIES, born, clean_group, clean_venue, ending, find_cam, find_city, find_end, find_perk, find_times, norm_name, relight, split_names, stages
from .store import MEND, now
from .pool import gap, key as plain_key, tidy
from .tt import _abreast, _late, _pieces, _SOLO, fit, many, match, moves, patch, read_perks, read_tables, spelled, told, unglue, whose

log = logging.getLogger("radar")
CDN = "https://wx1.sinaimg.cn"
REFERER = {"Referer": "https://weibo.com/"}  # 图床只认从微博打开的
RANK = {"主催": 0, "团体": 1, "微博": 2, "场地": 3}
READER = 1  # 读图的办法变了就加一，全部重读
TABLE = 1  # 认时间表的办法变了就加一：写着好几段时间、却没认出表的，重读一次
EYE = 3  # 换了更准的模型就加一：以前读的先用着，有空再一张张重读
PLAIN = 2  # 只用小模型读的。不是时间表的图，到这一级就够了
TINT = 4  # 取色规则改了就加一，已有的海报重新取一次
GONE = f"{READER}:3"  # 试过三回都不行的，不再试
PID = re.compile(r"[0-9A-Za-z]{20,40}")


def of(ev: dict) -> list[str]:
    """这一场各条原帖里的图，主催发的在前。"""
    own = sorted((s for s in ev["sources"] if s.get("pics") or s.get("more")), key=lambda s: RANK.get(s["kind"], 4))
    return list(dict.fromkeys(p for p in [*(p for s in own for p in [*(s.get("pics") or []), *(p for p, _ in s.get("more") or [])]), ev.get("pic") or ""] if PID.fullmatch(p)))


_CODE = re.compile(r"[0-9A-Za-z]{8}(?:gy1|ly1|ly8)([0-9a-z]{8})")  # 微博图片的编号里带着上传的时刻
_ABC = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


@lru_cache(maxsize=4096)
def shown_at(pid: str, url: str) -> str:
    """这张图最早什么时候能在这条微博里看到：发帖的时候就在，或者后来编辑时才传上去的。看不出来是空的。"""
    code, bid = _CODE.match(pid), url.rsplit("/", 1)[-1]
    if not code or "weibo.com/" not in url or not re.fullmatch("[0-9A-Za-z]{9}", bid):
        return ""
    mid = 0
    for part in (bid[:1], bid[1:5], bid[5:]):
        mid = mid * 10 ** 7 + sum(_ABC.index(c) * 62 ** i for i, c in enumerate(reversed(part)))
    made, up = (mid >> 22) + 515483463, int(code[1], 36) * .00123596 + 2810  # 换算有一分钟上下的出入
    t = up if up > made + 600 else made
    return (dt.datetime(1970, 1, 1, 8) + dt.timedelta(seconds=t)).isoformat(timespec="seconds")


def posted(ev: dict) -> dict[str, str]:
    """每张图是什么时候贴出来的。编辑微博换的图，按编辑的时间算；只改了字、图还是原来那几张，按图贴出来的时候算；主办贴过的，别人后来转贴不算。"""
    out: dict[str, str] = {}
    host = {p for s in ev["sources"] if s["kind"] == "主催" for p in [*(s.get("pics") or []), *(p for p, _ in s.get("more") or [])]}
    for s in ev["sources"]:
        for p, at in [*((p, (s.get("kept") or {}).get(p) or s.get("pics_at") or s.get("at") or "") for p in s.get("pics") or []), *(s.get("more") or [])]:
            if at and (up := shown_at(p, s.get("url") or "")):
                at = min(at, up)
            if s["kind"] == "主催" or p not in host:
                out[p] = max(out.get(p, ""), at)
    return out


def hues(store, p: str) -> tuple[int, list[str]]:
    """这张封面的主色，和它是按第几版规则取的。"""
    x = json.loads(store.meta(f"pic-tint:{p}") or "[]")
    return (x["v"], x["tint"]) if isinstance(x, dict) else (0, x)


def notes(store, pid: str) -> dict | None:
    """这张图读出来的东西：{"rows": 图上的字, "size": 尺寸}；没读过是 None。拿到的是同一份，只看不改。"""
    return _notes(raw) if (raw := store.meta(f"pic:{pid}")) else None


@lru_cache(maxsize=4096)
def _notes(raw: str) -> dict | None:
    try:
        n = json.loads(raw)
    except ValueError:
        return None
    return n if n and n.get("v") == READER and not (n.get("t", 0) < TABLE and not n.get("rows") and many(n.get("text") or [])) else None


def words(n: dict | None) -> list[str] | None:
    """图上写的字，一行一条；读过、但那时候没把字留下来的是 None。"""
    return None if not n else n["text"] if "text" in n else [r[1] for r in n["rows"]] if n.get("rows") else None


_MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_DAY = re.compile(r"(?<![\d.¥¥票价])(?<!\d:)(?:(?:20)?\d\d ?[./年-] ?|20\d\d: ?)?(1[0-2]|0?[1-9]) ?[./月-] ?(3[01]|[12]\d|0?[1-9])(?=\d{1,2}:\d\d|(?![\d:]|\.\d| ?元))[日号]?"
                  r"(?:\s*([-~–—至到&、/+])\s*(?:(\d{1,2}) ?[./月] ?)?(\d{1,2})(?![\d:]|\.\d))?")
_SOLID = re.compile(r"(?<!\d)20\d\d[/7]?(1[0-2]|0[1-9])[/17]? ?(3[01]|[12]\d|0[1-9])(?!\d)|(?<!\d)(1[0-2]|0[1-9])(3[01]|[12]\d|0[1-9])(?=\W{0,2}(?:mon|tue|wed|thu|fri|sat|sun|周|星期))", re.I)
_WORD = re.compile(r"\b(%s)[a-z]{0,6}[. ]{0,2}(3[01]|[12]\d|0?[1-9])(?![\d:])|(?<!\d)(3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?[. ]{0,2}(%s)" % (("|".join(_MON),) * 2), re.I)


_BLUR = re.compile(r"(?<![\d.])(1[0-2]|0?[1-9])([./])([0-3])([A-Z?])(?=\W{0,2}(mon|tue|wed|thu|fri|sat|sun))", re.I)


def _unblur(m: re.Match) -> str:
    """花体字的「12.27(SUN)」读成了「12.2H(SUN)」：后面写着星期几，按星期几补回来。隔七天的两个都对得上，看字母更像哪个。"""
    fit, today = [], now().date()
    for n in range(10):
        with contextlib.suppress(ValueError):
            day = min((dt.date(y, int(m[1]), int(m[3] + str(n))) for y in (today.year - 1, today.year, today.year + 1)), key=lambda d: abs(d - today))
            if "mon tue wed thu fri sat sun".split()[day.weekday()] == m[5].lower():
                fit.append(n)
    return f"{m[1]}{m[2]}{m[3]}{fit[0] if len(fit) == 1 or m[4].upper() in 'ODQCUILJZ' else fit[-1]}" if fit else m[0]


def _num(s: str) -> int:
    """「二十三」→ 23。"""
    a, ten, b = s.rpartition("十")
    return ("一二三四五六七八九".find(a) + 1 or 1) * 10 * bool(ten) + "一二三四五六七八九".find(b[:1] or "x") + 1


_CN_DAY = re.compile(r"(?<![一二三四五六七八九十第每])(十[一二]?|[一二三四五六七八九])月(三十一?|二?十[一二三四五六七八九]?|[一二三四五六七八九])日(?:\s*[-~–—至到]\s*(三十一?|二?十[一二三四五六七八九]?|[一二三四五六七八九])日)?")


def _arabic(s: str) -> str:
    """「一月二日至三日」→「1月2-3日」。"""
    return _CN_DAY.sub(lambda m: f"{_num(m[1])}月{_num(m[2])}" + (f"-{_num(m[3])}" if m[3] else "") + "日", s)


def find_days(lines: list[str]) -> set[tuple[int, int]]:
    """图上写着的日子：2026.12.26、26/12/26、12月26-27日、20261226、1226(Sat)、DEC 26。"""
    return set(_find_days(tuple(lines), now().date()))


@lru_cache(maxsize=4096)
def _find_days(lines: tuple[str, ...], _today: dt.date) -> frozenset[tuple[int, int]]:
    out = set()
    for s in (re.sub(r"(?i)\bvo[l1i]\W{0,2}\d+", " ", unicodedata.normalize("NFKC", x)) for x in lines):  # 「Vol.4」读成「Vo1.4」的，不是 1 月 4 日
        s = re.sub(r"(?<![\d./])\d{1,2}[./]\d{1,2}(?=\s*(?:个?小时|分钟|号线|倍|折|米|万(?![代达象科国])))|(?<![\d./])2[./]5(?=\s*次)", " ", s)  # 「4.5小时」「2.5次元」「5/6号线」；「12.27 万代南梦宫」「12.26 次元站」是日期
        s = re.sub(r"^\W*([67])([/.])(1[0-2]|0?[1-9])\2(3[01]|[12]\d|0?[1-9])(?!\d)", r"202\1/\3/\4", _BLUR.sub(_unblur, s))  # 「2026/12/31」前面几个字被装饰盖住了
        s = _arabic(s)
        s = re.sub(r"(?<![\d.:/])((?:1[0-2]|[1-9])[./](?:3[01]|[12]\d|[1-9]))(?=(?:1\d|2[0-3]):[0-5]\d\s*[-~–—])", r"\1 ", s)  # 「1.112:30-20:30」：日子和几点粘在一起
        for m in _DAY.finditer(s):
            a, b = int(m[1]), int(m[2])
            if b < 10 and re.match(r"[A-Z](?![A-Za-z])", s[m.end():]):
                continue  # 「12.2H(SUN)」是 12.27
            if m[3]:
                c, d = int(m[4] or a), int(m[5])
                if d > 31 or c > 12 or not 0 < (c - a) % 12 * 31 + d - b <= 12:
                    if m[3] in "-~–—" and m[4]:
                        continue  # 「11.30-11.50」是几点到几点
                else:
                    out |= {(a, x) for x in range(b, d + 1)} if c == a and m[3] not in "&、/+" else {(c, d)}
            out.add((a, b))
        out |= {(int(m[1] or m[3]), int(m[2] or m[4])) for m in _SOLID.finditer(s)}
        out |= {(_MON[(m[1] or m[4]).lower()], int(m[2] or m[3])) for m in _WORD.finditer(s)}
    return frozenset(out)


def digest(rows: list, size: list, eye: int = PLAIN) -> dict:
    """有时间表的留下整张图的字和位置，别的只留字。"""
    tables, text = read_tables(rows, size), [r[1] for r in rows]
    return {"v": READER, "eye": eye, "dates": sorted(find_days(text)), "size": size, **({"rows": rows} if tables else {"text": text[:150], **({"t": TABLE, "meet": rows if read_perks(rows, size) else []} if many(text) else {})})}


def tables(n: dict | None, names: list[str] = ()) -> list[dict]:
    """图上的时间表；表旁边没写日子的，看整张图写的是哪天。names：可能来的团，两个团名连成一条的照它拆开。"""
    ts = read_tables(unglue(n["rows"], names) if names else n["rows"], n["size"]) if n and n.get("rows") else []
    return [t if t["dates"] else {**t, "dates": sorted(find_days(words(n)))} for t in ts]


_PLAIN = re.compile(r"(?:%s)站?|\d+(?:st|nd|rd|th)|第?[\d一二三四五六七八九十]+[回场届弹周]年?|周年|生日|生诞祭?|诞生|圣诞|跨年|新年|特别|专场|演出|公演|活动|纪念|偶像|地下|拼盘|主催|待公布|名字|"
                    r"anniversary|birthday|festival|special|oneman|one man|idol|live|mini|party|stage|vol|fes|in" % "|".join(CITIES), re.I)
_ASIDE = re.compile(r"分布图|平面图|分区|观演区|贩卖|販売|通[贩販]|物[贩販](?:相关|清单|价|表|时间)|(?<![送赠])应援|(?<!签名)歌单|价目|招募|招新|须知|注意事项|流程|时间安排|闲鱼|抽选|长按识别|识别小程序|仅退货|导航(?!者|员|星)|指路|路线指引|[左右][拐转]|楼梯间|洗手间")


_PACK = re.compile(r"(?:礼包|福利|权益|票档|特典|周边)(?:一览|明细|内容|对照|说明|详情|清单)|(?:一览|明细).{0,4}(?:礼包|福利|权益)|票[种档](?:福利|权益|说明)")  # 买票送什么的那张，不是海报
_FARE = re.compile(r"\W*((?:预售|现场|普通|优先|早鸟|单人|双人|双日|单日|学生|超级|尊享)?(?:[SV]*VIP|票|普票|套票|应援票)(?:票)?)\W*", re.I)


_TICKET, _FREE = re.compile(r"\W*(?:TICKETS?|票价|门票)\W*", re.I), re.compile(r"\W*FREE\W*", re.I)
_GRATIS = re.compile(r"\W*(?:免票(?:入[场場]|[观觀][演看]|[参參]加)?|(?:全场|本场|演出|票价|票價|门票|門票)\W*免[费費])\W*|\W*(?:(?:全场|本场|演出|普通|普票|票价|门票)\W*|¥?0\W*)?(?:(?:无料|無料|免费)(?:入[场場])|入[场場](?:无料|無料|免费))\W*")
_COST = re.compile(r"\W*([1-9]\d{1,2})\s*[Rr元]\W*")
_PAID = re.compile(r"(?<!VIP)(?:普通票?|普票|单人票|预售票?|现场票?|当日票?|早鸟票?|门票|票价)\W{0,3}[1-9]\d{1,2}(?![\d:.张分日])|¥\s*[1-9]\d|会员|漫展.{0,3}票|[凭持购].{0,3}票入[场場]", re.I)


def gratis(ev: dict, store) -> bool:
    """帖子里没写票价，海报上写着「无料入场」或者「TICKET FREE」。只有日子对得上的不算：同一天还有别的场。要漫展门票才进得去的，不算免费。"""
    if re.search(r"漫展(?:门)?票", ev.get("ticket_hint") or ""):
        return False
    some = [_wrote(n) for p in of(ev) if (n := notes(store, p)) and (fit := proof(ev, n)) and not fit[0] and not fit[-1]]
    here = {*stages(ev.get("venue") or "")}  # 日子对得上，场馆也写着是这里的，算数
    some += [w for p in of(ev) if here and (n := notes(store, p)) and (fit := proof(ev, n)) and not fit[0] and fit[-1] and here & {*stages("\n".join(w := _wrote(n)))}]
    return any(_GRATIS.fullmatch(x) or _FREE.fullmatch(x) and any(map(_TICKET.fullmatch, w)) for w in some for x in w) and not any(_PAID.search(x) for w in some for x in w)


def fares(ev: dict, store) -> list[dict]:
    """帖子里没写票价，图上写了的：「普票 VIP SVIP」一排，下面「¥68 ¥148 ¥209」一排，一样多就按顺序对上；「TICKET」底下只有一个「39R」的，就是它。"""
    for p in of(ev):
        n = notes(store, p)
        if not (w := words(n)) or not (fit := proof(ev, n)) or fit[0]:
            continue
        kinds = [(m[1], "") if (m := _FARE.fullmatch(x)) else ("", int(m[1])) if (m := re.match(r"\W*[¥￥]\s*(\d{2,4})(?!\d|\.\d|\s*/)", x)) else ("", "") for x in w]
        for i in range(len(w)):
            k = next((k for k, x in enumerate(kinds[i:]) if not x[0]), len(w) - i)
            if k < 2 or i and kinds[i - 1][0]:
                continue
            j = next((j for j in range(i + k, min(i + k + 3, len(w))) if kinds[j][1]), None)
            cost = [y for _, y in kinds[j:j + k]] if j else []
            if len(cost) == k == len({t for t, _ in kinds[i:i + k]}) and all(cost) and not (kinds[j + k:] and kinds[j + k][1]) and cost == sorted(cost) and (rank := [2 * ("S" in t.upper()) + ("VIP" in t.upper()) for t, _ in kinds[i:i + k]]) == sorted(rank):
                return [{"name": t, "price": y} for (t, _), y in zip(kinds[i:i + k], cost)]
        w = _wrote(n)
        i = next((i for i, x in enumerate(w) if _TICKET.fullmatch(x)), len(w))
        cost = [(j, int(m[1])) for j, x in enumerate(w) if (m := _COST.fullmatch(x))]
        if len(cost) == 1 and 0 < (j := cost[0][0]) - i < 4 and not fit[-1] and not any(map(_GRATIS.fullmatch, w)) and not re.search(r"(?i)VIP|特典|优先|套餐|周边", "".join(w[i:j])):
            return [{"name": "票价", "price": cost[0][1]}]
    return []


def _named(title: str, hosts: list[str], text: str) -> bool:
    """图上写没写这一场的名字。「Live」「生诞祭」「上海」这些谁都写的不算，发帖人自己的名字也不算。"""
    for h in hosts:
        title = title.replace(h, " ")
    bits = re.findall(r"[a-z0-9]{4,}|[^\W\da-z_]{2,}", " ".join(norm_name(x) for x in re.split(r"[\W_]+", _PLAIN.sub(" ", title)) if x))
    got = total = 0.0
    seen = re.findall(r"[a-z0-9]{4,}", text)
    for x in bits:
        if x.isascii():
            total += len(x) / 3
            got += len(x) / 3 * (x in text or any(SequenceMatcher(None, x, y).ratio() >= 0.8 for y in seen if abs(len(x) - len(y)) < 3))
        else:
            total += len(x) - 1
            got += sum(x[i:i + 2] in text for i in range(len(x) - 1))
    return total > 0 and got >= 0.4 * total


_SPANS = re.compile(r"\d{1,2}:[0-5]\d ?[-~–—] ?\d{1,2}:[0-5]\d")


def _wrote(n: dict) -> list[str]:
    """图上的字，右下角的水印不要：写的是谁发的。"""
    return [re.sub(r"[@@].*", "", unicodedata.normalize("NFKC", x)) for x in words(n) or []]


def _acts(ev: dict, text: str) -> int:
    """图上写着这场阵容里的几组。"""
    return sum(k in text for a in ev["lineup"] if len(k := norm_name(a)) > 1)


_CUTS = r"(?:应援|拍立得|宿题|主题切|生写)"
_SHOP = re.compile(rf"电切(?:购买)?链接|{_CUTS}\W{{0,3}}(?:贩售|販售)|(?:贩售|販售)(?:开始|启动|中)\W{{0,8}}{_CUTS}|{_CUTS}[^\n]{{0,8}}(?:共\s*\d+\s*张|[¥￥]\s*\d+)")  # 「生日应援拍立得 贩售开始」：卖周边的图


_ROTA = re.compile(r"(?:\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]{0,6}|(?:周|星期)[一二三四五六日])\W{0,3}\d{1,2}:\d\d", re.I)


def _split_day(lines: list[str], ev: dict) -> bool:
    """左下角一个「2027」、右下角一个「0102」：年份和日子分开印着的，就是这一天。"""
    return not find_days(lines) and {ev["date"][:4], ev["date"][5:].replace("-", "")} <= {x.strip() for x in lines}


def _between(line: str, day: str) -> bool:
    """这一行写的「几月几日到几月几日」包不包括这一天；隔得太久的不算。"""
    for x in re.finditer(r"(?<![\d.:/])(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])日?\s*[-~–—至到]+\s*(1[0-2]|0?[1-9])[./月](3[01]|[12]\d|0?[1-9])(?![\d:])", _arabic(line)):
        with contextlib.suppress(ValueError):
            at = dt.date.fromisoformat(day)
            a, b = (min((dt.date(y, int(m), int(d)) for y in (at.year - 1, at.year, at.year + 1)), key=lambda t: abs(t - at)) for m, d in ((x[1], x[2]), (x[3], x[4])))
            if a <= at <= b and (b - a).days <= 10:
                return True
    return False


def proof(ev: dict, n: dict) -> tuple | None:
    """图上找得到这一场的日子、名字或者阵容，才算是这一场的图：越小越合适；找不到是 None。"""
    _, m, d = map(int, ev["date"].split("-"))
    lines = _wrote(n)
    text, days = norm_name(" ".join(lines)), find_days(lines)
    if _SHOP.search(" ".join(lines)) and not re.search(r"open|start|开演|开场|入场|进场", " ".join(lines), re.I):
        return None
    if len(_ROTA.findall("\n".join(lines))) >= 5:  # 场馆整月的演出表：每一行都是「星期几 几点」，不是哪一场的海报
        return None
    named = _named(ev["title"], [s["author"] for s in ev["sources"] if s.get("author")], text)
    many = _acts(ev, text) >= max(2, min(3, sum(len(norm_name(a)) > 1 for a in ev["lineup"])))
    if not days and re.search(rf"(?<!\d)0?{m}[/1l|]?0?{d}[/1l|]?{ev['date'][:4]}(?!\d)", " ".join(lines)) or _split_day(lines, ev):  # 斜线读成了 1：「1/9/2027」→「119/2027」
        days = {(m, d)}
    if (m, d) not in days and (named or many) and any(_between(x, ev["date"]) for x in lines):  # 「12月31日-1月3日」：中间的几天也在内
        days = days | {(m, d)}
    was = tuple(map(int, d0.split("-")[1:])) if (d0 := (ev.get("old") or {}).get("date")) and re.fullmatch(r"[\d-]{10}", d0) else None
    moved = (m, d) not in days and was in days  # 改期前印的海报：封面照用，上面的时间不能当真
    if len(lines) <= 6 and re.search(r"birthday|生日快乐", " ".join(lines), re.I) and not re.search(r"open|start|开演|入场", " ".join(lines), re.I):  # 「Happy Birthday 某某 1224」：当天的贺图，顺带说了生日 SP 是哪天
        said = {(int(a), int(b)) for a, b in re.findall(r"(?<!\d)(0?[1-9]|1[0-2])[./月]?([0-2]\d|3[01])(?!\d)", " ".join(lines))}
        if said and (m, d) not in said:
            return None
    if not named and not many and (halls := stages(" ".join(lines))) and (not halls.keys() & stages(ev["venue"]).keys() if ev.get("venue") else ev.get("city") and (at := {c or find_city(" ".join(lines)) for c in halls.values()} - {None}) and ev["city"] not in at):  # 同一条里别的场次的海报：写着别处的场馆
        return None
    if ev.get("plan") and (m, d) not in days and not moved:  # 行程表里拆出来的场次，配的多半是成员介绍、行程的图
        return None
    if len(text) > 100 and re.search(r"(?:毕业|畢業|退团|解散|卒[业業])(?:的)?(?:公告|声明|通知)|公告.*感谢大家一直以来", "".join(lines)) and not re.search(r"open|start|开演|票价|预售", "".join(lines), re.I):  # 整张都是字的公告
        return None
    wrong, aside = bool(days) and (m, d) not in days, bool(_ASIDE.search("".join(lines)))
    there = any(x and x.lstrip("0") in " ".join(lines) for x in (ev.get("start"), ev.get("open"))) and _named(ev.get("venue") or "", [], text)  # 日子写得太花没认出来，几点、在哪对得上也行
    if 4 * ((m, d) in days or moved) + 3 * named + 3 * many + 3 * there - 3 * (wrong and not moved) - 4 * aside < 3:
        return None
    sheet = any(not t.get("grid") for t in ts) if (ts := tables(n)) else len(re.findall(r"特典(?!券)|[平终]特(?!典)", "".join(lines))) >= 4  # 各团特典几点、在哪的那张，也不是海报
    sheet = sheet or bool(_PACK.search("".join(lines)))
    return wrong or moved, aside, sheet, n["size"][0] > n["size"][1], not (named or many)


_OPEN, _START = r"(?:\bopen|开场|入场|进场|检票)(?:时间|\s*time)?", r"(?:\bstart|开演|演出时间)(?:时间|\s*time)?"
_CLOCK = r"((?:[01]?\d|2[0-3]):[0-5]\d)(?![\d:])"
_BOTH = re.compile(rf"{_OPEN}\W{{0,4}}{_CLOCK}(?:\W{{0,6}}|(?:\n[^\n:]{{2,30}}){{1,3}}\n)(?:{_START}|开场(?:时间)?)\W{{0,4}}{_CLOCK}|{_OPEN}\W{{0,6}}{_START}\W{{0,6}}{_CLOCK}\W{{0,6}}{_CLOCK}"
                   rf"|{_CLOCK} ?open\W{{0,4}}{_CLOCK} ?start|{_CLOCK}\W{{0,3}}open(?:\W{{0,4}}|\n[^\n:]{{2,30}}\n)start\W{{0,4}}{_CLOCK}"
                   rf"|{_CLOCK}\W{{0,3}}(?:入场|进场|检票|开场)\W{{0,4}}{_CLOCK}\W{{0,3}}(?:正式)?(?:开场|开演|开始)(?!\W{{0,4}}\d\d?:|\W{{0,2}}(?:入场|进场|检票|特典|[物贩]|前))"
                   rf"|(?m:^)\W{{0,3}}{_CLOCK}[ \t]*(?:入场|进场|检票|开场)[ \t]*\n\W{{0,3}}{_CLOCK}[ \t]*(?:正式)?(?:开场|开演)[ \t]*(?m:$)", re.I)  # 旁边一栏的场馆名会夹在两个时间中间；也有写「13:45 open 14:00 start」「10:35 入场 10:45 开场」的
_OVER = re.compile(rf"{_CLOCK}\W{{0,3}}open(?:\W{{0,4}}|\n[^\n:]{{2,30}}\n){_CLOCK}\W{{0,3}}start(?!\W{{0,4}}\d\d?:)", re.I)  # 时间写在上面、字写在底下
_STACK = re.compile(rf"(?mi)^\W*open\W*\n\W*start\W*\n(?:[^\n:]*\n){{0,5}}\W*{_CLOCK}\W*\n\W*{_CLOCK}\W*$")  # 两个字一栏、两个时间一栏，读出来先是字后是时间
_SPAN = re.compile(rf"(?<![\d:]){_CLOCK}\s*[-~–—至]\s*{_CLOCK}")
_SHOW = re.compile(rf"演出\W{{0,3}}{_CLOCK}\s*[-~–—至]\s*{_CLOCK}")
_DOOR = re.compile(rf"{_OPEN}\W{{0,4}}{_CLOCK}(?!\s*[-~–—])", re.I)
_ONLY = re.compile(rf"(?:{_START}|(?m:^)\W*at(?=[ \t\d]))\W{{0,4}}{_CLOCK}(?!\s*[-~–—])", re.I)  # 「January 23th / at 13:00pm」
_WHOLE_SHOW = re.compile(rf"(?:{_START}|live\s*时间)\W{{0,4}}{_CLOCK}\s*[-~–—]+\s*{_CLOCK}", re.I)  # 「演出时间:16:00-17:20」：从几点到几点
_FORE = re.compile(rf"(?m)(?:^|[)\]】日号])\W{{0,3}}{_CLOCK}[ \t]*(?:入场|进场|检票)(?!结束|截止|完毕|顺序|口)")  # 「10:35 入场」：时间写在前面，后面跟着的是别的时间


_SHIFT = re.compile(rf"\W*第?([一二三四1-4])部\W{{0,6}}{_CLOCK}\s*[-~–—至]\s*{_CLOCK}\W*")


def _shifts(lines: list[str]) -> tuple[str, str] | None:
    """「1部|17:00-18:30」「2部|19:00-21:00」：一场分几部，从第一部开始到最后一部结束。"""
    got = [m for x in lines if (m := _SHIFT.fullmatch(x))]
    ok = len(got) > 1 and ["一二三四1234".index(m[1]) % 4 for m in got] == [*range(len(got))] and all(a[3].zfill(5) <= b[2].zfill(5) for a, b in zip(got, got[1:]))
    return (got[0][2].zfill(5), got[-1][3].zfill(5)) if ok else None


def _that_day(w: list[str], m: int, d: int) -> tuple | None:
    """「12.31-1.1」的图上，「Day1:」「Day2:」底下各写各的：这一天那几行里写的 (入场, 开演, 结束)。"""
    days, at = find_days(w), [i for i, x in enumerate(w) if re.match(r"\W*day\s*[1-9](?!\d)", x, re.I)]
    days = sorted(days, key=lambda x: (x[0] < 6 and max(days)[0] > 6, x))  # 跨年的：12 月在 1 月前面
    if len(at) != len(days) or len(at) < 2 or (m, d) not in days:
        return None
    i = days.index((m, d))
    text = "\n".join(w[at[i]:[*at, None][i + 1]])
    spans = _SPAN.findall(text)
    o, s = find_times(text)
    return (o, s, None) if s else (None, *(t.zfill(5) for t in spans[0])) if len(spans) == 1 else None


def _door(m: re.Match) -> str:
    """「DPEN」「SIARI」是 OPEN、START 读走样了。"""
    x = m[0].lower()
    return next((w.upper() for w in ("open", "start") if x != w and (x[1:] == w or gap(x, w) <= 0.17)), m[0])  # 前面的小图标也会读成一个字母：「SOPEN」


def doors(ev: dict, store) -> tuple[str | None, str | None]:
    """帖子里没写几点，海报上写了的：(入场, 开演)。图上只有这一天、几张图说法一致才用。"""
    _, m, d = map(int, ev["date"].split("-"))
    got, lone = {}, set()  # 图上写着这一场名字或阵容的，跟只有日子对得上的分开；lone：只写了入场的
    for p in of(ev) or filter(None, [ev.get("front")]):
        n = notes(store, p)
        w = [re.sub(r"(?<![\d.])(\d{1,2})\.([0-5]\d)(?![\d.])", lambda x: x[0] if (int(x[1]), int(x[2])) == (m, d) or int(x[2]) % 5 else f"{x[1]}:{x[2]}", unicodedata.normalize("NFKC", x)) for x in words(n) or []]
        if not w or not (fit := proof(ev, n)):
            continue
        if one := _that_day(w, m, d):
            got.setdefault(fit[-1], set()).add(one[:2])
            continue
        if find_days(w) != {(m, d)} and not _split_day(w, ev):  # 几天写在一张图上：「【1月1日】演出13:00~13:30」
            got.setdefault(fit[-1], set()).update((None, x[1].zfill(5)) for l in w if find_days([l]) == {(m, d)} and (x := re.search(rf"演出\W{{0,3}}{_CLOCK}", l)))
            continue
        text = "\n".join(re.sub(r"[A-Za-z]{4,6}", _door, re.sub(r"(?i)(?<=\d)(?=open|start)|(?<=open|tart)(?=\d)", " ", re.sub(r"(?i)(?<!\d)0pen", "OPEN", re.sub(r"(?<!\d)(\d{1,2}):\s+([0-5]\d)(?!\d)", r"\1:\2", x)))) for x in w).replace("丨", "|")
        text = _WHOLE_SHOW.sub(lambda x: f"开演 {x[1]}" if (lambda a, b: 60 < (b[0] * 60 + b[1] - a[0] * 60 - a[1]) % 1440 <= 720)(*([*map(int, t.split(":"))] for t in x.groups()[:2])) else x[0], text)  # 演一个多钟头以上的，写的是整场，前面那个就是开演（跨年的演过零点：「21:00-00:30」）；二十分钟的是一个团上台
        text = re.sub(rf"(?<=\d\d)(\W{{0,2}})人(?=场)|(?m:^)(\W{{0,3}})人(?=场(?:时间)?\W{{0,3}}\d)", lambda x: f"{x[1] or x[2] or ''}入", text)  # 「13:00人场」：入读成了人
        if both := list(_BOTH.finditer(text)) or list(_OVER.finditer(text)) or list(_STACK.finditer(text) if len(re.findall(_CLOCK, text)) == 2 else ()):
            here = {tuple(t.zfill(5) for t in x.groups() if t) for x in both}
        else:
            here = {(None, x[1].zfill(5)) for x in _ONLY.finditer(text)} or ({(None, both[0])} if (both := _shifts(w)) else set())
            text = re.sub(r"(?im)^.*(?:VIP|优先|提前|再入|二次|特典).*$", "", text)
            lone |= set() if here or fit[-1] else {x[1].zfill(5) for x in [*_FORE.finditer(text), *_DOOR.finditer(_FORE.sub(" ", text))]}
        got.setdefault(fit[-1], set()).update(here)
    lone = set() if any(got.values()) else lone
    got = {(o, s) for o, s in got.get(False) or got.get(True) or () if not o or o < s and int(s[:2]) - int(o[:2]) <= 2}
    s = ev.get("start")
    if s or ev.get("open"):  # 知道一个，只补对得上的另一个。「入场 14:05 开场 14:15」只记下了 14:15 的，两个都补
        got = {(o, a) for o, a in got if o and (a == s if s else ev["open"] in (o, a))}
    starts = {a for _, a in got}
    opens = {o for o, _ in got if o}
    mins = lambda t: int(t[:2]) * 60 + int(t[3:])
    if s and len(lone) == 1 and 0 < mins(s) - mins(*lone) <= 60:
        return lone.pop(), None
    return (opens.pop() if len(opens) == 1 else None, starts.pop()) if len(starts) == 1 else (None, None)


def _today(ev: dict, n: dict) -> list[str]:
    """几天写在一张图上：「【1月1日】演出13:00~13:30 签售14:00~17:00」。只有一组的场次，这一行就是整场。"""
    _, m, d = map(int, ev["date"].split("-"))
    return [x for x in _wrote(n) if find_days([x]) == {(m, d)} and _SHOW.search(x)] if len(ev["lineup"]) == 1 else []


def closes(ev: dict, store) -> tuple[str | None, str | None]:
    """帖子里没写几点散场，海报上写了的：(散场, 特典会到几点)。图上只有这一天才用。"""
    _, m, d = map(int, ev["date"].split("-"))
    ends, perks, start = set(), set(), ev.get("start") or ev.get("open")
    for p in of(ev) if start else ():
        n = notes(store, p)
        if not (w := words(n)) or not (fit := proof(ev, n)) or fit[1] or fit[2]:
            continue
        if find_days(w) != {(m, d)}:
            ends |= {one[2]} if (one := _that_day(_wrote(n), m, d)) and one[2] and one[1] == start else set()
            ends |= {x[2].zfill(5) for l in _today(ev, n) if (x := _SHOW.search(l))[1].zfill(5) == start}
            continue
        lines = _wrote(n)
        lines = [f"{lines[i - 1]} {x}" if i and _SPANS.fullmatch(x.strip()) and not _SPANS.search(lines[i - 1]) else x for i, x in enumerate(lines)]  # 「终演后特典」「16:00-18:00」分成了两行
        lines = [re.sub(r"^\D*(?:20\d\d\W)?1?\d[月./-][0-3]?\d日?(?=\d\d:)", "", x) for x in lines]  # 「2027年1月1日18:00~21:30」
        text = "\n".join(lines)
        if e := both[1] if (both := _shifts(_wrote(n))) and both[0] == start else find_end(text, start, len(ev["lineup"]) <= 3):
            ends.add(e)
        if k := find_perk(text, start, e):
            perks.add(k)
    late = lambda t: (int(t[:2]) * 60 + int(t[3:]) - int(start[:2]) * 60 - int(start[3:])) % 1440
    return min(ends, key=late, default=None), max(perks, key=late, default=None)  # 有的图写「14:40~18:00」，把特典也算在里面了


def finale(ev: dict, store) -> list | None:
    """海报上写着「16:00-18:00 终演后特典会(夜猫)」：[几点, 到几点, 在哪]。一两个团的专场，或者主办发的海报才算，图上只有这一天。"""
    day = {tuple(map(int, ev["date"].split("-")[1:]))}
    for s in ev["sources"] if ev.get("start") else ():
        for p in (s.get("pics") or ()) if s["kind"] in ("主催", "场地") or len(ev["lineup"]) <= 2 else ():
            if (n := notes(store, p)) and find_days(w := words(n) or []) == day and (fit := proof(ev, n)) and not any(fit[:3]) and (one := ending(unicodedata.normalize("NFKC", "\n".join(_wrote(n))), ev["start"])):
                return one
    return None


def cover(ev: dict, store) -> str | None:
    """封面用哪张：图上写着这一场的才用，时间表和横着的排后面，其余按发的顺序。"""
    _, m, d = map(int, ev["date"].split("-"))
    if ev.get("pic") in of({**ev, "pic": None}):  # 更正表里指定了
        return ev["pic"]
    seen = [(p, n) for p in of(ev) if (n := notes(store, p))]
    film = {p for s in ev["sources"] if s.get("still") for p in s.get("pics") or ()}
    fits = [(p, r, _acts(ev, norm_name(" ".join(_wrote(n)))), len(words(n))) for p, n in seen if words(n) is not None and (r := proof(ev, n))]
    most = max((k for _, _, k, _ in fits), default=0)
    good = [(r[:3], p in film, not k and z > 20 and most > 3, r[3:], i, p) for i, (p, r, k, z) in enumerate(fits)]  # 视频的封面只是暂时顶着，正式海报一出来就换；密密麻麻写着别人、另一张写着这几组的，是同一天别的场
    if good:
        return min(good)[-1]
    old = [(any(not t.get("grid") for t in tables(n)), n["size"][0] > n["size"][1], i, p) for i, (p, n) in enumerate(seen) if words(n) is None and [m, d] in n["dates"]]
    return min(old)[3] if old else art(ev, store) or frame(ev, store) or cake(ev, store) or next(iter(of({"sources": [], "pic": ev.get("pic")})), None)  # 字还没留下来的，先看日子对不对。更正表里给的不是这几条帖子的图：海报没出以前先用它


_KIND = re.compile(r"anniversary|one ?man|two ?man|birthday|周年|生诞|专场|公演", re.I)


def art(ev: dict, store) -> str | None:
    """演出名写成了艺术字，图上几乎读不出字：单独一条帖子里只配了这一张竖图，就是它的海报。横着的，要有「3rd Anniversary Oneman Live」这样两处都写着的。"""
    kinds = lambda s: {x.lower().replace(" ", "") for x in _KIND.findall(s)}
    for s in sorted((s for s in ev["sources"] if s["kind"] in ("主催", "团体") and len(s.get("pics") or ()) == 1 and not s.get("still") and not ev.get("plan")), key=lambda s: RANK[s["kind"]]):
        n = notes(store, s["pics"][0])
        lines = [x for x in _wrote(n) if x.strip()] if words(n) is not None else None
        if lines is not None and (len(said := "".join(lines)) <= 6 and n["size"][1] >= 1.2 * n["size"][0] or len(said) <= 60 and len(kinds(said) & kinds(ev["title"])) > 1) and not find_days(lines) and not _ASIDE.search("".join(lines)) and store.told_by(s["url"]) == 1:
            return s["pics"][0]
    return None


def frame(ev: dict, store) -> str | None:
    """还没出海报、先发了视频的：暂时用视频的封面。写着别的日子、或者说的是周边的不用。"""
    _, m, d = map(int, ev["date"].split("-"))
    for s in sorted((s for s in ev["sources"] if s.get("still") == 1 and not ev.get("plan")), key=lambda s: RANK.get(s["kind"], 4)):
        lines = words(notes(store, s["pics"][0])) if s.get("pics") else None
        if lines is not None and not _ASIDE.search("".join(lines)) and (not (days := find_days(lines)) or (m, d) in days):
            return s["pics"][0]
    return None


_CAKE = re.compile(r"生日|生[诞誕]|bi?r?thd|happy", re.I)


def cake(ev: dict, store) -> str | None:
    """生诞的演出详情还没出，只有生日应援、生日贺图的：先用它顶着，正式的海报一出来就换掉。"""
    if not born(ev["title"]):
        return None
    for s in (s for s in ev["sources"] if s["kind"] in ("主催", "团体", "微博")):
        for p in s.get("pics") or ():
            n = notes(store, p)
            lines = _wrote(n) if n and words(n) is not None else []
            if _CAKE.search(text := " ".join(lines)) and len(lines) <= 16 and not re.search(r"[¥￥]\s*\d|\d\s*元|共\s*\d+\s*张", text) and (_named(ev["title"], [], norm_name(text)) or len(s["pics"]) == 1 and store.told_by(s["url"]) == 1):
                return p
    return None


def older(new: set, old: set) -> bool:
    """差不多的团、各自只挪了几十分钟：是同一张表改之前的一版，不是另一个舞台。"""
    a, b = ({n: x for x, n in sorted(k, reverse=True)} for k in (new, old))
    gaps = sorted(abs(a[n] - b[n]) for n in a.keys() & b.keys())
    return len(gaps) >= max(3, 0.6 * min(len(a), len(b))) and gaps[len(gaps) // 2] <= 45


_STAGED = re.compile(r"\W*(?:正式|偶像)?(?:演出|公演|舞台|live)\W*", re.I)


def retold(ev: dict, dated: list[tuple[str, list[dict]]], read, at: dict[str, str], host: set[str]) -> set[str]:
    """主办没有另外发，来演的团附了一张新的时间表：两个以上的团自己写的上台时间都跟它一样、跟原来那张不一样，就照新的。主办自己发过的那几张，谁又转贴一遍都不算新。"""
    turns = [(*s["turn"], s.get("pics") or []) for s in ev["sources"] if s.get("turn")]
    if len(turns) < 2:
        return set()
    says, out = {p: {r["n"]: r["a"] for r in read(p, ts) if not r.get("rest")} for p, ts in dated}, set()

    def same(a: dict, b: dict) -> bool:
        return sum(a[n] == b[n] for n in a.keys() & b.keys()) >= 0.9 * len(a.keys() & b.keys())
    for p in {p for *_, ps in turns for p in ps if p not in host} & says.keys():
        new = says[p]
        like = [q for q, x in says.items() if q != p and len(x) > 7 and len(x.keys() & new.keys()) >= 0.8 * min(len(x), len(new))]
        old = next((says[q] for q in like if not same(says[q], new)), None)
        if len(new) < 8 or old is None or any(q in host and same(says[q], new) for q in like):
            continue
        since = min(at.get(q, "") for q in like if same(says[q], old))
        if len({n for name, a, t, _ in turns if t > since and (n := match(name, [*new], True)) and new[n] == a and old.get(n) not in (None, a)}) > 1:
            out.add(p)
    return out


STRICT, WOES = False, {}  # 测试里出了错就停下来；WOES：哪几场的时间表没弄出来


def timetable(ev: dict, store, events: list[dict], groups: list[str]) -> list[dict]:
    """一场的时间表弄坏了，只有那一场先不放，别的照常。"""
    try:
        return _timetable(ev, store, events, groups)
    except Exception as ex:
        if STRICT:
            raise
        at = traceback.extract_tb(ex.__traceback__)[-1]
        WOES[ev["id"]] = f"{type(ex).__name__}（{Path(at.filename).name} 第 {at.lineno} 行，场次 {ev['id']}）"
        return []


PAST = 10  # 演过的场次，时间表再留几天，给后面几场比对


def _days_before(ev: dict, store, events: list[dict]) -> list[dict]:
    """再加上前几天演过的那几场：「12.31、1.2 两日行程」附了两张时间表，跨年那天过去以后，那张图还是跨年那场的。"""
    first = min((str(x["date"]) for x in events), default=ev["date"])
    if not hasattr(store, "view") or not of(ev):
        return events
    since = (dt.date.fromisoformat(ev["date"]) - dt.timedelta(days=PAST)).isoformat()
    return [*events, *(x for x in store.view(since) if x["date"] < min(first, ev["date"]))]


def _timetable(ev: dict, store, events: list[dict], groups: list[str]) -> list[dict]:
    """[{"pic": 哪张图, "rows": [...]}]，一个舞台一张。正文里逐行写了的，按正文（"said": 1），图只用来放大看和补特典时间。"""
    ev, out, seen, away = spelled(ev, groups), [], [], set()  # away：别的日子那一场的图
    events = _days_before(ev, store, events)
    others = {p for x in events if x["id"] != ev["id"] for p in of(x)}
    _, m, d = map(int, ev["date"].split("-"))
    at, host = posted(ev), {p for s in ev["sources"] if s["kind"] == "主催" or s.get("fresh") for p in [*(s.get("pics") or []), *(p for p, _ in s.get("more") or [])]}
    names = [*ev["lineup"], *groups]
    mine = [(p, ts) for p in of(ev) if (ts := tables(notes(store, p), names))]
    mine.sort(key=lambda x: at.get(x[0], ""), reverse=True)  # 时间表改过的，后贴出来的才算数
    mine.sort(key=lambda x: x[0] not in host)
    dated = [x for x in mine if any((m, d) in t["dates"] for t in x[1])]
    if anew := retold(ev, dated, lambda p, ts: [r for rows in fit(ts, ev, p not in others, groups) for r in rows], at, host):
        host |= anew
        dated.sort(key=lambda x: x[0] not in anew)
    cast = lambda x: [*x["lineup"], *(r[0] for r in json.loads(store.meta(f"tt:{x['id']}") or "{}").get("rows") or ())]  # 阵容只在自己那张时间表上的，也算上
    both = lambda x, rows, acts=None: sum(bool(match(r["n"], x["lineup"] if acts is None else acts)) for r in rows if not r.get("rest"))

    def add(some: list) -> None:
        for p, ts in some:
            n = notes(store, p) or {}
            for rows in fit(ts, ev, p not in others, groups, read_tables(unglue(n["fine"], names), n["size"]) if n.get("fine") else ()):
                if any(_STAGED.fullmatch(r["n"]) for r in rows) and not any(r["n"] in ev["lineup"] or told(r["n"], groups) for r in rows):
                    continue  # 「前特」「演出」「后特」各几点：说的是整场，没有写哪个团
                days = {(a, b) for t in ts for a, b in t["dates"]}
                own, off = both(ev, rows), days and (m, d) not in days  # off：图上写着的是别的日子，那天那场跟它对得上，来的团两天差不多也不能拿来用
                if p not in host and (off or own * 2 < len(rows)) and any(x["date"] != ev["date"] and not at.get(p, "")[:10] > x["date"] and (not days or (int(x["date"][5:7]), int(x["date"][8:])) in days) and both(x, rows, cast(x)) >= (max(own, 1) if off else 2 * own + 1) for x in events):
                    away.add(p)
                    continue  # 团体一条行程写了三天，附的是第一天那场的时间表，图上没写日子（或者写着「12.31-1.1」）：名单上的团多半在别的日子那一场
                key = {(r["a"], r["n"]) for r in rows}
                if i := next((i for i, k in enumerate(seen) if len(key & k) * 2 > min(len(k), len(key)) or older(k, key)), -1) + 1:
                    if not older(seen[i - 1], key) or len(key & seen[i - 1]) * 2 > len(key):
                        new = out[i - 1]["rows"]  # 新表上认得出的团，正文阵容里没有也算数：是后来换上的
                        patch(new, rows, {*ev["lineup"], *(r["n"] for r in [*new, *rows] if told(r["n"], groups))} - {r["n"] for r in new if not told(r["n"], groups) and r["n"] not in ev["lineup"]})
                    continue  # 同一张表发了两遍，或者是改之前的那一版
                seen.append(key)
                out.append({"pic": p, "rows": rows})
    add(dated)
    plain = lambda ts: any(not t["dates"] for t in ts)
    add([x for x in mine if x not in dated and (not out or x[0] not in others and plain(x[1]))])  # 两天合发的、写着别的日子的，前面没对上才用
    lines = sorted((s for s in ev["sources"] if s.get("rows")), key=lambda s: s.get("at") or "", reverse=True)
    for s in sorted(lines, key=lambda s: RANK.get(s["kind"], 4)):
        for rows in fit([{"dates": [(m, d)], "items": [[a, b, n, None, ""] for a, b, n in s["rows"]]}], ev, True, groups):
            return _as_said(rows, s, out, at, host)
    return out or _alone(ev, store, away) or _stray(ev, store, events, groups)


def _stray(ev: dict, store, events: list[dict], groups: list[str]) -> list[dict]:
    """主办的时间表只有来演的团转发了，图不跟着哪一场：图上写着这一天，这一场的团大半在上面、别的场都对不上，就是这一场的。"""
    told = lambda x: {*x["lineup"], *json.loads(store.meta(f"bill:{x['id']}") or "[]")}
    names = lambda x: told(x) | {r[0] for r in json.loads(store.meta(f"tt:{x['id']}") or "{}").get("rows") or ()}
    if len(mine := told(ev)) < 3 or not -1 <= (dt.date.fromisoformat(ev["date"]) - now().date()).days <= 6:
        return []
    day, held = dt.date.fromisoformat(ev["date"]), {p for x in events if x["id"] != ev["id"] for p in of(x)}
    when = ({(day.month, day.day)}, {(x.month, x.day) for x in (day, day + dt.timedelta(days=1))})  # 图上只写着这一天，或者「12.31-1.1」从这一天跨到第二天
    for p in sorted(at := {k: v for k, v in json.loads(store.meta("loose") or "{}").items() if PID.fullmatch(k)}, key=at.get, reverse=True):  # 后贴出来的才算数
        if p in held or not (n := notes(store, p)) or not n.get("rows") or {*map(tuple, n.get("dates") or ())} not in when:
            continue
        for rows in fit(tables(n), {**ev, "lineup": [*mine]}, False, groups):
            on = [r["n"] for r in rows if not r.get("rest")]
            hits = lambda some: len({m for x in on if (m := match(x, [*some]))})
            if len(on) >= 5 and (own := hits(mine)) >= max(3, 0.6 * len(mine)) and all(hits(names(x)) < own for x in events if x["id"] != ev["id"] and x["date"] == ev["date"]):
                return [{"pic": p, "rows": rows}]
    return []


def swapped(ev: dict, tt: list[dict], store, events: list[dict], groups: list[str]) -> set[str]:
    """主催换了一张新的时间表，别的团都在，只有旧表上的这一两组没有了：换下来了。新表上每一格都认得清楚才算；旧表以后自己又发帖说来的不算。"""
    ev, at = spelled(ev, groups), posted(ev)
    others = {p for x in events if x["id"] != ev["id"] for p in of(x)}
    rows = [r for t in tt for r in t["rows"] if not r.get("rest")]
    host = {p for s in ev["sources"] if s["kind"] == "主催" for p in [*(s.get("pics") or []), *(p for p, _ in s.get("more") or [])]}
    turn, used = {p for s in ev["sources"] if s.get("turn") for p in s.get("pics") or []}, {t.get("pic") for t in tt}
    if len(rows) < 8 or not used & {*host, *turn} or not all(r["n"] in ev["lineup"] or told(r["n"], groups) or _SOLO.search(r["n"]) for r in rows):
        return set()
    now, off = {whose(r["n"]) for r in rows}, set()
    for t, p in [(t, p) for t in tt if t.get("pic") in {*host, *turn} and at.get(t["pic"]) for p in host - used]:
        new, here = at[t["pic"]], {whose(r["n"]) for r in t["rows"] if not r.get("rest")}
        later = [clean_group(s["author"]) for s in ev["sources"] if s["kind"] == "团体" and (s.get("at") or "") >= new]
        for old in fit(ts, ev, p not in others, groups) if at.get(p, "~") < new and (ts := tables(notes(store, p))) else ():
            was = {whose(r["n"]) for r in old if not r.get("rest") and (r["n"] in ev["lineup"] or told(r["n"], groups))}
            if (gone := was - now) and len(gone) < 3 and len(was) >= 8 and len(was & here) >= 0.8 * len(was):
                off |= {n for n in gone & {*ev["lineup"]} if not match(n, later)}
    return off


def _alone(ev: dict, store, away: set[str] = frozenset()) -> list[dict]:
    """一两组自己办的场，海报上只写着「甲团 15:00-15:50」一行，不成一张表，也是上台的时间。"""
    acts = ev["lineup"] or [clean_group(s["author"]) for s in ev["sources"] if s["kind"] == "团体"][:1]
    if not 0 < len(acts) < 3:
        return []
    want = _clock(at) if (at := ev.get("start") or ev.get("open")) else None
    for p in of(ev):
        if p in away or not (n := notes(store, p)) or not (fit := proof(ev, n)) or fit[0]:
            continue
        w, rows = _wrote(n), {}
        for i, x in enumerate(w):
            if not (m := _SPAN.search(x)) or x[m.end():].strip():
                continue
            a, b = _clock(m[1]), _clock(m[2])
            who = x[:m.start()].strip(" :|·-") or (w[i - 1].strip() if i else "")
            if (hit := match(who, acts)) and 10 <= (b - a) % 1440 <= 180 and (want is None or -10 <= a - want <= 150):
                perk = re.fullmatch(r"\W*([平终終后後]?)特典?会?(?:时间)?\W*" + _SPAN.pattern + r"\W*", w[i + 1]) if i + 1 < len(w) else None  # 紧跟着的一行「特典16:00-17:00」
                c, d = (_clock(perk[2]), _clock(perk[3])) if perk else (0, 0)
                rows.setdefault(hit, {"a": a, "b": b if b > a else b + 1440, "n": hit, **({"pa": c, "pb": d if d > c else d + 1440, **({"p": {"平": "平特"}.get(perk[1], "终特")} if perk[1] else {})} if perk and c > a and 30 <= (d - c) % 1440 <= 240 else {})})
        if len(rows) == len(acts):
            return [{"pic": p, "rows": sorted(rows.values(), key=lambda r: r["a"])}]
    return []


def absent(ev: dict, tt: list[dict], store, events: list[dict], groups: list[str]) -> set[str]:
    """两天发在一起、共用一份名单的，哪几组只在另一天来。这一天有完整的时间表，或者各组自己的图上写着是哪天，其余的又都在这一天的图上，才算得准。"""
    day, lineup, mine = tuple(map(int, ev["date"].split("-")[1:])), ev["lineup"], of(ev)
    both = {p for x in _days_before(ev, store, events) if x["date"] != ev["date"] for p in of(x)} & {*mine}
    if len(lineup) < 4 or not both or any(notes(store, p) is None for p in mine):  # 还有图没读，先不算
        return set()
    acts = [r["n"] for t in tt for r in t["rows"] if not r.get("rest")]
    listed = {n for a in acts if (n := match(whose(a), lineup))}
    here, there, own = {*listed}, set(), set()
    for p in mine:
        w = [unicodedata.normalize("NFKC", x) for x in words(notes(store, p)) or []]
        text, days = norm_name(" ".join(w)), [find_days([x]) for x in w]
        head = {d for x, k in list(zip(w, days))[:max(8, len(w) // 3)] if k and not re.search(r"\d:\d\d", x) and len(re.sub(r"[\d\W月日年]", "", x)) < 4 for d in k}
        on = {n for n in lineup if (k := norm_name(n)) and k in text}
        if p not in both or head == {day} or any(day in k and re.search(r"\d:\d\d", x) for x, k in zip(w, days)):
            on |= {n for x in w for y in re.split("[、,+]", x) if (n := match(y.strip(), lineup))}
            if head == {day} and not on:
                return set()  # 是这一天的，却没认出写着谁
            here |= on
        elif len(head) == 1:
            there |= on
            own |= on if len(on) == 1 else set()
    gone = there - here
    full = len(listed) >= 3 * len(gone) and listed == {*lineup} - gone and all(match(whose(a), lineup) or told(whose(a), groups) or _SOLO.search(a) for a in acts)  # 少了一大半的，是另一个舞台的表还没出来
    return gone if gone and {*lineup} - gone <= here and here and (full or 2 * len(own & gone) >= len(gone)) else set()


def drawn(ev: dict, store, name: str) -> bool:
    """这个团在海报上，只是花体字读走了样：「StarWinK」读成「STARWINE」。"""
    k = norm_name(name)
    return len(k) > 4 and any(SequenceMatcher(None, k, norm_name(x)).ratio() >= 0.8 for p in of(ev) for x in words(notes(store, p)) or ())


_HEADING = re.compile(r"(?:参演|参与|出演|参加|登场|演出).{0,10}(?:团体|偶像|组合|阵容|艺人)|^\W*(?:阵容|line\s*-?\s*up)\W*$", re.I)


_THANKS = re.compile(r"主办|主催|协办|承办|鸣谢|感谢|支持|赞助|合作|制作|设计|摄影|出品|票务", re.I)


def _whole_names(names: list[str], groups: list[str]) -> list[str]:
    """花体标志「Fairy」「Kira」分成两行读的，「kira」只是「FairyKira」的一截：没有主页、又少见得多的那个不算。"""
    if not hasattr(groups, "near"):
        return names
    keys = {n: plain_key(tidy(n)) for n in names}
    return [n for n in names if (k := keys[n]) in groups.uid or not any(k != x and k in x and groups.n[x] >= 4 * groups.n[k] for x in keys.values())]


def _names(ev: dict, n: dict, groups: list[str]) -> list[str]:
    """海报上没写「参演团体」，团名直接排着的：认得的团至少有三个，图也确实只是这一场的，才算。"""
    fit = proof(ev, n) if hasattr(groups, "near") else None
    if len(ev["lineup"]) == 1 and (born(ev["title"]) or re.search(r"one[\s-]?man|ワンマン|专场|周年|anniversary", ev["title"], re.I)):
        return []  # 自己的专场、生诞：海报上排着的多半是成员，「小梨」「夏夏」团名库里也有
    if not fit or fit[0] or fit[1] or len(find_days(words(n) or [])) != 1:
        return []
    spot, out, lines = plain_key(ev.get("venue") or ""), [], words(n) or []
    for l0, l in zip(["", *lines], lines):  # 「主办:」单独一行的，下面一行是主办的名字
        for x in () if _THANKS.search(l) or len(l0) < 10 and _THANKS.search(l0) and not re.search(r"[:：]\s*\w", l0) else re.split(r"\s{2,}|[/|｜·•、,，]", l):
            x = x.strip(" -—_*★☆♡.:：")
            for hit in [h] if (h := groups.near(x) if 2 <= len(x) <= 30 else None) else groups.several(x):
                if not (spot and plain_key(hit) in spot):
                    out.append(hit)
    out = _whole_names(out, groups)
    kin: dict[str, list[str]] = {}
    for x in dict.fromkeys(out):  # 「月令时」下面一行「Mirage」、「忍者刀」下面一行「NinjaBlade」：是一个团，留常见的写法
        if not any(x != y and groups.halved(x, y) for y in out):
            kin.setdefault(groups.team(x), []).append(x)
    out = [max(xs, key=lambda x: groups.n[plain_key(tidy(x))]) for xs in kin.values()]
    return out if len(out) > 2 else []


def bill(ev: dict, store, groups: list[str]) -> list[str]:
    """正文没写阵容的，用海报上「参演团体」下面列的，至少认得两个才算；没写这几个字的，靠团名库认。"""
    out: list[str] = []
    for p in of(ev):
        n = notes(store, p) or {}
        lines = words(n) or []
        if (days := n.get("dates")) and [int(x) for x in ev["date"][5:].split("-")] not in days:
            continue
        i = next((i for i, l in enumerate(lines) if len(l) < 24 and _HEADING.search(l)), None)
        got, miss = [], 0
        for l in lines[i + 1:] if i is not None else ():
            if not re.search(r"[^\W\d_]{2}", l) or re.fullmatch(r"\W*\d+\s*[张份名位元个]\W*", l):
                continue
            l = l.strip(" ·•-—")
            who = None if l.startswith("@") else l if told(l, groups) else match(l, groups, True)
            got, miss = ([*got, who], 0) if who else (got, miss + 1)
            if miss > 3:
                break
        out = max(out, _whole_names(list(dict.fromkeys(got)), groups), [] if len(got) > 1 else _names(ev, n, groups), key=len)
    return out if len(out) > 1 else []


def _as_said(rows: list[dict], s: dict, out: list[dict], at: dict, host: set) -> list[dict]:
    """正文里的时间表配上图：同一张表的图并过来，别的舞台的图照放。"""
    who = {r["n"] for r in rows if not r.get("rest")}
    same = [t for t in out if 2 * len(who & {r["n"] for r in t["rows"]}) >= min(len(who), len(t["rows"]))]
    for t in same:  # 帖子发出以后，主催又贴了改过时间的新图：听新图的
        if t["pic"] in host and at.get(t["pic"], "") > (s.get("pics_at") or s.get("at") or "") and len(who & {r["n"] for r in t["rows"]}) >= 0.9 * len(who):
            return out
    when = {r["n"]: r["a"] for r in rows if not r.get("rest")}
    other = [t for t in out if (both := [r for r in t["rows"] if r["n"] in when]) and all(abs(r["a"] - when[r["n"]]) > 90 for r in both)]  # 一条帖子写了同一天的两场，配图是另一场的：同样的团，时间全对不上
    out, same = [t for t in out if t not in other], [t for t in same if t not in other]
    perks = {r["n"]: r for t in same for r in t["rows"]}
    rows = [{**{k: v for k, v in perks.get(r["n"], {}).items() if k in ("pa", "pb", "p")}, **r} for r in rows]
    return [{"pic": same[0]["pic"] if same else None, "rows": rows, "said": 1}, *(t for t in out if t not in same)]


_SPOT = re.compile(r"\W*(?:演出|活动)?(?:地点|场地|会场)\s*:\s*(?!.*(?:official|_))(\S.{1,39})", re.I)
_ADDR = re.compile(r"(?=.{8})(?!.*(?:票|特典|时间|地铁|观演|:))[\u4e00-\u9fff]{2}(?:.{0,8}?[^A-Za-z])??[市区县].*(?:[\d一二三四五六七八九十]\s*[号楼层F]|中心|广场|巷).{0,20}")


def place(ev: dict, store) -> str | None:
    """帖子里没写在哪、或者只写了场地名的，看海报：「地点:」后面的，加上挨着场地名的那一行地址。地图上已经找得到的不用补；一张图上写着几处的，分不清是哪处。"""
    venue, city = ev.get("venue"), ev.get("city") or "-"
    if venue and re.search(r"[市区县路街]|[)）]$", venue):
        return _hall_of(ev, store)
    for p in of(ev):
        n = notes(store, p)
        if not (fit := proof(ev, n) if n else None) or fit[0]:
            continue
        w = _wrote(n)
        said, roads = {v for x in w if (m := _SPOT.fullmatch(x)) and (v := clean_venue(m[1]))}, {x for x in w if _ADDR.fullmatch(x)}
        halls = {h for x in w if len(x) <= 14 or _ADDR.fullmatch(x) for h, c in stages(x).items() if c and c == ev.get("city")} if not said and not venue else ()  # 海报上单独写着「扩列」：认得的场地，又在这座城市
        name = venue or (next(iter(said or halls)) if len(said or halls) == 1 and not fit[-1] else None)
        if not name or not venue and ev.get("city") and find_city(name) not in (None, city):
            continue
        if not venue and (at := [i for i, y in enumerate(w) if plain_key(name) in plain_key(y)]) and all((d := next((d for x in w[:i + 1][::-1] if (d := find_days([x]))), None)) and tuple(map(int, ev["date"][5:].split("-"))) not in d for i in at):
            continue  # 「12.26 聚一场5号馆」「12.27 某某小剧场」：写在另一天底下的
        near = {x for i, y in enumerate(w) if (k := plain_key(name)) and k in plain_key(y) for x in w[max(0, i - 1):i + 4]}
        if len(roads) == 1 and roads <= near and not re.search("[)）]$", name) and find_city(*roads) in (None, city) and not (venue and _mapped(ev, store)):
            road = roads.pop()
            if not venue and (x := re.search(rf"(?i){re.escape(name)}\s*live(?:\s*house)?(?![a-z])", road)):  # 「某某路488号迷笛Live」
                name = x[0]
            road = re.sub(rf"^(?:[\u4e00-\u9fff]{{2,8}}?(?:省|自治区))?(?:{city}市)?", "", re.sub(re.escape(name), "", road, flags=re.I))
            if road := re.sub(r"[()]+", " ", road).strip():
                return f"{name}({road})"
        if not venue:
            return name
    return None


_HALL = re.compile(r"[^\W\d][\w·&' -]{0,18}?(?:live\s*house|live|house|club|stage|space|剧场|剧院|酒吧|空间|俱乐部|小馆|展馆|礼堂|影城)", re.I)


def _hall_of(ev: dict, store) -> str | None:
    """帖子里只写了门牌，海报上同一个门牌后面还写着场地叫什么：「ADD:某某街33号负一层 哦哦Live」。"""
    road = re.sub(r"\s", "", unicodedata.normalize("NFKC", ev["venue"]))
    if re.search(r"[()]|[^\d号弄层楼室街路巷负一二三四五六七八九十BFL-]$", road) or not (m := re.search(r"[^\W\d]{2,}(?:路|街|道|巷)\d+号.*", road)):
        return None
    for p in of(ev):
        n = notes(store, p)
        for x in _wrote(n) if n and (fit := proof(ev, n)) and not fit[0] else ():
            head, _, tail = unicodedata.normalize("NFKC", x).replace(" ", "").partition(m[0][-12:])
            if head and tail and _HALL.fullmatch(tail):
                return f"{tail}({ev['venue']})"
    return None


def _mapped(ev: dict, store) -> bool:
    """票务页上有这一场、或者同名场地的坐标。"""
    spots = {k[5:]: json.loads(store.meta(k)) for k in store.meta_keys("spot:")}
    return bool(spots.get(sources.showstart_id(ev))) or any(v and v[4] == ev.get("city") and plain_key(v[2]) == plain_key(ev["venue"]) for v in spots.values())


_ROAD = re.compile(r"[\u4e00-\u9fff]{1,20}?(?:路|街|道|巷)\s*\d+(?:-\d+)?\s*[号弄]")


def _site(n: dict, venue: str) -> str:
    """特典在另一个地方办的，写上在哪：图上的门牌跟演出场地不是同一条路。"""
    lines, road = [unicodedata.normalize("NFKC", w) for w in words(n) or []], lambda s: [re.sub(r"\s", "", x)[-9:].lstrip("市区县") for x in _ROAD.findall(unicodedata.normalize("NFKC", s))]
    i, here = next((i for i, w in enumerate(lines) if road(w)), None), road(venue)
    if i is None or not here or any(x[-4:] == y[-4:] for x in road(lines[i]) for y in here):
        return ""
    hall = next((w for w in lines[max(0, i - 2):i][::-1] if re.search(r"馆|剧场|厅|店|空间|live|house|stage", w, re.I) and len(w) <= 24), "")
    hall = re.sub(r"^[^\w]*(?:地[点址]\W*)?(?:[\u4e00-\u9fff]{2,3}\s*[·・|/]\s*)?", "", hall)
    return f"{hall}({lines[i]})" if hall else lines[i]


def meets(ev: dict, tt: list[dict], store) -> tuple[list[list], str]:
    """特典时间单独做成一张图的：补到时间表各团那一行，时间表上没有的另外列出来；在别处办的，带上地方。"""
    _, m, d = map(int, ev["date"].split("-"))
    rows = {r["n"]: r for t in tt for r in t["rows"] if not r.get("rest") and not r.get("off")}
    names, mine, best = [*rows, *(n for n in ev["lineup"] if n not in rows)], of(ev), ([], None)
    for p in dict.fromkeys([*mine, *json.loads(store.meta("loose") or "{}")]):
        n = notes(store, p)
        if not n or not n.get("meet") or (m, d) not in (days := find_days(words(n))) and (days or p not in mine):
            continue
        spans = read_perks(n["meet"], n["size"])
        for side in ("up", "down", "left", "right"):
            hit = {w: s for s in spans if (w := next((w for x in s[side] if (w := match(x, names))), None))}
            late = [s["a"] - rows[w]["a"] for w, s in hit.items() if w in rows]
            if len(hit) >= max(3, 0.5 * len(spans)) and len(hit) > len(best[0]) and sum(-300 <= x <= 300 for x in late) >= 0.7 * len(late):
                best = [(w, s) for w, s in hit.items()], n
    for w, s in best[0]:
        if w in rows and not rows[w].get("pa"):
            rows[w].update({"pa": s["a"], "pb": s["b"], **({"p": s["p"]} if s["p"] else {})})
    return [[w, s["a"], s["b"], s["p"]] for w, s in best[0] if w not in rows], _site(best[1], ev.get("venue") or "") if best[1] else ""


def film(ev: dict, store) -> list[list]:
    """演出时能不能拍：听主催和场地的，没有主催的听团体的；帖子里没写的，看海报上写没写。"""
    own = [s for s in ev["sources"] if "weibo.com/" in (s.get("url") or "") and s["kind"] in ("主催", "场地", "微博", "团体")]
    if any(s["kind"] == "主催" for s in own):
        own = [s for s in own if s["kind"] != "团体"]
    own.sort(key=lambda s: s.get("at") or "", reverse=True)
    own.sort(key=lambda s: RANK.get(s["kind"], 4))
    if fixed := [x["cam"] for s in own if "cam" in (x := MEND.get(s["url"].split("?")[0].rpartition("/")[2], {}).get(ev["date"], {}))]:  # 核对过的
        return fixed[0]
    here = lambda s, p: s["kind"] != "团体" or store.told_by(s["url"]) < 2 or proof(ev, notes(store, p))  # 一条行程写了几天的，附着别的日子的海报：那上面的规定不算这场的
    on_pic = lambda: next((c for s in own for p in s.get("pics") or [] if (c := find_cam("\n".join(x for x in words(notes(store, p)) or () if re.search(r"本场|演出|公演|全场|全程|活动|观众", x)))) and here(s, p)), [])
    had, late = next((s for s in own if s.get("cam")), {}), ev.get("lens") or {}
    return relight(had.get("cam") or on_pic(), late["v"] if late.get("at", "") > (had.get("at") or "") else [])  # 后来补说的盖过原帖


_DECK = re.compile(r"\W*DJ\s*(?:PART|TIME|SET|STAGE|环节|阶段|时间)\W*", re.I)
_STAGE = re.compile(r"\W*(?:IDOL|LIVE|BAND|地偶|偶像|乐队)\s*(?:PART|TIME|SET|STAGE|环节|阶段|时间)\W*", re.I)


def decks(tt: list[dict], store, said: list[str] = (), acts: list[str] = ()) -> set[str]:
    """时间表上「DJ PART」下面的，还有帖子里写着是 DJ 的（said），是 DJ：标出来，不当成同名的偶像。返回都有谁。
    放歌的常把自己的团写进名字（「梦沫Momoo_TakeBlue」），更像上台的团（acts）的那一行还是团的。"""
    who = set()
    for t in tt:
        on, at = False, set()
        for _, text, *_ in sorted((notes(store, t["pic"]) or {}).get("rows") or (), key=lambda r: r[0][1]) if t["pic"] else ():
            on = bool(_DECK.fullmatch(text)) or on and not _STAGE.fullmatch(text)
            if on and (m := re.search(r"(\d{1,2})\s*[:：.]\s*(\d{2})", text)):
                at.add(int(m[1]) * 60 + int(m[2]))
        for r in t["rows"]:
            if not r.get("rest") and (r["a"] % 1440 in at or said and match(r["n"], [*said, *acts]) in said):
                r["dj"] = 1
                who.add(r["n"])
    return (who | set(said)) - {r["n"] for t in tt for r in t["rows"] if not r.get("dj")}


_DOORS = re.compile(r"(?:开场|入场|进场|检票|open)[^\w\n]{0,4}(\d?\d:[0-5]\d)[^\w\n]{0,4}((?:[01]\d|2[0-3]):[0-5]\d)[^\w\n]{0,3}(?:开演|start)", re.I)  # 「开场 11:30｜12:00 开演」，中间那一竖读字时常丢掉


_ROOM = re.compile(r"^[^\w]*((?:\d{1,2}\s*[F楼]\s*)?(?:[主副小]舞台|(?:室|户)外舞台|[外内]场))[^\w]*$")


def halls(ev: dict, tt: list[dict], store) -> None:
    """几个舞台同时演：场地里写着「mini厅、pro厅」的，看每张图上写的是哪个，标在那张时间表上。"""
    if len(tt) > 1 and len({t["pic"] for t in tt}) == 1 and tt[0]["pic"]:  # 一张图上分两段，每一段上面写着「主舞台」「7F 外场」
        rows = sorted((notes(store, tt[0]["pic"]) or {}).get("rows") or (), key=lambda r: r[0][1])
        heads = [re.sub(r"\s+", "", m[1]) for r in rows if (m := _ROOM.match(unicodedata.normalize("NFKC", r[1])))]
        if len(heads) == len(tt) == len({*heads}):
            for t, h in zip(tt, heads):
                t["hall"] = h
            return
    names = [x for p in re.split(r"[&/、,+();]", unicodedata.normalize("NFKC", ev.get("venue") or "")) if re.search(r"(?:厅|馆|剧场|舞台|stage)$", x := p.strip(), re.I) and not re.search(r"市.*区|[路街]", x)]
    if len(tt) < 2 or len(names) < len(tt):
        return

    def score(name: str, some: list[str]) -> float:
        k = plain_key(name)
        return max((SequenceMatcher(None, k, x).find_longest_match(0, len(k), 0, len(x)).size / len(k) for x in map(plain_key, some)), default=0)
    read = [words(notes(store, t["pic"])) or [] if t["pic"] else [] for t in tt]
    got = [[score(n, w) for n in names] for w in read]
    best = [max(range(len(names)), key=lambda j: got[i][j] - max(g[j] for x, g in enumerate(got) if x != i)) for i in range(len(tt))]
    if len({*best}) == len(tt) and all(got[i][j] >= 0.6 and got[i][j] > max(g[j] for x, g in enumerate(got) if x != i) for i, j in enumerate(best)):
        for t, w, j in zip(tt, read, best):
            t["hall"] = next((x for x in w if plain_key(x) == plain_key(names[j])), names[j])
        at = [{tuple(c.zfill(5) for c in x.groups()) for x in _DOORS.finditer(unicodedata.normalize("NFKC", "\n".join(w)))} for w in read]
        if all(len(x) == 1 for x in at) and len(set.union(*at)) > 1:  # 两个舞台不是同时开门的，各写各的
            for t, x in zip(tt, at):
                t["at"] = list(*x)


_FINALE = re.compile(r"(?i)跨年|倒计时|倒數|合影|合照|随机.{0,4}舞|随舞|抽奖|安可|返场|谢幕|致辞|[闭閉]幕|encore|ending|(?<![a-z])SP(?![a-z])|好运|最后的歌声")


def last(tt: list[dict], names: list = ()) -> dict:
    """台上几点结束：最后的跨年、合影、返场也算，特典不算。最后一组只写了几点上台的，按这场一组多久来估，记成 est。
    names：阵容。只知道其中几家几点上台的，后面还有没有别人说不准，也是 est。"""
    ends, sure = [], True
    for t in tt:
        rows = [r for r in t["rows"] if not r.get("rest") or _FINALE.search(r["n"]) and not re.search(r"特典|物[贩販]", r["n"])]
        acts = sorted((r for r in rows if not r.get("rest")), key=lambda r: r["a"])
        ends += [(r["b"], True) for r in rows if r.get("b")]
        if len(acts) > 2 and not acts[-1].get("b"):
            long = sorted([r["b"] - r["a"] for r in acts if r.get("b")] or [y["a"] - x["a"] for x, y in zip(acts, acts[1:])])
            ends.append((acts[-1]["a"] + min(60, max(10, long[len(long) // 2])), False))
    if ends:
        end, sure = max(ends)
    part = len(names) > 4 and len({r["n"] for t in tt for r in t["rows"] if not r.get("rest")}) < len(names) * 0.6
    return {} if not ends else {"last": end} if sure and not part else {"est": end}


_BONUS = re.compile(r"(?:特典会?|特典會|[终終后後]特|物[贩販]会?|签售)(?:典?会?|典?會)(?:时间|時間|环节|環節|开始|開始|开场)?\W*$")
_TILL = re.compile(r"(?:特典会?|特典會|[终終后後]特|物[贩販]会?)\s*[-~–—〜~]+\s*(1\d|2[0-7])\s*[::]\s*([0-5]\d)\W*$")
_NOT_BONUS = re.compile(r"[平前]特|平行|券|须知|优先|免单|入场|区域|流程")


def fill_in(ev: dict, tt: list[dict], stage: dict, groups: list[str]) -> None:
    """时间表上没有、自己写了几点上台的团：表上同一时刻是个没见过的名字，就是她们（图上的「ЯИX」读成了「XNR」）；那段时间表上正好空着的，补一行。"""
    acts = [r for t in tt for r in t["rows"] if not r.get("rest")]
    for t in tt:  # 漫展只写「12:45-13:45 甲团、乙团」：几个团共一大段，自己写了「13:05-13:25」的听自己的
        wide = [r for r in t["rows"] if not r.get("rest") and r.get("b") and r["b"] - r["a"] >= 45 and any(o is not r and not o.get("rest") and o.get("b") and o["a"] < r["b"] and r["a"] < o["b"] for o in t["rows"])]
        for r in wide:
            own = [(a, b) for n, (_, on) in stage.items() if match(n, [whose(r["n"])]) for a, b in on if b and r["a"] <= a and b <= r["b"] and b - a <= 30]
            if len(own) == 1:
                r["a"], r["b"] = own[0]
        if wide:
            t["rows"].sort(key=lambda r: r["a"])
    for n, (sole, on) in stage.items():
        if match(n, [whose(r["n"]) for r in acts]):
            continue
        odd = [r for r in acts for a, b in on if r["a"] == a and (not b or not r.get("b") or abs(r["b"] - b) <= 5) and not match(whose(r["n"]), ev["lineup"]) and not told(whose(r["n"]), groups) and not _SOLO.search(r["n"])]
        if len(odd) == 1:
            odd[0]["n"] = n
        elif sole and len(tt) == 1 and len(on) == 1 and acts and on[0][1]:
            a, b = on[0]
            if 5 <= b - a <= 60 and min(r["a"] for r in acts) - 60 <= a <= max(r.get("b") or r["a"] for r in acts) + 60 and all(b <= r["a"] or a >= (r.get("b") or r["a"] + 5) for r in acts):
                tt[0]["rows"].append(new := {"a": a, "b": b, "n": n})
                tt[0]["rows"].sort(key=lambda r: r["a"])
                acts.append(new)


def after(ev: dict, tt: list[dict], store=None, own: list = ()) -> list | None:
    """台上演完接着的终特：[几点开始, 几点结束]，没写结束的是 None。先看时间表上那一行，再看图上别处写的，再跟各团自己发的对一遍。
    own：[团名, 开始, 结束, 平/终/前, 几点上台, 那天是不是只有这一场]。"""
    start = next((int(t[:2]) * 60 + int(t[3:]) for t in (ev.get("start"), ev.get("open")) if t), None)
    done = last(tt)
    end = done.get("last") or done.get("est") or (_late(int(ev["end"][:2]) * 60 + int(ev["end"][3:]), start) if ev.get("end") and start is not None else None)
    if start is None:
        return None

    def fits(a: int, b: int | None) -> list | None:
        a = _late(a, start)
        b = b if b is None else _late(b, start) if _late(b, start) > a else b + 1440
        return [a, b] if (a > start + 30 if end is None else end - 5 <= a <= end + 150) and (b is None or 30 <= b - a <= 360) else None
    rows = [r for t in tt for r in t["rows"]]
    for some in ([(r["a"], r.get("b")) for r in rows if r.get("rest") and re.search(r"特典|[终終后後]特|物[贩販]", r["n"])], [(r["pa"], r["pb"]) for r in rows if r.get("pa") and not re.search(r"[平前]特", r.get("p") or "")]):  # 图上写明是平特的，开始得再晚也不是终特
        if ok := [x for x in (fits(*s) for s in some) if x]:
            return [min(a for a, _ in ok), max((b for _, b in ok if b), default=None)]
    at, said = {r["n"]: r["a"] for r in rows if not r.get("rest")}, []
    for n, a, b, kind, on, sole in own:
        here = sole if on is None else abs(_late(on, start) - at[n]) < 46 if n in at else start - 10 <= _late(on, start) <= (end or start + 240)
        if here and a is not None and kind != "前" and (kind == "终" or end is not None or len(ev["lineup"]) == 1 and _late(a, start) >= start + 90) and (x := fits(a, b)):
            said.append(x)
    ours = [min(a for a, _ in said), max((b for _, b in said if b), default=None)] if said else None
    if not store:
        return ours
    _, m, d = map(int, ev["date"].split("-"))
    own, found = {t["pic"] for t in tt}, []
    for p in of(ev):
        n = notes(store, p)
        if not (w := words(n)) or p not in own and (not (fit := proof(ev, n)) or fit[0]):
            continue
        if part := p not in own and find_days(w) != {(m, d)}:
            w = _today(ev, n)
        till = {int(x[1]) * 60 + int(x[2]) for l in w if (x := _TILL.search(l)) and not _NOT_BONUS.search(l)}  # 「终演后特典会-24:00」：只写了到几点
        found += [x for t in till if end and (x := fits(ours[0] if ours else end, t))]
        ps = _abreast(_pieces(n["rows"])) if n.get("rows") and not part else [{**q, "y": i, "h": 1, "x": k, "r": k + 1} for i, l in enumerate(w) for k, q in enumerate(_pieces([[[0, 0, 100, 1], l, 1]]))]
        for q in ps:
            if "text" not in q or not _BONUS.search(q["text"]) or _NOT_BONUS.search(q["text"]):
                continue
            side = [x for x in ps if x is not q and not ("a" in x and x["b"] is None and x["a"] in till) and abs(x["y"] - q["y"]) < 0.65 * max(q["h"], x["h"])]
            right = min((x for x in side if x["x"] >= q["r"] - q["h"]), key=lambda x: x["x"], default=None)
            left = max((x for x in side if x["r"] <= q["x"] + q["h"]), key=lambda x: x["r"], default=None)
            down = min((x for x in ps if "a" in x and not (x["b"] is None and x["a"] in till) and 0 < x["y"] - q["y"] < 2.6 * max(q["h"], x["h"]) and x["x"] < q["r"] and x["r"] > q["x"]), key=lambda x: x["y"], default=None)
            found += [x for s in (right, down, left) if s and "a" in s and (x := fits(s["a"], s["b"]))][:1]
    got = max(found, key=lambda x: (x[1] is not None, x[1] or 0), default=None)
    return [got[0], got[1] or max((b for _, b in said if b and b > got[0]), default=None)] if got else ours


def _clock(s: str) -> int:
    return int(s.split(":")[0]) * 60 + int(s.split(":")[1])


def _hm(x: int) -> str:
    return f"{x // 60 % 24}:{x % 60:02d}"


class Pics:
    def __init__(self, store, folder: Path, near: list[str] = ()):
        self.store, self.dir, self.near, self.pool = store, folder, set(near), lambda: sorted(store.names())
        self.models: Path | None = None  # 大模型放在哪；没设就不用
        self.enough = lambda: False  # 该收尾了，剩下的图下一轮再读
        folder.mkdir(parents=True, exist_ok=True)

    def small(self, pid: str) -> Path:
        return self.dir / f"{pid}.jpg"

    def large(self, pid: str) -> Path:
        return self.dir / f"{pid}.webp"

    def order(self) -> list[dict]:
        """先常去的城市，再看哪天近。"""
        return sorted(self.store.events(), key=lambda e: (e.get("city") not in self.near, e["date"]))

    def whole(self, pid: str) -> Path:
        return self.dir / f"o_{pid}.jpg"

    def front(self, e: dict) -> str | None:
        """帖子里没有海报的场次，秀动页上的那张：图号（见 tw.Hub.posters，取回来了才有）。"""
        from .tw import pid, ticket_art
        return p if (p := pid(ticket_art(e, self.store) or {})) and self.small(p).exists() and not cover(e, self.store) else None

    def _get(self, pid: str, size: str, to: Path) -> bool | None:
        """取到 True，图没了 False，网络不通 None。"""
        if pid.startswith("t_"):  # 秀动页上的海报已经在手边，不去微博图床取
            if f := next((f for f in (self.large(pid), self.small(pid)) if f.exists()), None):
                shutil.copyfile(f, to)
            return bool(f)
        try:
            r, body = sources.http(f"{CDN}/{size}/{pid}.jpg", REFERER, timeout=20)
        except urllib.error.HTTPError as ex:
            log.info("图没取到：HTTP %d", ex.code)
            return False if ex.code < 500 else None
        except Exception as ex:
            log.info("图没取到：%s", type(ex).__name__)
            return None
        if len(body) < 500 or not (r.headers.get("Content-Type") or "").startswith("image/"):
            return False
        tmp = to.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.replace(to)
        return True

    def face(self, pid: str) -> Path:
        return self.dir / f"a_{pid}.jpg"

    def faces(self, pids: list[str], seconds: float = 20, python: str = "") -> None:
        """成员的头像。换下来的、演完的，一起清掉。「编号_左_上_边长」是从公式照上裁下来的脸。"""
        stop, want = time.time() + seconds, {self.face(p).name for p in pids}
        for f in self.dir.glob("a_*"):
            if f.name not in want and not f.name.startswith("a_tw"):
                f.unlink()
        todo = [p for p in pids if not self.face(p).exists() and (self.store.meta(f"face-try:{p}") or "") < now().date().isoformat()]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda p: time.time() < stop and self._get(p, "orj360", self.face(p)), [p for p in todo if "_" not in p]))
        with tempfile.TemporaryDirectory() as d:
            box, cut = Path(d), [p for p in todo if "_" in p][:24 if python else 0]
            with ThreadPoolExecutor(4) as pool:
                got = [p for p, ok in zip(cut, pool.map(lambda p: time.time() < stop and self._get(p.partition("_")[0], "mw2000", box / f"a_{p}.jpg"), cut)) if ok]
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                got and subprocess.run([python, "-I", str(Path(__file__).with_name("tint.py")), d, *(f"a_{p}" for p in got)], capture_output=True, timeout=40, env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir()})
            for p in got:
                if (f := box / f"c_{p}.jpg").exists():
                    shutil.move(f, self.face(p))
        for p in todo:  # 这一轮没轮到的不算试过
            if ("_" not in p or p in cut) and not self.face(p).exists() and time.time() < stop:
                self.store.meta(f"face-try:{p}", now().date().isoformat())

    def _missed(self, pid: str) -> None:
        n = int((self.store.meta(f"pic-try:{pid}") or f"{READER}:0").rpartition(":")[2])
        self.store.meta(f"pic-try:{pid}", f"{READER}:{n + 1}")

    def covers(self, seconds: float = 25) -> int:
        """还没有封面的场次，把封面取回来。"""
        stop = time.time() + seconds
        todo = list(dict.fromkeys(p for e in self.order() if (p := cover(e, self.store)) and not self.small(p).exists() and self.store.meta(f"pic-try:{p}") != GONE))

        def one(p: str) -> bool:
            return time.time() < stop and self._get(p, "orj360", self.small(p))
        with ThreadPoolExecutor(4) as pool:
            return sum(map(bool, pool.map(one, todo)))  # 网络不通的那张是 None

    def tints(self, python: str) -> None:
        """每张封面取一次主色，网页上那一场的时间条就用它。"""
        todo = list(dict.fromkeys(p for e in self.order() if (p := cover(e, self.store)) and self.small(p).exists() and hues(self.store, p)[0] != TINT))
        for some in (todo[i:i + 60] for i in range(0, len(todo), 60)):
            try:
                r = subprocess.run([python, "-I", str(Path(__file__).with_name("tint.py")), str(self.dir.resolve()), *some], capture_output=True, text=True, encoding="utf-8",
                                   timeout=40, env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir(), "PYTHONIOENCODING": "utf-8"})
            except (OSError, subprocess.SubprocessError) as ex:
                log.warning("取色没跑起来：%s", type(ex).__name__)
                return
            got = {x["pid"]: x["tint"] for x in map(json.loads, r.stdout.splitlines())}
            if not got:
                log.warning("取色出错：%s", (r.stderr.strip().splitlines() or ["?"])[-1][:200])
                return
            for p in some:
                self.store.meta(f"pic-tint:{p}", json.dumps({"v": TINT, "tint": got.get(p, [])}))

    def originals(self, python: str, events: list[dict], groups: list[str], seconds: float = 20) -> None:
        """时间表的原图，照原来的大小另备一张，给人保存和分享。"""
        stop, today = time.time() + seconds, now().date().isoformat()
        todo = [p for p in dict.fromkeys(t["pic"] for e in events for t in timetable(e, self.store, events, groups)) if p and not self.whole(p).exists() and self.store.meta(f"whole-try:{p}") != today]
        with tempfile.TemporaryDirectory() as d:
            box = Path(d)
            with ThreadPoolExecutor(4) as pool:
                got = [p for p, ok in zip(todo, pool.map(lambda p: time.time() < stop and self._get(p, "mw2000", box / f"o_{p}.jpg"), todo)) if ok]
            for some in (got[i:i + 8] for i in range(0, len(got), 8)):
                with contextlib.suppress(OSError, subprocess.SubprocessError):  # 没压小的，照原样放
                    subprocess.run([python, "-I", str(Path(__file__).with_name("tint.py")), d, *(f"o_{p}" for p in some)], capture_output=True, timeout=40, env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir(), "PYTHONIOENCODING": "utf-8"})
                for p in some:
                    shutil.copyfile(box / f"o_{p}.jpg", self.whole(p))
        for p in todo:
            if not self.whole(p).exists() and time.time() < stop:
                self.store.meta(f"whole-try:{p}", today)

    def moved(self, events: list[dict], groups: list[str]) -> list[tuple[dict, str, str]]:
        """时间表换过图的，跟上次放上网页的比一比，记下谁改了时间。返回要通知的：(场次, 怎么变的, 原帖)。"""
        out = []
        for e in events:
            tt, had = timetable(e, self.store, events, groups), json.loads(self.store.meta(f"tt:{e['id']}") or "{}")
            if not tt:
                if had.get("pics") and not of(e):  # 这一场一张图都没有：那是以前用过这个编号的场次留下的
                    self.store.drop_meta([f"tt:{e['id']}"])
                continue  # 换上的图还没读完，先留着上次的
            said = any(t.get("said") for t in tt)
            pics = sorted({t["pic"] for t in tt if t["pic"]})
            when = [x for p, x in posted(e).items() if p in {*pics} - {*(had.get("from") or [] if had.get("was") else had.get("pics") or [])} and x]
            stale = lambda at: bool(when) and max(when) < (at - dt.timedelta(hours=36)).isoformat()  # 换上的图早就贴在那里了：是我们换了一张看，不是主催刚改了时间
            keep = had.get("from", pics) != pics and not (had.get("was") and had.get("from") and stale(dt.datetime.fromisoformat(had["at"])))  # 换回了原来那张，就不再写改过
            new = {"pics": pics, **({"said": 1} if said else {}), "rows": [[r["n"], r["a"], r["b"]] for t in tt for r in t["rows"] if not r.get("rest")], **{k: had[k] for k in ("at", "was", "from") if k in had and keep}}
            if had and (said and had.get("said") or (had.get("said") or not said) and {*pics} - {*had["pics"]}) and not stale(now()) and (diff := moves(had["rows"], new["rows"])):  # 从看图换成看正文，或者同一张图读得更准了，都不算主催改了时间
                new.update(at=now().isoformat(), was={n: a for n, (a, _) in diff.items()}, **{"from": None if said else had["pics"]})
                some = "、".join(f"{n} {_hm(a)} → {_hm(b)}" for n, (a, b) in sorted(diff.items(), key=lambda x: x[1][1])[:4])
                url = next((s["url"] for s in e["sources"] if s["kind"] != "揭示板" and tt[0]["pic"] in [*(s.get("pics") or []), *(p for p, _ in s.get("more") or [])]), e["sources"][0]["url"])
                out.append((e, f"时间表已调整：{some}" + (f" 等 {len(diff)} 组" if len(diff) > 4 else ""), url))
            if new != had:
                self.store.meta(f"tt:{e['id']}", json.dumps(new, ensure_ascii=False))
        ids = {str(e["id"]) for e in [*events, *self.store.events((now() - dt.timedelta(days=PAST)).date().isoformat(), hidden=True)]}  # 更正.txt 里删掉的先留着，那一行去掉了还要用；演过的也留几天，后面几场要比对
        self.store.drop_meta([k for p in ("tt:", "bill:") for k in self.store.meta_keys(p) if k[len(p):] not in ids])
        return out

    def notice(self, e: dict, tt: list[dict]) -> dict:
        """网页上时间表旁边写的：哪几组改过时间，或者有人说改了、新表还没出来。"""
        had, note, at, on = json.loads(self.store.meta(f"tt:{e['id']}") or "{}"), e.get("tt_note"), posted(e), {t["pic"] for t in tt}
        if note:
            swap = [had.get("at") or "", *(at[p] for s in e["sources"] if s.get("pics_at") for p in on & set(s.get("pics") or []))]  # 提醒前不久刚换过图，说的就是那次
            near = (dt.datetime.fromisoformat(note["at"]) - dt.timedelta(hours=12)).isoformat()
            note = None if max(swap) >= near or any(at.get(p, "") >= note["at"] for p in on) else note
        return {"tt_note": note if tt else None, **({"tt_was": had["was"], "tt_at": had["at"]} if tt and had.get("was") else {})}

    def unread(self, again: bool | None = None) -> list[str]:
        """还没读过的图，和要放大看却还没有大图的；以前读过、那时候没把要用的留下来的，排在后面（again：只要这些；False：不要这些）。"""
        out, old = [p for p in self.songs() if not notes(self.store, p)], []
        for e in self.order():
            mine = of(e)
            out += [p for p in mine if not notes(self.store, p)]
            out += [p for p in self.shown(e) if not self.large(p).exists()]
            out += [p] if not (e.get("open") and e.get("start")) and (p := self.front(e)) and not notes(self.store, p) else []
            old += [p for p in mine if (w := words(n := notes(self.store, p))) is None or "text" in n and "meet" not in n and many(w)]
        return [p for p in dict.fromkeys(out + old if again is None else old if again else out) if self.store.meta(f"pic-try:{p}") != GONE]

    def loose(self) -> list[str]:
        """不跟着哪一场的图（主办只发了张图、团体行程里链接过去的）：可能是那天各团的特典时间。"""
        return [p for p in [*self.notices(), *json.loads(self.store.meta("loose") or "{}")] if PID.fullmatch(p) and not notes(self.store, p) and self.store.meta(f"pic-try:{p}") != GONE]

    def notices(self) -> list[str]:
        """团体官号的公告，内容只写在图上的：谁毕业、谁暂休。"""
        return [p for x in json.loads(self.store.meta("notices") or "{}").values() if not x.get("d") for p in x["p"]]

    def songs(self) -> list[str]:
        """生日 SP 的歌单，上面写着请了谁。"""
        return [p for x in json.loads(self.store.meta("songs") or "{}").values() for s in x if not s["a"] and not s["n"] for p in s["p"] if PID.fullmatch(p)]

    def rough(self) -> list[str]:
        """还没放大细读过的时间表。有漏的（阵容里有人没排上，或者中间空了一段）在前，其余的随后：放大再读一遍，没见过的团也不容易认错。"""
        out, rest, events, groups = [], [], self.order(), self.pool()
        for e in events:
            tt = timetable(e, self.store, events, groups)
            if not tt or any(t.get("said") for t in tt):
                continue
            there = [r["n"] for t in tt for r in t["rows"]]
            gap = any(x["b"] and 10 <= y["a"] - x["b"] <= 60 for t in tt for x, y in zip(t["rows"], t["rows"][1:]))
            odd = any(not r.get("rest") and not _SOLO.search(r["n"]) and r["n"] not in e["lineup"] and not told(r["n"], groups) for t in tt for r in t["rows"])  # 没见过的名字，多半是读错了
            (out if gap or odd or any(not match(n, there) for n in e["lineup"]) else rest).extend(p for t in tt if (p := t["pic"]) and "fine" not in (notes(self.store, p) or {}))
        return [p for p in dict.fromkeys(out + rest) if self.store.meta(f"pic-try:{p}") != GONE]

    def stale(self, table: bool, eye: int = EYE) -> list[str]:
        """以前的模型读的，用新的再读一遍：先有时间表的（table），再别的。"""
        eye = eye if table else PLAIN
        got = {p: n for e in self.order() for p in of(e) if (n := notes(self.store, p)) and n.get("eye", 0) < eye and bool(n.get("rows")) == table}
        return [p for p in got if self.store.meta(f"pic-try:{p}") != GONE]

    def shown(self, e: dict) -> list[str]:
        c = cover(e, self.store)
        return list(dict.fromkeys(([c] if c else []) + [p for p in of(e) if tables(notes(self.store, p))]))

    def read(self, python: str, seconds: float) -> int:
        """把没读过的图读一遍。读图在单独的程序里做，不带任何密钥。"""
        stop, done = time.time() + seconds, 0
        todo, fine, again, larger = [], False, False, None

        def model() -> str:
            nonlocal larger
            if larger is None:
                larger = str(self.brain() or "")
            return larger
        steps = iter([(lambda: self.unread(False), False, False), (self.loose, False, False), (lambda: self.unread(True), False, False), (self.rough, True, False), (lambda: self.stale(True) and self.stale(True, EYE if model() else PLAIN), True, True), (lambda: self.stale(False), False, True)])  # 新图都读完了，再把有时间表的放大细读，最后重读旧的
        eye = lambda: EYE if fine and model() else PLAIN

        def lost(p: str) -> None:
            if again:  # 重读没读成，以前读的接着用
                self.store.meta(f"pic:{p}", json.dumps({**notes(self.store, p), "eye": eye()}, ensure_ascii=False))
            else:
                self._missed(p)
        while time.time() < stop - (60 if fine else 8) and not self.enough():
            if not todo:
                if not (step := next(steps, None)):
                    break
                todo, fine, again = step[0](), *step[1:]
                continue
            some, todo = todo[:1 if fine else 6], todo[1 if fine else 6:]
            with tempfile.TemporaryDirectory() as d:
                box = Path(d)
                with ThreadPoolExecutor(4) as pool:
                    got = dict(zip(some, pool.map(lambda p: self._get(p, "mw2000", box / f"{p}.jpg"), some)))
                for p in some:
                    if got[p] is False:
                        lost(p)
                left = {p for p in some if got[p]}
                if not left:
                    if None in got.values():
                        return done
                    continue
                try:
                    r = subprocess.run([python, "-I", str(Path(__file__).with_name("eye.py")), d, *(["fine", *filter(None, [model()])] if fine else [])], capture_output=True, text=True, encoding="utf-8",
                                       timeout=120 if fine else 60, env={"PATH": os.environ.get("PATH", ""), "HOME": d, "PYTHONIOENCODING": "utf-8"})
                    text, code, why = r.stdout, r.returncode, (r.stderr.strip().splitlines() or ["?"])[-1][:200]
                except subprocess.TimeoutExpired as ex:
                    text, code, why = (ex.stdout or b"").decode("utf-8", "replace") if isinstance(ex.stdout, bytes) else ex.stdout or "", 1, "超时"
                except OSError as ex:
                    log.warning("读图没跑起来：%s", type(ex).__name__)
                    return done
                for p in left if fine else ():  # 细读只试一回，没读成就用原来的
                    self.store.meta(f"pic:{p}", json.dumps({**(had := notes(self.store, p) or {"v": READER}), "fine": had.get("fine") or [], "eye": eye()}, ensure_ascii=False))
                for line in text.splitlines():
                    try:
                        x = json.loads(line)
                    except ValueError:
                        continue
                    new, had = digest(x["rows"], x["size"], eye()), notes(self.store, x["pid"]) or {}
                    big = box / f"{x['pid']}.webp"
                    if new.get("rows") or not had.get("rows") and (big.exists() or not had):  # 以前读出过时间表，这回没读出来的，留着以前的
                        self.store.meta(f"pic:{x['pid']}", json.dumps({**new, **({"fine": x["fine"]} if fine else {})}, ensure_ascii=False))
                    if big.exists():
                        x["pid"].startswith("t_") or shutil.copyfile(big, self.large(x["pid"]))
                        done += 1
                    else:
                        lost(x["pid"])
                    left.discard(x["pid"])
                for p in sorted(left)[:1 if code else None]:  # 按名字顺序读的，断在哪张就算哪张的
                    lost(p)
                if code or why.startswith("大模型"):
                    log.warning("读图出错：%s", why)
        return done

    def brain(self) -> Path | None:
        """大模型的位置。上回没取到的，过三小时再试。"""
        if not self.models or not (self.models / "rec.onnx").exists() and time.time() - float(self.store.meta("brain") or 0) < 10800:
            return None
        if not (f := brain(self.models)):
            self.store.meta("brain", str(time.time()))
        return f

    def begin(self, eye: Path, seconds: float) -> None:
        """扫描大半时间在等，趁这会儿把图取回来读掉。"""
        def run() -> None:
            stop = time.time() + seconds
            try:
                self.covers(min(25, seconds))
                if py := ready(eye):
                    self.tints(py)
                    if self.unread() or self.loose() or self.rough() or self.stale(True) or self.stale(False):
                        self.read(py, stop - time.time())
            except Exception as ex:
                log.warning("图片这次没弄好：%s", type(ex).__name__)
        self.side = threading.Thread(target=run, daemon=True)
        self.side.start()

    def finish(self) -> None:
        self.side.join(75)

    def dress(self, e: dict, events: list[dict], groups: list[str], own: list = (), stage: dict | None = None) -> dict:
        """网页上这一场要用的：封面、有没有大图、时间表、最后一组几点下台。"""
        said, e = e["lineup"], {**spelled(e, groups), "front": self.front(e)}
        from . import posters
        c, tt = cover(e, self.store), timetable(e, self.store, events, groups)
        fill_in(e, tt, {n: x for n, x in (stage or {}).items() if n not in (e.get("out") or ())}, groups)
        for t, r in ((t, r) for t in tt for r in t["rows"] if not r.get("rest") and not r.get("b")):  # 表上写着「21:15-end」，那个团自己写了「演出时间:21:15-21:35」；跟下一组撞上的不算
            if off := next((x[6] for x in own if x[4] == r["a"] and x[6:] and 5 <= (x[6] or 0) - r["a"] <= 60 and x[6] <= min((o["a"] for o in t["rows"] if o["a"] > r["a"]), default=1e9) and match(whose(r["n"]), [x[0]])), None):
                r["b"] = off
        if spots := {k: v for s in e["sources"] for k, v in (s.get("spots") or {}).items()}:  # 核对过的：各组特典在哪
            for r in (r for t in tt for r in t["rows"] if not r.get("rest")):
                if hit := match(whose(r["n"]), list(spots)):
                    r["p"] = spots[hit]
        if ends := {k: v for s in e["sources"] for k, v in (s.get("ends") or {}).items()}:  # 各组终特在哪
            for r in (r for t in tt for r in t["rows"] if not r.get("rest")):
                if hit := match(whose(r["n"]), list(ends)):
                    r["q"] = ends[hit]
        if gone := absent(e, tt, self.store, events, groups) | swapped(e, tt, self.store, events, groups):
            e = {**e, "lineup": [n for n in e["lineup"] if n not in gone]}
        c = c if c and (self.small(c).exists() or self.large(c).exists()) else None
        if c and c == frame(e, self.store) and self.small(c).exists() and self.small(c).stat().st_size < 4000:
            c = None  # 视频开头是一片黑的，封面上什么都没有
        acts, more = [r for t in tt for r in t["rows"] if not r.get("rest")], {"lineup": e["lineup"]} if e["lineup"] != said else {}
        if acts and (a := min(r["a"] for r in acts)) < 1440 and (not (s := e.get("start")) or a < int(s[:2]) * 60 + int(s[3:])):  # 没写几点开演，或者时间表上更早就有人上台
            more["start"] = f"{a // 60:02d}:{a % 60:02d}"
            more.update({"open": None} if (e.get("open") or "") >= more["start"] else {})
        elif acts and (o := doors({**e, "open": None, "start": f"{a // 60:02d}:{a % 60:02d}"}, self.store))[1] and o[1] != e["start"]:
            more.update(zip(("open", "start"), o))  # 图上写的开演就是第一组上台的时间：帖子里写错了，听图的
        if not all((e | more).get(k) for k in ("open", "start")):
            o, s = doors(e | more, self.store)
            more.update({k: v for k, v in (("open", o), ("start", s)) if v and (not (e | more).get(k) or k == "open" and e[k] == s)})
        if new := [n for n in dict.fromkeys(whose(r["n"]) for r in acts) if told(n, groups) and not re.search(r"\d:\d", n) and not match(n, e["lineup"])]:
            more["lineup"] = split_names("\n".join([*e["lineup"], *new]))
        hers_too = {*(e.get("came") or ()), *(e.get("met") or () if not e.get("act") else ())}  # 照她们自己的行程并进来的，主催的名单还在海报上
        listed = [n for n in said if n not in hers_too]
        few = len(listed) < 2 or len(listed) < 4 and any(s["kind"] == "团体" for s in e["sources"]) and not re.search(r"(?i)[23]\s*-?\s*man(?![a-z])", e["title"])  # 主催没写阵容，只有一两个团自己说要来
        if not acts and few and (seen := bill(e, self.store, groups)) and (not listed or len(seen) > 2 and any(match(n, seen) for n in e["lineup"])) \
                and all(match(n, hers) or drawn(e, self.store, n) for hers in [[clean_group(s["author"]) for s in e["sources"] if s["kind"] == "团体"] + [*hers_too]] for n in e["lineup"] if not match(n, seen)):
            rest = [n for n in e["lineup"] if not match(n, seen)]
            more["lineup"] = [*seen, *rest]
            if json.dumps(seen) != self.store.meta(f"bill:{e['id']}"):
                self.store.meta(f"bill:{e['id']}", json.dumps(seen))  # 找成员、取头像时也要用
        more.update(posters.fill({**e, **more, "pic": cover(e, self.store)}, self.store, groups, few and not acts and "lineup" not in more))
        if few and not acts and more.get("lineup") and not self.store.meta(f"bill:{e['id']}"):
            self.store.meta(f"bill:{e['id']}", json.dumps(more["lineup"]))
        on = {n: x for n, x in (stage or {}).items() if match(n, (e | more)["lineup"])}
        if not tt and not e.get("plan") and not (e | more).get("start") and re.search(r"(?i)one[\s-]?man|ワンマン|专场", e["title"]) and len((e | more)["lineup"]) == len(on) == 1 and (x := [*on.values()][0])[0] and len(x[1]) == 1 and x[1][0][0] < 1440:
            more["start"] = f"{x[1][0][0] // 60:02d}:{x[1][0][0] % 60:02d}"  # 专场：她自己写的「演出时间」就是开演
        if not acts and not e.get("end"):
            more.update({k: v for k, v in zip(("end", "perk"), closes(e | more, self.store)) if v and not e.get(k)})
        if not tt and not any(s.get("uni") for s in e["sources"]) and (one := finale(e | more, self.store)):
            more["uni"] = one
        if not e.get("prices") and "免费" not in (tags := e.get("tags") or []):
            if cost := fares(e, self.store):
                more["prices"] = cost
            elif gratis(e, self.store):
                more["tags"] = [*tags, "免费"]
        if spot := place(e, self.store):
            more["venue"] = spot
        halls(e, tt, self.store)
        if dj := decks(tt, self.store, [n for s in e["sources"] for n in s.get("dj") or ()], (e | more)["lineup"]):
            more["lineup"] = [n for n in (e | more)["lineup"] if n not in dj]
        some, site = meets(e | more, tt, self.store)
        tint, cam = hues(self.store, c)[1] if c else [], film(e, self.store)
        return {**more, **({"pic": c} if c else {}), **({"tint": tint} if tint else {}), **({"cam": cam} if cam else {}), **({"big": 1} if c and self.large(c).exists() else {}), **({"tt": tt} if tt else {}), **self.notice(e, tt), **last(tt, (e | more).get("lineup") or ()), **({"aft": aft} if (aft := after(e | more, tt, self.store, [*(x[:6] for x in own), *([n, a, b, "", None, True] for n, a, b, _ in some)])) else {}), **({"meet": some} if some else {}), **({"site": site} if site else {})}

    def tidy(self) -> None:
        """演完的场次，图和记录一起清掉。"""
        events = self.store.events((now() - dt.timedelta(days=1)).date().isoformat(), hidden=True)  # 跨零点的还在演。更正.txt 里删掉的也留着，那一行去掉了还要用
        keep = {p for e in events for p in of(e)} | {p for e in events if (p := self.front(e))} | set(self.songs()) | set(self.notices()) | set(json.loads(self.store.meta("loose") or "{}"))
        show = {p for e in events for p in self.shown(e)}
        for f in self.dir.iterdir():
            if f.stem.removeprefix("o_") not in show and not f.stem.startswith(("a_", "t_")):
                f.unlink()
        self.store.drop_meta([k for k in self.store.meta_keys("look:") if k[5:] not in keep])
        self.store.drop_meta([k for k in self.store.meta_keys("pic") if (p := k.partition(":")[2]) not in keep and not (p.startswith("t_") and k.startswith("pic-tint:"))])


BRAIN = ("https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/rec/PP-OCRv6_rec_medium.onnx",
         "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b")


def brain(folder: Path, seconds: float = 60) -> Path | None:
    """认名字用的大模型。没有就下载一次，内容对得上才用；取不到，这一轮就只用小模型。"""
    f, part = folder / "rec.onnx", folder / "rec.part"
    if f.exists():
        return f
    try:
        folder.mkdir(parents=True, exist_ok=True)
        seen, stop = hashlib.sha256(), time.time() + seconds
        with urllib.request.urlopen(urllib.request.Request(BRAIN[0], headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r, open(part, "wb") as o:
            while chunk := r.read(1 << 20):
                seen.update(chunk)
                o.write(chunk)
                if time.time() > stop:
                    raise TimeoutError
        if seen.hexdigest() != BRAIN[1]:
            raise ValueError
        part.rename(f)
        return f
    except Exception as ex:
        log.warning("大模型没取到：%s", type(ex).__name__)
        part.unlink(missing_ok=True)
        return None


def ready(folder: Path) -> str | None:
    """读图的程序装好了没有；没装就装一次。"""
    py = folder / "bin" / "python"
    if py.exists():
        return str(py)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(folder)}
    try:
        subprocess.run([sys.executable, "-m", "venv", str(folder)], check=True, capture_output=True, timeout=60, env=env)
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--no-cache-dir", "--no-deps", "--only-binary", ":all:", "--require-hashes", "-r", str(Path(__file__).with_name("eye.txt"))],
                       check=True, capture_output=True, text=True, timeout=120, env=env)
    except (OSError, subprocess.SubprocessError) as ex:
        log.warning("读图的程序没装上：%s", ((getattr(ex, "stderr", "") or "").strip().splitlines() or [type(ex).__name__])[-1][:200])
        subprocess.run(["rm", "-rf", str(folder)], check=False)
        return None
    return str(py)
