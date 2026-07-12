#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests>=2.31",
#     "pyyaml>=6.0",
#     "mnemosyne-memory>=3.12",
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
import os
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

# Schema: lowercase Flipp-string keyword (substring match) -> canonical
# ingredient. The /meal-planner:week skill appends LLM-confirmed matches here
# (KTD5); the board builder only reads it. Seeded with a few obvious ones.
_INGREDIENTS_MAP_TEMPLATE = (
    "# ingredients-map.yml — Flipp keyword (substring) -> canonical ingredient\n"
    "# Grows as /meal-planner:week confirms matches for 'needs matching' deals.\n"
    "chicken strips: chicken\n"
    "chicken bites: chicken\n"
    "ground beef: ground beef\n"
    "ground turkey: ground turkey\n"
    "pasta sauce: pasta sauce\n"
    "ham steak: ham\n"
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
    imap = data_home / "deals" / "ingredients-map.yml"
    if not imap.exists():
        imap.write_text(_INGREDIENTS_MAP_TEMPLATE)
    gi = data_home / ".gitignore"
    text = gi.read_text() if gi.exists() else ""
    if ".mnemosyne/" not in text:  # derived index, never committed
        gi.write_text(text + (("" if text.endswith("\n") or not text else "\n")
                              + ".mnemosyne/\n"))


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


# ---------------------------------------------------------------------------
# Canonical rosters: MEALS.md + SIDES.md (one name per line)
# ---------------------------------------------------------------------------

def load_roster(data_home: Path, fname: str) -> list[str]:
    """Read a one-per-line roster (``MEALS.md`` / ``SIDES.md``) into a list.

    Tolerant of ``- item`` bullets, a ``# Title`` header, and ``_italic_``
    helper lines — those are skipped; everything else is a name.
    """
    path = Path(data_home) / fname
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("_"):
            continue
        out.append(s[2:].strip() if s.startswith("- ") else s)
    return [n for n in out if n]


def write_roster(data_home: Path, fname: str, names: Iterable[str], *,
                 title: str) -> list[str]:
    """Merge ``names`` into a roster file, preserving existing order + manual
    additions, deduped case-insensitively. Returns the merged list."""
    merged = load_roster(data_home, fname)
    seen = {n.lower() for n in merged}
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in seen:
            seen.add(n.lower())
            merged.append(n)
    body = "\n".join(f"- {n}" for n in merged)
    (Path(data_home) / fname).write_text(f"# {title}\n\n{body}\n")
    return merged


def seed(
    data_home: Path,
    corpus_texts: Iterable[str],
    *,
    context_text: str | None = None,
    sides: str | Iterable[str] | None = None,
    extra_meals: str | Iterable[str] | None = None,
) -> dict[str, Any]:
    """Scaffold the data home and seed the canonical rosters (R4, R5).

    Writes ``MEALS.md`` (the liked-meal roster, one per line) from the corpus
    plus any ``extra_meals``, and ``SIDES.md`` from ``sides``. Cards are **not**
    dumped per dish — they stay lazy, born when a meal is first cooked. Merges
    preferences + brand watchlist into config.yml. Idempotent; manual roster
    edits survive a re-seed.

    ``sides``/``extra_meals`` accept a roster string (a MEALS.md/SIDES.md blob)
    or an explicit list.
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
    dishes += [m for m in _as_names(extra_meals) if m.lower() not in seen
               and not seen.add(m.lower())]

    meals = write_roster(data_home, "MEALS.md", dishes, title="Meals")
    side_names = write_roster(data_home, "SIDES.md", _as_names(sides), title="Sides")
    prefs = parse_preferences(context_text)
    _merge_config(data_home, preferences=prefs, brands=brands)

    return {"meals": len(meals), "sides": len(side_names),
            "brands": brands, "preferences": prefs}


def _as_names(src: str | Iterable[str] | None) -> list[str]:
    """Accept a roster blob (parse its lines) or an explicit list of names."""
    if not src:
        return []
    if isinstance(src, str):
        out = []
        for line in src.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("_"):
                continue
            out.append(s[2:].strip() if s.startswith("- ") else s)
        return [n for n in out if n]
    return [str(n).strip() for n in src if str(n).strip()]


def _merge_config(data_home: Path, **updates: Any) -> None:
    path = Path(data_home) / "config.yml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    data = data or {}
    for key, val in updates.items():
        if val:
            data[key] = val
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def reconcile_menus(data_home: Path) -> dict[str, Any]:
    """Cross-check menu-history dishes against the MEALS.md roster (R13).

    Never fabricates entries — a menu naming a dish not in the roster is
    reported as unmatched, not silently added. Defends against dirty menu data
    (a menu claiming matches that don't exist).
    """
    data_home = Path(data_home)
    have = {slug(m) for m in load_roster(data_home, "MEALS.md")}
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
# Ranked deal board (U4)
# ---------------------------------------------------------------------------

ROTATION_WEEKS = 3  # a meal cooked within this window is "recently cooked"


def load_ingredients_map(data_home: Path) -> dict[str, str]:
    """Read ``deals/ingredients-map.yml`` (keyword substring -> ingredient).

    The skill layer appends LLM-confirmed matches to this file (KTD5); the
    wrapper only reads it. Missing/empty file -> empty map (all deals need
    matching).
    """
    path = Path(data_home) / "deals" / "ingredients-map.yml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    return {str(k).lower(): str(v).lower() for k, v in (data or {}).items()}


def _meal_index(data_home: Path) -> list[dict[str, Any]]:
    index = []
    for card in sorted((Path(data_home) / "meals").glob("*.md")):
        text = card.read_text()
        try:
            _, fm, _ = text.split("---", 2)
            meta = yaml.safe_load(fm) or {}
        except ValueError:
            continue
        index.append({
            "name": meta.get("name") or card.stem,
            "ingredients": {str(i).lower() for i in (meta.get("ingredients") or [])},
            "last_cooked": meta.get("last_cooked"),
        })
    return index


def _savings(deal: dict[str, Any]) -> float:
    """Best available savings estimate, tolerant of BOGO null-price records."""
    if deal.get("savings") is not None:
        return float(deal["savings"])
    rp, sp = deal.get("regular_price"), deal.get("sale_price")
    if rp is not None and sp is not None:
        return max(0.0, float(rp) - float(sp))
    m = re.search(r"SAVE UP TO \$?([\d.]+)", deal.get("promo_text") or "")
    return float(m.group(1)) if m else 0.0


def _days_left(valid_to: Any, today: date) -> int:
    if not valid_to:
        return 999
    try:
        return max(0, (date.fromisoformat(str(valid_to)[:10]) - today).days)
    except ValueError:
        return 999


def _weeks_since(last_cooked: Any, today: date) -> float | None:
    if not last_cooked:
        return None
    try:
        return (today - date.fromisoformat(str(last_cooked)[:10])).days / 7
    except ValueError:
        return None


def score_deal(savings: float, meals_unlocked: int, days_left: int,
               recently_cooked: bool) -> float:
    """Rank = meals-unlocked x savings x expiry-scarcity x rotation-freshness.

    Each factor is monotonic on its own so ordering is explainable: sooner
    expiry and a not-recently-cooked meal both raise the score.
    """
    scarcity = 1 + 1 / (days_left + 1)          # sooner expiry -> higher
    freshness = 0.5 if recently_cooked else 1.0  # repeat meal -> penalised
    return round((1 + meals_unlocked) * (1 + savings) * scarcity * freshness, 4)


def build_board(data_home: Path, *, today: date | None = None) -> dict[str, Any]:
    """Rank the current week's snapshot into ``deals/YYYY-MM-DD-board.md``.

    Mapped deals are scored and ranked with the meals they unlock; unmapped
    Flipp strings are surfaced (never dropped) for the skill layer to match.
    """
    data_home = Path(data_home)
    cfg_anchor = "wednesday"
    cfg_path = data_home / "config.yml"
    if cfg_path.exists():
        cfg_anchor = (yaml.safe_load(cfg_path.read_text()) or {}).get(
            "week_anchor", "wednesday")
    today = today or date.today()
    anchor = week_anchor(today, cfg_anchor)

    snap = data_home / "deals" / f"{anchor.isoformat()}.json"
    deals = json.loads(snap.read_text()) if snap.exists() else []
    imap = load_ingredients_map(data_home)
    meals = _meal_index(data_home)

    ranked, needs_matching = [], []
    for deal in deals:
        name = (deal.get("product_name") or "").strip()
        text = name.lower()
        ings = {ing for kw, ing in imap.items() if kw in text}
        if not ings:
            needs_matching.append(name or "(unnamed item)")
            continue
        unlocked = [m["name"] for m in meals if ings & m["ingredients"]]
        recent = any(
            (w := _weeks_since(m["last_cooked"], today)) is not None
            and w < ROTATION_WEEKS
            for m in meals if ings & m["ingredients"]
        )
        savings = _savings(deal)
        ranked.append({
            "product_name": name,
            "retailer": deal.get("retailer"),
            "savings": savings,
            "valid_to": deal.get("valid_to"),
            "meals": unlocked,
            "score": score_deal(savings, len(unlocked),
                                 _days_left(deal.get("valid_to"), today), recent),
        })

    ranked.sort(key=lambda d: d["score"], reverse=True)
    out = data_home / "deals" / f"{anchor.isoformat()}-board.md"
    out.write_text(_render_board(anchor, ranked, needs_matching, snap.name))
    return {"path": str(out), "date": anchor.isoformat(),
            "ranked": ranked, "needs_matching": needs_matching}


def _render_board(anchor: date, ranked: list[dict[str, Any]],
                  needs_matching: list[str], snap_name: str) -> str:
    lines = [f"# Deal board — week of {anchor.isoformat()}", "",
             f"Raw snapshot: [`{snap_name}`](./{snap_name})", "",
             "## Ranked deals", ""]
    if ranked:
        lines += ["| # | Deal | Store | Save | Expires | Unlocks |",
                  "|---|------|-------|------|---------|---------|"]
        for i, d in enumerate(ranked, 1):
            meals = ", ".join(d["meals"]) or "—"
            exp = str(d["valid_to"] or "")[:10]
            lines.append(
                f"| {i} | {d['product_name']} | {d['retailer']} | "
                f"${d['savings']:.2f} | {exp} | {meals} |")
    else:
        lines.append("_No mapped deals this week._")
    lines += ["", "## Needs matching", ""]
    if needs_matching:
        lines += [f"- {n}" for n in needs_matching]
    else:
        lines.append("_Every deal mapped._")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Weekly driver: rotation guard, option board, week detection (U5)
# ---------------------------------------------------------------------------

def _cook_history(data_home: Path) -> dict[str, list[date]]:
    """Map meal-slug -> the dates it was actually cooked.

    Recency comes from each menu's ``## Actuals`` (``- Cooked: X``) when the
    retro has run — so a *skipped* dinner does not count. Before the retro a
    menu has no actuals, so its planned dinners are assumed cooked until the
    retro corrects them.
    """
    hist: dict[str, list[date]] = {}
    for menu in sorted((Path(data_home) / "menus").glob("*.md")):
        try:
            when = date.fromisoformat(menu.stem[:10])
        except ValueError:
            continue
        text = menu.read_text()
        cooked = re.findall(r"^- Cooked: (.+)$", text, re.M)
        dishes = cooked if "## Actuals" in text else _menu_dinners(text)
        for dish in dishes:
            hist.setdefault(slug(_strip_sides(dish)), []).append(when)
    return hist


def menu_last_cooked(data_home: Path) -> dict[str, date]:
    """Map meal-slug -> most recent date it was actually cooked."""
    return {s: max(ds) for s, ds in _cook_history(data_home).items()}


# Protein tagging is a keyword heuristic used only to balance variety, not to
# be exact. Order matters: more-specific proteins are checked first so
# "Pork Burgers" tags pork (not beef) and "Smoked Turkey" tags turkey.
# ponytail: keyword map, extend the list if a roster meal mis-tags.
_PROTEIN_KEYS = [
    ("turkey", "turkey"), ("sausage", "sausage"),
    ("hamburger", "beef"),  # before "ham": Hamburger Helper is beef, not pork
    ("ham", "pork"), ("pork", "pork"), ("rib", "pork"), ("chop", "pork"),
    ("chicken", "chicken"), ("buffalo", "chicken"), ("bourbon", "chicken"),
    ("cordon", "chicken"), ("nashville hot chicken", "chicken"),
    ("beef", "beef"), ("burger", "beef"), ("meatball", "beef"), ("meatloaf", "beef"),
    ("sloppy", "beef"), ("hamburger helper", "beef"), ("tips", "beef"),
    ("spaghetti", "beef"), ("tortellini", "beef"), ("tortelloni", "beef"),
    ("taco", "beef"), ("enchilada", "beef"),
]


def meal_protein(name: str) -> str:
    """Best-guess protein family for a meal name (variety heuristic)."""
    low = name.lower()
    for kw, protein in _PROTEIN_KEYS:
        if kw in low:
            return protein
    return "other"


# Seasonality is a light heuristic to avoid obvious mismatches (chili in July),
# not a hard filter. Only clearly-seasonal signals are tagged; most meals are
# "any" (year-round). ponytail: keyword sets, extend if a meal mis-tags.
_COLD_KEYS = ("chili", "soup", "stew", "chowder", "gumbo", "pot roast", "pot pie")
_WARM_KEYS = ("grilled", "grill", "burger", "kabob", "bbq", "salad")


def current_season(today: date) -> str:
    """warm (May–Sep), cold (Nov–Mar), or shoulder (Apr/Oct)."""
    m = today.month
    if 5 <= m <= 9:
        return "warm"
    if m in (11, 12, 1, 2, 3):
        return "cold"
    return "shoulder"


def meal_season(name: str) -> str:
    """'cold', 'warm', or 'any' — the season a meal fits best."""
    low = name.lower()
    if any(k in low for k in _COLD_KEYS):
        return "cold"
    if any(k in low for k in _WARM_KEYS):
        return "warm"
    return "any"


def off_season(name: str, today: date) -> bool:
    """True when a clearly-seasonal meal clashes with the calendar."""
    ms = meal_season(name)
    cs = current_season(today)
    if ms == "any" or cs == "shoulder":
        return False
    return ms != cs


def meal_stats(data_home: Path, *, today: date) -> list[dict[str, Any]]:
    """Per roster meal: protein, season, times cooked, last-cooked, weeks since."""
    hist = _cook_history(data_home)
    out = []
    for name in load_roster(data_home, "MEALS.md"):
        ds = hist.get(slug(name), [])
        last = max(ds) if ds else None
        out.append({
            "name": name,
            "protein": meal_protein(name),
            "season": meal_season(name),
            "off_season": off_season(name, today),
            "times_cooked": len(ds),
            "last_cooked": last.isoformat() if last else None,
            "weeks_since": round((today - last).days / 7, 1) if last else None,
        })
    return out


def coverage(data_home: Path, *, today: date, n: int = 8) -> list[dict[str, Any]]:
    """The most-neglected roster meals to surface — never-cooked first, then
    longest-since-cooked. Drafting pulls from here so idle meals resurface
    instead of the same dozen recycling (R: variety)."""
    stats = meal_stats(data_home, today=today)
    # in-season first, then never-cooked, then longest-since — so a neglected
    # chili doesn't get surfaced to cook in July.
    stats.sort(key=lambda s: (s["off_season"], s["last_cooked"] is not None,
                              -(s["weeks_since"] or 0)))
    return stats[:n]


# Words too generic to signal that a deal matches a roster meal.
_ROSTER_STOP = {
    "and", "with", "the", "for", "bogo", "select", "anytime", "favorites",
    "short", "cuts", "style", "skillet", "bake", "baked", "dinner", "night",
    "slow", "cooker", "grown", "hot", "sandwiches", "sandwich", "wraps", "wrap",
    "bowl", "cheesy", "creamy", "spicy", "smoked", "grilled",
}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", s.lower())
            if len(w) > 2 and w not in _ROSTER_STOP}


def roster_gaps(data_home: Path, *, today: date | None = None,
                min_savings: float = 3.0) -> list[dict[str, Any]]:
    """High-value sale proteins that no roster meal can use — add-a-meal hints.

    The 4-week dogfood kept hitting BOGO deals (turkey burgers, ham steak) with
    real savings that no roster meal maps to, so the value went unused. A deal
    is a gap when it names a protein (not a condiment/side), clears
    ``min_savings``, and shares no meaningful word with any roster meal (via its
    own name or its ingredients-map ingredient). The skill offers to add a meal
    for these rather than inventing a dinner around the flyer.
    """
    data_home = Path(data_home)
    today = today or date.today()
    anchor = week_anchor(today, _config_anchor(data_home))
    snap = data_home / "deals" / f"{anchor.isoformat()}.json"
    if not snap.exists():
        return []
    deals = json.loads(snap.read_text())
    imap = load_ingredients_map(data_home)
    roster_words: set[str] = set()
    for m in load_roster(data_home, "MEALS.md"):
        roster_words |= _words(m)

    gaps: dict[str, dict[str, Any]] = {}
    for deal in deals:
        name = (deal.get("product_name") or "").strip()
        if meal_protein(name) == "other":  # condiments/sides aren't meal gaps
            continue
        savings = _savings(deal)
        if savings < min_savings:
            continue
        ings = {ing for kw, ing in imap.items() if kw in name.lower()}
        deal_words = _words(name) | {w for i in ings for w in _words(i)}
        if deal_words & roster_words:  # a roster meal already relates to it
            continue
        key = name.lower()
        if key not in gaps or savings > gaps[key]["savings"]:
            gaps[key] = {"product_name": name, "retailer": deal.get("retailer"),
                         "savings": savings, "protein": meal_protein(name)}
    return sorted(gaps.values(), key=lambda g: g["savings"], reverse=True)


def rotation_guard(data_home: Path, *, today: date,
                   weeks: int = ROTATION_WEEKS) -> dict[str, Any]:
    """Split meal cards into eligible vs recently-cooked (< ``weeks`` old).

    Recency comes from the menus/ history, not the cards, so a freshly-seeded
    corpus with no cook history leaves everything eligible.
    """
    data_home = Path(data_home)
    cooked = menu_last_cooked(data_home)
    eligible, excluded = [], []
    for name in load_roster(data_home, "MEALS.md"):
        last = cooked.get(slug(name))
        if last is not None and (today - last).days < weeks * 7:
            excluded.append(name)
        else:
            eligible.append(name)
    return {"eligible": eligible, "excluded": excluded,
            "last_cooked": {k: v.isoformat() for k, v in cooked.items()}}


def week_state(data_home: Path, *, today: date | None = None) -> str:
    """'new' if this week's board file is absent, else 'open' (resume it)."""
    data_home = Path(data_home)
    anchor = week_anchor(today or date.today(),
                         _config_anchor(data_home))
    board = data_home / "boards" / f"{anchor.isoformat()}.md"
    return "open" if board.exists() else "new"


def _config_anchor(data_home: Path) -> str:
    cfg = Path(data_home) / "config.yml"
    if cfg.exists():
        return (yaml.safe_load(cfg.read_text()) or {}).get(
            "week_anchor", "wednesday")
    return "wednesday"


# The persisted option board — hermes A/B/C grammar written to disk (R6, the
# deliberate rule-break that lets Wed->Sat multi-device convergence work).

def render_board(anchor: date, options: dict[str, dict[str, Any]],
                 *, notes: str | None = None) -> str:
    lines = [f"# Options — week of {anchor.isoformat()}", "",
             "_Draft — nothing is the menu until locked in via "
             "/meal-planner:confirm._", ""]
    if notes:
        lines += [f"> {notes}", ""]
    for letter in sorted(options):
        opt = options[letter]
        ver = opt.get("version", 1)
        head = f"## Option {letter}"
        if opt.get("title"):
            head += f" — {opt['title']}"
        if ver > 1:
            head += f" (v{ver})"
        lines += [head]
        for slot in opt.get("slots", []):
            mark = "🔒 " if slot.get("locked") else ""
            lines.append(f"{slot['n']}. {mark}{slot['name']}")
        if opt.get("variation"):
            lines.append(f"✨ Variation: {opt['variation']}")
        lines.append("")
    return "\n".join(lines) + "\n"


_SLOT_RE = re.compile(r"^(\d+)\.\s*(🔒\s*)?(.+)$")
# Header: "## Option A", "## Option A — Grill week", "## Option C — Value mix (Kroger-heavy) (v2)".
# Version is the trailing (vN); the title is everything between the dash and it.
_OPT_RE = re.compile(r"^## Option ([A-Z])(?:\s*[—-]\s*(.*?))?(?:\s*\(v(\d+)\))?\s*$")


def parse_board(text: str) -> dict[str, dict[str, Any]]:
    """Inverse of ``render_board`` — locks, versions, titles survive the round-trip."""
    options: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        s = line.strip()
        mo = _OPT_RE.match(s)
        if mo:
            title = (mo.group(2) or "").strip() or None
            current = {"version": int(mo.group(3) or 1), "title": title,
                       "slots": [], "variation": None}
            options[mo.group(1)] = current
            continue
        if current is None:
            continue
        if s.startswith("✨ Variation:"):
            current["variation"] = s.split(":", 1)[1].strip()
            continue
        ms = _SLOT_RE.match(s)
        if ms:
            current["slots"].append({
                "n": int(ms.group(1)),
                "locked": bool(ms.group(2)),
                "name": ms.group(3).strip(),
            })
    return options


def board_notes(text: str) -> str | None:
    """The board's BOGO-hits summary line (the ``> ...`` blockquote), if any."""
    m = re.search(r"^> (.+)$", text, re.M)
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# Confirm: menu, shopping list, forecast (U6)
# ---------------------------------------------------------------------------

def _price(deal: dict[str, Any]) -> float | None:
    sp = deal.get("sale_price")
    if sp is not None:
        return float(sp)
    rp = deal.get("regular_price")
    return float(rp) if rp is not None else None


def _strip_sides(name: str) -> str:
    return re.sub(r"\s*\(.*", "", name).strip()


def plan_shopping(data_home: Path, dinners: Iterable[str], *,
                  today: date) -> dict[str, Any]:
    """Per-store shopping list + receipt forecast for the chosen dinners.

    Pulls this week's snapshot deals that unlock a chosen dinner, picks the
    cheaper store per ingredient, groups by store, and forecasts total/savings
    from the Deal price fields (R11, R14).
    """
    data_home = Path(data_home)
    anchor = week_anchor(today, _config_anchor(data_home))
    snap = data_home / "deals" / f"{anchor.isoformat()}.json"
    deals = json.loads(snap.read_text()) if snap.exists() else []
    imap = load_ingredients_map(data_home)
    meals = _meal_index(data_home)
    want = {slug(_strip_sides(d)) for d in dinners}

    best: dict[str, dict[str, Any]] = {}  # ingredient -> cheapest chosen item
    for deal in deals:
        name = (deal.get("product_name") or "").strip()
        ings = {ing for kw, ing in imap.items() if kw in name.lower()}
        if not ings:
            continue
        unlocked = {slug(m["name"]) for m in meals if ings & m["ingredients"]}
        if not (unlocked & want):
            continue
        price = _price(deal)
        store = (deal.get("retailer") or "").lower() or "unknown"
        for ing in ings:
            item = {"ingredient": ing, "product_name": name, "store": store,
                    "price": price, "savings": _savings(deal)}
            cur = best.get(ing)
            if cur is None or (price is not None and
                               (cur["price"] is None or price < cur["price"])):
                best[ing] = item

    items = list(best.values())
    by_store: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        by_store.setdefault(it["store"], []).append(it)
    total = round(sum(i["price"] for i in items if i["price"] is not None), 2)
    savings = round(sum(i["savings"] for i in items if i["savings"] is not None), 2)
    return {"by_store": by_store, "items": items,
            "forecast": {"total": total, "savings": savings}}


def confirm_menu(data_home: Path, letter: str, *,
                 today: date | None = None) -> dict[str, Any]:
    """Graduate a fully-locked option into ``menus/YYYY-MM-DD.md`` (R11, R14).

    Refuses (ValueError) if any slot in the option is still unlocked — the
    explicit-confirm rule enforced in code so the skill can't skip it.
    """
    data_home = Path(data_home)
    today = today or date.today()
    anchor = week_anchor(today, _config_anchor(data_home))
    board = data_home / "boards" / f"{anchor.isoformat()}.md"
    if not board.exists():
        raise ValueError(f"no option board for the week of {anchor.isoformat()}")
    opt = parse_board(board.read_text()).get(letter)
    if opt is None:
        raise ValueError(f"no Option {letter} on this week's board")
    open_slots = [s for s in opt["slots"] if not s["locked"]]
    if open_slots:
        addrs = ", ".join(f"{letter}{s['n']}" for s in open_slots)
        raise ValueError(f"Option {letter} has unlocked slots ({addrs}); "
                         "lock them before confirming")

    dinners = [s["name"] for s in opt["slots"]]
    shop = plan_shopping(data_home, dinners, today=today)
    out = data_home / "menus" / f"{anchor.isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_render_menu(anchor, letter, dinners, shop))
    if _almanac_path(data_home, anchor.isoformat()).exists():
        record_almanac_outcome(data_home, anchor.isoformat(), confirmed=letter)
    return {"path": str(out), "date": anchor.isoformat(),
            "dinners": dinners, "shopping": shop}


def _render_menu(anchor: date, letter: str, dinners: list[str],
                 shop: dict[str, Any]) -> str:
    lines = [f"# Week of {anchor.isoformat()} (Wed–Tue)", "", "## Dinners", ""]
    lines += [f"- {d}" for d in dinners]
    lines += ["", "## Shopping", ""]
    if shop["by_store"]:
        for store in sorted(shop["by_store"]):
            lines.append(f"### {store.capitalize()}")
            for it in shop["by_store"][store]:
                price = f" (${it['price']:.2f})" if it["price"] is not None else ""
                lines.append(f"- {it['product_name']} — {it['ingredient']}{price}")
            lines.append("")
    else:
        lines += ["_No mapped sale items for these dinners._", ""]
    f = shop["forecast"]
    lines += ["## Forecast", "",
              f"- Projected total: ${f['total']:.2f}",
              f"- Projected savings: ${f['savings']:.2f}", "",
              "## Notes", "",
              f"- Confirmed from Option {letter}."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Actuals retro, card updates, variation promotion (U7)
# ---------------------------------------------------------------------------

def _load_card(data_home: Path, name: str) -> tuple[Path, dict[str, Any] | None]:
    path = Path(data_home) / "meals" / f"{slug(name)}.md"
    if not path.exists():
        return path, None
    try:
        _, fm, body = path.read_text().split("---", 2)
    except ValueError:
        return path, None
    return path, (yaml.safe_load(fm) or {})


def _save_card(path: Path, fm: dict[str, Any], body: str | None = None) -> None:
    if body is None:
        try:
            _, _, body = path.read_text().split("---", 2)
        except (ValueError, FileNotFoundError):
            body = f"\n\n# {fm.get('name', '')}\n"
    head = yaml.safe_dump(fm, sort_keys=False, default_flow_style=False)
    path.write_text(f"---\n{head}---{body}")


def update_card(data_home: Path, name: str, *, cooked_on: str,
                verdict: str | None = None) -> bool:
    """Advance a card after a cook: bump times_cooked, set last_cooked (R12)."""
    path, fm = _load_card(data_home, name)
    if fm is None:
        return False
    fm["last_cooked"] = str(cooked_on)
    fm["times_cooked"] = int(fm.get("times_cooked") or 0) + 1
    if verdict:
        fm.setdefault("verdicts", []).append(verdict)
    _save_card(path, fm)
    return True


def promote_variation(data_home: Path, name: str, *, provenance: str) -> bool:
    """Cooked+liked variation -> its own canonical card, with provenance (R10)."""
    path = Path(data_home) / "meals" / f"{slug(name)}.md"
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fm = yaml.safe_load(_card_text(name).split("---", 2)[1])
    fm["variation_of"] = provenance
    body = (f"\n\n# {name}\n\n_Promoted from a variation of {provenance}._\n")
    _save_card(path, fm, body)
    return True


def record_variation_verdict(data_home: Path, parent: str, variation: str, *,
                             liked: bool) -> dict[str, Any] | bool:
    """Record how a variation landed: promote if liked, back off after 2 rejects."""
    if liked:
        return promote_variation(data_home, variation, provenance=parent)
    path, fm = _load_card(data_home, parent)
    if fm is None:
        return {"rejections": 0, "backed_off": False}
    vars_ = fm.setdefault("variations", [])
    entry = next((v for v in vars_ if isinstance(v, dict) and v.get("name") == variation), None)
    if entry is None:
        entry = {"name": variation, "rejections": 0, "backed_off": False}
        vars_.append(entry)
    entry["rejections"] += 1
    entry["backed_off"] = entry["rejections"] >= 2
    _save_card(path, fm)
    return entry


def record_actuals(data_home: Path, menu_date: str, *,
                   skipped: Iterable[str] = (),
                   receipt_total: float | None = None,
                   today: date | None = None) -> dict[str, Any]:
    """Close out a week: infer cooked=confirmed, advance cards, append Actuals.

    Fires only if the menu has no ``## Actuals`` yet (idempotent — cards are
    never double-counted). ``skipped`` names the dinners that were confirmed but
    not cooked; those cards are not advanced (AE3).
    """
    data_home = Path(data_home)
    menu = data_home / "menus" / f"{menu_date}.md"
    text = menu.read_text()
    if "## Actuals" in text:
        return {"already_closed": True, "cooked": [], "skipped": []}

    dinners = _menu_dinners(text)
    skip_slugs = {slug(_strip_sides(s)) for s in skipped}
    cooked, was_skipped = [], []
    for dish in dinners:
        clean = _strip_sides(dish)
        if slug(clean) in skip_slugs:
            was_skipped.append(clean)
        else:
            cooked.append(clean)
            write_card(data_home, clean)  # lazy card born on first cook
            update_card(data_home, clean, cooked_on=menu_date)

    lines = ["", "## Actuals", ""]
    lines += [f"- Cooked: {c}" for c in cooked]
    lines += [f"- Skipped: {s}" for s in was_skipped]
    if receipt_total is not None:
        forecast = _menu_forecast_total(text)
        lines.append(f"- Receipt total: ${receipt_total:.2f}")
        if forecast is not None:
            lines.append(
                f"- Forecast was ${forecast:.2f}; delta ${receipt_total - forecast:+.2f}")
    menu.write_text(text.rstrip("\n") + "\n" + "\n".join(lines) + "\n")
    if _almanac_path(data_home, menu_date).exists():
        record_almanac_outcome(data_home, menu_date,
                               cooked=len(cooked), receipt_total=receipt_total)
    return {"already_closed": False, "cooked": cooked, "skipped": was_skipped}


def _menu_forecast_total(text: str) -> float | None:
    m = re.search(r"Projected total:\s*\$([\d.]+)", text)
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Option almanac — date-keyed memory of offered/chosen/dropped (followup)
# ---------------------------------------------------------------------------

ALMANAC_DIR = "docs/knowledge/almanac"


def _almanac_path(data_home: Path, board_date: str) -> Path:
    return Path(data_home) / ALMANAC_DIR / f"{board_date}.md"


def _section_body(text: str, header: str) -> str:
    """Body between ``## header`` and the next ``## `` (or EOF), stripped."""
    m = re.search(rf"^## {re.escape(header)}\s*\n(.*?)(?=^## |\Z)",
                  text, re.M | re.S)
    return m.group(1).strip("\n") if m else ""


def _replace_section(path: Path, header: str, new_body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text() if path.exists() else f"# Almanac\n\n## {header}\n\n"
    pat = re.compile(rf"(^## {re.escape(header)}\s*\n)(.*?)(?=^## |\Z)",
                     re.M | re.S)
    body = new_body.strip("\n")
    if pat.search(text):
        text = pat.sub(lambda m: m.group(1) + "\n" + body + "\n\n", text)
    else:
        text = text.rstrip("\n") + f"\n\n## {header}\n\n{body}\n"
    text = re.sub(r"\n{3,}", "\n\n", text)  # collapse stray blank runs
    path.write_text(text)


def write_almanac(data_home: Path, board_date: str) -> str:
    """Write/refresh this week's almanac entry from its board file.

    Regenerates ``## Offered`` (options + titles + slots) and ``## Deals cited``
    (the board's BOGO-hits note) while **preserving** any ``## Outcome`` and
    ``## Dropped`` already recorded — so re-drafting never loses the outcome.
    """
    board = Path(data_home) / "boards" / f"{board_date}.md"
    btext = board.read_text()
    options = parse_board(btext)
    notes = board_notes(btext)

    path = _almanac_path(data_home, board_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    prior = path.read_text() if path.exists() else ""
    outcome = _section_body(prior, "Outcome") or "_(pending)_"
    dropped = _section_body(prior, "Dropped")

    lines = [f"# Almanac — week of {board_date}", "", "## Offered", ""]
    for letter in sorted(options):
        opt = options[letter]
        title = f" — {opt['title']}" if opt.get("title") else ""
        lines.append(f"### Option {letter}{title}")
        for slot in opt.get("slots", []):
            mark = "🔒 " if slot.get("locked") else ""
            lines.append(f"{slot['n']}. {mark}{slot['name']}")
        if opt.get("variation"):
            lines.append(f"✨ Variation: {opt['variation']}")
        lines.append("")
    lines += ["## Deals cited", "", notes or "_none recorded_", ""]
    lines += ["## Outcome", "", outcome, ""]
    lines += ["## Dropped", "", dropped]
    path.write_text("\n".join(lines).rstrip("\n") + "\n")
    return str(path)


def record_almanac_outcome(data_home: Path, board_date: str, *,
                           confirmed: str | None = None,
                           cooked: int | None = None,
                           receipt_total: float | None = None) -> None:
    """Merge into this week's ``## Outcome`` — confirmed option, cooks, receipt.

    Retro (cooked/receipt) runs after confirm (confirmed letter), so unspecified
    fields are recovered from the existing line rather than overwritten.
    """
    path = _almanac_path(data_home, board_date)
    prior = _section_body(path.read_text(), "Outcome") if path.exists() else ""
    if confirmed is None:
        m = re.search(r"Confirmed: (\S+)", prior)
        confirmed = m.group(1) if m else None
    parts = []
    if confirmed:
        parts.append(f"Confirmed: {confirmed}")
    if cooked is not None:
        parts.append(f"cooked {cooked}")
    if receipt_total is not None:
        parts.append(f"receipt ${receipt_total:.2f}")
    _replace_section(path, "Outcome", " — ".join(parts) or "_(pending)_")


def record_almanac_dropped(data_home: Path, board_date: str, note: str) -> None:
    """Append a dropped/'not again' note to this week's ``## Dropped``."""
    path = _almanac_path(data_home, board_date)
    cur = _section_body(path.read_text(), "Dropped") if path.exists() else ""
    new = (cur + "\n" if cur else "") + f"- {note}"
    _replace_section(path, "Dropped", new)


def recent_almanac(data_home: Path, *, today: date, n: int = 4) -> list[dict[str, str]]:
    """Last ``n`` PAST almanac entries (newest first) for drafting recall."""
    d = Path(data_home) / ALMANAC_DIR
    if not d.exists():
        return []
    anchor = week_anchor(today, _config_anchor(data_home))
    entries = []
    for f in d.glob("*.md"):
        try:
            fd = date.fromisoformat(f.stem[:10])
        except ValueError:
            continue
        if fd < anchor:
            entries.append((fd, f))
    entries.sort(key=lambda t: t[0], reverse=True)
    return [{"date": fd.isoformat(), "text": f.read_text()} for fd, f in entries[:n]]


# ---------------------------------------------------------------------------
# Mnemosyne memory layer (markdown canonical, db derived)
# ---------------------------------------------------------------------------

MEMORY_DIR = ".mnemosyne"


def _memory(data_home: Path):
    """A Mnemosyne instance whose db lives inside the data home (gitignored)."""
    mdir = Path(data_home) / MEMORY_DIR
    # keep mnemosyne's global config out of ~/.hermes unless the user has one
    os.environ.setdefault("MNEMOSYNE_DATA_DIR", str(mdir))
    from mnemosyne.core.memory import Mnemosyne
    return Mnemosyne(db_path=mdir / "mnemosyne.db")


def memory_reindex(data_home: Path, *, today: date | None = None) -> int:
    """Wipe and rebuild the memory db from the repo's committed markdown.

    Almanac entries and menus become episodic memories; the current week's
    board is working memory with a TTL of the next flyer drop. Rebuilding
    from scratch is the dedup story — any clone (desktop or cloud sandbox)
    derives the same index from the same markdown.
    """
    dh = Path(data_home)
    mdir = dh / MEMORY_DIR
    mdir.mkdir(exist_ok=True)
    for f in mdir.glob("mnemosyne.db*"):
        f.unlink()
    today = today or date.today()
    anchor = week_anchor(today, _config_anchor(dh))
    sources = [(dh / ALMANAC_DIR, "almanac", 0.8, None),
               (dh / "menus", "menu", 0.6, None),
               (dh / "boards", "board", 0.5,
                (anchor + timedelta(days=7)).isoformat())]
    mem = None
    count = 0
    for folder, source, importance, valid_until in sources:
        for f in sorted(folder.glob("*.md")) if folder.exists() else []:
            if source == "board" and f.stem != anchor.isoformat():
                continue  # only the live board is working memory
            mem = mem or _memory(dh)
            mem.remember(f.read_text(), source=source, importance=importance,
                         valid_until=valid_until,
                         metadata={"file": f.name})
            count += 1
    return count


def memory_recall(data_home: Path, query: str, *, n: int = 5) -> list[dict[str, Any]]:
    """Free-text recall across all indexed history (FTS + importance)."""
    if not (Path(data_home) / MEMORY_DIR / "mnemosyne.db").exists():
        return []
    return [{"content": r["content"], "source": r.get("source"),
             "score": r.get("score")}
            for r in _memory(data_home).recall(query, top_k=n)]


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
    sb = sub.add_parser("board", help="rank this week's snapshot into a board")
    sb.add_argument("--data-home", default=".")
    sc = sub.add_parser("confirm", help="graduate a locked option into a menu")
    sc.add_argument("letter", help="option letter to confirm, e.g. A")
    sc.add_argument("--data-home", default=".")
    sm = sub.add_parser("memory-reindex", help="rebuild .mnemosyne db from markdown")
    sm.add_argument("--data-home", default=".")
    sr = sub.add_parser("memory-recall", help="free-text recall across history")
    sr.add_argument("query")
    sr.add_argument("-n", type=int, default=5)
    sr.add_argument("--data-home", default=".")
    args = p.parse_args(argv)

    if args.cmd == "snapshot":
        res = snapshot(Path(args.data_home))
        print(json.dumps(res, indent=2))
        if res["suspect"]:
            print(f"WARNING: {res['reason']}", file=sys.stderr)
    elif args.cmd == "scaffold":
        scaffold(Path(args.data_home))
        print(f"scaffolded {args.data_home}")
    elif args.cmd == "board":
        res = build_board(Path(args.data_home))
        print(json.dumps({k: res[k] for k in ("path", "date")}, indent=2))
        print(f"{len(res['ranked'])} ranked, {len(res['needs_matching'])} need matching")
    elif args.cmd == "confirm":
        try:
            res = confirm_menu(Path(args.data_home), args.letter.upper())
        except ValueError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
        f = res["shopping"]["forecast"]
        print(f"wrote {res['path']} — {len(res['dinners'])} dinners, "
              f"forecast ${f['total']:.2f} (save ${f['savings']:.2f})")
    elif args.cmd == "memory-reindex":
        print(f"indexed {memory_reindex(Path(args.data_home))} documents")
    elif args.cmd == "memory-recall":
        print(json.dumps(memory_recall(Path(args.data_home), args.query,
                                       n=args.n), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
