import pytest

from mealbot.aisles import aisle_rank, guess_aisle, label_foods, label_list, set_aisle
from mealbot.shopping import sorted_items
from mealbot.ui import shopping_view


@pytest.mark.parametrize("name,aisle", [
    ("potatoes", "Fruit & Veg"), ("spring onions", "Fruit & Veg"), ("tomatoes", "Fruit & Veg"),
    ("canned tomatoes", "Pantry"), ("tomato paste", "Pantry"), ("coconut milk", "Pantry"),
    ("milk", "Dairy & Eggs"), ("eggs", "Dairy & Eggs"), ("cheddar cheese", "Dairy & Eggs"),
    ("chicken thighs", "Meat & Seafood"), ("chicken stock", "Pantry"), ("ground beef", "Meat & Seafood"),
    ("bacon", "Deli"), ("frozen peas", "Frozen"), ("peas", "Fruit & Veg"),
    ("dried basil", "Herbs & Spices"), ("basil", "Fruit & Veg"), ("ground cumin", "Herbs & Spices"),
    ("salt", "Herbs & Spices"), ("spaghetti", "Pantry"), ("egg noodles", "Pantry"),
    ("burger buns", "Bakery"), ("white wine", "Drinks"), ("bin bags", "Household"),
    ("laundry powder", "Household"), ("Soy Sauce", "Pantry"),
])
def test_guess_aisle(name, aisle):
    assert guess_aisle(name) == aisle


def test_guess_aisle_unknown():
    assert guess_aisle("unicorn dust") is None
    assert guess_aisle("") is None


def test_aisle_order():
    names = ["Pantry", None, "Zebra", "Fruit & Veg", "Apple aisle", "Frozen"]
    assert sorted(names, key=aisle_rank) == ["Fruit & Veg", "Pantry", "Frozen", "Apple aisle", "Zebra", None]


def test_sorted_items_uses_store_order():
    def it(n, label, checked=False):
        return {"id": n, "display": n, "checked": checked, "label": {"name": label} if label else None}
    sl = {"listItems": [it("rice", "Pantry"), it("misc", None), it("apple", "Fruit & Veg"), it("done", "Bakery", True)]}
    assert [i["id"] for i in sorted_items(sl)] == ["apple", "rice", "misc", "done"]


def test_render_labels_unlabelled_as_other():
    sl = {"id": "0b6f1f8e-2a3b-4c5d-9e8f-0123456789ab", "name": "L", "listItems": [
        {"id": "a", "display": "apple", "label": {"name": "Fruit & Veg"}},
        {"id": "b", "display": "mystery", "label": None}]}
    embed, _ = shopping_view.render(sl, 0)
    assert embed.description.splitlines() == ["__Fruit & Veg__", "☐ apple", "__Other__", "☐ mystery"]


class FakeMealie:
    def __init__(self, foods, items):
        self.foods = {f["id"]: f for f in foods}
        self.label_list = []
        self.items = items
        self.updated_items = []

    async def labels(self):
        return list(self.label_list)

    async def create_label(self, name, color="#959595"):
        label = {"id": f"label-{len(self.label_list)}", "name": name, "color": color}
        self.label_list.append(label)
        return label

    async def all_foods(self):
        return list(self.foods.values())

    async def create_food(self, name):
        food = {"id": f"food-{len(self.foods)}", "name": name, "labelId": None}
        self.foods[food["id"]] = food
        return food

    async def update_food(self, food):
        self.foods[food["id"]] = food
        return food

    async def update_list_items(self, items):
        self.updated_items += items
        for i in items:
            self.items[i["id"]] = i

    async def get_shopping_list(self, list_id):
        return {"id": list_id, "name": "L", "listItems": list(self.items.values())}


def make(foods, items):
    return FakeMealie(foods, {i["id"]: i for i in items})


async def test_label_list_assigns_and_remembers_on_food():
    flour = {"id": "f1", "name": "flour", "labelId": None}
    client = make([flour], [
        {"id": "i1", "food": flour, "display": "flour", "labelId": None, "label": None},
        {"id": "i2", "food": None, "note": "bin bags", "display": "bin bags", "labelId": None, "label": None},
        {"id": "i3", "food": None, "note": "mystery", "display": "mystery", "labelId": None, "label": None},
        {"id": "i4", "food": None, "note": "kale", "display": "kale", "labelId": "mine", "label": {"name": "Mine"}},
    ])
    await label_list(client, {"id": "L", "listItems": list(client.items.values())})
    by_name = {lb["id"]: lb["name"] for lb in client.label_list}
    assert by_name[client.items["i1"]["labelId"]] == "Pantry"
    assert by_name[client.items["i2"]["labelId"]] == "Household"
    assert not client.items["i3"]["labelId"]
    assert client.items["i4"]["labelId"] == "mine"  # the user's own label is left alone
    assert by_name[client.foods["f1"]["labelId"]] == "Pantry"  # remembered for next time


async def test_label_list_nothing_to_do_makes_no_requests():
    client = make([], [{"id": "i", "label": {"name": "Pantry"}, "labelId": "x"}])
    sl = {"id": "L", "listItems": list(client.items.values())}
    assert await label_list(client, sl) is sl
    assert client.label_list == [] and client.updated_items == []


async def test_set_aisle_creates_food_and_moves_list_items():
    client = make([], [{"id": "i1", "food": None, "note": "Bin Bags", "display": "Bin Bags", "labelId": None}])
    sl = await client.get_shopping_list("L")
    label = await set_aisle(client, "bin bags", "Household", sl)
    assert client.items["i1"]["labelId"] == label["id"]
    food = next(iter(client.foods.values()))
    assert food["name"] == "bin bags" and food["labelId"] == label["id"]
    # a later list picks the same aisle up from the food, even over a different guess
    await set_aisle(client, "bin bags", "Pantry", None)
    assert client.foods[food["id"]]["label"]["name"] == "Pantry"


async def test_label_foods_only_touches_unlabelled():
    client = make([{"id": "a", "name": "milk", "labelId": None}, {"id": "b", "name": "rice", "labelId": "mine"},
                   {"id": "c", "name": "unicorn dust", "labelId": None}], [])
    assert await label_foods(client) == 1
    assert client.foods["b"]["labelId"] == "mine" and not client.foods["c"]["labelId"]
