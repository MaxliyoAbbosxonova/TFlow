from django.urls import path
from rest_framework.views import APIView

from project.views import (
    ProjectCreateApiView,
    ProjectRetrieveUpdateDestroyApiView,
    TasksByProject, ProjectWorkflowStatuses,
)

urlpatterns = [
    path('<int:pk>/tasks', TasksByProject.as_view(), name='project-tasks'),
    path('', ProjectCreateApiView.as_view(), name='project-create'),
    path('<int:pk>/', ProjectRetrieveUpdateDestroyApiView.as_view(), name='project-detail'),
    path('<int:pk>/statuses',ProjectWorkflowStatuses.as_view(),name='project-statuses')
]
