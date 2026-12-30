"""名单检查：开工前先看一遍能自己改的那几份文件。没毛病的在存档的 good 里留一份底；写坏的先换回上一份好的，再说清是哪个文件、大概第几行。

由 scan.yml 和 tickets.yml 在开工前各运行一次：python3 -m radar.check。盯票那边没有 BARK，只换不说。
名单写坏了这里还得能跑：开头只用标准库和 alarm。"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import urllib.parse
import zlib
from pathlib import Path

from .alarm import push

HERE = Path(__file__).parent
TEXTS = ("accounts.txt", "cities.txt", "groups.txt", "更正.txt")
_ID, _DAY, _ROLE = re.compile(r"\d+"), re.compile(r"20\d\d-[01]\d-[0-3]\d(?: .+)?"), re.compile("主催|揭示板|团体|场地")
_TIME = re.compile(r"[0-2]\d:[0-5]\d")
_FIX = {"?title": str, "?venue": str, "?city": str, "?open": str, "?start": str, "?end": str, "?ticket_hint": str, "?ticket_url": str, "?shop": str, "?lineup": [str], "?tags": [str], "?cut": [str], "?new": [str], "?rows": [list],
        "?prices": [{"name": str, "price": int}], "?drop": dict, "?spots": dict, "?ends": dict, "?cam": list, re.compile("[a-z_]+"): object}
_SHOW = {"slug": str, "title": str, "date": _DAY, "?open": _TIME, "?start": _TIME, "?end": _TIME, "venue": str, "?prices": [list], "lineup": [str], "url": str, "host": str}


def parts(code: str) -> dict:
    """cast.json 里程序会读的小节，照 cast.py 里读了哪几个认：加了新的小节，这里自动认得。"""
    return {f"?{k}": object for k in re.findall(r"""\bbook(?:\.\w+\(|\[)\s*["'](\w+)["']""", code)}


BOOKS = {  # 每份名单该是什么样：... 是随便什么名字，前面带问号的可以没有，数字是一串文字至少几个
    "mend": {"?groups": [str], ...: {_DAY: {**_FIX, "?add": _FIX, "?fill": _FIX}}},
    "others": {"a": [str], "n": [str], "t": [str]},
    "organizers": {"version": int, "accounts": [{"name": str, "uid": _ID, "role": _ROLE, "city": str}]},
    "homes": {...: str},
    "leads": [(re.compile(r"https://weibo\.com/\d+/\w+"), re.compile("主催|揭示板|团体|场地|微博"), ...)],  # 第三段可以没有：换个记号就再看一遍
    "hub": {"hosts": [str], "groups": [str], "no": [str], "?stars": {...: [str]}, "?extra": {...: list}, "?alias": {...: str}, "?shows": [_SHOW]},
    "hk": {"hosts": [str], "?weibo": [str], "groups": [3], "shows": [{**_SHOW, "prices": [list], "start": _TIME}]},
    "cast": {**parts((HERE / "cast.py").read_text("utf-8")), "?bye": {...: str}, "?out": [str], "?parts": {...: dict}, "?rest": {...: list}, "?hues": {...: str}, "?look": {...: str}, "?aka": {...: list}, _ID: [list]},
}


def decode(raw: bytes) -> str:
    """电脑上的记事本可能带 BOM，也可能存成 GBK、UTF-16，都认得。"""
    for code in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030"):
        try:
            if "\0" not in (text := raw.decode(code)):
                return text
        except UnicodeDecodeError:
            pass
    raise ValueError("整份文件读不出文字")


def read_cities(text: str) -> list[str]:
    return [re.sub("市$", "", c) for line in text.splitlines() for c in re.split(r"[\s,，、]+", line.split("#")[0]) if c]


def odd(x, shape, near: str = "") -> tuple[str, str] | None:
    """跟该有的样子哪里对不上：(怎么不对, 附近写着什么)。"""
    here = near if isinstance(x, (dict, list)) else str(x)
    if isinstance(shape, re.Pattern):
        return None if isinstance(x, str) and shape.fullmatch(x) else (f"「{str(x)[:30]}」写法不对" + {_DAY: "，日期要写成 2027-01-02", _TIME: "，时间要写成 19:00"}.get(shape, ""), here)
    if isinstance(shape, int):
        return None if isinstance(x, list) and len(x) >= shape and all(isinstance(v, str) for v in x) else (f"「{near[:30]}」这一组要写满 {shape} 段文字", near)
    if isinstance(shape, type):
        return None if isinstance(x, shape) else (f"「{near[:30]}」里的内容写法不对", near)
    if isinstance(shape, tuple):
        more = shape[-1] is ...  # 后面还能再写一段文字
        shape = shape[:-1] if more else shape
        if not isinstance(x, list) or not len(shape) <= len(x) <= len(shape) + more or not all(isinstance(v, str) for v in x[len(shape):]):
            return f"「{str(x)[:40]}」要写成两段", str(x[0] if isinstance(x, list) and x else x)
        return next((o for v, s in zip(x, shape) if (o := odd(v, s, near))), None)
    if isinstance(shape, list):
        if not isinstance(x, list):
            return f"「{near[:30]}」要用方括号 [ ] 括起来", near
        return next((o for v in x if (o := odd(v, shape[0], next((s for s in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else [v]) if isinstance(s, str)), near)))), None)
    if not isinstance(x, dict):
        return f"「{near[:30]}」要用花括号 {{ }} 括起来", near
    for k, s in shape.items():
        if isinstance(k, str) and (name := k.lstrip("?")) not in x and k[0] != "?":
            return f"「{near[:30]}」缺了 {name}" if near else f"缺了 {name}", near
        if isinstance(k, str) and x.get(name) is not None and (o := odd(x[name], s, name if not near else near)):
            return o
    free = next(((k, s) for k, s in shape.items() if not isinstance(k, str)), None)
    for k, v in x.items() if free else ():
        if k in shape or f"?{k}" in shape:
            continue
        if free[0] is not ... and not free[0].fullmatch(k):
            return f"「{k[:30]}」写法不对" + ("，日期要写成 2027-01-02" if free[0] is _DAY else ""), k
        if o := odd(v, free[1], k):
            return o
    return None


def look(name: str, text: str) -> tuple[int, str] | None:
    """没毛病返回 None；不然是大概第几行、怎么不对。"""
    line = lambda s: 1 + text[:max(0, text.find(s))].count("\n") if s else 1
    if name.endswith(".json"):
        if not text.strip():
            return 1, "文件是空的"
        try:
            x = json.loads(text)
        except json.JSONDecodeError as ex:
            near = re.sub(r"\s+", " ", text[max(0, ex.pos - 20):ex.pos + 10]).strip()
            return ex.lineno, f"逗号、引号或括号不对，在「{near}」附近"
        return (line(bad[1]), bad[0]) if (bad := odd(x, BOOKS[name[:-5]])) else None
    rows = [re.sub(r"(^|\s)#.*", "", l).strip() for l in text.splitlines()]
    if name == "accounts.txt":
        return next(((n, f"「{l[:40]}」不是微博主页链接") for n, l in enumerate(rows, 1) if "://" in l and not re.search(r"weibo\.(?:com|cn)/(?:u/|profile/)?\d{6,}", l)), None)
    if name == "cities.txt":
        from .parser import KNOWN
        return next(((n, f"「{c}」不是认得的城市") for n, l in enumerate(rows, 1) for c in read_cities(l) if c not in KNOWN), None)
    return None


def usable(name: str, text: str) -> bool:
    """有几行写错，别的行还能用的，不用换。"""
    if name == "cities.txt":
        from .parser import KNOWN
        return any(c in KNOWN for c in read_cities(text))
    return name.endswith(".txt")


def check(env: dict, state: Path, root: Path = HERE.parent) -> list[str]:
    """看一遍，返回写错了的文件。每次写错只推一条，改好以后再写错还会说。"""
    good, note, wrong = state / "good", state / "alarm.json", []
    good.mkdir(parents=True, exist_ok=True)
    try:
        book = json.loads(note.read_text("utf-8"))
    except (OSError, ValueError):
        book = {}
    said = book.get("bad", {})
    now_ = dict(said)
    for path in [*(f"radar/{n}.json" for n in BOOKS), *TEXTS]:
        f, name = root / path, path.rpartition("/")[2]
        kept = good / name
        raw = f.read_bytes() if f.exists() else None
        if raw is None and name in TEXTS:  # 三份文本和更正都可以没有
            continue
        try:
            text = decode(raw or b"")
            bad = look(name, text)
        except ValueError as ex:
            text, bad = "", (1, str(ex))
        if not bad:
            if text.encode() != raw:  # 换成程序都认得的编码
                f.write_bytes(text.encode())
            if not kept.exists() or kept.read_bytes() != text.encode():
                kept.write_bytes(text.encode())
            now_.pop(path, None)
            continue
        wrong.append(path)
        back = not (text and usable(name, text)) and kept.exists()
        if back:
            if raw is not None and not env.get("GITHUB_ACTIONS"):  # 在自己电脑上跑的，写坏的那份别弄丢
                f.with_name(f"{name}.写坏").write_bytes(raw)
            shutil.copyfile(kept, f)
        elif text:
            f.write_bytes(text.encode())
        then = "这次先用上一份好的，扫描照常。" if back else "别的行照用。" if text and usable(name, text) else "没有上一份可以用，扫描会停，请马上改。"
        print(f"{path} 第 {bad[0]} 行：{bad[1]}。{then}")
        key = f"{zlib.crc32(raw or b''):x}"
        url = f"https://github.com/{env.get('GITHUB_REPOSITORY', '')}/edit/main/{urllib.parse.quote(path)}"
        if said.get(path) != key and push(env, f"file-{zlib.crc32(name.encode()):x}", f"{name} 第 {bad[0]} 行写错了", f"{bad[1]}。\n{then}点开就能修改。", url):
            now_[path] = key
    if now_ != said:
        note.write_text(json.dumps({**book, "bad": now_}, ensure_ascii=False, indent=1), "utf-8")
    return wrong


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not check(dict(os.environ), Path("state")):
        print("名单都没问题")
