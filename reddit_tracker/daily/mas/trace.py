"""`python -m reddit_tracker.daily trace` 的文字輸出（P3-3 第 5 段，從 orchestrator.py 逐字搬出）。

只讀 `agent_messages`／`story_versions`，不呼叫模型、不寫 DB。`orchestrator` 以同名重新匯出。
"""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AgentMessage, Story, StoryVersion


def format_trace(session: Session, edition_date: date, run_variant: str, cluster_id: int | None = None) -> str:
    """印出一期（或單一 cluster）的訊息與版本。cluster_id 在這裡換成 story_id。"""
    story_id = None
    if cluster_id is not None:
        story = session.scalar(
            select(Story).where(
                Story.edition_date == edition_date,
                Story.run_variant == run_variant,
                Story.keeper_cluster_id == cluster_id,
            )
        )
        if story is None:
            return f"找不到 {edition_date} {run_variant} cluster {cluster_id}"
        story_id = story.id
    messages = session.scalars(
        select(AgentMessage)
        .where(AgentMessage.edition_date == edition_date, AgentMessage.run_variant == run_variant)
        .order_by(AgentMessage.created_at, AgentMessage.id)
    ).all()
    if story_id is not None:
        messages = [row for row in messages if row.story_id in (story_id, None)]
    lines = []
    for row in messages:
        lines.append(
            f"{row.created_at.isoformat()} {row.sender_role} → {row.recipient_role} {row.type} "
            f"story={row.story_id} status={row.status} {json.dumps(row.payload, ensure_ascii=False)}"
        )
    if story_id is not None:
        versions = session.scalars(
            select(StoryVersion).where(StoryVersion.story_id == story_id).order_by(StoryVersion.version)
        ).all()
        for version in versions:
            lines.append(f"version v{version.version} status={version.status} headline={version.headline}")
    return "\n".join(lines)
