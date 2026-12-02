# my_books/permissions.py
from rest_framework import permissions


class IsOwnerOrStaffOrReadOnly(permissions.BasePermission):
    """Everyone may READ a book. Only the person who added it
    (or a staff user) may change or delete it.

    Same rule as edit_book_view in views.py.
    """

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:   # GET, HEAD, OPTIONS
            return True
        return obj.added_by_id == request.user.id or request.user.is_staff


class IsStaffOrReadOnly(permissions.BasePermission):
    """Everyone may READ. Only staff (the site owner and their team) may create.

    Used for the official library: the owner curates it, visitors browse it.
    """

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)
