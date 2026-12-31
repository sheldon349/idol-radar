import sys
import tempfile

from radar import pics
from radar.engine import Engine

Engine.strict = pics.STRICT = True  # 测试里出了错就停下来，不跳过

if sys.version_info < (3, 10):  # 旧版没有 ignore_cleanup_errors
    class TemporaryDirectory(tempfile.TemporaryDirectory):
        def __init__(self, *a, ignore_cleanup_errors=False, **kw):
            super().__init__(*a, **kw)

    tempfile.TemporaryDirectory = TemporaryDirectory
