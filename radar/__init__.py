"""地偶雷达。"""
import re

for _k, _n in (("_MAXCACHE", 8192), ("_MAXCACHE2", 4096)):  # 读帖子用到四千多条正则，自带的只记得住五百条，忘了又要重新编译：一轮扫描有一半时间花在这上面
    if isinstance(getattr(re, _k, None), int):
        setattr(re, _k, max(getattr(re, _k), _n))
