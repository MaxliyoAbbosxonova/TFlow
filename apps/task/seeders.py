import random
from array import array

from django.db import connections, transaction

from task.models import Task, Workflow, WorkflowStatus


class TaskMixin:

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

            for j in range(interval_1, interval_1 + count):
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

            for j in range(interval_1, interval_1 + count):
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

        def save_batch():
            nonlocal total_created

            created = Task.objects.using(self.db).bulk_create(
                batch,
                batch_size=self.BATCH_SIZE
            )

            for task in created:
                workspace_id = self.workspace_by_project[task.project_id]

                self.tasks_by_workspace.setdefault(
                    workspace_id,
                    array("q")
                ).append(task.pk)

                if task.parent_id is None:
                    self.tasks_by_projects.setdefault(
                        task.project_id,
                        array("q")
                    ).append(task.pk)

            total_created += len(created)
            batch.clear()

        for task in tasks:
            batch.append(task)

            if len(batch) >= self.BATCH_SIZE:
                save_batch()

        if batch:
            save_batch()

        return total_created

    def rebuild_task_tree(self):
        """
        Task.objects.rebuild() o'rniga.

        Daraxt ikki darajali: root task va uning subtasklari. Shuning uchun
        MPTT qiymatlarini (tree_id, lft, rght, level) har bir tugun uchun
        alohida so'rov bilan emas, 2 ta UPDATE bilan hisoblaymiz:

            root:    tree_id = unikal raqam, lft = 1, rght = 2 + 2 * bolalar_soni, level = 0
            subtask: tree_id = parentniki, lft = 2 * n, rght = 2 * n + 1, level = 1
                     (n = subtaskning parent ichidagi tartib raqami, 1 dan boshlanadi)
        """
        mptt = Task._mptt_meta
        qn = connections[self.db].ops.quote_name

        table = qn(Task._meta.db_table)
        pk = qn(Task._meta.pk.column)
        parent = qn(Task._meta.get_field("parent").column)
        tree_id = qn(Task._meta.get_field(mptt.tree_id_attr).column)
        lft = qn(Task._meta.get_field(mptt.left_attr).column)
        rght = qn(Task._meta.get_field(mptt.right_attr).column)
        level = qn(Task._meta.get_field(mptt.level_attr).column)

        roots_sql = f"""
                UPDATE {table} AS t
                SET {tree_id} = r.new_tree_id,
                    {lft} = 1,
                    {rght} = 2 + 2 * r.children,
                    {level} = 0
                FROM (
                    SELECT p.{pk} AS id,
                           ROW_NUMBER() OVER (ORDER BY p.{pk}) AS new_tree_id,
                           COUNT(c.{pk}) AS children
                    FROM {table} AS p
                    LEFT JOIN {table} AS c ON c.{parent} = p.{pk}
                    WHERE p.{parent} IS NULL
                    GROUP BY p.{pk}
                ) AS r
                WHERE t.{pk} = r.id
            """

        # Bu UPDATE roots_sql dan keyin ishlaydi: p.tree_id allaqachon yangi.
        subtasks_sql = f"""
                UPDATE {table} AS t
                SET {tree_id} = p.{tree_id},
                    {lft} = 2 * s.rn,
                    {rght} = 2 * s.rn + 1,
                    {level} = 1
                FROM (
                    SELECT {pk} AS id,
                           {parent} AS parent_id,
                           ROW_NUMBER() OVER (PARTITION BY {parent} ORDER BY {pk}) AS rn
                    FROM {table}
                    WHERE {parent} IS NOT NULL
                ) AS s
                JOIN {table} AS p ON p.{pk} = s.parent_id
                WHERE t.{pk} = s.id
            """

        with transaction.atomic(using=self.db):
            with connections[self.db].cursor() as cursor:
                cursor.execute(roots_sql)
                roots = cursor.rowcount

                cursor.execute(subtasks_sql)
                subtasks = cursor.rowcount

        # Katta UPDATE dan keyin statistikani yangilash (VACUUM emas, tranzaksiyadan tashqarida)
        with connections[self.db].cursor() as cursor:
            cursor.execute(f"ANALYZE {table}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Task tree computed: {roots:,} roots, {subtasks:,} subtasks"
            )
        )

    def seed_tasks(self):

        self.tasks_by_projects = {}
        self.tasks_by_workspace = {}

        self.workspace_by_project = {
            project.pk: project.workspace_id
            for project in self.projects
        }

        tasks = (
                self.create_tasks(self.w_tasks(0, 3, 0, 850_000)) +
                self.create_tasks(self.w_tasks(3, 13, 0, 36_171)) +
                self.create_tasks(self.w_tasks(13, 50, 0, 36_170))
        )

        subtasks = (
                self.create_tasks(self.w_sub_tasks(0, 3, 0, 150_000)) +
                self.create_tasks(self.w_sub_tasks(3, 4, 0, 6_382)) +
                self.create_tasks(self.w_sub_tasks(4, 50, 0, 6_383))
        )

        self.rebuild_task_tree()

        self.tasks_by_projects.clear()
        del self.tasks_by_projects

        self.stdout.write(
            self.style.SUCCESS(
                f"{tasks + subtasks:,} tasks created successfully!"
            )
        )
