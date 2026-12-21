"""İlkokul fiziki deneme — her dersten 5 demo soru + kitapçık."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from content.print_exam.demo import DEMO_EXAM_TITLE, seed_ilkokul_print_demo


class Command(BaseCommand):
    help = "İlkokul demo deneme: 15/15/15/10/5/5 soru ve baskı kitapçığı."

    def handle(self, *args, **options):
        exam = seed_ilkokul_print_demo()
        self.stdout.write(
            self.style.SUCCESS(
                f"{DEMO_EXAM_TITLE}: {exam.question_count} soru · "
                f"/panel/fiziki-deneme/{exam.pk}/baski/"
            )
        )
