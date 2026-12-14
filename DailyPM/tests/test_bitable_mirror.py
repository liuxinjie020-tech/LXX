from dailypm.bitable import BitableMirror


class FakeClient:
    def __init__(self): self.rows={}; self.created=0
    def list_records(self,table): return list(self.rows.get(table,[]))
    def create_record(self,table,fields):
        self.created+=1; row={"record_id":f"r{self.created}","fields":fields}; self.rows.setdefault(table,[]).append(row); return row["record_id"]


def test_mirror_uses_stable_id_to_avoid_duplicate_create():
    client=FakeClient(); mirror=BitableMirror(client,{"questions":"tq","sources":"ts","attempts":"ta"})
    payload={"question_id":"q1","question_text":"题目","company":None,"role":None,"status":"ready","confidence":0.9}
    a=mirror.sync_question(payload); b=mirror.sync_question(payload)
    assert a==b and client.created==1
