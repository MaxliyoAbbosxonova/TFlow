import random
from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from audit_log.models import AuditLog
from task.models import Task


class AuditLogMixin:

    def t_audit_logs(self, start, end, content_type, start_date, max_seconds, interval_1, interval_2):
        actions = [
            "created",
            "updated",
            "assigned",
            "completed",
            "archived"
        ]

        count = self.scaled_count(
            interval_2 - interval_1,
            minimum=1,
        )

        for i in range(start, end):
            for j in range(interval_1, interval_1 + count):
                workspace = self.workspace[i]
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

    def create_audit_logs(self, logs):
        batch = []
        total_created = 0

        for log in logs:
            batch.append(log)

            if len(batch) >= self.BATCH_SIZE:
                AuditLog.objects.using(self.db).bulk_create(batch, batch_size=self.BATCH_SIZE)
                total_created += len(batch)
                batch.clear()

        if batch:
            AuditLog.objects.using(self.db).bulk_create(batch, batch_size=self.BATCH_SIZE)
            total_created += len(batch)

        return total_created

    def seed_audit_logs(self):
        now = timezone.now()
        start_date = now - timedelta(days=730)
        max_seconds = int((now - start_date).total_seconds())

        content_type = ContentType.objects.db_manager(self.db).get_for_model(Task)

        logs = (
                self.create_audit_logs(self.t_audit_logs(0, 3, content_type=content_type,
                                                         start_date=start_date, max_seconds=max_seconds, interval_1=1,
                                                         interval_2=5_000_000)) +
                self.create_audit_logs(self.t_audit_logs(3, 49, content_type=content_type,
                                                         start_date=start_date, max_seconds=max_seconds, interval_1=1,
                                                         interval_2=106_383)) +
                self.create_audit_logs(self.t_audit_logs(49, 50, content_type=content_type,
                                                         start_date=start_date, max_seconds=max_seconds, interval_1=1,
                                                         interval_2=106_382))
        )

        self.stdout.write(
            self.style.SUCCESS(
                # f"{total_created} tasks created successfully!"
                f"{logs} logs created successfully!"
            )
        )\

