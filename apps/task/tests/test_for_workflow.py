import pytest
from django.db import IntegrityError, transaction
from django.db.models.deletion import RestrictedError
from django.urls import reverse

from conftest import workspace_admin_client
from services.workflow import create_default_workflow
from task.models import Task, Workflow, WorkflowStatus, WorkflowTransition
from project.models import Project   # o'zingizdagi import yo'liga moslang

# --- URL nomlarini o'zingizniki bilan almashtiring ---
WORKFLOW_CREATE = "workflow-create"
WORKFLOW_DETAIL = "workflow-detail"          # <pk>
STATUS_DETAIL = "workflow-status-detail"     # <pk>  (GET / PATCH / DELETE)
STATUS_CREATE = "workflow-status-create"
TRANSITION_CREATE = "workflow-transition-create"
TASK_STATUS = "task-change-status"                  # task statusini o'zgartirish (<pk>)


@pytest.fixture
def other_workflow(workspace, project):
    """Ikkinchi project va uning workflow'i (cross-project testlar uchun)."""
    other = Project.objects.create(workspace=workspace, title="Other project")
    # ^ project fixture'idagi qolgan majburiy maydonlarni shu yerga qo'shing
    return create_default_workflow(other)


def status_url(status):
    return reverse(STATUS_DETAIL, args=[status.pk])


def transition_payload(workflow, a, b):
    return {"workflow": workflow.id, "from_status": a.id, "to_status": b.id}


# =====================================================================
# 1. MODEL TESTLARI
# =====================================================================

@pytest.mark.django_db
def test_default_workflow_has_exactly_one_initial_todo_status(project):
    initial = project.workflow.statuses.filter(is_initial=True)
    assert initial.count() == 1
    assert initial.get().category == "TODO"


@pytest.mark.django_db
def test_default_workflow_has_all_required_categories(project):
    cats = set(project.workflow.statuses.values_list("category", flat=True))
    assert {"TODO", "IN_PROGRESS", "QA", "DONE", "ARCHIVED"} <= cats


@pytest.mark.django_db
def test_create_default_workflow_is_idempotent(project):
    before_s = project.workflow.statuses.count()
    before_t = project.workflow.transitions.count()
    create_default_workflow(project)
    assert Workflow.objects.filter(project=project).count() == 1
    assert project.workflow.statuses.count() == before_s
    assert project.workflow.transitions.count() == before_t


@pytest.mark.django_db
def test_status_name_unique_within_workflow(project):
    name = project.workflow.statuses.first().name
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkflowStatus.objects.create(workflow=project.workflow, name=name, category="TODO")


@pytest.mark.django_db
def test_same_status_name_allowed_in_different_workflows(project, other_workflow):
    name = project.workflow.statuses.first().name
    assert other_workflow.statuses.filter(name=name).exists()


@pytest.mark.django_db
def test_transition_pair_is_unique(project):
    t = project.workflow.transitions.first()
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkflowTransition.objects.create(
            workflow=project.workflow, from_status=t.from_status, to_status=t.to_status)


@pytest.mark.django_db
def test_one_workflow_per_project(project):
    with pytest.raises(IntegrityError), transaction.atomic():
        Workflow.objects.create(project=project, name="Ikkinchi")


@pytest.mark.django_db
def test_deleting_project_deletes_workflow_statuses_and_transitions(project):
    wf_id = project.workflow.id
    project.delete()
    assert not Workflow.objects.filter(id=wf_id).exists()
    assert not WorkflowStatus.objects.filter(workflow_id=wf_id).exists()
    assert not WorkflowTransition.objects.filter(workflow_id=wf_id).exists()


@pytest.mark.django_db
def test_deleting_project_with_tasks_works(project, task):
    project.delete()   # RESTRICT project cascade'ini to'smasligi kerak
    assert not Task.objects.filter(pk=task.pk).exists()


@pytest.mark.django_db
def test_cannot_delete_status_used_by_task(task):
    with pytest.raises(RestrictedError):
        task.status.delete()


@pytest.mark.django_db
def test_status_str_returns_name(statuses):
    assert str(statuses["TODO"]) == statuses["TODO"].name


# =====================================================================
# 2. WORKFLOW: ko'rish
# =====================================================================

@pytest.mark.django_db
def test_member_can_view_workflow_with_statuses(owner_client, project):
    r = owner_client.get(reverse(WORKFLOW_DETAIL, args=[project.workflow.pk]))
    assert r.status_code == 200
    assert len(r.data["statuses"]) == project.workflow.statuses.count()


