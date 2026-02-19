# Payroll/urls.py

from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from . import views

app_name = 'Payroll'

urlpatterns = [
    # AUTH
    path('accounts/login/', auth_views.LoginView.as_view(template_name='Payroll/login.html'), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('accounts/password_change/', views.EmployeePasswordChangeView.as_view(), name='password_change'),
    path('accounts/password_change/done/', views.EmployeePasswordChangeDoneView.as_view(), name='password_change_done'),
    path('accounts/password_reset/', auth_views.PasswordResetView.as_view(
        template_name='Payroll/password_reset_form.html',
        email_template_name='Payroll/emails/password_reset_email.html',
        subject_template_name='Payroll/emails/password_reset_subject.txt',
        success_url=reverse_lazy('Payroll:password_reset_done'),
        html_email_template_name='Payroll/emails/password_reset_email.html',
    ), name='password_reset'),
    path('accounts/password_reset/done/',
         auth_views.PasswordResetDoneView.as_view(template_name='Payroll/password_reset_done.html'),
         name='password_reset_done'),
    path('accounts/reset/<uidb64>/<token>/',
         auth_views.PasswordResetConfirmView.as_view(
             template_name='Payroll/password_reset_confirm.html',
             success_url=reverse_lazy('Payroll:password_reset_complete')
         ),
         name='password_reset_confirm'),
    path('accounts/reset/done/',
         auth_views.PasswordResetCompleteView.as_view(template_name='Payroll/password_reset_complete.html'),
         name='password_reset_complete'),

    # Invite-first onboarding
    path('invites/', views.invites_list_create, name='invites'),
    path('invites/<int:pk>/resend/', views.invite_resend, name='invite_resend'),
    path('invites/<int:pk>/cancel/', views.invite_cancel, name='invite_cancel'),
    path('join/<str:token>/', views.join_set_password, name='join_start'),
    path('onboarding/welcome/', views.onboarding_welcome, name='onboarding_welcome'),

    # CORE & EMPLOYEE
    path('', views.dashboard, name='dashboard'),
    path('profile/update/', views.update_profile, name='update_profile'),
    path('my-payslips/', views.employee_payslips, name='employee_payslips'),

    # ==========================================
    # NEW: TAX RELIEF URLS
    # ==========================================

    # Employee Tax Relief
    path('tax-relief/request/', views.employee_request_tax_relief, name='tax_relief_request'),
    path('tax-relief/my-applications/', views.employee_tax_relief_status, name='tax_relief_status'),

    # HR Tax Relief Management
    path('tax-relief/hr/dashboard/', views.hr_tax_relief_dashboard, name='hr_tax_relief_dashboard'),
    path('tax-relief/hr/review/<int:pk>/', views.hr_review_tax_relief, name='hr_review_tax_relief'),

    # ==========================================
    # END: TAX RELIEF URLS
    # ==========================================

    # ADMIN: salary components
    path('salary-components/', views.manage_salary_components, name='manage_salary_components'),
    path('salary-components/allowance/delete/<int:pk>/', views.allowance_type_delete, name='allowance_type_delete'),
    path('salary-components/deduction/delete/<int:pk>/', views.deduction_type_delete, name='deduction_type_delete'),

    # ADMIN: employees
    path('employees/', views.EmployeeListView.as_view(), name='employees'),
    path('employees/add/', views.EmployeeCreateView.as_view(), name='employee_add'),
    path('employees/<int:pk>/edit/', views.EmployeeUpdateView.as_view(), name='employee_edit'),
    path('employees/<int:pk>/delete/', views.EmployeeDeleteView.as_view(), name='employee_delete'),
    path('employees/export/', views.export_employees_excel, name='employees_export'),

    # ADMIN: payrolls
    path('payrolls/', views.PayrollListView.as_view(), name='payrolls'),
    path('payrolls/generate/', views.generate_payroll_for_month, name='payroll_generate'),
    path('payrolls/export-csv/', views.export_payroll_csv, name='payroll_export_csv'),
    path('payrolls/export-excel/', views.export_payroll_excel, name='payroll_export_excel'),

    # SHARED: payslips, leaves
    path('my-payslip/<int:pk>/', views.employee_payslip_view, name='employee_payslip_view'),
    path('payslip/<int:pk>/', views.payslip_detail_view, name='payslip_detail'),
    path('payslip/<int:pk>/pdf/', views.payslip_pdf, name='payslip_pdf'),

    path('leaves/', views.LeaveListView.as_view(), name='leave_list'),
    path('leaves/add/', views.LeaveCreateView.as_view(), name='leave_add'),
    path('leaves/<int:pk>/<str:action>/', views.leave_action, name='leave_action'),

    # ADMIN: system info
    path('system/info/', views.system_info, name='system_info'),
    # PUBLIC: system info (no login required)
    path('about/', views.system_info_public, name='system_info_public'),
]