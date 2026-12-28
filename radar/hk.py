"""香港的场次：读售票站 Hz Event 公开的活动资料，再加上 hk.json 里核对过的场次。

每个活动页都带着 schema.org 的活动数据。只取日期、时间、阵容、票价，购票回到原页面。"""
from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .parser import is_other, is_overground, norm_name, same_event
from .sources import http
from .store import Store, now

log = logging.getLogger("radar")
HZ = "https://www.hz-event.com"
IMG = "https://s1.hz-event.com/"  # 主办放在活动页上的海报
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; idol-calendar)"}
FIRST = 800000  # 编号从这里开始，和别处来的场次错开
ROOM = "茶豆 Chamame Livehouse（观塘道368号波顿科创中心1楼A室）"
MAIL = "地点在购票后以邮件通知"
_KIND = ((r"v+ip", None), (r"early|早[鳥鸟]", "早鸟票"), (r"door|walk|[當当]日|[現现][場场]", "当日票"), (r"normal|普通|一般", "普通票"))


def _get(url: str) -> str:
    return http(url, AGENT, timeout=15)[1].decode("utf-8", "replace")


def tidy(s: str) -> str:
    """标题里的花体字还原成平常的字，去掉花边和表情。"""
    s = "".join(c for c in unicodedata.normalize("NFKC", s) if unicodedata.category(c) not in ("Mn", "Me", "Cf", "Cs") and not "\ua490" <= c <= "\ua4cf" and not "\u0590" <= c <= "\u08ff" and (c < "\u2700" or unicodedata.category(c) != "So") and not "\U0001f000" <= c <= "\U0001fbff")
    s = re.sub(r"\s+", " ", re.sub(r"[♡❤♥☽☾₊⊹˚✩✦⋆]+(?=\s|】|$)|(?:^|(?<=[\s【]))[♡❤♥☽☾₊⊹˚✩✦⋆]+", "", s)).strip(" ·|｜")
    s = re.sub(r"【\s*(.*?)\s*】", r"【\1】", s)
    return s[1:-1] if re.fullmatch(r"【[^【】]*】", s) else s


def ticket(name: str) -> str:
    s = tidy(name)
    return next((zh or s.upper() for p, zh in _KIND if re.search(p, s, re.I)), s) if len(s) < 13 else s


def _time(s: str | None) -> str | None:
    return f"{int(m[1]):02d}:{m[2]}" if (m := re.search(r"(\d{1,2})[:：](\d\d)", s or "")) else None