@pytest.mark.django_db
def test_employee_can_view_workflow(employee_client, project):
    r = employee_client.get(reverse(WORKFLOW_DETAIL, args=[project.workflow.pk]))
    assert r.status_code == 200


@pytest.mark.django_db
def test_manager_can_view_workflow(manager_client,project):
    r = manager_client.get(reverse(WORKFLOW_DETAIL, args=[project.workflow.pk]))
    assert r.status_code == 200


@pytest.mark.django_db
def test_stranger_cannot_view_workflow(api_client, stranger,project):
    api_client.force_authenticate(user=stranger)
    r = api_client.get(reverse(WORKFLOW_DETAIL, args=[project.workflow.pk]))
    assert r.status_code == 404


@pytest.mark.django_db
def test_anonymous_cannot_view_workflow(api_client, project):
    r = api_client.get(reverse(WORKFLOW_DETAIL, args=[project.workflow.pk]))
    assert r.status_code in (401, 403)


# =====================================================================
# 3. WORKFLOW: yaratish
# =====================================================================

@pytest.mark.django_db
def test_cannot_create_second_workflow_for_project(owner_client, project):
    r = owner_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "X"})
    assert r.status_code == 400


@pytest.mark.django_db
def test_owner_can_create_workflow_when_project_has_none(owner_client, project):
    project.workflow.delete()
    r = owner_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "Mening"})
    assert r.status_code == 201, r.data
    assert Workflow.objects.filter(project=project, name="Mening").exists()


@pytest.mark.django_db
def test_admin_can_create_workflow(workspace_admin_client, project):
    project.workflow.delete()
    r = workspace_admin_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "Admin"})
    assert r.status_code == 201, r.data


@pytest.mark.django_db
def test_manager_cannot_create_workflow(manager_client, project):
    project.workflow.delete()
    r = manager_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "X"})
    assert r.status_code == 400
    assert not Workflow.objects.filter(project=project).exists()


@pytest.mark.django_db
def test_employee_cannot_create_workflow(employee_client, project):
    project.workflow.delete()
    r = employee_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "X"})
    assert r.status_code == 400
    assert not Workflow.objects.filter(project=project).exists()


@pytest.mark.django_db
def test_stranger_cannot_create_workflow(api_client, stranger, project):
    project.workflow.delete()
    api_client.force_authenticate(user=stranger)
    r = api_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "X"})
    assert r.status_code == 404
    assert not Workflow.objects.filter(project=project).exists()


@pytest.mark.django_db
def test_create_workflow_for_missing_project_returns_400(owner_client):
    r = owner_client.post(reverse(WORKFLOW_CREATE), {"project": 999999, "name": "X"})
    assert r.status_code == 400


@pytest.mark.django_db
def test_anonymous_cannot_create_workflow(api_client, project):
    r = api_client.post(reverse(WORKFLOW_CREATE), {"project": project.id, "name": "X"})
    assert r.status_code in (401, 403)


# =====================================================================
# 4. STATUS: ko'rish / o'zgartirish / o'chirish
# =====================================================================

@pytest.mark.django_db
def test_member_can_read_status(employee_client, statuses):
    r = employee_client.get(status_url(statuses["TODO"]))
    assert r.status_code == 200
    assert r.data["category"] == "TODO"


@pytest.mark.django_db
def test_stranger_cannot_read_status(api_client, stranger, statuses):
    api_client.force_authenticate(user=stranger)
    r = api_client.get(status_url(statuses["TODO"]))
    assert r.status_code == 403


@pytest.mark.django_db
def test_owner_can_rename_status(owner_client, statuses):
    s = statuses["IN_PROGRESS"]
    r = owner_client.patch(status_url(s), {"name": "Doing"})
    assert r.status_code == 200, r.data
    s.refresh_from_db()
    assert s.name == "Doing"


@pytest.mark.django_db
def test_admin_can_rename_status(workspace_admin_client, statuses):
    s = statuses["IN_PROGRESS"]
    r = workspace_admin_client.patch(status_url(s), {"name": "Doing"})
    assert r.status_code == 200, r.data


@pytest.mark.django_db
def test_manager_cannot_rename_status(manager_client, statuses):
    s = statuses["IN_PROGRESS"]
    old = s.name
    r = manager_client.patch(status_url(s), {"name": "Hack"})
    assert r.status_code == 403
    s.refresh_from_db()
    assert s.name == old


@pytest.mark.django_db
def test_employee_cannot_rename_status(employee_client, statuses):
    s = statuses["IN_PROGRESS"]
    old = s.name
    r = employee_client.patch(status_url(s), {"name": "Hack"})
    assert r.status_code == 403
    s.refresh_from_db()
    assert s.name == old


