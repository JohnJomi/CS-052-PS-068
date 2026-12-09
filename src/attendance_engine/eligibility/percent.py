"""BR-07: exact percentage arithmetic (D-03)."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from config import rules

_QUANT = Decimal(1).scaleb(-rules.PCT_DECIMALS)


def pct(attended: int, conducted: int) -> Optional[Decimal]:
    """attended*100/conducted rounded HALF_UP to PCT_DECIMALS. None when nothing conducted."""
    if conducted <= 0:
        return None
    return (Decimal(attended) * 100 / Decimal(conducted)).quantize(_QUANT, rounding=ROUND_HALF_UP)
