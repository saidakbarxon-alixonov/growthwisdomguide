# my_books/api_views.py
#
# Your normal views return HTML pages (render(...)).
# API views return DATA (JSON) and use HTTP status codes to say what happened.
#
#   GET     read          200 OK
#   POST    create        201 Created
#   PUT     replace all   200 OK
#   PATCH   change a bit  200 OK
#   DELETE  remove        204 No Content

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Q
from rest_framework import generics, status
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.reverse import reverse

from .models import Book, Categories, Kind, Language, Library
from .permissions import IsOwnerOrStaffOrReadOnly, IsStaffOrReadOnly
from .serializers import (
    BookSerializer, CategorySerializer, ContactSellerSerializer,
    MarketBookSerializer, PersonalBookSerializer,
)
from .views import with_categories   # reuse the helper from your website views

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

def filter_language_kind(books, params):
    """?language=uz and ?kind=novel (ignored when the value is not valid)."""
    if params.get('language') in Language.values:
        books = books.filter(language=params['language'])
    if params.get('kind') in Kind.values:
        books = books.filter(kind=params['kind'])
    return books

# --- 1. A function-based API view (DRF tutorial, part 2) -----------------

@extend_schema(summary='API root', responses=OpenApiTypes.OBJECT)
@api_view(['GET'])
def api_root(request, format=None):
    """The front door of the API: links to everything else."""
    return Response({
        'books': reverse('api:book-list', request=request, format=format),
        'categories': reverse('api:category-list', request=request, format=format),
        'my_books': reverse('api:mybook-list', request=request, format=format),
        'market': reverse('api:market-list', request=request, format=format),
        'register': reverse('accounts:register', request=request, format=format),
        'login': reverse('accounts:login', request=request, format=format),
    })


@extend_schema_view(
    get=extend_schema(
        summary='List books',
        description='Official library: published books, newest first. Includes pdf_url and audio_url when the owner added them.',
        tags=['Official library'],
        parameters=[
            OpenApiParameter('q', str, description='Search in title, author and description'),
            OpenApiParameter('category', int, description='Only books in this category id'),
            OpenApiParameter('language', str, enum=['uz', 'en'], description='Only books in this language'),
            OpenApiParameter('kind', str, enum=['self_growth', 'novel'], description='Only this kind of book'),
        ],
    ),
    post=extend_schema(
        summary='Create a book',
        description='Staff only (the owner curates the official library). Regular users add books to their own library with /api/my-books/.',
        tags=['Official library'],
    ),
)

# --- 2. Class-based API views (DRF tutorial, part 3) ----------------------
# ListCreateAPIView already knows how to do
#     GET  /api/books/   -> list
#     POST /api/books/   -> create
class BookListCreate(generics.ListCreateAPIView):
    serializer_class = BookSerializer
    permission_classes = [IsStaffOrReadOnly]   # read: anyone, write: staff only

    def get_queryset(self):
        books = with_categories(Book.published).order_by('-created')

        # /api/books/?q=habits   (the same search as your website)
        query = self.request.query_params.get('q', '').strip()
        if query:
            books = books.filter(
                Q(title__icontains=query)
                | Q(author__icontains=query)
                | Q(description__icontains=query)
            )

        # /api/books/?category=3   (only books in category 3)
        category = self.request.query_params.get('category', '')
        if category.isdigit():
            books = books.filter(categories__id=int(category))
        return filter_language_kind(books, self.request.query_params)

    def perform_create(self, serializer):
        # The client never sends "added_by", the server knows who is logged in.
        serializer.save(added_by=self.request.user)

@extend_schema_view(
    get=extend_schema(summary='Get one book', tags=['Official library']),
    put=extend_schema(summary='Replace a book', tags=['Official library'], description='Owner or staff only. Send every required field.'),
    patch=extend_schema(summary='Change a book', tags=['Official library'], description='Owner or staff only. Send only the fields to change.'),
    delete=extend_schema(summary='Delete a book', tags=['Official library'], description='Owner or staff only.'),
)

