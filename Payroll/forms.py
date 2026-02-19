# forms.py

from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from .models import Employee, LeaveRequest, AllowanceType, DeductionType, EmployeeAllowance, EmployeeDeduction

# Ghana bank options used in the profile form
GHANA_BANK_CHOICES = [
    ('', 'Select your bank'),
    ('Access Bank Ghana', 'Access Bank Ghana'),
    ('Agricultural Development Bank (ADB)', 'Agricultural Development Bank (ADB)'),
    ('Absa Bank Ghana', 'Absa Bank Ghana'),
    ('Bank of Africa Ghana', 'Bank of Africa Ghana'),
    ('Consolidated Bank Ghana', 'Consolidated Bank Ghana'),
    ('CalBank', 'CalBank'),
    ('Ecobank Ghana', 'Ecobank Ghana'),
    ('Fidelity Bank Ghana', 'Fidelity Bank Ghana'),
    ('First Atlantic Bank', 'First Atlantic Bank'),
    ('First National Bank Ghana', 'First National Bank Ghana'),
    ('GCB Bank', 'GCB Bank'),
    ('Guaranty Trust Bank (GTBank)', 'Guaranty Trust Bank (GTBank)'),
    ('National Investment Bank (NIB)', 'National Investment Bank (NIB)'),
    ('OmniBSIC Bank', 'OmniBSIC Bank'),
    ('Prudential Bank', 'Prudential Bank'),
    ('Republic Bank Ghana', 'Republic Bank Ghana'),
    ('Société Générale Ghana', 'Société Générale Ghana'),
    ('Stanbic Bank Ghana', 'Stanbic Bank Ghana'),
    ('Standard Chartered Bank Ghana', 'Standard Chartered Bank Ghana'),
    ('United Bank for Africa (UBA)', 'United Bank for Africa (UBA)'),
    ('Zenith Bank Ghana', 'Zenith Bank Ghana'),
]


class EmployeeProfileForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            'ssnit_number', 'tin_number', 'ghana_card_number',
            'bank_name', 'bank_account_number', 'phone_number'
        ]
        widgets = {
            'ssnit_number': forms.TextInput(attrs={'class': 'form-control'}),
            'tin_number': forms.TextInput(attrs={'class': 'form-control'}),
            'ghana_card_number': forms.TextInput(attrs={
                'class': 'form-control ghana-card-auto',
                'id': 'id_ghana_card_number',
                'maxlength': '15',  # GHA- + 9 + - + 1 = 15
                'autocomplete': 'off',
            }),
            'bank_name': forms.Select(choices=GHANA_BANK_CHOICES,
                                      attrs={'class': 'form-select bank-select-enhanced', 'id': 'id_bank_name'}),
            'bank_account_number': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control',
                'id': 'id_phone_number',
                'placeholder': '558816150',
                'maxlength': '13',  # +233 + 9 digits
            }),
        }
        labels = {
            'ssnit_number': 'SSNIT Number',
            'tin_number': 'TIN Number',
            'ghana_card_number': 'Ghana Card Number',
            'bank_name': 'Bank Name',
            'bank_account_number': 'Bank Account Number',
            'phone_number': 'Phone Number',
        }

    def clean_ghana_card_number(self):
        """
        Validate and standardize the Ghana Card number to GHA-XXXXXXXXX-X format.
        """
        raw_value = (self.cleaned_data.get('ghana_card_number') or '').strip().upper()
        if not raw_value:
            return ''  # Optional field

        digits_only = raw_value.replace('GHA-', '').replace('-', '').replace(' ', '')
        if not digits_only.isdigit():
            raise ValidationError('Ghana Card number must contain only digits.')
        if len(digits_only) != 10:
            raise ValidationError('Ghana Card number must be exactly 10 digits.')

        return f'GHA-{digits_only[:9]}-{digits_only[9]}'

    def clean_phone_number(self):
        """
        Validate and standardize phone number to +233XXXXXXXXX format.
        """
        raw_value = (self.cleaned_data.get('phone_number') or '').strip()
        if not raw_value:
            return ''  # Optional field

        # Remove spaces, dashes, parentheses
        cleaned = raw_value.replace(' ', '').replace('-', '').replace('(', '').replace(')', '')

        # Remove +233 or 233 prefix if present
        if cleaned.startswith('+233'):
            cleaned = cleaned[4:]
        elif cleaned.startswith('233'):
            cleaned = cleaned[3:]
        elif cleaned.startswith('0'):
            cleaned = cleaned[1:]

        # Should now have exactly 9 digits
        if not cleaned.isdigit():
            raise ValidationError('Phone number must contain only digits.')
        if len(cleaned) != 9:
            raise ValidationError('Phone number must be exactly 9 digits (without country code).')

        return f'+233{cleaned}'


class EmployeeForm(forms.ModelForm):
    """
    Admin form for editing an employee.
    """
    # Add read-only email field
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
        })
    )

    class Meta:
        model = Employee
        fields = [
            'full_name', 'user', 'department', 'position', 'basic_salary',
            'tin_number', 'ssnit_number', 'ghana_card_number',
            'bank_name', 'bank_account_number', 'phone_number'
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'user': forms.Select(attrs={'class': 'form-select'}),
            'department': forms.TextInput(attrs={'class': 'form-control'}),
            'position': forms.TextInput(attrs={'class': 'form-control'}),
            'basic_salary': forms.NumberInput(attrs={'class': 'form-control'}),
            'tin_number': forms.TextInput(attrs={'class': 'form-control'}),
            'ssnit_number': forms.TextInput(attrs={'class': 'form-control'}),
            'ghana_card_number': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bank_account_number': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+233XXXXXXXXX'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Populate email from related user
        if self.instance and self.instance.pk and self.instance.user:
            self.initial['email'] = self.instance.user.email

    def save(self, commit=True):
        # Don't save email since it's read-only
        instance = super().save(commit=False)
        if commit:
            instance.save()
        return instance


class AllowanceTypeForm(forms.ModelForm):
    """Admin form for Allowance Types."""

    class Meta:
        model = AllowanceType
        fields = ['name', 'default_amount']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Transport Allowance'}),
            'default_amount': forms.NumberInput(attrs={'class': 'form-control'}),
        }


class DeductionTypeForm(forms.ModelForm):
    """Admin form for Deduction Types."""

    class Meta:
        model = DeductionType
        fields = ['name', 'default_amount', 'is_confidential']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., Welfare Dues'}),
            'default_amount': forms.NumberInput(attrs={'class': 'form-control'}),
            'is_confidential': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ['leave_type', 'start_date', 'end_date', 'reason']
        widgets = {
            'leave_type': forms.Select(attrs={'class': 'form-select'}),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'reason': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        }


# --- Inline formsets to manage allowances & deductions on the employee edit page ---

EmployeeAllowanceFormSet = forms.inlineformset_factory(
    Employee,
    EmployeeAllowance,
    fields=('allowance_type', 'amount'),
    extra=1,
    can_delete=True,
    widgets={
        'allowance_type': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'amount': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
    }
)

EmployeeDeductionFormSet = forms.inlineformset_factory(
    Employee,
    EmployeeDeduction,
    fields=('deduction_type', 'amount'),
    extra=1,
    can_delete=True,
    widgets={
        'deduction_type': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'amount': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
    }
)
