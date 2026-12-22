from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0082_printexam_grade_default_4"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexam",
            name="front_cover_image",
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to="print_exam_covers/%Y/%m/",
                verbose_name="Kurs ön kapağı",
            ),
        ),
        migrations.AddField(
            model_name="printexam",
            name="back_cover_image",
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to="print_exam_covers/%Y/%m/",
                verbose_name="Kurs arka kapağı",
            ),
        ),
    ]
