from django.urls import path
from . import views

# SECURITY: no csrf_exempt anywhere. Auth is JWT via the Authorization
# header (no SessionAuthentication in REST_FRAMEWORK), so CSRF does not
# apply to these API routes — exempting them blanket (including DELETEs)
# only removed defense-in-depth.

urlpatterns = [
    path("sources/",views.SourcesView.as_view(),name="get_add_sources"),
    path("sources/<uuid:id_source>/",views.SourceView.as_view(),name="get_delete_source"),
    path("sources/<uuid:id_source>/fs/get_directory",views.SourceDirectoryContent.as_view(),name="get_source_directory"),
    path("sources/<uuid:id_source>/fs/get_file",views.SourceFile.as_view(),name="get_source_file"),
    path("sources/<uuid:id_source>/fs/get_file_content",views.SourceFileContent.as_view(),name="get_source_file_content"),
    path("sources/<uuid:id_source>/fs/get_file_hexdump",views.SourceFileHexDump.as_view(),name="get_source_file_hexdump"),
    path("sources/<uuid:id_source>/artefacts/<plugin>",views.SourceArtefact.as_view(),name="get_source_artefact"),
    path("sources/<uuid:id_source>/artefacts/<plugin>/meilisearch",views.SourceArtefactMeiliSearch.as_view(),name="get_source_artefact_meilisearch"),
    path("sources/<uuid:id_source>/list_artefeacts/",views.SourcePluginsList.as_view(),name="get_source_list_artefact"),
    path('sources/<uuid:id_source>/regf',views.SourceRegistryRun.as_view(),name="get_source_registry_run"),
    path("sources/<uuid:id_source>/registry/<int:start>/<int:end>",views.SourceRegistry.as_view(),name="get_source_registry"),
    path("sources/<uuid:id_source>/registry/size",views.SourceRegistrySize.as_view(),name="get_source_registry_size"),
    path("sources/<uuid:id_source>/registry/keys/",views.SourceRegistryKeys.as_view(),name="get_source_registry_parent"),
    path("sources/<uuid:id_source>/registry/values/",views.SourceRegistryValues.as_view(),name="get_source_registry_parent"),
    path("sources/<uuid:id_source>/registry/getdatagrid/",views.SourceRegistryPathDataGrid.as_view(),name="get_source_registry_datagrid"),
    path('sources/<uuid:id_source>/tasks',views.SourceTasks.as_view(),name="get_source_tasks"),
    path('sources/<uuid:id_source>/tasks/<task_type>',views.SourceTask.as_view(),name="get_source_task"),
    path('sources/<uuid:id_source>/yara',views.SourceYaras.as_view(),name="get_source_yaras"),
    path('sources/<uuid:id_source>/yara/<uuid:rules>/size/<int:size>',views.SourceYara.as_view(),name="get_source_yara"),
    path('sources/<uuid:id_source>/relaunch/<task_type>/',views.SourceTaskRelaunch.as_view(),name="post_source_relaunch"),
    path('sources/<uuid:id_source>/users/map',views.SourceUserMap.as_view(),name="get_source_user_map"),
    path('sources/<uuid:id_source>/hayabusa',views.SourceHayabusa.as_view(),name="get_source_hayabusa"),
    path('sources/<uuid:id_source>/capa/launch',views.SourceCapaLaunch.as_view(),name="post_source_capa_launch"),
    path('sources/<uuid:id_source>/capa/results',views.SourceCapaResults.as_view(),name="get_source_capa_results"),
    path('sources/<uuid:id_source>/capa/report',views.SourceCapaReport.as_view(),name="get_source_capa_report"),
    path('sources/<uuid:id_source>/timeline',views.SourceTimeline.as_view(),name="get_source_timeline")
]
