# Payroll_Management_System/urls.py

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('Payroll.urls', namespace='Payroll')),  # namespace matches app_name in Payroll/urls.py
]

# Serve media files in development (for tax relief document uploads)
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)