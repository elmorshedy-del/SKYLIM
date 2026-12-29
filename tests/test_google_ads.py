"""The Google Ads files (ads/, tools/google_ads.py): what an ad says is true, and nothing in the file can start by itself."""
import copy
import json
from datetime import timedelta

import pytest

from tools import google_ads as ads

PLAN = json.loads(ads.PLAN.read_text())


def edited(change) -> dict:
    plan = copy.deepcopy(PLAN)
    change(plan)
    return plan


def group(plan, camp=0, i=0):
    return plan["campaigns"][camp]["ad_groups"][i]


def test_the_test_campaign_has_nothing_wrong():
    assert ads.check(PLAN)[0] == []


def test_the_fifty_dollar_try_is_right_and_can_never_cost_more():
    quick = json.loads((ads.ROOT / "ads" / "quick-50.json").read_text())
    assert ads.check(quick)[0] == []
    assert [ads.budget_of(quick, c) for c in quick["campaigns"]] == [50]
    assert "Total budget: $50" in ads.paste_sheet(quick) and "{" not in ads.paste_sheet(quick)


@pytest.mark.parametrize("headline, says", [
    ("A Chauffeur in New York From the Airport", "30 allowed"),
    ("Cheap NYC Chauffeur", "never says"),
    ("$150 an Hour", "use a {token}"),
    ("Best NYC Chauffeur", "needs proof"),
    ("Black Escalade in NYC", "needs proof"),
    ("Available Now in NYC", "needs proof"),
    ("Call 212-555-0100", "phone number"),
    ("Chauffeur Service!", "exclamation"),
])
def test_an_ad_that_should_not_run_is_refused(headline, says):
    wrong, _ = ads.check(edited(lambda p: group(p)["headlines"].append(headline)))
    assert any(says in w for w in wrong), wrong


def test_a_test_that_runs_past_a_price_change_is_refused():
    wrong, _ = ads.check(edited(lambda p: p.update(end="2027-02-10")))
    assert any("before the price changes" in w for w in wrong)


def test_blocked_words_never_block_our_own_keywords():
    wrong, _ = ads.check(edited(lambda p: p["negatives"].append({"why": "x", "words": ["chauffeur"]})))
    assert any("also blocks our own keyword" in w for w in wrong)
    assert ads.blocks("rent a car", "how to rent a car nyc") and not ads.blocks("rent a car", "car to rent")
    assert not ads.blocks("bus", "business car service")


def test_everything_arrives_switched_off():
    rows = [r for r in ads.editor_rows(PLAN) if r.get("Campaign Type")]
    assert len(rows) == len(PLAN["campaigns"])
    for r in rows:
        assert r["Campaign Status"] == "Paused" and r["End Date"] == PLAN["end"] and r["Networks"] == "Google Search"
        assert {r["AI Max"], r["Text customization"], r["Final URL expansion"]} == {"Disabled"}


def test_every_campaign_has_a_place_and_every_row_a_known_column():
    rows = ads.editor_rows(PLAN)
    assert {r["Campaign"] for r in rows if r.get("Location")} == {c["name"] for c in PLAN["campaigns"]}
    assert {k for r in rows for k in r} <= set(ads.COLUMNS)


def test_the_price_in_the_ad_is_the_price_on_the_site():
    when = ads.at(PLAN["start"])
    assert ads.fill("{essex>jfk}", when) == ads.prices.money(ads.prices.journey("essex", "jfk", at=when).cents)
    assert ads.fill("{hourly}", when) == ads.prices.money(ads.prices.hourly(when + timedelta(hours=1)).cents)


@pytest.mark.parametrize("spend, bookings, says", [
    (0, 0, "wait"), (290, 0, "wait"), (300, 0, "stop"), (90, 1, "keep"), (150, 3, "grow"), (330, 2, "stop"), (250, 1, "wait")])
def test_the_verdict(spend, bookings, says):
    assert ads.verdict(100, spend, bookings, 336)[0] == says


def test_fifty_dollars_without_a_booking_proves_nothing():
    assert ads.verdict(225, 50, 0, 50)[0] == "wait"


def test_a_search_that_booked_is_never_put_forward_for_blocking(tmp_path):
    f = tmp_path / "terms.csv"
    f.write_text("Search terms report\nJanuary 2027\nSearch term,Campaign,Ad group,Clicks,Cost,Conversions\n"
                 "cheap chauffeur nyc,x,y,3,\"1,009.50\",1\nchauffeur jobs nyc,x,y,1,4.00,0\nwedding chauffeur nyc,x,y,1,5.00,0\n"
                 "Total: Search terms,,,5,18.50,1\n")
    s = ads.sort_terms(PLAN, ads.read_report(f))
    assert [r["term"] for r in s["booked"]] == ["cheap chauffeur nyc"] and s["booked"][0]["cost"] == 1009.5
    assert [r["term"] for r in s["block"]] == ["chauffeur jobs nyc"]
    assert [r["term"] for r in s["look"]] == ["wedding chauffeur nyc"]
