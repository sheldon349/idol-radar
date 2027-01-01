"""SQLite 存储：原始来源、合并后的场次、候选主催。"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import threading
import zlib
from pathlib import Path

from . import hand
from .parser import PAIR, KNOWN, _ONLY_SP, _PLATFORM, _blank, at_hall, bare_venue, born, charged, clean_group, feted, is_other, norm_name, same_event, shop_url, showstart_id, stages, wing

CST = dt.timezone(dt.timedelta(hours=8))


def now() -> dt.datetime:
    """北京时间，不带时区信息。整个程序只用这一种时间。"""
    return dt.datetime.now(CST).replace(tzinfo=None, microsecond=0)


SCHEMA = """
CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, date TEXT, data TEXT, first_seen TEXT, updated TEXT);
CREATE INDEX IF NOT EXISTS events_date ON events(date);
CREATE TABLE IF NOT EXISTS groups(key TEXT PRIMARY KEY, name TEXT, n INTEGER);
CREATE TABLE IF NOT EXISTS candidates(key TEXT PRIMARY KEY, name TEXT, uid TEXT, n INTEGER, last TEXT);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""

MEND = json.loads(Path(__file__).with_name("mend.json").read_text("utf-8"))  # 原帖编号 → 「日期」或「日期 演出名里的字」→ 核对过的值；groups 是团名池里要有的
WATCHED = {"sale_at": "开票时间", "start": "开演时间", "open": "入场时间", "venue": "场地", "status": "状态"}


def hall(v: str) -> str:
    """场地名里去掉城市和「Livehouse、号馆、店」，好对上不同写法。"""
    return re.sub(r"livehouse|live|广州市?|号?馆|店", "", norm_name(v))


_TOWN = re.compile(rf"^(?:{'|'.join(sorted(KNOWN, key=len, reverse=True))})市?(?=.{{3}})")  # 「西安某某购物广场」「某某购物广场(某某路168号 五楼)」：前面的城市名写不写都是一处


def one_hall(a: str, b: str) -> bool:
    """两边都认得出是同一家场馆，b 没有多写明是哪家店、也没有写成另一个馆：「某路2-68号某城12F 聚一场8号馆」「聚一场8号馆(某城12F)」，「中大二号馆」「中大店」。"""
    place = lambda v: {"聚一场5号馆" if h == "又又中心" else h for h in stages(v)}  # 5号馆就在又又中心里
    x, y = place(a), place(b)
    if x != y or len(x) != 1:  # 「某某 5号馆(又又中心) (某路823号)」：括号里是商场和地址
        x, y = (place(re.sub(r"\([^()]*\)|（[^（）]*）", " ", v)) for v in (a, b))
    if len(x) != 1 or x != y or not at_hall(a, b):
        return False
    if (name := next(iter(x))).endswith("Livehouse"):  # 有好几家店、好几个馆的，只看是哪一个：「广州中大店(2号馆)」「中大二号馆」
        return wing(a).startswith(wing(b)) or bool(wing(a)) and wing(b).startswith(wing(a))
    m, n = ({re.sub(r"\s", "", h) for h in re.findall(r"\d+\s*号馆|[东南西北]\s*(?=场?馆|厅|区(?!域))|[\u4e00-\u9fff]{2}店", norm_name(v))} - {*re.findall(r"\d号馆", name)} for v in (a, b))
    return n <= m


def finer(a: str, b: str) -> bool:
    """b 说的是同一个地方，还写明了是哪家店、哪个馆。"""
    if (x := wing(a)) and x != (y := wing(b)) and y.startswith(x) and len(a) <= len(b):  # 「中大MAO」→「MAO Livehouse 中大二号馆」
        return True
    if not re.search(r"\d\s*号馆", a) and len({*re.findall(r"(\d)\s*号馆", b)}) == 1 and one_hall(a, b):  # 「又又中心(某路823号)」→「某路823号又又中心B1F 5号馆」
        return True
    return len(x := hall(a)) >= 2 and x in hall(b) and bool(re.search("店(?!区)|馆", b)) and not re.search("店|馆", a)


def rank(src: dict) -> int:
    """谁说的更准：主办方自己和秀动，高过转述。"""
    return 2 if src["kind"] in ("主催", "秀动") else 1


def fits(e: dict, k: str, v: str) -> bool:
    """团体只写自己几点上台。比开场晚一个多小时的，不是整场的开演时间。"""
    o, s = (v if k == "open" else e.get("open")), (v if k == "start" else e.get("start"))
    if k not in ("open", "start") or not o or not s:
        return True
    return 0 <= int(s[:2]) * 60 + int(s[3:5]) - int(o[:2]) * 60 - int(o[3:5]) <= 60


def redrawn(s: dict, new: dict) -> dict:
    """编辑微博时留着没换的图，仍算头一回看见的时候贴的：只改了文字，不算又发了一张新的时间表。"""
    at, had = new.get("pics_at") or s.get("pics_at") or "", s.get("kept") or {}
    kept = {p: t for p in new.get("pics") or () if p in (s.get("pics") or ()) and (t := had.get(p) or s.get("pics_at") or s.get("at") or "") < at}
    return {**new, "kept": kept} if "pics" in new and (kept or had) else new


def _mins(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:])


def unsaid(e: dict, said: list[str]) -> list[str]:
    """照行程补进来的团（met）里，正文没有写到的那些。"""
    have = {norm_name(clean_group(n)) for n in said}
    return [m for m in e.get("met") or () if norm_name(clean_group(m)) not in have]


def alone(events: list[dict]) -> set[int]:
    """有单独一条帖子（或购票页）的场次；几场堆在一起的预告不算。同一场演两天，写在一条里也算单独。"""
    names: dict[str, set] = {}
    for e in events:
        for s in e["sources"]:
            names.setdefault(s.get("url") or "", set()).add(norm_name(re.sub(r"情报(?:公开|解禁)|开催决定", "", e["title"])))
    return {e["id"] for e in events if not e.get("plan") and any(s.get("url") and len(names[s["url"]]) == 1 for s in e["sources"])}


