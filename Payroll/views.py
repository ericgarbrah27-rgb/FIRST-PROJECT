from django.shortcuts import render, redirect, get_object_or_404
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, TemplateView
from django.urls import reverse_lazy, reverse
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.db import transaction
from django.contrib import messages
from django.core.mail import EmailMultiAlternatives
from decimal import Decimal
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.db.models import Sum, Count
from django.utils import timezone
from dateutil.relativedelta import relativedelta
import csv
import re
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
import datetime
from .models import TaxReliefApplication
# Models and forms
from .models import (
    Employee, Payroll, LeaveRequest, OnboardingInvite,
    AllowanceType, DeductionType, EmployeeAllowance, EmployeeDeduction, PayslipEntry,
    # Tax Relief Models
    TaxReliefType, TaxReliefApplication, TaxReliefDocument, EmployeeTaxRelief, AutomaticTaxRelief
)
from .forms import (
    EmployeeForm, LeaveRequestForm, EmployeeProfileForm,
    AllowanceTypeForm, DeductionTypeForm, EmployeeAllowanceFormSet, EmployeeDeductionFormSet
)


# Small helper to ensure staff-only pages stay secure
def staff_required(view_func):
    return user_passes_test(lambda u: u.is_active and u.is_staff)(view_func)


# DASHBOARD
@login_required
def dashboard(request):
    user = request.user
    if user.is_staff or user.is_superuser:
        total_employees = Employee.objects.count()
        pending_leaves = LeaveRequest.objects.filter(status='pending')

        # Department data
        department_labels = []
        department_data = []
        monthly_total = 0

        # Build department cost breakdown if we have payroll data
        if Payroll.objects.exists():
            latest = Payroll.objects.order_by('-year', '-month').first()
            if latest:
                monthly_total = \
                    Payroll.objects.filter(month=latest.month, year=latest.year).aggregate(total=Sum('net_pay'))[
                        'total'] or 0
                dept_costs = Payroll.objects.filter(month=latest.month, year=latest.year).values(
                    'employee__department').annotate(total_cost=Sum('net_pay')).order_by('-total_cost')
                for item in dept_costs:
                    department_labels.append(item['employee__department'] or 'Unassigned')
                    department_data.append(float(item['total_cost']))

        context = {
            'total_employees': total_employees,
            'pending_leaves_count': pending_leaves.count(),
            'pending_invites_count': OnboardingInvite.objects.filter(used_at__isnull=True,
                                                                     expires_at__gt=timezone.now()).count(),
            'pending_tax_reliefs_count': TaxReliefApplication.objects.filter(status='submitted').count(),
            'monthly_total': monthly_total,
            'recent_payrolls': Payroll.objects.order_by('-date_generated')[:5],
            'recent_leaves': pending_leaves.order_by('-created_at')[:5],
            'department_labels': department_labels,
            'department_data': department_data,
        }
        return render(request, 'Payroll/dashboard.html', context)

    # Employee dashboard
    try:
        emp = Employee.objects.get(user=user)
    except Employee.DoesNotExist:
        messages.error(request, "Employee record not found.")
        return redirect('Payroll:logout')

    my_payrolls = Payroll.objects.filter(employee=emp).order_by('-date_generated')[:6]
    my_leaves = LeaveRequest.objects.filter(employee=emp).order_by('-created_at')[:6]
    last_payslip = my_payrolls[0] if my_payrolls else None

    fields_meta = [
        ('SSNIT Number', emp.ssnit_number),
        ('TIN Number', emp.tin_number),
        ('Ghana Card Number', emp.ghana_card_number),
        ('Bank Name', emp.bank_name),
        ('Bank Account Number', emp.bank_account_number),
    ]
    completed = sum(1 for _, val in fields_meta if val)
    total = len(fields_meta)
    profile_completion_percent = int(round((completed / total) * 100)) if total else 100
    profile_missing = [label for (label, val) in fields_meta if not val]

    ANNUAL_ENTITLEMENT = getattr(emp, 'annual_leave_entitlement', 15)
    SICK_ENTITLEMENT = getattr(emp, 'sick_leave_entitlement', 10)
    approved_annual = LeaveRequest.objects.filter(employee=emp, status='approved', leave_type='annual')
    approved_sick = LeaveRequest.objects.filter(employee=emp, status='approved', leave_type='sick')
    used_annual = sum((lr.end_date - lr.start_date).days + 1 for lr in approved_annual)
    used_sick = sum((lr.end_date - lr.start_date).days + 1 for lr in approved_sick)
    annual_leave_balance = max(ANNUAL_ENTITLEMENT - used_annual, 0)
    sick_leave_balance = max(SICK_ENTITLEMENT - used_sick, 0)
    pending_leaves_count = LeaveRequest.objects.filter(employee=emp, status='pending').count()

    context = {
        'employee': emp, 'my_payrolls': my_payrolls, 'my_leaves': my_leaves,
        'profile_completion_percent': profile_completion_percent, 'profile_missing': profile_missing,
        'last_payslip': last_payslip, 'annual_leave_balance': annual_leave_balance,
        'sick_leave_balance': sick_leave_balance, 'pending_leaves_count': pending_leaves_count,
        'total_leave_requests': my_leaves.count(),
    }
    return render(request, 'Payroll/employee_dashboard.html', context)


# ============================
# TAX RELIEF VIEWS
# ============================

