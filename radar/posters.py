"""看海报的程序：缺时间、场地、票价或者阵容的场次，让看图模型把海报再读一遍。

单独运行，由扫描程序叫起来：python3 -m radar.posters。读完放在仓库的 posters 分支，扫描程序取回去。
模型偶尔会写海报上没有的东西，所以只补空着的，而且跟图上认出来的字、认得的场地、团名库对得上才用（见 fill）。"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import json
import logging
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from .parser import _half_of, born, clean_group, clean_venue, fete, find_city, for_him, is_other, norm_name, split_names, stages
from .pool import _JUNK, key
from .store import now

log = logging.getLogger("radar")
WAY = 1  # 问法、模型换了就加一，全部重读
LONGEST = 320 * 60  # 一次最多跑多久，GitHub 六小时会强制结束
TRIES = 4  # 同一张最多试几回
WAITS = 48  # 图床连不上的，最多等几回（半小时一回，约一天）
HOME = "https://www.modelscope.cn/models/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/master/"
MODEL = {"Qwen3VL-2B-Instruct-Q8_0.gguf": "1e8db19207c8ce0733ddd78c2eff8a9e22c27c82f4443df94c25792ed8fe04f2",
         "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf": "f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82"}
ASK = """这是一张中国偶像演出的海报。只根据图上看得见的字，填写下面的 JSON。图上没有写的填空字符串或空列表，不要猜。
date：演出日期，写成 月-日，例如 12-31
city：城市
venue：演出场地名称
open：入场（OPEN）时间，24 小时制，例如 18:00
start：开演（START）时间
prices：每种票的价格数字
lineup：出演的团体名称，照图上的写法，一个不漏"""
_WORD, _SOME = {"type": "string"}, lambda x, n: {"type": "array", "items": {"type": x}, "maxItems": n}
FORM = {"type": "object", "properties": {**dict.fromkeys(("date", "city", "venue", "open", "start"), _WORD), "prices": _SOME("integer", 12), "lineup": _SOME("string", 40)},
        "required": ["date", "city", "venue", "open", "start", "prices", "lineup"]}
PID = re.compile(r"[0-9A-Za-z]{20,40}")


def lacks(e: dict) -> bool:
    """网页上这一场还缺东西。自己的专场、生诞只有一组，不算缺。"""
    who = e.get("lineup") or ()
    return not (e.get("start") and e.get("venue") and (e.get("prices") or "免费" in (e.get("tags") or ())) and (e.get("tt") or len(who) > 1 or alone(e["title"], who)))


def alone(title: str, who) -> bool:
    return len(who) == 1 and bool(born(title) or re.search(r"one[\s-]?man|ワンマン|专场|专席|周年|anniversary", title, re.I))


def wanted(events: list[dict], seen: dict[str, dict], today: str) -> list[str]:
    """还要读哪几张：日子近的在前。seen：读过的。"""
    todo = [e["pic"] for e in sorted(events, key=lambda e: e["date"]) if e["date"] >= today and e["id"] < 800000 and isinstance(e.get("pic"), str) and PID.fullmatch(e["pic"]) and not e["pic"].startswith("t_") and lacks(e)]
    left = [p for p in dict.fromkeys(todo) if (x := seen.get(p) or {}).get("w") != WAY or "a" not in x and x.get("n", 0) < TRIES and x.get("m", 0) < WAITS]
    return sorted(left, key=lambda p: {"n", "m"} & {*(seen.get(p) or {})} != set())  # 上回没读成的排后面，不挡着别的


def parts(n: int, most: int) -> list[str]:
    """n 张分给几台：一台至少一张，最多 most 台。"""
    k = min(n, most)
    return [f"{i}/{k}" for i in range(k)]


def share(todo: list[str], part: str) -> list[str]:
    """几台机器一起读：「1/4」是四台里的第二台。轮着分，日子近的先读到。"""
    i, n = map(int, part.split("/"))
    return todo[i::n]


# —— 扫描这一边：取回来、对过了再用 ——

def learn(store, path: Path) -> None:
    """读好的记下来。取不到的时候，以前记下的照用。"""
    with contextlib.suppress(OSError, ValueError):
        for p, x in json.loads(path.read_text("utf-8")).items():
            if PID.fullmatch(p) and isinstance(x, dict):
                was = store.meta(f"look:{p}")
                if "a" not in x and (a := _read(was)):  # 重读没读成的，上回读好的留着
                    x = {**x, "old": a}
                if was != (new := json.dumps(x, ensure_ascii=False, sort_keys=True)):
                    store.meta(f"look:{p}", new)


def due(store, page: Path) -> bool:
    """该不该把看海报的程序叫起来：有没读过的，而且半小时内没叫过。"""
    seen = {k[5:]: json.loads(store.meta(k)) for k in store.meta_keys("look:")}
    if not wanted(json.loads(page.read_text("utf-8"))["events"], seen, now().date().isoformat()) or time.time() - float(store.meta("look-at") or 0) < 1800:
        return False
    store.meta("look-at", str(time.time()))
    return True


def _read(said: str | None) -> dict:
    x = json.loads(said or "{}")
    return a if isinstance(a := x.get("a") or x.get("old"), dict) else {}


def answer(store, pid: str) -> dict:
    """模型读出来的。换了问法、还没轮到重读的，先用上回的。"""
    return _read(store.meta(f"look:{pid}"))


_TIME = re.compile(r"(?<!\d)(?<!\d[:.])([01]?\d|2[0-3])[:：.]([0-5]\d)(?![\d:])")
_SPAN = re.compile(r"(?<![\d:])([01]?\d|2[0-3])[:：]([0-5]\d)\s*[-~–—至到]\s*([01]?\d|2[0-3])[:：]([0-5]\d)")
_DOT = re.compile(r"((?:open|start|入场|开场|开演)\W{0,4})([01]?\d|2[0-3])[.．]([0-5]\d)(?!\d)", re.I)  # 「Open 12.30」是十二点半，不是 12 月 30 日
_DOORS = re.compile(r"[o0]pen|start|入场|开演|开场|检票|演出时间", re.I)
_LATER = re.compile(r"特典|[平终]特|物贩|物販|售卖|贩售|见面会|签售|(?<!\w)after|结束|散场|截止|\bend\b", re.I)
_COST = re.compile(r"(?:[¥￥]\s*|(?<!\d)(?<!\d[.:/-]))([1-9]\d{1,3})(?![\d:]|[./-]\d)(?:\s*(?:元|[Rr](?:mb)?(?![a-z])))?")
_ASIDE = re.compile(r"特典|(?:兑换|优惠|抽奖|代金)券|拍立得|切奇|切|合[影照]|周边|物[贩販]|[有无]签|签[名绘]|团拍|录[像音]|宿题|应援|抽|满|赠|送|电话|群|微信|QQ|平米|路|号|楼|层|栋|室", re.I)
_STALL = re.compile(r"特典|物[贩販]|周边|拍立得|切奇")
_KIND = re.compile(r"(预售|现场|普通|优先|早鸟|单人|双人|双日|单日|学生|尊享|[SV]*VIP|普票|当日)票?", re.I)


def _hm(s) -> str | None:
    m = _TIME.search(str(s or ""))
    return f"{int(m[1]):02d}:{m[2]}" if m else None


def _mins(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:])


def times(a: dict, lines: list[str], day: tuple[int, int]) -> tuple[str | None, str | None]:
    """(入场, 开演)：图上得认得出这两个时间，而且是除了特典以外最早的那两个。模型会把结束时间当成开演。"""
    seen = {f"{int(m[1]):02d}:{m[2]}" for x in lines if not _LATER.search(x) for m in _TIME.finditer(x) if (int(m[1]), int(m[2])) != day}
    ends = {f"{int(m[3]):02d}:{m[4]}": f"{int(m[1]):02d}:{m[2]}" for x in lines for m in _SPAN.finditer(x)}
    o, s = _hm(a.get("open")), _hm(a.get("start"))
    if o and s and 5 <= _mins(s) - _mins(o) <= 60 and s not in ends and not any(t < s for t in seen if t != o) and ({o, s} & seen or not seen and _DOORS.search(" ".join(lines))):  # 两个都写了、前后也说得通，图上也认得出一个，或者一个时间都没认出来、只认得出 OPEN、START：花体字的时间，图片识字常常认不全
        return o, s
    o = o if o in seen and o != s else None
    if s in ends and ends[s] in seen and ends[s] > (o or ""):  # 「18:00-21:00」填了后一个
        s = ends[s]
    if s not in seen or o and not 0 < _mins(s) - _mins(o) <= 150 or any(t < s for t in seen if t != o) or not o and not re.search(r"start|开演|开场|演出(?!地点|场地|团体|阵容|名单|嘉宾)", " ".join(lines), re.I):
        return None, None
    if not o and (at := [x for x in lines if any(f"{int(m[1]):02d}:{m[2]}" == s for m in _TIME.finditer(x))]) and all(re.search(r"入[场場]|检票|[o0]pen|预售|开票|开抢", x, re.I) and not re.search(r"start|开演|开场", x, re.I) for x in at):  # 「入场 18:00」「预售 19:00 开抢」：不是开演
        return None, None
    return o if o and all(t >= o for t in seen) else None, s


def cost(a: dict, lines: list[str]) -> list[dict]:
    """票价：每一个数都要在图上认得出，而且那一行说的不是特典券、周边。"""
    out: list[dict] = []
    for want in dict.fromkeys(x for x in a.get("prices") or () if isinstance(x, int)):
        at = [i for i, x in enumerate(lines) if any(int(m[1]) == want for m in _COST.finditer(x))]
        at = [i for i in at if not _ASIDE.search(lines[i]) and (_KIND.search(lines[i]) or not _STALL.search(next((x for x in lines[:i][::-1] if not re.search(r"\d", x)), ""))) and (re.search(r"[¥￥元]|\d\s*[Rr](?:mb)?(?![a-z])", lines[i]) or _KIND.search(lines[i]) or re.search(r"票价|ticket", " ".join(lines[max(0, i - 2):i]), re.I))]
        if not 20 <= want <= 3000 or not at:
            return []
        kind = next((m[0] for i in at if (m := _KIND.search(lines[i]))), "")
        out.append({"name": f"{kind}票" if kind and not re.search(r"票$|VIP$", kind, re.I) else kind, "price": want})
    names = [x["name"] for x in out]
    if "" in names or len(set(names)) < len(names):  # 对不上是什么票的，只写价钱
        out = [{"name": "" if i else "票价", "price": x["price"]} for i, x in enumerate(sorted(out, key=lambda x: x["price"]))]
    return out


_ANY_HALL = re.compile(r"(?i)live|house|剧场|劇場|剧院|文化|演出|音乐|空间|space|中心|广场|酒吧|\bbar\b|俱乐部|club|studio|mini")  # 光写着这些，没说是哪一家


def place(ev: dict, a: dict, lines: list[str]) -> str | None:
    """场地：认得、又在这座城市的；不认得的，图上得一字不差地写着。"""
    v = clean_venue(unicodedata.normalize("NFKC", a.get("venue") or ""))
    hosts = {key(clean_group(s["author"])) for s in ev["sources"] if s.get("author")}
    if not v or not 2 <= len(v) <= 40 or (k := key(v)) in hosts or k in key(ev["title"]) or key(ev["title"]) in k:
        return None
    if ev.get("city") and find_city(v) not in (None, ev["city"]):
        return None
    if halls := stages(v):
        v = re.sub(r"\s*[(].*$", "", v)  # 小字的门牌号模型会抄错，地址照图上认出来的写（见 pics.place）
        return v if ev.get("city") and {*halls.values()} <= {ev["city"], None} and ev["city"] in halls.values() else None
    return v if re.search(r"(?i)live\s*house|livehouse|剧场|劇場|剧院|馆|空间|space|中心|广场|酒吧|\bbar\b|俱乐部|club|studio|\blive\b|(?:[负-]?[一二三四五六七八九十\d]\s*[楼层]|[FfBb]\d).{0,4}(?:舞台|中庭)$", v) and len(key(_ANY_HALL.sub("", v))) > 1 and any(k in key(x) for x in lines) else None


_NOT_ONE = re.compile(r"^(?:dj|mc|vj|pa|主持|摄影|嘉宾|待公布|and\s*more|coming\s*soon|特典会|换气时间|休息|\W*)$|偶像节|事务所|制作委员会|特典会|拼盘|票价|(?:圣诞|新年|跨年|元旦|春节)\\s*(?:sp|特别|live)|个人势$|初远征|入[场場]|开演|\d:\d|小红书|微博|扫码|二维码", re.I)


def acts(ev: dict, a: dict, lines: list[str], groups) -> list[str]:
    """阵容：只收认得的团，写成池子里的写法。认下来的不到一大半，就当这张不是阵容。"""
    if not hasattr(groups, "near") or alone(ev["title"], ev["lineup"]) or for_him("\n".join(lines)):
        return []
    hosts, title, spot = {key(clean_group(s["author"])) for s in ev["sources"] if s.get("author") and s["kind"] != "团体"}, key(ev["title"]), key(ev.get("venue") or "")
    star = fete(ev["title"]).get(True, set())  # 寿星是一位成员，不是团
    out, said = [], [x.strip(" -—_*★☆♡.:：") for x in a.get("lineup") or () if isinstance(x, str)]
    said = [x for x in dict.fromkeys(said) if not (_NOT_ONE.search(x) or _JUNK.search(x) or (k := key(x)) in hosts or norm_name(x) in star or len(k) > 3 and (k in spot or k in title and not groups.exact(x)))]
    for x in said:
        if is_other(x, names=[x]):  # 另一个圈子的，整张不用
            return []
        if hit := groups.near(x):
            out.append(hit)
    out = [x for x in dict.fromkeys(out) if key(x) not in hosts]
    return split_names("\n".join(out)) if len(out) > 1 and 5 * len(out) >= 3 * len(said) else []


def fill(ev: dict, store, groups, few: bool) -> dict:
    """这一场空着的，拿模型读的来补：先看封面，再看别的图。封面换成了新的，旧海报上读到的照用。few：阵容还没有，或者只知道一两个。"""
    from .pics import of
    out: dict = {}
    for p in dict.fromkeys([ev.get("pic"), *of(ev)]):
        if isinstance(p, str) and (a := answer(store, p)):
            out |= {k: v for k, v in _fill({**ev, **out}, store, groups, few and "lineup" not in out, p, a).items() if k not in out}
    return out


def _fill(ev: dict, store, groups, few: bool, p: str, a: dict) -> dict:
    """照一张图补：图是这一场的、日子也对，才往下看。"""
    from .pics import find_days, gratis, notes, proof
    if not (n := notes(store, p)) or not (fit := proof(ev, n)) or any(fit[:3]):
        return {}
    lines, day = [_DOT.sub(r"\1\2:\3", unicodedata.normalize("NFKC", x)) for x in _lines(n)], tuple(map(int, ev["date"][5:].split("-")))
    days, m = find_days(lines), re.fullmatch(r"\D*(\d{1,2})\D+(\d{1,2})\D*", str(a.get("date") or ""))
    said = (int(m[1]), int(m[2])) if m else None
    if said not in (None, day) or len(days) > 1 or not said and days != {day}:  # 几天写在一张图上的，分不清哪天几点
        return {}
    out: dict = {}
    o, s = times(a, lines, day)
    whole = " ".join(lines)
    if _half_of(ev.get("day")) == "夜" and re.search(r"昼|午场|日场", whole) and re.search(r"夜|晚场", whole):  # 两场写在一张图上，模型说的是前一场
        o = s = None
    if s and not ev.get("start") and (not ev.get("open") or ev["open"] in (o, s)):
        out.update(start=s, **({"open": o} if o else {"open": None} if ev.get("open") == s else {}))
    elif s and o and s == ev.get("start") and not ev.get("open"):
        out["open"] = o
    if fit[-1] and any(p in (s.get("pics") or ()) and (len(s["pics"]) > 1 or store.told_by(s["url"]) > 1) for s in ev["sources"]):  # 只有日子对得上，帖子里又不止一张图：可能是同一天另一场的
        return out
    if not ev.get("venue") and (v := place(ev, a, lines)):
        out["venue"] = v
    if not ev.get("prices") and "免费" not in (ev.get("tags") or ()) and not gratis(ev, store) and (c := cost(a, lines)):
        out["prices"] = c
    if few and len(who := acts(ev, a, lines, groups)) > len(ev["lineup"]):
        from .tt import match
        if all(match(x, who) for x in ev["lineup"]):
            out["lineup"] = who
    return out


def _lines(n: dict) -> list[str]:
    from .pics import words
    return words(n) or []


# —— 看海报这一边 ——

def fetch(folder: Path, seconds: float = 1500) -> list[Path]:
    """模型的两个文件。没有就下载，内容对得上才用。"""
    folder.mkdir(parents=True, exist_ok=True)
    for name, sha in MODEL.items():
        if (f := folder / name).exists():
            continue
        part, seen, stop = f.with_suffix(".part"), hashlib.sha256(), time.time() + seconds
        with urllib.request.urlopen(urllib.request.Request(HOME + name, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r, open(part, "wb") as out:
            while chunk := r.read(1 << 20):
                seen.update(chunk)
                out.write(chunk)
                if time.time() > stop:
                    raise TimeoutError(name)
        if seen.hexdigest() != sha:
            part.unlink()
            raise ValueError(f"{name} 内容不对")
        part.rename(f)
    return [folder / name for name in MODEL]


def shrink(body: bytes) -> str:
    """缩小，写成网址的样子交给模型。拆图在单独的程序里做，不带钥匙。"""
    r = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("shrink.py"))], input=body, capture_output=True, check=True, timeout=60, env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir()})
    return "data:image/jpeg;base64," + base64.b64encode(r.stdout).decode()


class Reader:
    """看图模型：在本机开一个小服务，只有自己连得上。"""

    def __init__(self, folder: Path, port: int = 8765):
        self.at = f"http://127.0.0.1:{port}"
        model, eye = fetch(folder)
        self.run = subprocess.Popen([str(folder / "llama-server"), "-m", str(model), "--mmproj", str(eye), "-t", str(os.cpu_count() or 4), "-c", "8192", "-np", "1", "--cache-ram", "0", "--host", "127.0.0.1", "--port", str(port)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir()})
        for _ in range(150):
            with contextlib.suppress(OSError):
                urllib.request.urlopen(f"{self.at}/health", timeout=5).close()
                return
            if self.run.poll() is not None:
                break
            time.sleep(2)
        self.close()
        raise RuntimeError("模型没开起来")

    def ask(self, image: str) -> dict:
        body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": image}}, {"type": "text", "text": ASK}]}], "temperature": 0, "max_tokens": 700, "repeat_penalty": 1.05,
                "response_format": {"type": "json_schema", "json_schema": {"name": "p", "schema": FORM}}}
        with urllib.request.urlopen(urllib.request.Request(f"{self.at}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900) as r:
            a = json.loads(json.load(r)["choices"][0]["message"]["content"])
        json.dumps(a, ensure_ascii=False).encode()  # 半个字符存不下来，算没读成
        return a

    def close(self) -> None:
        self.run.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.run.wait(20)


def poster(pid: str, waits=(0, 4, 15)) -> bytes:
    """取原图。隔着大半个地球，断线是常事，多试两次；大图一直给不出来的，最后取小一号的；图已经没了的不试。"""
    from .pics import CDN, REFERER
    from .sources import http
    why = None
    for i, w in enumerate(waits):
        time.sleep(w)
        try:
            r, body = http(f"{CDN}/{'orj1080' if i and i == len(waits) - 1 else 'mw2000'}/{pid}.jpg", REFERER, timeout=40)
            if len(body) > 500 and (r.headers.get("Content-Type") or "").startswith("image/"):
                return body
            why = ValueError("不是图片")
        except urllib.error.HTTPError as ex:
            if ex.code in (404, 410):
                raise
            why = ex
        except Exception as ex:
            why = ex
    raise why


def _died(reader) -> bool:
    """模型的程序自己退出了没有。"""
    try:
        return bool(run := getattr(reader, "run", None)) and run.wait(5) is not None
    except subprocess.TimeoutExpired:
        return False


def work(todo: list[str], seen: dict[str, dict], reader, save, stop: float, get=poster) -> int:
    """一张一张读，读完一张存一次。读不成的记一笔，下回再试。图床连着三张都连不上、模型的程序退出了，这一回就到这里。
    取不到的先放着：别的取得到，才算是图的问题（n）；一张都没取到的，是图床的问题，另外记（m），能多等很多回。"""
    done, lost, got = 0, {}, False
    for p in todo:
        if time.time() > stop:
            break
        at, was, body = time.time(), seen.get(p), None
        try:
            body = get(p)
            seen.update(lost)
            lost, got = {}, True
            seen[p] = {"w": WAY, "a": reader.ask(shrink(body))}
            done += 1
            log.info("读好一张，用了 %d 秒", time.time() - at)
        except Exception as ex:
            log.warning("这张没读成，用了 %d 秒：%s %s", time.time() - at, type(ex).__name__, str(ex)[:120])
            old = {k: x for k, x in (was or {}).items() if k in ("n", "m")} if (was or {}).get("w") == WAY else {}
            away = body is None and not isinstance(ex, ValueError) and getattr(ex, "code", 0) not in (404, 410)
            (lost if away else seen)[p] = {**old, "w": WAY, "n": old.get("n", 0) + 1}
            if len(lost) > 2:
                break
            if body is not None and isinstance(ex, OSError) and _died(reader):
                save(seen)
                log.warning("模型的程序退出了，下回接着读")
                break
        save(seen)
    if lost and got and len(lost) < 3:
        seen.update(lost)
        save(seen)
    elif lost:
        log.warning("图床连不上，下回再读")
        if not got:
            for p, x in lost.items():
                seen[p] = {**x, "n": x["n"] - 1, "m": x.get("m", 0) + 1}
            save(seen)
    return done


def blend(book: dict[str, dict], mine: dict[str, dict], gone: set) -> dict[str, dict]:
    """这一台读的并进大家的答案里。同一张别的机器读成了、这一台没读成的，用读成的；演完的（gone）不留。"""
    new = {p: x for p, x in mine.items() if "a" in x or "a" not in (y := book.get(p) or {}) or y.get("w") != x.get("w")}
    return {p: x for p, x in {**book, **new}.items() if p not in gone}


def push(mine: dict[str, dict], gone: set, to: str, name: str = "posters.json", limit: int = 240, waits=(0, 3, 6, 12, 25)) -> bool:
    """答案单独放一个分支：取来最新的，把这一台读的并进去，整个换掉。中间被别的机器抢先的，重来。推不上去的，下一次一起推。"""
    who, why, stop = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"], None, time.time() + limit
    for w in waits:
        if why and time.time() + w > stop:
            break
        time.sleep(w * random.uniform(.5, 1))
        with tempfile.TemporaryDirectory() as d:
            def git(*a: str) -> str:
                return subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, timeout=max(1, min(60, stop - time.time()))).stdout.decode("utf-8")
            try:
                git("init", "-q", "-b", "posters")
                book, at = {}, ""
                if git("ls-remote", to, "refs/heads/posters"):
                    git("fetch", "-q", "--depth", "1", to, "refs/heads/posters")
                    at, book = git("rev-parse", "FETCH_HEAD").strip(), json.loads(git("show", f"FETCH_HEAD:{name}"))
                (Path(d) / name).write_text(json.dumps(blend(book, mine, gone), ensure_ascii=False, indent=0, sort_keys=True), "utf-8")
                git("add", name)
                git(*who, "commit", "-qm", "更新")
                git("push", "-q", f"--force-with-lease=refs/heads/posters:{at}", to, "posters:refs/heads/posters")
                return True
            except (OSError, ValueError, subprocess.SubprocessError) as ex:
                why = ex
    log.warning("答案没推上去：%s", type(why).__name__)  # 命令里带着钥匙，不写出来
    return False


def main() -> None:
    """用法：python -m radar.posters 网页数据 答案 模型文件夹。边读边把答案推上去。
    只写模型文件夹的，先把模型下载好；不写模型文件夹的，只说分给几台（最多 MOST 台）。环境变量 PART 是第几台、一共几台（见 share），DAY 是分活那天。"""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if len(sys.argv) == 2:
        fetch(Path(sys.argv[1]))
        return
    data, out = map(Path, sys.argv[1:3])
    events = json.loads(data.read_text("utf-8"))["events"]
    seen = json.loads(out.read_text("utf-8")) if out.exists() else {}
    keep = {e.get("pic") for e in events if isinstance(e.get("pic"), str)}
    gone = {*seen} - keep
    seen = {p: x for p, x in seen.items() if p in keep}  # 演完的不留
    todo = wanted(events, seen, os.environ.get("DAY") or now().date().isoformat())
    if len(sys.argv) == 3:
        return print(json.dumps(parts(len(todo), int(os.environ.get("MOST") or 1))))
    if not (todo := share(todo, os.environ.get("PART") or "0/1")):
        return log.info("都读过了")
    log.info("要读 %d 张", len(todo))

    token, repo, last, was = os.environ.pop("GH_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", ""), 0.0, dict(seen)
    sent: dict[str, dict] = {}

    def save(book: dict, end: bool = False) -> None:
        nonlocal last, sent
        out.write_text(json.dumps(book, ensure_ascii=False, indent=0, sort_keys=True), "utf-8")
        if token and (mine := {p: x for p, x in book.items() if x != was.get(p)}) != sent and (end or time.time() - last > 240):
            sent = mine if push(mine, gone, f"https://x-access-token:{token}@github.com/{repo}.git", out.name, 240 if end else 90) else sent
            last = time.time()  # 从推完算起：GitHub 没回音的时候，不能读一张就等一回
    reader = Reader(Path(sys.argv[3]))
    try:
        log.info("读好 %d 张", work(todo, seen, reader, save, time.time() + LONGEST))
    finally:
        reader.close()
        save(seen, True)


if __name__ == "__main__":
    main()
