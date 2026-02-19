# Payroll/models.py

from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal
import secrets
import hashlib


# --- CORE EMPLOYEE MODEL ---

class Employee(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="employee_profile")
    full_name = models.CharField(max_length=120)
    employee_id = models.CharField(max_length=50, blank=True, null=True, unique=True,
                                   help_text="Company-issued employee ID")
    department = models.CharField(max_length=120, blank=True)
    position = models.CharField(max_length=120, blank=True)
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    # Ghana-specific fields
    tin_number = models.CharField("TIN Number", max_length=50, blank=True, null=True,
                                  help_text="Taxpayer Identification Number")
    ssnit_number = models.CharField("SSNIT Number", max_length=50, blank=True, null=True,
                                    help_text="Social Security Number")
    ghana_card_number = models.CharField("Ghana Card Number", max_length=50, blank=True, null=True)

    # Additional fields for tax relief eligibility
    date_of_birth = models.DateField(null=True, blank=True, help_text="For Old Age Relief eligibility")

    # Banking & Contact
    bank_name = models.CharField(max_length=100, blank=True, null=True)
    bank_account_number = models.CharField(max_length=50, blank=True, null=True)
    phone_number = models.CharField(max_length=20, blank=True, null=True, help_text="Format: +233XXXXXXXXX")

    # System
    force_password_change = models.BooleanField(default=False)

    def is_profile_complete(self):
        """Checks if key profile details are filled in."""
        return all([self.ssnit_number, self.tin_number, self.bank_name, self.bank_account_number, self.phone_number])

    def get_masked_account(self):
        """Return only last 4 digits of bank account for security."""
        if self.bank_account_number and len(self.bank_account_number) >= 4:
            return f"****{self.bank_account_number[-4:]}"
        return "Not provided"

    def get_age(self):
        """Calculate employee's current age"""
        if not self.date_of_birth:
            return None
        from datetime import date
        today = date.today()
        return today.year - self.date_of_birth.year - (
                    (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))

    def is_eligible_for_old_age_relief(self):
        """Check if employee is 60+ years old"""
        age = self.get_age()
        return age is not None and age >= 60

    def __str__(self):
        return self.full_name


# --- SALARY COMPONENTS ---

class AllowanceType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    default_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    def __str__(self): return self.name


class DeductionType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    default_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    is_confidential = models.BooleanField(default=False,
                                          help_text="If checked, will display a generic name on payslips for privacy.")

    def __str__(self): return self.name


class EmployeeAllowance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="employee_allowances")
    allowance_type = models.ForeignKey(AllowanceType, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        unique_together = ('employee', 'allowance_type')

    def __str__(self):
        return f"{self.employee.full_name} - {self.allowance_type.name}"


class EmployeeDeduction(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="employee_deductions")
    deduction_type = models.ForeignKey(DeductionType, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        unique_together = ('employee', 'deduction_type')

    def __str__(self):
        return f"{self.employee.full_name} - {self.deduction_type.name}"


# ==========================================
# TAX RELIEF MODELS (OFFICIAL GRA 2024/2025)
# ==========================================

class AutomaticTaxRelief(models.Model):
    """
    Automatic tax reliefs that apply to all employees.
    Currently only Personal Relief (GH₵ 4,380/year).
    No application needed - system applies automatically.
    """
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    monthly_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Monthly relief amount (GH₵ 365 for Personal Relief)"
    )
    annual_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Annual relief amount (GH₵ 4,380 for Personal Relief)"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="If unchecked, relief will not be applied to new employees"
    )
    effective_from = models.DateField(
        help_text="Date from which this relief becomes effective"
    )

    class Meta:
        verbose_name = "Automatic Tax Relief"
        verbose_name_plural = "Automatic Tax Reliefs"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} - GH₵{self.monthly_amount}/month"


class TaxReliefType(models.Model):
    """
    Types of tax reliefs that require employee application and HR approval.
    Based on official GRA guidelines (2024/2025).

    OFFICIAL GRA TAX RELIEFS:
    - Marriage/Responsibility: GH₵ 1,200/year (GH₵ 100/month)
    - Child Education: GH₵ 600/year per child (GH₵ 50/month) - Max 3 children
    - Old Age: GH₵ 1,500/year (GH₵ 125/month) - For employees 60+
    - Aged Dependant Relative: GH₵ 1,000/year per dependant (GH₵ 83.33/month) - Max 2
    - Disability: 25% of Taxable Income (dynamic calculation)
    - Training/Professional Development: Up to GH₵ 2,000/year (GH₵ 166.67/month)
    """

    RELIEF_CATEGORIES = [
        ('marriage', 'Marriage/Responsibility Relief'),
        ('children', 'Child Education Relief'),
        ('old_age', 'Old Age Relief'),
        ('aged_dependant', 'Aged Dependant Relative Relief'),
        ('disability', 'Disability Relief'),
        ('training', 'Training/Professional Development Relief'),
    ]

    name = models.CharField(max_length=100)
    category = models.CharField(max_length=20, choices=RELIEF_CATEGORIES, unique=True)
    description = models.TextField(
        help_text="Description of this relief type and eligibility criteria"
    )

    # Amount configuration
    is_percentage_based = models.BooleanField(
        default=False,
        help_text="True for Disability Relief (25% of taxable income), False for fixed amounts"
    )
    percentage_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Percentage rate (e.g., 25.00 for 25%). Only for percentage-based reliefs."
    )
    max_monthly_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Maximum monthly relief amount (for fixed-amount reliefs)"
    )
    max_annual_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Maximum annual relief amount"
    )

    # Required documents (stored as text - one per line)
    required_documents = models.TextField(
        help_text="List of required documents (one per line). E.g., 'Marriage Certificate'"
    )

    # Special rules
    max_quantity = models.IntegerField(
        default=1,
        help_text="Maximum quantity allowed (e.g., max 3 children, max 2 dependants)"
    )

    requires_gra_approval = models.BooleanField(
        default=False,
        help_text="True for Training/Professional Development (requires GRA pre-approval)"
    )

    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Tax Relief Type"
        verbose_name_plural = "Tax Relief Types"
        ordering = ['name']

    def __str__(self):
        return self.name

    def get_required_documents_list(self):
        """Return required documents as a list"""
        if self.required_documents:
            return [doc.strip() for doc in self.required_documents.split('\n') if doc.strip()]
        return []


