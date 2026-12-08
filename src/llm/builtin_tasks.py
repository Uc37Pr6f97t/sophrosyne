"""内置任务定义。新增任务 = 新增一个 TaskSpec 并注册（消费方不动，OCP）。"""
from __future__ import annotations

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
        "便于在图表里显示。只输出一个 JSON 对象：键必须与输入的 subject_name 完全一致，值为标签。"
        "不要解释，不要新增键，不要输出多余字段。"
    ),
    user_template="输入（JSON）：\n{payload_json}",
    input_model=NameClusterInput,
    output_model=NameClusterOutput,
    level="L1",  # 只用到域名与标题，不含正文
    max_tokens=600,
)


def default_registry() -> TaskRegistry:
    reg = TaskRegistry()
    reg.register(NAME_CLUSTER)
    return reg
