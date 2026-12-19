from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import LoginView, LogoutView, redirect_to_login
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import path
from django.views.decorators.csrf import ensure_csrf_cookie

from workflow.api import api
from workflow.models import Member, Tenant


@ensure_csrf_cookie
def index(request):
    if settings.LOCAL and not settings.EXTERNAL_STORAGE and not request.user.is_authenticated:
        tenant, _ = Tenant.objects.get_or_create(name="Local")
        user, created = get_user_model().objects.get_or_create(username="local-reviewer")
        if created:
            user.set_unusable_password()
            user.save()
        Member.objects.get_or_create(user=user, defaults={"tenant": tenant, "can_review": True})
        login(request, user)
    if not request.user.is_authenticated:
        return redirect_to_login("/", "/login/")
    return render(request, "index.html")


def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok")


urlpatterns = [
    path("", index),
    path("health/", health),
    path("api/", api.urls),
    path("login/", LoginView.as_view(template_name="login.html")),
    path("logout/", LogoutView.as_view(next_page="/login/")),
]
