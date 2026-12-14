from datetime import datetime
from zoneinfo import ZoneInfo

from dailypm.db import Database
from dailypm.ingest import HeuristicExtractor,IngestService
from dailypm.practice import PracticeService


def test_daily_session_scoped_by_recipient(tmp_path):
    db=Database(str(tmp_path / "dailypm-multi-test.sqlite3"))
    ingest=IngestService(db,HeuristicExtractor())
    imported=ingest.import_text("如何设计内容推荐系统？","event")[0]
    ingest.review(imported["question_id"],"approve")
    service=PracticeService(db)
    now=datetime(2026,12,11,9,tzinfo=ZoneInfo("Asia/Shanghai"))
    a=service.pick_daily("u1",now); b=service.pick_daily("u2",now)
    assert a["session_id"] != b["session_id"]
    assert a["recipient_id"] == "u1" and b["recipient_id"] == "u2"