class TaxReliefApplication(models.Model):
    """
    Employee applications for tax relief.
    Workflow: Employee submits → HR reviews → Approved/Rejected
    """

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('submitted', 'Submitted - Pending Review'),
        ('under_review', 'Under Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]

    # Basic Info
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='tax_relief_applications'
    )
    relief_type = models.ForeignKey(
        TaxReliefType,
        on_delete=models.PROTECT
    )

    # Application Details
    claimed_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Monthly relief amount claimed (for fixed-amount reliefs)"
    )
    quantity = models.IntegerField(
        default=1,
        help_text="Quantity (e.g., number of children or dependants)"
    )

    # Supporting Info
    applicant_notes = models.TextField(
        blank=True,
        help_text="Employee's additional information/justification"
    )

    # Workflow
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft'
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_tax_reliefs'
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_notes = models.TextField(
        blank=True,
        help_text="HR's notes on approval/rejection decision"
    )

    # Validity Period
    effective_from = models.DateField(
        help_text="Date when relief becomes active in payroll"
    )
    effective_to = models.DateField(
        null=True,
        blank=True,
        help_text="Date when relief expires (optional - leave blank for indefinite)"
    )

    # Audit Trail
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Tax Relief Application"
        verbose_name_plural = "Tax Relief Applications"

    def __str__(self):
        return f"{self.employee.full_name} - {self.relief_type.name} - {self.get_status_display()}"

    @property
    def is_active(self):
        """Check if relief is currently active"""
        today = timezone.now().date()

        return (
                self.status == 'approved' and
                self.effective_from <= today and
                (self.effective_to is None or self.effective_to >= today)
        )

    @property
    def total_monthly_amount(self):
        """Calculate total monthly relief (amount × quantity)"""
        return self.claimed_amount * Decimal(self.quantity)


class TaxReliefDocument(models.Model):
    """
    Supporting documents uploaded for tax relief applications.
    (Marriage certificates, school receipts, insurance policies, GRA approval letters, etc.)
    """

    DOCUMENT_TYPES = [
        ('marriage_cert', 'Marriage Certificate'),
        ('birth_cert', 'Birth Certificate'),
        ('school_enrollment', 'School Enrollment Letter'),
        ('school_receipt', 'School Fee Receipt'),
        ('medical_cert', 'Medical Certificate'),
        ('disability_cert', 'Disability Certificate'),
        ('national_id', 'National ID Card'),
        ('gra_approval', 'GRA Approval Letter'),
        ('training_cert', 'Training/Course Certificate'),
        ('other', 'Other Document'),
    ]

    application = models.ForeignKey(
        TaxReliefApplication,
        on_delete=models.CASCADE,
        related_name='documents'
    )
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPES)
    file = models.FileField(upload_to='tax_relief_documents/%Y/%m/')
    file_name = models.CharField(max_length=255)
    file_size = models.IntegerField(help_text="File size in bytes")
    description = models.CharField(max_length=255, blank=True)

    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)

    class Meta:
        verbose_name = "Tax Relief Document"
        verbose_name_plural = "Tax Relief Documents"
        ordering = ['-uploaded_at']

    def __str__(self):
        return f"{self.get_document_type_display()} - {self.file_name}"

    @property
    def file_size_mb(self):
        """Return file size in MB"""
        return round(self.file_size / (1024 * 1024), 2)


