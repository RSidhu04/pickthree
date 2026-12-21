import json
from pathlib import Path

import pytest

from app import ranking
from app.assumptions import Assumptions
from app.quality import check_listing, city_arv_per_sqft
from app.summary import extract_numbers, verify_numbers

SEED = json.loads((Path(__file__).parent.parent / "app" / "data" / "properties.json").read_text())
A = Assumptions()


def listing(**overrides) -> dict:
    base = {
        "id": "T1", "address": "1 Test St", "city": "Dallas", "state": "TX", "beds": 3, "sqft": 1500,
        "list_price": 150_000, "arv_estimate": 250_000, "repair_estimate": 25_000,
        "rent_estimate_monthly": 2_000, "days_listed": 10, "status": "Active",
    }
    base.update(overrides)
    return base


def codes(issues) -> set[str]:
    return {i.code for i in issues}


# --- data quality ---

def test_missing_arv_blocks_flip_but_not_rental():
    issues = check_listing(listing(arv_estimate=None), {})
    missing = next(i for i in issues if i.code == "missing_arv")
    assert missing.severity == "error"
    assert missing.blocks == ("flip",)


def test_missing_rent_blocks_rental_only():
    issues = check_listing(listing(rent_estimate_monthly=0), {})
    assert next(i for i in issues if i.code == "missing_rent").blocks == ("rental",)


def test_missing_price_blocks_everything():
    issues = check_listing(listing(list_price=None), {})
    assert set(next(i for i in issues if i.code == "missing_price").blocks) == {"flip", "rental"}


def test_tight_bedrooms_is_a_warning():
    # Listing P029 in the seed data: 4 beds in 872 sq ft.
    issues = check_listing(listing(beds=4, sqft=872), {})
    assert "tight_bedrooms" in codes(issues)
    assert all(i.severity != "error" for i in issues)


def test_arv_far_from_city_median_is_flagged():
    medians = {"dallas": 150.0}
    assert "arv_outlier" in codes(check_listing(listing(arv_estimate=400_000, sqft=1_000), medians))  # $400/sqft
    assert "arv_outlier" not in codes(check_listing(listing(arv_estimate=160_000, sqft=1_000), medians))


def test_city_median_needs_enough_listings():
    few = [listing(city="Tiny", arv_estimate=100_000, sqft=1_000)] * 2
    assert "tiny" not in city_arv_per_sqft(few)
    assert city_arv_per_sqft(few * 2)["tiny"] == pytest.approx(100.0)


def test_pending_and_long_on_market_are_not_errors():
    issues = check_listing(listing(status="Pending", days_listed=90), {})
    by_code = {i.code: i.severity for i in issues}
    assert by_code["pending"] == "warning"
    assert by_code["long_on_market"] == "info"


def test_seed_listing_p029_gets_both_warnings():
    medians = city_arv_per_sqft(SEED)
    p029 = next(p for p in SEED if p["id"] == "P029")
    assert {"tight_bedrooms", "arv_outlier"} <= codes(check_listing(p029, medians))


# --- ranking ---

def test_more_checks_passed_beats_higher_return():
    # B has the higher ROI but fails the 70% rule; A passes all three checks.
    a = listing(id="A", list_price=174_000, arv_estimate=250_000, repair_estimate=0)       # ROI ≈ 22.4%
    b = listing(id="B", list_price=100_000, arv_estimate=250_000, repair_estimate=78_000)  # ROI ≈ 23.7%
    rows = ranking.evaluate([b, a], A, "flip")
    ev = {r["id"]: r["evaluations"]["flip"] for r in rows}
    assert ev["B"]["primary"] > ev["A"]["primary"]
    assert ev["A"]["passed"] == 3 and ev["B"]["passed"] < 3
    assert [r["id"] for r in rows] == ["A", "B"]


def test_unrankable_listings_go_last_with_a_reason():
    rows = ranking.evaluate([listing(id="X", arv_estimate=None), listing(id="Y")], A, "flip")
    assert [r["id"] for r in rows] == ["Y", "X"]
    assert rows[1]["rank"] is None
    assert rows[1]["why"].startswith("Not ranked")
    # The same listing can still be ranked as a rental.
    assert ranking.evaluate([listing(id="X", arv_estimate=None)], A, "rental")[0]["rank"] == 1


def test_pending_listings_are_hidden_unless_asked_for():
    rows = [listing(id="P", status="Pending"), listing(id="Q")]
    assert [r["id"] for r in ranking.evaluate(rows, A, "flip")] == ["Q"]
    assert len(ranking.evaluate(rows, A, "flip", include_pending=True)) == 2


def test_stress_view_uses_stressed_numbers():
    base = ranking.evaluate([listing()], A, "flip")[0]["evaluations"]["flip"]
    hit = ranking.evaluate([listing()], A, "flip", stress=True)[0]["evaluations"]["flip"]
    assert hit["metrics"]["net_profit"] < base["metrics"]["net_profit"]
    assert base["stress"]["primary"] == pytest.approx(hit["primary"])


def test_why_line_names_the_numbers_behind_the_rank():
    row = ranking.evaluate([listing()], A, "rental")[0]
    m = row["evaluations"]["rental"]["metrics"]
    assert f"{m['cash_on_cash'] * 100:.1f}%" in row["why"]
    assert "rental checks" in row["why"]


def test_changing_a_threshold_changes_the_checks():
    strict = A.model_copy(update={"min_flip_profit": 1_000_000})
    rows = ranking.evaluate(SEED, strict, "flip")
    assert all(not c["passed"] for r in rows for c in r["evaluations"]["flip"]["checks"] if c["key"] == "profit")


def test_seed_data_ranks_every_available_listing():
    rows = ranking.evaluate(SEED, A, "flip")
    assert len(rows) == 25  # 30 listings minus 5 pending
    assert [r["rank"] for r in rows] == list(range(1, 26))


# --- AI summary verifier ---

def test_extracts_money_and_percentages_in_common_formats():
    money, pct = extract_numbers("Profit of $40.2k on $193,480 in, a 20.8% return. Rent $2,660/mo, $1.2M nope 5 %.")
    assert money == pytest.approx([40_200, 193_480, 2_660, 1_200_000])
    assert pct == pytest.approx([20.8, 5])


def test_verifier_accepts_rounded_numbers_that_match():
    assert verify_numbers("About $40k profit, a 21% return.", [40_200], [20.78]) == []


def test_verifier_flags_numbers_the_product_never_computed():
    bad = verify_numbers("Expect $55,000 profit and a 30% return.", [40_200, 193_480], [20.78])
    assert bad == ["$55,000", "30%"]
