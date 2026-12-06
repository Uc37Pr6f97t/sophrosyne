"""职责：锁安全地复制 History 文件（唯一碰 Chrome 文件的 I/O）。

接口：
    copy_history(src: Path) -> Path | None   # 失败返回 None（跳过本周期）

设计：Chrome 持锁但开读共享，shutil.copy2 通常可读；偶发锁冲突
    （Chrome 写事务中）→ 失败即放弃本周期，下周期重试，采集器绝不为锁崩溃。
快照 stateless：不携带任何跨周期状态，增量语义由游标负责。
生命周期：返回的临时文件由调用方负责删除（读完即删）。
"""
from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)


def copy_history(src: Path) -> Path | None:
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    try:
        shutil.copy2(src, tmp.name)
        return Path(tmp.name)
    except (PermissionError, OSError) as e:
        log.warning("History 复制失败（锁冲突?），跳过本周期: %s", e)
        tmp.unlink(missing_ok=True)
        return None