class EmployeeTaxRelief(models.Model):
    """
    Active tax reliefs currently applied to employees.
    Links to either automatic relief or approved applications.
    This is what the payroll calculation reads.
    """

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='active_tax_reliefs'
    )

    # Links to source (either automatic or application-based)
    application = models.OneToOneField(
        TaxReliefApplication,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Linked application (for application-based reliefs)"
    )

    automatic_relief = models.ForeignKey(
        AutomaticTaxRelief,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Linked automatic relief (for system-applied reliefs like Personal Relief)"
    )

    # Relief details (denormalized for quick access during payroll)
    relief_name = models.CharField(max_length=100)
    monthly_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Monthly relief amount (for fixed-amount reliefs)"
    )

    # Special handling for percentage-based reliefs (Disability)
    is_percentage_based = models.BooleanField(
        default=False,
        help_text="True for Disability Relief (calculated as percentage of taxable income)"
    )
    percentage_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Percentage rate (25.00 for Disability Relief)"
    )

    # Status
    is_active = models.BooleanField(default=True)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    # Audit
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Active Employee Tax Relief"
        verbose_name_plural = "Active Employee Tax Reliefs"
        ordering = ['employee__full_name', 'relief_name']

    def __str__(self):
        if self.is_percentage_based:
            return f"{self.employee.full_name} - {self.relief_name} - {self.percentage_rate}%"
        return f"{self.employee.full_name} - {self.relief_name} - GH₵{self.monthly_amount}"

    @property
    def is_currently_active(self):
        """Check if relief is active for current date"""
        today = timezone.now().date()
        return (
                self.is_active and
                self.effective_from <= today and
                (self.effective_to is None or self.effective_to >= today)
        )


# --- PAYROLL & RELATED MODELS ---

class Payroll(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='payrolls')
    month = models.PositiveIntegerField()
    year = models.PositiveIntegerField()
    date_generated = models.DateTimeField(auto_now_add=True)

    # Earnings
    basic_salary = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="Employee's basic salary for this period"
    )
    total_allowances = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="Sum of all allowances"
    )
    gross_pay = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text="Basic + Allowances"
    )

    # Tax Relief
    total_tax_relief = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="Total monthly tax relief applied (reduces taxable income)"
    )

    # Deductions
    ssnit_employee = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="SSNIT 5.5% employee contribution"
    )
    income_tax = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="PAYE income tax (calculated after reliefs)"
    )
    other_deductions = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="Sum of all other deductions (loans, etc.)"
    )
    total_deductions = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text="SSNIT + PAYE + Other Deductions"
    )

    # Final
    net_pay = models.DecimalField(
        max_digits=12, decimal_places=2,
        help_text="Gross - Total Deductions"
    )
    taxable_income = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        help_text="Gross - SSNIT - Tax Relief (basis for PAYE calculation)"
    )

    # Breakdown storage
    paye_breakdown = models.JSONField(
        null=True, blank=True,
        help_text="Detailed PAYE calculation with tax relief details"
    )

    class Meta:
        unique_together = ('employee', 'month', 'year')
        ordering = ['-year', '-month']

    def __str__(self):
        return f"Payroll for {self.employee.full_name} - {self.month}/{self.year}"


class PayslipEntry(models.Model):
    ENTRY_TYPES = (
        ('Earning', 'Earning'),
        ('Deduction', 'Deduction'),
        ('Relief', 'Tax Relief')
    )
    payroll = models.ForeignKey(Payroll, on_delete=models.CASCADE, related_name="entries")
    entry_type = models.CharField(max_length=10, choices=ENTRY_TYPES)
    name = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    is_confidential = models.BooleanField(default=False)

    def get_display_name(self):
        return "Staff Welfare Deduction" if self.is_confidential and self.entry_type == 'Deduction' else self.name

    def __str__(self):
        return f"{self.entry_type}: {self.name} - {self.amount}"

    class Meta:
        ordering = ['entry_type', 'name']


# --- LEAVE REQUESTS ---

class LeaveRequest(models.Model):
    LEAVE_TYPES = [
        ('annual', 'Annual Leave'),
        ('sick', 'Sick Leave'),
        ('unpaid', 'Unpaid Leave'),
        ('maternity', 'Maternity/Paternity')
    ]
    STATUS = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected')
    ]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leaves')
    leave_type = models.CharField(max_length=20, choices=LEAVE_TYPES, default='annual')
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User, null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='reviewed_leaves'
    )

    def total_days(self):
        return (self.end_date - self.start_date).days + 1

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.employee.full_name} leave {self.start_date} -> {self.end_date} ({self.status})"


# --- ONBOARDING INVITE MODEL ---

class OnboardingInvite(models.Model):
    """
    Stores a one-time invite for a new employee to set up their account.
    """
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    department = models.CharField(max_length=120, blank=True)
    token_hash = models.CharField(
        max_length=128, unique=True,
        help_text="SHA256 hash of the token"
    )
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='created_invites'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def is_used(self):
        return self.used_at is not None

    def is_expired(self):
        return timezone.now() > self.expires_at

    @staticmethod
    def make_token():
        """Generates a secure, URL-safe token."""
        return secrets.token_urlsafe(32)

    @staticmethod
    def hash_token(token: str) -> str:
        """Hashes the token for secure storage."""
        return hashlib.sha256(token.encode('utf-8')).hexdigest()

    def mark_used(self):
        """Marks the invite as used."""
        if not self.used_at:
            self.used_at = timezone.now()
            self.save()

    def __str__(self):
        return f"Invite for {self.full_name} ({self.email})"