class Desk:
    """整理好的场次放在 store 的 meta 里：hk 是场次，hk-id 是编号。"""

    def __init__(self, store: Store, book: Path = Path(__file__).with_name("hk.json")):
        self.store, b = store, json.loads(book.read_text("utf-8"))
        self.hosts, self.shows = {norm_name(h) for h in b["hosts"]}, b["shows"]
        self.groups = {norm_name(n): (g[0], g[1], g[2]) for g in b["groups"] for n in (g[0], *g[3:])}
        self.book = json.loads(store.meta("hub-hk") or "{}")  # 资料站名册里香港的团和个人：名字 → 编号
        self.weibo = set(b.get("weibo", ()))  # 在微博也有主页的港台团体

    # ---- 认团
    def team(self, name: str) -> tuple[str, str, str]:
        name = tidy(re.split(r"\s*[@＠]", name)[0]).strip(" 、/")
        return self.groups.get(norm_name(name)) or (name, self.book.get(norm_name(name), ""), "")

    def ours(self, title: str, host: str, names: list[str]) -> bool:
        """主办核对过，或者出演的团有三分之一核对过。"""
        if is_other(names=names, title=title) or is_overground(title):
            return False
        return norm_name(host) in self.hosts or sum(norm_name(n) in self.groups for n in names) * 3 >= max(1, len(names))

    def make(self, slug: str, title: str, date: str, open_: str | None, start: str | None, venue: str, prices: list[dict], lineup: list[str], url: str, shop: str, host: str, hint: str = "", status: str | None = None, end: str | None = None) -> dict:
        teams = list(dict.fromkeys(self.team(n) for n in lineup if n.strip()))
        room = bool(re.search(r"(?i)chamame|茶豆", venue))
        mailed = not venue or re.search(r"[電电]郵|邮件|email", venue, re.I)
        title, day = tidy(title), re.search(r"(?i)\s*[-–|]?\s*(day)\s*(\d)\b", title)
        return {"slug": slug, "title": tidy(title.replace(day[0], "")) if day else title, "day": f"DAY{day[2]}" if day else None, "date": date, "open": open_, "start": start, "end": end, "city": "香港",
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
                return self.hz_event(p, json.loads(m[1])) if m else None
            except Exception as ex:
                log.warning("香港场次没读到：%s", type(ex).__name__)
                return old.get(f"hz:{p}")
        with ThreadPoolExecutor(3) as pool:
            return [e for e in pool.map(one, todo[:20]) if e]

    def hz_event(self, path: str, d: dict) -> dict | None:
        names, host = [p["name"] for p in d.get("performer") or [] if p.get("name")], (d.get("organizer") or {}).get("name") or ""
        if not self.ours(d["name"], host, names):
            return None
        if (m := re.match(r"(.{1,12}?)\s*(?:20\d\d)?\s*初?(?:生誕|生诞|生日)", tidy(html.unescape(d["name"])))) and norm_name(m[1]) in self.groups and self.team(m[1]) not in map(self.team, names):
            names.insert(0, m[1])  # 出演名单里常常只写嘉宾，寿星在演出名里
        clock = lambda t: t[:16] if t else ""
        prices = [{"name": ticket(o["name"]), "price": int(o["price"]), "cur": "HK$", "from": clock(o.get("validFrom")), "to": clock(o.get("validThrough")), **({"out": 1} if (o.get("availability") or "").endswith("SoldOut") else {})}
                  for o in d.get("offers") or [] if o.get("price") is not None]
        made = self.make(f"hz:{path}", html.unescape(d["name"]), d["startDate"][:10], _time((d.get("doorTime") or "")[10:]), _time(d["startDate"][10:]), (d.get("location") or {}).get("name") or "", prices, names, f"{HZ}/events/{path}", "Hz Event", host,
                         status="cancelled" if (d.get("eventStatus") or "").endswith("Cancelled") else None)
        art = d.get("image")
        return made | ({"poster": art, "card": art} if isinstance(art, str) and art.startswith(IMG) else {})

    # ---- 核对过的
    def listed(self) -> list[dict]:
        out = []
        for s in self.shows:
            prices = [{"name": n, "price": p, "cur": "HK$", "from": s["date"] if n == "当日票" else "", "to": to[0] if to else ""} for n, p, *to in s["prices"]]
            out.append(self.make(f"my:{s['slug']}", s["title"], s["date"], s["open"], s["start"], s["venue"], prices, s["lineup"], s["url"], s.get("shop", "Google 表单"), s["host"], hint=s.get("hint", ""), end=s.get("end")))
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
        rows += [e for e in self.listed() if not any(same_event(e, x) for x in rows)]
        nums, born = json.loads(self.store.meta("hk-id") or "{}"), (now() - dt.timedelta(days=0 if had else 2)).isoformat(timespec="seconds")  # 第一次整张导入的，不算新增
        out = []
        for e in sorted(rows, key=lambda e: (e["date"], e["slug"])):
            if e["date"] >= today:
                out.append({**e, "id": nums.setdefault(e["slug"], FIRST + len(nums)), "first_seen": old.get(e["slug"], {}).get("first_seen", born)})
        self.store.meta("hk-id", json.dumps(nums, ensure_ascii=False))
        self.store.meta("hk", json.dumps({"events": out}, ensure_ascii=False, separators=(",", ":")))
        return sum(old.get(e["slug"]) != e for e in out)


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
