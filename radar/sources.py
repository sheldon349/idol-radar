"""信息源。每个源只负责「取回来 + 变成统一结构」，合并和推送在 engine 里。"""
from __future__ import annotations

import datetime as dt
import functools
import gzip
import html as html_lib
import json
import math
import os
import re
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urljoin

from .parser import buy_page, extract_links, html_to_text, num, showstart_id
from .store import CST

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


# 秀动给手机 UA 返回空壳页，给电脑 UA 才有场次列表
UA_DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36")


class Blocked(Exception):
    """被限流或登录失效。上层据此退避，不硬闯。"""


EDITED: dict[str, int] = {}  # 这半天改过的帖子，见过的最新是第几版


def newest(p: dict) -> bool:
    """手上这条是不是见过的最新一版。帮手记下来的可能旧了几分钟，主办刚好改过帖子的，不拿旧的盖回去。"""
    mid, _, n = p["id"].rpartition(":")
    if not n.isdigit() or int(n) < EDITED.get(mid, 0):
        return not n.isdigit()
    if int(n) and dt.datetime.now(CST).replace(tzinfo=None) - p["at"] < dt.timedelta(hours=12):
        EDITED[mid] = int(n)
    return True


class Locked(Exception):
    """这个账号的主页只给登录用户看。"""


@functools.cache
def trust() -> ssl.SSLContext:
    """Windows 里常留着过期的根证书，Python 会拿它去对，把 GitHub、香港的商店也当成过期。只用还没过期的那些，别的照样核对。"""
    full = ssl.create_default_context()
    if os.name != "nt":
        return full
    good = [raw for x, raw in zip(full.get_ca_certs(), full.get_ca_certs(True)) if ssl.cert_time_to_seconds(x["notAfter"]) > time.time()]
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.verify_flags = full.verify_flags
    c.set_alpn_protocols(["http/1.1"])
    c.load_verify_locations(cadata=b"".join(good))
    return c


def http(url: str, headers: dict | None = None, data: bytes | None = None, timeout: int = 15):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Encoding": "gzip", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout, **({"context": trust()} if os.name == "nt" else {})) as r:  # 线上是 Linux，用系统自己的
            body = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return r, body
    except urllib.error.HTTPError as e:
        if e.code in (403, 418, 429, 432):
            raise Blocked(f"HTTP {e.code}") from None
        raise


def decode(resp, body: bytes) -> str:
    cs = resp.headers.get_content_charset()
    if not cs:
        m = re.search(rb"charset=[\"']?([\w-]+)", body[:2000], re.I)
        cs = m[1].decode() if m else "utf-8"
    return body.decode("gb18030" if cs.lower() in ("gbk", "gb2312") else cs, "replace")


# ---------------------------------------------------------------- 微博

def clean_cookie(raw: str) -> str:
    """从各种复制法里取出 Cookie：只有内容、带着「Cookie:」、断成几行，或者 Chrome「复制为 cURL / PowerShell」的整条命令。"""
    raw = raw.strip()
    if ps := re.findall(r'System\.Net\.Cookie\("([^"]+)",\s*"([^"]*)"', raw):
        return "; ".join(f"{k}={v}" for k, v in ps)
    if re.match(r"curl\b", raw) and '^"' in raw:  # Windows 的 cmd 写法，每个特殊字符前都有 ^
        raw = re.sub(r"\^(.)", r"\1", raw)
    m = (re.search(r"(?:-b|--cookie)\s+\$?(['\"])(.+?)\1", raw, re.S) or re.search(r"(['\"])cookie:\s*(.+?)\1", raw, re.S | re.I))
    if m:
        raw = m[2]
    return "; ".join(re.findall(r"[\w.-]+=[\x21-\x3a\x3c-\x7e]*", re.sub(r"^\s*cookie\s*:?\s*", "", raw, flags=re.I)))


_LOVE = re.compile("[♡♥❤]\ufe0f?")  # 团名里带爱心的（「Neo♡Pop」），微博一条都搜不到，去掉就有


