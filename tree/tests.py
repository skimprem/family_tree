import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Q
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import archives, dates, gedcom, geo, yamlio
from .models import Comment, Family, Invitation, LifeEvent, Membership, Partnership, Person, Photo, Place, Source

User = get_user_model()
DEMO = Path(__file__).resolve().parent.parent / "examples" / "demo-family.yaml"
TMP_MEDIA = tempfile.mkdtemp()


def jpeg_bytes(size=(64, 48), color=(120, 80, 40)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


class DatesTests(TestCase):
    def test_formats(self):
        cases = {
            "1890": (1890, None, None, ""), "05.1890": (1890, 5, None, ""),
            "12.05.1890": (1890, 5, 12, ""), "1890-05-12": (1890, 5, 12, ""),
            "ок. 1890": (1890, None, None, "about"), "~1890": (1890, None, None, "about"),
            "до 1917": (1917, None, None, "before"), "после 1945": (1945, None, None, "after"),
            "12 мая 1890": (1890, 5, 12, ""), "1890 г.": (1890, None, None, ""),
        }
        for text, (y, m, d, q) in cases.items():
            fd = dates.parse(text)
            self.assertEqual((fd.year, fd.month, fd.day, fd.qualifier), (y, m, d, q), text)

    def test_range_and_display(self):
        fd = dates.parse("1890-1895")
        self.assertEqual((fd.qualifier, fd.year_to), ("range", 1895))
        self.assertEqual(dates.parse("12.05.1890").display(), "12 мая 1890")
        self.assertEqual(dates.parse("ок. 1890").gedcom(), "ABT 1890")

    def test_invalid(self):
        for bad in ("31.02.1900", "13.1900", "завтра", "1890-1880"):
            with self.assertRaises(ValueError, msg=bad):
                dates.parse(bad)
        self.assertIsNone(dates.parse(""))


class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="pw-Strong-123")
        self.owner = User.objects.create_user("owner", password="pw-Strong-123")
        self.editor = User.objects.create_user("editor", password="pw-Strong-123")
        self.viewer = User.objects.create_user("viewer", password="pw-Strong-123")
        self.stranger = User.objects.create_user("stranger", password="pw-Strong-123")
        report = yamlio.import_data(yamlio.parse_yaml(DEMO.read_text()), user=self.admin)
        self.assertTrue(report.ok, report.errors)
        self.family = Family.objects.get(slug="demo")
        for user, role in ((self.owner, "owner"), (self.editor, "operator"), (self.viewer, "viewer")):
            Membership.objects.create(family=self.family, user=user, role=role)
        self.person = Person.objects.get(family=self.family, key="aleksey-1988")

    def login(self, user):
        self.client.force_login(user)


