"""台湾的场次：读「地下偶像資訊站」公开的资料接口，每场都有主办公告、时间表和成员。

接口每几小时整理一次，写着最后整理的时间；时间没变就不重读。只收核对过的团体和主办（hub.json）的场次。"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlparse

from . import hand, hk
from .parser import born, is_other, is_overground, nippon, norm_name, same_event
from .pics import cover, last
from .sources import http, showstart_id
from .store import Store, now

log = logging.getLogger("radar")
API = "https://idolinfohub.com/api/v1/"
IMG = "https://images.idolinfohub.com/"
ART = (IMG, hk.IMG, hk.PIC, "https://s2.showstart.com/", "https://pub-bc531d59e5894c35a8a8caa51b94ab24.r2.dev/", "https://static.accupass.com/", "https://cdn.peraichi.com/")  # 海报从这几处取：都是主办自己放上去的
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; idol-calendar)", "Accept": "application/json"}
WAY = 3  # 读法改了就加一，资料站没更新也重读一遍
FIRST = 900000  # 编号从这里开始，和别处来的场次错开
CUR = {"NTD": "NT$", "TWD": "NT$", "HKD": "HK$", "MOP": "MOP$", "JPY": "JP¥"}
SHOPS = {"kktix.cc": "KKTIX", "kktix.com": "KKTIX", "tickets.funone.io": "FunOne", "tiget.net": "TIGET", "accupass.com": "ACCUPASS",
         "indievox.com": "iNDIEVOX", "go.fansi.me": "Fansi GO", "ticketplus.com.tw": "遠大售票", "tixcraft.com": "拓元售票", "ticket.com.tw": "年代售票", "ibon.com.tw": "ibon"}
_TOWNS = frozenset("台北 臺北 新北 基隆 桃园 桃園 新竹 苗栗 台中 臺中 彰化 南投 云林 雲林 嘉义 嘉義 台南 臺南 高雄 屏东 屏東 宜兰 宜蘭 花莲 花蓮 台东 臺東 澎湖 金门 金門".split())
_CITY = (("新北", "新北"), ("臺北|台北", "台北"), ("臺中|台中", "台中"), ("臺南|台南", "台南"), ("高雄", "高雄"), ("桃園|桃园", "桃园"), ("新竹", "新竹"), ("香港|九龍|九龙|新界", "香港"), ("澳門|澳门", "澳门"))


def _json(path: str) -> dict:
    _, body = http(API + path, AGENT, timeout=15)
    return json.loads(body)


def city_of(address: str) -> str | None:
    return next((c for p, c in _CITY if re.search(p, address or "")), None)


def _mins(t: str | None, day: str) -> int | None:
    """「2026-12-27T11:20:00」是当天的第几分钟；过了零点的接着往上数。"""
    if not (m := re.match(r"(\d{4}-\d\d-\d\d)T(\d{1,2}):(\d\d)", t or "")):  # 也有写成「2026-11-07T9:30:00」的
        return None
    return int(m[2]) * 60 + int(m[3]) + 1440 * (dt.date.fromisoformat(m[1]) - dt.date.fromisoformat(day)).days


def _clock(m: int | None) -> str | None:
    return None if m is None else f"{m // 60:02d}:{m % 60:02d}"


def shop_of(url: str | None) -> str | None:
    host = urlparse(url or "").netloc.lower()
    return next((n for h, n in SHOPS.items() if host == h or host.endswith("." + h)), None)


def spot(v: dict) -> list | None:
    """地图嵌入地址里带着经纬度。那是画面的中心：缩得很远的（!1d 是画面的跨度）中心离场馆能有几公里，不能用，留着地址去找。"""
    m = re.search(r"(?:!1d([\d.]+))?!2d(-?\d+\.\d+)!3d(-?\d+\.\d+)", v.get("embedUrl") or "")
    if not m:
        return None
    at = [None, None] if m[1] and float(m[1]) > 9000 else [round(float(m[3]), 6), round(float(m[2]), 6)]
    return [*at, v["name"], v.get("address") or v["name"]] if at[0] or v.get("address") else None


_SMALL = str.maketrans("ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀꜱᴛᴜᴠᴡʏᴢ", "ABCDEFGHIJKLMNOPRSTUVWYZ")  # 花体小号大写，写成平常的字母
_SMALL |= dict.fromkeys(map(ord, "ʚɞ"), None)


def region(city: str | None) -> str | None:
    """台湾各地的场次归到「台湾」一处。"""
    return "台湾" if city in _TOWNS else city


def gather(e: dict) -> dict:
    """合到「台湾」以后，原来是哪个城市写在场地前面。日本的也写上在哪座城市。"""
    if e.get("city") == "日本":
        return {**e, "venue": nippon(e.get("venue")) or None}
    if (c := e.get("city") or e.get("home")) not in _TOWNS:
        return e
    if not e.get("city"):
        return {**e, "home": "台湾"}
    v = e.get("venue") or ""
    return {**e, "city": "台湾", "venue": v if v.startswith(c) else f"{c} {v}".strip()}


def capitals(s: str) -> str:
    """花体的小号大写写成平常的字母。这种字体没有 X，夹在中间的是普通的 x。"""
    return re.sub(r"(?<=[ᴀ-ᴢꜰꜱɪɴʀ])x+", lambda m: m[0].upper(), s).translate(_SMALL)


def tidy_name(s: str, team: bool = False) -> str:
    """「七瀬円香🌧️12/26生誕祭@某处」→「七瀬円香」。团名里的符号是名字的一部分，只去掉两头的装饰。"""
    s = "".join(c for c in capitals(unicodedata.normalize("NFKC", s)) if unicodedata.category(c) not in ("Mn", "Me", "Cf")).strip(" @")
    if not team:
        if re.fullmatch(r"[\w ]*\w。", s):  # 「し。」：句号是名字的一部分
            return s
        s = re.split(r"\s*(?:[@【↝→]|\d{1,2}/\d{1,2}|20\d\d[./年])", s)[0] or s
        a, _, b = re.sub(r"[^\w\s.·・\-&!?'’ー〜~+]|[\u0530-\u0e00\u0e80-\u10ff\u1200-\u1c7f\ua000-\uabff\U00013000-\U0001342f]", "\0", s).strip("\0 +").partition("\0")
        s = a if re.search(r"\d", b) else f"{a} {b}"
    s = re.sub(r"[\0\s]+", " ", s)
    ends = lambda c: unicodedata.category(c)[0] in "SCMZ" and c not in "+°" or "\u1200" <= c <= "\u1cff" or "\U00016800" <= c <= "\U00016a3f"
    while s and ends(s[0]):
        s = s[1:]
    while s and (ends(s[-1]) or s[-1] == "." and s[-2:-1] in ("", " ")):
        s = s[:-1]
    return s


_AT = r"(\d{1,2})/(\d{1,2})(?:\s*[(（].[)）])?\s*(\d{1,2}:\d\d)?"
_TILL = re.compile(rf"[，,、・\s]*(?:(?:預|预)[購购售]|[販贩發发][售賣卖]|開賣|开卖)?(?:期間|期间|時間|时间)?\s*[:：]?\s*(?:{_AT}\s*[~～〜\-–—－至]+\s*{_AT}|{_AT}\s*(?:截止|為止|为止|まで))")


def window(name: str, day: str) -> tuple[str, dict]:
    """票名里写着的「預購 12/15 19:00～12/28 23:59」：(去掉这一段的票名, 从几时卖到几时)。「1/10－1/11 兩日票」说的是演出那几天，不算。"""
    m = _TILL.search(name)
    if not m or re.search(r"[兩两二2]日|通票|套票|通し", name):
        return name, {}

    def at(mo: str, d: str, t: str | None, none: str) -> str:
        s = f"{int(mo):02d}-{int(d):02d}"
        return f"{int(day[:4]) - (s > day[5:])}-{s}T{(t or none).zfill(5)}"
    start, end = at(*m.group(1, 2, 3), "00:00") if m[1] else "", at(*m.group(*((4, 5, 6) if m[1] else (7, 8, 9))), "23:59")
    if start > end or (dt.date.fromisoformat(day) - dt.date.fromisoformat(end[:10])).days > 150 or start[:10] == day:
        return name, {}
    return re.sub(r"[(（]\s*[)）]", "", name[:m.start()] + name[m.end():]).strip(), {"from": start, "to": end}


def link(x: dict) -> str:
    return next((u for k in ("instagram", "twitter", "x", "threads", "facebook", "youtube") if (u := (x.get("social") or {}).get(k) or "").startswith("https://")), "")


class Hub:
    """资料站的一份副本，放在 store 的 meta 里：hub 是整理好的场次，hub-id 是编号，hub-who 是各团和成员的主页、头像。"""

    def __init__(self, store: Store, folder: Path | None = None, book: Path = Path(__file__).with_name("hub.json")):
        self.store, self.dir, self.more = store, folder, set()
        b = json.loads(book.read_text("utf-8"))
        self.hosts, self.groups, self.no = set(b["hosts"]), set(b["groups"]), set(b["no"])
        self.stars, self.extra = b.get("stars", {}), b.get("extra", {})  # 成员的微博和代表色；没有微博账号的成员
        self.move: dict[str, str] = {}  # 在微博也有主页、成员照资料站列的团：原来的主页 → 微博

    def name(self, p: dict) -> str:
        return tidy_name(p["name"], p.get("slug") in self.groups) or p["name"]

    def _load(self, key: str) -> dict:
        return json.loads(self.store.meta(key) or "{}")

    def _save(self, key: str, x: dict) -> None:
        self.store.meta(key, json.dumps(x, ensure_ascii=False, separators=(",", ":")))

    def ours(self, e: dict) -> bool:
        """主办核对过，或者出演的团有三分之一核对过。"""
        who = people(e)
        slugs = {p["slug"] for p in who}
        if slugs & self.no and len(who) < 3 or is_other(names=[p["name"] for p in who], title=e["title"]) or is_overground(e["title"]):
            return False
        return e.get("hostSlug") in self.hosts or sum(s in self.groups for s in slugs) * 3 >= max(1, len(who))

    def refresh(self, seconds: float = 40) -> int:
        """读一遍。返回有几场是新的或者变了。读不完的，下次接着读。"""
        stop, had = time.time() + seconds, self._load("hub")
        if (made := f"{_json('index.json')['generatedAt']}/{WAY}") != had.get("made"):
            old, today, out, whole = {x["slug"]: x for x in had.get("events", [])}, (now() - dt.timedelta(days=1)).date().isoformat(), [], True
            rows = [x for x in _json("events.json")["items"] if x["date"] >= today]
            places, hosts = ({x["slug"]: x for x in _json(f"{k}.json")["items"]} for k in ("venues", "hosts"))
            nums, born = self._load("hub-id"), (now() - dt.timedelta(days=0 if had else 2)).isoformat(timespec="seconds")  # 第一次整张导入的，不算新增
            for x in rows:
                try:
                    if time.time() > stop:
                        raise TimeoutError
                    d = _json(f"events/{x['slug']}.json")
                    e = self.event(d, places, hosts) if self.ours(d) else None
                except Exception as ex:
                    log.warning("台湾场次没读到：%s", type(ex).__name__)
                    whole, out = False, out + ([old[x["slug"]]] if x["slug"] in old else [])
                    continue
                if e:
                    nums.setdefault(x["slug"], FIRST + len(nums))
                    out.append({**e, "slug": x["slug"], "id": nums[x["slug"]], "first_seen": old[x["slug"]]["first_seen"] if x["slug"] in old else born})
            self._save("hub-id", nums)
            self._save("hub", {"made": made if whole else "", "events": out})
            n = sum(old.get(e["slug"]) != e for e in out)
        else:
            out, n = had["events"], 0
        desk = hk.Desk(self.store)
        also = {s: s for e in self.store.events(now().date().isoformat()) if e.get("city") in ("香港", "澳门") for x in e["lineup"] if (s := desk.team(x)[1])}  # 微博上先看到的香港场次
        self.meet([*out, *self.near(), {"slugs": also}], stop)
        return n

    def near(self) -> list[dict]:
        """香港的场次（hk.py）和台湾售票页上的场次（stall.py），团体和成员的资料同样从这里取。"""
        return self._load("hk").get("events", []) + self._load("stall").get("events", [])

    def all(self) -> list[dict]:
        return self._load("hub").get("events", []) + self.near()

    def meet(self, events: list[dict], stop: float) -> None:
        """各团和成员的主页、头像。一周看一次有没有换。"""
        who, fresh = self._load("hub-who"), lambda s: time.time() - who.get(s, {}).get("t", 0) < 7 * 86400 and "g" in who[s]
        todo = [s for e in events for s in e["slugs"].values()]
        for s in dict.fromkeys(todo):
            todo += who.get(s, {}).get("m", [])
        todo, n = [s for s in dict.fromkeys(todo) if not fresh(s)], 0
        while todo and time.time() < stop:
            s = todo.pop(0)
            try:
                d = _json(f"performers/{s}.json")
            except Exception as ex:
                log.warning("台湾团体没读到：%s", type(ex).__name__)
                who[s] = {"g": 0, **who.get(s, {}), "t": int(time.time()) - 6 * 86400}
                continue
            m = [x["slug"] for x in d.get("members") or [] if isinstance(x, dict) and x.get("slug")]
            who[s] = {"n": tidy_name(d["name"], d.get("type") == "group"), "u": link(d), "f": d.get("avatarImage") or "", "t": int(time.time()), "g": int(d.get("type") == "group"), **({"m": m} if m else {}), **({"no": 1} if d.get("archived") else {})}
            todo += [x for x in m if not fresh(x) and x not in todo]
            n += 1
        if n:
            self._save("hub-who", who)

    def event(self, d: dict, places: dict, hosts: dict) -> dict:
        day, v = d["date"], next((places[s] for s in d.get("venueSlugs") or [] if s in places), {})
        a, o, said = _mins(d.get("start"), day), _mins(d.get("doors"), day), d.get("announcements") or {}
        page = f"https://idolinfohub.com/events/{d['slug']}"
        url = next((said[k] for k in ("instagram", "facebook", "x", "twitter", "threads") if (said.get(k) or "").startswith("https://")), page)
        prices, buy = [], None
        for t in d.get("tickets") or []:
            buy = buy or t.get("url")
            try:
                p = float(t.get("price"))
            except (TypeError, ValueError):
                continue
            name, when = window((t.get("label") or "票价").strip(), day)
            few = re.search(r"[共限]量?\s*\d+\s*[位名席組组張张]", name)  # 「共10位」要留着
            if len(name) > 16:
                name = (re.sub(r"[(（][^)）]*[)）]?", "", name).strip() or name) + (f"（{few[0]}）" if few else "")
            prices.append({"name": name, "price": int(p) if p == int(p) else p, "cur": CUR.get((t.get("currency") or "").upper(), "NT$"), **when})
        rows, perks = [], []
        for s in d.get("schedule") or []:
            x, z = _mins(s.get("startTime"), day), _mins(s.get("endTime"), day)
            names = [self.name(p) for p in s.get("performers") or []]
            if x is None:
                continue
            if s.get("type") != "performance" or not names:
                rows += [{"a": x, "b": z, "n": s["label"], "rest": 1}] if s.get("label") and z else []
                continue
            m = s.get("meetAndGreet") or {}
            pa, pb = _mins(m.get("startTime"), day), _mins(m.get("endTime"), day)
            perks += [pb] if pb else []
            rows.append({"a": x, **({"b": z} if z else {}), "n": " × ".join(names), **({"pa": pa, "pb": pb} if pa is not None and pb else {}), **({"p": area(m["area"])} if m.get("area") else {})})
        acts, who = [r for r in rows if not r.get("rest")], people(d)
        shop = shop_of(buy)
        src = lambda kind, name, u: {"kind": kind, "author": name, "url": u, "at": "", "delay": 0}
        return {"title": unicodedata.normalize("NFC", d["title"]).strip(), "day": m[0].upper() if (m := re.match(r"(?i)(?:day|night|第?[一二三四]部|[昼夜晝]の?部?)(?![a-z])", d.get("subtitle") or "")) else None, "date": day, "open": _clock(o), "start": _clock(o if a is None else a), "end": None, "city": city_of(v.get("address")) or "台湾",
                "venue": v.get("name"), "spot": spot(v), "prices": prices, "lineup": list(dict.fromkeys(map(self.name, who))), "sale_at": None, "on_sale": bool(prices), "ticket_url": buy, "ticket_hint": None,
                "shop": shop, "sell": int(bool(buy and shop)), "status": "cancelled" if d.get("cancelled") else None, "tags": ["免费"] * bool(prices and not any(p["price"] for p in prices)) + ["生诞"] * born(d.get("subtitle") or ""), "detail_url": None,
                "sources": [src("主催", hosts.get(d.get("hostSlug") or "", {}).get("name") or "主办", url), src("资料", "地下偶像資訊站", page)], "starred": False,
                "poster": d.get("bannerImage") or "", "card": d.get("bannerImageWebp") or d.get("bannerImage") or "", "slugs": {self.name(p): p["slug"] for p in who if p["slug"]},
                **({"tt": [{"pic": None, "rows": sorted(rows, key=lambda r: r["a"]), "said": 1}], **last([{"rows": rows}])} if len(acts) > 1 else {}), **({"perk": _clock(max(perks) % 1440)} if perks else {})}

    # ---- 海报和头像
    def crew(self, s: str, who: dict) -> list[str]:
        """这个团现在有谁；个人就是她自己。"""
        x = who.get(s, {})
        return [m for m in x.get("m", [] if x.get("g") else [s]) if m in who and not who[m].get("no")]

    def posters(self, seconds: float = 20) -> int:
        """还没有的海报和头像取回来，过期的海报删掉。"""
        events, who, stop = self.all(), self._load("hub-who"), time.time() + seconds
        want = {f"{pid(e)}.{x}": u for e in [*events, *self.sold()] for x, u in (("jpg", e["card"]), ("webp", e["poster"])) if u.startswith(ART)}  # 小图放列表，大图放详情
        want |= {f"a_{face(who[m])}.jpg": who[m]["f"] for e in events for s in e["slugs"].values() for m in self.crew(s, who) if face(who[m])}
        for f in [*self.dir.glob("t_*"), *self.dir.glob("a_tw*")]:
            if f.name not in want:
                f.unlink()

        few = threading.BoundedSemaphore(3)  # 香港的商店是个小网站，一次最多取 3 张

        def one(x: tuple[str, str]) -> int:
            if time.time() > stop:
                return 0
            try:
                with few if x[1].startswith(hk.PIC) else nullcontext():
                    _, body = http(x[1], {"User-Agent": AGENT["User-Agent"]}, timeout=15)
                if len(body) < 9_000_000 and (body[:3] == b"\xff\xd8\xff" or body[:4] == b"RIFF" or body[:4] == b"\x89PNG"):
                    (self.dir / x[0]).write_bytes(body)
                    return 1
            except Exception as ex:
                log.warning("图片没取到：%s", type(ex).__name__)
            return 0
        with ThreadPoolExecutor(6) as pool:
            return sum(pool.map(one, [x for x in want.items() if not (self.dir / x[0]).exists()]))

    def tints(self, python: str, version: int) -> None:
        """取主色，顺便把太大的图缩小。"""
        heavy = lambda p: any((f := self.dir / f"{p}.{x}").exists() and f.stat().st_size > n for x, n in (("jpg", 300_000), ("webp", 1_500_000)))
        todo = list(dict.fromkeys(p for e in [*self.all(), *self.sold()] if (p := pid(e)) and (self.dir / f"{p}.jpg").exists() and (heavy(p) or json.loads(self.store.meta(f"pic-tint:{p}") or "{}").get("v") != version)))
        if not todo:
            return
        r = subprocess.run([python, "-I", str(Path(__file__).with_name("tint.py")), str(self.dir.resolve()), *todo], capture_output=True, text=True, encoding="utf-8", timeout=40,
                           env={"HOME": tempfile.gettempdir(), "PYTHONIOENCODING": "utf-8"})
        for x in map(json.loads, r.stdout.splitlines()):
            self.store.meta(f"pic-tint:{x['pid']}", json.dumps({"v": version, "tint": x["tint"]}))

    # ---- 售票页上的海报
    def sold(self) -> list[dict]:
        """帖子里没有海报的场次，用秀动页上的那张。"""
        return [x for e in self.store.events((now() - dt.timedelta(days=1)).date().isoformat()) if not cover(e, self.store) and (x := ticket_art(e, self.store))]

    def flyer(self, e: dict) -> dict:
        return self.look(x) if (x := ticket_art(e, self.store)) else {}

    def look(self, e: dict) -> dict:
        """网页上用的封面：图号、有没有大图、主色。"""
        p = pid(e)
        if not p or not self.dir or not (self.dir / f"{p}.jpg").exists():
            return {}
        tint = json.loads(self.store.meta(f"pic-tint:{p}") or "{}").get("tint")
        return {"pic": p, **({"big": 1} if (self.dir / f"{p}.webp").exists() else {}), **({"tint": tint} if tint else {})}

    # ---- 放上网页
    def events(self, rows: list[dict]) -> list[dict]:
        """网页要的样子。微博上已经收过的同一场不重复放。rows：别处来的场次。"""
        rows = [*rows, *(hand.undo(e)[0] for e in self.store.events("", hidden=True) if e.get("hand") or e.get("hide"))]  # 手写删掉、改掉的，原来是哪一场也要对
        have, who = {(e["date"], x) for e in rows for x in (norm_name(e["title"]), (e.get("city"), e.get("start")))}, self._load("hub-who")
        out = []
        for e in self._load("hub").get("events", []):
            if {(e["date"], norm_name(e["title"])), (e["date"], (e["city"], e["start"]))} & have:
                continue
            if any(p.get("to") for p in e.get("prices") or ()):
                t = hk.today(e)
                e = {**t, "sell": e["sell"] and t["sell"]}
            out.append({**{k: v for k, v in e.items() if k not in ("slug", "slugs", "poster", "card")}, "who": {n: who[s]["u"] for n, s in e["slugs"].items() if who.get(s, {}).get("u")},
                        **self.look(e)})
        seen = [*rows, *out]
        for e in map(hk.today, self.near()):
            if not any(same_event(e, r) for r in seen):
                out.append({**{k: v for k, v in e.items() if k not in ("slug", "slugs", "poster", "card", "ig", "live")}, "who": e["ig"] | {n: who[s]["u"] for n, s in e["slugs"].items() if who.get(s, {}).get("u")}, **self.look(e)})
        return hand.over(out, self.store.used)

    def fill(self, events: list[dict]) -> list[dict]:
        """微博上先看到、又核对过的场次：缺的海报、购票入口、票价的截止时间和阵容补上。票价和主办写的不一样，就照主办的。"""
        near, out = self.near(), []
        for e in events:
            if e.get("city") == "香港" and re.search(r"(?i)chamame|茶豆", e.get("venue") or ""):
                e = {**e, "venue": hk.ROOM}
            r = next((r for r in near if "who" not in e and same_event(r, e)), None)
            if not r:
                out.append(e)
                continue
            t, new, off = hk.today(r), {}, {norm_name(n) for n in e.get("out") or []}
            if not e.get("ticket_url") and t["ticket_url"]:
                new = {k: t[k] for k in ("ticket_url", "shop", "sell")} | {"ticket_hint": e.get("ticket_hint") or t["ticket_hint"]}
                if not e["prices"] or {p["price"] for p in e["prices"]} == {p["price"] for p in r["prices"]}:
                    new |= {k: t[k] for k in ("prices", "on_sale", "sale_at")}
            book = [n for n in r["lineup"] if norm_name(n) not in off]
            out.append({**e, **({} if e.get("pic") else self.look(r)), **new, "lineup": book + [n for n in e["lineup"] if norm_name(n) not in {norm_name(x) for x in book}]})
        return out

    def adopt(self, events: list[dict], homes: dict[str, str], known: dict) -> None:
        """微博上先看到的香港场次：在微博没有成员资料的团，照整理好的名册补上主页。资料站来的场次反过来：在微博有主页的，用微博的。"""
        who, desk = self._load("hub-who"), hk.Desk(self.store)
        for u, more in self.extra.items():
            if u in known:
                known[u]["m"] += [["", *m, 0] for m in more if m[0] not in {x[1] for x in known[u]["m"]}]
        for e in events:
            if "who" in e:
                old = e["who"]
                e["who"] = {**old, **{n: u for n in e["lineup"] if (u := homes.get(n)) in desk.weibo}}
                self.move |= {old[n]: u for n, u in e["who"].items() if old.get(n) not in (None, u) and not known.get(u, {}).get("m")}
                continue
            if e.get("city") not in ("香港", "澳门"):
                continue
            e["who"] = {}
            for n in dict.fromkeys([*e["lineup"], *(r["n"] for t in e.get("tt", []) for r in t["rows"] if not r.get("rest"))]):
                _, slug, ig = desk.team(n)
                mine, old = homes.get(n), who.get(slug, {}).get("u")
                if mine in desk.weibo and old and not known.get(mine, {}).get("m"):
                    self.move[old] = mine
                if u := mine if mine in desk.weibo or known.get(mine, {}).get("m") else old or ig and f"https://www.instagram.com/{ig}/" or mine:
                    e["who"][n] = u
                    self.more |= {slug} - {""}

    def cast(self, events: list[dict]) -> dict:
        """各团成员，和微博那边一样的格式：[主页, 名字, 罗马字, 颜色, 头像, 队]。"""
        who, out = self._load("hub-who"), {}
        mine = {u for e in events for u in (e.get("who") or {}).values()}
        for slugs in [*(e["slugs"].values() for e in self.all()), self.more]:
            for s in slugs:
                if (u := self.move.get(x := who.get(s, {}).get("u"), x)) in mine and (crew := self.crew(s, who)):
                    out[u] = {"m": [[(x := self.stars.get(m, ("", "")))[0] or who[m]["u"] or u, who[m]["n"], "", x[1] if len(x) < 3 or x[2] == s else "", p if (p := face(who[m])) and self.dir and (self.dir / f"a_{p}.jpg").exists() else "", ""] for m in crew]}
        return out


def face(x: dict) -> str:
    return "tw" + hashlib.sha1(x["f"].encode()).hexdigest()[:16] if x.get("f", "").startswith(IMG) else ""


def area(s: str) -> str:
    s = s.strip()
    return f"{s.upper()}区" if re.fullmatch(r"[A-Za-z]", s) else {"終演後": "终演后"}.get(s, s)


def people(e: dict) -> list[dict]:
    """出演的都有谁，按出演表的顺序。"""
    out = {}
    for x in [*(e.get("performers") or []), *(e.get("schedule") or [])]:
        for p in x.get("performers") or ([x] if x.get("name") else []):
            out.setdefault(p["name"], {"name": p["name"], "slug": p.get("slug") or ""})
    return list(out.values())


def ticket_art(e: dict, store: Store) -> dict | None:
    """秀动页上的那张海报：小图放列表，大图放详情。"""
    u = json.loads(store.meta(f"sale:{showstart_id(e)}") or "{}").get("art")
    return {"card": f"{u}?imageMogr2/thumbnail/640x", "poster": f"{u}?imageMogr2/thumbnail/1280x"} if u else None


def pid(e: dict) -> str:
    return "t_" + hashlib.sha1(e["poster"].encode()).hexdigest()[:16] if e.get("poster") else ""
