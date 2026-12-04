import re
from datetime import timedelta

from django import forms
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from . import dates, geo
from .archives import ARCHIVE_CHOICES
from .models import (ROLE_CHOICES, Comment, Family, Invitation, LifeEvent, Membership, Partnership, Person, Photo, Source,
                     Place, make_slug, validate_fuzzy_date)

DATE_HELP = "Например: 1890, 05.1890, 12.05.1890, до 1917, 1890-1895. Приблизительная — отметьте «не точно»"


class FuzzyDateWidget(forms.MultiWidget):
    """Поле даты и рядом галочка «не точно» (= «ок.» перед датой)."""
    template_name = "tree/widgets/fuzzy_date.html"

    def __init__(self, attrs=None):
        super().__init__([forms.TextInput(attrs={"maxlength": 40, "autocomplete": "off"}),
                          forms.CheckboxInput(attrs={"class": "date-approx-box"})], attrs)

    def decompress(self, value):
        if not value:
            return ["", False]
        parsed = dates.safe_parse(value)
        if parsed and parsed.qualifier == "about":
            rest = re.sub(r"^\s*" + dates.QUALIFIERS["about"][0], "", str(value), count=1, flags=re.IGNORECASE)
            return [rest.strip(), True]
        return [value, False]

    def id_for_label(self, id_):
        return f"{id_}_0" if id_ else id_   # подпись поля ведёт в текст даты

    def value_from_datadict(self, data, files, name):
        if f"{name}_0" not in data and name in data:   # дата одной строкой («ок. 1890») — тоже годится
            return [data.get(name), False]
        return super().value_from_datadict(data, files, name)


class FuzzyDateField(forms.MultiValueField):
    """Хранится как текст: галочка «не точно» превращается в «ок. 1890»."""
    widget = FuzzyDateWidget

    def __init__(self, *, max_length=40, **kwargs):
        for k in ("empty_value", "min_length"):
            kwargs.pop(k, None)
        kwargs.setdefault("required", False)
        kwargs.setdefault("help_text", DATE_HELP)
        self.max_length = max_length
        super().__init__(fields=(forms.CharField(required=False), forms.BooleanField(required=False)),
                         require_all_fields=False, **kwargs)

    def compress(self, values):
        text, approx = (list(values) + ["", False])[:2]
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return ""
        parsed = dates.safe_parse(text)
        # «до 1917», «1890–1895» и так уже неточные; «ок.» добавляем только к точной записи
        if approx and (parsed is None or not parsed.qualifier):
            text = f"ок. {text}"
        if len(text) > self.max_length:
            raise forms.ValidationError(f"Не длиннее {self.max_length} символов")
        validate_fuzzy_date(text)
        return text


def fuzzy_date_formfield(field, **kwargs):
    """formfield_callback: текстовые поля дат моделей → поле с галочкой «не точно»."""
    if validate_fuzzy_date in getattr(field, "validators", []):
        return FuzzyDateField(label=field.verbose_name[:1].upper() + field.verbose_name[1:],
                              max_length=field.max_length, required=not field.blank)
    return field.formfield(**kwargs)


class PersonChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, p):
        return f"{p.full_name}{' (' + p.lifespan + ')' if p.lifespan else ''}"


class PlaceField(forms.CharField):
    """Место текстом с подсказками из справочника семьи (<datalist id="places-list">).

    Известное название (или «название, уточнение») выбирает место из справочника,
    новое — создаёт его при сохранении формы.
    """

    def __init__(self, label, **kwargs):
        super().__init__(label=label, max_length=300, required=False, **kwargs)
        self.widget.attrs.update({"list": "places-list", "autocomplete": "off",
                                  "placeholder": "Начните вводить…"})


class PlacesMixin:
    """Для форм с полями-местами: показ подписи, разбор текста, создание новых мест при save()."""

    place_fields = ()

    def init_places(self, family):
        self.family = family
        self.place_labels = sorted(family.places.values_list("name", "region"), key=lambda x: x[0].lower())
        self.place_labels = [f"{n}, {r}" if r else n for n, r in self.place_labels]
        for name in self.place_fields:
            place = getattr(self.instance, name, None) if getattr(self, "instance", None) else None
            if place and not self.is_bound:
                self.initial[name] = place.label

    def clean_place(self, name):
        text = self.cleaned_data.get(name, "")
        if not text:
            return None
        found = Place.resolve(self.family, text, create=False)
        if found:
            return found
        title, _, region = text.partition(", ")
        return Place(family=self.family, name=title.strip()[:200], region=region.strip()[:200])

    def save_places(self, obj):
        """Сохранить новые места (одно и то же название в нескольких полях — одно место)."""
        new = {}
        for name in self.place_fields:
            place = self.cleaned_data.get(name)
            if place is not None and place.pk is None:
                label = place.label.lower()
                if label not in new:
                    place.save()
                    new[label] = place
                place = new[label]
            setattr(obj, name, place)


