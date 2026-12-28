from __future__ import annotations

from app.config import Settings

# Reference per-1M-token pricing (USD) for rough session cost display.
# Free tiers / mock / bridge default to 0.0.
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "muse-spark-1.1": (1.25, 4.25),
    "muse-ember-1.1": (0.20, 0.60),
}


def clamp_rounds(requested: int | None, settings: Settings) -> int:
    value = requested if requested is not None else settings.default_max_rounds
    return max(1, min(value, settings.hard_max_rounds))


def estimate_cost_usd(
    model_name: str, input_tokens: int, output_tokens: int
) -> float:
    lower = model_name.lower()
    if lower.startswith("mock-") or lower.startswith("bridge-") or ":free" in lower:
        return 0.0
    for prefix, (in_rate, out_rate) in _MODEL_PRICING_PER_1M.items():
        if prefix in lower:
            cost = (input_tokens / 1_000_000) * in_rate + (
                output_tokens / 1_000_000
            ) * out_rate
            return round(cost, 6)
    return 0.0


def is_budget_exceeded(used_tokens: int, token_budget: int) -> bool:
    return token_budget > 0 and used_tokens >= token_budget