class Weibo:
    """有登录 Cookie：读自己的关注流，一次请求覆盖所有关注的主催。
    没有 Cookie：走微博给访客的通行方式，逐个账号看公开主页。"""

    BASE = "https://m.weibo.cn"
    at = 0.0  # 上一次请求是什么时候发出的

    def __init__(self, cookie: str = ""):
        self.cookie = cookie.strip()
        self.logged_in = bool(self.cookie)
        self._visitor = ""

    def _visitor_cookie(self) -> str:
        r, body = http(self.BASE + "/")
        page = body.decode("utf-8", "replace")
        ver, rid = re.search(r"&ver=(\d+)", page), re.search(r'request_id = "(\w+)"', page)
        if not (ver and rid):
            raise Blocked("访客通行页结构已变化，请改用登录 Cookie")
        form = urlencode({"cb": "visitor_gray_callback", "ver": ver[1], "request_id": rid[1], "tid": "", "from": "weibo",
                          "webdriver": "false", "rid": str(int(time.time() * 1000)), "return_url": self.BASE + "/"}).encode()
        r, _ = http("https://visitor.passport.weibo.cn/visitor/genvisitor2", data=form)
        jar = "; ".join(c.split(";", 1)[0] for c in r.headers.get_all("Set-Cookie") or [])
        if not jar:
            raise Blocked("未取得访客通行证，请改用登录 Cookie")
        return jar

    def _json(self, path: str, retry: bool = True) -> dict:
        if not self.logged_in and not self._visitor:
            self._visitor = self._visitor_cookie()
        Weibo.at = time.time()
        try:
            _, body = http(self.BASE + path, {"Cookie": self.cookie or self._visitor, "Referer": self.BASE + "/",
                                              "MWeibo-Pwa": "1", "X-Requested-With": "XMLHttpRequest"})
            d = json.loads(body)
            if d.get("ok") == -100:
                raise Blocked("需要登录或登录已失效")
            return d.get("data") or {}
        except json.JSONDecodeError:
            raise Blocked("返回的不是数据，可能是验证页") from None
        except Blocked:
            if self.logged_in or not retry:
                raise
            self._visitor = ""
            return self._json(path, retry=False)

    def why_not_logged_in(self) -> str:
        """登录有效返回空字符串，否则说明卡在哪。只说结论，不带出 Cookie 内容。"""
        jar = dict(p.partition("=")[::2] for p in self.cookie.split("; "))
        if not jar.get("SUB"):
            return "Cookie 不完整：缺少 SUB"
        if self._json("/api/config").get("login"):
            return ""
        if jar.get("MLOGIN") == "0":
            return "复制 Cookie 时尚未登录"
        if "MLOGIN" not in jar:
            return "微博未接受此 Cookie，请确认是从 m.weibo.cn 复制"
        return "Cookie 已失效（可能已退出登录，或微博限制境外登录）"

    def following(self) -> list[dict]:
        return self._posts(self._json("/feed/friends").get("statuses") or [])

    def timeline(self, uid: str) -> list[dict]:
        d = self._json(f"/api/container/getIndex?type=uid&value={uid}&containerid=107603{uid}")
        cards = d.get("cards") or []
        posts = self._posts([c["mblog"] for c in cards if c.get("mblog")])
        if not posts and "登录" in json.dumps(cards, ensure_ascii=False):  # 返回成功，但只有一张「登录后查看更多」的卡片
            raise Locked("主页需登录查看")
        return posts

    def search(self, word: str) -> list[dict]:
        cid = quote(f"100103type=61&q={_LOVE.sub('', word)}&t=0", safe="")
        cards = self._json(f"/api/container/getIndex?containerid={cid}&page_type=searchall").get("cards") or []
        flat = [c for card in cards for c in [card, *(card.get("card_group") or [])]]
        return self._posts([c["mblog"] for c in flat if c.get("mblog")])

    def users(self, name: str) -> list[dict]:
        """按名字搜账号。"""
        cid = quote(f"100103type=3&q={_LOVE.sub('', name)}&t=0", safe="")
        cards = self._json(f"/api/container/getIndex?containerid={cid}&page_type=searchall").get("cards") or []
        return [self._user(u) for c in cards for g in [c, *(c.get("card_group") or [])] if (u := g.get("user")) and u.get("id")]

    def profile(self, uid: str) -> dict:
        return self._user(self._json(f"/api/container/getIndex?type=uid&value={uid}").get("userInfo") or {})

    @staticmethod
    def _user(u: dict) -> dict:
        return {"uid": str(u.get("id") or ""), "name": u.get("screen_name") or "", "fans": u.get("followers_count"), "why": html_lib.unescape(u.get("verified_reason") or ""), "bio": html_lib.unescape(u.get("description") or ""),
                "sex": u.get("gender") or "", "face": m[1] if (m := re.search(r"/([0-9A-Za-z]{20,40})\.(?:jpg|gif|png)", str(u.get("avatar_hd") or u.get("profile_image_url") or ""))) else ""}

    def resolve(self, name: str) -> str | None:
        """用户名 → uid。/n/用户名 会跳到 /u/uid。"""
        r, _ = http(f"{self.BASE}/n/{quote(name)}", {"Cookie": self.cookie or self._visitor})
        m = re.search(r"/(?:u|profile)/(\d+)", r.geturl())
        return m[1] if m else None

    def full_text(self, post: dict) -> dict:
        d = self._json(f"/statuses/show?id={post['bid']}")
        return self._post(d) if d.get("text") else post

    @staticmethod
    def bid(mid: str) -> str:
        """「5377087482888746」和「RwloEc7uG」是同一条微博，链接里写前一种，存的是后一种。"""
        abc, out = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", ""
        while mid.isdigit() and mid:
            n, mid, s = int(mid[-7:]), mid[:-7], ""
            while n:
                n, r = divmod(n, 62)
                s = abc[r] + s
            out = (s.rjust(4, "0") if mid else s) + out
        return out or mid

    @staticmethod
    def points_to(raw: str) -> list[str]:
        """正文里的「网页链接」指向哪几条微博。编号里带着发布时间，一个半月以前的不算（有的团把全年的行程写在一条里）。"""
        found = re.findall(r"href=[\"']https?://(?:m\.)?weibo\.c(?:om|n)/(\d{5,12})/(\w{8,20})(?=[\"'?#])", raw or "")
        return list(dict.fromkeys(f"https://weibo.com/{u}/{Weibo.bid(x)}" for u, x in found if not x.isdigit() or time.time() - (int(x) >> 22) - 515483463 < 45 * 86400))

    def original(self, url: str) -> dict | None:
        """揭示板总表里的链接 → 那场演出的原帖（多数是揭示板转发的主催微博）。"""
        m = re.search(r"weibo\.c(?:om|n)/(?:\d+|status|detail)/(\w+)", url)
        d = self._json(f"/statuses/show?id={m[1]}") if m else {}
        if not d.get("text"):
            return None
        p = self._posts([d])[0]
        return {**self.full_text(p), "echo": p["said"]} if p["long"] and p.get("via") else p  # echo：转发的人自己写的话

    def comments(self, post: dict) -> list[dict]:
        """发帖人自己在评论区补的话：购票链接、改过的时间表常贴在那里。"""
        mid = post["id"].split(":")[1]
        d = self._json(f"/comments/hotflow?id={mid}&mid={mid}&max_id_type=0")
        rows = d if isinstance(d, list) else d.get("data") or []
        mine = [self._post({**c, "id": mid}) for c in rows if str((c.get("user") or {}).get("id") or "") == post["uid"]]
        for c, raw in zip(mine, [c for c in rows if str((c.get("user") or {}).get("id") or "") == post["uid"]]):
            pid = (raw.get("pic") or {}).get("pid")
            c.update(url=post["url"], pics=[str(pid)] if pid else [])
        return mine

    def _posts(self, blogs: list[dict]) -> list[dict]:
        out = []
        for b in blogs:
            p = self._post(b)
            newest(p)
            if b.get("retweeted_status", {}).get("user"):
                orig = self._post(b["retweeted_status"])
                newest(orig)
                orig["via"], orig["said"] = p["author"], {k: p[k] for k in ("author", "uid", "at", "text", "url")}  # 转发时自己说的话，像「周六 TT 有调整」
                out.append(orig)
            else:
                out.append(p)
        return out

    @staticmethod
    def _still(info: dict) -> list[str]:
        """发的是视频：封面那一帧当图用。"""
        m = re.search(r"/([0-9A-Za-z]{20,40})\.jpg", str((info.get("page_pic") or {}).get("url") or "")) if info.get("type") == "video" else None
        return [m[1]] if m else []

    @staticmethod
    def _post(b: dict) -> dict:
        user, raw = b.get("user") or {}, b.get("text") or ""
        edits = int(b.get("edit_count") or 0)  # 总表和官宣帖都会反复编辑，每次编辑当作新内容重读
        try:
            at = dt.datetime.strptime(b["edit_at"] if edits and b.get("edit_at") else b["created_at"], "%a %b %d %H:%M:%S %z %Y")
            at = at.astimezone(CST).replace(tzinfo=None)
        except (KeyError, ValueError):
            at = dt.datetime.now(CST).replace(tzinfo=None, microsecond=0)
        try:
            made = dt.datetime.strptime(b["created_at"], "%a %b %d %H:%M:%S %z %Y").astimezone(CST).replace(tzinfo=None)
        except (KeyError, ValueError):
            made = at
        bid, uid = b.get("bid") or str(b.get("id")), str(user.get("id") or "")
        return {"id": f"wb:{b.get('id') or bid}:{edits}", "bid": bid, "uid": uid, "author": user.get("screen_name") or "",
                "at": at, "made": made, "text": html_to_text(raw), "links": extract_links(raw), "raw": raw,
                "bio": f"{user.get('verified_reason') or ''} {user.get('description') or ''}".strip(),
                "hall": re.findall(r'containerid(?:=|%3D)100808[^>]*>(?:<span class=[\'"]?url-icon.*?</span>)?\s*<span class="surl-text">([^<]{2,30})</span>', raw),  # 发在哪个超话
                "mentions": re.findall(r">@([^<\s]{2,30})</a>", raw), "long": bool(b.get("isLongText")),
                "pics": (pics := [str(p.get("pid") or "") for p in b.get("pics") or [] if isinstance(p, dict)] or [str(p) for p in b.get("pic_ids") or []]) or (still := Weibo._still(b.get("page_info") or {})),
                **({"still": True} if not pics and still else {}),
                "public": not (b.get("visible") or {}).get("type"), "talk": int(b.get("comments_count") or 0),
                "url": f"https://weibo.com/{uid}/{bid}" if uid else f"https://m.weibo.cn/status/{bid}"}


