from django.urls import path

from . import views

urlpatterns = [
    path("auth/otp/request", views.OtpRequestView.as_view(), name="otp-request"),
    path("auth/otp/verify", views.OtpVerifyView.as_view(), name="otp-verify"),
    path("auth/google", views.GoogleSignInView.as_view(), name="google-sign-in"),
    path("auth/refresh", views.RefreshView.as_view(), name="token-refresh"),
    path("auth/logout", views.LogoutView.as_view(), name="logout"),
    path("me", views.MeView.as_view(), name="me"),
    path("me/export", views.MeExportView.as_view(), name="me-export"),
    path("me/avatar", views.MeAvatarView.as_view(), name="me-avatar"),
    path("me/devices", views.MeDeviceView.as_view(), name="me-devices"),
    path("users/<uuid:pk>/avatar", views.UserAvatarView.as_view(), name="user-avatar"),
]
