"""Provider layer for vision LLM calls. One function, `complete()`, so runners
stay provider-neutral. Implemented: Anthropic (Claude), OpenAI (GPT, Responses
API). Gemini slots in as a further `_complete_<provider>` with the same return type.

Credentials:
  anthropic  ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile
  openai     OPENAI_API_KEY
  gemini     GEMINI_API_KEY (Google AI Studio; the Gemini API must be enabled in its Cloud project)
  openrouter OPENROUTER_API_KEY (model ids like "google/gemini-4-neon"; cost is reported by OpenRouter)
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field

# USD per 1M tokens (input, output, cached input). Standard tier.
# Anthropic: pricing as of 2026-11. OpenAI: developers.openai.com/api/docs/pricing, read 2026-12-09.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-2": (8.00, 40.00, 0.20),
    "gpt-6.2-astra": (8.00, 40.00, 0.40),
    "gpt-6.2-sol": (2.00, 10.00, 0.10),
    "gpt-6-astra": (10.00, 50.00, 1.00),
    "gpt-6.1-sol": (2.00, 10.00, 0.10),
    "gpt-6.1-terra": (1.00, 5.00, 0.05),
    "gpt-6-luna": (0.10, 0.50, 0.01),
    # Google: aistudio.google.com/docs/pricing, read 2026-12-09 (output price includes thinking)
    "gemini-4-neon": (3.00, 15.00, 0.15),
    "gemini-4-carbon": (4.00, 20.00, 0.20),
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
    "gemini-helium": (1.50, 7.50, 0.075),  # released 2026-12-18; read on OpenRouter 2026-12-20
}
# OpenAI bills prompts above 272K input tokens at long-context rates.
OPENAI_LONG_CONTEXT = 272_000
OPENAI_LONG_PRICES = {
    "gpt-6.2-astra": (16.00, 60.00, 0.80),
    "gpt-6.2-sol": (4.00, 15.00, 0.20),
    "gpt-6-astra": (20.00, 75.00, 2.00),
    "gpt-6.1-sol": (4.00, 15.00, 0.20),
    "gpt-6.1-terra": (2.00, 7.50, 0.10),
    "gpt-6-luna": (0.20, 0.75, 0.02),
}


class FatalLLMError(RuntimeError):
    """Credentials / model id problems: abort the whole run instead of logging failures."""


class Stopped(Exception):
    """A run was cancelled by its caller or ran past its deadline (checked before every model call).
    Like FatalLLMError it must pass through handlers that forgive a single failed call."""

    def __init__(self, cancelled: bool):
        super().__init__("cancelled" if cancelled else "deadline exceeded")
        self.cancelled = cancelled


def preflight(provider: str, model: str) -> str:
    """Cheap check that credentials work and the model id exists (no tokens billed)."""
    if provider == "anthropic":
        return _preflight_anthropic(model)
    if provider == "openai":
        return _preflight_openai(model)
    if provider == "gemini":
        return _preflight_gemini(model)
    if provider == "openrouter":
        return _preflight_openrouter(model)
    raise FatalLLMError(f"provider {provider!r} not implemented yet")


def _preflight_anthropic(model: str) -> str:
    import anthropic

    try:
        info = anthropic.Anthropic().models.retrieve(model)
    except anthropic.AuthenticationError as e:
        raise FatalLLMError("Anthropic credentials missing or invalid: run `ant auth login` "
                            "or set ANTHROPIC_API_KEY") from e
    except anthropic.NotFoundError as e:
        raise FatalLLMError(f"unknown model id {model!r}") from e
    except anthropic.APIConnectionError as e:
        raise FatalLLMError(f"cannot reach the Anthropic API: {e}") from e
    except TypeError as e:  # SDK raises this when no credential source is configured at all
        raise FatalLLMError("Anthropic credentials missing: run `ant auth login` or set ANTHROPIC_API_KEY") from e
    return info.display_name


def _preflight_openai(model: str) -> str:
    import openai

    try:
        info = openai.OpenAI().models.retrieve(model)
    except openai.AuthenticationError as e:
        raise FatalLLMError("OpenAI API key invalid: check OPENAI_API_KEY") from e
    except openai.NotFoundError as e:
        raise FatalLLMError(f"unknown or inaccessible model id {model!r}") from e
    except openai.APIConnectionError as e:
        raise FatalLLMError(f"cannot reach the OpenAI API: {e}") from e
    except openai.OpenAIError as e:  # raised at client construction when no key is set
        raise FatalLLMError(f"OpenAI credentials missing: set OPENAI_API_KEY ({e})") from e
    if model not in PRICES:
        print(f"warning: no price on file for {model!r}; cost will be logged as 0")
    return info.id


def _gemini_client():
    import os

    from google import genai

    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise FatalLLMError("Gemini credentials missing: set GEMINI_API_KEY")
    return genai.Client(api_key=key, http_options={"timeout": 1_800_000})


def _preflight_gemini(model: str) -> str:
    from google.genai import errors

    try:
        client = _gemini_client()  # keep a reference: the SDK closes an unreferenced client
        info = client.models.get(model=model)
    except errors.ClientError as e:
        msg = str(e) + json.dumps(e.details, default=str) if e.details is not None else str(e)
        if "SERVICE_DISABLED" in msg or "has not been used in project" in msg:
            raise FatalLLMError("the Gemini API is not enabled in the Cloud project of this key: enable "
                                "'Generative Language API' for that project, wait a few minutes, retry") from e
        if "API_KEY_SERVICE_BLOCKED" in msg:
            raise FatalLLMError("this API key is restricted and may not call the Gemini API: allow "
                                "'Generative Language API' in the key's API restrictions") from e
        if e.code in (401, 403):
            raise FatalLLMError(f"Gemini API key rejected ({e.code})") from e
        if e.code == 404:
            raise FatalLLMError(f"unknown model id {model!r}") from e
        raise FatalLLMError(f"Gemini preflight failed: {msg[:300]}") from e
    if model not in PRICES:
        print(f"warning: no price on file for {model!r}; cost will be logged as 0")
    return getattr(info, "display_name", None) or model


@dataclass
class LLMResult:
    text: str
    model: str  # model that actually served the request (may differ after a fallback)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    stop_reason: str | None = None
    meta: dict = field(default_factory=dict)


class CallTimeout(RuntimeError):
    """One attempt ran past complete()'s time_limit (transient: retried like a dropped stream)."""


