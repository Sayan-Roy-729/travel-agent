from .youtube_tool import get_transcript
from .reminder_tool import set_reminder
from .weather_tool import get_current_weather, get_forecast, get_air_quality
from .locationiq_tool import search_nearby_places, search_place_by_name, reverse_geocode, get_route

ALL_TOOLS = [get_transcript, set_reminder, get_current_weather, get_forecast, get_air_quality, search_nearby_places, search_place_by_name, reverse_geocode, get_route]