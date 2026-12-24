import random
from array import array
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.core.management import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from audit_log.seeders import AuditLogMixin
from comment.seeders import CommentMixin
from notification.seeders import NotificationMixin
from project.seeders import ProjectMixin
from task.models import Task
from task.seeders import TaskMixin
from team.seeders import TeamMixin
from users.seeders import UserSeederMixin
from workspace.seeders import WorkspaceMixin


class Command(UserSeederMixin, WorkspaceMixin, TeamMixin, ProjectMixin, BaseCommand, TaskMixin, CommentMixin,
              AuditLogMixin, NotificationMixin):
    DB_ALIAS = "seed_lab"
    BATCH_SIZE = 1_000

    def add_arguments(self, parser):
        parser.add_argument(
            "--scale",
            type=float,
            default=1.0,
            help="Dataset scale: 1.0, 0.1, 0.01",
        )

    def handle(self, *args, **options):
        self.db = self.DB_ALIAS

        try:
            connections[self.db].ensure_connection()
        except Exception as exc:
            raise CommandError(
                f"Cannot connect to database '{self.db}': {exc}"
            )

        self.scale = options["scale"]

        if not 0 < self.scale <= 1:
            raise CommandError("--scale must be greater than 0 and at most 1")

        self.stdout.write(
            self.style.WARNING(
                f"Starting seed: database={self.db}, scale={self.scale}"
            )
        )

        self.seed_profile()
        self.seed_users()
        self.seed_workspace()

        self.seed_team()
        self.group_teams_data()

        self.seed_members()

        self.group_members_data()

        self.seed_projects()
        self.group_projects_data()

        self.seed_worflow()
        self.seed_workflow_status()
        self.group_workflow_status_data()

        self.seed_tasks()
        self.seed_comments()
        self.seed_audit_logs()
        self.seed_notifications()

    def scaled_count(self, count, minimum=0):
        return max(
            minimum,
            int(count * self.scale + 0.5)
        )

    def group_members_data(self):
        self.members_by_workspace = {}
        for member in self.members:
            self.members_by_workspace.setdefault(member.workspace_id, []).append(member)

    def group_projects_data(self):
        self.projects_by_workspace = {}
        for project in self.projects:
            self.projects_by_workspace.setdefault(project.workspace_id, []).append(project)

    def group_tasks_by_project_data(self):
        self.tasks_by_projects = {}

        tasks = Task.objects.using(self.db).filter(
            parent__isnull=True
        ).values_list(
            "id",
            "project_id"
        ).iterator(chunk_size=10_000)

        for task_id, project_id in tasks:
            self.tasks_by_projects.setdefault(
                project_id,
                array("q")
            ).append(task_id)

    def group_teams_data(self):
        self.teams_by_workspace = {}

        for team in self.teams:
            self.teams_by_workspace.setdefault(team.workspace_id, []).append(team)

    def group_workflow_data(self):
        self.workflows_by_workspace = {}

        for workflow in self.workflows:
            self.workflows_by_workspace.setdefault(workflow.project.workspace_id, []).append(workflow)

    def group_workflow_status_data(self):
        self.statuses_by_workflow = {}

        for status in self.workflowstatus:
            self.statuses_by_workflow.setdefault(
                status.workflow_id, []
            ).append(status)

        self.workflow_by_project = {
            workflow.project_id: workflow
            for workflow in self.workflows
        }

    def group_tasks_data(self):
        self.tasks_by_workspace = {}

        tasks = Task.objects.using(self.db).values_list(
            "id",
            "project__workspace_id"
        ).iterator(chunk_size=10_000)

        for task_id, workspace_id in tasks:
            self.tasks_by_workspace.setdefault(
                workspace_id,
                array("q")
            ).append(task_id)

    def make_random_datetime_generator(self):
        now = timezone.now()

        start = now - relativedelta(years=2)
        end = now + relativedelta(months=3)

        total_seconds = int((end - start).total_seconds())

        def generate():
            return start + timedelta(seconds=random.randrange(total_seconds + 1))

        return generate
