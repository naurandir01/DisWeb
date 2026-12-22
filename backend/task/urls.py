from django.urls import path
from . import views

urlpatterns = [
    path("tasks/", views.TasksView.as_view(), name="get_tasks"),
    path("tasks/<uuid:id_task>/", views.TaskView.as_view(), name="get_task"),
]
