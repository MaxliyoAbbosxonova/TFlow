import random

from workspace.models import Workspace, WorkspaceMember


class WorkspaceMixin:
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
