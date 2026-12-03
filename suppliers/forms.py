from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseFormSet, formset_factory

from core.forms import BootstrapFormMixin
from inventory.models import Product

from .models import Supplier


class SupplierForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["name", "contact_person", "phone", "email", "address", "typical_delivery_days"]
        labels = {"name": "Supplier name"}
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        duplicates = Supplier.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("Supplier already exists.")
        return name


class PurchaseOrderForm(BootstrapFormMixin, forms.Form):
    """Order date and expected delivery (the supplier is chosen on the page)."""

    order_date = forms.DateField(
        label="Order date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    expected_delivery = forms.DateField(
        label="Expected delivery", required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def clean(self):
        cleaned = super().clean()
        order_date = cleaned.get("order_date")
        expected = cleaned.get("expected_delivery")
        if order_date and expected and expected < order_date:
            self.add_error("expected_delivery", "Expected delivery cannot be before the order date.")
        return cleaned


class ProductSelect(forms.Select):
    """Select that exposes each product's stock figures to the page's JavaScript."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if instance is not None:
            option["attrs"]["data-stock"] = instance.stock_quantity
            option["attrs"]["data-low"] = instance.low_stock_level
        return option


class PurchaseOrderItemForm(BootstrapFormMixin, forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.none(), empty_label="Select a product", widget=ProductSelect,
    )
    quantity = forms.IntegerField(min_value=1)
    unit_cost = forms.DecimalField(min_value=0, max_digits=10, decimal_places=2)

    def __init__(self, *args, supplier=None, **kwargs):
        super().__init__(*args, **kwargs)
        if supplier is not None:
            self.fields["product"].queryset = Product.objects.filter(supplier=supplier)


class BasePurchaseOrderItemFormSet(BaseFormSet):
    """Rows for one purchase order. A completely blank row is ignored."""

    def __init__(self, *args, supplier=None, **kwargs):
        self.supplier = supplier
        super().__init__(*args, **kwargs)
        for form in self.forms:
            form.empty_permitted = True
            form.use_required_attribute = False

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["supplier"] = self.supplier
        return kwargs

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            data = form.cleaned_data
            if not data:
                continue
            product = data["product"]
            if product.pk in seen:
                raise ValidationError(f"'{product.name}' appears more than once.")
            seen.add(product.pk)
        if not seen:
            raise ValidationError("Add at least one item.")

    def get_items(self):
        """(product, quantity, unit_cost) for the filled-in rows. Call after is_valid()."""
        return [
            (d["product"], d["quantity"], d["unit_cost"])
            for d in (form.cleaned_data for form in self.forms) if d
        ]


PurchaseOrderItemFormSet = formset_factory(
    PurchaseOrderItemForm, formset=BasePurchaseOrderItemFormSet, extra=3,
)
