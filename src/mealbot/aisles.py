"""Supermarket aisles (Australian layout) and a keyword guess of which aisle a food is in.

No AI: a food's name is matched against the phrase lists below. The longest matching
phrase wins ("coconut milk" is Pantry although "milk" is Dairy); a tie goes to the
aisle listed first. Guesses are saved on the Mealie food as its label, so a wrong one
is fixed once with `/aisle set` and sticks. Anything the user already labelled in
Mealie is left alone.
"""

from __future__ import annotations

import re

from mealbot.mealie.client import MealieClient

# (name, colour). Order here is the order of the list on screen, roughly a walk through
# a Coles/Woolworths.
AISLES: list[tuple[str, str]] = [
    ("Fruit & Veg", "#4caf50"),
    ("Bakery", "#d2a24c"),
    ("Meat & Seafood", "#e57373"),
    ("Deli", "#ba68c8"),
    ("Dairy & Eggs", "#64b5f6"),
    ("Pantry", "#ff9800"),
    ("Herbs & Spices", "#a1887f"),
    ("Frozen", "#4dd0e1"),
    ("Drinks", "#7986cb"),
    ("Household", "#90a4ae"),
]
AISLE_NAMES = [n for n, _ in AISLES]
_COLOURS = dict(AISLES)

# (aisle, phrases). Phrases match whole words, ignoring plurals. The longest phrase wins; when
# two are as long the rule listed first wins, so the first three rules hold the words that
# change a food's aisle (frozen peas, chicken stock, ground cumin) and must beat the food itself.
_RULES: list[tuple[str, str]] = [
    # Modifiers that override the food they describe (frozen peas, canned tomatoes, dried basil).
    ("Frozen", "frozen ice cream|ice-cream|gelato|sorbet|icy pole|frozen"),
    ("Pantry", "canned|tinned|tin of|can of|jarred|stock|broth|bouillon|passata|puree|paste|soup|"
               "sauce|dressing|marinade|vinegar|oil|jam|syrup|chutney|relish|salsa|noodle|pasta|flour|"
               "coconut milk|coconut cream|condensed milk|evaporated milk|peanut butter|almond butter|"
               "dried fruit|dried apricot|dried cranberry|dried fig|dried mango|baked bean"),
    ("Herbs & Spices", "dried|ground|powder|chilli flake|chili flake|pepper flake|"
                       "cumin|coriander seed|turmeric|paprika|cinnamon|nutmeg|cardamom|clove|allspice|"
                       "garam masala|curry powder|curry paste|five spice|mixed spice|mixed herb|italian herb|"
                       "herbes de provence|oregano|bay leaf|bay leaves|saffron|sumac|za'atar|zaatar|fennel seed|"
                       "mustard seed|cayenne|peppercorn|black pepper|white pepper|salt|vanilla|"
                       "star anise|caraway|dukkah|chilli powder|taco seasoning|seasoning|spice"),
    ("Fruit & Veg", "apple|banana|orange|lemon|lime|mandarin|grapefruit|pear|peach|nectarine|plum|apricot|"
                    "mango|pineapple|melon|watermelon|rockmelon|grape|berry|strawberry|blueberry|raspberry|"
                    "kiwi|avocado|passionfruit|cherry|fig|pomegranate|papaya|"
                    "tomato|onion|shallot|spring onion|scallion|leek|garlic|ginger|potato|sweet potato|carrot|"
                    "pumpkin|squash|zucchini|courgette|eggplant|aubergine|capsicum|bell pepper|chilli|chili|"
                    "cucumber|celery|lettuce|cos|rocket|spinach|kale|silverbeet|chard|cabbage|bok choy|"
                    "pak choy|wombok|broccoli|broccolini|cauliflower|brussels sprout|asparagus|green bean|"
                    "snow pea|sugar snap|pea|corn|beetroot|radish|turnip|swede|parsnip|fennel|"
                    "red pepper|green pepper|yellow pepper|mushroom|sprout|salad|"
                    "herb|basil|parsley|coriander|mint|dill|chive|rosemary|thyme|sage|"
                    "tarragon|lemongrass|curry leaf|kaffir lime|vegetable|fruit|veg"),
    ("Bakery", "bread|roll|bun|baguette|sourdough|ciabatta|focaccia|wrap|tortilla|pita|pitta|naan|"
               "flatbread|roti|crumpet|muffin|bagel|croissant|brioche|pizza base|pizza dough|turkish bread|"
               "breadcrumb|panko|wonton wrapper|spring roll wrapper|dumpling wrapper"),
    ("Meat & Seafood", "chicken|beef|pork|lamb|veal|turkey|duck|mince|steak|sausage|snag|rib|brisket|"
                       "schnitzel|drumstick|thigh|breast|wing|diced meat|meatball|rump|sirloin|fillet|"
                       "ground beef|ground pork|ground lamb|ground chicken|ground turkey|ground meat|"
                       "fish|salmon|tuna|barramundi|snapper|cod|whiting|basa|prawn|shrimp|squid|calamari|"
                       "mussel|oyster|scallop|crab|lobster|octopus|seafood|anchovy|sardine|meat"),
    ("Deli", "bacon|ham|prosciutto|salami|chorizo|pancetta|pepperoni|kabana|mortadella|deli|"
             "olive|antipasto|hummus|dip|tzatziki|sun-dried|sundried|feta|haloumi|halloumi|"
             "pastrami|cabanossi|smoked salmon|sauerkraut|kimchi|pickle|gherkin|caper"),
    ("Dairy & Eggs", "milk|cream|sour cream|yoghurt|yogurt|butter|margarine|cheese|cheddar|mozzarella|"
                     "parmesan|ricotta|cottage|cream cheese|mascarpone|halloumi|egg|custard|buttermilk|"
                     "ghee|paneer|dairy"),
    ("Pantry", "flour|sugar|rice|pasta|spaghetti|penne|fusilli|macaroni|lasagne|noodle|vermicelli|couscous|"
               "quinoa|oat|cereal|muesli|granola|barley|bulgur|polenta|semolina|cornflour|baking powder|"
               "bicarb|baking soda|yeast|cocoa|chocolate|honey|maple syrup|golden syrup|jam|vegemite|"
               "nutella|spread|oil|vinegar|sauce|mustard|mayonnaise|mayo|ketchup|chutney|relish|salsa|"
               "marinade|dressing|nut|almond|cashew|walnut|pecan|peanut|pistachio|seed|sesame|tahini|"
               "raisin|sultana|date|currant|cracker|biscuit|chip|crisp|popcorn|tofu|tempeh|"
               "bean|lentil|chickpea|coconut|seaweed|nori|miso|mirin|sake|gochujang|curry|tamarind|"
               "gelatine|icing|sprinkle|food colouring|cornstarch|stuffing|taco shell|taco kit|"
               "tortilla chip|rice paper|panko|olive oil|sweetener"),
    ("Drinks", "wine|beer|cider|spirit|vodka|gin|rum|whisky|whiskey|brandy|juice|soft drink|soda|cola|"
               "lemonade|tonic|water|sparkling|coffee|tea|kombucha|cordial|energy drink|stout|champagne|"
               "prosecco|liqueur"),
    ("Household", "laundry powder|washing powder|dishwasher powder|"
                  "bin bag|garbage bag|rubbish bag|toilet paper|toilet roll|paper towel|kitchen towel|tissue|"
                  "napkin|cling wrap|glad wrap|foil|baking paper|baking tray liner|zip lock|ziplock|"
                  "sandwich bag|dishwasher|dishwashing|detergent|laundry|washing powder|fabric softener|"
                  "sponge|scourer|bleach|cleaner|spray|wipes|toothpaste|toothbrush|shampoo|conditioner|"
                  "soap|body wash|deodorant|razor|tampon|pad|nappy|nappies|batteries|light bulb|candle|"
                  "matches|dog food|cat food|pet food|cat litter|sunscreen|panadol|paracetamol|vitamin"),
]



