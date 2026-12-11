from decimal import Decimal, InvalidOperation


def number(text):
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    if value.is_zero():
        return Decimal(0)
    if value.adjusted() >= 80 or value.as_tuple().exponent < -80:
        raise ValueError("Numeric input exceeds 80 integer or fractional places")
    return value
