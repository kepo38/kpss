from django.test import TestCase

from content.models import Question, Subject, Topic
from content.panel_context import pending_telegram_questions_qs
from content.print_exam.telegram_ingest import (
    classify_ilkokul_topic,
    discard_ilkokul_telegram_question_image,
    handle_ilkokul_image_delete_callback,
    ilkokul_image_delete_keyboard,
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

    def test_classify_keeps_ilkokul_subject_and_topic(self):
        cases = (
            (
                "Komşu ülkelere giden tır, kuzey yönünde ilerleyip sınır kapısından geçti.",
                {"A": "Bulgaristan", "B": "Suriye", "C": "Irak", "D": "İran"},
                "ilk-sosyal",
                "Evimiz Dünya",
            ),
            (
                "Pusulası bozulan izci yönünü bulmak için ağaç gövdesindeki yosuna baktı. Yüzü hangi ana yöne dönüktür?",
                {"A": "Kuzey", "B": "Güney", "C": "Doğu", "D": "Batı"},
                "ilk-sosyal",
                "Evimiz Dünya",
            ),
            (
                "Dört öğrenci birer cümle yazdı. Kişisel görüş içeren cümle hangisidir?",
                {"A": "Mert", "B": "Sude", "C": "Emir", "D": "Nisa"},
                "ilk-turkce",
                "",
            ),
            (
                "Kesirlerle işlemlerde 1/2 + 1/4 kaçtır?",
                {"A": "1/4", "B": "2/4", "C": "3/4", "D": "1"},
                "ilk-matematik",
                "Kesirler",
            ),
            (
                "Aşağıdakilerin hangisinde eş anlamlı sözcükler bir arada kullanılmıştır?",
                {"A": "Vatan yurt", "B": "Sınav imtihan", "C": "Ak kara", "D": "Yaş kuru"},
                "ilk-turkce",
                "Sözcükte ve Söz Öbeklerinde Anlam",
            ),
            (
                "\"Çekmek\" sözcüğü hangisinde bir şeyi kendine doğru yaklaştırmak anlamında kullanılmıştır?",
                {"A": "Kapıyı çekti", "B": "Acı çekti", "C": "Fotoğraf çekti", "D": "Kura çekti"},
                "ilk-turkce",
                "Sözcükte ve Söz Öbeklerinde Anlam",
            ),
            (
                "Şişede 200 ml meyve suyu vardır. 3 litre kaç şişeyi doldurur?",
                {"A": "10", "B": "15", "C": "20", "D": "25"},
                "ilk-matematik",
                "Ölçme",
            ),
            (
                "Okul bahçesinde kütüphane kuzeydedir. Bayrak direğinin gölgesi kütüphaneye düşünce öğrenci sırtını kütüphaneye döner. Sol kolu hangi binayı gösterir?",
                {"A": "Spor Salonu", "B": "Yemekhane", "C": "Kütüphane", "D": "Konferans"},
                "ilk-sosyal",
                "Evimiz Dünya",
            ),
            (
                "Afişin ana düşüncesi hangisidir?",
                {
                    "A": "Geri dönüşüm kutuları pahalıdır.",
                    "B": "Bireysel çabalar birleşince sonuç doğurur.",
                    "C": "Şişeler camdan yapılmalıdır.",
                    "D": "Piknik yasaktır.",
                },
                "ilk-turkce",
                "Görsel Okuma ve Sözel Mantık",
            ),
            (
                "Karttaki sayıyı 7'ye böl. Çıkan bölüm kadar ileri git, kalan kadar geri gel. Alp kaçıncı kareye ulaşır?",
                {"A": "15", "B": "19", "C": "23", "D": "27"},
                "ilk-matematik",
                "Dört İşlem",
            ),
        )
        for stem, options, subject, topic_name in cases:
            topic = classify_ilkokul_topic(stem, options)
            self.assertIsNotNone(topic, stem)
            self.assertEqual(topic.subject.slug, subject, stem)
            if topic_name:
                self.assertEqual(topic.name, topic_name, stem)

    def test_place_reads_text_from_visual_options(self):
        from io import BytesIO
        from unittest.mock import patch

        from django.core.files.base import ContentFile
        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (24, 16), "white").save(buf, format="PNG")
        png = buf.getvalue()
        question = Question.objects.create(
            public_id="q_telegram_visual_opt",
            topic=self.kpss_topic,
            stem="Aşağıdaki şekillerden hangisi doğrudur?",
            option_a="Görsel şık",
            option_b="Görsel şık",
            option_c="Görsel şık",
            option_d="Görsel şık",
            options_are_images=True,
            correct_option="A",
            is_published=False,
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
        )
        for letter in "abcd":
            getattr(question, f"option_{letter}_image").save(
                f"opt_{letter}.png", ContentFile(png), save=False
            )
        question.save()
        reads = {
            "A": "1/2 kesir",
            "B": "2/4 kesir",
            "C": "3/4 kesir",
            "D": "1 tam kesir",
        }

        def fake_extract(data):
            fake_extract.n += 1
            return reads["ABCD"[fake_extract.n - 1]]

        fake_extract.n = 0
        with patch("content.ocr.extract_text", side_effect=fake_extract):
            placed = place_telegram_question_in_ilkokul(question)
        placed.refresh_from_db()
        self.assertEqual(placed.topic.subject.slug, "ilk-matematik")
        self.assertTrue(placed.options_are_images)
        self.assertTrue(placed.option_a_image)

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
        self.assertEqual(placed.stem_image_position, Question.STEM_IMAGE_ABOVE)
        self.assertIn(placed.difficulty, {"easy", "medium", "hard"})
        self.assertEqual(placed.solution, "Paydalar eşitlenir, sonuç 3/4.")
        self.assertFalse(placed.is_published)
        self.assertFalse(
            pending_telegram_questions_qs().filter(pk=placed.pk).exists()
        )
        publish_ilkokul_telegram_question(placed)
        placed.refresh_from_db()
        self.assertTrue(placed.is_published)

    def test_telegram_default_position_can_be_changed_in_form(self):
        from django.contrib.auth import get_user_model

        staff = get_user_model().objects.create_user(
            "tgkonum", "tg@x.y", "tgkonum", is_staff=True, is_active=True
        )
        question = Question.objects.create(
            public_id="q_telegram_pos",
            topic=self.kpss_topic,
            stem="Afişin ana düşüncesi nedir?",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            correct_option="A",
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
        )
        placed = place_telegram_question_in_ilkokul(question)
        self.assertEqual(placed.stem_image_position, Question.STEM_IMAGE_ABOVE)

        self.client.force_login(staff)
        res = self.client.post(
            f"/panel/fiziki-deneme/soru/{placed.pk}/",
            {
                "subject_id": str(placed.topic.subject_id),
                "topic_id": str(placed.topic_id),
                "difficulty": "medium",
                "stem": placed.stem,
                "stem_below": "",
                "stem_image_position": Question.STEM_IMAGE_BELOW,
                "option_a": "A",
                "option_b": "B",
                "option_c": "C",
                "option_d": "D",
                "correct_option": "A",
                "is_published": "1",
            },
        )
        self.assertEqual(res.status_code, 302)
        placed.refresh_from_db()
        self.assertEqual(placed.stem_image_position, Question.STEM_IMAGE_BELOW)

    def test_telegram_table_options_auto_detected_and_preserved_in_ilkokul(self):
        from content.option_table_detect import detect_option_table

        stem = 'Aşağıdakilerin hangisinde "düşmek" kelimesinin cümlede kazandığı anlam yanlış verilmiştir?'
        opts = {
            "A": "Bozulan haberleşme uydusu, Atlas Okyanusu'na düştü. | Devrilmek, yere serilmek",
            "B": "Ona mirastan bir ev, bir de tarla düşmüştü. | Bir bölüşme sonunda payına ayrılmak",
            "C": "Yılın ilk karı hep Aladağ'ın doruklarına düşer. | Yağmak",
            "D": "Siz, bu sıralar çocuğun üzerine çok düştünüz. | Aşırı ilgi ve sevgi göstermek",
            "E": "",
        }
        mode, marked_stem = detect_option_table(stem, opts, ["Cümle", "Anlam"])
        self.assertEqual(mode, Question.OPTION_TABLE_DUAL)
        self.assertIn("<!--optcols:Cümle|Anlam-->", marked_stem)

        # Başlık olmadan yalnızca "|" ayracıyla gelen Telegram şıkları da algılanır.
        q = Question.objects.create(
            public_id="q_tg_table_tmp",
            topic=self.kpss_topic,
            stem=f"{stem}\nCümle | Anlam",
            option_a=opts["A"],
            option_b=opts["B"],
            option_c=opts["C"],
            option_d=opts["D"],
            option_e="",
            correct_option="A",
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
        )
        placed = place_telegram_question_in_ilkokul(q)
        placed.refresh_from_db()
        self.assertEqual(placed.option_table, Question.OPTION_TABLE_DUAL)
        self.assertIn("<!--optcols:Cümle|Anlam-->", placed.stem)
        self.assertNotIn("\nCümle | Anlam", placed.stem)

    def test_caption_sets_difficulty(self):
        from content.print_exam.difficulty import classify_ilkokul_difficulty

        self.assertEqual(
            classify_ilkokul_difficulty("Kısa soru?", {"A": "1"}, "ilkokul zor"),
            "hard",
        )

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

    def _tiny_png(self) -> bytes:
        from io import BytesIO

        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (48, 32), (30, 80, 160)).save(buf, format="PNG")
        return buf.getvalue()

    def test_ilkokul_telegram_question_image_can_be_deleted_keeping_text(self):
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile

        question = Question.objects.create(
            public_id="q_telegram_img",
            topic=self.kpss_topic,
            stem="Grafikteki sayı kaçtır?",
            option_a="1",
            option_b="2",
            option_c="3",
            option_d="4",
            option_e="5",
            correct_option="B",
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
            image=SimpleUploadedFile(
                "soru.png", self._tiny_png(), content_type="image/png"
            ),
        )
        placed = place_telegram_question_in_ilkokul(question)
        placed.refresh_from_db()
        self.assertTrue(bool(placed.image))
        keyboard = ilkokul_image_delete_keyboard(placed)
        self.assertIsNotNone(keyboard)
        self.assertIn(
            "Soru görselini sil",
            keyboard["inline_keyboard"][-1][0]["text"],
        )

        staff = get_user_model().objects.create_user(
            "tggorsel", "tgimg@x.y", "tggorsel", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        form = self.client.get(f"/panel/fiziki-deneme/soru/{placed.pk}/")
        self.assertEqual(form.status_code, 200)
        self.assertContains(form, "Bu soru görseli gerekmiyorsa")
        self.assertContains(form, "Görseli Sil")

        reply = handle_ilkokul_image_delete_callback(
            f"ilk_img_del:{placed.public_id}"
        )
        self.assertEqual(
            reply, "Soru görseli silindi. Metin ilkokul havuzunda duruyor."
        )
        placed.refresh_from_db()
        self.assertFalse(bool(placed.image))
        self.assertIn("Grafikteki", placed.stem)
        self.assertEqual(placed.option_b, "2")
        self.assertIsNone(ilkokul_image_delete_keyboard(placed))

        gone = self.client.get(f"/panel/fiziki-deneme/soru/{placed.pk}/")
        self.assertNotContains(gone, "Bu soru görseli gerekmiyorsa")

    def test_kpss_question_image_is_not_discarded_as_ilkokul(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        question = Question.objects.create(
            public_id="q_kpss_keep_img",
            topic=self.kpss_topic,
            stem="KPSS soru",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            option_e="E",
            image=SimpleUploadedFile(
                "kpss.png", self._tiny_png(), content_type="image/png"
            ),
        )
        self.assertFalse(discard_ilkokul_telegram_question_image(question))
        question.refresh_from_db()
        self.assertTrue(bool(question.image))
        self.assertIsNone(
            handle_ilkokul_image_delete_callback("sol_no:q_kpss_keep_img")
        )
