from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Settings:
    timezone: str = "Asia/Shanghai"
    daily_push_time: str = "09:00"
    database_path: str = "dailypm.sqlite3"
    dry_run: bool = True
    allowed_open_ids: frozenset[str] = frozenset()
    app_id: str | None = None
    app_secret: str | None = None
    base_app_token: str | None = None
    questions_table_id: str | None = None
    sources_table_id: str | None = None
    attempts_table_id: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_vision_model: str | None = None
    allowed_roles: tuple[str,...] = ()
    allowed_companies: tuple[str,...] = ()
    rubric_json: str = '{"version":"v1","total":100,"dimensions":{"结构化表达":25,"业务判断":30,"数据与逻辑":25,"沟通清晰度":20}}'

    @classmethod
    def from_env(cls) -> "Settings":
        time_text = os.getenv("DAILY_PUSH_TIME", "09:00")
        try:
            hour_text, minute_text = time_text.split(":", 1)
            hour, minute = int(hour_text), int(minute_text)
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError
        except ValueError as exc:
            raise ValueError("DAILY_PUSH_TIME must be HH:MM") from exc
        timezone = os.getenv("TIMEZONE", "Asia/Shanghai")
        try:
            ZoneInfo(timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {timezone}") from exc
        allowed = frozenset(x.strip() for x in os.getenv("FEISHU_ALLOWED_OPEN_IDS", "").split(",") if x.strip())
        database_path=os.getenv("DATABASE_PATH", "dailypm.sqlite3")
        if os.getenv("FEISHU_BASE_APP_TOKEN") and not all(os.getenv(k) for k in ("FEISHU_QUESTIONS_TABLE_ID","FEISHU_SOURCES_TABLE_ID","FEISHU_ATTEMPTS_TABLE_ID")):
            raise ValueError("Bitable mirror requires question, source and attempt table IDs")
        if os.getenv("LLM_VISION_MODEL") and not (os.getenv("LLM_API_KEY") and os.getenv("LLM_MODEL")):
            raise ValueError("LLM_VISION_MODEL requires LLM_API_KEY and LLM_MODEL")
        if database_path != ":memory:" and not os.path.isabs(database_path):
            database_path=os.path.abspath(database_path)
        return cls(
            timezone=timezone, daily_push_time=time_text,
            database_path=database_path,
            dry_run=os.getenv("DRY_RUN", "true").lower() in {"1", "true", "yes", "on"},
            allowed_open_ids=allowed,
            app_id=os.getenv("FEISHU_APP_ID") or None,
            app_secret=os.getenv("FEISHU_APP_SECRET") or None,
            base_app_token=os.getenv("FEISHU_BASE_APP_TOKEN") or None,
            questions_table_id=os.getenv("FEISHU_QUESTIONS_TABLE_ID") or None,
            sources_table_id=os.getenv("FEISHU_SOURCES_TABLE_ID") or None,
            attempts_table_id=os.getenv("FEISHU_ATTEMPTS_TABLE_ID") or None,
            llm_api_key=os.getenv("LLM_API_KEY") or None,
            llm_base_url=os.getenv("LLM_BASE_URL") or None,
            llm_model=os.getenv("LLM_MODEL") or None,
            llm_vision_model=os.getenv("LLM_VISION_MODEL") or None,
            allowed_roles=tuple(x.strip() for x in os.getenv("ALLOWED_ROLES","").split(",") if x.strip()),
            allowed_companies=tuple(x.strip() for x in os.getenv("ALLOWED_COMPANIES","").split(",") if x.strip()),
            rubric_json=os.getenv("RUBRIC_JSON", '{"version":"v1","total":100,"dimensions":{"结构化表达":25,"业务判断":30,"数据与逻辑":25,"沟通清晰度":20}}'),
        )

    @property
    def feishu_configured(self) -> bool:
        return bool(self.app_id and self.app_secret and self.base_app_token)
