"""Задел под двухфакторную аутентификацию.

Вход устроен в два шага: пароль -> (если у пользователя включён второй фактор)
проверка кода. Сейчас ни одного метода не подключено, поэтому второй шаг
пропускается. Чтобы добавить метод (TOTP, код по почте, WebAuthn):

1. Написать класс-наследник SecondFactor с методами send() и verify().
2. Добавить путь к нему в settings.TWO_FACTOR_METHODS, например
   "accounts.methods.totp.TotpFactor".
3. Включить метод пользователю: user.two_factor_method = TotpFactor.code
   (и при необходимости заполнить user.two_factor_secret).
"""
from django.conf import settings
from django.utils.module_loading import import_string


class SecondFactor:
    code = ""            # хранится в User.two_factor_method
    label = ""           # подпись на странице ввода кода
    hint = "Введите код подтверждения"

    def __init__(self, user):
        self.user = user

    def send(self, request):
        """Отправить код (для SMS / почты). Для TOTP ничего не делает."""

    def verify(self, request, code: str) -> bool:
        raise NotImplementedError


def available_methods():
    return {cls.code: cls for cls in (import_string(p) for p in settings.TWO_FACTOR_METHODS)}


def factor_for(user):
    """Метод второго фактора пользователя или None, если 2FA не требуется."""
    cls = available_methods().get(user.two_factor_method)
    return cls(user) if cls else None
