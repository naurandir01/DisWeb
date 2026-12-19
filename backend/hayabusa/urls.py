from django.urls import path

from . import views

urlpatterns = [
    path(
        "settings/hayabusa/rules/",
        views.HayabusaRulesView.as_view(),
        name="hayabusa_rules",
    ),
]
