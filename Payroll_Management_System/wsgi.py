"""
WSGI config for Payroll_Management_System project.
"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Payroll_Management_System.settings')

application = get_wsgi_application()
