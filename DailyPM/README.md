# DailyPM

DailyPM is an open-source, self-hosted Feishu bot for collecting interview questions into your own Bitable, practicing one question per day, and recording an AI-assisted review.

**Project status:** early V0.1 implementation. The synthetic test suite is provided; this computer has Python 3.9 and no project dependencies, so tests and Docker build have not been run here. Feishu SDK calls, image/model integration, and Bitable field behavior still require dependency installation and tenant end-to-end validation. Do not treat this project as deployed.

## What works in this version

- SQLite persistence for local queue, questions, sources, sessions, and attempts.
- Text import with a conservative heuristic parser or optional OpenAI-compatible text extraction.
- Low-confidence review queue, exact deduplication and near-duplicate review candidates.
- Daily selection by date and timezone, one answer per session, answer persistence before grading, and retryable grading state.
- Local demonstration mode, Feishu SDK long-connection receiver and text sender, and a Bitable mirror adapter.
- Private-chat allowlist enforcement, URL validation helper, `.env` exclusions, and synthetic tests.

The default parser and grader are explicitly demo-grade. Live mode uses an inbound SQLite queue, text/image event processing, public-link extraction guarded against private-network targets, daily per-user scheduling, one-answer sessions, and optional idempotent mirror jobs for three Bitable tables. Real Feishu SDK calls, tenant permissions, Bitable field mappings and vision provider behavior still require live testing.

## Requirements

- Python 3.11 or newer for local usage.
- A self-built Feishu enterprise app for SDK long connection. Feishu documentation currently says long connection supports self-built enterprise apps; the running host needs outbound internet access.
- Optional model API credentials for extraction and grading. Configure a vision model explicitly to process images; without it, images are rejected clearly.
- Docker and Docker Compose are optional deployment paths.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[test]'
cp .env.example .env
# Optional: set DATABASE_PATH=./dailypm.sqlite3 for local execution
export DATABASE_PATH=./dailypm.sqlite3

dailypm demo
dailypm status
pytest
```

The demo uses synthetic questions and a deterministic fallback score. It makes no network calls and does not contact Feishu or an LLM.

## Feishu setup (live message path)

1. Create a **self-built enterprise app** in Feishu Open Platform and enable its bot capability.
2. Configure the message receive event `im.message.receive_v1` and select long-connection event subscription.
3. Add only the permissions required by the current flow. The current Feishu FAQ names `im:message.p2p_msg:readonly` for private-message events. For app bot sends, the API lists `im:message:send_as_bot` or broader `im:message`. Image resource download may require an additional read scope. Check the current console descriptions and tenant review requirements before enabling permissions.
4. Install/publish the app for your account according to the tenant's app policy.
5. Set `FEISHU_APP_ID`, `FEISHU_APP_SECRET`, and your own `FEISHU_ALLOWED_OPEN_IDS` in `.env`. Empty allowlist authorizes nobody.
6. Start `dailypm run` and verify private text/image messages and scheduling using synthetic content.

Long connection removes the need for a public callback URL, but requires public outbound network access and currently only supports self-built enterprise apps. Feishu requires event processing quickly (documented 3-second handling window); events are durably queued in local SQLite and processed in the background. The queue and scheduler assume one replica.

## Bitable configuration

Set `FEISHU_BASE_APP_TOKEN` and all three table IDs in `.env`. The optional mirror worker writes Questions, Sources, and Attempts records using the configured table IDs. It expects text field names matching the data model and uses stable IDs to avoid duplicate inserts; it does not create or delete tables/fields. Review those fields and permissions before connecting. SQLite remains authoritative; keep both stores backed up.

## Model and privacy

Set `LLM_API_KEY`, `LLM_MODEL`, and optionally `LLM_BASE_URL` to enable OpenAI-compatible extraction and rubric grading. Set `LLM_VISION_MODEL` only if the provider model supports image input; without that setting, images are rejected with an explicit message. Set `ALLOWED_ROLES` and `ALLOWED_COMPANIES` as comma-separated filters. Set `RUBRIC_JSON` to a JSON rubric with a `version`, `total`, and `dimensions` map of dimension names to maximum points. Read the provider's current data-retention terms before sending interview material. Credentials stay in environment variables; never commit `.env`. The implementation does not send telemetry to maintainers. Local SQLite may contain source excerpts and answers; protect its volume and configure backup/deletion policies.

## Docker

```bash
cp .env.example .env
# Edit .env and set DATABASE_PATH=/data/dailypm.sqlite3
# Build and run:
docker compose up --build -d
```

The local SQLite database is stored in the named `dailypm-data` volume. Back it up before upgrades. The image starts the bot listener and a basic single-instance daily scheduler. Startup performs a best-effort same-day catch-up after the configured time; multiple replicas and guaranteed exactly-once catch-up are not supported. Validate a real tenant and restart behavior before relying on it.

## Commands and current limitations

- `dailypm demo`: run a local synthetic import / practice flow. `dailypm run`: run the local-time daily scheduler and Feishu listener.
- `dailypm status`: show local counts and configuration readiness.
- `dailypm run`: start Feishu long connection; current message handling supports text and image imports, links, `/help`, `/status`, `/pending`, `/review <id> approve|ignore`, `/answer <text>`, `/pause`, and `/resume`.

Current live-path gaps: the image resource download SDK call and Vision model must be verified against the installed SDK/provider; Bitable mirror requires pre-created tables and exact field names, and keeps retries separate from the local source of truth; daily catch-up is best-effort and single-instance only. There is no interactive card UX or file attachment parsing. Data deletion is available through the local maintenance command; it must be run after stopping the bot. The live answer command uses `/answer ...`; without an LLM the deterministic demo grader is used.

## Data deletion

Stop the service, back up the database if appropriate, and run `DATABASE_PATH=/path/to/dailypm.sqlite3 python -m dailypm.maintenance --delete-user-id <open_id>` to remove a user's attempts, sessions, inbound-event content, and questions/sources with no other remaining sources. This command uses the local app database. Also delete corresponding records from the user's Bitable manually; the mirror is not authoritative and the command does not delete remote rows.

## Development

```bash
pip install -e '.[test]'
pytest
```

See [PRD.md](PRD.md) for requirements and [AGENTS.md](AGENTS.md) for implementation rules. Real tenant validation must be distinguished from fake/local tests. No production deployment has been performed.

## License

MIT License. Confirm ownership and attribution requirements before publishing under a personal or organization GitHub account.

**Daily scheduler caveat:** APScheduler uses the configured timezone and local single-instance SQLite. Startup attempts same-day catch-up; multiple replicas and guaranteed exactly-once behavior are not supported. Keep one replica and validate restart behavior before relying on it.

The Feishu console setup and local `.env` checklist is in [docs/acceptance-checklist.md](docs/acceptance-checklist.md). Keep secrets on your machine; if an integration fails, share only sanitized error text.