class FamilyForm(forms.ModelForm):
    class Meta:
        model = Family
        fields = ["name", "slug", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or make_slug(self.cleaned_data.get("name", ""), "family")
        if Family.objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Такой адрес уже занят")
        return slug


class FamilySettingsForm(FamilyForm):
    class Meta(FamilyForm.Meta):
        fields = ["name", "slug", "description", "root_person"]
        field_classes = {"root_person": PersonChoiceField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["root_person"].queryset = self.instance.people.all()


class PersonForm(PlacesMixin, forms.ModelForm):
    place_fields = ("birth_place", "death_place", "burial_place")
    birth_place = PlaceField("Место рождения")
    death_place = PlaceField("Место смерти")
    burial_place = PlaceField("Место захоронения")
    # В модели — is_living; в форме отмечают обратное: «Умер(ла)» открывает поля о смерти
    is_deceased = forms.BooleanField(label="Умер(ла)", required=False)
    death_fields = ("death_date", "death_place", "burial_place")

    class Meta:
        model = Person
        formfield_callback = fuzzy_date_formfield
        fields = ["last_name", "first_name", "middle_name", "maiden_name", "other_names", "gender",
                  "orig_lang", "orig_last_name", "orig_first_name", "orig_middle_name", "orig_maiden_name",
                  "birth_date", "death_date",
                  "occupation", "father", "mother", "child_order", "bio", "linked_person", "key"]
        field_classes = {"father": PersonChoiceField, "mother": PersonChoiceField,
                         "linked_person": PersonChoiceField}
        widgets = {"bio": forms.Textarea(attrs={"rows": 8}), "gender": forms.RadioSelect,
                   "other_names": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, family, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.family = family
        self.init_places(family)
        self.fields["is_deceased"].initial = not self.instance.is_living
        people = family.people.exclude(pk=self.instance.pk) if self.instance.pk else family.people.all()
        self.fields["father"].queryset = people.exclude(gender="F")
        self.fields["mother"].queryset = people.exclude(gender="M")
        self.fields["birth_date"].help_text = self.fields["death_date"].help_text = DATE_HELP
        self.fields["key"].required = False
        self.fields["key"].help_text = "Заполняется автоматически; латиница, используется в ссылках и YAML"
        # «Этот же человек в другой семье» — только из семей, которые пользователь видит
        visible = Family.objects.all() if user.is_superuser else user.families.all()
        self.fields["linked_person"].queryset = Person.objects.filter(family__in=visible).exclude(
            family=family).select_related("family")
        self.fields["linked_person"].label_from_instance = lambda p: f"{p.family.name}: {p.full_name} {p.lifespan}"
        if not self.fields["linked_person"].queryset.exists():
            del self.fields["linked_person"]

    def clean_key(self):
        key = self.cleaned_data.get("key")
        if key and Person.objects.filter(family=self.instance.family, key=key).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Такой ключ уже есть в семье")
        return key

    def clean_birth_place(self):
        return self.clean_place("birth_place")

    def clean_death_place(self):
        return self.clean_place("death_place")

    def clean_burial_place(self):
        return self.clean_place("burial_place")

    def clean(self):
        data = super().clean()
        if not any(data.get(f) for f in ("last_name", "first_name", "maiden_name", "orig_last_name",
                                         "orig_first_name")):
            raise forms.ValidationError("Укажите хотя бы имя или фамилию")
        deceased = data.get("is_deceased", False)
        self.instance.is_living = not deceased
        if not deceased:  # живой — сведения о смерти не сохраняем (без JS поля могли прийти заполненными)
            for f in self.death_fields:
                data[f] = None if f.endswith("place") else ""
        if any(data.get(f) for f in ("orig_last_name", "orig_first_name", "orig_middle_name", "orig_maiden_name")) \
                and not data.get("orig_lang"):
            self.add_error("orig_lang", "Укажите язык оригинального написания")
        return data

    def save(self, commit=True):
        person = super().save(commit=False)
        self.save_places(person)
        if commit:
            person.save()
        return person


class PartnershipForm(PlacesMixin, forms.ModelForm):
    place_fields = ("start_place",)
    start_place = PlaceField("Место")

    class Meta:
        model = Partnership
        formfield_callback = fuzzy_date_formfield
        fields = ["person2", "kind", "start_date", "start_place", "end_date", "divorced", "note", "order"]
        field_classes = {"person2": PersonChoiceField}
        labels = {"person2": "Супруг(а) / партнёр"}
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, person, **kwargs):
        super().__init__(*args, **kwargs)
        self.person = person
        self.init_places(person.family)
        self.fields["person2"].queryset = person.family.people.exclude(pk=person.pk)
        self.fields["start_date"].help_text = self.fields["end_date"].help_text = DATE_HELP
        if self.instance.pk:
            self.initial["person2"] = self.instance.other(person).pk

    def clean_person2(self):
        other = self.cleaned_data["person2"]
        dup = Partnership.objects.filter(Q(person1=self.person, person2=other) | Q(person1=other, person2=self.person))
        if dup.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Такой союз уже есть")
        return other

    def clean_start_place(self):
        return self.clean_place("start_place")

    def save(self, commit=True):
        union = super().save(commit=False)
        self.save_places(union)
        other = self.cleaned_data["person2"]
        if union.pk and union.person2_id == self.person.pk:
            union.person1 = other
            union.person2 = self.person
        else:
            union.person1, union.person2 = self.person, other
        union.family = self.person.family
        if commit:
            union.save()
        return union


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)] if data else single(data, initial)


