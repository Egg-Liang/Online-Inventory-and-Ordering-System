from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from core.validators import validate_phone
from accounts.models import User
from orders.models import Order
from .models import Customer, Invoice


class CustomerForm(forms.ModelForm):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(required=False)
    last_name = forms.CharField(required=False)
    email = forms.EmailField(required=False)
    phone = forms.CharField(required=False, max_length=20, validators=[validate_phone])
    password = forms.CharField(widget=forms.PasswordInput, required=False,
                               help_text="Required for a new customer. Leave blank to keep the old one.")

    class Meta:
        model = Customer
        fields = ["address"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            u = self.instance.user
            for f in ("username", "first_name", "last_name", "email", "phone"):
                self.fields[f].initial = getattr(u, f)
            self.fields["username"].disabled = True
            # Nobody can change a customer's password here.
            del self.fields["password"]

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if email:
            others = User.objects.filter(email__iexact=email)
            if self.instance.pk:
                others = others.exclude(pk=self.instance.user_id)
            if others.exists():
                raise ValidationError("Email already registered")
        return email

    def clean(self):
        data = super().clean()
        if not self.instance.pk:
            if not data.get("password"):
                self.add_error("password", "Password is required for a new customer.")
            if User.objects.filter(username__iexact=data.get("username", "")).exists():
                self.add_error("username", "This username is already taken.")
        password = data.get("password")
        if password:
            candidate = self.instance.user if self.instance.pk else User(
                username=data.get("username", ""), email=data.get("email", ""))
            try:
                validate_password(password, candidate)
            except ValidationError as e:
                self.add_error("password", e)
        return data

    def save(self, commit=True):
        d = self.cleaned_data
        if self.instance.pk:
            user = self.instance.user
        else:
            user = User(username=d["username"], role="customer")
        for f in ("first_name", "last_name", "email", "phone"):
            setattr(user, f, d[f])
        if d.get("password"):
            user.set_password(d["password"])
        user.save()                                           # signal creates the Customer
        customer, _ = Customer.objects.get_or_create(user=user)
        customer.address = d["address"]
        customer.save()
        return customer


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["order", "notes"]

    def clean_order(self):
        order = self.cleaned_data["order"]
        if order.status in ("Pending", "Cancelled"):
            raise ValidationError(f"An invoice cannot be created for a {order.status} order.")
        return order

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # only orders that do not have an invoice yet
        # and that are not Pending (nothing prepared yet) or Cancelled
        self.fields["order"].queryset = Order.objects.filter(invoice__isnull=True).exclude(
            status__in=("Pending", "Cancelled"))