@login_required
def employee_request_tax_relief(request):
    """Employee submits tax relief application"""
    try:
        emp = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        messages.error(request, "Employee record not found.")
        return redirect('Payroll:dashboard')

    from .models import TaxReliefType, TaxReliefApplication, TaxReliefDocument
    relief_types = TaxReliefType.objects.filter(is_active=True)

    if request.method == 'POST':
        relief_type_id = request.POST.get('relief_type')
        claimed_amount = request.POST.get('claimed_amount')
        quantity = request.POST.get('quantity', 1)
        notes = request.POST.get('notes', '')
        effective_from = request.POST.get('effective_from')

        try:
            relief_type = TaxReliefType.objects.get(pk=relief_type_id)

            # Validate amount
            monthly_amount = Decimal(claimed_amount)
            if monthly_amount > relief_type.max_monthly_amount:
                messages.error(request, f"Amount exceeds maximum of GH₵{relief_type.max_monthly_amount}")
                return redirect('Payroll:tax_relief_request')

            # Validate quantity
            qty = int(quantity)
            if qty > relief_type.max_quantity:
                messages.error(request, f"Quantity exceeds maximum of {relief_type.max_quantity}")
                return redirect('Payroll:tax_relief_request')

            # Create application
            application = TaxReliefApplication.objects.create(
                employee=emp,
                relief_type=relief_type,
                claimed_amount=monthly_amount,
                quantity=qty,
                applicant_notes=notes,
                effective_from=effective_from,
                status='submitted',
                submitted_at=timezone.now()
            )

            # NEW, ROBUST CODE
            # Handle categorized file uploads
            files = request.FILES.getlist('documents')
            doc_types = request.POST.getlist('document_type')  # Gets a list of types

            if len(files) != len(doc_types):
                # This is a safety check in case the form submission is malformed
                messages.error(request, "File and document type mismatch. Please try again.")
                application.delete()  # Clean up the failed application
                return redirect('Payroll:tax_relief_request')

            for uploaded_file, doc_type in zip(files, doc_types):
                if not doc_type:  # Skip if a dropdown wasn't selected for a file
                    continue
                TaxReliefDocument.objects.create(
                    application=application,
                    document_type=doc_type,
                    file=uploaded_file,
                    file_name=uploaded_file.name,
                    file_size=uploaded_file.size,
                    uploaded_by=request.user
                )

            messages.success(request, 'Tax relief application submitted successfully! HR will review it.')
            return redirect('Payroll:tax_relief_status')

        except Exception as e:
            messages.error(request, f'Error submitting application: {str(e)}')
            return redirect('Payroll:tax_relief_request')

    context = {
        'relief_types': relief_types,
        'employee': emp,
        'base_template': 'Payroll/employee_base.html'
    }
    return render(request, 'Payroll/tax_relief_request.html', context)


@login_required
def employee_tax_relief_status(request):
    """Employee views their tax relief applications"""
    try:
        emp = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        messages.error(request, "Employee record not found.")
        return redirect('Payroll:dashboard')

    from .models import TaxReliefApplication, EmployeeTaxRelief
    applications = TaxReliefApplication.objects.filter(employee=emp).order_by('-created_at')
    active_reliefs = emp.active_tax_reliefs.filter(is_active=True)

    context = {
        'applications': applications,
        'active_reliefs': active_reliefs,
        'employee': emp,
        'base_template': 'Payroll/employee_base.html'
    }
    return render(request, 'Payroll/tax_relief_status.html', context)


@staff_required
def hr_tax_relief_dashboard(request):
    """HR dashboard to review tax relief applications."""
    from .models import TaxReliefApplication

    # Get pending applications for the top card
    pending_applications = TaxReliefApplication.objects.filter(status='submitted').order_by('-created_at')

    # Get recent approved/rejected applications for the history card
    all_applications_qs = TaxReliefApplication.objects.filter(
        status__in=['approved', 'rejected']
    ).select_related(
        'employee', 'relief_type', 'reviewed_by'
    ).order_by('-reviewed_at')

    context = {
        'pending_applications': pending_applications,
        'all_applications': all_applications_qs[:50],  # Limit to 50 recent results
    }
    return render(request, 'Payroll/hr_tax_relief_dashboard.html', context)


@staff_required
def hr_review_tax_relief(request, pk):
    """HR reviews a specific tax relief application"""
    from .models import TaxReliefApplication, EmployeeTaxRelief
    application = get_object_or_404(TaxReliefApplication, pk=pk)

    if request.method == 'POST':
        action = request.POST.get('action')
        notes = request.POST.get('reviewer_notes', '')

        if action == 'approve':
            # Approve application
            application.status = 'approved'
            application.reviewed_by = request.user
            application.reviewed_at = timezone.now()
            application.reviewer_notes = notes
            application.save()

            # Create active relief for employee
            EmployeeTaxRelief.objects.create(
                employee=application.employee,
                application=application,
                relief_name=application.relief_type.name,
                monthly_amount=application.total_monthly_amount,
                is_percentage_based=application.relief_type.is_percentage_based,
                percentage_rate=application.relief_type.percentage_rate,
                is_active=True,
                effective_from=application.effective_from,
                effective_to=application.effective_to
            )

            messages.success(request, f'Tax relief approved for {application.employee.full_name}')

        elif action == 'reject':
            # Reject application
            application.status = 'rejected'
            application.reviewed_by = request.user
            application.reviewed_at = timezone.now()
            application.reviewer_notes = notes
            application.save()

            messages.warning(request, f'Tax relief rejected')

        return redirect('Payroll:hr_tax_relief_dashboard')

    context = {
        'application': application,
    }
    return render(request, 'Payroll/hr_review_tax_relief.html', context)


# ============================
# NEW: INVITE-FIRST ONBOARDING
# ============================

def _send_invite_email(invite, token, request):
    """
    Sends a one-time join link to the employee's email.
    The link lets them set a password and create their account.
    """
    join_url = request.build_absolute_uri(reverse('Payroll:join_start', args=[token]))
    subject = "Welcome to AmaliTech Payroll"
    ctx = {'full_name': invite.full_name, 'join_url': join_url}
    html_content = render_to_string('Payroll/emails/onboarding_invite.html', ctx)
    text_content = f"Hello {invite.full_name},\n\nWelcome to AmaliTech Payroll. Use this link to set up your account (valid for 48 hours):\n{join_url}\n\n- AmaliTech HR"
    email = EmailMultiAlternatives(subject, text_content, settings.DEFAULT_FROM_EMAIL, [invite.email])
    email.attach_alternative(html_content, "text/html")
    email.send(fail_silently=False)


