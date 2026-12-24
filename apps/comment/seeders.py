
import random
from datetime import timedelta

from django.utils import timezone

from comment.models import Comments


class CommentMixin:

    def seed_comments(self):
        """task,author,text"""
        total = self.scaled_count(3_000_000)
        batch_size = 5000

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
        # Comments.objects.db_manager(self.db).rebuild()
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