"""职责：枚举浏览器 profile 目录（Default / Profile N）。

接口：
    discover(browsers: list[str]) -> list[BrowserProfile]

零规范化逻辑，只做目录扫描。profile 名即库中 profile 字段值。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BROWSER_DIRS: dict[str, Path] = {
    "chrome": Path.home() / "AppData/Local/Google/Chrome/User Data",
    "edge": Path.home() / "AppData/Local/Microsoft/Edge/User Data",
}


@dataclass(frozen=True)
class BrowserProfile:
    browser: str
    profile: str
    history_path: Path


def discover(browsers: list[str]) -> list[BrowserProfile]:
    """返回 (browser, profile_name, History 路径) 三元组列表。"""
    out: list[BrowserProfile] = []
    for browser in browsers:
        ud = BROWSER_DIRS.get(browser)
        if ud is None or not ud.is_dir():
            continue
        for d in sorted(ud.iterdir()):
            if not d.is_dir():
                continue
            if d.name == "Default" or d.name.startswith("Profile"):
                hist = d / "History"
                if hist.exists():
                    out.append(BrowserProfile(browser, d.name, hist))
    return out
