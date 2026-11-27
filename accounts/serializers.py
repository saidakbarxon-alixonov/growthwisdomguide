# accounts/serializers.py
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers


class RegisterSerializer(serializers.ModelSerializer):
    # write_only = the client can SEND the password but never gets it back.
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password']
        read_only_fields = ['id']
        extra_kwargs = {'email': {'required': True}}

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return value

    def validate(self, attrs):
        # Run Django's password rules (length, too common, ...) with the user
        # data, so "password similar to username" is caught too.
        validate_password(attrs['password'], user=User(
            username=attrs.get('username', ''), email=attrs.get('email', '')))
        return attrs

    def create(self, validated_data):
        # create_user hashes the password. Never save it as plain text.
        return User.objects.create_user(**validated_data)
