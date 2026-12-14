from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from .config import Settings

log = logging.getLogger(__name__)


class FeishuAdapter:
    """Minimal official-SDK adapter. Never logs message content or credentials."""
    def __init__(self, settings: Settings, on_message):
        if not (settings.app_id and settings.app_secret):
            raise ValueError("FEISHU_APP_ID and FEISHU_APP_SECRET are required for live mode")
        try:
            import lark_oapi as lark
        except ImportError as exc:
            raise RuntimeError("Install the pinned lark-oapi dependency") from exc
        self.lark, self.settings, self.on_message = lark, settings, on_message


    @staticmethod
    def _flatten_post(payload: dict) -> str:
        chunks=[]
        def walk(value):
            if isinstance(value,dict):
                if value.get("tag") in {"text","a"} and value.get("text"):
                    chunks.append(str(value["text"]))
                    if value.get("href"): chunks.append(str(value["href"]))
                else:
                    for item in value.values(): walk(item)
            elif isinstance(value,list):
                for item in value: walk(item)
            elif isinstance(value,str): chunks.append(value)
        walk(payload)
        return " ".join(chunks)

    def start(self) -> None:
        lark = self.lark
        def received(event: Any) -> None:
            try:
                message = event.event.message
                sender = event.event.sender.sender_id.open_id
                if not self.settings.allowed_open_ids or sender not in self.settings.allowed_open_ids:
                    event_id=getattr(event.header,"event_id","unknown")
                    sender_hash=hashlib.sha256(str(sender).encode()).hexdigest()[:10]
                    log.warning("ignored unauthorized message event_id=%s sender_hash=%s", event_id, sender_hash); return
                if message.chat_type != "p2p":
                    log.info("ignored non-private message event_id=%s", getattr(event.header,"event_id","unknown")); return
                parsed = json.loads(message.content or "{}")
                if message.message_type == "text":
                    content={"text":parsed.get("text","")}
                elif message.message_type == "image":
                    content={"image_key":parsed.get("image_key"),"mime_type":"image/jpeg","message_id":message.message_id}
                elif message.message_type == "post":
                    content={"text":self._flatten_post(parsed)}
                else:
                    content={"text":""}
                self.on_message(sender, event.header.event_id or message.message_id, message.message_type, content)
            except Exception:
                log.exception("message event handling failed")
        handler = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(received).build()
        client = lark.ws.Client(self.settings.app_id, self.settings.app_secret, event_handler=handler, log_level=lark.LogLevel.WARNING)
        client.start()

    def download_message_resource(self, message_id: str, file_key: str, resource_type: str = "image") -> bytes:
        lark=self.lark
        client=lark.Client.builder().app_id(self.settings.app_id).app_secret(self.settings.app_secret).build()
        request=lark.im.v1.GetMessageResourceRequest.builder().message_id(message_id).file_key(file_key).type(resource_type).build()
        response=client.im.v1.message_resource.get(request)
        if not response.success():
            raise RuntimeError(f"Feishu resource download failed code={response.code} log_id={response.get_log_id()}")
        return response.file.read()

    def send_text(self, open_id: str, text: str) -> None:
        lark = self.lark
        client = lark.Client.builder().app_id(self.settings.app_id).app_secret(self.settings.app_secret).build()
        body = lark.im.v1.CreateMessageRequestBody.builder().receive_id(open_id).msg_type("text").content(json.dumps({"text":text},ensure_ascii=False)).build()
        request = lark.im.v1.CreateMessageRequest.builder().receive_id_type("open_id").request_body(body).build()
        response = client.im.v1.message.create(request)
        if not response.success():
            raise RuntimeError(f"Feishu send failed code={response.code} log_id={response.get_log_id()}")
