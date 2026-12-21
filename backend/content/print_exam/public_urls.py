"""Veli karekodu — giriş yok, mobil uygulamaya bağlı değil."""

from django.urls import path

from . import public_views

urlpatterns = [
    path("<str:token>/", public_views.parent_scan, name="print_exam_parent_scan"),
    path(
        "<str:token>/karne/<int:scan_id>/",
        public_views.parent_karne,
        name="print_exam_parent_karne",
    ),
    path(
        "<str:token>/karne/<int:scan_id>/cozum/<int:number>/",
        public_views.parent_solution,
        name="print_exam_parent_solution",
    ),
]
