from django.contrib import admin

from .models import (Activity, Comment, Family, Invitation, LifeEvent, Membership, Partnership, Person, Photo, PhotoTag, Source,
                     Place)


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    autocomplete_fields = ["user"]
    raw_id_fields = ["person"]


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "created_by", "created_at")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [MembershipInline]
    raw_id_fields = ["root_person"]


class LifeEventInline(admin.TabularInline):
    model = LifeEvent
    extra = 0
    fields = ("kind", "title", "date", "end_date", "place", "description")
    raw_id_fields = ["place"]


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    inlines = [LifeEventInline]
    list_display = ("full_name", "family", "key", "birth_date", "death_date", "gender")
    list_filter = ("family", "gender", "is_living")
    search_fields = ("last_name", "first_name", "middle_name", "maiden_name", "orig_last_name", "orig_first_name",
                     "key")
    raw_id_fields = ["father", "mother", "avatar", "linked_person", "birth_place", "death_place", "burial_place"]


@admin.register(Partnership)
class PartnershipAdmin(admin.ModelAdmin):
    list_display = ("__str__", "family", "kind", "start_date", "divorced")
    list_filter = ("family",)
    raw_id_fields = ["person1", "person2", "start_place"]


class TagInline(admin.TabularInline):
    model = PhotoTag
    extra = 0
    raw_id_fields = ["person"]


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ("__str__", "family", "kind", "date", "uploaded_by", "uploaded_at")
    list_filter = ("family", "kind")
    search_fields = ("title", "place__name", "key")
    raw_id_fields = ["place"]
    inlines = [TagInline]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("text", "family", "author", "is_note", "resolved", "created_at")
    list_filter = ("family", "is_note", "resolved")


admin.site.register(Membership)
admin.site.register(Invitation)


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("created_at", "family", "user", "verb", "target")
    list_filter = ("family",)


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "orig_name", "orig_lang", "lat", "lon", "family", "key")
    list_filter = ("family", "orig_lang")
    search_fields = ("name", "orig_name", "region", "other_names", "key")


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ("title", "person", "archive", "status", "family")
    list_filter = ("status", "archive", "family")
    search_fields = ("title", "reference", "note", "person__last_name")
