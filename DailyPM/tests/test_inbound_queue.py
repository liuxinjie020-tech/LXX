from dailypm.db import Database


def test_inbound_event_dedup_and_retry(tmp_path):
    db=Database(str(tmp_path / "dailypm-inbound-test.sqlite3"))
    assert db.enqueue_event("event-1","user-1","text",{"text":"question"}) is True
    assert db.enqueue_event("event-1","user-1","text",{"text":"duplicate"}) is False
    claimed=db.claim_events()
    assert len(claimed)==1 and claimed[0]["status"]=="queued"
    db.finish_event("event-1","temporary")
    retry=db.claim_events()
    assert len(retry)==1 and retry[0]["event_id"]=="event-1"
    db.finish_event("event-1")
    assert db.claim_events()==[]
