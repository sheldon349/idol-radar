"""故障提醒：扫描连续出错、外部定时停了、GitHub 快要停用定时扫描，推到手机上。由 scan.yml 在扫描前后各运行一次。这几件事只在这里说；钥匙快到期由 cloud.look_after 说。

名单或程序写坏了，扫描起不来，这里还得能响：所以只用标准库，不引用别的文件。
存档里的 alarm.json 记着：ok 上次扫描成功的时间，broke 连续出错几次，kept 上次自动续期的时间，said 每种提醒上次发成功的时间。存档是公开的，只写时间和次数。"""
from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

HERE, DAY = Path(__file__).parent, 86400
TIMES = 3  # 扫描连续出错几次才说
IDLE, AGAIN = 45, 5  # main 分支多少天没有改动、也没有自动续期（scan.yml 的「一直开着」）就提醒，之后隔几天再提醒一次。满 60 天 GitHub 会停用定时扫描


def bark(given: str) -> tuple[str, str]:
    """整条 Bark 链接或只有密钥都行。返回服务器（没写就是空的）和密钥。"""
    given = given.strip().strip("\"'“”‘’<>")
    m = re.search(r"(https?://[^/\s]+)/([^/\s?#]+)", given)
    return (m[1], m[2]) if m else ("", given)


def push(env: dict, name: str, title: str, body: str, url: str) -> bool:
    """发成功了才返回 True。同一种提醒编号相同，手机上只留最新一条。"""
    server, key = bark(env.get("BARK") or "")
    if not key:
        return False
    data = {"device_key": key, "title": title, "body": body, "url": url, "group": "地偶雷达", "level": "active", "id": f"alarm-{name}"}
    try:
        urllib.request.urlopen(urllib.request.Request((server or "https://api.day.app") + "/push", json.dumps(data).encode(), {"Content-Type": "application/json; charset=utf-8"}), timeout=10).close()
    except Exception as ex:  # 原文里可能带着密钥，只写是哪一类
        print(f"「{title}」没有发出去，下次再发：{type(ex).__name__} {getattr(ex, 'code', '')}")
        return False
    print(f"「{title}」已推送")
    return True


# ---------------------------------------------------------------- 扫描为什么出错

def why(ex: BaseException) -> str:
    """把报错说成看得懂的一句话。只说是哪一类、在哪个文件第几行，不带原文：里面可能有密钥。"""
    if isinstance(ex, sqlite3.DatabaseError):
        return "存档里的数据库读写不了"
    if isinstance(ex, (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError, socket.gaierror)):
        return "网络不通，多半过一会儿自己恢复"
    at = next((f"{Path(f.filename).name} 第 {f.lineno} 行，" for f in reversed(traceback.extract_tb(ex.__traceback__)) if Path(f.filename).parent.name == HERE.name), "")
    return f"程序处理内容时出错（{at}{type(ex).__name__}）。刚改过文件的，先检查改的那一处"


def blame(ex: BaseException) -> None:
    """扫描程序出错时把原因留给后面那一步，连着几次才推到手机。"""
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"why={why(ex)}\n")


def spoilt(here: Path = HERE) -> tuple[str, str] | None:
    """哪个文件写坏了：多一个逗号、漏一个括号、存成了别的编码，整轮扫描都起不来。返回文件名和坏在哪。"""
    for f in sorted([*here.glob("*.json"), *here.glob("*.txt"), *here.glob("*.py"), *here.parent.glob("*.txt")]):
        name = f.relative_to(here.parent).as_posix()
        try:
            text = f.read_text("utf-8")
            if f.suffix == ".json":
                json.loads(text)
            elif f.suffix == ".py":
                compile(text, f.name, "exec")
        except UnicodeDecodeError:
            return name, "不是 UTF-8 编码，请在 GitHub 网页上直接改"
        except (SyntaxError, ValueError) as ex:
            return name, f"第 {getattr(ex, 'lineno', None) or '?'} 行附近写错了，多半是逗号、引号或括号"
    return None


