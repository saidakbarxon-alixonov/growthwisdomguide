# accounts/urls.py
from django.urls import path
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import RegisterView

app_name = 'accounts'

# Put the simplejwt views into Swagger with readable names.
LoginView = extend_schema_view(post=extend_schema(
    summary='Log in',
    description='Send username + password. You get an `access` token (short life) '
                'and a `refresh` token (long life).'))(TokenObtainPairView)
RefreshView = extend_schema_view(post=extend_schema(
    summary='Refresh the access token',
    description='Send the `refresh` token, get a new `access` token.'))(TokenRefreshView)

urlpatterns = [
    path('register/', RegisterView.as_view(), name='register'),
    path('login/', LoginView.as_view(), name='login'),
    path('refresh/', RefreshView.as_view(), name='refresh'),
]
