from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.fields import ChoiceField, DateTimeField, IntegerField, CharField
from rest_framework.generics import get_object_or_404
from rest_framework.relations import PrimaryKeyRelatedField
from rest_framework.serializers import ListSerializer, ModelSerializer, Serializer

from project.models import Project
from shared.utils import RecursiveField
from task.models import Label, Task, WorkflowStatus, Workflow, WorkflowTransition
from workspace.models import WorkspaceMember



class WorkflowStatusModelSerializer(ModelSerializer):
    class Meta:
        model = WorkflowStatus
        fields = '__all__'

    def validate(self, validated_data):
        w_id = validated_data['workflow']
        request = self.context.get('request')
        project = Project.objects.filter(id=w_id.project.id).first()
        member = WorkspaceMember.objects.filter(workspace_id=project.workspace.id, user=request.user,
                                                role__in=[WorkspaceMember.Role.WORKSPACE_OWNER,
                                                          WorkspaceMember.Role.ADMIN])
        if not member:
            raise ValidationError("You dont have permissons to this action")
        return validated_data

    def create(self, validated_data):
        workflow_status = WorkflowStatus.objects.create(**validated_data)
        return workflow_status


class TaskAdminModelSerializer(ModelSerializer):
    children = ListSerializer(child=RecursiveField(), source='get_children', read_only=True)

    class Meta:
        model = Task
        fields = "__all__"


class TaskModelSerializer(ModelSerializer):
    children = ListSerializer(child=RecursiveField(), source='get_children', read_only=True)
    status=WorkflowStatusModelSerializer(read_only=True)

    class Meta:
        model = Task
        fields = ("id", "project", "title", 'description', "assignee", "deadline", "priority", "children",
                  "parent", "file",'status')
        read_only_fields = ('assignee', 'deadline', 'priority')


    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        project = attrs.get("project", getattr(self.instance, "project", None))

        if parent and project and parent.project_id != project.id:
            raise ValidationError(
                {"parent": "Subtask parent taskning projectidan tashqarida bo'lishi mumkin emas."}
            )

        if project and project.status == Project.Status.ARCHIVED:
            raise ValidationError("ARCHIVED project uchun task yaratib bo'lmaydi.")

        return attrs

    def validate_project(self, project):
        if self.instance and project != self.instance.project:
            raise ValidationError("Task'ni boshqa project'ga ko'chirib bo'lmaydi.")
        return project


class ChangeAssigneeSerializer(Serializer):
    pass


class ChangePrioritySerializer(Serializer):
    priority = ChoiceField(choices=Task.Priority.choices)


class ChangeDeadLineSerializer(Serializer):
    deadline = DateTimeField()


class ChangeStatusSerializer(Serializer):
    status = PrimaryKeyRelatedField(queryset=WorkflowStatus.objects.all())


class DeleteTaskSerializer(Serializer):
    pass


class LabelModelSerilalizer(ModelSerializer):
    class Meta:
        model = Label
        fields = '__all__'

    def validate_workspace(self, ws):
        request = self.context.get("request")
        if request is not None:
            user = request.user
            allowed = (
                    user.is_staff
                    or ws.owner_id == user.id
                    or ws.members.filter(user=user, role=WorkspaceMember.Role.MANAGER).exists()
            )
            if not allowed:
                raise PermissionDenied("Bu workspace'da label yarata olmaysiz.")
        return ws

    def validate_project(self, project):
        if self.instance and project != self.instance.project:
            raise ValidationError("Task'ni boshqa project'ga ko'chirib bo'lmaydi.")
        return project

    def validate(self, attrs):
        if Label.objects.filter(name=attrs['name'], color=attrs.get('color', '#000000'),
                                workspace=attrs['workspace']).exists():
            raise ValidationError("Label allaqachon qo'shilgan")
        return attrs


class LabelDestroySerilalizer(ModelSerializer):
    class Meta:
        model = Label
        fields = '__all__'

    def validate(self, validated_data):
        pk = validated_data['pk']
        instance = Label.objects.filter(id=pk).first()
        if not instance:
            raise ValidationError('Bunday label mavjud emas')


class AttachLabelSerilaizer(Serializer):
    task = IntegerField(required=True)
    label = IntegerField(required=True)

    def validate(self, validated_data):
        task_id = validated_data['task']
        label_id = validated_data['label']
        task = Task.objects.filter(id=task_id).first()
        label = Label.objects.filter(id=label_id).first()
        if not label:
            raise ValidationError('bad request')
        if task.project.workspace != label.workspace:
            raise ValidationError("Label va Task bir workspace dan emas")
        if Task.objects.filter(id=task_id, label=label_id).exists():
            raise ValidationError("Label taskga alla qachon biriktirilgan ")

        return validated_data


class WorkflowCreateSerializer(Serializer):
    project = IntegerField()
    name = CharField(max_length=255)

    def validate(self, validated_data):
        project = Project.objects.filter(id=validated_data['project']).first()
        if project is None:
            raise ValidationError({"project": "Project topilmadi."})
        workflow = Workflow.objects.filter(project=project.id).exists()
        request = self.context.get("request")

        if workflow:
            raise ValidationError('Bu project o`z Workflow iga ega')
        member=get_object_or_404(WorkspaceMember,user=request.user, workspace=project.workspace)
        if not member.role in [WorkspaceMember.Role.WORKSPACE_OWNER, WorkspaceMember.Role.ADMIN]:
            raise ValidationError("Siz ushbu project uchun workflow yarata olmaysiz")
        return validated_data

    def create(self, validated_data):
        project = Project.objects.filter(id=validated_data.pop('project')).first()
        workflow = Workflow.objects.create(project=project, **validated_data)

        return workflow


class WorkflowStatusRetrieveSerializer(ModelSerializer):
    class Meta:
        model = WorkflowStatus
        fields = ('name', 'category', 'order', 'is_initial')


class WorkflowModelSerializer(ModelSerializer):
    class Meta:
        model = Workflow
        fields = '__all__'


class WorkflowRetrieveModelSerializer(ModelSerializer):
    statuses = WorkflowStatusModelSerializer(many=True, read_only=True)

    class Meta:
        model = Workflow
        fields = ('name', 'project', 'statuses')


class WorkflowTransitionsModelSerializer(ModelSerializer):
    class Meta:
        model = WorkflowTransition
        fields = '__all__'

    def validate(self,validated_data):
        workflow=validated_data['workflow']
        from_status=validated_data['from_status']
        to_status=validated_data['to_status']

        if from_status.workflow!=workflow or to_status.workflow!=workflow:
            raise ValidationError('Statuslar Boshqa projectga tegishli ')
        if from_status==to_status:
            raise ValidationError('statuslar farqli bo`lishi zarur')

        workflow = Workflow.objects.filter(id=workflow.id).first()
        request = self.context.get("request")

        member = WorkspaceMember.objects.filter(user=request.user, workspace=workflow.project.workspace).first()
        if not member:
            raise ValidationError("Siz bu workspace a'zosi emassiz.")
        if not member.role in [WorkspaceMember.Role.WORKSPACE_OWNER, WorkspaceMember.Role.ADMIN]:
                raise ValidationError("Siz ushbu project uchun workflow yarata olmaysiz")

        return validated_data
    
