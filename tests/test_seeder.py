"""U3: data scaffolder + meal-card seeder.

Test-first against the real reference corpus copied into tests/fixtures/
(zeroclaw session logs + meal-planning CONTEXT.md + a known dirty menu).
"""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
ZEROCLAW = (FIX / "zeroclaw" / "2026-04-18.md").read_text()
CONTEXT = (FIX / "meal-planning" / "CONTEXT.md").read_text()
DIRTY_MENU = (FIX / "meal-planning" / "menus" / "2026-04-12.md").read_text()


# --- parsers --------------------------------------------------------------

def test_parse_dishes_from_real_corpus():
    dishes = md.parse_dishes(ZEROCLAW)
    assert len(dishes) >= 33
    assert "Beef Tacos" in dishes
    assert "Creamy Garlic Pork Chops" in dishes
    assert "Bourbon Chicken" in dishes


def test_parse_brands_includes_later_addition():
    brands = md.parse_brands(ZEROCLAW)
    assert len(brands) >= 17
    assert "Doritos" in brands
    assert "Springer Mountain Farms Chicken" in brands  # "Also add to it ..."


def test_parse_preferences_ground_chicken_rule():
    prefs = md.parse_preferences(CONTEXT)
    joined = " | ".join(prefs).lower()
    assert "ground chicken" in joined
    assert "max 1/week" in joined
    assert any("mushroom" in p.lower() for p in prefs)


# --- seeding --------------------------------------------------------------

def test_seed_writes_at_least_33_cards(tmp_path):
    summary = md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    cards = list((tmp_path / "meals").glob("*.md"))
    assert len(cards) >= 33
    assert summary["cards_written"] >= 33
    # each card has name + verdicts fields
    fm = _frontmatter(tmp_path / "meals" / (md.slug("Beef Tacos") + ".md"))
    assert fm["name"] == "Beef Tacos"
    assert fm["verdicts"] == []
    assert fm["times_cooked"] == 0


def test_seed_records_preferences_in_config(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    cfg = yaml.safe_load((tmp_path / "config.yml").read_text())
    joined = " | ".join(cfg["preferences"]).lower()
    assert "ground chicken" in joined and "max 1/week" in joined


def test_empty_corpus_scaffolds_only(tmp_path):
    summary = md.seed(tmp_path, [], context_text=None)
    for d in ("meals", "menus", "boards", "deals", "docs/knowledge", "plans"):
        assert (tmp_path / d).is_dir()
    assert summary["cards_written"] == 0
    assert list((tmp_path / "meals").glob("*.md")) == []


def test_reseed_is_idempotent(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    before = len(list((tmp_path / "meals").glob("*.md")))
    summary2 = md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    after = len(list((tmp_path / "meals").glob("*.md")))
    assert after == before
    assert summary2["cards_written"] == 0  # nothing new on re-run


def test_dirty_menu_reconciles_without_fabricating_cards(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    (tmp_path / "menus" / "2026-04-12.md").write_text(DIRTY_MENU)
    before = set(p.name for p in (tmp_path / "meals").glob("*.md"))
    # reconcile must not crash and must not create cards for menu-only dishes
    report = md.reconcile_menus(tmp_path)
    after = set(p.name for p in (tmp_path / "meals").glob("*.md"))
    assert after == before  # no fabricated cards
    assert isinstance(report["unmatched"], list)


def test_scaffold_inits_git_repo_when_absent(tmp_path):
    md.scaffold(tmp_path)
    assert (tmp_path / ".git").is_dir()  # non-repo data home gets git init


def test_scaffold_writes_ingredients_map_stub(tmp_path):
    md.scaffold(tmp_path)
    imap = md.load_ingredients_map(tmp_path)
    assert imap.get("pasta sauce") == "pasta sauce"


# --- helpers --------------------------------------------------------------

def _frontmatter(path):
    text = Path(path).read_text()
    _, fm, _ = text.split("---", 2)
    return yaml.safe_load(fm)
