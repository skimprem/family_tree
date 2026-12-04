import re
import secrets
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from . import dates, geo

ROLE_VIEWER, ROLE_OPERATOR, ROLE_OWNER = "viewer", "operator", "owner"
ROLE_CHOICES = [
    (ROLE_VIEWER, "Зритель — смотрит и комментирует"),
    (ROLE_OPERATOR, "Редактор — наполняет древо"),
    (ROLE_OWNER, "Владелец — редактор + участники и настройки"),
]
ROLE_LEVEL = {ROLE_VIEWER: 1, ROLE_OPERATOR: 2, ROLE_OWNER: 3}

TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})


def make_slug(text, fallback="item"):
    return slugify(str(text).lower().translate(TRANSLIT))[:50].strip("-") or fallback


def validate_fuzzy_date(value):
    try:
        dates.parse(value)
    except ValueError as e:
        raise ValidationError(f"Дата «{value}»: {e}. Примеры: 1890, 05.1890, 12.05.1890, ок. 1890, до 1917, 1890-1895")


class Family(models.Model):
    """Профиль семьи — отдельное древо со своими участниками и правами."""

    name = models.CharField("Название", max_length=200)
    slug = models.SlugField("Адрес", max_length=60, unique=True,
                            help_text="Латиница, используется в ссылках и YAML")
    description = models.TextField("Описание", blank=True)
    root_person = models.ForeignKey("Person", verbose_name="Центральный человек", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+",
                                    help_text="С него открывается древо")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, through="Membership", related_name="families")

    class Meta:
        verbose_name = "семья"
        verbose_name_plural = "семьи"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("tree:family", args=[self.slug])

    # --- права ---
    def role_of(self, user):
        if not user.is_authenticated:
            return None
        if user.is_superuser:
            return ROLE_OWNER
        cache = getattr(user, "_family_roles", None)
        if cache is None:
            cache = user._family_roles = dict(Membership.objects.filter(user=user).values_list("family_id", "role"))
        return cache.get(self.pk)

    def can_view(self, user):
        return self.role_of(user) is not None

    def can_edit(self, user):
        return ROLE_LEVEL.get(self.role_of(user), 0) >= ROLE_LEVEL[ROLE_OPERATOR]

    def can_manage(self, user):
        return ROLE_LEVEL.get(self.role_of(user), 0) >= ROLE_LEVEL[ROLE_OWNER]


class Membership(models.Model):
    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField("Роль", max_length=10, choices=ROLE_CHOICES, default=ROLE_VIEWER)
    person = models.ForeignKey("Person", verbose_name="Это я в древе", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="+")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "участник семьи"
        verbose_name_plural = "участники семей"
        constraints = [models.UniqueConstraint(fields=["family", "user"], name="uniq_membership")]

    def __str__(self):
        return f"{self.user} — {self.family} ({self.get_role_display()})"


