from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from dailypm.config import Settings
from dailypm.db import Database
from dailypm.ingest import HeuristicExtractor, IngestService
from dailypm.practice import PracticeService
from dailypm.security import is_authorized, validate_public_http_url


def setup_db():
    return Database(":memory:")


def test_memory_database_retains_schema_between_connections():
    db = Database(":memory:")
    with db.connect() as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='questions'").fetchone()


def test_settings_validate_timezone_and_time(monkeypatch):
    monkeypatch.setenv("TIMEZONE", "Asia/Shanghai")
    monkeypatch.setenv("DAILY_PUSH_TIME", "09:05")
    assert Settings.from_env().daily_push_time == "09:05"
    monkeypatch.setenv("DAILY_PUSH_TIME", "25:00")
    with pytest.raises(ValueError): Settings.from_env()


def test_import_review_and_event_idempotency():
    db = setup_db(); service = IngestService(db, HeuristicExtractor())
    one = service.import_text("如何设计搜索产品的核心指标？", "event-1")
    assert one[0]["status"] == "pending_review"
    service.review(one[0]["question_id"], "approve")
    two = service.import_text("如何设计搜索产品的核心指标？", "event-2")
    assert two[0]["status"] == "duplicate"
    with db.connect() as conn:
        assert conn.execute("select count(*) from questions").fetchone()[0] == 1
    with pytest.raises(Exception): service.import_text("如何设计搜索产品的核心指标？", "event-1")


def test_daily_answer_once_and_persist_grade():
    db = setup_db(); ingest = IngestService(db, HeuristicExtractor())
    imported = ingest.import_text("如何设计一个电商商品详情页的核心指标体系？", "evt")
    qid = imported[0]["question_id"]; ingest.review(qid, "approve")
    practice = PracticeService(db)
    now = datetime(2026, 12, 11, 9, tzinfo=ZoneInfo("Asia/Shanghai"))
    session = practice.pick_daily("user", now)
    assert session and session["question_id"] == qid
    grade = practice.answer(session["session_id"], "user", "首先明确业务目标，其次设计指标和实验，最后用数据复盘迭代。", now)
    assert 0 <= grade.total <= 100
    with pytest.raises(ValueError): practice.answer(session["session_id"], "user", "another answer", now)
    with db.connect() as conn:
        assert conn.execute("select count(*) from attempts").fetchone()[0] == 1
        assert conn.execute("select status from questions where question_id=?", (qid,)).fetchone()[0] == "answered"


def test_session_recipient_and_expiry():
    db = setup_db(); ingest = IngestService(db, HeuristicExtractor())
    qid = ingest.import_text("如何评估推荐系统改版效果？", "evt")[0]["question_id"]
    ingest.review(qid, "approve")
    svc = PracticeService(db, ttl_hours=1)
    now = datetime(2026, 12, 11, 9, tzinfo=ZoneInfo("Asia/Shanghai"))
    session = svc.pick_daily("user", now)
    with pytest.raises(PermissionError): svc.answer(session["session_id"], "intruder", "test", now)
    with pytest.raises(ValueError): svc.answer(session["session_id"], "user", "test", now+timedelta(hours=2))


def test_url_ssrf_and_allowlist():
    with pytest.raises(ValueError): validate_public_http_url("http://127.0.0.1/admin")
    with pytest.raises(ValueError): validate_public_http_url("file:///etc/passwd")
    assert is_authorized("u1", frozenset({"u1"}))
    assert not is_authorized("u2", frozenset({"u1"}))
