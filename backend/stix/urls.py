# backend/stix/urls.py
from django.urls import path
from . import views

# SECURITY: no csrf_exempt anywhere. Auth is JWT via the Authorization
# header (no SessionAuthentication in REST_FRAMEWORK), so CSRF does not
# apply to these API routes — exempting them blanket (including DELETEs)
# only removed defense-in-depth.


urlpatterns = [
    path("cases/<uuid:id_case>/stix/", views.CaseStixExportView.as_view(),
         name="case_stix_export"),
    path("stix/exports/", views.StixExportsView.as_view(),
         name="stix_exports"),
    path("stix/exports/<uuid:id_export>/", views.StixExportsView.as_view(),
         name="stix_export_detail"),
    path("stix/import/", views.StixImportView.as_view(),
         name="stix_import"),
    path("stix/validate/", views.StixValidateView.as_view(),
         name="stix_validate"),
]
