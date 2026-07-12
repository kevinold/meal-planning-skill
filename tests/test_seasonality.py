"""Seasonality — don't offer a winter comfort meal in mid-July.

The dogfood offered White Chicken Chili in July; it predictably got skipped.
Tag meals warm/cold/any and the calendar warm/cold/shoulder, so drafting can
deprioritize clearly out-of-season meals.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402


def test_current_season_by_month():
    assert md.current_season(date(2026, 7, 8)) == "warm"
    assert md.current_season(date(2026, 1, 15)) == "cold"
    assert md.current_season(date(2026, 4, 10)) == "shoulder"


def test_meal_season_tagging():
    assert md.meal_season("White Chicken Chili") == "cold"
    assert md.meal_season("Grilled Greek Chicken") == "warm"
    assert md.meal_season("Beef Tacos") == "any"
    assert md.meal_season("Taco Bake") == "any"      # "bake" is not a cold signal
    assert md.meal_season("Beef Burgers") == "warm"


def test_off_season_flags_chili_in_july_not_in_january():
    assert md.off_season("White Chicken Chili", date(2026, 7, 8)) is True
    assert md.off_season("White Chicken Chili", date(2026, 1, 8)) is False
    # a warm meal in deep winter is also off-season
    assert md.off_season("Grilled Chicken", date(2026, 1, 8)) is True
    # 'any' meals are never off-season; shoulder months flag nothing
    assert md.off_season("Beef Tacos", date(2026, 7, 8)) is False
    assert md.off_season("White Chicken Chili", date(2026, 4, 10)) is False


def test_meal_stats_carries_season(tmp_path):
    md.write_roster(tmp_path, "MEALS.md", ["White Chicken Chili", "Beef Tacos"],
                    title="Meals")
    stats = {s["name"]: s for s in md.meal_stats(tmp_path, today=date(2026, 7, 8))}
    assert stats["White Chicken Chili"]["season"] == "cold"
    assert stats["White Chicken Chili"]["off_season"] is True
    assert stats["Beef Tacos"]["off_season"] is False