# ---------------------------------------------------------------- 还有没有人来叫它

def timer(env: dict) -> bool | None:
    """最近一小时，外部定时来过没有。它用的是用户自己的账号，盯票程序来叫用的是机器人账号。查不到、名单不全时不知道，返回 None。"""
    if env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and (who := env.get("GITHUB_ACTOR")) and not who.endswith("[bot]"):
        return True  # 这一次就是它叫的
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{env['GITHUB_REPOSITORY']}/actions/workflows/scan.yml/runs?per_page=100",
                                     headers={"Authorization": f"Bearer {env['GH_TOKEN']}", "Accept": "application/vnd.github+json", "User-Agent": "radar"})
        with urllib.request.urlopen(req, timeout=10) as r:
            runs = json.loads(r.read())["workflow_runs"]
        if env["GITHUB_RUN_ID"] not in [str(x["id"]) for x in runs]:  # 连这一次都不在里面，说明名单不全
            return None
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        return any(x["event"] == "workflow_dispatch" and x["actor"]["type"] == "User" and x["created_at"] >= since for x in runs)
    except Exception as ex:
        print(f"外部定时在不在，这次没查到：{type(ex).__name__}", file=sys.stderr)
        return None


def changed() -> float | None:
    """main 分支上一次改动的时间。"""
    try:
        return float(subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=HERE.parent, check=True, capture_output=True, timeout=20).stdout)
    except Exception:
        return None


# ----------------------------------------------------------------

def check(env: dict, path: Path) -> None:
    try:
        book = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        book = {}
    t, home = time.time(), f"https://github.com/{env.get('GITHUB_REPOSITORY', '')}"
    said = book.setdefault("said", {})

    def save() -> None:
        path.write_text(json.dumps(book, ensure_ascii=False, indent=1), "utf-8")

    def tell(name: str, *what: str) -> None:
        if push(env, name, *what):  # 发成功了才算说过
            said[name] = t
            save()

    if env.get("SCAN") == "success":
        book.update(ok=t, broke=0)
        said.pop("broke", None)
    else:
        book["broke"] = book.get("broke", 0) + 1
    if env.get("KEPT") == "1":
        book["kept"] = t
    save()  # 先记下来：盯票程序靠 ok 判断扫描还活不活着
    if book["broke"] >= TIMES and "broke" not in said:
        bad = spoilt()
        reason = f"{bad[0]} {bad[1]}" if bad else env.get("WHY") or ("还没开始扫描就停了，多半是 GitHub 临时故障" if env.get("SCAN") == "skipped" else "程序没能启动，请点开看红色那一步")
        tell("broke", "扫描连续出错", f"连续 {book['broke']} 次没有成功，网页暂时停在旧内容。\n原因：{reason}", f"{home}/edit/main/{bad[0]}" if bad else f"{home}/actions/workflows/scan.yml")
    if env.get("TIMER") == "0" and t - said.get("timer", 0) >= DAY:
        tell("timer", "外部定时已停", "一小时没有来触发扫描，网页会更新得很慢。\n请登录 cron-job.org，看任务是否停用、GitHub 令牌是否到期。", "https://console.cron-job.org/jobs")
    if (at := changed()) and (days := int((t - max(at, book.get("kept", 0))) / DAY)) >= IDLE and t - said.get("idle", 0) >= AGAIN * DAY:
        tell("idle", "请改一次 README.md", f"仓库已有 {days} 天没有改动，自动续期也没有成功，满 60 天 GitHub 会停用定时扫描。\n点开后在末尾加上今天的日期，再点 Commit changes。", f"{home}/edit/main/README.md")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["timer"]:  # 结果留给扫描以后那一次；不知道就什么也不写
        if (there := timer(dict(os.environ))) is not None:
            print(f"TIMER={there:d}")
        return
    check(dict(os.environ), Path("state/alarm.json"))


if __name__ == "__main__":
    main()
