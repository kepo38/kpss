import io
import json
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from PIL import Image

from content import telegram_bot
from content.models import Question, Subject, Topic
from content.ocr import OcrQuestionResult
from content.print_exam import telegram_pair
from content.topic_classifier import invalidate_topic_cache


def _png(color):
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color).save(buf, format="PNG")
    return buf.getvalue()


def _photo(mid, caption="", date=None):
    message = {
        "message_id": mid,
        "date": int(date or time.time()),
        "chat": {"id": 1001},
        "from": {"id": 42},
        "photo": [{"file_id": f"f{mid}", "file_unique_id": f"u{mid}"}],
    }
    if caption:
        message["caption"] = caption
    return {"update_id": mid, "message": message}


PAYLOAD = {
    "ilk_gorsel_soru": False,
    "ilgili": True,
    "soru_metni": "Türkiye'nin güney sınır komşusu aşağıdakilerden hangisidir?",
    "siklar": {"A": "Bulgaristan", "B": "Gürcistan", "C": "Suriye", "D": "Yunanistan", "E": "Fazla"},
    "dogru_cevap": "C",
    "detayli_cozum": "Suriye güney komşumuzdur.",
}


@override_settings(
    TELEGRAM_BOT_TOKEN="t",
    TELEGRAM_ALLOWED_USER_IDS=[42],
    TELEGRAM_DEFAULT_TOPIC_SLUG="turkce_anlam",
    TELEGRAM_INLINE_PHOTOS=True,
)
class TelegramPairTests(TestCase):
    def setUp(self):
        invalidate_topic_cache()
        subject = Subject.objects.create(slug="turkce", name="Türkçe")
        Topic.objects.create(subject=subject, slug="turkce_anlam", name="Sözcükte Anlam")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = override_settings(
            MEDIA_ROOT=tmp.name, TELEGRAM_LOCK_FILE=str(Path(tmp.name) / "bot.lock")
        )
        ctx.enable()
        self.addCleanup(ctx.disable)
        self.payload = dict(PAYLOAD)
        self.n = 0

        def single(image, *, mime="image/jpeg"):
            self.n += 1
            ocr = OcrQuestionResult(
                stem=f"Tekil soru numarası {self.n * 7919} hangisidir?",
                options={"A": "elma", "B": "armut", "C": "kiraz", "D": "erik", "E": ""},
                raw_text="", ok=True, engine="gemini:t", correct_option="A",
                solution="Tahmin.",
            )
            return ocr, f"h{self.n}", "", True, False, ""

        def start(target, **kw):
            p = patch(target, **kw)
            self.addCleanup(p.stop)
            return p.start()

        self.send = start("content.telegram_bot.send_message", return_value=500)
        start("content.telegram_bot.delete_message")
        start("content.telegram_bot.edit_message_reply_markup")
        start("content.telegram_bot.answer_callback_query")
        start("content.telegram_bot._download_file",
              side_effect=lambda fid: (_png((int(fid[1:]) % 255, 10, 10)), "image/png"))
        start("content.ocr_ingest._run_ocr", side_effect=single)
        start("content.ocr_gemini.gemini_configured", return_value=True)
        self.ask = start("content.ocr_gemini._post_gemini_model_with_retries",
                         side_effect=lambda *a, **k: json.dumps(self.payload))
        telegram_pair.enable()
        self.addCleanup(telegram_pair.disable)

    def _handle(self, *updates):
        for u in updates:
            telegram_bot.handle_update(u)

    def _kpss(self):
        return Question.objects.filter(topic__subject__content_bank=Subject.BANK_KPSS)

    def test_kpss_flow_untouched_without_ilkokul_context(self):
        self._handle(_photo(1))
        self.assertEqual(self._kpss().count(), 1)
        self.ask.assert_not_called()

    def test_figure_then_question_becomes_one_question(self):
        self._handle(_photo(1, "ilkokul"), _photo(2))
        self.assertEqual(Question.objects.count(), 1)
        self._handle(_photo(3, "ilkokul 4"))
        self.assertEqual(self._kpss().count(), 0)
        q = Question.objects.get(telegram_message_id=3)
        self.assertTrue(q.public_id.startswith("ilk_"))
        self.assertTrue(q.image)
        self.assertEqual(q.correct_option, "C")
        self.assertEqual(q.option_e, "")
        self.assertEqual(q.stem_image_position, Question.STEM_IMAGE_ABOVE)
        self.assertEqual(self.ask.call_args.args[0], _png((2, 10, 10)))
        self.assertEqual(self.ask.call_args.kwargs["extra_images"][0][0], _png((3, 10, 10)))

    def test_queued_pair_detected_without_context(self):
        old = time.time() - 7200
        batch = [_photo(1, date=old), _photo(2, "ilkokul", date=old + 15)]
        telegram_pair.note_batch(batch)
        self._handle(*batch)
        self.assertEqual(Question.objects.count(), 1)
        self.assertTrue(Question.objects.get().image)

    def test_timeout_and_button_release_to_kpss(self):
        self._handle(_photo(1, "ilkokul"), _photo(2))
        self.assertEqual(telegram_pair.release_expired(), [])
        self.assertEqual(telegram_pair.release_expired(force=True), ["ingested"])
        self.assertEqual(self._kpss().count(), 1)
        self._handle(_photo(3, "ilkokul"), _photo(4))
        self._handle({"callback_query": {
            "id": "c", "from": {"id": 42}, "data": "ilk_fig_kpss:4",
            "message": {"message_id": 500, "chat": {"id": 1001}},
        }})
        self.assertEqual(self._kpss().count(), 2)

    def test_standalone_question_is_not_swallowed(self):
        self.payload["ilk_gorsel_soru"] = True
        self._handle(_photo(1, "ilkokul"), _photo(2), _photo(3, "ilkokul"))
        self.assertTrue(self._kpss().filter(telegram_message_id=2).exists())
        self.assertFalse(Question.objects.get(telegram_message_id=3).image)

    def test_failed_joint_read_keeps_figure_and_clears_answer(self):
        self.ask.side_effect = RuntimeError("HTTP 503")
        self._handle(_photo(1, "görsel"), _photo(2, "ilkokul"))
        q = Question.objects.get(telegram_message_id=2)
        self.assertTrue(q.image)
        self.assertEqual(q.correct_option, "")
        self.assertEqual(q.solution, "")

    def test_explicit_figure_never_goes_to_kpss(self):
        self._handle(_photo(1, "görsel"))
        telegram_pair.release_expired(force=True)
        self._handle(_photo(2, "görsel"))
        self._handle({"message": {"message_id": 3, "chat": {"id": 1001},
                                  "from": {"id": 42}, "text": "/iptal"}})
        self.assertEqual(telegram_pair.release_expired(force=True), [])
        self.assertEqual(Question.objects.count(), 0)

    def test_background_failure_keeps_figure(self):
        old = time.time() - 600
        self._handle(_photo(1, "görsel", date=old))
        queue = []
        with patch("content.telegram_bot._submit_photo_work", side_effect=queue.append):
            self._handle(_photo(2, "ilkokul", date=old + 10))
        with patch("content.telegram_bot._download_file", side_effect=RuntimeError("ağ")):
            self.assertEqual(queue.pop()(), "error")
        self.assertIn(1001, telegram_pair._held)
        self.assertEqual(telegram_pair.release_expired(), [])
        with patch("content.telegram_bot._submit_photo_work", side_effect=queue.append):
            self._handle(_photo(3, "ilkokul"))
        with patch("content.telegram_bot.ingest_question_from_image", side_effect=ValueError("x")):
            with self.assertRaises(ValueError):
                queue.pop()()
        self.assertIn(1001, telegram_pair._held)
        self._handle(_photo(4, "ilkokul"))
        self.assertTrue(Question.objects.get(telegram_message_id=4).image)

    def test_hold_survives_restart(self):
        self._handle(_photo(1, "görsel"))
        telegram_pair.disable()
        telegram_pair.enable()
        self._handle(_photo(2, "ilkokul"))
        self.assertTrue(Question.objects.get(telegram_message_id=2).image)
