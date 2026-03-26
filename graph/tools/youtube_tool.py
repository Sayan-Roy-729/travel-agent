"""
YouTube Transcription Tool
--------------------------
LangChain @tool wrapper around your existing YouTubeTranscriptService.
The actual transcript logic lives in src/service.py (your MCP server code).
"""

from langchain_core.tools import tool

try:
    from src.service import YouTubeTranscriptService
    _service = YouTubeTranscriptService(use_proxy=False)
    YT_AVAILABLE = True
except ImportError:
    _service = None
    YT_AVAILABLE = False


@tool
def get_transcript(video_url_or_id: str) -> str:
    """
    Fetch the full plain-text transcript of a YouTube video.

    Args:
        video_url_or_id: A YouTube video URL
                         (e.g. https://youtu.be/dQw4w9WgXcQ)
                         or a bare 11-character video ID.

    Returns:
        The full transcript as plain text, or an error message.
    """
    if not YT_AVAILABLE or _service is None:
        return (
            " YouTubeTranscriptService is not available. "
            "Make sure src/service.py exists and dependencies are installed."
        )
    try:
        text = _service.get_transcript_text(video_url_or_id.strip())
        word_count = len(text.split())
        return f"Transcript ({word_count} words):\n\n{text}"
    except Exception as e:
        return f" Could not fetch transcript: {e}"