class PermissionTests(Base):
    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse("tree:family", args=["demo"]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])

    def test_stranger_does_not_see_family(self):
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("tree:family", args=["demo"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("tree:tree_json", args=["demo"])).status_code, 404)

    def test_viewer_reads_and_comments_but_cannot_edit(self):
        self.login(self.viewer)
        self.assertEqual(self.client.get(self.person.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(reverse("tree:person_edit", args=["demo", self.person.key])).status_code, 403)
        self.assertEqual(self.client.get(reverse("tree:person_new", args=["demo"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("tree:members", args=["demo"])).status_code, 403)
        r = self.client.post(reverse("tree:comment_add", args=["demo"]), {"person": self.person.pk, "text": "Привет"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Comment.objects.filter(person=self.person, is_note=False).count(), 1)

    def test_editor_edits_but_cannot_manage(self):
        self.login(self.editor)
        r = self.client.post(reverse("tree:person_new", args=["demo"]) + f"?rel=child&of={self.person.key}",
                             {"first_name": "Пётр", "last_name": "Воронцов", "gender": "M", "child_order": 0,
                              "father": self.person.pk})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        kid = Person.objects.get(family=self.family, first_name="Пётр")
        self.assertEqual(kid.father, self.person)
        self.assertEqual(self.client.get(reverse("tree:members", args=["demo"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("tree:yaml", args=["demo"])).status_code, 403)

    def test_owner_manages_but_yaml_is_admin_only(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("tree:members", args=["demo"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("tree:yaml", args=["demo"])).status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("tree:yaml", args=["demo"])).status_code, 200)

    def test_notes_visible_only_to_editors_and_author(self):
        Comment.objects.create(family=self.family, person=self.person, author=self.viewer, text="Неверная дата",
                               is_note=True)
        other = User.objects.create_user("viewer2", password="x")
        Membership.objects.create(family=self.family, user=other, role="viewer")
        for user, visible in ((self.viewer, True), (self.editor, True), (other, False)):
            self.login(user)
            r = self.client.get(self.person.get_absolute_url())
            self.assertEqual("Неверная дата" in r.content.decode(), visible, user.username)

    def test_viewer_cannot_resolve_note(self):
        note = Comment.objects.create(family=self.family, person=self.person, author=self.viewer, text="x",
                                      is_note=True)
        self.login(self.viewer)
        self.client.post(reverse("tree:comment_action", args=["demo", note.pk]), {"action": "resolve"})
        note.refresh_from_db()
        self.assertFalse(note.resolved)
        self.login(self.editor)
        self.client.post(reverse("tree:comment_action", args=["demo", note.pk]), {"action": "resolve"})
        note.refresh_from_db()
        self.assertTrue(note.resolved)

    def test_user_with_two_families_has_different_roles(self):
        """Друг создаёт свою семью (владелец), а в чужой — только зритель."""
        self.login(self.viewer)
        r = self.client.post(reverse("tree:family_new"), {"name": "Семья Зрителя", "slug": ""})
        self.assertEqual(r.status_code, 302)
        own = Family.objects.get(name="Семья Зрителя")
        self.assertEqual(own.role_of(self.viewer), "owner")
        self.assertEqual(self.family.role_of(self.viewer), "viewer")
        self.assertFalse(own.can_view(self.owner))


class RelationTests(Base):
    def test_cycle_rejected(self):
        self.login(self.editor)
        grandpa = Person.objects.get(family=self.family, key="nikolay-1925")
        url = reverse("tree:person_edit", args=["demo", grandpa.key])
        r = self.client.post(url, {"first_name": grandpa.first_name, "last_name": grandpa.last_name, "gender": "M",
                                   "child_order": 0, "father": self.person.pk, "key": grandpa.key})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "цикл")

    def test_add_father_links_child_and_marriage(self):
        self.login(self.editor)
        elena = Person.objects.get(family=self.family, key="elena-1990")
        Person.objects.create(family=self.family, first_name="Мама Елены", gender="F")
        mother = Person.objects.get(first_name="Мама Елены")
        elena.mother = mother
        elena.save()
        self.client.post(reverse("tree:person_new", args=["demo"]) + f"?rel=father&of={elena.key}",
                         {"first_name": "Отец", "last_name": "Лебедев", "gender": "M", "child_order": 0})
        elena.refresh_from_db()
        self.assertEqual(elena.father.first_name, "Отец")
        self.assertTrue(Partnership.objects.filter(person1=elena.father, person2=mother).exists())

    def test_tree_json(self):
        self.login(self.viewer)
        data = self.client.get(reverse("tree:tree_json", args=["demo"])).json()
        self.assertEqual(len(data["people"]), 14)
        self.assertEqual(len(data["unions"]), 5)
        self.assertFalse(data["can_edit"])
        sergey = next(p for p in data["people"] if p["key"] == "sergey-1955")
        self.assertEqual(sergey["years"], "р. 1955")


class YamlTests(Base):
    def test_roundtrip_into_new_family(self):
        data = yamlio.export_data(self.family)
        data["family"]["slug"] = "copy"
        text = yamlio.dump_yaml(data)
        report = yamlio.import_data(yamlio.parse_yaml(text), user=self.admin)
        self.assertTrue(report.ok, report.errors)
        copy = Family.objects.get(slug="copy")
        self.assertEqual(copy.people.count(), 14)
        self.assertEqual(copy.partnerships.count(), 5)
        again = yamlio.export_data(copy)
        again["family"]["slug"] = "demo"
        self.assertEqual(yamlio.dump_yaml(again), yamlio.dump_yaml(yamlio.export_data(self.family)))

    def test_reimport_changes_nothing(self):
        report = yamlio.import_data(yamlio.export_data(self.family), user=self.admin, family=self.family)
        self.assertEqual(report.summary(), "изменений нет")

    def test_errors_leave_db_untouched(self):
        data = yamlio.export_data(self.family)
        data["people"][0]["first_name"] = "Изменено"
        data["people"][1]["father"] = "nobody"
        data["people"][2]["birth"] = {"date": "31.02.1900"}
        report = yamlio.import_data(data, user=self.admin, family=self.family)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.errors), 2)
        self.assertFalse(Person.objects.filter(first_name="Изменено").exists())

    def test_cycle_in_yaml(self):
        data = {"family": {"slug": "cyc"}, "people": [{"key": "a", "father": "b"}, {"key": "b", "father": "a"}]}
        report = yamlio.import_data(data, user=self.admin)
        self.assertTrue(any("Цикл" in e for e in report.errors))

    def test_dry_run_and_prune(self):
        data = yamlio.export_data(self.family)
        data["people"] = [p for p in data["people"] if p["key"] != "dmitriy-1980"]
        data["partnerships"] = [u for u in data["partnerships"] if "irina-1957" not in u["partners"]]
        report = yamlio.import_data(data, family=self.family, prune=True, dry_run=True)
        self.assertEqual(report.deleted, {"partnerships": 1, "people": 1})
        self.assertTrue(self.family.people.filter(key="dmitriy-1980").exists())
        yamlio.import_data(data, family=self.family, prune=True)
        self.assertFalse(self.family.people.filter(key="dmitriy-1980").exists())

    def test_unknown_field_warning(self):
        data = yamlio.parse_yaml("family: {slug: w}\npeople:\n  - key: a\n    birth: {date: 1900, place: Тула, губ.}\n")
        report = yamlio.import_data(data, user=self.admin)
        self.assertTrue(report.ok)
        self.assertTrue(any("неизвестные поля" in w for w in report.warnings))

    def test_members_section_needs_admin(self):
        data = yamlio.export_data(self.family)
        data["members"] = [{"user": "stranger", "role": "viewer"}]
        report = yamlio.import_data(data, family=self.family, allow_members=False)
        self.assertFalse(self.family.can_view(self.stranger))
        self.assertTrue(report.warnings)

    def test_web_yaml_editor_check_then_apply(self):
        self.login(self.admin)
        url = reverse("tree:yaml", args=["demo"])
        text = yamlio.dump_yaml(yamlio.export_data(self.family)).replace("first_name: Алексей", "first_name: Алёша")
        r = self.client.post(url, {"text": text, "check": "1"})
        self.assertContains(r, "Проверка пройдена")
        self.assertEqual(Person.objects.get(pk=self.person.pk).first_name, "Алексей")
        self.client.post(url, {"text": text, "apply": "1"})
        self.assertEqual(Person.objects.get(pk=self.person.pk).first_name, "Алёша")

    def test_gedcom(self):
        text = gedcom.export(self.family)
        self.assertIn("1 NAME Алексей Сергеевич /Воронцов/", text)
        self.assertIn("2 DATE ABT 1898", text)
        self.assertEqual(text.count(" INDI"), 14)
        self.assertTrue(text.rstrip().endswith("0 TRLR"))


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class PhotoTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def upload(self, user, **extra):
        self.login(user)
        f = SimpleUploadedFile("старое фото.jpg", jpeg_bytes((800, 600)), content_type="image/jpeg")
        return self.client.post(reverse("tree:photo_upload", args=["demo"]),
                                {"files": [f], "kind": "photo", "title": "Свадьба", "date": "ок. 1953", **extra})

    def test_upload_thumbnail_and_access(self):
        r = self.upload(self.editor, person=self.person.key)
        self.assertEqual(r.status_code, 302)
        photo = Photo.objects.get()
        self.person.refresh_from_db()
        self.assertEqual(self.person.avatar, photo)  # первое фото человека становится портретом
        self.login(self.viewer)
        r = self.client.get(reverse("tree:photo_file", args=[photo.pk, "thumb"]))
        self.assertEqual(r.status_code, 200)
        thumb = Image.open(io.BytesIO(b"".join(r.streaming_content)))
        self.assertEqual(max(thumb.size), 360)
        r = self.client.get(reverse("tree:avatar", args=[self.person.pk, photo.pk]))
        self.assertEqual(r.status_code, 200)
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("tree:photo_file", args=[photo.pk, "thumb"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("tree:photo_file", args=[photo.pk, "original"])).status_code, 404)

    def test_viewer_cannot_upload_or_tag(self):
        self.assertEqual(self.upload(self.viewer).status_code, 403)
        self.upload(self.editor)
        photo = Photo.objects.get()
        self.login(self.viewer)
        r = self.client.post(reverse("tree:photo_tags", args=["demo", photo.pk]),
                             json.dumps({"action": "add", "person": self.person.pk, "x": 10, "y": 20}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_tagging(self):
        self.upload(self.editor)
        photo = Photo.objects.get()
        url = reverse("tree:photo_tags", args=["demo", photo.pk])
        r = self.client.post(url, json.dumps({"action": "add", "person": self.person.pk, "x": 150, "y": 20}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        tag = photo.tags.get()
        self.assertEqual((tag.x, tag.y), (100.0, 20.0))

    def test_not_an_image_rejected(self):
        self.login(self.editor)
        f = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        r = self.client.post(reverse("tree:photo_upload", args=["demo"]), {"files": [f], "kind": "photo"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Photo.objects.exists())

    def test_zip_export_import_with_photos(self):
        self.upload(self.editor, person=self.person.key)
        raw = yamlio.export_zip(self.family)
        names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        self.assertIn("family.yaml", names)
        self.assertTrue(any(n.startswith("photos/") for n in names))
        data, files = yamlio.load_bytes(raw, "backup.zip")
        data["family"]["slug"] = "restored"
        report = yamlio.import_data(data, user=self.admin, files=files)
        self.assertTrue(report.ok, report.errors)
        restored = Family.objects.get(slug="restored")
        self.assertEqual(restored.photos.count(), 1)
        p = restored.people.get(key=self.person.key)
        self.assertEqual(p.avatar, restored.photos.get())
        self.assertEqual(restored.photos.get().tags.get().person, p)


class InvitationTests(Base):
    def test_signup_via_invitation(self):
        self.login(self.owner)
        self.client.post(reverse("tree:members", args=["demo"]),
                         {"invite": "1", "note": "Тётя", "role": "viewer", "max_uses": 1, "days": 7})
        inv = Invitation.objects.get()
        self.client.logout()
        url = reverse("tree:invite", args=[inv.token])
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"username": "aunt", "display_name": "Тётя Валя",
                                   "password1": "Very-Long-Pass-42", "password2": "Very-Long-Pass-42"})
        self.assertEqual(r.status_code, 302)
        aunt = User.objects.get(username="aunt")
        self.assertEqual(self.family.role_of(aunt), "viewer")
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 410)  # одноразовая

    def test_existing_user_joins_and_cannot_be_downgraded(self):
        inv = Invitation.objects.create(family=self.family, role="viewer", expires_at="2999-01-01T00:00Z")
        self.login(self.editor)
        self.client.post(reverse("tree:invite", args=[inv.token]))
        self.assertEqual(Membership.objects.get(family=self.family, user=self.editor).role, "operator")


class LoginTests(TestCase):
    def setUp(self):
        User.objects.create_user("u", password="right-Pass-123")

    def test_login_and_lockout(self):
        url = reverse("login")
        r = self.client.post(url, {"username": "u", "password": "right-Pass-123"})
        self.assertEqual(r.status_code, 302)
        self.client.logout()
        with self.settings(LOGIN_FAILURE_LIMIT=3):
            for _ in range(3):
                self.client.post(url, {"username": "u", "password": "wrong"})
            r = self.client.post(url, {"username": "u", "password": "right-Pass-123"})
            self.assertContains(r, "Слишком много")

    def test_admin_login_goes_through_our_form(self):
        r = self.client.get("/admin/login/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/accounts/login/"))

    def test_next_is_safe(self):
        r = self.client.post(reverse("login") + "?next=https://evil.example/", {
            "username": "u", "password": "right-Pass-123", "next": "https://evil.example/"})
        self.assertNotIn("evil", r["Location"])


class PlaceAndOriginalNameTests(Base):
    def test_demo_places_created_from_text(self):
        """Старый YAML с местами-текстом: места появляются в справочнике, одинаковые названия — одно место."""
        moscow = Place.objects.get(family=self.family, name="Москва")
        self.assertEqual(moscow.born.count(), 3)
        self.assertEqual(moscow.unions.count(), 1)
        fedor = Person.objects.get(family=self.family, key="fedor-1898")
        self.assertEqual((fedor.birth_place.name, fedor.birth_place.region), ("д. Ольховка", "Тверская губ."))

    def edit_person(self, **extra):
        self.login(self.editor)
        p = Person.objects.get(family=self.family, key="nikolay-1925")
        data = {"first_name": p.first_name, "last_name": p.last_name, "middle_name": p.middle_name, "gender": "M",
                "child_order": 0, "key": p.key, "birth_date": p.birth_date, "death_date": p.death_date,
                "father": p.father_id, "mother": p.mother_id, **({} if p.is_living else {"is_deceased": "on"}), **extra}
        return self.client.post(reverse("tree:person_edit", args=["demo", p.key]), data), p

    def test_deceased_checkbox_controls_death_fields(self):
        p = Person.objects.get(family=self.family, key="nikolay-1925")
        self.login(self.editor)
        r = self.client.get(reverse("tree:person_edit", args=["demo", p.key]))
        self.assertRegex(r.content.decode(), r'<input type="checkbox" name="is_deceased"[^>]* checked')
        self.assertNotContains(r, 'name="is_living"')
        self.assertContains(r, "data-death")
        # сняли галочку — живой, сведения о смерти не сохраняются, даже если пришли
        r, _ = self.edit_person(is_deceased="", death_place="Москва", burial_place="Москва")
        self.assertEqual(r.status_code, 302, r.content[:3000])
        p.refresh_from_db()
        self.assertTrue(p.is_living)
        self.assertEqual((p.death_date, p.death_place, p.burial_place), ("", None, None))
        # отметили — умерший с датой и местом
        r, _ = self.edit_person(is_deceased="on", death_date="1990", death_place="Москва")
        self.assertEqual(r.status_code, 302, r.content[:3000])
        p.refresh_from_db()
        self.assertFalse(p.is_living)
        self.assertEqual((p.death_date, p.death_place.name), ("1990", "Москва"))

    def test_form_picks_existing_place_or_creates_new(self):
        n = Place.objects.filter(family=self.family).count()
        r, p = self.edit_person(birth_place="Москва", death_place="Дніпро, Україна", burial_place="Дніпро, Україна")
        self.assertEqual(r.status_code, 302, r.content[:3000])
        p.refresh_from_db()
        self.assertEqual(p.birth_place.name, "Москва")
        self.assertEqual(Place.objects.filter(family=self.family).count(), n + 1)  # одно новое на два поля
        self.assertEqual(p.death_place, p.burial_place)
        self.assertEqual(p.death_place.region, "Україна")

    def test_original_name_requires_language_and_is_searchable(self):
        r, _ = self.edit_person(orig_first_name="Микола")
        self.assertContains(r, "Укажите язык")
        r, p = self.edit_person(orig_lang="uk", orig_first_name="Микола", orig_middle_name="Федорович",
                                orig_last_name="Воронцов")
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.orig_full_name, "Воронцов Микола Федорович")
        self.login(self.viewer)
        r = self.client.get(reverse("tree:people", args=["demo"]) + "?q=микола", HTTP_ACCEPT="application/json")
        self.assertEqual([x["key"] for x in r.json()["results"]], ["nikolay-1925"])
        page = self.client.get(p.get_absolute_url())
        self.assertContains(page, "Воронцов Микола Федорович")
        data = self.client.get(reverse("tree:tree_json", args=["demo"])).json()
        nik = next(x for x in data["people"] if x["key"] == "nikolay-1925")
        self.assertEqual((nik["oname"], nik["osurname"]), ("Микола Федорович", "Воронцов"))

    def test_search_by_old_place_name(self):
        moscow = Place.objects.get(family=self.family, name="Москва")
        moscow.other_names = "Мосѓва-тест"
        moscow.save()
        self.login(self.viewer)
        r = self.client.get(reverse("tree:people", args=["demo"]) + "?q=мосѓва-тест", HTTP_ACCEPT="application/json")
        self.assertEqual(len(r.json()["results"]), 3)

    def test_merge_places(self):
        b = Place.objects.get(family=self.family, name="д. Ольховка", region="Тверская губ.")
        self.assertEqual(b.born.count(), 3)  # «д. Ольховка» из YAML сопоставилась с этим же местом
        a = Place.objects.create(family=self.family, name="Ольховка", orig_name="Вільхівка", orig_lang="uk")
        nik = Person.objects.get(family=self.family, key="nikolay-1925")
        nik.birth_place = a
        nik.save()
        self.login(self.editor)
        r = self.client.post(reverse("tree:place_edit", args=["demo", a.key]),
                             {"name": a.name, "key": a.key, "orig_lang": "uk", "orig_name": a.orig_name,
                              "merge_into": b.pk})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Place.objects.filter(pk=a.pk).exists())
        self.assertEqual(b.born.count(), 3)
        b.refresh_from_db()
        self.assertEqual(b.other_names_list, ["Ольховка", "Вільхівка"])  # названия дубля не теряются

    def test_place_pages_permissions(self):
        place = Place.objects.get(family=self.family, name="Тверь")
        self.login(self.viewer)
        self.assertContains(self.client.get(reverse("tree:places", args=["demo"])), "Тверь")
        self.assertContains(self.client.get(place.get_absolute_url()), "Умерли здесь")
        self.assertEqual(self.client.get(reverse("tree:place_edit", args=["demo", place.key])).status_code, 403)
        self.login(self.stranger)
        self.assertEqual(self.client.get(place.get_absolute_url()).status_code, 404)

    def test_yaml_places_and_original_roundtrip(self):
        data = yamlio.export_data(self.family)
        data["places"].append({"key": "dnipro", "name": "Днепр", "region": "Украина",
                               "original": {"lang": "uk", "name": "Дніпро"},
                               "other_names": ["Екатеринослав (до 1926)", "Днепропетровск (1926–2016)"]})
        person = next(p for p in data["people"] if p["key"] == "valentina-1930")
        person["original"] = {"lang": "uk", "first_name": "Валентина", "middle_name": "Петрівна",
                              "maiden_name": "Орлова"}
        person["birth"] = {"date": "1930", "place": "dnipro"}
        report = yamlio.import_data(data, user=self.admin, family=self.family)
        self.assertTrue(report.ok, report.errors)
        v = Person.objects.get(family=self.family, key="valentina-1930")
        self.assertEqual(v.birth_place.display, "Днепр (Дніпро)")
        self.assertEqual(v.orig_middle_name, "Петрівна")
        again = yamlio.export_data(self.family)
        self.assertIn({"lang": "uk", "name": "Дніпро"}, [p.get("original") for p in again["places"]])
        self.assertEqual(yamlio.import_data(again, family=self.family).summary(), "изменений нет")
        ged = gedcom.export(self.family)
        self.assertIn("3 ROMN Дніпро", ged)
        self.assertIn("1 NAME Валентина Петрівна /Орлова/", ged)

    def test_yaml_bad_language(self):
        data = {"family": {"slug": "x"}, "people": [{"key": "a", "original": {"lang": "xx", "first_name": "A"}}]}
        report = yamlio.import_data(data, user=self.admin)
        self.assertTrue(any("неизвестный язык" in e for e in report.errors))


class GeoTests(Base):
    def test_parse_coords_formats(self):
        for text, expected in [
            ("48.4647, 35.0462", (48.4647, 35.0462)),
            ("48,4647 35,0462", (48.4647, 35.0462)),
            ("48°27′53″N 35°02′46″E", (48.464722, 35.046111)),
            ("48°27′53″ с. ш. 35°02′46″ в. д.", (48.464722, 35.046111)),
            ("N48.4647 E35.0462", (48.4647, 35.0462)),
            ("35.0462E 48.4647N", (48.4647, 35.0462)),
            ("40.7128° N, 74.0060° W", (40.7128, -74.006)),
            ("-33.86; 151.2", (-33.86, 151.2)),
        ]:
            self.assertEqual(geo.parse_coords(text), expected, text)
        self.assertIsNone(geo.parse_coords("  "))
        for bad in ("4835", "91, 10", "10, 181", "48°75′ N 35° E", "Днепр"):
            with self.assertRaises(ValueError, msg=bad):
                geo.parse_coords(bad)

    def place_post(self, place, **extra):
        data = {"name": place.name, "region": place.region, "key": place.key, "geo_precision": "exact", **extra}
        return self.client.post(reverse("tree:place_edit", args=["demo", place.key]), data)

    def test_place_form_coords(self):
        place = Place.objects.get(family=self.family, name="Калинин")
        self.login(self.editor)
        page = self.client.get(reverse("tree:place_edit", args=["demo", place.key]))
        self.assertContains(page, "data-place-picker")
        self.assertContains(page, 'id="map-config"')
        r = self.place_post(place, coords="непонятно")
        self.assertContains(r, "Не удалось разобрать")
        place.refresh_from_db()
        self.assertFalse(place.has_coords)
        r = self.place_post(place, coords="56°51′ с. ш. 35°54′ в. д.", geo_precision="approx")
        self.assertEqual(r.status_code, 302)
        place.refresh_from_db()
        self.assertEqual((place.lat, place.lon, place.geo_precision), (56.85, 35.9, "approx"))
        self.login(self.viewer)
        page = self.client.get(place.get_absolute_url())
        self.assertContains(page, "data-place-map")
        self.assertContains(page, "56.85, 35.9")
        listing = self.client.get(reverse("tree:places", args=["demo"]) + "?nocoords=1")
        self.assertNotContains(listing, ">Калинин<")
        self.login(self.editor)
        self.assertEqual(self.place_post(place, coords="").status_code, 302)   # пустое поле — координаты убраны
        place.refresh_from_db()
        self.assertFalse(place.has_coords)

    def test_merge_keeps_coords(self):
        a = Place.objects.create(family=self.family, name="Калинин-дубль", lat=56.86, lon=35.9)
        b = Place.objects.get(family=self.family, name="Калинин")
        a.merge_into(b)
        b.refresh_from_db()
        self.assertEqual((b.lat, b.lon), (56.86, 35.9))

    def test_yaml_and_gedcom_coords(self):
        data = yamlio.export_data(self.family)
        tver = next(p for p in data["places"] if p["name"] == "Тверь")
        tver["coords"] = [56.8587, 35.9176]
        moscow = next(p for p in data["places"] if p["name"] == "Москва")
        moscow["coords"], moscow["precision"] = "55°45′ с. ш. 37°37′ в. д.", "region"
        report = yamlio.import_data(data, user=self.admin, family=self.family)
        self.assertTrue(report.ok, report.errors)
        m = Place.objects.get(family=self.family, name="Москва")
        self.assertEqual((m.lat, m.lon, m.geo_precision), (55.75, 37.616667, "region"))
        again = yamlio.export_data(self.family)
        self.assertIn([56.8587, 35.9176], [p.get("coords") for p in again["places"]])
        self.assertEqual(yamlio.import_data(yamlio.parse_yaml(yamlio.dump_yaml(again)),
                                            family=self.family).summary(), "изменений нет")
        ged = gedcom.export(self.family)
        self.assertIn("3 MAP\n4 LATI N56.8587\n4 LONG E35.9176", ged)
        tver["coords"], moscow["precision"] = [91, 10], "rough"
        report = yamlio.import_data(data, user=self.admin, family=self.family, dry_run=True)
        self.assertFalse(report.ok)
        self.assertTrue(any("Широта" in e for e in report.errors), report.errors)
        self.assertTrue(any("precision" in e for e in report.errors), report.errors)


class ApproxDateTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def test_checkbox_round_trip(self):
        self.login(self.editor)
        p = Person.objects.get(family=self.family, key="nikolay-1925")
        url = reverse("tree:person_edit", args=["demo", p.key])
        base = {"first_name": p.first_name, "last_name": p.last_name, "middle_name": p.middle_name, "gender": "M",
                "child_order": 0, "key": p.key, "father": p.father_id, "mother": p.mother_id,
                "death_date_0": p.death_date}
        r = self.client.post(url, {**base, "birth_date_0": "1925", "birth_date_1": "on"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.birth_date, "ок. 1925")
        page = self.client.get(url)       # в форме: «1925» и отмеченная галочка
        self.assertContains(page, 'name="birth_date_0" value="1925"')
        self.assertRegex(page.content.decode(), r'name="birth_date_1"[^>]*checked')
        self.client.post(url, {**base, "birth_date_0": "1925"})   # галочку сняли
        p.refresh_from_db()
        self.assertEqual(p.birth_date, "1925")
        self.client.post(url, {**base, "birth_date_0": "до 1926", "birth_date_1": "on"})
        p.refresh_from_db()
        self.assertEqual(p.birth_date, "до 1926")   # уже неточная — «ок.» не добавляется
        r = self.client.post(url, {**base, "birth_date_0": "весной", "birth_date_1": "on"})
        self.assertContains(r, "не удалось распознать")

    @override_settings(MEDIA_ROOT=TMP_MEDIA)
    def test_photo_upload_approx_date(self):
        self.login(self.editor)
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), "white").save(buf, "JPEG")
        r = self.client.post(reverse("tree:photo_upload", args=["demo"]), {
            "files": SimpleUploadedFile("a.jpg", buf.getvalue(), "image/jpeg"), "kind": "photo",
            "date_0": "1950", "date_1": "on"})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        self.assertEqual(Photo.objects.filter(family=self.family).latest("pk").date, "ок. 1950")


class FamilyMapTests(Base):
    def map_data(self, query=""):
        r = self.client.get(reverse("tree:map", args=["demo"]) + query)
        self.assertEqual(r.status_code, 200)
        return r, r.context["map_data"]

    def test_map_data_and_access(self):
        self.login(self.viewer)
        r, data = self.map_data()
        self.assertContains(r, 'id="map-data"')
        self.assertLessEqual({"д. Ольховка", "Тверь", "Москва", "под Ржевом"}, {p["name"] for p in data["places"]})
        self.assertEqual(r.context["unmapped"], 1)            # Калинин без координат
        by_key = {p["key"]: p["id"] for p in data["people"]}
        tver = next(p["id"] for p in data["places"] if p["name"] == "Тверь")
        deaths = sorted((e["y"], e["who"][0]) for e in data["events"] if e["t"] == "death" and e["pl"] == tver)
        self.assertIn((1979, by_key["praskovya-1902"]), deaths)
        fedor = next(e for e in data["events"] if e["t"] == "birth" and e["who"] == [by_key["fedor-1898"]])
        self.assertEqual((fedor["y"], fedor["d"]), (1898, "ок. 1898"))
        union = next(e for e in data["events"] if e["t"] == "union" and e["y"] == 1923)
        self.assertEqual(set(union["who"]), {by_key["fedor-1898"], by_key["praskovya-1902"]})
        self.assertFalse(any(e["pl"] not in {p["id"] for p in data["places"]} for e in data["events"]))
        self.login(self.stranger)
        self.assertEqual(self.client.get(reverse("tree:map", args=["demo"])).status_code, 404)

    def test_map_focus_from_query(self):
        self.login(self.viewer)
        _, data = self.map_data("?line=anc&person=nikolay-1925")
        self.assertEqual(data["focus"], Person.objects.get(family=self.family, key="nikolay-1925").pk)
        self.assertEqual(data["line"], "anc")
        _, data = self.map_data()
        self.assertEqual(data["focus"], self.family.root_person_id)
        person = Person.objects.get(family=self.family, key="nikolay-1925")
        self.assertContains(self.client.get(person.get_absolute_url()), "Предки на карте")

    def test_map_without_coords(self):
        Place.objects.filter(family=self.family).update(lat=None, lon=None)
        self.login(self.editor)
        r, data = self.map_data()
        self.assertEqual(data["events"], [])
        self.assertContains(r, "Отметить места на карте")


class LifeEventTests(Base):
    def test_demo_events_timeline_and_route(self):
        nik = Person.objects.get(family=self.family, key="nikolay-1925")
        self.assertEqual([e.kind for e in nik.events.all()], ["education", "move", "work"])
        self.login(self.viewer)
        page = self.client.get(nik.get_absolute_url())
        self.assertContains(page, "Жизненный путь")
        kinds = [t["kind"] for t in page.context["timeline"]]
        self.assertEqual(kinds[0], "birth")
        self.assertEqual(kinds[-1], "death")
        self.assertIn("event", kinds)
        self.assertContains(page, "1946 — 1951")
        names = [r["name"] for r in page.context["route"]]   # Калинин без координат — в маршрут не попадает
        self.assertEqual(names[0], "д. Ольховка")
        self.assertIn("Санкт-Петербург", names)
        self.assertContains(page, 'data-route-map="life-route"')
        self.assertNotContains(page, "＋ событие")            # зритель не редактирует
        self.assertEqual(self.client.get(reverse("tree:event_new", args=["demo", nik.key])).status_code, 403)

    def test_add_edit_delete_event(self):
        p = Person.objects.get(family=self.family, key="sergey-1955")
        self.login(self.editor)
        url = reverse("tree:event_new", args=["demo", p.key])
        r = self.client.post(url, {"kind": "military", "title": "в/ч 12345", "date_0": "1973", "date_1": "on",
                                   "end_date_0": "1975", "place": "Мурманск, Россия"})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        e = p.events.get()
        self.assertEqual((e.date, e.end_date, e.place.label, e.family_id), ("ок. 1973", "1975", "Мурманск, Россия",
                                                                         self.family.pk))
        self.assertEqual(e.when, "ок. 1973 — 1975")
        r = self.client.post(reverse("tree:event_edit", args=["demo", p.key, e.pk]),
                             {"kind": "military", "date_0": "1976", "end_date_0": "1975"})
        self.assertContains(r, "Окончание раньше начала")
        self.client.post(reverse("tree:event_edit", args=["demo", p.key, e.pk]), {"delete": "1"})
        self.assertFalse(p.events.exists())
        other = Person.objects.get(family=self.family, key="nikolay-1925")
        foreign = other.events.first()
        self.assertEqual(self.client.get(reverse("tree:event_edit", args=["demo", p.key, foreign.pk])).status_code, 404)

    def test_family_map_has_life_events(self):
        self.login(self.viewer)
        data = self.client.get(reverse("tree:map", args=["demo"])).context["map_data"]
        life = [e for e in data["events"] if e["t"] == "life"]
        self.assertTrue(any(e["label"] == "Эвакуация" and e["y"] == 1941 for e in life))
        place = Place.objects.get(family=self.family, key="sverdlovsk")
        self.assertContains(self.client.get(place.get_absolute_url()), "События жизни")

    def test_yaml_roundtrip_and_old_files(self):
        data = yamlio.export_data(self.family)
        nik = next(p for p in data["people"] if p["key"] == "nikolay-1925")
        self.assertEqual(nik["events"][0]["place"], "leningrad")
        self.assertEqual(yamlio.import_data(yamlio.parse_yaml(yamlio.dump_yaml(data)),
                                            family=self.family).summary(), "изменений нет")
        del nik["events"]                                    # старый файл без events — события не трогаем
        self.assertTrue(yamlio.import_data(data, family=self.family).ok)
        self.assertEqual(LifeEvent.objects.filter(person__key="nikolay-1925").count(), 3)
        nik["events"] = [{"kind": "award", "title": "медаль «За отвагу»", "date": "1945"}]
        report = yamlio.import_data(data, family=self.family)
        self.assertIn("события жизни — 1", report.summary())
        self.assertEqual(list(LifeEvent.objects.filter(person__key="nikolay-1925").values_list("kind", flat=True)),
                         ["award"])
        nik["events"] = [{"kind": "flight", "date": "весной"}]
        report = yamlio.import_data(data, family=self.family, dry_run=True)
        self.assertTrue(any("kind" in e for e in report.errors) and any("date" in e for e in report.errors),
                        report.errors)

    def test_gedcom_events(self):
        ged = gedcom.export(self.family)
        self.assertIn("1 EDUC Ленинградский инженерно-строительный институт\n2 DATE FROM 1946 TO 1951", ged)
        self.assertIn("1 EVEN\n2 TYPE Военная служба: Калининский фронт\n2 DATE FROM AUG 1941 TO 1943", ged)
        self.assertIn("1 OCCU кузница", ged)

    def test_merge_moves_events(self):
        a = Place.objects.create(family=self.family, name="Ленинград")
        e = LifeEvent.objects.create(person=Person.objects.get(family=self.family, key="sergey-1955"), place=a)
        a.merge_into(Place.objects.get(family=self.family, key="leningrad"))
        e.refresh_from_db()
        self.assertEqual(e.place.key, "leningrad")


class ThisIsMeTests(Base):
    def press(self, person, **extra):
        return self.client.post(reverse("tree:set_me", args=["demo"]), {"person": person.pk, **extra}, follow=True)

    def test_link_unlink_and_feedback(self):
        nik = Person.objects.get(family=self.family, key="nikolay-1925")
        self.login(self.viewer)
        r = self.press(nik)
        self.assertContains(r, "вы — Воронцов Николай Фёдорович")          # сообщение
        self.assertContains(r, "✓ Это вы")                                   # отметка на карточке
        self.assertContains(r, "Моя карточка: ")                             # пункт меню
        self.assertEqual(Membership.objects.get(user=self.viewer, family=self.family).person, nik)
        profile = self.client.get(reverse("profile"))
        self.assertContains(profile, "Это вы: <a href=\"%s\">" % nik.get_absolute_url())
        r = self.press(nik, action="unset")
        self.assertContains(r, "Связь снята")
        self.assertIsNone(Membership.objects.get(user=self.viewer, family=self.family).person)
        self.assertContains(self.client.get(reverse("profile")), "Не отмечено, кто вы в древе")

    def test_person_taken_by_other_account(self):
        nik = Person.objects.get(family=self.family, key="nikolay-1925")
        self.login(self.viewer)
        self.press(nik)
        self.login(self.editor)
        r = self.press(nik)
        self.assertContains(r, "уже связан(а) с учётной записью «viewer»")
        self.assertIsNone(Membership.objects.get(user=self.editor, family=self.family).person)
        self.assertNotContains(r, ">Это я</button>")
        self.assertContains(r, "👤 viewer")
        self.press(nik, action="unset")                                        # чужую связь не снять
        self.assertEqual(Membership.objects.get(user=self.viewer, family=self.family).person, nik)

    def test_admin_without_membership(self):
        """Семья загружена администратором из YAML — членства нет, но «Это я» работает."""
        self.assertFalse(Membership.objects.filter(user=self.admin, family=self.family).exists())
        self.login(self.admin)
        r = self.press(self.person)
        self.assertContains(r, "✓ Это вы")
        m = Membership.objects.get(user=self.admin, family=self.family)
        self.assertEqual((m.person, m.role), (self.person, "viewer"))
        self.assertEqual(self.family.role_of(self.admin), "owner")             # права админа не уменьшились

    def test_members_page_rejects_duplicate(self):
        nik = Person.objects.get(family=self.family, key="nikolay-1925")
        Membership.objects.filter(user=self.viewer, family=self.family).update(person=nik)
        m = Membership.objects.get(user=self.editor, family=self.family)
        self.login(self.owner)
        r = self.client.post(reverse("tree:members", args=["demo"]),
                             {"member": m.pk, f"m{m.pk}-role": "operator", f"m{m.pk}-person": nik.pk}, follow=True)
        self.assertContains(r, "Уже связан(а) с учётной записью «viewer»")
        m.refresh_from_db()
        self.assertIsNone(m.person)


class TreePdfTests(Base):
    def test_tree_page_has_pdf_export(self):
        from django.contrib.staticfiles import finders
        self.login(self.viewer)
        r = self.client.get(reverse("tree:tree", args=["demo"]))
        self.assertContains(r, 'id="pdf-export"')
        self.assertContains(r, "js/treepdf.js")
        for path in ("vendor/jspdf/jspdf.umd.min.js", "vendor/svg2pdf/svg2pdf.umd.min.js",
                     "vendor/fonts/PTSerif-Regular.ttf", "vendor/fonts/PTSans-Bold.ttf"):
            self.assertContains(r, path)
            self.assertIsNotNone(finders.find(path), path)


class SiblingWithoutParentsTests(Base):
    def test_male_surname(self):
        from .views import _male_surname
        for f, m in (("Смирнова", "Смирнов"), ("Вяземская", "Вяземский"), ("Ильина", "Ильин"),
                     ("Ким", "Ким"), ("Шевченко", "Шевченко"), ("", "")):
            self.assertEqual(_male_surname(f), m)

    def add_sibling(self, anchor, **data):
        self.login(self.editor)
        post = {"first_name": "Пётр", "gender": "M", "child_order": 0}
        post.update(data)
        return self.client.post(reverse("tree:person_new", args=["demo"]) + f"?rel=sibling&of={anchor.key}", post)

    def test_button_and_notice_for_person_without_parents(self):
        olga = Person.objects.get(family=self.family, key="olga-1958")
        self.login(self.editor)
        self.assertContains(self.client.get(olga.get_absolute_url()), "rel=sibling")
        r = self.client.get(reverse("tree:person_new", args=["demo"]) + f"?rel=sibling&of={olga.key}")
        self.assertContains(r, "отец без имени")
        self.assertEqual(r.context["form"].initial["last_name"], "")  # пол нового человека заранее неизвестен
        r = self.client.get(reverse("tree:person_new", args=["demo"]) + f"?rel=sibling&of={self.person.key}")
        self.assertNotContains(r, "отец без имени")
        fedor = Person.objects.get(family=self.family, key="fedor-1898")
        r = self.client.get(reverse("tree:person_new", args=["demo"]) + f"?rel=sibling&of={fedor.key}")
        self.assertEqual(r.context["form"].initial["last_name"], "Воронцов")

    def test_placeholder_father_links_both(self):
        olga = Person.objects.get(family=self.family, key="olga-1958")
        n = Person.objects.count()
        r = self.add_sibling(olga)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Person.objects.count(), n + 2)
        olga.refresh_from_db()
        petr = Person.objects.get(first_name="Пётр")
        father = olga.father
        self.assertEqual((father.first_name, father.last_name, father.gender), ("", "Смирнов", "M"))  # фамилия при рождении, не мужа
        self.assertIn("автоматически", father.bio)
        self.assertEqual(petr.father, father)
        self.assertIn(petr, olga.siblings())
        self.assertEqual(olga.mother, None)
        # отца можно дополнить — братья и сёстры сохраняются
        father.first_name, father.last_name = "Иван", "Смирнов"
        father.save()
        self.assertIn(olga, Person.objects.get(pk=petr.pk).siblings())

    def test_chosen_parents_become_common(self):
        olga = Person.objects.get(family=self.family, key="olga-1958")
        dad = Person.objects.create(family=self.family, first_name="Иван", last_name="Смирнов", gender="M")
        n = Person.objects.count()
        self.add_sibling(olga, father=dad.pk)
        olga.refresh_from_db()
        self.assertEqual(Person.objects.count(), n + 1)
        self.assertEqual(olga.father, dad)
        self.assertEqual(Person.objects.get(first_name="Пётр").father, dad)

    def test_chosen_parent_cannot_be_descendant(self):
        olga = Person.objects.get(family=self.family, key="olga-1958")
        r = self.add_sibling(olga, father=self.person.pk)  # сын Ольги
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "цикл")
        olga.refresh_from_db()
        self.assertIsNone(olga.father)
        self.assertFalse(Person.objects.filter(first_name="Пётр").exists())

    def test_sibling_with_parents_unchanged(self):
        n = Person.objects.count()
        sergey = Person.objects.get(key="sergey-1955")
        self.add_sibling(self.person, father=sergey.pk, mother=self.person.mother_id)
        self.assertEqual(Person.objects.count(), n + 1)
        self.assertIn(self.person, Person.objects.get(first_name="Пётр").siblings())


