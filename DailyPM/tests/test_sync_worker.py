from dailypm.db import Database
from dailypm.bitable_sync import SyncWorker


class Mirror:
    def __init__(self): self.items=[]
    def sync_question(self,item): self.items.append(item); return "rec"
    def sync_source(self,item): self.items.append(item); return "rec"
    def sync_attempt(self,item): self.items.append(item); return "rec"


def test_mirror_job_deduplicates_and_retries(tmp_path):
    db=Database(str(tmp_path / "dpm-sync-test.sqlite3")); mirror=Mirror(); worker=SyncWorker(db,mirror)
    worker.enqueue("question","q1",{"question_id":"q1"}); worker.enqueue("question","q1",{"question_id":"q1"})
    assert worker.run_once()==1 and len(mirror.items)==1
    with db.connect() as conn: assert conn.execute("select status from mirror_jobs").fetchone()[0]=="done"
