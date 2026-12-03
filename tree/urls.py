from django.urls import path

from . import views, views_manage, views_photos

app_name = "tree"

urlpatterns = [
    path("", views.home, name="home"),
    path("new/", views.family_create, name="family_new"),
    path("yaml/", views_manage.yaml_editor, name="yaml_new"),
    path("photo/<int:pk>/<str:size>/", views_photos.photo_file, name="photo_file"),
    path("avatar/<int:person_pk>/<int:photo_pk>.jpg", views_photos.avatar, name="avatar"),
    path("invite/<str:token>/", views_manage.invite_accept, name="invite"),
    path("f/<slug:slug>/", views.family_detail, name="family"),
    path("f/<slug:slug>/tree/", views.tree_view, name="tree"),
    path("f/<slug:slug>/tree.json", views.tree_json, name="tree_json"),
    path("f/<slug:slug>/people/", views.people_list, name="people"),
    path("f/<slug:slug>/p/new/", views.person_edit, name="person_new"),
    path("f/<slug:slug>/p/<slug:key>/", views.person_detail, name="person"),
    path("f/<slug:slug>/p/<slug:key>/edit/", views.person_edit, name="person_edit"),
    path("f/<slug:slug>/p/<slug:key>/delete/", views.person_delete, name="person_delete"),
    path("f/<slug:slug>/p/<slug:key>/union/new/", views.partnership_edit, name="union_new"),
    path("f/<slug:slug>/p/<slug:key>/union/<int:pk>/", views.partnership_edit, name="union_edit"),
    path("f/<slug:slug>/me/", views_manage.set_me, name="set_me"),
    path("f/<slug:slug>/places/", views.places, name="places"),
    path("f/<slug:slug>/places/new/", views.place_edit, name="place_new"),
    path("f/<slug:slug>/places/<slug:key>/", views.place_detail, name="place"),
    path("f/<slug:slug>/places/<slug:key>/edit/", views.place_edit, name="place_edit"),
    path("f/<slug:slug>/photos/", views_photos.gallery, name="gallery"),
    path("f/<slug:slug>/photos/upload/", views_photos.photo_upload, name="photo_upload"),
    path("f/<slug:slug>/photos/<int:pk>/", views_photos.photo_detail, name="photo"),
    path("f/<slug:slug>/photos/<int:pk>/edit/", views_photos.photo_edit, name="photo_edit"),
    path("f/<slug:slug>/photos/<int:pk>/tags/", views_photos.photo_tags, name="photo_tags"),
    path("f/<slug:slug>/comment/", views.comment_add, name="comment_add"),
    path("f/<slug:slug>/comment/<int:pk>/", views.comment_action, name="comment_action"),
    path("f/<slug:slug>/notes/", views.notes, name="notes"),
    path("f/<slug:slug>/activity/", views.activity, name="activity"),
    path("f/<slug:slug>/members/", views_manage.members, name="members"),
    path("f/<slug:slug>/settings/", views_manage.family_settings, name="settings"),
    path("f/<slug:slug>/yaml/", views_manage.yaml_editor, name="yaml"),
    path("f/<slug:slug>/export.yaml", views_manage.export_yaml, name="export_yaml"),
    path("f/<slug:slug>/export.zip", views_manage.export_zip, name="export_zip"),
    path("f/<slug:slug>/export.ged", views_manage.export_gedcom, name="export_gedcom"),
]
