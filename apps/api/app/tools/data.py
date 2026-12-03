"""Seeded, fictional customer data for the fictional company 'Halo Storage'."""
CUSTOMERS: dict[str, dict[str, object]] = {
    "C-1001": {"name": "Ava Reyes", "email": "ava@example.com", "pin": "4321",
               "tier": "pro", "contract": "active", "last_charge_usd": 49.0},
    "C-1002": {"name": "Ben Ortiz", "email": "ben@example.com", "pin": "1111",
               "tier": "basic", "contract": "active", "last_charge_usd": 9.0},
    "C-1003": {"name": "Cara Lin", "email": "cara@example.com", "pin": "2468",
               "tier": "enterprise", "contract": "past_due", "last_charge_usd": 499.0},
}

# Max self-serve refund per tier (USD). Mirrors data/policies/refunds.md.
REFUND_LIMITS = {"basic": 10.0, "pro": 50.0, "enterprise": 500.0}
