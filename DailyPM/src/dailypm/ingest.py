from __future__ import annotations

import hashlib
import json
import re
import uuid
from difflib import SequenceMatcher
from typing import Protocol

from .db import Database, now_iso
from .models import ExtractedQuestion
from .security import validate_public_http_url


class Extractor(Protocol):
    def extract(self, text: str, *, image_bytes: bytes | None = None, image_mime: str = "image/jpeg") -> list[ExtractedQuestion]: ...


class HeuristicExtractor:
    """Safe local/demo parser. Configure an LLM adapter for robust extraction."""
    def extract(self, text: str, *, image_bytes: bytes | None = None, image_mime: str = "image/jpeg") -> list[ExtractedQuestion]:
        if image_bytes:
            raise RuntimeError("This extractor has no vision support; send text or configure a vision-capable model.")
        pieces = [x.strip(" \t\r\n-•") for x in re.split(r"[\n;；]+", text) if x.strip(" \t\r\n-•")]
        return [ExtractedQuestion(question_text=p, confidence=0.3, source_excerpt=p) for p in pieces if len(p) >= 4]



def normalize(text: str) -> str:
    return re.sub(r"\W+", "", text.casefold(), flags=re.UNICODE)


def question_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


class IngestService:
    def __init__(self, db: Database, extractor: Extractor, review_threshold: float = 0.72, similarity_threshold: float = 0.88):
        self.db, self.extractor = db, extractor
        self.review_threshold, self.similarity_threshold = review_threshold, similarity_threshold

    def import_text(self, text: str, event_id: str, source_type: str = "text", source_url: str | None = None, image_bytes: bytes | None = None, image_mime: str = "image/jpeg") -> list[dict[str, str]]:
        if image_bytes and isinstance(self.extractor, HeuristicExtractor):
            raise RuntimeError("Image parsing is unavailable in demo mode. Configure a vision-capable model or send text.")
        extracted = self.extractor.extract(text, image_bytes=image_bytes, image_mime=image_mime)
        if not extracted and (text.strip() or image_bytes):
            raise ValueError("No interview questions could be extracted; please clarify or send another source")
        results=[]
        for index, question in enumerate(extracted):
            question.validate(); qhash=question_hash(question.question_text)
            status="ready" if question.confidence >= self.review_threshold else "pending_review"
            reason=None if status=="ready" else "low_confidence"
            with self.db.connect() as conn:
                exact=conn.execute("SELECT question_id FROM questions WHERE question_hash=?",(qhash,)).fetchone()
                if exact:
                    conn.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?,?,?,?,?)",(str(uuid.uuid4()),exact[0],source_type,source_url,text[:1000] or None,f"{event_id}:{index}",now_iso()))
                    results.append({"status":"duplicate","question_id":exact[0]}); continue
                candidates=conn.execute("SELECT question_id,question_text FROM questions WHERE status!='ignored'").fetchall()
                near=next((r for r in candidates if SequenceMatcher(None,normalize(question.question_text),normalize(r["question_text"])).ratio()>=self.similarity_threshold),None)
                if near: status,reason="pending_review",f"possible_duplicate:{near['question_id']}"
                qid=str(uuid.uuid4())
                conn.execute("INSERT INTO questions(question_id,question_text,question_hash,company,role,tags_json,status,confidence,review_reason,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(qid,question.question_text,qhash,question.company,question.role,json.dumps(question.tags,ensure_ascii=False),status,question.confidence,reason,now_iso(),now_iso()))
                conn.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?)",(str(uuid.uuid4()),qid,source_type,source_url or question.source_url,text[:1000] or question.source_excerpt,f"{event_id}:{index}",now_iso()))
            results.append({"status":status,"question_id":qid})
        return results

    def import_material(self, text: str, event_id: str, source_type: str = "text", source_url: str | None = None, image_bytes: bytes | None = None, image_mime: str = "image/jpeg") -> list[dict[str, str]]:
        return self.import_text(text,event_id,source_type,source_url,image_bytes,image_mime)

    def review(self, question_id: str, action: str) -> None:
        mapping = {"approve":("ready",None), "ignore":("ignored",None), "archive":("archived",None)}
        if action not in mapping: raise ValueError("action must be approve, ignore or archive")
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE questions SET status=?, review_reason=?, updated_at=? WHERE question_id=? AND status='pending_review'", (*mapping[action], now_iso(), question_id))
            if cur.rowcount != 1: raise ValueError("Question not found or not awaiting review")

    async def fetch_url(self, url: str, max_bytes: int = 1_000_000) -> str:
        from .links import fetch_public_text
        content,_=await fetch_public_text(url,max_bytes=max_bytes)
        return content

    @staticmethod
    def links_in(text: str) -> list[str]:
        return list(dict.fromkeys(re.findall(r"https?://[^\s<>\]、。，；]+",text)))
