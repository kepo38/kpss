from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0075_ilkokul_din_kulturu"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexam",
            name="cover",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Ön kapak metinleri. Boş = varsayılan; '-' = satırı gizle.",
                verbose_name="Kapak yazıları",
            ),
        ),
    ]