class Invitation(models.Model):
    """Ссылка-приглашение: новый человек регистрируется, существующий — вступает в семью."""

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="invitations")
    token = models.CharField(max_length=64, unique=True, default=secrets.token_urlsafe)
    role = models.CharField("Роль", max_length=10, choices=ROLE_CHOICES, default=ROLE_VIEWER)
    note = models.CharField("Для кого", max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField("Действует до")
    max_uses = models.PositiveIntegerField("Сколько раз можно использовать", default=1)
    uses = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "приглашение"
        verbose_name_plural = "приглашения"
        ordering = ["-created_at"]

    @property
    def is_valid(self):
        return self.uses < self.max_uses and self.expires_at > timezone.now()


LANGUAGES = [
    ("uk", "украинский"), ("be", "белорусский"), ("pl", "польский"), ("yi", "идиш"), ("he", "иврит"),
    ("de", "немецкий"), ("lt", "литовский"), ("lv", "латышский"), ("et", "эстонский"), ("ro", "румынский"),
    ("cs", "чешский"), ("sk", "словацкий"), ("hu", "венгерский"), ("fi", "финский"), ("ka", "грузинский"),
    ("hy", "армянский"), ("tt", "татарский"), ("kk", "казахский"), ("en", "английский"), ("fr", "французский"),
    ("la", "латынь"), ("cu", "церковнославянский"),
]
LANG_SHORT = {"uk": "укр.", "be": "бел.", "pl": "пол.", "yi": "идиш", "he": "иврит", "de": "нем.", "lt": "лит.",
              "lv": "латыш.", "et": "эст.", "ro": "рум.", "cs": "чеш.", "sk": "словац.", "hu": "венг.", "fi": "фин.",
              "ka": "груз.", "hy": "арм.", "tt": "тат.", "kk": "каз.", "en": "англ.", "fr": "фр.", "la": "лат.",
              "cu": "церк.-слав."}


def normalize(text):
    """Для поиска: нижний регистр, ё → е, без апострофов (украинское «ʼ»)."""
    return str(text or "").lower().translate(str.maketrans({"ё": "е", "ʼ": "", "'": "", "’": ""}))


class Place(models.Model):
    """Место из справочника семьи: вводится один раз со всеми названиями."""

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="places")
    key = models.SlugField("Ключ", max_length=80, help_text="Постоянный идентификатор (для YAML и ссылок)")
    name = models.CharField("Название", max_length=200, help_text="Как пишем по-русски сейчас")
    orig_lang = models.CharField("Язык оригинала", max_length=5, choices=LANGUAGES, blank=True)
    orig_name = models.CharField("Название в оригинале", max_length=200, blank=True)
    region = models.CharField("Уточнение", max_length=200, blank=True,
                              help_text="Область / губерния / страна — чтобы отличать одноимённые сёла")
    other_names = models.TextField("Прежние и другие названия", blank=True,
                                   help_text="По одному в строке, например: Екатеринослав (до 1926)")
    note = models.TextField("Заметка", blank=True, help_text="Поддерживается Markdown")
    lat = models.FloatField("Широта", null=True, blank=True)
    lon = models.FloatField("Долгота", null=True, blank=True)
    geo_precision = models.CharField("Точность координат", max_length=10, choices=geo.PRECISIONS,
                                     default="exact", blank=True)
    search_text = models.TextField(editable=False, blank=True)

    class Meta:
        verbose_name = "место"
        verbose_name_plural = "места"
        ordering = ["name", "region"]
        constraints = [models.UniqueConstraint(fields=["family", "key"], name="uniq_place_key")]

    def __str__(self):
        return self.label

    def get_absolute_url(self):
        return reverse("tree:place", args=[self.family.slug, self.key])

    @property
    def label(self):
        """Однозначная подпись для выбора: «Ольховка, Тверская губ.»."""
        return f"{self.name}, {self.region}" if self.region else self.name

    @property
    def display(self):
        """«Днепр (Дніпро)» — как показывать в тексте."""
        if self.orig_name and self.orig_name != self.name:
            return f"{self.name} ({self.orig_name})"
        return self.name

    @property
    def other_names_list(self):
        return [line.strip() for line in self.other_names.splitlines() if line.strip()]

    @property
    def has_coords(self):
        return self.lat is not None and self.lon is not None

    @property
    def coords_text(self):
        return geo.format_coords(self.lat, self.lon)

    def save(self, *args, **kwargs):
        if not self.key:
            base, n = make_slug(self.name, "place"), 2
            key = base
            while Place.objects.filter(family_id=self.family_id, key=key).exclude(pk=self.pk).exists():
                key, n = f"{base}-{n}", n + 1
            self.key = key
        self.search_text = normalize(" ".join([self.name, self.orig_name, self.region, self.other_names]))
        super().save(*args, **kwargs)
        # имена мест входят в поиск людей
        for person in Person.objects.filter(
                models.Q(birth_place=self) | models.Q(death_place=self) | models.Q(burial_place=self)):
            Person.objects.filter(pk=person.pk).update(search_text=person.build_search_text())

    @classmethod
    def resolve(cls, family, text, create=True):
        """Найти место по подписи, ключу или названию; если нет — создать (create=True)."""
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return None
        places = list(family.places.all())
        for match in (lambda p: p.label.lower() == text.lower(),
                      lambda p: p.key == text,
                      lambda p: p.name.lower() == text.lower(),
                      lambda p: p.orig_name and p.orig_name.lower() == text.lower()):
            found = [p for p in places if match(p)]
            if len(found) >= 1:
                return found[0]
        if not create:
            return None
        name, _, region = text.partition(", ")
        return cls.objects.create(family=family, name=name.strip(), region=region.strip())

    def merge_into(self, other):
        """Перенести все ссылки на other и удалить себя (дубликаты в справочнике)."""
        for field in ("birth_place", "death_place", "burial_place"):
            Person.objects.filter(**{field: self}).update(**{field: other})
        Partnership.objects.filter(start_place=self).update(start_place=other)
        Photo.objects.filter(place=self).update(place=other)
        LifeEvent.objects.filter(place=self).update(place=other)
        extra = [n for n in [self.name, self.orig_name, *self.other_names_list]
                 if n and n not in (other.name, other.orig_name) and n not in other.other_names_list]
        if extra:
            other.other_names = "\n".join(other.other_names_list + extra)
        if not other.has_coords and self.has_coords:
            other.lat, other.lon, other.geo_precision = self.lat, self.lon, self.geo_precision
        self.delete()
        other.save()


