from django.contrib.auth.models import User
from django.test import TestCase

from content.models import PrintExam, PrintExamItem, Question, Topic
from content.print_exam.assemble import autofill_question_ids, subject_cards
from content.print_exam.bank import ensure_ilkokul_curriculum, subtopics_for_topic_slug
from content.print_exam.booklet import replace_exam_questions
from content.print_exam.curriculum_weeks import calendar_tree, curriculum_for_grade, question_span
from content.print_exam.curriculum_weeks_data import CURRICULUM_WEEKS
from content.print_exam.difficulty import mix_report_for_exam, target_counts
from content.print_exam.package_build import create_package, group_exams, preview_plan
from content.print_exam.package_fill import pick_subject
from content.print_exam.package_types import PRODUCT_TYPES, PackageError, build_plan
from content.print_exam.week_lock import package_of

WIZARD = "/panel/fiziki-deneme/paket/yeni/"
LEVELS = ["easy", "easy", "easy", "medium", "medium", "medium", "medium", "medium", "hard", "hard"]


class PackageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("pkadmin", password="x", is_staff=True)
        cls.n = 0
        cls.make("ilk-mat-sayilar", "4, 5 ve 6 Basamaklı Doğal Sayılar", 40)
        cls.make("ilk-mat-dort-islem", "Çarpma ve Bölmede Verilmeyen Terimi Bulma", 40)
        cls.future = cls.make("ilk-mat-kesir", "Basit, Bileşik ve Tam Sayılı Kesirler", 10)

    @classmethod
    def make(cls, slug, sub, count):
        topic = Topic.objects.get(slug=slug)
        rows = []
        for i in range(count):
            cls.n += 1
            rows.append(Question(
                public_id=f"pk_{cls.n}", topic=topic, subtopic=sub, stem=f"Soru {cls.n}",
                option_a="1", option_b="2", option_c="3", option_d="4", correct_option="A",
                difficulty=LEVELS[i % 10], is_published=True,
            ))
        return Question.objects.bulk_create(rows)

    def setUp(self):
        self.client.force_login(self.user)

    def december(self, **extra):
        return group_exams(create_package(build_plan(4, "MONTHLY_PROCESS", {"month": 4, **extra})))

    def test_every_subtopic_has_weeks(self):
        for grade in (3, 4):
            for _s, _n, _o, topics in curriculum_for_grade(grade):
                for slug, _name in topics:
                    self.assertEqual(set(subtopics_for_topic_slug(slug)), set(CURRICULUM_WEEKS[slug]))
        self.assertEqual(sum(s["total"] for s in calendar_tree(4)), 138)

    def test_monthly_plan(self):
        plan = build_plan(4, "MONTHLY_PROCESS", {"month": 4})
        self.assertEqual(plan["group"], "4S-ARALIK-SUREC")
        self.assertEqual([b["week_limit_end"] for b in plan["booklets"]], [12, 13, 14, 15])
        self.assertEqual([b["new_share"] for b in plan["booklets"]], [50, 60, 70, 40])
        self.assertEqual(plan["booklets"][3]["exam_role"], "GENEL_DENEME")
        self.assertEqual(sum(plan["subject_counts"].values()), 60)
        june = build_plan(4, "MONTHLY_PROCESS", {"month": 10})
        self.assertTrue(all(b["week_limit_end"] == 32 and not b["new_share"] for b in june["booklets"]))
        sept = build_plan(4, "MONTHLY_PROCESS", {"month": 1})
        self.assertEqual(sept["booklets"][0]["new_share"], 100)

    def test_all_types_and_validation(self):
        for key, spec in PRODUCT_TYPES.items():
            for count in spec["counts"]:
                for grade in (3, 4):
                    plan = build_plan(grade, key, {"count": count})
                    self.assertEqual(len(plan["booklets"]), count)
                    self.assertEqual(sum(plan["subject_counts"].values()), 60)
        self.assertEqual(build_plan(4, "SEMESTER_PACK", {})["week_end"], 18)
        self.assertEqual(build_plan(4, "TERM_FINAL_GENERAL", {"scope": 36})["week_end"], 36)
        corp = build_plan(4, "INSTITUTIONAL_SINGLE", {"total": 65, "week_start": 5, "week_end": 9})
        self.assertEqual((corp["report_mode"], corp["make_ab_booklets"]), ("institutional", True))
        self.assertEqual(sum(corp["subject_counts"].values()), 65)
        for grade, key, params in (
            (5, "SEMESTER_PACK", {}),
            (4, "SEMESTER_PACK", {"count": 4}),
            (4, "INSTITUTIONAL_SINGLE", {"total": 100}),
            (4, "INSTITUTIONAL_SINGLE", {"week_start": 10, "week_end": 5}),
            (4, "PROJECT_SCHOOL_PREP", {"week_end": 40}),
        ):
            with self.assertRaises(PackageError):
                build_plan(grade, key, params)

    def test_spiral_split_and_mix(self):
        pool = list(Question.objects.filter(public_id__startswith="pk_").select_related("topic"))
        package = {"week_limit_start": 1, "week_limit_end": 12, "new_week_start": 12, "new_share": 70}
        picked = pick_subject(package, pool, 10)
        self.assertEqual(sum(question_span(q)[0] == 12 for q in picked), 7)
        counts = {lv: sum(q.difficulty == lv for q in picked) for lv in set(LEVELS)}
        self.assertEqual(counts, target_counts(10))

    def test_create_locks_future_and_avoids_repeats(self):
        exams = self.december()
        self.assertEqual(package_of(exams[0])["exam_code"], "4S-ARALIK-SUREC-F1")
        ids = list(PrintExamItem.objects.values_list("question__public_id", flat=True))
        self.assertEqual(len(ids), 56)
        self.assertEqual(len(set(ids)), 56)
        self.assertTrue(mix_report_for_exam(exams[0])["ok"])
        self.assertEqual(package_of(self.december()[0])["package_group"], "4S-ARALIK-SUREC-2")

        exam = exams[0]
        future = self.future[0].public_id
        card = next(c for c in subject_cards(exam) if c["slug"] == "ilk-matematik")
        self.assertNotIn(future, [q.public_id for q in card["questions"]])
        self.assertNotIn(future, autofill_question_ids(exam))
        self.client.post(f"/panel/fiziki-deneme/soru/{self.future[0].pk}/kitapciga-ekle/", {"exam_id": exam.pk})
        self.assertFalse(exam.items.filter(question=self.future[0]).exists())
        self.assertEqual(replace_exam_questions(exam, [future]), 0)

    def test_reuse_option_fills_more(self):
        strict = preview_plan(build_plan(4, "SUMMER_PREP_PACK", {"count": 6}))
        loose = preview_plan(build_plan(4, "SUMMER_PREP_PACK", {"count": 6, "allow_reuse": "1"}))
        self.assertGreaterEqual(strict["missing"], loose["missing"])
        Question.objects.filter(topic__slug="ilk-mat-sayilar").delete()
        strict = preview_plan(build_plan(4, "SUMMER_PREP_PACK", {"count": 6}))
        loose = preview_plan(build_plan(4, "SUMMER_PREP_PACK", {"count": 6, "allow_reuse": "1"}))
        self.assertGreater(strict["missing"], loose["missing"])

    def test_form_save_keeps_package_and_profile(self):
        exam = group_exams(create_package(build_plan(4, "PROJECT_SCHOOL_PREP", {"week_end": 15})))[0]
        self.assertTrue(mix_report_for_exam(exam)["ok"])
        page = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertContains(page, 'data-mix-shares="10,40,50"')
        self.assertContains(page, "4S-PROJE-D1")
        ids = list(exam.items.values_list("question__public_id", flat=True))
        self.client.post(f"/panel/fiziki-deneme/{exam.pk}/", {
            "title": "Yeni ad", "grade": "3", "print_options_present": "1",
            "question_ids": "\n".join(ids + [self.future[0].public_id]),
        })
        exam.refresh_from_db()
        self.assertEqual((exam.title, exam.grade), ("Yeni ad", 4))
        self.assertEqual(package_of(exam)["exam_code"], "4S-PROJE-D1")
        self.assertEqual(exam.items.count(), len(ids))
        self.client.post(f"/panel/fiziki-deneme/{exam.pk}/yayinla/")
        exam.refresh_from_db()
        self.assertTrue(exam.is_published)

    def test_wizard_flow(self):
        self.assertContains(self.client.get(WIZARD), "5. Sınıf")
        self.assertContains(self.client.get(WIZARD + "?sinif=4"), "Sömestr (Yarıyıl) Paketi")
        for key in PRODUCT_TYPES:
            self.assertContains(self.client.get(f"{WIZARD}?sinif=3&tur={key}"), "Oluşturulacak fasiküller")
        bad = self.client.get(f"{WIZARD}?sinif=4&tur=INSTITUTIONAL_SINGLE&week_start=9&week_end=3&onizleme=1")
        self.assertContains(bad, "data-pk-error")
        res = self.client.post(WIZARD, {"sinif": "4", "tur": "SEMESTER_PACK", "count": "3"}, follow=True)
        self.assertContains(res, "4S-SOMESTR-P3")
        self.assertEqual(PrintExam.objects.count(), 3)
        self.assertContains(self.client.get("/panel/fiziki-deneme/"), "4S-SOMESTR-P1")
