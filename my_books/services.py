# my_books/services.py
#
# "Business rules" that more than one part of the site needs.
# Both the API (api_views.py) and the web pages (views.py) call the functions
# in this file, so the rules live in ONE place and cannot drift apart.

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Q

from .models import Book, Kind, Language, Library


def books_for_sale():
    """Personal books that their owners have put on sale and not sold yet."""
    return Book.objects.filter(
        library=Library.PERSONAL, for_sale=True, is_sold=False, status='published',
    ).select_related('added_by')

def filter_market(books, params):
    """Apply the marketplace filter boxes to `books`.

    `params` is request.GET or request.query_params. Supported:
    ?q=  ?category=<id>  ?max_price=  ?language=uz|en  ?kind=novel|self_growth
    A wrong value is ignored instead of causing an error.
    """
    query = params.get('q', '').strip()
    if query:
        books = books.filter(
            Q(title__icontains=query)
            | Q(author__icontains=query)
            | Q(description__icontains=query)
        )

    category = params.get('category', '')
    if category.isdigit():
        books = books.filter(categories__id=int(category))

    try:
        max_price = Decimal(params.get('max_price', ''))
        if max_price.is_finite():
            books = books.filter(price__lte=max_price)
    except InvalidOperation:
        pass

    if params.get('language') in Language.values:
        books = books.filter(language=params['language'])
    if params.get('kind') in Kind.values:
        books = books.filter(kind=params['kind'])
    return books

class ContactError(Exception):
    """The message to the seller cannot be sent. `detail` is a plain sentence."""

    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


class OwnBookError(ContactError):
    """You tried to contact yourself about your own book."""


class SellerHasNoEmail(ContactError):
    """The seller has no email address on their account."""


def contact_seller(book, sender, message):
    """Email the seller of `book` on behalf of `sender` (a logged-in user).

    The seller's address is never shown to the sender. The sender's address is
    put in "reply-to", so the seller can simply press Reply.
    """
    if book.added_by_id == sender.id:
        raise OwnBookError('This is your own book.')

    seller = book.added_by
    if seller is None or not seller.email:
        raise SellerHasNoEmail('The seller has no email address.')

    EmailMessage(
        subject=f'Someone is interested in "{book.title}"',
        body=(f'{sender.username} wrote about your book "{book.title}" '
              f'({book.price}):\n\n{message}'),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[seller.email],
        reply_to=[sender.email] if sender.email else None,
    ).send(fail_silently=False)