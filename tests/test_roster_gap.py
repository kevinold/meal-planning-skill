"""Roster gaps — high-value BOGO deals no roster meal can use.

The 4-week dogfood hit this repeatedly: Turkey Burgers / Ham Steak BOGO with
big savings, but nothing on the roster maps to them, so the savings went unused
(or the planner invented a fake meal). roster_gaps surfaces those so the skill
can offer to add a real meal to MEALS.md. Driven by the real recorded Publix
BOGO fixture.
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "deals"
ROSTER = ["Spaghetti and Meatballs", "Creamy Garlic Pork Chops",
          "Bourbon Chicken", "Smoked Turkey"]


def _setup(tmp_path, min_savings_deals="publix_valid.json"):
    (tmp_path / "deals").mkdir(parents=True, exist_ok=True)
    md.write_roster(tmp_path, "MEALS.md", ROSTER, title="Meals")
    # real recorded snapshot, Wednesday-keyed
    (tmp_path / "deals" / "2026-07-08.json").write_text(
        (FIX / min_savings_deals).read_text())
    (tmp_path / "deals" / "ingredients-map.yml").write_text(
        "ham steak: ham\nturkey burgers: turkey\nmeatballs: ground beef\n"
        "chicken strips: chicken\nchicken bites: chicken\npasta sauce: pasta sauce\n")


def test_ham_steak_is_a_gap_meatballs_and_turkey_are_not(tmp_path):
    _setup(tmp_path)
    gaps = md.roster_gaps(tmp_path, today=date(2026, 7, 8), min_savings=3.0)
    names = [g["product_name"] for g in gaps]
    # no ham/steak meal on the roster -> flagged (BOGO $3.99)
    assert "Smithfield Anytime Favorites Ham Steak" in names
    # roster has a meatball meal and a turkey meal -> those deals are covered
    assert not any("Meatball" in n for n in names)
    assert not any("Turkey Burgers" in n for n in names)
    # a condiment (pasta sauce) has no protein -> never a roster gap
    assert not any("Pasta Sauce" in n for n in names)


def test_gap_carries_savings_and_protein(tmp_path):
    _setup(tmp_path)
    gap = next(g for g in md.roster_gaps(tmp_path, today=date(2026, 7, 8))
               if "Ham Steak" in g["product_name"])
    assert gap["savings"] == 3.99  # parsed from the BOGO promo text
    assert gap["protein"] == "pork"
    assert gap["retailer"] == "Publix"


def test_min_savings_filters_small_deals(tmp_path):
    _setup(tmp_path)
    # raise the bar above the ham steak's $3.99 -> it drops out
    gaps = md.roster_gaps(tmp_path, today=date(2026, 7, 8), min_savings=5.0)
    assert not any("Ham Steak" in g["product_name"] for g in gaps)


def test_gaps_sorted_by_savings_desc(tmp_path):
    _setup(tmp_path)
    gaps = md.roster_gaps(tmp_path, today=date(2026, 7, 8), min_savings=0.0)
    savings = [g["savings"] for g in gaps]
    assert savings == sorted(savings, reverse=True)
