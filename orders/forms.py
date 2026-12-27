import re

from django import forms
from .models import Order

# A delivery needs a number someone can dial: digits, with spaces, dashes, dots,
# brackets and a leading + allowed, and 7 to 15 digits of it. Anything else used to
# be saved as typed, so "call me" or "n/a" reached the shop as the phone number.
PHONE_SHAPE = re.compile(r'^\+?[0-9 ()\.\-]{7,20}$')


class OrderForm(forms.ModelForm):
    def clean_customer_phone(self):
        phone = (self.cleaned_data.get('customer_phone') or '').strip()
        digits = re.sub(r'\D', '', phone)
        if not PHONE_SHAPE.match(phone) or not 7 <= len(digits) <= 15:
            raise forms.ValidationError(
                'Enter a phone number the delivery can be arranged on, for example +91 98765 43210.'
            )
        return phone

    class Meta:
        model = Order
        fields = ['customer_name', 'customer_email', 'customer_phone', 'address']
        widgets = {
            'customer_name': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Full Name'}),
            'customer_email': forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Email Address'}),
            'customer_phone': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Phone Number'}),
            'address': forms.Textarea(attrs={'class': 'form-input', 'placeholder': 'Delivery Address', 'rows': 4}),
        }