def own_words(e: dict, src: dict) -> dict:
    """跟着原帖存的：正文里逐行写的时间表；主催这一条写的是哪些团；团体写的自己几点到几点（一小时以上，是专场）。"""
    long = src["kind"] == "团体" and e.get("start") and e.get("end") and _mins(e["end"]) - _mins(e["start"]) >= 60
    return {**({"rows": e["table"]} if e.get("table") else {}), **({"uni": e["uni"]} if e.get("uni") and src["kind"] in ("主催", "场地") else {}), **({"slot": [e["start"], e["end"]]} if long else {}), **({"for": [e["sale_at"], e["sale_for"]]} if e.get("sale_for") and e.get("sale_at") else {}), **({"bill": e["lineup"]} if src["kind"] == "主催" and len(e.get("lineup") or ()) > 2 else {})}


def swapped(was: list[str], now_: list[str]) -> tuple[set[str], list[str]]:
    """主催改了同一条帖子里的名单：(撤下的, 新添的)。只剩半截、少了一大半的，是没显示全，不算。"""
    a, b = [norm_name(n) for n in was], [norm_name(n) for n in now_]
    if not a or a[-1] not in b or len(b) < 0.6 * len(a):
        return set(), []
    return {*a} - {*b}, [n for n, k in zip(now_, b) if k not in a]


def shown(title: str) -> str:
    """给人看的名字：占着位、还没起名的，只写是谁办的、在哪；两头同一个小图标的去掉。"""
    return re.sub(PAIR, r"\2", re.sub(r"\s*[(（]名字待公布[)）]", "", title))


def opens(e: dict) -> tuple[str | None, list[list], bool]:
    """几点开票、还没开的有哪几批（[[几点, [票种]], …]，全都一起开的不用列）、是不是已经有票在卖。秀动页上每种票都写着几点开卖，没有的听帖子的。当天才卖的现场票不算。"""
    at, t = e.get("sale_at"), now().isoformat()[:16]
    early = [(x, n) for n, x in e.get("tix") or () if x[:10] < e["date"]]
    if not early:
        said = [s["for"][1] for s in e.get("sources") or () if s.get("for") and s["for"][0] == at and at > t]
        return at, [[at, said[:1]]] if said else [], False
    ahead = sorted({x for x, _ in early if x > t})
    if not ahead:
        return min(x for x, _ in early), [], True
    on = any(x <= t for x, _ in early)
    return ahead[0], [[x, [n for y, n in early if y == x]] for x in ahead] if on or ahead[1:] else [], on


def next_sale(e: dict) -> tuple[str | None, list[str]]:
    """接下来几点开票，开的是哪几种。"""
    at, some, _ = opens(e)
    return at, some[0][1] if some else []


def whole(e: dict) -> dict:
    """几点几分都写成 09:30 这样，看不懂的当没写。以前存坏的也改好。"""
    e.update({k: hand.clock(e[k]) for k in ("open", "start", "end") if e.get(k) is not None and not re.fullmatch(r"[0-2]\d:[0-5]\d", str(e[k]))})
    return e


def _bid(url: str | None) -> str:
    return (url or "").split("?")[0].rpartition("/")[2]


def _titler(e: dict) -> str | None:
    """这一场的名字是更正表里照哪条帖子写的。"""
    bids = [_bid(s.get("url")) for s in reversed(e.get("sources") or ())]
    return next((b for b in bids if any(when[:10] == e.get("date") and "title" in fix for when, fix in MEND.get(b, {}).items())), None)


