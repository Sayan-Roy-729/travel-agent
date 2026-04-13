"""
Session memory
--------------
Keeps per-session conversation history so the LLM has context
across multiple turns.

Storage: SQLite database (chat.db) — created automatically.

Table schema:
    messages (id, session_id, role, content, created_at)

Drop-in replacement for the JSON file version —
app.py and graph.py need zero changes.
"""

import sqlite3
import os
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DB_PATH     = os.path.join(os.path.dirname(__file__), "chat.db")
MAX_HISTORY = 20


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER  PRIMARY KEY AUTOINCREMENT,
                session_id TEXT     NOT NULL,
                role       TEXT     NOT NULL,
                content    TEXT     NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_session
            ON messages (session_id, created_at)
        """)
        conn.commit()


def _row_to_message(row: sqlite3.Row) -> BaseMessage:
    if row["role"] == "human":
        return HumanMessage(content=row["content"])
    return AIMessage(content=row["content"])


def _message_to_role(msg: BaseMessage) -> str:
    return "human" if isinstance(msg, HumanMessage) else "ai"


def _message_to_content(msg: BaseMessage) -> str:
    """Extract plain text content from a message (handles list blocks too)."""
    if isinstance(msg.content, str):
        return msg.content
    # Some models return a list of content blocks
    return " ".join(
        block.get("text", "") if isinstance(block, dict) else str(block)
        for block in msg.content
    )


# Run once on import — creates chat.db if it doesn't exist
_init_db()


# ---------------------------------------------------------------------------
# Public API  (same signatures as the JSON file version)
# ---------------------------------------------------------------------------

def get_history(session_id: str) -> list[BaseMessage]:
    """Return the last MAX_HISTORY messages for this session."""
    with _get_conn() as conn:
        rows = conn.execute("""
            SELECT role, content FROM (
                SELECT role, content, created_at
                FROM   messages
                WHERE  session_id = ?
                ORDER  BY created_at DESC
                LIMIT  ?
            )
            ORDER BY created_at ASC
        """, (session_id, MAX_HISTORY)).fetchall()
    return [_row_to_message(r) for r in rows]


def append_human(session_id: str, text: str) -> None:
    """Append a human message to this session."""
    with _get_conn() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, "human", text)
        )
        conn.commit()


def append_messages(session_id: str, messages: list[BaseMessage]) -> None:
    """Append multiple messages (e.g. AI reply + tool calls) to this session."""
    if not messages:
        return
    with _get_conn() as conn:
        conn.executemany(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            [
                (session_id, _message_to_role(m), _message_to_content(m))
                for m in messages
            ]
        )
        conn.commit()


def clear_session(session_id: str) -> None:
    """Delete all messages for this session."""
    with _get_conn() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.commit()