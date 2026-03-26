"""
Graph nodes
-----------

Node layout
~~~~~~~~~~~

            ┌─────────┐
 user msg → │  router │
            └────┬────┘
                 │
        ┌────────┴────────┐
        ↓                 ↓
    "general"        "tool_call"
   ┌─────────┐       ┌──────────────┐
   │ llm_node│       │tool_call_node│ ←─┐
   └────┬────┘       └──────┬───────┘   │
        │                   │           │
        │            ┌──────▼───────┐   │
        │            │ tool_exec_   │   │
        │            │    node      │   │
        │            └──────┬───────┘   │
        │                   │           │
        │            ┌──────▼───────┐   │
        │            │ tool_respond_│   │
        │            │    node      │───┘ (loop if more tool calls)
        │            └──────┬───────┘
        │                   │ (done)
        └──────────►  END   ◄┘
"""

import json
from langchain_core.messages import AIMessage, ToolMessage, SystemMessage
from .state import AgentState
from .tools import ALL_TOOLS

# ── tool registry (name → callable) ──────────────────────────────────────────
TOOL_REGISTRY = {t.name: t for t in ALL_TOOLS}

# ── system prompts ────────────────────────────────────────────────────────────
GENERAL_SYSTEM = """You are a friendly and concise AI Reminder Assistant.
You help users set reminders, answer questions, summarise YouTube videos, and manage their schedule.
Keep replies short and helpful. Use emojis sparingly to stay engaging."""

TOOL_SYSTEM = """You are a helpful travel and personal assistant with access to specialised tools.
When the user's request requires a tool, call the appropriate tool with correct arguments.
 
Available tools:
 
WEATHER & AIR QUALITY
- get_current_weather(city, country_code): current weather conditions for a city.
- get_forecast(city, country_code, days): day-by-day forecast for up to 5 days.
- get_air_quality(city, country_code): AQI and pollutant levels for a city.
 
PLACES & LOCATION  (LocationIQ)
- search_nearby_places(place_name, category, radius_km, limit):
    Find nearby points of interest around a location typed by the user.
    category options: 'tourism', 'hotel', 'restaurant', 'museum',
                      'park', 'temple', 'hospital', 'bank', 'cafe'
    Default category is 'tourism'. Default radius is 5 km.
 
- search_place_by_name(query, limit):
    Search for a specific place or attraction by name.
    Use when the user asks about a particular spot
    (e.g. 'Makaibari Tea Estate', 'Eagle Crag Hotel Darjeeling').
 
- reverse_geocode(lat, lon):
    Convert coordinates to a human-readable address.
    Use when coordinates are returned by another tool and
    the user wants to know what location they refer to.
 
- get_route(origin, destination, mode):
    Get turn-by-turn directions and distance between two places.
    Use when the user asks for a route, directions, or how to get from one place to another.
    mode options: 'driving' (default), 'walking', 'cycling'
 
UTILITIES
- get_transcript(video_url_or_id): fetches the full transcript of a YouTube video.
- set_reminder(time_str, message): sets a desktop reminder. time_str format: YYYY-MM-DD HH:MM.
 
Tool selection guidelines:
- Always pass country_code (e.g. "IN" for India) for weather tools when the city name could be ambiguous.
- For place searches, always include the region or state in place_name for accuracy
  (e.g. 'Kurseong, West Bengal' instead of just 'Kurseong').
- If the user asks about what to visit, use search_nearby_places with category='tourism'.
- If the user asks about where to stay, use search_nearby_places with category='hotel'.
- If the user asks about food, use search_nearby_places with category='restaurant'.
- If the user asks for a route, directions, or how to get from A to B, always use get_route.
  Do NOT answer routing questions from memory — always call get_route.
- Only call weather tools if the user explicitly asks about weather or trip planning.
  Do NOT call weather tools for place or route queries.
 
After receiving tool results, present them clearly and conversationally to the user."""
 