# ---------------------------------------------------------------- 秀动（公开列表页，不碰签名接口）

class _ShowList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items: list[dict] = []
        self.cur: dict | None = None
        self.field: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a" and "show-item" in cls and (a.get("href") or "").startswith("/event/"):
            self.cur = {"id": a["href"].rsplit("/", 1)[-1], "title": "", "artist": "", "price": "", "time": "", "addr": ""}
        elif self.cur is not None and tag == "div":
            self.field = next((c for c in cls if c in self.cur and c != "id"), self.field)

    def handle_data(self, data):
        if self.cur is not None and self.field:
            self.cur[self.field] += data.strip()

    def handle_endtag(self, tag):
        if tag == "a" and self.cur is not None:
            if self.cur["title"]:
                self.items.append(self.cur)
            self.cur, self.field = None, None


def parse_showstart(html: str) -> list[dict]:
    p = _ShowList()
    p.feed(html)
    out = []
    for i in p.items:
        t = re.search(r"(20\d\d)[/.-](\d{1,2})[/.-](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", i["time"])
        try:
            dt.date(int(t[1]), int(t[2]), int(t[3]))
        except (TypeError, ValueError):  # 没写日期，或者没有这一天
            continue
        addr = re.match(r"\[([^\]]+)\]\s*(.*)", i["addr"])
        price = re.search(r"(\d+(?:\.\d+)?)", i["price"])
        artists = re.sub(r"^艺人\s*[:：]\s*", "", i["artist"])
        out.append({
            "id": f"ss:{i['id']}", "url": f"https://www.showstart.com/event/{i['id']}", "title": i["title"],
            "date": f"{t[1]}-{int(t[2]):02d}-{int(t[3]):02d}", "start": f"{int(t[4]):02d}:{t[5]}" if t[4] else None,
            "city": addr[1] if addr else None, "venue": (addr[2] if addr else i["addr"]) or None,
            "price": num(price[1]) if price else None,
            "lineup": list(dict.fromkeys(x.strip() for x in re.split(r"\s*[/／、,，]\s*", artists) if x.strip())),
        })
    return out


