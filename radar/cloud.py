"""GitHub 版：扫几分钟、推送、生成静态网页，然后退出。由 .github/workflows/scan.yml 定时运行。

仓库、网页、运行日志和存档都是公开的。推送链接、Cookie、关注的城市和团体只从环境变量（GitHub Secrets）读，
不写进任何文件；报错里万一带出来也会抹掉。"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import itertools
import json
import logging
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from . import alarm, hand, mall, mate, posters, sources
from .check import decode, read_cities
from .debut import firsts, stamped
from .engine import DEFAULTS, Engine, add_builtin_accounts
from .ledger import Ledger
from .parser import _STREETS, _near, CITIES, bare_venue, born, buy_page, charged, fete, feted, hall_at, hall_name, is_band_account, is_fair, is_other, named_in, norm_name, road_said, shop_url, stages, wing
from .pics import TINT, WOES, Pics, after, notes, ready, words as written
from .server import WEB, apply_settings, public_config
from .store import Store, alone, next_sale, now, opens, shown
from .hk import Desk
from .stall import Stall
from .tw import Hub, gather, region
from .tt import _SOLO, guess, hosts, match, playing, tonight, whose

log = logging.getLogger("radar")
KEEP = ("health", "access", "locked", "word_no", "checked", "round_no", "queue", "fed", "peeked", "sent", "turn", "rang", "wave", "rung", "heard")  # 每次都是新机器，这些要接着用
NODE = threading.Lock()  # 几件事同时要用 ring.js 时，只装一次它要的东西
CURE = {"微博小号": "请在浏览器重新登录小号，把新的 Cookie 填入 GitHub 的 WEIBO_COOKIE。", "微博关注流": "请在浏览器重新登录小号，把新的 Cookie 填入 GitHub 的 WEIBO_COOKIE。"}
# 有期限的钥匙：哪天到期、叫什么、怎么换、去哪里换
DUE = (("2027-12-27", "网站上线的钥匙", "请在 EdgeOne 重新生成 API Token，再填入 GitHub 的 EDGEONE_TOKEN。", "https://console.tencentcloud.com/edgeone/makers"),)
SECRETS = lambda: f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', '')}/settings/secrets/actions"
EDGE = "网页推送"  # EdgeOne 那边通不通
SHOP = "香港·Peacock 商店"
PRIVATE = ("批文·", "微博小号", "微博关注流", "扫描·", EDGE, SHOP)  # 不放到网页上
GAP = 2.0  # 两次微博请求之间等几秒。被限流就放慢，最慢 8 秒，顺利了再慢慢加快；一天之内不再快到 SAFE 以下
SAFE = 3.0
HURRY = 15  # 有了新消息，再过多少秒就收尾，先更新网页
LOOK = 20  # 扫描期间隔多少秒看一次秀动的最新上架
REPUBLISH = 1800  # 场次没变化时，网页最多隔多久重新发布一次（秒）


def words(s: str) -> list[str]:
    return [w.strip() for w in re.split(r"[,，、\n]+", s or "") if w.strip()]


def read_accounts(text: str) -> tuple[list[dict], set[str]]:
    """accounts.txt：一行一个微博名或主页链接；前面加减号表示不看这个账号；# 后面是备注。"""
    add, drop = [], set()
    for line in text.splitlines():
        line = re.sub(r"(^|\s)#.*", "", line).strip()
        if not line:
            continue
        minus, line = line[0] in "-－", line.lstrip("-－ ").lstrip("@") if line[0] in "-－@" else line
        if not line:  # 只有一串减号的是分隔线
            continue
        m = re.search(r"weibo\.(?:com|cn)/(?:u/|profile/)?(\d{6,})", line) or re.fullmatch(r"(\d{8,})", line)
        if not m and "://" in line:  # 不是微博主页的链接
            continue
        if minus:
            drop.add(m[1] if m else norm_name(line))
        else:
            add.append({"name": m[1] if m else line, "uid": m[1] if m else "", "role": "主催"})
    return add, drop


def read_groups(text: str) -> list[str]:
    """groups.txt：一行一个团名，她们在哪个城市演都推。"""
    return list(dict.fromkeys(g for line in text.splitlines() for g in words(re.sub(r"(^|\s)#.*", "", line))))


def build_config(env: dict, saved: dict, accounts_txt: str, cities_txt: str = "", groups_txt: str = "") -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    w = cfg["weibo"]
    add, drop = read_accounts(accounts_txt)
    for a in add:
        a["uid"] = a["uid"] or saved.get("uids", {}).get(a["name"], "")
    w["accounts"] += add
    have = {a["uid"] for a in w["accounts"] if a["uid"]} | {norm_name(a["name"]) for a in w["accounts"]}
    book, teams = ({a["uid"]: a["role"] for a in json.loads((Path(__file__).parent / "organizers.json").read_text("utf-8"))["accounts"]}, set(json.loads((Path(__file__).parent / "homes.json").read_text("utf-8")).values()))
    w["accounts"] += [{**a, "role": book.get(a["uid"]) or ("团体" if a["uid"] in teams else a["role"])} for a in saved.get("auto", [])  # 自己找来的账号当初是猜的身份：核实过的名单说了算，其次看是不是哪个团的官号
                      if a["uid"] not in have and norm_name(a["name"]) not in have and not is_fair(a["name"])]
    add_builtin_accounts(cfg)
    w["accounts"] = [a for a in w["accounts"] if a["uid"] not in drop and norm_name(a["name"]) not in drop and not is_band_account(a["name"]) and not is_other(a["name"])]
    w["off"] = [a for a in w["accounts"] if hand.blocked(a["name"], f"https://weibo.com/{a['uid']}/")]  # 更正.txt 里屏蔽的：不去看，名单里替它留着
    w["accounts"] = [a for a in w["accounts"] if a not in w["off"]]
    apply_settings(cfg, {"cookie": sources.clean_cookie(env.get("WEIBO_COOKIE") or ""), "bark": env.get("BARK") or "",
                         "cities": read_cities(cities_txt) or read_cities(env.get("CITIES") or ""), "groups": [*read_groups(groups_txt), *words(env.get("GROUPS") or "")]})
    return cfg


def scrubber(cfg: dict):
    c, p = cfg["weibo"]["cookie"], cfg["push"]
    hide = {c, p["bark_key"], os.environ.get("EDGEONE") or "", *(v.partition("=")[2] for v in re.split(r";\s*", c))}
    hide = sorted((h for h in hide if len(h) >= 6), key=len, reverse=True)

    def scrub(s: str) -> str:
        for h in hide:
            s = s.replace(h, "***")
        return s
    return scrub


