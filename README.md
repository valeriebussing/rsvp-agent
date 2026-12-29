# Whapp RSVP agent

An agentic WhatsApp RSVP assistant for multi-day events (like weddings).

The agent contacts guests, collects RSVP information conversationally, remembers what was said recently and proposes updates to guest state.

Importantly, **the LLM is not the source of truth.** My application validates those updates, applies deterministic RSVP rules, persists the resulting guest state, and follows up when information is missing.

This project is intentionally built as a small containerised demo. It uses **FastAPI, Twilio WhatsApp, Google Sheets, structured LLM outputs, Docker, and explicit application state.**

However, it is designed to **scale beyond a prototype** and to be used for actual events. Google Sheets can be replaced with PostgreSQL behind the repository layer without changing the conversation logic, and the WhatsApp integration can be switched from the Twilio Sandbox to a Meta Business number for real-life use.

The architecture keeps these external systems behind interfaces so they can be replaced without changing the core RSVP workflow.


# What it does

Removes the need for having guests fill in RSVP forms (which is highly prone to error), automates RSVP data transfer from individual forms to a database and automates chasing guests that don't respond.

The agent can collect:

- Attendance for each wedding day
- Number of plus-ones
- Food allergies / dietary requirements
- Hotel / accommodation requirements
- RSVP status
- Language of the last message (including code-switching like Hinglish)

It can also handle conversational references like "same as last time you asked."

The agent uses the guest's persisted state and recent conversation context to resolve these references rather than relying on the LLM to remember the entire conversation.

If a guest says they are not attending, the agent stops asking further questions about accommodation, food, etc. The workflow is **state-aware** and stops asking q's that are no longer relevant.


# Running the demo

[Twilio setup instructions]

Once the service is running, join the Twilio WhatsApp Sandbox. The RSVP agent will send you an initial message.

# Architecture

The LLM is responsible for understanding natural language, extracting structured information and drafting a reply in the guest's language.

The application is responsible for:

- Persisting state
- Validating model output
- Applying business rules
- Deciding which fields still need to be collected
- Updating Google Sheets
- Handling webhook retries / idempotency
- Sending the resulting message through Twilio


```mermaid
flowchart TD
    A[You] <--> B[WhatsApp]
    B <--> C[Twilio]
    C <--> D[FastAPI webhook]

    D --> E[conversation service]

    E -- Identify guest by normalised phone lookup ---> F[Load guest state from Guests Sheet]
    E --> G[load 3 recent messages from Message History log]

    F --> H[LLM]
    G --> H
    E --> H

    H --> I[Structured interpretation + draft reply]

    I --> J[Pydantic validation of structured LLM output]

    J --> K[apply RSVP rules / domain logic]

    K --> L[updated guest state]

    L --> M[update Guests Sheet]

    L --> N[append Message History log with latest mssg]

    K --> O[final reply]
    O --> C
```

## Running the extended demo

Use Python 3.12+ and uv. Run `uv lock` then `uv sync` (the supplied lockfile predates the new dependencies). Run `uv run pytest tests/unit`. Copy `.env.example` to `.env` and fill in the values. Never commit credentials. Google Sheets requires the Sheets API enabled in Google Cloud Console, a service account JSON file, and Editor access for that service account on the spreadsheet. Preserve the existing Guests and MessageHistory headers. Store phone numbers in international +countrycode format as text.

Create an OpenAI API key with API billing, and activate the Twilio WhatsApp Sandbox. Join it from your test phone. Start an HTTPS ngrok tunnel to port 8000, set PUBLIC_BASE_URL to its exact HTTPS origin, and set the Sandbox inbound webhook to POST /webhooks/inbound on that origin. Start `uv run rsvp-agent`. Delivery callbacks are configured by the sending adapter at /webhooks/status. GET /health is a liveness check only. Test with synthetic guest data. Docker: `docker compose up --build` after configuring .env and mounting secrets. Run only one demo process and preserve the data volume.

## Architecture and limitations

LLM interpretation uses OpenAI JSON mode with Pydantic validation (not strict server-side structured outputs because attendance has dynamic keys). Python applies deterministic RSVP rules and constructs factual replies; LLM drafts are never sent. English and Dutch replies use stored language preference; automatic language detection is not implemented. Unknown guests are silently ignored. The demo uses SQLite unique inbound claims and a durable outbox. Only completed claims are eligible to send. Delivered/read callbacks add assistant history; submitted messages do not. Google Sheets writes and SQLite claims cannot share a transaction; interrupted or uncertain operations require manual reconciliation. Never blindly reset a claim or retry an uncertain send.

The PostgreSQL adapter scopes guest and history records by event and commits the inbound claim, guest update, history and outbox together. One configured event per app instance is supported; automatic routing between multiple events is not implemented. PostgreSQL schema initialization is currently CREATE TABLE IF NOT EXISTS, not a versioned migration system. Seed guests using PostgresRepository.create inside a connection transaction. Production adapter and live database behavior are unverified. Outbox dispatch currently occurs after an inbound turn, not in an independent durable worker; queued items can remain pending after a crash. Free-form replies must only be sent inside the WhatsApp service window; delayed dispatch needs explicit window enforcement before production. Approved templates are separate from APP_MODE; the opt-in reminder helper is not a scheduler and requires an approved Content SID and caller-provided consent. Do not enable proactive messaging until consent, scheduling, window checks and callback tracking are implemented. The synchronous webhook may exceed Twilio timeout on slow LLM calls; production needs a durable inbound queue. Callback-before-SID-recording and uncertain external sends require reconciliation. Do not deploy this as production-ready.
