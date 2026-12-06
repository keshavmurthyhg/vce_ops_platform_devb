"""
debug_studio/module/llm_client.py
Wraps the Anthropic API call that does root-cause analysis and proposes a
fix. Reads credentials the standard way (ANTHROPIC_API_KEY / ant auth login /
etc.) via a bare anthropic.Anthropic() client — no key is stored or handled
by this module directly.
"""

import json

import anthropic

MODEL = "claude-opus-4-8"

_FIX_SCHEMA = {
    "type": "object",
    "properties": {
        "root_cause": {
            "type": "string",
            "description": "One to three sentences identifying the root cause of the issue.",
        },
        "explanation": {
            "type": "string",
            "description": "Longer explanation of why this happens and how the fix addresses it.",
        },
        "fixed_files": {
            "type": "array",
            "description": "Full replacement content for each file that needs to change. Empty if no confident fix is possible.",
            "items": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Workspace-relative path, matching one of the provided context files exactly.",
                    },
                    "content": {
                        "type": "string",
                        "description": "The complete new file content.",
                    },
                },
                "required": ["path", "content"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["root_cause", "explanation", "fixed_files"],
    "additionalProperties": False,
}

_SYSTEM_PROMPT = (
    "You are a senior software engineer doing root-cause analysis and bug "
    "fixing on an existing codebase. You are given one or more source files "
    "and a description of a problem (an error message, traceback, or "
    "symptom). Identify the root cause, explain it clearly, and produce a "
    "fix.\n\n"
    "Rules:\n"
    "- Only change what is needed to fix the described problem.\n"
    "- Preserve existing code style, formatting, and unrelated logic.\n"
    "- Return each changed file as its COMPLETE new content, not a diff or snippet.\n"
    "- Do not include files that don't need to change.\n"
    "- If you cannot determine a confident fix from the given context, explain "
    "in `explanation` what additional information or files would be needed, "
    "and return an empty fixed_files list."
)


class LLMConfigError(RuntimeError):
    """No usable Anthropic credentials are configured."""


def analyze_and_fix(*, issue_description: str, files: list[dict]) -> dict:
    """files: [{"path": str, "content": str}, ...] context sent to the model.
    Returns {"root_cause": str, "explanation": str, "fixed_files": [...]}."""
    context_blocks = "\n\n".join(
        f"### File: {f['path']}\n```\n{f['content']}\n```" for f in files
    )
    user_message = f"Problem description:\n{issue_description}\n\nRelevant source files:\n\n{context_blocks}"

    try:
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=MODEL,
            max_tokens=8192,
            system=_SYSTEM_PROMPT,
            output_config={"format": {"type": "json_schema", "schema": _FIX_SCHEMA}},
            messages=[{"role": "user", "content": user_message}],
        )
    except anthropic.AuthenticationError as e:
        raise LLMConfigError(
            "No Anthropic API credentials found. Set ANTHROPIC_API_KEY in .env "
            "(see .env.example) or run `ant auth login`."
        ) from e
    except TypeError as e:
        # The SDK raises a plain TypeError (not an AuthenticationError) when it
        # can't resolve any credential at all before ever making a request.
        if "authentication method" in str(e).lower():
            raise LLMConfigError(
                "No Anthropic API credentials found. Set ANTHROPIC_API_KEY in .env "
                "(see .env.example) or run `ant auth login`."
            ) from e
        raise

    if response.stop_reason == "refusal":
        raise RuntimeError("The model declined to analyze this request.")

    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        raise RuntimeError("Model returned no text content.")

    return json.loads(text)
