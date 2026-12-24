import random

from team.models import Team


class TeamMixin:
    def w_teams(self, start, end, interval_1, interval_2):
        teams = []
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )
        for i in range(start, end):
            workspace = self.workspace[i]
            for j in range(interval_1, interval_1 + count):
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
