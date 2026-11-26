from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from rest_framework.exceptions import ValidationError

from task.models import WorkflowStatus, WorkflowTransition, Workflow


def validate_status(current_status, new_status, project):
    if current_status == new_status:
        raise ValidationError(f"Task allaqachon '{new_status}' statusida.")

    try:
        workflow = project.workflow
    except ObjectDoesNotExist:
        raise ValidationError("Bu loyihada workflow sozlanmagan:")
    if new_status.workflow.id != workflow.id:
        raise ValidationError("Bu status shu loyihaga tegishli emas.")

    allowed = WorkflowTransition.objects.filter(workflow=project.workflow, from_status=current_status,
                                                to_status=new_status).exists()
    if not allowed:
        raise ValidationError(
            f"'{current_status}' statusidan '{new_status.name}' statusiga o'tish mumkin emas. "
        )


def validate_subtask_done(task):
    incomplete_children = task.get_children().exclude(status__category=WorkflowStatus.Category.DONE)
    if incomplete_children.exists():
        titles = ', '.join(incomplete_children.values_list('title', flat=True))
        raise ValidationError(
            f"Task'ni DONE qilib bo'lmaydi. Quyidagi subtasklar hali tugallanmagan: {titles}"
        )


DEFAULT_STATUSES = [
    ("TODO", "TODO", True),
    ("IN_PROGRESS", "IN_PROGRESS", False),
    ("QA", "QA", False),
    ("DONE", "DONE", False),
    ("ARCHIVED", "ARCHIVED", False),
]

DEFAULT_TRANSITIONS = [
    ("TODO", "IN_PROGRESS"),
    ("IN_PROGRESS", "TODO"),
    ("IN_PROGRESS", "QA"),
    ("QA", "IN_PROGRESS"),
    ("QA", "DONE"),
    ("DONE", "QA"),
    ("DONE", "ARCHIVED"),
]


@transaction.atomic()
def create_default_workflow(project):
    """loop1 -> 1  name category initial
                2  name category initial
                3  name category initial
    bulk_create -> bir vaqtda ko'p ma'lumot qabul qilib bittada bazaga borib yozib keladi
        Alohida alohida db ga borib yozib kelib yana qayta borib boshqasini yozmaydi  """
    workflow,_ = Workflow.objects.get_or_create(project=project, name=project.title)
    statuses = {}
    for order, (name, category, initial) in enumerate(DEFAULT_STATUSES):
        statuses[name] = WorkflowStatus.objects.create(
            workflow=workflow, name=name, category=category, order=order, is_initial=initial,
        )

    WorkflowTransition.objects.bulk_create([
        WorkflowTransition(workflow=workflow, from_status=statuses[a], to_status=statuses[b])
        for a, b in DEFAULT_TRANSITIONS
    ])
    return workflow


@transaction.atomic
def create_default_workflow(project):
    """loop1 -> 1  name category initial
                   2  name category initial
                   3  name category initial
       bulk_create -> bir vaqtda ko'p ma'lumot qabul qilib bittada bazaga borib yozib keladi
           Alohida alohida db ga borib yozib kelib yana qayta borib boshqasini yozmaydi  """
    workflow, _ = Workflow.objects.get_or_create(
        project=project,
        defaults={"name": project.title},
    )

    statuses = {}
    for order, (name, category, initial) in enumerate(DEFAULT_STATUSES):
        statuses[name], _ = WorkflowStatus.objects.get_or_create(
            workflow=workflow,
            name=name,
            defaults={"category": category, "order": order, "is_initial": initial},
        )

    WorkflowTransition.objects.bulk_create(
        [
            WorkflowTransition(workflow=workflow, from_status=statuses[a], to_status=statuses[b])
            for a, b in DEFAULT_TRANSITIONS
        ],
        ignore_conflicts=True,
    )
    return workflow