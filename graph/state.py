"""
Shared state schema for the LangGraph graph.
"""

from typing import Annotated, Sequence
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """
    The state that flows through every node in the graph.

    Fields
    ------
    messages : conversation history (auto-appended via add_messages reducer)
    tag      : UI hint returned to the frontend (e.g. "reminder", "youtube", "info")
    """
    messages: Annotated[Sequence[BaseMessage], add_messages]
    tag: str
    model: str