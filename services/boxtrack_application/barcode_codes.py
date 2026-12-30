"""Forms of a product barcode (#237). Digits only, never trimmed or corrected.

A 12-digit UPC-A and the same digits with a leading 0, a 13-digit EAN, are one
product. This is the only equivalence: UPC-E is not expanded, and other leading
zeros are part of the code.
"""


def normalized_code(code: str) -> str:
    """The one form that the lookup cache is keyed by: a UPC-A becomes its EAN-13."""
    return "0" + code if len(code) == 12 else code


def equivalent_codes(code: str) -> tuple[str, ...]:
    """The scanned code first, then the other way to write it, if it has one."""
    if len(code) == 12:
        return code, "0" + code
    if len(code) == 13 and code[0] == "0":
        return code, code[1:]
    return (code,)


def is_product_code(code: str) -> bool:
    """A GTIN-8, -12, -13 or -14 with a correct check digit.

    Only these are sent to an online provider. The scanner also reads numeric
    Code 128, which can be a parcel, a serial or a membership number.
    """
    if len(code) not in (8, 12, 13, 14):
        return False
    *digits, check = (int(digit) for digit in code)
    total = sum(digit * (3 if place % 2 == 0 else 1) for place, digit in enumerate(reversed(digits)))
    return (total + check) % 10 == 0