class KinshipTests(Base):
    def kin(self, a, b):
        from .kinship import family_graph, relations
        g = family_graph(self.family)
        pa, pb = (Person.objects.get(family=self.family, key=k) for k in (a, b))
        return relations(g, pa.pk, pb.pk)

    def test_terms(self):
        from .kinship import term
        cases = {(0, 1, "F"): "дочь", (0, 3, "M"): "правнук", (3, 0, "F"): "прабабушка",
                 (2, 1, "F"): "тётя", (3, 1, "M"): "двоюродный дедушка", (1, 3, "F"): "внучатая племянница",
                 (2, 2, "M"): "двоюродный брат", (3, 3, "F"): "троюродная сестра", (3, 2, "M"): "двоюродный дядя",
                 (2, 3, "F"): "двоюродная племянница", (4, 2, "M"): "троюродный дедушка",
                 (2, 4, "M"): "троюродный внук", (1, 1, "U"): "брат или сестра"}
        for (a, b, g), want in cases.items():
            self.assertEqual(term(a, b, g)[0], want, (a, b, g))
        self.assertEqual(term(1, 3, "M")[1], ["двоюродный внук"])
        self.assertEqual(term(1, 1, "M", "father")[0], "единокровный брат")
        self.assertEqual(term(1, 1, "F", "mother")[0], "единоутробная сестра")
        self.assertEqual(term(1, 1, "F", "full")[0], "родная сестра")

    def test_demo_family(self):
        # Алексей — внук Николая; Мария — сестра Николая
        r = self.kin("aleksey-1988", "mariya-1928")[0]
        self.assertEqual((r["a"], r["b"], r["term"], r["back"]), (3, 1, "двоюродная бабушка", "внучатый племянник"))
        self.assertEqual(len(r["ancestors"]), 2)                  # Фёдор и Прасковья — одна линия
        self.assertEqual(len(r["path"]), 5)                       # Алексей, Сергей, Николай, Фёдор, Мария
        self.assertEqual(self.kin("aleksey-1988", "anna-1991")[0]["term"], "родная сестра")
        self.assertEqual(self.kin("aleksey-1988", "dmitriy-1980")[0]["term"], "единокровный брат")
        self.assertEqual(self.kin("sofya-2019", "fedor-1898")[0]["term"], "прапрадедушка")
        self.assertEqual(self.kin("aleksey-1988", "elena-1990"), [])   # жена — не кровная родня

    def test_page_and_person_card(self):
        self.login(self.viewer)
        url = reverse("tree:kinship", args=["demo"])
        r = self.client.get(url + "?a=aleksey-1988&b=mariya-1928")
        self.assertContains(r, "двоюродная бабушка")
        self.assertContains(r, "внучатый племянник")
        self.assertContains(r, "двоюродный внук")                 # другое название
        r = self.client.get(url + "?a=aleksey-1988&b=elena-1990")
        self.assertContains(r, "жена")
        self.assertContains(r, url)                               # пустая страница без ошибок
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url + "?a=nope&b=aleksey-1988").status_code, 200)
        # «Это я» → на карточке «кем приходится вам»
        Membership.objects.filter(user=self.viewer).update(person=self.person)
        r = self.client.get(Person.objects.get(key="mariya-1928").get_absolute_url())
        self.assertContains(r, "Кем приходится вам: <b>двоюродная бабушка</b>")
        stranger = Person.objects.create(family=self.family, first_name="Чужой", gender="M")
        r = self.client.get(stranger.get_absolute_url())
        self.assertContains(r, "Родства с вами в древе не найдено")
        self.login(self.stranger)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_age_note(self):
        dad = Person.objects.get(key="sergey-1955")
        uncle = Person.objects.create(family=self.family, first_name="Младший", gender="M", birth_date="1990",
                                      father=dad.father, mother=dad.mother)
        self.login(self.viewer)
        r = self.client.get(reverse("tree:kinship", args=["demo"]) + f"?a=aleksey-1988&b={uncle.key}")
        self.assertContains(r, "дядя")
        self.assertContains(r, "моложе на 2 года, но по родству — из старшего поколения")