class CloudEngine(Engine):
    public = True

    def __init__(self, cfg, store, saved):
        super().__init__(cfg, store)
        self.scrub = scrubber(cfg)
        self.queue: list[dict] = []  # 等着推送的。存档是公开的，所以存全部、发的时候才按城市筛
        self.queue_lock, self.app_lock = threading.Lock(), threading.Lock()
        self.page, self.bad, self.no_app = "", 0, False
        self.flying: dict[int, list[dict]] = {}  # 正在发的，每个线程一份；这时候存档也要带上，免得丢
        self.sent: list[dict] = []  # 发出去、还没见到回执的
        self.hush = False  # Secrets 里另写了城市或团体：推了哪一场不放到网页上
        self.rang: dict = {}  # 最近推的那一条：什么时候、说的什么、手机收到没有。网页的设置里看得到
        self.wave: list[dict] = []  # 网页推送：等着说的，不分城市
        self.heard: list[str] = []  # 手机已经收到的反馈，下次从 EdgeOne 上删掉
        self.rung: list[dict] = []  # 整理好、最近半小时的，由另一个任务发给订阅了这个城市的设备
        self.turn, self.hits, self.hits_at, self.used = 0, {}, 0.0, set()
        self.rush = 0.0  # 这一轮从什么时候起有了新消息
        self.crew = mate.Crew(self, mate.CREW if os.environ.get("GITHUB_REPOSITORY") else 0)
        self.ledger: Ledger | None = None  # 跟盯票程序共用的「已推送」记录
        self.listing, self.chimed = threading.Lock(), 0.0  # 秀动的几处列表同时在看，一场只认一次；网页推送上次是什么时候整理的
        self.about, self.sent_lock, self.hits_lock, self.settling = threading.local(), threading.Lock(), threading.Lock(), threading.Lock()
        store.moved = self._moved
        book = json.loads((Path(__file__).parent / "organizers.json").read_text("utf-8"))["accounts"]
        self.home = {norm_name(a["name"]): a["city"] for a in book}  # 主催常驻的城市
        self.uid_city = {a["uid"]: a["city"] for a in book}
        for k in KEEP:
            if k in saved:
                setattr(self, k, saved[k])
        for q in self.queue:
            q.pop("held", None)
        names = {a["name"] for a in cfg["weibo"]["accounts"]}
        self.health = {k: v for k, v in self.health.items() if not k.startswith("微博·") or k[3:] in names}  # 移出名单的账号，状态也一起撤掉
        self.checked = {n: r for n, r in self.checked.items() if f"微博·{n}" in self.health}  # 没有结果的不算看过
        self._warned = set(saved.get("warned", []))
        self.down: list[str] = []  # 这次运行里新掉线的
        self.delays.extend(saved.get("delays", []))
        self.last: dict[str, float] = saved.get("last", {})
        if saved.get("cookie_set") != bool(cfg["weibo"]["cookie"]):
            self.locked, self.access = {}, {}

    def _mark(self, name, ok, msg="", n=0):
        super()._mark(name, ok, self.scrub(msg), n)

    def _warn(self, name, h):
        if name not in self.down and (name[:2] not in ("香港", "台湾") or (h.get("last_ok") or h.setdefault("since", h["at"])) <= (now() - dt.timedelta(days=1)).isoformat()):  # 只上网页的，一整天都读不到才说；从来没读到过的，从头一次算起
            self.down.append(name)
        return False  # 等 tell_down 发出去了才算说过

    @staticmethod
    def _far(book) -> int:
        """港台来源读一遍。有网站没读到的，用上次的，也记下来。"""
        n = book.refresh()
        if bad := getattr(book, "bad", ""):
            raise OSError(bad)
        return n

    def tell_down(self) -> None:
        """一次运行里不管几处掉线，合成一条。这会儿已经好了的不说。网页推送停了要去换令牌，单独说。"""
        down, self.down = [n for n in self.down if self.health[n]["fails"]], []
        if EDGE in down:
            down.remove(EDGE)
            if not self.push("网页推送已停", f"访客的网页推送和反馈连续 {self.health[EDGE]['fails']} 次没有接通。\n{self.health[EDGE]['msg']}", SECRETS(), urgent=True):
                self._warned.add(EDGE)
        if down:
            how = next((v for k, v in CURE.items() if any(n.startswith(k) for n in down)), "")
            h = self.health[down[0]]
            if super()._warn(down[0] + (f" 等 {len(down)} 处" if len(down) > 1 else ""), {**h, "msg": f"{h['msg']}\n{how}".strip()}):
                self._warned.update(down)

    def own_up(self) -> None:
        """这次运行里哪几步出过错。接连五次都错的，跟掉线一样说一声。"""
        for n in {k for k in self.health if k.startswith("扫描·")} | self.slips.keys():
            self._mark(n, n not in self.slips, self.slips.get(n, ""))
        self.tell_down()

    def look_after(self) -> None:
        """没有人盯着也要一直跑下去：钥匙快到期了，提前说一声。定时停了、扫描连续出错，由 alarm.py 说。"""
        for day, what, how, url in DUE:
            left = (dt.date.fromisoformat(day) - now().date()).days
            if 0 <= left <= 14 and not self.store.meta(f"due:{day}") and not self.push(f"地偶雷达｜{what} {left} 天后到期" if left else f"地偶雷达｜{what}今天到期", how, url):
                self.store.meta(f"due:{day}", "1")
        if m := re.search(r"(?:^|[;\s])ALF=(?:\d+_)?(\d{10})\b", self.cfg["weibo"]["cookie"]):  # 登录信息里写着能用到什么时候
            left = (int(m[1]) - time.time()) / 86400
            if left > 4:
                self.store.drop_meta(["due:login"])
            elif left > 0 and not self.store.meta("due:login") and not self.push(f"地偶雷达｜微博小号 {left:.0f} 天后需重新登录" if left >= 1 else "地偶雷达｜微博小号今天需重新登录", CURE["微博小号"], SECRETS()):
                self.store.meta("due:login", "1")

    def tell_hand(self) -> None:
        """更正.txt 里没生效的行，每一处推一次。"""
        notes = self.hand_notes()
        said, now_ = json.loads(self.store.meta("hand-said") or "[]"), [k for *_, k in notes]
        if new := [x for x in notes if x[2] not in said]:
            title = f"更正.txt 第 {new[0][0]} 行" + ("看不懂" if new[0][1].startswith("看不懂") else "没有生效") if len(new) == 1 else f"更正.txt 有 {len(new)} 行没有生效"
            url = f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', '')}/edit/main/{urllib.parse.quote('更正.txt')}"
            if self.push(title, "\n".join(f"更正.txt 第 {n} 行{s}" for n, s, _ in new[:8]), url, urgent=True):
                now_ = [k for k in now_ if k in said]  # 没发成，下次再说
        if now_ != said:
            self.store.meta("hand-said", json.dumps(now_, ensure_ascii=False))

    def alt(self) -> str:
        """微博小号好不好，一句话。换完 Cookie 手动扫一次就看得到。"""
        if not self.cfg["weibo"]["cookie"]:
            return "微博小号：尚未设置"
        bad = next((h for n in ("微博小号", "微博关注流") if not (h := self.health.get(n, {"msg": "没有检查到"})).get("ok")), None)
        return f"微博小号：异常，{bad['msg']}" if bad else "微博小号：正常"

    def check_blank(self) -> None:
        """打得开，里面却什么都没有，也是掉线。单个账号、小城市可能真的没有，全都没有才算。"""
        for name, seen in ("微博主页", self.pages if len(self.pages) >= 8 else []), ("秀动·列表", self.listed):
            if seen and (name in self.health or not any(seen)):
                self._mark(name, any(seen), "" if any(seen) else "页面可访问，但内容为空，可能已改版")

    def _find(self, wb, word):
        """搜索被拦就歇一小时，这段时间靠搜索看的账号先放着，不算它们出错。"""
        self.idle = time.time() < self.last.get("no_search", 0) and not self.tape
        if self.idle:
            return []
        try:
            return super()._find(wb, word)
        except sources.Blocked:
            self.last["no_search"] = time.time() + 3600
            raise

    @staticmethod
    def _stale(ev: dict) -> bool:
        """帖子发出来两天多了才认出来的，不算新场次：放上网页就好，不响。"""
        at = [s.get("born") or s["at"] for s in ev["sources"] if s["kind"] != "揭示板" and s.get("at")]
        return bool(at) and max(at) < (now() - dt.timedelta(days=2)).isoformat()

    def notify_event(self, state, changes, ev, src):
        changes = self._was(state, changes, ev)
        if state == "updated" and not changes:
            return
        old = self._stale(ev)
        if state == "new" and old:
            self.store.patch(ev["id"], told=True)
            return
        if state == "updated" and not old and not ev.get("told") and self.store.meta("told") and not any(c.startswith("状态") for c in changes):
            state = "new"  # 之前只入了库、还没说过，按新场次说
        self.store.patch(ev["id"], told=True)
        if not self.rush and (ev.get("city") in self.cfg["push"]["cities"] or time.time() - self.last.get("full", 0) < 600):  # 别的城市消息再多，也隔一阵完整地看一轮
            self.rush = time.time()
        tick = [c for c in changes if c in ("秀动上架", "购票链接：秀动")]  # 说的是同一张票，两个程序一共只响一次
        twin = lambda: state == "new" and any(x["id"] != ev["id"] and x.get("told") and self.key(x) == key for x in self.store.events(ev["date"]))  # 同一天的午场、晚场共用一个票页：记着的是说过的那一场，这一场照说
        if self.ledger and (key := self.key(ev)) and (tick or state == "new") and not self.ledger.claim(key) and not twin():  # 另一个程序已经推过这张票
            sid = sources.showstart_id(ev)
            self.store.patch(ev["id"], said=sid, rang=sid)
            changes = [c for c in changes if c not in tick]
            if state == "new" or not changes:
                return
        self._add({"id": ev["id"], "state": state, "changes": changes, "kind": src["kind"], "url": src["url"]})

    @staticmethod
    def key(ev: dict) -> str:
        """一张票：秀动编号加日期。连演几天共用一个编号的，每天各算一张。"""
        sid = sources.showstart_id(ev)
        return f"{sid}/{ev['date']}" if sid else ""

    def adopt(self) -> None:
        """盯票程序推出去的，也由这边对回执：手机断网没收到的照样补推，网页的设置里也看得到。"""
        if not self.ledger:
            return
        try:
            book = self.ledger.read()[0]
        except Exception as ex:
            return log.warning("已推送记录打不开：%s", type(ex).__name__)
        ids, least = {k: e["id"] for e in self.store.events() if (k := self.key(e))}, time.time() - 86400
        for m in {m["id"]: m for x in book.values() for m in x.get("sent") or ()}.values():
            if m["at"] > least and all(q["key"] in ids for q in m["q"]) and self.store.is_new(f"sent:{m['id']}:{m['at']:.0f}"):
                with self.sent_lock:
                    q = [{**{k: v for k, v in q.items() if k != "key"}, "id": ids[q["key"]]} for q in m["q"]]
                    self.sent = sorted([*self.sent, {**m, "q": q}], key=lambda m: m["at"])[-60:]
        for x in book.values():
            if x.get("rang") and x["rang"]["at"] > (self.rang.get("at") or ""):
                self.rang = x["rang"]

    def late(self) -> bool:
        """有了新消息，该收尾让网页先更新了。没看完的下一轮接着看。今天要演的团改了特典时间、出席的也算。"""
        if not self.rush and self.cast.fresh and time.time() - self.last.get("full", 0) < 600:
            self.rush = self.cast.fresh
        return bool(self.rush) and time.time() - self.rush > HURRY

    def _notify_loose_status(self, post, status):
        if self.store.is_new(f"say:{post['url'].rpartition('/')[2]}:{status}"):  # 没取到全文下轮又看一遍的、改了几个字的，原话只说一次
            self._add({"author": post["author"], "text": f"{post['author']}：{' '.join(post['text'].split())[:60]}", "url": post["url"]})

    def _add(self, q: dict) -> None:
        with self.queue_lock:
            self.queue.append(q)
            if "id" in q:
                self.wave.append({**q, "at": time.time()})

    def _moved(self, old: int, new: int | None, told: bool, was: bool = False) -> None:
        """场次合并或删掉了，等着推的跟着改。两场里有一场已经说过，就不再当新场次说一遍。"""
        with self.queue_lock:
            fresh = [q["id"] for q in self.queue if q.get("state") == "new"]
            if was and old not in fresh:  # 并掉的那场已经推过
                self.queue = [q for q in self.queue if q.get("id") != new or q["state"] != "new"]
            self.queue = [q for q in self.queue if q.get("id") != old or new and not (told and q["state"] == "new")]
            for q in [*self.queue, *(q for m in self.sent for q in m["q"]), *(q for x in self.flying.values() for q in x if new)]:
                if q.get("id") == old:
                    q["id"] = new
            self.wave = [{**q, "id": new if q["id"] == old else q["id"]} for q in self.wave if q["id"] != old or new and not (told and q["state"] == "new")]

    # ------------------------------------------------------------ 网页推送

    def bells(self, far: list[dict] = (), sale: bool = True) -> bool:
        """这次要说的整理成一条条通知：哪个城市、说什么、点开哪一场。还不知道城市的留一天。返回半小时内有没有要发的。far：港澳台另外收来的场次。"""
        t, wait, say = time.time(), [], {}
        with self.store.lock, self.queue_lock:  # 整理的时候别处还在往里加
            events, wave, self.wave = {e["id"]: e for e in [*self.store.events(), *far]}, self.wave, []
        had = self.store.meta("bell-far")  # 第一次收来的都算说过
        for e in far:
            if self.store.is_new(f"bell:{e['id']}") and had and e.get("status") != "cancelled" and e["date"] >= now().date().isoformat():
                wave.append({"id": e["id"], "state": "new", "changes": [], "kind": "主催", "url": next((s["url"] for s in e["sources"]), ""), "at": t})
        if far and not had:
            self.store.meta("bell-far", "1")
        for e in events.values():
            e["title"], (e["sale_at"], e["kinds"]) = shown(e["title"]), next_sale(e)
            left = (dt.datetime.fromisoformat(e["sale_at"]) - now()).total_seconds() if e.get("sale_at") and e.get("status") != "cancelled" else 0
            if sale and 0 < left <= 1800 and self.store.is_new(f"bell:{e['id']}:{e['sale_at']}"):
                wave.append({"id": e["id"], "state": "sale", "changes": [], "kind": "", "url": "", "at": t})
        for q in wave:
            if not (e := events.get(q["id"])):
                continue
            if not (at := [e["city"]] if e.get("city") else self.towns(e)):
                wait += [q] if t - q["at"] < 86400 else []
                continue
            at = list(dict.fromkeys([*map(region, at), *at]))  # 选「台湾」的，各地的都收得到
            if q["state"] == "new" and t - q["at"] > 3600 and self._stale(e):  # 等到知道城市，已经不新了
                continue
            q["changes"] = [c for c in q["changes"] if c != "秀动上架" or e.get("rang") != sources.showstart_id(e)]
            if q["state"] == "updated" and not q["changes"]:
                continue
            one = say.setdefault((q["id"], q["state"] == "sale"), {**q, "changes": [], "c": at})  # 同一场只说一条
            one["state"] = "new" if q["state"] == "new" else one["state"]
            one["changes"] += [c for c in q["changes"] if c not in one["changes"]]
        with self.queue_lock:
            self.wave = wait + self.wave
        self.rung = [r for r in self.rung if t * 1000 - r["n"] < 18e5]
        same: dict[tuple, list] = {}  # 连演几天、分几个厅，说的是同一件事：合成一条
        for q in sorted(say.values(), key=lambda q: events[q["id"]]["date"]):
            e = events[q["id"]]
            same.setdefault((norm_name(e["title"]), *q["c"], q["state"], *([e["sale_at"]] if q["state"] == "sale" else [e.get("venue"), *sorted(q["changes"])])), []).append(q)
        for all_ in same.values():
            q, days = all_[0], [events[x["id"]] for x in all_]
            e = days[0]
            if q["state"] == "sale":
                left = (dt.datetime.fromisoformat(e["sale_at"]) - now()).total_seconds()
                title, body = f"{max(1, round(left / 60))} 分钟后开票｜{e['title']}", "\n".join(x for x in (" ".join((q["c"][0], e["sale_at"][11:16], "、".join(e["kinds"]) + "开票")), self.wavers(e) or e.get("ticket_hint") or "点按查看购票方式") if x)
            else:
                gone = q["state"] == "new" and e.get("status") == "cancelled"
                title, body, *_ = self.message("updated" if gone else q["state"], ["状态：取消"] if gone else q["changes"], e, q, list({d["date"]: d for d in days}.values()))
                body = re.sub(r"\n?秀动编号 .*", "", body)
                for d in days:
                    if i := sources.showstart_id(d):
                        self.store.patch(d["id"], rang=i)
            n = max(int(t * 1000), self.rung[-1]["n"] + 1 if self.rung else 0)
            self.rung.append({"n": n, "id": e["id"], "c": q["c"], "t": title, "b": body, **({"s": 1} if q["state"] == "sale" else {}), **({"k": i} if "秀动上架" in q["changes"] and (i := sources.showstart_id(e)) else {})})
        return bool(self.rung)

    # ------------------------------------------------------------ 回执

    def read_hits(self, age: float = 60) -> dict[int, int]:
        """每个图标被取过几次。手机收到一条推送，就会去取这条的图标，取过就是收到了。GitHub 的次数固定晚十分钟。"""
        repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
        with self.hits_lock:
            if repo and token and time.time() - self.hits_at > age:
                self.hits_at = time.time()
                try:
                    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/tags/icon", headers={"Authorization": f"Bearer {token}", "User-Agent": "radar"})
                    with urllib.request.urlopen(req, timeout=8) as r:
                        self.hits = {int(a["name"][:-4]): a["download_count"] for a in json.load(r)["assets"] if re.fullmatch(r"\d+\.png", a["name"])}
                except Exception as ex:
                    self.hits = {}
                    log.info("回执读取失败：%s", ex)
            return self.hits

    def push(self, title, body, url="", copy="", urgent=False, extra=None):
        """每条推送带上编号和图标。编号相同的，手机上只留一条。"""
        items, mid = getattr(self.about, "v", None) or ([], None)
        self.about.v, slot = None, None
        with self.sent_lock:
            hits, busy = dict(self.read_hits()), {m["slot"]: m for m in self.sent}
            if not mid or mid in self.used:
                mid = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()[:16]
            self.used.add(mid)
            self.about.mid = mid
            if hits:
                order = sorted(hits, key=lambda s: (s in busy and busy[s]["at"], (s - self.turn) % (max(hits) + 1)))
                slot = order[0]
                if slot in busy:  # 图标都占着，最早那条就不再等它的回执
                    busy[slot]["slot"] = None
                self.turn = slot + 1
                note = {"id": mid, "slot": slot, "base": hits[slot], "at": time.time(), "q": [{k: v for k, v in q.items() if k not in ("held", "fails", "mid")} for q in items]}
                self.sent = [*self.sent, note][-60:]
                extra = {**(extra or {}), "icon": f"{SITE + 'i' if os.environ.get('EDGEONE') else 'https://github.com/' + os.environ['GITHUB_REPOSITORY'] + '/releases/download/icon'}/{slot}.png?{int(note['at'])}"}  # 国内的手机常常打不开 GitHub，由自己的域名替它去取
        errors = super().push(title, body, url, copy, urgent, {"id": mid, **(extra or {})})
        if not errors and not title.startswith(("信息源异常", "地偶雷达", "问题反馈", "网页推送已停", "扫描已停", "清理已暂停", "更正.txt")):
            self.rang = {"at": now().isoformat(), "title": "" if self.hush else title, "id": mid, "got": False if slot is not None else None}
        if errors and slot is not None:
            with self.sent_lock:
                self.sent = [m for m in self.sent if m is not note]
        return errors

    def settle(self) -> None:
        """对一遍回执。断网时苹果只替手机留最后一条，所以后来的收到了、前面的没收到，就把前面的补推一次。"""
        if not self.sent or not self.settling.acquire(blocking=False):
            return
        try:
            hits, t = self.read_hits(), time.time()
            if not hits:
                return
            with self.queue_lock, self.sent_lock:
                for m in self.sent:
                    m["got"] = bool(m.get("got")) or m["slot"] is not None and hits.get(m["slot"], 0) > m["base"]
                    if m["got"] and m["id"] == self.rang.get("id"):
                        self.rang["got"] = True
                wait, known, seen = [], {}, False  # known：场次 → 后来那几条已经说过它的哪些变动
                for m in reversed(self.sent):
                    if m["got"]:
                        seen = True
                        self.heard += [q["say"] for q in m["q"] if q.get("say")]
                        for q in m["q"]:
                            if q.get("id"):  # 场次已经并掉、删掉的是 None，短帖的原话没有编号
                                known.setdefault(q["id"], set()).update(c.split("：")[0] for c in q["changes"])
                        continue
                    left = []
                    for q in m["q"]:  # 后来那条已经说过同一场的：不再说一遍「新场次」，也不拿旧的变动盖住新的
                        if (had := known.get(q.get("id"))) is not None:
                            q = {**q, "changes": [c for c in q["changes"] if "状态" not in had and c.split("：")[0] not in had]}
                            if not q["changes"]:
                                continue
                        left.append(q)
                    m["q"] = left
                    if seen:
                        m.setdefault("lost", t)
                    if "lost" in m and t - m["lost"] >= 120 and t - m["at"] >= 780:  # 过了那十分钟，隔一会儿再看还是没有，才算丢了
                        back = [{**q, "again": q.get("again", 0) + 1, "mid": m["id"]} for q in m["q"] if q.get("again", 0) < 4 and not q.get("say")]  # 补的时候可能又断网了。反馈的内容不在这里，由 letters 重新取
                        self.queue = back + self.queue
                        if back:
                            log.info("补推 %d 条", len(back))
                    elif t - m["at"] < 7 * 86400:
                        wait.append(m)
                self.sent = wait[::-1]
        finally:
            self.settling.release()

    def catch_up(self, first: bool = False) -> None:
        """不管从哪条路进来的，每一场都要说过一次。first：刚装好时已有的场次都算说过。"""
        for e in self.store.events():
            if e.get("told"):
                continue
            if first and not self._unsure(e) or e.get("status") == "cancelled":
                self.store.patch(e["id"], told=True)
            else:
                self.notify_event("new", [], e, e["sources"][0])
        self.store.meta("told", "1")

    def link_apps(self) -> None:
        """给有秀动编号的场次备好直接进 App 的链接。链接过几天会失效，点开只到首页：平时半天重新取一次，放了四天的每轮都取，一失效就换上新的。"""
        t = now()

        def due(s: str) -> bool:
            url, at = self.store.meta(f"app:{s}"), self.store.meta(f"app-at:{s}")
            made = url and sources.app_made(url)
            return not url or not at or t - dt.datetime.fromisoformat(at) > (dt.timedelta(minutes=4) if made and t - made > dt.timedelta(days=4) else dt.timedelta(hours=12))
        with self.app_lock:
            ids = list(dict.fromkeys(s for e in self.store.events() if (s := sources.showstart_id(e)) and due(s)))[:60]
            if not ids or self.no_app:
                return
            try:
                for sid, url in sources.app_links(ids).items():
                    self.store.meta(f"app:{sid}", url)
                    self.store.meta(f"app-at:{sid}", t.isoformat())
            except Exception as e:
                self.no_app = True  # 这次运行先用官方的打开页，下次再取
                log.warning("App 直达链接获取失败：%s", type(e).__name__)

    def shop_pages(self) -> None:
        """在微博购卖的，主催只贴了店铺首页或者还没贴链接：去微博购里找这一场自己的商品页。找不到的过十分钟再找。"""
        t, events = now(), self.store.events()
        self.store.drop_meta([k for k in self.store.meta_keys("mall:") if k[5:] not in {str(e["id"]) for e in self.store.events(hidden=True)}])
        for e in events:
            front = mall.is_front(e.get("ticket_url"))
            if not (front or e.get("shop") == "微博购" and not e.get("ticket_url")) or e["date"] < t.date().isoformat() or (self.store.meta(f"mall:{e['id']}") or "") > (t - dt.timedelta(minutes=9)).isoformat():
                continue
            self.store.meta(f"mall:{e['id']}", t.isoformat())
            try:
                url = mall.find(e)
            except Exception as x:
                log.warning("微博购读取失败：%s", type(x).__name__)
                return
            if url and self.store.patch(e["id"], ticket_url=url, shop="微博购") and not front:
                self.notify_event("updated", ["购票链接：微博购"], {**e, "ticket_url": url}, max(e["sources"], key=lambda s: s.get("at") or "", default={}))

    def locate(self, seconds: float = 40) -> None:
        """秀动每一场的页面都写着场地坐标、散场时间和各种票的价格。没读过的先读，常去的城市、日子近的在前；读过的每天再看几页。"""
        stop, mine = time.time() + seconds, set(self.cfg["push"]["cities"])
        ids = list(dict.fromkeys(s for e in sorted(self.store.events(), key=lambda e: (e.get("city") not in mine, e["date"])) if (s := sources.showstart_id(e))))
        seen = {s: json.loads(self.store.meta(f"sale:{s}") or "{}") for s in ids}
        ago = lambda **k: (now() - dt.timedelta(**k)).isoformat()[:16]
        stamp, old, soon, bad = now().isoformat()[:16], ago(hours=5), ago(hours=-1.5), []  # 会加票种、改开票时间，一天看几回
        said = {}  # 帖子上写的几点开票
        for e in self.store.events():
            if e.get("sale_at") and (s := sources.showstart_id(e)):
                said[s] = max(said.get(s, ""), e["sale_at"])
        near = lambda s, x: any(stamp < t <= soon for _, t, *_ in x["from"]) and x["at"] < ago(minutes=25)  # 快开票了，再确认一次
        read = {s: x.get("at") if "from" in x and x.get("said", said.get(s)) == said.get(s) and not near(s, x) else None for s, x in seen.items()}  # 主催改了开票时间，票页跟着重看
        for sid in [s for s in ids if not read[s]] + sorted((s for s in ids if read[s] and read[s] < old), key=read.get)[:6]:
            if time.time() > stop:
                break
            try:
                spot, sale = sources.showstart_page(sid)
            except OSError as ex:  # 票页没有了、这一页打不开：过些时候再看，不挡后面的
                gone = getattr(ex, "code", 0) in (404, 410)
                self.store.meta(f"sale:{sid}", json.dumps({"art": "", "from": [], **seen[sid], "at": stamp if gone else ago(hours=4), "said": said.get(sid)}, ensure_ascii=False))
                bad += [] if gone else [ex]
                if len(bad) > 2:
                    raise ex
                continue
            if spot or self.store.meta(f"spot:{sid}") is None:
                self.store.meta(f"spot:{sid}", json.dumps(spot, ensure_ascii=False))
            self.store.meta(f"sale:{sid}", json.dumps({"art": "", "from": [], **sale, "at": stamp, "said": said.get(sid)}, ensure_ascii=False))
            self.price(sid, sale)
            bad = []
            self._sleep(1)
        keep = {*ids, *map(sources.showstart_id, self.store.events(hidden=True))}
        self.store.drop_meta([k for k in self.store.meta_keys("sale:") if k[5:] not in keep])

    def posters(self) -> None:
        """正文没写哪天的主催原帖：海报读出来了，只写着一个日子的，记下来再读一遍那条帖子。"""
        box, keep, more = json.loads(self.store.meta("undated") or "{}"), {}, []
        for bid, (url, pics, at) in box.items():
            ref = dt.date.fromisoformat(at)
            got = [n for p in pics if (n := notes(self.store, p))]
            days = {d for n in got for m, x in n.get("dates") or () if (d := _near(m, x, ref)) and ref <= d <= ref + dt.timedelta(days=120)}
            if len(days) == 1:
                self.store.meta(f"dated:{bid}", days.pop().isoformat())
                self.store.drop_meta([f"visit:{bid}"])
                more.append([url, "主催"])
            elif len(got) < len(pics) and now().date() - ref < dt.timedelta(days=7):
                keep[bid] = box[bid]
        if keep != box:
            self.store.meta("undated", json.dumps(keep))
            self.store.meta("leads", json.dumps([*json.loads(self.store.meta("leads") or "[]"), *more]))

    def halls(self, seconds: float = 12) -> None:
        """没有秀动票页的场地：找同一家场地别的演出，借它的坐标。没找到的过半个月再找。"""
        stop, day, where, done = time.time() + seconds, now().date(), Places(self.store), set()
        for e in ({**x, "venue": x.get("venue") or x.get("lent")} for x in map(placed, self.store.events())):
            if not e.get("venue") or not e.get("city") or (tag := Places.tag(e)) in done or where.of(e):
                continue
            done.add(tag)
            old, name = json.loads(self.store.meta(f"hall:{tag}") or "{}"), {w for w in Places.key(e["venue"]) if not re.search(r"[市区县].*[区县路街]|省$|^\d?\d[a-z]?$", w)}
            words = sorted((w for w in name if len(w) > 1), key=len, reverse=True)[:3]
            if not words or (day - dt.date.fromisoformat(old.get("at", "2000-01-01"))).days < 15:
                continue
            if time.time() > stop:
                break
            halls: dict[str, tuple] = {}
            for w in words:
                for r in sources.showstart_search(w):
                    if r["city"] == e["city"] and name <= set(Places.key(r["venue"])):
                        halls.setdefault(norm_name(r["venue"]), (r["venue"], r["id"].partition(":")[2]))
                self._sleep(1)
                if halls:
                    break
            exact = [i for h, i in halls.values() if set(Places.key(h)) == name]
            spots = [s for i in (exact or [i for _, i in halls.values()])[:4] if (s := sources.showstart_page(i)[0])]
            same = spots and all(abs(s[0] - spots[0][0]) + abs(s[1] - spots[0][1]) < .004 for s in spots)  # 离得远的是分店，不猜
            self.store.meta(f"hall:{tag}", json.dumps({"at": day.isoformat(), **({"spot": spots[0][:4]} if same else {})}, ensure_ascii=False))

    def price(self, sid: str, sale: dict) -> None:
        """票务页上的票种和散场时间，补到对应的场次。一个链接常常卖午场、晚场或连着两天，所以日期和开演时间对得上才用。"""
        for e in self.store.events():
            at = e.get("start") or e.get("open")
            if sources.showstart_id(e) != sid or sale.get("day") != e["date"][5:] or at and abs(int(at[:2]) * 60 + int(at[3:]) - sale["a"]) > 90:
                continue
            new, old, tags = {}, [] if [p["name"] for p in e["prices"]] == ["起售价"] else e["prices"], e.get("tags") or []
            paid = [{"name": n, "price": p} for n, p in sale["tiers"] if p]
            if len(paid) > len(old):
                more = [p for p in paid if p["price"] not in {x["price"] for x in old}]
                new["prices"] = old + more if {x["price"] for x in old} <= {x["price"] for x in paid} and not {p["name"] for p in more} & {x["name"] for x in old} else paid
            if "免费" not in tags and any(not p and "VIP" not in n for n, p in sale["tiers"]) and all("VIP" in p["name"] for p in new.get("prices", old)):
                new["tags"] = [*tags, "免费"]
            if "免费" in tags and (some := [p for n, p in sale["tiers"] if not re.search("VIP|优先", n)]) and min(some) >= 1:
                new["tags"] = [t for t in tags if t != "免费"]  # 起先写的不收门票，后来改成了 9.9
            costs = [p["price"] for p in new.get("prices", old)]
            mine = {p["price"]: p["name"] for p in new.get("prices", old) if costs.count(p["price"]) == 1}  # 主催写的名字留着：同一个价钱的就是那一种
            if (tix := [[mine.get(p, n), at] for n, at, p in sale.get("from") or ()]) or e.get("tix"):
                new["tix"] = tix
            if sale["b"] != e.get("fin", 0):
                new["fin"] = sale["b"]
            if new and any(e.get(k) != v for k, v in new.items()):
                self.store.patch(e["id"], **new)

    def flush(self) -> None:
        """每看完一个账号就调用：有新的马上推，同时发现好几场就合成一条。没发成功的留到下次运行再发。"""
        self.settle()
        if self.bad > 1 or not self.cfg["push"]["bark_key"] or all(q.get("held") for q in self.queue):
            return
        self.link_apps()
        with self.store.lock, self.queue_lock:  # 取出来的这一刻，场次和队列要对得上
            batch, self.queue = [q for q in self.queue if not q.get("held")], [q for q in self.queue if q.get("held")]
            events = {e["id"]: e for e in self.store.events()}
        batch.sort(key=lambda q: q.get("fails", 0))  # 总发不出去的排后面，不挡别的
        ready = [q for q in batch if not self._unsure(events.get(q.get("id")))]
        waiting = [{**q, "wait": 1} for q in batch if self._unsure(events.get(q.get("id")))]
        ready = [q for q in ready if not (q.get("wait") and q.get("state") == "new" and (e := events.get(q["id"])) and self._stale(e))]  # 等到知道城市，已经不新了
        many = len({q["id"] for q in ready if q.get("again") and "id" in q}) > 3  # 补发的多了就合成一条，免得一口气响十几下
        # 能买票的一场一条，点开就是购票页，长按复制编号；其余的合成一条
        alone = list(dict.fromkeys(q["id"] for q in ready if "id" in q and not (many and q.get("again")) and q["id"] in events and sources.showstart_id(events[q["id"]])))[:10]
        rest = [q for q in ready if q.get("id") not in alone]  # 补发的和刚发现的各合成一条
        once = {q["mid"] for q in rest if q.get("mid") and not q.get("again")}  # 上次没发成的，原样再发：说不定已经送到了，编号相同就还是一条
        groups = [[q for q in rest if q.get("mid") == m and not q.get("again")] for m in once]
        rest = [q for q in rest if q.get("again") or q.get("mid") not in once]
        pairs: dict[tuple, list] = {}  # 连演两天、同一个购票页、说的是同一件事：合成一条
        for i in alone:
            pairs.setdefault(tuple(self._same(q, events[i]) for q in ready if q.get("id") == i), []).append(i)
        groups += [[q for q in ready if q.get("id") in ids] for ids in pairs.values()] + [[q for q in rest if q.get("again")], [q for q in rest if not q.get("again")]]
        groups.sort(key=lambda g: bool(g) and min(q.get("fails", 0) for q in g) > 0)  # 总发不出去的排最后，合成的那条也不等它
        used: set[str] = set()
        for g in groups:  # 上次合在一起、这次分开说的，不能还用同一个编号，不然后一条会盖掉前一条
            mids = {q["mid"] for q in g if q.get("mid")}
            if mids & used:
                g[:] = [{k: v for k, v in q.items() if k != "mid"} for q in g]
            used |= mids
        self.flying[threading.get_ident()] = [q for g in groups for q in g]
        for g in groups:
            if g and (self.bad > 1 or self._send(g, events)):
                if self.bad < 2:  # 一条发不出去接着试下一条，两条都不行就是推送服务有问题；没发出去的留到下次运行
                    self.bad += 1
                    for q in g:  # 编号也留着：其实已经送到、只是没等到答复的，再发一次还是同一条
                        q.update(held=True, fails=q.get("fails", 0) + 1, **({"mid": self.about.mid} if getattr(self.about, "mid", None) else {}))
                waiting += g
        with self.queue_lock:
            self.queue = waiting + self.queue
            self.flying.pop(threading.get_ident(), None)

    def wants(self, ev: dict) -> tuple[bool, bool]:
        """只推指定城市时，没写城市的场次看主催常驻在哪。"""
        ok, hit = super().wants(ev)
        cities = self.cfg["push"]["cities"]
        if ok and not hit and cities and not ev.get("city"):
            ok = any(c in cities for c in self.towns(ev))
        return ok, hit

    def _unsure(self, ev: dict | None) -> bool:
        """还不知道在哪个城市。先留着，等别的来源补上城市再决定推不推。"""
        return bool(ev and self.cfg["push"]["cities"] and not ev.get("city") and not self.wants(ev)[0])

    def _send(self, batch: list[dict], events: dict[int, dict]) -> list[str]:
        items, loose, cities = {}, [], self.cfg["push"]["cities"]
        for q in batch:
            if "text" in q:
                if not cities or self.home.get(norm_name(q.get("author", ""))) in cities:
                    loose.append(q)
            elif (ev := events.get(q["id"])) and self.wants(ev)[0]:
                if q["state"] == "new" and ev.get("status") == "cancelled":  # 头一回说就已经取消的，要写明
                    q = {**q, "state": "updated", "changes": ["状态：取消"]}
                elif "秀动上架" in q["changes"] and ev.get("said") == sources.showstart_id(ev) and not q.get("again"):  # 上一条里已经带着这个编号了
                    q = {**q, "changes": [c for c in q["changes"] if c != "秀动上架"]}
                    if not q["changes"]:
                        continue
                old = items.setdefault(q["id"], {**q, "changes": []})  # 同一场又有变动，并成一行
                old["changes"] += [c for c in q["changes"] if c not in old["changes"]]
        def noted():  # 上一条里已经带着这个编号了。存档是公开的，没推的那几场也一样记
            for i in {q["id"] for q in batch if q.get("id") in events}:
                if sid := sources.showstart_id(events[i]):
                    self.store.patch(i, said=sid)
        if not items and not loose:
            noted()
            return []
        self.about.v = [*items.values(), *loose], next((q["mid"] for q in [*items.values(), *loose] if q.get("mid")), None)
        if not items and len(loose) == 1:  # 只有一条动态：点开看原帖
            return self.push("1 条变动", loose[0]["text"], loose[0]["url"])
        if not loose and len({self._same(q, events[q["id"]]) for q in items.values()}) == 1:
            q = min(items.values(), key=lambda q: events[q["id"]]["date"])
            ev = events[q["id"]]
            err = self.push(*self.message(q["state"], q["changes"], ev, q, [events[i] for i in items]), urgent=self.wants(ev)[1] or "秀动上架" in q["changes"])
            if not err:
                noted()
            return err
        rows = sorted(items.values(), key=lambda q: (not self.wants(events[q["id"]])[1], q["state"] != "new", events[q["id"]]["date"], q["id"]))
        new = [events[q["id"]] for q in rows if q["state"] == "new"]
        lines = [self._line(q, events[q["id"]]) for q in rows] + [q["text"] for q in loose]
        head = "，".join(x for x in (f"{len(new)} 场新演出" if new else "", f"{len(lines) - len(new)} 条变动" if len(lines) > len(new) else "") if x)
        by = Counter(e["city"] for e in new if e.get("city")).most_common(3)
        title = head + ("｜" + " ".join(f"{c}{n}" for c, n in by) if by else "")
        more = [f"还有 {len(lines) - 12} 条，点按查看全部"] if len(lines) > 12 else []
        return self.push(title, "\n".join(lines[:12] + more), self.page + "=" + ",".join(str(q["id"]) for q in rows), urgent=any(self.wants(events[q["id"]])[1] for q in rows))

    @staticmethod
    def _same(q: dict, ev: dict) -> tuple:
        """一样的就能合成一条：连演的几天，购票页和要说的话都相同。"""
        sid = sources.showstart_id(ev)
        return (norm_name(ev["title"]), sid, q["state"], *sorted(q["changes"])) if sid else (q["id"],)

    def _line(self, q: dict, ev: dict) -> str:
        d = ev["date"][5:].lstrip("0").replace("-0", ".").replace("-", ".")
        title = ev["title"] if len(ev["title"]) <= 26 else ev["title"][:25] + "…"
        what = "；".join(q["changes"]) if q["state"] != "new" else "已获批" if q["kind"] == "获批" else ""
        return ("★ " if self.wants(ev)[1] else "") + " ".join(x for x in (d, ev.get("city") or "", title) if x) + (f"（{what}）" if what else "")

    def dump(self) -> dict:
        acc = self.cfg["weibo"]["accounts"]
        return {**{k: getattr(self, k) for k in KEEP}, "queue": [*(q for x in list(self.flying.values()) for q in x), *self.queue], "warned": sorted(self._warned), "delays": list(self.delays), "last": self.last,
                "cookie_set": bool(self.cfg["weibo"]["cookie"]), "auto": [a for a in [*acc, *self.cfg["weibo"].get("off", ())] if a.get("auto")],
                "uids": {a["name"]: a["uid"] for a in acc if a.get("uid") and not a.get("auto")}}

    def due(self, key: str, every: float) -> bool:
        return time.time() - self.last.get(key, 0) >= every

    def _rest(self, low: float = 0, high: float = 0) -> None:
        """间隔从上一次请求发出时算起：等微博回话就要一两秒，不用回了话再从头等。"""
        if self.tape:
            return
        at = getattr(sources.Weibo, "at", None)
        used = max(0.0, time.time() - at) if isinstance(at, float) else 0.0
        (time.sleep if high else self._sleep)(max(0.0, self.cfg["weibo"]["gap"] * random.uniform(0.9, 1.1) - used))

    def scan_weibo(self, deadline: float) -> None:
        paused = time.time() < self.last.get("weibo_pause", 0)
        c = self.cfg["weibo"]
        least = SAFE if time.time() - self.last.get("slowed", 0) < 86400 else GAP
        c["gap"] = gap = min(8.0, max(least, self.last.get("gap", least)))
        if not paused:
            self.last["gap"] = max(least, round(gap * 0.8, 1))
        self.batch, self.login_left = 45, 2 * (time.time() > self.peeked.get("rest", 0))
        wb = sources.Weibo()  # 平时都不登录；小号只用来读一次关注流，和看锁着的主页
        if self.cfg["weibo"]["cookie"] and self.last.get("again", 0) > self.last.get("full", 0) and time.time() - self.last.get("feed", 0) < 240:  # 上一轮提前收尾、这一轮来得早：小号还照原来的间隔用
            self.feed_ok = bool(self.health.get("微博关注流", {}).get("ok"))
        elif self.cfg["weibo"]["cookie"]:
            self.login = sources.Weibo(self.cfg["weibo"]["cookie"])
            if not self.health.get("微博关注流", {}).get("ok"):  # 上次读到了关注流，就不用再问有没有登录：小号一小时里请求越少越不会被拦
                try:
                    why = self.login.why_not_logged_in()
                except Exception as ex:
                    why = str(ex) or type(ex).__name__
                self._mark("微博小号", not why, why)
                if why:
                    self.login = None
                    log.warning("登录失败：%s", self.scrub(why))
                self._rest()
            if self.login:
                if self._guard("微博关注流", lambda: self._poll_feed(wb)):
                    self.login = None  # 出问题就别再用小号去碰
                else:
                    self._mark("微博小号", True)
                self.flush()
                self._rest()
        if self.crew.n:
            self.soft("排期", self.cast.plan, self.store.events(), set(self.near))  # 照记录做之前，先知道近几天哪些团有演出
            self.soft("帮手", self.crew.step, 10, 0, None if paused else wb)
            self.helped = mate.TRUST and self.crew.here()
        self.batch *= 1 + self.helped
        if paused:  # 限流的是访客，小号的关注流上面照看
            return log.info("微博上次触发限流，本次跳过")
        self.round_no += 1  # 每次运行都算新的一轮，上次没看到的账号这次先看
        jobs, streak, down = self.weibo_jobs(wb), 0, set()
        while time.time() < deadline and not self.late():  # 先看时间再取：取出来就记成看过了，取了不看会漏掉这个账号
            job = self.soft("看微博", next, jobs, None)
            if not job:
                return
            name, fn = job
            find = (name or "").startswith(("微博搜索·", "微博反查"))
            if not name or find and time.time() < self.last.get("no_search", 0):
                continue
            self.idle = False
            extra = self._guard(name, fn)
            self.flush()
            if self.idle:
                continue
            down = {*down, name} if extra and "找不到" not in self.health[name]["msg"] else set()
            if len(down) >= 5:
                return log.warning("微博连续五处无法访问，本次停止")
            if not extra or not re.search(r"HTTP \d|登录|访客|验证", self.health[name]["msg"]):
                streak = 0
            elif find:  # 搜索常常单独被拦：停一小时搜索，主页照看
                self.last["no_search"] = time.time() + 3600
                streak += 1
            else:
                streak += 1
            if streak > 1:  # 换一个地方也被拦，才是真的限流；只有一处被拦的先看别的
                self.last.update(weibo_pause=time.time() + extra, slowed=time.time(), gap=min(8.0, round(gap * 1.7, 1)))
                return log.warning("微博触发限流，本次停止")
            if self.crew.n:
                self.soft("帮手", self.crew.step, gap - time.time() + (getattr(sources.Weibo, "at", None) or 0), 1, wb)  # 两次请求之间本来要等着，正好用来照记录做
            self._rest()

    def _side(self, name: str, fn) -> None:
        """跟看微博同时进行的采集：自己有新发现才推，免得把微博那边正要合成一条的拆开。"""
        got: list[int] = []
        self._guard(name, lambda: got.append(fn()) or got[0])
        if got and got[0]:
            self.flush()

    def take_listings(self, items, seeded):
        with self.listing:
            return super().take_listings(items, seeded)

    def _poll_newest(self) -> int:
        items = sources.showstart_newest()
        self.listed.append(len(items))
        got = self.take_listings(items, bool(self.store.meta("seeded:ssnew")))
        self.store.meta("seeded:ssnew", "1")
        return len(got)

    def watch(self, over: threading.Event) -> None:
        """整轮扫描期间一直看着秀动的最新上架：主办常常不预告开票时间，直接上架。查到当场就推。"""
        def look() -> int:
            try:
                return self._poll_newest()
            except Exception:  # 偶尔一次没打开，过一会儿再试；还不行就等下一轮
                over.wait(LOOK / 2)
                return self._poll_newest()
        while not over.is_set():
            got: list[int] = []
            if self._guard("秀动·最新上架", lambda: got.append(look()) or got[0]):
                return
            if got[0]:
                self.flush()
            over.wait(LOOK)

    def chime(self, over: threading.Event) -> None:
        """网页推送也当场就发。没发成的，最后那一步会再发。"""
        while not over.wait(3):
            at = max((q["at"] for q in list(self.wave)), default=0)
            if at > self.chimed and time.time() - at > 3:  # 等一个账号的几条都看完，同一场并成一条
                self.chimed = at
                try:
                    if self.bells() and self.rung[-1]["n"] > self.last.get("chime", 0):
                        self.ring(self.rung)
                        self.last["chime"] = self.rung[-1]["n"]
                except Exception as ex:
                    log.warning("网页推送这次没发成：%s", self.scrub(type(ex).__name__))

    @staticmethod
    def node(how: str, data) -> tuple[str, str]:
        """让 ring.js 做一件事。返回它说的话，和它写回文件里的内容。"""
        edge = Path(__file__).parent.parent / "edge"
        with tempfile.TemporaryDirectory() as d:
            env, f = {"PATH": os.environ.get("PATH", ""), "HOME": d}, Path(d) / "state.json"
            with NODE:
                if not (edge / "node_modules/@edgeone/pages-blob/package.json").exists():
                    try:
                        subprocess.run(["npm", "ci", "--prefix", str(edge), "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error"], check=True, capture_output=True, timeout=60, env=env)
                    except Exception:  # 装到一半的不能留着，下回会当成装好了
                        shutil.rmtree(edge / "node_modules", ignore_errors=True)
                        raise
            f.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
            r = subprocess.run(["node", str(edge / "ring.js"), how, str(f)], check=True, capture_output=True, text=True, timeout=60, env={**env, "TOKEN": os.environ["EDGEONE"]})
            return r.stdout.strip(), f.read_text("utf-8")

    @classmethod
    def ring(cls, rung: list[dict], how: str = "send") -> None:
        log.info("网页推送：%s", cls.node(how, {"rung": rung})[0][-200:])

    @staticmethod
    def brief(text: str, room: int) -> str:
        """苹果一条推送最多 4096 字节，太长的会被退回来。尖括号这类符号转写以后一个占六字节。"""
        size = 0
        for i, c in enumerate(text):
            size += 6 if c in "<>&\u2028\u2029" or c < " " and c != "\n" else 2 if c in '\n"\\' else len(c.encode("utf-8", "replace"))
            if size > room:
                return text[:i].rstrip() + "…（内容过长，已截断）"
        return text

    def letters(self, over: threading.Event | None = None) -> None:
        """访客在网页里写的反馈，发到手机上。手机收到了才从 EdgeOne 上删；没收到的，下一次重新发。
        日志和存档都是公开的，所以两边都只留编号，不留内容。"""
        try:
            done = list(self.heard)
            try:
                got = json.loads(self.node("said", done)[1])
                self._mark(EDGE, True)
            except Exception as ex:
                self._mark(EDGE, False, "多半是 EdgeOne 令牌到期：换一个新的填进 EDGEONE_TOKEN，再运行一次「上线」" if "找不到 EdgeOne 项目" in str(getattr(ex, "stderr", "")) else "连不上 EdgeOne，多半过一会儿自己恢复")
                raise
            with self.sent_lock:
                self.heard = [k for k in self.heard if k not in done]
            told = lambda k: k in self.heard or any(q.get("say") == k for m in self.sent for q in m["q"])
            blind = bool(os.environ.get("GH_TOKEN")) and not self.read_hits()  # 回执这会儿读不到：刚写的先留着，免得没收到就删了
            with self.sent_lock:
                got = [x for x in got if not told(x["k"]) and not (blind and time.time() * 1000 - x.get("at", 0) < 36e5)]  # 发过的在等回执
            whole = lambda x: "\n".join(v for v in (x["t"], x.get("n")) if v)
            parts: list[tuple[list, str]] = []
            for x in got:  # 一下子来很多的，装得下的合成一条
                one = whole(x)
                if len(got) > 3 and parts and self.brief(both := f"{parts[-1][1]}\n\n{one}", 3300) == both:
                    parts[-1] = ([*parts[-1][0], x], both)
                else:
                    parts.append(([x], one))
            misses = 0
            for some, body in parts[:5]:
                if over and over.is_set() or misses > 1:
                    break
                self.about.v = [{"say": x["k"]} for x in some], hashlib.sha256("".join(x["k"] for x in some).encode()).hexdigest()[:16]
                if self.push("问题反馈" if len(some) == 1 else f"问题反馈（{len(some)} 条）", self.brief(body, 3300), extra={"level": "passive"} if now().hour < 8 else None):
                    misses += 1
                    continue
                with self.sent_lock:
                    self.heard += [x["k"] for x in some if not told(x["k"])]  # 这次没有回执可等，发出去就算收到
                log.info("反馈已转到手机")
        except Exception as ex:
            log.warning("反馈这次没有取到：%s", type(ex).__name__)

    def scan_others(self) -> None:
        mine = [c for c in self.cfg["push"]["cities"] if c in sources.AREA]
        todo = Counter(e["city"] for e in self.store.events() if e.get("city") in sources.AREA and not sources.showstart_id(e))
        began = time.time()
        # 要推送的城市每次都看；其他城市按「等着对的场次 × 多久没看」排，看满一分钟为止
        for c in mine + sorted(todo.keys() - set(mine), key=lambda c: -todo[c] * (began - self.last.get(f"秀动·{c}", 0))):
            if c not in mine:
                if time.time() - began > 60 or self.late():
                    break
                self.last[f"秀动·{c}"] = time.time()
            self._side("秀动·各城市", lambda c=c: self._poll_showstart_city(c))
            self._sleep(2)
        if self.late():
            return
        if self.due("showstart", self.cfg["showstart"]["interval"]):
            self.last["showstart"] = time.time()
            for w in self.cfg["showstart"]["keywords"]:  # 不拿关注的团体去搜：搜索词会留在公开的存档里
                self._side(f"秀动·{w}", lambda w=w: self._poll_showstart(w))
                self._sleep(5)
        self._side("秀动·全国", self._poll_showstart_all)
        self._guard("海报·日期", self.posters)
        self._guard("秀动·场地", self.locate)
        self._guard("秀动·场馆", self.halls)
        if self.late():
            return
        if self.due("hk", 1500):
            self.last["hk"] = time.time()
            desk = Desk(self.store)
            self._guard("香港场次", lambda: self._far(desk))
            self._guard(SHOP, desk.shopped)
        if self.due("stall", 5400):
            self.last["stall"] = time.time()
            self._guard("台湾售票页", lambda: self._far(Stall(self.store)))
        if self.due("hub", 600):
            self.last["hub"] = time.time()
            self._guard("台湾场次", Hub(self.store).refresh)  # 读不到就用上次的
        if self.due("approvals", self.cfg["approvals"]["interval"]):
            self.last["approvals"] = time.time()
            for src in self.cfg["approvals"]["sources"]:
                self._guard(f"批文·{src['name']}", lambda src=src: self._poll_approvals(src))
                self._sleep(3)


