from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from my_books.models import Book


class JWTAuthTests(TestCase):

    def setUp(self):
        self.register_url = reverse('accounts:register')
        self.login_url = reverse('accounts:login')
        self.refresh_url = reverse('accounts:refresh')
        self.books_url = reverse('api:book-list')
        self.my_books_url = reverse('api:mybook-list')
        self.user = User.objects.create_user('sam', 'sam@example.com', 'Str0ng-pass-123')

    def login(self, username='sam', password='Str0ng-pass-123'):
        return self.client.post(
            self.login_url, {'username': username, 'password': password}, content_type='application/json')

    # --- register -----------------------------------------------------
    def test_register_creates_a_user_and_hides_the_password(self):
        response = self.client.post(self.register_url, {
            'username': 'lee', 'email': 'lee@example.com', 'password': 'Another-str0ng-pw'},
            content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertNotIn('password', response.json())
        lee = User.objects.get(username='lee')
        self.assertNotEqual(lee.password, 'Another-str0ng-pw')   # stored hashed
        self.assertTrue(lee.check_password('Another-str0ng-pw'))

    def test_register_rejects_weak_password_and_duplicate_email(self):
        weak = self.client.post(self.register_url, {
            'username': 'x1', 'email': 'x1@example.com', 'password': '12345678'},
            content_type='application/json')
        self.assertEqual(weak.status_code, 400)
        dup = self.client.post(self.register_url, {
            'username': 'x2', 'email': 'SAM@example.com', 'password': 'Another-str0ng-pw'},
            content_type='application/json')
        self.assertEqual(dup.status_code, 400)
        self.assertIn('email', dup.json())

    # --- login / refresh ----------------------------------------------
    def test_login_returns_access_and_refresh_tokens(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.json())
        self.assertIn('refresh', response.json())

    def test_wrong_password_is_401(self):
        self.assertEqual(self.login(password='nope').status_code, 401)

    def test_refresh_gives_a_new_access_token(self):
        refresh = self.login().json()['refresh']
        response = self.client.post(
            self.refresh_url, {'refresh': refresh}, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.json())

    # --- using the token ------------------------------------------------
    def test_create_book_needs_a_token(self):
        # A regular user adds books to their own library (the official one is staff-only).
        payload = {'title': 'Deep Work', 'author': 'Cal Newport'}
        self.assertEqual(
            self.client.post(self.my_books_url, payload, content_type='application/json').status_code, 401)

        bad = self.client.post(self.my_books_url, payload, content_type='application/json',
                               HTTP_AUTHORIZATION='Bearer not-a-real-token')
        self.assertEqual(bad.status_code, 401)

        access = self.login().json()['access']
        ok = self.client.post(self.my_books_url, payload, content_type='application/json',
                              HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(ok.status_code, 201)
        self.assertEqual(Book.objects.get(title='Deep Work').added_by, self.user)

    def test_anyone_can_read_books_without_a_token(self):
        self.assertEqual(self.client.get(self.books_url).status_code, 200)
