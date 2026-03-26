import os
import requests
from typing import Optional
from langchain_core.tools import tool
 
LOCATIONIQ_TOKEN = os.getenv("LOCATIONIQ_TOKEN", "your_token_here")
BASE_URL = "https://us1.locationiq.com/v1"
 
 
# ─────────────────────────────────────────────
# Internal Helper: Place name → (lat, lon)
# Used internally by other tools, not exposed
# to the LLM since user always types place name
# ─────────────────────────────────────────────
def _geocode(place_name: str) -> tuple[float, float]:
    """
    Convert a place name to (lat, lon) using LocationIQ forward geocoding.
    Tries India-biased search first, falls back to global search if not found.
    """
    url = f"{BASE_URL}/search"
 
    # First attempt: restrict to India
    params = {
        "key": LOCATIONIQ_TOKEN,
        "q": place_name,
        "format": "json",
        "limit": 1,
        "countrycodes": "in",
    }
    response = requests.get(url, params=params)
    response.raise_for_status()
    data = response.json()
 
    # Fallback: global search if India-restricted search returns nothing
    if not data:
        params.pop("countrycodes")
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
 
    if not data:
        raise ValueError(f"Could not geocode place: '{place_name}'")
 
    return float(data[0]["lat"]), float(data[0]["lon"])
 
 
# ─────────────────────────────────────────────
# Tool 1: Search Nearby Places (POIs)
# ─────────────────────────────────────────────
@tool
def search_nearby_places(
    place_name: str,
    category: Optional[str] = "tourism",
    radius_km: Optional[int] = 5,
    limit: Optional[int] = 10,
) -> str:
    """
    Search for nearby points of interest (POIs) around a place the user typed.
 
    Args:
        place_name: Name of the location typed by the user (e.g. 'Kurseong, West Bengal')
        category:   Type of place to search. Options:
                    'tourism', 'hotel', 'restaurant', 'museum',
                    'park', 'temple', 'hospital', 'bank', 'cafe'
                    Default is 'tourism'.
        radius_km:  Search radius in kilometers (default: 5)
        limit:      Max number of results to return (default: 10)
 
    Returns:
        Formatted list of nearby places with name, type, address, and coordinates.
    """
    try:
        lat, lon = _geocode(place_name)
    except Exception as e:
        return f"❌ Could not locate '{place_name}': {str(e)}"
 
    url = f"{BASE_URL}/nearby"
    params = {
        "key": LOCATIONIQ_TOKEN,
        "lat": lat,
        "lon": lon,
        "tag": category,
        "radius": radius_km * 1000,  # convert km → meters
        "format": "json",
        "limit": limit,
    }
 
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        places = response.json()
    except requests.HTTPError as e:
        return f"❌ LocationIQ API error: {str(e)}"
 
    if not places:
        return f"No '{category}' places found near '{place_name}' within {radius_km} km."
 
    lines = [
        f"📍 Nearby {category.title()} places around {place_name}",
        f"   (within {radius_km} km | {len(places)} results)\n",
    ]
    for i, place in enumerate(places, 1):
        name    = place.get("name") or "Unknown"
        address = place.get("display_name", "N/A")
        p_lat   = place.get("lat", "N/A")
        p_lon   = place.get("lon", "N/A")
        p_type  = place.get("type", "N/A")
        dist_m  = place.get("distance")
        dist    = f"{int(dist_m)}m away" if dist_m else ""
 
        lines.append(
            f"{i}. {name}  {dist}\n"
            f"   Type    : {p_type}\n"
            f"   Address : {address}\n"
            f"   Coords  : {p_lat}, {p_lon}\n"
        )
 
    return "\n".join(lines)
 
 
# ─────────────────────────────────────────────
# Tool 2: Search Places by Name / Query
# ─────────────────────────────────────────────
@tool
def search_place_by_name(
    query: str,
    limit: Optional[int] = 5,
) -> str:
    """
    Search for a specific place by name or a descriptive query typed by the user.
    Useful when the user wants details about a particular attraction or location.
 
    Args:
        query: Place name or search term typed by user
               (e.g. 'Makaibari Tea Estate Kurseong', 'Eagle Crag Hotel Darjeeling')
        limit: Max number of results (default: 5)
 
    Returns:
        Formatted list of matching places with full address, type, and coordinates.
    """
    url = f"{BASE_URL}/search"
    params = {
        "key": LOCATIONIQ_TOKEN,
        "q": query,
        "format": "json",
        "limit": limit,
        "addressdetails": 1,
    }
 
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        results = response.json()
    except requests.HTTPError as e:
        return f"❌ LocationIQ API error: {str(e)}"
 
    if not results:
        return f"No results found for '{query}'."
 
    lines = [f"🔍 Search results for '{query}':\n"]
    for i, place in enumerate(results, 1):
        display = place.get("display_name", "Unknown")
        p_lat   = place.get("lat", "N/A")
        p_lon   = place.get("lon", "N/A")
        p_type  = place.get("type", "N/A")
        p_class = place.get("class", "N/A")
 
        # Extract structured address parts if available
        addr    = place.get("address", {})
        city    = addr.get("city") or addr.get("town") or addr.get("village") or ""
        state   = addr.get("state", "")
        country = addr.get("country", "")
        short_addr = ", ".join(filter(None, [city, state, country])) or display
 
        lines.append(
            f"{i}. {display}\n"
            f"   Category : {p_class} / {p_type}\n"
            f"   Location : {short_addr}\n"
            f"   Coords   : {p_lat}, {p_lon}\n"
        )
 
    return "\n".join(lines)
 
 