def online(page: str) -> str:
    """线上网页是哪一次发布的。读不到就是空的。"""
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{page}state.json?{int(time.time())}", headers={"Range": "bytes=0-60", "User-Agent": "radar"}), timeout=8) as r:
            m = re.search(r'"now": "([^"]+)"', r.read(61).decode("utf-8", "ignore"))
        return m[1] if m else ""
    except Exception:
        return ""


def look(engine: CloudEngine, shelf: Pics, eye: Path) -> None:
    """这一轮新来的海报和时间表。有新消息就只取海报，让网页早点更新，时间表下一轮再读。"""
    brief, soft = bool(engine.used or engine.rush), engine.soft

    def tables() -> None:
        if not brief and (shelf.unread(False) or shelf.loose()) and (py := ready(eye)):
            shelf.read(py, 25)
            shelf.covers(10)

    def rest() -> None:
        hub = Hub(engine.store, shelf.dir)
        hub.posters(5 if brief else 15)
        if (eye / "bin").exists():
            shelf.tints(str(eye / "bin" / "python"))
            shelf.originals(str(eye / "bin" / "python"), engine.store.events((now() - dt.timedelta(days=1)).date().isoformat()), engine.pool(), 6 if brief else 20)
            hub.tints(str(eye / "bin" / "python"), TINT)
        shelf.tidy()

    def people() -> None:
        engine.cast.heed(lambda q: written(notes(engine.store, q)))
        engine.cast.plan(engine.store.events(), set(engine.near))
        shelf.faces([*engine.cast.faces(), *(m["p"] for h in sorted(Desk(engine.store).weibo) for m in engine.cast.crew(h) if m.get("p"))], 6 if brief else 20, str(eye / "bin" / "python") if (eye / "bin").exists() else "")

    def moved() -> None:
        for e, what, url in shelf.moved(engine.store.events((now() - dt.timedelta(days=1)).date().isoformat()), engine.pool()):
            engine.notify_event("updated", [what], e, {"kind": "主催", "url": url})
        engine.flush()
        if left := len(shelf.unread()):
            log.info("待识别图片 %d 张", left)
    for what, step in (("收图", shelf.finish), ("封面", shelf.covers), ("读图", tables), ("图片", rest), ("成员照片", people), ("时间表变动", moved)):
        soft(what, step)
    if WOES:
        engine.slips["扫描·时间表"] = "、".join([*WOES.values()][:3])
        log.warning("有几场的时间表没弄出来：%s", engine.slips["扫描·时间表"])


