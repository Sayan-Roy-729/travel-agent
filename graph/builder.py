"""
Graph builder
-------------
Assembles the LangGraph StateGraph and compiles it into a runnable.

Flow
~~~~

  START
    │
    ▼
  router_node ──► (conditional) ──► "general"    → llm_node   → END
                                  └► "tool_call"  → tool_call_node
                                                       │
                                                  tool_exec_node
                                                       │
                                                tool_respond_node
                                                       │
                                             (conditional loop) ──► tool_call_node (if more tool calls)
                                                       │
                                                      END
"""

from langgraph.graph import StateGraph, START, END
from .state import AgentState
from .nodes import (
    router_node,
    llm_node,
    tool_call_node,
    tool_exec_node,
    tool_respond_node,
)
from langchain_core.messages import AIMessage


# ── Edge conditions ───────────────────────────────────────────────────────────

def route_after_router(state: AgentState) -> str:
    """Branch on the tag set by router_node."""
    return state.get("tag", "general")


def route_after_tool_respond(state: AgentState) -> str:
    """
    If the LLM issued more tool calls (multi-hop), loop back.
    Otherwise finish.
    """
    last_msg = state["messages"][-1]
    if isinstance(last_msg, AIMessage) and getattr(last_msg, "tool_calls", None):
        return "tool_call_node"
    return END


# ── Build graph ───────────────────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(AgentState)

    # Register nodes
    graph.add_node("router_node",       router_node)
    graph.add_node("llm_node",          llm_node)
    graph.add_node("tool_call_node",    tool_call_node)
    graph.add_node("tool_exec_node",    tool_exec_node)
    graph.add_node("tool_respond_node", tool_respond_node)

    # Entry point
    graph.add_edge(START, "router_node")

    # router → general or tool path
    graph.add_conditional_edges(
        "router_node",
        route_after_router,
        {
            "general":   "llm_node",
            "tool_call": "tool_call_node",
        },
    )

    # General path → done
    graph.add_edge("llm_node", END)

    # Tool path
    graph.add_edge("tool_call_node",    "tool_exec_node")
    graph.add_edge("tool_exec_node",    "tool_respond_node")

    # After tool respond: loop if more tool calls, else finish
    graph.add_conditional_edges(
        "tool_respond_node",
        route_after_tool_respond,
        {
            "tool_call_node": "tool_call_node",
            END: END,
        },
    )

    return graph.compile()


# Singleton compiled graph
_graph = None

def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph