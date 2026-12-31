import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from content.models import Question, Topic
from content.print_exam.bank import ensure_grade_curriculum
from content.print_exam.constants import MAX_POOL_QUESTIONS
from content.print_exam.ilkokul3_classify import classify_ilkokul3_question
from content.print_exam.pdf_math_marks import normalize_math_marks
from content.print_exam.pdf_ingest import (
    _curriculum_prompt,
    ingest_upload,
    match_ilkokul_topic,
    parse_extracted_questions,
    resolve_scan_fields,
    save_extracted_questions,
)
from content.print_exam.pdf_pages import gemini_blobs

OPTS = {"A": "bir", "B": "iki", "C": "üç", "D": "dört"}
NUMS = {"A": "12", "B": "14", "C": "16", "D": "18"}


def row(ders="Türkçe", konu="", stem="Bu cümlede hangi sözcük eksik?"):
    return {"ders": ders, "konu": konu, "stem": stem, "options": dict(OPTS), "dogru": ""}


def raw_row(i=0):
    return {"ders": "Türkçe", "soru_metni": f"Örnek soru metni {i}", **OPTS}


class IngestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_grade_curriculum(3)
        ensure_grade_curriculum(4)
        cls.user = User.objects.create_user("iadmin", password="x", is_staff=True)


class Grade3ClassifyTests(IngestBase):
    def check(self, stem, slug, options=OPTS):
        self.assertEqual(classify_ilkokul3_question(stem, options).slug, slug, stem)

    def test_math(self):
        self.check("245 + 130 işleminin sonucu kaçtır?", "ilk3-mat-dort-islem", NUMS)
        self.check("Ali 24 bilyesini 4 arkadaşına paylaştırdı. Her birine kaç bilye düşer?",
                   "ilk3-mat-dort-islem", NUMS)
        self.check("Aşağıdakilerden hangisi bir üçgendir?", "ilk3-mat-geometri")
        self.check("Bir saatte akrep ile yelkovan neyi gösterir?", "ilk3-mat-kesir-olcu")

    def test_english(self):
        self.check("Which one is an animal?", "ilk3-ing-homes",
                   {"A": "cow", "B": "desk", "C": "pen"})
        self.check("What is your favourite food?", "ilk3-ing-city",
                   {"A": "I like pizza.", "B": "I am nine.", "C": "It is red."})

    def test_other_subjects(self):
        self.check("Aşağıdakilerden hangisi bir kayaçtır?", "ilk3-fen-yer")
        self.check("Trafik ışığında kırmızı yanınca ne yapmalıyız?", "ilk3-hayat-saglik")
        self.check("Hangi cümlede yazım yanlışı vardır?", "ilk3-tr-yazim")


