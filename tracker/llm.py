"""The only file that talks to an AI model. Swap it to use another provider."""

import hashlib
import json
import os
import re
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Protocol

from dotenv import load_dotenv
from pydantic import BaseModel, BeforeValidator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
MODEL = os.getenv("TRACKER_MODEL", "gemini-3.5-flash-lite")
THINKING = os.getenv("TRACKER_THINKING", "high")
RETRY = {429, 500, 502, 503, 504}
TRIES = 10  # About six minutes. A busy free model can take that long to come back.


def plain_number(value):
    """Models sometimes write "1,100", "11%" or "N/A" where a number belongs."""
    if not isinstance(value, str):
        return value
    text = value.replace(",", "").replace("−", "-").strip().rstrip("%").strip()
    return text if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", text) else None


Number = Annotated[Decimal | None, BeforeValidator(plain_number)]


class AIError(RuntimeError):
    pass


class LimitReached(AIError):
    """The free daily limit is used up. Finished answers are saved."""


class Usage(BaseModel):
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0

    def add(self, other: "Usage") -> None:
        self.calls += other.calls
        self.tokens_in += other.tokens_in
        self.tokens_out += other.tokens_out
        self.seconds = round(self.seconds + other.seconds, 2)


class AI(Protocol):
    usage: Usage

    def ask[T: BaseModel](self, rules: str, content: str, shape: type[T]) -> T: ...


class Gemini:
    """Asks Gemini for an answer in a fixed shape, and saves every answer on disk.

    Several threads may share one client. The lock keeps the per-minute limit and the
    usage count right.
    """

    def __init__(
        self,
        model: str = MODEL,
        cache: Path = ROOT / ".cache" / "ai",
        per_minute: float = float(os.getenv("GEMINI_REQUESTS_PER_MINUTE", "10")),
        thinking: str = THINKING,
        client=None,
        sleep=time.sleep,
    ):
        if client is None:
            from google import genai
            from google.genai import types

            key = os.getenv("GEMINI_API_KEY")
            if not key:
                raise AIError("GEMINI_API_KEY is not set. See .env.example.")
            options = types.HttpOptions(timeout=120_000)
            client = genai.Client(api_key=key, http_options=options)
        self.client, self.model, self.cache = client, model, cache
        self.thinking = thinking
        self.usage = Usage()
        self._gap, self._next, self._sleep = 60 / per_minute, float("-inf"), sleep
        self._lock = threading.Lock()

    def ask[T: BaseModel](self, rules: str, content: str, shape: type[T]) -> T:
        schema = shape.model_json_schema()
        parts = (self.model, self.thinking, rules, content, json.dumps(schema))
        name = hashlib.sha256("\0".join(parts).encode()).hexdigest()
        path = self.cache / f"{name}.json"
        if path.exists():
            saved = json.loads(path.read_text("utf-8"))
            with self._lock:
                self.usage.add(Usage(**saved["usage"]))
            return shape.model_validate(saved["data"])

        config = {
            "system_instruction": rules,
            "temperature": 0,
            "thinking_config": {"thinking_level": self.thinking},
            "response_mime_type": "application/json",
            "response_json_schema": schema,
        }
        started = time.monotonic()
        for last in (False, True):  # A broken answer gets one more try.
            response = self._send(content, config)
            try:
                data = shape.model_validate_json(response.text or "")
                break
            except ValidationError as error:
                if last:
                    raise AIError(f"The answer has the wrong shape: {error}") from error
        meta = response.usage_metadata
        usage = Usage(
            calls=1,
            tokens_in=meta.prompt_token_count or 0,
            tokens_out=(meta.candidates_token_count or 0)
            + (meta.thoughts_token_count or 0),
            seconds=round(time.monotonic() - started, 2),
        )
        with self._lock:
            self.usage.add(usage)
        path.parent.mkdir(parents=True, exist_ok=True)
        saved = {"data": data.model_dump(mode="json"), "usage": usage.model_dump()}
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(saved), "utf-8")
        temporary.replace(path)  # A crash can't leave half an answer behind.
        return data

    def _send(self, content: str, config: dict):
        problem = ""
        for attempt in range(TRIES):
            with self._lock:  # Book the next free slot, then wait outside the lock.
                now = time.monotonic()
                slot = max(now, self._next)
                self._next = slot + self._gap
            self._sleep(slot - now)
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=content, config=config
                )
            except Exception as error:
                details = f"{error} {getattr(error, 'details', '')}"
                if getattr(error, "code", None) not in RETRY:
                    raise AIError(f"Gemini refused the request: {error}") from error
                if "perday" in details.lower():
                    raise LimitReached(
                        "Today's free Gemini limit is used up. Finished answers are "
                        "saved, so run the same command again tomorrow."
                    ) from None
                asked = re.search(r"retryDelay\W+(\d+(?:\.\d+)?)s", details)
                self._sleep(
                    min(float(asked[1]) + 1, 60) if asked else min(2.0**attempt * 2, 60)
                )
                problem = str(error)[:200]
        raise AIError(f"Gemini didn't answer after {TRIES} tries: {problem}")
