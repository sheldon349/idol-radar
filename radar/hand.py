"""更正.txt：手写的更正，一行一条，写法见那个文件开头。写错的行跳过，别的照用。

改过的场次在存档里记着原来的值（hand.was）和用着哪几行（hand.by，连着各行写上时原帖是怎么写的），删掉的只是藏起来（hide）：把那一行去掉，下一轮就恢复原样。
演出后来改期了，那一行的日期、时间、场地停用，跟着原帖走；别的几项原帖又改了，照手写的。两样都告诉站长一次（见 news）。
屏蔽的账号和团，自己的演出藏起来；别家的拼盘留着，发布的时候拿掉它的名字和来源。"""
from __future__ import annotations

import datetime as dt
import functools
import json
import re
import unicodedata
from pathlib import Path

from .check import decode
from .parser import KNOWN, hall_name, norm_name, same_event

HERE = Path(__file__).parent
FILE = HERE.parent / "更正.txt"
KEYS = {"名字": "title", "演出名": "title", "日期": "date", "城市": "city", "场地": "venue", "地点": "venue", "时间": "start", "开演": "start", "入场": "open", "结束": "end", "散场": "end", "阵容": "lineup"}
_CALL = {"title": "名字", "date": "日期", "start": "时间", "open": "入场", "end": "结束", "venue": "场地", "city": "城市", "lineup": "阵容"}
_PLACED = ("date", "start", "open", "end", "venue")  # 说的是哪天几点在哪：改期以后停用
_HALF = {**{i: i - 0xfee0 for i in range(0xff01, 0xff5f)}, 0x3000: " ", 0xa0: " ", 9: " "}  # 全角符号换成半角，一个对一个，位置不变
_HEAD = re.compile(r"\s*(删除?|修改|更正|改|补充?|屏蔽)\s*[:,]?\s*")
_WEEK = r"(?:\s*(?:\((?:周|星期|礼拜)[一二三四五六日天]\)|(?:周|星期|礼拜)[一二三四五六日天](?=$|[\s,;、])))?"
_DAY = re.compile(r"(?P<y>20\d\d)\s*[-–—/.年]\s*(?P<m>\d{1,2})\s*[-–—/.月]\s*(?P<d>\d{1,2})(?!\d)\s*[日号]?" + _WEEK)
_MD = re.compile(r"(?<![\d\-–—/.年月:])(?:(?P<m>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*[日号]|(?P<m2>\d{1,2})[\-–—/.月](?P<d2>\d{1,2})(?=$|[\s,;、(]))" + _WEEK)  # 没写年份的。「1/24の人生」「2.5次元」是名字
_PART = re.compile(rf"(?:^|[\s,;、])({'|'.join(KEYS)})\s*[=:]\s*")
_ODD = re.compile(r"(?:^|[\s,;、])([\u4e00-\u9fff]{1,4})\s*=")
_OFFICE = re.compile(r"(?i)[\s_\-]*(?:off[ic]{1,3}al|官方)[\s_\-]*$")
_TBA = re.compile(r"[(（]名字待公布[)）]")
_SPARE = re.compile(r"[#\s]+(?:(?:删除?|修改|更正|改|补充?)(?:[\s:,]+(?=.*\d)|(?=\d))|屏蔽[\s:,]+)(?!.*某某)\S")  # 写好了一行，忘了去掉前面的 #。例子里都有「某某」
_HERS = r"(?:第?[\d一二两三四五六七八九十]+(?:st|nd|rd|th)?|成立|结成|出道|首次|个人|mini|solo)*(?:周年|anniv|生诞|生日|birthday|专场|oneman|单独)"  # 名字后面跟着这些，是它自己的场
_TRAD = str.maketrans(*(HERE / "trad.txt").read_text("utf-8").split())  # 常见的繁体字和日文汉字 → 简体

LINES: list[dict] = []  # 删、改、补，照文件里的次序
NAMES: list[tuple[int, str]] = []  # 屏蔽的，照写的样子
BLOCK: set[str] = set()  # 屏蔽的名字整理好的写法，加上它们主页的编号
BAD: list[tuple[int, str]] = []  # 看不懂的：第几行、怎么回事
ODD: set[str] = set()  # 屏蔽的名字里从来没见过的，不拿去跟演出名对（见 meet）
FAR: dict[int, dict] = {}  # 港澳台另外收来的场次用着哪几行（见 store.by_hand）


