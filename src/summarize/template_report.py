"""模板基线报告：Facts → 纯事实 markdown（无 LLM，服务兜底）。

agent 不在线时也能看；不解读、只陈述事实。输出确定性（同输入同输出）。
"""
from __future__ import annotations

from config import settings
from summarize.aggregate import Facts


def _min(ms: int) -> str:
    return f"{ms / 60000:.1f} 分钟"


def render_template(day: str, facts: Facts, tags: dict | None = None) -> str:
    lines = [f"# {day} 日报（基线）", ""]
    if facts.event_count == 0:
        lines.append("> 今日无数据（生产者未连接或未采集到事件）。")
        return "\n".join(lines)

    lines.append(f"- 总停留：{_min(facts.total_ms)}（attention {_min(facts.attention_ms)}）")
    lines.append(f"- 事件数：{facts.event_count}；分组口径：{facts.group_by}")
    lines.append("")
    lines.append(f"## Top {facts.group_by}")
    for g in facts.groups[: settings.template_top_n]:
        tag = f" [{tags[g['key']]}]" if tags and g["key"] in tags else ""
        lines.append(f"- {g['key']}{tag}：{_min(g['total_ms'])}（{g['count']} 次）")
    # 活跃时段
    active = [h for h, ms in enumerate(facts.by_hour_ms) if ms > 0]
    if active:
        lines.append("")
        lines.append(f"## 活跃时段\n- {active[0]}:00 ~ {active[-1]}:00（本地）")
    lines.append("")
    lines.append("> 基线报告：仅事实，无叙事。接入智能体后由 agent 生成增强日报。")
    return "\n".join(lines)
