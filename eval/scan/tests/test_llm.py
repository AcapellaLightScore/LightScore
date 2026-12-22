"""Provider adapters, tested against fake SDK clients (no network, no cost)."""

from types import SimpleNamespace as NS

import pytest

from scaneval import llm


def test_openai_cost_tiers():
    assert llm._cost("gpt-6-astra", 100_000, 20_000, 0, 0) == pytest.approx(2.0)
    assert llm._cost("gpt-6-astra", 300_000, 20_000, 0, 0) == pytest.approx(7.5)  # long-context rates
    assert llm._cost("unknown-model", 1000, 1000, 0, 0) == 0.0


class _FakeStream:
    def __init__(self, resp):
        self.resp = resp

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_response(self):
        return self.resp


def test_openai_adapter_builds_request_and_reads_usage(monkeypatch):
    import openai

    captured = {}
    resp = NS(
        id="resp_1", model="gpt-6-astra", status="completed", incomplete_details=None,
        output_text="```scoretext\nPARTS: S=Soprano\nm1 | S: C4/1\n```",
        usage=NS(input_tokens=12_000, output_tokens=3_000,
                 input_tokens_details=NS(cached_tokens=2_000), output_tokens_details=NS(reasoning_tokens=1_000)),
    )

    class FakeClient:
        def __init__(self, *a, **k):
            self.responses = NS(stream=self._stream)

        def _stream(self, **kw):
            captured.update(kw)
            return _FakeStream(resp)

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    res = llm.complete("openai", "gpt-6-astra", "SYS", [("image/png", b"\x89PNG")], "go", effort="high")

    content = captured["input"][0]["content"]
    assert captured["instructions"] == "SYS" and captured["reasoning"] == {"effort": "high"}
    assert captured["store"] is False
    assert content[1]["type"] == "input_image" and content[1]["detail"] == "original"
    assert content[1]["image_url"].startswith("data:image/png;base64,")
    assert content[-1] == {"type": "input_text", "text": "go"}
    assert res.input_tokens == 10_000 and res.cache_read_tokens == 2_000 and res.output_tokens == 3_000
    assert res.cost_usd == pytest.approx((10_000 * 10 + 2_000 * 1 + 3_000 * 50) / 1e6)
    assert res.stop_reason == "completed" and res.meta["reasoning_tokens"] == 1_000


def test_openai_truncation_maps_to_max_tokens(monkeypatch):
    import openai

    resp = NS(id="r", model="gpt-6-astra", status="incomplete", incomplete_details=NS(reason="max_output_tokens"),
              output_text="partial", usage=NS(input_tokens=1, output_tokens=1, input_tokens_details=None,
                                               output_tokens_details=None))

    class FakeClient:
        def __init__(self, *a, **k):
            self.responses = NS(stream=lambda **kw: _FakeStream(resp))

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    assert llm.complete("openai", "gpt-6-astra", "s", [], "p").stop_reason == "max_tokens"


def test_transient_errors_are_retried(monkeypatch):
    calls = {"n": 0}

    class Overloaded(Exception):
        pass

    Overloaded.__name__ = "APIError"

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise Overloaded("Our servers are currently overloaded. Please try again later.")
        return "ok"

    monkeypatch.setattr(llm, "_complete_openai", flaky)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.complete("openai", "m", "s", [], "p") == "ok" and calls["n"] == 3


def test_fatal_errors_are_not_retried(monkeypatch):
    def fatal(*a, **k):
        raise llm.FatalLLMError("bad key")

    monkeypatch.setattr(llm, "_complete_openai", fatal)
    with pytest.raises(llm.FatalLLMError):
        llm.complete("openai", "m", "s", [], "p")


def test_non_transient_errors_are_raised_immediately(monkeypatch):
    calls = {"n": 0}

    def bad(*a, **k):
        calls["n"] += 1
        raise ValueError("bug")

    monkeypatch.setattr(llm, "_complete_openai", bad)
    with pytest.raises(ValueError):
        llm.complete("openai", "m", "s", [], "p")
    assert calls["n"] == 1


