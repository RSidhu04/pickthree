"""Deal math. Pure functions, no database, no web framework.

Two strategies, because a good flip and a good rental are different deals:

- Flip (renovate and resell) cares about the gap between what you put in and
  what the house sells for after repairs (ARV), net of the costs of buying,
  holding and selling.
- Rental (buy and hold) cares about the income the house produces every year
  relative to the price, and, with a mortgage, the cash left over relative to
  the cash you put in.

Every intermediate number is returned so the product can show the full
worksheet. Nothing here rounds; rounding is a display concern.
"""
from dataclasses import asdict, dataclass

from .assumptions import Assumptions


@dataclass(frozen=True)
class DealInputs:
    list_price: float
    arv: float
    repairs: float
    monthly_rent: float
    state: str | None = None


@dataclass(frozen=True)
class FlipResult:
    purchase_closing: float
    holding_costs: float
    selling_costs: float
    total_cash_in: float      # price + repairs + buying + holding
    net_profit: float         # ARV - selling costs - total cash in
    roi: float                # net profit / total cash in
    gross_spread: float       # ARV - (price + repairs), before any costs
    max_offer_70: float       # 70% rule: ARV * 0.70 - repairs
    meets_70_rule: bool

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RentalResult:
    all_in_cost: float        # price + repairs
    gross_rent_annual: float
    vacancy_loss: float
    effective_income: float   # gross rent - vacancy
    management: float
    maintenance_capex: float
    property_tax: float
    insurance: float
    operating_expenses: float
    noi: float                # effective income - operating expenses (before mortgage)
    cap_rate: float           # NOI / all-in cost
    gross_yield: float        # gross rent / all-in cost
    loan_amount: float
    monthly_mortgage: float
    annual_debt_service: float
    annual_cash_flow: float   # NOI - debt service
    monthly_cash_flow: float
    cash_invested: float      # down payment + repairs + closing
    cash_on_cash: float       # annual cash flow / cash invested
    rent_to_cost: float       # monthly rent / all-in cost (the "1% rule")
    dscr: float | None        # NOI / debt service; None when there is no loan

    def as_dict(self) -> dict:
        return asdict(self)


def monthly_payment(principal: float, annual_rate: float, years: int) -> float:
    """Standard fixed-rate amortizing payment."""
    if principal <= 0:
        return 0.0
    n = years * 12
    if annual_rate == 0:
        return principal / n
    r = annual_rate / 12
    return principal * r / (1 - (1 + r) ** -n)


def _safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def flip_metrics(d: DealInputs, a: Assumptions) -> FlipResult:
    purchase_closing = d.list_price * a.purchase_closing_pct
    holding_costs = d.list_price * a.holding_cost_monthly_pct * a.holding_months
    selling_costs = d.arv * a.selling_cost_pct
    total_cash_in = d.list_price + d.repairs + purchase_closing + holding_costs
    net_profit = d.arv - selling_costs - total_cash_in
    max_offer = d.arv * a.seventy_rule_pct - d.repairs
    return FlipResult(
        purchase_closing=purchase_closing,
        holding_costs=holding_costs,
        selling_costs=selling_costs,
        total_cash_in=total_cash_in,
        net_profit=net_profit,
        roi=_safe_div(net_profit, total_cash_in),
        gross_spread=d.arv - d.list_price - d.repairs,
        max_offer_70=max_offer,
        # Compare in cents so float noise (0.7 × ARV) cannot flip a boundary case.
        meets_70_rule=round(d.list_price, 2) <= round(max_offer, 2),
    )


def rental_metrics(d: DealInputs, a: Assumptions) -> RentalResult:
    all_in = d.list_price + d.repairs
    gross = d.monthly_rent * 12
    vacancy = gross * a.vacancy_pct
    effective = gross - vacancy
    management = effective * a.management_pct
    maintenance = gross * a.maintenance_capex_pct
    # Tax and insurance are charged on the all-in cost, not the asking price:
    # after renovation the house is worth more and will be assessed higher.
    tax = all_in * a.tax_rate_for(d.state)
    insurance = all_in * a.insurance_pct
    opex = management + maintenance + tax + insurance
    noi = effective - opex

    # Financing: the loan covers the purchase only. Repairs are paid in cash,
    # which is how most lenders treat a fixer.
    loan = d.list_price * (1 - a.down_payment_pct)
    payment = monthly_payment(loan, a.interest_rate, a.loan_term_years)
    debt_service = payment * 12
    cash_flow = noi - debt_service
    cash_invested = d.list_price * a.down_payment_pct + d.repairs + d.list_price * a.rental_closing_pct

    return RentalResult(
        all_in_cost=all_in,
        gross_rent_annual=gross,
        vacancy_loss=vacancy,
        effective_income=effective,
        management=management,
        maintenance_capex=maintenance,
        property_tax=tax,
        insurance=insurance,
        operating_expenses=opex,
        noi=noi,
        cap_rate=_safe_div(noi, all_in),
        gross_yield=_safe_div(gross, all_in),
        loan_amount=loan,
        monthly_mortgage=payment,
        annual_debt_service=debt_service,
        annual_cash_flow=cash_flow,
        monthly_cash_flow=cash_flow / 12,
        cash_invested=cash_invested,
        cash_on_cash=_safe_div(cash_flow, cash_invested),
        rent_to_cost=_safe_div(d.monthly_rent, all_in),
        dscr=_safe_div(noi, debt_service) if debt_service else None,
    )


