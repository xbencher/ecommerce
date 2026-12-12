"""Formatting integer paise for people: Indian digit grouping (12,34,567.89)."""

from typing import Final

_PAIR: Final = 2


def grouped(minor: int) -> str:
    """12,34,567.89 for 123456789 paise: the last three digits, then pairs."""
    rupees, paise = divmod(abs(minor), 100)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > _PAIR:
        groups.insert(0, head[-_PAIR:])
        head = head[:-_PAIR]
    if head:
        groups.insert(0, head)
    body = ",".join([*groups, tail])
    return f"{'-' if minor < 0 else ''}{body}.{paise:02d}"


def with_symbol(minor: int, currency: str = "INR") -> str:
    """₹12,34,567.89; other currencies by code."""
    sign = "-" if minor < 0 else ""
    symbol = "₹" if currency == "INR" else f"{currency} "
    return f"{sign}{symbol}{grouped(abs(minor))}"
