"""
Weather Tool
------------
Three LangChain tools powered by OpenWeatherMap free-tier APIs:

  - get_current_weather(city, country_code)   → current conditions
  - get_forecast(city, country_code, days)    → up to 5-day / 3-hour forecast (summarised by day)
  - get_air_quality(city, country_code)       → AQI + pollutant breakdown

Requires: OPENWEATHERMAP_API_KEY in environment.
Free tier: 1,000,000 calls/month — https://openweathermap.org/api
"""

import os
import requests
from datetime import datetime, timezone
from langchain_core.tools import tool


# ── helpers ───────────────────────────────────────────────────────────────────

OWM_BASE = "https://api.openweathermap.org"

AQI_LABELS = {1: "Good 🟢", 2: "Fair 🟡", 3: "Moderate 🟠", 4: "Poor 🔴", 5: "Very Poor 🟣"}

def _api_key() -> str:
    key = os.environ.get("OPENWEATHERMAP_API_KEY", "")
    print("*"*50)
    print(key)
    if not key:
        raise EnvironmentError("OPENWEATHERMAP_API_KEY is not set in environment.")
    return key


def _get_coords(city: str, country_code: str = "") -> tuple[float, float, str, str]:
    """Resolve city name → (lat, lon, resolved_city, resolved_country)."""
    query = f"{city},{country_code}" if country_code else city
    resp = requests.get(
        f"{OWM_BASE}/geo/1.0/direct",
        params={"q": query, "limit": 1, "appid": _api_key()},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data:
        raise ValueError(f"City not found: {city!r}. Try adding a country code, e.g. 'IN', 'US'.")
    loc = data[0]
    return loc["lat"], loc["lon"], loc.get("name", city), loc.get("country", "")


def _wind_direction(deg: float) -> str:
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return dirs[round(deg / 45) % 8]


# ── Tool 1: Current Weather ───────────────────────────────────────────────────

@tool
def get_current_weather(city: str, country_code: str = "") -> str:
    """
    Get the current weather for a city.

    Args:
        city:         City name. Examples: "Guwahati", "Mumbai", "London", "New York"
        country_code: Optional ISO 3166 2-letter country code to disambiguate.
                      Examples: "IN", "US", "GB", "DE"

    Returns:
        A formatted summary of current weather conditions.
    """
    try:
        lat, lon, resolved_city, country = _get_coords(city, country_code)

        resp = requests.get(
            f"{OWM_BASE}/data/2.5/weather",
            params={
                "lat": lat, "lon": lon,
                "appid": _api_key(),
                "units": "metric",
            },
            timeout=10,
        )
        resp.raise_for_status()
        d = resp.json()

        desc        = d["weather"][0]["description"].capitalize()
        temp        = d["main"]["temp"]
        feels_like  = d["main"]["feels_like"]
        humidity    = d["main"]["humidity"]
        pressure    = d["main"]["pressure"]
        visibility  = d.get("visibility", 0) / 1000          # m → km
        wind_speed  = d["wind"]["speed"] * 3.6               # m/s → km/h
        wind_dir    = _wind_direction(d["wind"].get("deg", 0))
        clouds      = d["clouds"]["all"]
        sunrise     = datetime.fromtimestamp(d["sys"]["sunrise"], tz=timezone.utc).strftime("%H:%M UTC")
        sunset      = datetime.fromtimestamp(d["sys"]["sunset"],  tz=timezone.utc).strftime("%H:%M UTC")
        rain_1h     = d.get("rain", {}).get("1h", 0)

        return (
            f"🌍 Weather in {resolved_city}, {country}\n"
            f"{'─' * 35}\n"
            f"🌤  Condition   : {desc}\n"
            f"🌡  Temperature : {temp:.1f}°C (feels like {feels_like:.1f}°C)\n"
            f"💧 Humidity    : {humidity}%\n"
            f"🔽 Pressure    : {pressure} hPa\n"
            f"👁  Visibility  : {visibility:.1f} km\n"
            f"💨 Wind        : {wind_speed:.1f} km/h {wind_dir}\n"
            f"☁️  Cloud cover : {clouds}%\n"
            + (f"🌧  Rain (1h)   : {rain_1h} mm\n" if rain_1h else "")
            + f"🌅 Sunrise     : {sunrise}\n"
            f"🌇 Sunset      : {sunset}"
        )

    except ValueError as e:
        return f"❌ {e}"
    except requests.HTTPError as e:
        return f"❌ API error: {e.response.status_code} — {e.response.text}"
    except Exception as e:
        return f"❌ Unexpected error: {e}"


# ── Tool 2: 5-Day Forecast ────────────────────────────────────────────────────

@tool
def get_forecast(city: str, country_code: str = "", days: int = 5) -> str:
    """
    Get a day-by-day weather forecast for a city (up to 5 days).

    Args:
        city:         City name. Examples: "Delhi", "Paris", "Tokyo"
        country_code: Optional ISO 3166 2-letter country code. Examples: "IN", "FR", "JP"
        days:         Number of days to forecast (1–5). Defaults to 5.

    Returns:
        A day-by-day forecast summary.
    """
    try:
        days = max(1, min(days, 5))
        lat, lon, resolved_city, country = _get_coords(city, country_code)

        resp = requests.get(
            f"{OWM_BASE}/data/2.5/forecast",
            params={
                "lat": lat, "lon": lon,
                "appid": _api_key(),
                "units": "metric",
                "cnt": days * 8,   # 8 slots per day (every 3h)
            },
            timeout=10,
        )
        resp.raise_for_status()
        slots = resp.json()["list"]

        # Group 3-hour slots by date → pick min/max temp, dominant condition
        from collections import defaultdict
        daily: dict[str, dict] = defaultdict(lambda: {
            "temps": [], "conditions": [], "humidity": [], "rain": 0.0
        })

        for slot in slots:
            date_key = datetime.fromtimestamp(slot["dt"], tz=timezone.utc).strftime("%Y-%m-%d")
            daily[date_key]["temps"].append(slot["main"]["temp"])
            daily[date_key]["conditions"].append(slot["weather"][0]["description"])
            daily[date_key]["humidity"].append(slot["main"]["humidity"])
            daily[date_key]["rain"] += slot.get("rain", {}).get("3h", 0)

        lines = [f"📅 {days}-Day Forecast — {resolved_city}, {country}\n{'─' * 38}"]
        for date_str, info in list(daily.items())[:days]:
            date_label = datetime.strptime(date_str, "%Y-%m-%d").strftime("%a, %d %b")
            t_min  = min(info["temps"])
            t_max  = max(info["temps"])
            avg_hum = sum(info["humidity"]) / len(info["humidity"])
            # most common condition
            from collections import Counter
            condition = Counter(info["conditions"]).most_common(1)[0][0].capitalize()
            rain = info["rain"]

            lines.append(
                f"\n📆 {date_label}\n"
                f"   🌡  {t_min:.1f}°C – {t_max:.1f}°C\n"
                f"   🌤  {condition}\n"
                f"   💧 Humidity: {avg_hum:.0f}%"
                + (f"\n   🌧  Rain: {rain:.1f} mm" if rain > 0 else "")
            )

        return "\n".join(lines)

    except ValueError as e:
        return f"❌ {e}"
    except requests.HTTPError as e:
        return f"❌ API error: {e.response.status_code} — {e.response.text}"
    except Exception as e:
        return f"❌ Unexpected error: {e}"


# ── Tool 3: Air Quality Index ─────────────────────────────────────────────────

@tool
def get_air_quality(city: str, country_code: str = "") -> str:
    """
    Get the current Air Quality Index (AQI) and pollutant levels for a city.
    Useful for travel planning, especially in high-pollution areas.

    Args:
        city:         City name. Examples: "Kolkata", "Beijing", "Delhi"
        country_code: Optional ISO 3166 2-letter country code. Examples: "IN", "CN"

    Returns:
        AQI level and key pollutant concentrations (μg/m³).
    """
    try:
        lat, lon, resolved_city, country = _get_coords(city, country_code)

        resp = requests.get(
            f"{OWM_BASE}/data/2.5/air_pollution",
            params={"lat": lat, "lon": lon, "appid": _api_key()},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()["list"][0]

        aqi   = data["main"]["aqi"]
        comps = data["components"]

        return (
            f"🌫️  Air Quality — {resolved_city}, {country}\n"
            f"{'─' * 35}\n"
            f"📊 AQI Level   : {aqi} — {AQI_LABELS.get(aqi, 'Unknown')}\n"
            f"{'─' * 35}\n"
            f"  PM2.5  : {comps.get('pm2_5', 0):.1f} μg/m³\n"
            f"  PM10   : {comps.get('pm10',  0):.1f} μg/m³\n"
            f"  NO₂    : {comps.get('no2',   0):.1f} μg/m³\n"
            f"  O₃     : {comps.get('o3',    0):.1f} μg/m³\n"
            f"  SO₂    : {comps.get('so2',   0):.1f} μg/m³\n"
            f"  CO     : {comps.get('co',    0):.1f} μg/m³"
        )

    except ValueError as e:
        return f"❌ {e}"
    except requests.HTTPError as e:
        return f"❌ API error: {e.response.status_code} — {e.response.text}"
    except Exception as e:
        return f"❌ Unexpected error: {e}"