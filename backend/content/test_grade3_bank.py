from django.contrib.auth.models import User
from django.test import Client, TestCase

from content.models import PrintExam, Question, Subject, Topic
from content.print_exam.assemble import subject_counts_for_exam, subject_order_for_exam
from content.print_exam.bank import ensure_ilkokul_curriculum, ilkokul_questions, ilkokul_subjects
from content.print_exam.booklet import replace_exam_questions
from content.print_exam.grade3_bank import ensure_ilkokul3_curriculum
from content.print_exam.telegram_ingest import (
    place_telegram_question_in_ilkokul,
    split_ilkokul_grade,
)


class Grade3BankTests(TestCase):
    def setUp(self):
        ensure_ilkokul_curriculum()
        ensure_ilkokul3_curriculum()

    def test_grade3_subjects_stay_out_of_grade4_pool(self):
        names3 = list(ilkokul_subjects(3).values_list("name", flat=True))
        names4 = list(ilkokul_subjects(4).values_list("name", flat=True))
        self.assertEqual(
            names3,
            ["Türkçe", "Matematik", "Fen Bilimleri", "Hayat Bilgisi", "İngilizce"],
        )
        self.assertIn("Sosyal Bilgiler", names4)
        self.assertNotIn("Hayat Bilgisi", names4)
        self.assertFalse(
            Subject.objects.filter(content_bank=Subject.BANK_ILKOKUL, slug__startswith="ilk3-").exists()
        )

    def test_caption_ilkokul_3_is_grade3(self):
        grade, rest = split_ilkokul_grade("ilkokul 3\nDoğru cevap B.")
        self.assertEqual(grade, 3)
        self.assertIn("Doğru cevap B", rest)
        grade4, rest4 = split_ilkokul_grade("ilkokul")
        self.assertEqual(grade4, 9)
        self.assertEqual(rest4, "")

    def test_telegram_grade3_lands_in_grade3_bank(self):
        topic = Topic.objects.filter(subject__content_bank=Subject.BANK_KPSS).first()
        if topic is None:
            kpss = Subject.objects.create(slug="matematik", name="Matematik")
            topic = Topic.objects.create(subject=kpss, slug="problem", name="Problem")
        question = Question.objects.create(
            public_id="q_tmp_g3",
            topic=topic,
            stem="48 sayısının en yakın onluğa yuvarlanmış hâli kaçtır?",
            option_a="120",
            option_b="130",
            option_c="140",
            option_d="150",
            correct_option="B",
        )
        placed = place_telegram_question_in_ilkokul(question, caption="ilkokul")
        self.assertEqual(placed.topic.subject.content_bank, Subject.BANK_ILKOKUL3)
        self.assertEqual(placed.topic.subject.slug, "ilk3-matematik")
        self.assertFalse(ilkokul_questions(4).filter(pk=placed.pk).exists())
        self.assertTrue(ilkokul_questions(3).filter(pk=placed.pk).exists())

    def test_grade3_exam_does_not_take_grade4_question(self):
        g4_topic = Topic.objects.filter(
            slug="ilk-mat-sayilar", subject__content_bank=Subject.BANK_ILKOKUL
        ).first()
        g3_topic = Topic.objects.filter(
            slug="ilk3-mat-sayilar", subject__content_bank=Subject.BANK_ILKOKUL3
        ).first()
        q4 = Question.objects.create(
            public_id="ilk_g4demo",
            topic=g4_topic,
            stem="4. sınıf soru",
            option_a="1",
            option_b="2",
            option_c="3",
            option_d="4",
            correct_option="A",
            is_published=True,
        )
        q3 = Question.objects.create(
            public_id="ilk_g3demo",
            topic=g3_topic,
            stem="3. sınıf soru",
            option_a="1",
            option_b="2",
            option_c="3",
            option_d="4",
            correct_option="A",
            is_published=True,
        )
        exam = PrintExam.objects.create(title="3. sınıf deneme", grade=3, public_token="g3tok")
        kept = replace_exam_questions(exam, [q4.public_id, q3.public_id])
        self.assertEqual(kept, 1)
        self.assertEqual(
            list(exam.items.values_list("question__public_id", flat=True)),
            [q3.public_id],
        )
        self.assertIn("ilk3-hayat", subject_order_for_exam(exam))
        self.assertEqual(subject_counts_for_exam(exam)["ilk3-hayat"], 15)

    def test_panel_grade3_pool_hides_grade4_subjects(self):
        user = User.objects.create_user("g3admin", password="x", is_staff=True)
        client = Client()
        client.force_login(user)
        page4 = client.get("/panel/fiziki-deneme/soru/")
        page3 = client.get("/panel/fiziki-deneme/soru/?sinif=3")
        self.assertContains(page4, "Sosyal Bilgiler")
        self.assertNotContains(page4, "Hayat Bilgisi")
        self.assertContains(page3, "Hayat Bilgisi")
        self.assertNotContains(page3, "Sosyal Bilgiler")
        self.assertContains(page3, "3. sınıf soru havuzu")
        new4 = client.get("/panel/fiziki-deneme/yeni/")
        self.assertContains(new4, "3. sınıf")
        self.assertContains(new4, "Sosyal Bilgiler")
        self.assertNotContains(new4, "Hayat Bilgisi")
        new3 = client.get("/panel/fiziki-deneme/yeni/?sinif=3")
        self.assertContains(new3, "Hayat Bilgisi")
        self.assertNotContains(new3, "Sosyal Bilgiler")
        form = client.get("/panel/fiziki-deneme/soru/yeni/")
        self.assertContains(form, 'name="sinif"')
        self.assertContains(form, "3. sınıf")
        self.assertContains(form, "4. sınıf")

    def test_sidebar_grade_switch_keeps_section(self):
        user = User.objects.create_user("g3nav", password="x", is_staff=True)
        client = Client()
        client.force_login(user)
        pool3 = client.get("/panel/fiziki-deneme/soru/?sinif=3")
        self.assertContains(pool3, 'href="/panel/fiziki-deneme/soru/?sinif=3" class="is-current"')
        self.assertContains(pool3, '<a class="nav-link" href="/panel/fiziki-deneme/?sinif=3">')
        exams4 = client.get("/panel/fiziki-deneme/")
        self.assertContains(exams4, '<a href="/panel/fiziki-deneme/?sinif=3">')
        self.assertContains(exams4, '<a class="nav-link is-active" href="/panel/fiziki-deneme/"')
        home = client.get("/panel/")
        self.assertNotContains(home, 'class="is-current"')
        self.assertContains(home, '<a href="/panel/fiziki-deneme/soru/?sinif=3">')

    def test_plain_ilkokul_caption_routes_hayat_to_grade3(self):
        topic = Topic.objects.filter(subject__content_bank=Subject.BANK_KPSS).first()
        if topic is None:
            kpss = Subject.objects.create(slug="hayat-kpss", name="Hayat")
            topic = Topic.objects.create(subject=kpss, slug="hayat-tmp", name="Hayat")
        question = Question.objects.create(
            public_id="q_tmp_hayat",
            topic=topic,
            stem="Muhtar ve kaymakam hangi yönetim biriminde görev yapar?",
            option_a="Okul",
            option_b="Mahalle",
            option_c="Sınıf",
            option_d="Kulüp",
            correct_option="B",
        )
        placed = place_telegram_question_in_ilkokul(question, caption="ilkokul")
        self.assertEqual(placed.topic.subject.content_bank, Subject.BANK_ILKOKUL3)
        self.assertEqual(placed.topic.subject.slug, "ilk3-hayat")
