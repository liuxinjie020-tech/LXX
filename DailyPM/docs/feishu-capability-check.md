# Feishu capability check (V0.1)

Checked against Feishu Open Platform primary documentation on 2026-12-11. This is a documentation review, not a live tenant test.

## Confirmed from official docs

- Feishu Python server SDK supports event subscription over a persistent WebSocket connection; an HTTP callback endpoint is an alternative.
- Current event documentation says long connections support self-built enterprise apps, require outbound public network access, allow up to 50 app connections, and event handlers should complete in 3 seconds.
- Message receive event shown by the official SDK is `im.message.receive_v1` and can be registered through `EventDispatcherHandler`.
- Bitable create-record endpoint supports custom apps and store apps; documented scopes include adding records and viewing/editing/managing Bitable Base. Correct fields must already exist in the target table.

## References

- [Python SDK: handle events](https://open.feishu.cn/document/server-side-sdk/python--sdk/handle-events)
- [Bitable: create a record](https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-record/create)
- [Event subscription overview](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/event-subscription-guide)

## Must be verified in the user's tenant

- The app is a self-built enterprise app and this tenant allows its installation and bot use.
- Exact receive-message, send-message, image-resource and Bitable scopes currently available to this app and whether tenant admin approval is needed.
- `open_id` allowlist retrieval and private chat behavior.
- Python SDK pinned in this repository remains current and its generated API method names work against the actual installed version.
- Bitable table schema, field types, record limits, rate limits, create/update strategy and permissions.
- Whether the chosen LLM accepts image input; the configured SDK resource download and selected provider vision model require live verification.

## Additional reviewed capabilities

- Message APIs include downloading message resources by `message_id` and `file_key`, and downloading image resources by `image_key`. API availability is subject to resource ownership and app scopes; user tenant behavior must be tested.
- Send-message API requires the bot to be available to the target user and appropriate send scope. Feishu documents errors for unavailable users, missing bot capability, permission denial and rate limits; the app must be published/installed and user included in its availability range.
- The current code persists incoming events to a local SQLite queue and processes them outside the event callback. This reduces event timeout risk but one daemon process and one SQLite volume are assumed.

## Current code coverage boundary

The event receiver, image resource download, text sender and Bitable list/create adapters are wired to SDK calls but have not been tested using real credentials. The Bitable mirror is optional and local SQLite remains authoritative. No real app permissions, image downloads, model image inputs or table writes are claimed as validated.

## User action needed for an end-to-end run

Follow [acceptance-checklist.md](acceptance-checklist.md) to create/install a self-built app, subscribe to events, enable bot messaging and Bitable scopes, prepare the three tables, and populate `.env` locally. Never send app secrets or model keys in chat. Once running, send only synthetic interview content. Share sanitized error text if the console reports missing scopes or table fields.
