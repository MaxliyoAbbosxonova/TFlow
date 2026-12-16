import random
from array import array
from datetime import timedelta
from itertools import chain

from dateutil.relativedelta import relativedelta
from django.contrib.contenttypes.models import ContentType
from django.core.management import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from audit_log.models import AuditLog
from comment.models import Comments
from notification.models import Notification
from project.models import Project
from task.models import Task, Workflow, WorkflowStatus
from team.models import Team
from users.models import Profile, Users
from workspace.models import Workspace, WorkspaceMember


class Command(BaseCommand):
    DB_ALIAS = "seed_lab"
    BATCH_SIZE = 5_000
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
        self.group_tasks_data()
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

        tasks=Task.objects.using(self.db).values_list(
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

    def seed_profile(self):
        total=self.scaled_count(20_000)
        """username,first_name,last_name"""
        profile = [
            Profile(username=f"profile {i}", first_name=f"first{i}", last_name=f"last{i}")
            for i in range(total)]
        self.created_profiles = Profile.objects.using(self.db).bulk_create(
            profile,
            batch_size=5000,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.created_profiles)} profiles created successfully!"
            )
        )

    def seed_users(self):
        """email , profile """

        users = [Users(email=f"user{i}@gmail.com",
                       profile=profile)  for i, profile in enumerate(self.created_profiles)]

        self.users = Users.objects.using(self.db).bulk_create(
            users,
            batch_size=500,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.users)} users created successfully!"
            )
        )

    def seed_workspace(self):
        """name description owner"""

        workspace = [
            Workspace(name=f"workspace{i}", description=f"workspace{i}  bu", owner=random.choice(self.users)) for i
            in range(1, 51)]

        self.workspace = [w for w in Workspace.objects.using(self.db).bulk_create(workspace, batch_size=50)]

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.workspace)} workspaces created successfully!"
            )
        )

    def w_teams(self, start, end, interval_1, interval_2):
        teams = []
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )
        for i in range(start, end):
            workspace = self.workspace[i]
            for j in range(interval_1, interval_1+count):
                teams.append(
                    Team(
                        name=f"Team{i}_{j}",
                        workspace=workspace,
                        team_lead=random.choice(self.users)
                    )
                )
        return teams

    def seed_team(self):
        """ workspace, name , team_lead """

        teams = (self.w_teams(0, 3, 1, 69)
                 + self.w_teams(3, 6, 1, 17)
                 + self.w_teams(6, 50, 1, 18))

        created = Team.objects.using(self.db).bulk_create(teams, batch_size=500)
        self.teams = created

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.teams)} teams created successfully!"
            )
        )

    def w_members_teams(self, start, end, interval_1, interval_2):

        projects = []
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )
        for i in range(start, end):
            workspace = self.workspace[i]

            for j in range(interval_1, interval_1+count):
                team = self.teams_by_workspace[workspace.id]
                member = self.members_by_workspace[workspace.id]

                projects.append(
                    Project(
                        title=f"Project{i}_{j}",
                        team=random.choice(team),
                        workspace=workspace,
                        member=random.choice(member),
                        description=f"Project{i}_{j}"
                    )
                )
        return projects

    def seed_projects(self):
        """title, team, workspace, member, description"""

        projects = (self.w_members_teams(0, 3, 1, 229)
                    + self.w_members_teams(3, 50, 1, 29))

        created = Project.objects.using(self.db).bulk_create(projects, batch_size=500)
        self.projects = created

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.projects)} projects created successfully!"
            )
        )

    # smhavywuqfywbsiewfgcvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv

    def w_members(self, start, end, interval1, interval2):
        count = self.scaled_count(
            interval2 - interval1,
            minimum=1,
        )

        for i in range(start, end):
            workspace = self.workspace[i]

            for _ in range(count):
                yield WorkspaceMember(
                    workspace=workspace,
                    user=random.choice(self.users),
                    role=random.choice(WorkspaceMember.Role.values)
                )

    def assign_teams_to_members(self):
        through = WorkspaceMember.team.through

        member_field = next(
            field for field in through._meta.fields
            if field.is_relation and field.remote_field.model == WorkspaceMember
        )

        team_field = next(
            field for field in through._meta.fields
            if field.is_relation and field.remote_field.model == Team
        )

        relations = []

        for member in self.members:
            teams = self.teams_by_workspace[member.workspace_id]
            team = random.choice(teams)

            relations.append(
                through(
                    **{
                        member_field.attname: member.pk,
                        team_field.attname: team.pk,
                    }
                )
            )

            if len(relations) == 1000:
                through.objects.using(self.db).bulk_create(relations, batch_size=1000)
                relations.clear()

        if relations:
            through.objects.using(self.db).bulk_create(relations, batch_size=1000)

    def seed_members(self):
        members = chain(
            self.w_members(0, 3, 1, 3001),
            self.w_members(3, 41, 1, 448),
            self.w_members(41, 50, 1, 447),
        )

        batch = []
        self.members = []
        total_created = 0

        for member in members:
            batch.append(member)

            if len(batch) == 1000:
                created = WorkspaceMember.objects.using(self.db).bulk_create(
                    batch,
                    batch_size=1000
                )

                self.members.extend(created)
                total_created += len(created)
                batch.clear()

        if batch:
            created = WorkspaceMember.objects.using(self.db).bulk_create(
                batch,
                batch_size=1000
            )

            self.members.extend(created)
            total_created += len(created)

        self.assign_teams_to_members()

        self.stdout.write(
            self.style.SUCCESS(
                f"{total_created} members created successfully!"
            )
        )

    def p_workflow(self):
        return [
            Workflow(
                project=project,
                name=f"Workflow{i}"
            )
            for i, project in enumerate(self.projects)
        ]

    def seed_worflow(self):
        """ project , name """

        workflows = self.p_workflow()
        created = Workflow.objects.using(self.db).bulk_create(workflows, batch_size=500)
        self.workflows = created

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.projects)} workflows created successfully!"
            )
        )

    def w_workflow_status(self, start, end):

        w_status = []
        for i in range(start, end):
            workflow = self.workflows[i]
            for j in range(6):
                w_status.append(
                    WorkflowStatus(
                        workflow=workflow,
                        name=f"WorkflowStatus{j}_{i}",
                        category=WorkflowStatus.Category.values[j],
                        order=j,
                        is_initial=True if j == 0 else False
                    )
                )
        return w_status

    def seed_workflow_status(self):
        """workflow,name,category,order,is_initial"""
        workflow_statuses = self.w_workflow_status(
            0,
            len(self.workflows),
        )
        created = WorkflowStatus.objects.using(self.db).bulk_create(workflow_statuses, batch_size=500)
        self.workflowstatus = created

        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.workflowstatus)} workflowstatus created successfully!"
            )
        )

    def w_tasks(self, start, end, interval_1, interval_2):
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )

        random_deadline = self.make_random_datetime_generator()

        statuses_weights = [10, 5, 5, 10, 35, 35]

        for i in range(start, end):
            workspace = self.workspace[i]

            projects = self.projects_by_workspace[workspace.pk]
            members = self.members_by_workspace[workspace.pk]

            for j in range(interval_1, interval_1+count):
                random_project = random.choice(projects)

                workflow = self.workflow_by_project[random_project.pk]

                workflow_statuses = self.statuses_by_workflow[workflow.pk]

                yield Task(
                    parent=None,
                    title=f"Task{i}_{j}",
                    assignee=random.choice(members),
                    reporter=random.choice(members),
                    priority=random.choice(Task.Priority.values),
                    deadline=random_deadline(),
                    status=random.choices(
                        workflow_statuses,
                        weights=statuses_weights,
                        k=1
                    )[0],
                    project=random_project,
                    # MPTT uchun null bo'lmagan qiymatlar
                    lft=1,
                    rght=2,
                    tree_id=1,
                    level=0,
                )

    def w_sub_tasks(self, start, end, interval_1, interval_2):
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )

        random_deadline = self.make_random_datetime_generator()
        statuses_weights = [10, 5, 5, 10, 35, 35]

        for i in range(start, end):
            workspace = self.workspace[i]

            projects = self.projects_by_workspace[workspace.pk]
            members = self.members_by_workspace[workspace.pk]

            for j in range(interval_1, interval_1+count):
                random_project = random.choice(projects)

                parent_id = random.choice(
                    self.tasks_by_projects[random_project.pk]
                )

                workflow = self.workflow_by_project[random_project.pk]

                workflow_statuses = self.statuses_by_workflow[workflow.pk]

                yield Task(
                    parent_id=parent_id,
                    title=f"SubTask{i}_{j}",
                    assignee=random.choice(members),
                    reporter=random.choice(members),
                    priority=random.choice(Task.Priority.values),
                    deadline=random_deadline(),
                    status=random.choices(
                        workflow_statuses,
                        weights=statuses_weights,
                        k=1
                    )[0],
                    project=random_project,
                    lft=1,
                    rght=2,
                    tree_id=1,
                    level=0,
                )

    def create_tasks(self, tasks):
        batch = []
        total_created = 0

        for task in tasks:
            batch.append(task)

            if len(batch) == 1000:
                Task.objects.using(self.db).bulk_create(batch, batch_size=5000)
                total_created += len(batch)
                batch.clear()

        if batch:
            Task.objects.using(self.db).bulk_create(batch, batch_size=5000)
            total_created += len(batch)

        return total_created

    def seed_tasks(self):
        tasks = chain(
            self.w_tasks(0, 3, 0, 850_000),
            self.w_tasks(3, 13, 0, 36_171),
            self.w_tasks(13, 50, 0, 36_170),
        )

        total_created = self.create_tasks(tasks)

        # Subtask create dan oldin task guruxlimz project bo'yicha.
        self.group_tasks_by_project_data()

        subtasks = chain(
            self.w_sub_tasks(0, 3, 0, 150_000),
            self.w_sub_tasks(3, 4, 0, 6_382),
            self.w_sub_tasks(4, 50, 0, 6_383),
        )

        total_created += self.create_tasks(subtasks)

        Task.objects.db_manager(self.db).rebuild()

        # Subtask yaratib bo'lgach, endi bu mapping kerak emas.
        self.tasks_by_projects.clear()
        del self.tasks_by_projects
        

        self.stdout.write(
            self.style.SUCCESS(
                f"{total_created} tasks created successfully!"
            )
        )

    def seed_comments(self):
        """task,author,text"""
        total = self.scaled_count(3_000_000)
        batch_size = 10_000

        now = timezone.now()
        start_date = now - timedelta(days=730)
        max_seconds = int((now - start_date).total_seconds())

        for start in range(0, total, batch_size):
            comments = self.t_comments(
                start,
                min(start + batch_size, total),
                start_date,
                max_seconds
            )

            Comments.objects.using(self.db).bulk_create(
                comments,
                batch_size=batch_size
            )
            Comments.objects.db_manager(self.db).rebuild()
        self.stdout.write(
            self.style.SUCCESS(
                f"{total:,} comments created successfully!"
            )
        )

    def t_comments(self, start, end, start_date, max_seconds):
        for i in range(start, end):
            workspace = random.choice(self.workspace)
            workspace_id = workspace.pk

            task_id = random.choice(
                self.tasks_by_workspace[workspace_id]
            )

            members = self.members_by_workspace[workspace_id]
            author_id = random.choice(members).user_id

            yield Comments(
                task_id=task_id,
                author_id=author_id,
                text=f"Comment text {i}",
                created_at=start_date + timedelta(
                seconds=random.randint(0, max_seconds)),
                lft=1,
                tree_id=1,
                rght=2,
                level=0,

                )

    def t_audit_logs(self, start, end, content_type, start_date, max_seconds):
        actions = [
            "created",
            "updated",
            "assigned",
            "completed",
            "archived"
        ]

        for i in range(start, end):
            workspace = random.choice(self.workspace)
            workspace_id = workspace.pk

            task_id = random.choice(
                self.tasks_by_workspace[workspace_id]
            )

            actor = random.choice(
                self.members_by_workspace[workspace_id]
            )

            yield AuditLog(
                actor=actor,
                action=random.choice(actions),
                content_type=content_type,
                object_id=task_id,
                old_value={"status": "CREATED"},
                new_value={"status": "COMPLETED"},
                created_at=start_date + timedelta(
                    seconds=random.randint(0, max_seconds)
                )
            )

    def seed_audit_logs(self):
        total = self.scaled_count(20_000_000)
        batch_size = 10_000

        now = timezone.now()
        start_date = now - timedelta(days=730)
        max_seconds = int((now - start_date).total_seconds())

        content_type = ContentType.objects.db_manager(self.db).get_for_model(Task)
        for start in range(0, total, batch_size):
            audit_logs = self.t_audit_logs(
                start,
                min(start + batch_size, total),
                content_type,
                start_date,
                max_seconds
            )

            AuditLog.objects.using(self.db).bulk_create(
                audit_logs,
                batch_size=batch_size
            )


        self.stdout.write(
            self.style.SUCCESS(
                f"{total:,} audit logs created successfully!"
            )
        )

    def seed_notifications(self):
        """recipient, notification_type, title, message, task, comment, is_read, created_at, read_at"""

        total = self.scaled_count(10_000_000)
        batch_size = 10_000

        now = timezone.now()
        start_date = now - timedelta(days=730)
        max_seconds = int((now - start_date).total_seconds())

        for start in range(0, total, batch_size):
            notifications = self.t_notifications(
                start,
                min(start + batch_size, total),
                start_date,
                max_seconds
            )

            Notification.objects.using(self.db).bulk_create(
                notifications,
                batch_size=batch_size
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"{total:,} notifications created successfully!"
            )
        )

    def t_notifications(self, start, end, start_date, max_seconds):
        now = timezone.now()
        notification_types = Notification.NotificationType.values

        for i in range(start, end):
            workspace = random.choice(self.workspace)
            workspace_id = workspace.pk

            task_id = random.choice(
                self.tasks_by_workspace[workspace_id]
            )

            members = self.members_by_workspace[workspace_id]
            recipient_id = random.choice(members).user_id

            is_read = random.random() < 0.85

            created_at = start_date + timedelta(
                seconds=random.randint(0, max_seconds)
            )

            read_at = (
                created_at + timedelta(
                    seconds=random.randint(
                        0,
                        max(0, int((now - created_at).total_seconds()))
                    )
                )
                if is_read else None
            )

            yield Notification(
                recipient_id=recipient_id,
                notification_type=random.choice(notification_types),
                title=f"Notification {i}",
                message=f"Notification message {i}",
                task_id=task_id,
                is_read=is_read,
                created_at=created_at,
                read_at=read_at
            )