class Person(models.Model):
    GENDER_CHOICES = [("M", "Мужской"), ("F", "Женский"), ("U", "Неизвестно")]

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="people")
    key = models.SlugField("Ключ", max_length=80,
                           help_text="Постоянный идентификатор в семье (для YAML и ссылок)")
    last_name = models.CharField("Фамилия", max_length=100, blank=True)
    first_name = models.CharField("Имя", max_length=100, blank=True)
    middle_name = models.CharField("Отчество", max_length=100, blank=True)
    maiden_name = models.CharField("Фамилия при рождении", max_length=100, blank=True,
                                   help_text="Если менялась (например, девичья)")
    other_names = models.TextField(
        "Другие написания", blank=True,
        help_text="Как ещё записан в документах — по одному в строке: «Серемягин» (только фамилия) "
                  "или «Серемягин Тимофей Васильевич». Используется в поиске по архивам")
    orig_lang = models.CharField("Язык оригинала", max_length=5, choices=LANGUAGES, blank=True)
    orig_last_name = models.CharField("Фамилия в оригинале", max_length=100, blank=True)
    orig_first_name = models.CharField("Имя в оригинале", max_length=100, blank=True)
    orig_middle_name = models.CharField("Отчество в оригинале", max_length=100, blank=True)
    orig_maiden_name = models.CharField("Фамилия при рождении в оригинале", max_length=100, blank=True)
    gender = models.CharField("Пол", max_length=1, choices=GENDER_CHOICES, default="U")
    birth_date = models.CharField("Дата рождения", max_length=40, blank=True, validators=[validate_fuzzy_date])
    birth_place = models.ForeignKey(Place, verbose_name="Место рождения", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="born")
    is_living = models.BooleanField("Жив(а)", default=False)
    death_date = models.CharField("Дата смерти", max_length=40, blank=True, validators=[validate_fuzzy_date])
    death_place = models.ForeignKey(Place, verbose_name="Место смерти", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="died")
    burial_place = models.ForeignKey(Place, verbose_name="Место захоронения", null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="buried")
    occupation = models.CharField("Род занятий", max_length=200, blank=True)
    bio = models.TextField("Биография", blank=True, help_text="Поддерживается Markdown")
    father = models.ForeignKey("self", verbose_name="Отец", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="children_as_father")
    mother = models.ForeignKey("self", verbose_name="Мать", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="children_as_mother")
    child_order = models.SmallIntegerField("Порядок среди детей", default=0,
                                           help_text="Если даты рождения неизвестны")
    avatar = models.ForeignKey("Photo", verbose_name="Портрет", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="+")
    linked_person = models.ForeignKey("self", verbose_name="Этот же человек в другой семье", null=True,
                                      blank=True, on_delete=models.SET_NULL, related_name="+")
    birth_sort = models.IntegerField(null=True, editable=False, db_index=True)
    search_text = models.TextField(editable=False, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "человек"
        verbose_name_plural = "люди"
        ordering = ["last_name", "first_name", "middle_name"]
        constraints = [models.UniqueConstraint(fields=["family", "key"], name="uniq_person_key")]

    def __str__(self):
        return self.full_name or "Без имени"

    def get_absolute_url(self):
        return reverse("tree:person", args=[self.family.slug, self.key])

    @property
    def full_name(self):
        last = self.last_name
        if self.maiden_name and self.maiden_name != self.last_name:
            last = f"{self.last_name} ({self.maiden_name})" if self.last_name else self.maiden_name
        return " ".join(p for p in (last, self.first_name, self.middle_name) if p)

    @property
    def orig_full_name(self):
        """Имя в оригинале, «Сердюк (Коваль) Григорій Юхимович»; пусто, если не задано."""
        last = self.orig_last_name
        if self.orig_maiden_name and self.orig_maiden_name != self.orig_last_name:
            last = f"{last} ({self.orig_maiden_name})" if last else self.orig_maiden_name
        return " ".join(p for p in (last, self.orig_first_name, self.orig_middle_name) if p)

    @property
    def orig_short_name(self):
        return " ".join(p for p in (self.orig_first_name, self.orig_middle_name) if p)

    @property
    def orig_lang_short(self):
        return LANG_SHORT.get(self.orig_lang, self.orig_lang)

    @property
    def short_name(self):
        return " ".join(p for p in (self.first_name, self.middle_name) if p) or self.full_name

    @property
    def birth(self):
        return dates.safe_parse(self.birth_date)

    @property
    def death(self):
        return dates.safe_parse(self.death_date)

    @property
    def lifespan(self):
        b, d = self.birth, self.death
        if not b and not d:
            return ""
        left = b.short_year() if b else "?"
        if self.is_living and not d:
            return f"р. {left}" if b else ""
        return f"{left} – {d.short_year() if d else '?'}"

    @property
    def age(self):
        b = self.birth
        if not b:
            return None
        end = self.death
        if end:
            years = end.year - b.year
            if b.month and end.month and (end.month, end.day or 0) < (b.month, b.day or 0):
                years -= 1
            return years
        if self.is_living:
            today = timezone.localdate()
            years = today.year - b.year
            if b.month and (today.month, today.day) < (b.month, b.day or 1):
                years -= 1
            return years
        return None

    def clean(self):
        for field, parent in (("father", self.father), ("mother", self.mother)):
            if parent is None:
                continue
            if parent.family_id != self.family_id:
                raise ValidationError({field: "Родитель должен быть из этой же семьи"})
            if parent.pk == self.pk:
                raise ValidationError({field: "Человек не может быть родителем самому себе"})
            if self.pk and parent.pk in {p.pk for p in self.descendants()}:
                raise ValidationError({field: "Потомок не может быть родителем — получится цикл"})
        if self.father and self.mother and self.father_id == self.mother_id:
            raise ValidationError("Отец и мать — один и тот же человек")
        if self.is_living and self.death_date:
            raise ValidationError({"is_living": "Указана дата смерти — снимите отметку «Жив(а)»"})

    def save(self, *args, **kwargs):
        if not self.key:
            base = make_slug(" ".join(filter(None, [self.first_name, self.last_name])), "person")
            if self.birth:
                base = f"{base}-{self.birth.year}"
            key, n = base, 2
            while Person.objects.filter(family_id=self.family_id, key=key).exclude(pk=self.pk).exists():
                key, n = f"{base}-{n}", n + 1
            self.key = key
        b = self.birth
        self.birth_sort = b.sort_key if b else None
        self.search_text = self.build_search_text()
        super().save(*args, **kwargs)

    @property
    def other_names_list(self):
        return [line.strip() for line in self.other_names.splitlines() if line.strip()]

    def build_search_text(self):
        places = [p for p in (self.birth_place, self.death_place, self.burial_place) if p]
        return normalize(" ".join(
            [self.last_name, self.first_name, self.middle_name, self.maiden_name, self.orig_last_name,
             self.orig_first_name, self.orig_middle_name, self.orig_maiden_name, self.other_names, self.occupation]
            + [p.search_text for p in places]))

    # --- родство ---
    def parents(self):
        return [p for p in (self.father, self.mother) if p]

    def children(self):
        return Person.objects.filter(models.Q(father=self) | models.Q(mother=self)).order_by(
            models.F("birth_sort").asc(nulls_last=True), "child_order", "pk")

    def siblings(self):
        if not self.father_id and not self.mother_id:
            return Person.objects.none()
        q = models.Q()
        if self.father_id:
            q |= models.Q(father_id=self.father_id)
        if self.mother_id:
            q |= models.Q(mother_id=self.mother_id)
        return Person.objects.filter(q).exclude(pk=self.pk).order_by(
            models.F("birth_sort").asc(nulls_last=True), "child_order", "pk")

    def partnerships(self):
        return Partnership.objects.filter(models.Q(person1=self) | models.Q(person2=self)).select_related(
            "person1", "person2")

    def partners(self):
        return [p.other(self) for p in self.partnerships()]

    def descendants(self):
        seen, frontier = {}, [self]
        while frontier:
            kids = list(Person.objects.filter(models.Q(father__in=frontier) | models.Q(mother__in=frontier)))
            frontier = [k for k in kids if k.pk not in seen and k.pk != self.pk]
            for k in frontier:
                seen[k.pk] = k
        return list(seen.values())


class Partnership(models.Model):
    KIND_CHOICES = [("marriage", "Брак"), ("partner", "Гражданский союз"), ("unknown", "Не уточнено")]

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="partnerships")
    person1 = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="+")
    person2 = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField("Тип", max_length=10, choices=KIND_CHOICES, default="marriage")
    start_date = models.CharField("Дата начала (свадьбы)", max_length=40, blank=True,
                                  validators=[validate_fuzzy_date])
    start_place = models.ForeignKey(Place, verbose_name="Место", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="unions")
    end_date = models.CharField("Дата окончания (развода)", max_length=40, blank=True,
                                validators=[validate_fuzzy_date])
    divorced = models.BooleanField("Развод", default=False)
    note = models.TextField("Заметка", blank=True)
    order = models.SmallIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = "союз"
        verbose_name_plural = "союзы"
        ordering = ["order", "pk"]
        constraints = [models.UniqueConstraint(fields=["person1", "person2"], name="uniq_partnership")]

    def __str__(self):
        return f"{self.person1} + {self.person2}"

    def other(self, person):
        return self.person2 if person.pk == self.person1_id else self.person1

    def clean(self):
        if self.person1_id and self.person1_id == self.person2_id:
            raise ValidationError("Нельзя создать союз человека с самим собой")
        if self.person1_id and self.person2_id and Partnership.objects.filter(
                models.Q(person1_id=self.person2_id, person2_id=self.person1_id) |
                models.Q(person1_id=self.person1_id, person2_id=self.person2_id)).exclude(pk=self.pk).exists():
            raise ValidationError("Такой союз уже есть")


