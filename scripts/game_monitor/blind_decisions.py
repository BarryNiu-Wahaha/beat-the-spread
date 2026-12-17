"""One-way local decision log. This module never loads scores or the private replay key."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

CONTROL_KEYS = ("3pt", "2pt", "turnover", "ft", "pace")
WEIGHTS = (.8, 1., 1.2)
CARD_FIELDS = {"case", "home_score", "away_score", "offense", "home", "away", "forecast"}
WINDOW_FIELDS = {"n", "pace", "points", "three", "two", "turnover", "ft"}


def public_card(card):
    """Reject new or nested fields until their suitability for blind display is reviewed."""
    if set(card) != CARD_FIELDS or card["offense"] not in ("home", "away"):
        return False
    for side in ("home", "away"):
        if set(card[side]) != {"half", "previous", "recent"}:
            return False
        for window in card[side].values():
            if set(window) != WINDOW_FIELDS or any(type(x) not in (float, int) for x in window.values()):
                return False
    forecast = card["forecast"]
    return (set(forecast) == {"n", "home_win", "margin", "total"}
            and all(set(forecast[name]) == {"mean", "low", "high"} and
                    all(type(x) in (float, int) for x in forecast[name].values()) for name in ("margin", "total"))
            and all(type(x) in (float, int) for x in (forecast["n"], forecast["home_win"],
                                                       card["home_score"], card["away_score"])))


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def check_choice(data):
    fields = {"ticket", "action", "team", "weights", "reason"}
    if not isinstance(data, dict) or set(data) != fields or not isinstance(data["ticket"], str):
        raise ValueError("Expected a complete decision")
    reason = data["reason"]
    if not isinstance(reason, str) or len(reason) > 300:
        raise ValueError("The reason must be at most 300 characters")
    if data["action"] == "pass":
        if data["team"] is not None or data["weights"] != {}:
            raise ValueError("A pass cannot change the forecast")
    elif data["action"] == "adjust":
        if data["team"] not in ("home", "away") or not reason.strip():
            raise ValueError("Choose a side and give a reason for the change")
        weights = data["weights"]
        if not isinstance(weights, dict) or set(weights) != set(CONTROL_KEYS):
            raise ValueError("Expected five controls")
        if any(type(w) not in (int, float) or w not in WEIGHTS for w in weights.values()):
            raise ValueError("Select 0.8, 1.0 or 1.2 for each control")
        if all(w == 1 for w in weights.values()):
            raise ValueError("Record an explicit pass to keep the baseline")
    else:
        raise ValueError("Choose adjust or pass")


class DecisionBook:
    """Serialize appends, reject stale tickets, and verify the full chain before scoring."""
    def __init__(self, folder):
        self.folder = Path(folder)
        self.deck = json.loads((self.folder / "cards.json").read_text(encoding="utf-8"))
        self.cards = self.deck["cards"]
        if (not self.cards or len({c["case"] for c in self.cards}) != len(self.cards)
                or any(not public_card(c) for c in self.cards)):
            raise ValueError("Invalid deck")
        self.root = fingerprint(self.deck)
        self.database = self.folder / "decisions.sqlite"

    def _records(self, db):
        saved = db.execute("SELECT position, entry, digest FROM decisions ORDER BY position").fetchall()
        previous = self.root
        records = []
        for i, (position, data, digest) in enumerate(saved):
            row = json.loads(data)
            check_choice(row["decision"])
            if (position != i or i >= len(self.cards) or fingerprint(row) != digest
                    or row["previous"] != previous or row["decision"]["ticket"] != self.ticket(i)):
                raise ValueError("Deck or decision history changed")
            records.append(row)
            previous = digest
        return records

    def ticket(self, i):
        return fingerprint([self.root, i, self.cards[i]])

    def records(self, *, require_closed=False):
        rows = []
        if self.database.exists():
            with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                rows = self._records(db)
        if require_closed and len(rows) != len(self.cards):
            raise ValueError(f"Only {len(rows)}/{len(self.cards)} decisions recorded. Outcome access remains closed.")
        return rows

    def snapshot(self):
        n = len(self.records())
        progress = dict(cohort=self.deck["cohort"], done=n, count=len(self.cards))
        if n == len(self.cards):
            return progress
        return dict(**progress, ticket=self.ticket(n), card=self.cards[n])

    def submit(self, data):
        check_choice(data)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS decisions (position INTEGER PRIMARY KEY, "
                       "entry TEXT NOT NULL, digest TEXT UNIQUE NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            saved = self._records(db)
            i = len(saved)
            if i >= len(self.cards) or data["ticket"] != self.ticket(i):
                raise ValueError("This decision has already been recorded or the prompt changed")
            previous = fingerprint(saved[-1]) if saved else self.root
            row = dict(previous=previous, recorded_utc=datetime.now(timezone.utc).isoformat(), decision=data)
            db.execute("INSERT INTO decisions VALUES (?, ?, ?)", (i, json.dumps(row), fingerprint(row)))
        return self.snapshot()
