# Payroll/templatetags/payroll_extras.py

from django import template
from decimal import Decimal

register = template.Library()


@register.filter
def multiply(value, arg):
    """Multiply the value by the arg"""
    try:
        # Use Decimal for financial calculations to avoid floating point errors
        return Decimal(str(value)) * Decimal(str(arg))
    except (ValueError, TypeError):
        return 0


@register.filter
def to_words(value):
    """Convert number to words, separating into Ghana Cedis and Pesewas."""
    try:
        # Use Decimal for accuracy
        amount = Decimal(str(value))
        if amount == 0:
            return "Zero Ghana Cedis"

        ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
        teens = ["Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
                 "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
        tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

        def convert_group(n):
            """Converts a three-digit group to words."""
            if n == 0:
                return ""

            words = ""
            if n >= 100:
                words += ones[n // 100] + " Hundred"
                n %= 100
                if n > 0:
                    words += " and "

            if n >= 20:
                words += tens[n // 10]
                n %= 10
                if n > 0:
                    words += " "

            if 10 <= n < 20:
                words += teens[n - 10]
            elif 0 < n < 10:
                words += ones[n]

            return words

        def number_to_words(n):
            """Converts a large integer to words."""
            if n == 0:
                return "Zero"

            parts = []
            if n >= 1_000_000_000:
                billions = n // 1_000_000_000
                parts.append(convert_group(billions) + " Billion")
                n %= 1_000_000_000

            if n >= 1_000_000:
                millions = n // 1_000_000
                parts.append(convert_group(millions) + " Million")
                n %= 1_000_000

            if n >= 1_000:
                thousands = n // 1_000
                parts.append(convert_group(thousands) + " Thousand")
                n %= 1_000

            if n > 0:
                parts.append(convert_group(n))

            return ", ".join(parts)

        integer_part = int(amount)
        decimal_part = int(round((amount - integer_part) * 100))

        # Build the final string
        cedi_words = number_to_words(integer_part)
        cedi_unit = "Cedi" if integer_part == 1 else "Cedis"

        result = f"{cedi_words} {cedi_unit}"

        if decimal_part > 0:
            pesewa_words = number_to_words(decimal_part)
            pesewa_unit = "Pesewa" if decimal_part == 1 else "Pesewas"
            result += f" and {pesewa_words} {pesewa_unit}"

        return result.strip()

    except Exception:
        # Return a safe default in case of any error
        return "Not available"