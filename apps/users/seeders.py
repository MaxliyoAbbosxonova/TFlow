from users.models import Profile, Users


class UserSeederMixin:
    def seed_profile(self):
        total = self.scaled_count(20_000)
        """username,first_name,last_name"""
        profile = [
            Profile(username=f"profile {i}", first_name=f"first{i}", last_name=f"last{i}")
            for i in range(total)]
        self.created_profiles = Profile.objects.using(self.db).bulk_create(
            profile,
            batch_size=self.BATCH_SIZE,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.created_profiles)} profiles created successfully!"
            )
        )

    def seed_users(self):
        """email , profile """

        users = [Users(email=f"user{i}@gmail.com",
                       profile=profile) for i, profile in enumerate(self.created_profiles)]

        self.users = Users.objects.using(self.db).bulk_create(
            users,
            batch_size=500,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(self.users)} users created successfully!"
            )
        )