class InLawTests(Base):
    def p(self, key):
        return Person.objects.get(family=self.family, key=key)

    def rel(self, a, b):
        from .kinship import family_graph, in_law
        self.graph = family_graph(self.family)
        self.unions = list(Partnership.objects.filter(family=self.family).values_list(
            "person1_id", "person2_id", "divorced"))
        r = in_law(self.graph, self.unions, self.p(a).pk, self.p(b).pk)
        return (r[0]["term"], r[0]["back"]) if r else None

    def test_genitive(self):
        from .kinship import genitive
        for nom, gen in (("двоюродный брат", "двоюродного брата"), ("прабабушка", "прабабушки"),
                         ("внучатая племянница", "внучатой племянницы"), ("родная сестра", "родной сестры"),
                         ("праправнук", "праправнука"), ("тётя", "тёти"), ("дочь", "дочери")):
            self.assertEqual(genitive(nom), gen)

    def test_demo(self):
        # Елена — жена Алексея; Сергей и Ольга — его родители, Анна — сестра, Дмитрий — брат по отцу,
        # Ирина — другая жена Сергея, Валентина — бабушка, Мария — двоюродная бабушка
        cases = {("elena-1990", "sergey-1955"): ("свёкор", "невестка"),
                 ("elena-1990", "olga-1958"): ("свекровь", "невестка"),
                 ("elena-1990", "anna-1991"): ("золовка", "невестка"),
                 ("elena-1990", "dmitriy-1980"): ("деверь", "невестка"),
                 ("aleksey-1988", "irina-1957"): ("бывшая жена отца", "сын бывшего мужа"),  # развод
                 ("valentina-1930", "elena-1990"): ("жена внука", "бабушка мужа"),
                 ("mariya-1928", "elena-1990"): ("жена внучатого племянника", "двоюродная бабушка мужа"),
                 ("olga-1958", "irina-1957"): ("бывшая жена мужа", "жена бывшего мужа")}
        for (a, b), want in cases.items():
            self.assertEqual(self.rel(a, b), want, (a, b))
        # без развода — мачеха и пасынок
        irina = self.p("irina-1957")
        Partnership.objects.filter(Q(person1=irina) | Q(person2=irina)).update(divorced=False)
        self.assertEqual(self.rel("aleksey-1988", "irina-1957"), ("мачеха", "пасынок"))

    def test_wife_side_and_two_marriages(self):
        F = self.family
        elena = self.p("elena-1990")
        dad = Person.objects.create(family=F, first_name="Отец Елены", gender="M")
        mom = Person.objects.create(family=F, first_name="Мать Елены", gender="F")
        sis = Person.objects.create(family=F, first_name="Сестра Елены", gender="F", father=dad, mother=mom)
        bro = Person.objects.create(family=F, first_name="Брат Елены", gender="M", father=dad, mother=mom)
        sis_husband = Person.objects.create(family=F, first_name="Муж сестры", gender="M")
        elena.father, elena.mother = dad, mom
        elena.save()
        Partnership.objects.create(family=F, person1=sis_husband, person2=sis)
        Partnership.objects.create(family=F, person1=dad, person2=mom)
        self.assertEqual(self.rel("aleksey-1988", dad.key), ("тесть", "зять"))
        self.assertEqual(self.rel("aleksey-1988", mom.key), ("тёща", "зять"))
        self.assertEqual(self.rel("aleksey-1988", bro.key), ("шурин", "зять"))
        self.assertEqual(self.rel("aleksey-1988", sis.key), ("свояченица", "зять"))
        self.assertEqual(self.rel("aleksey-1988", sis_husband.key), ("свояк", "свояк"))
        self.assertEqual(self.rel("sergey-1955", dad.key), ("сват", "сват"))
        self.assertEqual(self.rel("olga-1958", mom.key), ("сватья", "сватья"))
        self.assertEqual(self.rel("sergey-1955", bro.key), ("брат невестки", "отец зятя"))

    def test_page_and_card(self):
        self.login(self.viewer)
        r = self.client.get(reverse("tree:kinship", args=["demo"]) + "?a=elena-1990&b=olga-1958")
        self.assertContains(r, "свекровь")
        self.assertContains(r, "свойство")
        Membership.objects.filter(user=self.viewer).update(person=self.p("elena-1990"))
        r = self.client.get(self.p("sergey-1955").get_absolute_url())
        self.assertContains(r, "Кем приходится вам: <b>свёкор</b>")