def mend(e: dict) -> dict:
    """核对过的值直接写上：cut 是这天不来的团，drop 是认错过的那个值（以后换了别的值照收），fill 只补空着的，rows 是这条帖子的时间表，spots 是各组特典在哪，ends 是各组终特在哪，cam 是这一天能不能拍（帖子和海报说的是另一场的，写 []；见 pics.film）。演出名里写着生日的标「生诞」。"""
    off: set[str] = set()
    for s in e.get("sources") or ():
        book = MEND.get((s.get("url") or "").split("?")[0].rpartition("/")[2], {})
        if s.get("rows") and any(s["rows"] == fix.get("rows") for when, fix in book.items() if when[:10] != e.get("date")):
            s.pop("rows")  # 同一条帖子里另一天的表，带错了
        for when, fix in book.items():
            day, _, word = when.partition(" ")
            if day != e.get("date") or word not in e["title"]:
                continue
            fix = {k: v for k, v in fix.items() if k != "title"} if e.get("act") == "拼" or e["title"].endswith("拼盘演出（名字待公布）") else fix  # 名字是写给这个团自己那条预告的
            if e.get("namer") and e["namer"] != _bid(s.get("url")):  # 正式的名字是后来另一条帖子给的（见 _merge、absorb），手写的是预告那会儿的叫法
                fix = {k: v for k, v in fix.items() if k != "title"}
            if "名字待公布" in fix.get("title", "") and "名字待公布" not in e["title"] and not e.get("plan"):  # 手写的是占位时的叫法，正式的名字已经有了
                fix = {k: v for k, v in fix.items() if k != "title"}
            e.update({k: v for k, v in fix.items() if k not in ("cut", "drop", "fill", "rows", "spots", "ends", "uni", "cam", "tags", "add", "gone")}, **{k: v for k, v in fix.get("fill", {}).items() if not e.get(k)})
            if e.get("base") and (at := fix.get("city") or fix.get("fill", {}).get("city")):  # 城市核对过了，不再是照常驻的那座推断的
                e.update(city=at, base=None)
            if "rows" in fix:
                s["rows"] = fix["rows"]
            s.update({k: fix[k] for k in ("spots", "ends", "uni") if k in fix})
            e.update({k: None for k, v in fix.get("drop", {}).items() if e.get(k) == v})
            if cut := set(map(norm_name, fix.get("cut", ()))):
                e["lineup"], off = [n for n in e["lineup"] if norm_name(n) not in cut], off | cut
            e["tags"] = list(dict.fromkeys([*(e.get("tags") or []), *fix.get("tags", ())]))
    if e.get("came") and e.get("lineup"):  # 官号转发原帖说自己要来的（见 engine._comes）：原帖、更正表里都没写，也算在内
        e["lineup"] = [*e["lineup"], *(n for n in e["came"] if norm_name(n) not in {*off, *map(norm_name, e["lineup"])})]
    if (b := e.get("block")) and e.get("venue"):  # 来演的团都说换到了另一号楼（见 engine._rehoused），原帖没改
        e["venue"] = e["venue"].replace(*b)
    if e.get("open") and e.get("start") and e["open"] > e["start"] >= "06:00":  # 「17:45入场|16:00正式开演」：入场不会比开演晚，写错了的不摆出来
        e["open"] = None
    if born(e.get("title")) and "生诞" not in (e.get("tags") or []):
        e["tags"] = [*(e.get("tags") or []), "生诞"]
    return whole(e)


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.aside: set[int] = set()  # 数据坏了、先放一边的
        self.moved = lambda old, new, told, was=False: None  # 场次 old 并进 new（或删掉）时告诉外面
        self.notes: list[tuple[int, str, str]] = []  # 更正.txt 里没生效的：第几行、怎么回事、说过没有按哪几个字认
        self.used: set[str] = set()  # 库里的场次用着的、对上好几场的行
        self.afar: dict[int, dict] = {}  # 港澳台另外收来的场次
        with self.lock, self.db:
            self.db.executescript(SCHEMA)
            self.db.executescript("CREATE TEMP TABLE turn(n INTEGER); INSERT INTO turn VALUES(0);" + "".join(f"CREATE TEMP TRIGGER turn_{x} AFTER {x} ON main.events BEGIN UPDATE turn SET n=random(); END;" for x in ("INSERT", "UPDATE", "DELETE")))
        self.kept: tuple = (None, [])  # 见 view
        self.by_hand()
        self.mend_all()

    def mend_all(self) -> None:
        """更正表换了新的：已经在库里的场次也套一遍。"""
        if self.meta("mend-book") != (v := str(zlib.crc32(json.dumps(MEND, sort_keys=True).encode()))):
            for e in self.events(hidden=True):
                kept = [s for s in e["sources"] if not MEND.get((s.get("url") or "").split("?")[0].rpartition("/")[2], {}).get(e["date"], {}).get("gone")]
                if e["sources"] and not kept:  # 官方更正过，那天没有这一场
                    self.delete(e["id"])
                else:
                    self.patch(e["id"], **({"sources": kept} if len(kept) < len(e["sources"]) else {}))
            self.learn_groups(MEND.get("groups", []))
            self.meta("mend-book", v)

    def by_hand(self) -> None:
        """更正.txt 套到库里的场次上，去掉了的行恢复原样。每次开工套一遍，有新场次对得上时再套一遍。"""
        met, today = {*json.loads(self.meta("hand-met") or "[]")}, now().date().isoformat()  # met：以前对上过的行，那一场后来没有了也不用说
        days = json.loads(self.meta("hand-day") or "{}")
        if (seen := hand.anchor(days)) != days:
            self.meta("hand-day", json.dumps(seen, ensure_ascii=False))
        to = {l["key"]: f"{l['key']} → {l['new']['date']}" for l in hand.LINES if l["do"] == "改" and "date" in l["new"]}  # 改日期的行。改的时候日子还没过，过了以后照用
        stale = {k for k, tag in to.items() if tag[-10:] < today and tag not in met}
        with self.lock, self.db:
            was = {r["id"]: json.loads(r["data"]) for r in self.db.execute("SELECT id, data FROM events ORDER BY date, id").fetchall()}
            if hand.NAMES:
                hand.meet(self.faces([*was.values()]))
            rows = {i: hand.undo(e) for i, e in was.items()}
            keys = {l["key"] for l in hand.LINES}
            for i, (e, _) in list(rows.items()):
                whole(e)
                if len(left := [s for s in e["sources"] if s.get("hand", "") in ("", *keys)]) < len(e["sources"]):  # 补的那一行去掉了
                    e["sources"] = left
                    if not left:
                        del rows[i]
                        self.delete(i)
            (by, odd), late = hand.settle(rows, stale), []
            rows = {i: (e, {**by[i]}) for i, (e, _) in rows.items()}
            gone = {i for i, (e, keys_) in rows.items() if hand.wear(e, keys_).get("hide")}
            for l in hand.LINES:
                if l["do"] != "补" or any(l["key"] in keys_ for _, keys_ in rows.values()):
                    continue
                e = _blank(title=l["new"]["title"], date=l["date"], starred=False, told=True, sources=[{"kind": "手动", "author": "手动添加", "url": "", "at": now().isoformat(), "delay": 0, "hand": l["key"]}])
                i = next((i for i, (x, _) in rows.items() if i not in gone and not hand.added(x) and same_event(x, {**e, **l["new"]})), None)  # 已经有这一场的，只补空着的。分两行补的是两场
                if i is None:
                    if l["date"] < today:
                        late.append(l)
                        continue
                    i = self.db.execute("INSERT INTO events(id,date,data,first_seen,updated) VALUES(?,?,?,?,?)", (self._next(), l["date"], "{}", now().isoformat(), now().isoformat())).lastrowid
                    rows[i] = (mend(e), {})
                rows[i][1][l["key"]] = None
            by, odd = hand.settle(rows, stale)
            for i, (e, _) in rows.items():
                if (new := hand.wear(e, by[i])) != was.get(i):
                    self.db.execute("UPDATE events SET data=?, date=? WHERE id=?", (json.dumps(new, ensure_ascii=False), new["date"], i))
        late += [l for l in hand.LINES if l["key"] in stale]
        self.used = {k for ks in by.values() for k in ks} | {l["key"] for l, hits in odd if hits} | stale
        lost = {l["key"]: hits for l, hits in self._far()}
        odd = [(l, hits or lost[l["key"]]) for l, hits in odd if hits or l["key"] in lost]
        done = {k for ks in by.values() for k in ks} | {l["key"] for l in hand.LINES if l["do"] != "补"} - {l["key"] for l, _ in odd} - stale
        done |= {tag for k, tag in to.items() if k in done}
        self.notes = sorted([*((n, s, s) for n, s in hand.BAD), *((l["n"], hand.why(l, hits), f"{bool(hits)}{l['raw']}") for l, hits in odd if hits or l["key"] not in met),
                             *((l["n"], f"日期已经过去（{l['new'].get('date', l['date'])}）：{l['raw'][:40]}", f"False{l['raw']}") for l in late if l["key"] not in met or l["do"] == "改")])
        if (now_ := sorted((met | done) & {*keys, *to.values()})) != sorted(met):
            self.meta("hand-met", json.dumps(now_, ensure_ascii=False))

    def _far(self) -> list[tuple[dict, list[dict]]]:
        """港澳台另外收来的，在别处改（见 hand.over）：记着哪一行用在哪一场上、写上时是什么样。返回没认准的行。"""
        had = json.loads(self.meta("hand-far") or "{}")  # 场次编号 → 用着哪几行
        self.afar = {e["id"]: e for k in ("hub", "hk", "stall") for e in json.loads(self.meta(k) or "{}").get("events", ())} if hand.LINES else {}
        by, odd = hand.settle({i: (e, had.get(str(i), {})) for i, e in self.afar.items()})
        hand.FAR = {i: got for i, ks in by.items() if (got := {k: v for k, v in hand.undo(hand.wear(self.afar[i], ks))[1].items() if k not in self.used})}
        if (now_ := {str(i): x for i, x in hand.FAR.items()}) != had:
            self.meta("hand-far", json.dumps(now_, ensure_ascii=False))
        return odd

    def hand_news(self) -> list[tuple[int, str, str]]:
        """更正.txt 里写好以后，原帖自己又改了的（见 hand.news）。"""
        if not hand.LINES:
            return []
        far = [(e, hand.FAR[i]) for i, e in self.afar.items() if i in hand.FAR and e["date"] >= now().date().isoformat()]
        return sorted(x for raw, by in [*(hand.undo(e) for e in self.events() if e.get("hand")), *far] for x in hand.news(raw, by))

    def faces(self, rows: list[dict] | None = None) -> set[str]:
        """见过的团、主办、账号的名字，港澳台另外收来的也算。"""
        return hand.faces([*(self.events("", hidden=True) if rows is None else rows), *(e for k in ("hub", "hk", "stall") for e in json.loads(self.meta(k) or "{}").get("events", ()))])

    def day_of(self, e: dict, url: str = "", part: bool = False) -> str:
        """更正.txt 里写着的场次，网页上换了日子的：写着旧日子的帖子又读到了，按新日子算。那天同名的有几场，先看这条帖子（url）说的是哪场，再看开演时间；都分不出的，算还在那天的那一场。part：团体写的自己几点上台，不是整场的开演时间。写的是改期以前那天的，那时的时间、场地从 e 里拿掉。"""
        if not hand.LINES:
            return e["date"]
        with self.lock:
            rows = [json.loads(r["data"]) for r in self.db.execute("SELECT data FROM events WHERE date=? OR data LIKE '%\"hand\"%' ORDER BY id", (e["date"],)).fetchall()]
        urls, there, told = {url, e.get("url")} - {"", None}, [], {l["key"] for l in hand.LINES if l["do"] == "删" or "date" in l["new"]}
        for x in rows:
            old, by = hand.undo(x)
            mine, ago = bool(urls & {old.get("ticket_url"), *(s["url"] for s in old["sources"])}), None
            if e["date"] == old["date"] or not mine and (ago := next((was for k, was in by.items() if k in told and was and was["date"] == e["date"]), None)):  # 改过日期的、删掉的后来又改期了，别处还写着最早那天
                there.append(({**old, **(ago or {}), "date": e["date"], "plan": None}, x, mine, ago))
        there.sort(key=lambda t: (t[2], bool(e.get("start")) and t[0].get("start") == e["start"], not t[1].get("hide"), t[1]["date"] == e["date"]), reverse=True)
        plain, free = {**e, "plan": None}, lambda o: same_event({**o, "start": None}, plain)
        for old, x, mine, ago in there:
            if e.get("url") and mine or same_event(old, plain) or mine and old.get("day") == e.get("day") and free(old):  # 同一条帖子改了开演时间，还是那一场
                e.update(dict.fromkeys(("start", "open", "venue")) if ago else {})
                return x["date"]
        hosts = [x["date"] for old, x, *_ in there if part and (old.get("start") or "99") < e["start"] and free(old)]
        return hosts[0] if len(hosts) == 1 else e["date"]

    def tidy(self) -> None:
        """清掉半年前的去重记录并关库，存档不会越滚越大。"""
        with self.lock:
            with self.db:
                self.db.execute("DELETE FROM seen WHERE at<?", ((now() - dt.timedelta(days=180)).isoformat(),))
            self.db.execute("VACUUM")
            self.db.close()

    # ---- 去重
    def is_new(self, sid: str) -> bool:
        with self.lock, self.db:
            cur = self.db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (sid, now().isoformat()))
            return cur.rowcount == 1

    def met(self, post_id: str) -> bool:
        """这条帖子以前看过没有，哪一版都算。"""
        mid = post_id.rpartition(":")[0]
        with self.lock:
            return bool(mid) and self.db.execute("SELECT 1 FROM seen WHERE id>=? AND id<? LIMIT 1", (mid + ":", mid + ";")).fetchone() is not None

    def again(self, sid: str, since: str) -> bool:
        """看过，但那是 since 以前的事：规则改进后值得再看一遍，每条只给一次机会。"""
        with self.lock, self.db:
            return self.db.execute("UPDATE seen SET at=? WHERE id=? AND at<?", (now().isoformat(), sid, since)).rowcount == 1

    def forget(self, sid: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM seen WHERE id=?", (sid,))

    def spare(self, sid: str, n: int) -> bool:
        """失败了还要不要再试：每件事最多给 n 次。"""
        return any(self.is_new(f"{sid}#{i}") for i in range(n))

    def meta(self, k: str, v: str | None = None) -> str | None:
        with self.lock, self.db:
            if v is not None:
                self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
                return v
            r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
            return r["v"] if r else None

    def meta_keys(self, start: str) -> list[str]:
        with self.lock:
            return [r["k"] for r in self.db.execute("SELECT k FROM meta") if r["k"].startswith(start)]

    def drop_meta(self, keys: list[str]) -> None:
        with self.lock, self.db:
            self.db.executemany("DELETE FROM meta WHERE k=?", [(k,) for k in keys])

    # ---- 场次
    def upsert(self, e: dict, src: dict, into: int | None = None) -> tuple[str, list[str], dict]:
        """写入或合并。返回 (new|updated|same, 变化说明, 合并后的场次)。into：已知是哪一场的详情，直接并进去。"""
        stamp = now().isoformat()
        src = {**src, **own_words(e, src)}
        e = {k: v for k, v in mend({**e, "sources": [src]}).items() if k not in ("table", "sources", "sale_for", "uni")}
        with self.lock, self.db:
            rows = self.db.execute("SELECT * FROM events WHERE date=?", (self._right_date(e, src["url"]),)).fetchall()
            if all(r["id"] != into for r in rows):
                into = None  # 那一场刚被并进别的场次了，照常去对
            who = norm_name(src["author"])
            bare = {**e, "start": None, "open": None, "end": None}
            mine = {r["id"] for r in rows if src.get("slot") and (o := json.loads(r["data"])).get("start") in (None, src["slot"][0]) and any(s["kind"] == "团体" and s["author"] == src["author"] for s in o["sources"])}
            far = lambda o: abs(_mins(o["start"]) - _mins(e["start"])) if hand.added(o) and o.get("start") and e.get("start") else 0  # 手写补了昼夜两场的，给时间近的那场
            fit = lambda o: (bool(e.get("start")) and o.get("start") == e["start"], any(norm_name(n) == who for n in o["lineup"]), -far(o))
            for r in sorted(rows, key=lambda r: (not (o := json.loads(r["data"])).get("hide"), *fit(o)), reverse=True):  # 同名的有几场，先对开演时间一样的、阵容里有自己的；藏起来的最后
                shown_ = json.loads(r["data"])
                old, by = hand.undo(shown_)  # 帖子跟改之前的样子对
                # 同一条微博改了时间或场地，仍是同一场
                edited = (old["title"], old.get("day")) == (e["title"], e.get("day")) and any(x["url"] == src["url"] for x in old["sources"]) \
                    and not e.get("plan")  # 日程一条帖子里有很多场
                edited = edited or bool(old.get("redated") and old.get("detail_url") and old["detail_url"] == e.get("detail_url"))
                if mine and old.get("start") and _mins(src["slot"][0]) - _mins(old["start"]) >= 120 and r["id"] not in mine and (edited or r["id"] == into or same_event(old, bare)):
                    e, edited = bare, True  # 写在拼盘名下的几点到几点，说的是当天自己的专场（见 evenings）
                if (r["id"] == into) if into else (edited or same_event(old, e) or bool(by) and any(same_event({**x, "date": e["date"]}, e) for x in (old, shown_)) or hand.added(old) and not e.get("plan") and hand.meant(shown_, e)):
                    if hand.added(old):  # 手写补的，现在读到原帖了
                        old["title"] = e["title"]
                    if (b := old.get("block")) and e.get("venue"):
                        e = {**e, "venue": e["venue"].replace(*b)}
                    changes = self._merge(old, e, src, hand.fixed(shown_))
                    new = hand.wear(mend(old), by)
                    if old.get("open") and not new.get("open"):  # 入场跟手写的开演对不上，网页上空着
                        changes = [c for c in changes if not c.startswith("入场时间")]
                    self.db.execute("UPDATE events SET data=?, date=?, updated=? WHERE id=?",
                                    (json.dumps(new, ensure_ascii=False), new["date"], stamp, r["id"]))
                    state = "same" if new.get("hide") else "new" if shown_.get("hide") and not new.get("told") else "updated" if changes else "same"
                    return state, changes if state == "updated" else [], dict(new, id=r["id"], first_seen=r["first_seen"])
            data = hand.wear(dict(e, sources=[src], starred=False), {})
            cur = self.db.execute("INSERT INTO events(id,date,data,first_seen,updated) VALUES(?,?,?,?,?)",
                                  (self._next(), e["date"], json.dumps(data, ensure_ascii=False), stamp, stamp))
            if hand.near(data):
                self.by_hand()
                data = json.loads(self.db.execute("SELECT data FROM events WHERE id=?", (cur.lastrowid,)).fetchone()["data"])
            return "same" if data.get("hide") else "new", [], dict(data, id=cur.lastrowid, first_seen=stamp)

    @staticmethod
    def _merge(old: dict, new: dict, src: dict, fixed: set[str] = frozenset()) -> list[str]:
        """fixed：更正.txt 里改过的几项。原帖怎么写照样记着，网页上不变，就不说变更。"""
        changes, had = [], old["title"]
        kinds = {s["kind"] for s in old["sources"]}
        guest = src["kind"] == "团体" and any(s["kind"] == "主催" and s["author"] != src["author"] for s in old["sources"])  # 来演的团：主催写的时间、场地、状态，她们再发几条也改不了；说售罄了的照记
        same_author = not guest and src["author"] in {s["author"] for s in old["sources"]}
        late = any(s["author"] == src["author"] and s["url"] != src["url"] and (s.get("at") or "") > (src.get("at") or "") for s in old["sources"])  # 同一个人更早的帖子，反而后看到
        listed = showstart_id(old)
        bare = bool(kinds & {"主催", "团体"}) and not late and not old.get("plan") and not any(old.get(k) for k in ("start", "open", "venue"))
        rest = lambda t: re.sub(rf"(?i)^\W*{re.escape(clean_group(src['author']))}\W*", "", t).strip()
        plain = lambda t: bool(_ONLY_SP.fullmatch(rest(t))) and not re.search(r"\w{2}[ \t]+\w{2}", rest(t))  # 「甲团 莫莫生日SP」：只是先说一声，还不是这场叫什么
        named = same_author and plain(old["title"]) and not plain(new["title"]) and bool(new.get("start") or new.get("open")) and bool(new.get("venue"))
        if old.get("plan") and not new.get("plan"):  # 日程里先占位的，现在有名字了
            old.update(title=new["title"], venue=new.get("venue") or old.get("venue"), plan=None, **({"city": new.get("city"), "base": None} if old.get("base") else {}))  # 城市原来是照主催常驻的算的：听公告的
            changes.append("主催已官宣")
        elif not late and not listed and "title" not in fixed and kinds == {"团体"} and (src["kind"] == "主催" or same_author and (bare or named) and len(new.get("lineup") or ()) >= 3 and feted(old["title"], new["title"]) and not new.get("plan") and norm_name(new["title"]) != norm_name(old["title"])) and born(old["title"]) and any(new.get(k) for k in ("start", "open", "venue")):
            old["title"] = new["title"] + ("・毕业" if old["title"].endswith("・毕业") and "毕业" not in new["title"] else "")  # 团先发的生日预告，现在正式的公布了（自己办的，还是她们自己发）
            if not bare:  # 场地早就写了的，下面不会另说「地点已公布」
                changes.append("主催已官宣")
        elif not listed and "title" not in fixed and kinds == {src["kind"]} == {"团体"} and not same_author and _ONLY_SP.fullmatch(old["title"]) and not re.search(r"(?i)(?:生日|生[诞誕]|毕业)\s*sp$|^未命名|演出$", new["title"]) and not new.get("plan"):
            old["title"] = new["title"]  # 一个团只写了自己那一段「莫莫生日sp」，别的团写了整场叫什么
        elif not late and not listed and "title" not in fixed and kinds == {"揭示板"} and (src["kind"] == "主催" or src["kind"] == "团体" and ([norm_name(n) for n in old["lineup"]] == [norm_name(clean_group(src["author"]))] or not old["lineup"] and norm_name(new["title"]).startswith(norm_name(old["title"])))) and not new.get("plan") and norm_name(new["title"]) != norm_name(old["title"]) and len(norm_name(new["title"])) > len(norm_name(old["title"])):
            old["title"] = new["title"]  # 揭示板上只记了个大概「某团二周年om」，办这场的自己写了全名
        elif src["kind"] == "主催" and not late and "title" not in fixed and "名字待公布" in old["title"] and "名字待公布" not in new["title"] and not new["title"].endswith("演出"):
            old["title"] = new["title"]  # 早先当成正式发布收下的，名字这会儿才公布
            changes.append("主催已官宣")
        if old["title"] != had:
            old["namer"] = _bid(src["url"])
        for k, label in WATCHED.items():
            a, b = old.get(k), new.get(k)
            if k == "venue" and a and re.search(r"^(?:演出|活动)?(?:地址|地点|场地)$|票务|购票|秀动", a):
                a = old[k] = None  # 不是场地名
            if not b or a == b or late and a is not None:
                continue
            if a is None and k in ("start", "open", "venue"):
                if fits(old, k, b):
                    old[k] = b  # 补全资料，不算变更
                continue
            if k == "start" and src["kind"] in ("主催", "团体") and a == new.get("open") and old.get("open") in (None, a) and fits({"open": a}, k, b):
                old[k] = b  # 秀动填的是入场时间，开演时间听主催的
                continue
            if k in ("start", "open") and src["kind"] in ("主催", "秀动") and max(map(rank, old["sources"])) < 2:
                old[k] = b  # 主办方和秀动写的时间，比转述的准
                continue
            if k == "venue" and not same_author and finer(a or "", b):
                old[k] = b
                continue
            # 各家对同一场地、时间写法不同。只有原作者自己改了才算变更，否则会误报
            if a is not None and not same_author and k in ("start", "open", "venue", "sale_at"):
                continue
            if a is not None and k == "venue" and (x := _TOWN.sub("", hall(a))) and (y := _TOWN.sub("", hall(b))) and (y in x or x in y and (not re.search("店|馆", b) or norm_name(bare_venue(a)) == norm_name(bare_venue(b))) or one_hall(a, b) or (_PLATFORM.sub("", a).strip() == b.strip() or _PLATFORM.sub("", b).strip() == a.strip())):
                old[k] = max(a, b, key=lambda v: (len(wing(v)), len(v)))  # 一个地方的两种写法，不算变更，留写得细的（「某某会展中心 互动舞台」）；新写明是哪家店的照报
                continue
            if k == "sale_at" and b <= now().isoformat():
                old[k] = b  # 已经开票了，不用再说开票时间
                continue
            if k == "status" and (guest and (a or b != "soldout") or src["kind"] not in ("主催", "团体", "秀动") and not same_author):
                continue
            old[k] = b
            if k in fixed:
                continue
            was, shown = (x and x.replace("T", " ") if k == "sale_at" else x for x in (a, b))
            changes.append(f"{label}：{was} → {shown}" if a and k != "status" else f"{label}：" + ({"cancelled": "取消", "postponed": "延期或变更", "soldout": "售罄"}.get(b, b) if k == "status" else shown))
        if bare and (known := [n for n, ks in (("时间", ("start", "open")), ("地点", ("venue",))) if any(old.get(k) and k not in fixed for k in ks)]):
            changes.append("、".join(known) + "已公布")  # 官宣时两样都还没定的，定下来要说一声
        for k in ("city", "day", "part", "ticket_url", "ticket_hint", "shop", "approval", "on_sale", "detail_url", "detailed"):
            if k == "day" and re.search(r"day\s*\d", old["title"], re.I):
                continue  # 秀动的标题里已经带了 Day1
            listing = k == "ticket_url" and bool(new.get("on_sale")) and shop_url(new.get(k)) == "秀动" and shop_url(old.get(k)) == "微店"  # 微店里什么都卖，秀动有了这场的票页就用票页
            if new.get(k) and (not old.get(k) or listing or k == "ticket_url" and shop_url(new[k]) and not shop_url(old[k])):
                old[k] = new[k]
                if listing:
                    old["shop"] = "秀动"
                if k == "ticket_url" and not new.get("on_sale") and (shop := shop_url(new[k])):
                    old["shop"] = shop
                    if same_author or src["kind"] in ("主催", "团体", "场地"):
                        changes.append(f"购票链接：{shop}")
                if k == "approval" and "获批" not in kinds:
                    changes.append("已获得演出批文")
                if k == "on_sale" and not listed:  # 主催早就贴过这个链接的，不算新上架
                    changes.append("秀动上架")
        old["tags"] = list(dict.fromkeys([*(old.get("tags") or []), *(new.get("tags") or [])]))
        if any(c.startswith("开演") and "→" in c for c in changes):
            old["end"] = old["perk"] = None  # 时间改了，散场也要重新看
        if new.get("end") and (not old.get("end") or same_author or src["kind"] == "主催"):
            old["end"] = new["end"]
        if new.get("perk") and (src["kind"] == "主催" or src["kind"] == "团体" and not old.get("perk")):
            old["perk"] = new["perk"]
        sole = not late and src["kind"] in ("主催", "团体", "场地") and any(s["url"] == src["url"] for s in old["sources"]) and all(s["url"] == src["url"] or s["kind"] in ("揭示板", "秀动", "获批") for s in old["sources"])  # 只有这一条原帖，现在改过了
        had = [n for n in old["lineup"] if n not in (old.get("came") or ()) and n not in (old.get("met") or ())]  # 照行程猜的，不跟公布的比多少
        if old.get("met"):
            old["met"] = unsaid(old, new["lineup"])
        if len(new["lineup"]) > len(had) or sole and len(new["lineup"]) >= max(2, 0.6 * len(had)):
            old["lineup"] = new["lineup"]
        elif not late and src.get("bill") and (was := next((s.get("bill") for s in old["sources"] if s["url"] == src["url"]), None)) and any(less := swapped(was, src["bill"])):  # 名单里换了人：撤下的去掉，新来的添上
            old["lineup"] = [n for n in old["lineup"] if norm_name(n) not in less[0]]
            old["lineup"] += [n for n in less[1] if norm_name(n) not in {norm_name(x) for x in old["lineup"]}]
        if len(new["prices"]) > len(old["prices"]) or sole and new["prices"] and len(new["prices"]) == len(old["prices"]) or [p["name"] for p in new["prices"]] == [p["name"] for p in old["prices"]] == ["起售价"]:
            old["prices"] = new["prices"]
        if "免费" in old["tags"] and "tags" not in fixed and charged(old["prices"]):  # 起先写着不收门票，后来改成卖票；或者那句「无料入场」说的是同一条帖子里的另一场
            old["tags"].remove("免费")
        # 批文标题常是报批用名，官宣后换成官宣标题
        if kinds == {"获批"} and src["kind"] in ("主催", "团体", "揭示板", "微博"):
            old["title"] = new["title"]
            changes.insert(0, "主催已官宣")
        if all(s["url"] != src["url"] for s in old["sources"]):
            old["sources"].append(src)
        for s in old["sources"]:
            if s["url"] == src["url"] and src.get("pics"):
                s.pop("still", None)
                s.update(redrawn(s, {k: src[k] for k in ("pics", "pics_at", "still") if k in src}))  # 后来补发了时间表
            if s["url"] == src["url"]:
                s.update({k: src[k] for k in ("rows", "slot", "for", "cam", "dj", "one", "new", "host", "bill") if k in src})
        return changes + ["状态：照常"] * (new.get("status") != "cancelled" and Store._rejoin(old))

    @staticmethod
    def _rejoin(e: dict, more: list[dict] = ()) -> bool:
        """只凭一个团在评论里说来不了算的取消（off 里的 by，见 engine._called_off）：后来别家也写了这一场，那就只是她们不来。by 有第三项的，是看公告认她作主办（见 engine._runs）：后来有主催、场馆发了这一场，就是认错了。"""
        by, all_ = (e.get("off") or {}).get("by"), [*e["sources"], *more]
        if not by or e.get("status") != "cancelled" or not (any(s["kind"] in ("主催", "场地") and s["author"] != by[0] for s in all_) if by[2:] else len({s["author"] for s in all_}) > 1):
            return False
        e.update(status=None, off=None, **({} if by[2:] else {"out": {**(e.get("out") or {}), by[0]: by[1]}}))
        return True

    def evenings(self) -> None:
        """团体的行程帖把同一天的拼盘和自己的专场写在一起，几点到几点说的是专场：归到还没有时间的那场专场，不算到下午的拼盘头上。"""
        events = self.events()
        for own in events:
            if own.get("plan"):
                continue
            mine = {s["author"] for s in own["sources"] if s["kind"] == "团体"}
            for fes in events:
                slot = next((s["slot"] for s in fes["sources"] if s.get("slot") and s["author"] in mine), None)
                if slot and fes["id"] != own["id"] and fes["date"] == own["date"] and fes.get("start") and (not own.get("city") or own["city"] == fes.get("city")) and _mins(slot[0]) - _mins(fes["start"]) >= 120:
                    if not own.get("start") and not own.get("open"):
                        own.update(start=slot[0], end=slot[1])
                        self.patch(own["id"], start=slot[0], end=slot[1])
                    if own.get("start") == slot[0] and fes.get("end") == slot[1]:
                        self.patch(fes["id"], end=None)

    def absorb(self, a: dict, b: dict) -> dict:
        """早先分开存的两条其实是同一场：b 并进 a。手写的更正跟着过去。"""
        (a, by), (b, more), gone = hand.undo(a), hand.undo(b), b["id"]
        self.moved(b["id"], a["id"], bool(a.get("told")), bool(b.get("told")))
        for x, y in ((a, b), (b, a)):
            y.get("status") == "cancelled" and not (y.get("off") or {}).get("by") or self._rejoin(x, y["sources"])
        if max(map(rank, b["sources"])) > max(map(rank, a["sources"])) and (b.get("start") or b.get("open")):  # 开场和开演成对地换
            a, b = {**a, "start": b.get("start"), "open": b.get("open")}, {**b, "start": a.get("start"), "open": a.get("open")}
        for k in ("start", "open", "end", "perk", "venue", "city", "day", "sale_at", "status", "off", "ticket_url", "ticket_hint", "shop", "tt_note", "approval", "on_sale", "detail_url", "detailed"):
            if b.get(k) and not a.get(k) and fits(a, k, b[k]):
                a[k] = b[k]
        if a.get("met") or b.get("met"):  # 一边照行程猜的，另一边写着了
            a["met"] = list(dict.fromkeys(m for x, y in ((a, b), (b, a)) for m in unsaid(x, [n for n in y["lineup"] if n not in (y.get("met") or ())])))
        for k in ("lineup", "prices"):
            a[k] = max(a[k], b[k], key=len)
        a["tags"] = list(dict.fromkeys([*(a.get("tags") or []), *(b.get("tags") or [])]))
        for k in ("out", "old", "came"):
            if a.get(k) or b.get(k):
                a[k] = {**(b.get(k) or {}), **(a.get(k) or {})}
        if not a.get("namer") and _titler(b):  # 名字照 a 的，b 手写的叫法不带过来
            a["namer"] = _titler(a) or _bid(a["sources"][0]["url"] if a["sources"] else "")
        have = {s["url"] for s in a["sources"]}
        a["sources"] = a["sources"] + [s for s in b["sources"] if s["url"] not in have]
        if b.get("redated") and not a.get("redated"):  # 总表写错过日期的，记住它，免得又冒出来
            a.update(redated=True, detail_url=b.get("detail_url"), astray=b.get("astray"))
        a["said"] = a.get("said") or b.get("said")
        a["starred"], a["told"] = bool(a.get("starred") or b.get("starred")), bool(a.get("told") or b.get("told"))
        a["was"] = [*(a.get("was") or []), *(b.get("was") or []), f"{b['id']}|{b['first_seen']}"]  # 网页上的收藏按这个认
        about = {k: a[k] for k in ("id", "first_seen", "updated") if k in a}
        with self.lock, self.db:
            r = self.db.execute("SELECT data FROM events WHERE id=?", (a["id"],)).fetchone()
            a = hand.wear(mend({**(hand.undo(json.loads(r["data"]))[0] if r else {}), **{k: v for k, v in a.items() if k not in about}}), {**more, **by})
            self.db.execute("UPDATE events SET data=?, date=? WHERE id=?", (json.dumps(a, ensure_ascii=False), a["date"], about["id"]))
        self.delete(gone)
        return {**a, **about}

    def events(self, since: str | None = None, hidden: bool = False) -> list[dict]:
        """今天起的场次；since 给空字符串是全部，连演完的也要。hidden：更正.txt 里删掉、屏蔽掉的也要。"""
        since = now().date().isoformat() if since is None else since
        with self.lock:
            rows = self.db.execute("SELECT * FROM events WHERE date>=? ORDER BY date, id", (since,)).fetchall()
        return [dict(e, id=r["id"], first_seen=r["first_seen"], updated=r["updated"]) for r in rows if r["id"] not in self.aside and (not (e := json.loads(r["data"])).get("hide") or hidden)]

    def view(self, since: str) -> list[dict]:
        """跟 events 一样，只看不改：场次没有动过，就还是上回取出来的那一份。"""
        with self.lock:
            key = self.db.execute("SELECT n FROM temp.turn").fetchone()[0], self.db.execute("PRAGMA data_version").fetchone()[0], *sorted(self.aside)
            if self.kept[0] != key:
                self.kept = key, self.events("")
            return [e for e in self.kept[1] if e["date"] >= since]

    def _right_date(self, e: dict, url: str = "") -> str:
        """总表写错过日期、已经按主催原帖改正的场次，总表再发一遍也不变回去。"""
        if (day := self.day_of(e, url)) != e["date"]:
            return day
        if e.get("detail_url"):
            for r in self.db.execute("SELECT date, data FROM events WHERE data LIKE '%\"redated\"%'").fetchall():
                if (x := json.loads(r["data"])).get("detail_url") == e["detail_url"] and e["date"] in (x.get("astray") or [e["date"]]):  # 同一个链接的另一天，是另一场
                    return r["date"]
        return e["date"]

    def redate(self, eid: int, date: str) -> None:
        with self.lock, self.db:
            r = self.db.execute("SELECT data FROM events WHERE id=?", (eid,)).fetchone()
            e = json.loads(r["data"]) if r else {}
            self.patch(eid, True, date=date, redated=True, astray=list(dict.fromkeys([*(e.get("astray") or []), hand.before(e, "date"), e.get("date")])))  # 以前写错的是哪几天

    def shape(self) -> int:
        """存档里的场次现在是什么样，变没变过看它。"""
        with self.lock:
            return hash(tuple(map(tuple, self.db.execute("SELECT id, data FROM events ORDER BY id"))))

    def patch(self, eid: int, post: bool = False, /, **kw) -> bool:
        """post：原帖自己改的，更正.txt 里写着的几项也照样记着。"""
        with self.lock, self.db:
            r = self.db.execute("SELECT data FROM events WHERE id=?", (eid,)).fetchone()
            if not r:
                return False
            e = json.loads(r["data"])
            old, by = hand.undo(e)
            e = hand.wear(mend({**old, **(kw if post else hand.rest(e, kw))}), by)
            self.db.execute("UPDATE events SET data=?, date=? WHERE id=?", (json.dumps(e, ensure_ascii=False), e["date"], eid))  # 日期也可能改过
            return True

    def _next(self) -> int:
        """新场次的编号。删掉、并走的那几个不再给别的场次用：发出去的推送链接、网页记着的曾用编号（was）都按它找。"""
        used = self.db.execute("SELECT v FROM meta WHERE k='last-id'").fetchone()
        return max(self.db.execute("SELECT coalesce(max(id),0) m FROM events").fetchone()["m"], int(used["v"]) if used else 0) + 1

    def delete(self, eid: int) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES('last-id',?)", (str(max(eid, self._next() - 1)),))
            self.db.execute("DELETE FROM events WHERE id=?", (eid,))
            self.db.execute("DELETE FROM meta WHERE k IN (?,?,?)", (f"tt:{eid}", f"bill:{eid}", f"mall:{eid}"))
        self.moved(eid, None, False)

    # ---- 团体名册与候选主催：从看到的阵容、转发、@ 里自动积累
    def learn_groups(self, names: list[str]) -> None:
        with self.lock, self.db:
            for n in names:
                self.db.execute("INSERT INTO groups VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET n=n+1", (norm_name(n), n))

    def forget_groups(self, keys: set[str]) -> None:
        with self.lock, self.db:
            self.db.executemany("DELETE FROM groups WHERE key=?", [(k,) for k in keys])

    def groups(self) -> set[str]:
        with self.lock:
            return {r["key"] for r in self.db.execute("SELECT key FROM groups") if len(r["key"]) >= 2}

    def names(self) -> list[str]:
        """认得的团体，写法照常见的。"""
        with self.lock:
            return [r["name"] for r in self.db.execute("SELECT name FROM groups WHERE n>1") if len(r["name"]) >= 3]

    def told_by(self, url: str) -> int:
        """这条帖子一共说了几场。"""
        with self.lock:
            return self.db.execute("SELECT count(*) FROM events WHERE instr(data, ?)", (json.dumps(url),)).fetchone()[0]

    def counts(self) -> dict[str, int]:
        """每个团名见过几次。"""
        with self.lock:
            return {r["name"]: r["n"] for r in self.db.execute("SELECT name, n FROM groups")}

    def suggest(self, name: str, uid: str | None) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO candidates VALUES(?,?,?,1,?) ON CONFLICT(key) DO UPDATE SET n=n+1, "
                            "uid=COALESCE(excluded.uid, uid), last=excluded.last",
                            (norm_name(name), name, uid, now().isoformat()))

    def candidates(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM candidates ORDER BY n DESC, last DESC LIMIT 60") if not is_other(r["name"]) and not hand.blocked(r["name"])]
