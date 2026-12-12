"""GST arithmetic for GST-inclusive prices, in integer paise (ADR 0014).

Catalogue prices include GST. For each taxable amount the GST it contains is
`gross × rate / (100% + rate)`, rounded half up to the paisa. A supply within the store's own
state is split equally into CGST and SGST (the odd paisa goes to SGST); a supply to another
state is IGST. The place of supply for goods delivered to a customer is the delivery state.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

# GST state codes (first two digits of a GSTIN), as used for the place of supply.
STATES: Final[dict[str, str]] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}

_FULL: Final = 10_000  # 100% in basis points


def included_tax(gross_minor: int, rate_bps: int) -> int:
    """The GST contained in a GST-inclusive amount, rounded half up."""
    if gross_minor < 0 or not 0 <= rate_bps <= _FULL:
        msg = "amount must be non-negative and the rate within 0-100%"
        raise ValueError(msg)
    denominator = _FULL + rate_bps
    return (2 * gross_minor * rate_bps + denominator) // (2 * denominator)


@dataclass(frozen=True, slots=True)
class TaxSplit:
    cgst_minor: int
    sgst_minor: int
    igst_minor: int

    @property
    def total_minor(self) -> int:
        return self.cgst_minor + self.sgst_minor + self.igst_minor


def split(tax_minor: int, *, store_state: str, place_of_supply: str) -> TaxSplit:
    """CGST + SGST within the store's state, IGST across states."""
    if place_of_supply == store_state:
        cgst = tax_minor // 2
        return TaxSplit(cgst_minor=cgst, sgst_minor=tax_minor - cgst, igst_minor=0)
    return TaxSplit(cgst_minor=0, sgst_minor=0, igst_minor=tax_minor)


def allocate(total_minor: int, weights: Sequence[int]) -> list[int]:
    """Shares `total_minor` across `weights` in proportion, exactly (largest remainder).

    Used to spread an order discount over its lines, so each line's taxable value is reduced
    by its fair share and the shares add up to the discount to the paisa.
    """
    if total_minor < 0 or any(weight < 0 for weight in weights):
        msg = "amounts must be non-negative"
        raise ValueError(msg)
    whole = sum(weights)
    if whole == 0:
        if total_minor:
            msg = "cannot allocate an amount over nothing"
            raise ValueError(msg)
        return [0 for _ in weights]
    shares = [total_minor * weight // whole for weight in weights]
    remainders = sorted(
        range(len(weights)),
        key=lambda index: (-(total_minor * weights[index] % whole), index),
    )
    for index in remainders[: total_minor - sum(shares)]:
        shares[index] += 1
    return shares
