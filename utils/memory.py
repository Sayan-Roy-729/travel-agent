"""
Session memory
--------------
Keeps per-session conversation history so the LLM has context
across multiple turns.

In production, swap the in-process dict for Redis / a DB.
"""

from collections import defaultdict
from langchain_core.messages import HumanMessage, BaseMessage

# session_id → list[BaseMessage]
_sessions: dict[str, list[BaseMessage]] = defaultdict(list)

MAX_HISTORY = 20  # keep last N messages to avoid huge context windows


def get_history(session_id: str) -> list[BaseMessage]:
    return _sessions[session_id][-MAX_HISTORY:]


def append_human(session_id: str, text: str) -> None:
    _sessions[session_id].append(HumanMessage(content=text))


def append_messages(session_id: str, messages: list[BaseMessage]) -> None:
    _sessions[session_id].extend(messages)


def clear_session(session_id: str) -> None:
    _sessions[session_id] = []