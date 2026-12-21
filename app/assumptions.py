"""Every assumption the deal math depends on, in one place.

Each value is editable in the product (Assumptions panel) and persisted in the
database, so Maya can change them and the ranking updates. Percentages are
stored as fractions (0.08 means 8%).
"""
from pydantic import BaseModel, Field, field_validator


# Approximate effective property-tax rates (annual, as a fraction of value).
# These are rough statewide averages and vary a lot by county. They are
# editable because a single national rate would mislead: Texas listings carry
# roughly twice the tax drag of Tennessee listings.
DEFAULT_TAX_BY_STATE = {
    "TX": 0.016,
    "GA": 0.009,
    "TN": 0.006,
    "IN": 0.008,
    "MO": 0.010,
}


class Assumptions(BaseModel):
    # --- Renovate and resell (flip) ---
    purchase_closing_pct: float = Field(0.02, ge=0, le=0.1, description="Buyer closing costs, share of purchase price")
    holding_months: int = Field(6, ge=1, le=36, description="Months from purchase to sale")
    holding_cost_monthly_pct: float = Field(0.01, ge=0, le=0.05, description="Monthly holding cost (loan interest, taxes, insurance, utilities), share of purchase price")
    selling_cost_pct: float = Field(0.08, ge=0, le=0.15, description="Agent commissions and seller closing costs, share of ARV")
    seventy_rule_pct: float = Field(0.70, ge=0.5, le=0.9, description="Max offer = this share of ARV minus repairs")
    min_flip_profit: float = Field(25_000, ge=0, description="Smallest projected profit worth the risk, in dollars")
    min_flip_roi: float = Field(0.15, ge=0, le=2, description="Smallest projected return on cash invested")

    # --- Buy and rent (hold) ---
    down_payment_pct: float = Field(0.25, ge=0.03, le=1, description="Down payment, share of purchase price")
    interest_rate: float = Field(0.07, ge=0, le=0.2, description="Annual mortgage rate")
    loan_term_years: int = Field(30, ge=5, le=40)
    rental_closing_pct: float = Field(0.03, ge=0, le=0.1, description="Closing costs on a financed purchase, share of price")
    vacancy_pct: float = Field(0.08, ge=0, le=0.5, description="Share of gross rent lost to empty months")
    management_pct: float = Field(0.08, ge=0, le=0.2, description="Property manager fee, share of collected rent")
    maintenance_capex_pct: float = Field(0.10, ge=0, le=0.3, description="Repairs and replacement reserve, share of gross rent")
    insurance_pct: float = Field(0.006, ge=0, le=0.03, description="Annual insurance, share of all-in cost")
    default_tax_rate: float = Field(0.012, ge=0, le=0.05, description="Annual property tax for states not listed below")
    tax_by_state: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_TAX_BY_STATE))
    min_cash_on_cash: float = Field(0.08, ge=-1, le=1)
    min_cap_rate: float = Field(0.06, ge=0, le=1)
    one_percent_rule: float = Field(0.01, ge=0, le=0.05, description="Monthly rent as a share of all-in cost")

    # --- Stress test ---
    stress_repairs_pct: float = Field(0.20, ge=0, le=1, description="Repairs overrun in the stress test")
    stress_arv_pct: float = Field(0.05, ge=0, le=0.5, description="ARV shortfall in the stress test")
    stress_rent_pct: float = Field(0.05, ge=0, le=0.5, description="Rent shortfall in the stress test")

    @field_validator("tax_by_state")
    @classmethod
    def _check_tax_rates(cls, rates: dict[str, float]) -> dict[str, float]:
        cleaned = {}
        for state, rate in rates.items():
            code = state.strip().upper()
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"State must be a two-letter code, got {state!r}")
            if not 0 <= rate <= 0.05:
                raise ValueError(f"Tax rate for {code} must be between 0 and 0.05")
            cleaned[code] = rate
        return cleaned

    def tax_rate_for(self, state: str | None) -> float:
        if state and state.upper() in self.tax_by_state:
            return self.tax_by_state[state.upper()]
        return self.default_tax_rate
