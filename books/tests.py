from django.db import IntegrityError, transaction
from django.test import TestCase


class CategoryNameTests(TestCase):
    """One name, one category: two "Fiction" rows split the catalogue in two."""

    def test_the_same_name_cannot_be_saved_twice(self):
        from books.models import Category
        Category.objects.create(name='Fiction')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Category.objects.create(name='Fiction')

    def test_a_different_name_is_fine(self):
        from books.models import Category
        Category.objects.create(name='Fiction')
        Category.objects.create(name='Poetry')
        self.assertEqual(Category.objects.count(), 2)
