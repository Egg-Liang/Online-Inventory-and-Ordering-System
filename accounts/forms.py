from django import forms

from core.validators import validate_phone
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import User


def _split_name(full_name):
    first, _, last = full_name.strip().partition(" ")
    return first, last.strip()


def _email_taken(email, exclude_pk=None):
    qs = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email))
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()


class EmailLoginForm(AuthenticationForm):
    """Login form that says 'Email' (the backend also accepts an old username)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget.attrs.update(
            {"placeholder": "you@example.com", "autocomplete": "username"})
        self.fields["password"].widget.attrs.update({"placeholder": "Enter your password"})
        self.error_messages = {**self.error_messages, "invalid_login": "Incorrect email or password."}


class RegistrationForm(forms.ModelForm):
    """Public sign-up. Always creates a Customer. The email is also the username."""
    full_name = forms.CharField(label="Full name", max_length=150)
    email = forms.EmailField(label="Email")
    phone = forms.CharField(label="Phone", max_length=20, required=False, validators=[validate_phone],
                            widget=forms.TextInput(attrs={"placeholder": "0123456789"}))
    password1 = forms.CharField(label="Password", strip=False,
                                widget=forms.PasswordInput(attrs={"placeholder": "At least 8 characters"}))
    password2 = forms.CharField(label="Confirm password", strip=False,
                                widget=forms.PasswordInput(attrs={"placeholder": "Re-enter your password"}))

    class Meta:
        model = User
        fields = ["phone"]  # must not be empty, otherwise Django validates the form's "password" against the model's

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if len(email) > 150:
            raise ValidationError("Email is too long.")
        if _email_taken(email):
            raise ValidationError("Email already registered")
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two password fields didn't match.")
        elif p1:
            try:
                validate_password(p1, User(username=data.get("email", ""), email=data.get("email", "")))
            except ValidationError as e:
                self.add_error("password1", e)
        return data

    def save(self, commit=True):
        d = self.cleaned_data
        user = User(username=d["email"], email=d["email"], phone=d.get("phone", ""), role="customer")
        user.first_name, user.last_name = _split_name(d["full_name"])
        user.set_password(d["password1"])
        if commit:
            user.save()
        return user


class UserForm(forms.ModelForm):
    """Owner adds / edits a user (Figma: Add / Edit User)."""
    full_name = forms.CharField(label="Full name", max_length=150)
    email = forms.EmailField(label="Email")
    phone = forms.CharField(label="Phone", max_length=20, required=False, validators=[validate_phone])
    password = forms.CharField(
        label="Password", required=False, strip=False, widget=forms.PasswordInput,
        help_text="Required for a new user. Leave blank to keep the current password.")
    role = forms.ChoiceField(label="Role", choices=User.ROLES)
    status = forms.ChoiceField(label="Status", choices=[("active", "Active"), ("inactive", "Inactive")])

    class Meta:
        model = User
        fields = ["phone"]  # must not be empty, otherwise Django validates the form's "password" against the model's

    def __init__(self, *args, current_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_user = current_user
        u = self.instance
        if u.pk:
            self.initial.update(full_name=u.get_full_name() or u.username, email=u.email,
                                phone=u.phone or "", role=u.role,
                                status="active" if u.is_active else "inactive")
        else:
            self.initial.update(role="customer", status="active")
        if u.pk:
            # Nobody (not even the Owner) can change another person's password here.
            del self.fields["password"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if _email_taken(email, exclude_pk=self.instance.pk):
            raise ValidationError("Email already registered")
        if not self.instance.pk and len(email) > 150:
            raise ValidationError("Email is too long.")
        return email

    def clean(self):
        data = super().clean()
        pw = data.get("password")
        if not self.instance.pk and not pw:
            # a new user without a password could never log in
            self.add_error("password", "Password is required for a new user.")
        elif pw:
            try:
                validate_password(pw, self.instance)
            except ValidationError as e:
                self.add_error("password", e)
        if (self.instance.pk and self.current_user and self.instance.pk == self.current_user.pk
                and (data.get("role") != "owner" or data.get("status") != "active")):
            self.add_error("role", "You cannot remove your own Owner access or deactivate yourself.")
        return data

    def save(self, commit=True):
        d = self.cleaned_data
        user = self.instance
        user.email = d["email"]
        user.phone = d.get("phone", "")
        user.role = d["role"]
        user.is_active = d["status"] == "active"
        if user.role != "staff":
            user.custom_permissions = None      # custom permissions only apply to Staff
        user.first_name, user.last_name = _split_name(d["full_name"])
        if not user.pk:
            user.username = d["email"]
        if d.get("password"):
            user.set_password(d["password"])
        if commit:
            user.save()
        return user
