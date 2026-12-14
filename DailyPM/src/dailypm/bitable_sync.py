from __future__ import annotations

import json
import logging
import time
from typing import Any

from .bitable import BitableMirror
from .db import Database, now_iso

log=logging.getLogger(__name__)


class SyncWorker:
    """Durable retry queue for mirroring local domain records into user-owned Bitable tables."""
    def __init__(self, db: Database, mirror: BitableMirror | None):
        self.db,self.mirror=db,mirror


    def enqueue(self, kind: str, object_id: str, payload: dict[str,Any]) -> None:
        with self.db.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO mirror_jobs(kind,object_id,payload_json,status,updated_at) VALUES(?,?,?,?,?)",(kind,object_id,json.dumps(payload,ensure_ascii=False),"queued",now_iso()))

    def run_once(self, limit: int = 25) -> int:
        if not self.mirror:return 0
        with self.db.connect() as conn:
            rows=conn.execute("SELECT * FROM mirror_jobs WHERE status IN ('queued','retry') ORDER BY job_id LIMIT ?",(limit,)).fetchall()
            for row in rows: conn.execute("UPDATE mirror_jobs SET status='processing',attempts=attempts+1,updated_at=? WHERE job_id=?",(now_iso(),row["job_id"]))
        for row in rows:
            try:
                payload=json.loads(row["payload_json"])
                method={"question":self.mirror.sync_question,"source":self.mirror.sync_source,"attempt":self.mirror.sync_attempt}[row["kind"]]
                record_id=method(payload)
                with self.db.connect() as conn: conn.execute("UPDATE mirror_jobs SET status='done',last_error=NULL,updated_at=? WHERE job_id=?",(now_iso(),row["job_id"]))
            except Exception as exc:
                log.warning("Bitable mirror job failed kind=%s id=%s error=%s",row["kind"],row["object_id"],type(exc).__name__)
                with self.db.connect() as conn: conn.execute("UPDATE mirror_jobs SET status='retry',last_error=?,updated_at=? WHERE job_id=?",(type(exc).__name__,now_iso(),row["job_id"]))
        return len(rows)

    def run_forever(self, interval: float = 15) -> None:
        while True:
            self.run_once(); time.sleep(interval)
