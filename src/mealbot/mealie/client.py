"""Thin async client for the parts of the Mealie v3 REST API that mealbot uses.

Mealie returns camelCase JSON. Recipes are passed around as plain dicts so that a
GET -> modify -> PUT round trip never drops fields this client doesn't know about.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

import httpx

log = logging.getLogger(__name__)

# Mealie versions this client has been tested against (major.minor).
TESTED_VERSIONS = ("3.33",)


class MealieError(Exception):
    """An error response from Mealie, with a human-readable message."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict):
        return str(detail.get("message") or detail)
    if isinstance(detail, list) and detail:
        return "; ".join(str(d.get("msg", d)) for d in detail if isinstance(d, dict)) or str(detail)
    return str(detail or body)


class MealieClient:
    def __init__(self, base_url: str, token: str, *, transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/api",
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(30.0, read=120.0),  # scraping a URL can be slow
            transport=transport,
        )
        self._self: dict[str, Any] | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as e:
            raise MealieError(f"Could not reach Mealie: {e}") from e
        if resp.status_code >= 400:
            raise MealieError(_error_message(resp), resp.status_code)
        if not resp.content:
            return None
        if "json" in resp.headers.get("content-type", ""):
            return resp.json()
        return resp.content

    async def _get_all(self, path: str, params: dict[str, Any] | None = None) -> list[dict]:
        data = await self._request("GET", path, params={**(params or {}), "perPage": -1})
        return data["items"]

    # ---- app / user -------------------------------------------------------------------

    async def about(self) -> dict:
        return await self._request("GET", "/app/about")

    async def me(self) -> dict:
        if self._self is None:
            self._self = await self._request("GET", "/users/self")
        return self._self

    # ---- recipes ------------------------------------------------------------------------

    async def create_recipe_from_url(self, url: str) -> str:
        """Scrape a recipe page. Returns the new recipe's slug."""
        return await self._request("POST", "/recipes/create/url", json={"url": url, "includeTags": True})

    async def create_recipe_from_json(self, data: str) -> str:
        """Create a recipe from schema.org Recipe JSON (or a page's HTML). Returns the slug."""
        return await self._request(
            "POST", "/recipes/create/html-or-json", json={"data": data, "includeTags": True}
        )

    async def create_recipe(self, name: str) -> str:
        """Create an empty recipe. Returns the slug."""
        return await self._request("POST", "/recipes", json={"name": name})

    async def get_recipe(self, slug: str) -> dict:
        return await self._request("GET", f"/recipes/{slug}")

    async def update_recipe(self, slug: str, recipe: dict) -> dict:
        return await self._request("PUT", f"/recipes/{slug}", json=recipe)

    async def patch_recipe(self, slug: str, changes: dict) -> dict:
        return await self._request("PATCH", f"/recipes/{slug}", json=changes)

    async def delete_recipe(self, slug: str) -> None:
        await self._request("DELETE", f"/recipes/{slug}")

    async def search_recipes(self, query: str, limit: int = 10) -> list[dict]:
        data = await self._request(
            "GET",
            "/recipes",
            params={"search": query, "perPage": limit, "orderBy": "name", "orderDirection": "asc"},
        )
        return data["items"]

    async def all_recipes(self) -> list[dict]:
        return await self._get_all("/recipes", {"orderBy": "name", "orderDirection": "asc"})

    async def recipe_image(self, recipe_id: str) -> bytes | None:
        try:
            data = await self._request("GET", f"/media/recipes/{recipe_id}/images/min-original.webp")
        except MealieError:
            return None
        return data if isinstance(data, bytes) and data else None

    async def set_last_made(self, slug: str, when: dt.datetime) -> dict:
        return await self._request("PATCH", f"/recipes/{slug}/last-made", json={"timestamp": when.isoformat()})

    async def last_made(self, slug: str) -> dt.datetime | None:
        data = await self._request("GET", f"/households/self/recipes/{slug}")
        value = data.get("lastMade")
        return dt.datetime.fromisoformat(value) if value else None

    async def recipes_made_since(self, since: dt.date) -> set[str]:
        """Ids of recipes this household marked as made on or after `since`."""
        items = await self._get_all("/recipes", {"queryFilter": f'lastMade >= "{since.isoformat()}"'})
        return {r["id"] for r in items}

    async def set_rating(self, slug: str, rating: float) -> None:
        me = await self.me()
        await self._request("POST", f"/users/{me['id']}/ratings/{slug}", json={"rating": rating})

    async def my_ratings(self) -> dict[str, float]:
        """recipe id -> this user's rating."""
        data = await self._request("GET", "/users/self/ratings")
        return {r["recipeId"]: r["rating"] for r in data["ratings"] if r.get("rating")}

    async def all_tags(self) -> list[dict]:
        return await self._get_all("/organizers/tags")

    async def get_or_create_tag(self, name: str) -> dict:
        for tag in await self._get_all("/organizers/tags", {"search": name}):
            if tag["name"].lower() == name.lower():
                return tag
        return await self._request("POST", "/organizers/tags", json={"name": name})

    # ---- ingredients --------------------------------------------------------------------

    async def parse_ingredients(self, lines: list[str]) -> list[dict]:
        return await self._request("POST", "/parser/ingredients", json={"parser": "nlp", "ingredients": lines})

    async def all_foods(self) -> list[dict]:
        return await self._get_all("/foods")

    async def search_foods(self, query: str, limit: int = 25) -> list[dict]:
        data = await self._request("GET", "/foods", params={"search": query, "perPage": limit})
        return data["items"]

    async def create_food(self, name: str) -> dict:
        return await self._request("POST", "/foods", json={"name": name})

    async def update_food(self, food: dict) -> dict:
        return await self._request("PUT", f"/foods/{food['id']}", json=food)

    async def labels(self) -> list[dict]:
        return await self._get_all("/groups/labels")

    async def create_label(self, name: str, color: str = "#959595") -> dict:
        return await self._request("POST", "/groups/labels", json={"name": name, "color": color})

    async def all_units(self) -> list[dict]:
        return await self._get_all("/units")

    async def create_unit(self, name: str) -> dict:
        return await self._request("POST", "/units", json={"name": name})

    # ---- meal plans ---------------------------------------------------------------------

    async def mealplans(self, start: dt.date, end: dt.date) -> list[dict]:
        return await self._get_all(
            "/households/mealplans",
            {"start_date": start.isoformat(), "end_date": end.isoformat(), "orderBy": "date"},
        )

    async def create_mealplan(
        self, day: dt.date, recipe_id: str, scale: float = 1.0, entry_type: str = "dinner"
    ) -> dict:
        return await self._request(
            "POST",
            "/households/mealplans",
            json={"date": day.isoformat(), "entryType": entry_type, "recipeId": recipe_id, "recipeScale": scale},
        )

    async def delete_mealplan(self, entry_id: int) -> None:
        await self._request("DELETE", f"/households/mealplans/{entry_id}")

    # ---- shopping lists -----------------------------------------------------------------

    async def shopping_lists(self) -> list[dict]:
        return await self._get_all("/households/shopping/lists")

    async def create_shopping_list(self, name: str) -> dict:
        return await self._request("POST", "/households/shopping/lists", json={"name": name})

    async def get_shopping_list(self, list_id: str) -> dict:
        return await self._request("GET", f"/households/shopping/lists/{list_id}")

    async def delete_shopping_list(self, list_id: str) -> None:
        await self._request("DELETE", f"/households/shopping/lists/{list_id}")

    async def add_recipes_to_list(self, list_id: str, recipes: list[tuple[str, float]]) -> dict:
        """Add (recipe_id, scale) pairs. Mealie merges matching items and skips on-hand foods."""
        body = [{"recipeId": rid, "recipeIncrementQuantity": scale} for rid, scale in recipes]
        return await self._request("POST", f"/households/shopping/lists/{list_id}/recipe", json=body)

    async def remove_recipe_from_list(self, list_id: str, recipe_id: str, scale: float = 1.0) -> dict:
        return await self._request(
            "POST",
            f"/households/shopping/lists/{list_id}/recipe/{recipe_id}/delete",
            json={"recipeDecrementQuantity": scale},
        )

    async def add_list_items(self, list_id: str, notes: list[str]) -> None:
        """Add free-text items (milk, bin bags…) that aren't tied to a recipe."""
        if notes:
            body = [{"shoppingListId": list_id, "note": n, "isFood": False, "quantity": 0} for n in notes]
            await self._request("POST", "/households/shopping/items/create-bulk", json=body)

    async def update_list_items(self, items: list[dict]) -> None:
        if items:
            await self._request("PUT", "/households/shopping/items", json=items)

    async def delete_list_items(self, item_ids: list[str]) -> None:
        if item_ids:
            await self._request("DELETE", "/households/shopping/items", params={"ids": item_ids})


def version_is_tested(version: str) -> bool:
    return any(version.lstrip("v").startswith(v) for v in TESTED_VERSIONS)