# ─────────────────────────────────────────────
# Tool 3: Reverse Geocode (lat, lon → address)
# ─────────────────────────────────────────────
@tool
def reverse_geocode(
    lat: float,
    lon: float,
) -> str:
    """
    Convert coordinates (latitude, longitude) to a human-readable address.
    Useful when coordinates are returned from another tool and the user wants
    to know what real-world location those coordinates refer to.
 
    Args:
        lat: Latitude  (e.g. 26.8874)
        lon: Longitude (e.g. 88.2731)
 
    Returns:
        Full address breakdown for the given coordinates.
    """
    url = f"{BASE_URL}/reverse"
    params = {
        "key": LOCATIONIQ_TOKEN,
        "lat": lat,
        "lon": lon,
        "format": "json",
        "addressdetails": 1,
        "normalizeaddress": 1,
    }
 
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
    except requests.HTTPError as e:
        return f"❌ LocationIQ API error: {str(e)}"
 
    display  = data.get("display_name", "Unknown location")
    addr     = data.get("address", {})
 
    name     = addr.get("amenity") or addr.get("tourism") or addr.get("building") or ""
    road     = addr.get("road", "")
    suburb   = addr.get("suburb") or addr.get("neighbourhood") or ""
    city     = addr.get("city") or addr.get("town") or addr.get("village") or ""
    district = addr.get("county") or addr.get("state_district") or ""
    state    = addr.get("state", "")
    postcode = addr.get("postcode", "")
    country  = addr.get("country", "")
 
    lines = [f"📌 Location at ({lat}, {lon}):\n",
             f"   Full Address : {display}"]
    if name:     lines.append(f"   Place Name   : {name}")
    if road:     lines.append(f"   Road         : {road}")
    if suburb:   lines.append(f"   Suburb       : {suburb}")
    if city:     lines.append(f"   City         : {city}")
    if district: lines.append(f"   District     : {district}")
    if state:    lines.append(f"   State        : {state}")
    if postcode: lines.append(f"   Postcode     : {postcode}")
    if country:  lines.append(f"   Country      : {country}")
 
    return "\n".join(lines)
 
 
# ─────────────────────────────────────────────
# Tool 4: Get Route Between Two Places
# ─────────────────────────────────────────────
@tool
def get_route(
    origin: str,
    destination: str,
    mode: Optional[str] = "driving",
) -> str:
    """
    Get turn-by-turn directions and distance between two places typed by the user.
    Use when the user asks for a route, directions, or how to get from A to B.
 
    Args:
        origin:      Starting place name typed by user (e.g. 'Kurseong Town')
        destination: Destination place name typed by user (e.g. 'View Point Kurseong')
        mode:        Travel mode — 'driving', 'walking', 'cycling' (default: 'driving')
 
    Returns:
        Distance, estimated duration, and step-by-step directions.
    """
    try:
        orig_lat, orig_lon = _geocode(origin)
        dest_lat, dest_lon = _geocode(destination)
    except Exception as e:
        return f"❌ Could not geocode locations: {str(e)}"
 
    # Coordinates go in the URL path, not query params — per LocationIQ docs:
    # /v1/directions/driving/{lon1},{lat1};{lon2},{lat2}?key=...
    url = f"{BASE_URL}/directions/{mode}/{orig_lon},{orig_lat};{dest_lon},{dest_lat}"
    params = {
        "key": LOCATIONIQ_TOKEN,
        "steps": "true",
        "alternatives": "false",
        "geometries": "polyline",
        "overview": "full",
    }
 
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
    except requests.HTTPError as e:
        return f"❌ LocationIQ Directions API error: {str(e)}"
 
    try:
        route    = data["routes"][0]
        distance = route["distance"] / 1000       # meters → km
        duration = route["duration"] / 60         # seconds → minutes
        steps    = route["legs"][0]["steps"]
 
        # Google Maps directions link using coordinates
        # travelmode: driving, walking, bicycling, transit
        gmap_mode = {"driving": "driving", "walking": "walking", "cycling": "bicycling"}.get(mode, "driving")
        gmaps_link = (
            f"https://www.google.com/maps/dir/?api=1"
            f"&origin={orig_lat},{orig_lon}"
            f"&destination={dest_lat},{dest_lon}"
            f"&travelmode={gmap_mode}"
        )
 
        lines = [
            f"🗺️  Route: {origin} → {destination}",
            f"   Mode     : {mode.title()}",
            f"   Distance : {distance:.1f} km",
            f"   Duration : {int(duration)} mins\n",
            "📋 Turn-by-turn directions:",
        ]
 
        for i, step in enumerate(steps, 1):
            instruction = step.get("maneuver", {}).get("instruction", "Continue")
            dist_km     = step.get("distance", 0) / 1000
            lines.append(f"   {i}. {instruction}  ({dist_km:.2f} km)")
 
        lines.append(f"\n📲 Open in Google Maps: {gmaps_link}")
 
        return "\n".join(lines)
 
    except (KeyError, IndexError):
        return f"❌ Could not parse route data. Raw response: {data}"
 