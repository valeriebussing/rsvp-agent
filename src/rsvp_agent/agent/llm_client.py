"""OpenAI adapter. Dynamic attendance keys use JSON mode and local validation."""

import json

from rsvp_agent.agent.schemas import LLMResponse


class OpenAILLMClient:
    def __init__(self, api_key: str, model: str, client=None):
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, timeout=30, max_retries=1)
        self.client = client
        self.model = model

    def interpret(self, system_prompt: str, context: dict) -> LLMResponse:
        response = self.client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                    + "\nReturn JSON only. proposed_update.clear_fields may list plus_ones or food_allergies only when explicitly withdrawn; null means no change.",
                },
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        )
        choice = response.choices[0]
        if (
            choice.finish_reason != "stop"
            or not choice.message.content
            or getattr(choice.message, "refusal", None)
        ):
            raise ValueError("Incomplete or refused LLM response")
        return LLMResponse.model_validate_json(choice.message.content)
