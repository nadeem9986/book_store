from django.db import IntegrityError
from django.db.models import F
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.views.decorators.http import require_POST
from .models import CartItem
from books.models import Book


# A shelf with one copy left is not "1 copies". The message names the number the
# customer can actually buy, so the count reads like a sentence.
def copies(count):
    return f'{count} copy' if count == 1 else f'{count} copies'


def get_session_key(request):
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key


def view_cart(request):
    session_key = get_session_key(request)
    cart_items = list(CartItem.objects.filter(session_key=session_key))
    # The total counts only what can actually be bought. A short line stays in the cart with
    # its own warning, but a total that includes copies the shop cannot supply is a number
    # for goods that are not there, and it is the number the customer would read as the bill.
    total = sum(item.get_total_price() for item in cart_items if item.quantity <= item.book.stock)
    # Stock can drop after a line is added. The cart used to quote a total for copies
    # that no longer exist and let the customer find out only when the order was
    # refused, so the lines that are now short are named here.
    short = [item for item in cart_items if item.quantity > item.book.stock]
    return render(request, 'cart.html', {'cart_items': cart_items, 'total': total, 'short': short})


@require_POST
def add_to_cart(request, book_id):
    book = get_object_or_404(Book, pk=book_id)
    session_key = get_session_key(request)
    
    if book.stock < 1:
        messages.error(request, f'Sorry, "{book.title}" is out of stock.')
        return redirect('view_cart')

    # Check if book already in cart
    # Two taps on a slow connection both find no line and both insert; the unique constraint
    # on (book, session_key) then refuses the second insert, and the customer got a 500 page
    # instead of the copy. Losing that race means the line exists now, so it is read back and
    # counted like any other add.
    try:
        cart_item, created = CartItem.objects.get_or_create(
            book=book,
            session_key=session_key,
            defaults={'quantity': 1}
        )
    except IntegrityError:
        cart_item = CartItem.objects.get(book=book, session_key=session_key)
        created = False

    if not created:
        if cart_item.quantity >= book.stock:
            messages.warning(
                request,
                f'Only {copies(book.stock)} of "{book.title}" available.'
            )
            return redirect('view_cart')
        # Two taps on a slow connection read the same count and both save count+1, so one
        # of the copies is lost. The increment happens in the database instead, and only
        # while the shelf still has one to give.
        updated = CartItem.objects.filter(
            pk=cart_item.pk,
            quantity__lt=book.stock,
        ).update(quantity=F('quantity') + 1)
        if not updated:
            messages.warning(
                request,
                f'Only {copies(book.stock)} of "{book.title}" available.'
            )
            return redirect('view_cart')

    messages.success(request, f'{book.title} added to cart!')
    return redirect('view_cart')


@require_POST
def remove_from_cart(request, item_id):
    session_key = get_session_key(request)
    cart_item = get_object_or_404(CartItem, pk=item_id, session_key=session_key)
    cart_item.delete()
    messages.success(request, 'Item removed from cart!')
    return redirect('view_cart')


def update_quantity(request, item_id):
    if request.method == 'POST':
        session_key = get_session_key(request)
        cart_item = get_object_or_404(CartItem, pk=item_id, session_key=session_key)
        try:
            quantity = int(request.POST.get('quantity', 1))
        except (TypeError, ValueError):
            messages.error(request, 'Invalid quantity.')
            return redirect('view_cart')
        
        if quantity > 0:
            stock = cart_item.book.stock
            if stock < 1:
                cart_item.delete()
                messages.error(
                    request,
                    f'"{cart_item.book.title}" is out of stock and was '
                    'removed from your cart.'
                )
            elif quantity > stock:
                cart_item.quantity = stock
                cart_item.save()
                messages.warning(
                    request,
                    f'Only {copies(stock)} of "{cart_item.book.title}" '
                    f'available. Quantity set to {stock}.'
                )
            else:
                cart_item.quantity = quantity
                cart_item.save()
        else:
            # Setting the quantity to zero is how the field removes a line. The line
            # used to disappear with nothing said, which reads like a lost click.
            title = cart_item.book.title
            cart_item.delete()
            messages.success(request, f'"{title}" removed from your cart.')

    return redirect('view_cart')