def test_gemini_adapter_builds_request_and_reads_usage(monkeypatch):
    captured = {}
    it = NS(id="int_1", model="gemini-4-neon", status="completed", output_text="```scoretext\nm1 | S: R\n```",
            usage=NS(total_input_tokens=10_000, total_cached_tokens=1_000, total_output_tokens=2_000,
                     total_thought_tokens=3_000))

    class FakeClient:
        def __init__(self):
            self.interactions = NS(create=lambda **kw: captured.update(kw) or it)

    monkeypatch.setattr(llm, "_gemini_client", FakeClient)
    res = llm.complete("gemini", "gemini-4-neon", "SYS", [("image/png", b"\x89PNG")], "go", effort="high")
    assert captured["system_instruction"] == "SYS"
    assert captured["generation_config"]["thinking_level"] == "high"
    img = captured["input"][1]
    assert img["type"] == "image" and img["mime_type"] == "image/png" and "data" in img
    assert captured["input"][-1] == {"type": "text", "text": "go"}
    assert res.input_tokens == 9_000 and res.cache_read_tokens == 1_000 and res.output_tokens == 5_000
    assert res.cost_usd == pytest.approx((9_000 * 3 + 1_000 * 0.15 + 5_000 * 15) / 1e6)
    assert res.meta["reasoning_tokens"] == 3_000 and res.stop_reason == "completed"


def test_openrouter_adapter_uses_reported_cost(monkeypatch):
    captured = {}
    usage = NS(prompt_tokens=10_000, completion_tokens=4_000,
               prompt_tokens_details=NS(cached_tokens=0), completion_tokens_details=NS(reasoning_tokens=3_000),
               model_extra={"cost": 0.123})
    chunks = [NS(model="google/gemini-4-neon", usage=None, choices=[NS(delta=NS(content="```scoretext\n"), finish_reason=None)]),
              NS(model="google/gemini-4-neon", usage=None, choices=[NS(delta=NS(content="m1 | S: R\n```"), finish_reason="stop")]),
              NS(model="google/gemini-4-neon", usage=usage, choices=[])]

    class FakeClient:
        def __init__(self):
            self.chat = NS(completions=NS(create=lambda **kw: captured.update(kw) or iter(chunks)))

    monkeypatch.setattr(llm, "_openrouter_client", FakeClient)
    res = llm.complete("openrouter", "google/gemini-4-neon", "SYS", [("image/png", b"x")], "go", effort="high")
    assert captured["messages"][0] == {"role": "system", "content": "SYS"}
    assert captured["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert captured["extra_body"]["reasoning"] == {"effort": "high"} and captured["max_tokens"] == 65_536
    assert res.text.endswith("```") and res.cost_usd == 0.123 and res.meta["cost_source"] == "openrouter"
    assert res.stop_reason == "stop" and res.meta["reasoning_tokens"] == 3_000


def test_dropped_openai_stream_is_transient():
    assert llm._transient(RuntimeError("Didn't receive a `response.completed` event."))
    assert not llm._transient(RuntimeError("something else"))


def test_a_spent_openai_key_stops_the_run(monkeypatch):
    import openai

    class Broken:
        def __enter__(self):  # as the SDK raises it mid-stream (no status code)
            e = openai.APIError.__new__(openai.APIError)
            Exception.__init__(e, "Your API key has reached its configured spend limit.")
            raise e

        def __exit__(self, *a):
            return False

    class FakeClient:
        def __init__(self, *a, **k):
            self.responses = NS(stream=lambda **kw: Broken())

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    monkeypatch.setattr(llm.time, "sleep", lambda s: pytest.fail("a spent key must not be retried"))
    with pytest.raises(llm.FatalLLMError, match="budget"):
        llm.complete("openai", "gpt-6.1-terra", "s", [], "p")
    assert not llm._out_of_budget(RuntimeError("overloaded, try again"))


def test_a_hung_call_is_given_up_after_the_time_limit_and_asked_again(monkeypatch):
    import threading
    release = threading.Event()
    calls = {"n": 0}

    def sometimes_hangs(*a):
        calls["n"] += 1
        if calls["n"] == 1:
            release.wait(5)  # the stream that never answers
            return llm.LLMResult(text="late", model="m")
        return llm.LLMResult(text="ok", model="m")
    monkeypatch.setattr(llm, "_complete_openai", sometimes_hangs)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    t = __import__("time").monotonic()
    res = llm.complete("openai", "gpt-6.1-terra", "s", [], "p", time_limit=0.2)
    release.set()
    assert res.text == "ok" and calls["n"] == 2 and __import__("time").monotonic() - t < 2


def test_the_time_limit_passes_errors_and_gives_up_after_the_retries(monkeypatch):
    import threading
    hang = threading.Event()
    monkeypatch.setattr(llm, "_complete_openai", lambda *a: hang.wait(5))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    with pytest.raises(llm.CallTimeout):
        llm.complete("openai", "gpt-6.1-terra", "s", [], "p", time_limit=0.05, retries=1)
    hang.set()

    def fatal(*a):
        raise llm.FatalLLMError("bad key")
    monkeypatch.setattr(llm, "_complete_openai", fatal)
    with pytest.raises(llm.FatalLLMError):
        llm.complete("openai", "gpt-6.1-terra", "s", [], "p", time_limit=1)