def _within(fn, args: tuple, seconds: float):
    """fn(*args), given up after `seconds` of wall-clock time. The attempt runs in a daemon thread:
    one that hangs is left behind (it ends at the provider's own timeout or with the process) and
    never holds up the exit. Seen 2026-12-17: small clef questions to Terra whose stream stayed open
    10-25 minutes with no answer, which the per-read timeout does not catch."""
    import queue
    import threading
    box: queue.Queue = queue.Queue(maxsize=1)

    def run():
        try:
            box.put((True, fn(*args)))
        except BaseException as e:  # noqa: BLE001 - handed to the caller as it is
            box.put((False, e))
    threading.Thread(target=run, daemon=True, name="llm-call").start()
    try:
        ok, val = box.get(timeout=seconds)
    except queue.Empty:
        raise CallTimeout(f"no answer within {seconds:.0f} s") from None
    if ok:
        return val
    raise val


def complete(provider: str, model: str, system: str, images: list[tuple[str, bytes]], prompt: str,
             effort: str = "high", max_tokens: int = 128000, retries: int = 4,
             time_limit: float | None = None) -> LLMResult:
    """time_limit: seconds of wall-clock time per attempt (None: only the providers' own timeouts);
    an attempt past it is abandoned and asked again, like a dropped stream. For small questions
    (arbiter, clef) whose answer takes seconds."""
    fn = {"anthropic": _complete_anthropic, "openai": _complete_openai, "gemini": _complete_gemini,
          "openrouter": _complete_openrouter}.get(provider)
    if fn is None:
        raise NotImplementedError(provider)
    # Transient server errors (overload, 5xx, rate limits, dropped streams) are retried with
    # backoff; the SDKs do not retry errors that arrive in the middle of a stream.
    delay = 5.0
    args = (model, system, images, prompt, effort, max_tokens)
    for attempt in range(retries + 1):
        try:
            return _within(fn, args, time_limit) if time_limit else fn(*args)
        except FatalLLMError:
            raise
        except Exception as e:  # noqa: BLE001 - classified below
            if attempt == retries or not _transient(e):
                raise
            time.sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")