def clock(v) -> str | None:
    """9:30、19.30、19：00、1930 都写成 09:30 这样。看不懂的返回 None。"""
    m = re.fullmatch(r"\s*(\d{1,2})(?:\s*[:.]\s*)?([0-5]\d)\s*", unicodedata.normalize("NFKC", str(v)))
    return f"{int(m[1]):02d}:{m[2]}" if m and int(m[1]) < 30 else None


def plain(s: str | None) -> str:
    """忽略大小写、符号、繁简。"""
    return norm_name(s or "").translate(_TRAD)


# ---------------------------------------------------------------- 读文件

def today() -> dt.date:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()


def _date(m: re.Match, base: dt.date) -> str | None:
    """没写年份的，算离 base 最近的那一天：过去一个月以内的算刚过去，再早的算下一年。"""
    g = m.groupdict()
    for y in [int(g["y"])] if g.get("y") else range(base.year - 1, base.year + 5):
        try:
            day = dt.date(y, int(g["m"] or g["m2"]), int(g["d"] or g["d2"]))
        except ValueError:
            continue
        if g.get("y") or day >= base - dt.timedelta(days=30):
            return day.isoformat()
    return None


def _day(s: str, base: dt.date) -> tuple[str, int, int]:
    """(日期, 从第几个字, 到第几个字)。先看开头，开头没有再往后找。"""
    for m in (_DAY.match(s), _MD.match(s), *_DAY.finditer(s), *_MD.finditer(s)):
        if m and (day := _date(m, base)):
            return day, *m.span()
    raise ValueError("日期要写成 2027-01-02")


def _value(name: str, v: str, base: dt.date):
    k = KEYS[name]
    if not v:
        raise ValueError(f"「{name}」后面没有写")
    if k == "date":
        return _day(v.translate(_HALF).translate(_TRAD), base)[0]
    if k in ("start", "open", "end"):
        if not (at := clock(v)):
            raise ValueError("时间要写成 19:00")
        return at
    if k == "city" and (v := re.sub("市$", "", v.translate(_TRAD))) not in KNOWN:
        raise ValueError(f"「{v}」不是认得的城市")
    return [n for x in re.split(r"[、,，;；/]", v) if (n := x.strip())] if k == "lineup" else v


def _line(raw: str, base: dt.date) -> dict | str:
    """一行更正。屏蔽的只返回名字。base：没写年份的日期，从哪一天算起。"""
    flat = raw.translate(_HALF).translate(_TRAD)
    if not (m := _HEAD.match(flat)):
        raise ValueError("开头要写 删、改、补 或 屏蔽")
    do = {"修": "改", "更": "改", "屏": "屏蔽"}.get(m[1][0], m[1][0])
    if do == "屏蔽":
        if not plain(name := raw[m.end():].strip()):
            raise ValueError("要写上账号名或团名")
        return name
    flat, raw = flat[m.end():], raw[m.end():]
    parts = [*_PART.finditer(flat)]
    head = parts[0].start() if parts else len(raw)
    try:
        when, a, b = _day(flat[:head], base)
    except ValueError:
        if do != "补" or not any(KEYS[p[1]] == "date" for p in parts):  # 补的，日期可以只写在「日期=」里
            raise
        when, a, b = "", 0, 0
    bits = [(p[1], raw[p.end():q].strip(" ,，;；、\"“”")) for p, q in zip(parts, [*(p.start() for p in parts[1:]), len(raw)])]
    word = re.sub(r"[(（]\s*[)）]", "", f"{raw[:a]} {raw[b:head]}").strip(" ,，;；、")
    if m := next((m for x in (word, *(v for _, v in bits)) if (m := _ODD.search(x.translate(_HALF).translate(_TRAD)))), None):
        raise ValueError(f"不认识「{m[1]}」，能写的有 名字 日期 时间 入场 结束 场地 城市 阵容")
    if do == "删":  # 后面写的时间、场地，是说删哪一场
        word, bits = " ".join([word, *(v for _, v in bits)]), []
    new = {KEYS[k]: _value(k, v, base) for k, v in bits}
    if do == "补":
        new = {"title": word, **new}
        if not plain(new["title"]) or "city" not in new:
            raise ValueError("要写上名字和城市")
        return {"do": do, "date": new.pop("date", when), "word": new["title"], "new": new}
    if not plain(word := _TBA.sub("", word).strip()):  # 网页上不显示「（名字待公布）」，本机版显示
        raise ValueError("要写上演出名")
    if do == "改" and not new:
        raise ValueError("要写上改成什么，例如 时间=19:00")
    return {"do": do, "date": when, "word": word, "new": new}


