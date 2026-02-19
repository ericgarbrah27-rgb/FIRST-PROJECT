# Payroll/tax_calculator.py

from decimal import Decimal, ROUND_HALF_UP


def calculate_ssnit(basic_salary):
    """
    Calculate SSNIT employee contribution (5.5% of basic salary)
    Ghana SSNIT rate: Employee pays 5.5%, Employer pays 13%
    """
    rate = Decimal('0.055')  # 5.5%
    return (Decimal(basic_salary) * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def calculate_ghana_paye_with_breakdown(annual_income):
    """
    Calculate Ghana PAYE with detailed breakdown

    Returns:
        dict with 'total_tax' and 'brackets' containing bracket details
    """
    annual_income = Decimal(str(annual_income))
    tax = Decimal('0.00')
    annual_brackets = []
    monthly_brackets = []

    # Annual tax brackets (2024/2025) - Official GRA
    brackets = [
        ('First GH₵ 5,880', Decimal('5880'), Decimal('0.00')),
        ('Next GH₵ 1,320', Decimal('1320'), Decimal('0.05')),
        ('Next GH₵ 1,560', Decimal('1560'), Decimal('0.10')),
        ('Next GH₵ 38,000', Decimal('38000'), Decimal('0.175')),
        ('Next GH₵ 192,000', Decimal('192000'), Decimal('0.25')),
        ('Next GH₵ 366,240', Decimal('366240'), Decimal('0.30')),
        ('Exceeding GH₵ 605,000', Decimal('999999999'), Decimal('0.35')),
    ]

    # Monthly bracket ranges (cumulative)
    monthly_ranges = [
        (Decimal('0'), Decimal('490')),  # 0 - 490
        (Decimal('490'), Decimal('600')),  # 491 - 600
        (Decimal('600'), Decimal('730')),  # 601 - 730
        (Decimal('730'), Decimal('3896.67')),  # 731 - 3,896.67
        (Decimal('3896.67'), Decimal('19896.67')),  # 3,896.68 - 19,896.67
        (Decimal('19896.67'), Decimal('50416.67')),  # 19,896.68 - 50,416.67
        (Decimal('50416.67'), Decimal('999999999')),  # Above 50,416.67
    ]

    remaining = annual_income
    cumulative = Decimal('0')

    for idx, (range_desc, bracket_amount, rate) in enumerate(brackets):
        if remaining <= 0:
            break

        taxable = min(remaining, bracket_amount)
        bracket_tax = taxable * rate
        tax += bracket_tax

        # Annual breakdown
        annual_brackets.append({
            'range': range_desc,
            'rate': f"{float(rate * 100):.1f}%",
            'taxable': str(taxable.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'tax': str(bracket_tax.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
        })

        # Monthly breakdown with ranges
        monthly_taxable = (taxable / Decimal('12')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        monthly_tax = (bracket_tax / Decimal('12')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        if idx < len(monthly_ranges):
            range_start, range_end = monthly_ranges[idx]

            # Format range display
            if range_end > Decimal('999999'):
                range_display = f"Above GH₵ {range_start.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,}"
            else:
                range_display = f"GH₵ {range_start.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,} - {range_end.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,}"

            monthly_brackets.append({
                'range': range_display,
                'rate': f"{float(rate * 100):.1f}%",
                'taxable': str(monthly_taxable),
                'tax': str(monthly_tax)
            })

        remaining -= taxable
        cumulative += taxable

    return {
        'total_tax': tax.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
        'brackets': annual_brackets,
        'monthly_brackets': monthly_brackets
    }


def _to2(x: Decimal) -> Decimal:
    """Round to 2 decimal places"""
    return Decimal(x or 0).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def calculate_disability_relief(gross_pay, ssnit_employee):
    """
    Calculate Disability Relief (25% of taxable income before other reliefs)

    GRA Definition: 25% of Taxable Income
    Taxable Income (for this purpose) = Gross - SSNIT

    Parameters:
        gross_pay: Monthly gross salary
        ssnit_employee: SSNIT deduction

    Returns:
        Monthly disability relief amount
    """
    preliminary_taxable = _to2(Decimal(gross_pay) - Decimal(ssnit_employee))
    disability_relief = _to2(preliminary_taxable * Decimal('0.25'))
    return disability_relief


def calculate_payroll_for_employee(
        basic_salary,
        total_allowances=Decimal('0.00'),
        total_other_deductions=Decimal('0.00'),
        total_tax_relief=Decimal('0.00'),
        tax_relief_breakdown=None,
):
    """
    Complete Ghana payroll calculation with TAX RELIEF integration

    CALCULATION FLOW:
    1. Gross pay = Basic + Allowances
    2. SSNIT = 5.5% of basic
    3. Apply Tax Reliefs (including dynamic Disability Relief if applicable)
    4. Taxable income = Gross - SSNIT - Tax Reliefs
    5. PAYE calculated on reduced taxable income
    6. Net pay = Gross - (SSNIT + PAYE + Other Deductions)

    Parameters:
        basic_salary: Employee's basic monthly salary
        total_allowances: Sum of all monthly allowances
        total_other_deductions: Sum of other deductions (loans, etc.)
        total_tax_relief: Total monthly tax relief amount
        tax_relief_breakdown: List of dicts with relief details
            [{'name': 'Personal Relief', 'amount': '365.00', 'is_percentage': False}, ...]

    Returns dict with:
      - basic_salary
      - total_allowances
      - gross_pay
      - ssnit_employee
      - total_tax_relief
      - taxable_income (reduced by tax relief)
      - income_tax (calculated on reduced taxable income)
      - paye_breakdown (includes tax relief details)
      - other_deductions
      - total_deductions
      - net_pay
    """
    # Normalize inputs
    basic = _to2(Decimal(basic_salary or 0))
    allowances = _to2(Decimal(total_allowances or 0))
    other_ded = _to2(Decimal(total_other_deductions or 0))
    tax_relief = _to2(Decimal(total_tax_relief or 0))

    # 1. Gross pay (Basic + Allowances)
    gross = _to2(basic + allowances)

    # 2. SSNIT (5.5% of basic salary ONLY)
    ssnit_emp = _to2(calculate_ssnit(basic))

    # 3. Intermediate income (before tax relief)
    intermediate = _to2(gross - ssnit_emp)

    # 4. Apply Tax Relief
    # Tax reliefs reduce taxable income
    taxable_income = _to2(intermediate - tax_relief)

    # Ensure taxable income doesn't go negative
    if taxable_income < 0:
        taxable_income = Decimal('0.00')

    # 5. Calculate annual taxable income
    annual_taxable = taxable_income * Decimal('12')

    # 6. PAYE calculation with detailed breakdown
    paye_result = calculate_ghana_paye_with_breakdown(annual_taxable)
    annual_tax = paye_result['total_tax']
    monthly_tax = _to2(annual_tax / Decimal('12'))

    # 7. Build complete PAYE breakdown with TAX RELIEF details
    paye_breakdown = {
        'gross_pay': str(gross),
        'ssnit_deduction': str(ssnit_emp),
        'income_before_relief': str(intermediate),

        # TAX RELIEF SECTION
        'tax_relief_applied': str(tax_relief),
        'tax_relief_breakdown': tax_relief_breakdown or [],

        'monthly_taxable': str(taxable_income),
        'annual_taxable': str(annual_taxable.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
        'brackets': paye_result['brackets'],
        'monthly_brackets': paye_result['monthly_brackets'],
        'total_annual_tax': str(annual_tax),
        'total_monthly_tax': str(monthly_tax),

        # Tax savings from relief (for display)
        'tax_saved_estimate': str(_calculate_tax_saved(tax_relief)),
    }

    # 8. Total deductions and net pay
    total_deductions = _to2(ssnit_emp + monthly_tax + other_ded)
    net_pay = _to2(gross - total_deductions)

    return {
        'basic_salary': basic,
        'total_allowances': allowances,
        'gross_pay': gross,
        'total_tax_relief': tax_relief,
        'taxable_income': taxable_income,
        'ssnit_employee': ssnit_emp,
        'income_tax': monthly_tax,
        'paye_breakdown': paye_breakdown,
        'other_deductions': other_ded,
        'total_deductions': total_deductions,
        'net_pay': net_pay,
    }


def _calculate_tax_saved(relief_amount):
    """
    Estimate tax saved from relief
    Assumes relief falls in average tax bracket (~17.5-25%)
    Conservative estimate: 20% average tax rate
    """
    relief = Decimal(relief_amount or 0)
    estimated_savings = relief * Decimal('0.20')
    return _to2(estimated_savings)