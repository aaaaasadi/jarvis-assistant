"""Info commands: time, date, weather, RSS news, safe math, units, jokes."""

from __future__ import annotations

import ast
import json
import math
import operator
import random
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

from brain.intent import extract_number
from core.registry import ActionResult, register_command

_JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my computer I needed a break, and now it won't stop sending me Kit-Kat ads.",
    "Why was the JavaScript developer sad? Because he didn't Node how to Express himself.",
    "There are 10 types of people in the world: those who understand binary and those who don't.",
]

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.left), _eval_ast(node.right)))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.operand)))
    raise ValueError("Unsupported expression")


@register_command(
    name="current_time",
    category="Info",
    description="Speak the current local time.",
    triggers=["what time is it", "current time"],
)
def handle_current_time(**_kwargs: Any) -> ActionResult:
    return ActionResult(f"It is {datetime.now().strftime('%I:%M %p').lstrip('0')}.")


@register_command(
    name="current_date",
    category="Info",
    description="Speak today's date and day of the week.",
    triggers=["what is the date", "what day is it"],
)
def handle_current_date(**_kwargs: Any) -> ActionResult:
    return ActionResult(datetime.now().strftime("Today is %A, %B %d, %Y."))


@register_command(
    name="weather",
    category="Info",
    description="Fetch live weather using Open-Meteo (free, no API key).",
    triggers=["weather", "weather in delhi"],
)
def handle_weather(target: str, **_kwargs: Any) -> ActionResult:
    city = target.strip() or "New Delhi"
    try:
        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?"
            f"name={urllib.parse.quote(city)}&count=1&language=en&format=json"
        )
        with urllib.request.urlopen(geo_url, timeout=5) as r:
            geo = json.loads(r.read().decode("utf-8"))
        places = geo.get("results") or []
        if not places:
            return ActionResult(f"Could not find weather for {city}.")
        p = places[0]
        w_url = (
            "https://api.open-meteo.com/v1/forecast?"
            f"latitude={p['latitude']}&longitude={p['longitude']}"
            "&current=temperature_2m,relative_humidity_2m,wind_speed_10m"
        )
        with urllib.request.urlopen(w_url, timeout=5) as r:
            w = json.loads(r.read().decode("utf-8")).get("current", {})
        return ActionResult(
            f"{p['name']}: {w.get('temperature_2m')} degrees Celsius, "
            f"humidity {w.get('relative_humidity_2m')} percent, wind {w.get('wind_speed_10m')} km/h."
        )
    except Exception:
        return ActionResult("Could not fetch weather. Check your internet connection.")


@register_command(
    name="news_headlines",
    category="Info",
    description="Read top 3 RSS news headlines without any API key.",
    triggers=["news", "read headlines"],
)
def handle_news(**_kwargs: Any) -> ActionResult:
    try:
        req = urllib.request.Request(
            "https://feeds.bbci.co.uk/news/rss.xml",
            headers={"User-Agent": "JarvisAssistant/1.0"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            root = ET.fromstring(resp.read())
        titles = [item.findtext("title") for item in root.findall("./channel/item")[:3]]
        titles = [t.strip() for t in titles if t]
        if not titles:
            return ActionResult("No news headlines found.")
        return ActionResult("Top headlines: " + " ... ".join(titles))
    except Exception:
        return ActionResult("Could not fetch RSS headlines. Check internet connection.")


@register_command(
    name="calculate",
    category="Info",
    description="Evaluate arithmetic expressions safely via Python AST.",
    triggers=["what is 25 times 14", "calculate 100 divided by 4"],
)
def handle_calculate(target: str, **_kwargs: Any) -> ActionResult:
    text = target.lower()
    sqrt_m = re.search(r"square root of\s*(\d+(?:\.\d+)?)", text)
    if sqrt_m:
        val = math.sqrt(float(sqrt_m.group(1)))
        return ActionResult(f"The answer is {round(val, 4):g}.")

    expr = (
        text.replace("multiplied by", "*")
        .replace("times", "*")
        .replace("divided by", "/")
        .replace("plus", "+")
        .replace("minus", "-")
        .replace("what is", "")
        .replace("calculate", "")
    )
    expr = re.sub(r"\bx\b", "*", expr)
    if not re.fullmatch(r"[0-9+\-*/%.()\s]+", expr.strip()):
        num = extract_number(text)
        if num is not None:
            return ActionResult(f"The number is {num}.")
        return ActionResult("I could not parse that math expression.")

    try:
        val = _eval_ast(ast.parse(expr.strip(), mode="eval"))
        rounded = int(val) if val.is_integer() else round(val, 4)
        return ActionResult(f"The answer is {rounded}.")
    except Exception:
        return ActionResult("Invalid math calculation.")


@register_command(
    name="unit_convert",
    category="Info",
    description="Convert common units (km/miles, kg/lbs, C/F, GB/MB).",
    triggers=["10 km to miles", "30 c to f"],
)
def handle_unit_convert(target: str, **_kwargs: Any) -> ActionResult:
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(km|miles|mi|kg|lbs|c|f|gb|mb)\s+(?:to|in|into)\s+(km|miles|mi|kg|lbs|c|f|gb|mb)\b",
        target.lower(),
    )
    if not m:
        return ActionResult("Specify units like '10 km to miles' or '30 c to f'.")
    val = float(m.group(1))
    f_u = "miles" if m.group(2) == "mi" else m.group(2)
    t_u = "miles" if m.group(3) == "mi" else m.group(3)
    table = {
        ("km", "miles"): val * 0.621371,
        ("miles", "km"): val / 0.621371,
        ("kg", "lbs"): val * 2.20462,
        ("lbs", "kg"): val / 2.20462,
        ("c", "f"): (val * 9 / 5) + 32,
        ("f", "c"): (val - 32) * 5 / 9,
        ("gb", "mb"): val * 1024,
        ("mb", "gb"): val / 1024,
    }
    if (f_u, t_u) not in table:
        return ActionResult(f"Cannot convert {f_u} to {t_u}.")
    return ActionResult(f"{val:g} {f_u} is {round(table[(f_u, t_u)], 2)} {t_u}.")


@register_command(
    name="tell_joke",
    category="Info",
    description="Tell a quick programming joke.",
    triggers=["tell me a joke", "joke"],
)
def handle_joke(**_kwargs: Any) -> ActionResult:
    return ActionResult(random.choice(_JOKES))
