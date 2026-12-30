"""What the AI use costs. Prices are dollars per million tokens (in, out), checked in December 2026."""
PRICES = {  # the longest matching name wins
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-4-helium": (1.50, 7.50),
    "gemini-4-neon": (3.00, 15.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5": (1.25, 10.00),
    "claude-haiku-4": (0.80, 4.00),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-opus-4": (15.00, 75.00),
}


def price(model: str, tokens: tuple[int, int]) -> float | None:
    """None when the price is not known, so the app can say so instead of showing a wrong number."""
    if model.endswith(":free"):
        return 0.0
    match = max((name for name in PRICES if name in model), key=len, default=None)
    if not match:
        return None
    into, out = PRICES[match]
    return (tokens[0] * into + tokens[1] * out) / 1_000_000