class LifeEvent(models.Model):
    """Событие жизни: учёба, служба, переезд, эвакуация… — с датой (или периодом) и местом."""
    KINDS = [
        ("residence", "Проживание"), ("move", "Переезд"), ("education", "Учёба"), ("work", "Работа"),
        ("military", "Военная служба"), ("evacuation", "Эвакуация"), ("repression", "Репрессия, ссылка"),
        ("emigration", "Эмиграция"), ("baptism", "Крещение"), ("award", "Награда"), ("other", "Другое"),
    ]
    # GEDCOM 5.5.1: стандартный тег или EVEN с TYPE
    GEDCOM_TAGS = {"residence": "RESI", "education": "EDUC", "work": "OCCU", "emigration": "EMIG",
                   "baptism": "BAPM"}
    ICONS = {"residence": "🏠", "move": "🧳", "education": "🎓", "work": "🛠", "military": "🎖",
             "evacuation": "🚂", "repression": "⛓", "emigration": "🛳", "baptism": "✝", "award": "🏅",
             "other": "•"}

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="life_events")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField("Тип", max_length=12, choices=KINDS, default="other")
    title = models.CharField("Что", max_length=200, blank=True,
                             help_text="Например: Тверской пединститут, 3-й Белорусский фронт, завод «Пролетарка»")
    date = models.CharField("Дата / начало", max_length=40, blank=True, validators=[validate_fuzzy_date])
    end_date = models.CharField("Окончание", max_length=40, blank=True, validators=[validate_fuzzy_date],
                                help_text="Для периода: учёба, служба, жизнь в городе")
    place = models.ForeignKey(Place, verbose_name="Место", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="events")
    description = models.TextField("Подробности", blank=True, help_text="Поддерживается Markdown")
    date_sort = models.IntegerField(null=True, editable=False, db_index=True)

    class Meta:
        verbose_name = "событие жизни"
        verbose_name_plural = "события жизни"
        ordering = [models.F("date_sort").asc(nulls_last=True), "pk"]

    def __str__(self):
        return self.label

    @property
    def label(self):
        return f"{self.get_kind_display()}: {self.title}" if self.title else self.get_kind_display()

    @property
    def icon(self):
        return self.ICONS.get(self.kind, "•")

    @property
    def when(self):
        """«1941–1945», «с 1950», «ок. 1930»."""
        a, b = dates.safe_parse(self.date), dates.safe_parse(self.end_date)
        a_text = a.display() if a else self.date
        b_text = b.display() if b else self.end_date
        if a_text and b_text:
            return f"{a_text} — {b_text}"
        if b_text:
            return f"до {b_text}"
        return a_text

    def get_absolute_url(self):
        return self.person.get_absolute_url() + f"#event-{self.pk}"

    def clean(self):
        a, b = dates.safe_parse(self.date), dates.safe_parse(self.end_date)
        if a and b and (b.year_to or b.year) < a.year:
            raise ValidationError({"end_date": "Окончание раньше начала"})

    def save(self, *args, **kwargs):
        d = dates.safe_parse(self.date) or dates.safe_parse(self.end_date)
        self.date_sort = d.sort_key if d else None
        if self.person_id and not self.family_id:
            self.family_id = self.person.family_id
        super().save(*args, **kwargs)


