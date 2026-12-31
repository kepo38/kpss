from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0087_question_tag_skill_based"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="panel_checked_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Panelde kontrol",
                help_text="Telegram veya PDF sorusu düzenleme formunda kaydedilince dolar.",
            ),
        ),
    ]