@staff_required
def invites_list_create(request):
    """
    Staff-only page: see pending invites and send a new invite.
    """
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip().lower()
        department = request.POST.get('department', '').strip()

        if not full_name or not email:
            messages.error(request, "Full name and Email are required.")
        elif OnboardingInvite.objects.filter(email=email, used_at__isnull=True, expires_at__gt=timezone.now()).exists():
            messages.warning(request, f"An active invite already exists for {email}.")
        elif User.objects.filter(email=email).exists():
            messages.error(request, f"A user with the email {email} already exists.")
        else:
            token = OnboardingInvite.make_token()
            OnboardingInvite.objects.create(
                full_name=full_name, email=email, department=department,
                token_hash=OnboardingInvite.hash_token(token),
                expires_at=timezone.now() + datetime.timedelta(hours=48),
                created_by=request.user
            )
            try:
                _send_invite_email(OnboardingInvite.objects.get(token_hash=OnboardingInvite.hash_token(token)), token,
                                   request)
                messages.success(request, f"Invite sent successfully to {email}.")
            except Exception as e:
                messages.error(request, f"Failed to send email: {e}")
        return redirect('Payroll:invites')

    invites = OnboardingInvite.objects.all()
    now = timezone.now()
    return render(request, 'Payroll/invites_list.html', {'invites': invites, 'now': now})


@staff_required
def invite_resend(request, pk):
    """
    Resend an invite: rotate token and extend expiry.
    """
    invite = get_object_or_404(OnboardingInvite, pk=pk)
    if invite.is_used():
        messages.warning(request, "This invite has already been used.")
        return redirect('Payroll:invites')

    token = OnboardingInvite.make_token()
    invite.token_hash = OnboardingInvite.hash_token(token)
    invite.expires_at = timezone.now() + datetime.timedelta(hours=48)
    invite.save()
    try:
        _send_invite_email(invite, token, request)
        messages.success(request, f"Invite re-sent to {invite.email}.")
    except Exception as e:
        messages.error(request, f"Failed to send email: {e}")
    return redirect('Payroll:invites')


@staff_required
def invite_cancel(request, pk):
    """
    Cancel (delete) a pending invite.
    """
    invite = get_object_or_404(OnboardingInvite, pk=pk)
    if invite.is_used():
        messages.warning(request, "Cannot cancel an invite that has already been used.")
    else:
        invite.delete()
        messages.success(request, "Invite cancelled.")
    return redirect('Payroll:invites')


def _find_invite_by_token(token):
    """
    Look up an invite by its hashed token, and ensure it's active.
    """
    try:
        inv = OnboardingInvite.objects.get(token_hash=OnboardingInvite.hash_token(token))
        if not inv.is_used() and not inv.is_expired():
            return inv
    except OnboardingInvite.DoesNotExist:
        return None
    return None


def join_start(request, token):
    """
    Public join page: if token is valid, show the 'set password' form.
    """
    invite = _find_invite_by_token(token)
    if not invite:
        return render(request, 'Payroll/join_invalid.html', status=400)
    return render(request, 'Payroll/join_set_password.html', {'token': token, 'invite': invite})


def join_set_password(request, token):
    """
    Public join page: if token is valid, show/process the 'set password' form.
    """
    invite = _find_invite_by_token(token)
    if not invite:
        return render(request, 'Payroll/join_invalid.html', status=400)

    if request.method == 'POST':
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, 'Payroll/join_set_password.html', {'token': token, 'invite': invite})

        try:
            validate_password(password)
        except Exception as e:
            messages.error(request, "; ".join(e.messages))
            return render(request, 'Payroll/join_set_password.html', {'token': token, 'invite': invite})

        try:
            with transaction.atomic():
                # Create unique username based on full name (John Doe → johndoe)
                import re
                # Remove special characters and spaces, keep only letters and numbers
                username_base = re.sub(r'[^a-zA-Z0-9]', '', invite.full_name).lower()
                # Ensure username is not empty
                if not username_base:
                    username_base = 'user'

                username, suffix = username_base, 1
                while User.objects.filter(username=username).exists():
                    username = f"{username_base}{suffix}"
                    suffix += 1

                user = User.objects.create_user(username=username, email=invite.email, password=password)

                # Generate a new employee ID like AMALI-0001
                last = Employee.objects.filter(employee_id__startswith='AMALI-').order_by('-employee_id').first()
                new_num = 1
                if last and last.employee_id:
                    try:
                        new_num = int(last.employee_id.replace('AMALI-', '')) + 1
                    except ValueError:
                        new_num = 1

                employee_id = f"AMALI-{new_num:04d}"

                Employee.objects.create(
                    user=user,
                    full_name=invite.full_name,
                    employee_id=employee_id,
                    department=invite.department
                )

                invite.mark_used()
                login(request, user)

                # Store username in session for welcome page
                request.session['new_username'] = username
                request.session['new_user_email'] = invite.email
                request.session['new_user_name'] = invite.full_name

                return redirect('Payroll:onboarding_welcome')
        except Exception as e:
            messages.error(request, f"An error occurred: {str(e)}")
            return render(request, 'Payroll/join_set_password.html', {'token': token, 'invite': invite})

    # GET request - show the form
    return render(request, 'Payroll/join_set_password.html', {'token': token, 'invite': invite})


@login_required
def update_profile(request):
    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        messages.error(request, "Your employee profile could not be found.")
        return redirect('Payroll:dashboard')

    if request.method == 'POST':
        form = EmployeeProfileForm(request.POST, instance=employee)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated successfully!")
            return redirect('Payroll:update_profile')
    else:
        form = EmployeeProfileForm(instance=employee)

    context = {'form': form, 'employee': employee, 'base_template': 'Payroll/employee_base.html'}
    return render(request, 'Payroll/update_profile.html', context)


