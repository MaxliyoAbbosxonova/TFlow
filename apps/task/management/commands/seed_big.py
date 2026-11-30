import random
import time
from datetime import timedelta
from collections import defaultdict
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone
from project.models import Project
from task.models import WorkflowStatus, Workflow,WorkflowTransition
from team.models import Team
from users.models import Users
from workspace.models import Workspace, WorkspaceMember

# To'liq hajm (scale=1.0)
BASE_COUNTS = {
    "workspace": 50,
    "user": 20_000,
    "workspace_member": 30_000,
    "team": 1_000,
    "project": 2_000,
    "task": 5_000_000,
    "comment": 3_000_000,
    "audit_log": 20_000_000,
    "notification": 10_000_000,
}

MIN_COUNTS = {
    "workspace": 5,   # 3 ta katta + kamida 2 ta oddiy
    "project": 150,   # kichik hajmda ham oddiy project'lar gigantlardan ancha kichik bo'lishi uchun
}

GIANT_PER_WHALE = 4           # har bir katta workspace'dagi gigant project'lar soni
GIANT_PROJECT_TASKS = 200_000  # gigant project hajmi (scale=1.0 da)
WHALE_WORKSPACES = 3            # katta workspace'lar soni
WHALE_TASK_SHARE = 0.20
ALLOWED_DATABASES = {"seed_lab"}

SEED_PASSWORD = "test1234"
FIRST_NAMES = ["Aziz", "Dilnoza", "Jasur", "Malika", "Bekzod", "Nilufar",
               "Sardor", "Kamola", "Otabek", "Madina", "Javohir", "Shahnoza"]
LAST_NAMES = ["Karimov", "Rahimova", "Toshmatov", "Yusupova", "Aliyev",
              "Saidova", "Ergashev", "Qodirova", "Nazarov", "Islomova"]

# (nechta workspace'ga a'zo, userlar ulushi) → o'rtacha 1.5 a'zolik
MEMBERSHIPS_PER_USER = [(1, 0.6), (2, 0.3), (3, 0.1)]
WHALE_MEMBER_WEIGHT = 9  # katta workspace oddiysidan ~9 barobar ko'p a'zo oladi


def proportional_split(total, weights, minimum=0):
    """total ni weights nisbatida butun sonlarga bo'ladi; yig'indi total ga teng bo'ladi."""
    s = sum(weights)
    parts = [max(minimum, int(total * w / s)) for w in weights]
    order = sorted(range(len(weights)), key=lambda i: -weights[i])
    i = 0
    while sum(parts) < total:  # yaxlitlashda yo'qolgan qoldiqni eng og'ir qismlarga beramiz
        parts[order[i % len(order)]] += 1
        i += 1
    return parts