class KinshipTreeModeTests(Base):
    def test_json_for_tree(self):
        self.login(self.viewer)
        url = reverse("tree:kinship", args=["demo"])
        data = self.client.get(url + "?a=aleksey-1988&b=mariya-1928", HTTP_ACCEPT="application/json").json()
        line = data["lines"][0]
        self.assertEqual((line["term"], line["back"], line["kind"]), ("двоюродная бабушка", "внучатый племянник", "blood"))
        keys = dict(Person.objects.filter(family=self.family).values_list("pk", "key"))
        self.assertEqual([keys[i] for i in line["path"]],
                         ["aleksey-1988", "sergey-1955", "nikolay-1925", "fedor-1898", "mariya-1928"])
        data = self.client.get(url + "?a=aleksey-1988&b=elena-1990", HTTP_ACCEPT="application/json").json()
        self.assertEqual(data["lines"][0]["term"], "жена")
        data = self.client.get(url + "?a=elena-1990&b=olga-1958", HTTP_ACCEPT="application/json").json()
        self.assertEqual((data["lines"][0]["term"], data["lines"][0]["kind"]), ("свекровь", "inlaw"))
        self.assertEqual(self.client.get(url + "?a=nope", HTTP_ACCEPT="application/json").json()["lines"], [])

    def test_tree_page_has_mode(self):
        self.login(self.viewer)
        Membership.objects.filter(user=self.viewer).update(person=self.person)
        r = self.client.get(reverse("tree:tree", args=["demo"]))
        self.assertContains(r, 'id="kin-toggle"')
        self.assertContains(r, f'data-me-id="{self.person.pk}"')
        r = self.client.get(reverse("tree:kinship", args=["demo"]) + "?a=aleksey-1988&b=mariya-1928")
        self.assertContains(r, "kin=aleksey-1988,mariya-1928")


