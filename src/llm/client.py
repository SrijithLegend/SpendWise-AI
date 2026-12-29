"""The one place that talks to the LLM provider. Key stays server-side (.env or `ant auth login`).
The LLM parses, explains and converses; it never produces a number shown in the plan."""
import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"  # re-runs a refused request on a fallback model


class LLMError(Exception):
    """Any LLM failure. Callers keep the last plan and show a clear message."""


class Client:
    def __init__(self):
        load_dotenv()
        self._sdk = None

    @property
    def sdk(self):
        if self._sdk is None:
            self._sdk = anthropic.Anthropic()
        return self._sdk

    def _call(self, fn, **kw):
        try:
            r = fn(model=MODEL, max_tokens=4096, output_config={"effort": "low"},
                   betas=[FALLBACK_BETA], fallbacks="default", **kw)
        except anthropic.AuthenticationError as e:
            raise LLMError("The AI service is not configured (no valid API key on the server).") from e
        except anthropic.RateLimitError as e:
            raise LLMError("The AI service is busy. Try again in a minute.") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"The AI service returned an error ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Could not reach the AI service.") from e
        except anthropic.AnthropicError as e:
            raise LLMError("The AI service is not configured on the server.") from e
        except TypeError as e:  # the SDK raises TypeError when no credentials exist at all
            if "authentication" not in str(e):
                raise
            raise LLMError("The AI service is not configured (no API key or sign-in on the server).") from e
        if r.stop_reason == "refusal":
            raise LLMError("The AI service declined this request.")
        return r

    def structured(self, system: str, user: str, schema: type[BaseModel]) -> BaseModel:
        r = self._call(self.sdk.beta.messages.parse, system=system, output_format=schema,
                       messages=[{"role": "user", "content": user}])
        if r.parsed_output is None:
            raise LLMError("The AI service returned an unreadable answer.")
        return r.parsed_output

    def text(self, system: str, user: str) -> str:
        r = self._call(self.sdk.beta.messages.create, system=system,
                       messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in r.content if b.type == "text").strip()