def _entry(n: int, raw: str, base: dt.date) -> dict | str:
    x = _line(raw, base)
    return x if isinstance(x, str) else {**x, "n": n, "raw": raw, "key": " ".join([x["do"], x["date"], plain(x["word"]), x["new"]["city"] if x["do"] == "补" else ""]).strip()}


def _twice(lines: list[dict]) -> None:
    """同一天同城补两场名字一样的，写了不同的时间：后面那场把时间也算进去，不然认成同一行。"""
    had: dict[str, str | None] = {}
    for l in lines:
        if l["do"] == "补" and (at := l["new"].get("start")) != had.setdefault(l["key"], at) and at:
            l["key"] += f" {at}"


def read(text: str) -> tuple[list[dict], list[tuple[int, str]], list[tuple[int, str]]]:
    """(删改补, 屏蔽的名字, 看不懂的行)"""
    lines, names, bad = [], [], []
    for n, raw in enumerate(text.splitlines(), 1):
        raw = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", raw).replace("\u3000", " ").replace("\xa0", " ").strip()
        if not raw or raw[0] in "#＃":
            if _SPARE.match(raw.translate(_HALF).translate(_TRAD)):
                bad.append((n, f"前面多了 #，要生效就把 # 去掉：{raw[:40]}"))
            continue
        raw = re.sub(r"\s[#＃]\s.*", "", raw)  # 后面跟着的备注
        try:
            x = _entry(n, raw, today())
        except ValueError as ex:
            bad.append((n, f"看不懂：{raw[:40]}（{ex}）"))
            continue
        if isinstance(x, str):
            names.append((n, x))
        else:
            lines.append(x)
    _twice(lines)
    return lines, names, bad


def anchor(seen: dict[str, str]) -> dict[str, str]:
    """没写年份的行，一直照头一次读到它的那天算，日子过了也不会变成下一年的。seen：哪一行、头一次读到是哪天。返回现在还在的行。"""
    out = {}
    for i, l in enumerate(LINES):
        out[l["raw"]] = first = seen.get(l["raw"]) or today().isoformat()
        LINES[i] = _entry(l["n"], l["raw"], dt.date.fromisoformat(first))
    _twice(LINES)
    return out


def load(raw: bytes | None = None) -> None:
    global LINES, NAMES, BLOCK, BAD, ODD
    try:
        LINES, NAMES, BAD = read(decode(FILE.read_bytes() if raw is None else raw))
    except FileNotFoundError:
        LINES, NAMES, BAD = [], [], []
    except ValueError as ex:
        LINES, NAMES, BAD = [], [], [(1, f"看不懂：{ex}")]
    BLOCK, ODD = _whole([x for _, x in NAMES]) if NAMES else set(), set()


# ---------------------------------------------------------------- 认场次

def _mins(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:])


def _title(e: dict) -> str:
    return plain(_TBA.sub("", e.get("title") or ""))


def _named(word: str, e: dict) -> float:
    """写的名字跟这一场对得上几分：3 一模一样，2 是其中一部分，1 后面又写了时间、场地、城市，每一截都对得上（时间差一点的算半分：网页上的有时是照海报写的）。"""
    w, names = plain(word), [_title(e), *(plain(" × ".join(x)) for x in [e.get("feast")] if x)]  # 占位的，网页上写的可能是「某某 生日SP」（见 cloud.fold）
    if w in names:
        return 3
    t = " ".join(names)
    if len(w) >= 2 and w in t:
        return 2
    bits, there = [(b, p) for b in word.split() if (p := plain(b))], plain(f"{hall_name(v, e.get('city')) if (v := e.get('venue') or e.get('lent')) else ''}{v or ''}{e.get('wing') or ''}{e.get('city') or ''}")  # 网页上的场地名（见 parser.hall_name、cloud.placed）
    close = lambda c: any(abs(_mins(c) - _mins(x)) <= 30 for x in (e.get("start"), e.get("open")) if x)
    if any(len(p) >= 2 and p in t for _, p in bits) and all(p in t or p in there or (c := clock(b)) and close(c) for b, p in bits):
        return 1 if all(p in t or clock(b) in (None, e.get("start")) for b, p in bits) else .5
    return 0


