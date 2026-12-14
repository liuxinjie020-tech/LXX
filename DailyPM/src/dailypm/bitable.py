from __future__ import annotations

from typing import Any

from .config import Settings


class BitableClient:
    """Official Feishu SDK adapter for the user's own Base."""
    def __init__(self, settings: Settings):
        if not (settings.app_id and settings.app_secret and settings.base_app_token):
            raise ValueError("Feishu app and Base configuration are required")
        import lark_oapi as lark
        self.lark, self.settings = lark, settings
        self.client = lark.Client.builder().app_id(settings.app_id).app_secret(settings.app_secret).build()

    def create_record(self, table_id: str, fields: dict[str, Any]) -> str:
        lark=self.lark
        body=lark.bitable.v1.CreateAppTableRecordRequestBody.builder().fields(fields).build()
        request=lark.bitable.v1.CreateAppTableRecordRequest.builder().app_token(self.settings.base_app_token).table_id(table_id).request_body(body).build()
        response=self.client.bitable.v1.app_table_record.create(request)
        if not response.success(): raise RuntimeError(f"Feishu Bitable create failed code={response.code} log_id={response.get_log_id()}")
        return response.data.record.record_id

    def list_records(self, table_id: str, page_size: int = 500) -> list[dict[str, Any]]:
        lark=self.lark; result=[]; page_token=None
        while True:
            builder=lark.bitable.v1.ListAppTableRecordRequest.builder().app_token(self.settings.base_app_token).table_id(table_id).page_size(page_size)
            if page_token: builder.page_token(page_token)
            response=self.client.bitable.v1.app_table_record.list(builder.build())
            if not response.success(): raise RuntimeError(f"Feishu Bitable list failed code={response.code} log_id={response.get_log_id()}")
            data=response.data
            result.extend([{"record_id":r.record_id,"fields":r.fields} for r in (data.items or [])])
            if not data.has_more: break
            page_token=data.page_token
        return result


class BitableMirror:
    """Append-only mirror. Requires text field mapping provisioned by the user; never mutates schema."""
    def __init__(self, client: BitableClient, table_ids: dict[str,str]):
        self.client,self.table_ids=client,table_ids
        self._record_index={}
        self._known_tables=set()

    def _find_record(self,kind: str, key: str, value: str) -> str | None:
        table=self.table_ids.get(kind)
        if not table:return None
        identity=f"{kind}:{value}"
        if identity in self._record_index:return self._record_index[identity]
        if table not in self._known_tables:
            for row in self.client.list_records(table):
                stable=str(row.get("fields",{}).get(key,""))
                if stable:self._record_index[f"{kind}:{stable}"]=row["record_id"]
            self._known_tables.add(table)
        return self._record_index.get(identity)

    def _upsert(self,kind: str,key: str,value: str,fields: dict[str,Any]) -> str | None:
        existing=self._find_record(kind,key,value)
        if existing:return existing
        rid=self.client.create_record(self.table_ids[kind],fields)
        self._record_index[f"{kind}:{value}"]=rid
        return rid

    def sync_question(self, q: dict[str,Any]) -> str | None:
        table=self.table_ids.get("questions")
        if not table: return None
        return self._upsert("questions","question_id",q["question_id"],{"question_id":q["question_id"],"question_text":q["question_text"],"company":q.get("company") or "","role":q.get("role") or "","status":q["status"],"confidence":q.get("confidence",0)})

    def sync_source(self, s: dict[str,Any]) -> str | None:
        table=self.table_ids.get("sources")
        if not table:return None
        return self._upsert("sources","source_id",s["source_id"],{"source_id":s["source_id"],"question_id":s["question_id"],"source_type":s["source_type"],"source_url":s.get("source_url") or "","source_excerpt":s.get("source_excerpt") or ""})

    def sync_attempt(self, a: dict[str,Any]) -> str | None:
        table=self.table_ids.get("attempts")
        if not table:return None
        return self._upsert("attempts","attempt_id",a["attempt_id"],{"attempt_id":a["attempt_id"],"question_id":a["question_id"],"answer_text":a["answer_text"],"grading_status":a["grading_status"],"total_score":a.get("total_score",0),"feedback":a.get("feedback") or ""})
