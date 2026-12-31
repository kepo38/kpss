from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from content.models import Question, Topic
from content.print_exam.bank import ensure_grade_curriculum


class TelegramCheckedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_grade_curriculum(4)
        cls.user = User.objects.create_user("kontrol", password="x", is_staff=True)
        cls.topic = Topic.objects.get(slug="ilk-tr-paragraf")

    def setUp(self):
        self.client.force_login(self.user)

    def question(self, public_id, source):
        return Question.objects.create(
            public_id=public_id, topic=self.topic, stem="Kontrol sorusu",
            option_a="A", option_b="B", option_c="C", option_d="D",
            correct_option="A", is_published=True, submission_source=source,
        )

    def payload(self, question):
        return {
            "sinif": "4",
            "subject_id": self.topic.subject_id,
            "topic_id": self.topic.pk,
            "stem": question.stem,
            "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D",
            "correct_option": "A",
            "is_published": "1",
        }

    def test_save_marks_telegram_question(self):
        q = self.question("tg1", Question.SUBMISSION_SOURCE_TELEGRAM)
        pool = reverse("panel_print_exam_questions")
        self.assertNotContains(self.client.get(pool), "KONTROL EDİLDİ")
        res = self.client.post(reverse("panel_print_exam_question_edit", args=[q.pk]), self.payload(q))
        self.assertEqual(res.status_code, 302)
        q.refresh_from_db()
        self.assertIsNotNone(q.panel_checked_at)
        self.assertContains(self.client.get(pool), "KONTROL EDİLDİ")

    def test_failed_save_and_panel_question_stay_unmarked(self):
        tg = self.question("tg2", Question.SUBMISSION_SOURCE_TELEGRAM)
        bad = self.payload(tg)
        bad["stem"] = ""
        self.client.post(reverse("panel_print_exam_question_edit", args=[tg.pk]), bad)
        tg.refresh_from_db()
        self.assertIsNone(tg.panel_checked_at)

        panel = self.question("pn1", "")
        self.client.post(reverse("panel_print_exam_question_edit", args=[panel.pk]), self.payload(panel))
        panel.refresh_from_db()
        self.assertIsNone(panel.panel_checked_at)
        self.assertNotContains(self.client.get(reverse("panel_print_exam_questions")), "KONTROL EDİLDİ")

        pdf = self.question("pdf1", Question.SUBMISSION_SOURCE_PDF)
        self.client.post(reverse("panel_print_exam_question_edit", args=[pdf.pk]), self.payload(pdf))
        pdf.refresh_from_db()
        self.assertIsNotNone(pdf.panel_checked_at)
        self.assertContains(self.client.get(reverse("panel_print_exam_questions")), "KONTROL EDİLDİ")

    def test_unchecked_save_warns_and_stays_draft(self):
        q = self.question("tg3", Question.SUBMISSION_SOURCE_TELEGRAM)
        form = self.client.get(reverse("panel_print_exam_question_edit", args=[q.pk]))
        self.assertContains(form, "Bu Soru Kullanılabilir")
        self.assertNotContains(form, "kitapçık havuzunda görünsün")
        data = self.payload(q)
        data.pop("is_published")
        res = self.client.post(
            reverse("panel_print_exam_question_edit", args=[q.pk]), data, follow=True
        )
        q.refresh_from_db()
        self.assertFalse(q.is_published)
        self.assertContains(res, "deneme ve kitapçık havuzunda görünmez")