def _pick(l: dict, rows: dict) -> list[int]:
    """这一行说的是哪一场。名字和日子照原来的、照改过的都认；藏起来的只在没有别的可选时才算。"""
    got = {i: max(_named(l["word"], e) for e in two) for i, two in rows.items() if any(e["date"] == l["date"] for e in two)}
    best = [i for i, n in got.items() if n and n == max(got.values())]
    return [i for i in best if not rows[i][1].get("hide")] or best


def settle(rows: dict[int, tuple[dict, dict]], skip: set[str] = frozenset()) -> tuple[dict[int, dict], list[tuple[dict, list[dict]]]]:
    """每一行认准是哪一场。认过的接着用；头一回的，只对上一场才算。
    rows：编号 → (原来的样子, 以前用着哪几行)。skip：先不用的行。返回 编号 → 现在用着哪几行，和没认准的行（对上了哪几场）。"""
    by, two, odd = {i: {} for i in rows}, {i: (raw, wear(raw, {})) for i, (raw, _) in rows.items()}, []
    had: dict[str, list[int]] = {}
    for i, (_, keys) in rows.items():
        for k in keys:
            had.setdefault(k, []).append(i)
    for l in LINES:
        if l["key"] in skip:
            continue
        ids = had.get(l["key"]) or ([] if l["do"] == "补" else _pick(l, two))
        if not ids and l["do"] != "补" and len(parts := [_pick({**l, "word": w}, two) for w in re.split(r"\s*×\s*", l["word"])]) > 1 and all(len(p) == 1 for p in parts):
            ids = list(dict.fromkeys(p[0] for p in parts))[:None if l["do"] == "删" else 1]  # 网页上「甲生诞 × 乙生诞」合成一条的，照着整条写
        elif l["key"] not in had and len(ids) != 1:
            if l["do"] != "补":
                odd.append((l, [two[i][1] for i in ids]))
            continue
        if l["do"] == "删":  # 网页上跟它合成一条的占位，一起藏
            gone = {*ids, *(i for i in two if two[i][1].get("hide"))}
            ids = [*ids, *(i for i, (raw, _) in rows.items() if i not in ids and (f := {*(raw.get("fold") or ())} & {*rows}) and f & {*ids} and f <= gone)]
        for i in ids:
            by[i] = {**by[i], l["key"]: rows[i][1].get(l["key"])}
            two[i] = (two[i][0], wear(two[i][0], by[i]))
    return by, odd


def why(l: dict, hits: list[dict]) -> str:
    """没认准的行，怎么跟人说。"""
    if not hits:
        return f"没有找到这一场：{l['date']} {l['word'][:30]}。请照网站上的日期和演出名写"
    some = "；".join(" ".join(x for x in (e["title"][:24], e.get("start"), re.split(r"[(（]", e.get("venue") or "")[0][:16].strip()) if x) for e in hits[:3])
    return f"对上了 {len(hits)} 场，先没有动：{some}。请把演出名写全，还是一样的，后面空一格加上时间或场地"


# ---------------------------------------------------------------- 套上、脱下

def undo(e: dict) -> tuple[dict, dict]:
    """(改之前的样子, 用着哪几行)"""
    h = e.get("hand") or {}
    by = h.get("by") or {}
    return {**{k: v for k, v in e.items() if k not in ("hand", "hide")}, **h.get("was", {})}, dict(by) if isinstance(by, dict) else dict.fromkeys(by)


def fixed(e: dict) -> set[str]:
    """改过的是哪几项，以手写的为准。"""
    h = e.get("hand") or {}
    return {*h.get("was", ())} - {*h.get("fill", ())}


def before(e: dict, k: str):
    """这一项原来是什么。"""
    return (e.get("hand") or {}).get("was", {}).get(k, e.get(k))