class SourceForm(forms.ModelForm):
    class Meta:
        model = Source
        fields = ["archive", "title", "url", "reference", "status", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 4}), "status": forms.RadioSelect}

    def __init__(self, *args, person, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.person, self.instance.family = person, person.family
        self.fields["archive"] = forms.ChoiceField(label="Где найдено", choices=ARCHIVE_CHOICES, required=False)


class LifeEventForm(PlacesMixin, forms.ModelForm):
    place_fields = ("place",)
    place = PlaceField("Место")

    class Meta:
        model = LifeEvent
        formfield_callback = fuzzy_date_formfield
        fields = ["kind", "title", "date", "end_date", "place", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, person, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.person, self.instance.family = person, person.family
        self.init_places(person.family)
        self.fields["end_date"].help_text = "Для периода: учёба, служба, жизнь в городе"

    def clean_place(self, name="place"):
        return PlacesMixin.clean_place(self, name)

    def save(self, commit=True):
        event = super().save(commit=False)
        self.save_places(event)
        if commit:
            event.save()
        return event


class PhotoUploadForm(PlacesMixin, forms.Form):
    place_fields = ("place",)
    files = MultipleFileField(label="Файлы", widget=MultipleFileInput(attrs={"multiple": True, "accept": "image/*"}))
    kind = forms.ChoiceField(label="Тип", choices=Photo.KIND_CHOICES, initial="photo")
    title = forms.CharField(label="Название", max_length=200, required=False,
                            help_text="Для нескольких файлов — общее, к нему добавится номер")
    date = FuzzyDateField(label="Дата")
    place = PlaceField("Место")
    source = forms.CharField(label="Источник / где хранится оригинал", max_length=300, required=False)

    def __init__(self, *args, family, **kwargs):
        super().__init__(*args, **kwargs)
        self.init_places(family)

    def clean_place(self, name="place"):
        return PlacesMixin.clean_place(self, name)

    def clean_files(self):
        files = self.cleaned_data.get("files") or []
        if not files:
            raise forms.ValidationError("Выберите файлы")
        from PIL import Image
        for f in files:
            if f.size > settings.MAX_PHOTO_UPLOAD_BYTES:
                raise forms.ValidationError(
                    f"{f.name}: больше {settings.MAX_PHOTO_UPLOAD_BYTES // 1024 // 1024} МБ")
            try:
                Image.open(f).verify()
            except Exception:
                raise forms.ValidationError(f"{f.name}: это не изображение или файл повреждён")
            f.seek(0)
        return files


class PhotoForm(PlacesMixin, forms.ModelForm):
    place_fields = ("place",)
    place = PlaceField("Место")

    class Meta:
        model = Photo
        formfield_callback = fuzzy_date_formfield
        fields = ["kind", "title", "date", "place", "source", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.init_places(self.instance.family)
        self.fields["date"].help_text = DATE_HELP

    def clean_place(self, name="place"):
        return PlacesMixin.clean_place(self, name)

    def save(self, commit=True):
        photo = super().save(commit=False)
        self.save_places(photo)
        if commit:
            photo.save()
        return photo


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text", "is_note"]
        widgets = {"text": forms.Textarea(attrs={"rows": 3, "placeholder": "Воспоминание, уточнение, вопрос…"})}
        labels = {"text": "", "is_note": "Замечание для редакторов (увидят только они)"}


class InvitationForm(forms.ModelForm):
    days = forms.IntegerField(label="Действует, дней", min_value=1, max_value=90, initial=14)

    class Meta:
        model = Invitation
        fields = ["note", "role", "max_uses"]

    def __init__(self, *args, can_grant_owner=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not can_grant_owner:
            self.fields["role"].choices = [c for c in ROLE_CHOICES if c[0] != "owner"]

    def save(self, commit=True):
        inv = super().save(commit=False)
        inv.expires_at = timezone.now() + timedelta(days=self.cleaned_data["days"])
        if commit:
            inv.save()
        return inv


class MemberForm(forms.ModelForm):
    class Meta:
        model = Membership
        fields = ["role", "person"]
        field_classes = {"person": PersonChoiceField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["person"].queryset = self.instance.family.people.all()
        self.fields["person"].required = False

    def clean_person(self):
        person = self.cleaned_data.get("person")
        if person:
            other = Membership.objects.filter(family=self.instance.family, person=person).exclude(
                pk=self.instance.pk).select_related("user").first()
            if other:
                raise forms.ValidationError(f"Уже связан(а) с учётной записью «{other.user}»")
        return person


class AddMemberForm(forms.Form):
    username = forms.CharField(label="Логин существующего пользователя", max_length=150)
    role = forms.ChoiceField(label="Роль", choices=ROLE_CHOICES, initial="viewer")

    def clean_username(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(username__iexact=self.cleaned_data["username"].strip()).first()
        if not user:
            raise forms.ValidationError("Нет такого пользователя — отправьте ему приглашение")
        return user


class YamlForm(forms.Form):
    text = forms.CharField(label="YAML", required=False, widget=forms.Textarea(attrs={"rows": 30, "spellcheck": "false"}))
    upload = forms.FileField(label="или файл .yaml / .zip (с фотографиями)", required=False)
    prune = forms.BooleanField(label="Удалить людей и союзы, которых нет в файле", required=False)


class PlaceForm(forms.ModelForm):
    coords = forms.CharField(
        label="Координаты", required=False, max_length=100,
        help_text="Щёлкните по карте или вставьте из Google / Яндекс Карт или Википедии: 48.4647, 35.0462")
    merge_into = forms.ModelChoiceField(
        label="Объединить с другим местом", required=False, queryset=Place.objects.none(),
        help_text="Если это дубликат: все ссылки перейдут на выбранное место, а названия сохранятся в «других названиях»")

    class Meta:
        model = Place
        fields = ["name", "region", "orig_lang", "orig_name", "other_names", "note", "geo_precision", "key"]
        widgets = {"other_names": forms.Textarea(attrs={"rows": 3}), "note": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, family, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.family = family
        self.fields["coords"].initial = self.instance.coords_text
        self.fields["coords"].widget.attrs.update({"autocomplete": "off", "placeholder": "широта, долгота"})
        self.fields["geo_precision"].required = False
        self.fields["geo_precision"].help_text = "«Примерно» — если село исчезло или место известно лишь приблизительно"
        self.fields["key"].required = False
        self.fields["key"].help_text = "Заполняется автоматически; латиница, используется в ссылках и YAML"
        if self.instance.pk:
            self.fields["merge_into"].queryset = family.places.exclude(pk=self.instance.pk)
            self.fields["merge_into"].label_from_instance = lambda p: p.label
        else:
            del self.fields["merge_into"]

    def clean_key(self):
        key = self.cleaned_data.get("key")
        if key and Place.objects.filter(family=self.instance.family, key=key).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Такой ключ уже есть")
        return key

    def clean(self):
        data = super().clean()
        if data.get("orig_name") and not data.get("orig_lang"):
            self.add_error("orig_lang", "Укажите язык названия в оригинале")
        if not data.get("geo_precision"):
            data["geo_precision"] = "exact"
        return data

    def clean_coords(self):
        try:
            coords = geo.parse_coords(self.cleaned_data.get("coords"))
        except ValueError as e:
            raise forms.ValidationError(str(e))
        self.instance.lat, self.instance.lon = coords or (None, None)
        return coords
