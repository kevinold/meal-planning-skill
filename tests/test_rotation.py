"""U5: weekly driver — rotation guard, board persistence, new-week detection.

The lock *grammar* ("keep A2, swap A1") is skill prose validated by golden
scenarios in skills/week/references/; the code tested here is the rotation
guard, the board round-trip that makes locks survive across sessions, and
Wednesday-boundary week detection.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "meal-planning" / "menus"
WED = date(2026, 4, 15)


def _menus(data_home):
    (data_home / "menus").mkdir(parents=True, exist_ok=True)
    for m in FIX.glob("*.md"):
        (data_home / "menus" / m.name).write_text(m.read_text())


# --- rotation guard -------------------------------------------------------

def test_rotation_excludes_recently_cooked_from_menu_series(tmp_path):
    _menus(tmp_path)
    md.write_roster(tmp_path, "MEALS.md",
                    ["Creamy Garlic Pork Chops",  # in the 2026-04-19 menu
                     "Beef Tacos"],               # only in 2026-04-12 menu
                    title="Meals")

    # window of 1 week, evaluated 2026-04-24:
    #   2026-04-19 is 5 days back (recent) -> pork chops excluded
    #   2026-04-12 is 12 days back (stale) -> beef tacos eligible
    guard = md.rotation_guard(tmp_path, today=date(2026, 4, 24), weeks=1)
    assert "Creamy Garlic Pork Chops" in guard["excluded"]
    assert "Beef Tacos" in guard["eligible"]


def test_rotation_all_eligible_when_no_history(tmp_path):
    (tmp_path / "menus").mkdir(parents=True)
    md.write_roster(tmp_path, "MEALS.md", ["Beef Tacos"], title="Meals")
    guard = md.rotation_guard(tmp_path, today=WED, weeks=3)
    assert guard["excluded"] == []
    assert "Beef Tacos" in guard["eligible"]


# --- board persistence (locks survive across sessions) --------------------

def _options():
    return {
        "A": {"version": 2,
              "variation": "Beef Tacos -> Chicken Nachos",
              "slots": [
                  {"n": 1, "name": "Ground Chicken Taco Bake (Black Beans)", "locked": True},
                  {"n": 2, "name": "Bourbon Chicken (Rice)", "locked": False},
                  {"n": 3, "name": "Creamy Garlic Pork Chops (Broccoli)", "locked": True},
              ]},
        "B": {"version": 1, "variation": None,
              "slots": [{"n": 1, "name": "Pork Ribs", "locked": False}]},
    }


def test_board_locks_round_trip_through_disk(tmp_path):
    (tmp_path / "boards").mkdir(parents=True)
    opts = _options()
    text = md.render_board(WED, opts)
    path = tmp_path / "boards" / f"{WED.isoformat()}.md"
    path.write_text(text)

    parsed = md.parse_board(path.read_text())
    assert parsed["A"]["version"] == 2
    locks = {s["n"]: s["locked"] for s in parsed["A"]["slots"]}
    assert locks == {1: True, 2: False, 3: True}
    assert parsed["A"]["slots"][0]["name"].startswith("Ground Chicken Taco Bake")
    assert parsed["A"]["variation"] == "Beef Tacos -> Chicken Nachos"


def test_render_has_exactly_one_variation_per_option(tmp_path):
    text = md.render_board(WED, _options())
    # Option A has a variation, Option B does not -> exactly one variation line.
    assert text.count("Variation:") == 1


# --- new-week detection ---------------------------------------------------

def test_week_state_new_then_open(tmp_path):
    (tmp_path / "boards").mkdir(parents=True)
    assert md.week_state(tmp_path, today=date(2026, 4, 19)) == "new"  # Sunday -> Wed 04-15
    (tmp_path / "boards" / "2026-04-15.md").write_text("# Options\n")
    assert md.week_state(tmp_path, today=date(2026, 4, 19)) == "open"
