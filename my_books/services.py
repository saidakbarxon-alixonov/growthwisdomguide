# my_books/services.py
#
# "Business rules" that more than one part of the site needs.
# Both the API (api_views.py) and the web pages (views.py) call the functions
# in this file, so the rules live in ONE place and cannot drift apart.

from django.conf import settings
from django.core.mail import EmailMessage

from .models import Book, Library


def books_for_sale():
    """Personal books that their owners have put on sale and not sold yet."""
    return Book.objects.filter(
        library=Library.PERSONAL, for_sale=True, is_sold=False, status='published',
    ).select_related('added_by')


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