# ============================
# EMPLOYEE SELF-SERVICE
# ============================

@login_required
def employee_payslips(request):
    try:
        emp = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        messages.error(request, "Employee record not found.")
        return redirect('Payroll:dashboard')
    my_payslips = Payroll.objects.filter(employee=emp).order_by('-year', '-month')
    return render(request, 'Payroll/employee_payslips.html', {'employee': emp, 'payslips': my_payslips})


@staff_required
def manage_salary_components(request):
    if request.method == 'POST':
        if 'allowance_submit' in request.POST:
            form = AllowanceTypeForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, f"Allowance type '{form.cleaned_data['name']}' created.")
        elif 'deduction_submit' in request.POST:
            form = DeductionTypeForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, f"Deduction type '{form.cleaned_data['name']}' created.")
        return redirect('Payroll:manage_salary_components')

    context = {
        'allowance_types': AllowanceType.objects.all(),
        'deduction_types': DeductionType.objects.all(),
        'allowance_form': AllowanceTypeForm(),
        'deduction_form': DeductionTypeForm(),
    }
    return render(request, 'Payroll/manage_salary_components.html', context)


# ============================
# ADMIN: SALARY COMPONENTS
# ============================

@staff_required
def allowance_type_delete(request, pk):
    allowance = get_object_or_404(AllowanceType, pk=pk)
    if request.method == 'POST':
        allowance.delete()
        messages.success(request, f"Allowance type '{allowance.name}' deleted.")
    return redirect('Payroll:manage_salary_components')


@login_required
def onboarding_welcome(request):
    """
    Welcome page shown immediately after successful account creation.
    Displays username and login credentials.
    """
    # Get data from session
    username = request.session.pop('new_username', None)
    email = request.session.pop('new_user_email', None)
    full_name = request.session.pop('new_user_name', None)

    # If no session data, redirect to dashboard
    if not username:
        return redirect('Payroll:dashboard')

    context = {
        'username': username,
        'email': email,
        'full_name': full_name,
    }
    return render(request, 'Payroll/onboarding_welcome.html', context)


@staff_required
def deduction_type_delete(request, pk):
    deduction = get_object_or_404(DeductionType, pk=pk)
    if request.method == 'POST':
        deduction.delete()
        messages.success(request, f"Deduction type '{deduction.name}' deleted.")
    return redirect('Payroll:manage_salary_components')


# ============================
# ADMIN: EMPLOYEE CRUD
# ============================

@method_decorator(staff_required, name='dispatch')
class EmployeeListView(ListView):
    model = Employee
    template_name = 'Payroll/employees_list.html'
    context_object_name = 'employees'
    paginate_by = 50

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employees = Employee.objects.all()
        context['total_departments'] = employees.values('department').distinct().count()
        context['total_salary'] = employees.aggregate(total=Sum('basic_salary'))['total'] or 0
        context['active_users'] = employees.filter(user__is_active=True).count()
        return context


@method_decorator(staff_required, name='dispatch')
class EmployeeCreateView(CreateView):
    model = Employee
    form_class = EmployeeForm
    template_name = 'Payroll/employee_form.html'
    success_url = reverse_lazy('Payroll:employees')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context['allowances_formset'] = EmployeeAllowanceFormSet(self.request.POST)
            context['deductions_formset'] = EmployeeDeductionFormSet(self.request.POST)
        else:
            context['allowances_formset'] = EmployeeAllowanceFormSet()
            context['deductions_formset'] = EmployeeDeductionFormSet()
        context['allowance_types'] = AllowanceType.objects.all()
        context['deduction_types'] = DeductionType.objects.all()
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        allowances_formset = context['allowances_formset']
        deductions_formset = context['deductions_formset']
        with transaction.atomic():
            self.object = form.save()

            # NEW: Auto-apply Personal Relief to new employees
            try:
                from .models import AutomaticTaxRelief, EmployeeTaxRelief
                personal_relief = AutomaticTaxRelief.objects.filter(is_active=True).first()
                if personal_relief:
                    EmployeeTaxRelief.objects.get_or_create(
                        employee=self.object,
                        automatic_relief=personal_relief,
                        defaults={
                            'relief_name': personal_relief.name,
                            'monthly_amount': personal_relief.monthly_amount,
                            'is_active': True,
                            'effective_from': timezone.now().date(),
                        }
                    )
            except Exception as e:
                print(f"Failed to auto-apply personal relief: {e}")

            if allowances_formset.is_valid() and deductions_formset.is_valid():
                allowances_formset.instance = self.object
                allowances_formset.save()
                deductions_formset.instance = self.object
                deductions_formset.save()
                messages.success(self.request, "Employee created successfully with Personal Relief applied.")
                return redirect(self.get_success_url())
            else:
                return self.render_to_response(self.get_context_data(form=form))