@pytest.mark.django_db
def test_stranger_cannot_rename_status(api_client, stranger, statuses):
    s = statuses["IN_PROGRESS"]
    old = s.name
    api_client.force_authenticate(user=stranger)
    r = api_client.patch(status_url(s), {"name": "Hack"})
    assert r.status_code == 403
    s.refresh_from_db()
    assert s.name == old


@pytest.mark.django_db
def test_owner_can_delete_unused_status(owner_client, statuses):
    s = statuses["QA"]
    r = owner_client.delete(status_url(s))
    assert r.status_code == 204
    assert not WorkflowStatus.objects.filter(pk=s.pk).exists()


@pytest.mark.django_db
def test_employee_cannot_delete_status(employee_client, statuses):
    s = statuses["QA"]
    r = employee_client.delete(status_url(s))
    assert r.status_code == 403
    assert WorkflowStatus.objects.filter(pk=s.pk).exists()


@pytest.mark.django_db
def test_stranger_cannot_delete_status(api_client, stranger, statuses):
    s = statuses["QA"]
    api_client.force_authenticate(user=stranger)
    r = api_client.delete(status_url(s))
    assert r.status_code == 403
    assert WorkflowStatus.objects.filter(pk=s.pk).exists()


@pytest.mark.django_db
def test_deleting_status_in_use_returns_400(owner_client, task):
    s = task.status
    r = owner_client.delete(status_url(s))
    assert r.status_code == 400
    assert WorkflowStatus.objects.filter(pk=s.pk).exists()


@pytest.mark.django_db
def test_anonymous_cannot_delete_status(api_client, statuses):
    r = api_client.delete(status_url(statuses["QA"]))
    assert r.status_code in (401, 403)


# =====================================================================
# 5. STATUS: yaratish
# =====================================================================

@pytest.mark.django_db
def test_owner_can_create_status(owner_client, project):
    r = owner_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Review", "category": "CODE_REVIEW", "order": 10})
    assert r.status_code == 201, r.data
    assert project.workflow.statuses.filter(name="Review").exists()


@pytest.mark.django_db
def test_admin_can_create_status(workspace_admin_client, project):
    r = workspace_admin_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Review", "category": "CODE_REVIEW", "order": 10})
    assert r.status_code == 201, r.data


@pytest.mark.django_db
def test_employee_cannot_create_status(employee_client, project):
    r = employee_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Hack", "category": "TODO"})
    assert r.status_code == 400
    assert not project.workflow.statuses.filter(name="Hack").exists()


@pytest.mark.django_db
def test_manager_cannot_create_status(manager_client, project):
    r = manager_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Hack", "category": "TODO"})
    assert r.status_code == 400


@pytest.mark.django_db
def test_stranger_cannot_create_status(api_client, stranger, project):
    api_client.force_authenticate(user=stranger)
    r = api_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Hack", "category": "TODO"})
    assert r.status_code == 400
    assert not project.workflow.statuses.filter(name="Hack").exists()


@pytest.mark.django_db
def test_duplicate_status_name_returns_400(owner_client, project):
    name = project.workflow.statuses.first().name
    r = owner_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": name, "category": "TODO"})
    assert r.status_code == 400


@pytest.mark.django_db
def test_invalid_category_returns_400(owner_client, project):
    r = owner_client.post(reverse(STATUS_CREATE), {
        "workflow": project.workflow.id, "name": "Yangi", "category": "NOPE"})
    assert r.status_code == 400


# =====================================================================
# 6. TRANSITION: yaratish
# =====================================================================

@pytest.mark.django_db
def test_owner_can_create_transition(owner_client, project, statuses):
    r = owner_client.post(reverse(TRANSITION_CREATE),
                         transition_payload(project.workflow, project.workflow.statuses.get(category="TODO"), project.workflow.statuses.get(category="QA")))
    assert r.status_code == 201, r.data


@pytest.mark.django_db
def test_admin_can_create_transition(workspace_admin_client, project, statuses):
    r = workspace_admin_client.post(reverse(TRANSITION_CREATE),
                          transition_payload(project.workflow, project.workflow.statuses.get(category="TODO"), project.workflow.statuses.get(category="QA")))
    assert r.status_code == 201, r.data


@pytest.mark.django_db
def test_manager_cannot_create_transition(manager_client, project, statuses):
    r = manager_client.post(reverse(TRANSITION_CREATE),
                            transition_payload(project.workflow, project.workflow.statuses.get(category="TODO"), project.workflow.statuses.get(category="QA")))
    assert r.status_code == 400


