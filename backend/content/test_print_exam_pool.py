from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from content.models import PrintExam, Question, Topic
from content.print_exam.assemble import replace_questions_preserving_key, subject_cards
from content.print_exam.bank import ensure_grade_curriculum
from content.print_exam.pdf_ingest import save_extracted_questions

LONG = "Ali sabah erkenden kalktı ve bahçedeki ağaçları suladı. Buna göre Ali ne yapmıştır?"


def row(stem=LONG, opts=("Ağaç suladı", "Kitap okudu", "Top oynadı", "Uyudu"), ders="Türkçe"):
    return {"ders": ders, "konu": "", "stem": stem, "options": dict(zip("ABCD", opts)), "dogru": "A"}


def save(*rows, grade=4, exam=None):
    return save_extracted_questions(list(rows), default_topic=None, grade=grade, exam=exam)


class PoolBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_grade_curriculum(3)
        ensure_grade_curriculum(4)
        cls.user = User.objects.create_user("pooladmin", password="x", is_staff=True)
        cls.topic = Topic.objects.get(slug="ilk-tr-paragraf")

    def setUp(self):
        self.client.force_login(self.user)


class DuplicateTests(PoolBase):
    def test_reupload_is_skipped(self):
        self.assertEqual(len(save(row())), 1)
        again = save(row("  " + LONG.replace(" ", "  ")))
        self.assertEqual(len(again), 0)
        self.assertIn("1 soru havuzda zaten var", again.warnings[0])

    def test_small_ocr_difference_and_reordered_options(self):
        save(row())
        again = save(row(LONG.replace("erkenden", "erkendem"),
                         ("Kitap okudu", "Ağaç suladı", "Top oynadı", "Uyudu")))
        self.assertEqual(len(again), 0)

    def test_repeat_inside_same_file(self):
        made = save(row(), row())
        self.assertEqual(len(made), 1)

    def test_different_questions_are_kept(self):
        nums = ("4", "5", "6", "7")
        made = save(
            row("2 + 3 işleminin sonucu kaçtır?", nums, "Matematik"),
            row("2 - 3 işleminin sonucu kaçtır?", nums, "Matematik"),
            row("2 + 4 işleminin sonucu kaçtır?", nums, "Matematik"),
            row(LONG),
            row(LONG, ("Başka", "Seçenek", "Burada", "Var")),
        )
        self.assertEqual(len(made), 5)
        self.assertEqual(len(save(row(), grade=3)), 1)

    def test_exam_upload_reuses_existing(self):
        first = save(row())[0]
        exam = PrintExam.objects.create(title="T", grade=4, public_token="duptok")
        again = save(row(), exam=exam)
        self.assertEqual(len(again), 0)
        self.assertEqual(list(exam.items.values_list("question_id", flat=True)), [first.pk])

    def test_panel_reports_duplicates(self):
        save(row())
        with patch("content.print_exam.ingest_views.gemini_configured", return_value=True), \
                patch("content.print_exam.pdf_ingest.gemini_split_blob", return_value=[row()]):
            res = self.client.post(
                reverse("panel_print_exam_pdf_ingest"),
                {"booklet": SimpleUploadedFile("a.pdf", b"%PDF-1.4 x")}, follow=True,
            )
        self.assertContains(res, "havuzda zaten var")
        self.assertNotContains(res, "Dosyada soru bulunamadı")


class LimitTests(PoolBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Question.objects.bulk_create([
            Question(public_id=f"p{i:03}", topic=cls.topic, stem=f"Havuz sorusu {i}",
                     option_a="a", correct_option="A", is_published=True)
            for i in range(130)
        ])
        cls.exam = PrintExam.objects.create(title="L", grade=4, public_token="limtok")

    def card(self):
        return next(c for c in subject_cards(self.exam) if c["slug"] == "ilk-turkce")

    def more(self, **params):
        return self.client.get(reverse("panel_print_exam_pick_more"),
                               {"ders": "ilk-turkce", "exam": self.exam.pk, **params}).json()

    def test_pool_pages_keep_filters(self):
        url = f"/panel/fiziki-deneme/soru/?subject={self.topic.subject_id}"
        res = self.client.get(url)
        self.assertEqual(len(res.context["questions"]), 100)
        self.assertContains(res, f"subject={self.topic.subject_id}&amp;sayfa=2")
        res = self.client.get(url + "&sayfa=2")
        self.assertEqual(len(res.context["questions"]), 30)
        self.assertContains(res, "p000")

    def test_selected_beyond_limit_stays_visible(self):
        replace_questions_preserving_key(self.exam, ["p129"])
        card = self.card()
        self.assertIn("p129", [q.public_id for q in card["questions"]])
        self.assertEqual(len(card["questions"]) + card["more_count"], 130)
        self.assertContains(self.client.get(f"/panel/fiziki-deneme/{self.exam.pk}/"), "data-pick-more")

    def test_load_more_and_search(self):
        data = self.more(offset=80)
        self.assertEqual(data["html"].count("data-pid="), 50)
        self.assertIsNone(data["next"])
        data = self.more(q="SORUSU 125")
        self.assertEqual(data["html"].count("data-pid="), 1)
        self.assertIn("p125", data["html"])
        data = self.more(offset=0, exam="")
        self.assertEqual(data["next"], 80)

    def test_topic_filter(self):
        other = Topic.objects.filter(subject=self.topic.subject).exclude(pk=self.topic.pk).first()
        Question.objects.create(
            public_id="tother", topic=other, stem="Başka konunun sorusu",
            option_a="a", correct_option="A", is_published=True,
        )
        data = self.more(konu=other.slug)
        self.assertEqual(data["total"], 1)
        self.assertIn("tother", data["html"])
        self.assertNotIn("p000", data["html"])
        data = self.more(konu=self.topic.slug, q="SORUSU 125")
        self.assertEqual(data["total"], 1)
        self.assertIn("p125", data["html"])
        data = self.more(konu="ilk-mat-yok")
        self.assertEqual(data["total"], 0)
        form = self.client.get(f"/panel/fiziki-deneme/{self.exam.pk}/")
        self.assertContains(form, "data-pick-topic")
        self.assertContains(form, self.topic.name)
        self.assertContains(form, other.name)

    def test_load_more_requires_staff(self):
        self.client.logout()
        res = self.client.get(reverse("panel_print_exam_pick_more"), {"ders": "ilk-turkce"})
        self.assertEqual(res.status_code, 302)
