"""What the AI use costs. Prices are dollars per million tokens (in, out), checked in December 2026."""
PRICES = {  # the longest matching name wins
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-4-helium": (1.50, 7.50),
    "gemini-4-neon": (3.00, 15.00),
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
