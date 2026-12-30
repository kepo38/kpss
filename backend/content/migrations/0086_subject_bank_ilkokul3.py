from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0085_question_image_2_question_image_layout"),
    ]

    operations = [
        migrations.AlterField(
            model_name="subject",
            name="content_bank",
            field=models.CharField(
                choices=[
                    ("kpss", "KPSS"),
                    ("ilkokul", "İlkokul"),
                    ("ilkokul3", "İlkokul 3. sınıf"),
                ],
                db_index=True,
                default="kpss",
                help_text="İlkokul havuzu KPSS mobil kataloğuna girmez.",
                max_length=16,
                verbose_name="Soru havuzu",
            ),
        ),
    ]