def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("oes", "ses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9'\-]+", text.lower().replace("’", "'"))]


def _build_index() -> list[tuple[tuple[str, ...], str, int]]:
    index = []
    for order, (aisle, phrases) in enumerate(_RULES):
        for phrase in phrases.split("|"):
            tokens = tuple(_tokens(phrase))
            if tokens:
                index.append((tokens, aisle, order))
    return index


_INDEX = _build_index()


def guess_aisle(name: str) -> str | None:
    """The aisle a food probably lives in, or None when nothing matches."""
    words = _tokens(name)
    best: tuple[int, int, str] | None = None  # (words, -rule order, aisle)
    for tokens, aisle, order in _INDEX:
        n = len(tokens)
        for i in range(len(words) - n + 1):
            if tuple(words[i : i + n]) == tokens:
                score = (n, -order, aisle)
                if best is None or score[:2] > best[:2]:
                    best = score
                break
    return best[2] if best else None


def aisle_rank(label_name: str | None) -> tuple[int, str]:
    """Sort key: known aisles in store order, then other labels A-Z, then no label."""
    if not label_name:
        return (1000, "")
    try:
        return (AISLE_NAMES.index(label_name), "")
    except ValueError:
        return (100, label_name.lower())


# ---- applying aisles in Mealie ----------------------------------------------------------


