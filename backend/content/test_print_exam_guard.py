import json

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from content.models import PrintExam, Question, Subject, Topic
from content.print_exam.answer_key import letter_for
from content.print_exam.assemble import (
    autofill_question_ids,
    booklet_public_ids,
    replace_questions_preserving_key,
    subject_cards,
)
from content.print_exam.bank import ensure_ilkokul_curriculum
from content.print_exam.booklet import replace_exam_questions
from content.print_exam.delivery import build_key_txt, delivery_rows
from content.print_exam.karne_access import karne_key
from content.print_exam.key_parser import AnswerKeyError, read_answer_key
from content.print_exam.key_upload import key_from_bytes, key_from_text, printed_key_text
from content.print_exam.pdf_ingest import save_extracted_questions
from content.print_exam.scan_ingest import save_scan, scan_from_upload


def make(topic, pid, answer="A"):
    return Question.objects.create(
        public_id=pid, topic=topic, stem=f"Soru {pid}", option_a="1", option_b="2",
        option_c="3", option_d="4", correct_option=answer, is_published=True,
        difficulty="medium",
    )


class GuardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("gadmin", password="x", is_staff=True)
        cls.tr = Topic.objects.get(slug="ilk-tr-paragraf")
        cls.mat = Topic.objects.get(slug="ilk-mat-sayilar")
        cls.qs = [make(cls.tr, "t1", "A"), make(cls.tr, "t2", "B"),
                  make(cls.mat, "m1", "C"), make(cls.mat, "m2", "D")]
        cls.exam = PrintExam.objects.create(
            title="Koruma", grade=4, public_token="guardtok",
            print_options={"make_ab_booklets": True},
        )
        replace_questions_preserving_key(cls.exam, ["t1", "t2", "m1", "m2"])
        cls.base = f"/panel/fiziki-deneme/{cls.exam.pk}/"

    def setUp(self):
        self.client.force_login(self.user)
        self.exam.refresh_from_db()

    def key(self):
        self.exam.refresh_from_db()
        return {
            i.question.public_id: letter_for(self.exam, i.number, i.question.correct_option)
            for i in self.exam.items.select_related("question")
        }

    def publish(self):
        PrintExam.objects.filter(pk=self.exam.pk).update(is_published=True)
        self.exam.refresh_from_db()

    def test_inserted_question_keeps_answers(self):
        before = self.key()
        res = self.client.post("/panel/fiziki-deneme/soru/yeni/", {
            "exam_id": self.exam.pk, "subject_id": self.tr.subject_id, "topic_id": self.tr.pk,
            "stem": "Araya giren", "option_a": "1", "correct_option": "B", "is_published": "1",
        })
        self.assertEqual(res.status_code, 302)
        after = self.key()
        self.assertEqual(len(after), 5)
        self.assertEqual({k: after[k] for k in before}, before)

    def test_pdf_insert_with_unpublished_item(self):
        before = self.key()
        Question.objects.filter(public_id="t1").update(is_published=False)
        made = save_extracted_questions(
            [{"ders": "Matematik", "konu": "", "stem": "2 + 2 kaçtır?",
              "options": {"A": "4", "B": "5"}, "dogru": "B"}],
            default_topic=self.mat, exam=self.exam,
        )
        after = self.key()
        self.assertEqual(after[made[0].public_id], "B")
        self.assertEqual({k: after[k] for k in before}, before)

    def test_corrected_answer_reaches_exam(self):
        q = Question.objects.get(public_id="t1")
        q.correct_option = "D"
        q.save()
        replace_questions_preserving_key(PrintExam.objects.get(pk=self.exam.pk), ["m1", "t1"])
        self.assertEqual(self.key(), {"m1": "C", "t1": "D"})

    def test_unpublished_item_stays(self):
        Question.objects.filter(public_id="t1").update(is_published=False)
        self.assertEqual(replace_exam_questions(self.exam, ["t2", "t1", "m1", "m2"]), 4)
        card = next(c for c in subject_cards(self.exam) if c["slug"] == "ilk-turkce")
        self.assertIn("t1", [q.public_id for q in card["questions"]])

    def test_used_question_cannot_be_deleted(self):
        q = self.qs[0]
        self.client.post(f"/panel/fiziki-deneme/soru/{q.pk}/sil/")
        self.client.post(f"/panel/fiziki-deneme/konu/{self.tr.pk}/sil/")
        self.assertEqual(self.exam.items.count(), 4)
        free = make(self.tr, "free")
        self.client.post(f"/panel/fiziki-deneme/soru/{free.pk}/sil/")
        self.assertFalse(Question.objects.filter(pk=free.pk).exists())

    def test_published_order_is_locked(self):
        self.publish()
        order = booklet_public_ids(self.exam, "A")
        for body in ({"action": "auto_pack"}, {"action": "swap", "public_id": "t1", "target_id": "t2"}):
            res = self.client.post(self.base + "soru-yerlesim/", json.dumps(body),
                                   content_type="application/json")
            self.assertEqual(res.status_code, 400)
        self.assertContains(self.client.get(self.base + "baski/"), '"autoPack": false')
        self.client.post(self.base, {"action": "autofill_all", "title": "Yeni ad", "grade": "4"})
        self.client.post(self.base, {
            "action": "save", "title": "Yeni ad", "grade": "4", "print_options_present": "1",
            "subject_order": "ilk-matematik,ilk-turkce", "question_ids": "t2 t1",
        })
        extra = make(self.tr, "extra")
        self.client.post(f"/panel/fiziki-deneme/soru/{extra.pk}/kitapciga-ekle/", {"exam_id": self.exam.pk})
        self.client.post(f"/panel/fiziki-deneme/soru/{self.qs[0].pk}/", {
            "subject_id": self.mat.subject_id, "topic_id": self.mat.pk,
            "stem": "Taşı", "option_a": "1", "is_published": "1",
        })
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.title, "Yeni ad")
        self.assertEqual(booklet_public_ids(self.exam, "A"), order)

    def test_missing_answer_blocks(self):
        make(self.tr, "bos", "")
        self.assertNotIn("bos", autofill_question_ids(self.exam))
        replace_questions_preserving_key(self.exam, ["t1", "bos"])
        res = self.client.post(self.base + "yayinla/", follow=True)
        self.assertContains(res, "doğru cevabı eksik")
        self.exam.refresh_from_db()
        self.assertFalse(self.exam.is_published)
        with self.assertRaisesMessage(ValueError, "tamamlanmadı"):
            scan_from_upload(self.exam, SimpleUploadedFile("a.png", b"x"))

    def test_key_parser(self):
        self.assertEqual(read_answer_key("Matematik: ABCD", 4)[0],
                         {"1": "A", "2": "B", "3": "C", "4": "D"})
        self.assertEqual(read_answer_key("Cevap Anahtarı\nA B C D", 4)[0]["1"], "A")
        self.assertEqual(read_answer_key("soru,cevap\n1,A\n2,C", 4)[0], {"1": "A", "2": "C"})
        for bad in ("CABCDA", "ABCE", "1-A 1-B", "9-A"):
            with self.assertRaises(AnswerKeyError):
                read_answer_key(bad, 4)
        self.assertEqual(key_from_text("Türkçe\n1-D 2-C\nMatematik\n1-B 2-A", self.exam),
                         {"1": "D", "2": "C", "3": "B", "4": "A"})

    def test_exported_key_round_trip(self):
        # Kayıt sırası basılı sıradan farklı olsa da eşleşir.
        replace_questions_preserving_key(self.exam, ["m1", "m2", "t1", "t2"])
        want = dict(self.exam.answer_key)
        rows = delivery_rows(self.exam)
        for prefix in ("001", ""):
            txt = build_key_txt(rows, prefix)
            self.assertEqual(key_from_bytes(txt, "k.txt", self.exam), want)
            self.assertEqual(key_from_bytes(txt.splitlines()[1], "k.txt", self.exam), want)
        self.assertEqual(key_from_text(printed_key_text(self.exam), self.exam), want)

    def test_uploaded_key_spares_bank(self):
        Question.objects.filter(public_id="m2").update(correct_option="")
        self.client.post(self.base + "anahtar/", {"answer_key_text": "DDDD"})
        self.assertEqual(set(self.key().values()), {"D"})
        self.assertEqual(Question.objects.get(public_id="t1").correct_option, "A")
        self.assertEqual(Question.objects.get(public_id="m2").correct_option, "D")
        self.client.post(self.base + "anahtar/", {
            "answer_key_text": "AAAA", "key_file": SimpleUploadedFile("k.txt", b"   "),
        })
        self.assertEqual(set(self.key().values()), {"D"})

    def test_api_hides_primary_questions(self):
        topic = Topic.objects.create(subject=Subject.objects.create(slug="k", name="K"), slug="k1", name="K1")
        make(topic, "kpss1")
        anon = Client()
        body = anon.get("/api/v1/questions/").content.decode()
        self.assertIn("kpss1", body)
        self.assertNotIn("Soru t1", body)
        self.assertNotIn("Soru t1", anon.get("/api/v1/questions/?ids=t1").content.decode())

    def test_karne_needs_signed_key(self):
        self.publish()
        one = save_scan(self.exam, answers={"1": "A"}, student_name="Bir")
        two = save_scan(self.exam, answers={"1": "B"}, student_name="İki")
        anon = Client()
        root = "/optik/guardtok/karne/"
        self.assertEqual(anon.get(f"{root}{karne_key(one)}/").status_code, 200)
        self.assertEqual(anon.get(f"{root}{karne_key(one)}/cozum/1/").status_code, 200)
        forged = f"{two.pk}-{karne_key(one).split('-')[1]}"
        for bad in (str(two.pk), forged):
            self.assertEqual(anon.get(f"{root}{bad}/").status_code, 404)
            self.assertEqual(anon.get(f"{root}{bad}/cozum/1/").status_code, 404)
