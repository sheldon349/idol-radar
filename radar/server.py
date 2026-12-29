"""网页和接口。只用标准库。"""
from __future__ import annotations

import hmac
import json
import os
import re
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import hand, sources
from .alarm import bark
from .engine import MAX_ACCOUNTS, ROLES, Engine
from .store import alone, now

WEB = Path(__file__).parent / "web"
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"), **{f"/icon-{n}.png": (f"icon-{n}.png", "image/png") for n in ("180", "192", "512", "mask")}, "/kuaile.woff2": ("kuaile.woff2", "font/woff2")}
LOGIN = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>地偶雷达</title>
<form style="font:17px system-ui;max-width:20rem;margin:30vh auto;padding:0 1rem;display:grid;gap:.75rem">
<label for=k>访问口令</label><input id=k name=key type=password style="font:inherit;padding:.6rem">
<button style="font:inherit;padding:.6rem">进入</button><small>口令在 config.json 的 access_key 里，启动时也会打印。</small></form>"""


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
        cfg["weibo"]["cookie"] = sources.clean_cookie(str(d["cookie"]))
    if "bark" in d:
        server, cfg["push"]["bark_key"] = bark(str(d["bark"]))
        if server:
            cfg["push"]["bark_server"] = server


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # Windows 上开着它，同一个端口能开出两份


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
                return self.reply(200, {"now": now().isoformat(), "events": [{**e, "own": 1} if e["id"] in own else e for e in map(hand.bare, store.events())], "health": engine.health, "access": engine.access,
                                        "delay": engine.median_delay(), "config": public_config(cfg), "candidates": store.candidates()})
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
                    if d.get("cookie") and not re.search(r"(?:^|; )SUB=.", sources.clean_cookie(str(d["cookie"]))):
                        return self.reply(400, {"error": "里面没有微博的登录信息。请在 m.weibo.cn 登录后重新复制"})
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

    return Server((cfg["host"], cfg["port"]), H)
