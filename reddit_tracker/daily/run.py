"""準備與發行綜合日報。

準備分三段：先在一個 session 讀資料、評分、選題、組證據；接著在任何 DB
交易之外呼叫 LLM（可能要幾分鐘，不能讓每 15 分鐘的收集等鎖）；最後
在另一個 session 一次寫入整期。發行只送已準備好的版次。摘要與 HTML
各收到成功回覆就寫下訊息 ID；明確失敗只補缺的那一件。逾時不自動重送。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import shutil
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select, func

from ..collection.clustering import ClusterRunStats, cluster_recent_items
from ..collection.entities import EntityContext, MergeRules, load_lexicon
from ..config import LLM_PROVIDERS, get_settings
from ..db import session_scope
from ..llm.deadline import DeadlinePassed, llm_deadline
from ..llm.quota import SHADOW_PURPOSE, QuotaExhausted
from ..llm.records import bind_log_factory, bind_log_session, llm_log_meta
from ..models import DailyArticle, DailyEdition, DailySnapshot, LLMRecord, Story, StoryCluster, StoryVersion
from ..seeds.news_sources import SourceRegistry, load_registry
from .desk import DeskMerges, desk_merges
from .evidence import EvidenceItem, EvidencePack, build_evidence, build_evidence_from_ids, title_context
from .market import fetch_market_box
from .render import render_html, telegram_digest, write_history_index
from .scoring import ScoredCluster, Selection, apply_merges, desk_pool, score_candidates, select_articles, window_start_for
from .sections import rewrite_sections, rewrite_summary, select_briefs
from .store import (
    MAS,
    PIPELINE,
    add_page_plan,
    add_story,
    approve_story,
    clear_variant,
    freeze_candidates,
    hold_story,
    upsert_snapshot,
    write_story_version,
)
from .view import build_edition_view, view_from_edition
from .writer import DailyWriter, WrittenStory, finalize_story, review_story, template_story

logger = logging.getLogger(__name__)

FRONT_GROUP = "front"
LLM_WRITERS = ("codex", "gemini", "fake")
# 外層整版重寫最多 2 次；client 內部失敗再各重試 1 次，最壞一版吃 4 格額度（手冊 6.7）。
WRITE_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 15.0


class DailyEditionError(RuntimeError):
    pass


@dataclass
class Planned:
    key: int
    selection: Selection
    evidence: list[EvidenceItem]
    # 組證據包時的紀錄（相關性過濾剔除的來源），會寫進稿件的 review_notes
    notes: list[str] = field(default_factory=list)


@dataclass
class EditionPlan:
    """撰稿前的一期：編輯會議合併後的全部候選、合併組、選上且有證據的稿件。"""

    candidates: list[ScoredCluster]
    candidate_count: int
    merged_groups: list[list[int]]
    planned: list[Planned]
    desk: DeskMerges | None = None
    # 證據包相關性過濾用的「當天素材」（聚合時間窗內的標題）
    context: EntityContext | None = None
    # 其他版只出頭版標題短訊（不呼叫 LLM），寫進 stats["briefs"]（手冊步驟 4）
    briefs: list[dict] = field(default_factory=list)
    snapshot_candidates: list[dict] | None = None


def _today() -> date:
    return datetime.now(ZoneInfo(get_settings().newsroom_delivery_timezone)).date()


def _editorial_meeting(
    session,
    scored,
    writer: DailyWriter | None,
    disabled_sources: frozenset[str] = frozenset(),
    lead_titles: dict[int, str] | None = None,
) -> tuple[list, DeskMerges]:
    """跨語言同一事件：程式用譯名表＋共同實體合併；LLM（find_same_events）只當第二意見，
    它說合併的組也要程式確認有共同實體（手冊步驟 3 第 4 點）。LLM 失敗不擋出刊。

    `lead_titles`：給 LLM 看的標題（`lead_titles()`，證據包 S1）；沒有的才用事件代表標題。"""
    pool = desk_pool(scored)
    llm_groups: list[list[int]] = []
    if writer is not None and pool:
        titles = dict(
            session.execute(
                select(StoryCluster.id, StoryCluster.title).where(StoryCluster.id.in_([s.cluster_id for s in pool]))
            ).all()
        )
        titles.update(lead_titles or {})
        try:
            llm_groups = writer.find_same_events([(s.cluster_id, titles.get(s.cluster_id) or "") for s in pool])
        except Exception as exc:  # noqa: BLE001 — 編輯會議失敗不擋出刊，只是可能重複
            logger.warning("editorial meeting failed: %s", exc)
    desk = desk_merges(
        session,
        pool,
        llm_groups,
        lexicon=load_lexicon(),
        rules=MergeRules.from_settings(),
        disabled_sources=disabled_sources,
        context_cluster_ids=[s.cluster_id for s in scored],
    )
    for rejected in desk.rejected:
        logger.info("editorial meeting rejected merge: %s", rejected)
    return apply_merges(scored, desk.groups), desk


def _write_all(
    planned: list[Planned], sections: dict[str, str], writer: DailyWriter | None
) -> dict[int, WrittenStory]:
    groups: dict[str, list[Planned]] = {}
    for item in planned:
        group = FRONT_GROUP if item.selection.is_front else item.selection.section
        groups.setdefault(group, []).append(item)

    written: dict[int, WrittenStory] = {}
    for group, items in groups.items():
        generated: dict[int, WrittenStory] = {}
        failure = None
        if writer is not None:
            label = "頭版" if group == FRONT_GROUP else sections.get(group, group)
            for attempt in range(1, WRITE_ATTEMPTS + 1):
                try:
                    generated = writer.write(
                        label, [(p.key, p.selection.cluster.kind, p.evidence) for p in items]
                    )
                    failure = None
                    break
                except Exception as exc:  # noqa: BLE001 — JSON 壞掉、503 過載都值得重試；最後才退模板稿
                    failure = f"{writer.name} 撰稿失敗（{attempt} 次）：{type(exc).__name__}: {str(exc)[:160]}"
                    logger.warning("daily writer failed for %s: %s", group, failure)
                    if isinstance(exc, (QuotaExhausted, DeadlinePassed)):
                        break  # 額度用完、過了準備截止，重試也沒用，直接退模板稿
                    if attempt < WRITE_ATTEMPTS:
                        time.sleep(RETRY_DELAY_SECONDS)
        for p in items:
            story = generated.get(p.key)
            notes = list(p.notes) + ([failure] if failure else [])
            if story is not None:
                problems = review_story(story, p.evidence)
                if problems:
                    notes += problems
                    story = None
            elif writer is not None and not failure:
                notes.append(f"{writer.name} 回應缺少這則")
            if story is None:
                story = template_story(p.evidence, p.selection.cluster.kind)
            story = finalize_story(story, p.evidence, p.selection.cluster.kind)
            story.review_notes = notes
            written[p.key] = story
    return written


class _SilentClient:
    """沒有模型時讓 MAS 退回模板稿。不連網、不執行 codex。"""

    model = "template"

    def complete(self, **kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(content="", input_tokens=0, output_tokens=0, cached_tokens=0)


def evidence_packs_from_snapshot(session, snapshot, registry: SourceRegistry) -> list[tuple[int, list[int]]]:
    """同一份快照組出來的證據素材 id。不看素材現在屬於哪個 cluster。"""
    names = {source.id: source.name for source in registry.sources}
    candidates = snapshot.candidates if hasattr(snapshot, "candidates") else snapshot["candidates"]
    packs = []
    for raw in candidates:
        pack = build_evidence_from_ids(
            session,
            list(raw.get("evidence_item_ids") or []),
            names,
            anchor_item_id=raw.get("anchor_item_id"),
        )
        packs.append((raw["keeper_cluster_id"], [item.item_id for item in pack.items]))
    return packs


def layout_slots(entries: list[tuple[int, str, bool, int, int]]) -> dict:
    """手冊步驟 4 的版面：`entries`＝(story_id, 內版, 是否頭版, 頭版順位, 內版順位)。

    頭版 6 則是從三內版 12 篇裡標記的：頭版刊全文（第 1 則主稿、第 2–5 則次稿、第 6 則短訊位置，
    只差版型大小），所屬內版只放連結，同一篇全文只印一次。P 組與 M 組（`slots_from_pitches`）規則相同。
    """
    front = [e for e in sorted((e for e in entries if e[2]), key=lambda e: e[3])]
    ids = [e[0] for e in front]
    linked = set(ids)
    sections: dict[str, list] = {}
    for story_id, section, _, _, section_position in sorted(entries, key=lambda e: (e[1], e[4], e[0])):
        display = "link" if story_id in linked else "full"
        sections.setdefault(section, []).append({"story_id": story_id, "display": display})
    return {
        "front": {"lead": ids[0] if ids else None, "second": ids[1:5], "briefs": ids[5:]},
        "sections": sections,
    }


def _pipeline_slots(planned: list[Planned], story_ids: dict[int, int]) -> dict:
    return layout_slots([
        (
            story_ids[p.key], p.selection.section, p.selection.is_front, p.selection.position,
            p.selection.section_position or p.selection.position,
        )
        for p in planned
    ])


def _persist_pipeline(session, *, edition_date: date, plan: EditionPlan, planned, written, registry, now) -> None:
    """P 組把選題寫成 stories／story_versions／page_plans，並凍結全部候選。"""
    clear_variant(session, edition_date, PIPELINE)
    upsert_snapshot(
        session, edition_date, plan.snapshot_candidates if plan.snapshot_candidates is not None else freeze_candidates(session, plan.candidates, registry.disabled_source_ids()), now,
    )
    story_ids: dict[int, int] = {}
    for p in planned:
        story = add_story(
            session,
            edition_date=edition_date,
            run_variant=PIPELINE,
            spec={
                "keeper_cluster_id": p.selection.cluster.cluster_id,
                "merged_cluster_ids": list(p.selection.cluster.merged_ids),
                "section": p.selection.section,
                "kind": p.selection.cluster.kind,
                "score": p.selection.cluster.score,
            },
        )
        story_ids[p.key] = story.id
        text = written[p.key]
        write_story_version(
            session,
            story_id=story.id,
            run_variant=PIPELINE,
            expected_latest=0,
            headline=text.headline,
            deck=text.deck,
            body=text.body,
            why_it_matters=text.why_it_matters,
            source_ids=[item.item_id for item in p.evidence if item.item_id is not None],
            status="checked",
            now=now,
            sender="agent",
        )
    add_page_plan(
        session,
        edition_date=edition_date,
        run_variant=PIPELINE,
        slots=_pipeline_slots(planned, story_ids),
        now=now,
    )


def _mode(explicit: str | None) -> str:
    mode = explicit or getattr(get_settings(), "daily_mode", "pipeline")
    if mode not in (PIPELINE, MAS):
        raise ValueError(f"DAILY_MODE 只允許 pipeline／mas：{mode!r}")
    return mode


def story_evidence(
    session, cluster: ScoredCluster, registry: SourceRegistry, context: EntityContext | None = None
) -> EvidencePack:
    """一個（可能已合併的）事件的證據包；選題與回歸集都從這裡取，確保同一套規則。"""
    return build_evidence(
        session,
        cluster.all_ids,
        {s.id: s.name for s in registry.sources},
        registry.disabled_source_ids(),
        lexicon=load_lexicon(),
        context=context,
    )


def lead_titles(
    session, pool: list[ScoredCluster], registry: SourceRegistry, context: EntityContext | None = None
) -> dict[int, str]:
    """編輯會議給 LLM 看的標題＝證據包 S1，也就是記者實際會寫的那篇。

    事件代表標題可能過時：2026-11-01 事件 13410 的代表稿是 10/29 高雄市長辯論，後來併進的 23 篇都是
    台北市長辯論，S1 也是台北；LLM 只看到「高雄」就沒把它和台北辯論 18416 併成一則，同一場辯論見報兩次。
    """
    titles = {}
    for cluster in pool:
        items = story_evidence(session, cluster, registry, context).items
        if items and items[0].title:
            titles[cluster.cluster_id] = items[0].title
    return titles


def plan_edition(
    session, *, edition_date: date, now: datetime, writer: DailyWriter | None, registry: SourceRegistry
) -> EditionPlan:
    """評分 → 編輯會議（跨語言合併）→ 選題 → 證據包；不撰稿、不寫 DB。"""
    scored = score_candidates(
        session,
        edition_date=edition_date,
        now=now,
        general_sources=registry.general_source_ids(),
        disabled_sources=registry.disabled_source_ids(),
    )
    candidate_count = len(scored)
    scored = rewrite_sections(session, scored, registry=registry)  # 併版：兩岸、財經、教育社會改寫到三個內版
    context = title_context(session, now, load_lexicon(), registry.disabled_source_ids())
    leads = lead_titles(session, desk_pool(scored), registry, context) if writer is not None else {}
    scored, desk = _editorial_meeting(session, scored, writer, registry.disabled_source_ids(), leads)
    planned = []
    selections = select_articles(scored)
    for key, selection in enumerate(selections, start=1):
        pack = story_evidence(session, selection.cluster, registry, context)
        if pack.items:
            planned.append(Planned(key, selection, pack.items, pack.notes))
    briefs = select_briefs(scored, selections, lambda c: story_evidence(session, c, registry, context).items)
    return EditionPlan(scored, candidate_count, desk.groups, planned, desk, context, briefs)


def plan_from_snapshot(session, snapshot, registry) -> EditionPlan:
    raw = snapshot.candidates if hasattr(snapshot, "candidates") else snapshot["candidates"]
    candidates = [ScoredCluster(r["keeper_cluster_id"], r["section"], r["kind"], r["score"],
                                dict(r.get("signals") or {}), list(r.get("merged_cluster_ids") or [])) for r in raw]
    by_id = {r["keeper_cluster_id"]: r for r in raw}
    names = {s.id: s.name for s in registry.sources}
    def pack(c):
        r = by_id[c.cluster_id]
        return build_evidence_from_ids(session, r["evidence_item_ids"], names, anchor_item_id=r.get("anchor_item_id"))
    selections = select_articles(candidates)
    planned = []
    for key, selection in enumerate(selections, 1):
        evidence = pack(selection.cluster)
        if evidence.items:
            planned.append(Planned(key, selection, evidence.items, evidence.notes))
    briefs = select_briefs(candidates, selections, lambda c: pack(c).items)
    # 快照裡已經是編輯會議合併後的候選；合併組從 merged_cluster_ids 還原（desk 細節不在快照裡）
    merged_groups = [[c.cluster_id, *c.merged_ids] for c in candidates if c.merged_ids]
    return EditionPlan(candidates, len(candidates), merged_groups, planned, briefs=briefs, snapshot_candidates=raw)


def _write_edition_html(site_dir: str, edition_date: date, view) -> Path:
    path = Path(site_dir) / f"{edition_date.isoformat()}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(view), encoding="utf-8")
    return path


def _draft_edition(
    session,
    *,
    edition_date: date,
    now: datetime,
    planned,
    written,
    writer,
    candidate_count: int,
    merged_groups,
    desk,
    sections: dict,
    market,
    llm_requests: int,
    run_variant: str,
    plan: EditionPlan | None = None,
) -> DailyEdition:
    edition = session.scalar(select(DailyEdition).where(DailyEdition.edition_date == edition_date))
    if edition is None:
        edition = DailyEdition(edition_date=edition_date, created_at=now)
        session.add(edition)
    elif edition.status in ("publishing", "published", "delivery_failed"):
        raise DailyEditionError(f"版次已是 {edition.status}，拒絕覆寫")
    edition.status = "drafting"
    edition.window_start = window_start_for(edition_date)
    edition.prepared_at = now
    edition.updated_at = now
    edition.articles.clear()
    session.flush()
    for p in planned:
        story = written[p.key]
        edition.articles.append(
            DailyArticle(
                cluster_id=p.selection.cluster.cluster_id,
                section=p.selection.section,
                position=p.selection.position,
                is_front=p.selection.is_front,
                kind=p.selection.cluster.kind,
                score=p.selection.cluster.score,
                signals=p.selection.cluster.signals,
                headline=story.headline,
                deck=story.deck,
                body=story.body,
                why_it_matters=story.why_it_matters,
                sources=[e.as_source() for e in p.evidence],
                writer=story.writer,
                review_notes=story.review_notes,
            )
        )
    ai_count = sum(1 for s in written.values() if s.writer != "template")
    if run_variant == MAS:
        edition.writer = "mas"
    elif not written:
        edition.writer = "template"
    else:
        edition.writer = (writer.name if writer else "template") if ai_count == len(written) else (
            "template" if not ai_count else "mixed"
        )
    edition.stats = {
        "run_variant": run_variant,
        "candidate_clusters": candidate_count,
        "merged_groups": merged_groups,
        "entity_merge_groups": desk.entity_groups if desk else [],
        "llm_merge_groups": desk.llm_groups if desk else [],
        "rejected_merges": desk.rejected if desk else [],
        "articles": len(written) or len(edition.articles),
        "ai_articles": ai_count,
        "template_articles": (len(written) - ai_count) if written else 0,
        "llm_requests": llm_requests,
        "sections": {k: sum(1 for p in planned if p.selection.section == k) for k in sections},
        "front_articles": sum(1 for p in planned if p.selection.is_front),
        "briefs": plan.briefs if plan else [],
        "section_rewrites": rewrite_summary(plan.candidates) if plan else {},
        "market": market,
    }
    edition.status = "drafted"
    edition.updated_at = now
    session.flush()
    return edition


def _finish_mas(
    session,
    *,
    edition_date,
    plan,
    registry,
    writer,
    now,
    settings,
    sections,
    market,
    llm_requests,
    candidate_count,
    merged_groups,
    desk,
) -> int:
    from .mas.orchestrator import run_mas

    clear_variant(session, edition_date, MAS)
    snapshot = upsert_snapshot(
        session, edition_date, plan.snapshot_candidates if plan.snapshot_candidates is not None else freeze_candidates(session, plan.candidates, registry.disabled_source_ids()), now,
    )
    client = getattr(writer, "client", None) or _SilentClient()
    from .mas.protocol import wall_clock

    with wall_clock(_live_clock.get()):
        result = run_mas(
            session, edition_date=edition_date, snapshot=snapshot, registry=registry, client=client, now=now,
        )
    view = build_edition_view(session, edition_date, MAS, sections, market=market, for_publish=False)
    if not view.articles:
        raise DailyEditionError("沒有可刊登的事件；請確認收集與聚合是否正常")
    edition = _draft_edition(
        session, edition_date=edition_date, now=now, planned=[], written={}, writer=writer,
        candidate_count=candidate_count, merged_groups=merged_groups, desk=desk, sections=sections,
        market=market, llm_requests=llm_requests, run_variant=MAS, plan=plan,
    )
    seen = set()
    for article in view.articles:
        if article.story_id in seen:
            continue
        seen.add(article.story_id)
        story = session.get(Story, article.story_id) if article.story_id else None
        if story is None:
            continue
        from .store import latest_version
        from .view import _sources_for
        version = latest_version(session, story.id)
        edition.articles.append(
            DailyArticle(
                cluster_id=story.keeper_cluster_id,
                section=story.section,
                position=article.position,
                is_front=article.is_front,
                kind=story.kind,
                score=story.score,
                signals={"merged_cluster_ids": list(story.merged_cluster_ids or [])},
                headline=version.headline,
                deck=version.deck,
                body=version.body,
                why_it_matters=version.why_it_matters,
                sources=_sources_for(session, story, version),
                writer="mas",
                review_notes=[],
            )
        )
    edition.stats = {
        **(edition.stats or {}),
        "articles": len(edition.articles),
        "front_articles": sum(1 for a in edition.articles if a.is_front),
        "sections": {k: sum(1 for a in edition.articles if a.section == k) for k in sections},
        "degraded": list(result.degraded),
        "injection_log": list(result.injection_log),
        **({"noise_hold": {str(k): v for k, v in result.noise_log.items()}} if result.noise_log else {}),
        **({"discussion_log": list(result.discussion_log)} if result.discussion_log else {}),
        "llm_requests": session.scalar(select(func.count()).select_from(LLMRecord).where(
            LLMRecord.edition_date == edition_date, LLMRecord.run_variant == MAS,
            LLMRecord.provider.in_(("codex", "gemini")))),
        "role_calls": dict(session.execute(select(LLMRecord.role, func.count()).where(
            LLMRecord.edition_date == edition_date, LLMRecord.run_variant == MAS,
            LLMRecord.provider.in_(("codex", "gemini"))).group_by(LLMRecord.role)).all()),
        "run_variant": MAS,
    }
    session.flush()
    view.stats = edition.stats
    path = _write_edition_html(settings.daily_site_dir, edition_date, view)
    edition.html_path = str(path)
    write_history_index(settings.daily_site_dir)
    logger.info("mas edition %s drafted: articles=%d degraded=%s", edition_date, len(edition.articles), result.degraded)
    return edition.id


def _publication_view(session, edition: DailyEdition, sections: dict, mode: str, *, for_publish: bool = True):
    variant = MAS if mode == MAS else PIPELINE
    try:
        return build_edition_view(
            session,
            edition.edition_date,
            variant,
            sections,
            market=(edition.stats or {}).get("market"),
            stats=edition.stats,
            published_at=edition.published_at,
            for_publish=for_publish and mode == MAS,
        )
    except LookupError:
        return view_from_edition(edition, sections)


PUBLISHED_STATES = ("publishing", "published", "delivery_failed")


def refresh_edition_html(session, edition_date: date) -> Path | None:
    """核准／HOLD 改變後重畫這期的網頁版（`site/daily/YYYY-MM-DD.html`），不送 Telegram。

    發行時沒核准的稿印成「未核准，本期不發行全文。」；2026-11-01 下午補核准後網頁沒重畫，
    還是寫未核准。已發行（或發行中、投遞失敗）的期數照發行規則重畫：核准的出全文。還沒發行的
    草稿照 06:00 準備時的預覽重畫（全文、不標核准狀態），發行時才套核准關卡。沒有這期就回 None。
    """
    edition = session.scalar(select(DailyEdition).where(DailyEdition.edition_date == edition_date))
    if edition is None:
        return None
    settings = get_settings()
    registry = load_registry(settings.news_sources_path)
    mode = (edition.stats or {}).get("run_variant") or _mode(None)
    view = _publication_view(session, edition, registry.sections, mode, for_publish=edition.status in PUBLISHED_STATES)
    if edition.html_path:
        path = Path(edition.html_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_html(view), encoding="utf-8")
    else:
        path = _write_edition_html(settings.daily_site_dir, edition_date, view)
        edition.html_path = str(path)
        session.flush()
    write_history_index(path.parent)
    logger.info("daily edition %s html refreshed after review decision: %s", edition_date, path)
    return path


def refresh_after_review(edition_date: date, *, scope=None) -> Path | None:
    """核准／HOLD 已 commit 之後才重畫，重畫失敗只記 log，不會把核准一起 rollback。"""
    try:
        with (scope or session_scope)() as session:
            return refresh_edition_html(session, edition_date)
    except Exception:  # noqa: BLE001 — 網頁沒重畫可以手動重跑，核准不能丟
        logger.exception("daily edition %s html refresh failed", edition_date)
        return None


# 呼叫端沒給 now＝正式出刊（排程、手動 prepare）：M 組訊息與版本的時間用真實時間。
# 有給 now 的是重編、回歸集、測試，維持每則 +1 秒，結果才可重現。
def _resolve_writer_mode(settings, writer_mode: str, edition_date: date) -> str:
    """決定這期實際用哪個 provider：gemini 不可用就整期用模板（不退回 codex），codex 找不到執行檔也用模板。"""
    if writer_mode not in LLM_PROVIDERS:
        raise ValueError(f"撰稿 provider 只允許 {'/'.join(LLM_PROVIDERS)}：{writer_mode!r}")
    if writer_mode == "gemini" and not settings.gemini_api_key:
        writer_mode = "template"
    if writer_mode == "gemini":
        reason = _gemini_unavailable(settings)
        if reason is not None:
            # 帳單／額度出問題時整期直接用模板，不浪費 30 次失敗呼叫（2026-11-28 試跑整期 30 次 402）。
            # 不退回 codex：志晨 11-28 決定拿掉 codex 備援（要升級 codex CLI）。
            logger.error("gemini unavailable (%s); edition %s falls back to template", reason, edition_date)
            writer_mode = "template"
    if writer_mode == "codex" and shutil.which(settings.codex_bin) is None:
        logger.warning("codex binary not found at %s; falling back to template", settings.codex_bin)
        writer_mode = "template"
    return writer_mode


def _gemini_unavailable(settings) -> str | None:
    """Gemini 探測：None＝可用；否則回原因（log 用，不含 key）。"""
    from ..llm.gemini import GeminiClient

    try:
        client = GeminiClient(purpose="probe", model=settings.gemini_daily_model)
    except Exception as exc:  # noqa: BLE001 — 建不起來就當不可用
        return f"client error: {exc}"
    try:
        return client.probe()
    finally:
        client.close()


_live_clock: ContextVar[bool] = ContextVar("daily_live_clock", default=False)


def prepare_daily(edition_date: date, *, now: datetime | None = None, **kwargs) -> int:
    """冪等準備一期日報，回傳 edition id；不發送。參數見 `_prepare_daily`。"""
    token = _live_clock.set(now is None or _live_clock.get())
    try:
        return _prepare_daily(edition_date, now=now, **kwargs)
    finally:
        _live_clock.reset(token)


def _prepare_daily(
    edition_date: date,
    *,
    writer_mode: str | None = None,
    refresh: bool = False,
    now: datetime | None = None,
    writer: DailyWriter | None = None,
    mode: str | None = None,
    shadow: bool = False,
    snapshot=None,
) -> int:
    """冪等準備一期日報，回傳 edition id；不發送。

    `writer`：直接指定撰稿者（回歸集用 replay client），此時不看 `writer_mode`、不找 codex binary。
    """
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    mode = PIPELINE if shadow else _mode(mode)
    if writer is None:
        writer_mode = _resolve_writer_mode(settings, writer_mode or settings.daily_writer, edition_date)
    registry = load_registry(settings.news_sources_path)
    sections = registry.sections

    with session_scope() as session:
        existing = session.scalar(select(DailyEdition).where(DailyEdition.edition_date == edition_date))
        if existing is not None and not shadow:
            if existing.status in ("publishing", "published", "delivery_failed"):
                return existing.id
            if existing.status == "drafted" and not refresh:
                return existing.id
        if writer is None and writer_mode in LLM_WRITERS:
            # 影子版的額度另外記在 SHADOW_PURPOSE，受 DAILY_SHADOW_LLM_LIMIT 限制（保護 M 組的額度）
            writer = DailyWriter(writer_mode, purpose=SHADOW_PURPOSE) if shadow else DailyWriter(writer_mode)
        with bind_log_session(session), llm_log_meta(role="desk", run_variant=mode, edition_date=edition_date):
            if snapshot is None:
                plan = plan_edition(session, edition_date=edition_date, now=now, writer=writer, registry=registry)
            else:
                plan = plan_from_snapshot(session, snapshot, registry)
        candidate_count, merged_groups, planned = plan.candidate_count, plan.merged_groups, plan.planned
        desk = plan.desk
    if not planned:
        raise DailyEditionError("沒有可刊登的事件；請確認收集與聚合是否正常")

    if mode == PIPELINE:
        # llm_records.purpose 要跟額度用途一致：影子版是 SHADOW_PURPOSE（2026-11-01 前誤記成 daily，額度本身沒算錯）
        purpose = SHADOW_PURPOSE if shadow else "daily"
        with bind_log_factory(session_scope), llm_log_meta(role="writer", run_variant=PIPELINE, edition_date=edition_date, purpose=purpose):
            written = _write_all(planned, sections, writer)
    else:
        written = {}
    llm_requests = writer.requests if writer else 0
    market = fetch_market_box()

    with session_scope() as session:
        if mode == MAS:
            return _finish_mas(
                session, edition_date=edition_date, plan=plan, registry=registry, writer=writer,
                now=now, settings=settings, sections=sections, market=market, llm_requests=llm_requests,
                candidate_count=candidate_count, merged_groups=merged_groups, desk=desk,
            )
        _persist_pipeline(
            session, edition_date=edition_date, plan=plan, planned=planned, written=written, registry=registry, now=now,
        )
        if shadow:
            view = build_edition_view(
                session, edition_date, PIPELINE, sections, market=market,
                stats={"market": market, "briefs": plan.briefs},
            )
            path = Path(settings.daily_site_dir) / "shadow" / f"{edition_date.isoformat()}.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render_html(view), encoding="utf-8")
            logger.info("pipeline shadow %s written to %s", edition_date, path)
            return 0
        edition = _draft_edition(
            session, edition_date=edition_date, now=now, planned=planned, written=written, writer=writer,
            candidate_count=candidate_count, merged_groups=merged_groups, desk=desk, sections=sections,
            market=market, llm_requests=llm_requests, run_variant=PIPELINE, plan=plan,
        )
        view = view_from_edition(edition, sections)
        path = _write_edition_html(settings.daily_site_dir, edition_date, view)
        edition.html_path = str(path)
        write_history_index(settings.daily_site_dir)
        logger.info(
            "daily edition %s drafted: articles=%d ai=%d template=%d",
            edition_date, len(written), edition.stats["ai_articles"], edition.stats["template_articles"],
        )
        return edition.id


def _variant_has_stories(session, edition_date: date, variant: str) -> bool:
    return session.scalar(
        select(func.count()).select_from(StoryVersion).join(Story, StoryVersion.story_id == Story.id)
        .where(Story.edition_date == edition_date, Story.run_variant == variant)
    ) > 0


def export_annotation(edition_date: date, out_root: str | Path) -> Path | None:
    """當期盲計稿與抽查稿寫到 `out_root/YYYY-MM-DD/`（手冊步驟 11 第 4 點、8.3 第 7 點、9.2）。

    P、M 都有稿才匯出。`blind.sample_day` 從兩組都有寫的事件抽 8 篇（4 P／4 M），給標註員的是
    blind.txt、spot-check.txt、mapping.sha256；對照表本體放在當天資料夾之外的
    `out_root/_private/YYYY-MM-DD/mapping.json`（`blind.private_mapping_path`；內容就是 `mapping_bytes`，
    雜湊可用 `shasum -a 256` 重算），所以 `out_root/YYYY-MM-DD/` 整個交給 B 也不會帶到對照表。
    共同事件 0 個時不寫 blind.txt 與對照表，改寫 README.txt 說明原因；抽查表照常。
    """
    from .blind import (
        BLIND_PER_DAY,
        export_blind_count,
        legacy_mapping_path,
        mapping_bytes,
        private_mapping_path,
        spot_check_sheet,
    )

    with session_scope() as session:
        if not (_variant_has_stories(session, edition_date, PIPELINE) and _variant_has_stories(session, edition_date, MAS)):
            logger.info("annotation export %s skipped: P or M has no stories", edition_date)
            return None
        text, mapping, digest = export_blind_count(session, [edition_date])
        spot = spot_check_sheet(session, edition_date)
    out = Path(out_root) / edition_date.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    (out / "spot-check.txt").write_text(spot, encoding="utf-8")
    private = private_mapping_path(out_root, edition_date)
    for stale in (out / "README.txt", out / "blind.txt", out / "mapping.sha256", private):  # 同一天重匯出
        stale.unlink(missing_ok=True)
    if legacy_mapping_path(out_root, edition_date).exists():
        logger.warning(
            "annotation export %s: old mapping %s is inside the folder for annotator B; move it out",
            edition_date, legacy_mapping_path(out_root, edition_date),
        )
    if not mapping:
        (out / "README.txt").write_text(
            f"{edition_date.isoformat()} 沒有盲計稿：P、M 兩組都有寫正文的事件是 0 個，所以今天不用盲計。"
            "抽查表照常。\n",
            encoding="utf-8",
        )
        logger.warning("annotation export %s: no common events, blind.txt not written", edition_date)
        return out
    private.parent.mkdir(parents=True, exist_ok=True)
    (out / "blind.txt").write_text(text, encoding="utf-8")
    (out / "mapping.sha256").write_text(digest + "\n", encoding="utf-8")
    private.write_bytes(mapping_bytes(mapping))
    pipeline = sum(1 for meta in mapping.values() if meta["variant"] == PIPELINE)
    logger.info(
        "annotation export %s: items=%d (P=%d M=%d hold=%d) sha256=%s dir=%s mapping=%s", edition_date,
        len(mapping), pipeline, len(mapping) - pipeline, sum(1 for meta in mapping.values() if meta["hold"]), digest,
        out, private,
    )
    if len(mapping) < BLIND_PER_DAY:
        logger.warning("annotation export %s: only %d blind items (fewer than 8 common events)", edition_date, len(mapping))
    return out


def export_annotation_report(edition_date: date, out_root: str | Path) -> str:
    """手動補匯出（CLI `blind-export`、`scripts/export_blind_count.py`）共用的一行輸出。

    `日期 雜湊|no blind items|skipped 當天資料夾 [對照表路徑]`；只有寫了對照表才印最後一欄。
    """
    from .blind import private_mapping_path

    out = export_annotation(edition_date, out_root)
    if out is None:
        return f"{edition_date.isoformat()} skipped: P 或 M 沒有稿"
    digest = out / "mapping.sha256"
    if not digest.exists():
        return f"{edition_date.isoformat()} no blind items {out}"
    return f"{edition_date.isoformat()} {digest.read_text().strip()} {out} {private_mapping_path(out_root, edition_date)}"


def prepare_with_shadow(edition_date: date, *, now: datetime | None = None) -> int:
    token = _live_clock.set(now is None or _live_clock.get())
    try:
        return _prepare_with_shadow(edition_date, now=now)
    finally:
        _live_clock.reset(token)


def _prepare_with_shadow(edition_date: date, *, now: datetime | None = None) -> int:
    """`DAILY_MODE=mas` 且 `DAILY_SHADOW_ENABLED=true` 的 06:00：P 影子先跑、M 後跑（手冊 2.3、8.3）。

    - 同一份快照：P 影子建快照（跨語言合併只跑一次），M 用 `plan_from_snapshot` 從同一份開始。
    - 額度：P 影子的每次嘗試記在 `SHADOW_PURPOSE`，上限 `DAILY_SHADOW_LLM_LIMIT`；M 至少保有其餘額度。
    - 影子失敗只記 log，M 照常（此時 M 自己建快照）；匯出失敗也只記 log。
    - 當天 daily_editions 已有這期（重跑、手動 prepare 過）就不跑影子，避免覆寫 M 用過的快照。
    - 影子最多呼叫模型 `DAILY_SHADOW_MAX_MINUTES` 分鐘（`llm_deadline`，平常 2 分鐘），卡住也留時間給 M。
    """
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    shadow_until = datetime.now(timezone.utc) + timedelta(minutes=getattr(settings, "daily_shadow_max_minutes", 30))
    snapshot = None
    with session_scope() as session:
        existing = session.scalar(select(DailyEdition.status).where(DailyEdition.edition_date == edition_date))
    if existing is not None:
        logger.info("pipeline shadow %s skipped: edition already %s", edition_date, existing)
    else:
        try:
            with llm_deadline(shadow_until):
                prepare_daily(edition_date, now=now, shadow=True)
            with session_scope() as session:
                row = session.scalar(select(DailySnapshot).where(DailySnapshot.edition_date == edition_date))
                snapshot = {"candidates": list(row.candidates)} if row is not None else None
        except Exception:  # noqa: BLE001 — 影子失敗不能影響 M
            logger.exception("pipeline shadow %s failed; MAS continues with its own snapshot", edition_date)
            snapshot = None
    edition_id = prepare_daily(edition_date, now=now, mode=MAS, snapshot=snapshot)
    if snapshot is not None:
        try:
            export_annotation(edition_date, getattr(settings, "daily_annotation_dir", "annotation"))
        except Exception:  # noqa: BLE001 — 匯出失敗不影響出刊
            logger.exception("annotation export %s failed", edition_date)
    return edition_id


class UncertainDelivery(Exception):
    """送出後沒有明確成敗（逾時）。呼叫端標成需要人工核對，不自動重送。"""

    def __init__(self, part: str):
        self.part = part
        super().__init__(f"Telegram {part} 逾時，無法確定是否送達，需要人工核對")


# 測試可換成假的 Bot。正式路徑用 python-telegram-bot。
def _open_bot(token: str):
    from telegram import Bot

    return Bot(token=token)


def _delivery_uncertain(exc: BaseException) -> bool:
    """逾時代表請求可能已經送到，不能當成明確失敗再重送。BadRequest 這類有回應的不算。"""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    try:
        from telegram.error import TimedOut
    except ImportError:
        return False
    return isinstance(exc, TimedOut)


# publish_daily 在送出前設好。_send 每收到一個成功回覆就呼叫 saver，讓中途失敗也留得下訊息 ID。
_delivery_saver: ContextVar = ContextVar("telegram_delivery_saver", default=None)
_delivery_skip: ContextVar = ContextVar("telegram_delivery_skip", default=frozenset())


def _delivery_record(edition) -> dict:
    """已確認送達的兩段。舊資料只有 telegram_message_ids 兩個整數時也讀得出來。"""
    delivery = dict((edition.stats or {}).get("delivery") or {})
    ids = list(edition.telegram_message_ids or [])
    if delivery.get("digest_id") is None and ids:
        delivery["digest_id"] = ids[0]
    if delivery.get("html_id") is None and len(ids) >= 2:
        delivery["html_id"] = ids[1]
    return delivery


def _write_delivery(edition, delivery: dict, *, status: str | None = None, published: bool = False) -> None:
    """寫進既有 JSON（stats.delivery 與 telegram_message_ids），不加欄位。"""
    payload = {
        "digest_id": delivery.get("digest_id"),
        "html_id": delivery.get("html_id"),
        "needs_review": False if published else bool(delivery.get("needs_review")),
        "uncertain_part": None if published else delivery.get("uncertain_part"),
    }
    stats = dict(edition.stats or {})
    stats["delivery"] = payload
    edition.stats = stats
    ids = [item for item in (payload["digest_id"], payload["html_id"]) if item is not None]
    edition.telegram_message_ids = ids or None
    if published:
        edition.status = "published"
        edition.published_at = datetime.now(timezone.utc)
    elif status is not None:
        edition.status = status


def _save_delivery_part(edition_id: int, part: str, message_id: int) -> None:
    """一收到成功回覆就 commit，後面那一件失敗也不會把這個 ID 一起丟掉。"""
    with session_scope() as session:
        edition = session.get(DailyEdition, edition_id)
        delivery = _delivery_record(edition)
        delivery[f"{part}_id"] = message_id
        delivery["needs_review"] = False
        delivery["uncertain_part"] = None
        _write_delivery(edition, delivery)


def _mark_delivery_failure(edition_id: int, *, needs_review: bool, uncertain_part: str | None) -> None:
    with session_scope() as session:
        edition = session.get(DailyEdition, edition_id)
        delivery = _delivery_record(edition)
        delivery["needs_review"] = needs_review
        delivery["uncertain_part"] = uncertain_part
        _write_delivery(edition, delivery, status="delivery_failed")


async def _send(token: str, chat_id: int, text: str, html_path: Path, filename: str) -> list[int]:
    """送摘要、再送 HTML。skip 裡已成功的那一件不重送。回傳這次新送到的訊息 ID。"""
    saver = _delivery_saver.get()
    skip = _delivery_skip.get()
    sent: list[int] = []
    async with _open_bot(token) as bot:
        if "digest" not in skip:
            try:
                first = await bot.send_message(chat_id=chat_id, text=text, disable_web_page_preview=True)
            except Exception as exc:
                if _delivery_uncertain(exc):
                    raise UncertainDelivery("digest") from exc
                raise
            sent.append(first.message_id)
            if saver is not None:
                saver("digest", first.message_id)
        if "html" not in skip:
            try:
                with html_path.open("rb") as fh:
                    second = await bot.send_document(chat_id=chat_id, document=fh, filename=filename)
            except Exception as exc:
                if _delivery_uncertain(exc):
                    raise UncertainDelivery("html") from exc
                raise
            sent.append(second.message_id)
            if saver is not None:
                saver("html", second.message_id)
    return sent


def publish_daily(edition_date: date, *, now: datetime | None = None) -> int:
    settings = get_settings()
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise DailyEditionError("TELEGRAM_BOT_TOKEN／TELEGRAM_CHAT_ID 未設定")
    mode = _mode(None)
    if mode == MAS:
        with session_scope() as session:
            edition = session.scalar(select(DailyEdition).where(DailyEdition.edition_date == edition_date))
            if edition is None:
                raise DailyEditionError("DAILY_MODE=mas 時沒有準備好的期數，發行不會重跑 prepare")
            edition_id = edition.id
    else:
        edition_id = prepare_daily(edition_date, now=now)
    registry = load_registry(settings.news_sources_path)
    with session_scope() as session:
        edition = session.get(DailyEdition, edition_id)
        if edition.status == "published":
            logger.info("daily edition %s already published; skip", edition_date)
            return edition_id
        delivery = _delivery_record(edition)
        if delivery.get("needs_review"):
            raise DailyEditionError("Telegram 送達無法確定，需要人工核對，不自動重送")
        # 摘要已入庫、HTML 是明確失敗：只補 HTML。什麼都還沒確認送達的失敗維持不重送。
        resume_html = (
            edition.status == "delivery_failed"
            and delivery.get("digest_id") is not None
            and delivery.get("html_id") is None
        )
        if edition.status != "drafted" and not resume_html:
            raise DailyEditionError(f"版次狀態 {edition.status}，不可發行（避免重複投遞）")
        edition.status = "publishing"
        view = _publication_view(session, edition, registry.sections, mode)
        text = telegram_digest(view)
        html_path = Path(edition.html_path) if edition.html_path else _write_edition_html(
            settings.daily_site_dir, edition_date, view,
        )
        html_path.write_text(render_html(view), encoding="utf-8")
        edition.html_path = str(html_path)
    saver_token = _delivery_saver.set(lambda part, message_id: _save_delivery_part(edition_id, part, message_id))
    skip_token = _delivery_skip.set(frozenset({"digest"}) if resume_html else frozenset())
    try:
        message_ids = asyncio.run(
            _send(settings.telegram_bot_token, int(settings.telegram_chat_id), text, html_path,
                  f"AI綜合日報-{edition_date.isoformat()}.html")
        )
    except UncertainDelivery as exc:
        _mark_delivery_failure(edition_id, needs_review=True, uncertain_part=exc.part)
        logger.exception("daily edition %s delivery uncertain (%s); needs human review", edition_date, exc.part)
        raise
    except Exception:
        _mark_delivery_failure(edition_id, needs_review=False, uncertain_part=None)
        logger.exception("daily edition %s delivery failed; marked delivery_failed", edition_date)
        raise
    finally:
        _delivery_saver.reset(saver_token)
        _delivery_skip.reset(skip_token)
    with session_scope() as session:
        edition = session.get(DailyEdition, edition_id)
        delivery = _delivery_record(edition)
        if delivery.get("digest_id") is not None or delivery.get("html_id") is not None:
            _write_delivery(edition, delivery, published=True)
            message_ids = list(edition.telegram_message_ids or message_ids)
        else:
            # 測試把整個 _send 換掉時不會逐件入庫，沿用回傳的 ID 清單。
            edition.status = "published"
            edition.telegram_message_ids = list(message_ids)
            edition.published_at = datetime.now(timezone.utc)
    logger.info("daily edition %s published: telegram=%s", edition_date, message_ids)
    return edition_id


def parse_now(text: str) -> datetime:
    """`--now` 的值：ISO 時間；沒帶時區就當成出刊時區（台北）。回傳 UTC aware。"""
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(get_settings().newsroom_delivery_timezone))
    return value.astimezone(timezone.utc)


def recluster(now: datetime) -> ClusterRunStats:
    """用同一個 `now` 增量聚合（重編舊期時，聚合時間窗要跟選題對齊）。"""
    registry = load_registry(get_settings().news_sources_path)
    with session_scope() as session:
        return cluster_recent_items(
            session,
            now=now,
            general_sources=registry.general_source_ids(),
            disabled_sources=registry.disabled_source_ids(),
        )


def _print_edition(edition_id: int) -> None:
    with session_scope() as session:
        edition = session.get(DailyEdition, edition_id)
        if edition is None:
            print(f"edition={edition_id}（影子版不寫 daily_editions）")
            return
        print(f"edition={edition.id} date={edition.edition_date} status={edition.status} "
              f"writer={edition.writer} html={edition.html_path}")
        print(edition.stats)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m reddit_tracker.daily")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="準備一期（不發送）")
    prepare.add_argument("--date", type=date.fromisoformat, default=None)
    prepare.add_argument("--writer", choices=LLM_PROVIDERS)
    prepare.add_argument("--refresh", action="store_true", help="重寫尚未發行的 draft")
    prepare.add_argument("--shadow", action="store_true", help="P 組影子版：寫 site/daily/shadow，不寫 daily_editions")
    prepare.add_argument("--mode", choices=(PIPELINE, MAS))
    prepare.add_argument(
        "--now", type=parse_now, default=None,
        help="把「現在」固定在這個時間（ISO；不帶時區＝台北），聚合、評分、選題、證據包都用它；重編舊期用",
    )
    prepare.add_argument("--recluster", action="store_true", help="準備前先用同一個 --now 聚合一輪")
    publish = sub.add_parser("publish", help="發行已準備的版次到 Telegram")
    publish.add_argument("--date", type=date.fromisoformat, default=None)
    trace = sub.add_parser("trace", help="印出一期的訊息與稿件版本")
    trace.add_argument("--date", type=date.fromisoformat, required=True)
    trace.add_argument("--variant", choices=(PIPELINE, MAS), default=MAS)
    trace.add_argument("--cluster", type=int, default=None)
    approve = sub.add_parser("approve", help="真人核准一則稿")
    approve.add_argument("--story", type=int, required=True)
    approve.add_argument("--by", required=True)
    hold = sub.add_parser("hold", help="真人 HOLD 一則稿")
    hold.add_argument("--story", type=int, required=True)
    hold.add_argument("--date", type=date.fromisoformat, required=True)
    hold.add_argument("--by", required=True)
    blind = sub.add_parser("blind-export", help="每天各自匯出盲計稿、抽查表、對照表雜湊到 OUT/YYYY-MM-DD/，對照表本體到 OUT/_private/YYYY-MM-DD/")
    blind.add_argument("--dates", required=True, help="逗號分隔的 YYYY-MM-DD")
    blind.add_argument("--out", type=Path, required=True, help="annotation 根目錄")
    args = parser.parse_args(argv)
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s | %(message)s")
    if args.command == "trace":
        from .mas.orchestrator import format_trace

        with session_scope() as session:
            print(format_trace(session, args.date, args.variant, args.cluster))
        return 0
    if args.command == "approve":
        with session_scope() as session:
            row = approve_story(session, args.story, by=args.by, now=datetime.now(timezone.utc))
            print(f"story={row.story_id} v{row.version} status={row.status} approved_by={row.approved_by}")
            story_date = session.get(Story, args.story).edition_date
        print(f"html={refresh_after_review(story_date)}（不重送 Telegram）")
        return 0
    if args.command == "hold":
        from .mas.protocol import post_message

        with session_scope() as session:
            post_message(
                session, run_variant=MAS, edition_date=args.date, sender="human", recipient="eic",
                type="HOLD", now=datetime.now(timezone.utc), story_id=args.story,
                payload={"by": args.by, "detail": "審核者 HOLD"},
            )
            row = hold_story(session, args.story)
            print(f"story={row.story_id} v{row.version} status={row.status}")
            story_date = session.get(Story, args.story).edition_date
        print(f"html={refresh_after_review(story_date)}（不重送 Telegram）")
        return 0
    if args.command == "blind-export":
        days = [date.fromisoformat(part) for part in args.dates.split(",") if part]
        for day in days:
            print(export_annotation_report(day, args.out))
        return 0
    now = getattr(args, "now", None)
    if args.date:
        edition_date = args.date
    elif now is not None:
        edition_date = now.astimezone(ZoneInfo(settings.newsroom_delivery_timezone)).date()
    else:
        edition_date = _today()
    if args.command == "prepare":
        if args.recluster:
            print(recluster(now or datetime.now(timezone.utc)))
        edition_id = prepare_daily(
            edition_date, writer_mode=args.writer, refresh=args.refresh, mode=args.mode, shadow=args.shadow, now=now,
        )
    else:
        edition_id = publish_daily(edition_date)
    _print_edition(edition_id)
    return 0
