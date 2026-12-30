from django.contrib.auth.models import User
from django.test import TestCase

from content.models import Question, Subject, Topic
from content.print_exam.bank import ensure_ilkokul_curriculum
from content.print_exam.skill_tag import skill_based_questions


class SkillTagTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("tagadmin", password="x", is_staff=True)
        cls.topic = Topic.objects.get(slug="ilk-mat-sayilar")
        cls.q = Question.objects.create(
            public_id="tag_1", topic=cls.topic, stem="Etiketli soru",
            option_a="1", option_b="2", option_c="3", option_d="4",
            correct_option="A", is_published=True,
        )
        Question.objects.create(
            public_id="tag_2", topic=cls.topic, stem="Düz soru",
            option_a="1", option_b="2", option_c="3", option_d="4", is_published=True,
        )
        cls.form = f"/panel/fiziki-deneme/soru/{cls.q.pk}/"
        cls.url = cls.form + "beceri-etiketi/"

    def setUp(self):
        self.client.force_login(self.user)

    def _save(self, **extra):
        data = {
            "subject_id": self.topic.subject_id, "topic_id": self.topic.pk,
            "stem": "Etiketli soru", "option_a": "1", "is_published": "1", **extra,
        }
        self.assertEqual(self.client.post(self.form, data).status_code, 302)
        self.q.refresh_from_db()
        return self.q.tag_skill_based

    def test_form_sets_keeps_and_clears(self):
        self.assertFalse(self.q.tag_skill_based)
        self.assertTrue(self._save(skill_tag_present="1", tag_skill_based="1"))
        self.assertContains(self.client.get(self.form), 'name="tag_skill_based" value="1" checked')
        self.assertTrue(self._save())
        self.assertFalse(self._save(skill_tag_present="1"))

    def test_toggle_and_filter(self):
        pool = "/panel/fiziki-deneme/soru/"
        self.assertContains(self.client.get(pool + "?etiket=beceri"), "Etiketli soru yok")
        self.assertTrue(self.client.post(self.url, {"on": "1"}).json()["on"])
        page = self.client.get(pool + "?etiket=beceri")
        self.assertContains(page, "Etiketli soru")
        self.assertNotContains(page, "Düz soru")
        self.assertContains(page, "?gun=bugun&amp;etiket=beceri")
        self.assertEqual(skill_based_questions(Question.objects.all()).count(), 1)
        self.assertFalse(self.client.post(self.url, {"on": "0"}).json()["on"])

    def test_kpss_question_refused(self):
        subject = Subject.objects.create(slug="kpss-tag", name="KPSS", content_bank=Subject.BANK_KPSS)
        topic = Topic.objects.create(subject=subject, slug="kpss-tag-t", name="K")
        other = Question.objects.create(public_id="k1", topic=topic, stem="s")
        res = self.client.post(f"/panel/fiziki-deneme/soru/{other.pk}/beceri-etiketi/", {"on": "1"})
        self.assertEqual(res.status_code, 404)
