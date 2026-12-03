from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

User = get_user_model()


class LoginForm(forms.Form):
    username = forms.CharField(label="Логин", max_length=150,
                               widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}))
    password = forms.CharField(label="Пароль", widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class CodeForm(forms.Form):
    code = forms.CharField(label="Код", max_length=20,
                           widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "one-time-code",
                                                         "inputmode": "numeric"}))


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["display_name", "first_name", "last_name", "email", "theme"]
        widgets = {"theme": forms.Select()}

    def __init__(self, *args, **kwargs):
        from django.conf import settings
        super().__init__(*args, **kwargs)
        self.fields["theme"].widget.choices = [("", "По умолчанию")] + list(settings.THEMES)


class SignupForm(forms.Form):
    """Регистрация по приглашению."""

    username = forms.RegexField(label="Логин", max_length=150, regex=r"^[\w.@+-]+$",
                                help_text="Латиница, цифры и символы @ . + - _")
    display_name = forms.CharField(label="Как вас называть", max_length=150)
    password1 = forms.CharField(label="Пароль", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Пароль ещё раз", widget=forms.PasswordInput)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Такой логин уже занят")
        return username

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p1 != p2:
            self.add_error("password2", "Пароли не совпадают")
        elif p1:
            try:
                validate_password(p1, User(username=data.get("username", "")))
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data

    def save(self):
        d = self.cleaned_data
        return User.objects.create_user(username=d["username"], password=d["password1"],
                                        display_name=d["display_name"])