@pytest.mark.django_db
def test_employee_cannot_create_transition(employee_client, project, statuses):
    r = employee_client.post(reverse(TRANSITION_CREATE),
                             transition_payload(project.workflow, project.workflow.statuses.get(category="TODO"), project.workflow.statuses.get(category="QA")))
    assert r.status_code == 400
    assert not WorkflowTransition.objects.filter(
        workflow=project.workflow, from_status=statuses['TODO'], to_status=statuses["QA"]).exists()


@pytest.mark.django_db
def test_stranger_cannot_create_transition(api_client, stranger, project, statuses):
    api_client.force_authenticate(user=stranger)
    r = api_client.post(reverse(TRANSITION_CREATE),
                        transition_payload(project.workflow, project.workflow.statuses.get(category="TODO"), project.workflow.statuses.get(category="QA")))
    assert r.status_code == 400


@pytest.mark.django_db
def test_transition_same_from_and_to_returns_400(owner_client, task, statuses):
    r = owner_client.post(reverse(TRANSITION_CREATE),
                         transition_payload(task.project.workflow, statuses["TODO"], statuses["TODO"]))
    assert r.status_code == 400


@pytest.mark.django_db
def test_transition_duplicate_returns_400(owner_client, task):
    t = task.project.workflow.transitions.first()
    r = owner_client.post(reverse(TRANSITION_CREATE),
                         transition_payload(task.project.workflow, t.from_status, t.to_status))
    assert r.status_code == 400

@pytest.mark.django_db
def test_transition_to_status_of_other_workflow_returns_400(owner_client, project, other_workflow):
    foreign = other_workflow.statuses.get(category="DONE")
    r = owner_client.post(reverse(TRANSITION_CREATE), transition_payload(
        project.workflow, project.workflow.statuses.get(category="TODO"), foreign))
    assert r.status_code == 400


@pytest.mark.django_db
def test_transition_from_status_of_other_workflow_returns_400(owner_client, project, other_workflow):
    foreign = other_workflow.statuses.get(category="TODO")
    r = owner_client.post(reverse(TRANSITION_CREATE), transition_payload(
        project.workflow, foreign, project.workflow.statuses.get(category="QA")))
    assert r.status_code == 400

# =====================================================================
# 7. INTEGRATSIYA: workflow task statusiga ta'sir qiladi
# =====================================================================

@pytest.mark.django_db
def test_new_transition_makes_status_change_possible(owner_client, ready_task, statuses):
    """TODO -> QA oldin mumkin emas; transition qo'shilgach mumkin bo'ladi."""
    url = reverse(TASK_STATUS, args=[ready_task.pk])
    assert owner_client.patch(url, {"status": statuses["QA"].id}).status_code == 400
    WorkflowTransition.objects.create(
        workflow=ready_task.project.workflow, from_status=statuses["TODO"], to_status=statuses["QA"])
    r = owner_client.patch(url, {"status": statuses["QA"].id})
    assert r.status_code == 200, r.data


@pytest.mark.django_db
def test_removed_transition_blocks_status_change(owner_client, ready_task, statuses):
    """TODO -> IN_PROGRESS o'chirilsa, task endi o'ta olmaydi."""
    WorkflowTransition.objects.filter(
        workflow=ready_task.project.workflow, from_status=statuses["TODO"], to_status=statuses["IN_PROGRESS"]).delete()
    r = owner_client.patch(reverse(TASK_STATUS, args=[ready_task.pk]),
                          {"status": statuses["IN_PROGRESS"].id})
    assert r.status_code == 400


@pytest.mark.django_db
def test_task_cannot_move_to_status_of_other_workflow(owner_client, ready_task, other_workflow):
    foreign = other_workflow.statuses.get(category="IN_PROGRESS")
    r = owner_client.patch(reverse(TASK_STATUS, args=[ready_task.pk]), {"status": foreign.id})
    assert r.status_code == 400


@pytest.mark.django_db
def test_renaming_status_does_not_break_workflow_logic(owner_client, ready_task, statuses):
    """Logika nomga emas, category'ga tayanadi: IN_PROGRESS nomini o'zgartirsak ham o'tish ishlaydi."""
    s = statuses["IN_PROGRESS"]
    s.name = "Jarayonda"
    s.save(update_fields=["name"])
    r = owner_client.patch(reverse(TASK_STATUS, args=[ready_task.pk]), {"status": s.id})
    assert r.status_code == 200, r.data