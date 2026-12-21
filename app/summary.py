"""Optional AI deal summaries that are checked before Maya sees them.

The model gets the computed numbers and writes three plain sentences. Then
verify_numbers() pulls every dollar amount and percentage out of the text and
checks each one against the numbers the product actually computed. Any number
that does not match is flagged in the UI, so a confident-sounding but wrong
summary cannot slip through.

Turned off unless ANTHROPIC_API_KEY is set.
"""
import json
import os
import re

import httpx

MONEY_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kKmM])?(?![a-zA-Z])")
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s?%")

MONEY_ABS_TOLERANCE = 500      # "$40k" for $40,400 is fine
MONEY_REL_TOLERANCE = 0.01
PCT_TOLERANCE_POINTS = 0.5     # "21%" for 20.8% is fine

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-5-5"


def extract_numbers(text: str) -> tuple[list[float], list[float]]:
    money = []
    for m in MONEY_RE.finditer(text):
        value = float(m.group(1).replace(",", ""))
        suffix = (m.group(2) or "").lower()
        if suffix == "k":
            value *= 1_000
        elif suffix == "m":
            value *= 1_000_000
        money.append(value)
    percents = [float(m.group(1)) for m in PCT_RE.finditer(text)]
    return money, percents


def allowed_values(listing: dict, evaluation: dict, assumptions: dict) -> tuple[list[float], list[float]]:
    """Every dollar amount and percentage the summary is allowed to mention."""
    money: list[float] = []
    percents: list[float] = []
    for key in ("list_price", "arv_estimate", "repair_estimate", "rent_estimate_monthly"):
        if listing.get(key) is not None:
            money.append(abs(float(listing[key])))
    for key, value in evaluation["metrics"].items():
        if isinstance(value, bool) or value is None:
            continue
        if key in {"roi", "cap_rate", "gross_yield", "cash_on_cash", "rent_to_cost"}:
            percents.append(value * 100)
        elif key == "dscr":
            continue
        else:
            money.append(abs(value))
    for value in assumptions.values():
        if isinstance(value, float) and value < 1:
            percents.append(value * 100)
    return money, percents


def verify_numbers(text: str, allowed_money: list[float], allowed_pct: list[float]) -> list[str]:
    """Return the numbers in `text` that match nothing the product computed."""
    found_money, found_pct = extract_numbers(text)
    problems = []
    for value in found_money:
        ok = any(abs(value - a) <= max(MONEY_ABS_TOLERANCE, MONEY_REL_TOLERANCE * a) for a in allowed_money)
        if not ok:
            problems.append(f"${value:,.0f}")
    for value in found_pct:
        if not any(abs(value - a) <= PCT_TOLERANCE_POINTS for a in allowed_pct):
            problems.append(f"{value:g}%")
    return problems


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def build_prompt(listing: dict, strategy: str, evaluation: dict) -> str:
    facts = {
        "address": f"{listing.get('address')}, {listing.get('city')}, {listing.get('state')}",
        "strategy": "renovate and resell" if strategy == "flip" else "buy and rent",
        "asking_price": listing.get("list_price"),
        "repair_estimate": listing.get("repair_estimate"),
        "arv_estimate": listing.get("arv_estimate"),
        "monthly_rent_estimate": listing.get("rent_estimate_monthly"),
        "computed": evaluation["metrics"],
        "checks": evaluation["checks"],
        "data_warnings": [i["message"] for i in listing.get("issues", []) if i["severity"] != "info"],
    }
    return (
        "You are helping a real estate investor decide in under a minute whether a listing deserves "
        "a closer look. Write exactly three short sentences in plain English: the verdict, the main "
        "reason, and the biggest risk. Use only numbers that appear in the JSON below, rounded the "
        "way a person would say them. Ratios in the JSON are fractions (0.21 means 21%). Do not "
        "invent comparisons, market facts or numbers. If there are data warnings, the risk sentence "
        "must mention one.\n\n" + json.dumps(facts, default=str)
    )


def generate(listing: dict, strategy: str, evaluation: dict, timeout: float = 20.0) -> str:
    response = httpx.post(
        API_URL,
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL),
            "max_tokens": 300,
            "messages": [{"role": "user", "content": build_prompt(listing, strategy, evaluation)}],
        },
        timeout=timeout,
    )
    response.raise_for_status()
    blocks = response.json().get("content", [])
    return " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
