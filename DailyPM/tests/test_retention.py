from dailypm.db import Database
from dailypm.ingest import HeuristicExtractor,IngestService
from dailypm.retention import delete_user_content


def test_delete_user_owned_import_data(tmp_path):
    db=Database(str(tmp_path / "dpm-delete-test.sqlite3"))
    db.enqueue_event("ev-1","u1","text",{"text":"x"})
    q=IngestService(db,HeuristicExtractor()).import_text("如何设计搜索排序？","ev-1")[0]["question_id"]
    counts=delete_user_content(db,"u1")
    assert counts["questions"]==1 and counts["sources"]==1
    with db.connect() as conn: assert conn.execute("select count(*) from questions where question_id=?",(q,)).fetchone()[0]==0
