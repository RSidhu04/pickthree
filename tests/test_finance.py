"""Return math, checked against numbers worked out by hand.

Each expected value is written as the arithmetic a person would do on paper,
not by calling the function under test, so a formula bug cannot hide.
"""
import pytest
from pydantic import ValidationError

from app.assumptions import Assumptions
from app.finance import DealInputs, flip_metrics, monthly_payment, rental_metrics, stressed

A = Assumptions()  # defaults: 2% buy, 1%/mo × 6 holding, 8% sell, 70% rule, 25% down at 7%, ...


# --- mortgage payment ---

def test_monthly_payment_matches_known_amortization_value():
    # $100,000 at 6% for 30 years is a textbook $599.55/month.
    assert monthly_payment(100_000, 0.06, 30) == pytest.approx(599.55, abs=0.01)


def test_monthly_payment_zero_rate_is_straight_division():
    assert monthly_payment(120_000, 0.0, 10) == pytest.approx(1_000)


def test_monthly_payment_no_loan_is_zero():
    assert monthly_payment(0, 0.07, 30) == 0


# --- flip ---

P001 = DealInputs(list_price=156_000, arv=254_000, repairs=25_000, monthly_rent=2_660, state="TX")


def test_flip_costs_profit_and_roi_for_listing_p001():
    f = flip_metrics(P001, A)
    assert f.purchase_closing == pytest.approx(156_000 * 0.02)            # 3,120
    assert f.holding_costs == pytest.approx(156_000 * 0.01 * 6)           # 9,360
    assert f.selling_costs == pytest.approx(254_000 * 0.08)               # 20,320
    assert f.total_cash_in == pytest.approx(156_000 + 25_000 + 3_120 + 9_360)  # 193,480
    assert f.net_profit == pytest.approx(254_000 - 20_320 - 193_480)      # 40,200
    assert f.roi == pytest.approx(40_200 / 193_480)                       # 20.8%
    assert f.gross_spread == pytest.approx(254_000 - 156_000 - 25_000)    # 73,000


def test_seventy_percent_rule_can_fail_on_a_profitable_deal():
    # P001 makes money on paper but asks more than the 70% rule allows:
    # 0.70 × 254,000 − 25,000 = 152,800 < 156,000.
    f = flip_metrics(P001, A)
    assert f.max_offer_70 == pytest.approx(152_800)
    assert f.meets_70_rule is False
    assert f.net_profit > 0


def test_seventy_percent_rule_boundary_counts_as_a_pass():
    d = DealInputs(list_price=150_000, arv=250_000, repairs=25_000, monthly_rent=0)
    assert flip_metrics(d, A).meets_70_rule is True  # 0.70 × 250k − 25k = 150k exactly


def test_flip_loss_is_negative_not_clamped():
    d = DealInputs(list_price=256_000, arv=275_000, repairs=41_000, monthly_rent=0)  # listing P010
    f = flip_metrics(d, A)
    assert f.net_profit < 0
    assert f.roi < 0


# --- rental ---

P004 = DealInputs(list_price=147_000, arv=259_000, repairs=21_000, monthly_rent=2_630, state="TX")


def test_rental_noi_and_cap_rate_for_listing_p004():
    r = rental_metrics(P004, A)
    all_in = 147_000 + 21_000                       # 168,000
    gross = 2_630 * 12                              # 31,560
    effective = gross * (1 - 0.08)                  # 29,035.20
    opex = (effective * 0.08                        # management 2,322.82
            + gross * 0.10                          # maintenance 3,156
            + all_in * 0.016                        # Texas tax 2,688
            + all_in * 0.006)                       # insurance 1,008
    assert r.all_in_cost == pytest.approx(all_in)
    assert r.effective_income == pytest.approx(effective)
    assert r.noi == pytest.approx(effective - opex)             # 19,860.38
    assert r.cap_rate == pytest.approx((effective - opex) / all_in)  # 11.8%
    assert r.gross_yield == pytest.approx(gross / all_in)


def test_rental_cash_flow_and_cash_on_cash_for_listing_p004():
    r = rental_metrics(P004, A)
    loan = 147_000 * 0.75                                   # 110,250
    payment = monthly_payment(loan, 0.07, 30)               # ≈ 733.50
    assert payment == pytest.approx(733.50, abs=0.05)
    cash_in = 147_000 * 0.25 + 21_000 + 147_000 * 0.03      # 62,160
    assert r.loan_amount == pytest.approx(loan)
    assert r.cash_invested == pytest.approx(cash_in)
    assert r.annual_cash_flow == pytest.approx(r.noi - payment * 12)
    assert r.cash_on_cash == pytest.approx((r.noi - payment * 12) / cash_in)  # ≈ 17.8%
    assert r.dscr == pytest.approx(r.noi / (payment * 12))


def test_rent_to_cost_is_the_one_percent_rule_ratio():
    r = rental_metrics(P004, A)
    assert r.rent_to_cost == pytest.approx(2_630 / 168_000)  # 1.57%


def test_property_tax_depends_on_state():
    tx = rental_metrics(P004, A)
    tn = rental_metrics(DealInputs(147_000, 259_000, 21_000, 2_630, state="TN"), A)
    assert tx.property_tax == pytest.approx(168_000 * 0.016)
    assert tn.property_tax == pytest.approx(168_000 * 0.006)
    assert tn.noi > tx.noi


def test_unknown_state_uses_default_tax_rate():
    r = rental_metrics(DealInputs(100_000, 0, 0, 1_000, state="CA"), A)
    assert r.property_tax == pytest.approx(100_000 * A.default_tax_rate)


def test_all_cash_purchase_has_no_debt_service():
    cash = A.model_copy(update={"down_payment_pct": 1.0})
    r = rental_metrics(P004, cash)
    assert r.annual_debt_service == 0
    assert r.dscr is None
    assert r.annual_cash_flow == pytest.approx(r.noi)


# --- stress test ---

def test_stress_raises_repairs_and_lowers_estimates():
    s = stressed(P001, A)
    assert s.repairs == pytest.approx(25_000 * 1.20)
    assert s.arv == pytest.approx(254_000 * 0.95)
    assert s.monthly_rent == pytest.approx(2_660 * 0.95)
    assert s.list_price == P001.list_price
    assert flip_metrics(s, A).net_profit < flip_metrics(P001, A).net_profit


# --- assumptions validation ---

def test_assumptions_reject_out_of_range_values():
    with pytest.raises(ValidationError):
        Assumptions(vacancy_pct=1.5)


def test_assumptions_reject_bad_state_codes():
    with pytest.raises(ValidationError):
        Assumptions(tax_by_state={"Texas": 0.02})
