"""Variety/coverage signal — the gap the 4-week dogfood exposed.

Rotation only excluded recently-cooked meals; nothing pushed toward idle roster
meals or flagged single-protein options, so the tool offered monotone
"sale-sweep" options every week and variety came only from human veto. Also,
recency counted *planned* menu dinners, so a skipped meal was wrongly excluded.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402


def _roster(tmp_path, names):
    md.write_roster(tmp_path, "MEALS.md", names, title="Meals")


def _menu(tmp_path, wk, dinners, cooked=None, skipped=None):
    (tmp_path / "menus").mkdir(parents=True, exist_ok=True)
    lines = [f"# Week of {wk}", "", "## Dinners", ""] + [f"- {d}" for d in dinners]
    if cooked is not None or skipped is not None:
        lines += ["", "## Actuals", ""]
        lines += [f"- Cooked: {c}" for c in (cooked or [])]
        lines += [f"- Skipped: {s}" for s in (skipped or [])]
    (tmp_path / "menus" / f"{wk}.md").write_text("\n".join(lines) + "\n")


# --- protein tagging ------------------------------------------------------

def test_protein_tagging():
    assert md.meal_protein("Pork Ribs") == "pork"
    assert md.meal_protein("Bourbon Chicken") == "chicken"
    assert md.meal_protein("Beef Tacos") == "beef"
    assert md.meal_protein("Smoked Turkey") == "turkey"
    assert md.meal_protein("Nashville Hot Sausage Skillet") == "sausage"
    assert md.meal_protein("Ham Steak Dinner") == "pork"  # ham -> pork
    assert md.meal_protein("Grown-up Hamburger Helper") == "beef"  # not pork!


# --- recency from actuals, not planned menu ------------------------------

def test_skipped_meal_is_not_counted_as_cooked(tmp_path):
    _roster(tmp_path, ["Beef Tacos", "Grilled Greek Chicken"])
    _menu(tmp_path, "2026-06-17",
          ["Beef Tacos", "Grilled Greek Chicken"],
          cooked=["Beef Tacos"], skipped=["Grilled Greek Chicken"])
    guard = md.rotation_guard(tmp_path, today=date(2026, 6, 20), weeks=3)
    assert "Beef Tacos" in guard["excluded"]        # actually cooked
    assert "Grilled Greek Chicken" in guard["eligible"]  # skipped -> still fair game


def test_recency_falls_back_to_planned_before_retro(tmp_path):
    # a menu with no ## Actuals yet: assume planned == cooked until the retro corrects
    _roster(tmp_path, ["Beef Tacos"])
    _menu(tmp_path, "2026-06-17", ["Beef Tacos"])  # no actuals
    guard = md.rotation_guard(tmp_path, today=date(2026, 6, 20), weeks=3)
    assert "Beef Tacos" in guard["excluded"]


# --- coverage / staleness signal -----------------------------------------

def test_meal_stats_reports_last_cooked_and_times(tmp_path):
    _roster(tmp_path, ["Beef Tacos", "Bourbon Chicken", "Pork Ribs"])
    _menu(tmp_path, "2026-06-17", ["Beef Tacos"], cooked=["Beef Tacos"])
    _menu(tmp_path, "2026-06-24", ["Beef Tacos"], cooked=["Beef Tacos"])
    stats = {s["name"]: s for s in md.meal_stats(tmp_path, today=date(2026, 7, 1))}
    assert stats["Beef Tacos"]["times_cooked"] == 2
    assert stats["Beef Tacos"]["last_cooked"] == "2026-06-24"
    assert stats["Bourbon Chicken"]["times_cooked"] == 0
    assert stats["Bourbon Chicken"]["last_cooked"] is None
    assert stats["Bourbon Chicken"]["protein"] == "chicken"


def test_coverage_surfaces_never_cooked_first(tmp_path):
    _roster(tmp_path, ["Beef Tacos", "Bourbon Chicken", "Pork Ribs", "Orange Chicken"])
    _menu(tmp_path, "2026-06-24", ["Beef Tacos", "Pork Ribs"],
          cooked=["Beef Tacos", "Pork Ribs"])
    cov = md.coverage(tmp_path, today=date(2026, 7, 1), n=2)
    names = [c["name"] for c in cov]
    # the two never-cooked meals come first, ahead of the recently-cooked ones
    assert set(names) == {"Bourbon Chicken", "Orange Chicken"}
