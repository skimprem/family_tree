from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Пользователь сайта.

    Глобальная роль одна — администратор (is_superuser). Права в конкретной
    семье (viewer / operator / owner) задаёт tree.Membership.
    """

    display_name = models.CharField("Отображаемое имя", max_length=150, blank=True)
    theme = models.CharField("Тема оформления", max_length=20, blank=True)
    can_create_families = models.BooleanField(
        "Может создавать семьи", default=True,
        help_text="Создатель семьи становится её владельцем.",
    )
    # Задел под двухфакторную аутентификацию (accounts/twofactor.py)
    two_factor_method = models.CharField("Метод второго фактора", max_length=30, blank=True)
    two_factor_secret = models.CharField(max_length=200, blank=True, editable=False)

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return self.display_name or self.get_full_name() or self.username

    @property
    def name(self):
        return str(self)

    def get_theme(self):
        codes = {c for c, _ in settings.THEMES}
        return self.theme if self.theme in codes else settings.DEFAULT_THEME
