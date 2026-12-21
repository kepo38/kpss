from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0077_print_exam_answer_key"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexam",
            name="print_options",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Kapak, optik, ayrı cevap anahtarı ve çözüm sayfaları.",
                verbose_name="Çıktı seçenekleri",
            ),
        ),
        migrations.AddField(
            model_name="printexam",
            name="optical_logo",
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to="print_exam_logos/%Y/%m/",
                verbose_name="Optik kurum logosu",
            ),
        ),
    ]
