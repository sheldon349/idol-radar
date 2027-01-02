"""时间表：把图上读到的字排成「几点、哪一组、特典几点在哪」。"""
from __future__ import annotations

import datetime as dt
import json
import pickle
import re
import statistics
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

from .parser import _ENCORE, clean_group, norm_name

_T = r"(?<!\d)(?<!\d:)([012]?\d) ?[:.] ?([0-5]\d)(?!\d)"
_RANGE = re.compile(_T.replace(r"(?!\d)", "") + r"\s*[-~至到:.]{0,3}\s*([012]?\d) ?[:.] ?([0-5]\d)(?!\d)")
_ONE = re.compile(_T)
_PERK = re.compile(r"平特|终特|終特|前特|后特|後特|特典|特点会|物贩|物販|チェキ|场外|場外|场内|場内|门[内外]|柱后|检票口")
_ZONE = re.compile(r"[^\W\d_a-zA-Z]{0,6} ?[A-Za-z]\d?(?: ?/ ?[A-Za-z]\d?)* ?(?:区域?|桌|台)")  # 「谷多星A区」「门廊A/B桌」
_FLOOR = re.compile(r"\W*(?:B?\d{1,2} ?(?:楼|層|层|F)|[一二三四五六七八九十]{1,2}[楼層层])\W*")  # 「平特 | 5楼」
_REST = re.compile(r"大合影|合影|合照|入场|入場|开场|開場|\bopen\b|\bstart\b|特典|[平终終前后後]特(?!别)|特点会|物贩|物販|签到|检票(?!口)|休息|换气|拍摄|换场|转场|抽奖|抽獎|红包|问答|互动|互换|混团|游戏|清场|散场|布置|饮品|甜点|自由活动|彩排|^(?:跨年|新年|圣诞|平安夜|元旦)\s*SP$|^(?:跨年|新年|\W)*倒(?:计时|數)|环节|随机.{0,4}舞|随舞|宅舞|大合唱|返场|安可|(?<![a-z])encore(?![a-z])|好运|最后的歌声|^[?？][\s?？]*[?？]$", re.I)  # 「？？？」是主办留的神秘环节
_FAIR = re.compile(r"\W*(?:[终終]?特典[会會]?|[终終]特)(?:时间|時間|环节|環節)?\W*")
_ROUND = re.compile(r"\W*(?:[终終](?:演[后後]?|场|場|[后後])?|演出?[后後])?的?(?:特典?|物[贩販])[会會]?(?:时间|時間|环节|環節)?\W*")  # 一整行写的是「终演特典时间」「特典会」
_DESK = re.compile(r"([^\W\d_a-zA-Z]{2,}?)(?:[A-Za-z]\d?|[^\W_]|\W{1,2})?$")  # 「谷多星A」：地方，后面跟着一个字母
_LIKE_LETTER = {"日": "B", "曰": "B", "8": "B", "0": "D", "口": "D", "O": "D", "Q": "D"}
_KIND = re.compile(r"\W*(平|前|[终終](?=演|[后後])|(?=演[后後]))(?:行|演|[后後])*的?特(?:典[会會]?)?\W*")  # 名字右边写着「平行特典」「终演后特典」
_SIDE = re.compile(r"[场場][内外]\s*[终終后後]特(?:典会?)?")
_PHOTO = re.compile(r"(?:全[场体员]|集体|最后)?大?合[影照]")
_LAST = re.compile(r"返场|安可|大合[影照]|(?<![a-z])encore(?![a-z])|倒(?:计时|数|數)", re.I)
_HEAD = re.compile(r"^(?:演出|出演|上台|表演|活动|特典|开始|結束|结束)?(?:时间表?|時間表?|团体|團體|组合|内容|流程|安排|位置|区域|分区|阵容|名称|顺序)$|time ?table|^(?:start|open|time|live|meet|met|(?-i:META)|artist|group|stage)$", re.I)
_PART = re.compile(r"(?:演出|舞台|公演|表演|live)\s*(?:part|第)?\s*[\d一二三]?\s*部?分?", re.I)  # 自己的专场，写「演出part1」就是自己上台
_SOLO = re.compile(r"生日|生诞|生誕|birthday|毕业|\bsp\b|SP\b|生.{0,4}sp", re.I)
_NOVICE = re.compile(r"研修|练习生|練習生|见习|見習")
CLEAR = 0.93  # 读得有这么大把握的，名字才算一个字母都不会错
_NTH = re.compile(r"(?<![a-z])day\W?([1-4])(?!\d)", re.I)
_DASH = str.maketrans("—–−〜～", "---~~")
_DATE = re.compile(r"(?<!\d)(?<!\d:)(?:20\d\d ?[./年:-] ?)?(1[0-2]|0?[1-9]) ?[./月-] ?(3[01]|[12]\d|0?[1-9])(?:日|(?=\d\d:\d\d)|(?![\d:]))")
_FULL = re.compile(r"(?<!\d)20\d\d ?[./年-] ?(?:1[0-2]|0?[1-9]) ?[./月-] ?(?:3[01]|[12]\d|0?[1-9])日?(?![\d:])")


_NO_COLON = re.compile(r"(?<!\d)([01]\d|2[0-4]):?([0-5][05])(\s*-\s*)([01]\d|2[0-4]):?([0-5][05])(?!\d)")


_STAMPED = re.compile(r"(?<!\d)([012]?\d):([0-5]\d)\s*-\s*([012]\d):?([0-5])(?=@|[A-Za-z][\w!.·-]*(?:_|official|project|idol))[^\s]+$", re.I)  # 「19:30-202某团_official」：最后一位被微博水印压住了


_SPECK = re.compile(r"\s*([012]?\d) ?: ?([0-5]\d)\s*-\s*([012]?\d) ?: ?([0-5]\d)\d\s*")  # 「13:00-13:306」：时间旁边的小图案读成了一个数字