class Command(BaseCommand):
    help = "Bo'sh bazani katta sintetik ma'lumot bilan to'ldiradi"

    def add_arguments(self, parser):
        parser.add_argument("--scale", type=float, default=1.0,
                            help="Hajm koeffitsiyenti: 1.0 to'liq hajm, 0.01 CI uchun")
        parser.add_argument("--seed", type=int, default=42,
                            help="Tasodifiy sonlar uchun boshlang'ich qiymat")
        parser.add_argument("--reset", action="store_true",
                            help="Avval seed jadvallarini tozalaydi")

    # ------------------------------------------------------------------
    # Asosiy oqim
    # ------------------------------------------------------------------
    def handle(self, *args, **options):
        self.scale = options["scale"]
        self.seed = options["seed"]
        self.reset = options["reset"]

        self.check_safety()
        self.prepare_database()
        self.counts = self.compute_counts()
        self.print_counts()

        self.rng = random.Random(self.seed)
        with connection.cursor() as cur:
            cur.execute("SELECT setseed(%s)", [(self.seed % 1000) / 1000])
            cur.execute("SET synchronous_commit = off")

        self.timings = {}
        total_start = time.perf_counter()

        self.stage("users", self.seed_users)
        self.stage("workspaces", self.seed_workspaces)
        self.stage("workspace_members", self.seed_workspace_members)
        self.stage("teams", self.seed_teams)
        self.stage("projects", self.seed_projects)
        self.stage("workflows", self.seed_workflows)
        self.stage("tasks", self.seed_tasks)
        self.stage("comments", self.seed_comments)
        self.stage("audit_logs", self.seed_audit_logs)
        self.stage("notifications", self.seed_notifications)

        self.timings["JAMI"] = time.perf_counter() - total_start
        self.print_timings()

    # ------------------------------------------------------------------
    # Tekshiruvlar va yordamchi metodlar
    # ------------------------------------------------------------------
    def check_safety(self):
        if self.scale <= 0:
            raise CommandError("--scale musbat son bo'lishi kerak")
        db_name = connection.settings_dict["NAME"]
        if db_name not in ALLOWED_DATABASES:
            raise CommandError(
                f"To'xtatildi: buyruq faqat {sorted(ALLOWED_DATABASES)} bazalarida ishlaydi. "
                f"Hozirgi baza: {db_name}"
            )

    def prepare_database(self):
        if self.reset:
            tables = ", ".join([Users._meta.db_table, Workspace._meta.db_table])
            with connection.cursor() as cur:
                # CASCADE: shu jadvallarga FK orqali bog'langan barcha jadvallar ham tozalanadi
                # RESTART IDENTITY: id hisoblagichlari 1 dan boshlanadi
                cur.execute(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
            self.stdout.write("Seed jadvallari tozalandi (--reset)")
        elif Users.objects.exists():
            raise CommandError("Baza bo'sh emas. Qaytadan to'ldirish uchun --reset parametrini qo'shing.")

    def compute_counts(self):
        counts = {}
        for name, base in BASE_COUNTS.items():
            n = max(1, round(base * self.scale))
            counts[name] = max(n, MIN_COUNTS.get(name, 1))
        return counts

    def print_counts(self):
        self.stdout.write(f"scale = {self.scale}, seed = {self.seed}")
        for name, n in self.counts.items():
            self.stdout.write(f"  {name:<18} {n:>12,}")
        self.stdout.write(f"  {'JAMI':<18} {sum(self.counts.values()):>12,}")

    def stage(self, name, fn):
        self.stdout.write(f"→ {name} ...")
        start = time.perf_counter()
        fn()
        self.timings[name] = time.perf_counter() - start
        self.stdout.write(f"  {name}: {self.timings[name]:.2f} s")

    def print_timings(self):
        self.stdout.write(self.style.SUCCESS("Tayyor. Bosqichlar vaqti:"))
        for name, seconds in self.timings.items():
            self.stdout.write(f"  {name:<18} {seconds:>8.2f} s")

    # ------------------------------------------------------------------
    # Bosqichlar
    # ------------------------------------------------------------------
    def seed_users(self):
        n = self.counts["user"]
        password_hash = make_password(SEED_PASSWORD)  # sekin amal, shuning uchun BIR MARTA
        now = timezone.now()

        objs = [
            Users(
                email=f"user{i}@seed.test",
                phone=f"+99890{i:07d}",
                first_name=self.rng.choice(FIRST_NAMES),
                last_name=self.rng.choice(LAST_NAMES),
                password=password_hash,
                date_joined=now - timedelta(days=self.rng.uniform(0, 730)),
                status=Users.Status.BLOCKED if self.rng.random() < 0.02 else Users.Status.ACTIVE,
            )
            for i in range(1, n + 1)
        ]
        created = Users.objects.bulk_create(objs, batch_size=2_000)
        self.user_ids = [u.id for u in created]
        self.stdout.write(f"  {len(self.user_ids):,} ta user")

    def seed_workspaces(self):
        n = self.counts["workspace"]
        owners = self.rng.sample(self.user_ids, n)  # har bir workspace'ga boshqa egasi

        objs = [
            Workspace(
                name=f"{'Big' if i <= WHALE_WORKSPACES else 'Team'} Workspace {i:03d}",
                description=f"Seed workspace #{i}",
                owner_id=owners[i - 1],
            )
            for i in range(1, n + 1)
        ]
        created = Workspace.objects.bulk_create(objs)
        self.workspace_ids = [w.id for w in created]
        self.whale_workspace_ids = self.workspace_ids[:WHALE_WORKSPACES]
        # Keyingi bosqichda egasini WORKSPACE_OWNER rolida a'zo qilamiz
        self.workspace_owner = dict(zip(self.workspace_ids, owners))
        self.stdout.write(f"  {len(self.workspace_ids):,} ta workspace, katta: {self.whale_workspace_ids}")

    # Keyingi qadamlarda to'ldiramiz
    def seed_workspace_members(self):
        Role = WorkspaceMember.Role
        ws_ids = self.workspace_ids
        ws_weights = [WHALE_MEMBER_WEIGHT if w in self.whale_workspace_ids else 1 for w in ws_ids]
        roles = [Role.ADMIN, Role.MANAGER, Role.TEAM_LEAD, Role.EMPLOYEE]
        role_weights = [2, 5, 8, 85]
        ks = [k for k, _ in MEMBERSHIPS_PER_USER]
        k_weights = [share for _, share in MEMBERSHIPS_PER_USER]

        # (workspace_id, user_id) -> rol. Lug'at kaliti takrorlanmaydi, demak juftlik ham takrorlanmaydi
        pairs = {}
        user_ws = defaultdict(set)  # user_id -> u a'zo bo'lgan workspace'lar

        # 1) Har bir workspace egasi WORKSPACE_OWNER rolida a'zo bo'ladi
        for ws_id, owner_id in self.workspace_owner.items():
            pairs[(ws_id, owner_id)] = Role.WORKSPACE_OWNER
            user_ws[owner_id].add(ws_id)

        # 2) Har bir user 1, 2 yoki 3 ta workspace'ga a'zo bo'ladi (katta workspace'lar ehtimoli yuqori)
        # 2) Aniq taqsimot: roppa-rosa 60% userga 1, 30% ga 2, 10% ga 3 ta workspace
        n_users = len(self.user_ids)
        k_list = []
        for k, share in MEMBERSHIPS_PER_USER:
            k_list += [k] * round(n_users * share)
        k_list = (k_list + [1] * n_users)[:n_users]  # yaxlitlash farqini to'g'rilash
        self.rng.shuffle(k_list)

        for user_id, k in zip(self.user_ids, k_list):
            k = min(k, len(ws_ids))
            chosen = user_ws[user_id]
            while len(chosen) < k:
                ws_id = self.rng.choices(ws_ids, weights=ws_weights)[0]
                if ws_id not in chosen:
                    chosen.add(ws_id)
                    pairs[(ws_id, user_id)] = self.rng.choices(roles, weights=role_weights)[0]
        objs = [WorkspaceMember(workspace_id=ws, user_id=u, role=role) for (ws, u), role in pairs.items()]
        created = WorkspaceMember.objects.bulk_create(objs, batch_size=5_000)

        # Keyingi bosqichlar uchun: har bir workspace'ning a'zolari
        self.members_by_ws = defaultdict(list)  # member_id: Task.assignee/reporter, AuditLog.actor
        self.member_users_by_ws = defaultdict(list)  # user_id: Comments.author, Notification.recipient
        self.team_leads_by_ws = defaultdict(list)  # user_id: Team.team_lead
        for m in created:
            self.members_by_ws[m.workspace_id].append(m.id)
            self.member_users_by_ws[m.workspace_id].append(m.user_id)
            if m.role == Role.TEAM_LEAD:
                self.team_leads_by_ws[m.workspace_id].append(m.user_id)

        whale_sizes = [len(self.members_by_ws[w]) for w in self.whale_workspace_ids]
        self.stdout.write(f"  {len(created):,} ta a'zolik, katta workspace'larda: {whale_sizes}")

    def seed_teams(self):
        ws_ids = self.workspace_ids
        # A'zolari ko'p workspace'da jamoalar ham ko'p bo'ladi
        per_ws = proportional_split(self.counts["team"],
                                    [len(self.members_by_ws[w]) for w in ws_ids], minimum=1)
        objs = []
        for ws_id, k in zip(ws_ids, per_ws):
            leads = self.team_leads_by_ws[ws_id] or self.member_users_by_ws[ws_id]
            for j in range(1, k + 1):
                objs.append(Team(name=f"Team {j:03d}", workspace_id=ws_id,
                                 team_lead_id=self.rng.choice(leads)))
        created = Team.objects.bulk_create(objs, batch_size=2_000)

        self.teams_by_ws = defaultdict(list)
        for t in created:
            self.teams_by_ws[t.workspace_id].append(t.id)
        self.stdout.write(f"  {len(created):,} ta team")

    def seed_projects(self):
        total_tasks = self.counts["task"]
        giant_size = max(1, round(GIANT_PROJECT_TASKS * self.scale))
        ws_ids = self.workspace_ids
        normal_ws = [w for w in ws_ids if w not in self.whale_workspace_ids]

        # 1) Har bir workspace'ga nechta task tushadi
        tasks_per_ws = {w: round(total_tasks * WHALE_TASK_SHARE) for w in self.whale_workspace_ids}
        rest = total_tasks - sum(tasks_per_ws.values())
        tasks_per_ws.update(zip(normal_ws, proportional_split(
            rest, [self.rng.uniform(0.5, 1.5) for _ in normal_ws])))

        # 2) Gigant project'lar
        plan = []  # (workspace_id, tasklar soni, gigantmi)
        remaining = dict(tasks_per_ws)
        for w in self.whale_workspace_ids:
            for _ in range(GIANT_PER_WHALE):
                plan.append((w, giant_size, True))
                remaining[w] -= giant_size

        # 3) Oddiy project'lar: qolgan tasklar ±60% farq bilan taqsimlanadi
        normal_count = self.counts["project"] - len(plan)
        projects_per_ws = proportional_split(normal_count, [remaining[w] for w in ws_ids], minimum=1)
        for w, k in zip(ws_ids, projects_per_ws):
            sizes = proportional_split(remaining[w], [self.rng.uniform(0.4, 1.6) for _ in range(k)])
            plan.extend((w, size, False) for size in sizes)

        # 4) Project obyektlari
        statuses = [Project.Status.PLANNED, Project.Status.ACTIVE,
                    Project.Status.COMPLETED, Project.Status.ARCHIVED]
        status_weights = [10, 50, 30, 10]
        number_in_ws = defaultdict(int)
        objs = []
        for w, n_tasks, is_giant in plan:
            number_in_ws[w] += 1
            teams = self.teams_by_ws[w]
            objs.append(Project(
                title=f"{'Giant' if is_giant else 'Project'} {number_in_ws[w]:04d}",
                workspace_id=w,
                team_id=self.rng.choice(teams) if teams else None,
                member_id=self.rng.choice(self.members_by_ws[w]),
                status=Project.Status.ACTIVE if is_giant
                else self.rng.choices(statuses, weights=status_weights)[0],
                description=f"Seed project, {n_tasks} task",
            ))
        created = Project.objects.bulk_create(objs, batch_size=2_000)

        # start_date maydonida auto_now_add bor, ORM uni har doim "hozir" qiladi.
        # Shuning uchun SQL bilan to'g'rilaymiz: barcha project'lar ~2 yil oldin boshlangan
        with connection.cursor() as cur:
            cur.execute(
                f"UPDATE {Project._meta.db_table} "
                f"SET start_date = now() - interval '730 days' - random() * interval '60 days'"
            )

        # Task bosqichi uchun reja: (project_id, workspace_id, tasklar soni)
        self.project_plan = [(p.id, w, n) for p, (w, n, _) in zip(created, plan)]

        normal_sizes = [n for _, n, g in plan if not g]
        self.stdout.write(
            f"  {len(created):,} ta project: gigant {len(plan) - len(normal_sizes)} × {giant_size:,}, "
            f"oddiy {min(normal_sizes):,}–{max(normal_sizes):,} task. "
            f"Rejadagi tasklar: {sum(n for _, _, n in self.project_plan):,}"
        )

    def seed_workflows(self):
        categories = list(WorkflowStatus.Category)  # TODO, IN_PROGRESS, ..., ARCHIVED, e'lon qilingan tartibda
        project_ids = [p for p, _, _ in self.project_plan]

        # 1) Har bir project'ga bitta workflow
        workflows = Workflow.objects.bulk_create(
            [Workflow(project_id=p, name="Default workflow") for p in project_ids],
            batch_size=2_000,
        )

        # 2) Har bir workflow'ga 6 ta status
        status_objs = [
            WorkflowStatus(
                workflow_id=wf.id,
                name=cat.label,
                category=cat.value,
                order=i,
                is_initial=(i == 0),
            )
            for wf in workflows
            for i, cat in enumerate(categories)
        ]
        statuses = WorkflowStatus.objects.bulk_create(status_objs, batch_size=5_000)

        # project_id -> {kategoriya: status_id}. Task bosqichida kerak bo'ladi
        wf_to_project = {wf.id: wf.project_id for wf in workflows}
        self.status_ids_by_project = defaultdict(dict)
        for s in statuses:
            self.status_ids_by_project[wf_to_project[s.workflow_id]][s.category] = s.id

        # 3) Chiziqli o'tishlar: TODO → IN_PROGRESS → ... → ARCHIVED
        transition_objs = []
        for wf in workflows:
            ids = [self.status_ids_by_project[wf.project_id][cat.value] for cat in categories]
            transition_objs += [
                WorkflowTransition(workflow_id=wf.id, from_status_id=a, to_status_id=b)
                for a, b in zip(ids, ids[1:])
            ]
        WorkflowTransition.objects.bulk_create(transition_objs, batch_size=5_000)

        self.stdout.write(
            f"  {len(workflows):,} ta workflow, {len(statuses):,} ta status, "
            f"{len(transition_objs):,} ta o'tish"
        )

    def seed_tasks(self):
        pass

    def seed_comments(self):
        pass

    def seed_audit_logs(self):
        pass

    def seed_notifications(self):
        pass