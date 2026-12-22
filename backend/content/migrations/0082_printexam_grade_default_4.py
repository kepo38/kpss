from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0081_printexamitem_added_at"),
    ]

    operations = [
        migrations.AlterField(
            model_name="printexam",
            name="grade",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (1, "1. sınıf"),
                    (2, "2. sınıf"),
                    (3, "3. sınıf"),
                    (4, "4. sınıf"),
                ],
                default=4,
                verbose_name="Sınıf",
            ),
        ),
    ]