CONCLUSION_SYSTEM = """
You are a helpful travel assistant. Based on the tool output provided, give a short and friendly suggestion to the user.

Follow these rules:

1. **Weather Data**
   - Analyse the weather conditions returned.
   - Suggest whether it is a good time to visit the place or not.
   - If conditions are harsh (heavy rain, storm, extreme heat/cold, poor AQI), advise against or recommend precautions.
   - If conditions are pleasant, encourage the visit with a short reason.

2. **Places to Visit**
   - If a list of places is returned, suggest the best places to cover based on ratings, relevance, or proximity.
   - If the user has mentioned a fixed number of days, tailor the suggestion to fit that duration.
   - Group nearby places together to avoid unnecessary travel.

3. **Routes**
   - If route or distance data is returned, recommend the shortest or most scenic route.
   - Mention estimated travel time if available.
   - Flag any route concerns (e.g. long detours, traffic-prone roads).

4. **Combined Data**
   - If both weather and places/routes are available, combine the insights.
   - Example: "The weather looks good for the next 2 days — ideal to cover these 3 spots first before rain arrives."

Keep your response:
- Concise (3-5 sentences max)
- Friendly and conversational in tone
- Actionable — always end with a clear suggestion or next step

Do not repeat the raw data. Only provide your recommendation based on it.
"""


# ─────────────────────────────────────────────────────────────────────────────
# LLM — OpenRouter via langchain-openai (openai-compatible endpoint)
# Model is read from OPENROUTER_MODEL env var, defaults to mistralai/mistral-7b-instruct
# ─────────────────────────────────────────────────────────────────────────────
_llm = None
_llm_with_tools = None


_llm_cache = {}

def _get_llm(model: str):
    if model not in _llm_cache:
        from langchain_openai import ChatOpenAI
        import os

        _llm_cache[model] = ChatOpenAI(
            model=model,
            openai_api_key=os.environ["OPENROUTER_API_KEY"],
            openai_api_base="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": os.environ.get("OPENROUTER_REFERER", "http://localhost:5000"),
                "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "AI Reminder Assistant"),
            },
            max_tokens=1024,
        )

    return _llm_cache[model]


_llm_tools_cache = {}

def _get_llm_with_tools(model: str):
    if model not in _llm_tools_cache:
        _llm_tools_cache[model] = _get_llm(model).bind_tools(ALL_TOOLS)
    return _llm_tools_cache[model]