async def ensure_labels(client: MealieClient, names: set[str]) -> dict[str, dict]:
    """Mealie labels by lower-cased name, creating any of `names` that are missing."""
    labels = {lb["name"].lower(): lb for lb in await client.labels()}
    for name in sorted(names):
        if name.lower() not in labels:
            labels[name.lower()] = await client.create_label(name, _COLOURS.get(name, "#959595"))
    return labels


def _item_text(item: dict) -> str:
    food = item.get("food") or {}
    return food.get("name") or item.get("note") or item.get("display") or ""


async def label_list(client: MealieClient, sl: dict) -> dict:
    """Give every unlabelled item on a list an aisle, and remember it on the item's food.

    Returns the list, re-read if anything changed. Never touches an item that has a label.
    """
    items = [i for i in sl.get("listItems") or [] if not i.get("labelId") and not i.get("label")]
    if not items:
        return sl
    foods = {f["name"].lower(): f for f in await client.all_foods()}
    guesses: dict[str, str] = {}  # item id -> aisle name, or an existing label id
    existing: dict[str, str] = {}
    for item in items:
        food = foods.get(_item_text(item).lower()) or item.get("food")
        if food and food.get("labelId"):
            existing[item["id"]] = food["labelId"]
            continue
        aisle = guess_aisle(_item_text(item))
        if aisle:
            guesses[item["id"]] = aisle
    if not guesses and not existing:
        return sl
    labels = await ensure_labels(client, set(guesses.values()))
    changed, foods_done = [], set()
    for item in items:
        if item["id"] in existing:
            label_id = existing[item["id"]]
        elif item["id"] in guesses:
            label = labels[guesses[item["id"]].lower()]
            label_id = label["id"]
            food = foods.get(_item_text(item).lower()) or item.get("food")
            if food and food.get("id") and food["id"] not in foods_done:
                foods_done.add(food["id"])
                full = next((f for f in foods.values() if f["id"] == food["id"]), food)
                await client.update_food({**full, "labelId": label_id, "label": label})
        else:
            continue
        item["labelId"] = label_id
        changed.append(item)
    await client.update_list_items(changed)
    return await client.get_shopping_list(sl["id"])


async def label_foods(client: MealieClient) -> int:
    """Label every food that has no label yet. Returns how many were labelled."""
    foods = [f for f in await client.all_foods() if not f.get("labelId")]
    guesses = {f["id"]: guess_aisle(f["name"]) for f in foods}
    labels = await ensure_labels(client, {a for a in guesses.values() if a})
    count = 0
    for food in foods:
        aisle = guesses[food["id"]]
        if aisle:
            label = labels[aisle.lower()]
            await client.update_food({**food, "labelId": label["id"], "label": label})
            count += 1
    return count


async def set_aisle(client: MealieClient, name: str, aisle: str, list_: dict | None) -> dict:
    """Put a food (created if new) in an aisle, and move its items on `list_` there too."""
    label = (await ensure_labels(client, {aisle}))[aisle.lower()]
    food = next((f for f in await client.all_foods() if f["name"].lower() == name.lower()), None)
    food = food or await client.create_food(name)
    await client.update_food({**food, "labelId": label["id"], "label": label})
    if list_:
        moved = []
        for item in list_.get("listItems") or []:
            same_food = (item.get("food") or {}).get("id") == food["id"]
            if same_food or (not item.get("food") and _item_text(item).lower() == food["name"].lower()):
                item["labelId"] = label["id"]
                moved.append(item)
        await client.update_list_items(moved)
    return label