def showstart_search(word: str) -> list[dict]:
    r, body = http(f"https://www.showstart.com/event/list?pageNo=1&pageSize=30&cityCode=0&keyword={quote(word)}",
                   {"User-Agent": UA_DESKTOP})
    return parse_showstart(decode(r, body))


# 秀动的城市代码就是电话区号
AREA = {"北京": 10, "广州": 20, "上海": 21, "天津": 22, "重庆": 23, "沈阳": 24, "南京": 25, "武汉": 27, "成都": 28, "西安": 29, "石家庄": 311, "太原": 351,
        "郑州": 371, "大连": 411, "长春": 431, "哈尔滨": 451, "呼和浩特": 471, "无锡": 510, "苏州": 512, "常州": 519, "济南": 531, "青岛": 532, "合肥": 551,
        "杭州": 571, "宁波": 574, "绍兴": 575, "温州": 577, "福州": 591, "厦门": 592, "泉州": 595, "长沙": 731, "深圳": 755, "珠海": 756, "佛山": 757,
        "东莞": 769, "南宁": 771, "南昌": 791, "贵阳": 851, "昆明": 871, "海口": 898, "兰州": 931}


def showstart_city(city: str) -> list[dict]:
    """一个城市在秀动上架的全部演出。一页 100 场，读两三页就够。"""
    out: dict[str, dict] = {}
    for n in range(1, 13):
        r, body = http(f"https://www.showstart.com/event/list?pageNo={n}&pageSize=100&cityCode={AREA[city]}&keyword=", {"User-Agent": UA_DESKTOP})
        page = parse_showstart(decode(r, body))
        out.update((i["id"], i) for i in page if i["city"] == city)
        if len(page) < 100:
            break
        time.sleep(2)
    return list(out.values())


