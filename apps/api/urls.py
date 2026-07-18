from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    APISchemaAPIView,
    AppointmentViewSet,
    AuthLoginAPIView,
    AuthMeAPIView,
    AuthRefreshAPIView,
    AuthRegisterAPIView,
    DepartmentViewSet,
    DoctorViewSet,
    InvoiceViewSet,
    MedicalRecordViewSet,
    PasswordResetConfirmAPIView,
    PasswordResetRequestAPIView,
    PatientViewSet,
    PrescriptionViewSet,
    RoomViewSet,
)

router = DefaultRouter()
router.register('doctors', DoctorViewSet, basename='api-doctors')
router.register('departments', DepartmentViewSet, basename='api-departments')
router.register('rooms', RoomViewSet, basename='api-rooms')
router.register('patients', PatientViewSet, basename='api-patients')
router.register('appointments', AppointmentViewSet, basename='api-appointments')
router.register('records', MedicalRecordViewSet, basename='api-records')
router.register('prescriptions', PrescriptionViewSet, basename='api-prescriptions')
router.register('billing/invoices', InvoiceViewSet, basename='api-invoices')

urlpatterns = [
    path('auth/login/', AuthLoginAPIView.as_view(), name='api-auth-login'),
    path('auth/register/', AuthRegisterAPIView.as_view(), name='api-auth-register'),
    path('auth/refresh/', AuthRefreshAPIView.as_view(), name='api-auth-refresh'),
    path('auth/me/', AuthMeAPIView.as_view(), name='api-auth-me'),
    path('auth/password-reset/request/', PasswordResetRequestAPIView.as_view(), name='api-password-reset-request'),
    path('auth/password-reset/confirm/', PasswordResetConfirmAPIView.as_view(), name='api-password-reset-confirm'),
    path('schema/', APISchemaAPIView.as_view(), name='api-schema'),
    path('', include(router.urls)),
]
