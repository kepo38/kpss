from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0076_print_exam_cover"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexam",
            name="answer_key",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text='Soru no → şık, örn. {"1": "A"}. Toplu okuma bunu kullanır; soruyu çözmez.',
                verbose_name="Cevap anahtarı",
            ),
        ),
    ]
