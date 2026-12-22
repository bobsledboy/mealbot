"""Bot-local settings, stored in SQLite. Everything else lives in Mealie."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from mealbot.planner.rules import Rule

DEFAULT_DAYS: tuple[int, ...] = ()  # nothing saved until the user saves default days


@dataclass
class UserPrefs:
    days: tuple[int, ...]  # 0 = Sunday
    servings: int


class State:
    def __init__(self, path: Path, default_servings: int):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._default_servings = default_servings
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_prefs (
                discord_user_id INTEGER PRIMARY KEY,
                days TEXT NOT NULL,
                servings INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS plan_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discord_user_id INTEGER NOT NULL,
                tag TEXT NOT NULL,
                min_count INTEGER NOT NULL,
                max_count INTEGER,
                days TEXT NOT NULL
            );
            """
        )
        self._db.commit()

    def prefs(self, user_id: int) -> UserPrefs:
        row = self._db.execute(
            "SELECT days, servings FROM user_prefs WHERE discord_user_id = ?", (user_id,)
        ).fetchone()
        if not row:
            return UserPrefs(DEFAULT_DAYS, self._default_servings)
        days = tuple(int(d) for d in row[0].split(",") if d != "")
        return UserPrefs(days, row[1])

    def save_prefs(self, user_id: int, prefs: UserPrefs) -> None:
        self._db.execute(
            "INSERT INTO user_prefs (discord_user_id, days, servings) VALUES (?, ?, ?) "
            "ON CONFLICT(discord_user_id) DO UPDATE SET days = excluded.days, servings = excluded.servings",
            (user_id, ",".join(str(d) for d in sorted(prefs.days)), prefs.servings),
        )
        self._db.commit()

    def rules(self, user_id: int) -> list[Rule]:
        rows = self._db.execute(
            "SELECT id, tag, min_count, max_count, days FROM plan_rules WHERE discord_user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
        return [Rule(tag, lo, hi, tuple(int(d) for d in days.split(",") if d != ""), id_)
                for id_, tag, lo, hi, days in rows]

    def add_rule(self, user_id: int, rule: Rule) -> Rule:
        cur = self._db.execute(
            "INSERT INTO plan_rules (discord_user_id, tag, min_count, max_count, days) VALUES (?, ?, ?, ?, ?)",
            (user_id, rule.tag, rule.min, rule.max, ",".join(str(d) for d in sorted(rule.days))),
        )
        self._db.commit()
        return Rule(rule.tag, rule.min, rule.max, rule.days, cur.lastrowid)

    def remove_rule(self, user_id: int, rule_id: int) -> bool:
        cur = self._db.execute("DELETE FROM plan_rules WHERE id = ? AND discord_user_id = ?", (rule_id, user_id))
        self._db.commit()
        return cur.rowcount > 0

    def close(self) -> None:
        self._db.close()
