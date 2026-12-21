"""刊出稿與 Telegram 的審核聲明（2026-12-21 指導老師審查：關閉人工核可時要加註）。"""

from datetime import date
from types import SimpleNamespace

from reddit_tracker import config
from reddit_tracker.daily import render
from reddit_tracker.daily.view import EditionView

VIEW = EditionView(edition_date=date(2026, 12, 22), run_variant="mas", sections={"world": "國際"})


def _approval(monkeypatch, required: bool):
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(daily_require_approval=required))


def test_unreviewed_notice_on_page_and_telegram(monkeypatch):
    _approval(monkeypatch, False)
    html = render.render_html(VIEW)
    assert '<p class="review">AI 撰稿、未經人工審核</p>' in html
    assert "<strong>AI 撰稿、未經人工審核。</strong>" in html
    assert render.telegram_digest(VIEW).splitlines()[1] == "⚠️ AI 撰稿、未經人工審核"


def test_reviewed_notice_when_approval_required(monkeypatch):
    _approval(monkeypatch, True)
    assert "未經人工審核" not in render.render_html(VIEW)
    assert render.telegram_digest(VIEW).splitlines()[1] == "⚠️ AI 撰稿，全文經人工核可後刊出"


def _front(position: int, outlets: list[str], *, writer: str = "llm") -> render.ViewArticle:
    return render.ViewArticle(
        story_id=position, section="world", position=position, is_front=True, front_role="lead", display="full",
        kind="news", headline=f"標題{position}", deck="", body="正文", why_it_matters="",
        sources=[{"outlet": name, "title": "t", "url": ""} for name in outlets], writer=writer, status="checked",
    )


def test_telegram_headline_lists_source_outlets(monkeypatch):
    """2026-12-21 審查：Telegram 每則頭版標題後列來源媒體，去重、最多三家。"""
    _approval(monkeypatch, False)
    view = EditionView(
        edition_date=date(2026, 12, 22), run_variant="mas", sections={"world": "國際"},
        articles=[
            _front(1, ["中央社", "BBC", "中央社"]),
            _front(2, ["中央社", "BBC", "Reuters", "公視"]),
            _front(3, [], writer="template"),
        ],
    )
    lines = render.telegram_digest(view).splitlines()
    assert "1. 標題1（來源：中央社、BBC）" in lines
    assert "2. 標題2（來源：中央社、BBC、Reuters 等 4 家）" in lines
    assert "3. 標題3" in lines
