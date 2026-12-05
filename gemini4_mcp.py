"""MCP server that lets Claude Desktop (or any MCP client) ask Gemini 4 models."""
import os
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("gemini4")
_client = None


def _get_client():
    # Created lazily so a missing key shows up as a readable tool error, not "server disconnected".
    global _client
    if _client is None:
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            raise ToolError(
                "GEMINI_API_KEY is not set. Add it under \"env\" in claude_desktop_config.json "
                "(get a key at https://aistudio.google.com/api-keys)."
            )
        from google import genai

        _client = genai.Client()
    return _client


def _friendly_error(e, model: str) -> str:
    """Turn a Gemini API error into a short message that says what to do next."""
    msg = e.message or ""
    if e.code == 429 and "free_tier" in msg and "limit: 0" in msg:
        hint = f"{model} is not available on the free tier. Enable billing for your API key's project at https://aistudio.google.com/api-keys, or use gemini-4-hydrogen."
    elif e.code == 429:
        hint = "Rate limit or quota reached. Wait a minute and try again, or check usage at https://ai.dev/rate-limit."
    elif e.code in (500, 503):
        hint = f"{model} is overloaded right now. Try again in a few minutes, or try another model."
    elif e.code == 404:
        hint = f"Model '{model}' was not found. It may be renamed or not yet available to your key."
    elif e.code in (401, 403) or "API key" in msg:
        hint = "Your API key was rejected. Check GEMINI_API_KEY in claude_desktop_config.json."
    else:
        hint = msg.split("\n")[0] or "Unknown error."
    return f"Gemini error {e.code}: {hint}"


@mcp.tool()
def ask_gemini(
    prompt: str,
    model: Literal["gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon"] = "gemini-4-hydrogen",
    thinking_level: Literal["low", "medium", "high", "xhigh"] = "high",
    system: str | None = None,
) -> str:
    """Send a prompt to a Gemini 4 model and return its text answer.

    Hydrogen = fast everyday tasks, Neon = harder coding/analysis, Carbon = hardest problems.
    Carbon caps thinking at 'high'; 'xhigh' is lowered to 'high' for it.
    """
    if model == "gemini-4-carbon" and thinking_level == "xhigh":
        thinking_level = "high"
    # Gemini 4 ignores temperature/top_p, so none are sent.
    client = _get_client()
    from google.genai import errors

    try:
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config={"thinking_config": {"thinking_level": thinking_level}, "system_instruction": system},
        )
    except errors.APIError as e:
        # ToolError passes the message to the user; other exceptions show only a generic error.
        raise ToolError(_friendly_error(e, model)) from e
    if resp.text:
        return resp.text
    if resp.candidates:
        return f"(no text returned; finish reason: {resp.candidates[0].finish_reason})"
    feedback = getattr(resp, "prompt_feedback", None)
    return f"(prompt was blocked by Gemini: {feedback})"


def main():
    mcp.run()  # stdio transport, which Claude Desktop expects


if __name__ == "__main__":
    main()