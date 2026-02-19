# Payroll/admin.py

from django.contrib import admin
from django.utils.html import format_html
from django.utils import timezone
from .models import (
    Employee, Payroll, LeaveRequest, OnboardingInvite,
    AllowanceType, DeductionType, EmployeeAllowance, EmployeeDeduction, PayslipEntry,
    # Tax Relief Models
    AutomaticTaxRelief, TaxReliefType, TaxReliefApplication, TaxReliefDocument, EmployeeTaxRelief
)


# =====================================================
# INLINE ADMIN CLASSES
# =====================================================

class EmployeeAllowanceInline(admin.TabularInline):
    model = EmployeeAllowance
    extra = 1


class EmployeeDeductionInline(admin.TabularInline):
    model = EmployeeDeduction
    extra = 1


class PayslipEntryInline(admin.TabularInline):
    model = PayslipEntry
    extra = 0
    readonly_fields = ['entry_type', 'name', 'amount', 'is_confidential']
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class TaxReliefDocumentInline(admin.TabularInline):
    model = TaxReliefDocument
    extra = 0
    readonly_fields = ('uploaded_at', 'file_size_mb', 'file')
    fields = ('document_type', 'file', 'file_name', 'file_size_mb', 'uploaded_at')


# =====================================================
# EMPLOYEE ADMIN
# =====================================================

@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('employee_id', 'full_name', 'department', 'position', 'basic_salary', 'is_active')
    list_filter = ('department', 'position')
    search_fields = ('full_name', 'employee_id', 'user__email')
    ordering = ('employee_id',)

    inlines = [EmployeeAllowanceInline, EmployeeDeductionInline]

    fieldsets = (
        ('Basic Information', {
            'fields': ('user', 'full_name', 'employee_id', 'date_of_birth')
        }),
        ('Employment Details', {
            'fields': ('department', 'position', 'basic_salary')
        }),
        ('Ghana Details', {
            'fields': ('ssnit_number', 'tin_number', 'ghana_card_number'),
        }),
        ('Banking Information', {
            'fields': ('bank_name', 'bank_account_number', 'phone_number'),
        }),
    )

    def is_active(self, obj):
        if obj.user and obj.user.is_active:
            return format_html(
                '<span style="color: #28a745; font-weight: bold;">● Active</span>'
            )
        return format_html(
            '<span style="color: #6c757d;">● Inactive</span>'
        )

    is_active.short_description = 'Status'


# =====================================================
# PAYROLL ADMIN
# =====================================================

