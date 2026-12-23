from django.urls import path,include


from . import views

# SECURITY: no csrf_exempt anywhere. Auth is JWT via the Authorization
# header (no SessionAuthentication in REST_FRAMEWORK), so CSRF does not
# apply to these API routes — exempting them blanket (including DELETEs)
# only removed defense-in-depth.

urlpatterns = [
    path("cases/",views.CasesViews.as_view(),name="get_create_cases"),
    path("cases/<uuid:id_case>/",views.CaseView.as_view(),name="get_delete_case"),
    path("cases/<uuid:id_case>/task",views.CaseTaskView.as_view(),name="get_case_task"),
    path("cases/<uuid:id_case>/ioc",views.CaseIOCView.as_view(),name="get_case_ioc"),
    path("cases/<uuid:id_case>/meili",views.CaseIndexSettingsView.as_view(),name="get_case_meili_settings"),
    path("cases/<uuid:id_case>/sources",views.CaseSourceView.as_view(),name="get_case_source"),
    path("cases/<uuid:id_case>/sources/add",views.CaseSourceNotLink.as_view(),name="get_case_source_non_lier"), 
    # Timeline endpoints. CLEANUP: removed the legacy `cases/<id>/timeline`
    # stub (hardcoded {"detail": ...} payload, unused by the UI) and merged
    # the Years aggregation into CaseTimelineCountView, which now also
    # handles the empty-timestamp root view ('' -> grouped by year).
    path("cases/<uuid:id_case>/timeline/<int:start>/<int:end>",views.CaseTimelineStartEnd.as_view(),name='get_case_artefacts'),
    path("cases/<uuid:id_case>/timeline/size",views.CaseTimelineSize.as_view(),name='get_case_artefacts'),
    path("cases/<uuid:id_case>/timeline/timestamp/",views.CaseTimelineCountView.as_view(),name='get_case_timeline_timestamp'),
    path("cases/<uuid:id_case>/timeline/timestamp/<timestamp>",views.CaseTimelineCountView.as_view(),name='get_case_timeline_timestamp'),
    path("cases/<uuid:id_case>/timelinemeilisearch/",views.CaseTimelineView.as_view(),name="get_case_timeline_meilisearch"),
    # Feature (timeline aggregation): drill-down chart backed by Meilisearch
    path("cases/<uuid:id_case>/timeline/timestampagg/",views.CaseTimelineAggView.as_view(),name='get_case_timeline_timestamp_agg'),
    path("cases/<uuid:id_case>/timeline/timestampagg/<timestamp>",views.CaseTimelineAggView.as_view(),name='get_case_timeline_timestamp_agg'),
]
