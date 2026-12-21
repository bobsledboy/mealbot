from mealbot.importer.ingredients import normalize_ingredients


class FakeMealie:
    def __init__(self):
        self.recipe = {"slug": "r", "recipeIngredient": [
            {"note": "2 cloves garlic", "food": None, "unit": None, "quantity": 0, "title": "Base"},
            {"note": "salt and pepper to taste", "food": None},
            {"note": "1 cup Rice", "food": None},
            {"note": "1 tsp cumin", "food": {"id": "f-cumin", "name": "cumin"}},  # already structured
        ]}
        self.foods = [{"id": "f-rice", "name": "rice", "pluralName": None, "aliases": []}]
        self.units = [{"id": "u-cup", "name": "cup", "abbreviation": "c", "aliases": []}]
        self.created = []
        self.saved = None

    async def get_recipe(self, slug):
        return self.recipe

    async def parse_ingredients(self, lines):
        table = {
            "2 cloves garlic": ({"name": "garlic"}, {"name": "clove"}, 2, 0.99),
            "salt and pepper to taste": ({"name": "salt"}, None, 0, 0.7),
            "1 cup Rice": ({"name": "Rice"}, {"name": "cup"}, 1, 0.99),
        }
        out = []
        for line in lines:
            food, unit, qty, conf = table[line]
            out.append({"input": line, "confidence": {"average": conf},
                        "ingredient": {"food": food, "unit": unit, "quantity": qty, "note": ""}})
        return out

    async def all_foods(self):
        return self.foods

    async def all_units(self):
        return self.units

    async def create_food(self, name):
        self.created.append(("food", name))
        return {"id": f"f-{name}", "name": name}

    async def create_unit(self, name):
        self.created.append(("unit", name))
        return {"id": f"u-{name}", "name": name}

    async def update_recipe(self, slug, recipe):
        self.saved = recipe
        return recipe


async def test_normalize():
    m = FakeMealie()
    result = await normalize_ingredients(m, "r")
    ings = m.saved["recipeIngredient"]
    assert ings[0]["food"]["id"] == "f-garlic" and ings[0]["unit"]["id"] == "u-clove"
    assert ings[0]["title"] == "Base" and ings[0]["originalText"] == "2 cloves garlic"
    assert ings[1]["food"] is None  # low confidence: kept as text, pepper not lost
    assert ings[2]["food"]["id"] == "f-rice" and ings[2]["unit"]["id"] == "u-cup"  # matched case-insensitively
    assert ings[3]["food"]["id"] == "f-cumin"
    assert result.unparsed == ["salt and pepper to taste"]
    assert result.parsed == 2
    assert m.created == [("food", "garlic"), ("unit", "clove")]