@admin.register(Payroll)
class PayrollAdmin(admin.ModelAdmin):
    list_display = ('employee', 'month', 'year', 'gross_pay', 'total_tax_relief', 'net_pay', 'date_generated')
    list_filter = ('year', 'month')
    search_fields = ('employee__full_name', 'employee__employee_id')
    ordering = ('-year', '-month', 'employee__full_name')
    date_hierarchy = 'date_generated'

    readonly_fields = ('date_generated', 'basic_salary', 'total_allowances', 'total_tax_relief',
                       'ssnit_employee', 'income_tax', 'other_deductions',
                       'taxable_income', 'paye_breakdown_display')

    fieldsets = (
        ('Period', {
            'fields': ('employee', 'month', 'year', 'date_generated')
        }),
        ('Earnings', {
            'fields': ('basic_salary', 'total_allowances', 'gross_pay')
        }),
        ('Tax Relief', {
            'fields': ('total_tax_relief',)
        }),
        ('Deductions', {
            'fields': ('taxable_income', 'ssnit_employee', 'income_tax',
                       'other_deductions', 'total_deductions')
        }),
        ('Net Payment', {
            'fields': ('net_pay',)
        }),
        ('PAYE Details', {
            'fields': ('paye_breakdown_display',),
            'classes': ('collapse',)
        }),
    )

    inlines = [PayslipEntryInline]

    def paye_breakdown_display(self, obj):
        if not obj.paye_breakdown:
            return "No PAYE breakdown available"

        try:
            data = obj.paye_breakdown
            html = f"""
            <div style="border-left: 4px solid #FF6B35; padding-left: 15px;">
                <table style="width: 100%; border-collapse: collapse;">
                    <tr style="background: #004E89; color: white;">
                        <th style="padding: 10px; text-align: left;">Description</th>
                        <th style="padding: 10px; text-align: right;">Amount (GH₵)</th>
                    </tr>
                    <tr style="background: #f8f9fa;">
                        <td style="padding: 8px;">Gross Pay</td>
                        <td style="padding: 8px; text-align: right; font-weight: bold;">{data.get('gross_pay', '0.00')}</td>
                    </tr>
                    <tr>
                        <td style="padding: 8px;">SSNIT Deduction</td>
                        <td style="padding: 8px; text-align: right;">{data.get('ssnit_deduction', '0.00')}</td>
                    </tr>
                    <tr style="background: #f8f9fa;">
                        <td style="padding: 8px;">Income Before Relief</td>
                        <td style="padding: 8px; text-align: right;">{data.get('income_before_relief', '0.00')}</td>
                    </tr>
                    <tr style="background: #d4edda;">
                        <td style="padding: 8px; font-weight: bold;">Tax Relief Applied</td>
                        <td style="padding: 8px; text-align: right; font-weight: bold; color: #28a745;">{data.get('tax_relief_applied', '0.00')}</td>
                    </tr>
                    <tr style="background: #f8f9fa;">
                        <td style="padding: 8px;">Monthly Taxable</td>
                        <td style="padding: 8px; text-align: right; font-weight: bold;">{data.get('monthly_taxable', '0.00')}</td>
                    </tr>
                    <tr>
                        <td style="padding: 8px;">Annual Taxable</td>
                        <td style="padding: 8px; text-align: right; font-weight: bold;">{data.get('annual_taxable', '0.00')}</td>
                    </tr>
                </table>
            """

            # Tax Relief Breakdown
            if data.get('tax_relief_breakdown'):
                html += """
                <h4 style="margin-top: 20px; color: #28a745;">Tax Reliefs Applied</h4>
                <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                    <tr style="background: #28a745; color: white;">
                        <th style="padding: 8px; text-align: left;">Relief Name</th>
                        <th style="padding: 8px; text-align: right;">Amount (GH₵)</th>
                    </tr>
                """
                for i, relief in enumerate(data.get('tax_relief_breakdown', [])):
                    bg = '#d4edda' if i % 2 == 0 else 'white'
                    html += f"""
                    <tr style="background: {bg};">
                        <td style="padding: 8px;">{relief.get("name", "")}</td>
                        <td style="padding: 8px; text-align: right; font-weight: bold;">{relief.get("amount", "0.00")}</td>
                    </tr>
                    """
                html += "</table>"

            # Tax Brackets
            html += """
            <h4 style="margin-top: 20px; color: #004E89;">Tax Brackets Applied</h4>
            <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                <tr style="background: #FF6B35; color: white;">
                    <th style="padding: 8px; text-align: left;">Range</th>
                    <th style="padding: 8px; text-align: center;">Rate</th>
                    <th style="padding: 8px; text-align: right;">Taxable</th>
                    <th style="padding: 8px; text-align: right;">Tax</th>
                </tr>
            """

            for i, bracket in enumerate(data.get('brackets', [])):
                bg = '#f8f9fa' if i % 2 == 0 else 'white'
                html += f"""
                <tr style="background: {bg};">
                    <td style="padding: 8px;">{bracket.get("range", "")}</td>
                    <td style="padding: 8px; text-align: center;">{bracket.get("rate", "")}</td>
                    <td style="padding: 8px; text-align: right;">GH₵ {bracket.get("taxable", "0.00")}</td>
                    <td style="padding: 8px; text-align: right; color: #FF6B35; font-weight: bold;">GH₵ {bracket.get("tax", "0.00")}</td>
                </tr>
                """

            html += f"""
                </table>
                <div style="margin-top: 20px; padding: 15px; background: #f8f9fa; border-left: 4px solid #F7931E;">
                    <p style="margin: 5px 0;"><strong>Total Annual Tax:</strong> 
                        <span style="color: #FF6B35; font-weight: bold;">GH₵ {data.get('total_annual_tax', '0.00')}</span>
                    </p>
                    <p style="margin: 5px 0;"><strong>Monthly Tax:</strong> 
                        <span style="color: #FF6B35; font-weight: bold;">GH₵ {data.get('total_monthly_tax', '0.00')}</span>
                    </p>
                    <p style="margin: 5px 0;"><strong>Tax Saved (Estimate):</strong> 
                        <span style="color: #28a745; font-weight: bold;">GH₵ {data.get('tax_saved_estimate', '0.00')}</span>
                    </p>
                </div>
            </div>
            """
            return format_html(html)
        except Exception as e:
            return f"Error: {str(e)}"

    paye_breakdown_display.short_description = "PAYE Breakdown"


