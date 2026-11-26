from django.db.models import UniqueConstraint
from django.shortcuts import get_object_or_404

from project.models import Project
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.serializers import ModelSerializer

from services.workflow import create_default_workflow
from task.models import WorkflowStatus
from task.serializers import TaskModelSerializer, WorkflowStatusModelSerializer
from workspace.models import WorkspaceMember


class ProjectModelSerializer(ModelSerializer):
    class Meta:
        model = Project
        fields = "__all__"

    def validate_workspace(self, ws):
        user = self.context["request"].user

        if user.is_staff:  # admin
            return ws
        if ws is None:
            raise PermissionDenied("Workspace ko'rsatilishi shart.")
        if ws.owner_id == user.id:  # owner
            return ws

        is_manager = WorkspaceMember.objects.filter(
            user=user,
            workspace=ws,
            role__in=[
                WorkspaceMember.Role.WORKSPACE_OWNER,
                WorkspaceMember.Role.MANAGER,
                WorkspaceMember.Role.ADMIN,
            ],
        ).exists()  # manager / admin roli
        if not is_manager:
            raise PermissionDenied("Bu workspace'da project yarata olmaysiz.")
        return ws

    def create(self,validated_data):
        project=Project.objects.create(**validated_data)

        create_default_workflow(project)
        return project


class ProjectsTasksModelSerializer(ModelSerializer):
    tasks = TaskModelSerializer(many=True)

    class Meta:
        model = Project
        fields = ('id', 'tasks')


class ProjectSerializer(ModelSerializer):
    tasks = TaskModelSerializer(many=True)

    class Meta:
        model = Project
        fields = ("id", 'title', 'tasks')


class ProjectsForTeamsSerializer(ModelSerializer):
    class Meta:
        model = Project
        fields = ("id", 'title')


class ProjectWorkFlowStatusSerializer(ModelSerializer):
    class Meta:
        model=WorkflowStatus
        fields=("id", "name", "category", "order", "is_initial")

    def validate(self,validated_data):
        request=self.context.get('request')
        project=get_object_or_404(Project,id=validated_data['pk'])
        member=WorkspaceMember.objects.filter(user=request.user,workspace=project.workspace)
        if not member:
            raise ValidationError('Sizda bu project uchun ruxsat yo`q')
        return validated_data