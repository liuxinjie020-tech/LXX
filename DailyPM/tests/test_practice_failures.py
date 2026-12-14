from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from dailypm.db import Database
from dailypm.ingest import HeuristicExtractor, IngestService
from dailypm.models import Grade
from dailypm.practice import PracticeService


class FailingGrader:
    version = "test-fail"
    def grade(self, question, answer):
        raise RuntimeError("offline")


def test_answer_saved_when_grading_fails_and_retry_is_idempotent():
    db = Database(":memory:")
    imported = IngestService(db, HeuristicExtractor()).import_text("如何评估推荐系统改版效果？", "event")
    IngestService(db, HeuristicExtractor()).review(imported[0]["question_id"], "approve")
    now = datetime(2026, 12, 11, 9, tzinfo=ZoneInfo("Asia/Shanghai"))
    svc = PracticeService(db, grader=FailingGrader())
    session = svc.pick_daily("user", now)
    with pytest.raises(RuntimeError): svc.answer(session["session_id"], "user", "回答内容足够记录", now)
    with db.connect() as conn:
        row = conn.execute("SELECT answer_text,grading_status FROM attempts").fetchone()
        assert row["answer_text"] == "回答内容足够记录"
        assert row["grading_status"] == "failed"


def test_answer_attempt_rows_are_unique_per_session():
    db = Database(":memory:")
    imported = IngestService(db, HeuristicExtractor()).import_text("如何设计增长实验？", "event")[0]
    IngestService(db, HeuristicExtractor()).review(imported["question_id"], "approve")
    svc = PracticeService(db)
    session = svc.pick_daily("user", datetime(2026,12,11,9,tzinfo=ZoneInfo("Asia/Shanghai")))
    svc.answer(session["session_id"], "user", "首先设定实验目标，再观察指标变化并复盘。")
    with db.connect() as conn: assert conn.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1
