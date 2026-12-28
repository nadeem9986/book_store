from django.db import models
from books.models import Book


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('delivered', 'Delivered'),
    ]
    
    customer_name = models.CharField(max_length=100)
    customer_email = models.EmailField()
    # The form accepts a number with spaces, dashes, dots or brackets up to 20 characters,
    # so the column has to hold one: "+91 (98765) 43210" was refused for being 17.
    customer_phone = models.CharField(max_length=20)
    address = models.TextField()
    session_key = models.CharField(max_length=40, blank=True, default='', db_index=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Order #{self.id} - {self.customer_name}"
    
    class Meta:
        ordering = ['-created_at']


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    # A book that appears in an order cannot be deleted: deleting it used to take the
    # order's lines with it, so a past order stopped adding up to its own total and
    # the customer's history lost what they bought. Set the stock to 0 to stop selling.
    book = models.ForeignKey(Book, on_delete=models.PROTECT)
    quantity = models.IntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    
    def __str__(self):
        return f"{self.book.title} x {self.quantity}"
    
    def get_total_price(self):
        return self.price * self.quantity
