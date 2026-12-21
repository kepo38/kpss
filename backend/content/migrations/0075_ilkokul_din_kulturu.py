from django.db import migrations


def seed_din(apps, schema_editor):
    Subject = apps.get_model("content", "Subject")
    Topic = apps.get_model("content", "Topic")
    subject, _ = Subject.objects.get_or_create(
        slug="ilk-din",
        defaults={
            "name": "Din Kültürü",
            "sort_order": 45,
            "is_active": True,
            "content_bank": "ilkokul",
        },
    )
    if subject.content_bank != "ilkokul" or subject.name != "Din Kültürü":
        subject.content_bank = "ilkokul"
        subject.name = "Din Kültürü"
        subject.save(update_fields=["content_bank", "name"])
    for t_i, (t_slug, t_name) in enumerate(
        (
            ("ilk-din-inanc", "İnanç"),
            ("ilk-din-peygamber", "Hz. Muhammed"),
            ("ilk-din-ibadet", "İbadet ve dua"),
            ("ilk-din-ahlak", "Ahlak"),
        )
    ):
        Topic.objects.get_or_create(
            subject=subject,
            slug=t_slug,
            defaults={"name": t_name, "sort_order": t_i, "is_active": True},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0074_subject_content_bank_ilkokul"),
    ]

    operations = [
        migrations.RunPython(seed_din, migrations.RunPython.noop),
    ]
