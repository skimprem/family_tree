from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "Family Tree — администрирование"
admin.site.site_title = "Family Tree"

urlpatterns = [
    # Вход в админку — через общую форму (блокировка подбора, второй фактор)
    path("admin/login/", RedirectView.as_view(url="/accounts/login/?next=/admin/", query_string=False)),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("healthz", lambda r: HttpResponse("ok")),
    path("robots.txt", lambda r: HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")),
    path("", include("tree.urls")),
]