def placed(e: dict) -> dict:
    """照着各团行程占的位，写明了是哪个馆的，写在场馆名后面：「MAO Livehouse 中大二号馆」。"""
    full = f"{e['venue']} {e['wing']}" if e.get("wing") and e.get("venue") and not wing(e["venue"]) and "venue" not in hand.fixed(e) else None  # 更正表里写着「SD Livehouse 南馆」的，不再写一遍
    return {**e, "venue": full, "title": e["title"].replace(e["venue"], full, 1)} if full else e


class Places:
    """每一场在地图上的哪个点：[纬度, 经度, 场地名, 详细地址]。没有秀动页面的，借用同一家场地的。"""

    def __init__(self, store):
        self.store, self.said = store, None
        self.own = {k.partition(":")[2]: v for k in store.meta_keys("spot:") if (v := json.loads(store.meta(k)))}
        self.known = [(v, set(self.key(v[2])), set(self.road(v[3]))) for v in self.own.values()]
        self.found = {k[5:]: v for k in store.meta_keys("hall:") if (v := json.loads(store.meta(k)).get("spot"))}

    @classmethod
    def tag(cls, e: dict) -> str:
        return f"{e['city']}:{' '.join(sorted({*cls.key(e['venue'])}))}"

    @staticmethod
    def key(v: str | None) -> list[str]:
        """「中大Mao LiveHouse(1号馆)」和「MAO Livehouse广州中大店（二号馆）」都是 {中大, mao}。"""
        v = re.sub(r"live\s*house|(?<![a-z])live(?![a-z])", " ", bare_venue(v).lower())
        v = re.sub("|".join(CITIES) + r"|音乐|[一二三四五六七八九十\d]号|[一二三四五六七八九十](?=店|馆)|[南北]馆|场?馆|店", " ", v)
        return [norm_name(x) for x in re.findall(r"[a-z\d]+|[\u4e00-\u9fff]+", v)]

    @staticmethod
    def no(v: str | None) -> str:
        """几号馆。"""
        m = re.search(r"([一二三四五六七八九十]|\d+)\s*号?馆", unicodedata.normalize("NFKC", v or ""))
        return "" if not m else str("一二三四五六七八九十".find(m[1]) + 1 or m[1])

    @staticmethod
    def road(v: str | None) -> list[str]:
        return [m[1][-3:] + m[2] for m in re.finditer(r"([\u4e00-\u9fff]+?(?:路|街|道|巷))\s*(\d+(?:-\d+)?)\s*号", unicodedata.normalize("NFKC", v or ""))]

    def of(self, e: dict) -> list | None:
        if v := self.own.get(sources.showstart_id(e) or ""):
            return v[:4]
        if not e.get("venue") or not e.get("city"):
            return None
        some = [e["venue"], *(p for p in re.split(r"[&＆]", e["venue"])[:3] if p != e["venue"]), *filter(None, [hall_at(e["venue"])])]  # 「某某空间(某店)& 某某 LIVE」：两处挨着；「聚8场」：换成场馆的全名再找
        return next((s for v in some if (s := self.near(v, e["city"]))), None) or self.found.get(self.tag(e))

    def road_of(self, venue: str, city: str) -> str | None:
        """地图上还没有的场馆，各家帖子里写的地址：两个以上的号都这么写才用；详略不同的取都写了的那一段，互相对不上的不用。"""
        if self.said is None:
            self.said = {}
            trips = [json.loads(self.store.meta(k) or "{}") for k in self.store.meta_keys("trip:")]
            for at, text, who in (*((e["city"], e["venue"], {s["author"] for s in e["sources"]}) for e in self.store.events("") if e.get("venue")),
                                  *((b["days"][d][0], x, {b["name"]}) for b in trips for d, w in b.get("what", {}).items() if d in b["days"] for x in w.split("\n"))):
                if got := road_said(text):
                    self.said.setdefault((at, got[0]), {}).setdefault(got[1], []).append(who)
        roads = self.said.get((city, hall_at(venue)), {})
        good = [x for x in roads if all(x in y or y in x for y in roads) and any(not a & b for a, b in itertools.combinations([w for y, ws in roads.items() if x in y for w in ws], 2))]
        return max(good, key=len, default=None)

    def near(self, venue: str, city: str) -> list | None:
        venue = re.sub("喜邻里(?:商业中心)?", "粤發LIVE", venue) if city == "广州" and not re.search("粤[发發]", venue) else venue  # 粤發LIVE 就在喜邻里
        name, road = set(self.key(venue)), set(self.road(venue))
        whole = norm_name(re.sub(rf"^\W*{city}市?", "", bare_venue(venue)))  # 「聚一场8号馆」写在别场的地址里
        whole = [w for w in (whole, norm_name(re.sub(rf"^\W*{city}市?|[(（].*", "", venue))) if len(w) > 2 and re.search("[\u4e00-\u9fff]{2}", w)]
        for same in (lambda v, k, r: bool(road & r), lambda v, k, r: len("".join(name)) > 1 and name == k, lambda v, k, r: any(w in norm_name(x) for x in v[2:4] for w in whole)):
            hits = [v for v, k, r in self.known if v[4] == city and same(v, k, r)]
            if hits and all(abs(v[0] - hits[0][0]) + abs(v[1] - hits[0][1]) < .004 for v in hits):  # 几个点离得远，说明是同名的分店，分不清就不猜
                hits = [v for v in hits if self.no(v[2]) == self.no(venue) != ""] or hits
                return [*hits[0][:2], *(("", hits[0][3]) if road or name != set(self.key(hits[0][2])) and not any(w in norm_name(hits[0][2]) for w in whole) else hits[0][2:4])]
        return None


