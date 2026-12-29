# RSVP Agent — Master implementation checklist

**Progress at creation:** 5 of 37 tasks completed.

Phases 1–4 cover the portfolio demo. Phase 5 covers production readiness and does not need to block the initial demo. Update the checkboxes as you complete each task.

## Phase 1 — Git and project setup

- [x] Extract updated application
- [x] Create feature branch
- [x] Push feature branch to GitHub
- [x] Copy updated files into repository
- [x] Verify Git status

## Phase 2 — Local code verification

- [x] Regenerate dependency lockfile (`uv lock`)
- [x] Install new dependencies (`uv sync`)
- [x] Run unit tests
- [x] Run Ruff check and formatting
- [x] Run Pyrefly type checking
- [x] Resolve any errors
- [ ] Refactor multilingual deterministic replies and add tests
- [ ] Review code changes and check for credentials or personal data
- [ ] Commit and push changes
- [ ] Verify GitHub Actions

## Phase 3 — External service configuration

- [ ] Create OpenAI API key and configure API billing
- [ ] Configure existing Google Sheets credentials
- [ ] Create Twilio account and activate WhatsApp Sandbox
- [ ] Update local `.env` using `.env.example`
- [ ] Run live Google Sheets integration tests
- [ ] Test live OpenAI integration

## Phase 4 — End-to-end demo testing

- [ ] Run FastAPI application locally
- [ ] Connect application through ngrok
- [ ] Configure Twilio webhook and delivery callback URLs
- [ ] Test an actual WhatsApp RSVP conversation
- [ ] Verify RSVP persistence in Google Sheets
- [ ] Verify delivery tracking and duplicate-message handling
- [ ] Build Docker image
- [ ] Test containerized application
- [ ] Update README with verified demo instructions

## Phase 5 — Production readiness

- [ ] Test PostgreSQL persistence and transactions
- [ ] Complete versioned database migrations
- [ ] Implement durable outbound workers and recovery
- [ ] Complete automatic language detection
- [ ] Complete reminder scheduling, consent and service-window enforcement
- [ ] Run production integration and concurrency tests
- [ ] Review and merge feature branch into main

## Next commands

Run from the `rsvp_agent` repository on `feat/complete-rsvp-demo`:

```bash
uv lock
uv sync
uv run pytest tests/unit -v
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
```

Resolve failures and review changes before committing. Do not commit credentials, `.env`, service account keys, or personal guest data. Live external integrations and production readiness still require verification.
