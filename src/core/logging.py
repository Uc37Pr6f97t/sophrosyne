"""进程内自管日志：每模块独立目录 + N 份循环轮转。

目录：`logs/<module>/<module>.log_1 … <module>.log_N`
规则：当前文件写满（>= max_bytes）→ 切到下一序号；写满第 N 份后回到 log_1 **清空覆盖**，循环。
好处：单模块磁盘用量有上界 = N × max_bytes；每进程写自己目录，无多进程抢同一文件问题。
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path


class RoundRobinFileHandler(logging.Handler):
    def __init__(self, logs_root: str | Path, module: str, max_bytes: int, count: int,
                 encoding: str = "utf-8") -> None:
        super().__init__()
        self.module = module
        self.dir = Path(logs_root) / module
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes if max_bytes > 0 else 5 * 1024 * 1024
        self.count = count if count > 0 else 5
        self.encoding = encoding
        self.terminator = "\n"
        self._idx = self._detect_current()
        self._stream = None
        self._size = 0
        self._open(self._idx, append=True)

    def _path(self, i: int) -> Path:
        return self.dir / f"{self.module}.log_{i}"

    def _detect_current(self) -> int:
        """重启后按 mtime 选当前份继续写；无则从 1 开始。"""
        best_i, best_mt = 1, None
        for i in range(1, self.count + 1):
            p = self._path(i)
            if p.exists():
                mt = p.stat().st_mtime
                if best_mt is None or mt > best_mt:
                    best_mt, best_i = mt, i
        return best_i

    def _open(self, i: int, append: bool) -> None:
        p = self._path(i)
        self._stream = open(p, "a" if append else "w", encoding=self.encoding)
        self._size = p.stat().st_size if append else 0

    def _roll(self) -> None:
        try:
            self._stream.close()
        except Exception:
            pass
        self._idx = self._idx % self.count + 1  # 到 N 后回 1
        self._open(self._idx, append=False)      # 清空覆盖最老的一份

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) + self.terminator
            nbytes = len(msg.encode(self.encoding))
            if self._size > 0 and self._size + nbytes > self.max_bytes:
                self._roll()
            self._stream.write(msg)
            self._stream.flush()
            self._size += nbytes
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        try:
            self._stream.close()
        except Exception:
            pass
        super().close()


_LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}


def setup_logging(module: str, logs_dir: str | Path, cfg) -> None:
    """按配置为进程配置根日志：写 logs/<module>/<module>.log_N（循环轮转）+ 控制台。"""
    root = logging.getLogger()
    root.setLevel(_LEVELS[str(cfg.level).upper()])  # 非法级别 KeyError → fail-fast
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RoundRobinFileHandler(logs_dir, module, cfg.max_bytes, cfg.count)
    fh.setFormatter(fmt)
    root.addHandler(fh)

    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    root.addHandler(sh)
