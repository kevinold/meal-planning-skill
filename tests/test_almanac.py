"""Option almanac: date-keyed memory of what was offered/chosen/dropped.

Board files gain option titles + a BOGO-hits note (they were context-thin);
each week gets a dated almanac entry under docs/knowledge/almanac/ so the week
skill can read the last N when drafting. Per-date files only, no index.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

WED = date(2026, 7, 8)


def _rich_options():
    return {
        "A": {"version": 1, "title": "Grill week", "variation": "Beef Tacos → Beef Nachos",
              "slots": [{"n": 1, "name": "Pork Ribs — Kroger St. Louis Ribs (Potatoes)", "locked": False}]},
        "C": {"version": 2, "title": "Value mix (Kroger-heavy)", "variation": None,
              "slots": [{"n": 1, "name": "Pork Ribs — Kroger Marinated (Potatoes)", "locked": True}]},
    }


# --- board enrichment -----------------------------------------------------

def test_board_titles_and_notes_round_trip():
    notes = "Best BOGO hits: Gia Russa sauce ($7.29 save, top) — all Publix."
    text = md.render_board(WED, _rich_options(), notes=notes)
    parsed = md.parse_board(text)
    assert parsed["A"]["title"] == "Grill week"
    # a parenthesised title must not be mistaken for a version
    assert parsed["C"]["title"] == "Value mix (Kroger-heavy)"
    assert parsed["C"]["version"] == 2
    assert parsed["C"]["slots"][0]["locked"] is True
    assert md.board_notes(text) == notes


def test_plain_board_still_parses_without_title():
    text = md.render_board(WED, {"A": {"slots": [{"n": 1, "name": "Tacos", "locked": False}]}})
    parsed = md.parse_board(text)
    assert parsed["A"]["title"] is None
    assert md.board_notes(text) is None


# --- almanac writing ------------------------------------------------------

def test_write_almanac_captures_offered_and_deals(tmp_path):
    (tmp_path / "boards").mkdir(parents=True)
    notes = "Best BOGO hits: Gia Russa sauce ($7.29 save)."
    (tmp_path / "boards" / f"{WED.isoformat()}.md").write_text(
        md.render_board(WED, _rich_options(), notes=notes))
    path = md.write_almanac(tmp_path, WED.isoformat())
    text = Path(path).read_text()
    assert "## Offered" in text
    assert "Grill week" in text and "Value mix (Kroger-heavy)" in text
    assert "Pork Ribs" in text
    assert "## Deals cited" in text and "Gia Russa" in text


def test_write_almanac_preserves_outcome_and_dropped(tmp_path):
    (tmp_path / "boards").mkdir(parents=True)
    (tmp_path / "boards" / f"{WED.isoformat()}.md").write_text(
        md.render_board(WED, _rich_options(), notes="deals"))
    md.write_almanac(tmp_path, WED.isoformat())
    md.record_almanac_dropped(tmp_path, WED.isoformat(), 'Pasta skillet — "not pasta again"')
    md.record_almanac_outcome(tmp_path, WED.isoformat(), confirmed="B", cooked=3)
    # re-drafting rewrites Offered/Deals but must keep Outcome + Dropped
    md.write_almanac(tmp_path, WED.isoformat())
    text = (tmp_path / "docs/knowledge/almanac" / f"{WED.isoformat()}.md").read_text()
    assert "not pasta again" in text
    assert "Confirmed: B" in text and "cooked 3" in text


def test_record_dropped_appends(tmp_path):
    (tmp_path / "boards").mkdir(parents=True)
    (tmp_path / "boards" / f"{WED.isoformat()}.md").write_text(md.render_board(WED, _rich_options()))
    md.write_almanac(tmp_path, WED.isoformat())
    md.record_almanac_dropped(tmp_path, WED.isoformat(), 'Ribs again — skip')
    md.record_almanac_dropped(tmp_path, WED.isoformat(), 'Too much pork')
    text = (tmp_path / "docs/knowledge/almanac" / f"{WED.isoformat()}.md").read_text()
    assert "Ribs again — skip" in text and "Too much pork" in text


# --- cross-week recall ----------------------------------------------------

def test_recent_almanac_reads_last_n_past_weeks(tmp_path):
    d = tmp_path / "docs/knowledge/almanac"
    d.mkdir(parents=True)
    for wk in ("2026-06-17", "2026-06-24", "2026-07-01", "2026-07-08"):
        (d / f"{wk}.md").write_text(f"# Almanac — week of {wk}\n")
    # drafting the 2026-07-15 week: recall the 3 most recent PAST entries
    recent = md.recent_almanac(tmp_path, today=date(2026, 7, 15), n=3)
    dates = [r["date"] for r in recent]
    assert dates == ["2026-07-08", "2026-07-01", "2026-06-24"]  # newest first, current excluded


def test_recent_almanac_empty_when_none(tmp_path):
    assert md.recent_almanac(tmp_path, today=WED, n=4) == []


def test_confirm_then_retro_merge_outcome(tmp_path):
    # confirm records the letter; retro adds cooks without dropping the letter
    md.record_almanac_outcome(tmp_path, WED.isoformat(), confirmed="B")
    md.record_almanac_outcome(tmp_path, WED.isoformat(), cooked=3, receipt_total=52.30)
    text = md._almanac_path(tmp_path, WED.isoformat()).read_text()
    assert "Confirmed: B" in text
    assert "cooked 3" in text and "receipt $52.30" in text
