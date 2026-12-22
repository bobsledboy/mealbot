from mealbot.importer.metric import convert_ingredient, convert_temperatures, make_metric, region_of

CUP = {"name": "cup", "abbreviation": "c", "aliases": []}
OZ = {"name": "ounce", "abbreviation": "oz", "aliases": []}
LB = {"name": "pound", "abbreviation": "lb", "aliases": []}
TBSP = {"name": "tablespoon", "abbreviation": "tbsp", "aliases": []}
TSP = {"name": "teaspoon", "abbreviation": "tsp", "aliases": []}


def conv(unit, qty, text="", region="us"):
    c = convert_ingredient({"unit": unit, "quantity": qty, "originalText": text, "note": ""}, region)
    return c and (c.unit, c.quantity)


def test_us_conversions():
    assert conv(CUP, 1) == ("milliliter", 240)
    assert conv(CUP, 0.25) == ("milliliter", 60)
    assert conv(CUP, 5) == ("liter", 1.2)
    assert conv(OZ, 8) == ("gram", 225)
    assert conv(LB, 2) == ("gram", 905) or conv(LB, 2) == ("gram", 910)
    assert conv(LB, 3) == ("kilogram", 1.36)
    assert conv(TBSP, 2) == ("milliliter", 30)
    assert conv(TSP, 1) is None


def test_australian_sources_keep_cup_and_tablespoon():
    assert conv(CUP, 1, region="au") is None
    assert conv(TBSP, 2, region="au") is None
    assert conv(OZ, 8, region="au") == ("gram", 225)


def test_metric_amount_in_text_wins():
    c = convert_ingredient(
        {"unit": CUP, "quantity": 1, "note": "(235 ml) milk", "originalText": "1 cup (235ml) milk"}, "us")
    assert (c.unit, c.quantity, c.note) == ("milliliter", 235, "milk")
    c = convert_ingredient(
        {"unit": LB, "quantity": 1, "note": "/ 0.5 kg", "originalText": "1 lb / 0.5 kg beef"}, "us")
    assert (c.unit, c.quantity) == ("gram", 500)


def test_temperatures():
    assert convert_temperatures("Bake at 350°F for 20 minutes, then 425 degrees F.") == \
        "Bake at 180°C for 20 minutes, then 220°C."
    assert convert_temperatures("Cook 350 g") == "Cook 350 g"


def test_region():
    assert region_of("https://www.taste.com.au/x") == "au"
    assert region_of("https://www.bbc.co.uk/x") == "uk"
    assert region_of(None) == "us"


class Fake:
    async def all_units(self):
        return [{"id": "u-ml", "name": "milliliter", "abbreviation": "ml", "aliases": []}]

    async def create_unit(self, name):
        return {"id": f"u-{name}", "name": name}


async def test_make_metric_recipe():
    recipe = {
        "orgURL": "https://example.com/r",
        "recipeIngredient": [{"unit": CUP, "quantity": 2, "originalText": "2 cups milk", "note": ""},
                             {"unit": TSP, "quantity": 1, "originalText": "1 tsp salt", "note": ""}],
        "recipeInstructions": [{"text": "Preheat oven to 400°F."}],
    }
    assert await make_metric(Fake(), recipe)
    assert recipe["recipeIngredient"][0]["unit"]["id"] == "u-ml"
    assert recipe["recipeIngredient"][0]["quantity"] == 480
    assert recipe["recipeIngredient"][1]["unit"] is TSP
    assert recipe["recipeInstructions"][0]["text"] == "Preheat oven to 200°C."
    assert not await make_metric(Fake(), recipe)


def test_detect():
    from mealbot.importer.metric import detect
    d = detect({"orgURL": "https://x.com.au/r", "recipeIngredient": [{"unit": CUP}, {"unit": TSP}],
                "recipeInstructions": [{"text": "Bake at 350°F"}]})
    assert (d.region, d.units, d.temperatures, d.already_metric) == ("au", ["cup"], True, False)
    assert detect({"recipeIngredient": [{"unit": TSP}, {"unit": None}]}).already_metric
