from django.db import migrations, models
from django.utils import timezone


def fill_added_at(apps, schema_editor):
    PrintExamItem = apps.get_model("content", "PrintExamItem")
    for item in PrintExamItem.objects.select_related("exam"):
        item.added_at = item.exam.created_at or timezone.now()
        item.save(update_fields=["added_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0080_print_exam_float_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="printexamitem",
            name="added_at",
            field=models.DateTimeField(
                null=True,
                verbose_name="Kitapçığa eklenme",
            ),
        ),
        migrations.RunPython(fill_added_at, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="printexamitem",
            name="added_at",
            field=models.DateTimeField(
                auto_now_add=True,
                verbose_name="Kitapçığa eklenme",
            ),
        ),
    ]