# RetrieveUpdateDestroyAPIView does
#     GET /api/books/<slug>/      -> one book
#     PUT / PATCH                 -> update
#     DELETE                      -> delete
class BookDetail(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = BookSerializer
    permission_classes = [IsAuthenticatedOrReadOnly, IsOwnerOrStaffOrReadOnly]
    lookup_field = 'slug'     # find the book by slug, like your website URLs do

    def get_queryset(self):
        return with_categories(Book.published.select_related('added_by') )

@extend_schema_view(get=extend_schema(summary='List categories', tags=['Official library']),)
class CategoryList(generics.ListAPIView):
    queryset = Categories.objects.order_by('name')
    serializer_class = CategorySerializer
    pagination_class = None   # only a few categories, no need for pages



# --- 3. My personal library (private, per user) --------------------------
# Every user sees ONLY their own books here, even if they know another
# user's slug. For others the book simply "does not exist" (404).

def personal_books(user):
    return with_categories(
        Book.objects.filter(library=Library.PERSONAL, added_by=user)
    )


@extend_schema_view(
    get=extend_schema(
        summary='List my books',
        description='Only your own books. Filter with ?for_sale=true, ?is_sold=true or ?q=text.',
        tags=['My library'],
        parameters=[
            OpenApiParameter('q', str, description='Search in title, author and description'),
            OpenApiParameter('for_sale', bool, description='Only books you put on sale'),
            OpenApiParameter('is_sold', bool, description='Only books you marked as sold'),
            OpenApiParameter('language', str, enum=['uz', 'en'], description='Only books in this language'),
            OpenApiParameter('kind', str, enum=['self_growth', 'novel'], description='Only this kind of book'),
        ],
    ),
    post=extend_schema(
        summary='Add a book to my library',
        description='Private by default. Set for_sale=true and a price to list it in the marketplace.',
        tags=['My library'],
    ),
)
class MyBookListCreate(generics.ListCreateAPIView):
    serializer_class = PersonalBookSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Book.objects.none()
        books = personal_books(self.request.user).order_by('-created')
        params = self.request.query_params
        query = params.get('q', '').strip()
        if query:
            books = books.filter(
                Q(title__icontains=query) | Q(author__icontains=query)
                | Q(description__icontains=query))
        for flag in ('for_sale', 'is_sold'):
            value = params.get(flag, '').lower()
            if value in ('true', '1'):
                books = books.filter(**{flag: True})
            elif value in ('false', '0'):
                books = books.filter(**{flag: False})
        return filter_language_kind(books, params)

    def perform_create(self, serializer):
        serializer.save(added_by=self.request.user, library=Library.PERSONAL,
                        status='published')


@extend_schema_view(
    get=extend_schema(summary='Get one of my books', tags=['My library']),
    put=extend_schema(summary='Replace one of my books', tags=['My library']),
    patch=extend_schema(
        summary='Change one of my books',
        description='Send only the fields to change, e.g. {"for_sale": true, "price": "12.50"} '
                    'or {"is_sold": true}.',
        tags=['My library']),
    delete=extend_schema(summary='Delete one of my books', tags=['My library']),
)
class MyBookDetail(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PersonalBookSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = 'slug'

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Book.objects.none()
        return personal_books(self.request.user)


# --- 4. Marketplace: personal books that their owners put on sale --------

def market_books():
    return with_categories(
        Book.objects.filter(
            library=Library.PERSONAL, for_sale=True, is_sold=False,
            status='published',
        ).select_related('added_by')
    )


@extend_schema_view(
    get=extend_schema(
        summary='Browse books for sale',
        description='Public. Shows only books their owners put on sale and have not sold yet.',
        tags=['Marketplace'],
        parameters=[
            OpenApiParameter('q', str, description='Search in title, author and description'),
            OpenApiParameter('category', int, description='Only books in this category id'),
            OpenApiParameter('max_price', float, description='Only books up to this price'),
        ],
    ),
)
class MarketList(generics.ListAPIView):
    serializer_class = MarketBookSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        books = market_books().order_by('-created')
        params = self.request.query_params
        query = params.get('q', '').strip()
        if query:
            books = books.filter(
                Q(title__icontains=query) | Q(author__icontains=query)
                | Q(description__icontains=query))
        category = params.get('category', '')
        if category.isdigit():
            books = books.filter(categories__id=int(category))
        try:
            books = books.filter(price__lte=Decimal(params['max_price']))
        except (KeyError, InvalidOperation):
            pass
        return filter_language_kind(books, params)


@extend_schema_view(get=extend_schema(summary='One book for sale', tags=['Marketplace']))
class MarketDetail(generics.RetrieveAPIView):
    serializer_class = MarketBookSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    lookup_field = 'slug'

    def get_queryset(self):
        return market_books()


class ContactThrottle(UserRateThrottle):
    """A person may contact sellers only a few times per hour (stops spam)."""
    scope = 'contact'
    rate = '10/hour'


@extend_schema(
    summary='Contact the seller',
    description='Needs a token. The seller receives your message by email with your '
                'address as reply-to. Their email is never shown to you.',
    tags=['Marketplace'],
    request=ContactSellerSerializer,
    responses={200: OpenApiTypes.OBJECT},
)
class ContactSeller(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ContactThrottle]

    def post(self, request, slug):
        book = get_object_or_404(market_books(), slug=slug)
        if book.added_by_id == request.user.id:
            return Response({'detail': 'This is your own book.'},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = ContactSellerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        seller = book.added_by
        if seller is None or not seller.email:
            return Response({'detail': 'The seller has no email address.'},
                            status=status.HTTP_409_CONFLICT)

        EmailMessage(
            subject=f'Someone is interested in "{book.title}"',
            body=(f'{request.user.username} wrote about your book "{book.title}" '
                  f'({book.price}):\n\n{serializer.validated_data["message"]}'),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[seller.email],
            reply_to=[request.user.email] if request.user.email else None,
        ).send(fail_silently=False)
        return Response({'detail': 'Message sent to the seller.'})
