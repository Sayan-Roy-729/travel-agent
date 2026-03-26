"""
Set Reminder Tool
-----------------
LangChain @tool wrapper around your existing reminder_worker utility.
The actual scheduling logic lives in src/utils.py (your MCP server code).
Fires a real desktop notification via plyer — same as your MCP server does.
"""

import threading
from datetime import datetime
from langchain_core.tools import tool

try:
    from src.utils import reminder_worker
    REMINDER_AVAILABLE = True
except ImportError:
    REMINDER_AVAILABLE = False


@tool
def set_reminder(time_str: str, message: str) -> str:
    """
    Set a desktop reminder notification at a specific date and time.

    Args:
        time_str: Date and time in YYYY-MM-DD HH:MM format.
                  Example: "2025-06-01 09:00"
        message:  The reminder message to display.
                  Example: "Team standup meeting"

    Returns:
        Confirmation string or an error message.
    """
    if not REMINDER_AVAILABLE:
        return (
            "reminder_worker is not available. "
            "Make sure src/utils.py exists and plyer is installed."
        )
    try:
        reminder_time = datetime.strptime(time_str.strip(), "%Y-%m-%d %H:%M")
        thread = threading.Thread(
            target=reminder_worker,
            args=(reminder_time, message),
            daemon=True,
        )
        thread.start()
        return (
            f"Reminder set!\n"
            f"Message : {message}\n"
            f"Time    : {time_str}"
        )
    except ValueError:
        return (
            "Invalid time format. Please use YYYY-MM-DD HH:MM. "
            f"Got: {time_str!r}"
        )
    except Exception as e:
        return f"Could not set reminder: {e}"