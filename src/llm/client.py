"""The one place that talks to the LLM provider (Gemini Interactions API over REST). Key stays server-side
(GEMINI_API_KEY in .env). The LLM parses, explains and converses; it never produces a number shown in the plan."""
import os
import time

import requests
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

MODELS = ("gemini-helium", "gemini-3.5-flash-lite")  # the second is used once the first one's daily limit is used up
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
WAITS = (1, 3)  # seconds before each retry of a temporary failure
REST = 3600  # seconds before a used-up model is tried again


class LLMError(Exception):
    """Any LLM failure. Callers keep the last plan and show a clear message."""


class DailyLimit(LLMError):
    pass


class Client:
    def __init__(self, models=MODELS):
        load_dotenv()
        self.models, self.used_up = models, {}

    def _call(self, system: str, user: str, timeout: float = 30, **extra) -> str:
        for m in self.models:
            if time.monotonic() < self.used_up.get(m, 0):
                continue
            try:
                return self._ask(m, system, user, timeout, **extra)
            except DailyLimit:
                self.used_up[m] = time.monotonic() + REST
        raise DailyLimit("The AI service's daily limit is used up.")

    def _ask(self, model: str, system: str, user: str, timeout: float, **extra) -> str:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise LLMError("The AI service is not configured (no API key on the server).")
        body = {"model": model, "system_instruction": system, "input": user, "store": False,
                "generation_config": {"thinking_level": "low", "max_output_tokens": 8192}, **extra}
        for wait in (*WAITS, None):
            try:
                r = requests.post(URL, json=body, timeout=timeout,
                                  headers={"x-goog-api-key": api_key, "Api-Revision": "2026-05-20"})
            except requests.Timeout as e:
                raise LLMError("The AI service took too long to answer. Try again.") from e
            except requests.RequestException as e:
                raise LLMError("Could not reach the AI service.") from e
            try:
                data = r.json()
            except ValueError:
                data = {}
            if isinstance(data, list):  # some errors (e.g. an invalid key) arrive wrapped in a list
                data = data[0] if data else {}
            error = data.get("error") or {}
            code = error.get("code")
            used_up = code == "quota_exceeded" or "per day" in str(error.get("message"))
            temporary = (r.status_code == 429 and not used_up) or r.status_code >= 500
            if not temporary or wait is None:
                break
            time.sleep(wait)
        if r.status_code in (401, 403) or "API key" in str(error.get("message")):  # invalid key: 400 in practice
            raise LLMError("The AI service is not configured (the API key was not accepted).")
        if used_up:
            raise DailyLimit("The AI service's daily limit is used up.")
        if r.status_code == 429:
            raise LLMError("The AI service is busy. Try again in a minute.")
        if not r.ok or code:
            raise LLMError(f"The AI service returned an error ({r.status_code}).")
        text = "".join(c.get("text", "") for s in data.get("steps") or [] if s.get("type") == "model_output"
                       for c in s.get("content") or [] if c.get("type") == "text").strip()
        if not text:
            raise LLMError("The AI service returned an empty answer.")
        return text

    def structured(self, system: str, user: str, schema: type[BaseModel], timeout: float = 30) -> BaseModel:
        text = self._call(system, user, timeout, response_format={"type": "text", "mime_type": "application/json",
                                                                  "schema": schema.model_json_schema()})
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError("The AI service returned an unreadable answer.") from e

    def text(self, system: str, user: str, timeout: float = 30) -> str:
        return self._call(system, user, timeout)