def showstart_newest(n: int = 30) -> list[dict]:
    """全国最新上架的，刚上架的在最前面。"""
    r, body = http(f"https://www.showstart.com/event/list?pageNo=1&pageSize={n}&cityCode=0&keyword=&sortType=2", {"User-Agent": UA_DESKTOP}, timeout=10)
    return parse_showstart(decode(r, body))


def showstart_all(page: int) -> list[dict]:
    """全国的演出，一页 100 场。"""
    r, body = http(f"https://www.showstart.com/event/list?pageNo={page}&pageSize=100&cityCode=0&keyword=", {"User-Agent": UA_DESKTOP})
    return parse_showstart(decode(r, body))


def app_links(sids: list[str]) -> dict[str, str]:
    """直接打开秀动 App 里某一场的链接，和官方「打开秀动APP」按钮生成的一样。同一场几天内都是同一个，过期以后只会打开首页，要重新取。"""
    params = [{"url": f"https://wap.showstart.com/pages/activity/detail/detail?activityId={i}"} for i in sids]
    dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    host = "https://wap.showstart.com"
    _, body = http("https://4v0q.t4m.cn/web/link/init", {"Content-Type": "application/json", "Origin": host, "Referer": host + "/"},
                   dump({"links": [{"path": "/openapp", "params": dump(p)} for p in params], "title": "秀动"}).encode(), timeout=8)
    res, out = json.loads(body)["res"], {}
    if len(res["links"]) != len(sids):
        raise ValueError("数量不一致")
    for sid, p, link in zip(sids, params, res["links"]):
        raw = dump({"params": p, "path": "/openapp"}).encode()
        enc = subprocess.run(["openssl", "enc", "-aes-128-ecb", "-K", b"moblink.sdk.link".hex(), "-nopad", "-a", "-A"],
                             input=raw + b"\0" * (-len(raw) % 16), capture_output=True, check=True, timeout=10).stdout.decode().strip()
        out[sid] = f"{link['targetLink']}?mobDownload={res['download']}&scheme=" + quote(f"{res['iosScheme']}openapp?params={enc}&data=e30=", safe="")
    return out


