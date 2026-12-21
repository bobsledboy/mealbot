import pytest

from mealbot.importer.template import TemplateError, looks_like_json, parse_template

FULL = """\
Title: Chicken Tikka Masala
Description: Weeknight curry.
Serves: 4 people
Prep time: 20 min
Cook: 40 min
Tags: indian; chicken,  weeknight
Ingredients:
# Marinade
- 1.5 lb chicken thighs
* 1 cup plain yogurt
Sauce:
- 1 can tomatoes
Instructions:
1. Marinate the chicken.
2) Cook it.
Step 3: Serve.
Notes:
Better the next day.
Freezes well.
Source: https://example.com/tikka
"""


def test_full_template():
    r = parse_template(FULL)
    assert r.name == "Chicken Tikka Masala"
    assert r.description == "Weeknight curry."
    assert r.servings == 4
    assert (r.prep, r.cook) == ("20 min", "40 min")
    assert r.tags == ["indian", "chicken", "weeknight"]
    assert [(i.text, i.title) for i in r.ingredients] == [
        ("1.5 lb chicken thighs", "Marinade"),
        ("1 cup plain yogurt", None),
        ("1 can tomatoes", "Sauce"),
    ]
    assert r.instructions == ["Marinate the chicken.", "Cook it.", "Serve."]
    assert r.notes == "Better the next day.\nFreezes well."
    assert r.source_url == "https://example.com/tikka"


def test_source_that_is_not_a_url():
    r = parse_template("Title: X\nIngredients:\n- 1 egg\nSource: Grandma's book, p. 4")
    assert r.source_url is None
    assert r.source == "Grandma's book, p. 4"


def test_ingredient_on_same_line_as_heading_and_unbulleted_lines():
    r = parse_template("title: Toast\ningredients: 1 slice bread\nbutter\ninstructions: Toast it.")
    assert [i.text for i in r.ingredients] == ["1 slice bread", "butter"]
    assert r.instructions == ["Toast it."]


def test_quantities_are_not_stripped_as_step_numbers():
    r = parse_template("Title: X\nIngredients:\n- 2 eggs\n- 1.5 cups milk")
    assert [i.text for i in r.ingredients] == ["2 eggs", "1.5 cups milk"]


@pytest.mark.parametrize("text", ["Ingredients:\n- 1 egg", "Title: X\nInstructions:\n1. Nothing"])
def test_missing_required_parts(text):
    with pytest.raises(TemplateError):
        parse_template(text)


def test_looks_like_json():
    assert looks_like_json('  {"@type": "Recipe"}')
    assert not looks_like_json("Title: X")
