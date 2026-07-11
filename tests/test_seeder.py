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
REF_MEALS = (FIX / "meal-planning" / "MEALS.md").read_text()  # 4 hermes meals
REF_SIDES = (FIX / "meal-planning" / "SIDES.md").read_text()  # 7 canonical sides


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


# --- seeding: MEALS.md + SIDES.md rosters ---------------------------------

def test_seed_writes_meals_roster_one_per_line(tmp_path):
    summary = md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT,
                      sides=REF_SIDES, extra_meals=REF_MEALS)
    roster = md.load_roster(tmp_path, "MEALS.md")
    assert len(roster) >= 33
    assert "Beef Tacos" in roster and "Bourbon Chicken" in roster
    # reference-only meals are folded into the roster too
    assert "Ground Chicken Taco Bake" in roster
    # every roster line is a single meal name
    lines = [l for l in (tmp_path / "MEALS.md").read_text().splitlines()
             if l.startswith("- ")]
    assert len(lines) == len(roster)
    assert summary["meals"] == len(roster)


def test_seed_writes_sides_roster(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], sides=REF_SIDES)
    sides = md.load_roster(tmp_path, "SIDES.md")
    assert "Roasted Broccoli" in sides and "Black Beans" in sides
    assert len(sides) == 7


def test_seed_does_not_dump_a_card_per_dish(tmp_path):
    # the whole point: roster is canonical, cards stay lazy
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    assert list((tmp_path / "meals").glob("*.md")) == []


