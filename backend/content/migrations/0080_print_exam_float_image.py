from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0079_print_exam_scan_booklet_kind"),
    ]

    operations = [
        migrations.CreateModel(
            name="PrintExamFloatImage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "booklet_kind",
                    models.CharField(
                        default="A",
                        max_length=1,
                        verbose_name="Kitapçık türü",
                    ),
                ),
                ("page_key", models.CharField(max_length=24, verbose_name="Sayfa")),
                (
                    "image",
                    models.FileField(
                        upload_to="print_exam_floats/%Y/%m/",
                        verbose_name="Görsel",
                    ),
                ),
                ("x_mm", models.FloatField(default=40, verbose_name="X (mm)")),
                ("y_mm", models.FloatField(default=40, verbose_name="Y (mm)")),
                (
                    "w_mm",
                    models.FloatField(default=50, verbose_name="Genişlik (mm)"),
                ),
                (
                    "h_mm",
                    models.FloatField(default=40, verbose_name="Yükseklik (mm)"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "exam",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="float_images",
                        to="content.printexam",
                        verbose_name="Deneme",
                    ),
                ),
            ],
            options={
                "verbose_name": "Kitapçık serbest görsel",
                "verbose_name_plural": "Kitapçık serbest görseller",
                "ordering": ["id"],
            },
        ),
    ]
