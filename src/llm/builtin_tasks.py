"""内置任务定义。新增任务 = 新增一个 TaskSpec 并注册（消费方不动，OCP）。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .tasks import TaskRegistry, TaskSpec


class NameItem(BaseModel):
    subject_name: str
    sample_titles: list[str] = Field(default_factory=list)
    total_ms: int = 0


class NameClusterInput(BaseModel):
    items: list[NameItem]


class NameClusterOutput(BaseModel):
    names: dict[str, str]  # subject_name -> 中文短标签


NAME_CLUSTER = TaskSpec(
    name="name_cluster",
    version=1,
    system=(
        "你是本地日报助手的标签器。把给定的网站/应用标识改写成简洁的中文短标签（不超过 12 字），"
        "便于在图表里显示。所有标签都放在 names 字段里：names 的键必须与输入的 subject_name 完全一致，"
        "值为标签。不要解释，不要新增键，不要输出多余字段。"
    ),
    user_template="输入（JSON）：\n{payload_json}",
    input_model=NameClusterInput,
    output_model=NameClusterOutput,
    level="L1",  # 只用到域名与标题，不含正文
    max_tokens=2000,  # magpie 上多为推理模型，reasoning 会占用 max_tokens
)


# ── 日报叙事（面板「日报开关」用）──
class ReportEvent(BaseModel):
    """精简事件（**只含 L1 字段**：域名/标题/描述，不含正文）。"""

    local_time: str = ""
    subject_name: str = ""
    subject_title: str = ""
    description: str = ""
    duration_min: float = 0.0


class DailyReportInput(BaseModel):
    day: str
    facts: dict[str, Any] = Field(default_factory=dict)  # 当前事实（SQL 聚合，权威）
    events: list[ReportEvent] = Field(default_factory=list)
    previous_narrative: str = ""  # 空 = 首版
    delta: dict[str, Any] = Field(default_factory=dict)  # 面板算好的增量事实（LLM 不得自行编）


class DailyReportOutput(BaseModel):
    narrative: str  # markdown


DAILY_REPORT = TaskSpec(
    name="daily_report",
    version=1,
    system=(
        "你是个人日报写手。**事实只能来自输入的 facts / events / delta**，不得推测或编造。\n"
        "输出 markdown 叙事（中文），结构固定：\n"
        "## 数据说明\n## 记录到的内容\n## 活跃时段\n## 观察\n"
        "若输入带 previous_narrative，则在上一版基础上**增量更新**：保留仍成立的内容、补充新增、"
        "修正已变化的部分，并在末尾追加 `### 本版增量（vs 上一版）`，其中总时长/事件数/新增主题"
        "**必须以 delta 为准**。若没有上一版，则生成首版。\n"
        "措辞中性：用“页面停留/记录时长”，不要用“浪费/沉迷/拖延”等评判词；不要给分数或评级。"
    ),
    user_template="输入（JSON）：\n{payload_json}",
    input_model=DailyReportInput,
    output_model=DailyReportOutput,
    level="L1",
    max_tokens=8000,  # 推理模型会占用预算；实测 4000 在事件多的日子会被 reasoning 吃满
    max_chars=20000,  # 日报输入比标签任务大得多
)


def default_registry() -> TaskRegistry:
    reg = TaskRegistry()
    reg.register(NAME_CLUSTER)
    reg.register(DAILY_REPORT)
    return reg
