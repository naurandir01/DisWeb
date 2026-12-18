# backend/stix/urls.py
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from . import views


urlpatterns = [
    path("cases/<uuid:id_case>/stix/", csrf_exempt(views.CaseStixExportView.as_view()),
         name="case_stix_export"),
    path("stix/exports/", csrf_exempt(views.StixExportsView.as_view()),
         name="stix_exports"),
    path("stix/exports/<uuid:id_export>/", csrf_exempt(views.StixExportsView.as_view()),
         name="stix_export_detail"),
    path("stix/import/", csrf_exempt(views.StixImportView.as_view()),
         name="stix_import"),
    path("stix/validate/", csrf_exempt(views.StixValidateView.as_view()),
         name="stix_validate"),
]
