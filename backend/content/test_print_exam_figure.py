from django.contrib.auth.models import User
from django.test import TestCase

from content.models import PrintExam, Question, Subject, Topic
from content.print_exam.assemble import replace_questions_preserving_key
from content.print_exam.bank import ensure_ilkokul_curriculum

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect width="80" height="40"/></svg>'


class FigureDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("figadmin", password="x", is_staff=True)
        cls.q = Question.objects.create(
            public_id="fig_1", topic=Topic.objects.get(slug="ilk-mat-sayilar"),
            stem="Tarla sorusu", option_a="1", option_b="2", option_c="3", option_d="4",
            correct_option="A", is_published=True, figure_svg=SVG,
        )
        cls.exam = PrintExam.objects.create(title="Çizim", grade=4, public_token="figtok")
        replace_questions_preserving_key(cls.exam, ["fig_1"])
        cls.form = f"/panel/fiziki-deneme/soru/{cls.q.pk}/"
        cls.url = cls.form + "cizim-sil/"
        cls.book = f"/panel/fiziki-deneme/{cls.exam.pk}/baski/"

    def setUp(self):
        self.client.force_login(self.user)

    def test_delete_removes_only_the_figure(self):
        self.assertContains(self.client.get(self.book), f'data-figure-delete="{self.url}"')
        self.assertContains(self.client.get(self.form), "Çizimi Sil")
        self.assertNotContains(self.client.get(self.book + "?teslim=kitapcik"), "data-figure-delete")
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertTrue(self.client.post(self.url).json()["ok"])
        self.q.refresh_from_db()
        self.assertEqual(self.q.figure_svg, "")
        self.assertEqual((self.q.stem, self.q.option_a), ("Tarla sorusu", "1"))
        self.assertNotContains(self.client.get(self.book), 'class="q-figure"')
        self.assertNotContains(self.client.get(self.form), "Çizimi Sil")

    def test_kpss_question_and_anonymous_are_refused(self):
        subject = Subject.objects.create(slug="kpss-fig", name="KPSS", content_bank=Subject.BANK_KPSS)
        topic = Topic.objects.create(subject=subject, slug="kpss-fig-t", name="K")
        other = Question.objects.create(public_id="k1", topic=topic, stem="s", figure_svg=SVG)
        res = self.client.post(f"/panel/fiziki-deneme/soru/{other.pk}/cizim-sil/")
        self.assertEqual(res.status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.q.refresh_from_db()
        self.assertTrue(self.q.figure_svg)