@method_decorator(staff_required, name='dispatch')
class EmployeeUpdateView(UpdateView):
    model = Employee
    form_class = EmployeeForm
    template_name = 'Payroll/employee_form.html'
    success_url = reverse_lazy('Payroll:employees')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context['allowances_formset'] = EmployeeAllowanceFormSet(self.request.POST, instance=self.object)
            context['deductions_formset'] = EmployeeDeductionFormSet(self.request.POST, instance=self.object)
        else:
            context['allowances_formset'] = EmployeeAllowanceFormSet(instance=self.object)
            context['deductions_formset'] = EmployeeDeductionFormSet(instance=self.object)
        context['allowance_types'] = AllowanceType.objects.all()
        context['deduction_types'] = DeductionType.objects.all()
        if self.object:
            total_allowances = self.object.employee_allowances.aggregate(total=Sum('amount'))['total'] or Decimal(
                '0.00')
            total_deductions = self.object.employee_deductions.aggregate(total=Sum('amount'))['total'] or Decimal(
                '0.00')
            estimated_net = self.object.basic_salary + total_allowances - total_deductions
            context['total_allowances'] = total_allowances
            context['total_deductions'] = total_deductions
            context['estimated_net'] = estimated_net
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        allowances_formset = context['allowances_formset']
        deductions_formset = context['deductions_formset']
        with transaction.atomic():
            self.object = form.save()
            if allowances_formset.is_valid() and deductions_formset.is_valid():
                allowances_formset.instance = self.object
                allowances_formset.save()
                deductions_formset.instance = self.object
                deductions_formset.save()
                messages.success(self.request, "Employee details and salary components updated successfully.")
                return redirect(self.get_success_url())
            else:
                return self.render_to_response(self.get_context_data(form=form))


@method_decorator(staff_required, name='dispatch')
class EmployeeDeleteView(DeleteView):
    model = Employee
    template_name = 'Payroll/employee_confirm_delete.html'
    success_url = reverse_lazy('Payroll:employees')


# ============================
# ADMIN: PAYROLL
# ============================

@method_decorator(staff_required, name='dispatch')
class PayrollListView(TemplateView):
    template_name = 'Payroll/payroll_list.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['payrolls'] = Payroll.objects.order_by('-date_generated')[:300]
        return ctx


@staff_required
@transaction.atomic
def generate_payroll_for_month(request):
    if request.method != 'POST':
        return redirect('Payroll:payrolls')

    try:
        month = int(request.POST.get('month'))
        year = int(request.POST.get('year'))
    except (TypeError, ValueError):
        messages.error(request, "Invalid month or year.")
        return redirect('Payroll:payrolls')

    from .tax_calculator import calculate_payroll_for_employee, calculate_disability_relief
    from .models import EmployeeTaxRelief
    from django.template.loader import render_to_string
    from django.core.mail import EmailMultiAlternatives
    import calendar

    employees = Employee.objects.all()
    created_count = 0
    emails_sent = 0
    email_errors = []

    for emp in employees:
        # Get allowances and deductions
        total_allowances = emp.employee_allowances.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        total_other_deductions = emp.employee_deductions.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

        # NEW: Get active tax reliefs for this employee
        from django.db.models import Q
        active_reliefs = emp.active_tax_reliefs.filter(
            is_active=True,
            effective_from__lte=timezone.now().date()
        ).filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=timezone.now().date())
        )

        # Calculate gross and SSNIT first (needed for disability relief)
        from .tax_calculator import calculate_ssnit
        basic = Decimal(emp.basic_salary or 0).quantize(Decimal('0.01'))
        allowances = Decimal(total_allowances or 0).quantize(Decimal('0.01'))
        gross = basic + allowances
        ssnit = calculate_ssnit(basic)

        # Calculate tax reliefs
        total_tax_relief = Decimal('0.00')
        tax_relief_breakdown = []

        for relief in active_reliefs:
            if relief.is_percentage_based:
                # Disability Relief: 25% of (Gross - SSNIT)
                relief_amount = calculate_disability_relief(gross, ssnit)
                tax_relief_breakdown.append({
                    'name': relief.relief_name,
                    'amount': str(relief_amount.quantize(Decimal('0.01'))),
                    'is_percentage': True,
                    'rate': str(relief.percentage_rate)
                })
            else:
                # Fixed-amount relief
                relief_amount = relief.monthly_amount
                tax_relief_breakdown.append({
                    'name': relief.relief_name,
                    'amount': str(relief_amount.quantize(Decimal('0.01'))),
                    'is_percentage': False
                })

            total_tax_relief += relief_amount

        # Calculate payroll with tax relief
        calc = calculate_payroll_for_employee(
            basic_salary=emp.basic_salary,
            total_allowances=total_allowances,
            total_other_deductions=total_other_deductions,
            total_tax_relief=total_tax_relief,
            tax_relief_breakdown=tax_relief_breakdown
        )

        # Create/update payroll record
        payroll, created = Payroll.objects.update_or_create(
            employee=emp, month=month, year=year,
            defaults={
                'basic_salary': calc['basic_salary'],
                'total_allowances': calc['total_allowances'],
                'gross_pay': calc['gross_pay'],
                'total_tax_relief': calc['total_tax_relief'],  # NEW
                'ssnit_employee': calc['ssnit_employee'],
                'income_tax': calc['income_tax'],
                'other_deductions': calc['other_deductions'],
                'total_deductions': calc['total_deductions'],
                'net_pay': calc['net_pay'],
                'taxable_income': calc['taxable_income'],
                'paye_breakdown': calc['paye_breakdown'],
            }
        )
        if created:
            created_count += 1

        # Clear and recreate payslip entries
        payroll.entries.all().delete()

        # Earnings
        PayslipEntry.objects.create(payroll=payroll, entry_type='Earning', name='Basic Salary', amount=emp.basic_salary)
        for allowance in emp.employee_allowances.all():
            PayslipEntry.objects.create(payroll=payroll, entry_type='Earning', name=allowance.allowance_type.name,
                                        amount=allowance.amount)

        # Deductions
        PayslipEntry.objects.create(payroll=payroll, entry_type='Deduction', name='SSNIT Contribution (5.5%)',
                                    amount=calc['ssnit_employee'])
        PayslipEntry.objects.create(payroll=payroll, entry_type='Deduction', name='Income Tax (PAYE)',
                                    amount=calc['income_tax'])

        for deduction in emp.employee_deductions.all():
            PayslipEntry.objects.create(
                payroll=payroll, entry_type='Deduction', name=deduction.deduction_type.name,
                amount=deduction.amount, is_confidential=deduction.deduction_type.is_confidential
            )

        # Tax Reliefs (SEPARATE LOOP - NOT INSIDE DEDUCTIONS!)
        for relief_item in tax_relief_breakdown:
            PayslipEntry.objects.create(
                payroll=payroll,
                entry_type='Relief',
                name=relief_item['name'],
                amount=Decimal(relief_item['amount'])
            )
        # Send payslip email to employee
        if emp.user and emp.user.email:
            try:
                month_name = calendar.month_name[month]
                payslip_url = request.build_absolute_uri(reverse('Payroll:employee_payslip_view', args=[payroll.pk]))

                email_context = {
                    'employee_name': emp.full_name,
                    'month_name': month_name,
                    'year': year,
                    'net_pay': f"{payroll.net_pay:,.2f}",
                    'payslip_url': payslip_url,
                }

                html_content = render_to_string('Payroll/emails/payslip_notification.html', email_context)
                text_content = f"""
Hello {emp.full_name},

Your payslip for {month_name} {year} has been generated and is now available.

Net Pay: GH₵ {payroll.net_pay:,.2f}

View your payslip online: {payslip_url}

If you have any questions, please contact HR.

- AmaliTech Payroll System
                """.strip()

                subject = f"Your Payslip - {month_name} {year}"

                email = EmailMultiAlternatives(
                    subject,
                    text_content,
                    settings.DEFAULT_FROM_EMAIL,
                    [emp.user.email]
                )
                email.attach_alternative(html_content, "text/html")

                # Generate and attach PDF (optional)
                try:
                    from io import BytesIO
                    from xhtml2pdf import pisa

                    pdf_context = {'payslip': payroll}
                    pdf_html = render_to_string('Payroll/payslip_pdf.html', pdf_context)

                    pdf_buffer = BytesIO()
                    pisa_status = pisa.CreatePDF(pdf_html, dest=pdf_buffer)

                    if not pisa_status.err:
                        pdf_buffer.seek(0)
                        email.attach(
                            f'payslip_{emp.full_name.replace(" ", "_")}_{month}_{year}.pdf',
                            pdf_buffer.read(),
                            'application/pdf'
                        )
                except Exception as pdf_error:
                    print(f"PDF generation failed for {emp.full_name}: {pdf_error}")

                email.send(fail_silently=False)
                emails_sent += 1

            except Exception as e:
                email_errors.append(f"{emp.full_name}: {str(e)}")
                print(f"Failed to send email to {emp.full_name}: {e}")

    # Success message
    success_msg = f"Payroll generated for {employees.count()} employees ({created_count} new)."
    if emails_sent > 0:
        success_msg += f" {emails_sent} payslip emails sent."
    messages.success(request, success_msg)

    if email_errors:
        messages.warning(request, f"Failed to send {len(email_errors)} emails. Check logs for details.")

    return redirect('Payroll:payrolls')


