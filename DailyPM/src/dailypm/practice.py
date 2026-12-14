from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from .db import Database, now_iso
from .models import Grade


class Grader(Protocol):
    def grade(self, question: str, answer: str) -> Grade: ...


class BasicGrader:
    """Deterministic fallback rubric for local demo; not a hiring assessment."""
    version = "basic-demo-v1"
    def grade(self, question: str, answer: str) -> Grade:
        length = len(answer.strip())
        structure = min(25, 8 + (8 if any(x in answer for x in ["首先", "其次", "最后", "1.", "一、"]) else 0) + min(9, length // 120))
        business = min(30, 8 + min(22, length // 35))
        logic = min(25, 7 + min(18, length // 50))
        clarity = min(20, 8 + min(12, length // 100))
        dims = {"结构化表达":structure,"业务判断":business,"数据与逻辑":logic,"沟通清晰度":clarity}
        suggestions = []
        if length < 120: suggestions.append("补充具体背景、行动和结果，说明你本人承担的部分。")
        if not any(x in answer for x in ["数据", "%", "提升", "降低", "指标"]): suggestions.append("补充可验证的数据或衡量指标，说明判断依据。")
        if not suggestions: suggestions.append("进一步补充备选方案、权衡过程和复盘结论。")
        return Grade(dims, sum(dims.values()), "这是本地演示规则生成的练习反馈，不代表招聘结论。建议按背景、目标、行动、结果组织回答。", suggestions)


class PracticeService:
    def __init__(self, db: Database, timezone: str = "Asia/Shanghai", ttl_hours: int = 24, roles: list[str] | None = None, companies: list[str] | None = None, grader: Grader | None = None, rubric: dict | None = None):
        self.db, self.zone, self.ttl_hours = db, ZoneInfo(timezone), ttl_hours
        self.roles, self.companies, self.grader = roles or [], companies or [], grader or BasicGrader()
        self.rubric = rubric or {"version":"v1","total":100,"dimensions":{"结构化表达":25,"业务判断":30,"数据与逻辑":25,"沟通清晰度":20}}

    def pick_daily(self, recipient_id: str, now: datetime | None = None) -> dict | None:
        now = now or datetime.now(self.zone)
        local = now.astimezone(self.zone)
        day = local.date().isoformat()
        session_id = str(uuid.uuid4())
        with self.db.connect() as conn:
            conn.execute("UPDATE sessions SET status='expired' WHERE recipient_id=? AND status='sent' AND expires_at<=?",(recipient_id,local.isoformat()))
            existing = conn.execute("SELECT s.*,q.question_text,q.company,q.role FROM sessions s JOIN questions q USING(question_id) WHERE local_day=? AND recipient_id=?", (day,recipient_id)).fetchone()
            if existing: return dict(existing)
            clauses = ["status='ready'"]
            params: list[str] = []
            if self.roles:
                clauses.append("role IN (" + ",".join("?" for _ in self.roles) + ")"); params.extend(self.roles)
            if self.companies:
                clauses.append("company IN (" + ",".join("?" for _ in self.companies) + ")"); params.extend(self.companies)
            q = conn.execute("SELECT * FROM questions WHERE " + " AND ".join(clauses) + " ORDER BY created_at LIMIT 1", params).fetchone()
            if not q: return None
            expires = local + timedelta(hours=self.ttl_hours)
            conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)", (session_id,q["question_id"],day,"scheduled",local.isoformat(),expires.isoformat(),recipient_id))
            return {"session_id":session_id,"question_id":q["question_id"],"local_day":day,"status":"scheduled","sent_at":local.isoformat(),"expires_at":expires.isoformat(),"recipient_id":recipient_id,"question_text":q["question_text"],"company":q["company"],"role":q["role"]}

    def mark_sent(self, session_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE sessions SET status='sent' WHERE session_id=? AND status='scheduled'",(session_id,))

    def cancel_scheduled(self, session_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id=? AND status='scheduled'",(session_id,))

    def active_sessions(self, now: datetime | None = None) -> list[dict]:
        now=now or datetime.now(self.zone)
        now_local=now.astimezone(self.zone).isoformat()
        with self.db.connect() as conn:
            conn.execute("UPDATE sessions SET status='expired' WHERE status='sent' AND expires_at<=?",(now_local,))
            rows=conn.execute("SELECT s.*,q.question_text FROM sessions s JOIN questions q USING(question_id) WHERE s.status='sent' AND s.expires_at>?",(now_local,)).fetchall()
            return [dict(r) for r in rows]

    def answer(self, session_id: str, user_id: str, answer_text: str, now: datetime | None = None) -> Grade:
        now = now or datetime.now(self.zone)
        answer_text = answer_text.strip()
        if not answer_text: raise ValueError("Answer cannot be empty")
        expired=False
        with self.db.connect() as conn:
            session = conn.execute("SELECT s.*,q.question_text FROM sessions s JOIN questions q USING(question_id) WHERE session_id=?", (session_id,)).fetchone()
            if not session: raise ValueError("No active answer session")
            if session["recipient_id"] != user_id: raise PermissionError("Session belongs to a different user")
            if session["status"] != "sent": raise ValueError("This session has already been answered or expired")
            if datetime.fromisoformat(session["expires_at"]) < now.astimezone(self.zone):
                conn.execute("UPDATE sessions SET status='expired' WHERE session_id=?", (session_id,))
                expired=True
            else:
                attempt_id = str(uuid.uuid4())
                changed=conn.execute("UPDATE sessions SET status='answered' WHERE session_id=? AND status='sent'", (session_id,)).rowcount
                if changed!=1: raise ValueError("This session has already been answered")
                conn.execute("INSERT INTO attempts(attempt_id,question_id,session_id,user_id_hash,answer_text,answered_at,grading_status,rubric_version) VALUES(?,?,?,?,?,?,?,?)", (attempt_id,session["question_id"],session_id,user_id,answer_text,now.isoformat(),"pending",getattr(self.grader,"version","custom")))
                conn.execute("UPDATE questions SET status='answered',answer_count=answer_count+1,last_answered_at=?,updated_at=? WHERE question_id=?", (now_iso(),now_iso(),session["question_id"]))
                question_text = session["question_text"]
        if expired: raise ValueError("This session has expired")
        try:
            grade = self._grade(question_text, answer_text)
            if not 0 <= grade.total <= float(self.rubric.get("total",100)): raise ValueError("grader total must be within rubric range")
            with self.db.connect() as conn:
                conn.execute("UPDATE attempts SET grading_status='graded',dimension_scores_json=?,total_score=?,feedback=?,improvements_json=?,graded_at=? WHERE attempt_id=?", (json.dumps(grade.dimensions,ensure_ascii=False),grade.total,grade.feedback,json.dumps(grade.improvements,ensure_ascii=False),now_iso(),attempt_id))
            return grade
        except Exception as exc:
            with self.db.connect() as conn:
                conn.execute("UPDATE attempts SET grading_status='failed',grading_error_code=? WHERE attempt_id=?", (type(exc).__name__,attempt_id))
            raise

    def _grade(self, question: str, answer: str) -> Grade:
        try: return self.grader.grade(question, answer, self.rubric)
        except TypeError: return self.grader.grade(question, answer)

    def retry_grade(self, attempt_id: str) -> Grade:
        with self.db.connect() as conn:
            row = conn.execute("SELECT a.*,q.question_text FROM attempts a JOIN questions q USING(question_id) WHERE attempt_id=?", (attempt_id,)).fetchone()
            if not row: raise ValueError("Attempt not found")
            if row["grading_status"] == "graded": return Grade(json.loads(row["dimension_scores_json"]),row["total_score"],row["feedback"],json.loads(row["improvements_json"] or "[]"))
        grade = self._grade(row["question_text"],row["answer_text"])
        with self.db.connect() as conn:
            conn.execute("UPDATE attempts SET grading_status='graded',dimension_scores_json=?,total_score=?,feedback=?,improvements_json=?,graded_at=?,grading_error_code=NULL WHERE attempt_id=?", (json.dumps(grade.dimensions,ensure_ascii=False),grade.total,grade.feedback,json.dumps(grade.improvements,ensure_ascii=False),now_iso(),attempt_id))
        return grade

    def record_answer_for_user(self, user_id: str, answer_text: str, now: datetime | None = None) -> tuple[dict, Grade]:
        """Bind a plain-text reply to that user's sole active session, then grade once."""
        now = now or datetime.now(self.zone)
        with self.db.connect() as conn:
            now_local=now.astimezone(self.zone).isoformat()
            conn.execute("UPDATE sessions SET status='expired' WHERE recipient_id=? AND status='sent' AND expires_at<=?",(user_id,now_local))
            rows = conn.execute("SELECT session_id FROM sessions WHERE recipient_id=? AND status='sent' AND expires_at>? ORDER BY sent_at DESC", (user_id, now_local)).fetchall()
            if len(rows) != 1:
                raise ValueError("There is no single active question session for this user")
            session_id = rows[0]["session_id"]
        grade = self.answer(session_id, user_id, answer_text, now)
        with self.db.connect() as conn:
            attempt = conn.execute("SELECT attempt_id FROM attempts WHERE session_id=?", (session_id,)).fetchone()
        return {"session_id":session_id,"attempt_id":attempt[0]}, grade