def rest(e: dict, kw: dict) -> dict:
    """程序要写的这些值里，该写进原来那一份的：改过的不动；补的，读到了不一样的才算。"""
    h = e.get("hand") or {}
    return {k: v for k, v in kw.items() if k not in ("hand", "hide") and (k not in h.get("was", ()) or k in h.get("fill", ()) and v != e.get(k))}


def _pasts(raw: dict, by: dict) -> dict[str, dict]:
    """用着的各行写上时，日子和写的那几项原帖是什么。刚写上的，就是现在的。"""
    out: dict[str, dict] = {}
    for l in LINES:
        if l["key"] in by:
            out.setdefault(l["key"], {}).update({k: (by[l["key"]] or {}).get(k, raw.get(k)) for k in ("date", "start", *l["new"])})
    return out


def _late(raw: dict, was: dict, use: list[dict]) -> bool:
    """这一行写好以后演出改期了：原帖的日子换过，也不是手写的那一天。"""
    return raw.get("date") not in (was["date"], *(l["new"].get("date") for l in use))


def wear(raw: dict, by: dict) -> dict:
    """把这几行套上去。改的听手写的；补的只填空着的，后来读到了原帖，以原帖为准。"""
    use, was, new, fill = [l for l in LINES if l["key"] in by], _pasts(raw, by), {}, {}
    for l in use:
        put = {k: v for k, v in l["new"].items() if k not in _PLACED or not _late(raw, was[l["key"]], use)}
        if l["do"] == "改":
            new.update(put)
        elif l["do"] == "补":
            fill.update({k: v for k, v in put.items() if not raw.get(k)})
    if (at := {**fill, **new}).get("start") and "open" not in at and (raw.get("open") or "") >= at["start"]:
        fill["open"] = None  # 只写了开演，原来的入场比它还晚：空着，读到对得上的再写
    e = {**raw, **fill, **new}
    if use:
        e["hand"] = {"by": was, "was": {k: raw.get(k) for k in (*fill, *new)}, **({"fill": left} if (left := [k for k in fill if k not in new]) else {})}
    if any(l["do"] == "删" for l in use) or own(raw):
        e["hide"] = 1
    return e


def _alike(k: str, a, b) -> bool:
    """两个写法说的是不是一回事。"""
    from .store import one_hall
    if k == "lineup":
        return {*map(plain, a or ())} == {*map(plain, b or ())}
    x, y = plain(a), plain(b)
    return x == y or k == "venue" and bool(x and y) and (x in y or y in x or one_hall(a, b))  # 一个地方的两种写法


def news(raw: dict, by: dict) -> list[tuple[int, str, str]]:
    """写好以后，原帖自己又改了的：第几行、怎么回事、说过没有按哪几个字认（开头是哪一行）。"""
    out, e, was, use = [], wear(raw, by), _pasts(raw, by), [l for l in LINES if l["key"] in by]
    say = lambda k, v: f"{_CALL[k]}=" + ("、".join(v[:6]) + f" 等 {len(v)} 组" * (len(v) > 6) if k == "lineup" else str(v)[:40])
    for l in use:
        old, new = was[l["key"]], l["new"]
        if (late := _late(raw, old, use)) and (off := [_CALL[k] for k in _PLACED if k in new or k == "date" and l["do"] == "补"]):
            out.append((l["n"], f"「{e['title'][:24]}」改期到 {raw['date']} 了。这一行写的{'、'.join(off)}已经停用，网站跟着原帖走，文件不用改", "\t".join([l["key"], "date", raw["date"], l["raw"]])))
        for k in new if l["do"] == "改" else ():
            if k == "date" or late and k in _PLACED or not (v := raw.get(k)) or _alike(k, v, old[k]) or _alike(k, v, e.get(k)):
                continue
            out.append((l["n"], f"「{e['title'][:24]}」的原帖改成了 {say(k, v)}，网站照你写的 {say(k, e[k])}。要跟着原帖走，就去掉这一项", "\t".join([l["key"], k, *(sorted(map(plain, v)) if k == "lineup" else [plain(v)])])))
    return out


def near(e: dict) -> bool:
    """有没有哪一行可能说的是这一场，或者屏蔽着的名字头一回见到。"""
    return bool(ODD and ODD & faces([e])) or any(l["date"] == e["date"] and (l["do"] == "补" or _named(l["word"], e)) for l in LINES)


