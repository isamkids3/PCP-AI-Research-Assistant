"""Tool-calling spike (Milestone 0, Section 4.5). Owner: Person C.

Binds one dummy tool get_weather(city: str) -> str, asks about Kuala Lumpur, and
checks whether the response contains a tool call with the right arguments. Then
runs a minimal LangGraph agent with that tool end to end and prints every message.

core/llm.py is Person A's and may still be a stub, so the ChatOpenAI model is
built directly here from .streamlit/secrets.toml (read with tomllib, the stdlib
TOML parser) — this script is the only place allowed to bypass core.llm.

Run with: python scripts/spike_tools.py
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import langchain_core
import langchain_openai
import langgraph
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

SECRETS_PATH = Path(__file__).resolve().parent.parent / ".streamlit" / "secrets.toml"
EXPECTED_CITY = "Kuala Lumpur"


def load_secrets() -> dict:
    """Read .streamlit/secrets.toml with tomllib (stdlib, Python 3.11+)."""
    if not SECRETS_PATH.exists():
        raise SystemExit(f"Missing {SECRETS_PATH} — copy secrets.example.toml and fill it in.")
    with open(SECRETS_PATH, "rb") as f:
        return tomllib.load(f)


@tool
def get_weather(city: str) -> str:
    """Dummy tool for the spike: returns a canned weather string."""
    return f"Sunny, 32°C in {city}"


def build_model(secrets: dict) -> langchain_openai.ChatOpenAI:
    """Build the ChatOpenAI model directly from secrets (spike only)."""
    return langchain_openai.ChatOpenAI(
        base_url=secrets["LLM_BASE_URL"],
        api_key=secrets["LLM_API_KEY"],
        model=secrets["LLM_MODEL"],
        temperature=0,
        timeout=120,
        max_retries=2,
    )


def step_1_tool_call(model: langchain_openai.ChatOpenAI) -> bool:
    """Bind the dummy tool and check the reply contains a tool call."""
    print("\n--- Step 1: bind_tools + single completion ---")
    bound = model.bind_tools([get_weather])
    response = bound.invoke("What's the weather in Kuala Lumpur?")
    print(f"reply: {response.content!r}")
    tool_calls = response.tool_calls or []
    print(f"tool_calls: {tool_calls}")
    ok = any(
        call["name"] == "get_weather" and call["args"].get("city") == EXPECTED_CITY
        for call in tool_calls
    )
    print(f"TOOL CALLING WORKS: {'YES' if ok else 'NO'}")
    return ok


def step_2_agent(model: langchain_openai.ChatOpenAI) -> None:
    """Run the smallest possible LangGraph agent (model node + ToolNode loop) end to end.

    We build the tool loop by hand instead of langgraph.prebuilt.create_react_agent:
    that helper is deprecated since LangGraph 1.0 (moved to the `langchain` package,
    which is not on the project's allow-list).
    """
    print("\n--- Step 2: minimal LangGraph agent (StateGraph + ToolNode) ---")
    tools = [get_weather]
    tool_node = ToolNode(tools)
    bound_model = model.bind_tools(tools)

    def call_model(state: MessagesState) -> dict:
        return {"messages": [bound_model.invoke(state["messages"])]}

    def should_continue(state: MessagesState) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    graph = StateGraph(MessagesState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", tool_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, ["tools", END])
    graph.add_edge("tools", "agent")
    agent = graph.compile()
    result = agent.invoke(
        {"messages": [("user", "What's the weather in Kuala Lumpur?")]},
        config={"recursion_limit": 25},
    )
    for message in result["messages"]:
        print(f"{message.type}: {message.content!r}")
    final = result["messages"][-1]
    print(f"FINAL ANSWER: {final.content!r}")


def step_3_versions() -> None:
    """Print the installed agent-stack versions."""
    print("\n--- Step 3: installed versions ---")
    print(f"langgraph        {getattr(langgraph, '__version__', 'unknown')}")
    print(f"langchain-core   {langchain_core.__version__}")
    print(f"langchain-openai {langchain_openai.__version__}")


def main() -> None:
    secrets = load_secrets()
    model = build_model(secrets)
    step_1_tool_call(model)
    step_2_agent(model)
    step_3_versions()


if __name__ == "__main__":
    main()
