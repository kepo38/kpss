from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0086_subject_bank_ilkokul3"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="tag_skill_based",
            field=models.BooleanField(
                db_default=False,
                db_index=True,
                default=False,
                verbose_name="Yeni nesil / beceri temelli",
            ),
        ),
    ]