class PdfIngestTests(IngestBase):
    def test_pdf_with_image_is_sent_whole(self):
        pdf = b"%PDF-1.4\n\xff\xd8\xff" + b"x" * 2000 + b"\xff\xd9\n%%EOF"
        self.assertEqual(gemini_blobs(pdf, "a.pdf"), [("application/pdf", pdf)])

    def test_grade3_prompt(self):
        prompt = _curriculum_prompt(3)
        self.assertIn("Hayat Bilgisi", prompt)
        self.assertNotIn("Sosyal Bilgiler", prompt)
        self.assertIn("Sosyal Bilgiler", _curriculum_prompt(4))
        self.assertIn("{orange}", prompt)
        self.assertIn("blacktriangledown", prompt)
        self.assertIn("array", prompt)
        self.assertIn("{red}K{/red}", prompt)
        self.assertIn("gorsel_kutu", prompt)

    def test_uppercase_subject_and_topic_carry(self):
        topic = match_ilkokul_topic("İNGİLİZCE", "", None, grade=3)
        self.assertEqual(topic.subject.slug, "ilk3-ingilizce")
        self.assertEqual(
            resolve_scan_fields({"ders": "Matematik"}, "Türkçe", "Yazım"), ("Matematik", "")
        )

    def test_unlabelled_question_uses_classifier(self):
        made = save_extracted_questions(
            [{**row("", "", "245 + 130 kaç eder?"), "options": NUMS}],
            default_topic=None, grade=3,
        )
        self.assertEqual(made[0].topic.subject.slug, "ilk3-matematik")

    def test_skips_are_reported(self):
        made = save_extracted_questions(
            [row("Din Kültürü"), row()], default_topic=None, grade=3
        )
        self.assertEqual(len(made), 1)
        self.assertIn("Din Kültürü", made.warnings[0])
        many = save_extracted_questions(
            [row(stem=f"Bu {i}. cümlede hangi sözcük eksik?") for i in range(MAX_POOL_QUESTIONS + 2)],
            default_topic=None, grade=3,
        )
        self.assertEqual(len(many), MAX_POOL_QUESTIONS)
        self.assertIn("2 soru atlandı", many.warnings[0])

    def test_truncated_json_keeps_complete_rows(self):
        raw = json.dumps({"sorular": [raw_row(1), raw_row(2), raw_row(3)]})[:-30]
        rows = parse_extracted_questions(raw)
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows.warnings)

    def test_panel_shows_warning(self):
        rows = parse_extracted_questions(json.dumps({"sorular": [raw_row(), {"ders": "x"}]}))
        self.client.force_login(self.user)
        with patch("content.print_exam.ingest_views.gemini_configured", return_value=True), \
                patch("content.print_exam.pdf_ingest.gemini_split_blob", return_value=rows), \
                patch("content.print_exam.pdf_ingest.attach_solutions", return_value=[]):
            res = self.client.post(
                reverse("panel_print_exam_pdf_ingest"),
                {"booklet": SimpleUploadedFile("a.pdf", b"%PDF-1.4 x"), "sinif": "3"},
                follow=True,
            )
        self.assertContains(res, "1 soru, metni veya A şıkkı okunamadığı için atlandı.")

    def test_ingest_returns_warnings(self):
        with patch("content.print_exam.pdf_ingest.gemini_split_blob",
                   return_value=[row("Din Kültürü")]), \
                patch("content.print_exam.pdf_ingest.attach_solutions", return_value=[]):
            made = ingest_upload(b"%PDF-1.4", "a.pdf", default_topic=None, grade=3)
        self.assertEqual(len(made), 0)
        self.assertTrue(made.warnings)

    def test_colored_shapes_become_print_marks(self):
        text = normalize_math_marks("12 × ({mavi}▼{/mavi} × 43) ve {turuncu}■{/turuncu} {yeşil}★{/yeşil}")
        self.assertIn("{blue}$\\blacktriangledown${/blue}", text)
        self.assertIn("{orange}$\\blacksquare${/orange}", text)
        self.assertIn("{green}$\\bigstar${/green}", text)
        stacked = normalize_math_marks(
            "$$\\begin{array}{r} 632{red}$\\blacktriangle${/red} \\\\ +{orange}■{/orange}381 \\end{array}$$"
        )
        self.assertIn("\\color{red}{\\blacktriangle}", stacked)
        self.assertIn("\\color{orange}{\\blacksquare}", stacked)
        self.assertNotIn("{red}$", stacked)

    def test_saved_question_keeps_solution_and_marks(self):
        made = save_extracted_questions(
            [{
                **row("Matematik", "", "Buna göre {blue}▼{/blue} × {red}▲{/red} kaçtır?"),
                "options": NUMS,
                "dogru": "C",
                "cozum": "▼ yerine 25, ▲ yerine 102 gelir. 25 × 102 = 2550.",
            }],
            default_topic=None,
            grade=3,
        )
        self.assertEqual(made[0].correct_option, "C")
        self.assertIn("2550", made[0].solution)
        self.assertIn("{blue}$\\blacktriangledown${/blue}", made[0].stem)
        self.assertIn("{red}$\\blacktriangle${/red}", made[0].stem)
        self.assertEqual(made[0].submission_source, Question.SUBMISSION_SOURCE_PDF)

    def test_answer_key_marks_cancel_and_letter(self):
        from content.print_exam.pdf_key import apply_pdf_answer_key, parse_answer_key_text

        text = "\n".join([
            "Cevap Anahtarları", "Türkçe", "Matematik",
            "1", "C", "D",
            "2", "B", "İPTAL",
            "B kitapçığı", "1", "A", "A",
        ])
        key = parse_answer_key_text(text)
        self.assertEqual(key["Türkçe"][1], "C")
        self.assertEqual(key["Matematik"][2], "IPTAL")
        rows, warnings = apply_pdf_answer_key(
            [
                {"ders": "Türkçe", "soru_no": 1, "dogru": ""},
                {"ders": "Matematik", "soru_no": 2, "dogru": "A"},
            ],
            key,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["dogru"], "C")
        self.assertTrue(any("İPTAL" in w for w in warnings))

    def test_row_answer_key_reads_subject_lines(self):
        from content.print_exam.pdf_key import parse_answer_key_text

        text = "\n".join([
            "Cevap anahtarı", "1", "2", "3",
            "Türkçe", "D", "B", "A",
            "Matematik", "A", "C", "D",
            "Din Kültürü ve Ahlak", "Bilgisi", "B", "A", "C",
        ])
        key = parse_answer_key_text(text)
        self.assertEqual(key["Türkçe"][1], "D")
        self.assertEqual(key["Matematik"][3], "D")
        self.assertEqual(key["Din Kültürü"][2], "A")

    def test_pdf_text_repairs_break_and_table(self):
        from content.print_exam.pdf_math_marks import normalize_math_marks

        broken = normalize_math_marks("I. (CE\\nD) üçgeninde çevre kaç cm?")
        self.assertIn("(CED)", broken)
        self.assertNotIn("\\n", broken)
        cleaned = normalize_math_marks(
            "Aşağıdaki görselde doğrular verilmiştir.\n"
            "$$\\begin{array}{c}\n\\text{Görsel}\n\\end{array}$$\n"
            "$\\succ \\angle ABD$ açısı 35 derecedir.\n"
            "I. (CE\nD) üçgeninde"
        )
        self.assertNotIn("Görsel", cleaned)
        self.assertNotIn("\\succ", cleaned)
        self.assertIn("(CED)", cleaned)
        self.assertIn("\\neq", normalize_math_marks("2 \\neq 3"))
        table = normalize_math_marks(
            "$$\\begin{array}{|c|c|}\n\\text{Besin} & \\text{Oran} \\\\\n\\hline\nYağ & 10\n\\end{array}$$"
        )
        self.assertIn("| Besin | Oran |", table)
        self.assertIn("| Yağ | 10 |", table)

    def test_solution_must_belong_to_question(self):
        from content.print_exam.pdf_solve import solution_matches_row

        row = {
            "stem": "Bir tur rehberinin gezdirdiği yerin görseli verilmiştir.",
            "options": {"A": "sahil", "B": "ova", "C": "tarım", "D": "köprü"},
        }
        self.assertTrue(solution_matches_row(row, "Görseldeki yaya köprüsü D şıkkıdır."))
        self.assertFalse(solution_matches_row(row, "Ahmet pastasını 8 dilime bölmüştür."))

    def test_incomplete_pdf_question_stays_unpublished(self):
        made = save_extracted_questions(
            [{
                **row("Matematik", "", "Yukarıdaki görselde açı kaç derecedir?"),
                "options": NUMS,
                "dogru": "B",
            }],
            default_topic=None,
            grade=3,
        )
        self.assertFalse(made[0].is_published)
        ready = save_extracted_questions(
            [{
                **row("Matematik", "", "12 ile 8 toplanınca kaç eder?"),
                "options": NUMS,
                "dogru": "A",
                "cozum": "12 + 8 = 20, cevap A.",
            }],
            default_topic=None,
            grade=3,
        )
        self.assertTrue(ready[0].is_published)

    def test_figure_crop_uses_page_image_not_neighbor_text(self):
        import fitz
        from content.print_exam.pdf_figures import attach_row_figures

        doc = fitz.open()
        page = doc.new_page(width=300, height=400)
        page.insert_text((20, 40), "1. Aşağıdaki görselde şekil vardır.")
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 80, 50), 0)
        pix.clear_with(40)
        page.insert_image(fitz.Rect(20, 60, 140, 140), pixmap=pix)
        page.insert_text((20, 180), "2. Komşu sorunun uzun metni burada A) bir B) iki")
        pdf = doc.tobytes()
        doc.close()
        rows = [{
            "stem": "Aşağıdaki görselde şekil vardır.",
            "soru_no": 1,
            "sayfa": 0,
            "options": {"A": "bir", "B": "iki", "C": "üç", "D": "dört"},
            "gorsel_kutu": [0.05, 0.40, 0.9, 0.2],
        }]
        attach_row_figures(pdf, rows)
        self.assertTrue(rows[0].get("gorsel_png"))
        from content.print_exam.pdf_figures import _looks_like_neighbor

        self.assertTrue(
            _looks_like_neighbor(
                "tanın sonunda parkurun tiğine göre ekipler üçüncü B) 2000 D) 2300",
                "Aşağıdaki görselde kesişen doğru parçaları verilmiştir.",
            )
        )
        self.assertFalse(
            _looks_like_neighbor(
                "1. Tahmin 7825 + 2 2. Tahmin 3104 - 2",
                "Sayı bulma oyununda oyuncu üç sayı söylemiş ve durum şu şekilde oluşmuştur.",
            )
        )

    def test_long_pdf_is_split_into_page_groups(self):
        import fitz
        from content.print_exam.pdf_chunks import pdf_read_chunks

        doc = fitz.open()
        for _ in range(6):
            doc.new_page()
        chunks = pdf_read_chunks(doc.tobytes(), "uzun.pdf")
        doc.close()
        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[1][2], 5)


