"""Parse the plain-text recipe template used by `/recipe paste`.

    Title: Chicken Tikka Masala
    Description: optional one-liner
    Servings: 4
    Prep: 20 min
    Cook: 40 min
    Total: 1 hr
    Tags: indian, chicken
    Ingredients:
    # Marinade                 <- optional group heading
    - 1.5 lb chicken thighs
    - 1 cup plain yogurt
    Instructions:
    1. Marinate the chicken...
    2. ...
    Notes: Better the next day.
    Source: Cookbook name, p. 112   (or a URL)

Field names are case-insensitive. Ingredients and Instructions are block fields: every
line after them belongs to them until the next field name. Notes may also be a block.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_SINGLE = {"title", "name", "description", "servings", "serves", "yield", "prep", "cook", "total", "tags", "source"}
_BLOCK = {"ingredients", "instructions", "directions", "method", "steps", "notes"}
_FIELD_RE = re.compile(r"^\s*([A-Za-z ]+?)\s*:\s*(.*)$")
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|step\s*\d+[:.)]?)\s*", re.IGNORECASE)
_URL_RE = re.compile(r"^https?://\S+$")


class TemplateError(ValueError):
    pass


@dataclass
class Ingredient:
    text: str
    title: str | None = None  # group heading this ingredient starts, if any


@dataclass
class ParsedRecipe:
    name: str
    description: str = ""
    servings: float | None = None
    prep: str = ""
    cook: str = ""
    total: str = ""
    tags: list[str] = field(default_factory=list)
    ingredients: list[Ingredient] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)
    notes: str = ""
    source: str = ""

    @property
    def source_url(self) -> str | None:
        return self.source if _URL_RE.match(self.source) else None


def _canonical(name: str) -> str | None:
    key = name.strip().lower()
    aliases = {
        "name": "title",
        "serves": "servings",
        "yield": "servings",
        "directions": "instructions",
        "method": "instructions",
        "steps": "instructions",
        "prep time": "prep",
        "cook time": "cook",
        "total time": "total",
    }
    key = aliases.get(key, key)
    return key if key in _SINGLE | _BLOCK else None


def _number(text: str) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", text)
    return float(m.group()) if m else None


def parse_template(text: str) -> ParsedRecipe:
    fields: dict[str, str] = {}
    blocks: dict[str, list[str]] = {}
    current: str | None = None

    for raw in text.splitlines():
        line = raw.rstrip()
        m = _FIELD_RE.match(line)
        key = _canonical(m.group(1)) if m else None
        if key:
            value = m.group(2).strip()
            if key in _BLOCK:
                current = key
                blocks.setdefault(key, [])
                if value:
                    blocks[key].append(value)
            else:
                current = None
                fields[key] = value
            continue
        if current and line.strip():
            blocks[current].append(line.strip())

    name = fields.get("title", "").strip()
    if not name:
        raise TemplateError("The recipe needs a `Title:` line.")

    ingredients: list[Ingredient] = []
    pending_title: str | None = None
    for line in blocks.get("ingredients", []):
        if line.startswith("#"):
            pending_title = line.lstrip("#").strip() or None
            continue
        if line.endswith(":") and not _BULLET_RE.match(line):
            pending_title = line[:-1].strip() or None
            continue
        ingredients.append(Ingredient(_BULLET_RE.sub("", line, count=1).strip(), pending_title))
        pending_title = None
    if not ingredients:
        raise TemplateError("The recipe needs an `Ingredients:` section with at least one line.")

    instructions = [_BULLET_RE.sub("", line, count=1).strip() for line in blocks.get("instructions", [])]
    instructions = [s for s in instructions if s]

    tags = [t.strip() for t in re.split(r"[,;]", fields.get("tags", "")) if t.strip()]

    return ParsedRecipe(
        name=name,
        description=fields.get("description", ""),
        servings=_number(fields.get("servings", "")),
        prep=fields.get("prep", ""),
        cook=fields.get("cook", ""),
        total=fields.get("total", ""),
        tags=tags,
        ingredients=ingredients,
        instructions=instructions,
        notes="\n".join(blocks.get("notes", [])),
        source=fields.get("source", ""),
    )


def looks_like_json(text: str) -> bool:
    return text.lstrip().startswith(("{", "["))


CHATBOT_PROMPT = """\
Read this recipe and write it out in exactly this format. Use only these field names, \
one ingredient per line starting with "- ", and numbered steps. Leave out any field \
you can't find. Don't add commentary.

Title: <recipe name>
Description: <one sentence, optional>
Servings: <number>
Prep: <e.g. 20 min>
Cook: <e.g. 40 min>
Tags: <comma-separated, e.g. indian, chicken>
Ingredients:
# <optional group heading, e.g. Marinade>
- <amount unit ingredient, e.g. 1.5 lb chicken thighs>
Instructions:
1. <step>
2. <step>
Notes: <optional>
Source: <book title and page, or URL>
"""