def _out_of_budget(e: Exception) -> bool:
    """A key's spend limit or the account's quota is reached (seen 2026-12-17 as a stream error
    without a status code, which _transient would otherwise retry)."""
    msg = str(e).lower()
    return (getattr(e, "code", None) == "insufficient_quota" or "spend limit" in msg
            or "insufficient_quota" in msg or "exceeded your current quota" in msg)


def _transient(e: Exception) -> bool:
    name = type(e).__name__
    if name in ("RateLimitError", "InternalServerError", "APIConnectionError", "APITimeoutError",
                "OverloadedError", "ServiceUnavailableError"):
        return True
    if name == "APIError" or name.endswith("APIStatusError"):
        status = getattr(e, "status_code", None)
        msg = str(e).lower()
        return status is None or status >= 500 or status == 429 or "overloaded" in msg or "try again" in msg
    if isinstance(e, CallTimeout):
        return True
    # OpenAI SDK: the stream ended without its final event (connection dropped mid-answer)
    if isinstance(e, RuntimeError) and "response.completed" in str(e):
        return True
    return False


def _cost(model: str, inp: int, out: int, cache_read: int, cache_write: int) -> float:
    """inp = uncached input tokens."""
    table = OPENAI_LONG_PRICES if model in OPENAI_LONG_PRICES and inp + cache_read > OPENAI_LONG_CONTEXT else PRICES
    pin, pout, pcache = table.get(model, (0.0, 0.0, 0.0))
    return (inp * pin + out * pout + cache_read * pcache + cache_write * pin * 1.25) / 1e6


def _complete_anthropic(model, system, images, prompt, effort, max_tokens) -> LLMResult:
    import anthropic

    client = anthropic.Anthropic()
    content: list[dict] = []
    for i, (mt, data) in enumerate(images, start=1):
        content.append({"type": "text", "text": f"Page {i}:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": mt,
                                                    "data": base64.standard_b64encode(data).decode()}})
    content.append({"type": "text", "text": prompt})

    # Long outputs (a full score) -> stream; server-side fallback in case of a refusal.
    try:
        return _stream_anthropic(client, model, system, content, effort, max_tokens)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as e:
        raise FatalLLMError(str(e)) from e


def _stream_anthropic(client, model, system, content, effort, max_tokens) -> LLMResult:
    with client.beta.messages.stream(
        model=model,
        max_tokens=max_tokens,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": effort},
        system=system,
        messages=[{"role": "user", "content": content}],
    ) as stream:
        msg = stream.get_final_message()

    text = "".join(b.text for b in msg.content if b.type == "text")
    u = msg.usage
    inp = u.input_tokens or 0
    out = u.output_tokens or 0
    cr = getattr(u, "cache_read_input_tokens", 0) or 0
    cw = getattr(u, "cache_creation_input_tokens", 0) or 0
    fallback = any(getattr(b, "type", "") == "fallback" for b in msg.content)
    return LLMResult(
        text=text, model=msg.model, input_tokens=inp, output_tokens=out, cache_read_tokens=cr,
        cache_write_tokens=cw, cost_usd=_cost(msg.model, inp, out, cr, cw), stop_reason=msg.stop_reason,
        meta={"request_id": getattr(msg, "_request_id", None), "fallback_used": fallback,
              "refusal": msg.stop_reason == "refusal"},
    )


