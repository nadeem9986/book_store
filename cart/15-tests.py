from django.test import TestCase

# Create your tests here.


class UpdateQuantityValidationTests(TestCase):
    """Regression tests: non-numeric quantities are rejected, not a 500."""

    def setUp(self):
        from books.models import Book, Category
        from cart.models import CartItem
        cat = Category.objects.create(name='Fiction')
        self.book = Book.objects.create(title='T', author='A', price=10, category=cat, stock=10)
        session = self.client.session
        session.save()
        self.item = CartItem.objects.create(book=self.book, quantity=2, session_key=session.session_key)

    def test_non_numeric_quantity_does_not_crash(self):
        response = self.client.post(f'/cart/update/{self.item.id}/', {'quantity': 'abc'})
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 2)

    def test_zero_quantity_removes_item(self):
        from cart.models import CartItem
        self.client.post(f'/cart/update/{self.item.id}/', {'quantity': '0'})
        self.assertFalse(CartItem.objects.filter(pk=self.item.pk).exists())


class CartActionsRequirePostTests(TestCase):
    """Regression tests: add/remove change state, so GET must not perform them."""

    def setUp(self):
        from books.models import Book, Category
        from cart.models import CartItem
        cat = Category.objects.create(name='Fiction')
        self.book = Book.objects.create(title='T', author='A', price=10, category=cat, stock=10)
        session = self.client.session
        session.save()
        self.session_key = session.session_key
        self.item = CartItem.objects.create(book=self.book, quantity=1, session_key=self.session_key)

    def test_get_add_to_cart_does_not_create_item(self):
        from cart.models import CartItem
        response = self.client.get(f'/cart/add/{self.book.id}/')
        self.assertEqual(response.status_code, 405)
        self.assertEqual(CartItem.objects.filter(session_key=self.session_key).count(), 1)

    def test_post_add_to_cart_adds_item(self):
        from cart.models import CartItem
        response = self.client.post(f'/cart/add/{self.book.id}/')
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 2)  # existing line merges, +1

    def test_get_remove_keeps_item(self):
        from cart.models import CartItem
        response = self.client.get(f'/cart/remove/{self.item.id}/')
        self.assertEqual(response.status_code, 405)
        self.assertTrue(CartItem.objects.filter(pk=self.item.pk).exists())

    def test_post_remove_deletes_item(self):
        from cart.models import CartItem
        response = self.client.post(f'/cart/remove/{self.item.id}/')
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CartItem.objects.filter(pk=self.item.pk).exists())


class CartStockEnforcementTests(TestCase):
    """Regression tests: the cart never holds more than the available stock."""

    def setUp(self):
        from books.models import Book, Category
        cat = Category.objects.create(name='Fiction')
        self.book = Book.objects.create(title='T', author='A', price=10, category=cat, stock=2)
        session = self.client.session
        session.save()
        self.session_key = session.session_key

    def test_add_stops_at_stock(self):
        from cart.models import CartItem
        for _ in range(3):
            self.client.post(f'/cart/add/{self.book.id}/')
        item = CartItem.objects.get(session_key=self.session_key)
        self.assertEqual(item.quantity, 2)

    def test_add_out_of_stock_creates_nothing(self):
        from cart.models import CartItem
        self.book.stock = 0
        self.book.save()
        self.client.post(f'/cart/add/{self.book.id}/')
        self.assertFalse(CartItem.objects.filter(session_key=self.session_key).exists())

    def test_update_caps_at_stock(self):
        from cart.models import CartItem
        item = CartItem.objects.create(book=self.book, quantity=1, session_key=self.session_key)
        self.client.post(f'/cart/update/{item.id}/', {'quantity': '10'})
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

    def test_update_within_stock_applies(self):
        from cart.models import CartItem
        item = CartItem.objects.create(book=self.book, quantity=1, session_key=self.session_key)
        self.client.post(f'/cart/update/{item.id}/', {'quantity': '2'})
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)


class CartDuplicateLineTests(TestCase):
    """Regression: one cart line per book, even if the add button is pressed twice."""

    def setUp(self):
        from books.models import Book, Category
        cat = Category.objects.create(name='Fiction')
        self.book = Book.objects.create(title='D', author='A', price=10, category=cat, stock=5)
        session = self.client.session
        session.save()
        self.session_key = session.session_key

    def test_adding_the_same_book_twice_keeps_one_line(self):
        from cart.models import CartItem
        self.client.post(f'/cart/add/{self.book.id}/')
        self.client.post(f'/cart/add/{self.book.id}/')
        lines = CartItem.objects.filter(session_key=self.session_key, book=self.book)
        self.assertEqual(lines.count(), 1)
        self.assertEqual(lines.first().quantity, 2)

    def test_the_database_rejects_a_second_line_for_the_same_book(self):
        from django.db import IntegrityError, transaction
        from cart.models import CartItem
        CartItem.objects.create(book=self.book, quantity=1, session_key=self.session_key)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CartItem.objects.create(book=self.book, quantity=1, session_key=self.session_key)
