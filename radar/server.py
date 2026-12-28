"""网页、接口、日历订阅。只用标准库。"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import re
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .engine import MAX_ACCOUNTS, ROLES, Engine
from .store import alone, now

WEB = Path(__file__).parent / "web"
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"), **{f"/icon-{n}.png": (f"icon-{n}.png", "image/png") for n in ("180", "192", "512", "mask")}, "/kuaile.woff2": ("kuaile.woff2", "font/woff2")}
LOGIN = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>地偶雷达</title>
<form style="font:17px system-ui;max-width:20rem;margin:30vh auto;padding:0 1rem;display:grid;gap:.75rem">
<label for=k>访问口令</label><input id=k name=key type=password style="font:inherit;padding:.6rem">
<button style="font:inherit;padding:.6rem">进入</button><small>口令在 config.json 的 access_key 里，启动时也会打印。</small></form>"""


def lasts(e: dict) -> int:
    """演多少分钟：帖子或票务页写了散场就用写的，不然按阵容猜，和网页 span() 一样。"""
    a, z = ((int(t[:2]) * 60 + int(t[3:5]) if t else 0) for t in (e.get("start") or e.get("open"), e.get("end")))
    n, z = len(e["lineup"]), e.get("last") or z or e.get("est") or e.get("fin") or 0
    return z - a if z > a + 30 else max(120, n * 20) if n > 4 else 180 if a < 18 * 60 else 120


def ics(events: list[dict], town: str = "") -> str:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    def fold(line: str) -> str:
        out, cur = [], ""
        for ch in line:
            if len((cur + ch).encode()) > 73:
                out.append(cur)
                cur = " "
            cur += ch
        return "\r\n".join(out + [cur])

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//idol-radar//CN", f"X-WR-CALNAME:{esc(f'地偶场次 {town}'.strip())}", "X-WR-TIMEZONE:Asia/Shanghai",
             "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for e in events:
        t = e.get("start") or e.get("open")
        lines += ["BEGIN:VEVENT", f"UID:event-{e['id']}@idol-radar", f"DTSTAMP:{stamp}"]
        if t:
            begin = dt.datetime.fromisoformat(e["date"]) + dt.timedelta(hours=int(t[:2]), minutes=int(t[3:]))
            utc = begin - dt.timedelta(hours=8)
            lines += [f"DTSTART:{utc:%Y%m%dT%H%M%SZ}", f"DTEND:{utc + dt.timedelta(minutes=lasts(e)):%Y%m%dT%H%M%SZ}"]
        else:
            lines.append(f"DTSTART;VALUE=DATE:{e['date'].replace('-', '')}")
        mark = {"cancelled": "已取消", "postponed": "延期或变更", "soldout": "售罄"}.get(e.get("status"))
        name = (f"【{mark}】" if mark else "") + e["title"] + (f" {e['day']}" if e.get("day") else "")
        if e.get("status") == "cancelled":
            lines.append("STATUS:CANCELLED")
        town, hall = e.get("city") or "", e.get("venue") or ""
        desc = "\n".join(x for x in dict.fromkeys((
            f"{e['open']} 入场，{e['start']} 开演" if e.get("open") and e.get("start") and e["open"] != e["start"] else "",
            e["sale_at"][5:].replace("-", ".").replace("T", " ") + " 开票" if e.get("sale_at") else "",
            " ".join(f"{p['name']} {p['cur']}{p['price']}" if p.get("cur") else f"{p['name']}{p['price']}元" for p in e["prices"]), " / ".join(e["lineup"]),
            e.get("ticket_hint") or "", e.get("ticket_url") or "", e["sources"][0]["url"])) if x)
        if where := town or e.get("home"):
            lines.append(f"CATEGORIES:{esc(where)}")
        lines += [f"SUMMARY:{esc(name)}", f"LOCATION:{esc(' '.join(x for x in ('' if hall.startswith(town) else town, hall) if x))}",
                  f"DESCRIPTION:{esc(desc)}", "END:VEVENT"]
    return "\r\n".join(fold(l) for l in lines + ["END:VCALENDAR"]) + "\r\n"


def public_config(cfg: dict) -> dict:
    """Cookie 和推送密钥只告诉网页「设没设」，不回传内容。"""
    return {"accounts": cfg["weibo"]["accounts"], "keywords": cfg["weibo"]["keywords"], "cookie_set": bool(cfg["weibo"]["cookie"]),
            "bark_set": bool(cfg["push"]["bark_key"]), "ntfy_set": bool(cfg["push"]["ntfy_url"]), "cities": cfg["push"]["cities"],
            "groups": cfg["push"]["groups"], "companies": cfg["approvals"]["organizer_companies"], "roles": ROLES}


def str_list(v) -> list[str]:
    return list(dict.fromkeys(s.strip()[:60] for s in v if isinstance(s, str) and s.strip()))[:200]