def stressed(d: DealInputs, a: Assumptions) -> DealInputs:
    """The same deal if repairs run over and the estimates come in low."""
    return DealInputs(
        list_price=d.list_price,
        arv=d.arv * (1 - a.stress_arv_pct),
        repairs=d.repairs * (1 + a.stress_repairs_pct),
        monthly_rent=d.monthly_rent * (1 - a.stress_rent_pct),
        state=d.state,
    )


# --- Worksheet: the math written out, line by line, for the detail view ---

def _money(x: float) -> str:
    sign = "−" if x < 0 else ""
    return f"{sign}${abs(x):,.0f}"


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def _stress_label(base: str, change: float, stress: bool) -> str:
    if not stress:
        return base
    sign = "+" if change > 0 else "−"
    return f"{base} {sign}{abs(change) * 100:.0f}% (stress test)"


def flip_worksheet(d: DealInputs, a: Assumptions, f: FlipResult, stress: bool = False) -> list[dict]:
    """`d` must be the inputs the result was computed from; with stress=True they are the stressed inputs."""
    return [
        {"label": "Asking price", "formula": "From the listing", "value": _money(d.list_price)},
        {"label": "Repairs", "formula": _stress_label("Listing estimate", a.stress_repairs_pct, stress), "value": _money(d.repairs)},
        {"label": "Buying costs", "formula": f"{_pct(a.purchase_closing_pct)} of price", "value": _money(f.purchase_closing)},
        {"label": "Holding costs", "formula": f"{_pct(a.holding_cost_monthly_pct)} of price × {a.holding_months} months", "value": _money(f.holding_costs)},
        {"label": "Total cash in", "formula": "Price + repairs + buying + holding", "value": _money(f.total_cash_in), "total": True},
        {"label": "Sale price (ARV)", "formula": _stress_label("Listing estimate", -a.stress_arv_pct, stress), "value": _money(d.arv)},
        {"label": "Selling costs", "formula": f"{_pct(a.selling_cost_pct)} of ARV", "value": _money(f.selling_costs)},
        {"label": "Projected profit", "formula": "ARV − selling costs − total cash in", "value": _money(f.net_profit), "total": True},
        {"label": "Return on cash", "formula": "Profit ÷ total cash in", "value": _pct(f.roi)},
        {"label": "Max offer (70% rule)", "formula": f"{_pct(a.seventy_rule_pct, 0)} of ARV − repairs", "value": _money(f.max_offer_70)},
    ]


def rental_worksheet(d: DealInputs, a: Assumptions, r: RentalResult, stress: bool = False) -> list[dict]:
    tax_rate = a.tax_rate_for(d.state)
    rent_note = _stress_label("estimate", -a.stress_rent_pct, stress)
    repairs_note = " (repairs +{:.0f}%, stress test)".format(a.stress_repairs_pct * 100) if stress else ""
    return [
        {"label": "All-in cost", "formula": f"Price + repairs{repairs_note}", "value": _money(r.all_in_cost)},
        {"label": "Gross rent", "formula": f"{_money(d.monthly_rent)}/mo × 12, {rent_note}", "value": _money(r.gross_rent_annual)},
        {"label": "Vacancy", "formula": f"{_pct(a.vacancy_pct)} of gross rent", "value": _money(-r.vacancy_loss)},
        {"label": "Management", "formula": f"{_pct(a.management_pct)} of collected rent", "value": _money(-r.management)},
        {"label": "Maintenance and reserves", "formula": f"{_pct(a.maintenance_capex_pct)} of gross rent", "value": _money(-r.maintenance_capex)},
        {"label": "Property tax", "formula": f"{_pct(tax_rate, 2)} of all-in cost ({(d.state or 'default').upper()})", "value": _money(-r.property_tax)},
        {"label": "Insurance", "formula": f"{_pct(a.insurance_pct, 2)} of all-in cost", "value": _money(-r.insurance)},
        {"label": "Net operating income", "formula": "Collected rent − operating costs", "value": _money(r.noi), "total": True},
        {"label": "Cap rate", "formula": "NOI ÷ all-in cost", "value": _pct(r.cap_rate)},
        {"label": "Mortgage", "formula": f"{_pct(1 - a.down_payment_pct, 0)} loan at {_pct(a.interest_rate, 2)}, {a.loan_term_years} yrs", "value": f"{_money(r.monthly_mortgage)}/mo"},
        {"label": "Cash flow", "formula": "NOI − mortgage payments", "value": f"{_money(r.monthly_cash_flow)}/mo", "total": True},
        {"label": "Cash invested", "formula": f"{_pct(a.down_payment_pct, 0)} down + repairs + {_pct(a.rental_closing_pct, 0)} closing", "value": _money(r.cash_invested)},
        {"label": "Cash-on-cash return", "formula": "Annual cash flow ÷ cash invested", "value": _pct(r.cash_on_cash)},
    ]
