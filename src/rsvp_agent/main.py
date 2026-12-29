"""Application factory and local CLI."""

from threading import Lock

from rsvp_agent.agent.conversation import ConversationService, load_system_prompt
from rsvp_agent.agent.llm_client import OpenAILLMClient
from rsvp_agent.api.webhook import create_app
from rsvp_agent.config import Settings
from rsvp_agent.integrations.twilio import TwilioTransport
from rsvp_agent.persistence.message_processing import SQLiteMessageProcessingStore
from rsvp_agent.persistence.outbound import SQLiteOutbox, send_pending
from rsvp_agent.rsvp_logic.event_config import EventConfig


def build_app():
    settings = Settings.load()
    event = EventConfig.model_validate_json(
        settings.event_path.read_text(encoding="utf-8")
    )
    prompt = load_system_prompt(settings.prompt_path)
    llm = OpenAILLMClient(settings.openai_key, settings.model)
    transport = TwilioTransport(settings)
    if settings.backend == "postgres":
        from rsvp_agent.persistence.postgres import (
            SCHEMA,
            PostgresOutbox,
            PostgresRepository,
        )

        outbox = PostgresOutbox(settings.database_url, event.event_id)
        with outbox.connect() as c:
            c.execute(SCHEMA)

        def process(phone, body, sid):
            with outbox.connect() as c:
                repo = PostgresRepository(c, event.event_id)
                if repo.get_by_phone(phone) is None:
                    return
                ConversationService(
                    repo, repo, llm, repo, event, prompt, outbound=repo
                ).process_message(phone, body, sid)
            send_pending(outbox, transport)

        delivery = outbox.delivery
    else:
        from rsvp_agent.integrations.google_sheets import GoogleSheetsRepository

        store = SQLiteMessageProcessingStore(settings.state_path)
        outbox = SQLiteOutbox(settings.state_path)
        repo = GoogleSheetsRepository()
        lock = Lock()  # demo: one process only, Sheets client is not thread-safe
        service = ConversationService(
            repo, repo, llm, store, event, prompt, outbound=outbox
        )

        def process(phone, body, sid):
            with lock:
                if repo.get_by_phone(phone) is None:
                    return
                service.process_message(phone, body, sid)
                send_pending(outbox, transport)

        def delivery(sid, status):
            with lock:
                outbox.delivery(sid, status, repo)

    return create_app(transport, process, delivery)


def main():
    import uvicorn

    uvicorn.run("rsvp_agent.main:build_app", factory=True, host="0.0.0.0", port=8000)
