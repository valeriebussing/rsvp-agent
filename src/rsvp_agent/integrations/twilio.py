"""Twilio transport and signature validation."""

import json
import re


def normalize_phone(value: str) -> str:
    value = value.removeprefix("whatsapp:").strip()
    value = re.sub(r"[ ()-]", "", value)
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", value):
        raise ValueError("Expected international E.164 phone number")
    return value


class TwilioTransport:
    def __init__(self, settings, client=None):
        from twilio.request_validator import RequestValidator

        self.validator = RequestValidator(settings.auth_token)
        if client is None:
            from twilio.rest import Client

            client = Client(settings.account_sid, settings.auth_token)
        self.client = client
        self.settings = settings

    def verify(self, path, form, signature):
        return self.validator.validate(self.settings.public_url + path, form, signature)

    def send(self, phone, body=None, content_sid=None, variables=None):
        args = {
            "from_": self.settings.sender,
            "to": "whatsapp:" + normalize_phone(phone),
            "status_callback": self.settings.public_url + "/webhooks/status",
        }
        if content_sid:
            args.update(
                content_sid=content_sid, content_variables=json.dumps(variables or {})
            )
        elif body:
            args["body"] = body
        else:
            raise ValueError("Missing message content")
        return self.client.messages.create(**args).sid
