#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests>=2.31",
#     "pyyaml>=6.0",
# ]
# ///

"""meal-planner wrapper around the vendored grocery_deals fetcher.

All plugin logic lives here; ``grocery_deals.py`` is vendored verbatim and
never edited (KTD2). This module owns config reading, the deal-snapshot
validation gate, and the snapshot writer. Later units extend it with the
board builder, shopping-list/forecast, and meal-card updates.

Everything reads and writes relative to a *data home* directory — the git
repo the user runs sessions from (KTD3).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

# The vendored fetcher sits beside this file inside the plugin.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import grocery_deals  # noqa: E402
from grocery_deals import Deal  # noqa: E402,F401  (re-exported for callers/tests)

DEFAULT_STORES = ("publix", "kroger")
_WEEKDAY = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

Fetcher = Callable[[str, str], list[Deal]]


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

def week_anchor(today: date, anchor: str = "wednesday") -> date:
    """Most recent ``anchor`` weekday on or before ``today``.

    Weeks are keyed to the flyer drop (Wednesday), not Sunday — so a snapshot
    taken any day Wed..Tue belongs to that Wednesday's file.
    """
    target = _WEEKDAY[anchor.lower()]
    delta = (today.weekday() - target) % 7
    return today - timedelta(days=delta)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(data_home: Path) -> dict[str, Any]:
    """Read ``<data_home>/config.yml``. Raise ValueError on a missing ZIP."""
    path = Path(data_home) / "config.yml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    data = data or {}
    zip_code = str(data.get("zip") or "").strip()
    if not zip_code:
        raise ValueError(
            f"config.yml is missing a zip code (looked in {path}); "
            "run /meal-planner:init to set it"
        )
    data["zip"] = zip_code
    data.setdefault("stores", list(DEFAULT_STORES))
    data.setdefault("week_anchor", "wednesday")
    return data


# ---------------------------------------------------------------------------
# Fetch + validation gate
# ---------------------------------------------------------------------------

def _default_fetcher(store: str, zip_code: str) -> list[Deal]:
    fn = {
        "publix": grocery_deals.get_publix_deals,
        "kroger": grocery_deals.get_kroger_deals,
    }.get(store)
    if fn is None:
        raise ValueError(f"unsupported store: {store}")
    return fn(zip_code)


def validate(deals_by_store: dict[str, list[Deal]], expected: Iterable[str]) -> tuple[bool, str | None]:
    """Return (ok, reason). Defends against documented Flipp drift (R7)."""
    for store in expected:
        if not deals_by_store.get(store):
            return False, f"missing merchant: {store} returned no deals"

    all_deals = [d for deals in deals_by_store.values() for d in deals]
    if all_deals and all(not (d.product_name or "").strip() for d in all_deals):
        return False, "flyer data suspect: all product names are empty"
    if all_deals and all(d.sale_price is None and d.regular_price is None for d in all_deals):
        return False, "flyer data suspect: no plausible prices"
    return True, None


# ---------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------

def snapshot(
    data_home: Path,
    *,
    today: date | None = None,
    fetcher: Fetcher | None = None,
) -> dict[str, Any]:
    """Fetch both stores, run the validation gate, write the raw snapshot.

    The raw file (``deals/YYYY-MM-DD.json``, Wednesday-keyed) is a flat list of
    ``Deal.to_dict()`` (KTD4) and is written regardless of the gate result so
    it is always available for cross-reference. The suspect status is returned
    for the calling skill to surface (R7).
    """
    data_home = Path(data_home)
    cfg = load_config(data_home)
    today = today or date.today()
    stores = cfg["stores"]

    fetch = fetcher or _default_fetcher
    deals_by_store = {store: fetch(store, cfg["zip"]) for store in stores}
    ok, reason = validate(deals_by_store, stores)

    anchor = week_anchor(today, cfg["week_anchor"])
    flat = [asdict(d) for deals in deals_by_store.values() for d in deals]
    out = data_home / "deals" / f"{anchor.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(flat, indent=2, default=str))

    return {
        "path": str(out),
        "date": anchor.isoformat(),
        "count": len(flat),
        "suspect": not ok,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Data-home scaffolding (U3)
# ---------------------------------------------------------------------------

DATA_DIRS = ("meals", "menus", "boards", "deals", "docs/knowledge", "plans")

_CONFIG_TEMPLATE = (
    "# meal-planner data home config\n"
    "zip: ''            # your ZIP code — set by /meal-planner:init\n"
    "stores:\n  - publix\n  - kroger\n"
    "week_anchor: wednesday\n"
    "variation_slot: true\n"
)


def scaffold(data_home: Path) -> None:
    """Create the data layout, init a git repo if absent, write a config stub.

    Idempotent: existing dirs and config are left untouched. A data home that
    is not yet a git repo is initialised so the weekly snapshot/board commits
    have somewhere to land (R3, R6).
    """
    data_home = Path(data_home)
    for d in DATA_DIRS:
        (data_home / d).mkdir(parents=True, exist_ok=True)
    if not (data_home / ".git").exists():
        try:
            subprocess.run(
                ["git", "init", "-q"], cwd=data_home, check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            log_warn(f"git init skipped: {exc}")
    cfg = data_home / "config.yml"
    if not cfg.exists():
        cfg.write_text(_CONFIG_TEMPLATE)


def log_warn(msg: str) -> None:
    print(f"WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Corpus parsing (U3)
# ---------------------------------------------------------------------------

def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "meal"


def parse_dishes(text: str) -> list[str]:
    """Extract the family's liked-meal list from a session-log corpus.

    The user pasted a comma-separated list after "here are a few meals:".
    Multiple truncated echoes may appear; take the longest (untruncated) one.
    """
    candidates = re.findall(r"here are a few meals:\s*(.+)", text)
    if not candidates:
        return []
    best = max(candidates, key=len)
    dishes, seen = [], set()
    for part in best.split(","):
        name = part.strip().rstrip(".").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            dishes.append(name)
    return dishes


def parse_brands(text: str) -> list[str]:
    """Extract the tracked-brand watchlist from the corpus.

    Brands appear as bare lines after "keep track of common items and brands",
    plus later one-off "Also add to it <Brand>" additions.
    """
    brands, seen = [], set()

    def add(name: str) -> None:
        name = name.strip().rstrip(".").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            brands.append(name)

    capture = False
    for line in text.splitlines():
        s = line.strip()
        if "keep track of common items" in s.lower():
            capture = True
            continue
        if capture:
            if s.startswith("- **") or s.startswith("#") or s.startswith("**"):
                capture = False
            elif s and ":" not in s and "alert" not in s.lower():
                add(s.lstrip("-* ").strip())
    for extra in re.findall(r"[Aa]lso add to it ([^\n.]+)", text):
        add(extra)
    return brands


def parse_preferences(context_text: str | None) -> list[str]:
    """Extract avoid/limit rules from CONTEXT.md-shaped prose.

    e.g. "avoid ground chicken (max 1/week), avoid mushrooms" -> two rules.
    """
    if not context_text:
        return []
    rules: list[str] = []
    m = re.search(r"Preferences:\s*(.+)", context_text)
    if not m:
        return rules
    for clause in _split_top_level(m.group(1)):
        c = clause.strip().rstrip(".")
        if re.search(r"\b(avoid|max|no|dislike|never)\b", c, re.I):
            rules.append(c)
    return rules


def _split_top_level(s: str) -> list[str]:
    """Split on commas that are not inside parentheses."""
    parts, depth, buf = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    if buf.strip():
        parts.append(buf)
    return parts


# ---------------------------------------------------------------------------
# Meal cards (U3)
# ---------------------------------------------------------------------------

def _card_text(name: str) -> str:
    fm = {
        "name": name,
        "ingredients": [],
        "brands": [],
        "last_cooked": None,
        "times_cooked": 0,
        "verdicts": [],
        "variations": [],
        "prices_paid": [],
    }
    body = yaml.safe_dump(fm, sort_keys=False, default_flow_style=False)
    return f"---\n{body}---\n\n# {name}\n\n_Seeded from meal history. Add ingredients and notes as you cook._\n"


def write_card(data_home: Path, name: str) -> bool:
    """Write a meal card if absent. Returns True when a new card was created."""
    path = Path(data_home) / "meals" / f"{slug(name)}.md"
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_card_text(name))
    return True


def seed(
    data_home: Path,
    corpus_texts: Iterable[str],
    *,
    context_text: str | None = None,
) -> dict[str, Any]:
    """Scaffold the data home and seed meal cards from a corpus (R4, R5).

    Idempotent — existing cards are never overwritten. Preferences and the
    brand watchlist are merged into config.yml.
    """
    data_home = Path(data_home)
    scaffold(data_home)

    dishes, seen = [], set()
    brands: list[str] = []
    for text in corpus_texts:
        for d in parse_dishes(text):
            if d.lower() not in seen:
                seen.add(d.lower())
                dishes.append(d)
        for b in parse_brands(text):
            if b not in brands:
                brands.append(b)

    written = sum(write_card(data_home, d) for d in dishes)
    prefs = parse_preferences(context_text)
    _merge_config(data_home, preferences=prefs, brands=brands)

    return {
        "cards_written": written,
        "cards_total": len(list((data_home / "meals").glob("*.md"))),
        "brands": brands,
        "preferences": prefs,
    }


def _merge_config(data_home: Path, **updates: Any) -> None:
    path = Path(data_home) / "config.yml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    data = data or {}
    for key, val in updates.items():
        if val:
            data[key] = val
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def reconcile_menus(data_home: Path) -> dict[str, Any]:
    """Cross-check menu-history dishes against meal cards (R13 groundwork).

    Never fabricates cards — a menu naming a dish with no card is reported as
    unmatched, not silently created. Defends against dirty menu data (a menu
    claiming matches that don't exist).
    """
    data_home = Path(data_home)
    have = {p.stem for p in (data_home / "meals").glob("*.md")}
    unmatched: list[str] = []
    for menu in sorted((data_home / "menus").glob("*.md")):
        for dish in _menu_dinners(menu.read_text()):
            if slug(dish) not in have and dish not in unmatched:
                unmatched.append(dish)
    return {"unmatched": unmatched}


def _menu_dinners(text: str) -> list[str]:
    """Parse dinner names from a hermes-shape menu file's ## Dinners section."""
    dinners, in_section = [], False
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith("## dinner"):
            in_section = True
            continue
        if in_section:
            if s.startswith("## "):
                break
            if s.startswith("- "):
                # strip trailing parenthetical annotations (sides, sale notes)
                name = re.sub(r"\s*\(.*", "", s[2:]).strip()
                if name:
                    dinners.append(name)
    return dinners


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="meal_deals")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("snapshot", help="fetch + validate + write this week's snapshot")
    sp.add_argument("--data-home", default=".")
    si = sub.add_parser("scaffold", help="create the data-home layout")
    si.add_argument("--data-home", default=".")
    args = p.parse_args(argv)

    if args.cmd == "snapshot":
        res = snapshot(Path(args.data_home))
        print(json.dumps(res, indent=2))
        if res["suspect"]:
            print(f"WARNING: {res['reason']}", file=sys.stderr)
    elif args.cmd == "scaffold":
        scaffold(Path(args.data_home))
        print(f"scaffolded {args.data_home}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
