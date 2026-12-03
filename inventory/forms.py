from django import forms

from core.forms import BootstrapFormMixin

from .models import Product

MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB, as stated in the design


class ProductForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "description", "category", "supplier",
            "price", "stock_quantity", "low_stock_level", "image",
        ]
        labels = {
            "name": "Product name",
            "price": "Price (RM)",
            "stock_quantity": "Stock quantity",
            "low_stock_level": "Low-stock level",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "image": forms.FileInput(attrs={"accept": "image/png,image/jpeg", "class": "visually-hidden"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].required = True
        self.fields["category"].empty_label = "Select a category"
        self.fields["supplier"].required = False
        self.fields["supplier"].empty_label = "No supplier"

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        duplicates = Product.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("Product already exists.")
        return name

    def clean_image(self):
        image = self.cleaned_data.get("image")
        # A new upload has a content_type; an unchanged image is a stored file.
        if image and hasattr(image, "content_type"):
            if image.size > MAX_IMAGE_BYTES:
                raise forms.ValidationError("The image must be 2 MB or smaller.")
            image_format = getattr(getattr(image, "image", None), "format", None)
            if image_format not in ("JPEG", "PNG"):
                raise forms.ValidationError("The image must be a JPG or PNG file.")
        return image
