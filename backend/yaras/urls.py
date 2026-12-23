from django.urls import path
from . import views

# SECURITY: no csrf_exempt anywhere. Auth is JWT via the Authorization
# header (no SessionAuthentication in REST_FRAMEWORK), so CSRF does not
# apply to these API routes — exempting them blanket (including DELETEs)
# only removed defense-in-depth.

urlpatterns = [
    path("yara/",views.YaraRulesView.as_view(),name="get_all_yararules"),
    path("yara/<uuid:id_yararule>/",views.YaraRuleView.as_view(),name="get_delete_yararule"),
]