class FormDraftTests(IngestBase):
    def setUp(self):
        self.client.force_login(self.user)
        self.topic = Topic.objects.get(slug="ilk3-tr-yazim")
        self.data = {
            "sinif": "3", "subject_id": self.topic.subject_id, "topic_id": self.topic.pk,
            "stem": "Korunan soru metni", "stem_below": "Alt metin", "option_b": "Bee şıkkı",
            "correct_option": "C", "solution": "Korunan çözüm", "difficulty": "hard",
            "stem_image_position": "above", "stem_image_side": "left",
        }

    def assert_kept(self, res):
        self.assertEqual(res.status_code, 200)
        for text in ("Korunan soru metni", "Alt metin", 'value="Bee şıkkı"', "Korunan çözüm",
                     'value="C" selected', 'value="hard" selected',
                     'value="above" selected', 'value="left" selected'):
            self.assertContains(res, text)
        self.assertContains(res, 'name="is_published" value="1" >')

    def test_new_question_keeps_input(self):
        url = reverse("panel_print_exam_question_new")
        res = self.client.post(url, self.data)
        self.assert_kept(res)
        self.assertContains(res, '"questionId": 0')
        self.assert_kept(self.client.post(url, {**self.data, "topic_id": ""}))
        self.assertFalse(Question.objects.filter(stem="Korunan soru metni").exists())
        res = self.client.post(url, {**self.data, "option_a": "A şıkkı"})
        self.assertEqual(res.status_code, 302)

    def test_edit_keeps_input_without_saving(self):
        q = Question.objects.create(public_id="d1", topic=self.topic, stem="Eski", option_a="x")
        url = reverse("panel_print_exam_question_edit", args=[q.pk])
        self.assert_kept(self.client.post(url, self.data))
        self.assert_kept(self.client.post(url, {**self.data, "topic_id": "999999"}))
        q.refresh_from_db()
        self.assertEqual(q.stem, "Eski")

    def test_bad_file_warns_to_reselect(self):
        bad = SimpleUploadedFile("a.txt", b"nope", content_type="text/plain")
        res = self.client.post(reverse("panel_print_exam_question_new"),
                               {**self.data, "image": bad})
        self.assert_kept(res)
        self.assertContains(res, "görselleri yeniden ekleyin")
