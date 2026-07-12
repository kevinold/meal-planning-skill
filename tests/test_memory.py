"""Mnemosyne memory layer — markdown stays canonical, the db is derived.

memory_reindex wipes and rebuilds `.mnemosyne/mnemosyne.db` from the repo's
committed markdown (almanac entries = episodic, menus = cook history, the
current board = working memory with a TTL). memory_recall gives the week
skill free-text recall across all history ("any pasta vetoes?", "how did
ribs go?") that recent_almanac(n=3) can't. Fixtures are the real reference
menus, including the dirty 2026-04-12 retroactive log.
"""
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "meal-planning" / "menus"
WED = date(2026, 7, 8)


def _data_home(tmp_path):
    """Real-pipeline data home: reference menus + an almanac built the way
    the skill builds it (board -> write_almanac -> dropped/outcome)."""
    (tmp_path / "menus").mkdir()
    for f in FIX.glob("*.md"):  # includes the dirty 2026-04-12 retro log
        shutil.copy(f, tmp_path / "menus" / f.name)
    (tmp_path / "boards").mkdir()
    options = {"A": {"version": 1, "title": "Grill week", "variation": None,
                     "slots": [{"n": 1, "name": "Pork Ribs — Kroger St. Louis Ribs (Potatoes)",
                                "locked": False}]}}
    (tmp_path / "boards" / f"{WED.isoformat()}.md").write_text(
        md.render_board(WED, options, notes="Best BOGO hits: St. Louis Ribs ($5.99 save)."))
    md.write_almanac(tmp_path, WED.isoformat())
    md.record_almanac_dropped(tmp_path, WED.isoformat(),
                              'Pasta skillet — "not pasta again"')
    md.record_almanac_outcome(tmp_path, WED.isoformat(), confirmed="A", cooked=3)
    return tmp_path


def test_reindex_builds_db_from_markdown(tmp_path):
    dh = _data_home(tmp_path)
    n = md.memory_reindex(dh, today=WED)
    # 2 menus + 1 almanac + 1 board
    assert n == 4
    assert (dh / ".mnemosyne" / "mnemosyne.db").exists()


def test_recall_surfaces_dropped_note(tmp_path):
    dh = _data_home(tmp_path)
    md.memory_reindex(dh, today=WED)
    hits = md.memory_recall(dh, "pasta", n=3)
    assert any("not pasta again" in h["content"] for h in hits)
    assert any(h["source"] == "almanac" for h in hits)


def test_recall_reaches_menu_history_including_dirty_menu(tmp_path):
    dh = _data_home(tmp_path)
    md.memory_reindex(dh, today=WED)  # 2026-04-12 dirty log must not crash
    hits = md.memory_recall(dh, "tortellini", n=3)
    assert any("Tortellini" in h["content"] and h["source"] == "menu" for h in hits)


def test_reindex_is_idempotent(tmp_path):
    dh = _data_home(tmp_path)
    first = md.memory_reindex(dh, today=WED)
    second = md.memory_reindex(dh, today=WED)
    assert first == second
    hits = md.memory_recall(dh, "pasta", n=10)
    assert sum("not pasta again" in h["content"] for h in hits) == 1


def test_current_board_is_working_memory(tmp_path):
    dh = _data_home(tmp_path)
    md.memory_reindex(dh, today=WED)
    hits = md.memory_recall(dh, "ribs", n=5)
    assert any(h["source"] == "board" for h in hits)


def test_empty_data_home(tmp_path):
    assert md.memory_reindex(tmp_path, today=WED) == 0
    assert md.memory_recall(tmp_path, "anything") == []


def test_scaffold_gitignores_the_derived_db(tmp_path):
    md.scaffold(tmp_path)
    assert ".mnemosyne/" in (tmp_path / ".gitignore").read_text()
    md.scaffold(tmp_path)  # idempotent — no duplicate line
    assert (tmp_path / ".gitignore").read_text().count(".mnemosyne/") == 1
