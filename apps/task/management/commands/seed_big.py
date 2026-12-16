import random
import time
from datetime import timedelta
from itertools import accumulate

from django.contrib.auth.hashers import make_password
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from comment.models import Comments
from project.models import Project
from task.models import Task, Workflow, WorkflowStatus
from team.models import Team
from users.models import Users
from workspace.models import Workspace, WorkspaceMember
from notification.models import Notification  # app nomini o'zingiznikiga moslang
from audit_log.models import AuditLog              # app nomini o'zingiznikiga moslang

COUNTS = {
    "user": 20_000, "workspace": 50, "member": 30_000, "team": 1_000, "project": 2_000,
    "comment": 3_000_000, "audit": 20_000_000, "notification": 10_000_000,
}
GIANT = 200_000  # gigant project'dagi tasklar soni
BATCH = 5_000


def save(model, objs):
    """Generator'dan kelgan obyektlarni BATCH tadan yozadi, shunda xotira to'lmaydi."""
    batch = []
    for obj in objs:
        batch.append(obj)
        if len(batch) == BATCH:
            model.objects.bulk_create(batch)
            batch = []
    if batch:
        model.objects.bulk_create(batch)


class Command(BaseCommand):
    help = "Bazani sinov ma'lumotlari bilan to'ldiradi (bulk_create)"

    def add_arguments(self, parser):
        parser.add_argument("--scale", type=float, default=1.0)

    def handle(self, *args, **options):
        if connection.settings_dict["NAME"] != "seed_lab":  # real bazani himoya qiladi
            raise CommandError("Faqat seed_lab bazasida ishlaydi")

        self.scale = options["scale"]
        self.now = timezone.now()
        random.seed(42)  # har safar bir xil ma'lumot

        # auto_now / auto_now_add o'z sanamizni yozishga xalaqit bermasin (faqat shu buyruq ichida)
        for model, name in [(Project, "start_date"), (Task, "created_at"), (Comments, "created_at"),
                            (Comments, "updated_at"), (AuditLog, "created_at"), (Notification, "created_at")]:
            field = model._meta.get_field(name)
            field.auto_now = field.auto_now_add = False

        # Oldingi seed ma'lumotlarini tozalash (bog'liq jadvallar ham CASCADE bilan tozalanadi)
        with connection.cursor() as cur:
            cur.execute(f"TRUNCATE {Users._meta.db_table}, {Workspace._meta.db_table} RESTART IDENTITY CASCADE")

        for step in [self.users, self.workspaces, self.members, self.teams, self.projects,
                     self.tasks, self.comments, self.audit_logs, self.notifications]:
            start = time.time()
            step()
            self.stdout.write(f"{step.__name__}: {time.time() - start:.1f} s")

    def n(self, name):
        return max(1, int(COUNTS[name] * self.scale))

    # ---------------- Kichik jadvallar ----------------

    def users(self):
        password = make_password("test1234")  # sekin ishlaydi, shuning uchun bir marta
        objs = [Users(email=f"user{i}@seed.test", password=password,
                      date_joined=self.now - timedelta(days=random.uniform(0, 730)))
                for i in range(self.n("user"))]
        self.user_ids = [u.id for u in Users.objects.bulk_create(objs, batch_size=BATCH)]

    def workspaces(self):
        count = max(5, self.n("workspace"))
        objs = [Workspace(name=f"Workspace {i}", owner_id=random.choice(self.user_ids))
                for i in range(count)]
        self.ws_ids = [w.id for w in Workspace.objects.bulk_create(objs)]
        # Dastlabki 3 tasi katta: ular boshqalardan 5 barobar ko'p a'zo va project oladi
        self.ws_weights = [5 if i < 3 else 1 for i in range(count)]

    def members(self):
        roles = ["ADMIN", "MANAGER", "TEAM_LEAD", "EMPLOYEE"]
        objs = []
        for user_id in self.user_ids:
            k = random.choices([1, 2, 3], weights=[60, 30, 10])[0]  # o'rtacha 1,5 ta workspace
            chosen = set()
            while len(chosen) < k:
                chosen.add(random.choices(self.ws_ids, weights=self.ws_weights)[0])
            for ws_id in chosen:
                objs.append(WorkspaceMember(workspace_id=ws_id, user_id=user_id,
                                            role=random.choices(roles, weights=[2, 5, 8, 85])[0]))
        created = WorkspaceMember.objects.bulk_create(objs, batch_size=BATCH)

        self.members_by_ws = {ws: [] for ws in self.ws_ids}  # task assignee, audit actor uchun
        self.users_by_ws = {ws: [] for ws in self.ws_ids}    # comment author, notification uchun
        for m in created:
            self.members_by_ws[m.workspace_id].append(m.id)
            self.users_by_ws[m.workspace_id].append(m.user_id)

    def teams(self):
        objs = []
        for i in range(self.n("team")):
            ws_id = random.choices(self.ws_ids, weights=self.ws_weights)[0]
            objs.append(Team(name=f"Team {i}", workspace_id=ws_id,
                             team_lead_id=random.choice(self.users_by_ws[ws_id])))
        Team.objects.bulk_create(objs, batch_size=BATCH)

    def projects(self):
        objs, self.sizes = [], []
        for i in range(self.n("project")):
            if i < 12:  # 12 ta gigant: 3 ta katta workspace'da 4 tadan
                ws_id, size = self.ws_ids[i % 3], int(GIANT * self.scale)
            else:       # qolganlarida 500–2100 tadan task
                ws_id = random.choices(self.ws_ids, weights=self.ws_weights)[0]
                size = max(1, int(random.randint(500, 2100) * self.scale))
            objs.append(Project(title=f"Project {i}", workspace_id=ws_id,
                                member_id=random.choice(self.members_by_ws[ws_id]),
                                status=random.choice(["PLANNED", "ACTIVE", "COMPLETED", "ARCHIVED"]),
                                start_date=self.now - timedelta(days=760)))
            self.sizes.append(size)
        self.project_list = Project.objects.bulk_create(objs, batch_size=BATCH)

        # Har bir project'ga bitta workflow va unda 6 ta status
        workflows = Workflow.objects.bulk_create(
            [Workflow(project_id=p.id, name="Default") for p in self.project_list], batch_size=BATCH)
        categories = ["TODO", "IN_PROGRESS", "CODE_REVIEW", "QA", "DONE", "ARCHIVED"]
        statuses = WorkflowStatus.objects.bulk_create(
            [WorkflowStatus(workflow_id=w.id, name=c, category=c, order=i, is_initial=(i == 0))
             for w in workflows for i, c in enumerate(categories)], batch_size=BATCH)

        project_of = {w.id: w.project_id for w in workflows}
        self.status_ids = {}  # project_id -> {kategoriya: status_id}
        for s in statuses:
            self.status_ids.setdefault(project_of[s.workflow_id], {})[s.category] = s.id

    # ---------------- Task ----------------

    def tasks(self):
        self.task_ranges = []  # (workspace_id, birinchi task id, oxirgi task id)
        tree_id = 0
        for project, size in zip(self.project_list, self.sizes):
            n_sub = int(size * 0.15)  # 15% subtask
            roots = []
            for i in range(size - n_sub):
                tree_id += 1
                # Birinchi n_sub ta task'ning bittadan subtask'i bor: k=1 → rght = 2·1 + 2 = 4
                roots.append(self.new_task(project, lft=1, rght=4 if i < n_sub else 2,
                                           level=0, tree_id=tree_id))
            roots = Task.objects.bulk_create(roots, batch_size=BATCH)

            # Subtask: j=1 → lft = 2, rght = 3, daraxti otasiniki bilan bir xil
            subs = [self.new_task(project, parent_id=r.id, lft=2, rght=3, level=1, tree_id=r.tree_id)
                    for r in roots[:n_sub]]
            subs = Task.objects.bulk_create(subs, batch_size=BATCH)

            ids = [t.id for t in roots + subs]
            self.task_ranges.append((project.workspace_id, min(ids), max(ids)))

        # Katta project'lardagi tasklar keyingi bosqichlarda ko'proq tanlanishi uchun
        self.cum = list(accumulate(last - first + 1 for _, first, last in self.task_ranges))

    def new_task(self, project, **mptt):
        r = random.random()
        closed = r < 0.70  # 70% DONE yoki ARCHIVED
        if r < 0.55:
            category = "DONE"
        elif r < 0.70:
            category = "ARCHIVED"
        else:
            category = random.choice(["TODO", "IN_PROGRESS", "CODE_REVIEW", "QA"])

        if closed:                     # yopilgan: oxirgi 2 yil ichida
            deadline = self.now - timedelta(days=random.uniform(0, 730))
        elif random.random() < 0.25:   # ochiq, muddati o'tgan
            deadline = self.now - timedelta(days=random.uniform(0, 60))
        else:                          # ochiq, kelgusi 3 oy ichida
            deadline = self.now + timedelta(days=random.uniform(0, 90))

        members = self.members_by_ws[project.workspace_id]
        return Task(
            project_id=project.id,
            status_id=self.status_ids[project.id][category],
            assignee_id=random.choice(members),
            reporter_id=random.choice(members),
            priority=random.choice(["LOW", "MEDIUM", "HIGH", "CRITICAL"]),
            deadline=deadline,
            created_at=min(deadline, self.now) - timedelta(days=random.uniform(1, 60)),
            completed_at=deadline if closed else None,
            is_overdue=not closed and deadline < self.now,
            **mptt,
        )

    def pick_task(self):
        """Tasodifiy task tanlaydi (katta project'dagilar ko'proq). (workspace_id, task_id) qaytaradi."""
        ws_id, first, last = random.choices(self.task_ranges, cum_weights=self.cum)[0]
        return ws_id, random.randint(first, last)

    # ---------------- Katta jadvallar ----------------

    def comments(self):
        def gen():
            for i in range(self.n("comment")):
                ws_id, task_id = self.pick_task()
                created = self.now - timedelta(days=random.uniform(0, 730))
                yield Comments(task_id=task_id, author_id=random.choice(self.users_by_ws[ws_id]),
                               text="Izoh " * random.randint(1, 50), created_at=created,
                               updated_at=created.date(),
                               lft=1, rght=2, level=0, tree_id=i + 1)  # har bir izoh alohida daraxt
        save(Comments, gen())

    def audit_logs(self):
        task_type = ContentType.objects.get_for_model(Task).id
        actions = ["created", "updated", "status_changed", "assigned"]
        count = self.n("audit")

        def gen():
            for i in range(count):
                ws_id, task_id = self.pick_task()
                yield AuditLog(actor_id=random.choice(self.members_by_ws[ws_id]),
                               action=random.choice(actions),
                               content_type_id=task_type, object_id=task_id,
                               new_value={"status": "DONE"},
                               # Vaqt tartibida: 2 yil oldindan bugungacha
                               created_at=self.now - timedelta(days=730 * (1 - i / count)))
        save(AuditLog, gen())

    def notifications(self):
        types = ["TASK_ASSIGNED", "MENTION", "STATUS_CHANGED", "DEADLINE_SOON", "TASK_OVERDUE"]

        def gen():
            for _ in range(self.n("notification")):
                ws_id, task_id = self.pick_task()
                created = self.now - timedelta(days=random.uniform(0, 730))
                is_read = random.random() < 0.85  # 85% o'qilgan
                yield Notification(recipient_id=random.choice(self.users_by_ws[ws_id]),
                                   notification_type=random.choice(types),
                                   title="Bildirishnoma", message="Seed xabar",
                                   task_id=task_id, is_read=is_read, created_at=created,
                                   read_at=created + timedelta(hours=1) if is_read else None)
        save(Notification, gen())