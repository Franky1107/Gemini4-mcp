from types import SimpleNamespace

import pytest

import gemini4_mcp


class FakeModels:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def generate_content(self, **kw):
        self.calls.append(kw)
        return self.resp


def use_fake(monkeypatch, resp):
    models = FakeModels(resp)
    monkeypatch.setattr(gemini4_mcp, "_client", SimpleNamespace(models=models))
    return models


def test_returns_text_and_sends_thinking_level(monkeypatch):
    models = use_fake(monkeypatch, SimpleNamespace(text="hi", candidates=[]))
    assert gemini4_mcp.ask_gemini("q", model="gemini-4-neon", thinking_level="xhigh") == "hi"
    assert models.calls[0]["config"]["thinking_config"] == {"thinking_level": "xhigh"}


def test_carbon_xhigh_is_lowered(monkeypatch):
    models = use_fake(monkeypatch, SimpleNamespace(text="ok", candidates=[]))
    gemini4_mcp.ask_gemini("q", model="gemini-4-carbon", thinking_level="xhigh")
    assert models.calls[0]["config"]["thinking_config"] == {"thinking_level": "high"}


def test_blocked_prompt_does_not_crash(monkeypatch):
    use_fake(monkeypatch, SimpleNamespace(text=None, candidates=[], prompt_feedback="SAFETY"))
    assert "blocked" in gemini4_mcp.ask_gemini("q")


def test_missing_key_gives_clear_error(monkeypatch):
    monkeypatch.setattr(gemini4_mcp, "_client", None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(gemini4_mcp.ToolError, match="GEMINI_API_KEY"):
        gemini4_mcp.ask_gemini("q")



@pytest.mark.parametrize(
    "code, message, expected",
    [
        (429, "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, model: gemini-4-neon", "not available on the free tier"),
        (429, "Resource has been exhausted", "Rate limit"),
        (503, "This model is currently experiencing high demand.", "overloaded"),
        (404, "models/gemini-4-x is not found", "was not found"),
        (400, "API key not valid. Please pass a valid API key.", "API key was rejected"),
        (400, "Invalid thinking level\nmore details", "Invalid thinking level"),
    ],
)
def test_api_errors_become_friendly(monkeypatch, code, message, expected):
    from google.genai import errors

    class Boom:
        def generate_content(self, **kw):
            raise errors.APIError(code, {"error": {"message": message, "status": "X"}})

    monkeypatch.setattr(gemini4_mcp, "_client", SimpleNamespace(models=Boom()))
    with pytest.raises(gemini4_mcp.ToolError, match=f"Gemini error {code}: .*{expected}"):
        gemini4_mcp.ask_gemini("q", model="gemini-4-neon")