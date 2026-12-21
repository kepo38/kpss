from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0078_print_exam_print_options"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexamscan",
            name="booklet_kind",
            field=models.CharField(
                default="A",
                help_text="A veya B. B formundaki numaralar B sırasına göredir.",
                max_length=1,
                verbose_name="Kitapçık türü",
            ),
        ),
    ]
