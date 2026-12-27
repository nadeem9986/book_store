from django.urls import path
from . import views

urlpatterns = [
    path('place-order/', views.place_order, name='place_order'),
    path('mine/', views.my_orders, name='my_orders'),
    path('confirmation/<int:order_id>/', views.order_confirmation, name='order_confirmation'),
]
