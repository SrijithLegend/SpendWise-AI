"""The one place that talks to the LLM provider (Groq chat completions over REST). Key stays server-side
(GROQ_API_KEY in .env). The LLM parses, explains and converses; it never produces a number shown in the plan."""
import os
import time

import requests
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")  # limits are per model, so the second takes over when the first is limited
URL = "https://api.groq.com/openai/v1/chat/completions"
WAITS = (1, 3)  # seconds before each retry of a temporary failure
MAX_TOKENS = 4096  # the free tier allows 8,000 tokens a minute, prompt and answer together
PLAIN = {0x202F: " ", 0xA0: " ", 0x2011: "-"}  # GPT-OSS writes narrow spaces and unbreakable hyphens
MINUTE, HOUR = 60, 3600  # seconds a limited model rests when the service does not say, or when its day is used up


class LLMError(Exception):
    """Any LLM failure. Callers keep the last plan and show a clear message."""


class Limited(LLMError):
    """This model has reached a limit; `rest` is how many seconds to leave it alone."""
    def __init__(self, message: str, rest: float):
        super().__init__(message)
        self.rest = rest


class Client:
    def __init__(self, models=MODELS):
        load_dotenv()
        self.models, self.resting = models, {}  # model -> (time it may be tried again, why)

    def _call(self, system: str, user: str, timeout: float = 30, **extra) -> str:
        for m in self.models:
            if time.monotonic() < self.resting.get(m, (0, ""))[0]:
                continue
            try:
                return self._ask(m, system, user, timeout, **extra)
            except Limited as e:
                self.resting[m] = time.monotonic() + e.rest, str(e)
        raise LLMError(min(self.resting[m] for m in self.models)[1])  # the reason that ends soonest

    def _ask(self, model: str, system: str, user: str, timeout: float, **extra) -> str:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise LLMError("The AI service is not configured (no API key on the server).")
        body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "reasoning_effort": "low", "max_completion_tokens": MAX_TOKENS, **extra}
        for wait in (*WAITS, None):
            try:
                r = requests.post(URL, json=body, timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})
            except requests.Timeout as e:
                raise LLMError("The AI service took too long to answer. Try again.") from e
            except requests.RequestException as e:
                if wait is None:
                    raise LLMError("Could not reach the AI service.") from e
                time.sleep(wait)
                continue
            if r.status_code < 500 or wait is None:
                break
            time.sleep(wait)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code in (401, 403):
            raise LLMError("The AI service is not configured (the API key was not accepted).")
        if r.status_code == 429:
            if "per day" in str(data.get("error")):
                raise Limited("The AI service's daily limit is used up.", HOUR)
            try:
                rest = float(r.headers.get("retry-after"))
            except (TypeError, ValueError):
                rest = MINUTE
            raise Limited("The AI service is busy. Try again in a minute.", rest)
        if not r.ok:
            raise LLMError(f"The AI service returned an error ({r.status_code}).")
        text = ((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").translate(PLAIN).replace("**", "").strip()
        if not text:
            raise LLMError("The AI service returned an empty answer.")
        return text

    def structured(self, system: str, user: str, schema: type[BaseModel], timeout: float = 30) -> BaseModel:
        text = self._call(system, user, timeout, response_format={"type": "json_schema", "json_schema": {
            "name": schema.__name__, "strict": True, "schema": schema.model_json_schema()}})
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError("The AI service returned an unreadable answer.") from e

    def text(self, system: str, user: str, timeout: float = 30) -> str:
        return self._call(system, user, timeout)
