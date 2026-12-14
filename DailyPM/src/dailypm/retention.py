from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .db import Database


def delete_user_content(db: Database, user_id: str) -> dict[str,int]:
    """Delete this user's answers/sessions and questions sourced only from their events."""
    with db.connect() as conn:
        owned_events=[r[0] for r in conn.execute("SELECT event_id FROM inbound_events WHERE sender_id=?",(user_id,)).fetchall()]
        question_ids=set()
        if owned_events:
            placeholders=",".join("?" for _ in owned_events)
            questions=conn.execute(f"SELECT DISTINCT question_id FROM sources WHERE event_id IN ({placeholders})",owned_events).fetchall()
            question_ids={r[0] for r in questions}
        attempts=conn.execute("DELETE FROM attempts WHERE user_id_hash=?",(user_id,)).rowcount
        sessions=conn.execute("DELETE FROM sessions WHERE recipient_id=?",(user_id,)).rowcount
        source_count=0; question_count=0
        for qid in question_ids:
            conn.execute("DELETE FROM attempts WHERE question_id=?",(qid,))
            source_count+=conn.execute("DELETE FROM sources WHERE question_id=?",(qid,)).rowcount
            question_count+=conn.execute("DELETE FROM questions WHERE question_id=? AND NOT EXISTS(SELECT 1 FROM sources WHERE sources.question_id=questions.question_id)",(qid,)).rowcount
        conn.execute("DELETE FROM inbound_events WHERE sender_id=?",(user_id,))
        return {"attempts":attempts,"sessions":sessions,"sources":source_count,"questions":question_count}


def purge_old_events(db: Database, days: int = 14) -> int:
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    with db.connect() as conn:
        return conn.execute("DELETE FROM inbound_events WHERE status IN ('done','failed') AND updated_at<?",(cutoff,)).rowcount
