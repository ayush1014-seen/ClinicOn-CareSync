from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsAuthenticatedApiUser(BasePermission):
    def has_permission(self, request, view):
        return bool(getattr(request.user, 'id', None))


class IsAdminOrStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role in {'admin', 'staff'})


class IsDoctorRole(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role == 'doctor')


class IsPatientRole(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.role == 'patient')


class IsReadOnlyOrAdmin(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return bool(request.user and request.user.role in {'admin', 'staff'})
