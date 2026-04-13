"""
app.py — Flask entry point
--------------------------
Wires the LangGraph graph to HTTP endpoints.

Endpoints
~~~~~~~~~
POST /chat          { "message": "...", "session_id": "..." }
                 → { "reply": "...", "tag": "..." }

DELETE /session     { "session_id": "..." }
                 → { "status": "cleared" }

GET  /health     → { "status": "ok" }
"""

import os
import uuid
import traceback
import logging
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from langchain_core.messages import AIMessage

logging.basicConfig(level=logging.DEBUG)

# ── Load .env if present (for local dev) ─────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Validate required env vars before doing anything else ────────────────────
if not os.environ.get("OPENROUTER_API_KEY"):
    raise EnvironmentError(
        "OPENROUTER_API_KEY is not set. "
        "Export it or add it to a .env file."
    )

# ── Import graph + session utils ─────────────────────────────────────────────
from graph import get_graph
from utils import (
    get_history,
    append_human,
    append_messages,
    clear_session,
)

app = Flask(__name__)
CORS(app)


@app.route('/')
def index():
    return send_from_directory('Frontend', 'main.html')

@app.route('/Frontend/<path:filename>')
def frontend_files(filename):
    return send_from_directory('Frontend', filename)

# ── /chat ─────────────────────────────────────────────────────────────────────
@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(force=True, silent=True) or {}
    model = (data.get("model") or "openrouter/free").strip()
    print("*"*1000)
    print(model)
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Missing or empty 'message' field"}), 400

    # Use a provided session_id or mint a new one
    session_id = (data.get("session_id") or "").strip() or str(uuid.uuid4())

    # Build input state
    append_human(session_id, message)
    history = get_history(session_id)

    graph = get_graph()

    try:
        result = graph.invoke({"messages": history, "tag": "", "model": model})
    except Exception:
        tb = traceback.format_exc()
        logging.error("Graph error:%s", tb)
        return jsonify({"error": tb}), 500

    # LangGraph returns the FULL accumulated message list in state.
    # New messages are those beyond what we sent in (history length).
    all_messages = result["messages"]
    new_messages = all_messages[len(history):]
    append_messages(session_id, new_messages)

    # Extract the final AI reply — last AIMessage that is not a tool call
    reply_text = ""
    for msg in reversed(all_messages):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            content = msg.content
            # content can be a list of blocks (some models return structured content)
            if isinstance(content, list):
                reply_text = " ".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                ).strip()
            else:
                reply_text = str(content).strip()
            if reply_text:
                break

    if not reply_text:
        reply_text = "I'm sorry, I couldn't generate a response."

    return jsonify({
        "reply":      reply_text,
        "tag":        result.get("tag", "info"),
        "session_id": session_id,
    })


# ── /session (clear history) ──────────────────────────────────────────────────
@app.route("/session", methods=["DELETE"])
def clear():
    data = request.get_json(force=True, silent=True) or {}
    session_id = (data.get("session_id") or "").strip()
    if session_id:
        clear_session(session_id)
    return jsonify({"status": "cleared", "session_id": session_id})


# ── /health ───────────────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


# ── run ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, use_reloader=False, port=5000)