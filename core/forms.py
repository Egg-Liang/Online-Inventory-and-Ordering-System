from django import forms


class BootstrapFormMixin:
    """Kept so the Inventory/Supplier forms keep working.

    The look of every input now comes from the .st-field rules in
    static/css/style.css, so no extra CSS classes are added here.
    """
