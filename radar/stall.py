"""台湾的售票页：CutiVerse、ACCUPASS 活动页上公开的活动数据，再加上 hub.json 里核对过的几场。

「地下偶像資訊站」还没整理到的场次，这里先有；那边有了，就用那边的（带时间表）。只取日期、时间、阵容、票价和海报，购票回到原页面。"""
from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

from . import tw
from .hk import tidy
from .parser import is_other, is_overground, norm_name, same_event
from .sources import http
from .store import Store, now

log = logging.getLogger("radar")
CUTI, ACCU = "https://cutiverse.com", "https://www.accupass.com"
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; idol-calendar)"}
FIRST = 850000  # 编号从这里开始，和别处来的场次错开
WORDS = ("生誕", "地下偶像", "偶像", "アイドル")
_LIVE = re.compile(r"(?i)生誕|卒業|アイドル|地下偶像|ワンマン|お披露目|対バン|\bidol\b|\blive\b|ライブ|偶像")
_CAST = re.compile(r"(?:演出|出演)(?:[陣阵]容|者|[團团][體体]|名[單单])")
_WORD = (("早鳥", "早鸟"), ("預購", "预售"), ("預售", "预售"), ("現場", "现场"), ("當日", "现场"), ("區", "区"), ("門票", "门票"), ("單", "单"), ("｜", " "), ("|", " "))


def _get(url: str) -> str:
    return http(url, AGENT, timeout=15)[1].decode("utf-8", "replace")


