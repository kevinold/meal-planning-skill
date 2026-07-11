"""U4: ranked deal board builder.

Deterministic scoring/rendering is code (tested here); LLM matching of
unmapped Flipp strings is the skill layer's job (not tested here). Fixtures
lean on the real recorded Publix BOGO shape (null price, "SAVE UP TO $X" in
promo_text) so scoring survives real drift.
"""
import json
import sys
from datetime import date
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import meal_deals as md  # noqa: E402

WED = date(2026, 4, 15)  # a Wednesday anchor


def _setup(tmp_path, deals, imap, cards):
    (tmp_path / "deals").mkdir(parents=True, exist_ok=True)
    (tmp_path / "meals").mkdir(parents=True, exist_ok=True)
    (tmp_path / f"deals/{WED.isoformat()}.json").write_text(json.dumps(deals))
    (tmp_path / "deals" / "ingredients-map.yml").write_text(yaml.safe_dump(imap))
    for name, fm in cards.items():
        fm = {"name": name, **fm}
        (tmp_path / "meals" / (md.slug(name) + ".md")).write_text(
            "---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\n# " + name + "\n"
        )


def _deal(name, **kw):
    base = dict(
        retailer="Publix", product_name=name, brand=None, size=None,
        regular_price=None, sale_price=None, savings=None, promo_type="bogo",
        promo_text="", valid_from=None, valid_to="2026-04-22T03:59:59+00:00",
        image_url=None, source_id=None,
    )
    base.update(kw)
    return base


def test_mapped_deal_links_meal_and_ranks(tmp_path):
    deals = [
        _deal("Perdue Chicken Strips", savings=4.0),
        _deal("Store Brand Napkins", savings=9.0),  # mapped to nothing edible
    ]
    imap = {"chicken strips": "chicken"}
    cards = {"Bourbon Chicken": {"ingredients": ["chicken", "rice"]}}
    _setup(tmp_path, deals, imap, cards)

    res = md.build_board(tmp_path, today=WED)
    ranked = res["ranked"]
    # the chicken deal is mapped + unlocks a meal; napkins are unmapped
    top = ranked[0]
    assert top["product_name"] == "Perdue Chicken Strips"
    assert "Bourbon Chicken" in top["meals"]
    assert "Store Brand Napkins" in res["needs_matching"]
    # board file written and links the raw snapshot
    board = (tmp_path / "deals" / f"{WED.isoformat()}-board.md").read_text()
    assert "Bourbon Chicken" in board
    assert f"{WED.isoformat()}.json" in board


def test_unmapped_string_surfaced_not_dropped(tmp_path):
    deals = [_deal("Mystery Flavor Widget", savings=5.0)]
    _setup(tmp_path, deals, {"chicken": "chicken"}, {})
    res = md.build_board(tmp_path, today=WED)
    assert res["ranked"] == []
    assert "Mystery Flavor Widget" in res["needs_matching"]


def test_sooner_expiry_outranks_equal_savings(tmp_path):
    deals = [
        _deal("Chicken A", savings=4.0, valid_to="2026-04-25T03:59:59+00:00"),
        _deal("Chicken B", savings=4.0, valid_to="2026-04-18T03:59:59+00:00"),
    ]
    imap = {"chicken": "chicken"}
    cards = {"Bourbon Chicken": {"ingredients": ["chicken"]}}
    _setup(tmp_path, deals, imap, cards)
    res = md.build_board(tmp_path, today=WED)
    assert res["ranked"][0]["product_name"] == "Chicken B"  # expires sooner


def test_recently_cooked_meal_lowers_rotation_factor(tmp_path):
    deals = [_deal("Chicken Strips", savings=4.0)]
    imap = {"chicken": "chicken"}
    _setup(tmp_path, deals, imap, {"Bourbon Chicken": {"ingredients": ["chicken"]}})
    fresh = md.build_board(tmp_path, today=WED)["ranked"][0]["score"]

    # same board, but the unlocked meal was cooked last week
    _setup(tmp_path, deals, imap,
           {"Bourbon Chicken": {"ingredients": ["chicken"],
                                "last_cooked": (WED.isoformat())}})
    stale = md.build_board(tmp_path, today=WED)["ranked"][0]["score"]
    assert stale < fresh


def test_empty_map_sends_all_to_needs_matching(tmp_path):
    deals = [_deal("Perdue Chicken Strips", savings=4.0)]
    _setup(tmp_path, deals, {}, {"Bourbon Chicken": {"ingredients": ["chicken"]}})
    res = md.build_board(tmp_path, today=WED)
    assert res["ranked"] == []
    assert "Perdue Chicken Strips" in res["needs_matching"]


def test_bogo_null_price_savings_parsed_from_promo_text(tmp_path):
    deals = [_deal("Smithfield Ham Steak",
                   promo_text="Buy 1 Get 1 FREE* SAVE UP TO $3.99")]
    imap = {"ham": "ham"}
    _setup(tmp_path, deals, imap, {"Ham Dinner": {"ingredients": ["ham"]}})
    res = md.build_board(tmp_path, today=WED)
    assert res["ranked"][0]["savings"] == 3.99
