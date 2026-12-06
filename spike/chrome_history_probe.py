# -*- coding: utf-8 -*-
"""Spike: 验证 Chrome/Edge History 真实数据。

验证点(对应 docs/讨论结论):
  1. WebKit 时间戳换算: 微秒、从 1601-01-01 起, 常数 11644473600
  2. visit_duration 实际值分布 —— 实测单位是微秒(非毫秒), 非空率 75~77%
  3. 多 profile 枚举(Default / Profile N)
  4. visits JOIN urls schema 兼容性(不同 Chrome 版本)
  5. 锁文件下的复制读取可行性
  6. 同秒多帧 visit(一次导航拆多条)的存在性 —— 实测存在, 采集器需按 navigation 聚合

用法: python spike/chrome_history_probe.py [--browser chrome|edge|both]
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# WebKit 纪元: 1601-01-01T00:00:00Z 与 1970-01-01T00:00:00Z 的秒差
WEBKIT_TO_UNIX_EPOCH_S = 11644473600

# 合理性窗口(WebKit 微秒): 2010-01-01 ~ 2035-01-01
def _w(dt: datetime) -> int:
    return int((dt.timestamp() + WEBKIT_TO_UNIX_EPOCH_S) * 1_000_000)

_W0, _W1 = _w(datetime(2010, 1, 1, tzinfo=timezone.utc)), _w(datetime(2035, 1, 1, tzinfo=timezone.utc))

BROWSERS = {
    "chrome": Path.home() / "AppData/Local/Google/Chrome/User Data",
    "edge": Path.home() / "AppData/Local/Microsoft/Edge/User Data",
}


def webkit_to_iso(webkit_us: int) -> str:
    """WebKit 微秒时间戳 -> ISO8601(UTC)。"""
    unix_s = webkit_us / 1_000_000 - WEBKIT_TO_UNIX_EPOCH_S
    return datetime.fromtimestamp(unix_s, tz=timezone.utc).isoformat()


def profile_dirs(user_data: Path) -> list[tuple[str, Path]]:
    """枚举 profile: Default 或 Profile 前缀目录。"""
    out = []
    for d in sorted(user_data.iterdir()):
        if not d.is_dir():
            continue
        if d.name == "Default" or d.name.startswith("Profile"):
            hist = d / "History"
            if hist.exists():
                out.append((d.name, d))
    return out


def copy_history_locked_safe(src: Path) -> Path | None:
    """复制 History 到临时文件再读(Chrome 持锁时不阻塞)。失败返回 None。"""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    try:
        shutil.copy2(src, tmp.name)
        return Path(tmp.name)
    except (PermissionError, OSError) as e:
        print(f"    [锁冲突] 复制失败: {e}, 跳过本周期")
        return None
    finally:
        pass


def probe_history(history_path: Path, label: str) -> None:
    print(f"\n  ── {label} ({history_path.stat().st_size / 1024:.0f} KB) ──")
    tmp = copy_history_locked_safe(history_path)
    if tmp is None:
        return
    try:
        con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        cur = con.cursor()

        # schema 探测: 确认 visits/urls 表结构
        tables = {r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = {"visits", "urls"} - tables
        if missing:
            print(f"    [schema 异常] 缺少表: {missing}, 跳过")
            return

        total = cur.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
        print(f"    总 visit 数: {total}")

        if total == 0:
            return

        # 时间戳验证: 换算后是否落在合理区间(2010~2035)
        bad_ts = cur.execute(
            f"""SELECT COUNT(*) FROM visits
               WHERE visit_time < {_W0} OR visit_time > {_W1}"""
        ).fetchone()[0]
        print(f"    时间戳换算: {'OK' if bad_ts == 0 else f'异常 {bad_ts} 条'}")

        # visit_duration: 单位是微秒(实测确认), 非空率 + 分布
        with_dur = cur.execute(
            "SELECT COUNT(*) FROM visits WHERE visit_duration > 0"
        ).fetchone()[0]
        print(f"    visit_duration 非空: {with_dur}/{total} ({with_dur * 100 // max(total, 1)}%)")
        if with_dur:
            avg, mx = cur.execute(
                "SELECT AVG(visit_duration), MAX(visit_duration) FROM visits WHERE visit_duration > 0"
            ).fetchone()
            print(f"    duration avg={avg / 1e6:.1f}s max={mx / 1e6:.1f}s (单位:微秒)")

        # transition 分布(位标志解码: 0=LINK, 1=TYPED, 8/32/..=redirect 位)
        trans = Counter(
            r[0] & 0xFF for r in cur.execute("SELECT transition FROM visits")
        )
        print(f"    transition 分布(低字节): {dict(trans.most_common(6))}")

        # 内部页面污染量(日报过滤层的依据)
        internal = cur.execute(
            """SELECT COUNT(*) FROM urls
               WHERE url LIKE 'chrome://%' OR url LIKE 'edge://%'
                  OR url LIKE 'about:%' OR url LIKE 'devtools://%'
                  OR url LIKE 'chrome-extension://%' OR url LIKE 'file://%'
            """
        ).fetchone()[0]
        urls_total = cur.execute("SELECT COUNT(*) FROM urls").fetchone()[0]
        print(f"    内部页面: {internal}/{urls_total} 条 urls ({internal * 100 // max(urls_total, 1)}%)")

        # 最新 5 条样例(人工核对时间戳与 title)
        print("    最新 5 条样例:")
        for vtime, dur, url, title in cur.execute(
            """SELECT v.visit_time, v.visit_duration, u.url, u.title
               FROM visits v JOIN urls u ON u.id = v.url
               ORDER BY v.visit_time DESC LIMIT 5"""
        ):
            print(f"      {webkit_to_iso(vtime)} dur={dur / 1e6:.1f}s | {url[:60]} | {title[:30]}")

        # 同秒多帧验证: 同一 visit_time 出现多条(主frame+子frame)
        dup_ts = cur.execute(
            """SELECT COUNT(*) FROM (
               SELECT visit_time FROM visits GROUP BY visit_time
               HAVING COUNT(*) > 1)"""
        ).fetchone()[0]
        print(f"    同秒多帧 visit: {dup_ts} 个时刻存在多条记录(需按 navigation 聚合去重)")
        con.close()
    finally:
        tmp.unlink(missing_ok=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", choices=["chrome", "edge", "both"], default="both")
    args = ap.parse_args()

    targets = list(BROWSERS.items()) if args.browser == "both" else [(args.browser, BROWSERS[args.browser])]
    found_any = False
    for name, ud in targets:
        print(f"\n=== {name.upper()} User Data: {ud} ===")
        if not ud.exists():
            print("    目录不存在(未安装?), 跳过")
            continue
        for profile_name, pdir in profile_dirs(ud):
            found_any = True
            probe_history(pdir / "History", profile_name)

    if not found_any:
        print("\n未找到任何 profile 的 History 文件")
        return 1
    print("\n[OK] spike 完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
