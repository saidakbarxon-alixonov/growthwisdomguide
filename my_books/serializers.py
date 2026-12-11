# my_books/serializers.py
#
# A serializer is the "translator" of an API:
#     Book object (Python)  <-->  JSON (text that travels over the internet)
#
# It also checks incoming JSON, the same way your BookForm checks a form.
#
# There is one serializer per "view" of a book, because each audience should
# see (and be allowed to send) different things:
#
#     BookSerializer          official library    (title, author, PDF / audio links ...)
#     PersonalBookSerializer  my own library      (the same + price, for_sale, is_sold)
#     MarketBookSerializer    marketplace         (read only: what a buyer needs to see)
from decimal import Decimal

from rest_framework import serializers

from .models import Book, Categories


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Categories
        fields = ['id', 'name']


def check_web_link(value):
    """A link must be a normal web address (no ftp:, javascript: ...)."""
    if value and not value.lower().startswith(('http://', 'https://')):
        raise serializers.ValidationError('Use a web link that starts with http:// or https://')
    return value


class BookSerializer(serializers.ModelSerializer):
    # What the client SENDS: a list of category ids, e.g. "categories": [1, 3]
    categories = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Categories.objects.all(),
        required=False,
    )
    # What the client GETS BACK as a bonus: the names, e.g. ["Habits", "Health"]
    # (read_only = it is only for output, the client cannot send it)
    category_names = serializers.StringRelatedField(
        source='categories', many=True, read_only=True,
    )
    # Show the username of whoever added the book instead of a bare id.
    # (default=None -> a book added in the admin shows "added_by": null)
    added_by = serializers.CharField(
        source='added_by.username', read_only=True, default=None)

    class Meta:
        model = Book
        fields = [
            'id', 'slug', 'title', 'author', 'description',
            'categories', 'category_names',
            'language', 'kind',
            'pdf_url', 'audio_url',
            'added_by', 'status', 'created', 'updated',
        ]
        # The server decides these, the client may not change them.
        read_only_fields = ['id', 'slug', 'status', 'created', 'updated']

    # Same rule as clean_title() in your BookForm.
    def validate_title(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError(
                "Title is too short. Use at least 3 characters.")
        return value

    def validate_pdf_url(self, value):
        return check_web_link(value)

    def validate_audio_url(self, value):
        return check_web_link(value)

    def validate(self, attrs):
        # Links to files are a power: only staff may set them, so the public
        # library cannot become a place where anyone posts links.
        user = self.context['request'].user
        if ('pdf_url' in attrs or 'audio_url' in attrs) and not user.is_staff:
            if attrs.get('pdf_url') or attrs.get('audio_url'):
                raise serializers.ValidationError(
                    {'pdf_url': 'Only staff can add PDF or audio links.'})
        return attrs


class PersonalBookSerializer(serializers.ModelSerializer):
    """A book in MY library. I can also decide to sell it."""

    categories = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Categories.objects.all(), required=False)
    category_names = serializers.StringRelatedField(
        source='categories', many=True, read_only=True)

    class Meta:
        model = Book
        fields = [
            'id', 'slug', 'title', 'author', 'description',
            'categories', 'category_names',
            'language', 'kind',
            'for_sale', 'price', 'is_sold',
            'created', 'updated',
        ]
        read_only_fields = ['id', 'slug', 'created', 'updated']
        extra_kwargs = {'price': {'min_value': Decimal('0')}}

    def validate_title(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError(
                "Title is too short. Use at least 3 characters.")
        return value

    def validate(self, attrs):
        # On a PATCH the client sends only some fields, so for every field we
        # look at "what will the book look like after this request?".
        book = self.instance

        def after(name, default):
            if name in attrs:
                return attrs[name]
            return getattr(book, name) if book else default

        if attrs.get('is_sold') and attrs.get('for_sale'):
            raise serializers.ValidationError(
                {'for_sale': 'A book cannot be sold and for sale at the same time.'})

        if attrs.get('is_sold'):
            attrs['for_sale'] = False       # a sold book leaves the marketplace
        elif attrs.get('for_sale') and after('is_sold', False):
            raise serializers.ValidationError(
                {'for_sale': 'This book is marked as sold. Unmark it as sold first.'})

        price = after('price', None)
        if after('for_sale', False) and not (price is not None and price > 0):
            raise serializers.ValidationError(
                {'price': 'Set a price greater than 0 to put this book on sale.'})
        return attrs


class MarketBookSerializer(serializers.ModelSerializer):
    """What a BUYER sees. Read only, and it never contains the seller's email."""

    category_names = serializers.StringRelatedField(
        source='categories', many=True, read_only=True)
    seller = serializers.CharField(
        source='added_by.username', read_only=True, default=None)

    class Meta:
        model = Book
        fields = [
            'id', 'slug', 'title', 'author', 'description',
             'category_names', 'language', 'kind', 'price', 'seller', 'created',
        ]
        read_only_fields = fields


class ContactSellerSerializer(serializers.Serializer):
    message = serializers.CharField(
        max_length=1000, help_text='Your message to the seller (max 1000 characters).')
