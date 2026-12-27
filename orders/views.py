from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import DatabaseError, transaction
from django.db.models import F
from books.models import Book
from .models import Order, OrderItem
from .forms import OrderForm
from cart.models import CartItem
from cart.views import get_session_key


class EmptyCartError(Exception):
    """Raised when the cart is emptied in another tab while checkout is open."""


class InsufficientStockError(Exception):
    """Raised when a cart line asks for more than the book has in stock."""

    def __init__(self, book):
        self.book = book
        super().__init__(f'Not enough stock for "{book.title}".')


def place_order(request):
    session_key = get_session_key(request)
    cart_items = CartItem.objects.filter(session_key=session_key)
    
    if not cart_items:
        messages.warning(request, 'Your cart is empty!')
        return redirect('view_cart')

    # A line asking for more copies than the book has cannot become an order. Say so on
    # the cart page, where the quantity can be changed, instead of showing a checkout
    # whose total is for copies that are not there.
    short = [item for item in cart_items if item.quantity > item.book.stock]
    if short:
        messages.warning(
            request,
            'Stock changed since you added these. Update your cart before checking out: '
            + ', '.join('"%s" (%d left)' % (item.book.title, item.book.stock) for item in short)
            + '.'
        )
        return redirect('view_cart')

    total = sum(item.get_total_price() for item in cart_items)
    
    if request.method == 'POST':
        form = OrderForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # The amount is added up from the lines this order actually gets, inside
                    # the transaction that writes them. The total shown above was read before
                    # the form was submitted, and a second tab (or an admin) can change the
                    # cart or a price in between - the order used to keep the older number.
                    order = form.save(commit=False)
                    order.session_key = session_key
                    order.total_amount = Decimal('0')
                    order.save()

                    amount = Decimal('0')
                    lines = 0
                    for cart_item in CartItem.objects.filter(session_key=session_key):
                        updated = Book.objects.filter(
                            pk=cart_item.book.pk,
                            stock__gte=cart_item.quantity,
                        ).update(stock=F('stock') - cart_item.quantity)
                        if not updated:
                            raise InsufficientStockError(cart_item.book)
                        price = cart_item.book.price
                        OrderItem.objects.create(
                            order=order,
                            book=cart_item.book,
                            quantity=cart_item.quantity,
                            price=price
                        )
                        amount += price * cart_item.quantity
                        lines += 1

                    if not lines:
                        raise EmptyCartError()
                    order.total_amount = amount
                    order.save(update_fields=['total_amount'])

                    # Clear cart
                    CartItem.objects.filter(session_key=session_key).delete()
            except EmptyCartError:
                messages.warning(request, 'Your cart is empty!')
                return redirect('view_cart')
            except InsufficientStockError as exc:
                messages.error(
                    request,
                    f'Sorry, "{exc.book.title}" does not have enough stock '
                    'for that quantity. Please update your cart.'
                )
                return redirect('view_cart')
            except DatabaseError:
                messages.error(
                    request,
                    'Something went wrong while placing your order. '
                    'Your cart is unchanged - please try again.'
                )
                return redirect('view_cart')

            messages.success(request, 'Order placed successfully!')
            return redirect('order_confirmation', order_id=order.id)
    else:
        form = OrderForm()
    
    return render(request, 'place_order.html', {'form': form, 'cart_items': cart_items, 'total': total})


def my_orders(request):
    # The confirmation page is the only place an order used to exist for the customer:
    # closing the tab lost it, and there was no way back to what was bought or paid.
    # The list is the same session's orders, newest first.
    session_key = get_session_key(request)
    orders = Order.objects.filter(session_key=session_key).prefetch_related('items__book')
    return render(request, 'order_list.html', {'orders': orders})


def order_confirmation(request, order_id):
    session_key = get_session_key(request)
    order = get_object_or_404(Order, pk=order_id, session_key=session_key)
    return render(request, 'order_confirmation.html', {'order': order})