def test_seed_records_preferences_in_config(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    cfg = yaml.safe_load((tmp_path / "config.yml").read_text())
    joined = " | ".join(cfg["preferences"]).lower()
    assert "ground chicken" in joined and "max 1/week" in joined


def test_empty_corpus_scaffolds_only(tmp_path):
    summary = md.seed(tmp_path, [], context_text=None)
    for d in ("meals", "menus", "boards", "deals", "docs/knowledge", "plans"):
        assert (tmp_path / d).is_dir()
    assert summary["meals"] == 0
    assert md.load_roster(tmp_path, "MEALS.md") == []


def test_reseed_preserves_manual_roster_additions(tmp_path):
    md.seed(tmp_path, [ZEROCLAW])
    # user hand-adds a meal to MEALS.md
    with (tmp_path / "MEALS.md").open("a") as f:
        f.write("- Homemade Pizza Night\n")
    md.seed(tmp_path, [ZEROCLAW])  # re-seed must not drop it
    roster = md.load_roster(tmp_path, "MEALS.md")
    assert "Homemade Pizza Night" in roster
    assert roster.count("Beef Tacos") == 1  # no duplication


def test_dirty_menu_reconciles_against_roster(tmp_path):
    md.seed(tmp_path, [ZEROCLAW], context_text=CONTEXT)
    (tmp_path / "menus" / "2026-04-12.md").write_text(DIRTY_MENU)
    report = md.reconcile_menus(tmp_path)
    # a menu dish already in the roster is matched; unknowns are surfaced only
    assert isinstance(report["unmatched"], list)
    assert "Beef Tacos" not in report["unmatched"]  # in the roster


def test_scaffold_inits_git_repo_when_absent(tmp_path):
    md.scaffold(tmp_path)
    assert (tmp_path / ".git").is_dir()  # non-repo data home gets git init


def test_scaffold_writes_ingredients_map_stub(tmp_path):
    md.scaffold(tmp_path)
    imap = md.load_ingredients_map(tmp_path)
    assert imap.get("pasta sauce") == "pasta sauce"


# --- U7: actuals retro, card updates, variation promotion -----------------

MENU_DATE = "2026-04-15"


def _menu_with_dinners(tmp_path, dinners, *, forecast=None):
    (tmp_path / "menus").mkdir(parents=True, exist_ok=True)
    lines = [f"# Week of {MENU_DATE}", "", "## Dinners", ""]
    lines += [f"- {d}" for d in dinners]
    if forecast is not None:
        lines += ["", "## Forecast", "", f"- Projected total: ${forecast:.2f}"]
    (tmp_path / "menus" / f"{MENU_DATE}.md").write_text("\n".join(lines) + "\n")


def _seed_cards(tmp_path, names):
    for n in names:
        md.write_card(tmp_path, n)


def test_default_retro_advances_all_cards(tmp_path):
    names = ["Beef Tacos", "Bourbon Chicken", "Pork Ribs", "Spaghetti"]
    _seed_cards(tmp_path, names)
    _menu_with_dinners(tmp_path, [f"{n} (Side)" for n in names])
    res = md.record_actuals(tmp_path, MENU_DATE)
    assert len(res["cooked"]) == 4 and res["skipped"] == []
    for n in names:
        fm = _frontmatter(tmp_path / "meals" / (md.slug(n) + ".md"))
        assert fm["times_cooked"] == 1
        assert fm["last_cooked"] == MENU_DATE
    assert "## Actuals" in (tmp_path / "menus" / f"{MENU_DATE}.md").read_text()


def test_retro_override_skips_one_meal(tmp_path):
    names = ["Beef Tacos", "Bourbon Chicken", "Pork Ribs", "Skillet Supper"]
    _seed_cards(tmp_path, names)
    _menu_with_dinners(tmp_path, names)
    res = md.record_actuals(tmp_path, MENU_DATE, skipped=["Skillet Supper"])
    assert len(res["cooked"]) == 3
    assert res["skipped"] == ["Skillet Supper"]
    # the skipped meal's card is NOT advanced
    fm = _frontmatter(tmp_path / "meals" / (md.slug("Skillet Supper") + ".md"))
    assert fm["times_cooked"] == 0 and fm["last_cooked"] is None


def test_retro_is_idempotent_once_closed(tmp_path):
    _seed_cards(tmp_path, ["Beef Tacos"])
    _menu_with_dinners(tmp_path, ["Beef Tacos"])
    md.record_actuals(tmp_path, MENU_DATE)
    res2 = md.record_actuals(tmp_path, MENU_DATE)
    assert res2["already_closed"] is True
    fm = _frontmatter(tmp_path / "meals" / (md.slug("Beef Tacos") + ".md"))
    assert fm["times_cooked"] == 1  # not double-counted


def test_two_week_cycle_accumulates_history(tmp_path):
    _seed_cards(tmp_path, ["Beef Tacos"])
    for wk in ("2026-04-08", "2026-04-15"):
        (tmp_path / "menus").mkdir(exist_ok=True)
        (tmp_path / "menus" / f"{wk}.md").write_text(
            f"# Week of {wk}\n\n## Dinners\n\n- Beef Tacos (Side)\n")
        md.record_actuals(tmp_path, wk)
    fm = _frontmatter(tmp_path / "meals" / (md.slug("Beef Tacos") + ".md"))
    assert fm["times_cooked"] == 2
    assert fm["last_cooked"] == "2026-04-15"  # most recent week


def test_liked_variation_promotes_to_new_card(tmp_path):
    _seed_cards(tmp_path, ["Beef Tacos"])
    md.record_variation_verdict(tmp_path, "Beef Tacos", "Chicken Nachos", liked=True)
    card = tmp_path / "meals" / (md.slug("Chicken Nachos") + ".md")
    assert card.exists()
    text = card.read_text()
    assert "Beef Tacos" in text  # provenance recorded


def test_variation_rejected_twice_sets_backoff(tmp_path):
    _seed_cards(tmp_path, ["Beef Tacos"])
    md.record_variation_verdict(tmp_path, "Beef Tacos", "Tofu Tacos", liked=False)
    entry = md.record_variation_verdict(tmp_path, "Beef Tacos", "Tofu Tacos", liked=False)
    assert entry["rejections"] == 2 and entry["backed_off"] is True
    fm = _frontmatter(tmp_path / "meals" / (md.slug("Beef Tacos") + ".md"))
    var = next(v for v in fm["variations"] if v["name"] == "Tofu Tacos")
    assert var["backed_off"] is True


def test_receipt_total_records_forecast_delta(tmp_path):
    _seed_cards(tmp_path, ["Beef Tacos"])
    _menu_with_dinners(tmp_path, ["Beef Tacos"], forecast=40.00)
    md.record_actuals(tmp_path, MENU_DATE, receipt_total=47.50)
    actuals = (tmp_path / "menus" / f"{MENU_DATE}.md").read_text()
    assert "47.50" in actuals
    assert "7.50" in actuals  # delta vs $40 forecast


# --- helpers --------------------------------------------------------------

def _frontmatter(path):
    text = Path(path).read_text()
    _, fm, _ = text.split("---", 2)
    return yaml.safe_load(fm)