@login_required
def employee_payslip_view(request, pk):
    """
    Employee-friendly payslip view (accessed from email links).
    Always uses employee base template, never shows admin interface.
    """
    payslip = get_object_or_404(Payroll, pk=pk)

    # Security check: Only allow viewing own payslip
    try:
        emp = Employee.objects.get(user=request.user)
        if payslip.employee != emp:
            messages.error(request, "You don't have permission to view this payslip.")
            return redirect('Payroll:dashboard')
    except Employee.DoesNotExist:
        messages.error(request, "Employee record not found.")
        return redirect('Payroll:login')

    # Always use employee base template
    return render(request, 'Payroll/payslip_detail.html', {
        'payslip': payslip,
        'base_template': 'Payroll/employee_base.html'
    })


# ============================
# PAYSLIPS & EXPORTS
# ============================

@login_required
def payslip_detail_view(request, pk):
    payslip = get_object_or_404(Payroll, pk=pk)
    base_template = 'Payroll/admin_base.html' if request.user.is_staff else 'Payroll/employee_base.html'
    if not request.user.is_staff:
        try:
            emp = Employee.objects.get(user=request.user)
            if payslip.employee != emp:
                messages.error(request, "You don't have permission to view this payslip.")
                return redirect('Payroll:dashboard')
        except Employee.DoesNotExist:
            return redirect('Payroll:logout')
    return render(request, 'Payroll/payslip_detail.html', {'payslip': payslip, 'base_template': base_template})


# Public version (no login required)
def system_info_public(request):
    """Public system info - standalone page"""
    total_employees = Employee.objects.count()
    total_payrolls = Payroll.objects.count()
    active_users = Employee.objects.filter(user__isnull=False).count()

    context = {
        'total_employees': total_employees,
        'total_payrolls': total_payrolls,
        'active_users': active_users,
    }

    return render(request, 'Payroll/system_info_public.html', context)  # ← Different template


# Authenticated version (login required)
@login_required
def system_info(request):
    """System info for logged-in users - uses admin_base.html"""
    total_employees = Employee.objects.count()
    total_payrolls = Payroll.objects.count()
    total_invites = OnboardingInvite.objects.count()
    total_payroll_value = Payroll.objects.aggregate(total=Sum('net_pay'))['total'] or 0
    active_users = Employee.objects.filter(user__isnull=False).count()

    context = {
        'total_employees': total_employees,
        'total_payrolls': total_payrolls,
        'total_invites': total_invites,
        'total_payroll_value': total_payroll_value,
        'active_users': active_users,
    }

    return render(request, 'Payroll/system_info.html', context)  # ← Uses admin_base template