@lru_cache(maxsize=16384)
def _clean(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate(_DASH)
    s = _NO_COLON.sub(lambda m: f"{m[1]}:{m[2]}{m[3]}{m[4]}:{m[5]}" if 10 <= (_hm(m[4], m[5]) - _hm(m[1], m[2])) % 1440 <= 120 else m[0], s)  # 「14:55-1515」「1515-1535」：冒号太细，没读出来
    s = _STAMPED.sub(lambda m: f"{m[1]}:{m[2]}-{m[3]}:{m[4]}0" if 5 <= (_hm(m[3], m[4] + "0") - _hm(m[1], m[2])) % 1440 <= 120 else m[0], s)
    if (m := _SPECK.fullmatch(s)) and 5 <= (_hm(m[3], m[4]) - _hm(m[1], m[2])) % 1440 <= 120:
        s = s[:m.end(4)]
    s = re.sub(r"(?<=[:.]\d\d)(?=[012]\d[:.]\d\d)", " ", s)  # 「14:1012:20」是两个时间粘住了
    s = re.sub(r"(?<![A-Za-z0-9])B3?(?=[:.]\d\d)", "13", s)
    s = re.sub(r"(?<![\d./月:-])\d(?=(?:[01]\d|2[0-3]):[0-5]\d)", " ", s)  # 「G14:50」读成「614:50」的
    return re.sub(r"(?<=[\d:])[Oo](?=[\d:]|\b)|(?<=:)[Oo]", "0", s)


def _hm(h: str, m: str) -> int:
    return int(h) * 60 + int(m)


def _whole(rows: list) -> list:
    """一格拆成两半的「22:00」「- 0:00」接起来；「大合影 21:10」右边那一格又是 21:10 的，名字格里不留时间。"""
    out = [list(r) for r in rows]
    line = lambda a, b: abs(a[0][1] + a[0][3] - b[0][1] - b[0][3]) < a[0][3] - a[0][1]
    for r in out:
        if re.fullmatch(r"\s*\d{1,2}[:：]\d\d\s*", r[1]) and (q := next((q for q in out if re.fullmatch(r"\s*[-~–—]\s*\d{1,2}[:：]\d\d\s*", q[1]) and line(r, q) and -8 <= q[0][0] - r[0][2] < r[0][3] - r[0][1]), None)):
            r[0], r[1], q[1] = [r[0][0], r[0][1], q[0][2], r[0][3]], f"{r[1].strip()} {q[1].strip()}", ""
        elif (m := re.fullmatch(r"(\s*[^\W\d][^\d]*?)\s+(\d{1,2}[:：]\d\d)\s*", r[1])) and not _ROUND.fullmatch(m[1]) and any(q[1].strip() == m[2] and line(r, q) and q[0][0] >= r[0][2] for q in out) and any(re.fullmatch(r"\s*\d{1,2}[:：]\d\d\s*", q[1]) and q[1].strip() != m[2] and line(r, q) and q[0][0] >= r[0][2] for q in out):
            r[1] = m[1]
    return [r for r in out if r[1]]


def _pieces(rows: list) -> list[dict]:
    """一个框里可能连着几段（「17:40平特A17:40-19:20」），按字数比例拆开，各有各的位置。"""
    out = []
    for (x0, y0, x1, y1), raw, conf in _whole(rows):
        s, last = _clean(raw), 0
        wide = [2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s] or [1]
        px = lambda i: x0 + (x1 - x0) * sum(wide[:i]) / sum(wide)
        s = _FULL.sub(lambda m: " " * len(m[0]), s)  # 「2026.12.31」不是 12:31
        base = {"y": (y0 + y1) / 2, "h": y1 - y0, "c": conf, "mid": (x0 + x1) / 2}

        def text(a: int, b: int) -> None:
            t = s[a:b].strip(" -~|/·:,、")
            if t:
                out.append({**base, "x": px(a), "r": px(b), "text": t})
        hits = list(_RANGE.finditer(s))
        for m in hits or _ONE.finditer(s):
            text(last, m.start())
            a, b = _hm(m[1], m[2]), _hm(m[3], m[4]) if hits else None
            if b and a < 600 and 5 <= b - a - 600 <= 60:
                a += 600  # 「15:30-15:50」漏了最前面的 1
            out.append({**base, "x": px(m.start()), "r": px(m.end()), "a": a, "b": b})
            last = m.end()
        text(last, len(s))
    return out


def _stack(ps: list[dict]) -> list[dict]:
    """「12:00」底下紧跟着「12:20」：一格里上下两行写的一段时间，合成一段。一行一个几点开始的那种，行距是匀的，不合。"""
    cols: list[list[dict]] = []
    for p in sorted((p for p in ps if "a" in p and p["b"] is None), key=lambda p: p["y"]):
        c = next((c for c in cols if abs(p["x"] - c[-1]["x"]) < 0.8 * p["h"] and abs(p["r"] - c[-1]["r"]) < 0.8 * p["h"]), None)
        c.append(p) if c else cols.append([p])
    gone, out = set(), {}
    for c in cols:
        i, two = 0, []
        while i + 1 < len(c):
            p, q = c[i:i + 2]
            gap, then = q["y"] - p["y"], c[i + 2]["y"] - q["y"] if i + 2 < len(c) else 1e9
            if 0.6 * p["h"] < gap < 1.6 * p["h"] and then > 1.2 * gap and 5 <= (q["a"] - p["a"]) % 1440 <= 240:
                two.append((p, q))
                i += 1
            i += 1
        if len(two) > 2 and 2 * len(two) >= 0.7 * len(c):
            for p, q in two:
                gone |= {id(p), id(q)}
                out[id(p)] = {**p, "x": min(p["x"], q["x"]), "r": max(p["r"], q["r"]), "y": (p["y"] + q["y"]) / 2, "c": min(p["c"], q["c"]), "b": q["a"]}
    return [out.get(id(p), p) for p in ps if id(p) in out or id(p) not in gone]


def _abreast(ps: list[dict]) -> list[dict]:
    """开始时间一列、结束时间一列：同一行挨着的两个时间合成一段。"""
    gone, out = set(), {}
    for l in _lines(ps):
        for p, q in zip(l, l[1:]):
            if id(p) not in out and "a" in p and "a" in q and p["b"] is None and q["b"] is None and 45 <= (q["a"] - p["a"]) % 1440 <= 240:
                out[id(q)] = {**p, "r": q["r"], "b": q["a"]}
                gone.add(id(p))
    return [out.get(id(p), p) for p in ps if id(p) not in gone]


def _in_turn(days: set) -> list:
    """从头一天排起，12 月 31 日在 1 月 1 日前面。"""
    return sorted(days, key=lambda d: (d[0] < 7 and any(m > 6 + d[0] for m, _ in days), d))


def _lines(ps: list[dict]) -> list[list[dict]]:
    """同一行的凑在一起。"""
    out: list[list[dict]] = []
    for p in sorted(ps, key=lambda p: p["y"]):
        if out and abs(p["y"] - sum(q["y"] for q in out[-1]) / len(out[-1])) < 0.55 * min(p["h"], max(q["h"] for q in out[-1])):
            out[-1].append(p)
        else:
            out.append([p])
    return [sorted(l, key=lambda p: p["x"]) for l in out]


def _name(p: dict) -> bool:
    """像个名字：有字母或汉字，不是表头，也不是「平特 A」。"""
    t = p["text"]
    if re.fullmatch(r"\s*[?？][\s?？]*[?？]\s*", t):
        return True
    return bool(re.search(r"[^\W\d_]", t)) and not re.fullmatch(r"\W*\w\W*", t) and not _HEAD.search(t.strip()) and not _ZONE.fullmatch(t.strip()) and not _FLOOR.fullmatch(t) and not (_PERK.search(t) and not _REST.search(t) or re.fullmatch(r"(?:平特|终特|前特|特典)\s*\W*\w{0,3}", t))


def _columns(spans: list[dict], width: int) -> list[list[dict]]:
    """左边对齐的算一栏；字居中排的，看整行的中间对不对齐。"""
    cols: list[list[dict]] = []
    off = lambda p, c, k: abs(p[k] - sorted(q[k] for q in c)[len(c) // 2]) / width
    for p in sorted(spans, key=lambda p: p["x"]):
        c = next((c for c in cols if off(p, c, "x") < 0.035), None) or next((c for c in cols if off(p, c, "x") < 0.12 and off(p, c, "mid") < 0.02 and all(q["n"] != p["n"] for q in c)), None)
        c.append(p) if c else cols.append([p])
    return cols


def _late(v: int, start: int) -> int:
    """过了零点接着算。"""
    return v + 1440 if v < start - 360 else v


def _cut(key: str, book: dict[str, str], k: int) -> list[str] | None:
    """一串字正好是 k 个团名连着写的 → 这几个团名。"""
    if k == 1:
        return [book[key]] if key in book else None
    return next(([book[key[:i]], *rest] for i in range(2, len(key) - 1) if key[:i] in book and (rest := _cut(key[i:], book, k - 1))), None)


def unglue(rows: list, names: list[str]) -> list:
    """并排两格的团名挨得太近，识字连成了一条「甲团Alpha·乙团」：底下（或者上面）正好有这么多个钟点的，按团名拆开，各归各的钟点。"""
    book, out = {}, []
    clocks = [r for r in rows if re.fullmatch(r"\W*\d{1,2}[:.]\d\d\W+\d{1,2}[:.]\d\d\W*", r[1])]
    for r in rows:
        (a, top, b, low), key = r[0], norm_name(r[1])
        mine = sorted((c for c in clocks if a <= (c[0][0] + c[0][2]) / 2 <= b and abs(c[0][1] - top) < 2 * (low - top)), key=lambda c: c[0][0])
        if len(mine) > 1 and len(key) > 5 and not re.search(r"\d[:.]\d\d", r[1]):
            book = book or {norm_name(n): n for n in reversed(names) if len(norm_name(n)) > 1}
            for some in ([c for c in mine if c[0][1] > top], [c for c in mine if c[0][1] < top]):
                if len(some) > 1 and key not in book and (cut := _cut(key, book, len(some))):
                    out += [[[c[0][0], top, c[0][2], low], n, *r[2:]] for c, n in zip(some, cut)]
                    break
            else:
                out.append(r)
        else:
            out.append(r)
    return out


def read_tables(rows: list, size: tuple[int, int]) -> list[dict]:
    """图上的字 → 几张时间表。同一张图一轮里要看好几回，读过的记着；每次给出去的都是新的一份，随便改。"""
    return pickle.loads(_once(json.dumps([rows, size])))


@lru_cache(maxsize=4096)
def _once(said: str) -> bytes:
    return pickle.dumps(_read_tables(*json.loads(said)))


def _read_tables(rows: list, size: tuple[int, int]) -> list[dict]:
    """图上的字 → 几张时间表。几个舞台并排、一行对不齐一行的，一栏一栏地切开来读，读出来的名字更多就听切开的。"""
    full = lambda some: sum(bool(i[2]) and i[1] is not None for t in some for i in t["items"])
    best, width = _lettered(_tables(rows, size)), size[0]
    ps = [p for p in _stack(_pieces(rows)) if p.get("b") is not None and 5 <= (p["b"] - p["a"]) % 1440 <= 60]
    cols = []
    for c in _columns([{**p, "n": n} for n, p in enumerate(ps)], width):
        c.sort(key=lambda p: p["y"])
        if len(c) > 3 and sum(p["a"] < q["a"] for p, q in zip(c, c[1:])) >= 0.8 * (len(c) - 1):
            cols.append((sorted(p["x"] for p in c)[len(c) // 2], sorted(p["r"] for p in c)[len(c) // 2]))
    cols.sort()
    if len(cols) < 2:
        return best
    days = {d for t in best for d in t["dates"]}
    for edge in ([0, *(c[0] - width * .01 for c in cols[1:]), 1e9], [0, *(c[1] + width * .01 for c in cols[:-1]), 1e9]):  # 名字写在时间右边的，写在左边的
        got = []
        for a, b in zip(edge, edge[1:]):
            part = [r for r in rows if a <= (r[0][0] + r[0][2]) / 2 < b]
            for t in _tables(part, size):
                got.append({**t, "dates": t["dates"] if len(days) > 1 and t["dates"] else sorted(days)})
        if full(got) > full(best):
            best = _lettered(_follow(got))
    return best


def _lettered(out: list[dict]) -> list[dict]:
    """「平特O」读成「平特0」；A 到 O 排着，只有 I 没读出来的，光秃秃的那个「平特」就是 I。"""
    items = [i for t in out if not t.get("grid") for i in t["items"]]
    seen = [m.groups() for i in items if (m := re.fullmatch(r"([平终終前]特|场外|场内|)([A-Z])", i[4]))]
    head = max({h for h, _ in seen}, key=[h for h, _ in seen].count, default="")
    has = {c for h, c in seen if h == head}
    if len(has) > 4:
        bare = head and {"H", "J"} <= has and "I" not in has and sum(i[4] == head for i in items) <= max(seen.count((head, c)) for c in has)
        for i in items:
            i[4] = f"{head}O" if i[4] == f"{head}0" else f"{head}I" if bare and i[4] == head else i[4]
    return out


def _follow(out: list[dict]) -> list[dict]:
    """一张表排成两栏，右边接着左边。"""
    for a, b in zip(out[:], out[1:]):
        if a["dates"] == b["dates"] and b["items"][0][0] >= a["items"][-1][0] and out[0] is a:
            a["items"] += b["items"]
            out.remove(b)
    return out


def _tables(rows: list, size: tuple[int, int]) -> list[dict]:
    """一整张一起读：[{"dates": [(12, 26)], "items": [[开始, 结束, 名字, 特典, 在哪]]}]。
    照片底下写时间的那种，名字可能在上面也可能在下面，先都带着（"grid"），由 fit 对着阵容挑。"""
    width = size[0]
    ps = _stack(_pieces(rows))
    for q in ps:
        if re.fullmatch(r"\s*(?:场[外内])?[口0]区\s*", q.get("text", "")):
            q["text"] = _seen(q["text"])
    lines = _lines(ps)
    for n, l in enumerate(lines):
        for p in l:
            p["n"] = n
    dates = [(p, (int(m[1]), int(m[2]))) for p in ({**q, "text": _clean(r[1]), "x": r[0][0], "r": r[0][2]} for r in rows for q in [{"y": (r[0][1] + r[0][3]) / 2}]) for m in _DATE.finditer(re.sub(r"(?i)\bvo[l1i|]\W{0,2}\d+(?:\.\d+)?", " ", p["text"]))]  # 「Vol.02」读成「Vo1.02」的，不是 1 月 2 日
    spans = [p for p in ps if p.get("b") is not None]
    if len(spans) < 3:
        spans = _joined(lines, width)
    elif len(spans) > 3 and all(60 <= (p["b"] - p["a"]) % 1440 <= 240 for p in spans):
        spans = _starts(spans, lines, width) or spans
    whole = sorted({d for _, d in dates})
    if ys := [p["y"] for p in spans if p["b"] is None or (p["b"] - p["a"]) % 1440 >= 5]:  # 抬头写着「1月2日」，最底下又写「01.01-01.02 某某会展中心」：听抬头的
        head = {d for q, d in dates if q["y"] < min(ys)}
        whole = [*head] if len(head) == 1 and not any(min(ys) <= q["y"] <= max(ys) and d not in head for q, d in dates) else whole
    acts = []
    for p in spans:
        l = lines[p["n"]]
        before = [q for q in l if q["r"] <= p["x"] + 4 and q is not p]
        near = before[-1] if before else None
        p["perk"] = bool(near and "text" in near and _PERK.search(near["text"]) and not _REST.fullmatch(near["text"])) and not (_ROUND.fullmatch(near["text"]) and near["text"].strip() not in ("终特", "終特") and not any("a" in q for q in l if q is not p) and any(q is not p and abs(q["x"] - p["x"]) < 0.035 * width and q["y"] < p["y"] for q in spans))
        long = p["b"] is not None and (p["b"] - p["a"]) % 1440
        p["long"] = long
    plain = [p for p in spans if not p["perk"]]
    cells = _cells(plain, _columns(plain, width))
    if cells:
        acts.append(cells)
    for c in _columns([p for p in plain if all(p is not q for q in cells)], width):
        c.sort(key=lambda p: p["y"])
        top = [p for p in ps if "text" in p and p["y"] < c[0]["y"] and c[0]["y"] - p["y"] < 6 * c[0]["h"] and p["x"] < c[0]["r"] and p["r"] > c[0]["x"]]
        head = max(top, key=lambda p: p["y"], default=None)
        mid = sorted(p["long"] for p in c if p["long"] is not None) or [20]
        if head and re.search(r"特典|物贩|物販|平特", head["text"]) and not re.search("出演|演出", head["text"]) or mid[len(mid) // 2] > 75 or len(c) < 3 and len(spans) > 4:
            for p in c:
                p["perk"] = True
        else:
            acts.append(c)
    out, names = [], []
    acts.sort(key=lambda c: c[0]["x"])
    for c in acts:
        names.append(got := {"左": [], "右": []})
        for p in c:
            l = [q for q in lines[p["n"]] if q is not p]
            slack = 0.6 * p["h"]  # 框常常画大一圈
            stop_l = max((q["r"] for q in l if "a" in q and q["r"] <= p["x"] + slack), default=-1)
            stop_r = min((q["x"] for q in l if "a" in q and q["x"] >= p["r"] - slack), default=1e9)
            for k, ok in (("左", lambda q: stop_l - slack <= q["x"] and q["r"] <= p["x"] + slack), ("右", lambda q: q["x"] >= p["r"] - slack and q["r"] <= stop_r + slack)):
                near = [q for q in l if "text" in q and ok(q) and _name(q)]
                near = near[::-1] if k == "左" else near
                got[k].append(_glue(near, k))
    count = lambda got, k: sum(bool(x) for x in got[k])
    side = max("左右", key=lambda k: (sum(count(g, k) for g in names), k == "右"))  # 名字在时间的哪一边：几栏一起看，最边上那一栏才看得出来
    for c, got in zip(acts, names):
        items = []
        for p, name in zip(c, got[side]):
            perk, where, also = None, [], []
            for k, q in enumerate(lines[p["n"]]):  # 往右看到下一组为止
                if q["x"] <= p["x"]:
                    continue
                if "a" in q and perk:
                    break
                if "a" in q:
                    if not q.get("perk"):
                        break
                    perk = q
                    continue
                if perk:  # 地点写在特典时间的右边：「12:45-14:15 平特 场外A」
                    if len(q["text"]) <= 12 and (re.search(r"[平终終前]特|特典", q["text"]) or _ZONE.fullmatch(q["text"].strip()) or not where and (_AREA.fullmatch(q["text"].strip()) or re.fullmatch(r"[上下左右]\d", q["text"].strip()))):
                        where.append(q["text"])
                    also = _again(lines[p["n"]][k:])
                    break
                if _SIDE.fullmatch(q["text"].strip()) and name:
                    where.append(re.sub("[后後終]特", "终特", q["text"].strip()))
                elif name and q["text"] not in name and (m := _KIND.fullmatch(q["text"])):
                    where.append({"平": "平特", "前": "前特"}.get(m[1], "终特"))
                elif where and _FLOOR.fullmatch(q["text"]):
                    where[-1] = f"{where[-1]} {q['text'].strip()}"
                elif (_PERK.search(q["text"]) or _ZONE.fullmatch(q["text"].strip())) and not _name(q):
                    where.append(re.sub(r"(?<=[特典]) [12]$", "", q["text"]))  # 「终特 19:20」断开了，多出来一个 1
                elif where and _spot(q, lines[p["n"]][k + 1:], ps):  # 「平特 谷多星A 11:45-13:45」：哪一桌写在平特和时间中间
                    where.append(q["text"].strip())
                elif _name(q) and q["text"] not in name:
                    break
            if not name and len(where) == 1 and _FAIR.fullmatch(where[0]) and (p["b"] is None or (p["b"] - p["a"]) % 1440 >= 45) and not any("a" in q and q["x"] > p["x"] for q in lines[p["n"]]):
                name = where.pop(0)  # 整行就是「17:00-18:00 特典会」
            if not name and side == "左" and not where and not perk:
                name = next((q["text"] for q in lines[p["n"]] if q["r"] <= p["x"] + 4 and "text" in q and _ROUND.fullmatch(q["text"])), "")  # 「特典会 17:00-21:00」
            items.append([p["a"], p["b"], name, [perk["a"], perk["b"], *also] if perk else None, " ".join(where)])  # 名字没认出来的先留着，对阵容时再补
        items = _in_order(_mend(items))
        _share(items, spans, ps)
        _desks(items)
        items += _encore(items, c[-1], lines, side, width)
        items = _bonus_row(items, c, lines, width)
        if sum(bool(i[2]) and not _FAIR.fullmatch(i[2]) for i in items) >= max(3, 0.5 * len(items)):
            over = lambda q: q["y"] < c[0]["y"] and q["x"] < c[0]["r"] + width * .12 and q["r"] > c[0]["x"] - width * .06
            days = _in_turn({d for _, d in dates})
            near = [d for q, d in dates if over(q)]
            if len({*near}) != 1:  # 日期没读出来，或者写的是「12.31/01.01」：看是第几天
                near = [days[n - 1] for q in ps if "text" in q and over(q) and (m := _NTH.search(q["text"])) and 0 < (n := int(m[1])) <= len(days)] or near
            out.append({"dates": sorted(set(near)) if len(acts) > 1 and len(set(near)) == 1 else whole, "items": items})
    out = _follow(out) + _grid(ps, whole)
    if dim := sorted({p["text"] for p in ps if "text" in p and p["c"] < CLEAR}):
        out = [{**t, "dim": dim} for t in out]
    return out


def _spot(q: dict, rest: list[dict], ps: list[dict]) -> bool:
    """这一格是特典在哪一桌：右边紧跟着特典时间，上下好几行都是同一个地方（只差最后一个字母）。"""
    if not (rest and rest[0].get("perk") and rest[0].get("b") is not None and 1 < len(s := q["text"].strip()) <= 8 and (m := _DESK.match(s))):
        return False
    return sum("text" in z and abs(z["x"] - q["x"]) < 2 * q["h"] and z["text"].strip().startswith(m[1]) for z in ps) > 2


def _desks(items: list) -> None:
    """一列「谷多星A、谷多星日、谷多星C、谷多星·」：最后的字母有几行没读准（B 像「日」、D 像「0」）。同一桌同一时间只有一组，照这个补回来，补不出的只留地方。"""
    rows = [(i, i[4][:2], i[4][3:]) for i in items if i[3] and i[3][1] is not None and re.match("[平终前]特 ", i[4])]
    for stem in sorted({m[1] for _, _, s in rows if (m := re.fullmatch(r"([^\W\d_a-zA-Z]{2,})[A-Z]", s))}):
        mine = [(i, k, s[len(stem):].strip()) for i, k, s in rows if s.startswith(stem) and len(s) < len(stem) + 3]
        sure = {id(i): z for i, _, z in mine if re.fullmatch("[A-Z]", z) and z not in "OQ"}
        if len({*sure.values()}) < 2 or len(sure) < 3 or len(sure) == len(mine):
            continue
        letters, learned = [chr(c) for c in range(65, ord(max(sure.values())) + 1)], {}
        for turn in range(3):
            for i, _, z in mine:
                if id(i) in sure:
                    continue
                busy = {sure[id(j)] for j, _, _ in mine if id(j) in sure and j[3][0] < i[3][1] and i[3][0] < j[3][1]}
                free = [c for c in letters if c not in busy]
                c = _LIKE_LETTER.get(z) or learned.get(z) or (free[0] if turn and len(free) == 1 else "")
                if c in free:
                    sure[id(i)] = learned[z] = c
        for i, k, _ in mine:
            i[4] = f"{k} {stem}{sure.get(id(i), '')}"


def _again(line: list[dict]) -> list:
    """「前特 2楼 21:15–23:15 & 平特 5楼 1:00–2:00」：& 后面还有一场特典。[几点开始, 几点结束, 平特还是终特、在哪]"""
    i = next((i for i, q in enumerate(line[:2]) if re.fullmatch(r"\W*[&+/]\W*", q.get("text", ""))), None)
    kind, last = [] if i is None else [q["text"].strip() for q in line[i + 1:-1]], line[-1]
    return [last["a"], last["b"], " ".join(kind)[:12]] if kind and len(kind) < 3 and last.get("b") is not None and 30 <= (last["b"] - last["a"]) % 1440 <= 240 and re.match("[平终終前后後]特", kind[0]) else []


def _encore(items: list, end: dict, lines: list, side: str, width: int) -> list:
    """一栏最底下「23:50 返场安可」，只写了几点开始。"""
    for p in (p for l in lines for p in l if "a" in p and p["b"] is None and min(abs(p["x"] - end["x"]), abs(p["x"] + p["r"] - end["x"] - end["r"]) / 2) < width * 0.035 and 0 < p["y"] - end["y"] < 3 * end["h"]):
        near = [q for q in lines[p["n"]] if "text" in q and (q["x"] > p["x"]) == (side == "右") and _name(q)]
        name = _glue(near[::-1] if side == "左" else near, side)
        if items and items[-1][1] and _LAST.search(name) and 0 <= (a := _late(p["a"], items[0][0])) - items[-1][1] <= 30:
            return [[a, None, name, None, ""]]
    return []


def _bonus_row(items: list, c: list[dict], lines: list, width: int) -> list:
    """地偶唱完办特典、台上接着 DJ：中间一行「18:00 特典会」只写了几点开始，还写在「17:20-17:50 换气时间」的上面。"""
    got = [(p["a"], t[0]["text"].strip()) for l in lines for p in l if "a" in p and p["b"] is None and c[0]["y"] < p["y"] < c[-1]["y"] and sum(min(abs(p["x"] - q["x"]), abs(p["r"] - q["r"])) < width * 0.02 for q in c) > 1
           and len(t := [q for q in l if "text" in q]) == 1 and len(l) == 2 and (_ROUND.fullmatch(t[0]["text"]) or _PHOTO.fullmatch(t[0]["text"].strip()))]
    if len(got) != 1 or not items or not items[0][0] < got[0][0] < items[-1][0] or any(i[0] == got[0][0] or not _PHOTO.fullmatch(got[0][1]) and _ROUND.fullmatch(i[2] or "-") for i in items):
        return items
    return sorted([*items, [got[0][0], None, got[0][1], None, ""]], key=lambda i: i[0])


def _share(items: list, spans: list[dict], ps: list[dict]) -> None:
    """最后几组共用一格「终演后场内物贩 20:00-22:30」，占着好几行：每一组都是这个时间。"""
    late = lambda p: (p["a"] + 1440 if p["a"] < 360 else p["a"])
    end = next((i[1] for i in reversed(items) if i[2] or i[1] is None or (i[1] - i[0]) % 1440 <= 60), None)  # 「演后终特 18:50-20:50」写在演出时间那一栏底下的，不是最后一组
    if len(items) < 4 or end is None or sum(bool(i[3]) for i in items) < 3:
        return
    for p in spans:
        if p.get("b") is None or not 60 <= (p["b"] - p["a"]) % 1440 <= 240 or late(p) < end - 10:
            continue
        over = [q["text"] for q in ps if "text" in q and -1 < p["y"] - q["y"] < 5 * p["h"] and q["x"] < p["r"] + p["h"] and q["r"] > p["x"] - p["h"]]
        if not re.search(r"[终終]演|[终終]特|演[后後]", "".join(over)):
            continue
        n = len(items)
        while n and (not items[n - 1][3] or items[n - 1][3][0] == p["a"]):
            n -= 1
        for i in [*(i for i in items[:n] if not i[3] and _ZONE.fullmatch(i[4].strip())), *items[n:]]:  # 前面的组没有平特、终特那一栏却写着「F区」：也是散场后
            i[3], i[4] = [p["a"], p["b"]], i[4] or "终特"
        return


def _seen(s: str) -> str:
    """「场外D区」读成「场外口区」「场冰A区」的。"""
    return re.sub(r"^场(?=[A-Za-z]\d?区)", "", re.sub(r"(?:(?<=[外内])|^)[口0](?=区$)", "D", re.sub(r"^场冰", "场外", s.strip())))


_AREA = re.compile(r"(?:(?:场[内外]|[内外][场部]|走廊|[平终終前]特)\s*)*[A-Za-z]\d?\s*(?:区域?|桌|台)?|(?:场[内外]|走廊)\S{0,4}")


def many(text: list[str]) -> bool:
    """写了三段以上一个钟头左右的时间：可能是特典时间表。"""
    return _many(tuple(text))


@lru_cache(maxsize=4096)
def _many(text: tuple[str, ...]) -> bool:
    alone = [_hm(m[1], m[2]) if (m := _ONE.fullmatch(_clean(s).strip())) else None for s in text]
    spans = [(_hm(m[1], m[2]), _hm(m[3], m[4])) for s in text for m in _RANGE.finditer(_clean(s))]
    if sum(5 <= x[1] - x[0] <= 60 and 0 <= y[0] - x[1] <= 15 for x, y in zip(spans, spans[1:])) >= (2 if any(_SPECK.fullmatch(unicodedata.normalize("NFKC", x).translate(_DASH)) for x in text) else 4):  # 一段接着一段，是各组几点上台
        return True
    return sum(45 <= (_hm(m[3], m[4]) - _hm(m[1], m[2])) % 1440 <= 240 for s in text for m in _RANGE.finditer(_clean(s))) >= 3 \
        or sum(None not in (a, b) and 5 <= b - a <= 240 for a, b in zip(alone, alone[1:])) >= 6  # 上下两行写的


def read_perks(rows: list, size: tuple[int, int]) -> list[dict]:
    """整张图只写特典时间的（名字底下「14:00–15:30 A区」）：每一段时间在哪办，四边各写着什么。"""
    ps = _stack(_pieces(rows))
    if sum(p.get("b") is not None for p in ps) < 3:
        ps = _abreast(ps)
    spans = [p for p in ps if p.get("b") is not None]
    long = sorted((p for p in spans if 45 <= (p["b"] - p["a"]) % 1440 <= 240), key=lambda p: p["a"])
    if len(long) < 3 or 3 * (len(spans) - len(long)) > len(long) or sum(y["a"] < x["b"] - 5 for x, y in zip(long, long[1:])) < 0.6 * (len(long) - 1):  # 一段接一段、不重叠的是演出
        return []
    out, mid = [], lambda q: (q["x"] + q["r"]) / 2
    for p in sorted(long, key=lambda p: (p["y"], p["x"])):
        wide = lambda q: 0.6 * max(p["r"] - p["x"], q["r"] - q["x"])
        col, line = [q for q in ps if q is not p and abs(mid(q) - mid(p)) < wide(q) and abs(q["y"] - p["y"]) >= 0.6 * p["h"]], [q for q in ps if q is not p and abs(q["y"] - p["y"]) < 0.6 * p["h"]]
        top, low = max((q["y"] for q in col if "a" in q and q["y"] < p["y"]), default=p["y"] - 9 * p["h"]), min((q["y"] for q in col if "a" in q and q["y"] > p["y"]), default=p["y"] + 9 * p["h"])
        west, east = max((q["r"] for q in line if "a" in q and q["x"] < p["x"]), default=-1), min((q["x"] for q in line if "a" in q and q["x"] > p["x"]), default=1e9)
        near = lambda some, far: [q["text"] for q in sorted((q for q in some if "text" in q and _name(q)), key=far)][:3]
        spot = min((q for q in line if "text" in q and p["x"] < q["x"] < east and q["x"] - p["r"] < 4 * p["h"] and _AREA.fullmatch(q["text"])), key=lambda q: q["x"], default=None) \
            or max((q for q in line if "text" in q and west <= q["x"] < p["x"] and _ZONE.fullmatch(_seen(q["text"]))), key=lambda q: q["x"], default=None)
        b = p["b"] if p["b"] > p["a"] else p["b"] + 1440
        out.append({"a": p["a"], "b": b, "p": _seen(spot["text"]) if spot else "",
                    "up": near((q for q in col if top < q["y"] < p["y"]), lambda q: p["y"] - q["y"]), "down": near((q for q in col if p["y"] < q["y"] < low), lambda q: q["y"] - p["y"]),
                    "left": near((q for q in line if west <= q["x"] < p["x"]), lambda q: -q["x"]), "right": near((q for q in line if p["x"] < q["x"] < east), lambda q: q["x"])})
    for x in out:  # 「场外E区」有一处只读出「E区」的
        x["p"] = next((y["p"] for y in out if x["p"] and y["p"] != x["p"] and re.fullmatch("场[外内]" + re.escape(x["p"]), y["p"])), x["p"])
    return out


def _cells(spans: list[dict], cols: list) -> list[dict]:
    """一行好几组、从左往右接着演的（一格一组），按读的顺序排成一栏；几个舞台并排的不是这样，时间会撞上。"""
    lines: dict[int, list] = {}
    for p in spans:
        if p["b"] is not None:
            lines.setdefault(p["n"], []).append(p)
    out = [p for n in sorted(lines) if len(lines[n]) > 1 for p in sorted(lines[n], key=lambda p: p["x"])]
    if len(cols) < 2 or len(out) < 4 or not any(len(l) > 1 for l in lines.values()):
        return []
    first = out[0]["a"]
    good = sum(_late(x["b"], first) <= _late(y["a"], first) + 2 for x, y in zip(out, out[1:]))
    if good < 0.85 * (len(out) - 1):
        return []
    for n in sorted(lines):  # 最后一行可能只剩一格
        p = lines[n][0]
        if len(lines[n]) == 1 and n > out[-1]["n"] and _late(p["a"], first) + 2 >= _late(out[-1]["b"], first) and any(abs(p["x"] - q["x"]) < 2 * p["h"] for q in out):
            out.append(p)
    return out


def _mend(items: list) -> list:
    """「16:20-16:40」读成「14:20-14:40」的，按前后两组把小时改回来。"""
    for i in range(1, len(items) - 1):
        (_, z), (a, b), (n, _) = items[i - 1][:2], items[i][:2], items[i + 1][:2]
        if None in (z, b) or z <= a < b <= n:
            continue
        hours = [k * 60 for k in range(-12, 13) if z <= a + k * 60 < b + k * 60 <= n]
        if len(hours) == 1:
            items[i][:2] = [a + hours[0], b + hours[0]]
        elif 5 <= n - z <= 30:
            items[i][:2] = [z, n]
    return items


def _staggered(acts: list[dict], ps: list[dict]) -> bool:
    """三四组的小海报，照片左右错开摆，没有两张并排：每一段时间的正上方都贴着自己的名字，一段接着一段。"""
    middle = lambda q: (q["x"] + q["r"]) / 2
    order = sorted(acts, key=lambda p: p["a"])
    if any(not 0 <= q["a"] - p["b"] <= 15 for p, q in zip(order, order[1:])) or max(map(middle, acts)) - min(map(middle, acts)) < 2 * acts[0]["h"]:
        return False
    return all(any("text" in q and _name(q) and 0 < p["y"] - q["y"] < 2 * p["h"] and abs(middle(q) - middle(p)) < p["h"] for q in ps) for p in acts)


def _tower_of(acts: list[dict], ps: list[dict]) -> bool:
    """一栏到底的长图：一张照片占一大格，上面写名字，正下方写时间，一段接着一段，旁边什么字也没有。"""
    middle, order = lambda q: (q["x"] + q["r"]) / 2, sorted(acts, key=lambda p: p["y"])
    if len(acts) < 4 or any(not 0 <= q["a"] - p["b"] <= 15 or q["y"] - p["y"] < 5 * p["h"] or abs(middle(q) - middle(p)) > p["h"] for p, q in zip(order, order[1:])):
        return False
    names = [q for q in ps if "text" in q and _name(q)]
    return all(any(abs(middle(q) - middle(p)) < p["h"] and top < q["y"] < p["y"] for q in names) for top, p in zip([-1e9, *(p["y"] for p in order)], order)) \
        and not any(abs(q["y"] - p["y"]) < 0.6 * p["h"] for p in acts for q in names)


_STAGE = re.compile(r"[外内內][场場]|舞[台臺]|[会會][场場]|(?:main|sub|second|outdoor|\b[ab12]) ?stage|stage ?[ab12]\b|\d\s*(?:号|號)?[厅廳馆館]", re.I)  # 一张图上几个舞台，各自的小标题


def _grid(ps: list[dict], dates: list) -> list[dict]:
    """一格一组：照片、名字、时间竖着摞。"""
    door = lambda p: any("text" in q and q["n"] == p["n"] and -4 <= p["x"] - q["r"] < 1.5 * p["h"] and re.fullmatch(r"\W*(?:入场|入場|检票|签到|open|doors?)\W*", q["text"], re.I) for q in ps)
    spans = [p for p in ps if p.get("b") is not None and not door(p)]  # 「入场 12:15-12:30」不是一组，别把上面的场地名配给它
    for p in spans:
        p["cx"], p["for"] = (p["x"] + p["r"]) / 2, _late(p["b"], p["a"]) - p["a"]
    for l in _lines(spans):  # 「16:40-17:00」读成「14:40-17:00」的，看左右两格
        for x, p, y in zip(l, l[1:], l[2:]):
            if p["for"] > 75 and (p["a"] == x["b"] or p["b"] == y["a"]) and 5 <= y["a"] - x["b"] <= 45:
                p.update({"a": x["b"], "b": y["a"], "for": y["a"] - x["b"]})
    row = [p for l in _lines(spans) for p in l]
    for x, p in zip(row, row[1:]):  # 「16:00-16:20」读成「14:00-16:20」的，接着前一格；后一格也读错了的时候靠这个
        if p["a"] < x["a"] and 5 <= p["b"] - x["b"] <= 45 and (x["b"] - p["a"]) % 60 == 0:
            p.update({"a": x["b"], "for": p["b"] - x["b"]})
    acts, long = [p for p in spans if 5 <= p["for"] <= 75], [p for p in spans if p["for"] > 75]
    if len(acts) < 3:
        return []
    all_ = long if len(long) == 1 else []
    long = long if len(long) > 1 else []  # 整张图只写了一个特典时间：是大家的，不是上面那一格的
    levels = _lines(acts)
    if max(map(len, levels)) < 2 and not _staggered(acts, ps) and not _tower_of(acts, ps):
        return []
    ys = [sum(p["y"] for p in l) / len(l) for l in levels]
    step = sorted(b - a for a, b in zip(ys, ys[1:]))[(len(ys) - 1) // 2] if len(ys) > 1 else 12 * acts[0]["h"]
    texts = [{**q, "cx": (q["x"] + q["r"]) / 2} for o in ps if "text" in o for q in _apart(o, levels) if _name(q)]
    items, cuts = [], [0]
    for i, l in enumerate(levels):
        if i and len(items) - cuts[-1] > 2 and l[0]["a"] < _late(levels[i - 1][-1]["a"], l[0]["a"]) and any("text" in q and ys[i - 1] < q["y"] < ys[i] and _STAGE.search(q["text"]) for q in ps):
            cuts.append(len(items))  # 小标题「7F 外场」下面时间又从头来：另一个舞台
        up, down = ys[i - 1] if i else ys[i] - step, ys[i + 1] if i + 1 < len(ys) else ys[i] + step
        for k, p in enumerate(l):
            left = (l[k - 1]["cx"] + p["cx"]) / 2 if k else p["cx"] - (l[1]["cx"] - p["cx"]) / 2 if len(l) > 1 else -1e9
            right = (l[k + 1]["cx"] + p["cx"]) / 2 if k + 1 < len(l) else p["cx"] + (p["cx"] - l[k - 1]["cx"]) / 2 if k else 1e9
            mine = [q for q in texts if left < q["cx"] < right and abs(q["cx"] - p["cx"]) < max(p["r"] - p["x"], q["r"] - q["x"])]
            near = lambda a, b: [[round(q["y"] - p["y"]), q["text"]] for q in sorted(mine, key=lambda q: abs(q["y"] - p["y"])) if a < q["y"] < b]
            perk = next((q for q in long if abs(q["y"] - p["y"]) < p["h"] * 0.6 and 0 <= q["x"] - p["r"] < 2.5 * (p["r"] - p["x"]) and not any(p["r"] <= o["x"] < q["x"] for o in l)), None) \
                or min((q for q in long if abs(q["cx"] - p["cx"]) < (p["r"] - p["x"]) and (up < q["y"] < p["y"] if min(o["y"] for o in long) < ys[0] else p["y"] < q["y"] < down)), key=lambda q: abs(q["y"] - p["y"]), default=None)
            aside = [[0, q["text"]] for q in texts if len(l) == 1 and abs(q["y"] - p["y"]) < p["h"] * 0.8 and 0 <= p["x"] - q["r"] < 12 * p["h"]]  # 单独一格的，名字可能写在左边
            items.append([p["a"], p["b"], "", [perk["a"], perk["b"]] if perk and perk["a"] >= p["b"] else None, "", near(up + p["h"] * 0.6, p["y"]) + aside, near(p["y"], down - p["h"] * 0.6) + aside])
    if len(cuts) > 1:
        return [{"dates": dates, "items": part, "grid": True, **({"next": 1} if a else {})} for a, b in zip(cuts, [*cuts[1:], None]) if len(part := _in_order(_mend(items[a:b]))) >= 3]
    items = _in_order(_mend(items))
    for p in all_:  # 最底下一行「特典会 18:00-20:00」
        if items[2:] and items[-1][1] and p["a"] >= items[-1][1] - 10 and any("text" in q and abs(q["y"] - p["y"]) < 0.6 * p["h"] and q["r"] <= p["x"] + 4 and (_ROUND.fullmatch(q["text"]) or re.fullmatch(r"\W*meet\W*", q["text"], re.I)) for q in ps):
            items.append([p["a"], p["b"], "", None, "", [[0, "特典会"]], [[0, "特典会"]]])
    return [{"dates": dates, "items": items, "grid": True}] if len(items) >= 3 else []


def _apart(p: dict, levels: list) -> list[dict]:
    """左右两格的名字被读成了一段「甲团 乙团」：在两格中间的那个空格处断开。"""
    s = p["text"]
    wide = [2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s]
    near = [min((l for l in levels if (l[0]["y"] > p["y"]) == low), key=lambda l: abs(l[0]["y"] - p["y"]), default=[]) for low in (True, False)]  # 它底下那一排、上面那一排
    if any(len(l) == 1 and p["x"] < l[0]["cx"] < p["r"] for l in near):
        return [p]
    for l in near:
        for x, y in zip(l, l[1:]):
            if p["x"] < x["cx"] < y["cx"] < p["r"]:
                mid, px = (x["cx"] + y["cx"]) / 2, lambda i: p["x"] + (p["r"] - p["x"]) * sum(wide[:i]) / sum(wide)
                i = min((i for i, c in enumerate(s) if c == " "), key=lambda i: abs(px(i) - mid), default=None)
                if i and abs(px(i) - mid) < 0.25 * (y["cx"] - x["cx"]):
                    return [{**p, "r": px(i), "text": s[:i].strip()}, *_apart({**p, "x": px(i + 1), "text": s[i + 1:].strip()}, levels)]
    return [p]


def _joined(lines: list, width: int) -> list[dict]:
    """开始和结束分成两列，或者只写了几点开始。"""
    ones = [p for l in lines for p in l if "a" in p and p["b"] is None]
    cols = [c for c in _columns(ones, width) if len(c) >= 4 and sum(x["a"] <= y["a"] for x, y in zip(sorted(c, key=lambda p: p["y"]), sorted(c, key=lambda p: p["y"])[1:])) >= len(c) - 2]
    if not cols:
        return []
    ends = {p["n"]: p for p in (cols[1] if len(cols) > 1 else [])}
    first = sorted(cols[0], key=lambda p: p["y"])
    for p, q in zip(first, [*first[1:], None]):
        e = ends.get(p["n"])
        if e and 0 < _late(e["a"], p["a"]) - p["a"] <= 180:
            p["b"], p["r"] = e["a"], p["r"]
            lines[p["n"]].remove(e)
        elif not cols[1:]:
            p["b"] = q["a"] if q else None
    return first


def _starts(spans: list[dict], lines: list, width: int) -> list[dict]:
    """「16:15 甲团 平特 17:30-19:30」：上台只写了几点开始，写成一段的全是特典时间。最左边那一栏才是上台。"""
    left = min(p["x"] for p in spans)
    first = _joined([[p for p in l if "a" in p and p["b"] is None and p["r"] < left] for l in lines], width)
    if len(first) < max(4, 0.7 * len(spans)) or sum(any(q["n"] == p["n"] for q in first) for p in spans) < 0.7 * len(spans):
        return []
    for l in lines:  # 「0:05」「- 2:05」断成两截的
        for p, q in zip(l[:], l[1:]):
            if "a" in p and "a" in q and p["b"] is None and q["b"] is None and p["x"] > left - 0.035 * width and 60 <= (q["a"] - p["a"]) % 1440 <= 240:
                p.update(b=q["a"], r=q["r"])
                l.remove(q)
                spans = [*spans, p]
    return [*first, *spans]


def _glue(near: list[dict], side: str) -> str:
    """名字被拆成几截的接起来，离得远的不要。"""
    if not near:
        return ""
    keep = [near[0]]
    for q in near[1:]:
        gap = keep[-1]["x"] - q["r"] if side == "左" else q["x"] - keep[-1]["r"]
        if gap > keep[-1]["h"] * 0.9 or re.match(r"@\S", q["text"]):  # 紧挨着的「@某某_Official」是图片的水印
            break
        keep.append(q)
    keep = keep[::-1] if side == "左" else keep
    return re.sub(r"\s+", " ", " ".join(q["text"] for q in keep)).strip(" -|/·.")


def _in_order(items: list) -> list:
    """一场接一场往后排，读错的那几行不要。单独写在上面的压轴，插回该在的位置。"""
    late = any(i[0] >= 1080 for i in items)
    fixed = []
    for a, b, *rest in items:
        a = a + 1440 if late and a < 360 else a
        b = b if b is None else b + 1440 if b < a else b
        if b is None or 0 < b - a <= 240:
            fixed.append([a, b, *rest])
    run: list[list[int]] = []
    for i, x in enumerate(fixed):
        run.append(max((r for j, r in enumerate(run) if fixed[j][0] < x[0] and (fixed[j][1] or 0) <= x[0] + 5), key=len, default=[]) + [i])
    keep = max(run, key=len, default=[])
    out = [fixed[i] for i in keep]
    for i, x in enumerate(fixed):
        if i not in keep and x[1] and all(y[1] and (y[1] <= x[0] or x[1] <= y[0]) for y in out):
            out.append(x)
            out.sort(key=lambda y: y[0])
    return out


@lru_cache(20000)
def _key(name: str) -> str:
    return norm_name(name).replace("0", "o")  # 图上的 0 和 O 分不清


@lru_cache(maxsize=1 << 17)
def _alike(x: str, y: str) -> float:
    """两个名字有几分像；不够像的是 0。长短差得多的，不用细比也知道不够。"""
    least = 0.72 if min(len(x), len(y)) > 3 else 0.99
    if 2.0 * min(len(x), len(y)) / (len(x) + len(y)) < least:
        return 0
    r = SequenceMatcher(None, x, y).ratio()
    return r if r >= least else 0


def match(name: str, known: list[str], strict: bool = False) -> str | None:
    """图上读到的名字对到已知的团体名，差一两个字也认得。strict：不是这场阵容里的，第一个字得一样。"""
    x = _key(name)
    if not x:
        return None
    if _SOLO.search(name):
        return next((k for k in known if _key(k) == x), None)
    best, top = None, 0.0
    for k in known:
        y = _key(k)
        if not y or strict and x[0] != y[0] and y not in x and not (len(x) >= 6 and not x[0].isascii() and x[1:] == y[1:]):  # 「惠星VORTEX」只错了头一个字
            continue
        if len(y) >= 3 and y in x and (len(y) >= 0.7 * len(x) or not y.isascii()) and not _REST.search(name) or len(x) >= 3 and x in y and (len(x) >= 0.5 * len(y) or not x.isascii()):
            r = 1 + len(y) / 100 if y in x else 1
        else:
            r = _alike(x, y)
        if r > top:
            best, top = k, r
    return best


def who(name: str, lineup: list[str], groups: list[str], dim: list[str] = ()) -> str | None:
    """先对这场的阵容，再对团名池，用正确的写法；都不像是 None。dim：图上读得没把握的那些字。"""
    got = match(name, lineup)
    novice = lambda n: n if not n or not _NOVICE.search(name) or _NOVICE.search(n) else None  # 「某团研修生」不是某团
    if not hasattr(groups, "who"):
        return got or novice(match(name, groups, True))
    if _SOLO.search(name):
        return got or match(name, groups, True) or groups.solo(name, lineup)
    found = groups.who(name, lineup, got, not any(x in name for x in dim))
    return found if got else novice(found)


def told(name: str, groups: list[str]) -> bool:
    """是认得的团：名册里有，或者知道主页。"""
    return name in groups or hasattr(groups, "exact") and groups.exact(name) == name


def spelled(ev: dict, groups: list[str]) -> dict:
    """阵容里打错字的团名，用池子里的正确写法。"""
    if not hasattr(groups, "right") or (names := list(dict.fromkeys(map(groups.right, ev["lineup"])))) == ev["lineup"]:
        return ev
    return {**ev, "lineup": names}


def whose(name: str) -> str:
    """「某团+某某生日SP」「某团三周年sp」是哪个团的。"""
    first = (re.split(r"\s*[+&×]\s*", name)[0] or name) if _SOLO.search(name) else name
    return first[: m.start()] if (m := _ENCORE.search(first)) and m["year"] else first


_ACT = r"(?:出席|参加|出演|参演|登场|登台|到场|参与)"
_QUIT = re.compile(rf"不(?:会)?{_ACT}(?:本次|本场|此次|该场|今[天日晚]|明[天日晚]|当[天日晚])的?(?:演出|公演|活动(?!.{{0,20}}(?:满赠|优惠|折扣|抽奖|福利)))|(?:无法|不能|未能|没法|没办法|不再|不克|暂不)(?:如期|正常|继续|按时|按原计划|前来|前往|到现场|现场|进行|完成|跟大家见面|和大家见面){{0,2}}{_ACT}(?!(?:本次|本场|今[天日晚]|明[天日晚]|当[天日晚])?的?(?:特典|抽奖|合影|直播|物贩))|(?:取消|退出|放弃|辞退)了?(?:在|于)?(?:本次|本场|此次|该场|今[天日晚]|明[天日晚]|当[天日晚]|原定|\d+[./月]\d+日?)?的?(?:(?:活动|演出)?的?{_ACT}|活动|演出)|{_ACT}(?:一?事)?取消|(?:(?<![不无零勿未])|(?<=得不))缺席|退演|辞演|缺演")
_GAP = re.compile(r"(?i:[_\-]*(?:official|公式|官方)[_\-]*)?\s*(?:女子|地下)?(?:偶像)?(?:女团|团体|组合)?(?:全员|全体|整团|方面?|内部)?[\s,:!」』】)]*(?=因|由于|将|已|遗憾|很|临时|突发|突然|个人|行程|档期|身体|本次|本场|此次|该场|原定|也|都|均|成员(?:们|个人|行程|身体|整体|集体|全员|全体|档期|安排|的?原因|突发)|[今明后当][天日晚]|\d|$)")
_STOP = re.compile(r"[\n。;；…]|(?<![A-Za-z\d])[!！]|[!！](?![^\W\d_a-zA-Z])")  # 一句话到哪儿为止；「PON!将遗憾缺席」的感叹号是团名里的
_ONE_OF = re.compile(r"成员(?!们|个人|行程|身体|整体|集体|全员|全体|档期|安排|的?原因|突发)|的(?!活动|演出|原因|缘故|身体|行程|个人|本次|本场|此次|出[席演])|队长|团长|粉丝|观众|大家|各位|嘉宾|除|以外|之外|其[他它]|其余|专场|如有|如果|若|可能|或许|万一")


_WE_CANNOT = re.compile(r"\W*(?:(?:非常|很|十分|万分|实在|真的)?是?(?:抱歉|遗憾|对不起|不好意思|sorry)[\s,，:：!！]*(?:地)?(?:(?:通知|告知)(?:大家|各位))?[\s,，:：]*)?(?:(?:因为?|由于)(?:故|事|不可抗力|(?:身体|个人|行程|档期|家庭|突发|特殊|临时|一些|其他|不可抗力?|的|等|安排|冲突)*(?:原因|情况|问题|安排|冲突|因素|变动|变化))[\s,，]*)(?:我们|将|只能|不得不|很遗憾|遗憾|暂时|此次|本次|实在|确实|[\s,，])*$")


def all_of_us(text: str) -> bool:
    """团的官号转发这一场，只说「非常抱歉，因故无法出席演出」，没说是谁：就是整个团不来。提到成员、@了谁的不算。"""
    text = unicodedata.normalize("NFKC", text)
    return not re.search(r"成员|@|担当|队长|小偶像|[她他]|某位|[一两二三]位", text) and any(_WE_CANNOT.match(x[: q.start()]) for x in re.split(r"[\n。!;…]", text) if (q := _QUIT.search(x)))


_NONE_OF = re.compile(rf"(?m)^\W*(?:很|非常|十分|实在|真的)?(?:遗憾|抱歉|对不起)?[\s,，]*(?:我们|本团|全员)?(?:都|均|全部)(?:将|会)?(?=(?:无法|不能|未能|没法|不克|暂不)(?:如期|按时)?{_ACT})")


def gathered(text: str) -> str:
    """「本周的演出场次: / 10.17 某某生誕祭 / 10.18 某某 Fes / 很遗憾都无法出席」：上面列的几场整个团都不来，并成一句「10.17、10.18 本团都无法出席」。说的是某一位成员的不算。"""
    if not (m := _NONE_OF.search(text)):
        return text
    above, days = text[:m.start()].rstrip().split("\n"), []
    while above and (not above[-1].strip() or (d := re.match(r"\W*((?:1[0-2]|0?[1-9])\s*[./月]\s*(?:3[01]|[12]\d|0?[1-9])日?)(?!\d)", above[-1]))):
        if above.pop().strip():
            days.insert(0, d[1])
    if not days or re.search(r"@|成员(?!们|个人|行程|身体|学业|整体|集体|全员|全体|档期|安排|的?原因|突发)|队长|担当", "\n".join(above)):
        return text
    return "\n".join(above) + f"\n{'、'.join(days)} 本团都{text[m.end():]}"


def quitting(text: str) -> str:
    """说有人来不了的那几句。「如您1月30日前无法到场退换」说的是买票的人。"""
    return "\n".join(x for x in _STOP.split(text) if _QUIT.search(t := unicodedata.normalize("NFKC", x)) and not re.search(rf"(?:如果?|若|倘若)[您你][^,，]{{0,14}}(?:无法|不能|未能|没法){_ACT}|{_ACT}(?:现场)?(?:退换|退款|核销|兑换|领取)", t))


_NOTE = re.compile(r"\s*\(([^()]*)\)\s*$")
_WHEN = r"(?:\d{1,2}\s*[./月]\s*\d{1,2}|(?<![\d./月])\d{1,2}(?![\d./月])(?=日|号|$|[、,/&+和~\-])|day\s*\d|(?:周|星期)[一二三四五六日天])"
_OWN = re.compile(r"one\s*-?\s*man|专场|生诞|生日|周年|anniversary|毕业|卒业|(?<![a-z\d])(?:two|2)\s*-?\s*man(?![a-z])|双人", re.I)
_MANY = re.compile(r"主催|拼盘|\bfes(?:tival)?\b|party|祭典|运动会|大会", re.I)


def _only(name: str, date: str, day: str | None) -> str | None:
    """「某团 (仅1.2日)」只在那一天的阵容里；括号里是别的说明就去掉。"""
    m = _NOTE.search(name)
    if not m or not (re.match(r"仅|只|限", m[1]) or re.fullmatch(rf"(?i)(?:{_WHEN}|[日号、,/&+和\s]|only|场|出演|出席|参加|限定)+", m[1]) and re.search(r"(?i)[日号./月周]|星期|only|day", m[1])):
        return name
    d, said = dt.date.fromisoformat(date), re.findall(rf"(?i){_WHEN}", m[1])
    for w in said:
        n = [int(x) for x in re.findall(r"\d+", w)]
        if n == [d.month, d.day] or n == [d.day] and not re.match(r"(?i)day", w) or re.match(r"(?i)day", w) and (not day or n == [int(x) for x in re.findall(r"\d+", day)]) or w[-1] in "一二三四五六日天" and "一二三四五六日".index(w[-1].replace("天", "日")) == d.weekday():
            break
    else:
        if said:
            return None
    return name[:m.start()].rstrip(" _-") or name


def tonight(e: dict) -> list[str]:
    """这一天上台的团：只来某一天的看日子，经纪公司的名字不算；一个团自己的专场没写阵容，也知道是谁。"""
    names = [n for x in e.get("lineup") or () if (n := _only(x, e["date"], e.get("day"))) and not n.endswith("偶像事务所") and re.search(r"[^\W_\uff9e\uff9f]", n)]  # 早先把一行花边也收进来的，不算
    title = e.get("title") or ""
    if names or _MANY.search(title):
        return list(dict.fromkeys(names))
    for s in e.get("sources") or ():
        me = re.sub(r"[\s_\-]*(?:女子|地下)*偶像(?:团体|组合|女团)$", "", clean_group(s["author"])) if s["kind"] == "团体" else ""
        if len(_key(me)) > 1 and (_key(me) in _key(title) or _OWN.search(title) or s.get("one")):
            pair = re.search(rf"{re.escape(me)}\s*[&×xX]\s*([^\s&×]{{2,20}})|([^\s&×]{{2,20}})\s*[&×xX]\s*{re.escape(me)}", title, re.I) if re.search(r"(?i)(?<![a-z\d])(?:two|2)\s*-?\s*man(?![a-z])|双人", title) else None
            return [me, *([clean_group(pair[1] or pair[2])] if pair else [])]
    return []


def hosts(e: dict) -> set[str]:
    """这一场是谁办的：主催；没有主催的，就是发帖的团自己。"""
    kinds = {k: {norm_name(s["author"]) for s in e["sources"] if s["kind"] == k} for k in ("主催", "团体")}
    return kinds["主催"] or kinds["团体"]


def guess(e: dict, past: list[tuple[set, int, int]]) -> int | None:
    """没写几点散场的，估到当天第几分钟：先听票务页的，再看同一家以往平均一组多久，都没有就一组算 21 分钟。
    past 是以往知道演了多久的：(谁办的, 几组, 多少分钟)。"""
    if not (t := e.get("start") or e.get("open")):
        return None
    a, n, who = int(t[:2]) * 60 + int(t[3:5]), len(e["lineup"]), hosts(e)
    if (e.get("fin") or 0) > a + 30:
        return max(e["fin"], a + n * 19 if n > 4 else 0)  # 二十几组只留了六小时的，演不完
    mine = [(k, m) for h, k, m in past if h & who]
    each, solo = [m / k for k, m in mine if k > 2], n <= 2 and (_OWN.search(e["title"]) or not any(s["kind"] == "主催" for s in e["sources"])) and not _MANY.search(e["title"])
    whole = [m for k, m in mine if k <= 2 or not solo]
    if n > 2:
        z = n * min(32, max(17, statistics.median(each))) if len(each) > 1 else max(120, n * 21)
    else:
        z = statistics.median(whole) if len(whole) > 1 else 120 if solo or a >= 18 * 60 else 180
    step = 10 if len(each if n > 2 else whole) > 1 else 30
    return min(int((a + z) / step + 0.5) * step, max(1440, a + 60))


def playing(e: dict) -> list[str]:
    """阵容里还会来的。"""
    out = {_key(n) for n in e.get("out") or {}}
    return [n for n in tonight(e) if _key(n) not in out]


def quitters(text: str, names: list[str], me: str | None = None) -> list[str]:
    """「很遗憾，A、B和C因不可抗力无法出席本场活动」说的是哪几组。某一位成员来不了，不算整组不来。me：说话的就是这个团。"""
    known, out = sorted({n for n in names if len(_key(n)) > 1}, key=len, reverse=True), []
    if not known or not _QUIT.search(text := unicodedata.normalize("NFKC", text)):
        return []
    forms = {f: n for n in known for f in (n, *re.findall(r"[^\W\d_a-zA-Z]{2,}|[A-Za-z][A-Za-z\d!&.%*' -]{2,}[A-Za-z\d!%*]", unicodedata.normalize("NFKC", n)))}
    if me:
        forms |= dict.fromkeys(("本团", "我们", "我团", "咱们", "全团"), me)
    call = "|".join(re.escape(unicodedata.normalize("NFKC", f)).replace(r"\ ", r"\s*") for f in sorted(forms, key=len, reverse=True))
    find = re.compile(rf"(?<![A-Za-z])(?:{call})(?![A-Za-z])", re.I)
    name = lambda s: next((n for f, n in forms.items() if _key(s).endswith(_key(f))), None) or next((n for n in known if SequenceMatcher(None, _key(s), _key(n)).ratio() >= .8), None)

    def before(s: str) -> list[str]:
        """名字前面用顿号连着的其他几组。"""
        more = []
        while m := re.search(r"([^\s、,&+/:。!;]{2,24}(?: [A-Za-z][^\s、,&+/:。!;]{0,20})?)\s*(?:[、,&+/]|以及|和|与|及)\s*$", s):
            if not (n := name(m[1])):
                break
            more.append(n)
            s = s[: m.start()]
        return more
    ours = {_key(f) for f in forms}
    for line in _STOP.split(text):
        hers = [m.span() for m in re.finditer(r"@([\w\-·.]+)", line) if _key(re.sub(r"(?i)[_\-]*(?:official|公式|官方)?[_\-]*$", "", m[1])) not in ours]  # 「@冰冰_某团」说的是一位成员
        for q in _QUIT.finditer(line):
            near = [m for m in find.finditer(line[: q.start()]) if not any(a <= m.start() < b for a, b in hers)]
            for m in reversed(near):
                gap = line[m.end(): q.start()]
                if len(gap) <= 40 and _GAP.match(gap) and not _ONE_OF.search(gap) and not re.search(r"(?:[如若]|如果|假如|万一|倘若)\s*$", line[: m.start()]):
                    out += [name(m[0]), *before(line[: m.start()])]
                    break
                if not re.fullmatch(r"[\s、,&+/和与及以]*", gap):
                    break
            if tail := re.match(r"(?:的|本次|本场|此次|活动|演出|之)*(?:团体|组合|艺人|名单)(?:有|为|是)?\s*:\s*(.+)", line[q.end():]):
                out += [n for w in re.split(r"[、,&+/]|以及|和|与", tail[1]) if w.strip() and (n := name(w.strip()))]
            elif q[0] == "缺席" and (m := re.match(rf"\s*:\s*({call})\s*$", line[q.end():], re.I)):
                out.append(name(m[1]))
    return [n for n in dict.fromkeys(out) if n]


def tt_rows(store, eid: int) -> list[list]:
    """上次放上网页的时间表：[[团名, 几点上, 几点下], ...]。"""
    return json.loads(store.meta(f"tt:{eid}") or "{}").get("rows", [])


def moves(old: list[list], new: list[list]) -> dict[str, tuple[int, int]]:
    """两版时间表里都有、但上台时间变了的：{团名: (原来几点, 现在几点)}。同名的多数对不上，说明不是同一张表的两版。"""
    was, names = {}, list(dict.fromkeys(r[0] for r in old))
    for n, a, *_ in old:
        was.setdefault(n, []).append(a)
    now: dict[str, list[tuple[str, int]]] = {}
    for n, a, *_ in new:
        if k := match(n, names, strict=True):
            now.setdefault(k, []).append((n, a))
    if 2 * len(now) < len(names):
        return {}
    out = {}
    for k, got in now.items():
        gone, come = [a for a in was[k] if a not in {x for _, x in got}], [x for x in got if x[1] not in was[k]]
        if len(gone) == len(come) == 1:
            out[come[0][0]] = (gone[0], come[0][1])
    return out


def _left(rows: list[dict], lineup: list[str], ours: set) -> None:
    """还没对上的名字，跟阵容里剩下的比，像一半就算。ours：本来就认得的团，和发帖的自己。"""
    hosts = {_key(n) for n in ours}
    used = {r["n"] for r in rows}
    left = [n for n in lineup if n not in used]
    if len(used & set(lineup)) < 0.6 * sum(bool(r["n"]) for r in rows):
        return
    for r in rows:
        k = _key(r["n"])
        kin = [n for n in left if (y := _key(n)) and min(len(y), len(k)) >= 5 and (k.startswith(y) or y.startswith(k))]
        if len(kin) == 1 and r["n"] not in lineup and not r.get("rest") and not _SOLO.search(r["n"]):  # 「StarXross」的账号叫「StarX」
            r["n"] = kin[0]
            left.remove(kin[0])
        if r["n"] in lineup or r.get("rest") or (k := _key(r["n"])) in hosts or len(k) > 4 and any(h.startswith(k) for h in hosts) or _SOLO.search(r["n"]) or len(_key(r["n"])) < 3 or not left:
            continue
        words = re.findall(r"[^\W\d_a-zA-Z]{2,}", r["n"])
        own = [n for n in left if words and all(w in n for w in words)]
        if len(own) == 1:  # 「祺祺Qinabo」是「小型猛獸-祺祺」
            r["n"] = own[0]
            left.remove(own[0])
            continue
        score, name = max((1.0 if not _key(n)[:3].isascii() and _key(n)[:3] == _key(r["n"])[:3] else SequenceMatcher(None, _key(r["n"]), _key(n)).ratio(), n) for n in left)  # 「夜明序山」是「夜明序曲Liora」
        if score >= (0.6 if len(_key(r["n"])) > 3 else 0.66):
            r["n"] = name
            left.remove(name)


def _shape(x: str, y: str) -> bool:
    """花体字认得不成样子，至少长短差不多，中文还是英文也一样。"""
    x, y = _key(x), _key(y)
    return x.isascii() == y.isascii() and abs(len(x) - len(y)) <= 2


def _fill(rows: list[dict], lineup: list[str], known: set) -> None:
    """图上那一格的名字没认出来，或者认得不成样子的：阵容按上台顺序写的，看前后是谁；只剩一个没对上的，就是它。"""
    at = {n: i for i, n in enumerate(lineup)}
    used = {r["n"] for r in rows}
    left = [n for n in lineup if n not in used and not _SOLO.search(n)]
    holes = [i for i, r in enumerate(rows) if not r.get("rest") and r["n"] not in at and r["n"] not in known and not _SOLO.search(r["n"])]
    if not left or not holes or len(used & set(lineup)) < 0.5 * len(rows):  # 大半都对上了，剩下的才猜得准
        return

    def like(i: int, n: str) -> bool:
        x, y = _key(rows[i]["n"]), _key(n)
        return not x or x[0] == y[:1] and (rows[i].get("dim") or not x[0].isascii()) or SequenceMatcher(None, x, y).ratio() >= (0.3 if rows[i].get("dim") else 0.45)

    seen = [(i, at[r["n"]]) for i, r in enumerate(rows) if r["n"] in at]
    if len(seen) >= 5 and sum(a[1] < b[1] for a, b in zip(seen, seen[1:])) >= 0.9 * (len(seen) - 1):
        for (i, a), (j, b) in zip([(-1, -1), *seen], [*seen, (len(rows), len(lineup))]):
            gap, here = [k for k in holes if i < k < j], [n for n in lineup[a + 1:b] if n in left]
            alone = len(gap) == len(here) == 1 and j - i == 2 and b - a == 2 and rows[i + 1].get("dim") and _shape(rows[i + 1]["n"], here[0])  # 前后都对得上，中间刚好缺一个
            if gap and len(gap) == len(here) and (alone or all(like(k, n) for k, n in zip(gap, here))):
                for k, n in zip(gap, here):
                    rows[k]["n"] = n
                    left.remove(n)
                    holes.remove(k)
    for k in [k for k in holes if re.match(r"(?i)dj", rows[k]["n"]) and k]:  # 「DJ ぜリ」是谁，图上写的是另一个名字，按阵容的顺序
        n = lineup[at[rows[k - 1]["n"]] + 1:][:1] if rows[k - 1]["n"] in at else []
        if n and n[0] in left:
            rows[k]["n"] = n[0]
            left.remove(n[0])
            holes.remove(k)
    for k in [k for k in holes if rows[k]["n"]]:  # 读得走样的，只像其中一个
        near = [n for n in left if like(k, n)]
        if len(near) == 1 and sum(like(h, near[0]) for h in holes if rows[h]["n"]) == 1:
            rows[k]["n"] = near[0]
            left.remove(near[0])
            holes.remove(k)
    acts = [r for r in rows if not r.get("rest")]
    if len(left) == len(holes) == 1 and (like(holes[0], left[0]) or rows[holes[0]].get("dim") and len(acts) >= 8 and sum(r["n"] in at for r in acts) >= 0.85 * len(acts)):
        rows[holes[0]]["n"] = left[0]


def is_rest(name: str, known: list[str] = ()) -> bool:
    """入场、抽奖、合影这些，不是哪个团。团名里刚好带这些字的，看阵容。"""
    return bool(_REST.search(name)) and _key(name) not in map(_key, known)


def _pick(items: list, known: list[str], groups: list[str], dim: list[str]) -> tuple[list, int]:
    """格子里哪几个字是名字：上面和下面各试一遍，对上的团体多的那边算数；没对上的照着大家的位置取。"""
    best: tuple[list, int] = ([], 0)
    for side in (5, 6):
        got = [next(((dy, m) for dy, s in i[side] if (m := who(s, known, groups, dim))), None) for i in items]
        hits = [g for g in got if g]
        if len({m for _, m in hits}) > best[1]:
            usual = sorted(dy for dy, _ in hits)[len(hits) // 2]
            under = [min(i[side], key=lambda c: abs(c[0] - usual), default=(0, "")) for i in items]
            names = [g[1] if g and not (_SOLO.search(s) and g[0] != dy and (_key(g[1]) in _key(s) or abs(g[0]) > 3 * abs(usual))) else s
                     for g, (dy, s) in zip(got, under)]  # 照片上印着团标，底下写的是「某团+某某生日SP」，听底下的
            best = [[*i[:2], n, *i[3:5]] for i, n in zip(items, names)], len({m for _, m in hits})
    return best


def fit(tables: list[dict], ev: dict, sole: bool, groups: list[str] = (), again: list[dict] = ()) -> list[list[dict]]:
    """这一场用哪几张表（几个舞台同时演就有几张）。sole：这张图只跟这一场有关。对不上的宁可不要。again：同一张图放大细读的结果。"""
    out, more = _fit(tables, ev, sole, groups), _fit(again, ev, sole, groups)
    known = {*ev["lineup"], *groups, *(r["n"] for t in [*out, *more] for r in t if not _SOLO.search(r["n"]) and told(r["n"], groups))}
    for rows in more if out else ():
        starts = {r["a"] for r in rows}
        same = max(out, key=lambda t: sum(r["a"] in starts for r in t))
        if 2 * sum(r["a"] in starts for r in same) >= len(same):
            _both(same, rows, ev["lineup"], known, getattr(groups, "heard", None))
    out = out or more
    ours = {*known, *(n for s in ev["sources"] for n in [s.get("author") or ""])} - {*ev["lineup"]} | {*groups}
    for rows in out:
        _left(rows, ev["lineup"], ours)
        _fill(rows, ev["lineup"], known)
        if some := [r for r in rows if not r["n"] and r.get("else")]:
            for r in some:
                r.update(r["else"])
            _fill(rows, ev["lineup"], known)
        for r in rows:
            r["n"] = re.sub(r"生[B8](?= ?[S5]P$)", "生日", r["n"])  # 「周周生BSP」
            if _SOLO.search(r["n"]) and hasattr(groups, "person"):
                r["n"] = groups.person(r["n"], not r.get("dim"))
            r["n"] = re.sub(r"(?<=[&+×])([A-Za-z]{3,})SP$", r"\1 SP", r["n"])  # 「ANNYX&AKANE SP」
            r["n"] = re.sub(r"(?i)(?<![a-z])sp ?part ?([\dli])$", lambda m: f"SP part{m[1] if m[1].isdigit() else 1}", re.sub(r"(?<![A-Za-z])(?:sP|Sp)(?![A-Za-z])", "SP", re.sub(r"(?i)生[口目曰](?= ?sp)", "生日", re.sub(r"(?i)(生[日诞誕]祭?|birthday) ?5P$", r"\1SP", r["n"]))))
        _even(rows)
    return [t for rows in out if (t := [{k: v for k, v in r.items() if k not in ("dim", "else")} for r in rows if r["n"]])]


def _even(rows: list[dict]) -> None:
    """水印挡住一个数字，「17:10」读成「17:18」：别组的特典都一样长、都是整五分，就这一组不是，按一样长的算。"""
    some = [r for r in rows if r.get("pa") is not None and r.get("pb") is not None]
    odd = [r for r in some if r["pa"] % 5 or r["pb"] % 5]
    long = {r["pb"] - r["pa"] for r in some if r not in odd}
    if len(long) != 1 or not odd or len(some) < 4 * len(odd) + 1:
        return
    for r in odd:
        k, was = ("pa", r["pa"]) if r["pa"] % 5 else ("pb", r["pb"])
        want = r["pb"] - min(long) if k == "pa" else r["pa"] + min(long)
        if sum(x != y for x, y in zip("%02d%02d" % divmod(was, 60), "%02d%02d" % divmod(want, 60))) == 1:
            r[k] = want


def patch(rows: list[dict], more: list[dict], known: set) -> None:
    """同一张表另外贴了一份：这份没认出来的名字，看那份。"""
    at, have = {r["a"]: r["n"] for r in more if not r.get("rest")}, {r["n"] for r in rows}
    for r in rows:
        if r["n"] not in known and not r.get("rest") and not _SOLO.search(r["n"]) and (n := at.get(r["a"])) in known and n not in have:
            r["n"] = n
    perks = {(r["a"], _key(r["n"])): r for r in more if r.get("pa")}
    for r in rows:  # 这份只写了出场时间，那份还写了特典几点、在哪
        if not r.get("pa") and (x := perks.get((r["a"], _key(r["n"])))):
            r.update({k: x[k] for k in ("pa", "pb", "p") if x.get(k)})


def _both(rows: list[dict], more: list[dict], lineup: list[str], known: set, heard=None) -> None:
    """两遍读出来的合在一起：名字对得上阵容的算数；头一遍漏掉的时间，补在空着的地方。"""
    at, have = {r["a"]: r for r in rows}, {r["n"] for r in rows}

    def near(name: str) -> float:
        return max((SequenceMatcher(None, _key(name), _key(n)).ratio() for n in lineup if n not in have), default=0)
    for r in more:
        old = at.get(r["a"])
        if old:
            if old["n"] and _key(old["n"]) == _key(r["n"]):
                old.pop("dim", None)  # 两遍读得一样，就是认清了
            elif _SOLO.search(old["n"]) and _SOLO.search(r["n"]) and SequenceMatcher(None, _key(old["n"]), _key(r["n"])).ratio() >= 0.7:  # 生日的人名没有名单可对，听细读的；头一遍读出来的是帖子里写过的人，就听头一遍
                old["n"] = old["n"] if heard and heard(old["n"]) and not heard(r["n"]) else r["n"]
            elif old["n"] not in known and r["n"] in known and (not old["n"] or r["n"] not in have) and not old.get("rest") and _key(whose(old["n"])) != _key(r["n"]):
                old["n"] = r["n"]
            elif old["n"] and old["n"] not in known and not old.get("rest") and not r.get("rest") and near(r["n"]) > max(0.6, near(old["n"])):  # 都没认全，用更像的那一遍
                old["n"] = r["n"]
            elif not old["n"] and r["n"]:  # 头一遍这一格是空的：先看阵容缺谁，补不上再用这个
                old["else"] = {k: r[k] for k in ("n", "dim", "rest") if k in r}
            elif old["n"] not in known and r["n"] and not old.get("rest") and not r.get("rest") and (old.get("dim") or not r.get("dim")) and SequenceMatcher(None, _key(old["n"]), _key(r["n"])).ratio() >= 0.5:  # 没见过的团，听细读的
                old["n"] = r["n"]
                if not r.get("dim"):
                    old.pop("dim", None)
        elif r["n"] and r["b"] and all(x["b"] is None or x["b"] <= r["a"] or r["b"] <= x["a"] for x in rows):
            rows.append(r)
    rows.sort(key=lambda r: r["a"])


def _fit(tables: list[dict], ev: dict, sole: bool, groups: list[str]) -> list[list[dict]]:
    _, m, d = map(int, ev["date"].split("-"))
    at = ev.get("start") or ev.get("open")
    want, lists, cells, most = _hm(*at.split(":")) if at else None, [], [], [0, 0]
    for t in tables:
        grid, said, off = bool(t.get("grid")), (m, d) in t["dates"], bool(t["dates"]) and (m, d) not in t["dates"]
        dim = t.get("dim") or []
        items, hit = _pick(t["items"], ev["lineup"], groups, dim) if grid else (t["items"], 0)
        acts = [i for i in items if i[2] and not is_rest(i[2], ev["lineup"])]
        sure = said and sole and not grid  # 图上写着这一天，又只跟这一场有关：另一个厅的也算
        if not acts or off and not sole or want is not None and not -90 <= t["items"][0][0] - want <= (600 if t.get("next") else 300 if sure else 150):
            continue
        ours = sum(bool(match(i[2], ev["lineup"])) for i in acts)
        if grid and hit < max(3, 0.4 * len(t["items"])) or not grid and not sure and len(ev["lineup"]) >= 4 and ours < min(3, 0.3 * len(acts)):
            continue
        whole = not off and ours == len(acts) == len(ev["lineup"]) >= 3 and acts[0][0] == want  # 一条帖子两场，小的那场只有三组：三组全对上，头一组也正好是开演的钟点
        if (off or not said and not sole) and not whole and ours < max(4, 0.6 * len(acts) if off else min(0.6 * len(acts), 0.8 * len(ev["lineup"]))):  # 日期会读错，也可能没写：看阵容
            continue
        most[grid] += hit if grid else max(ours, len({n for i in acts if (n := who(i[2], ev["lineup"], groups, dim))}))
        items = [i for i in items if i[2] or i[1] and i[1] - i[0] <= 60]  # 没名字又很长的是特典会
        rows = [
            {"a": a, "b": b, "n": name if (rest := is_rest(name, ev["lineup"])) else ev["lineup"][0] if len(ev["lineup"]) == 1 and _PART.fullmatch(name) else who(name, ev["lineup"], groups, dim) or name,
             **({"rest": 1} if rest else {"dim": 1} if any(x in name for x in dim) else {}), **({"pa": _late(perk[0], a), "pb": _late(perk[1], a), **({"pc": [_late(perk[2], a), _late(perk[3], a), perk[4]]} if len(perk) > 4 else {})} if perk and perk[1] is not None else {}),
             **({"p": where[:12]} if where and not rest else {})} for a, b, name, perk, where in items]
        perks = [r for r in rows if r.get("pa") is not None]
        if 3 * sum(r["pa"] <= r["a"] and r["b"] is not None and r["b"] <= r["pb"] for r in perks) > len(perks):  # 特典把自己上台的时间整个盖住了：右边那一栏是另一张表，跟左边不是一行对一组
            for r in perks:
                for k in ("pa", "pb", "p"):
                    r.pop(k, None)
        perks = [r for r in rows if r.get("pa") is not None]
        if 3 * sum(r["pa"] <= r["a"] and None not in (r["b"], r["pb"]) and r["b"] <= r["pb"] for r in perks) > len(perks):  # 特典把自己上台的时间整个盖住了：右边那一栏是全场共用的安排，跟左边不是一行对一组
            for r in perks:
                for k in ("pa", "pb", "p"):
                    r.pop(k, None)
        (cells if grid else lists).append(rows)
    return cells if most[1] > most[0] else lists