def apply_settings(cfg: dict, d: dict) -> None:
    if "accounts" in d:
        acc = []
        for a in d["accounts"][:MAX_ACCOUNTS]:
            name, uid = str(a.get("name", "")).strip()[:40], re.sub(r"\D", "", str(a.get("uid") or ""))
            if name or uid:
                acc.append({"name": name or uid, "uid": uid, "role": a["role"] if a.get("role") in ROLES else "主催",
                            **({"auto": True} if a.get("auto") else {})})
        cfg["weibo"]["accounts"] = acc
    for key, (section, field) in {"keywords": ("weibo", "keywords"), "cities": ("push", "cities"), "groups": ("push", "groups"),
                                  "companies": ("approvals", "organizer_companies")}.items():
        if key in d:
            cfg[section][field] = str_list(d[key])
    if "cookie" in d:
        cfg["weibo"]["cookie"] = re.sub(r"[\r\n]", "", str(d["cookie"])).strip()
    if "bark" in d:  # 整条 Bark 链接或只有密钥都行
        given = str(d["bark"]).strip().strip("\"'“”‘’<>")
        m = re.search(r"(https?://[^/\s]+)/([^/\s?#]+)", given)
        cfg["push"]["bark_key"] = m[2] if m else given
        if m:
            cfg["push"]["bark_server"] = m[1]


def make_server(engine: Engine, save_config) -> ThreadingHTTPServer:
    cfg, store = engine.cfg, engine.store

    class H(BaseHTTPRequestHandler):
        server_version = "idol-radar"
        sys_version = ""

        def log_message(self, *a):  # 默认日志会把 ?key= 写出来
            pass

        def reply(self, code: int, body, ctype="application/json; charset=utf-8", **headers):
            raw = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode()
            self.send_response(code)
            for k, v in {"Content-Type": ctype, "Content-Length": str(len(raw)), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **headers}.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(raw)

        def key_ok(self, given: str | None) -> bool:
            return bool(given) and hmac.compare_digest(given.encode(), cfg["access_key"].encode())

        def authed(self) -> bool:
            c = SimpleCookie(self.headers.get("Cookie", "")).get("radar_key")
            return self.key_ok(c.value if c else None)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            key = (q.get("key") or [None])[0]
            if u.path == "/healthz":
                return self.reply(200, {"ok": True})
            if u.path == "/calendar.ics" and (self.key_ok(key) or self.authed()):
                town = (q.get("city") or [""])[0]
                evs = [e for e in store.events() if ("starred" not in q or e.get("starred")) and (not town or e.get("city") == town)]
                return self.reply(200, ics(evs, town), "text/calendar; charset=utf-8")
            if u.path == "/" and self.key_ok(key):
                return self.reply(302, "", Location="/", Set_Cookie=f"radar_key={key}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000")
            if u.path == "/manifest.webmanifest" and self.key_ok(key):  # 主屏幕图标和 Safari 不共用登录状态，让图标自带口令
                m = json.loads((WEB / "manifest.webmanifest").read_text("utf-8"))
                return self.reply(200, {**m, "start_url": f"/?key={key}"}, STATIC[u.path][1])
            if u.path == "/" and self.authed():
                page = (WEB / "index.html").read_text("utf-8")
                return self.reply(200, page.replace('href="manifest.webmanifest"', f'href="manifest.webmanifest?key={cfg["access_key"]}"'), STATIC["/"][1])
            if u.path in STATIC and u.path != "/" or (u.path in STATIC and self.authed()):
                name, ctype = STATIC[u.path]
                return self.reply(200, (WEB / name).read_bytes(), ctype)
            if not self.authed():
                return self.reply(401, LOGIN, "text/html; charset=utf-8") if u.path == "/" else self.reply(401, {"error": "需要口令"})
            if u.path == "/api/state":
                own = alone(store.events(""))
                return self.reply(200, {"now": now().isoformat(), "events": [{**e, "own": 1} if e["id"] in own else e for e in store.events()], "health": engine.health, "access": engine.access,
                                        "delay": engine.median_delay(), "config": public_config(cfg), "candidates": store.candidates(),
                                        "ics": f"/calendar.ics?key={cfg['access_key']}"})
            self.reply(404, {"error": "页面不存在"})

        def do_POST(self):
            if not self.authed():
                return self.reply(401, {"error": "需要口令"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 200_000 or "application/json" not in self.headers.get("Content-Type", ""):
                return self.reply(400, {"error": "请求格式有误"})
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
                path = urlparse(self.path).path
                if path == "/api/star":
                    return self.reply(200, {"ok": store.patch(int(d["id"]), starred=bool(d["on"]))})
                if path == "/api/settings":
                    apply_settings(cfg, d)
                    save_config()
                    return self.reply(200, {"ok": True, "config": public_config(cfg)})
                if path == "/api/test-push":
                    errs = engine.push("地偶雷达", "推送已开启，新场次将第一时间发送到这里。", urgent=True)
                    return self.reply(200, {"ok": not errs, "error": "；".join(errs)})
                if path == "/api/paste":
                    from .parser import extract_links
                    text = str(d["text"])
                    post = {"id": "", "uid": "", "author": str(d.get("author") or "手动添加")[:40], "at": now(), "text": text,
                            "links": extract_links(text), "city_hint": str(d.get("city") or "").strip()[:10],
                            "url": next(iter(re.findall(r"https?://\S*weibo\S+", text)), "") or f"manual:{now().isoformat()}",
                            "mentions": re.findall(r"@([\w\-·]{2,30})", text)}
                    found = engine.ingest_post(post, "手动", silent=True)
                    return self.reply(200, {"ok": bool(found), "events": found})
            except (KeyError, ValueError, TypeError) as ex:
                return self.reply(400, {"error": f"内容不完整：{ex}"})
            self.reply(404, {"error": "接口不存在"})

    return ThreadingHTTPServer((cfg["host"], cfg["port"]), H)
