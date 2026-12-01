"""Tool-calling spike (Milestone 0, Section 4.5). Owner: Person C.

Bind one dummy tool get_weather(city: str) -> str to get_chat_model() with
.bind_tools(...), ask "What's the weather in Kuala Lumpur?", and print whether the
response contains a tool call with correct arguments. Then run a tiny LangGraph
agent with that tool end to end. If tool calling fails, report the exact error and
use the JSON fallback ({"tool": ..., "args": ...} validated by Pydantic)."""

from __future__ import annotations


def main() -> None:
    raise NotImplementedError("owner: C")


if __name__ == "__main__":
    main()
