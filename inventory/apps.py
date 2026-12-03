from django.apps import AppConfig
from django.apps import apps as global_apps
from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate

DEFAULT_CATEGORIES = ["Groceries", "Household", "Drinks", "Stationery", "Other"]


def create_default_categories(sender, using=DEFAULT_DB_ALIAS, apps=global_apps, **kwargs):
    """After `migrate`, make sure the Category dropdown is not empty.

    Add or rename categories later in the Django admin (/admin/).
    """
    try:
        Category = apps.get_model("inventory", "Category")
    except LookupError:
        return
    if not Category.objects.using(using).exists():
        Category.objects.using(using).bulk_create(
            [Category(name=name) for name in DEFAULT_CATEGORIES]
        )


class InventoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "inventory"

    def ready(self):
        post_migrate.connect(create_default_categories, sender=self)