class ArchiveSearchTests(Base):
    def nikolay(self):
        return Person.objects.get(family=self.family, key="nikolay-1925")

    def test_name_variants(self):
        p = Person(last_name="Сермягин", first_name="Тимофей", middle_name="Васильевич", birth_date="1905",
                   other_names="Серемягин\nСеремягин Тимофей Васильевич\nСермягин\nСерёмягин Тимофей")
        v = [(q.last, q.first, q.middle) for q in archives.name_variants(p)]
        self.assertEqual(v, [("Сермягин", "Тимофей", "Васильевич"), ("Серемягин", "Тимофей", "Васильевич"),
                             ("Серёмягин", "Тимофей", "")])  # повторы убраны, «Фамилия Имя» — без отчества
        self.assertEqual(archives.name_variants(p)[0].year, 1905)
        w = Person(last_name="Иванова", first_name="Анна", maiden_name="Петрова", orig_lang="uk",
                   orig_last_name="Іванова", orig_first_name="Ганна", birth_date="ок. 1910")
        qs = archives.name_variants(w)
        self.assertEqual([q.last for q in qs], ["Иванова", "Петрова", "Іванова"])
        self.assertEqual((qs[0].year, qs[0].year_from, qs[0].year_to), (None, 1908, 1912))

    def test_links_use_name_and_year(self):
        p = Person(last_name="Сермягин", first_name="Тимофей", middle_name="Васильевич", birth_date="1905",
                   other_names="Серемягин")
        q = archives.name_variants(p)[0]
        self.assertIn("y=1905", archives.ARCHIVES["obd"].build(q))
        self.assertIn("f=%D0%A1%D0%B5%D1%80%D0%BC%D1%8F%D0%B3%D0%B8%D0%BD", archives.ARCHIVES["obd"].build(q))
        self.assertIn("q.birthLikeDate.from=1904", archives.ARCHIVES["familysearch"].build(q))
        about = archives.name_variants(Person(last_name="А", first_name="Б", birth_date="ок. 1905"))[0]
        self.assertNotIn("y=1905", archives.ARCHIVES["obd"].build(about))  # неточный год в ОБД не подставляем

    def test_groups_by_years(self):
        nik = self.nikolay()  # 1925–1998: война, репрессии, захоронения — сразу раскрыты; ПМВ — нет
        self.assertTrue({"ww2", "repr", "graves"} <= archives.relevant_groups(nik))
        self.assertNotIn("ww1", archives.relevant_groups(nik))
        groups = archives.search_links(nik)
        self.assertTrue(all(g["open"] for g in groups[:4]))
        self.assertFalse(groups[-1]["open"])  # свёрнутые — в конце

    def test_card_shows_search_only_for_deceased(self):
        self.login(self.viewer)
        r = self.client.get(self.nikolay().get_absolute_url())
        self.assertContains(r, "Искать в архивах")
        self.assertContains(r, "obd-memorial.ru/html/search.htm?f=")
        self.assertContains(r, 'class="type-in"')  # для сайтов без запроса в адресе — что ввести
        self.assertNotContains(r, "source/new")  # зритель находки не добавляет
        r = self.client.get(self.person.get_absolute_url())  # живой
        self.assertNotContains(r, "obd-memorial.ru")

    def test_source_crud_and_event(self):
        nik = self.nikolay()
        url = reverse("tree:source_new", args=["demo", nik.key])
        self.login(self.viewer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.editor)
        r = self.client.get(url + "?archive=obd")
        self.assertContains(r, '<option value="obd" selected>')
        r = self.client.post(url, {"archive": "obd", "title": "Донесение о потерях", "status": "sure",
                                   "url": "https://obd-memorial.ru/html/info.htm?id=1", "reference": "ЦАМО, ф. 58"})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        s = Source.objects.get(person=nik)
        self.assertEqual((s.family, s.created_by, s.archive_name), (self.family, self.editor, "ОБД «Мемориал»"))
        r = self.client.get(nik.get_absolute_url())
        self.assertContains(r, "Донесение о потерях")
        self.assertContains(r, f"?source={s.pk}")
        r = self.client.get(reverse("tree:event_new", args=["demo", nik.key]) + f"?source={s.pk}")
        self.assertContains(r, '<option value="military" selected>')
        self.assertContains(r, "ЦАМО, ф. 58")
        r = self.client.post(reverse("tree:source_edit", args=["demo", nik.key, s.pk]), {"delete": "1"})
        self.assertFalse(Source.objects.filter(pk=s.pk).exists())

    def test_other_names_in_form_and_search(self):
        self.login(self.editor)
        nik = self.nikolay()
        r = self.client.get(reverse("tree:person_edit", args=["demo", nik.key]))
        self.assertContains(r, 'name="other_names"')
        nik.other_names = "Воронцев"
        nik.save()
        self.assertIn("воронцев", Person.objects.get(pk=nik.pk).search_text)

    def test_yaml_roundtrip(self):
        nik = self.nikolay()
        nik.other_names = "Воронцев\nВоронцов Николай Федорович"
        nik.save()
        Source.objects.create(person=nik, title="Наградной лист", archive="podvig", status="sure",
                              reference="ЦАМО, ф. 33")
        Source.objects.create(person=nik, title="Однофамилец", archive="obd", status="no")
        data = yamlio.parse_yaml(yamlio.dump_yaml(yamlio.export_data(self.family)))
        item = next(p for p in data["people"] if p["key"] == nik.key)
        self.assertEqual(item["other_names"], ["Воронцев", "Воронцов Николай Федорович"])
        self.assertEqual([s["title"] for s in item["sources"]], ["Наградной лист", "Однофамилец"])
        self.assertEqual(yamlio.import_data(data, family=self.family).summary(), "изменений нет")
        item["sources"][1]["status"] = "maybe"
        item["sources"].append({"title": "x", "archive": "nope", "status": "??"})
        report = yamlio.import_data(data, family=self.family, dry_run=True)
        self.assertTrue(any("archive" in e for e in report.errors) and any("status" in e for e in report.errors))
        del item["sources"][2]
        report = yamlio.import_data(data, family=self.family)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(list(nik.sources.order_by("pk").values_list("status", flat=True)), ["sure", "maybe"])