@login_required
def payslip_pdf(request, pk):
    payslip = get_object_or_404(Payroll, pk=pk)
    if not request.user.is_staff:
        try:
            emp = Employee.objects.get(user=request.user)
            if payslip.employee != emp:
                messages.error(request, "Permission denied.")
                return redirect('Payroll:dashboard')
        except Employee.DoesNotExist:
            return redirect('Payroll:logout')

    context = {'payslip': payslip}
    html = render_to_string('Payroll/payslip_pdf.html', context)
    response = HttpResponse(content_type='application/pdf')
    response[
        'Content-Disposition'] = f'attachment; filename="payslip_{payslip.employee.full_name}_{payslip.month}-{payslip.year}.pdf"'
    try:
        from xhtml2pdf import pisa
        pisa_status = pisa.CreatePDF(src=html, dest=response)
        if pisa_status.err:
            messages.error(request, "Error creating PDF.")
            return redirect('Payroll:payslip_detail', pk=pk)
    except Exception as e:
        messages.error(request, f"PDF generation failed: {e}. Install xhtml2pdf.")
        return redirect('Payroll:payslip_detail', pk=pk)
    return response


# ============================
# LEAVES
# ============================

@method_decorator(login_required, name='dispatch')
class LeaveListView(ListView):
    model = LeaveRequest
    template_name = 'Payroll/leave_list.html'
    context_object_name = 'leaves'
    paginate_by = 100

    def get_queryset(self):
        if self.request.user.is_staff:
            return LeaveRequest.objects.select_related('employee').order_by('-created_at')
        try:
            return LeaveRequest.objects.filter(employee=Employee.objects.get(user=self.request.user)).order_by(
                '-created_at')
        except Employee.DoesNotExist:
            return LeaveRequest.objects.none()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context[
            'base_template'] = 'Payroll/admin_base.html' if self.request.user.is_staff else 'Payroll/employee_base.html'
        if not self.request.user.is_staff:
            try:
                context['employee'] = Employee.objects.get(user=self.request.user)
            except Employee.DoesNotExist:
                pass
        return context


@method_decorator(login_required, name='dispatch')
class LeaveCreateView(CreateView):
    model = LeaveRequest
    form_class = LeaveRequestForm
    template_name = 'Payroll/leave_form.html'
    success_url = reverse_lazy('Payroll:leave_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context[
            'base_template'] = 'Payroll/admin_base.html' if self.request.user.is_staff else 'Payroll/employee_base.html'

        emp = None
        if not self.request.user.is_staff:
            try:
                emp = Employee.objects.get(user=self.request.user)
                context['employee'] = emp
            except Employee.DoesNotExist:
                emp = None

        if emp:
            ANNUAL_ENTITLEMENT = getattr(emp, 'annual_leave_entitlement', 15)
            SICK_ENTITLEMENT = getattr(emp, 'sick_leave_entitlement', 10)
            approved_annual = LeaveRequest.objects.filter(employee=emp, status='approved', leave_type='annual')
            approved_sick = LeaveRequest.objects.filter(employee=emp, status='approved', leave_type='sick')
            used_annual = sum((lr.end_date - lr.start_date).days + 1 for lr in approved_annual)
            used_sick = sum((lr.end_date - lr.start_date).days + 1 for lr in approved_sick)
            context['annual_left'] = max(ANNUAL_ENTITLEMENT - used_annual, 0)
            context['sick_left'] = max(SICK_ENTITLEMENT - used_sick, 0)
        return context

    def form_valid(self, form):
        if not self.request.user.is_staff:
            try:
                form.instance.employee = Employee.objects.get(user=self.request.user)
            except Employee.DoesNotExist:
                messages.error(self.request, "Employee record not found.")
                return redirect('Payroll:dashboard')
        return super().form_valid(form)


@staff_required
def leave_action(request, pk, action):
    leave = get_object_or_404(LeaveRequest, pk=pk)
    if action not in ('approve', 'reject'):
        messages.error(request, "Invalid action.")
        return redirect('Payroll:leave_list')
    leave.status = 'approved' if action == 'approve' else 'rejected'
    leave.reviewed_at = timezone.now()
    leave.reviewed_by = request.user
    leave.save()
    messages.success(request, f"Leave {action}d.")
    return redirect('Payroll:leave_list')


# ============================
# PASSWORD CHANGE
# ============================

class EmployeePasswordChangeView(LoginRequiredMixin, auth_views.PasswordChangeView):
    template_name = 'Payroll/password_change.html'
    success_url = reverse_lazy('Payroll:password_change_done')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context[
            'base_template'] = 'Payroll/admin_base.html' if self.request.user.is_staff else 'Payroll/employee_base.html'
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        try:
            emp = Employee.objects.get(user=self.request.user)
            emp.force_password_change = False
            emp.save()
        except Employee.DoesNotExist:
            pass
        try:
            user = self.request.user
            if not user.email:
                messages.success(self.request, "Password changed successfully!")
                messages.warning(self.request, "No confirmation email sent - no email address on file.")
                return response
            now = timezone.now()
            login_url = f"{self.request.scheme}://{self.request.get_host()}/accounts/login/"
            email_context = {
                'user_name': user.get_full_name() or user.username,
                'user_email': user.email,
                'change_date': now.strftime('%B %d, %Y'),
                'change_time': now.strftime('%I:%M %p'),
                'login_url': login_url
            }
            html_content = render_to_string('Payroll/emails/password_change_confirmation.html', email_context)
            text_content = (
                f"Hello {email_context['user_name']},\n\n"
                f"Your password for AmaliTech Payroll was successfully changed on "
                f"{email_context['change_date']} at {email_context['change_time']}.\n\n"
                f"If you did not make this change, please contact your administrator immediately.\n\n"
                f"Login here: {login_url}\n\n"
                f"Best regards,\n"
                f"AmaliTech HR Team"
            )
            subject = "Password Changed Successfully - AmaliTech Payroll"
            email = EmailMultiAlternatives(subject, text_content, settings.DEFAULT_FROM_EMAIL, [user.email])
            email.attach_alternative(html_content, "text/html")
            email.send(fail_silently=False)
            messages.success(self.request, "Password changed successfully! A confirmation email has been sent.")
        except Exception as e:
            error_message = str(e)
            print(f"Email sending failed: {error_message}")
            messages.success(self.request, "Password changed successfully!")
            messages.warning(self.request, f"However, the confirmation email could not be sent. Error: {error_message}")
        return response


