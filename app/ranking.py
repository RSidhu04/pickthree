"""Ranking that explains itself.

No hidden weighted score. A deal is ranked by:
  1. how many of the strategy's checks it passes (each check is a plain rule
     with a threshold Maya can change), then
  2. the strategy's main return measure as a tie-breaker:
     return on cash for a flip, cash-on-cash return for a rental.

Every listing gets a one-line "why" built from the same numbers, so the
ranking can be read and argued with.
"""
from dataclasses import dataclass

from . import finance
from .assumptions import Assumptions
from .quality import FLIP, RENTAL, Issue, blocking, check_listing, city_arv_per_sqft


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    passed: bool
    detail: str

    def as_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "passed": self.passed, "detail": self.detail}


def _money(x: float) -> str:
    return f"−${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def flip_checks(d: finance.DealInputs, f: finance.FlipResult, a: Assumptions) -> list[Check]:
    return [
        Check("profit", f"Profit at least {_money(a.min_flip_profit)}", f.net_profit >= a.min_flip_profit,
              f"Projected profit {_money(f.net_profit)}"),
        Check("roi", f"Return on cash at least {a.min_flip_roi:.0%}", f.roi >= a.min_flip_roi,
              f"Return on cash {_pct(f.roi)}"),
        Check("seventy", f"Price within the {a.seventy_rule_pct:.0%} rule", f.meets_70_rule,
              f"Max offer {_money(f.max_offer_70)} vs asking {_money(d.list_price)}"),
    ]


def rental_checks(d: finance.DealInputs, r: finance.RentalResult, a: Assumptions) -> list[Check]:
    return [
        Check("coc", f"Cash-on-cash at least {a.min_cash_on_cash:.0%}", r.cash_on_cash >= a.min_cash_on_cash,
              f"Cash-on-cash {_pct(r.cash_on_cash)}"),
        Check("cap", f"Cap rate at least {a.min_cap_rate:.0%}", r.cap_rate >= a.min_cap_rate,
              f"Cap rate {_pct(r.cap_rate)}"),
        Check("cashflow", "Positive monthly cash flow", r.monthly_cash_flow > 0,
              f"Cash flow {_money(r.monthly_cash_flow)}/mo"),
        Check("one_percent", f"Rent at least {a.one_percent_rule:.0%} of all-in cost", r.rent_to_cost >= a.one_percent_rule,
              f"Rent is {_pct(r.rent_to_cost)} of all-in cost"),
    ]


def inputs_from(item: dict) -> finance.DealInputs:
    return finance.DealInputs(
        list_price=float(item.get("list_price") or 0),
        arv=float(item.get("arv_estimate") or 0),
        repairs=float(item.get("repair_estimate") or 0),
        monthly_rent=float(item.get("rent_estimate_monthly") or 0),
        state=item.get("state"),
    )


def _evaluate_strategy(d: finance.DealInputs, a: Assumptions, strategy: str, stress: bool = False) -> dict:
    if strategy == FLIP:
        result = finance.flip_metrics(d, a)
        checks = flip_checks(d, result, a)
        return {"metrics": result.as_dict(), "checks": [c.as_dict() for c in checks],
                "passed": sum(c.passed for c in checks), "total": len(checks),
                "primary": result.roi, "worksheet": finance.flip_worksheet(d, a, result, stress)}
    result = finance.rental_metrics(d, a)
    checks = rental_checks(d, result, a)
    return {"metrics": result.as_dict(), "checks": [c.as_dict() for c in checks],
            "passed": sum(c.passed for c in checks), "total": len(checks),
            "primary": result.cash_on_cash, "worksheet": finance.rental_worksheet(d, a, result, stress)}


def _why(evaluation: dict, strategy: str, issues: list[Issue]) -> str:
    m = evaluation["metrics"]
    passed, total = evaluation["passed"], evaluation["total"]
    if strategy == FLIP:
        core = f"Passes {passed} of {total} flip checks. Projected profit {_money(m['net_profit'])}, {_pct(m['roi'])} return on cash."
    else:
        core = (f"Passes {passed} of {total} rental checks. Cash flow {_money(m['monthly_cash_flow'])}/mo, "
                f"{_pct(m['cash_on_cash'])} cash-on-cash.")
    warnings = [i for i in issues if i.severity == "warning"]
    if warnings:
        core += f" {len(warnings)} data warning{'s' if len(warnings) > 1 else ''} to check first."
    return core


def evaluate(listings: list[dict], a: Assumptions, strategy: str, stress: bool = False,
             include_pending: bool = False) -> list[dict]:
    """Evaluate and rank listings for one strategy. Returns new dicts, best first."""
    if strategy not in (FLIP, RENTAL):
        raise ValueError(f"Unknown strategy {strategy!r}")

    medians = city_arv_per_sqft(listings)
    rows = []
    for item in listings:
        if not include_pending and (item.get("status") or "").strip().lower() == "pending":
            continue
        issues = check_listing(item, medians)
        base = inputs_from(item)
        stressed_inputs = finance.stressed(base, a)
        used = stressed_inputs if stress else base

        row = dict(item)
        row["issues"] = [i.as_dict() for i in issues]
        row["evaluations"] = {}
        for s in (FLIP, RENTAL):
            if blocking(issues, s):
                row["evaluations"][s] = None
                continue
            ev = _evaluate_strategy(used, a, s, stress=stress)
            # Always report how the deal holds up under stress, whichever view is on.
            st = _evaluate_strategy(stressed_inputs, a, s)
            ev["stress"] = {"primary": st["primary"], "passed": st["passed"], "total": st["total"],
                            "metrics": st["metrics"]}
            row["evaluations"][s] = ev

        current = row["evaluations"][strategy]
        row["rankable"] = current is not None
        if current is None:
            reasons = "; ".join(i.message for i in blocking(issues, strategy))
            row["why"] = f"Not ranked: {reasons}"
        else:
            row["why"] = _why(current, strategy, issues)
        rows.append(row)

    ranked = [r for r in rows if r["rankable"]]
    unranked = [r for r in rows if not r["rankable"]]
    ranked.sort(key=lambda r: (r["evaluations"][strategy]["passed"], r["evaluations"][strategy]["primary"]),
                reverse=True)
    for i, r in enumerate(ranked, start=1):
        r["rank"] = i
    for r in unranked:
        r["rank"] = None
    return ranked + unranked
