from django.db import migrations


def populate_customer_profiles(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    CustomerProfile = apps.get_model("accounts", "CustomerProfile")

    database = schema_editor.connection.alias

    profiles = (
        CustomerProfile(
            user_id=user_id,
            first_name=first_name,
            last_name=last_name,
        )
        for user_id, first_name, last_name in (
            User.objects.using(database).values_list(
                "id",
                "first_name",
                "last_name",
            )
        )
    )

    CustomerProfile.objects.using(database).bulk_create(
        profiles,
        batch_size=500,
    )


def restore_user_names(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    CustomerProfile = apps.get_model("accounts", "CustomerProfile")

    database = schema_editor.connection.alias

    profiles = CustomerProfile.objects.using(database).iterator(
        chunk_size=500,
    )

    batch = []

    for profile in profiles:
        user = User(
            id=profile.user_id,
            first_name=profile.first_name,
            last_name=profile.last_name,
        )
        batch.append(user)

        if len(batch) == 500:
            User.objects.using(database).bulk_update(
                batch,
                ["first_name", "last_name"],
            )
            batch.clear()

    if batch:
        User.objects.using(database).bulk_update(
            batch,
            ["first_name", "last_name"],
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0009_address_customerprofile_user_phone_e164_and_more"),
    ]

    operations = [
        migrations.RunPython(
            populate_customer_profiles,
            reverse_code=restore_user_names,
        ),
    ]