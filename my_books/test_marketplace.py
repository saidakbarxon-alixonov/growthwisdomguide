# my_books/test_marketplace.py
# Tests for the official library, the personal library and the marketplace.
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import Book, Library


def make_user(name, staff=False):
    return User.objects.create_user(
        name, f'{name}@example.com', 'Str0ng-pass-123', is_staff=staff)


class MarketTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = make_user('alice')
        self.bob = make_user('bob')
        self.owner = make_user('owner', staff=True)
        self.client_a = APIClient(); self.client_a.force_authenticate(self.alice)
        self.client_b = APIClient(); self.client_b.force_authenticate(self.bob)
        self.client_o = APIClient(); self.client_o.force_authenticate(self.owner)
        self.anon = APIClient()

    def add_mine(self, client=None, **extra):
        data = {'title': 'Atomic Habits', 'author': 'James Clear'}
        data.update(extra)
        return (client or self.client_a).post(reverse('api:mybook-list'), data, format='json')


class OfficialLibraryTests(MarketTestBase):
    def test_anyone_can_read_official_books_with_links(self):
        Book.objects.create(title='Official One', author='X', status='published',
                            pdf_url='https://example.com/a.pdf',
                            audio_url='https://example.com/a.mp3')
        r = self.anon.get(reverse('api:book-list'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['results'][0]['pdf_url'], 'https://example.com/a.pdf')

    def test_regular_user_cannot_create_official_book(self):
        r = self.client_a.post(reverse('api:book-list'),
                               {'title': 'Nope nope', 'author': 'X'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_anonymous_cannot_create_official_book(self):
        r = self.anon.post(reverse('api:book-list'),
                           {'title': 'Nope nope', 'author': 'X'}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_staff_can_create_official_book_with_links(self):
        r = self.client_o.post(reverse('api:book-list'), {
            'title': 'Official Two', 'author': 'Y',
            'pdf_url': 'https://example.com/b.pdf',
            'audio_url': 'https://example.com/b.mp3'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        book = Book.objects.get(title='Official Two')
        self.assertEqual(book.library, Library.OFFICIAL)
        self.assertEqual(book.added_by, self.owner)

    def test_link_must_be_http(self):
        r = self.client_o.post(reverse('api:book-list'), {
            'title': 'Bad link', 'author': 'Y', 'pdf_url': 'ftp://example.com/b.pdf'},
            format='json')
        self.assertEqual(r.status_code, 400)

    def test_personal_books_never_appear_in_official_list(self):
        self.add_mine(title='Secret Diary')
        titles = [b['title'] for b in self.anon.get(reverse('api:book-list')).json()['results']]
        self.assertNotIn('Secret Diary', titles)

    def test_personal_book_is_not_reachable_through_official_detail(self):
        slug = self.add_mine().json()['slug']
        r = self.anon.get(reverse('api:book-detail', kwargs={'slug': slug}))
        self.assertEqual(r.status_code, 404)


class PersonalLibraryTests(MarketTestBase):
    def test_needs_login(self):
        self.assertEqual(self.anon.get(reverse('api:mybook-list')).status_code, 401)

    def test_add_book_is_private_and_not_for_sale(self):
        r = self.add_mine()
        self.assertEqual(r.status_code, 201, r.content)
        book = Book.objects.get(title='Atomic Habits')
        self.assertEqual(book.library, Library.PERSONAL)
        self.assertEqual(book.added_by, self.alice)
        self.assertFalse(book.for_sale)
        self.assertIsNone(book.price)

    def test_user_cannot_set_pdf_links_or_library(self):
        r = self.add_mine(pdf_url='https://evil.example/x.pdf', library='official')
        self.assertEqual(r.status_code, 201)
        book = Book.objects.get(title='Atomic Habits')
        self.assertEqual(book.library, Library.PERSONAL)
        self.assertEqual(book.pdf_url, '')

    def test_each_user_sees_only_their_own_books(self):
        self.add_mine(title='Alice Book')
        self.add_mine(client=self.client_b, title='Bob Book')
        titles = [b['title'] for b in self.client_a.get(reverse('api:mybook-list')).json()['results']]
        self.assertEqual(titles, ['Alice Book'])

    def test_cannot_read_or_change_someone_elses_book(self):
        slug = self.add_mine().json()['slug']
        url = reverse('api:mybook-detail', kwargs={'slug': slug})
        self.assertEqual(self.client_b.get(url).status_code, 404)
        self.assertEqual(self.client_b.patch(url, {'title': 'Hacked'}, format='json').status_code, 404)
        self.assertEqual(self.client_b.delete(url).status_code, 404)
        self.assertTrue(Book.objects.filter(slug=slug).exists())

    def test_owner_can_edit_and_delete(self):
        slug = self.add_mine().json()['slug']
        url = reverse('api:mybook-detail', kwargs={'slug': slug})
        r = self.client_a.patch(url, {'description': 'Great'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client_a.delete(url).status_code, 204)

    def test_short_title_rejected(self):
        self.assertEqual(self.add_mine(title='ab').status_code, 400)

    def test_for_sale_needs_a_price(self):
        self.assertEqual(self.add_mine(for_sale=True).status_code, 400)
        self.assertEqual(self.add_mine(for_sale=True, price='0').status_code, 400)
        self.assertEqual(self.add_mine(for_sale=True, price='-5').status_code, 400)
        self.assertEqual(self.add_mine(for_sale=True, price='12.50').status_code, 201)

    def test_put_on_sale_later_with_patch(self):
        slug = self.add_mine().json()['slug']
        url = reverse('api:mybook-detail', kwargs={'slug': slug})
        self.assertEqual(self.client_a.patch(url, {'for_sale': True}, format='json').status_code, 400)
        r = self.client_a.patch(url, {'for_sale': True, 'price': '9.99'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        # removing the price while on sale is refused
        self.assertEqual(self.client_a.patch(url, {'price': None}, format='json').status_code, 400)

    def test_mark_as_sold_removes_from_sale(self):
        slug = self.add_mine(for_sale=True, price='5').json()['slug']
        url = reverse('api:mybook-detail', kwargs={'slug': slug})
        r = self.client_a.patch(url, {'is_sold': True}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        book = Book.objects.get(slug=slug)
        self.assertTrue(book.is_sold)
        self.assertFalse(book.for_sale)
        # a sold book cannot go back on sale until unmarked
        self.assertEqual(self.client_a.patch(url, {'for_sale': True}, format='json').status_code, 400)

    def test_sold_and_for_sale_together_rejected(self):
        slug = self.add_mine().json()['slug']
        url = reverse('api:mybook-detail', kwargs={'slug': slug})
        r = self.client_a.patch(url, {'is_sold': True, 'for_sale': True, 'price': '3'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_filters(self):
        self.add_mine(title='Not for sale')
        self.add_mine(title='On sale one', for_sale=True, price='4')
        url = reverse('api:mybook-list')
        r = self.client_a.get(url, {'for_sale': 'true'}).json()
        self.assertEqual([b['title'] for b in r['results']], ['On sale one'])
        r = self.client_a.get(url, {'q': 'not for'}).json()
        self.assertEqual(len(r['results']), 1)


class MarketplaceTests(MarketTestBase):
    def setUp(self):
        super().setUp()
        self.slug = self.add_mine(title='For Sale Book', for_sale=True, price='7.50').json()['slug']
        self.add_mine(title='Private Book')

    def test_market_is_public_and_shows_only_for_sale_books(self):
        r = self.anon.get(reverse('api:market-list'))
        self.assertEqual(r.status_code, 200)
        results = r.json()['results']
        self.assertEqual([b['title'] for b in results], ['For Sale Book'])
        self.assertEqual(results[0]['seller'], 'alice')

    def test_market_never_leaks_email(self):
        body = self.anon.get(reverse('api:market-list')).content.decode()
        self.assertNotIn('alice@example.com', body)
        self.assertNotIn('email', body)

    def test_sold_books_leave_the_market(self):
        url = reverse('api:mybook-detail', kwargs={'slug': self.slug})
        self.client_a.patch(url, {'is_sold': True}, format='json')
        self.assertEqual(self.anon.get(reverse('api:market-list')).json()['results'], [])
        r = self.anon.get(reverse('api:market-detail', kwargs={'slug': self.slug}))
        self.assertEqual(r.status_code, 404)

    def test_market_detail(self):
        r = self.anon.get(reverse('api:market-detail', kwargs={'slug': self.slug}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['price'], '7.50')

    def test_market_is_read_only(self):
        r = self.client_b.post(reverse('api:market-list'), {'title': 'x'}, format='json')
        self.assertEqual(r.status_code, 405)

    def test_max_price_filter(self):
        url = reverse('api:market-list')
        self.assertEqual(len(self.anon.get(url, {'max_price': '5'}).json()['results']), 0)
        self.assertEqual(len(self.anon.get(url, {'max_price': '10'}).json()['results']), 1)
        self.assertEqual(len(self.anon.get(url, {'max_price': 'abc'}).json()['results']), 1)

    def test_contact_seller_sends_email(self):
        url = reverse('api:market-contact', kwargs={'slug': self.slug})
        r = self.client_b.post(url, {'message': 'Is it still available?'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['alice@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['bob@example.com'])
        self.assertIn('Is it still available?', mail.outbox[0].body)

    def test_contact_needs_login_and_message(self):
        url = reverse('api:market-contact', kwargs={'slug': self.slug})
        self.assertEqual(self.anon.post(url, {'message': 'hi'}, format='json').status_code, 401)
        self.assertEqual(self.client_b.post(url, {}, format='json').status_code, 400)

    def test_cannot_contact_yourself(self):
        url = reverse('api:market-contact', kwargs={'slug': self.slug})
        self.assertEqual(self.client_a.post(url, {'message': 'hi'}, format='json').status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_cannot_contact_about_private_book(self):
        private = Book.objects.get(title='Private Book').slug
        url = reverse('api:market-contact', kwargs={'slug': private})
        self.assertEqual(self.client_b.post(url, {'message': 'hi'}, format='json').status_code, 404)

    def test_contact_is_rate_limited(self):
        url = reverse('api:market-contact', kwargs={'slug': self.slug})
        codes = [self.client_b.post(url, {'message': 'hi'}, format='json').status_code
                 for _ in range(11)]
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10], 429)


class WebsiteStaysPrivateTests(MarketTestBase):
    """The old HTML pages must not leak personal books."""

    def setUp(self):
        super().setUp()
        self.slug = self.add_mine(title='Alice Private').json()['slug']

    def test_home_page_hides_personal_books(self):
        r = self.client.get(reverse('my_books:index'))
        self.assertNotContains(r, 'Alice Private')

    def test_detail_page_private_for_others(self):
        url = reverse('my_books:book_detail', kwargs={'slug': self.slug})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(url).status_code, 200)


class ConstraintTests(TestCase):
    """The database itself refuses nonsense, even if the API is bypassed."""

    def setUp(self):
        self.u = make_user('zed')

    def bad(self, **kw):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Book.objects.bulk_create([Book(title='Constraint', author='A', slug=kw.pop('slug', 'c1'), **kw)])

    def test_for_sale_without_price(self):
        self.bad(library=Library.PERSONAL, for_sale=True)

    def test_negative_price(self):
        self.bad(library=Library.PERSONAL, price=-1)

    def test_official_cannot_be_sold(self):
        self.bad(library=Library.OFFICIAL, for_sale=True, price=5)

    def test_personal_cannot_have_file_links(self):
        self.bad(library=Library.PERSONAL, pdf_url='https://example.com/a.pdf')

    def test_sold_and_for_sale(self):
        self.bad(library=Library.PERSONAL, for_sale=True, is_sold=True, price=5)

class LanguageKindTests(MarketTestBase):
    """Phase 1: every book has a language and a kind (self-growth or novel)."""

    def test_books_default_to_english_self_growth(self):
        book = Book.objects.create(title='Old Book', author='X')
        self.assertEqual(book.language, 'en')
        self.assertEqual(book.kind, 'self_growth')

    def test_staff_creates_uzbek_novel_in_official_library(self):
        r = self.client_o.post(reverse('api:book-list'), {
            'title': "O'tgan kunlar", 'author': 'Abdulla Qodiriy',
            'language': 'uz', 'kind': 'novel'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['language'], 'uz')
        self.assertEqual(r.json()['kind'], 'novel')

    def test_invalid_language_is_rejected(self):
        r = self.client_o.post(reverse('api:book-list'), {
            'title': 'Some Book', 'author': 'X', 'language': 'fr'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_official_list_filters(self):
        Book.objects.create(title='Uzbek Novel', author='A', language='uz', kind='novel')
        Book.objects.create(title='English Novel', author='B', language='en', kind='novel')
        Book.objects.create(title='Growth Book', author='C')
        url = reverse('api:book-list')

        def titles(**params):
            return sorted(b['title'] for b in self.anon.get(url, params).json()['results'])

        self.assertEqual(titles(language='uz'), ['Uzbek Novel'])
        self.assertEqual(titles(kind='novel'), ['English Novel', 'Uzbek Novel'])
        self.assertEqual(titles(language='en', kind='novel'), ['English Novel'])
        self.assertEqual(len(titles(language='zz')), 3)   # a wrong value is ignored

    def test_personal_book_can_have_language_and_kind(self):
        r = self.add_mine(title='Mening romanim', language='uz', kind='novel',
                          for_sale=True, price='5')
        self.assertEqual(r.status_code, 201, r.content)
        market = self.anon.get(reverse('api:market-list'), {'language': 'uz'}).json()['results']
        self.assertEqual([b['title'] for b in market], ['Mening romanim'])
        self.assertEqual(market[0]['kind'], 'novel')
        self.assertEqual(self.anon.get(reverse('api:market-list'), {'language': 'en'}).json()['results'], [])
        mine = self.client_a.get(reverse('api:mybook-list'), {'kind': 'novel'}).json()['results']
        self.assertEqual(len(mine), 1)

class ContactSellerServiceTests(MarketTestBase):
    """Phase 2a: the shared 'email the seller' function used by API and web pages."""

    def setUp(self):
        super().setUp()
        self.slug = self.add_mine(title='Service Book', for_sale=True, price='9').json()['slug']
        self.book = Book.objects.get(slug=self.slug)

    def test_sends_email_with_reply_to(self):
        from .services import contact_seller
        contact_seller(self.book, self.bob, 'Is it available?')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['alice@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['bob@example.com'])

    def test_refuses_own_book(self):
        from .services import OwnBookError, contact_seller
        with self.assertRaises(OwnBookError):
            contact_seller(self.book, self.alice, 'hi')
        self.assertEqual(len(mail.outbox), 0)

    def test_refuses_when_seller_has_no_email(self):
        from .services import SellerHasNoEmail, contact_seller
        self.alice.email = ''
        self.alice.save()
        self.book.refresh_from_db()
        with self.assertRaises(SellerHasNoEmail):
            contact_seller(self.book, self.bob, 'hi')

    def test_books_for_sale_only_lists_unsold_personal_books(self):
        from .services import books_for_sale
        Book.objects.create(title='Official X', author='A')
        self.add_mine(title='Private Y')
        self.assertEqual([b.title for b in books_for_sale()], ['Service Book'])

class MarketPageTests(MarketTestBase):
    """Phase 2b: the public /market/ web page."""

    def setUp(self):
        super().setUp()
        self.url = reverse('my_books:market_list')
        self.add_mine(title='Alice Habits', for_sale=True, price='7.50')
        self.add_mine(title='Alice Private Notes')                          # not for sale
        self.add_mine(client=self.client_b, title='Bob Uzbek Novel',
                      language='uz', kind='novel', for_sale=True, price='3')
        sold = self.add_mine(title='Alice Sold Book', for_sale=True, price='4').json()['slug']
        self.client_a.patch(reverse('api:mybook-detail', kwargs={'slug': sold}),
                            {'is_sold': True}, format='json')
        Book.objects.create(title='Official Shelf Book', author='X')

    def test_page_is_public_and_lists_only_books_for_sale(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Alice Habits')
        self.assertContains(r, 'Bob Uzbek Novel')
        for hidden in ('Alice Private Notes', 'Alice Sold Book', 'Official Shelf Book'):
            self.assertNotContains(r, hidden)

    def test_page_shows_price_and_seller_but_never_an_email(self):
        r = self.client.get(self.url)
        self.assertContains(r, '7.50')
        self.assertContains(r, 'alice')
        self.assertNotContains(r, 'alice@example.com')
        self.assertNotContains(r, 'bob@example.com')

    def test_filters(self):
        def titles(**params):
            r = self.client.get(self.url, params)
            return sorted(b.title for b in r.context['books'])

        self.assertEqual(titles(language='uz'), ['Bob Uzbek Novel'])
        self.assertEqual(titles(kind='novel'), ['Bob Uzbek Novel'])
        self.assertEqual(titles(q='habits'), ['Alice Habits'])
        self.assertEqual(titles(max_price='5'), ['Bob Uzbek Novel'])
        self.assertEqual(len(titles(max_price='100')), 2)

    def test_wrong_filter_values_do_not_crash(self):
        for params in ({'max_price': 'abc'}, {'max_price': 'nan'}, {'max_price': 'inf'},
                       {'language': 'zz'}, {'kind': 'zz'}, {'category': 'x'}, {'page': '999'}):
            r = self.client.get(self.url, params)
            self.assertIn(r.status_code, (200, 404), params)

    def test_empty_result_says_so(self):
        r = self.client.get(self.url, {'q': 'no-such-book'})
        self.assertContains(r, 'Nothing matches these filters')

    def test_page_links_keep_the_filters(self):
        for i in range(10):
            self.add_mine(title=f'Uzbek Book {i}', language='uz', for_sale=True, price='1')
        r = self.client.get(self.url, {'language': 'uz'})
        self.assertContains(r, '?page=2&language=uz')
        r2 = self.client.get(self.url, {'language': 'uz', 'page': 2})
        self.assertEqual(r2.status_code, 200)

    def test_no_template_comment_leaks_into_the_page(self):
        # A {# comment #} must stay on ONE line, otherwise Django prints it.
        for url in (self.url, reverse('my_books:book_list')):
            r = self.client.get(url)
            self.assertNotContains(r, '{#')
            self.assertNotContains(r, '#}')

class MarketDetailTests(MarketTestBase):
    """Phase 2c: /market/<slug>/ and the "message the seller" form."""

    def setUp(self):
        super().setUp()
        self.slug = self.add_mine(title='Alice Habits', description='Great book.',
                                  for_sale=True, price='7.50').json()['slug']
        self.url = reverse('my_books:market_detail', kwargs={'slug': self.slug})

    def test_page_is_public_and_shows_price_and_seller_but_no_email(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Alice Habits')
        self.assertContains(r, '7.50')
        self.assertContains(r, 'Sold by alice')
        self.assertNotContains(r, 'alice@example.com')

    def test_visitor_is_asked_to_log_in_instead_of_seeing_the_form(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'Only registered readers can write to sellers')
        self.assertNotContains(r, 'name="message"')

    def test_market_card_links_to_this_page(self):
        r = self.client.get(reverse('my_books:market_list'))
        self.assertContains(r, f'href="{self.url}"')

    def test_not_for_sale_sold_and_official_books_are_404(self):
        private = self.add_mine(title='Private').json()['slug']
        sold = self.add_mine(title='Sold', for_sale=True, price='2').json()['slug']
        self.client_a.patch(reverse('api:mybook-detail', kwargs={'slug': sold}),
                            {'is_sold': True}, format='json')
        official = Book.objects.create(title='Official', author='X')
        for slug in (private, sold, official.slug, 'no-such-book'):
            r = self.client.get(reverse('my_books:market_detail', kwargs={'slug': slug}))
            self.assertEqual(r.status_code, 404, slug)

    def test_posting_without_login_redirects_to_login_and_sends_nothing(self):
        r = self.client.post(self.url, {'message': 'Hello'})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('my_books:login'), r['Location'])
        self.assertEqual(len(mail.outbox), 0)

    def test_logged_in_buyer_sends_a_message(self):
        self.client.force_login(self.bob)
        r = self.client.post(self.url, {'message': 'Is it still available?'}, follow=True)
        self.assertContains(r, 'Your message was sent to the seller')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['alice@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['bob@example.com'])
        self.assertIn('Is it still available?', mail.outbox[0].body)

    def test_seller_sees_no_form_and_cannot_message_themselves(self):
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get(self.url), 'name="message"')
        r = self.client.post(self.url, {'message': 'Hi me'}, follow=True)
        self.assertContains(r, 'This is your own book')
        self.assertEqual(len(mail.outbox), 0)

    def test_empty_and_too_long_messages_are_rejected(self):
        self.client.force_login(self.bob)
        for text in ('', '   ', 'x' * 1001):
            r = self.client.post(self.url, {'message': text})
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'field-error')
        self.assertEqual(len(mail.outbox), 0)

    def test_buyer_may_send_only_ten_messages_per_hour(self):
        self.client.force_login(self.bob)
        for _ in range(10):
            self.client.post(self.url, {'message': 'Hello'})
        r = self.client.post(self.url, {'message': 'Hello again'})
        self.assertContains(r, 'a lot of sellers')
        self.assertEqual(len(mail.outbox), 10)