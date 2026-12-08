"""Small validators shared by several modules."""
import re

from django.core.exceptions import ValidationError

PHONE_RE = re.compile(r"\+?[0-9][0-9 \-]{7,14}[0-9]")
PHONE_ERROR = "Enter a valid phone number, e.g. 0123456789"


def validate_phone(value):
    """Accept digits with optional spaces/hyphens and a leading +, 9 to 16 characters."""
    if not PHONE_RE.fullmatch((value or "").strip()):
        raise ValidationError(PHONE_ERROR)
