"""Signed inbound and delivery callbacks."""

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from rsvp_agent.integrations.twilio import normalize_phone
from rsvp_agent.persistence.message_processing import MessageAlreadyClaimedError


def create_app(transport, process, delivery):
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    async def verified(request):
        form = await request.form()
        if not transport.verify(
            request.url.path, form, request.headers.get("X-Twilio-Signature", "")
        ):
            raise HTTPException(403, "Invalid signature")
        return form

    @app.post("/webhooks/inbound")
    async def inbound(request: Request):
        form = await verified(request)
        try:
            phone = normalize_phone(str(form["From"]))
            sid = str(form["MessageSid"])
            body = str(form["Body"])
        except (KeyError, ValueError):
            raise HTTPException(400, "Invalid inbound message")
        if not body.strip():
            return Response("<Response/>", media_type="application/xml")
        try:
            await run_in_threadpool(process, phone, body, sid)
        except MessageAlreadyClaimedError:
            pass
        return Response("<Response/>", media_type="application/xml")

    @app.post("/webhooks/status")
    async def status(request: Request):
        form = await verified(request)
        try:
            await run_in_threadpool(
                delivery, str(form["MessageSid"]), str(form["MessageStatus"])
            )
        except KeyError:
            raise HTTPException(400, "Invalid callback")
        except LookupError:
            raise HTTPException(503, "Outbound SID not recorded yet")
        return Response(status_code=204)

    return app
