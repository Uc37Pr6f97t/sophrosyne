"""隐私闸门 + 每日预算。

闸门是**外发前**的最后一道：挡位不在白名单、预算耗尽 → 拒绝，任务降级。
正文截断到 `max_chars`，避免把整页正文送出去。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from appconfig import DataPolicy


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reason: str
    text: str = ""  # 允许时为**截断后**的正文


class Budget:
    """每日 token 预算（进程内计数，跨日自动清零）。"""

    def __init__(self, daily_tokens: int, now: Callable[[], datetime] = datetime.now) -> None:
        self._limit = max(0, int(daily_tokens))
        self._now = now
        self._day = self._now().date()
        self._used = 0

    def _roll(self) -> None:
        today = self._now().date()
        if today != self._day:
            self._day, self._used = today, 0

    def used(self) -> int:
        self._roll()
        return self._used

    def exhausted(self) -> bool:
        self._roll()
        return self._limit > 0 and self._used >= self._limit

    def record(self, tokens: int) -> None:
        self._roll()
        self._used += max(0, int(tokens))


class Gate:
    def __init__(self, policy: DataPolicy, budget: Budget) -> None:
        self._policy = policy
        self._budget = budget

    @property
    def budget(self) -> Budget:
        return self._budget

    def check(self, level: str, text: str, limit: int | None = None) -> GateDecision:
        """`limit` 为任务级字符上限（`TaskSpec.max_chars`）；缺省用策略的 `max_chars`。"""
        if level not in self._policy.allow_levels:
            return GateDecision(False, f"level-not-allowed:{level}")
        if self._budget.exhausted():
            return GateDecision(False, "budget-exhausted")
        cap = self._policy.max_chars if limit is None else int(limit)
        return GateDecision(True, "ok", text[: max(0, cap)])
