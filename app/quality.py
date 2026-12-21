"""Data quality checks.

The listings are estimates from several sources, so the product has to say
when a number looks wrong instead of ranking it silently. Three severities:

- error:   a required number is missing or impossible. The listing cannot be
           ranked for the strategy that needs it.
- warning: the number exists but looks implausible next to similar listings.
           The listing is still ranked, with the warning shown beside it,
           because hiding a deal on a heuristic would be worse than flagging it.
- info:    context that matters to a decision but is not a data problem.
"""
from dataclasses import asdict, dataclass, field
from statistics import median

FLIP = "flip"
RENTAL = "rental"

MIN_SQFT_PER_BED = 250        # below this, the bed count or the sqft is probably wrong
ARV_PER_SQFT_TOLERANCE = 0.5  # flag ARV/sqft more than 50% away from the city median
MIN_CITY_SAMPLE = 3           # need at least this many listings to trust a city median
STALE_DAYS = 60


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str             # "error" | "warning" | "info"
    message: str
    blocks: tuple[str, ...] = field(default_factory=tuple)  # strategies this issue blocks

    def as_dict(self) -> dict:
        d = asdict(self)
        d["blocks"] = list(self.blocks)
        return d


def _num(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def city_arv_per_sqft(listings: list[dict]) -> dict[str, float]:
    """Median ARV per square foot by city, from listings with usable numbers."""
    by_city: dict[str, list[float]] = {}
    for item in listings:
        arv, sqft = _num(item.get("arv_estimate")), _num(item.get("sqft"))
        city = (item.get("city") or "").strip().lower()
        if city and arv and sqft and arv > 0 and sqft > 0:
            by_city.setdefault(city, []).append(arv / sqft)
    return {city: median(vals) for city, vals in by_city.items() if len(vals) >= MIN_CITY_SAMPLE}


def check_listing(item: dict, city_medians: dict[str, float]) -> list[Issue]:
    issues: list[Issue] = []
    price = _num(item.get("list_price"))
    arv = _num(item.get("arv_estimate"))
    repairs = _num(item.get("repair_estimate"))
    rent = _num(item.get("rent_estimate_monthly"))
    sqft = _num(item.get("sqft"))
    beds = _num(item.get("beds"))

    if price is None or price <= 0:
        issues.append(Issue("missing_price", "error", "No usable asking price.", (FLIP, RENTAL)))
    if repairs is None or repairs < 0:
        issues.append(Issue("missing_repairs", "error", "No usable repair estimate.", (FLIP, RENTAL)))
    if arv is None or arv <= 0:
        issues.append(Issue("missing_arv", "error", "No usable after-repair value, so flip math is impossible.", (FLIP,)))
    if rent is None or rent <= 0:
        issues.append(Issue("missing_rent", "error", "No usable rent estimate, so rental math is impossible.", (RENTAL,)))

    if sqft and beds and beds > 0 and sqft / beds < MIN_SQFT_PER_BED:
        issues.append(Issue(
            "tight_bedrooms", "warning",
            f"{beds:.0f} beds in {sqft:,.0f} sq ft is under {MIN_SQFT_PER_BED} sq ft per bedroom. "
            "Check the bed count or square footage.",
        ))

    city = (item.get("city") or "").strip().lower()
    if arv and sqft and arv > 0 and sqft > 0 and city in city_medians:
        ratio = (arv / sqft) / city_medians[city]
        if abs(ratio - 1) > ARV_PER_SQFT_TOLERANCE:
            direction = "above" if ratio > 1 else "below"
            issues.append(Issue(
                "arv_outlier", "warning",
                f"ARV works out to ${arv / sqft:,.0f}/sq ft, {abs(ratio - 1):.0%} {direction} the "
                f"{item.get('city')} median of ${city_medians[city]:,.0f}/sq ft. "
                "Verify the ARV before trusting the flip numbers.",
            ))

    if (item.get("status") or "").strip().lower() == "pending":
        issues.append(Issue("pending", "warning", "Status is Pending. It may already be under contract."))

    days = _num(item.get("days_listed"))
    if days is not None and days >= STALE_DAYS:
        issues.append(Issue("long_on_market", "info", f"Listed {days:.0f} days. The seller may take a lower offer."))

    return issues


def blocking(issues: list[Issue], strategy: str) -> list[Issue]:
    return [i for i in issues if i.severity == "error" and strategy in i.blocks]