class EmployeePasswordChangeDoneView(LoginRequiredMixin, auth_views.PasswordChangeDoneView):
    template_name = 'Payroll/password_change_done.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context[
            'base_template'] = 'Payroll/admin_base.html' if self.request.user.is_staff else 'Payroll/employee_base.html'
        return context


# ============================
# EXPORTS
# ============================
# ============================
# PAYROLL EXPORTS
# ============================
@staff_required
def export_payroll_csv(request):
    """
    Export all payrolls to CSV (admin only).
    """
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="payroll_export.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Employee ID', 'Employee Name', 'Department', 'Month', 'Year',
        'Basic Salary', 'Total Allowances', 'Gross Pay',
        'SSNIT', 'Income Tax', 'Other Deductions', 'Total Deductions', 'Net Pay'
    ])

    payrolls = Payroll.objects.select_related('employee').order_by('-year', '-month', 'employee__full_name')

    for payroll in payrolls:
        writer.writerow([
            payroll.employee.employee_id,
            payroll.employee.full_name,
            payroll.employee.department,
            payroll.month,
            payroll.year,
            float(payroll.basic_salary),
            float(payroll.total_allowances),
            float(payroll.gross_pay),
            float(payroll.ssnit_employee),
            float(payroll.income_tax),
            float(payroll.other_deductions),
            float(payroll.total_deductions),
            float(payroll.net_pay),
        ])

    return response


@staff_required
def export_payroll_excel(request):
    """
    Export all payrolls to Excel (admin only).
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Payroll"

    # Header styling
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    headers = [
        'Employee ID', 'Employee Name', 'Department', 'Month', 'Year',
        'Basic Salary', 'Total Allowances', 'Gross Pay',
        'SSNIT', 'Income Tax', 'Other Deductions', 'Total Deductions', 'Net Pay'
    ]

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num)
        cell.value = header
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center')

    # Data rows
    payrolls = Payroll.objects.select_related('employee').order_by('-year', '-month', 'employee__full_name')

    for row_num, payroll in enumerate(payrolls, 2):
        ws.cell(row=row_num, column=1, value=payroll.employee.employee_id)
        ws.cell(row=row_num, column=2, value=payroll.employee.full_name)
        ws.cell(row=row_num, column=3, value=payroll.employee.department)
        ws.cell(row=row_num, column=4, value=payroll.month)
        ws.cell(row=row_num, column=5, value=payroll.year)
        ws.cell(row=row_num, column=6, value=float(payroll.basic_salary))
        ws.cell(row=row_num, column=7, value=float(payroll.total_allowances))
        ws.cell(row=row_num, column=8, value=float(payroll.gross_pay))
        ws.cell(row=row_num, column=9, value=float(payroll.ssnit_employee))
        ws.cell(row=row_num, column=10, value=float(payroll.income_tax))
        ws.cell(row=row_num, column=11, value=float(payroll.other_deductions))
        ws.cell(row=row_num, column=12, value=float(payroll.total_deductions))
        ws.cell(row=row_num, column=13, value=float(payroll.net_pay))

    # Autofit columns
    for col in ws.columns:
        values = [cell.value for cell in col if cell.value is not None]
        width = max((len(str(v)) for v in values), default=0) + 2
        ws.column_dimensions[col[0].column_letter].width = width

    # Response
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="payroll_export.xlsx"'
    wb.save(response)
    return response


@staff_required
def export_employees_csv(request):
    """
    Export all employees to CSV (admin only).
    """
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="employees.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Employee ID', 'Full Name', 'Department', 'Position',
        'Basic Salary', 'SSNIT Number', 'TIN Number', 'Ghana Card Number',
        'Bank Name', 'Account Number', 'Email'
    ])

    employees = Employee.objects.all()

    for emp in employees:
        writer.writerow([
            emp.employee_id,
            emp.full_name,
            emp.department,
            emp.position,
            float(emp.basic_salary),
            emp.ssnit_number or '',
            emp.tin_number or '',
            emp.ghana_card_number or '',
            emp.bank_name or '',
            emp.bank_account_number or '',
            emp.user.email if emp.user else '',
        ])

    return response


@staff_required
def export_employees_excel(request):
    """
    Export all employees to an Excel file (admin only).
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"

    # Header styling
    header_fill = PatternFill(start_color="FF6B35", end_color="FF6B35", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    headers = ['Full Name', 'Employee ID', 'Department', 'Position', 'Basic Salary(GHS)', 'Bank Name', 'Account Number',
               'Ghana_Card_Number', 'SSNIT_Number', 'Phone_Number']

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_num)
        cell.value = header
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center')

    # Rows
    employees = Employee.objects.all()
    for row_num, emp in enumerate(employees, 2):
        ws.cell(row=row_num, column=1, value=emp.full_name)
        ws.cell(row=row_num, column=2, value=emp.employee_id)
        ws.cell(row=row_num, column=3, value=emp.department)
        ws.cell(row=row_num, column=4, value=emp.position)
        ws.cell(row=row_num, column=5, value=float(emp.basic_salary))
        ws.cell(row=row_num, column=6, value=emp.bank_name)
        ws.cell(row=row_num, column=7, value=emp.bank_account_number)
        ws.cell(row=row_num, column=8, value=emp.ghana_card_number)
        ws.cell(row=row_num, column=9, value=emp.ssnit_number)
        ws.cell(row=row_num, column=10, value=emp.phone_number)
    # Autofit columns
    for col in ws.columns:
        values = [cell.value for cell in col if cell.value is not None]
        width = max((len(str(v)) for v in values), default=0) + 2
        ws.column_dimensions[col[0].column_letter].width = width

    # Response
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="employees.xlsx"'
    wb.save(response)
    return response