def _events(page: str) -> list[dict]:
    """页面里 schema.org 的活动数据。"""
    out = []
    for m in re.findall(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", page):
        d = json.loads(m)
        out += [x for x in d.get("@graph") or [d] if x.get("@type") == "Event" and not x.get("superEvent")]
    return out


def local(t: str | None) -> str:
    """「2027-01-09T02:00:00.000Z」→ 当地的「2027-01-09T10:00」。"""
    if not t:
        return ""
    x = dt.datetime.fromisoformat(re.sub(r"\.\d+", "", t).replace("Z", "+00:00"))
    return (x.astimezone(dt.timezone(dt.timedelta(hours=8))) if x.tzinfo else x).strftime("%Y-%m-%dT%H:%M")


def clocks(text: str) -> tuple[str | None, str | None]:
    """「10:00 入場、10:40 開演」「OPEN 09:45｜START 10:20」。"""
    text, t = unicodedata.normalize("NFKC", text), r"(\d{1,2}):(\d\d)"
    ahead = re.search(rf"(?i)(?:start|開演)\s*[:|]?\s*{t}", text)  # 时间写在字的后面还是前面

    def one(words: str) -> str | None:
        m = re.search(rf"(?i)(?:{words})\s*[:|]?\s*{t}" if ahead else rf"{t}\s*(?:{words})", text)
        return f"{int(m[1]):02d}:{m[2]}" if m else None
    return one("open|入場|開場"), one("start|開演")


def cast(text: str) -> list[str]:
    """「【演出陣容（24 組）】」下面那一段里的名字。"""
    lines, out, on = text.replace("\r", "").split("\n"), [], False
    for line in lines:
        if _CAST.search(line) and len(line) < 60:
            on = True
            out += re.split(r"\s*[、/／]\s*", m[1]) if (m := re.search(r"[:：]\s*(\S.*)$", line)) else []
        elif on and re.search(r"\w", line) and not re.match(r"\s*【", line):
            out += re.split(r"\s*[、/／]\s*|\s{3,}", line.strip())
        elif on and out:
            break
    return [x for x in map(str.strip, out) if x]


def label(name: str) -> str:
    for a, b in _WORD:
        name = name.replace(a, b)
    return re.sub(r"\s+", " ", name).strip()


class Stall:
    """整理好的场次放在 store 的 meta 里：stall 是场次，stall-id 是编号，stall-no 是看过、不是地偶的活动。"""

    def __init__(self, store: Store, book: Path = Path(__file__).with_name("hub.json")):
        self.store, b = store, json.loads(book.read_text("utf-8"))
        self.groups, self.no, self.shows = set(b["groups"]), set(b["no"]), b.get("shows", [])
        self.alias = {norm_name(k): v for k, v in b.get("alias", {}).items()}
        self.names: dict[str, str] = {}  # 名字的各种写法 → 编号
        self.places: list[dict] = []

    def _load(self, key: str) -> dict:
        return json.loads(self.store.meta(key) or "{}")

    def learn(self) -> None:
        """资料站的团体、个人和场地名册。"""
        near = {}
        for p in tw._json("performers.json")["items"]:
            name = tw.tidy_name(p["name"], p.get("type") == "group") or p["name"]
            for k in dict.fromkeys([name, *re.split(r"\s*[/／]\s*", name)]):
                self.names.setdefault(norm_name(k), p["slug"])
                if p.get("region") == "HK":
                    near.setdefault(norm_name(k), p["slug"])
        self.store.meta("hub-hk", json.dumps(near, ensure_ascii=False, separators=(",", ":")))
        self.places = tw._json("venues.json")["items"]

    def who(self, name: str) -> tuple[str, str]:
        """这个写法是谁：(名字, 资料站里的编号)。名字照主办写的，去掉花体和「／」后面的另一种写法。"""
        name = re.sub(r"\s*[-‐–]\s*先行版$", "", tw.capitals(unicodedata.normalize("NFKC", name))).strip()
        shown = tw.tidy_name(re.split(r"\s*/\s*", re.sub(r"\s*\([^()]*\)\s*$", "", name))[0], True) or name
        for x in dict.fromkeys([name, re.sub(r"\s*\([^()]*\)\s*$", "", name), *re.split(r"\s*/\s*", name)]):
            if s := self.alias.get(norm_name(x)) or self.names.get(norm_name(x)):
                return shown, s
        return shown, ""

    def ours(self, title: str, who: list[tuple[str, str]]) -> bool:
        if is_other(names=[n for n, _ in who], title=title) or is_overground(title) or any(s in self.no for _, s in who):
            return False
        return bool(who) and sum(s in self.groups for _, s in who) * 3 >= len(who)

    def make(self, slug: str, title: str, date: str, open_: str | None, start: str | None, venue: str, prices: list[dict], names: list[str], url: str, shop: str, host: str, art: str = "", end: str | None = None, address: str = "", strict: bool = True) -> dict | None:
        who = list(dict.fromkeys(self.who(n) for n in names if n.strip()))
        if strict and not self.ours(title, who):
            return None
        k = norm_name(venue)
        v = next((p for p in self.places if k and (k in norm_name(p["name"]) or norm_name(p["name"]) in k)), None) or {"name": venue, "address": address}
        city = tw.city_of(v.get("address") or address)
        if strict and not city:
            return None
        art = art if art.startswith(tw.ART) else ""
        return {"slug": slug, "title": tidy(title), "day": None, "date": date, "open": open_, "start": start or open_, "end": end, "city": city or "台湾", "venue": tidy(venue), "spot": tw.spot(v), "prices": prices, "lineup": [n for n, _ in who],
                "ticket_url": url, "ticket_hint": None, "shop": shop, "status": None, "tags": [], "detail_url": None, "sources": [{"kind": "主催", "author": tidy(host), "url": url, "at": "", "delay": 0}], "starred": False,
                "poster": art, "card": art, "slugs": {n: s for n, s in who if s}, "ig": {}}

    # ---- CutiVerse
    def cuti(self, today: str) -> list[dict]:
        page = _get(f"{CUTI}/calendar").replace('\\"', '"')
        paths = dict.fromkeys(p for p, d in re.findall(r'"kind":"event",(?:(?!"kind":).){0,6000}?"href":"(/activities/\w+)"(?:(?!"kind":).){0,600}?"start":"([\d-]{10})', page) if d >= today)
        if '"initialCalendar"' not in page:
            raise ValueError("列表读不懂")
        out = []
        for p in list(paths)[:12]:
            for d in _events(_get(CUTI + p))[:1]:
                text, start, end = d.get("description") or "", local(d["startDate"]), local(d.get("endDate"))
                a, b = clocks(text)
                prices = [{"name": label(o["name"]), "price": int(o["price"]), "cur": tw.CUR.get(o.get("priceCurrency") or "", "NT$"), "from": local(o.get("validFrom")), "to": local(o.get("validThrough")), **({"out": 1} if (o.get("availability") or "").endswith("SoldOut") else {})}
                          for o in d.get("offers") or [] if o.get("price") is not None]
                out.append(self.make(f"cv:{p.rsplit('/', 1)[1]}", html.unescape(d["name"]), start[:10], a or start[11:], b, (d.get("location") or {}).get("name") or "", prices, cast(text), CUTI + p, "CutiVerse", "CutiVerse", d.get("image") or "", end[11:] if end[:10] == start[:10] else None))
        return [e for e in out if e]

    # ---- ACCUPASS
    def accu(self, today: str, old: dict[str, dict]) -> list[dict]:
        seen, ids = self._load("stall-no"), {s[3:]: "" for s in old if s.startswith("ac:")}
        for q in WORDS:
            page = _get(f"{ACCU}/search?q={quote(q)}").replace('\\"', '"')
            ids |= {i: n for i, n, d in re.findall(r'"eventIdNumber":"(\d+)"(?:(?!"eventIdNumber").){0,400}?"name":"([^"]{1,200})","startDateTime":"([\d-]{10})', page) if d >= today and _LIVE.search(n)}
        out, fresh = [], {i: t for i, t in seen.items() if time.time() - t < 3 * 86400}
        for i in [i for i in ids if i not in fresh][:12]:
            e = None
            try:
                page = _events(_get(f"{ACCU}/event/{i}"))
            except Exception:  # 这一场的页面打不开：留着上次的，别的照读
                out += [old[f"ac:{i}"]] if f"ac:{i}" in old else []
                continue
            for d in page[:1]:
                start, end, place = local(d["startDate"]), local(d.get("endDate")), d.get("location") or {}
                a, b = clocks(d.get("description") or "")
                e = self.make(f"ac:{i}", html.unescape(d["name"]), start[:10], a or start[11:], b, place.get("name") or "", [], [p["name"] for p in d.get("performer") or [] if p.get("name")], f"{ACCU}/event/{i}", "ACCUPASS", (d.get("organizer") or {}).get("name") or "",
                              d.get("image") or "", end[11:] if end[:10] == start[:10] else None, place.get("address") or "")
                if e and (d.get("eventStatus") or "").endswith("Cancelled"):
                    e["status"] = "cancelled"
            out += [e] if e else []
            fresh |= {} if e else {i: int(time.time())}
        self.store.meta("stall-no", json.dumps(fresh))
        return out

    # ---- 核对过的
    def listed(self) -> list[dict]:
        out = []
        for s in self.shows:
            prices = [{"name": n, "price": p, "cur": "NT$", "from": s["date"] if "现场" in n else "", "to": to[0] if to else ""} for n, p, *to in s.get("prices", [])]
            e = self.make(s["slug"], s["title"], s["date"], s["open"], s["start"], s["venue"], prices, s["lineup"], s["url"], s.get("shop", ""), s["host"], s.get("art", ""), s.get("end"), strict=False)
            out.append({**e, "ticket_hint": s.get("hint"), **({"live": 1} if s.get("live") else {}), **({"aft": [tw._mins(f"{s['date']}T{t}", s["date"]) for t in s["aft"]]} if s.get("aft") else {}), **({} if s.get("shop") else {"ticket_url": None, "shop": None})})
        return out

    def refresh(self) -> int:
        """读一遍，返回有几场是新的或者变了。哪个网站读不到，就用上次的。"""
        had = self._load("stall").get("events", [])
        old, today = {e["slug"]: e for e in had}, (now() - dt.timedelta(days=1)).date().isoformat()
        self.learn()
        rows = self.listed()
        for mark, read in (("cv:", lambda: self.cuti(today)), ("ac:", lambda: self.accu(today, old))):
            try:
                got = read()
            except Exception as ex:
                log.warning("台湾售票页没读到：%s", type(ex).__name__)
                self.bad = type(ex).__name__
                got = [e for s, e in old.items() if s.startswith(mark)]
            rows += [e for e in got if not any(e["slug"] == x["slug"] or same_event(e, x) for x in rows)]  # 核对过的优先
        nums, born, out = self._load("stall-id"), (now() - dt.timedelta(days=0 if had else 2)).isoformat(timespec="seconds"), []  # 第一次整张导入的，不算新增
        for e in sorted(rows, key=lambda e: (e["date"], e["slug"])):
            if e["date"] >= today:
                out.append({**e, "id": nums.setdefault(e["slug"], FIRST + len(nums)), "first_seen": old.get(e["slug"], {}).get("first_seen", born)})
        self.store.meta("stall-id", json.dumps(nums, ensure_ascii=False))
        self.store.meta("stall", json.dumps({"events": out}, ensure_ascii=False, separators=(",", ":")))
        return sum(old.get(e["slug"]) != e for e in out)