# =====================================================
# LEAVE REQUEST ADMIN
# =====================================================

@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'start_date', 'end_date',
                    'duration_days', 'status_display', 'created_at')
    list_filter = ('status', 'leave_type', 'created_at')
    search_fields = ('employee__full_name', 'reason')
    ordering = ('-created_at',)
    date_hierarchy = 'start_date'

    readonly_fields = ('created_at', 'reviewed_at', 'reviewed_by')

    fieldsets = (
        ('Leave Details', {
            'fields': ('employee', 'leave_type', 'start_date', 'end_date', 'reason')
        }),
        ('Status', {
            'fields': ('status', 'created_at', 'reviewed_at', 'reviewed_by')
        }),
    )

    def duration_days(self, obj):
        days = (obj.end_date - obj.start_date).days + 1
        return format_html(
            '<span style="color: #004E89; font-weight: bold;">{} day{}</span>',
            days, 's' if days != 1 else ''
        )

    duration_days.short_description = 'Days'

    def status_display(self, obj):
        colors = {
            'pending': '#F7931E',
            'approved': '#28a745',
            'rejected': '#dc3545',
        }
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 10px; border-radius: 3px; font-size: 11px;">{}</span>',
            colors.get(obj.status, '#6c757d'),
            obj.get_status_display().upper()
        )

    status_display.short_description = 'Status'

    actions = ['approve_requests', 'reject_requests']

    def approve_requests(self, request, queryset):
        updated = queryset.filter(status='pending').update(
            status='approved',
            reviewed_at=timezone.now(),
            reviewed_by=request.user
        )
        self.message_user(request, f'{updated} leave request(s) approved.')

    approve_requests.short_description = 'Approve selected requests'

    def reject_requests(self, request, queryset):
        updated = queryset.filter(status='pending').update(
            status='rejected',
            reviewed_at=timezone.now(),
            reviewed_by=request.user
        )
        self.message_user(request, f'{updated} leave request(s) rejected.')

    reject_requests.short_description = 'Reject selected requests'


# =====================================================
# ONBOARDING INVITE ADMIN
# =====================================================

@admin.register(OnboardingInvite)
class OnboardingInviteAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'email', 'department', 'invite_status',
                    'created_at', 'expires_at')
    list_filter = ('department', 'created_at')
    search_fields = ('full_name', 'email')
    ordering = ('-created_at',)

    readonly_fields = ('token_hash', 'created_at', 'used_at', 'created_by')

    fieldsets = (
        ('Invite Information', {
            'fields': ('full_name', 'email', 'department')
        }),
        ('Status', {
            'fields': ('created_at', 'expires_at', 'used_at', 'created_by')
        }),
        ('Security', {
            'fields': ('token_hash',),
            'classes': ('collapse',)
        }),
    )

    def invite_status(self, obj):
        now = timezone.now()
        if obj.used_at:
            return format_html(
                '<span style="background: #28a745; color: white; padding: 4px 10px; border-radius: 3px; font-size: 11px;">USED</span>'
            )
        elif obj.expires_at < now:
            return format_html(
                '<span style="background: #dc3545; color: white; padding: 4px 10px; border-radius: 3px; font-size: 11px;">EXPIRED</span>'
            )
        else:
            return format_html(
                '<span style="background: #F7931E; color: white; padding: 4px 10px; border-radius: 3px; font-size: 11px;">PENDING</span>'
            )

    invite_status.short_description = 'Status'


# =====================================================
# SALARY COMPONENTS ADMIN
# =====================================================

@admin.register(AllowanceType)
class AllowanceTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'default_amount')
    search_fields = ('name',)


@admin.register(DeductionType)
class DeductionTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'default_amount', 'is_confidential')
    search_fields = ('name',)
    list_filter = ('is_confidential',)


# =====================================================
# TAX RELIEF ADMIN
# =====================================================

