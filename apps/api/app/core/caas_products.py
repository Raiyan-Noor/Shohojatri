"""What a parent can pay for by mobile balance (COMPANION_SPEC §18).

**Empty on purpose.** The charging rails are built so the AppLink app can be provisioned and
approved; which services are sold, and at what price, is a product decision not yet taken
(OPEN_QUESTIONS #30). Until a product is added here, every charge request answers
`caas_product_unknown`.

Prices are fixed in code, not taken from the request: the parent is shown this amount and must
send it back, so what they agreed to and what we charge cannot drift apart. AppLink's published
one-off range is ৳2-৳10 (OPEN_QUESTIONS #30); a product outside it will be refused there.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Product:
    key: str
    name_bn: str
    name_en: str
    amount: Decimal  # BDT, two decimal places

    @property
    def amount_text(self) -> str:
        """The amount as AppLink takes it and as the parent confirms it: "5.00"."""
        return f"{self.amount:.2f}"


PRODUCTS: dict[str, Product] = {}
