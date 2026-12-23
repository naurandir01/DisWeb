from django.urls import path
from . import views

# SECURITY: no csrf_exempt anywhere. Auth is JWT via the Authorization
# header (no SessionAuthentication in REST_FRAMEWORK), so CSRF does not
# apply to these API routes — exempting them blanket (including DELETEs)
# only removed defense-in-depth.

urlpatterns = [
    path("iocs/",views.IocsView.as_view(),name="get_all_ioc"),
    path("iocs/<uuid:id_ioc>",views.IocView.as_view(),name="get_delete_ioc"),
    path("iocs_types/",views.IocTypesView.as_view(),name="get_all_ioc_type"),
    path("iocs_types/<uuid:id_ioctype>",views.IocTypeView.as_view(),name="get_delete_ioc_type"),
    path("cases/<uuid:id_case>/iocs",views.IocCaseView.as_view(),name="get_ioc_case"),
]