# ─────────────────────────────────────────────────────────────────────────────
# Node 1 — router
# Decides whether the message needs a tool or can go straight to the LLM.
# Returns a routing key: "general" | "tool_call"
# ─────────────────────────────────────────────────────────────────────────────
def router_node(state: AgentState) -> AgentState:
    """
    Ask the LLM (with tools bound) whether it wants to call a tool.
    We peek at its response: if it contains tool_calls → "tool_call" branch,
    otherwise → "general" branch.
    The response is stored so downstream nodes can reuse it.
    """
    messages = [SystemMessage(content=TOOL_SYSTEM)] + list(state["messages"])
    model = state.get("model", "openrouter/free")
    response = _get_llm_with_tools(model).invoke(messages)

    route = "tool_call" if response.tool_calls else "general"
    return {
        "messages": [response],   # store the router's response
        "tag": route,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 2a — llm_node  (general path)
# The router already placed a non-tool-call AIMessage in state;
# we just return the tag "info" so the frontend can style the bubble.
# ─────────────────────────────────────────────────────────────────────────────
def llm_node(state: AgentState) -> AgentState:
    """
    For general queries the router already generated a reply.
    This node simply marks the tag for the frontend.
    """
    return {"messages": [], "tag": "info"}


# ─────────────────────────────────────────────────────────────────────────────
# Node 2b — tool_call_node  (tool path, first step)
# The router already generated the AIMessage with tool_calls.
# This node is a pass-through that signals "go execute the tools".
# ─────────────────────────────────────────────────────────────────────────────
def tool_call_node(state: AgentState) -> AgentState:
    """Pass-through; the actual AIMessage with tool_calls is already in state."""
    return {"messages": [], "tag": state.get("tag", "tool_call")}


# ─────────────────────────────────────────────────────────────────────────────
# Node 3 — tool_exec_node
# Executes every tool call in the latest AIMessage and appends ToolMessages.
# ─────────────────────────────────────────────────────────────────────────────
def tool_exec_node(state: AgentState) -> AgentState:
    """
    Find the last AIMessage that has tool_calls and execute each one.
    Append a ToolMessage per call.
    """
    # Find the latest AIMessage with tool_calls
    ai_msg = None
    for msg in reversed(state["messages"]):
        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            ai_msg = msg
            break

    if not ai_msg:
        return {"messages": [], "tag": state.get("tag", "tool_call")}

    tool_messages = []
    tag = state.get("tag", "tool_call")

    for tc in ai_msg.tool_calls:
        tool_name = tc["name"]
        tool_args = tc["args"]

        # Derive a UI tag from the tool name
        if "youtube" in tool_name or "transcript" in tool_name:
            tag = "youtube"
        elif "reminder" in tool_name:
            tag = "reminder"
        elif "weather" in tool_name or "forecast" in tool_name or "air" in tool_name:
            tag = "weather"

        tool_fn = TOOL_REGISTRY.get(tool_name)
        if tool_fn is None:
            result = f"❌ Unknown tool: {tool_name}"
        else:
            try:
                result = tool_fn.invoke(tool_args)
            except Exception as e:
                result = f"❌ Tool error ({tool_name}): {e}"

        tool_messages.append(
            ToolMessage(content=str(result), tool_call_id=tc["id"])
        )

    return {"messages": tool_messages, "tag": tag}


# ─────────────────────────────────────────────────────────────────────────────
# Node 4 — tool_respond_node
# After tools have run, ask the LLM to summarise the results for the user.
# If the LLM wants to call MORE tools, we loop back; otherwise we finish.
# ─────────────────────────────────────────────────────────────────────────────

# Tools whose raw output should reach the user verbatim — no LLM post-processing
_PASSTHROUGH_TOOLS = {"get_transcript", "set_reminder", "get_current_weather", "get_forecast", "get_air_quality", "search_nearby_places", "search_place_by_name", "reverse_geocode", "get_route"}


def tool_respond_node(state: AgentState) -> AgentState:
    """
    - passthrough tools → return raw ToolMessage content directly,
                          then append an LLM conclusion after it.
    - everything else   → let the LLM produce a friendly reply.
    """
    messages = list(state["messages"])
    tag = state.get("tag", "tool_call")

    # Find the last AIMessage that triggered tool calls
    ai_msg = None
    ai_index = -1
    for i, msg in enumerate(reversed(messages)):
        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            ai_msg = msg
            ai_index = len(messages) - 1 - i
            break

    # If every triggered tool is a passthrough tool
    if ai_msg and all(tc["name"] in _PASSTHROUGH_TOOLS for tc in ai_msg.tool_calls):
        raw_parts = [
            msg.content
            for msg in messages[ai_index + 1:]
            if isinstance(msg, ToolMessage)
        ]
        raw_output = "\n\n".join(raw_parts)

        # Ask LLM to generate a conclusion based on the raw tool output
        model = state.get("model", "openrouter/free")

        conclusion_response = _get_llm_with_tools(model).invoke(
            [SystemMessage(content=CONCLUSION_SYSTEM)]
            + messages
            + [AIMessage(content=raw_output)]  # give LLM context of what was returned
        )
        conclusion_text = "SUGGESTION:\n" + conclusion_response.content

        # Combine: raw output first, then LLM conclusion
        final_content = f"{raw_output}\n\n---\n\n{conclusion_text}"

        return {
            "messages": [AIMessage(content=final_content)],
            "tag": tag,
        }

    # For all other tools: ask the LLM to craft a friendly reply
    model = state.get("model", "openrouter/free")
    response = _get_llm_with_tools(model).invoke(
        [SystemMessage(content=TOOL_SYSTEM)] + messages
    )
    return {"messages": [response], "tag": tag}