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
