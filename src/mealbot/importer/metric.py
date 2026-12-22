"""Convert a recipe's US/imperial measurements to metric.

Order of preference for each ingredient with a non-metric unit:
1. a metric amount already printed in the source line, e.g. "1 cup (240 ml) milk";
2. a conversion, using the measures of the recipe's region (guessed from its URL).

Teaspoons are 5 ml everywhere and stay as they are. Oven temperatures in the method
steps are converted from °F to °C.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from mealbot.importer.ingredients import _Catalog, _keys
from mealbot.mealie.client import MealieClient

log = logging.getLogger(__name__)

# Metric amount in a line like "1 cup (240ml) milk" or "8 oz / 225 g butter".
_METRIC_IN_TEXT = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(kg|kilograms?|g|grams?|ml|millilit(?:re|er)s?|l|lit(?:re|er)s?)\b", re.I
)
_ENTRY_UNIT = {  # spelling in the text -> (canonical metric unit, factor to that unit)
    "kg": ("kilogram", 1), "kilogram": ("kilogram", 1), "kilograms": ("kilogram", 1),
    "g": ("gram", 1), "gram": ("gram", 1), "grams": ("gram", 1),
    "ml": ("milliliter", 1), "milliliter": ("milliliter", 1), "milliliters": ("milliliter", 1),
    "millilitre": ("milliliter", 1), "millilitres": ("milliliter", 1),
    "l": ("liter", 1), "liter": ("liter", 1), "liters": ("liter", 1), "litre": ("liter", 1), "litres": ("liter", 1),
}

# Non-metric unit name or abbreviation -> (kind, amount per unit in g or ml, per region)
_G, _ML = "gram", "milliliter"
_NON_METRIC: dict[str, tuple[str, str]] = {  # key -> (kind, measure id)
    "cup": (_ML, "cup"), "cups": (_ML, "cup"), "c": (_ML, "cup"),
    "tablespoon": (_ML, "tbsp"), "tablespoons": (_ML, "tbsp"), "tbsp": (_ML, "tbsp"), "tbs": (_ML, "tbsp"),
    "fluid ounce": (_ML, "floz"), "fluid ounces": (_ML, "floz"), "fl oz": (_ML, "floz"),
    "pint": (_ML, "pint"), "pints": (_ML, "pint"), "pt": (_ML, "pint"),
    "quart": (_ML, "quart"), "quarts": (_ML, "quart"), "qt": (_ML, "quart"),
    "gallon": (_ML, "gallon"), "gallons": (_ML, "gallon"), "gal": (_ML, "gallon"),
    "ounce": (_G, "oz"), "ounces": (_G, "oz"), "oz": (_G, "oz"),
    "pound": (_G, "lb"), "pounds": (_G, "lb"), "lb": (_G, "lb"), "lbs": (_G, "lb"),
    "stick": (_G, "stick"), "sticks": (_G, "stick"),
}

_US = {"cup": 240, "tbsp": 15, "floz": 30, "pint": 480, "quart": 960, "gallon": 3840,
       "oz": 28.35, "lb": 453.6, "stick": 113}
# Australia's tablespoon is 20 ml and its cup 250 ml; both are metric measures there, so they stay.
_AU = {**_US, "cup": 250, "tbsp": 20, "pint": 570, "quart": 1140, "gallon": 4560}
_UK = {**_US, "cup": 250, "pint": 570, "quart": 1140, "gallon": 4560, "floz": 28.4}
_KEEP_IN_REGION = {"au": {"cup", "tbsp"}}


# Choices offered on import: key -> label.
REGIONS = {
    "us": "US measures (cup 240 ml, tbsp 15 ml)",
    "au": "Metric cups (cup 250 ml, tbsp 20 ml)",
    "uk": "UK measures (cup 250 ml, tbsp 15 ml)",
}


def region_of(url: str | None) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    if host.endswith(".au"):
        return "au"
    if host.endswith(".uk"):
        return "uk"
    return "us"


def _measures(region: str) -> dict[str, float]:
    return {"au": _AU, "uk": _UK}.get(region, _US)


def _round_amount(value: float) -> float:
    if value < 10:
        return round(value)
    if value < 1000:
        return round(value / 5) * 5
    return round(value / 1000, 2)


def _normalise(kind: str, value: float) -> tuple[str, float]:
    """Pick g/kg or ml/L and round to a sensible kitchen amount."""
    if value >= 1000:
        return ("kilogram" if kind == _G else "liter"), round(value / 1000, 2)
    return kind, float(_round_amount(value))


def _unit_key(unit: dict | None) -> str | None:
    if not unit:
        return None
    for key in _keys(unit):
        if key in _NON_METRIC:
            return key
    return None


@dataclass
class Conversion:
    unit: str  # metric unit name
    quantity: float
    note: str | None = None  # replacement note, if the metric amount was lifted from the text


@dataclass
class Detection:
    region: str  # best guess, a key of REGIONS
    units: list[str]  # non-metric units found, e.g. ["cup", "ounce"]
    temperatures: bool  # method has °F oven temperatures

    @property
    def already_metric(self) -> bool:
        return not self.units and not self.temperatures


def detect(recipe: dict) -> Detection:
    units: list[str] = []
    for ing in recipe.get("recipeIngredient") or []:
        key = _unit_key(ing.get("unit"))
        if key and (ing["unit"].get("name") or key) not in units:
            units.append(ing["unit"].get("name") or key)
    temps = any(convert_temperatures(st.get("text") or "") != (st.get("text") or "")
                for st in recipe.get("recipeInstructions") or [])
    return Detection(region_of(recipe.get("orgURL")), units, temps)


def convert_ingredient(ing: dict, region: str) -> Conversion | None:
    """The metric version of one structured ingredient, or None if it needs no change."""
    key = _unit_key(ing.get("unit"))
    if not key:
        return None
    kind, measure = _NON_METRIC[key]
    if measure in _KEEP_IN_REGION.get(region, ()):
        return None

    text = ing.get("originalText") or ""
    found = _METRIC_IN_TEXT.search(text)
    if found:
        unit, _ = _ENTRY_UNIT[found.group(2).lower()]
        value = float(found.group(1))
        note = re.sub(r"[\(\[]?\s*" + _METRIC_IN_TEXT.pattern + r"\s*[\)\]]?", "", ing.get("note") or "", count=1,
                      flags=re.I).strip(" ,;/-")
        if unit in ("kilogram", "liter") and value < 1:
            value, unit = value * 1000, ("gram" if unit == "kilogram" else "milliliter")
        return Conversion(unit, value, note)

    qty = ing.get("quantity") or 0
    if qty <= 0:
        return None
    unit, value = _normalise(kind, qty * _measures(region)[measure])
    return Conversion(unit, value)


_FAHRENHEIT = re.compile(r"(\d{3})\s*(?:°|º|˚|degrees)\s*F\b")


def convert_temperatures(text: str) -> str:
    def repl(m: re.Match) -> str:
        celsius = (int(m.group(1)) - 32) * 5 / 9
        return f"{round(celsius / 10) * 10}°C"
    return _FAHRENHEIT.sub(repl, text)


async def make_metric(client: MealieClient, recipe: dict, region: str | None = None) -> bool:
    """Convert a recipe (dict from Mealie) in place. Returns True if anything changed."""
    region = region or region_of(recipe.get("orgURL"))
    changed = False

    pending = [(ing, c) for ing in recipe.get("recipeIngredient") or [] if (c := convert_ingredient(ing, region))]
    if pending:
        units = _Catalog(await client.all_units(), client.create_unit)
        for ing, conv in pending:
            new_unit = await units.resolve({"name": conv.unit})
            ing["unit"], ing["quantity"] = new_unit, conv.quantity
            if conv.note is not None:
                ing["note"] = conv.note
        changed = True

    for step in recipe.get("recipeInstructions") or []:
        new_text = convert_temperatures(step.get("text") or "")
        if new_text != step.get("text"):
            step["text"], changed = new_text, True
    return changed


async def metricize(client: MealieClient, slug: str, region: str | None = None) -> dict:
    """Fetch, convert and save one recipe. Returns the (possibly updated) recipe."""
    recipe = await client.get_recipe(slug)
    if await make_metric(client, recipe, region):
        recipe = await client.update_recipe(slug, recipe)
    return recipe
