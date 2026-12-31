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


class CheckoutGuardTests(TestCase):
    """The cart does not offer checkout while a line is short on stock."""

    def setUp(self):
        from django.test import Client
        from books.models import Book, Category
        from cart.models import CartItem
        self.client = Client()
        cat = Category.objects.create(name='Guards')
        self.book = Book.objects.create(title='Short', author='A', price=10, category=cat, stock=5)
        self.client.post(f'/cart/add/{self.book.pk}/')
        self.item = CartItem.objects.get()

    def test_checkout_is_offered_when_every_line_fits(self):
        from django.urls import reverse
        page = self.client.get('/cart/')
        self.assertContains(page, reverse('place_order'))

    def test_checkout_is_withheld_when_a_line_is_short(self):
        from django.urls import reverse
        self.item.quantity = 9
        self.item.save()
        self.book.stock = 2
        self.book.save()
        page = self.client.get('/cart/')
        self.assertNotContains(page, reverse('place_order'))
        self.assertContains(page, 'Set the quantities above to continue')


class QuantityFieldTests(TestCase):
    """A line that is now over stock can still be corrected from its own row."""

    def setUp(self):
        from django.test import Client
        from books.models import Book, Category
        from cart.models import CartItem
        self.client = Client()
        cat = Category.objects.create(name='Field')
        self.book = Book.objects.create(title='Short', author='A', price=10, category=cat, stock=5)
        self.client.post(f'/cart/add/{self.book.pk}/')
        self.item = CartItem.objects.get()

    def test_a_short_line_is_not_blocked_by_the_number_input(self):
        self.item.quantity = 9
        self.item.save()
        self.book.stock = 2
        self.book.save()
        html = self.client.get('/cart/').content.decode()
        # A number input whose value is above its max is invalid, so the browser drops the
        # Update before the view sees it. The view answers this case itself, so no max.
        self.assertNotIn('max="2"', html)
        self.assertIn('value="9"', html)


class QuantityZeroTests(TestCase):
    """Zero is how the quantity field removes a line, and it says so."""

    def setUp(self):
        from django.test import Client
        from books.models import Book, Category
        cat = Category.objects.create(name='Zero')
        self.book = Book.objects.create(title='Dune', author='A', price=10, category=cat, stock=5)
        self.client = Client()
        self.client.post(f'/cart/add/{self.book.pk}/')

    def test_zero_removes_the_line_and_says_so(self):
        from cart.models import CartItem
        item = CartItem.objects.get()
        response = self.client.post(f'/cart/update/{item.pk}/', {'quantity': '0'}, follow=True)
        self.assertEqual(CartItem.objects.count(), 0)
        self.assertContains(response, 'removed from your cart')

class ShortTotalTests(TestCase):
    """The cart total is the money for what can actually be bought."""

    def setUp(self):
        from django.test import Client
        from books.models import Book, Category
        cat = Category.objects.create(name='Totals')
        self.here = Book.objects.create(title='Here', author='A', price=10, category=cat, stock=5)
        self.gone = Book.objects.create(title='Gone', author='B', price=20, category=cat, stock=5)
        self.client = Client()
        self.client.post(f'/cart/add/{self.here.pk}/')
        self.client.post(f'/cart/add/{self.gone.pk}/')
        self.short = __import__('cart.models', fromlist=['CartItem']).CartItem.objects.get(book=self.gone)

    def test_a_cart_that_fits_counts_every_line(self):
        page = self.client.get('/cart/')
        self.assertContains(page, 'Total: ₹30.00')
        self.assertNotContains(page, 'Total of what is in stock')

    def test_a_short_line_is_left_out_of_the_total_and_the_page_says_so(self):
        self.short.quantity = 9
        self.short.save()
        self.gone.stock = 2
        self.gone.save()
        page = self.client.get('/cart/')
        self.assertContains(page, 'Total of what is in stock: ₹10.00')
        self.assertNotContains(page, 'Total: ₹30.00')
        self.assertContains(page, 'not counted in this total')


class AddRaceTests(TestCase):
    """Two taps on a slow connection: one inserts the line, the other must count it."""

    def setUp(self):
        from django.test import Client
        from books.models import Book, Category
        self.book = Book.objects.create(title='Race', author='A', price=10, category=Category.objects.create(name='Race'), stock=5)
        self.client = Client()
        self.client.post(f'/cart/add/{self.book.pk}/')

    def test_a_second_tap_that_loses_the_insert_race_still_adds_a_copy(self):
        from unittest import mock
        from django.db import IntegrityError
        from cart.models import CartItem
        # The other tap won: the row is there. This request's insert is refused by the
        # unique constraint, and that used to reach the customer as a 500 page.
        with mock.patch.object(CartItem.objects, 'get_or_create', side_effect=IntegrityError('uniq_cart_book_session')):
            response = self.client.post(f'/cart/add/{self.book.pk}/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CartItem.objects.get().quantity, 2)


class AddIncrementRaceTests(TestCase):
    def setUp(self):
        from books.models import Book, Category
        cat = Category.objects.create(name='Fiction')
        self.book = Book.objects.create(
            title='Slow Connections', author='A. Writer', price=200, category=cat, stock=10,
        )
        self.client.post(f'/cart/add/{self.book.pk}/')

    def test_an_add_that_read_a_stale_count_does_not_lose_the_other_add(self):
        from unittest import mock
        from cart.models import CartItem
        # Two taps on a slow connection. This request read the line while it held 1, and
        # the other tap has already taken it to 2. Writing 1+1 back would leave the
        # customer with one copy for two taps; the increment has to land in the database.
        stale = CartItem.objects.get()
        CartItem.objects.filter(pk=stale.pk).update(quantity=2)
        with mock.patch.object(CartItem.objects, 'get_or_create', return_value=(stale, False)):
            response = self.client.post(f'/cart/add/{self.book.pk}/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(CartItem.objects.get().quantity, 3)

    def test_the_increment_still_stops_at_the_stock(self):
        from cart.models import CartItem
        CartItem.objects.filter(pk=CartItem.objects.get().pk).update(quantity=10)
        self.client.post(f'/cart/add/{self.book.pk}/')
        self.assertEqual(CartItem.objects.get().quantity, 10)
