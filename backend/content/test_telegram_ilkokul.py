from django.test import TestCase

from content.models import Question, Subject, Topic
from content.panel_context import pending_telegram_questions_qs
from content.print_exam.telegram_ingest import (
    classify_ilkokul_topic,
    place_telegram_question_in_ilkokul,
    publish_ilkokul_telegram_question,
    split_ilkokul_caption,
)
from content.topic_classifier import classify_topic_from_ocr, invalidate_topic_cache


class TelegramIlkokulCaptionTests(TestCase):
    def test_only_ilkokul_is_bank_tag_not_solution(self):
        tagged, rest = split_ilkokul_caption("ilkokul")
        self.assertTrue(tagged)
        self.assertEqual(rest, "")

    def test_hash_and_turkish_capital(self):
        tagged, rest = split_ilkokul_caption("#İlkokul")
        self.assertTrue(tagged)
        self.assertEqual(rest, "")

    def test_ilkokul_then_solution_keeps_solution(self):
        tagged, rest = split_ilkokul_caption(
            "ilkokul\nDoğru cevap C çünkü paydalar eşitlenir."
        )
        self.assertTrue(tagged)
        self.assertIn("Doğru cevap C", rest)

    def test_plain_caption_stays_kpss(self):
        tagged, rest = split_ilkokul_caption("Doğru cevap A çünkü oran orantı.")
        self.assertFalse(tagged)
        self.assertTrue(rest.startswith("Doğru cevap A"))


class TelegramIlkokulPlaceTests(TestCase):
    def setUp(self):
        invalidate_topic_cache()
        self.kpss = Subject.objects.create(slug="matematik", name="Matematik")
        self.kpss_topic = Topic.objects.create(
            subject=self.kpss, slug="mat_problem", name="Problemler"
        )

    def test_classify_picks_ilkokul_math_topic(self):
        topic = classify_ilkokul_topic(
            "Kesirlerle işlemlerde 1/2 + 1/4 kaçtır?",
            {"A": "1/4", "B": "2/4", "C": "3/4", "D": "1"},
        )
        self.assertIsNotNone(topic)
        self.assertEqual(topic.subject.content_bank, Subject.BANK_ILKOKUL)
        self.assertEqual(topic.subject.slug, "ilk-matematik")

    def test_place_moves_question_out_of_kpss_queue(self):
        question = Question.objects.create(
            public_id="q_telegram_tmp",
            topic=self.kpss_topic,
            stem="Aşağıdaki kesirlerden hangisi 1/2 + 1/4 işlemine eşittir?",
            option_a="1/4",
            option_b="2/4",
            option_c="3/4",
            option_d="1",
            option_e="5/4",
            correct_option="C",
            solution="Paydalar eşitlenir, sonuç 3/4.",
            is_published=False,
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
        )
        placed = place_telegram_question_in_ilkokul(question)
        placed.refresh_from_db()
        self.assertTrue(placed.public_id.startswith("ilk_"))
        self.assertEqual(placed.topic.subject.content_bank, Subject.BANK_ILKOKUL)
        self.assertEqual(placed.option_e, "")
        self.assertEqual(placed.solution, "Paydalar eşitlenir, sonuç 3/4.")
        self.assertFalse(placed.is_published)
        self.assertFalse(
            pending_telegram_questions_qs().filter(pk=placed.pk).exists()
        )
        publish_ilkokul_telegram_question(placed)
        placed.refresh_from_db()
        self.assertTrue(placed.is_published)

    def test_kpss_classifier_ignores_ilkokul_subjects(self):
        classify_ilkokul_topic("Kesirlerle işlemler", {"A": "1"})
        invalidate_topic_cache()
        result = classify_topic_from_ocr(
            "Bir problemde kesirlerle işlem yapılmaktadır. Hangisi doğrudur?",
            {"A": "1", "B": "2", "C": "3", "D": "4", "E": "5"},
            fallback=self.kpss_topic,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.topic.subject.content_bank, Subject.BANK_KPSS)
