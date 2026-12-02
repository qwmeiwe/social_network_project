from django.contrib import admin
from django.urls import path

from identity_service.identity_service import views

urlpatterns = [
    path("health", views.health_check),
    path("health/", views.health_check),
    path("auth/register", views.register),
    path("auth/login", views.login),
    path("auth/me", views.current_user),
    path("profiles/<uuid:user_id>", views.public_profile),
    path("users/<uuid:user_id>", views.user_detail),
    path("admin/users", views.admin_users),
    path("admin/", admin.site.urls),
]

handler404 = "identity_service.identity_service.views.not_found"
handler500 = "identity_service.identity_service.views.server_error"
