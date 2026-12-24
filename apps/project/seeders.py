import random
from itertools import chain

from project.models import Project
from team.models import Team
from workspace.models import WorkspaceMember


class ProjectMixin:

    def w_members_teams(self, start, end, interval_1, interval_2):
        projects = []
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )
        for i in range(start, end):
            workspace = self.workspace[i]

            for j in range(interval_1, interval_1 + count):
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

    def assign_teams_to_members(self):
        through = WorkspaceMember.team.through
        member_field = next(
            field for field in through._meta.fields
            if field.is_relation and field.remote_field.model == WorkspaceMember
        )

        team_field = next(
            field for field in through._meta.fields
            if field.is_relation and field.remote_field.model == Team)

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

            if len(batch) >= self.BATCH_SIZE:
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
