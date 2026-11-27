# accounts/views.py
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions

from .serializers import RegisterSerializer


@extend_schema(
    summary='Register',
    description='Create an account. Then log in at /api/auth/login/ to get your tokens.',
)
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]   # anyone may sign up
    authentication_classes = []                   # and no token is needed to do it