def app_made(url: str) -> dt.datetime | None:
    """直达链接是什么时候生成的：编号里带着（北京时间）。"""
    m = re.search(r"//4v0q\.t4m\.cn/\d(\d{17,20})\?", url)
    return dt.datetime(2017, 3, 1) + dt.timedelta(milliseconds=int(m[1]) >> 22) if m else None


def ticket_link(ev: dict) -> str | None:
    """手机上点开买票的链接：秀动官方的「打开秀动APP」页。直达链接还没取到时用它。"""
    sid = showstart_id(ev)
    if not sid:
        url = buy_page(ev.get("ticket_url"))
        if (url or "").startswith("https://shop.sc.weibo.com/"):  # 微博官方的跳转页，点开直接进微博 App
            return "https://m.weibo.cn/feature/applinks/index?scheme=" + quote("sinaweibo://browser?url=" + quote(url, safe=""), safe="")
        return url
    return "https://wap.showstart.com/pages/special/openApp?target=" + quote(f"https://wap.showstart.com/pages/activity/detail/detail?activityId={sid}", safe="")


def parse_showstart_hosts(html: str) -> dict[str, str]:
    """场次页的「演出主办方」，{名字: host / artist / venue}。写的可能是主办、艺人，也可能是场馆，到下一个小标题为止。"""
    tail = html.partition("演出主办方</div>")[2].partition("title-2")[0]
    return {html_lib.unescape(n).strip(): k for k, n in re.findall(r'href="/(host|artist|venue)/\d+"(?:(?!href=).)*?<div class="name"[^>]*>([^<]+)</div>', tail, re.S)}


def gcj(lat: float, lng: float) -> tuple[float, float]:
    """百度系坐标换成高德、腾讯、苹果在国内用的坐标。"""
    x, y = lng - 0.0065, lat - 0.006
    r, a = math.hypot(x, y) - 0.00002 * math.sin(y * math.pi * 3000 / 180), math.atan2(y, x) - 0.000003 * math.cos(x * math.pi * 3000 / 180)
    return round(r * math.sin(a), 6), round(r * math.cos(a), 6)


def parse_showstart_spot(html: str) -> list:
    """场次页写明的场地：[纬度, 经度, 场地名, 详细地址, 城市]。没有坐标的返回空的。"""
    at = re.search(r"site:\{.{0,900}?longitude:(\d+\.\d+),latitude:(\d+\.\d+)", html, re.S)
    name, addr = (re.search(rf"{k}：\s*(?:<a[^>]*>)?([^<]+)", html) for k in ("场地", "地址"))
    if not at or not name or not (73 < float(at[1]) < 136 and 17 < float(at[2]) < 54):
        return []
    clean = lambda m: re.sub(r"\s+", " ", html_lib.unescape(m[1])).strip() if m else ""
    city, _, hall = clean(name).partition(" ")
    return [*gcj(float(at[2]), float(at[1])), hall or city, clean(addr), city]


def parse_showstart_sale(html: str) -> dict:
    """场次页写的时间和各种票：{"day": "12-26", "a": 开演, "b": 散场（都是当天第几分钟）, "tiers": [["预售票", 68], …]}。"""
    t = re.search(r"演出时间：\s*(\d\d)月(\d\d)日 (\d\d):(\d\d)-(\d\d)月(\d\d)日 (\d\d):(\d\d)", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)))
    tiers: dict[str, int | float] = {}
    for price, name in re.findall(r"<span>￥(\d+(?:\.\d+)?)\s*([^<]*)</span>", html):
        name = html_lib.unescape(name)
        if "摄影" not in name:
            tiers.setdefault(_tier(name), num(price))
    out = {"tiers": [list(x) for x in tiers.items()]}
    if at := parse_showstart_open(html):
        out["from"] = at
    if t:
        a, b = int(t[3]) * 60 + int(t[4]), int(t[7]) * 60 + int(t[8]) + 1440 * (t[1] + t[2] != t[5] + t[6])
        out.update(day=f"{t[1]}-{t[2]}", a=a, b=b if 30 < b - a < 840 else 0)
    return out


