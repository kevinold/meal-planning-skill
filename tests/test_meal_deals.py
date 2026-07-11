"""U2: snapshot pipeline — config read, validation gate, snapshot writer.

Fixtures are recorded Deal dicts under tests/fixtures/deals/, including drift
cases (empty names, None prices) mirroring grocery_deals/CLAUDE.md symptoms.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "deals"


def _deals(name):
    return [md.Deal(**d) for d in json.loads((FIX / name).read_text())]


def _write_config(data_home, zip_code="37188", stores=("publix", "kroger")):
    (data_home / "config.yml").write_text(
        f"zip: '{zip_code}'\nstores:\n" + "".join(f"  - {s}\n" for s in stores)
        + "week_anchor: wednesday\n"
    )


def _fetcher_from(mapping):
    calls = []

    def fetch(store, zip_code):
        calls.append((store, zip_code))
        return list(mapping.get(store, []))

    fetch.calls = calls
    return fetch


# --- week anchor ----------------------------------------------------------

def test_week_anchor_snaps_back_to_wednesday():
    # 2026-04-19 is a Sunday; the Wednesday on/before it is 2026-04-15.
    assert md.week_anchor(date(2026, 4, 19)) == date(2026, 4, 15)
    # On a Wednesday, it returns that same day.
    assert md.week_anchor(date(2026, 4, 15)) == date(2026, 4, 15)


# --- config ---------------------------------------------------------------

def test_invalid_zip_raises_clear_error(tmp_path):
    (tmp_path / "config.yml").write_text("zip: ''\nstores:\n  - publix\n")
    with pytest.raises(ValueError, match="zip"):
        md.load_config(tmp_path)


# --- snapshot happy path --------------------------------------------------

def test_happy_path_writes_snapshot_both_stores(tmp_path):
    _write_config(tmp_path)
    fetch = _fetcher_from(
        {"publix": _deals("publix_valid.json"), "kroger": _deals("kroger_valid.json")}
    )
    res = md.snapshot(tmp_path, today=date(2026, 4, 19), fetcher=fetch)

    assert res["suspect"] is False
    assert res["count"] == 12  # 6 real Publix + 6 real Kroger records
    out = tmp_path / "deals" / "2026-04-15.json"  # Wednesday-keyed
    assert out.exists()
    payload = json.loads(out.read_text())
    assert isinstance(payload, list) and len(payload) == 12
    # Publix listed first (config store order); real recorded BOGO record.
    assert payload[0]["product_name"] == "Smithfield Anytime Favorites Ham Steak"


# --- validation gate ------------------------------------------------------

def test_empty_product_names_flag_suspect(tmp_path):
    _write_config(tmp_path)
    fetch = _fetcher_from(
        {"publix": _deals("drift_empty_names.json"),
         "kroger": _deals("drift_empty_names.json")}
    )
    res = md.snapshot(tmp_path, today=date(2026, 4, 19), fetcher=fetch)
    assert res["suspect"] is True
    assert res["reason"]
    # raw snapshot still written for cross-reference
    assert (tmp_path / "deals" / "2026-04-15.json").exists()


def test_missing_merchant_flags_suspect(tmp_path):
    _write_config(tmp_path)
    fetch = _fetcher_from(
        {"publix": _deals("publix_valid.json"), "kroger": []}
    )
    res = md.snapshot(tmp_path, today=date(2026, 4, 19), fetcher=fetch)
    assert res["suspect"] is True
    assert "kroger" in res["reason"].lower()


# --- fetch discipline -----------------------------------------------------

def test_one_fetch_per_store(tmp_path):
    _write_config(tmp_path)
    fetch = _fetcher_from(
        {"publix": _deals("publix_valid.json"), "kroger": _deals("kroger_valid.json")}
    )
    md.snapshot(tmp_path, today=date(2026, 4, 19), fetcher=fetch)
    # exactly one full-flyer fetch per store, never per-keyword
    assert fetch.calls == [("publix", "37188"), ("kroger", "37188")]


# --- U6: confirm — menu, shopping list, forecast --------------------------

WED = date(2026, 4, 15)
import json as _json  # noqa: E402


def _confirm_setup(data_home, *, locked=True):
    (data_home / "boards").mkdir(parents=True, exist_ok=True)
    (data_home / "deals").mkdir(parents=True, exist_ok=True)
    (data_home / "menus").mkdir(parents=True, exist_ok=True)
    (data_home / "meals").mkdir(parents=True, exist_ok=True)
    opts = {"A": {"version": 2, "variation": None, "slots": [
        {"n": 1, "name": "Bourbon Chicken (Rice)", "locked": locked},
        {"n": 2, "name": "Spaghetti (Garlic Bread)", "locked": True},
        {"n": 3, "name": "Ham Dinner (Green Beans)", "locked": True},
        {"n": 4, "name": "Pork Ribs (Slaw)", "locked": True},
    ]}}
    (data_home / "boards" / f"{WED.isoformat()}.md").write_text(md.render_board(WED, opts))
    for name, ings in [("Bourbon Chicken", ["chicken"]), ("Spaghetti", ["pasta sauce"]),
                       ("Ham Dinner", ["ham"]), ("Pork Ribs", ["pork"])]:
        (data_home / "meals" / (md.slug(name) + ".md")).write_text(
            "---\nname: " + name + "\ningredients:\n" +
            "".join(f"  - {i}\n" for i in ings) + "---\n# " + name + "\n")
    deals = [
        {"retailer": "Publix", "product_name": "Perdue Chicken Strips",
         "sale_price": 3.50, "regular_price": 6.0, "savings": 2.5, "valid_to": None,
         "promo_text": ""},
        {"retailer": "Kroger", "product_name": "Tyson Chicken",
         "sale_price": 5.00, "regular_price": 7.0, "savings": 2.0, "valid_to": None,
         "promo_text": ""},
        {"retailer": "Kroger", "product_name": "Classico Pasta Sauce",
         "sale_price": 2.0, "regular_price": 3.0, "savings": 1.0, "valid_to": None,
         "promo_text": ""},
    ]
    (data_home / "deals" / f"{WED.isoformat()}.json").write_text(_json.dumps(deals))
    (data_home / "deals" / "ingredients-map.yml").write_text(
        "chicken: chicken\npasta sauce: pasta sauce\n")


def test_locked_board_writes_menu_with_dinners(tmp_path):
    _confirm_setup(tmp_path)
    res = md.confirm_menu(tmp_path, "A", today=WED)
    menu = (tmp_path / "menus" / f"{WED.isoformat()}.md").read_text()
    assert len(res["dinners"]) == 4
    assert "Bourbon Chicken (Rice)" in menu
    assert "## Dinners" in menu


def test_shopping_list_groups_under_cheaper_store(tmp_path):
    _confirm_setup(tmp_path)
    res = md.confirm_menu(tmp_path, "A", today=WED)
    # chicken is cheaper at Publix ($3.50 vs Kroger $5.00) -> lands under Publix
    publix = [i["product_name"] for i in res["shopping"]["by_store"].get("publix", [])]
    assert "Perdue Chicken Strips" in publix
    kroger = [i["ingredient"] for i in res["shopping"]["by_store"].get("kroger", [])]
    assert "chicken" not in kroger


def test_forecast_sums_price_and_savings(tmp_path):
    _confirm_setup(tmp_path)
    res = md.confirm_menu(tmp_path, "A", today=WED)
    # chosen: chicken@Publix 3.50 (save 2.5) + pasta sauce@Kroger 2.0 (save 1.0)
    assert res["shopping"]["forecast"]["total"] == 5.5
    assert res["shopping"]["forecast"]["savings"] == 3.5


def test_confirm_refuses_when_slots_unlocked(tmp_path):
    _confirm_setup(tmp_path, locked=False)
    with pytest.raises(ValueError, match="A1"):
        md.confirm_menu(tmp_path, "A", today=WED)
    assert not (tmp_path / "menus" / f"{WED.isoformat()}.md").exists()
