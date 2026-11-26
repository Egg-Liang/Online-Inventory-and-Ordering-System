from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User

# public sign up always create customer
class RegistrationForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "email", "phone", "password1", "password2"]

class UserForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput, required=False,
        help_text = "Leave blank if you don't want to change the password.",
    )

    class Meta:
        model = User
        fields = ["username", "email", "phone", "role", "is_active"]

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data["password"]:
            user.set_password(self.cleaned_data["password"])
        elif not user.pk:
            user.set_unusable_password()
        if commit:
            user.save()
        return user

    