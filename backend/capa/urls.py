from django.urls import path

from . import views

urlpatterns = [
    path(
        "settings/capa/rules/",
        views.CapaRulesView.as_view(),
        name="capa_rules",
    ),
]
