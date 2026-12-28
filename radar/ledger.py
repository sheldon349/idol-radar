"""「已推送」记录。盯票和扫描两个程序共用，存在仓库的 tickets 分支：谁先把一张票记上，就由谁来推，手机只响一次。"""
from __future__ import annotations

import base64
import json
import logging
import random
import time
import urllib.error
import urllib.request

log = logging.getLogger("radar")
KEEP = 150  # 留最近多少张


class Ledger:
    def __init__(self, repo: str, token: str):
        self.url, self.token = f"https://api.github.com/repos/{repo}/", token
        self.mine: dict[str, bool] = {}  # 这次运行问过的

    def call(self, path: str, data: dict | None = None, method: str = "GET") -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(data).encode() if data else None, method=method,
                                     headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json", "User-Agent": "radar"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read() or b"{}")

    def read(self) -> tuple[dict, str]:
        d = self.call("contents/said.json?ref=tickets")
        return json.loads(base64.b64decode(d["content"]) or b"{}"), d["sha"]

    def change(self, fn) -> bool:
        """改一处。别的程序刚好也在改时，按最新的重来。fn 返回 False 就是不用改。"""
        for i in range(5):
            book, sha = self.read()
            if fn(book) is False:
                return False
            book = dict(sorted(book.items(), key=lambda x: x[1]["at"])[-KEEP:])
            try:
                self.call("contents/said.json", {"message": "更新", "branch": "tickets", "sha": sha, "content": base64.b64encode(json.dumps(book, ensure_ascii=False).encode()).decode()}, "PUT")
                return True
            except urllib.error.HTTPError as ex:
                if ex.code not in (409, 422):
                    raise
                time.sleep(random.uniform(.2, .8) * (i + 1))
        raise OSError("记录一直在变")

    def claim(self, key: str) -> bool:
        """这张票由我来推吗。记录打不开时照推：响两次好过没响。"""
        if key not in self.mine:
            try:
                self.mine[key] = self.change(lambda b: False if key in b else b.update({key: {"at": round(time.time(), 1)}}))
            except (OSError, ValueError, KeyError) as ex:
                log.warning("已推送记录打不开：%s", type(ex).__name__)
                self.mine[key] = True
        return self.mine[key]

    def release(self, keys: list[str]) -> None:
        """没推成，让另一个程序来推。"""
        self.change(lambda b: None if [b.pop(k, None) for k in keys] else False)
        for k in keys:
            self.mine.pop(k, None)

    def add(self, keys: list[str], **more) -> None:
        self.change(lambda b: None if [b.setdefault(k, {"at": round(time.time(), 1)}).update(more) for k in keys] else False)

    def start(self, workflow: str, **inputs) -> None:
        self.call(f"actions/workflows/{workflow}/dispatches", {"ref": "main", "inputs": inputs}, "POST")
