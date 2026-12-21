from django.db import migrations, models


def seed_ilkokul(apps, schema_editor):
    Subject = apps.get_model("content", "Subject")
    Topic = apps.get_model("content", "Topic")
    curriculum = (
        (
            "ilk-turkce",
            "Türkçe",
            10,
            (("ilk-tr-okuma", "Okuma"), ("ilk-tr-dil", "Dil bilgisi"), ("ilk-tr-yazim", "Yazım ve noktalama")),
        ),
        (
            "ilk-matematik",
            "Matematik",
            20,
            (
                ("ilk-mat-sayilar", "Doğal sayılar"),
                ("ilk-mat-kesir", "Kesirlerle işlemler"),
                ("ilk-mat-geometri", "Geometri"),
                ("ilk-mat-olcme", "Ölçme"),
            ),
        ),
        (
            "ilk-fen",
            "Fen Bilimleri",
            30,
            (("ilk-fen-madde", "Maddeyi tanıyalım"), ("ilk-fen-canli", "Canlılar"), ("ilk-fen-dunya", "Dünya ve evren")),
        ),
        (
            "ilk-sosyal",
            "Sosyal Bilgiler",
            40,
            (("ilk-sos-milli", "Millî mücadele"), ("ilk-sos-cografya", "Yaşadığımız yer"), ("ilk-sos-vatandas", "Vatandaşlık")),
        ),
        (
            "ilk-ingilizce",
            "İngilizce",
            50,
            (("ilk-ing-kelime", "Kelime"), ("ilk-ing-okuma", "Okuma")),
        ),
    )
    for slug, name, order, topics in curriculum:
        subject, _ = Subject.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "sort_order": order,
                "is_active": True,
                "content_bank": "ilkokul",
            },
        )
        if subject.content_bank != "ilkokul":
            subject.content_bank = "ilkokul"
            subject.save(update_fields=["content_bank"])
        for t_i, (t_slug, t_name) in enumerate(topics):
            Topic.objects.get_or_create(
                subject=subject,
                slug=t_slug,
                defaults={"name": t_name, "sort_order": t_i, "is_active": True},
            )


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0073_print_exam"),
    ]

    operations = [
        migrations.AddField(
            model_name="subject",
            name="content_bank",
            field=models.CharField(
                choices=[("kpss", "KPSS"), ("ilkokul", "İlkokul")],
                db_index=True,
                default="kpss",
                help_text="İlkokul havuzu KPSS mobil kataloğuna girmez.",
                max_length=16,
                verbose_name="Soru havuzu",
            ),
        ),
        migrations.RunPython(seed_ilkokul, migrations.RunPython.noop),
    ]