class Source(models.Model):
    """Находка в архиве или базе: ссылка, архивный шифр и насколько уверены, что это тот самый человек."""
    STATUS_CHOICES = [("sure", "Точно он(а)"), ("maybe", "Возможно"), ("no", "Не он(а)")]

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="sources")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="sources")
    archive = models.CharField("Где найдено", max_length=30, blank=True)
    title = models.CharField("Что найдено", max_length=300,
                             help_text="Например: донесение о безвозвратных потерях, наградной лист, следственное дело")
    url = models.URLField("Ссылка", max_length=1000, blank=True)
    reference = models.CharField("Архивный шифр", max_length=300, blank=True,
                                 help_text="Например: ЦАМО, ф. 58, оп. 18001, д. 1234")
    status = models.CharField("Это он(а)?", max_length=5, choices=STATUS_CHOICES, default="maybe")
    note = models.TextField("Заметка", blank=True, help_text="Что написано в записи, чем отличается, что проверить")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "источник"
        verbose_name_plural = "источники"
        ordering = [models.Case(models.When(status="sure", then=0), models.When(status="maybe", then=1),
                                default=2), "pk"]

    def __str__(self):
        return self.title

    @property
    def archive_name(self):
        from .archives import ARCHIVES
        a = ARCHIVES.get(self.archive)
        return a.name if a else ""

    def get_absolute_url(self):
        return self.person.get_absolute_url() + f"#source-{self.pk}"

    def save(self, *args, **kwargs):
        if self.person_id and not self.family_id:
            self.family_id = self.person.family_id
        super().save(*args, **kwargs)