SITE, SEEK = "https://www.diouleida.com/", "7c1e9d04b86f4a5fa3d25b90e6f81c47"  # 给大家用的网址；告诉搜索引擎网页有更新时出示的公开口令


def shell(out: Path, repo: str, own: bool = False, say: bool = False, push: str = "") -> str:
    """网页本身，不含数据。own：放在自己的域名上给大家用的那一份；say：能在网页里直接提交反馈。"""
    out.mkdir(parents=True, exist_ok=True)
    for f in ("icon.svg", "icon-180.png", "icon-192.png", "icon-512.png", "icon-mask.png", "kuaile.woff2", "kuaile-OFL.txt", "manifest.webmanifest"):
        shutil.copy(WEB / f, out / f)
    extra = (" data-own" if own else "") + (" data-say" if own and say else "") + (f' data-push="{push}"' if own and re.fullmatch(r"[\w-]{80,}", push) else "")
    (out / "sw.js").write_text((WEB / "sw.js").read_text("utf-8").replace("%REPO%", repo).replace("%OWN%", extra), "utf-8")
    page = (WEB / "index.html").read_text("utf-8")
    ver = hashlib.sha256(page.encode()).hexdigest()[:10]  # 桌面图标打开的旧网页靠它知道有新版
    page = page.replace('<html lang="zh-CN">', f'<html lang="zh-CN" data-cloud="https://github.com/{repo}"{extra} data-ver="{ver}">', 1)
    if own:  # 搜得到的只有自己域名上的这一份
        head = f'<title>地偶雷达｜地下偶像演出场次、开票时间与时间表</title>\n<meta name="apple-mobile-web-app-title" content="地偶雷达"><meta name="description" content="地偶雷达：全国地下偶像（地偶）演出日历，查看各城市的场次、开票时间、时间表和出席成员。"><link rel="canonical" href="{SITE}"><meta name="msvalidate.01" content="1222A4A3F7F6B80949112745C334A58E">'
        for f, text in {"robots.txt": f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n", f"{SEEK}.txt": SEEK, "sitemap.xml": f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{SITE}</loc><changefreq>hourly</changefreq></url></urlset>\n'}.items():
            (out / f).write_text(text, "utf-8")
    else:
        head = '<meta name="robots" content="noindex"><title>地偶雷达</title>'
    (out / "index.html").write_text(page.replace("<title>地偶雷达</title>", head, 1), "utf-8")
    return ver


_HERS = re.compile(r"生日|生[诞誕]|birthday|b-?day|毕业|畢業|卒業|出道|引退", re.I)
_OWN = re.compile(r"周年|週年|anniv|最终|最終|专场|one ?man|\bom\b|om$|off会|解散|毕业", re.I)


_COUNTED = re.compile(r"(?:day|d|night)\W?\d(?!\d)|第[一二三四1-4][天日夜]|[初两二三]日目|[初首]日", re.I)


def nth(events: list[dict]) -> dict[int, str]:
    """同一条帖子公布的连着几天、名字一样的场次，是第几天：{场次: "DAY1"}。漫展里地偶不一定天天有，数不准，不数。"""
    runs, out = {}, {}
    for e in events:
        if e.get("act") or e.get("base") or not e.get("title") or is_fair(e["title"]) or _COUNTED.search(e["title"]) or e["title"].endswith(("拼盘演出", "（名字待公布）")):
            continue
        for u in {s["url"] for s in e["sources"] if s.get("url") and s["kind"] != "团体"}:
            runs.setdefault((norm_name(e["title"]), e.get("city"), u), {}).setdefault(e["date"], {})[e["id"]] = e
    for days in sorted(runs.values(), key=len):
        run = []
        for d in [*sorted(days), None]:
            if run and (d is None or dt.date.fromisoformat(d) - dt.date.fromisoformat(run[-1]) != dt.timedelta(days=1)):
                if len(run) > 1 and not any(e.get("day") for x in run for e in days[x].values()):
                    out.update({i: f"DAY{n}" for n, x in enumerate(run, 1) for i in days[x]})
                run = []
            run.append(d)
    return out


def by_day(events: list[dict], team=norm_name) -> None:
    """主催一条帖子写了连着两天，出演名单合在一起：两天的时间表都出来了，只在另一天上台的，这一天就不列。"""
    on = lambda e: {team(r["n"]) for t in e.get("tt") or () for r in t["rows"] if not r.get("rest")}
    posts, gone = {}, {}
    for e in events:
        for s in e["sources"]:
            if s["kind"] != "团体" and len(on(e)) > 4:
                posts.setdefault(s["url"], []).append(e)
    for days in posts.values():
        for a, b in itertools.permutations(days, 2):
            if a["date"] != b["date"] and {*map(team, a["lineup"])} == {*map(team, b["lineup"])}:
                gone.setdefault(a["id"], set()).update(on(b) - on(a))
    for e in events:
        if off := gone.get(e["id"]):
            e["lineup"] = [n for n in e["lineup"] if team(n) not in off]


def portraits(e: dict, homes: dict[str, str], cast: dict) -> list[str]:
    """还没有海报的：演出名写着谁的生诞、毕业，先用她的照片；一个团自己的周年、最终场，用在籍成员的。正式海报出来就换掉。"""
    flat = lambda s: unicodedata.normalize("NFKC", s or "")
    title, teams = flat(e["title"]), list(dict.fromkeys(h for n in e["lineup"] if (h := homes.get(n)) in cast))
    bare = title
    for n in sorted((flat(n) for n, h in homes.items() if h in teams), key=len, reverse=True):
        bare = re.sub(re.escape(n), "\n", bare, flags=re.I)
    if _HERS.search(bare):
        hits = {}
        for m in (m for h in teams for m in cast[h]["m"] if m[4]):
            n, r = flat(m[1]), flat(m[2])
            at = bare.find(n) if len(n) > 1 else x.start(1) if n and (x := re.search(rf"(?:^|[\W_])({re.escape(n)})\s*(?={_HERS.pattern})", bare, re.I)) else -1
            said = re.match(r"\s*([A-Za-z]{3,})", bare[at + len(n):]) if at >= 0 else None
            if said and r and norm_name(said[1]) != norm_name(r) and not re.match("(?i)birth|live|one|happy", said[1]):
                continue  # 重名的另一位
            if at < 0 and len(r) > 2 and (x := re.search(rf"(?i)(?<![a-z]){re.escape(r)}(?![a-z])", bare)):
                at = x.start()
            if at >= 0:
                hits.setdefault(m[4], at)
        if hits:
            return sorted(hits, key=hits.get)[:4] if len(hits) < 5 else []
    if len(teams) == 1 == len(e["lineup"]) and _OWN.search(title) and not re.search("拼盘|主催", title):
        x = cast[teams[0]]
        return [m[4] for i, m in enumerate(x["m"]) if m[4] and (len(m) < 7 or not m[6]) and "飞行" not in m[7:]][:4]
    return []


def premieres(engine: CloudEngine, events: list[dict], rows: list[dict], homes: dict[str, str]) -> None:
    """标出哪个团在哪一场第一次登台：同一个团只标最早的那一场。"""
    raw, days, done = {e["id"]: e for e in rows}, engine.cast.debuts(), set()
    who = lambda n: homes.get(n) or engine.homes.of(n) or norm_name(n)
    first: dict[str, str] = {}
    for e in [*engine.store.events("2000-01-01"), *(e for e in events if "who" not in e)]:
        for n in {*e["lineup"], *(r["n"] for t in e.get("tt") or () for r in t["rows"])}:
            first[who(n)] = min(e["date"], first.get(who(n), "9"))
    for e in sorted((e for e in events if "who" not in e and e["id"] in raw and e.get("status") != "cancelled"), key=lambda e: (e["date"], e.get("start") or "99")):
        up = lambda n: first.get(who(n), "9") < e["date"] or days.get(who(n), e["date"]) != e["date"] or engine.cast.before(who(n), e["date"]) or who(n) in done
        shots = [n for s in raw[e["id"]]["sources"] for p in s.get("pics") or () if (n := notes(engine.store, p))]
        known = list(dict.fromkeys([*(r["n"] for t in e.get("tt") or () for r in t["rows"]), *e["lineup"]]))
        lines, stamps = [x for n in shots for x in written(n) or ()], [x for n in shots for x in stamped(n.get("rows") or [], lambda s: match(s, known))]
        hand = [n for n in e.pop("new", None) or () if who(n) not in done]  # 核对过写在更正表里的也算；后来官宣了更早的一场，就只标那一场
        if new := list(dict.fromkeys([*hand, *firsts({**e, "sources": raw[e["id"]]["sources"]}, homes, days, up, lines, stamps)])):
            e["new"] = new
            done |= {who(n) for n in new}


def together(names: list[str]) -> str:
    """几个名字合成一个：同一位的生诞两家都写了、演出名里已经带着的，只留写得全的那个。"""
    out: list[str] = []
    for n in names:
        i = next((i for i, x in enumerate(out) if named_in(n, x) or named_in(x, n) or born(n) and born(x) and feted(n, x) and fete(n) == fete(x)), None)
        if i is None:
            out.append(n)
        elif len(norm_name(n)) > len(norm_name(out[i])):
            out[i] = n
    return " × ".join(out)


def settled(e: dict) -> dict:
    """时间、地点都公布了：只是当天也去同一座城市的团，不再往里列。照团体自己的行程占的位（act），阵容本来就靠行程凑，照旧。"""
    if not e.get("near") or e.get("act") or not e.get("venue") or not (e.get("start") or e.get("open")):
        return e
    off = {*e["near"]} - {*(e.get("there") or ())}
    return {**e, "lineup": [n for n in e["lineup"] if n not in off], "near": [n for n in e["near"] if n not in off] or None}


def fold(rows: list[dict]) -> list[dict]:
    """寿星自己的预告和照着各团行程占的位，说的是同一场：合成一条，用预告的名字，阵容、场地两边凑齐。寿星以外的团只是推断的，记在 near。日程没写城市的，城市空着。"""
    rows = [{**e, **({"city": None} if e.get("base") and "city" not in hand.fixed(e) else {}), **({"near": None} if e.get("near") and "lineup" in hand.fixed(e) else {})} for e in rows]  # 更正.txt 里写了城市、阵容的，就不是推断的了
    rows = [settled(e) for e in rows]
    by, new, gone = {e["id"]: e for e in rows}, {}, set()
    named = lambda x: [] if "名字待公布" in x["title"] or x.get("start") and x["title"].endswith("演出") else [x["title"]]  # 行程里写着活动名的；「某团 某某剧场演出」只是写了几点在哪上台
    for x in rows:
        if not (hers := [by[i] for i in x.get("fold") or () if i in by]):
            if x.get("feast") and "title" not in hand.fixed(x):  # 行程那一行就写着「生日sp」
                new[x["id"]] = {**x, "title": together([*named(x), *x["feast"]]), "tags": [*(x.get("tags") or ()), *["生诞"] * any(map(born, x["feast"]))]}
            continue
        a, *more = hers
        gone |= {e["id"] for e in (x, *more)}
        kept = hand.fixed(a)
        near = set() if "lineup" in kept else ({n for e in (x, *hers) for n in e.get("near") or ()} | ({*x["lineup"]} if str(x.get("act") or "").isdigit() else set())) - {n for e in hers for n in e["lineup"] if n not in (e.get("near") or ())}
        new[a["id"]] = {**a, "title": a["title"] if "title" in kept else together([*named(x), *(shown(e["title"]) for e in hers), *(x.get("feast") or ())]), "city": a.get("city") or x.get("city"), "venue": x["venue"] if x.get("venue") and not stages(a.get("venue")) and "venue" not in kept else a.get("venue") or ("venue" not in kept and next((e["venue"] for e in more if e.get("venue")), None) or None),
                        "lineup": a["lineup"] if "lineup" in kept else list(dict.fromkeys([*(n for e in hers for n in e["lineup"]), *x["lineup"]])), "starred": any(e.get("starred") for e in (x, *hers)),
                        "near": [n for n in dict.fromkeys(n for e in (*hers, x) for n in e["lineup"]) if n in near] or None,
                        "sources": [*{s["url"]: s for e in (x, *more, a) for s in e["sources"]}.values()][::-1], "was": [w for e in (a, x, *more) for w in (*(e.get("was") or ()), *(() if e is a else (f"{e['id']}|{e['first_seen']}",)))]}
    return [new.get(e["id"], e) for e in rows if e["id"] not in gone]


def put_out(engine: CloudEngine, out: Path, *a) -> tuple[str, str]:
    """生成网页。哪一场的数据坏了，就把那一场先放一边，别的照常更新。"""
    store = engine.store

    def works(ids: set[int]) -> bool:
        store.aside = every - ids
        try:
            with tempfile.TemporaryDirectory() as d:
                publish(engine, Path(d), *a)
            return True
        except Exception:
            return False

    def broken(ids: list[int]) -> list[int]:  # 对半分着找
        if works(set(ids)):
            return []
        half = len(ids) // 2
        return ids if len(ids) == 1 else broken(ids[:half]) + broken(ids[half:])
    try:
        return publish(engine, out, *a)
    except Exception as ex:
        if engine.strict:
            raise
        log.error("生成网页出错，找是哪一场\n%s", traceback.format_exc())
        every, why = {e["id"] for e in store.events("")}, ex
    try:
        if not works(set()):
            raise why
        bad = broken(sorted(every))
        store.aside = set(bad)
        engine.slips["扫描·生成网页"] = f"{type(why).__name__}（场次 {'、'.join(map(str, bad[:5]))}）"
        return publish(engine, out, *a)
    finally:
        store.aside = set()


_INNER = {"met", "there", "namer", "block", "pv", "hosts", "detailed", "retried", "redated", "traced", "guests"}  # 自己记事用的，网页上不看，不公开


def publish(engine: CloudEngine, out: Path, repo: str, cities: list[str] = (), shelf: Pics | None = None, fans: list[str] = ()) -> tuple[str, str]:
    """生成可以直接放上 GitHub Pages 的网页。"""
    ver = shell(out, repo)
    full = public_config(engine.cfg)
    cfg = {"accounts": full["accounts"], "roles": full["roles"], "cities": [], "groups": [], "companies": []}
    health = {k: v for k, v in engine.health.items() if not k.startswith(PRIVATE)}
    engine.link_apps()
    at = now().isoformat()

    def home(e: dict) -> str | None:
        """没写城市的，按主催常驻的城市归类，跟推送时一样。"""
        at = [] if e.get("city") else engine.towns(e)
        return None if not at else at[0] if at[0] in engine._crowd(e) else next((c for c in at if c in cities), at[0])
    rows, groups = fold([{**placed(e), "lineup": tonight(e)} for e in engine.store.events((now() - dt.timedelta(days=1)).date().isoformat())]), engine.pool() if shelf else []
    where, lent, came = Places(engine.store), {e["id"]: e["lent"] for e in rows if e.get("lent")}, {e["id"]: [*e["came"]] for e in rows if e.get("came") and not e["lineup"]}  # 帖子里没写阵容的：海报上读出来的后面，接上自己说要来的团
    events = [{**{k: v for k, v in e.items() if k not in ("told", "said", "ran", "rang", "fold", "lens", "off", "came", "lent", "feast", "wing", "base", "hand", "hide")}, "spot": where.of(e), **({k: v for k, v in shelf.dress(e, rows, groups, engine.cast.times(e, rows), engine.cast.stages(e, rows)).items() if k not in hand.fixed(e)} if shelf else {}),
               "sources": [{k: v for k, v in s.items() if k not in ("pics", "pics_at", "more", "fresh", "born", "rows", "spots", "ends", "uni", "slot", "for", "cam", "dj", "one", "new", "host", "still", "hand", "kept", "turn", "bill")} for s in e["sources"]], "ticket_url": buy_page(e.get("ticket_url")), "shop": shop_url(e.get("ticket_url")) or e.get("shop"), "sell": bool(shop_url(e.get("ticket_url"))), "app": engine.app_link(sources.showstart_id(e)), "home": home(e), **({"uni": u} if (u := next((s["uni"] for s in e["sources"] if s.get("uni")), None)) else {})} for e in rows]
    events = [e if e["lineup"] else {**e, "lineup": engine.cast.whose(e["title"], e.get("plan"))} for e in events]
    events = [{**e, "venue": lent[e["id"]], "spot": where.of({**e, "venue": lent[e["id"]]})} if e["id"] in lent and not e.get("venue") else e for e in events]  # 帖子和海报都没写在哪，照来的团的行程写
    events = [{**e, "lineup": [*e["lineup"], *(n for n in came[e["id"]] if not match(n, e["lineup"], strict=True))]} if e["id"] in came else e for e in events]
    hub = Hub(engine.store, shelf.dir if shelf else None)
    events = [without({**e, "old": {k: v for k, v in (e.get("old") or {}).items() if e.get(k) and v not in (e[k], e[k].replace("T", " "))}}) for e in events if e["date"] >= at[:10] or running(e, now())]
    events = hub.fill(events)
    more = [{**e, "aft": x} if (x := after(e, e.get("tt") or [])) else e for e in hub.events(rows)]
    events = [e if e.get("pic") else {**e, **hub.flyer(e)} for e in events]
    events += [{**e, "tags": [*(e.get("tags") or []), "生诞"]} if born(e["title"]) and "生诞" not in (e.get("tags") or []) else e for e in more if e["date"] >= at[:10] or running(e, now())]
    events, cities = [gather(hand.bare(e)) for e in events], list(dict.fromkeys(map(region, cities)))
    by_day(events, lambda n: engine.homes.of(n) or norm_name(n))
    for e in events:
        if "生诞" not in (e.get("tags") or []) and "tags" not in hand.fixed(e) and any(born(r["n"]) for t in e.get("tt") or [] for r in t["rows"]):
            e["tags"] = [*(e.get("tags") or []), "生诞"]  # 时间表里排了「某某生日SP」
        if "免费" in (e.get("tags") or []) and "tags" not in hand.fixed(e) and charged(e.get("prices") or []):
            e["tags"] = [t for t in e["tags"] if t != "免费"]
        if re.search(r"band\s?set", e["title"], re.I) and "带乐队" not in (e.get("tags") or []):
            e["tags"] = [*(e.get("tags") or []), "带乐队"]
        if e.get("city") == "上海" and e.get("venue"):
            e["venue"] = e["venue"].replace("黄埔区", "黄浦区")  # 帖子常写错字
        if e.get("venue"):
            road = where.road_of(e["venue"], e["city"]) if e.get("city") and not e.get("spot") and hall_at(e["venue"]) and not _STREETS.search(e["venue"]) else None
            e["venue"] = hall_name(e["venue"], e.get("city")) + (f"（{road}）" if road else "")  # 「喜邻里」：商场里的那家场馆叫什么
    events.sort(key=lambda e: e["date"])
    own = alone([*{e["id"]: e for e in [*events, *engine.store.events("")]}.values()])
    days = nth([*{e["id"]: e for e in [*events, *engine.store.events("")]}.values()])
    events = [{**e, "day": days[e["id"]]} if e["id"] in days and "day" not in hand.fixed(e) else e for e in events]
    events = [{**e, "own": 1} if e["id"] in own else e for e in events]
    lengths(engine.store, events)
    for name in {n for e in events for n in (f"{e.get('pic')}.jpg", f"{e.get('pic')}.webp", *(f"{a}{t['pic']}{b}" for t in e.get("tt", []) if t["pic"] for a, b in (("", ".webp"), ("o_", ".jpg"))))} if shelf else ():
        if (f := shelf.dir / name).exists():
            (out / "p").mkdir(exist_ok=True)
            shutil.copy(f, out / "p" / name)
    if shelf:
        spell(events, groups, engine.store.view((now() - dt.timedelta(days=90)).date().isoformat()))
    names = {n for e in events if "who" not in e for n in [*e["lineup"], *(r["n"] for t in e.get("tt", []) for r in t["rows"] if not r.get("rest") and not r.get("dj"))]}
    homes, solo = {n: u for n in sorted(names) if (u := engine.homes.of(n))}, {}
    for e in events:
        for n in (r["n"] for t in e.get("tt", []) for r in t["rows"] if r["n"] not in homes and "who" not in e):
            if u := engine.homes.hers(n, e["id"]):
                for x in {n, *(g for g in e["lineup"] if g not in homes and n.startswith(g + ":"))}:  # 时间表写「初雪:小雪生诞SP」，阵容里只写「初雪」
                    solo.setdefault(x, set()).add(u)
    for e in events:  # 同一个团写了两种名字的，留时间表上的那个
        if "who" in e:
            continue
        tt, one = {r["n"] for t in e.get("tt", []) for r in t["rows"]}, {}
        for n in sorted(e["lineup"], key=lambda n: n not in tt):
            if n in homes and not _SOLO.search(n):
                one.setdefault(homes[n], n)
        who = lambda n: homes.get(n) or engine.homes.of(n) or norm_name(n)
        near, sure = ({who(n) for n in some} for some in (e.get("near") or (), [*tt, *(n for n in e["lineup"] if n not in (e.get("near") or ()))]))
        e["lineup"] = [n for n in e["lineup"] if n not in homes or _SOLO.search(n) or one[homes[n]] == n]
        if near := [n for n in e["lineup"] if who(n) in near - sure]:  # 只是照行程推断的那几个团，写法跟着阵容；上了时间表的不算
            e["near"] = near
        else:
            e.pop("near", None)
    homes |= {n: u.pop() for n, u in sorted(solo.items()) if len(u) == 1}  # 两场的「某某生日SP」不是同一个人，就都不跳转
    have = (lambda pid: shelf.face(pid).exists()) if shelf else (lambda pid: False)
    premieres(engine, events, rows, homes)
    both = Desk(engine.store).weibo
    homes |= {n: u for e in events if "who" in e for n in e["lineup"] if (u := engine.homes.known.get(norm_name(n))) in both}  # 在微博也有主页的港台团体
    crews = engine.cast.tell(homes, have, Counter(n for e in events for n in e["lineup"]))
    hub.adopt(events, homes, crews)
    cast = {**crews, **hub.cast(events)}
    for x in cast.values():
        for m in [*([[0, 0, 0, 0, x["l"]]] if x.get("l") else []), *x["m"], *(m for s in x.get("s", {}).values() for m in [*s.get("g", ()), *s.get("p", ())])]:
            if m[4]:
                (out / "p").mkdir(exist_ok=True)
                shutil.copy(shelf.face(m[4]), out / "p")
    for e in events:
        if not e.get("pic") and "who" not in e and (some := portraits(e, homes, cast)):
            e["lend"] = some
        e["title"], (e["sale_at"], some, on) = shown(e["title"]), opens(e)
        e.pop("tix", None)
        e.update({**({"tix": some} if some else {}), **({"ing": 1} if on else {})})
    who = json.dumps(cast, ensure_ascii=False, separators=(",", ":"))
    # 办过场次的城市都算，暂时没有场次的也能先订阅
    towns = sorted(c for c in {region(e.get("city") or e.get("home")) for e in [*engine.store.events(""), *events]} | set(cities) if c and re.fullmatch(r"\w+", c))
    (out / "cast.json").write_text(who, "utf-8")
    (out / "state.json").write_text(json.dumps({
        "now": at, "ver": ver, "events": [{k: v for k, v in e.items() if k not in _INNER} for e in events], "homes": homes, "cast": hashlib.sha256(who.encode()).hexdigest()[:10], "health": health, "delay": engine.median_delay(),
        "config": cfg, "push": {"groups": list(fans), "cities": list(cities), **({k: engine.rang[k] for k in ("at", "title", "got")} if engine.rang else {})}, "candidates": [c for c in engine.store.candidates() if c["n"] > 1 and not re.search(r"(?i)mall$|商场|购物中心|百货|广场$", c["name"])],
        "towns": towns}, ensure_ascii=False), "utf-8")
    return ver, at


_KANA = str.maketrans("ァィゥェォャュョッぁぃぅぇぉゃゅょっ", "アイウエオヤユヨツあいうえおやゆよつ")


def spell(events: list[dict], pool, past: list[dict] = ()) -> None:
    """同一个团在各场用同一种写法。港澳的照整理好的名册，不动。past：存档里近来的场次，也数进去；不然演过一场，「某某!」就又变回账号上的写法。"""
    mine = [e for e in events if "who" not in e and e.get("city") not in ("香港", "澳门")]
    acts = lambda t: [r for r in t["rows"] if not r.get("rest") and not r.get("dj")]
    shown = Counter(n for e in mine for n in {*e["lineup"], *(r["n"] for t in e.get("tt") or () for r in acts(t))})
    now_on = [*shown]
    shown += Counter(n for e in past if e.get("city") not in ("香港", "澳门") for n in {*e["lineup"]})
    same = {n: pool.usual(n, shown) for n in [*now_on, *(n for e in mine for n in e.get("out") or ())]}
    for e in mine:
        for t in e.get("tt") or ():
            t["rows"] = [{**r, "n": re.sub(r"(?<=[\u3040-\u9fff\d ])sp(?![a-z])", "SP", same.get(r["n"], r["n"]))} for r in t["rows"]]
        e["lineup"] = list(dict.fromkeys(same[n] for n in e["lineup"]))
        if e.get("new"):
            e["new"] = [same.get(n, n) for n in e["new"]]
        if e.get("near"):
            e["near"] = list(dict.fromkeys(same.get(n) or pool.usual(n, shown) for n in e["near"]))  # 阵容照图改过写法的，也一样改
        if out := e.get("out"):
            e["out"] = {same[k]: v for k, v in out.items()} if isinstance(out, dict) else [same[n] for n in out]
    shown, forms, seen = Counter(n for e in events for n in {*e["lineup"]}), defaultdict(set), {same[n] for n in now_on}  # 只差符号、假名大小的（「Flora・Fiore」「Flora Fiore」「クレシエンテ」「クレシェンテ」），港澳台的也一起统一
    for n in shown:
        forms[re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", n).lower()).translate(_KANA)].add(n)
    best = {n: max(v, key=lambda s: (s in seen, shown[s], bool(re.search("[ァィゥェォャュョッぁぃぅぇぉゃゅょっ]", s)), len(s), s)) for k, v in forms.items() if len(v) > 1 and len(k) > 3 for n in v}
    for e in events if best else ():
        e["lineup"] = list(dict.fromkeys(best.get(n, n) for n in e["lineup"]))
        for t in e.get("tt") or ():
            t["rows"] = [{**r, "n": best.get(r["n"], r["n"])} for r in t["rows"]]
        if e.get("near"):
            e["near"] = list(dict.fromkeys(best.get(n, n) for n in e["near"]))
        if isinstance(out := e.get("out"), dict):
            e["out"] = {best.get(k, k): v for k, v in out.items()}
        if isinstance(who := e.get("who"), dict):  # 主页也跟着换成统一后的名字
            e["who"] = {best.get(k, k): v for k, v in who.items()}


def lengths(store: Store, events: list[dict]) -> None:
    """时间表上演到几点，记下来当以后的参考；没写几点散场的，按同一家以往演多久来估。"""
    mins, past = lambda t: int(t[:2]) * 60 + int(t[3:5]), []
    begin = lambda e: mins(t) if (t := e.get("start") or e.get("open")) else None
    ran = {e["id"]: e["last"] - a for e in events if e.get("last") and len(e.get("tt") or ()) == 1 and (a := begin(e)) is not None and e["last"] > a}
    for e in store.events(""):
        if (new := ran.get(e["id"], e.get("ran"))) != e.get("ran"):
            store.patch(e["id"], ran=new)
        a = begin(e)
        if long := new or (mins(e["end"]) - a) % 1440 if a is not None and (new or e.get("end")) else 0:
            past.append((e["id"], hosts(e), len(tonight(e)), long))
    for e in events:
        if not e.get("last") and not e.get("end") and not e.get("est") and (z := guess(e, [p[1:] for p in past if p[0] != e["id"]])):
            e["est"] = z


def without(e: dict) -> dict:
    """取消出演的：阵容里拿掉，时间表上标出来。"""
    if not (out := e.get("out")):
        return e
    left = playing(e)
    left = [n for n in left if not (k := match(n, list(out), strict=True)) or k in e["lineup"]]  # 阵容后来换了更准的写法
    for t in e.get("tt") or []:
        for r in t["rows"]:
            if not r.get("rest") and match(whose(r["n"]), [*left, *out]) in out:
                r["off"] = 1
    return {**e, "lineup": left}


def running(e: dict, at: dt.datetime) -> bool:
    """昨晚开始、过了零点还在演，或者还在终特的。终特没写到几点的，算两小时。"""
    mins = lambda t: int(t[:2]) * 60 + int(t[3:5])
    begin = mins(t) if (t := e.get("start") or e.get("open")) else None
    end = e.get("last") or (mins(e["end"]) + 1440 * (begin is not None and mins(e["end"]) < begin) if e.get("end") else e.get("est") or e.get("fin") or (begin or 0) + 120)
    return begin is not None and dt.datetime.fromisoformat(e["date"]) + dt.timedelta(minutes=max(end + 120, (e.get("aft") or [0, 0])[1] or 0)) > at


def fingerprint(engine: CloudEngine, shelf: Pics | None = None) -> str:
    rows = [{k: v for k, v in e.items() if k != "updated"} for e in engine.store.events()]
    if shelf:
        rows += [getattr(engine, "rang", None), engine.store.meta("hub"), engine.store.meta("hk"), engine.store.meta("stall"), engine.store.meta("hub-who"), sorted(f.name for f in shelf.dir.iterdir() if not f.name.startswith("a_")), sorted(engine.store.meta_keys("pic:")), sorted((k, v) for k in engine.store.meta_keys("look:") if '"a"' in (v := engine.store.meta(k))), sorted((k, engine.store.meta(k)) for x in ("seat:", "her:", "stand:") for k in engine.store.meta_keys(x)), sorted(k for k in engine.store.meta_keys("who:") if '"uid"' in engine.store.meta(k))]
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def front(env: dict) -> str:
    """推送点开的网页：有自己的域名就用自己的，GitHub 的网址国内常常打不开。"""
    owner, _, name = env.get("GITHUB_REPOSITORY", "").partition("/")
    return SITE if env.get("EDGEONE") else f"https://{owner.lower()}.github.io/{name}/"


def ring() -> None:
    """发一条测试推送，看钥匙对不对、手机收不收得到。不扫描，也不碰存档。"""
    cfg = build_config(os.environ, {}, "")
    logging.basicConfig(level=logging.CRITICAL)
    if errors := Engine(cfg, Store(":memory:")).push("推送测试", "推送正常，点按可打开网页。", front(os.environ)):
        raise SystemExit("推送失败：" + scrubber(cfg)("；".join(errors)))
    print("已发送，请在手机上查看")


def assemble(env: dict, state: Path, accounts: str = "accounts.txt", cities: str = "cities.txt", groups: str = "groups.txt") -> tuple[CloudEngine, dict]:
    """按存档和三份名单把程序搭起来。扫描和盯票两个程序都用。"""
    path, texts = state / "state.json", [decode(Path(p).read_bytes()) if Path(p).exists() else "" for p in (accounts, cities, groups)]
    saved = json.loads(path.read_text("utf-8")) if path.exists() else {}
    cfg = build_config(env, saved, *texts)
    engine = CloudEngine(cfg, store := Store(str(state / "radar.db")), saved)
    near = read_cities(texts[1])  # Secrets 里的城市不用来排顺序，存档会露出来
    here = {norm_name(s["author"]) for e in store.events() if e.get("city") in near for s in e["sources"] if s["kind"] in ("主催", "团体")}
    engine.near, engine.hush = near, bool(words(env.get("GROUPS") or "") or not near and read_cities(env.get("CITIES") or ""))
    engine.more = [tuple(x) for x in map(str.split, Path(__file__).with_name("more.txt").read_text("utf-8").splitlines()) if len(x) == 2]
    engine.prefer = {u for u, c in engine.uid_city.items() if c in near} | {a["uid"] for a in cfg["weibo"]["accounts"] if a.get("uid") and norm_name(a["name"]) in here}
    engine.prefer |= {u for g in cfg["push"]["groups"] if (u := engine.homes.of(g))}
    engine.page = front(env) + "#new"

    def clean(r: logging.LogRecord) -> bool:
        r.msg, r.args, r.exc_info = engine.scrub(r.getMessage()), (), None
        return True
    log.filters = [clean]
    return engine, saved


def main() -> None:
    ap = argparse.ArgumentParser(prog="python3 -m radar.cloud")
    ap.add_argument("--state", default="state")
    ap.add_argument("--out", default="site")
    ap.add_argument("--accounts", default="accounts.txt")
    ap.add_argument("--cities", default="cities.txt")
    ap.add_argument("--groups", default="groups.txt")
    ap.add_argument("--pics", default="pics")
    ap.add_argument("--looked", default="posters.json")  # 看海报的程序读好的
    ap.add_argument("--test", action="store_true")  # 只发一条测试推送
    ap.add_argument("--shell", default="")  # 只生成网页本身，放到自己的域名上
    ap.add_argument("--say", action="store_true")  # 网页里能直接填写反馈
    ap.add_argument("--push", default="")  # 网页推送的公钥
    ap.add_argument("--minutes", type=float, default=3.2)  # 连同准备和发布，要在下一次触发（5 分钟）之前跑完
    a = ap.parse_args()
    if a.test:
        return ring()
    if a.shell:
        return print(shell(Path(a.shell), os.environ.get("GITHUB_REPOSITORY", ""), True, a.say, a.push))
    env, state = os.environ, Path(a.state)
    state.mkdir(parents=True, exist_ok=True)
    path = state / "state.json"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        engine, saved = assemble(env, state, a.accounts, a.cities, a.groups)
    except Exception as ex:
        alarm.blame(ex)
        raise
    cfg, store, near = engine.cfg, engine.store, engine.near
    if env.get("LEDGER") and env.get("GH_TOKEN"):
        engine.ledger = Ledger(env["GITHUB_REPOSITORY"], env["GH_TOKEN"])

    manual = env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and not env.get("AUTO")  # 外部定时也走这个入口，不算手动
    before = len(store.events())
    owner, _, name = env.get("GITHUB_REPOSITORY", "").partition("/")
    page = f"https://{owner.lower()}.github.io/{name}/"  # 刚发布的先到这里，发没发成看它
    try:
        soft = engine.soft
        soft("到期提醒", engine.look_after)
        if before and not store.meta("told"):
            engine.catch_up(first=True)
        soft("清理", engine.prune)
        soft("更正", engine.tell_hand)
        soft("推送", engine.flush)  # 上次没发出去的
        soft("开票提醒", engine.remind_sales, 1800)  # 定时不准，提前量放宽到半小时
        engine.rush, engine.last["again"] = 0.0, 0.0 if manual else engine.last.get("again", 0.0)  # 手动扫的，小号也照常看一眼
        side = threading.Thread(target=engine.scan_others, daemon=True)
        side.start()
        over = threading.Event()  # 到要生成网页的时候才停
        aside = [threading.Thread(target=f, args=(over,), daemon=True) for f in ([] if env.get("WATCHING") else [engine.watch]) + ([engine.chime] if env.get("EDGEONE") else []) + ([engine.letters] if env.get("EDGEONE") and cfg["push"]["bark_key"] else [])]
        for x in aside:
            x.start()
        shelf, eye = Pics(store, Path(a.pics), near), Path(env.get("RUNNER_TEMP") or tempfile.gettempdir()) / "eye"
        shelf.pool, shelf.models, shelf.enough = engine.pool, Path("models"), engine.late
        had = {f.name for f in shelf.dir.iterdir()}
        soft("读好的海报", posters.learn, store, Path(a.looked))
        shelf.begin(eye, a.minutes * 60 - 10)
        soft("微博", engine.scan_weibo, time.time() + a.minutes * 60 - 15 * bool(engine.crew.n))
        soft("帮手", engine.crew.step, 25)  # 这几分钟里又看到的
        log.info("帮手：%s，还剩 %d 件", dict(engine.crew.did), len(engine.crew.todo))
        soft("等别的来源", side.join, 300)
        soft("核对", engine.check_blank)
        soft("并场", engine.settle_plans)
        soft("购票页", engine.shop_pages)
        soft("补推", engine.catch_up, not store.meta("told"))
        soft("开票提醒", engine.remind_sales, 1800)
        soft("推送", engine.flush)
        engine.tell_down()
        if not cfg["push"]["bark_key"]:
            engine.queue = []
        n = len(store.events())
        key = cfg["push"]["bark_key"]
        if key and not re.fullmatch(r"[A-Za-z0-9]{16,40}", key):
            log.warning("BARK 的内容与 Bark 链接格式不符（读取到 %d 个字符，应为 22 位字母和数字）", len(key))
        if key and (manual or not saved.get("hello")):
            saved["hello"] = not engine.push("地偶雷达推送已开启", f"当前共 {n} 场，新场次将推送到这里。\n{engine.alt()}", engine.page.partition("#")[0])
        log.info("扫描完成：%d 场（此前 %d 场），%d 个来源正常，%d 个异常", n, before,
                 sum(x["ok"] for x in engine.health.values()), sum(not x["ok"] for x in engine.health.values()))
        soft("图片", look, engine, shelf, eye)
        over.set()
        for x in aside:
            soft("等盯票", x.join, 130)
        soft("回执", engine.adopt)
        again = bool(engine.rush) and time.time() - engine.last.get("again", 0) > 240  # 提前收尾的，马上接着看完
        engine.last["again" if engine.rush else "full"] = time.time() if again or not engine.rush else engine.last["again"]
        soft("推送", engine.flush)
        bells = soft("网页推送", lambda: engine.bells(Hub(store).events(store.events()))) and engine.rung[-1]["n"] > engine.last.get("chime", 0)
        print_ = fingerprint(engine, shelf)
        began = time.perf_counter()
        ver, at = put_out(engine, Path(a.out), env.get("GITHUB_REPOSITORY", ""), near, shelf, read_groups(decode(Path(a.groups).read_bytes()) if Path(a.groups).exists() else ""))
        go = env.get("PAGES_ON") == "1" and (print_ != saved.get("print") or ver != saved.get("ver") or time.time() - saved.get("published", 0) >= REPUBLISH
                                             or manual or env.get("GITHUB_EVENT_NAME") == "push"
                                             or saved.get("live") and online(page) not in ("", saved["live"]))  # 上次发布那一步没成
        if go:
            saved.update(print=print_, ver=ver, live=at, published=time.time())
        engine.spent["生成网页"] += time.perf_counter() - began
        log.info("用时：%s", "，".join(f"{k} {v:.0f} 秒" for k, v in engine.spent.most_common(16) if v >= 1))
        engine.own_up()
        more = soft("还要看的海报", posters.due, store, Path(a.out) / "state.json")
        if env.get("GITHUB_OUTPUT"):
            with open(env["GITHUB_OUTPUT"], "a") as f:
                f.write(f"publish={'true' if go else 'false'}\nbells={'true' if bells else 'false'}\nagain={'true' if again else 'false'}\nlook={'true' if more else 'false'}\npics={'true' if had != {x.name for x in shelf.dir.iterdir()} else 'false'}\n")
    except Exception as ex:
        log.error("扫描中断\n%s", traceback.format_exc())
        alarm.blame(ex)
        raise SystemExit(1) from None
    finally:  # 中途出错也要存：已经推送过的不能下次再推一遍
        keep = {k: saved[k] for k in ("hello", "print", "ver", "live", "published") if k in saved}
        path.write_text(json.dumps({**engine.dump(), **keep}, ensure_ascii=False, indent=1), "utf-8")
        store.tidy()


if __name__ == "__main__":
    main()
