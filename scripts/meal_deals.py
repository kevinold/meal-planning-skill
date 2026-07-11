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
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="meal_deals")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("snapshot", help="fetch + validate + write this week's snapshot")
    sp.add_argument("--data-home", default=".")
    args = p.parse_args(argv)

    if args.cmd == "snapshot":
        res = snapshot(Path(args.data_home))
        print(json.dumps(res, indent=2))
        if res["suspect"]:
            print(f"WARNING: {res['reason']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