def _tier(name: str) -> str:
    name = re.sub(r"【[^】]*】|[（(][^）)]*[）)]", "", name).strip() or "票价"
    return name + "票" * bool(re.search(r"VIP$", name, re.I))


def parse_showstart_open(html: str) -> list[list]:
    """每种票从几点开始卖：[["VIP票", "2026-12-29T21:00", 277], …]。页面把重复的值提出来当参数，要代回去。"""
    word = r'"(?:[^"\\]|\\.)*"'
    head, tail = re.search(r"__NUXT__=\(function\(([\w$,]*)\)", html), re.search(r"\}\}\((.*?)\)\);?</script>", html, re.S)
    keys, vals = (head[1].split(",") if head else []), re.findall(rf"{word}|[^,]+", tail[1]) if tail else []
    given = dict(zip(keys, vals)) if len(keys) == len(vals) else {}
    out: list[list] = []
    for m in re.finditer(rf"ticketName:({word}|[\w$]+),startTime:({word}|[\w$]+),.*?sellPriceStr:({word}|[\w$]+)", html, re.S):
        try:
            name, at, price = (json.loads(given.get(x, x)) for x in m.groups())
        except ValueError:
            continue
        if isinstance(name, str) and "摄影" not in name and re.match(r"20\d\d-\d\d-\d\d \d\d:\d\d", str(at)) and re.fullmatch(r"\d+(?:\.\d+)?", str(price)) and _tier(name) not in {x[0] for x in out}:
            out.append([_tier(name), at[:16].replace(" ", "T"), num(price)])
    return out


def parse_showstart_art(html: str) -> str:
    """场次页的海报。"""
    m = re.search(r'\bdetail:\{title:"(?:[^"\\]|\\.)*",poster:"(https:[^"]+?\.(?:jpe?g|png|webp))"', html)
    art = m[1].replace("\\u002F", "/") if m else ""
    return art if re.match(r"https://s\d\.showstart\.com/img/[\w./-]+$", art) else ""


def showstart_page(sid: str) -> tuple[list, dict]:
    """场次页：场地在哪，几点散场，各种票多少钱，海报在哪。"""
    r, body = http(f"https://www.showstart.com/event/{sid}", {"User-Agent": UA_DESKTOP})
    html = decode(r, body)
    return parse_showstart_spot(html), {**parse_showstart_sale(html), "art": parse_showstart_art(html)}


def showstart_hosts(url: str) -> dict[str, str]:
    r, body = http(url, {"User-Agent": UA_DESKTOP})
    return parse_showstart_hosts(decode(r, body))


# ---------------------------------------------------------------- 审批公示

class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out: list[tuple[str, str]] = []
        self.href: str | None = None
        self.buf = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            a = dict(attrs)
            self.href, self.buf = a.get("href") or "", a.get("title") or ""
            js = re.search(r"['\"]([0-9a-f]{32})['\"]", (a.get("onclick") or "") + self.href)
            if js:  # 上海公示页的条目用脚本打开，取其中的文书 id
                self.href = f"index!getDocumentinfobyId.action?id={js[1]}"

    def handle_data(self, data):
        if self.href is not None:
            self.buf += data

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.out.append((self.href, re.sub(r"\s+", " ", self.buf).strip()))
            self.href = None


def approval_links(page_url: str, html: str, pattern: str) -> list[dict]:
    """公示列表页 → 命中 pattern（匹配链接或标题）的文书链接。"""
    p = _Links()
    p.feed(html)
    out, seen = [], set()
    for href, title in p.out:
        url = urljoin(page_url, href)
        if url.startswith("http") and url not in seen and re.search(pattern, f"{url} {title}"):
            seen.add(url)
            out.append({"id": f"ap:{url}", "url": url, "title": title})
    return out


def fetch_approval_list(src: dict) -> list[dict]:
    r, body = http(src["url"])
    return approval_links(src["url"], decode(r, body), src["match"])


def fetch_approval_doc(url: str) -> str:
    r, body = http(url)
    html = decode(r, body)
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    html = re.sub(r"</t[dh]>\s*", " ", html, flags=re.I)
    html = re.sub(r"</(tr|div|li|h\d)>", "\n", html, flags=re.I)
    return html_to_text(html)
