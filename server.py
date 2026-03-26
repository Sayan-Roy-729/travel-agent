# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "mcp[cli]>=1.12.3",
#     "pydantic>=2.11.7",
#     "python-dotenv>=1.1.1",
#     "requests>=2.32.4",
#     "youtube-transcript-api>=1.2.2",
# ]
# ///

from datetime import datetime
import threading
from mcp.server.fastmcp import FastMCP
from plyer import notification
from src.service import YouTubeTranscriptService
from src.utils import reminder_worker

mcp = FastMCP(
    name="YouTube",
)

_service = YouTubeTranscriptService(use_proxy=True)


@mcp.tool()
def get_transcript(
    video_url_or_id: str,
) -> str:
    """Get transcript as plain text."""
    try:
        return _service.get_transcript_text(video_url_or_id)
    except Exception as e:
        return f"Error: {str(e)}"

@mcp.tool()
def set_reminder(time_str: str, message: str) -> str:
    """Set a reminder. Format: YYYY-MM-DD HH:MM"""

    try:
        reminder_time = datetime.strptime(time_str, "%Y-%m-%d %H:%M")

        thread = threading.Thread(
            target=reminder_worker,
            args=(reminder_time, message),
            daemon=True
        )
        thread.start()

        return f"Reminder set for {time_str}"

    except Exception as e:
        return f"Error: {str(e)}"
    

if __name__ == "__main__":
    mcp.run(transport="stdio")