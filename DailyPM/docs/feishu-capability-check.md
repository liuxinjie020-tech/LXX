# Feishu capability check (V0.1)

Checked against Feishu Open Platform primary documentation and the official Python SDK package page on 2026-12-14. This is a documentation review, not a live tenant test. This repository pins `lark-oapi==1.4.20`; that exact SDK version has not been installed or exercised in a tenant.

## Confirmed from official docs

- The Python server SDK supports persistent WebSocket event connections. The host needs outbound access to the public internet; a public callback URL is not needed for this mode. The current event docs limit the long-connection setup to self-built enterprise apps.
- Event type `im.message.receive_v1` is registered with `EventDispatcherHandler`. Callbacks should finish within 3 seconds. The code therefore persists events to a local queue before doing model or API work. Run only one active bot instance because multiple clients for one app do not each receive every event.
- The current Message FAQ names `im:message.p2p_msg:readonly` for private messages sent to a bot. It notes the older `im:message.p2p_msg` scope is no longer accepted for new applications. The receive event delivers only scenarios covered by the app's granted scopes.
- The send-message API supports custom apps. App-identity permissions include `im:message:send_as_bot` or the broader `im:message`. The app must enable bot capability, release the version, and include the recipient in the bot's availability range.
- Bitable create-record supports custom apps and lists scopes for adding records or viewing/commenting/editing/managing a Base. This app also lists existing records for idempotency, so it needs both read and write access to its configured Base. Tables and fields must be created by the user first.
- The official `lark-oapi` package page lists version 1.9.0 as the latest release on 2026-12-14 and supports Python 3.8+. This project still pins version 1.4.20; the pin is behind current and its generated API compatibility must be checked before deployment.

## References

- [Python SDK: handle events](https://open.feishu.cn/document/server-side-sdk/python--sdk/handle-events)
- [Receive events through websocket](https://open.feishu.cn/document/ukTMukTMukTM/uYDNxYjL2QTM24iN0EjN/event-subscription-configure-)
- [Message API FAQ and private bot message permission](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/guide/faq)
- [Send message API and app bot scopes](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/create?lang=en-US)
- [Bitable: create a record](https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-record/create)
- [Official Python SDK on PyPI](https://pypi.org/project/lark-oapi/)

## Must be verified in the user's tenant

- The app is a self-built enterprise app and the tenant allows its installation and bot use.
- Whether the app console currently offers the scopes above, what exact scope is required for image resource download, and whether administrator approval is required. Avoid broad message-reading scopes unless the console requires them.
- The app's message visibility, `open_id` allowlist, availability range, and private chat behavior.
- Whether upgrading from the repository's old `1.4.20` pin to current `1.9.0` preserves every generated method used here. Install the SDK and run adapter checks before enabling a tenant.
- Bitable table schema, field types, record limits, rate limits, and permissions.
- Whether the selected LLM accepts image input and what data retention applies; real image downloads and vision processing are unverified.

## Current code coverage boundary

The event receiver, image resource download, text sender, and Bitable list/create adapters are wired to SDK calls but have not been tested with real credentials. The Bitable mirror is optional; local SQLite remains authoritative. No real app permissions, image downloads, model image inputs, or table writes are claimed as validated. Python dependencies are not installed in the current computer environment, so this project has not been run here.

## User action needed for an end-to-end run

Follow [acceptance-checklist.md](acceptance-checklist.md) to create/install a self-built app, subscribe to events, enable bot messaging and Bitable scopes, prepare the three tables, and populate `.env` locally. Never send app secrets or model keys in chat. Once running, send only synthetic interview content. Share sanitized error text if the console reports missing scopes or table fields.
