from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from . import views
from apps.operations.views import workspace

urlpatterns = [
    path('dashboard/operations/', workspace, name='operations'),
    path('dashboard/operations/<slug:area>/', workspace, name='operation'),
    path('', views.home, name='home'),
    path('login', views.login_view, {'role': 'patient'}, name='login'),
    path('login/', views.login_view, {'role': 'patient'}),
    path('admin/login', views.login_view, {'role': 'admin'}, name='admin_login'),
    path('admin/login/', views.login_view, {'role': 'admin'}),
    path('doctor/login', views.login_view, {'role': 'doctor'}, name='doctor_login'),
    path('doctor/login/', views.login_view, {'role': 'doctor'}),
    path('staff/login', views.login_view, {'role': 'staff'}, name='staff_login'),
    path('staff/login/', views.login_view, {'role': 'staff'}),
    path('logout/', views.logout_view, name='logout'),
    path('password-reset/', views.password_reset_view, name='password_reset'),
    path('doctor-join/', views.doctor_join_view, name='doctor_join'),
    path('modules/', views.modules_view, name='modules'),
    path('doctors/', views.doctors_view, name='doctors'),
    path('departments/', views.departments_view, name='departments'),
    path('facilities/', views.facilities_view, name='facilities'),
    path('appointments/', views.appointments_view, name='appointments'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/admin/doctors/<int:doctor_id>/', views.admin_doctor_detail, name='admin_doctor_detail'),
    path('dashboard/admin/patients/<int:patient_id>/', views.admin_patient_detail, name='admin_patient_detail'),
    path('dashboard/doctor/', views.doctor_dashboard, name='doctor_dashboard'),
    path('dashboard/patient/', views.patient_dashboard, name='patient_dashboard'),
    path('records/attachments/<int:attachment_id>/download/', views.record_attachment_download, name='record_attachment_download'),
    path('prescriptions/<int:prescription_id>/pdf/', views.prescription_print, name='prescription_pdf'),
    path('prescriptions/<int:prescription_id>/print/', views.prescription_print, name='prescription_print'),
    path('billing/<int:invoice_id>/pdf/', views.invoice_print, name='invoice_pdf'),
    path('billing/<int:invoice_id>/print/', views.invoice_print, name='invoice_print'),
    path('accounts/', views.accounts_view, name='accounts'),
    path('patients/', views.patients_view, name='patients'),
    path('records/', views.records_view, name='records'),
    path('prescriptions/', views.prescriptions_view, name='prescriptions'),
    path('billing/', views.billing_view, name='billing'),
    path('api/', include('apps.api.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = views.page_not_found