@admin.register(AutomaticTaxRelief)
class AutomaticTaxReliefAdmin(admin.ModelAdmin):
    list_display = ('name', 'monthly_amount', 'annual_amount', 'is_active', 'effective_from')
    list_filter = ('is_active',)
    search_fields = ('name',)

    fieldsets = (
        ('Relief Information', {
            'fields': ('name', 'description')
        }),
        ('Amounts', {
            'fields': ('monthly_amount', 'annual_amount')
        }),
        ('Status', {
            'fields': ('is_active', 'effective_from')
        }),
    )


@admin.register(TaxReliefType)
class TaxReliefTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'max_monthly_amount', 'max_annual_amount',
                    'is_percentage_based', 'requires_gra_approval', 'is_active')
    list_filter = ('is_active', 'is_percentage_based', 'requires_gra_approval', 'category')
    search_fields = ('name',)

    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'category', 'description')
        }),
        ('Amount Configuration', {
            'fields': ('is_percentage_based', 'percentage_rate', 'max_monthly_amount', 'max_annual_amount')
        }),
        ('Requirements', {
            'fields': ('required_documents', 'max_quantity', 'requires_gra_approval')
        }),
        ('Status', {
            'fields': ('is_active',)
        }),
    )


@admin.register(TaxReliefApplication)
class TaxReliefApplicationAdmin(admin.ModelAdmin):
    list_display = ('employee', 'relief_type', 'claimed_amount', 'quantity',
                    'status_display', 'submitted_at', 'reviewed_by')
    list_filter = ('status', 'relief_type', 'submitted_at')
    search_fields = ('employee__full_name',)
    readonly_fields = ('submitted_at', 'created_at', 'updated_at')
    ordering = ('-created_at',)

    inlines = [TaxReliefDocumentInline]

    fieldsets = (
        ('Application Details', {
            'fields': ('employee', 'relief_type', 'claimed_amount', 'quantity', 'applicant_notes')
        }),
        ('Review', {
            'fields': ('status', 'reviewed_by', 'reviewed_at', 'reviewer_notes')
        }),
        ('Validity Period', {
            'fields': ('effective_from', 'effective_to')
        }),
        ('Timestamps', {
            'fields': ('submitted_at', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def status_display(self, obj):
        colors = {
            'draft': '#6c757d',
            'submitted': '#F7931E',
            'under_review': '#007bff',
            'approved': '#28a745',
            'rejected': '#dc3545',
            'expired': '#6c757d',
        }
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 10px; border-radius: 3px; font-size: 11px;">{}</span>',
            colors.get(obj.status, '#6c757d'),
            obj.get_status_display().upper()
        )

    status_display.short_description = 'Status'


@admin.register(TaxReliefDocument)
class TaxReliefDocumentAdmin(admin.ModelAdmin):
    list_display = ('application', 'document_type', 'file_name', 'file_size_mb', 'uploaded_at')
    list_filter = ('document_type', 'uploaded_at')
    readonly_fields = ('uploaded_at', 'file_size_mb')
    search_fields = ('application__employee__full_name', 'file_name')


@admin.register(EmployeeTaxRelief)
class EmployeeTaxReliefAdmin(admin.ModelAdmin):
    list_display = ('employee', 'relief_name', 'monthly_amount', 'is_percentage_based',
                    'is_active', 'effective_from', 'effective_to')
    list_filter = ('is_active', 'is_percentage_based')
    search_fields = ('employee__full_name', 'relief_name')
    readonly_fields = ('created_at', 'updated_at')

    fieldsets = (
        ('Employee', {
            'fields': ('employee',)
        }),
        ('Relief Details', {
            'fields': ('relief_name', 'monthly_amount', 'is_percentage_based', 'percentage_rate')
        }),
        ('Source', {
            'fields': ('application', 'automatic_relief'),
            'description': 'Link to either an approved application or automatic relief'
        }),
        ('Status', {
            'fields': ('is_active', 'effective_from', 'effective_to')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


# =====================================================
# REGISTER REMAINING MODELS
# =====================================================

admin.site.register(EmployeeAllowance)
admin.site.register(EmployeeDeduction)
admin.site.register(PayslipEntry)

# =====================================================
# ADMIN SITE CUSTOMIZATION - AMALITECH BRANDING
# =====================================================

admin.site.site_header = "AmaliTech Payroll Administration"
admin.site.site_title = "AmaliTech Payroll"
admin.site.index_title = "Payroll Management System"