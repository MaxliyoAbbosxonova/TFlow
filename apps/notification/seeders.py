
import random
from datetime import timedelta

from django.utils import timezone

from notification.models import Notification


class NotificationMixin:

    def create_notification(self, notifications):
        batch = []
        total_created = 0

        for notification in notifications:
            batch.append(notification)

            if len(batch) >= self.BATCH_SIZE:
                Notification.objects.using(self.db).bulk_create(batch, batch_size=self.BATCH_SIZE)
                total_created += len(batch)
                batch.clear()

        if batch:
            Notification.objects.using(self.db).bulk_create(batch, batch_size=self.BATCH_SIZE)
            total_created += len(batch)

        return total_created

    def seed_notifications(self):
        """recipient, notification_type, title, message, task, comment, is_read, created_at, read_at"""

        now = timezone.now()
        start_date = now - timedelta(days=730)
        max_seconds = int((now - start_date).total_seconds())

        notifications = (
                self.create_notification(self.t_notifications(0, 3,
                                                              start_date=start_date, max_seconds=max_seconds,
                                                              interval_1=1,
                                                              interval_2=2_500_000)) +
                self.create_notification(self.t_notifications(3, 49,
                                                              start_date=start_date, max_seconds=max_seconds,
                                                              interval_1=1,
                                                              interval_2=53_196)) +
                self.create_notification(self.t_notifications(49, 50,
                                                              start_date=start_date, max_seconds=max_seconds,
                                                              interval_1=1,
                                                              interval_2=53_191))
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"{notifications} notifications created successfully!"
            )
        )

    def t_notifications(self, start, end, start_date, max_seconds, interval_1, interval_2):
        now = timezone.now()
        notification_types = Notification.NotificationType.values
        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )

        for i in range(start, end):
            workspace = self.workspace[i]
            workspace_id = workspace.pk

            for j in range(interval_1, interval_1 + count):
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