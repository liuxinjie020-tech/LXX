from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler

from .config import Settings
from .db import Database
from .feishu import FeishuAdapter
from .ingest import HeuristicExtractor, IngestService
from .practice import PracticeService, BasicGrader
from .llm import OpenAICompatibleModel
from .bitable import BitableClient, BitableMirror
from .bitable_sync import SyncWorker
from .links import fetch_public_text

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("dailypm")


def build_services(settings: Settings):
    db = Database(settings.database_path)
    model = OpenAICompatibleModel(settings.llm_api_key, settings.llm_model, settings.llm_vision_model, settings.llm_base_url) if settings.llm_api_key and settings.llm_model else None
    extractor = model if model else HeuristicExtractor()
    try: rubric=json.loads(settings.rubric_json)
    except Exception as exc: raise ValueError("RUBRIC_JSON must contain valid JSON") from exc
    grader = model if model else BasicGrader()
    return db, IngestService(db, extractor), PracticeService(db, settings.timezone, roles=list(settings.allowed_roles), companies=list(settings.allowed_companies), grader=grader, rubric=rubric)


def main() -> None:
    parser = argparse.ArgumentParser(prog="dailypm", description="Personal Feishu daily interview practice bot")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "demo", "status"])
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        db, ingest, practice = build_services(settings)
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr); raise SystemExit(2)

    if args.command == "status":
        with db.connect() as conn:
            questions_count = conn.execute("SELECT count(*) FROM questions").fetchone()[0]
            pending_count = conn.execute("SELECT count(*) FROM questions WHERE status=?", ("pending_review",)).fetchone()[0]
            print(f"Questions: {questions_count}")
            print(f"Pending review: {pending_count}")
        print(f"Timezone: {settings.timezone}; push time: {settings.daily_push_time}; live Feishu: {settings.feishu_configured}")
        return
    if args.command == "demo":
        rows = ingest.import_text("示例：请设计一个电商商品详情页的核心指标体系。\n示例：如何评估一次推荐系统改版的效果？", f"demo-{datetime.now().date()}")
        print("Demo import:", rows)
        with db.connect() as conn:
            conn.execute("UPDATE questions SET status='ready' WHERE status='pending_review'")
        session = practice.pick_daily("demo-user")
        print("Daily question:", session["question_text"] if session else "题库暂无可练习题目")
        if session:
            grade = practice.answer(session["session_id"], "demo-user", "首先明确业务目标和用户场景，其次设计关键指标和实验方案，最后根据数据结果复盘并迭代。")
            print(f"Demo grade: {grade.total:.0f}/100; {grade.feedback}")
        return
    if not settings.app_id or not settings.app_secret:
        print("Live mode needs FEISHU_APP_ID and FEISHU_APP_SECRET. Use `dailypm demo` for local verification.", file=sys.stderr)
        raise SystemExit(2)

    db, ingest, practice = build_services(settings)
    def handle_message(sender: str, event_id: str, kind: str, content: dict) -> None:
        # Long-connection callback performs only allowlist validation and durable enqueue.
        if not settings.allowed_open_ids or sender not in settings.allowed_open_ids: return
        db.enqueue_event(event_id,sender,kind,content)
    bot = FeishuAdapter(settings, handle_message)

    mirror=None
    sync_worker=None
    if settings.base_app_token and not all((settings.questions_table_id,settings.sources_table_id,settings.attempts_table_id)):
        log.warning("Bitable token configured without all three table IDs; mirror disabled")
    if settings.base_app_token and settings.questions_table_id and settings.sources_table_id and settings.attempts_table_id:
        try:
            mirror=BitableMirror(BitableClient(settings),{"questions":settings.questions_table_id,"sources":settings.sources_table_id,"attempts":settings.attempts_table_id})
            sync_worker=SyncWorker(db,mirror)
        except Exception: log.exception("Bitable mirror configuration is incomplete")

    def process_events() -> None:
        while True:
            events=db.claim_events()
            for event in events:
                event_id=event["event_id"]
                try:
                    content=json.loads(event["content_json"])
                    msg_type=event["message_type"]
                    text=content.get("text","")
                    image_bytes=None
                    if msg_type=="image":
                        image_bytes=bot.download_message_resource(content.get("message_id",event_id),content["image_key"],"image")
                        if len(image_bytes)>10_000_000: raise ValueError("Image is larger than the 10 MB limit")
                        image_mime=content.get("mime_type","image/jpeg")
                    else: image_mime="image/jpeg"
                    if msg_type not in {"text","image","post"}:
                        bot.send_text(event["sender_id"],"目前支持文字和图片消息；文件类型暂不支持。")
                        db.finish_event(event_id); continue
                    stripped=text.strip()
                    if stripped=="/help":
                        bot.send_text(event["sender_id"],"发送面经文字、图片或公开链接导入；/pending 查看待审；/answer <答案> 作答；/pause 与 /resume 控制每日推送。")
                    elif stripped=="/status":
                        with db.connect() as conn: counts=conn.execute("SELECT status,count(*) n FROM questions GROUP BY status").fetchall()
                        bot.send_text(event["sender_id"],"题库："+(", ".join(f"{r['status']}={r['n']}" for r in counts) or "暂无题目"))
                    elif stripped in {"/pause","/resume"}:
                        paused=stripped=="/pause"; db.set_state("paused","1" if paused else "0")
                        bot.send_text(event["sender_id"],"每日推送已暂停。" if paused else "每日推送已恢复。")
                    elif stripped=="/pending":
                        with db.connect() as conn: rows=conn.execute("SELECT question_id,question_text,review_reason FROM questions WHERE status='pending_review' ORDER BY created_at LIMIT 10").fetchall()
                        bot.send_text(event["sender_id"],"\n".join(f"{r['question_id']}: {r['question_text'][:100]} [{r['review_reason']}]") or "暂无待审核题目。")
                    elif stripped.startswith("/review "):
                        parts=stripped.split()
                        if len(parts)==3: ingest.review(parts[1],parts[2]); bot.send_text(event["sender_id"],"审核完成。")
                        else: bot.send_text(event["sender_id"],"用法：/review <题目ID> approve|ignore")
                    elif stripped=="/answer" or stripped.startswith("/answer "):
                        answer=stripped[len("/answer"):].strip()
                        try:
                            refs,grade=practice.record_answer_for_user(event["sender_id"],answer)
                            bot.send_text(event["sender_id"],f"已保存回答，评分 {grade.total:.0f}/100。\n{grade.feedback}\n"+"\n".join(grade.improvements))
                            if sync_worker:
                                with db.connect() as conn: attempt=conn.execute("SELECT * FROM attempts WHERE attempt_id=?",(refs["attempt_id"],)).fetchone()
                                if attempt: sync_worker.enqueue("attempt",refs["attempt_id"],dict(attempt))
                        except Exception as exc: bot.send_text(event["sender_id"],f"回答暂未处理：{type(exc).__name__}。检查是否有一道有效练习题。")
                    else:
                        imported_text=text
                        source_url=None
                        links=ingest.links_in(text)
                        if links:
                            source_url=links[0]
                            try:
                                page,final_url=asyncio.run(fetch_public_text(source_url))
                                source_url=final_url
                                imported_text=(text+"\n"+page)[:20000]
                            except Exception:
                                bot.send_text(event["sender_id"],"链接正文无法安全读取，请补发截图或粘贴文字。")
                                imported_text=text.replace(source_url,"")
                        rows=ingest.import_material(imported_text,event_id,"image" if image_bytes else "mixed" if source_url else "text",source_url,image_bytes,image_mime)
                        bot.send_text(event["sender_id"],f"导入处理完成：{len(rows)} 道题。状态："+", ".join(x["status"] for x in rows))
                        if sync_worker:
                            for item in rows:
                                if item["status"] in {"ready","pending_review"}:
                                    with db.connect() as conn:
                                        q=conn.execute("SELECT * FROM questions WHERE question_id=?",(item["question_id"],)).fetchone()
                                        sources=conn.execute("SELECT * FROM sources WHERE question_id=? ORDER BY captured_at DESC LIMIT 1",(item["question_id"],)).fetchone()
                                    if q: sync_worker.enqueue("question",q["question_id"],dict(q))
                                    if sources: sync_worker.enqueue("source",sources["source_id"],dict(sources))
                    db.finish_event(event_id)
                except Exception as exc:
                    log.exception("queued event processing failed event_id=%s",event_id)
                    try: bot.send_text(event["sender_id"],f"处理暂时失败，请检查配置后重试（{type(exc).__name__}）。")
                    except Exception: pass
                    retryable=type(exc).__name__ in {"TimeoutException","ConnectError","RuntimeError"}
                    db.finish_event(event_id,type(exc).__name__ if retryable else None)
            time.sleep(1 if events else 3)

    if not settings.allowed_open_ids:
        raise SystemExit("Configure FEISHU_ALLOWED_OPEN_IDS before starting live mode; empty allowlist denies everyone.")
    def send_daily() -> None:
        if db.get_state("paused") == "1": return
        today=datetime.now(practice.zone).date().isoformat()
        for recipient in settings.allowed_open_ids:
            try:
                sent_key=f"push:{recipient}:{today}"
                if db.get_state(sent_key)=="sent": continue
                existing=next((s for s in practice.active_sessions() if s["recipient_id"]==recipient and s["local_day"]==today),None)
                session=existing or practice.pick_daily(recipient)
                if session:
                    if session.get("status")=="scheduled":
                        try:
                            bot.send_text(recipient, f"今日面试题\n{session['question_text']}\n\n回复 /answer 加空格后填写答案。")
                            practice.mark_sent(session["session_id"])
                        except Exception:
                            practice.cancel_scheduled(session["session_id"])
                            raise
                    elif session.get("status")=="sent":
                        bot.send_text(recipient, f"今日面试题\n{session['question_text']}\n\n回复 /answer 加空格后填写答案。")
                    db.set_state(sent_key,"sent")
                else:
                    bot.send_text(recipient, "题库暂无符合条件的未答题。请先发送面经文字导入。")
                    db.set_state(sent_key,"sent")
            except Exception: log.exception("daily push failed")
    scheduler = BlockingScheduler(timezone=settings.timezone)
    hour, minute = map(int, settings.daily_push_time.split(":"))
    scheduler.add_job(send_daily, "cron", hour=hour, minute=minute, id="daily-push", coalesce=True, max_instances=1, misfire_grace_time=3600)
    threading.Thread(target=scheduler.start, daemon=True).start()
    def catch_up():
        now=datetime.now(practice.zone); hour_now=now.hour*60+now.minute; configured=hour*60+minute
        if hour_now>=configured and configured: send_daily()
    catch_up()
    threading.Thread(target=process_events, daemon=True).start()
    if sync_worker: threading.Thread(target=sync_worker.run_forever,daemon=True).start()
    log.info("Starting Feishu long connection and daily scheduler; requires self-built enterprise app and outbound internet access. Bitable mirror=%s", bool(sync_worker))
    bot.start()