def added(e: dict) -> bool:
    """只有手写的，还没读到原帖。"""
    return bool(e["sources"]) and all(s.get("hand") for s in e["sources"])


def meant(mine: dict, e: dict) -> bool:
    """手写补的那一场，原帖来了：同一天同城，名字一个包含另一个。名字是人写的，不会跟原帖一字不差。"""
    a, b = _title(mine), _title(e)
    return len(min(a, b, key=len)) >= 2 and (a in b or b in a) and e.get("city") in (None, mine.get("city")) and not (mine.get("start") and e.get("start") and abs(_mins(mine["start"]) - _mins(e["start"])) >= 120)


def over(events: list[dict], used: set[str]) -> list[dict]:
    """港澳台另外收来的场次，每次读出来都过一遍。used：已经用在别的场次上的行。"""
    if not LINES and not BLOCK:
        return events
    by, out = settle({e["id"]: (e, FAR.get(e["id"], {})) for e in events})[0], []
    for e in events:
        x = wear(e, {k: v for k, v in by[e["id"]].items() if k not in used})
        if "venue" in fixed(x) and x.get("ticket_hint"):  # 场地手写补上了，「地点在购票后以邮件通知」这样的提示去掉（跟 hk.put 一样）
            x["ticket_hint"] = "，".join(s for s in x["ticket_hint"].split("，") if not re.search("地点|通知", s)) or None
        if not x.get("hide"):
            out.append({k: v for k, v in x.items() if k != "hand"})
    return out


# ---------------------------------------------------------------- 屏蔽

@functools.lru_cache(65536)
def _keys(name: str) -> frozenset[str]:
    """ANNYX_official 也认作 ANNYX。"""
    return frozenset(k for n in (name, _OFFICE.sub("", name)) if (k := plain(n)))


def _whole(names: list[str]) -> set[str]:
    """同一个主页的别的写法也算。"""
    homes = {plain(k): u for k, u in json.loads((HERE / "homes.json").read_text("utf-8")).items() if u[0] != "-"}
    book = [(a["uid"], _keys(a["name"])) for a in json.loads((HERE / "organizers.json").read_text("utf-8"))["accounts"]]
    keys = {k for n in names for k in _keys(n)}
    uids = {u for k, u in homes.items() if k in keys} | {u for u, ks in book if ks & keys} | {m[1] for n in names if (m := re.search(r"(?<!\d)(\d{8,})(?!\d)", n))}
    return keys | uids | {k for k, u in homes.items() if u in uids} | {k for u, ks in book if u in uids for k in ks}


def faces(events: list[dict]) -> set[str]:
    """这些场次里出现过的名字：阵容、主办、发帖的账号。写成「成员_团名」的，团名也算。"""
    names = {n for e in events for n in (*(e.get("lineup") or ()), *(e.get("hosts") or ()), *(s["author"] for s in e.get("sources") or ()))}
    return {k for n in names for x in (n, *re.split(r"[_\-]", n)[1:]) for k in _keys(x)}


def strange(seen: set[str]) -> list[tuple[int, str, str]]:
    """屏蔽的名字从来没见过的，多半写错了字。seen：见过的名字，整理好的写法。"""
    return [(n, f"没有见过「{x[:30]}」，先没有套用。请检查名字，或者换成微博主页的网址", x) for n, x in NAMES if (ks := _keys(x)) == _whole([x]) and not ks & seen]


def meet(seen: set[str]) -> None:
    """没见过的名字先不拿去跟演出名对：写错成「偶像」「广州」，会藏掉一大片。以后见到了再算。"""
    global ODD
    ODD = {k for *_, x in strange(seen) for k in _keys(x)}


def blocked(name: str | None, url: str | None = "") -> bool:
    """屏蔽了的账号或团，写成「成员_团名」的也算。"""
    if not BLOCK:
        return False
    if (m := re.search(r"weibo\.com/(\d+)/", url or "")) and m[1] in BLOCK:
        return True
    return not BLOCK.isdisjoint(_keys(name or "")) or any(len(k := plain(x)) >= 4 and k in BLOCK for x in re.split(r"[_\-]", name or "")[1:])


