# my_books/api_urls.py
from django.urls import path

from . import api_views

app_name = 'api'

urlpatterns = [
    path('', api_views.api_root, name='root'),
    path('books/', api_views.BookListCreate.as_view(), name='book-list'),
    path('books/<slug:slug>/', api_views.BookDetail.as_view(), name='book-detail'),
    path('categories/', api_views.CategoryList.as_view(), name='category-list'),
    # my private library
    path('my-books/', api_views.MyBookListCreate.as_view(), name='mybook-list'),
    path('my-books/<slug:slug>/', api_views.MyBookDetail.as_view(), name='mybook-detail'),
    # marketplace
    path('market/', api_views.MarketList.as_view(), name='market-list'),
    path('market/<slug:slug>/', api_views.MarketDetail.as_view(), name='market-detail'),
    path('market/<slug:slug>/contact/', api_views.ContactSeller.as_view(), name='market-contact'),
]
