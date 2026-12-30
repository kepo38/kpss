from django.contrib.auth.models import User
from django.test import TestCase

from content.models import PrintExam, Question, Topic
from content.print_exam.answer_key import apply_answer_key
from content.print_exam.assemble import (
    autofill_question_ids,
    booklet_public_ids,
    replace_questions_preserving_key,
    subject_order_for_exam,
)
from content.print_exam.bank import ensure_grade_curriculum
from content.print_exam.scan_ingest import save_scan


def make(topic, pid, level="medium"):
    return Question.objects.create(
        public_id=pid, topic=topic, stem=f"Soru {pid}", option_a="1", option_b="2",
        option_c="3", option_d="4", correct_option="A", is_published=True, difficulty=level,
    )


class BuildFixTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_grade_curriculum(4)
        ensure_grade_curriculum(3)
        cls.user = User.objects.create_user("badmin", password="x", is_staff=True)
        tr = Topic.objects.get(slug="ilk-tr-paragraf")
        mat = Topic.objects.get(slug="ilk-mat-sayilar")
        for pid, level in (("e1", "easy"), ("e2", "easy"), ("m1", "medium"), ("m2", "medium"), ("m3", "medium")):
            make(tr, pid, level)
        make(mat, "x1")
        make(Topic.objects.get(slug="ilk3-mat-sayilar"), "g3")
        cls.exam = PrintExam.objects.create(title="Kurma", grade=4, public_token="buildtok")
        replace_questions_preserving_key(cls.exam, ["e1", "m1", "x1"])
        cls.url = f"/panel/fiziki-deneme/{cls.exam.pk}/"

    def setUp(self):
        self.client.force_login(self.user)
        self.exam.refresh_from_db()

    def post(self, ids, base="e1 m1 x1", **extra):
        data = {"action": "save", "title": "Kurma", "grade": "4", "question_ids": ids,
                "base_ids": base, **extra}
        res = self.client.post(self.url, data, follow=True)
        self.exam.refresh_from_db()
        return res

    def ids(self):
        return booklet_public_ids(self.exam, "A")

    def test_grade_change_drops_old_questions(self):
        res = self.post("e1 m1 x1", grade="3", print_options_present="1",
                        subject_order="ilk-turkce", included_subjects_present="1",
                        include_subject=["ilk-turkce"])
        self.assertEqual(self.exam.grade, 3)
        self.assertEqual(self.ids(), [])
        self.assertEqual(self.exam.answer_key, {})
        self.assertContains(res, "3 soru")

    def test_grade_change_keeps_new_grade_questions(self):
        self.post("e1 m1 x1 g3", grade="3")
        self.assertEqual(self.ids(), ["g3"])

    def test_all_questions_can_be_removed(self):
        self.post("")
        self.assertEqual(self.ids(), [])

    def test_bad_mix_only_warns(self):
        res = self.post("m1 m2 x1", title="Başka")
        self.assertContains(res, "zorluk dağılımı hedefe uymuyor")
        self.assertEqual((self.exam.title, self.ids()), ("Başka", ["m1", "m2", "x1"]))
        res = self.client.post(self.url + "yayinla/", follow=True)
        self.assertContains(res, "zorluk dağılımı hedefe uymuyor")
        self.exam.refresh_from_db()
        self.assertTrue(self.exam.is_published)

    def test_autofill_spreads_and_prefers_unused(self):
        topics = list(Topic.objects.filter(subject__slug="ilk-fen")[:3])
        for t in topics:
            for i in range(4):
                make(t, f"f{t.pk}_{i}")
        exam = PrintExam.objects.create(
            title="Yay", grade=4, public_token="spreadtok",
            print_options={"subject_counts": {"ilk-fen": 3}},
        )
        first = autofill_question_ids(exam, "ilk-fen")
        self.assertEqual(len({Question.objects.get(public_id=p).topic_id for p in first}), 3)
        replace_questions_preserving_key(self.exam, first)
        self.assertFalse(set(first) & set(autofill_question_ids(exam, "ilk-fen")))

    def test_autofill_keeps_unsaved_selection(self):
        self.post("e2 x1", action="autofill", autofill_subject="ilk-turkce",
                  subject_counts_present="1", **{"subject_count_ilk-turkce": "2"})
        ids = self.ids()
        self.assertEqual(ids[0], "e2")
        self.assertNotIn("e1", ids)
        self.assertEqual(len(ids), 3)

    def test_stale_form_keeps_newer_order(self):
        replace_questions_preserving_key(self.exam, ["m1", "e1", "x1"])
        self.post("e1 m1 x1")
        self.assertEqual(self.ids(), ["m1", "e1", "x1"])
        self.post("e1 m1")
        self.assertEqual(self.ids(), ["m1", "e1"])

    def test_manual_reorder_still_applies(self):
        self.post("m1 e1 x1")
        self.assertEqual(self.ids(), ["m1", "e1", "x1"])

    def test_grade3_subject_order_is_stored(self):
        exam = PrintExam.objects.create(title="Üç", grade=3, public_token="buildtok3")
        self.client.post(f"/panel/fiziki-deneme/{exam.pk}/", {
            "action": "save", "title": "Üç", "grade": "3", "print_options_present": "1",
            "subject_order": "ilk3-hayat,ilk3-turkce", "question_ids": "g3"})
        exam.refresh_from_db()
        self.assertEqual(subject_order_for_exam(exam)[0], "ilk3-hayat")

    def test_regrade(self):
        scan = save_scan(self.exam, answers={"1": "B", "2": "A"})
        self.assertEqual(scan.topic_report["correct"], 1)
        apply_answer_key(self.exam, {"1": "B", "2": "A", "3": "A"})
        self.assertContains(self.client.get(self.url), "Yeniden puanla")
        res = self.client.post(self.url + "yeniden-puanla/", follow=True)
        self.assertContains(res, "1 karne yeniden puanlandı")
        scan.refresh_from_db()
        self.assertEqual(scan.topic_report["correct"], 2)
        replace_questions_preserving_key(self.exam, ["m1", "e1", "x1"])
        res = self.client.post(self.url + "yeniden-puanla/", follow=True)
        self.assertContains(res, "atlandı")
        scan.refresh_from_db()
        self.assertEqual(scan.topic_report["correct"], 2)