def _says(title: str, name: str) -> bool:
    """演出名里写着它。英文名前后不能还连着字母。"""
    if not name.isascii():
        return len(plain(name)) >= 2 and plain(name) in plain(title)
    return len(name) >= 2 and bool(re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", unicodedata.normalize("NFKC", title).lower()))


def _about(title: str, name: str) -> bool:
    """演出名说的就是它：名字写在最前面，或者是它的周年、专场。「偶像回响Idol Echo Live」说的不是 ECHO。"""
    t, me = plain(title), plain(name)
    return _says(title, name) and (t.startswith(me) or bool(re.search(re.escape(me) + _HERS, t)))


def _shared(title: str, name: str) -> bool:
    """双人专场，演出名里跟别家并排写着：「下次见 ReNus&云梦」。"""
    t = unicodedata.normalize("NFKC", title)
    return any(plain(x) == plain(name) for part in re.split(r"[\s:|「」『』【】《》()\[\]]+(?![&×+])", re.sub(r"\s*([&×+])\s*", r"\1", t)) if re.search("[&×+]", part) for x in re.split("[&×+]", part))


def own(e: dict) -> bool:
    """是不是屏蔽的账号或团自己的演出：台上只有它（或占了一半以上）、它主办的、它的专场和周年。只是来演、只是帮忙转发的不算。"""
    if not BLOCK:
        return False
    line, hosts = e.get("lineup") or [], e.get("hosts") or []
    said = [s for s in e.get("sources") or () if s["kind"] not in ("揭示板", "秀动", "获批")]
    mine, rest = [s for s in said if blocked(s["author"], s.get("url"))], [n for n in line if not blocked(n)]
    us = [*(n for n in [*line, *hosts] if blocked(n)), *(_OFFICE.sub("", s["author"]) for s in mine)]
    run = [*(n for n in hosts if blocked(n)), *(_OFFICE.sub("", s["author"]) for s in mine if s["kind"] == "主催" or not rest and all(x["kind"] != "主催" for x in said if x not in mine))]  # 是它在办
    if not line and any(_about(e["title"], n) for n in {*(_OFFICE.sub("", x) for _, x in NAMES), *BLOCK} if plain(n) not in ODD):  # 阵容还没写，名字已经说了是它
        return True
    if not us:
        return False
    if len(rest) * 2 < len(line) or hosts and all(map(blocked, hosts)):
        return True
    if (any(_says(e["title"], n) for n in run) or any(_about(e["title"], n) for n in us)) and not any(_says(e["title"], n) for n in rest):
        return True
    if not mine or len(mine) < len(said):  # 别家也在说
        return False
    if len(line) <= 2 and not hosts and any(_shared(e["title"], n) for n in us):  # 只有它自己在说，名字又跟别家并排写在演出名里
        return True
    return not rest or len(rest) == len(line) and not hosts and any(s["kind"] == "主催" for s in mine)


def bare(e: dict) -> dict:
    """发布和推送用的样子：拿掉屏蔽的名字和来源。"""
    if not BLOCK:
        return e
    ok, e = lambda n: not blocked(n), dict(e)
    for k in ("lineup", "hosts", "plan", "met", "guests", "new"):
        if isinstance(e.get(k), list):
            e[k] = [n for n in e[k] if ok(n)]
    for k in ("out", "who"):
        if isinstance(e.get(k), dict):
            e[k] = {n: v for n, v in e[k].items() if ok(n)}
    if e.get("tt"):
        left = lambda n: " & ".join(x for x in parts if ok(x)) if len(parts := re.split(r"\s*[&＆×+]\s*", n)) > 1 and not all(map(ok, parts)) else n if ok(n) and ok(n.split(":")[0]) else ""  # 合作舞台只拿掉它那一半
        e["tt"] = [{**t, "rows": [{**r, "n": n} for r in t["rows"] if (n := left(r["n"]))]} for t in e["tt"]]
    if e.get("sources"):
        e["sources"] = [{k: v for k, v in s.items() if k != "bill"} for s in e["sources"] if not blocked(s["author"], s.get("url"))] or [{"kind": "手动", "author": "地偶雷达", "url": "", "at": e["sources"][0].get("at", ""), "delay": 0}]
    return e


load()