def photo_upload_to(instance, filename):
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "jpg").lower()[:5]
    return f"photos/{instance.family_id}/{uuid.uuid4().hex}.{ext}"


class Photo(models.Model):
    KIND_CHOICES = [("photo", "Фотография"), ("document", "Документ"), ("other", "Другое")]

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="photos")
    key = models.SlugField("Ключ", max_length=80, blank=True)
    image = models.ImageField("Файл", upload_to=photo_upload_to, width_field="width", height_field="height")
    width = models.PositiveIntegerField(null=True, editable=False)
    height = models.PositiveIntegerField(null=True, editable=False)
    kind = models.CharField("Тип", max_length=10, choices=KIND_CHOICES, default="photo")
    title = models.CharField("Название", max_length=200, blank=True)
    description = models.TextField("Описание", blank=True, help_text="Поддерживается Markdown")
    date = models.CharField("Дата снимка", max_length=40, blank=True, validators=[validate_fuzzy_date])
    place = models.ForeignKey(Place, verbose_name="Место", null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="photos")
    source = models.CharField("Источник / где хранится оригинал", max_length=300, blank=True)
    people = models.ManyToManyField(Person, through="PhotoTag", related_name="photos", blank=True)
    date_sort = models.IntegerField(null=True, editable=False, db_index=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "фото"
        verbose_name_plural = "фото и документы"
        ordering = [models.F("date_sort").asc(nulls_last=True), "-uploaded_at"]

    def __str__(self):
        return self.title or f"Фото №{self.pk}"

    def get_absolute_url(self):
        return reverse("tree:photo", args=[self.family.slug, self.pk])

    def url(self, size="thumb"):
        # ?v= меняется при повороте снимка — браузер не покажет старую копию из кэша
        return reverse("tree:photo_file", args=[self.pk, size]) + f"?v={int(self.updated_at.timestamp())}"

    @property
    def medium_url(self):
        return self.url("medium")

    def save(self, *args, **kwargs):
        d = dates.safe_parse(self.date)
        self.date_sort = d.sort_key if d else None
        super().save(*args, **kwargs)
        if not self.key:
            self.key = f"photo-{self.pk}"
            Photo.objects.filter(pk=self.pk).update(key=self.key)

    @property
    def date_display(self):
        d = dates.safe_parse(self.date)
        return d.display() if d else self.date


class PhotoTag(models.Model):
    """Отметка человека на фото; x, y — центр отметки в процентах от размера снимка."""

    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name="tags")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="photo_tags")
    x = models.FloatField(null=True, blank=True)
    y = models.FloatField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["photo", "person"], name="uniq_photo_tag")]


class Comment(models.Model):
    """Комментарий к человеку или фото. Замечание (is_note) видят только редакторы и автор."""

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="comments")
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.CASCADE, related_name="comments")
    photo = models.ForeignKey(Photo, null=True, blank=True, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    text = models.TextField("Текст")
    is_note = models.BooleanField("Замечание для редакторов", default=False)
    resolved = models.BooleanField("Решено", default=False)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "комментарий"
        verbose_name_plural = "комментарии и замечания"
        ordering = ["created_at"]

    @property
    def target(self):
        return self.person or self.photo

    def visible_to(self, user, family):
        return not self.is_note or family.can_edit(user) or self.author_id == user.pk


class Activity(models.Model):
    """Лента изменений: кто, что и когда поменял в семье."""

    family = models.ForeignKey(Family, on_delete=models.CASCADE, related_name="activity")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    verb = models.CharField(max_length=100)
    target = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


def log(family, user, verb, obj=None, target=""):
    Activity.objects.create(
        family=family, user=user if user and user.is_authenticated else None, verb=verb,
        target=target or (str(obj) if obj is not None else ""),
        url=obj.get_absolute_url() if obj is not None and hasattr(obj, "get_absolute_url") and obj.pk else "",
    )
