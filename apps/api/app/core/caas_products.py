"""What a parent can pay for by mobile balance (COMPANION_SPEC §18).

One product so far: the ৳10 counselling scheduling charge (COUNSELLING_SPEC §4), which is
started by booking a session, never on its own. Anything else a parent might buy is a product
decision not yet taken (OPEN_QUESTIONS #30); an unknown key answers `caas_product_unknown`.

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
    # False for a charge that only makes sense as part of something else (a booking): it is
    # not listed by GET /payments/products and POST /payments/mobile refuses it.
    sold_alone: bool = True

    @property
    def amount_text(self) -> str:
        """The amount as AppLink takes it and as the parent confirms it: "5.00"."""
        return f"{self.amount:.2f}"


COUNSELLING_BOOKING = Product(
    key="counselling_booking",
    name_bn="কাউন্সেলিং সেশনের বুকিং চার্জ",
    name_en="Counselling session booking charge",
    amount=Decimal("10.00"),
    sold_alone=False,
)

PRODUCTS: dict[str, Product] = {COUNSELLING_BOOKING.key: COUNSELLING_BOOKING}
