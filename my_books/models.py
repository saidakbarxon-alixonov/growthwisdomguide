from django.db import models
from django.utils.text import slugify
from django.urls import reverse
from django.contrib.auth.models import User

# Create your models here.

class PublishedManager(models.Manager):
    """`Book.published` is the PUBLIC library: published AND official.

    Personal books (a user's own shelf) are never part of it, so every page
    that uses Book.published stays free of private books automatically.
    """

    def get_queryset(self):

        return super().get_queryset().filter(status='published', library='official')


class Categories(models.Model):

    name = models.CharField(
        max_length=100, unique=True)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        # The page that lists every book in this category.
        return reverse("my_books:category_detail", kwargs={"pk": self.pk})

    class Meta:
        verbose_name_plural = "Categories"

class Status(models.TextChoices):

    DRAFT = 'draft', 'Draft'
    PUBLISHED = 'published', 'Published'

class Language(models.TextChoices):
    ENGLISH = 'en', 'English'
    UZBEK = 'uz', 'Uzbek'


class Kind(models.TextChoices):
    SELF_GROWTH = 'self_growth', 'Self-growth'
    NOVEL = 'novel', 'Novel'

class Library(models.TextChoices):

    OFFICIAL = 'official', 'Official library'   # added by the site owner / staff
    PERSONAL = 'personal', 'Personal library'   # a user's own books at home


class Book(models.Model):

    slug = models.SlugField(
        max_length=100, unique=True, blank=True, help_text="e.g. atomic-habits")
    title = models.CharField(
        max_length=200)
    author = models.CharField(
        max_length=200)
    description = models.TextField(
        blank=True)
    categories = models.ManyToManyField(
        Categories, related_name="books", blank=True)

    added_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="added_books")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PUBLISHED, db_index=True)

    # Which library the book belongs to. The default keeps every book that
    # already exists in the official library, so nothing changes for them.
    library = models.CharField(
        max_length=10, choices=Library.choices, default=Library.OFFICIAL, db_index=True)

    # What the book is written in, and what sort of book it is. These make the
    # "Uzbek novels" and "English novels" shelves possible. Existing books
    # become English self-growth books, which is what they are.
    language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.ENGLISH, db_index=True)
    kind = models.CharField(
        max_length=12, choices=Kind.choices, default=Kind.SELF_GROWTH, db_index=True)

    # Official library only: links to the book as a PDF / audiobook on a site
    # that is allowed to share it. We store LINKS, never the files themselves.
    pdf_url = models.URLField(blank=True)
    audio_url = models.URLField(blank=True)

    # Personal library only: put a book you own on the marketplace.
    for_sale = models.BooleanField(default=False, db_index=True)
    price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Price in your local currency. Needed when the book is for sale.")
    is_sold = models.BooleanField(default=False)
    created = models.DateTimeField(
        auto_now_add=True)
    updated = models.DateTimeField(
        auto_now=True)

    objects = models.Manager()
    published = PublishedManager()


    class Meta:
        verbose_name_plural = "Books"
        # The database itself refuses impossible combinations, even if some
        # future code forgets to check them.
        constraints = [
            models.CheckConstraint(
                # "price__isnull=False" is on purpose: in SQL, NULL > 0 is not
                # false but "unknown", and a CHECK lets "unknown" through.
                condition=models.Q(for_sale=False) | (
                    models.Q(price__isnull=False) & models.Q(price__gt=0)),
                name='book_for_sale_needs_a_price',
                violation_error_message='A book for sale needs a price greater than 0.'),
            models.CheckConstraint(
                condition=models.Q(price__isnull=True) | models.Q(price__gte=0),
                name='book_price_not_negative',
                violation_error_message='The price cannot be negative.'),
            models.CheckConstraint(
                condition=models.Q(library='personal') | (
                    models.Q(for_sale=False) & models.Q(is_sold=False)),
                name='book_only_personal_can_be_sold',
                violation_error_message='Only books in a personal library can be sold.'),
            models.CheckConstraint(
                condition=models.Q(library='official') | (
                    models.Q(pdf_url='') & models.Q(audio_url='')),
                name='book_only_official_has_files',
                violation_error_message='Only official library books can have PDF/audio links.'),
            models.CheckConstraint(
                condition=models.Q(is_sold=False) | models.Q(for_sale=False),
                name='book_sold_is_not_for_sale',
                violation_error_message='A sold book cannot be for sale.'),
        ]


    def save(self, *args, **kwargs):

        if not self.slug:
            base_slug = slugify(self.title)[:90]
            slug = base_slug

            counter = 1

            while Book.objects.filter(
                    slug=slug
            ).exists():

                slug = f'{base_slug}-{counter}'
                counter += 1

            self.slug = slug

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} by {self.author}"

    def get_absolute_url(self):
        return reverse("my_books:book_detail", kwargs={"slug": self.slug})

    def get_market_url(self):
        # The marketplace page of a book that is on sale.
        return reverse("my_books:market_detail", kwargs={"slug": self.slug})

    @property
    def primary_category(self):
        """The first category of the book (or None). Used to pick the card colour.

        Uses .all() so it reuses the categories the view already loaded
        with prefetch_related, instead of asking the database again.
        """
        categories = list(self.categories.all())
        return categories[0] if categories else None

    @property
    def primary_category_id(self):
        category = self.primary_category
        return category.id if category else None


class Comment(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="comments")
    name = models.CharField(max_length=200)
    email = models.EmailField()
    body = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ('created',)

    def __str__(self):
        return f"Comment by {self.name} on {self.book}"