def _complete_openai(model, system, images, prompt, effort, max_tokens) -> LLMResult:
    import openai

    # a stream that stops sending must not hang the run: in run 2026-12-15_v27-dev two calls waited
    # over 40 min with open connections and no data. 300 s without a byte ends the call (and the
    # client's retries start it again); a whole call may take up to 30 min.
    client = openai.OpenAI(timeout=openai.Timeout(1800, connect=30, read=300), max_retries=2)
    content: list[dict] = []
    for i, (mt, data) in enumerate(images, start=1):
        content.append({"type": "input_text", "text": f"Page {i}:"})
        # "original": no server-side downscaling; we already cap the long edge ourselves,
        # so every provider sees the same pixels.
        content.append({"type": "input_image", "detail": "original",
                        "image_url": f"data:{mt};base64,{base64.standard_b64encode(data).decode()}"})
    content.append({"type": "input_text", "text": prompt})
    try:
        # stream: a full score plus reasoning can take many minutes
        with client.responses.stream(
            model=model,
            instructions=system,
            input=[{"role": "user", "content": content}],
            reasoning={"effort": effort},
            max_output_tokens=max_tokens,
            store=False,  # sheet music stays out of OpenAI's stored responses
        ) as stream:
            resp = stream.get_final_response()
    except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as e:
        raise FatalLLMError(str(e)) from e
    except openai.APIError as e:
        if _out_of_budget(e):  # every further call fails the same way: stop the run, do not retry
            raise FatalLLMError(f"OpenAI budget exhausted (key spend limit or quota): {e}") from e
        raise

    u = resp.usage
    total_in = u.input_tokens if u else 0
    cached = (u.input_tokens_details.cached_tokens or 0) if u and u.input_tokens_details else 0
    out = u.output_tokens if u else 0
    reasoning = (u.output_tokens_details.reasoning_tokens or 0) if u and u.output_tokens_details else 0
    stop = resp.status
    if resp.status == "incomplete" and resp.incomplete_details is not None:
        stop = {"max_output_tokens": "max_tokens"}.get(resp.incomplete_details.reason, resp.incomplete_details.reason)
    return LLMResult(
        text=resp.output_text or "", model=resp.model, input_tokens=total_in - cached, output_tokens=out,
        cache_read_tokens=cached, cost_usd=_cost(model, total_in - cached, out, cached, 0), stop_reason=stop,
        meta={"response_id": resp.id, "reasoning_tokens": reasoning, "refusal": stop == "content_filter"},
    )


GEMINI_INLINE_LIMIT = 15_000_000  # request limit is 20 MB incl. base64; larger image sets go via the File API


def _complete_gemini(model, system, images, prompt, effort, max_tokens) -> LLMResult:
    import os
    import tempfile

    from google.genai import _interactions_errors as ierr

    client = _gemini_client()
    inline = sum(len(b) for _, b in images) * 4 / 3 < GEMINI_INLINE_LIMIT
    parts: list[dict] = []
    tmp = []
    try:
        for i, (mt, data) in enumerate(images, start=1):
            parts.append({"type": "text", "text": f"Page {i}:"})
            if inline:
                parts.append({"type": "image", "mime_type": mt,
                              "data": base64.standard_b64encode(data).decode()})
            else:
                f = tempfile.NamedTemporaryFile(suffix=".jpg" if mt == "image/jpeg" else ".png", delete=False)
                f.write(data)
                f.close()
                tmp.append(f.name)
                up = client.files.upload(file=f.name)
                parts.append({"type": "image", "uri": up.uri, "mime_type": up.mime_type or mt})
        parts.append({"type": "text", "text": prompt})
        body = {"model": model, "input": parts,
                "generation_config": {"thinking_level": effort, "max_output_tokens": max_tokens}}
        if system:
            body["system_instruction"] = system
        try:
            # non-streaming: the SDK resumes long decodes across continuation hops and sums usage
            it = client.interactions.create(**body)
        except (ierr.AuthenticationError, ierr.PermissionDeniedError, ierr.NotFoundError,
                ierr.BadRequestError) as e:
            raise FatalLLMError(str(e)[:500]) from e
    finally:
        for name in tmp:
            os.unlink(name)

    u = it.usage
    total_in = (u.total_input_tokens or 0) if u else 0
    cached = (u.total_cached_tokens or 0) if u else 0
    thought = (u.total_thought_tokens or 0) if u else 0
    out = ((u.total_output_tokens or 0) if u else 0) + thought  # thinking is billed as output
    status = str(getattr(it, "status", "") or "")
    stop = {"incomplete": "max_tokens"}.get(status, status)
    return LLMResult(
        text=getattr(it, "output_text", None) or "", model=str(getattr(it, "model", None) or model),
        input_tokens=total_in - cached, output_tokens=out, cache_read_tokens=cached,
        cost_usd=_cost(model, total_in - cached, out, cached, 0), stop_reason=stop,
        meta={"interaction_id": getattr(it, "id", None), "reasoning_tokens": thought,
              "refusal": status == "failed"},
    )


OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _openrouter_client():
    import os

    import openai

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise FatalLLMError("OpenRouter credentials missing: set OPENROUTER_API_KEY")
    return openai.OpenAI(base_url=OPENROUTER_URL, api_key=key, timeout=1800)


def _preflight_openrouter(model: str) -> str:
    import os
    import urllib.error
    import urllib.request

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise FatalLLMError("OpenRouter credentials missing: set OPENROUTER_API_KEY")
    if not key.startswith("sk-or-"):
        raise FatalLLMError("OPENROUTER_API_KEY does not look like an OpenRouter key (expected 'sk-or-...')")
    try:
        req = urllib.request.Request(f"{OPENROUTER_URL}/key", headers={"Authorization": f"Bearer {key}"})
        info = json.load(urllib.request.urlopen(req, timeout=30)).get("data", {})
        models = json.load(urllib.request.urlopen(f"{OPENROUTER_URL}/models", timeout=30))["data"]
    except urllib.error.HTTPError as e:
        raise FatalLLMError(f"OpenRouter rejected the key ({e.code})") from e
    except urllib.error.URLError as e:
        raise FatalLLMError(f"cannot reach OpenRouter: {e}") from e
    m = next((x for x in models if x["id"] == model), None)
    if m is None:
        raise FatalLLMError(f"unknown OpenRouter model id {model!r}")
    if "image" not in (m.get("architecture", {}).get("input_modalities") or []):
        raise FatalLLMError(f"{model} does not accept images")
    left = info.get("limit_remaining")
    return f"{m.get('name', model)} (credit left: {left if left is not None else 'no limit set'})"


OPENROUTER_OPENAI_DETAIL = "original"


def _complete_openrouter(model, system, images, prompt, effort, max_tokens) -> LLMResult:
    import openai

    client = _openrouter_client()
    content: list[dict] = []
    for i, (mt, data) in enumerate(images, start=1):
        content.append({"type": "text", "text": f"Page {i}:"})
        url = {"url": f"data:{mt};base64,{base64.standard_b64encode(data).decode()}"}
        if model.startswith("openai/"):
            # as on the direct path: no server-side downscaling (the default "auto" shrinks large
            # images, and small print such as dots and flags is what the reading depends on)
            url["detail"] = OPENROUTER_OPENAI_DETAIL
        content.append({"type": "image_url", "image_url": url})
    content.append({"type": "text", "text": prompt})
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    if "gemini" in model:
        max_tokens = min(max_tokens, 65_536)  # Gemini's synchronous output cap (incl. thinking)
    text, usage, served, finish = [], None, model, None
    try:
        stream = client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens, stream=True,
            stream_options={"include_usage": True},
            extra_body={"reasoning": {"effort": effort}, "usage": {"include": True}},
        )
        for chunk in stream:
            served = getattr(chunk, "model", None) or served
            if chunk.choices:
                d = chunk.choices[0].delta
                if d is not None and d.content:
                    text.append(d.content)
                finish = chunk.choices[0].finish_reason or finish
            if getattr(chunk, "usage", None):
                usage = chunk.usage
    except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as e:
        raise FatalLLMError(str(e)[:500]) from e
    total_in = getattr(usage, "prompt_tokens", 0) or 0
    out = getattr(usage, "completion_tokens", 0) or 0
    det = getattr(usage, "prompt_tokens_details", None)
    cached = (getattr(det, "cached_tokens", 0) or 0) if det else 0
    odet = getattr(usage, "completion_tokens_details", None)
    reasoning = (getattr(odet, "reasoning_tokens", 0) or 0) if odet else 0
    extra = getattr(usage, "model_extra", None) or {}
    cost = extra.get("cost")
    if cost is None:  # fall back to our own price table
        cost = _cost(model.split("/")[-1], total_in - cached, out, cached, 0)
    stop = {"length": "max_tokens", "content_filter": "refusal"}.get(finish, finish or "")
    return LLMResult(
        text="".join(text), model=served, input_tokens=total_in - cached, output_tokens=out,
        cache_read_tokens=cached, cost_usd=float(cost), stop_reason=stop,
        meta={"reasoning_tokens": reasoning, "cost_source": "openrouter" if "cost" in extra else "price_table",
              "refusal": finish == "content_filter"},
    )
