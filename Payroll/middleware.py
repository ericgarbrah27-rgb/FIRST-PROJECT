from django.shortcuts import redirect
from django.urls import reverse, resolve
from django.conf import settings
from .models import Employee

EXEMPT_NAMES = [
    'Payroll:password_change',
    'Payroll:password_change_done',
    'Payroll:password_reset',
    'Payroll:password_reset_done',
    'Payroll:password_reset_confirm',
    'Payroll:password_reset_complete',
    'Payroll:login',
    'Payroll:logout',
    'admin:login',
    'admin:logout',
    'admin:index',
]


class ForcePasswordChangeMiddleware:
    """
    If the logged-in user has Employee.force_password_change == True,
    redirect them to the password change page until they change their password.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _is_exempt(self, request):
        # allow static/media
        path = request.path
        if path.startswith(settings.STATIC_URL) or path.startswith('/static/') or path.startswith('/media/'):
            return True

        # Check if current view is exempt
        try:
            resolver_match = resolve(path)
            name = resolver_match.view_name
            if name in EXEMPT_NAMES:
                return True
            # Also allow admin pages
            if name and name.startswith('admin:'):
                return True
        except Exception:
            pass

        return False

    def __call__(self, request):
        if self._is_exempt(request):
            return self.get_response(request)

        user = getattr(request, 'user', None)
        if user and user.is_authenticated:
            try:
                emp = Employee.objects.get(user=user)
            except Employee.DoesNotExist:
                emp = None

            if emp and emp.force_password_change:
                # redirect to password change
                return redirect('Payroll:password_change')

        return self.get_response(request)