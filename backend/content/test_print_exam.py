from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone
from PIL import Image

from content.models import PrintExam, PrintExamItem, PrintExamScan, Question, Subject, Topic
from content.print_exam.bank import ensure_ilkokul_curriculum
from content.print_exam.cover import resolved_cover
from content.print_exam.booklet import (
    booklet_questions,
    new_print_exam_token,
    optical_svg_for,
    parent_scan_url,
    replace_exam_questions,
    subject_groups_for_exam,
)
from content.print_exam.omr_form import subject_sort_key
from content.print_exam.grading import grade_print_exam, topic_status
from content.print_exam.omr import read_optical_form, render_canonical_form_png
from content.print_exam.qr import qr_matrix, qr_svg


def _question(topic, pid, stem, correct="A"):
    return Question.objects.create(
        topic=topic,
        public_id=pid,
        stem=stem,
        option_a="A",
        option_b="B",
        option_c="C",
        option_d="D",
        option_e="",
        correct_option=correct,
        is_published=True,
    )


class PrintExamQrTests(TestCase):
    def test_finder_patterns_and_odd_size(self):
        grid = qr_matrix("http://127.0.0.1:8000/optik/abc123xyz/")
        n = len(grid)
        self.assertEqual(n, len(grid[0]))
        self.assertTrue(21 <= n <= 37)
        self.assertEqual(n % 4, 1)
        self.assertEqual(grid[0][0], 1)
        self.assertEqual(grid[0][6], 1)
        self.assertEqual(grid[6][0], 1)
        self.assertEqual(grid[2][2], 1)
        self.assertIn("<svg", qr_svg("HEDEF"))


class PrintExamOmrTests(TestCase):
    def test_reads_filled_bubbles_and_student_no(self):
        filled = {1: "C", 2: "A", 3: "D"}
        im = render_canonical_form_png(
            question_count=5,
            filled=filled,
        )
        result = read_optical_form(im, question_count=5)
        self.assertEqual(result["student_no"], "")
        self.assertEqual(result["answers"].get("1"), "C")
        self.assertEqual(result["answers"].get("2"), "A")
        self.assertEqual(result["answers"].get("3"), "D")
        self.assertNotIn("4", result["answers"])
        scaled = im.resize((1050, 1485), Image.Resampling.NEAREST)
        scaled_result = read_optical_form(scaled, question_count=5)
        self.assertEqual(scaled_result["answers"].get("1"), "C")


class PrintExamFlowTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(
            slug="turkce",
            name="Türkçe",
            content_bank=Subject.BANK_ILKOKUL,
        )
        self.topic = Topic.objects.create(
            subject=self.subject, slug="okuma", name="Okuma"
        )
        self.q1 = _question(self.topic, "pe_q1", "Soru bir", "A")
        self.q2 = _question(self.topic, "pe_q2", "Soru iki $1+1$", "B")
        self.staff = User.objects.create_user(
            "admin", "a@x.com", "x", is_staff=True, is_active=True
        )
        self.client = Client()
        self.client.force_login(self.staff)

    def test_numbering_skips_unpublished_and_duplicates(self):
        unpublished = _question(self.topic, "pe_q3", "Gizli", "A")
        unpublished.is_published = False
        unpublished.save(update_fields=["is_published"])
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="3. sınıf deneme",
            grade=4,
            exam_date=date(2026, 12, 21),
        )
        n = replace_exam_questions(exam, ["pe_q2", "pe_q1", "pe_q1", "pe_q3", "missing"])
        self.assertEqual(n, 2)
        numbers = list(
            PrintExamItem.objects.filter(exam=exam).order_by("number").values_list(
                "number", "question__public_id"
            )
        )
        self.assertEqual(numbers, [(1, "pe_q2"), (2, "pe_q1")])
        rows = booklet_questions(exam)
        self.assertEqual(rows[0]["number"], 1)
        self.assertIn("1+1", rows[0]["question"].stem)
        kpss = Subject.objects.create(slug="tarih", name="Tarih", content_bank=Subject.BANK_KPSS)
        kpss_topic = Topic.objects.create(subject=kpss, slug="tarih_temel", name="Temel")
        _question(kpss_topic, "kpss_only", "KPSS sorusu", "A")
        n2 = replace_exam_questions(exam, ["pe_q1", "kpss_only"])
        self.assertEqual(n2, 1)
        self.assertFalse(
            PrintExamItem.objects.filter(exam=exam, question__public_id="kpss_only").exists()
        )

    def test_grade_subject_topic_report(self):
        mat = Subject.objects.create(
            slug="matematik",
            name="Matematik",
            content_bank=Subject.BANK_ILKOKUL,
        )
        kesir = Topic.objects.create(
            subject=mat, slug="kesir", name="Kesirlerle İşlemler"
        )
        q3 = _question(kesir, "pe_kesir", "3/4 + 1/4", "C")
        q3.solution = "Paydalar eşitlenir. https://example.com/kesir.pdf"
        q3.save(update_fields=["solution"])
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Karne",
            grade=4,
            is_published=True,
        )
        replace_exam_questions(exam, ["pe_q1", "pe_q2", "pe_kesir"])
        report = grade_print_exam(exam, {"1": "A", "2": "A", "3": "A"})
        self.assertEqual(report["correct"], 1)
        self.assertEqual(report["wrong"], 2)
        self.assertEqual(report["net"], round(1 - 2 / 3, 2))
        names = [s["name"] for s in report["subjects"]]
        self.assertEqual(names, ["Türkçe", "Matematik"])
        self.assertEqual(report["subjects"][0]["correct"], 1)
        self.assertEqual(report["subjects"][0]["wrong"], 1)
        self.assertEqual(report["subjects"][0]["blank"], 0)
        kesir_row = next(t for t in report["topics"] if "Kesir" in t["name"])
        self.assertEqual(kesir_row["status"], "Tekrar Edilmeli")
        self.assertEqual(topic_status(0), "Tekrar Edilmeli")
        groups = subject_groups_for_exam(exam)
        self.assertEqual([g[0] for g in groups], ["Türkçe", "Matematik"])
        svg = optical_svg_for(exam)
        self.assertIn("TÜRKÇE", svg)
        self.assertIn("MATEMATİK", svg)
        self.assertIn("Öğrenci Adı Soyadı:", svg)
        self.assertIn("Veli Cep Tel:", svg)
        self.assertIn('font-size="3.2" font-weight="600"', svg)
        self.assertNotIn("Okul no", svg)
        self.assertIn("KİTAPÇIK TÜRÜ", svg)
        self.assertIn("Kamerayla Okut,", svg)
        self.assertIn("kurşun kalemle taşmadan", svg)
        self.assertIn("#C2185B", svg)
        self.assertIn("#000000", svg)

    def test_panel_and_parent_scan(self):
        exam = PrintExam.objects.create(
            public_token="tokentoken12",
            title="Panel deneme",
            grade=1,
            is_published=True,
        )
        replace_exam_questions(exam, ["pe_q1", "pe_q2"])
        empty = PrintExam.objects.create(
            public_token="emptypreview1",
            title="Sorusuz deneme",
            grade=4,
        )
        list_r = self.client.get("/panel/fiziki-deneme/")
        self.assertEqual(list_r.status_code, 200)
        self.assertContains(list_r, "pe-preview-off")
        self.assertNotContains(list_r, f"/panel/fiziki-deneme/{empty.pk}/baski/")
        self.assertContains(list_r, f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(list_r, "PDF’den soru kırpma")
        self.assertContains(list_r, "Filigran")
        self.assertContains(list_r, f"/panel/fiziki-deneme/{exam.pk}/filigran/")
        fresh = self.client.get("/panel/fiziki-deneme/yeni/")
        self.assertEqual(fresh.status_code, 200)
        self.assertContains(fresh, 'value="4" selected')
        edit = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertEqual(edit.status_code, 200)
        self.assertNotContains(edit, "Kapak yazıları")
        exam.cover = {"grade_banner": "4. SINIF"}
        exam.save(update_fields=["cover"])
        self.q1.difficulty = Question.DIFFICULTY_EASY
        self.q1.save(update_fields=["difficulty"])
        self.q2.difficulty = Question.DIFFICULTY_MEDIUM
        self.q2.save(update_fields=["difficulty"])
        kept = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": str(exam.grade),
                "duration_minutes": "90",
                "question_ids": "pe_q1\npe_q2",
            },
        )
        self.assertEqual(kept.status_code, 302)
        exam.refresh_from_db()
        self.assertEqual(exam.cover.get("grade_banner"), "4. SINIF")
        self.assertContains(edit, "Sorular nereden gelsin?")
        self.assertContains(edit, "pe-pick-preview")
        self.assertContains(edit, "pe-book-preview")
        self.assertContains(edit, "gomulu=1")
        self.assertContains(edit, "data-ab-preview")
        ab_on = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/ab-kitapcik/",
            {"make_ab_booklets": "1"},
        )
        self.assertEqual(ab_on.status_code, 200)
        self.assertTrue(ab_on.json()["make_ab_booklets"])
        b_book = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/?kitapcik=B")
        self.assertContains(b_book, "kitapçık B")
        self.assertContains(edit, "Hepsini otomatik doldur")
        self.assertContains(edit, "Çıktı seçenekleri")
        self.assertNotContains(edit, "Arka kapak yazıları")
        self.assertContains(edit, "Forma dizilimi")
        self.assertContains(edit, "En fazla 70")
        self.assertContains(edit, "Baskıya göndermeden önce")
        self.assertContains(edit, "Numune")
        self.assertContains(edit, "Cevap anahtarı")
        self.assertContains(edit, "Toplu optik okuma")
        self.assertContains(edit, "PDF")
        pool = self.client.get("/panel/fiziki-deneme/soru/")
        self.assertEqual(pool.status_code, 200)
        self.assertContains(pool, "İlkokul soru havuzu")
        self.assertContains(pool, "PDF’den soru kırpma")
        self.assertContains(pool, "Müfredat konuları")
        self.assertContains(pool, "konu ·")
        self.assertContains(pool, "2 soru")
        self.assertContains(pool, "1 denemede kullanıldı")
        self.assertContains(pool, "Panel deneme")
        self.assertContains(
            pool, timezone.localtime(self.q1.created_at).strftime("%d.%m.%Y")
        )
        self.assertContains(pool, "Bugün")
        Question.objects.filter(pk=self.q2.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        today_pool = self.client.get("/panel/fiziki-deneme/soru/?gun=bugun")
        self.assertContains(today_pool, "Bugün eklenenler")
        self.assertContains(today_pool, "Soru bir")
        self.assertNotContains(today_pool, "Soru iki")
        filtered = self.client.get(f"/panel/fiziki-deneme/soru/?subject={self.subject.pk}")
        self.assertContains(filtered, "Okuma")
        self.assertContains(filtered, "Türkçe soruları")
        self.assertContains(filtered, "1 konu")
        self.assertContains(filtered, "Soru bir")
        self.assertContains(filtered, ">Konu</a>")
        self.assertContains(filtered, ">Soru</a>")
        self.assertContains(filtered, 'class="pe-pool-block" hidden')
        topics_tab = self.client.get(
            f"/panel/fiziki-deneme/soru/?subject={self.subject.pk}&bolum=konu"
        )
        self.assertContains(topics_tab, 'class="pe-pool-questions" hidden')
        new_q = self.client.get("/panel/fiziki-deneme/soru/yeni/")
        self.assertEqual(new_q.status_code, 200)
        self.assertContains(new_q, "Soru metni")
        self.assertContains(new_q, "Ders")
        self.assertContains(new_q, "PDF’den soru kırpma")
        self.assertContains(new_q, "Din Kültürü")
        self.assertContains(new_q, "name=\"topic_id\"")
        self.assertContains(new_q, "Müfredat konusu")
        self.assertContains(new_q, "Baskı önizleme")
        self.assertContains(new_q, "/panel/fiziki-deneme/soru/yeni/baski/")
        self.assertNotContains(new_q, "Kazanım / alt konu")
        saved = self.client.post(
            "/panel/fiziki-deneme/soru/yeni/",
            {
                "subject_id": str(self.subject.pk),
                "topic_id": str(self.topic.pk),
                "stem": "Yeni ders sorusu metni burada",
                "option_a": "A şıkkı",
                "option_b": "B",
                "correct_option": "A",
                "is_published": "1",
            },
        )
        self.assertEqual(saved.status_code, 302)
        qn = Question.objects.get(stem="Yeni ders sorusu metni burada")
        self.assertEqual(qn.topic.subject_id, self.subject.pk)
        self.assertEqual(qn.topic_id, self.topic.pk)
        book = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertEqual(book.status_code, 200)
        self.assertEqual(book["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(book, "optical-page")
        self.assertContains(book, "q-sheet-head")
        self.assertContains(book, "q-watermark")
        self.assertContains(book, "ZİRVEYOL")
        self.assertContains(book, "ZirveYol")
        self.assertContains(book, "print-exam-watermark.js")
        off = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/filigran/",
            {"include_watermark": "0"},
        )
        self.assertEqual(off.status_code, 200)
        self.assertFalse(off.json()["include_watermark"])
        bare = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertNotContains(bare, "q-watermark")
        self.assertNotContains(bare, "print-exam-watermark.js")
        on = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/filigran/",
            {"include_watermark": "1"},
        )
        self.assertTrue(on.json()["include_watermark"])
        again = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(again, "q-watermark")
        self.assertContains(book, "booklet-cols")
        self.assertContains(book, "q-sheet-badge")
        self.assertContains(book, "TÜRKÇE TESTİ")
        self.assertContains(book, "TEST BİTTİ")
        self.assertContains(book, exam.title)
        self.assertContains(book, "ilkokul_zirveyol")
        preview = self.client.get(f"/panel/fiziki-deneme/soru/{self.q1.pk}/onizleme/")
        self.assertEqual(preview.status_code, 200)
        payload = preview.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["stem"], "Soru bir")
        self.assertNotIn("correct", payload)
        self.assertContains(book, "pe-cover-photo")
        self.assertContains(book, 'data-public-id="pe_q1"')
        self.assertContains(book, "print-exam-layout.js")
        nudged = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"nudge","booklet_kind":"A","public_id":"pe_q1","dy_mm":2}',
            content_type="application/json",
        )
        self.assertEqual(nudged.status_code, 200)
        self.assertEqual(nudged.json()["dy_mm"], 2)
        book_n = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(book_n, 'data-nudge="2')
        PrintExam.objects.filter(pk=exam.pk).update(is_published=False)
        swapped = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"swap","booklet_kind":"A","public_id":"pe_q1","target_id":"pe_q2"}',
            content_type="application/json",
        )
        self.assertEqual(swapped.status_code, 200)
        self.assertEqual(
            list(PrintExamItem.objects.filter(exam=exam).order_by("number").values_list("question__public_id", flat=True)),
            ["pe_q2", "pe_q1"],
        )
        # Devam eden optik/çözüm doğrulaması için sırayı geri al.
        self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"swap","booklet_kind":"A","public_id":"pe_q2","target_id":"pe_q1"}',
            content_type="application/json",
        )
        PrintExam.objects.filter(pk=exam.pk).update(is_published=True)
        self.assertContains(book, f"/panel/fiziki-deneme/{exam.pk}/kapak/")
        cover_img = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/kapak/")
        self.assertEqual(cover_img.status_code, 200)
        self.assertEqual(cover_img["Content-Type"], "image/jpeg")
        exam.cover = {"kicker": "İLÇE GENELİ", "grade_banner": "2. SINIF", "pack": "-"}
        exam.save(update_fields=["cover"])
        custom = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(custom, f"/panel/fiziki-deneme/{exam.pk}/kapak/")
        self.assertNotContains(custom, "İLÇE GENELİ")
        self.assertEqual(resolved_cover(exam)["kicker"], "İLÇE GENELİ")
        self.assertContains(custom, "pe-back")
        self.assertContains(custom, f"/panel/fiziki-deneme/{exam.pk}/arka-kapak/")
        self.assertContains(custom, "pe-back-qr-live")
        exam.cover = {
            "kicker": "İLÇE GENELİ",
            "grade_banner": "2. SINIF",
            "pack": "-",
            "back_banner": "DENEME AKADEMİ",
        }
        exam.save(update_fields=["cover"])
        back = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(back, f"/panel/fiziki-deneme/{exam.pk}/arka-kapak/")
        self.assertContains(back, "/optik/tokentoken12/")
        self.assertContains(back, "4 sayfa")
        self.assertContains(back, "3 mm taşma")
        self.assertContains(back, "numune")
        self.assertNotContains(back, "SINAV BİTTİ")
        html = back.content.decode()
        self.assertLess(html.find("optical-page"), html.rfind("pe-back"))
        order = [html.find(f'class="sheet {name}"') for name in ("pe-cover", "optical-page", "q-sheet", "pe-back")]
        self.assertNotIn(-1, order)
        self.assertEqual(order, sorted(order))
        self.assertIn('<span class="q-sheet-pg">3</span>', html)
        empty = PrintExam.objects.create(
            public_token="emptypadtoken",
            title="Boş pad",
            grade=4,
        )
        pad = self.client.get(f"/panel/fiziki-deneme/{empty.pk}/baski/")
        self.assertNotContains(pad, "SINAV BİTTİ")
        self.assertNotContains(pad, "pe-end")
        pad_html = pad.content.decode()
        self.assertLess(pad_html.find("optical-page"), pad_html.rfind("pe-back"))
        url = parent_scan_url(exam)
        self.assertIn("/optik/tokentoken12/", url)
        unpublished = self.client.get("/optik/tokentoken12/")
        # published → 200
        self.assertEqual(unpublished.status_code, 200)
        exam.is_published = False
        exam.save(update_fields=["is_published"])
        self.assertEqual(self.client.get("/optik/tokentoken12/").status_code, 404)
        exam.is_published = True
        exam.save(update_fields=["is_published"])
        png = BytesIO()
        render_canonical_form_png(
            question_count=2, filled={1: "A", 2: "B"}, student_no="0001", booklet_kind="A"
        ).save(png, format="PNG")
        upload = SimpleUploadedFile("form.png", png.getvalue(), content_type="image/png")
        post = self.client.post(
            "/optik/tokentoken12/",
            {"student_name": "Ayşe", "form_photo": upload},
        )
        self.assertEqual(post.status_code, 302)
        follow = self.client.get(post["Location"])
        self.assertEqual(follow.status_code, 200)
        self.assertContains(follow, "Ayşe")
        self.assertContains(follow, "Türkçe")
        self.assertContains(follow, "Net")
        self.q2.solution = "Toplama adımı"
        self.q2.save(update_fields=["solution"])
        sol = self.client.get(f"{post['Location']}cozum/2/")
        self.assertEqual(sol.status_code, 200)
        self.assertContains(sol, "Toplama adımı")

    def test_question_print_preview_is_single_question(self):
        self.q1.stem = r"KALE $\blacktriangle$ $\bigstar$"
        self.q1.save(update_fields=["stem"])
        printed = self.client.get(f"/panel/fiziki-deneme/soru/{self.q1.pk}/baski/")
        self.assertEqual(printed.status_code, 200)
        self.assertEqual(printed["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(printed, r"\blacktriangle")
        self.assertContains(printed, "data-math")
        self.assertNotContains(printed, "q-watermark")
        self.assertNotContains(printed, "print-exam-watermark.js")
        self.assertNotContains(printed, "ZİRVEYOL")
        self.assertNotContains(printed, "ZirveYol")
        self.assertNotContains(printed, "Soru iki")
        # Cevap yalnızca çözüm kartında; soru gövdesinde yok.
        self.assertNotIn("Doğru cevap", printed.content.decode().split("q-sol-preview")[0])
        edit = self.client.get(f"/panel/fiziki-deneme/soru/{self.q1.pk}/")
        self.assertContains(edit, "Baskı önizleme")
        self.assertContains(edit, f"/panel/fiziki-deneme/soru/{self.q1.pk}/baski/")
        new_form = self.client.get("/panel/fiziki-deneme/soru/yeni/")
        self.assertContains(new_form, "Baskı önizleme")
        self.assertContains(new_form, "/panel/fiziki-deneme/soru/yeni/baski/")

    def test_pool_filters_subject_and_shows_exam_usage(self):
        mat = Subject.objects.create(
            slug="ilk-mat-pool",
            name="Matematik",
            content_bank=Subject.BANK_ILKOKUL,
        )
        mat_topic = Topic.objects.create(subject=mat, slug="ilk-mat-pool-t", name="Sayılar")
        _question(mat_topic, "pe_mat_pool", "Matematik havuz sorusu", "C")
        exam = PrintExam.objects.create(
            public_token="poolusage12",
            title="Havuz deneme",
            grade=4,
        )
        replace_exam_questions(exam, ["pe_q1"])
        pool = self.client.get("/panel/fiziki-deneme/soru/")
        self.assertContains(pool, "Türkçe")
        self.assertContains(pool, "Toplam 3 soru")
        self.assertContains(pool, "2 soru")
        self.assertContains(pool, "Matematik")
        self.assertContains(pool, "1 soru")
        self.assertContains(pool, "Matematik havuz sorusu")
        self.assertContains(pool, "1 denemede kullanıldı")
        self.assertContains(pool, "Havuz deneme")
        filtered = self.client.get(f"/panel/fiziki-deneme/soru/?subject={self.subject.pk}")
        self.assertContains(filtered, "Toplam 3 soru")
        self.assertContains(filtered, "Soru bir")
        self.assertContains(filtered, "1 denemede kullanıldı")
        self.assertNotContains(filtered, "Yayında")
        self.assertNotContains(filtered, "deneem 1 · 1 kez")
        self.assertNotContains(filtered, "Matematik havuz sorusu")
        unused = self.client.get(f"/panel/fiziki-deneme/soru/?subject={mat.pk}")
        self.assertContains(unused, "Matematik havuz sorusu")
        self.assertNotContains(unused, "Soru bir")
        self.assertContains(unused, "0 denemede kullanıldı")
        self.assertNotContains(unused, "Havuz deneme")
        edit_q = self.client.get(f"/panel/fiziki-deneme/soru/{self.q2.pk}/")
        self.assertContains(edit_q, "KİTAPÇIĞA EKLE")
        self.assertContains(edit_q, "Havuz deneme")
        added = self.client.post(
            f"/panel/fiziki-deneme/soru/{self.q2.pk}/kitapciga-ekle/",
            {"exam_id": str(exam.pk)},
        )
        self.assertEqual(added.status_code, 302)
        self.assertTrue(
            PrintExamItem.objects.filter(exam=exam, question=self.q2).exists()
        )
        again = self.client.post(
            f"/panel/fiziki-deneme/soru/{self.q2.pk}/kitapciga-ekle/",
            {"exam_id": str(exam.pk)},
        )
        self.assertEqual(again.status_code, 302)
        self.assertEqual(
            PrintExamItem.objects.filter(exam=exam, question=self.q2).count(),
            1,
        )
        shown = self.client.get(f"/panel/fiziki-deneme/soru/{self.q2.pk}/")
        self.assertContains(shown, "tarihinde eklenmiş")
        self.assertNotContains(shown, "Bu kitapçıkta")
        kept = PrintExamItem.objects.get(exam=exam, question=self.q2).added_at
        replace_exam_questions(exam, ["pe_q2", "pe_q1"])
        self.assertEqual(
            PrintExamItem.objects.get(exam=exam, question=self.q2).added_at,
            kept,
        )

    def test_topic_rename_and_delete(self):
        pool = self.client.get("/panel/fiziki-deneme/soru/")
        self.assertContains(pool, "Müfredat konuları")
        add = self.client.post(
            "/panel/fiziki-deneme/konu/yeni/",
            {"subject_id": str(self.subject.pk), "name": "Parçada anlam"},
        )
        self.assertEqual(add.status_code, 302)
        topic = Topic.objects.get(subject=self.subject, name="Parçada anlam")
        rename = self.client.post(
            f"/panel/fiziki-deneme/konu/{topic.pk}/",
            {"subject_id": str(self.subject.pk), "name": "Sözcükte anlam"},
        )
        self.assertEqual(rename.status_code, 302)
        topic.refresh_from_db()
        self.assertEqual(topic.name, "Sözcükte anlam")
        doomed = _question(topic, "pe_del_topic", "Silinecek soru", "A")
        delete = self.client.post(f"/panel/fiziki-deneme/konu/{topic.pk}/sil/")
        self.assertEqual(delete.status_code, 302)
        self.assertFalse(Topic.objects.filter(pk=topic.pk).exists())
        self.assertFalse(Question.objects.filter(pk=doomed.pk).exists())
        ensure_ilkokul_curriculum()
        seed = Topic.objects.get(slug="ilk-tr-sozcuk-anlam")
        self.client.post(f"/panel/fiziki-deneme/konu/{seed.pk}/sil/")
        seed.refresh_from_db()
        self.assertFalse(seed.is_active)
        self.client.get("/panel/fiziki-deneme/soru/")
        seed.refresh_from_db()
        self.assertFalse(seed.is_active)

    def test_custom_topic_and_rename_survive_curriculum_sync(self):
        ensure_ilkokul_curriculum()
        turkce = Subject.objects.get(slug="ilk-turkce")
        add = self.client.post(
            "/panel/fiziki-deneme/konu/yeni/",
            {"subject_id": str(turkce.pk), "name": "Parçada çıkarım"},
        )
        self.assertEqual(add.status_code, 302)
        pool = self.client.get(
            f"/panel/fiziki-deneme/soru/?subject={turkce.pk}&bolum=konu"
        )
        self.assertContains(pool, "Parçada çıkarım")
        custom = Topic.objects.get(subject=turkce, name="Parçada çıkarım")
        self.assertTrue(custom.slug.startswith("ilk-ozel-"))
        seed = Topic.objects.get(slug="ilk-tr-sozcuk-anlam")
        rename = self.client.post(
            f"/panel/fiziki-deneme/konu/{seed.pk}/",
            {"subject_id": str(turkce.pk), "name": "Sözcük anlamı deneme"},
        )
        self.assertEqual(rename.status_code, 302)
        shown = self.client.get(
            f"/panel/fiziki-deneme/soru/?subject={turkce.pk}&bolum=konu"
        )
        self.assertContains(shown, 'value="Sözcük anlamı deneme"')
        self.assertContains(shown, "Parçada çıkarım")
        seed.refresh_from_db()
        custom.refresh_from_db()
        self.assertEqual(seed.name, "Sözcük anlamı deneme")
        self.assertEqual(custom.name, "Parçada çıkarım")
        fen = Subject.objects.get(slug="ilk-fen")
        fen_seed = Topic.objects.get(slug="ilk-fen-besinlerimiz")
        self.client.post(
            f"/panel/fiziki-deneme/konu/{fen_seed.pk}/",
            {"subject_id": str(fen.pk), "name": "Besinler ve sofra"},
        )
        fen_pool = self.client.get(
            f"/panel/fiziki-deneme/soru/?subject={fen.pk}&bolum=konu"
        )
        self.assertContains(fen_pool, 'value="Besinler ve sofra"')
        Topic.objects.create(subject=turkce, slug="ilk-tr-okuma", name="Okuma")
        ensure_ilkokul_curriculum()
        self.assertFalse(
            Topic.objects.filter(subject=turkce, slug="ilk-tr-okuma").exists()
        )
        self.assertTrue(Topic.objects.filter(pk=custom.pk, is_active=True).exists())

    def test_v6_curriculum_replaces_old_topics_and_moves_questions(self):
        turkce = Subject.objects.get_or_create(
            slug="ilk-turkce",
            defaults={
                "name": "Türkçe",
                "content_bank": Subject.BANK_ILKOKUL,
                "sort_order": 10,
            },
        )[0]
        old = Topic.objects.create(
            subject=turkce,
            slug="ilk-tr-ana-dusunce",
            name="Paragrafta Ana Düşünce",
        )
        q = _question(old, "pe_v6_move", "Paragrafın ana düşüncesi nedir?", "A")
        q.subtopic = "Paragrafta Ana Düşünce"
        q.save(update_fields=["subtopic"])
        fen = Subject.objects.get_or_create(
            slug="ilk-fen",
            defaults={
                "name": "Fen Bilimleri",
                "content_bank": Subject.BANK_ILKOKUL,
                "sort_order": 30,
            },
        )[0]
        fen_old = Topic.objects.create(
            subject=fen, slug="ilk-fen-besinlerimiz", name="Besinlerimiz"
        )
        fen_q = _question(fen_old, "pe_v6_fen", "Protein hangi besin grubundadır?", "B")
        fen_q.subtopic = "Besinler ve Özellikleri"
        fen_q.save(update_fields=["subtopic"])
        english = Subject.objects.get_or_create(
            slug="ilk-ingilizce",
            defaults={
                "name": "İngilizce",
                "content_bank": Subject.BANK_ILKOKUL,
                "sort_order": 50,
            },
        )[0]
        old_ing, _created = Topic.objects.get_or_create(
            subject=english, slug="ilk-ing-okuma", defaults={"name": "Okuma"}
        )
        ing_q = _question(
            old_ing,
            "pe_v6_ing",
            "İkiz kardeşlerin dış görünümleri birbirine benzer.",
            "A",
        )
        ing_q.subtopic = "Okuma"
        ing_q.save(update_fields=["subtopic"])
        ensure_ilkokul_curriculum()
        q.refresh_from_db()
        fen_q.refresh_from_db()
        fen_old.refresh_from_db()
        ing_q.refresh_from_db()
        self.assertEqual(q.topic.slug, "ilk-tr-paragraf")
        self.assertEqual(q.subtopic, "Metnin Konusu, Ana Fikri ve Başlığı")
        self.assertFalse(Topic.objects.filter(slug="ilk-tr-ana-dusunce").exists())
        self.assertEqual(fen_old.name, "Sağlıklı Besleniyorum")
        self.assertEqual(fen_q.subtopic, "Besin İçerikleri ve Görevleri")
        self.assertEqual(ing_q.topic.slug, "ilk-ing-personal")
        self.assertEqual(ing_q.subtopic, "Dış Görünüş ve Kişilik")
        self.assertFalse(Topic.objects.filter(slug="ilk-ing-okuma").exists())
        turkce_names = list(
            Topic.objects.filter(subject=turkce, is_active=True)
            .order_by("sort_order")
            .values_list("name", flat=True)
        )
        self.assertEqual(
            turkce_names,
            [
                "Sözcükte ve Söz Öbeklerinde Anlam",
                "Cümlede Anlam ve İlişkiler",
                "Paragrafta Anlam ve Metin Yapısı",
                "Görsel Okuma ve Sözel Mantık",
                "Yazım Kuralları ve Noktalama İşaretleri",
            ],
        )

    def test_float_image_stays_on_its_page_and_prints(self):
        import tempfile

        from django.test import override_settings

        from content.models import PrintExamFloatImage

        exam = PrintExam.objects.create(
            public_token="floatimg001",
            title="Serbest görsel",
            grade=4,
        )
        q = _question(self.topic, "float_q1", "Serbest görsel sorusu")
        PrintExamItem.objects.create(exam=exam, question=q, number=1)
        buf = BytesIO()
        Image.new("RGB", (40, 20), (30, 90, 180)).save(buf, format="PNG")
        upload = SimpleUploadedFile("serbest.png", buf.getvalue(), content_type="image/png")
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                added = self.client.post(
                    f"/panel/fiziki-deneme/{exam.pk}/serbest-gorsel/",
                    {"page_key": "q-1", "booklet_kind": "A", "image": upload},
                )
                self.assertEqual(added.status_code, 200)
                payload = added.json()
                self.assertTrue(payload["ok"])
                image_id = payload["image"]["id"]
                moved = self.client.post(
                    f"/panel/fiziki-deneme/{exam.pk}/serbest-gorsel/{image_id}/",
                    data='{"x_mm": 22, "y_mm": 36, "w_mm": 48, "h_mm": 24}',
                    content_type="application/json",
                )
                self.assertEqual(moved.status_code, 200)
                row = PrintExamFloatImage.objects.get(pk=image_id)
                self.assertEqual(row.page_key, "q-1")
                self.assertEqual(row.x_mm, 22)
                self.assertEqual(row.w_mm, 48)
                book = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
                self.assertContains(book, "Serbest Görsel Ekle")
                self.assertContains(book, 'data-float-page="q-1"')
                self.assertContains(book, f'data-float-id="{image_id}"')
                self.assertContains(book, "left:22")
                self.assertNotContains(book, "left:22,")
                self.assertContains(book, "print-exam-image-edit.js")
                edited = BytesIO()
                Image.new("RGB", (30, 30), (200, 40, 40)).save(edited, format="PNG")
                replaced = self.client.post(
                    f"/panel/fiziki-deneme/{exam.pk}/serbest-gorsel/{image_id}/dosya/",
                    {
                        "image": SimpleUploadedFile(
                            "duzenlenen.png",
                            edited.getvalue(),
                            content_type="image/png",
                        )
                    },
                )
                self.assertEqual(replaced.status_code, 200)
                self.assertTrue(replaced.json()["ok"])
                gone = self.client.post(
                    f"/panel/fiziki-deneme/{exam.pk}/serbest-gorsel/{image_id}/sil/"
                )
                self.assertEqual(gone.status_code, 200)
                self.assertFalse(PrintExamFloatImage.objects.filter(pk=image_id).exists())

    def test_question_image_can_be_added_and_edited_in_panel(self):
        import tempfile

        from django.test import override_settings

        buf = BytesIO()
        Image.new("RGB", (36, 24), (20, 80, 160)).save(buf, format="PNG")
        first = SimpleUploadedFile("soru.png", buf.getvalue(), content_type="image/png")
        edited = BytesIO()
        Image.new("RGB", (28, 28), (180, 40, 40)).save(edited, format="PNG")
        second = SimpleUploadedFile(
            "duzenlenen.png", edited.getvalue(), content_type="image/png"
        )
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                form = self.client.get(
                    f"/panel/fiziki-deneme/soru/{self.q1.pk}/"
                )
                self.assertEqual(form.status_code, 200)
                self.assertContains(form, "Serbest Görsel Ekle")
                self.assertContains(form, "Görseli Düzenle")
                self.assertContains(form, "print-exam-image-edit.js")
                self.assertContains(form, "pe-image-edit-bootstrap")
                added = self.client.post(
                    f"/panel/fiziki-deneme/soru/{self.q1.pk}/gorsel/",
                    {"field": "image", "image": first},
                )
                self.assertEqual(added.status_code, 200)
                self.assertTrue(added.json()["ok"])
                self.q1.refresh_from_db()
                self.assertTrue(self.q1.image)
                saved = self.client.post(
                    f"/panel/fiziki-deneme/soru/{self.q1.pk}/gorsel/",
                    {"field": "image", "image": second},
                )
                self.assertEqual(saved.status_code, 200)
                self.assertTrue(saved.json()["ok"])
                self.q1.refresh_from_db()
                exam = PrintExam.objects.create(
                    public_token="qimgbook01",
                    title="Soru görseli",
                    grade=4,
                )
                PrintExamItem.objects.create(exam=exam, question=self.q1, number=1)
                book = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
                self.assertContains(book, f'data-question-id="{self.q1.pk}"')
                self.assertContains(book, 'data-image-field="image"')
                self.assertContains(book, "questionImageUrlTpl")
                kpss = Subject.objects.create(
                    slug="tarih-qimg",
                    name="Tarih",
                    content_bank=Subject.BANK_KPSS,
                )
                kpss_topic = Topic.objects.create(
                    subject=kpss, slug="tarih_qimg", name="Temel"
                )
                other = _question(kpss_topic, "kpss_qimg", "KPSS")
                blocked = self.client.post(
                    f"/panel/fiziki-deneme/soru/{other.pk}/gorsel/",
                    {
                        "field": "image",
                        "image": SimpleUploadedFile(
                            "x.png", buf.getvalue(), content_type="image/png"
                        ),
                    },
                )
                self.assertEqual(blocked.status_code, 404)
                svg = self.client.post(
                    f"/panel/fiziki-deneme/soru/{self.q1.pk}/gorsel/",
                    {
                        "field": "image",
                        "image": SimpleUploadedFile(
                            "x.png",
                            b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
                            content_type="image/svg+xml",
                        ),
                    },
                )
                self.assertEqual(svg.status_code, 400)
                self.assertFalse(svg.json()["ok"])

    def test_difficulty_mix_blocks_save_and_names_questions(self):
        from content.print_exam.difficulty import target_counts

        self.assertEqual(target_counts(10), {"easy": 3, "medium": 5, "hard": 2})
        exam = PrintExam.objects.create(
            public_token="mixblocktok1",
            title="Dağılım",
            grade=4,
        )
        blocked = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "question_ids": "pe_q1\npe_q2",
            },
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, "Deneme kaydedilmedi")
        self.assertContains(blocked, "pe_q1")
        self.assertEqual(exam.items.count(), 0)
        self.q1.difficulty = Question.DIFFICULTY_EASY
        self.q1.save(update_fields=["difficulty"])
        self.q2.difficulty = Question.DIFFICULTY_MEDIUM
        self.q2.save(update_fields=["difficulty"])
        saved = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "question_ids": "pe_q1\npe_q2",
            },
        )
        self.assertEqual(saved.status_code, 302)
        self.assertEqual(exam.items.count(), 2)

    def test_exam_subject_order_can_be_changed(self):
        from content.print_exam.assemble import booklet_public_ids
        from content.print_exam.cover_art import cover_subject_counts

        ensure_ilkokul_curriculum()
        tr_topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        fen_topic = Topic.objects.filter(subject__slug="ilk-fen", is_active=True).first()
        self.assertIsNotNone(tr_topic)
        self.assertIsNotNone(fen_topic)
        qt = _question(tr_topic, "pe_tr_ord", "Türkçe sıra sorusu", "A")
        qf = _question(fen_topic, "pe_fen_ord", "Fen sıra sorusu", "B")
        qt.difficulty = Question.DIFFICULTY_MEDIUM
        qf.difficulty = Question.DIFFICULTY_MEDIUM
        qt.save(update_fields=["difficulty"])
        qf.save(update_fields=["difficulty"])
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Ders sırası",
            grade=4,
        )
        replace_exam_questions(exam, ["pe_tr_ord", "pe_fen_ord"])
        self.assertEqual(booklet_public_ids(exam, "A"), ["pe_tr_ord", "pe_fen_ord"])
        page = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertContains(page, "Ders sırası")
        self.assertContains(page, 'name="subject_order"')
        saved = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "print_options_present": "1",
                "subject_order": "ilk-fen,ilk-turkce,ilk-matematik,ilk-sosyal,ilk-din,ilk-ingilizce",
                "question_ids": "pe_tr_ord\npe_fen_ord",
                "include_front_cover": "1",
                "include_back_cover": "1",
                "include_optical": "1",
                "include_optical_logo": "1",
                "auto_pack": "1",
            },
        )
        self.assertEqual(saved.status_code, 302)
        exam.refresh_from_db()
        self.assertEqual(exam.print_options.get("subject_order")[0], "ilk-fen")
        self.assertEqual(booklet_public_ids(exam, "A"), ["pe_fen_ord", "pe_tr_ord"])
        numbers = list(
            PrintExamItem.objects.filter(exam=exam)
            .order_by("number")
            .values_list("question__public_id", flat=True)
        )
        self.assertEqual(numbers, ["pe_fen_ord", "pe_tr_ord"])
        groups = subject_groups_for_exam(exam)
        self.assertEqual([g[0] for g in groups], ["Fen Bilimleri", "Türkçe"])
        cover = cover_subject_counts(exam)
        self.assertEqual(cover[0][0], "Fen Bilimleri")
        report = grade_print_exam(exam, {"1": "B", "2": "A"})
        self.assertEqual([s["name"] for s in report["subjects"]], ["Fen Bilimleri", "Türkçe"])

    def test_new_exam_selects_all_subjects_and_unchecked_is_omitted(self):
        from content.print_exam.assemble import included_subjects_for_exam
        from content.print_exam.cover_art import cover_subject_counts

        ensure_ilkokul_curriculum()
        page = self.client.get("/panel/fiziki-deneme/yeni/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="include_subject"')
        self.assertContains(page, 'value="ilk-ingilizce"')
        html = page.content.decode()
        self.assertEqual(html.count('name="include_subject"'), 6)
        self.assertEqual(html.count("data-include-subject checked"), 6)

        tr_topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        ing_topic = Topic.objects.filter(subject__slug="ilk-ingilizce", is_active=True).first()
        self.assertIsNotNone(tr_topic)
        self.assertIsNotNone(ing_topic)
        qt = _question(tr_topic, "pe_tr_keep", "Türkçe kalsın", "A")
        qi = _question(ing_topic, "pe_ing_drop", "İngilizce çıksın", "B")
        qt.difficulty = Question.DIFFICULTY_MEDIUM
        qi.difficulty = Question.DIFFICULTY_MEDIUM
        qt.save(update_fields=["difficulty"])
        qi.save(update_fields=["difficulty"])
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Ders seçimi",
            grade=4,
        )
        saved = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "print_options_present": "1",
                "included_subjects_present": "1",
                "include_subject": [
                    "ilk-turkce",
                    "ilk-matematik",
                    "ilk-fen",
                    "ilk-sosyal",
                    "ilk-din",
                ],
                "subject_order": "ilk-turkce,ilk-matematik,ilk-fen,ilk-sosyal,ilk-din,ilk-ingilizce",
                "question_ids": "pe_tr_keep\npe_ing_drop",
                "include_front_cover": "1",
                "include_back_cover": "1",
                "include_optical": "1",
                "include_optical_logo": "1",
                "auto_pack": "1",
            },
        )
        self.assertEqual(saved.status_code, 302)
        exam.refresh_from_db()
        self.assertEqual(
            included_subjects_for_exam(exam),
            ["ilk-turkce", "ilk-matematik", "ilk-fen", "ilk-sosyal", "ilk-din"],
        )
        ids = list(
            PrintExamItem.objects.filter(exam=exam).values_list(
                "question__public_id", flat=True
            )
        )
        self.assertEqual(ids, ["pe_tr_keep"])
        cover_names = [name for name, _n in cover_subject_counts(exam)]
        self.assertNotIn("İngilizce", cover_names)
        edit = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertContains(edit, 'value="ilk-ingilizce"')
        edit_html = edit.content.decode()
        self.assertIn('value="ilk-ingilizce" data-include-subject >', edit_html)
        self.assertNotIn('value="ilk-ingilizce" data-include-subject checked', edit_html)
        self.assertIn("Denemeye eklenmez", edit_html)

    def test_difficulty_mix_is_checked_per_subject(self):
        ensure_ilkokul_curriculum()
        tr_topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        fen_topic = Topic.objects.filter(subject__slug="ilk-fen", is_active=True).first()
        qt = _question(tr_topic, "pe_tr_mix", "Türkçe orta", "A")
        qf = _question(fen_topic, "pe_fen_mix", "Fen kolay", "B")
        qt.difficulty = Question.DIFFICULTY_MEDIUM
        qf.difficulty = Question.DIFFICULTY_EASY
        qt.save(update_fields=["difficulty"])
        qf.save(update_fields=["difficulty"])
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Ders dağılımı",
            grade=4,
        )
        blocked = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "question_ids": "pe_tr_mix\npe_fen_mix",
            },
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, "Her derste dağılım")
        self.assertContains(blocked, "Fen Bilimleri")
        self.assertEqual(exam.items.count(), 0)

    def test_question_can_be_placed_before_or_after_another(self):
        from content.print_exam.assemble import booklet_public_ids, replace_exam_questions

        q3 = _question(self.topic, "pe_q3", "Soru üç", "C")
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Soru yeri",
            grade=4,
            exam_date=date(2026, 12, 21),
        )
        replace_exam_questions(exam, ["pe_q1", "pe_q2", "pe_q3"])
        before = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"place","booklet_kind":"A","public_id":"pe_q3","target_id":"pe_q1","place":"before"}',
            content_type="application/json",
        )
        self.assertEqual(before.status_code, 200)
        self.assertEqual(booklet_public_ids(exam, "A"), ["pe_q3", "pe_q1", "pe_q2"])
        after = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"place","booklet_kind":"A","public_id":"pe_q3","target_id":"pe_q2","place":"after"}',
            content_type="application/json",
        )
        self.assertEqual(after.status_code, 200)
        self.assertEqual(booklet_public_ids(exam, "A"), ["pe_q1", "pe_q2", "pe_q3"])
        self.assertEqual(q3.public_id, "pe_q3")

    def test_pool_shows_subject_exam_usage_percent(self):
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Havuz kullanım",
            grade=4,
            exam_date=date(2026, 12, 21),
        )
        PrintExamItem.objects.create(exam=exam, question=self.q1, number=1)
        res = self.client.get("/panel/fiziki-deneme/soru/")
        self.assertEqual(res.status_code, 200)
        row = next(s for s in res.context["subjects"] if s.id == self.subject.id)
        self.assertEqual(row.question_n, 2)
        self.assertEqual(row.used_n, 1)
        self.assertEqual(row.used_pct, 50)
        self.assertContains(res, "Denemelerde kullanılan sorular")
        self.assertContains(res, "1 / 2 soru · %50")
        self.assertContains(res, "Toplam 2 soru")
        filtered = self.client.get(f"/panel/fiziki-deneme/soru/?subject={self.subject.pk}")
        self.assertContains(filtered, "Toplam 2 soru")
        self.assertContains(filtered, "Soru hazırla")

    def test_subject_question_count_can_differ_from_default(self):
        from content.print_exam.difficulty import target_counts

        ensure_ilkokul_curriculum()
        topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        levels = (
            [Question.DIFFICULTY_EASY] * 3
            + [Question.DIFFICULTY_MEDIUM] * 4
            + [Question.DIFFICULTY_HARD] * 2
        )
        for i, level in enumerate(levels, start=1):
            question = _question(topic, f"pe_kota_{i}", f"Kota sorusu {i}", "A")
            question.difficulty = level
            question.save(update_fields=["difficulty"])
        form = self.client.get("/panel/fiziki-deneme/yeni/")
        self.assertEqual(form.status_code, 200)
        self.assertContains(form, 'name="subject_count_ilk-turkce"')
        self.assertContains(form, 'value="15"')
        filled = self.client.post(
            "/panel/fiziki-deneme/yeni/",
            {
                "action": "autofill_all",
                "title": "Kota denemesi",
                "grade": "4",
                "duration_minutes": "90",
                "print_options_present": "1",
                "included_subjects_present": "1",
                "include_subject": ["ilk-turkce"],
                "subject_order": "ilk-turkce,ilk-matematik,ilk-fen,ilk-sosyal,ilk-din,ilk-ingilizce",
                "subject_counts_present": "1",
                "subject_count_ilk-turkce": "6",
                "subject_count_ilk-matematik": "15",
                "subject_count_ilk-fen": "15",
                "subject_count_ilk-sosyal": "10",
                "subject_count_ilk-din": "5",
                "subject_count_ilk-ingilizce": "5",
                "question_ids": "",
            },
        )
        self.assertEqual(filled.status_code, 302)
        exam = PrintExam.objects.get(title="Kota denemesi")
        items = list(
            PrintExamItem.objects.filter(exam=exam)
            .select_related("question")
            .order_by("number")
        )
        self.assertEqual(len(items), 6)
        self.assertTrue(all(item.question.topic.subject.slug == "ilk-turkce" for item in items))
        want = target_counts(6)
        have = {"easy": 0, "medium": 0, "hard": 0}
        for item in items:
            have[item.question.difficulty] = have.get(item.question.difficulty, 0) + 1
        self.assertEqual(have, want)
        edit = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertContains(edit, 'name="subject_count_ilk-turkce" min="0" max="70" value="6"')

    def test_new_exam_can_skip_questions_used_in_prior_exam(self):
        ensure_ilkokul_curriculum()
        topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        used = _question(topic, "pe_onceki_kullanilan", "Önceki deneme sorusu", "A")
        free = _question(topic, "pe_onceki_serbest", "Serbest soru", "B")
        used.difficulty = Question.DIFFICULTY_MEDIUM
        free.difficulty = Question.DIFFICULTY_MEDIUM
        used.save(update_fields=["difficulty"])
        free.save(update_fields=["difficulty"])
        prior = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Önceki deneme",
            grade=4,
        )
        replace_exam_questions(prior, [used.public_id])
        form = self.client.get("/panel/fiziki-deneme/yeni/")
        self.assertContains(form, "Önceki denemelerde kullanılan sorular")
        self.assertContains(form, "Önceki deneme")
        self.assertContains(form, 'name="exclude_exam"')
        filled = self.client.post(
            "/panel/fiziki-deneme/yeni/",
            {
                "action": "autofill",
                "autofill_subject": "ilk-turkce",
                "title": "Tekrar yok",
                "grade": "4",
                "duration_minutes": "90",
                "print_options_present": "1",
                "included_subjects_present": "1",
                "include_subject": ["ilk-turkce"],
                "subject_order": "ilk-turkce,ilk-matematik,ilk-fen,ilk-sosyal,ilk-din,ilk-ingilizce",
                "subject_counts_present": "1",
                "subject_count_ilk-turkce": "1",
                "subject_count_ilk-matematik": "15",
                "subject_count_ilk-fen": "15",
                "subject_count_ilk-sosyal": "10",
                "subject_count_ilk-din": "5",
                "subject_count_ilk-ingilizce": "5",
                "exclude_exams_present": "1",
                "exclude_exam": [str(prior.pk)],
                "question_ids": "",
            },
        )
        self.assertEqual(filled.status_code, 302)
        exam = PrintExam.objects.get(title="Tekrar yok")
        ids = list(
            PrintExamItem.objects.filter(exam=exam).values_list(
                "question__public_id", flat=True
            )
        )
        self.assertEqual(ids, [free.public_id])
        self.assertEqual(exam.print_options.get("exclude_exam_ids"), [prior.pk])
        saved = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "print_options_present": "1",
                "included_subjects_present": "1",
                "include_subject": ["ilk-turkce"],
                "subject_order": "ilk-turkce,ilk-matematik,ilk-fen,ilk-sosyal,ilk-din,ilk-ingilizce",
                "subject_counts_present": "1",
                "subject_count_ilk-turkce": "1",
                "exclude_exams_present": "1",
                "exclude_exam": [str(prior.pk)],
                "question_ids": used.public_id + "\n" + free.public_id,
            },
        )
        self.assertEqual(saved.status_code, 302)
        kept = list(
            PrintExamItem.objects.filter(exam=exam).values_list(
                "question__public_id", flat=True
            )
        )
        self.assertEqual(kept, [free.public_id])


class PrintExamCurriculumTests(TestCase):
    def test_din_kulturu_seeded_between_sosyal_and_ingilizce(self):
        ensure_ilkokul_curriculum()
        names = list(
            Subject.objects.filter(content_bank=Subject.BANK_ILKOKUL)
            .order_by("sort_order", "name")
            .values_list("name", flat=True)
        )
        self.assertIn("Din Kültürü", names)
        self.assertLess(names.index("Sosyal Bilgiler"), names.index("Din Kültürü"))
        self.assertLess(names.index("Din Kültürü"), names.index("İngilizce"))
        self.assertLess(
            subject_sort_key("ilk-din", "Din Kültürü")[0],
            subject_sort_key("ilk-ingilizce", "İngilizce")[0],
        )


class PrintExamAnswerKeyTests(TestCase):
    def test_parse_compact_and_numbered(self):
        from content.print_exam.answer_key import compact_answer_key, parse_answer_key

        self.assertEqual(parse_answer_key("ABCD", 4), {"1": "A", "2": "B", "3": "C", "4": "D"})
        self.assertEqual(parse_answer_key("1-A 2-C 3-B", 5), {"1": "A", "2": "C", "3": "B"})
        self.assertEqual(parse_answer_key("AB-D", 4), {"1": "A", "2": "B", "4": "D"})
        self.assertEqual(compact_answer_key({"1": "A", "3": "C"}, 3), "A-C")

    def test_embedded_jpeg_from_pdf(self):
        from content.print_exam.pdf_pages import extract_embedded_images, looks_like_pdf

        buf = BytesIO()
        Image.new("RGB", (220, 220), "white").save(buf, format="JPEG", quality=90)
        jpeg = buf.getvalue()
        pdf = b"%PDF-1.4\n" + jpeg + b"\n%%EOF"
        self.assertTrue(looks_like_pdf(pdf))
        pages = extract_embedded_images(pdf)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0][0], "image/jpeg")

    def test_parse_extracted_questions_ignores_cover(self):
        from content.print_exam.pdf_ingest import parse_extracted_questions

        raw = '{"sorular":[{"ders":"Matematik","konu":"Kesirlerle işlemler","soru_metni":"3/4 + 1/4 kaçtır?","A":"1","B":"1/2","C":"1","D":"2","E":"0","dogru":""}]}'
        rows = parse_extracted_questions(raw)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ders"], "Matematik")
        self.assertEqual(rows[0]["dogru"], "")

    def test_pdf_scan_uses_subject_not_default_turkce(self):
        from content.print_exam.pdf_ingest import (
            match_ilkokul_topic,
            resolve_scan_fields,
        )

        ensure_ilkokul_curriculum()
        default = Topic.objects.get(slug="ilk-tr-sozcuk-anlam")
        math = match_ilkokul_topic("Matematik", "Kesirler", default)
        self.assertEqual(math.subject.name, "Matematik")
        self.assertIn("Kesir", math.name)
        ders, konu = resolve_scan_fields(
            {"ders": "", "konu": "", "stem": "Verilen kesirlerden hangisi 1/2’ye eşittir?"},
            "Matematik",
            "Kesirler",
        )
        self.assertEqual(ders, "Matematik")
        self.assertEqual(konu, "Kesirler")
        inferred = match_ilkokul_topic(
            "",
            "",
            default,
            stem="3/4 ile 1/4 kesirlerinin toplamı kaçtır?",
        )
        self.assertEqual(inferred.subject.name, "Matematik")


class PrintExamKeyAndBulkTests(TestCase):
    def setUp(self):
        self.subject = Subject.objects.create(
            slug="turkce",
            name="Türkçe",
            content_bank=Subject.BANK_ILKOKUL,
        )
        self.topic = Topic.objects.create(
            subject=self.subject, slug="okuma", name="Okuma"
        )
        self.q1 = _question(self.topic, "pe_q1", "Soru bir", "A")
        self.q2 = _question(self.topic, "pe_q2", "Soru iki", "B")
        self.staff = User.objects.create_user(
            "admin", "a@x.com", "x", is_staff=True, is_active=True
        )
        self.client = Client()
        self.client.force_login(self.staff)
        self.exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title="Anahtar",
            grade=4,
            is_published=True,
        )
        replace_exam_questions(self.exam, ["pe_q1", "pe_q2"])

    def test_answer_key_overrides_question_correct(self):
        report = grade_print_exam(self.exam, {"1": "B", "2": "B"})
        self.assertEqual(report["correct"], 1)
        self.exam.answer_key = {"1": "B", "2": "B"}
        self.exam.save(update_fields=["answer_key"])
        keyed = grade_print_exam(self.exam, {"1": "B", "2": "B"})
        self.assertEqual(keyed["correct"], 2)

    def test_panel_saves_key_and_bulk_reads_form(self):
        post = self.client.post(
            f"/panel/fiziki-deneme/{self.exam.pk}/anahtar/",
            {"answer_key_text": "BA"},
        )
        self.assertEqual(post.status_code, 302)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.answer_key.get("1"), "B")
        self.assertEqual(self.exam.answer_key.get("2"), "A")
        png = BytesIO()
        render_canonical_form_png(
            question_count=2, filled={1: "B", 2: "A"}, student_no="0007"
        ).save(png, format="PNG")
        upload = SimpleUploadedFile("f1.png", png.getvalue(), content_type="image/png")
        bulk = self.client.post(
            f"/panel/fiziki-deneme/{self.exam.pk}/toplu-oku/",
            {"form_photos": upload},
        )
        self.assertEqual(bulk.status_code, 302)
        scan = PrintExamScan.objects.get(exam=self.exam)
        self.assertEqual(scan.answers.get("1"), "B")
        self.assertEqual(scan.topic_report.get("correct"), 2)

    def test_pdf_ingest_mocked(self):
        from unittest.mock import patch

        created = [_question(self.topic, "ilk_pdf1", "Kırılmış soru metni burada", "C")]
        with patch(
            "content.print_exam.ingest_views.gemini_configured", return_value=True
        ), patch(
            "content.print_exam.ingest_views.ingest_upload", return_value=created
        ):
            upload = SimpleUploadedFile(
                "kitap.pdf", b"%PDF-1.4 test", content_type="application/pdf"
            )
            resp = self.client.post(
                "/panel/fiziki-deneme/soru/pdf/",
                {"booklet": upload, "topic_id": str(self.topic.pk)},
            )
        self.assertEqual(resp.status_code, 302)


class PrintExamDemoSeedTests(TestCase):
    def test_five_questions_per_ilkokul_subject(self):
        from collections import Counter

        from content.print_exam.demo import seed_ilkokul_print_demo

        exam = seed_ilkokul_print_demo()
        self.assertEqual(exam.question_count, 65)
        names = Counter(
            PrintExamItem.objects.filter(exam=exam).values_list(
                "question__topic__subject__name", flat=True
            )
        )
        expected = {
            "Türkçe": 15,
            "Matematik": 15,
            "Fen Bilimleri": 15,
            "Sosyal Bilgiler": 10,
            "Din Kültürü": 5,
            "İngilizce": 5,
        }
        for ders, n in expected.items():
            self.assertEqual(names[ders], n, ders)
        self.assertEqual(len(exam.answer_key), 65)
        client = Client()
        User.objects.create_superuser("demo", "d@x.y", "demo")
        client.login(username="demo", password="demo")
        book = client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(book, "q-sheet-head")
        self.assertContains(book, "booklet-cols")
        self.assertContains(book, "q-num")
        self.assertContains(book, "Diğer Sayfaya Geçiniz")
        self.assertContains(book, "TÜRKÇE TESTİ")
        self.assertContains(book, "MATEMATİK TESTİ")
        self.assertContains(book, "is-row")
        html = book.content.decode()
        turkce_page = html.split("TÜRKÇE TESTİ", 1)[1].split("MATEMATİK TESTİ", 1)[0]
        self.assertIn("Güneş doğunca kuşlar öter", turkce_page)
        self.assertNotIn("36 + 27", turkce_page)
        self.assertIn('class="q-num">1.', turkce_page)
        mat_page = html.split("MATEMATİK TESTİ", 1)[1].split("FEN BİLİMLERİ TESTİ", 1)[0]
        self.assertIn('class="q-num">1.', mat_page)
        self.assertNotIn('class="q-num">16.', mat_page)
        ing_page = html.split("İNGİLİZCE TESTİ", 1)[1].split("TEST BİTTİ", 1)[0]
        self.assertIn('class="q-num">1.', ing_page)
        self.assertNotIn('class="q-num">61.', ing_page)
        self.assertContains(book, "Güneş doğunca kuşlar öter")
        self.assertNotContains(book, "E)")


class PrintExamSheetTests(TestCase):
    def test_booklet_has_no_filler_pages(self):
        from content.print_exam.sheets import booklet_sheet_plan

        pages, blanks, total = booklet_sheet_plan([object()] * 9)
        self.assertEqual(len(pages), 2)
        self.assertEqual(blanks, 0)
        self.assertEqual(total, len(pages) + 3)

    def test_each_subject_starts_on_new_page(self):
        from content.print_exam.sheets import chunk_question_sheets

        rows = (
            [{"subject": "Türkçe", "number": n} for n in range(1, 6)]
            + [{"subject": "Matematik", "number": n} for n in range(6, 11)]
            + [{"subject": "Fen Bilimleri", "number": n} for n in range(11, 16)]
        )
        pages = chunk_question_sheets(rows)
        self.assertEqual(len(pages), 3)
        for page in pages:
            subjects = {row["subject"] for row in page}
            self.assertEqual(len(subjects), 1)
        self.assertEqual(pages[0][0]["subject"], "Türkçe")
        self.assertEqual(pages[1][0]["subject"], "Matematik")
        self.assertEqual(pages[2][0]["subject"], "Fen Bilimleri")

    def test_subject_start_and_continuation_headers(self):
        from content.print_exam.sheets import decorate_question_pages

        pages = [
            [
                {"subject": "Türkçe", "number": 1},
                {"subject": "Türkçe", "number": 2},
            ],
            [
                {"subject": "Türkçe", "number": 3},
                {"subject": "Matematik", "number": 4},
            ],
            [{"subject": "Matematik", "number": 5}],
        ]
        decorated = decorate_question_pages(pages)
        self.assertTrue(decorated[0]["is_start"])
        self.assertEqual(decorated[0]["banner"], "TÜRKÇE TESTİ")
        self.assertFalse(decorated[1]["is_start"])
        self.assertEqual(decorated[1]["banner"], "TÜRKÇE TESTİ")
        self.assertFalse(decorated[2]["is_start"])
        self.assertEqual(decorated[2]["banner"], "MATEMATİK TESTİ")

    def test_option_layout_short_row_long_grid(self):
        from content.print_exam.booklet import option_layout

        self.assertEqual(option_layout(["Güneş", "doğunca", "kuşlar", "öter"]), "row")
        self.assertEqual(
            option_layout(["büyük – iri", "sıcak – soğuk", "ev – yurt", "güzel – hoş"]),
            "grid",
        )
        self.assertEqual(option_layout(["53", "63", "73", "62"]), "row")
        self.assertEqual(
            option_layout(
                [
                    r"$\dfrac{1}{6}$",
                    r"$\dfrac{2}{6}$",
                    r"$\dfrac{3}{4}$",
                    r"$\dfrac{1}{4}$",
                ]
            ),
            "row",
        )
        self.assertEqual(
            option_layout(
                [
                    "Fatih Sultan Mehmet",
                    "Mustafa Kemal Atatürk",
                    "Kanuni Sultan Süleyman",
                    "Yavuz Sultan Selim",
                ]
            ),
            "grid",
        )

    def test_max_seventy_questions_fit_optical_page(self):
        from content.print_exam.constants import MAX_QUESTIONS, PAGE_H_MM, PAGE_W_MM
        from content.print_exam.omr_form import (
            FID_INSET_MM,
            FID_SIZE_MM,
            GRID_TOP_MM,
            build_bubble_layout,
        )
        from content.print_exam.sheets import booklet_sheet_plan

        self.assertEqual(MAX_QUESTIONS, 70)
        layout = build_bubble_layout(70)
        self.assertEqual(len(layout.centers), 70)
        bottom = PAGE_H_MM - FID_INSET_MM - FID_SIZE_MM
        for opts in layout.centers.values():
            for x, y in opts.values():
                self.assertGreaterEqual(x, 8)
                self.assertLessEqual(x, PAGE_W_MM - 8)
                self.assertGreaterEqual(y, GRID_TOP_MM)
                self.assertLessEqual(y, bottom)
        grouped = build_bubble_layout(
            70,
            [("Türkçe", list(range(1, 26))), ("Matematik", list(range(26, 71)))],
        )
        self.assertEqual(len(grouped.centers), 70)
        pages, blanks, total = booklet_sheet_plan([object()] * 70)
        self.assertEqual(len(pages), 9)
        self.assertEqual(blanks, 0)
        self.assertEqual(total, 12)

    def test_din_and_english_have_separate_optical_columns(self):
        from content.print_exam.omr_form import (
            RIGHT_TIMING_X,
            build_bubble_layout,
            optical_form_svg,
        )

        groups = [
            ("Türkçe", list(range(1, 16))),
            ("Matematik", list(range(16, 31))),
            ("Fen Bilimleri", list(range(31, 46))),
            ("Sosyal Bilgiler", list(range(46, 56))),
            ("Din Kültürü", list(range(56, 61))),
            ("İngilizce", list(range(61, 66))),
        ]
        layout = build_bubble_layout(65, groups)
        self.assertEqual(
            [name for name, _nums in layout.groups],
            [name for name, _nums in groups],
        )
        self.assertEqual(len(layout.headers), 6)
        last_d = layout.centers[61]["D"]
        self.assertGreaterEqual(RIGHT_TIMING_X - (last_d[0] + layout.radius), 2.8)
        svg = optical_form_svg(
            question_count=65,
            qr_url="http://127.0.0.1:8000/optik/sepcols01/",
            title="4. Sınıf Deneme Sınavı",
            groups=groups,
        )
        self.assertIn("DİN KÜLTÜRÜ", svg)
        self.assertIn("İNGİLİZCE", svg)
        self.assertNotIn("DİN / İNGİLİZCE", svg)
        filled = {n: "B" for n in range(1, 66)}
        image = render_canonical_form_png(
            question_count=65, filled=filled, groups=groups
        )
        read = read_optical_form(image, question_count=65, groups=groups)
        self.assertEqual(read["answers"].get("56"), "B")
        self.assertEqual(read["answers"].get("61"), "B")

    def test_autofill_and_separate_answer_key_pages(self):
        from content.print_exam.assemble import autofill_question_ids, replace_questions_preserving_key
        from content.print_exam.bank import ensure_ilkokul_curriculum

        ensure_ilkokul_curriculum()
        turkce = Subject.objects.get(slug="ilk-turkce")
        topic = turkce.topics.first()
        for i in range(3):
            _question(topic, f"fill_tr_{i}", f"Dolgu sorusu {i}", "B")
        exam = PrintExam.objects.create(
            public_token="autofilltok1",
            title="Doldur",
            grade=4,
        )
        ids = autofill_question_ids(exam, "ilk-turkce")
        self.assertGreaterEqual(len(ids), 3)
        replace_questions_preserving_key(exam, ids)
        self.assertEqual(exam.items.count(), len(ids))
        client = Client()
        User.objects.create_superuser("fill", "f@x.y", "fill")
        client.login(username="fill", password="fill")
        book = client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertNotContains(book, "Cevap anahtarı ·")
        exam.print_options = {"include_answer_key": True, "include_solutions": True}
        exam.save(update_fields=["print_options"])
        keyed = client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(keyed, "Cevap anahtarı ·")
        self.assertContains(keyed, "öğrenci kitapçığına eklenmez")
        html = keyed.content.decode()
        question_html = html.split('class="sheet pe-extra"', 1)[0]
        self.assertNotIn("Cevap anahtarı ·", question_html)

    def test_ab_booklets_keep_same_questions_different_order(self):
        from content.print_exam.assemble import (
            booklet_public_ids,
            replace_questions_preserving_key,
        )
        from content.print_exam.bank import ensure_ilkokul_curriculum
        from content.print_exam.booklet import booklet_questions
        from content.print_exam.grading import grade_print_exam

        ensure_ilkokul_curriculum()
        turkce = Subject.objects.get(slug="ilk-turkce")
        topic = turkce.topics.first()
        ids = []
        letters = ["A", "B", "C", "D", "A"]
        for i, letter in enumerate(letters):
            q = _question(topic, f"abkit_{i}", f"AB sorusu {i}", letter)
            ids.append(q.public_id)
        exam = PrintExam.objects.create(
            public_token="abbooklet1",
            title="AB kitapçık",
            grade=4,
            print_options={"make_ab_booklets": True},
        )
        replace_questions_preserving_key(exam, ids)
        a_ids = booklet_public_ids(exam, "A")
        b_ids = booklet_public_ids(exam, "B")
        self.assertEqual(a_ids, ids)
        self.assertEqual(sorted(b_ids), sorted(ids))
        self.assertNotEqual(b_ids, a_ids)
        self.assertEqual(booklet_public_ids(exam, "B"), b_ids)
        stored = list(
            PrintExamItem.objects.filter(exam=exam)
            .order_by("number")
            .values_list("question__public_id", flat=True)
        )
        self.assertEqual(stored, ids)
        a_rows = booklet_questions(exam, "A")
        b_rows = booklet_questions(exam, "B")
        self.assertEqual([r["question"].public_id for r in a_rows], a_ids)
        self.assertEqual([r["question"].public_id for r in b_rows], b_ids)
        self.assertEqual(a_rows[0]["display_number"], 1)
        self.assertEqual(b_rows[0]["display_number"], 1)
        b_answers = {
            str(i): row["question"].correct_option for i, row in enumerate(b_rows, start=1)
        }
        report = grade_print_exam(exam, b_answers, booklet_kind="B")
        self.assertEqual(report["correct"], 5)
        self.assertEqual(report["booklet_kind"], "B")
        client = Client()
        User.objects.create_superuser("abkit", "a@x.y", "abkit")
        client.login(username="abkit", password="abkit")
        a_book = client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        b_book = client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/?kitapcik=B")
        self.assertContains(a_book, "kitapçık A")
        self.assertContains(b_book, "kitapçık B")
        self.assertContains(a_book, f"/panel/fiziki-deneme/{exam.pk}/kapak/?kitapcik=A")
        self.assertContains(b_book, f"/panel/fiziki-deneme/{exam.pk}/kapak/?kitapcik=B")
        a_cover = client.get(f"/panel/fiziki-deneme/{exam.pk}/kapak/?kitapcik=A")
        b_cover = client.get(f"/panel/fiziki-deneme/{exam.pk}/kapak/?kitapcik=B")
        self.assertEqual(a_cover.status_code, 200)
        self.assertEqual(b_cover.status_code, 200)
        self.assertNotEqual(a_cover.content, b_cover.content)
        self.assertNotContains(a_book, "pe-kind-badge")
        self.assertNotContains(b_book, "pe-kind-badge")
        self.assertEqual(a_cover["Content-Type"], "image/jpeg")
        self.assertContains(a_book, a_rows[0]["question"].stem)
        self.assertContains(b_book, b_rows[0]["question"].stem)

    def test_cover_art_keeps_original_bytes(self):
        from io import BytesIO

        from PIL import Image

        from content.print_exam.cover_art import (
            COVER_ART_PATH,
            render_cover_image,
            subject_count_lines,
        )

        class _ArtExam:
            question_count = 60
            duration_minutes = 90

        payload, content_type = render_cover_image(_ArtExam(), "A")
        self.assertEqual(content_type, "image/jpeg")
        self.assertNotEqual(payload, COVER_ART_PATH.read_bytes())
        self.assertEqual(
            subject_count_lines(_ArtExam()),
            (
                "Türkçe (0) · Matematik (0) · Fen Bilimleri (0) · Sosyal Bilgiler (0)",
                "Din Kültürü ve Ahlak Bilgisi (0) · İngilizce (0)",
            ),
        )
        original = Image.open(COVER_ART_PATH).convert("RGB")
        rendered_raw = Image.open(BytesIO(payload))
        self.assertEqual(rendered_raw.size, (2480, 3508))
        self.assertEqual(tuple(round(v) for v in rendered_raw.info.get("dpi", (0, 0))), (300, 300))
        rendered = rendered_raw.convert("RGB").resize(original.size, Image.Resampling.LANCZOS)

        def dark_student_right(image):
            px = image.load()
            return sum(
                1
                for y in range(1077, 1095)
                for x in range(580, 640)
                if px[x, y][0] < 80
            )

        self.assertLess(dark_student_right(rendered), 10)

        def logo_navy(image):
            px = image.load()
            return sum(
                1
                for y in range(8, 30)
                for x in range(345, 500)
                if px[x, y][2] > px[x, y][0] and px[x, y][0] < 80
            )

        self.assertGreater(logo_navy(rendered), 40)
        changed, _ = render_cover_image(_ArtExam(), "B")
        self.assertNotEqual(changed, payload)

    def test_back_cover_drops_round_logo_and_raises_banner(self):
        from io import BytesIO

        from PIL import Image

        from content.print_exam.cover_art import BACK_ART_PATH, render_back_image

        class _GradeExam:
            grade = 4

        payload, content_type = render_back_image(_GradeExam())
        self.assertEqual(content_type, "image/jpeg")
        original = Image.open(BACK_ART_PATH).convert("RGB")
        rendered_raw = Image.open(BytesIO(payload))
        self.assertEqual(rendered_raw.size, (2480, 3508))
        self.assertEqual(tuple(round(v) for v in rendered_raw.info.get("dpi", (0, 0))), (300, 300))
        rendered = rendered_raw.convert("RGB").resize(original.size, Image.Resampling.LANCZOS)

        def seal_pixels(image):
            px = image.load()
            return sum(
                1
                for y in range(56, 76)
                for x in range(390, 480)
                if px[x, y][0] < 240 or px[x, y][1] < 230
            )

        def banner_letters(image, top):
            px = image.load()
            return sum(
                1
                for y in range(top, top + 12)
                for x in range(280, 580)
                if px[x, y][0] > 220 and px[x, y][1] > 220 and px[x, y][2] > 220
            )

        self.assertGreater(seal_pixels(original), 40)
        self.assertLess(seal_pixels(rendered), 8)
        self.assertGreater(banner_letters(original, 145), 200)
        self.assertLess(banner_letters(rendered, 145), 20)
        self.assertGreater(banner_letters(rendered, 109), 200)
        badge = rendered.load()
        self.assertGreater(badge[790, 110][0], 180)
        grade_ink = sum(
            1
            for y in range(14, 48)
            for x in range(380, 490)
            if badge[x, y][2] > badge[x, y][0] and badge[x, y][0] < 90
        )
        self.assertGreater(grade_ink, 20)
        other, _ = render_back_image(type("G", (), {"grade": 3})())
        self.assertNotEqual(other, payload)

    def test_course_covers_replace_default_art(self):
        staff = User.objects.create_user(
            "kurskapak", "k@x.y", "kurskapak", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        exam = PrintExam.objects.create(
            public_token="kurskapak01",
            title="Kurs deneme",
            grade=4,
        )
        form = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/")
        self.assertContains(form, "Kurs ön kapağı")
        self.assertContains(form, "Kurs arka kapağı")

        def jpeg_upload(name, color):
            buf = BytesIO()
            Image.new("RGB", (40, 56), color).save(buf, format="JPEG")
            return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")

        saved = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "front_cover_image": jpeg_upload("kurs-on.jpg", (20, 80, 140)),
                "back_cover_image": jpeg_upload("kurs-arka.jpg", (140, 40, 40)),
            },
        )
        self.assertEqual(saved.status_code, 302)
        exam.refresh_from_db()
        self.assertTrue(exam.front_cover_image)
        self.assertTrue(exam.back_cover_image)
        cover = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/kapak/")
        self.assertEqual(cover.status_code, 200)
        uploaded = Image.open(exam.front_cover_image).convert("RGB")
        served = Image.open(BytesIO(cover.content)).convert("RGB")
        self.assertEqual(served.size, uploaded.size)
        self.assertEqual(served.getpixel((5, 5)), uploaded.getpixel((5, 5)))
        book = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(book, exam.back_cover_image.url)
        self.assertNotContains(book, f"/panel/fiziki-deneme/{exam.pk}/arka-kapak/")
        self.assertContains(book, "pe-back-qr-live")

        cleared = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/",
            {
                "action": "save",
                "title": exam.title,
                "grade": "4",
                "duration_minutes": "90",
                "clear_front_cover_image": "1",
                "clear_back_cover_image": "1",
            },
        )
        self.assertEqual(cleared.status_code, 302)
        exam.refresh_from_db()
        self.assertFalse(exam.front_cover_image)
        self.assertFalse(exam.back_cover_image)
        restored = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(restored, f"/panel/fiziki-deneme/{exam.pk}/arka-kapak/")

    def test_question_form_has_rich_format_toolbar_and_preserves_markup(self):
        from content.print_exam.bank import ensure_ilkokul_curriculum

        staff = User.objects.create_user(
            "zenginbicim", "z@x.y", "zenginbicim", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL,
        ).select_related("subject").first()
        self.assertIsNotNone(topic)
        add_res = self.client.get("/panel/fiziki-deneme/soru/yeni/")
        self.assertEqual(add_res.status_code, 200)
        self.assertContains(add_res, "panel/rich-format.js")
        self.assertContains(add_res, "panel/print-exam-question-preview.js")
        self.assertContains(add_res, "Baskı önizleme")
        self.assertContains(add_res, "/panel/fiziki-deneme/soru/yeni/baski/")
        draft_print = self.client.get("/panel/fiziki-deneme/soru/yeni/baski/")
        self.assertEqual(draft_print.status_code, 200)
        self.assertEqual(draft_print["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(draft_print, 'class="q-main"')
        self.assertContains(draft_print, 'class="q-options')
        self.assertContains(add_res, "KPSS_NORMALIZE_PASTE_URL")
        self.assertContains(add_res, '<textarea class="js-rich" name="stem"')
        self.assertContains(add_res, '<input class="js-rich" type="text" name="option_a"')
        self.assertContains(add_res, '<textarea class="js-rich" name="solution"')

        stem = "**Kalın** *italik* __altı__ {red}kırmızı{/red} {green}yeşil{/green} {blue}mavi{/blue}"
        opt_a = "{blue}Mavi şık{/blue}"
        solution = "Çözümde **{green}doğru{/green}** *adım*."
        post_res = self.client.post(
            "/panel/fiziki-deneme/soru/yeni/",
            {
                "subject_id": str(topic.subject_id),
                "topic_id": str(topic.id),
                "difficulty": "medium",
                "stem": stem,
                "option_a": opt_a,
                "option_b": "B şıkkı",
                "option_c": "C şıkkı",
                "option_d": "D şıkkı",
                "correct_option": "A",
                "solution": solution,
                "is_published": "1",
            },
        )
        self.assertEqual(post_res.status_code, 302)
        q = Question.objects.order_by("-id").first()
        self.assertEqual(q.stem, stem)
        self.assertEqual(q.option_a, opt_a)
        self.assertEqual(q.solution, solution)

        print_res = self.client.get(f"/panel/fiziki-deneme/soru/{q.id}/baski/")
        self.assertEqual(print_res.status_code, 200)
        self.assertContains(print_res, "{red}kırmızı{/red}")
        self.assertContains(print_res, "{blue}Mavi şık{/blue}")
        self.assertContains(print_res, 'class="q-sol-preview"')
        self.assertContains(print_res, "**{green}doğru{/green}**")

        exam = PrintExam.objects.create(
            title="Biçim Testi",
            grade=4,
            print_options={"include_solutions": True},
        )
        PrintExamItem.objects.create(exam=exam, question=q, number=1)
        book_res = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertEqual(book_res.status_code, 200)
        self.assertContains(book_res, 'class="pe-sol-text" data-math')
        self.assertContains(book_res, "**{green}doğru{/green}**")

    def test_question_image_box_position_and_delete(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from content.print_exam.bank import ensure_ilkokul_curriculum

        staff = User.objects.create_user(
            "gorselduzen", "g@x.y", "gorselduzen", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL,
        ).select_related("subject").first()
        buf = BytesIO()
        Image.new("RGB", (60, 40), (20, 90, 180)).save(buf, format="PNG")
        upload = SimpleUploadedFile("soru.png", buf.getvalue(), content_type="image/png")

        q = Question.objects.create(
            public_id="ilk_qimg_test1",
            topic=topic,
            stem="Görselli soru metni",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            correct_option="A",
            image=upload,
            is_published=True,
        )
        exam = PrintExam.objects.create(title="Görsel Testi", grade=4)
        PrintExamItem.objects.create(exam=exam, question=q, number=1)

        box_res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"image_box","booklet_kind":"A","public_id":"ilk_qimg_test1","w_mm":42.5,"x_mm":-6,"y_mm":4}',
            content_type="application/json",
        )
        self.assertEqual(box_res.status_code, 200)
        self.assertEqual(box_res.json()["box"], {"w_mm": 42.5, "x_mm": -6.0, "y_mm": 4.0})

        pos_res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"image_pos","booklet_kind":"A","public_id":"ilk_qimg_test1","position":"above"}',
            content_type="application/json",
        )
        self.assertEqual(pos_res.status_code, 200)
        self.assertEqual(pos_res.json()["position"], "above")
        q.refresh_from_db()
        self.assertEqual(q.stem_image_position, "above")

        side_res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"image_side","booklet_kind":"A","public_id":"ilk_qimg_test1","side":"right"}',
            content_type="application/json",
        )
        self.assertEqual(side_res.status_code, 200)
        self.assertEqual(side_res.json()["side"], "right")
        q.refresh_from_db()
        self.assertEqual(q.image_layout.get("side"), "right")

        book_res = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertEqual(book_res.status_code, 200)
        self.assertContains(book_res, "panel/print-exam-qimage.js")
        self.assertContains(book_res, "--q-img-w:42.5mm;")
        self.assertContains(book_res, "--q-img-x:-6.0mm;")
        self.assertContains(book_res, "--q-img-y:4.0mm;")
        self.assertContains(book_res, 'data-image-side="right"')
        self.assertContains(book_res, 'class="q-side is-right"')

        reset_res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"image_box","booklet_kind":"A","public_id":"ilk_qimg_test1","reset":true}',
            content_type="application/json",
        )
        self.assertEqual(reset_res.status_code, 200)
        self.assertIsNone(reset_res.json()["box"])

        del_res = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.id}/gorsel/",
            {"field": "image", "clear": "1"},
        )
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.json()["deleted"])
        q.refresh_from_db()
        self.assertFalse(bool(q.image))

        text_res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data='{"action":"image_text","booklet_kind":"A","public_id":"ilk_qimg_test1","stem":"Aşağıdaki afişi inceleyiniz.","stem_below":"**Ana düşünce hangisidir?**"}',
            content_type="application/json",
        )
        self.assertEqual(text_res.status_code, 200)
        q.refresh_from_db()
        self.assertEqual(q.stem, "Aşağıdaki afişi inceleyiniz.")
        self.assertEqual(q.stem_below, "**Ana düşünce hangisidir?**")
        book_text = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertContains(book_text, "Aşağıdaki afişi inceleyiniz.")
        self.assertContains(book_text, "**Ana düşünce hangisidir?**")
        print_one = self.client.get(f"/panel/fiziki-deneme/soru/{q.id}/baski/")
        self.assertContains(print_one, "Aşağıdaki afişi inceleyiniz.")
        self.assertContains(print_one, "**Ana düşünce hangisidir?**")

    def test_auto_pack_reorders_within_subject_and_preserves_answer_key(self):
        from content.print_exam.bank import ensure_ilkokul_curriculum

        staff = User.objects.create_user(
            "otopack", "p@x.y", "otopack", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        tr_topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL,
            subject__slug="ilk-turkce",
        ).first()
        mat_topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL,
            subject__slug="ilk-matematik",
        ).first()
        self.assertIsNotNone(tr_topic)
        self.assertIsNotNone(mat_topic)

        letters = ["A", "B", "C", "D", "A"]
        tr_qs = []
        for idx, letter in enumerate(letters, start=1):
            tr_qs.append(
                Question.objects.create(
                    public_id=f"ilk_pack_tr_{idx}",
                    topic=tr_topic,
                    stem=f"Türkçe soru {idx}",
                    option_a="A",
                    option_b="B",
                    option_c="C",
                    option_d="D",
                    correct_option=letter,
                    is_published=True,
                )
            )
        mat_q = Question.objects.create(
            public_id="ilk_pack_mat_1",
            topic=mat_topic,
            stem="Matematik soru 1",
            option_a="1",
            option_b="2",
            option_c="3",
            option_d="4",
            correct_option="D",
            is_published=True,
        )
        exam = PrintExam.objects.create(title="Tasarruf Testi", grade=4)
        all_qs = tr_qs + [mat_q]
        for n, q in enumerate(all_qs, start=1):
            PrintExamItem.objects.create(exam=exam, question=q, number=n)
        exam.answer_key = {str(n): q.correct_option for n, q in enumerate(all_qs, start=1)}
        exam.save(update_fields=["answer_key"])

        # Özgün sıra [264, 496, 264, 418, 255] -> 3 sütun (2 sayfa); yeniden sıralanınca 2 sütun (1 sayfa).
        heights = {
            "ilk_pack_tr_1": 264,
            "ilk_pack_tr_2": 496,
            "ilk_pack_tr_3": 264,
            "ilk_pack_tr_4": 418,
            "ilk_pack_tr_5": 255,
            "ilk_pack_mat_1": 240,
        }
        import json

        res = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data=json.dumps(
                {
                    "action": "auto_pack",
                    "booklet_kind": "A",
                    "heights": heights,
                    "col_height": 967,
                    "gap": 23,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["changed"])

        exam.refresh_from_db()
        new_items = list(
            PrintExamItem.objects.filter(exam=exam)
            .select_related("question__topic__subject")
            .order_by("number")
        )
        # Ders sınırı korunur: ilk 5 Türkçe, son 1 Matematik.
        self.assertEqual(
            [it.question.topic.subject.slug for it in new_items],
            ["ilk-turkce"] * 5 + ["ilk-matematik"],
        )
        # Cevap anahtarı her sorunun kendi doğru şıkkıyla birebir eşleşir.
        for it in new_items:
            self.assertEqual(
                exam.answer_key.get(str(it.number)),
                it.question.correct_option,
            )

        # İkinci çağrıda zaten en az sütunda olduğu için tekrar değişmez.
        res2 = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data=json.dumps(
                {
                    "action": "auto_pack",
                    "booklet_kind": "A",
                    "heights": heights,
                    "col_height": 967,
                    "gap": 23,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertFalse(res2.json()["changed"])

    def test_auto_pack_scores_full_page_question(self):
        from content.print_exam.pack import _score_order

        def units(*hs):
            return [{"ids": [str(i)], "height": h} for i, h in enumerate(hs)]

        # Tam sayfa soru iki sütun kaplar ve yeni sayfadan başlar.
        self.assertEqual(_score_order(units(1800, 800, 800), 900, 20)[:2], (2, 4))
        self.assertEqual(_score_order(units(800, 1800, 800), 900, 20)[:2], (3, 5))

    def test_table_option_question_renders_in_booklet_and_form(self):
        from content.print_exam.bank import ensure_ilkokul_curriculum

        staff = User.objects.create_user(
            "tabloform", "t@x.y", "tabloform", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        tr_topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL,
            subject__slug="ilk-turkce",
        ).first()
        self.assertIsNotNone(tr_topic)

        res = self.client.post(
            "/panel/fiziki-deneme/soru/yeni/",
            {
                "subject_id": str(tr_topic.subject_id),
                "topic_id": str(tr_topic.id),
                "difficulty": "medium",
                "stem": 'Aşağıdakilerin hangisinde "düşmek" kelimesinin anlamı yanlış verilmiştir?',
                "stem_below": "",
                "option_table": "dual",
                "table_header_1": "Cümle",
                "table_header_2": "Anlam",
                "option_a": "Bozulan haberleşme uydusu, Atlas Okyanusu'na düştü. | Devrilmek, yere serilmek",
                "option_b": "Ona mirastan bir ev, bir de tarla düşmüştü. | Bir bölüşme sonunda payına ayrılmak",
                "option_c": "Yılın ilk karı hep Aladağ'ın doruklarına düşer. | Yağmak",
                "option_d": "Siz, bu sıralar çocuğun üzerine çok düştünüz. | Aşırı ilgi ve sevgi göstermek",
                "correct_option": "A",
                "is_published": "1",
            },
        )
        self.assertEqual(res.status_code, 302)
        q = Question.objects.order_by("-id").first()
        self.assertEqual(q.option_table, Question.OPTION_TABLE_DUAL)
        self.assertIn("<!--optcols:Cümle|Anlam-->", q.stem)

        edit_res = self.client.get(f"/panel/fiziki-deneme/soru/{q.id}/")
        self.assertEqual(edit_res.status_code, 200)
        self.assertContains(edit_res, 'value="Cümle"')
        self.assertContains(edit_res, 'value="Anlam"')
        self.assertNotContains(edit_res, "<!--optcols:Cümle|Anlam-->")

        exam = PrintExam.objects.create(title="Tablo Testi", grade=4)
        PrintExamItem.objects.create(exam=exam, question=q, number=1)
        book_res = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertEqual(book_res.status_code, 200)
        self.assertContains(book_res, 'data-table="dual"')
        self.assertContains(book_res, "is-table")

    def test_covers_and_question_images_auto_300dpi(self):
        from PIL import Image
        from content.print_exam.cover_art import render_back_image, render_cover_image
        from content.print_exam.print_dpi import (
            A4_H_300DPI,
            A4_W_300DPI,
            QUESTION_MIN_LONG_EDGE_PX,
            prepare_question_image_300dpi,
        )

        exam = PrintExam.objects.create(title="300 DPI Deneme", grade=4)
        front_bytes, front_ct = render_cover_image(exam, "A")
        self.assertEqual(front_ct, "image/jpeg")
        with Image.open(BytesIO(front_bytes)) as fim:
            self.assertEqual(fim.size, (A4_W_300DPI, A4_H_300DPI))
            self.assertEqual(tuple(round(v) for v in fim.info.get("dpi", (0, 0))), (300, 300))

        back_bytes, back_ct = render_back_image(exam)
        self.assertEqual(back_ct, "image/jpeg")
        with Image.open(BytesIO(back_bytes)) as bim:
            self.assertEqual(bim.size, (A4_W_300DPI, A4_H_300DPI))
            self.assertEqual(tuple(round(v) for v in bim.info.get("dpi", (0, 0))), (300, 300))

        low = BytesIO()
        Image.new("RGB", (480, 360), (245, 245, 245)).save(low, format="PNG", dpi=(72, 72))
        low.seek(0)
        low.name = "lowres.png"
        upgraded = prepare_question_image_300dpi(low)
        with Image.open(BytesIO(upgraded.read())) as qim:
            self.assertGreaterEqual(max(qim.size), QUESTION_MIN_LONG_EDGE_PX)
            self.assertEqual(tuple(round(v) for v in qim.info.get("dpi", (0, 0))), (300, 300))

        svg = SimpleUploadedFile("shape.svg", b"<svg></svg>", content_type="image/svg+xml")
        self.assertIs(prepare_question_image_300dpi(svg), svg)

    def test_whiten_photo_background_removes_shadow_and_keeps_ink_300dpi(self):
        from PIL import Image, ImageDraw
        from content.print_exam.print_dpi import whiten_photo_background

        # Solu açık, sağı koyu gri gölgeli kâğıt + koyu siyah yazı/çizgi simülasyonu.
        src = Image.new("RGB", (420, 260))
        px = src.load()
        for y in range(260):
            for x in range(420):
                shade = int(220 - (x / 420.0) * 75)  # 220 → 145 düzensiz gölge
                px[x, y] = (shade, shade - 4, shade - 10)
        draw = ImageDraw.Draw(src)
        draw.rectangle((180, 110, 220, 130), fill=(22, 22, 22))

        cleaned = whiten_photo_background(src)
        cpx = cleaned.load()
        # Hem sol aydınlık hem sağ gölgeli kâğıt neredeyse tam beyaza çekilmiş olmalı.
        self.assertGreaterEqual(min(cpx[30, 30]), 248)
        self.assertGreaterEqual(min(cpx[390, 220]), 248)
        # Ortadaki koyu mürekkep çizimi net koyu kalmalı.
        self.assertLessEqual(max(cpx[200, 120]), 55)

        staff = User.objects.create_user(
            "whitenstaff", "w@x.y", "whitenstaff", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        tr_topic = Topic.objects.filter(subject__slug="ilk-turkce", is_active=True).first()
        q = Question.objects.create(
            public_id="ilk_whiten01",
            topic=tr_topic,
            stem="Gölgeli soru",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            is_published=True,
        )
        buf = BytesIO()
        src.save(buf, format="JPEG", quality=90)
        up = SimpleUploadedFile("shadow.jpg", buf.getvalue(), content_type="image/jpeg")
        r1 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {"field": "image", "image": up},
        )
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {"field": "image", "action": "whiten"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["ok"])
        q.refresh_from_db()
        with Image.open(q.image.path) as out_im:
            self.assertEqual(tuple(round(v) for v in out_im.info.get("dpi", (0, 0))), (300, 300))
            ow, oh = out_im.size
            self.assertGreaterEqual(min(out_im.getpixel((ow - 25, oh - 25))), 245)

    def test_kpss_today_questions_excludes_ilkokul(self):
        staff = User.objects.create_user(
            "todaystaff", "t@x.y", "todaystaff", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        ilk_topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL, is_active=True
        ).first()
        kpss_subj = Subject.objects.create(
            slug="tarih-today-test", name="Tarih", content_bank=Subject.BANK_KPSS
        )
        kpss_topic = Topic.objects.create(
            subject=kpss_subj, slug="inkilap-today", name="İnkılap"
        )
        Question.objects.create(
            public_id="ilk_today_hidden",
            topic=ilk_topic,
            stem="İlkokul sorusu görünmemeli",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            is_published=True,
        )
        Question.objects.create(
            public_id="q_kpss_today_visible",
            topic=kpss_topic,
            stem="KPSS sorusu görünmeli",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            is_published=True,
        )
        res = self.client.get("/panel/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "q_kpss_today_visible")
        self.assertNotContains(res, "ilk_today_hidden")

    def test_fen_curriculum_seven_units_subtopics_and_karne(self):
        from content.print_exam.bank import subtopics_for_topic_slug
        from content.print_exam.grading import grade_print_exam
        from content.print_exam.telegram_ingest import place_telegram_question_in_ilkokul

        ensure_ilkokul_curriculum()
        fen = Subject.objects.get(slug="ilk-fen")
        # Eski taslak konular olusturulsa bile ensure_ilkokul_curriculum temizlemeli.
        Topic.objects.get_or_create(
            subject=fen, slug="ilk-fen-madde", defaults={"name": "Maddeyi tanıyalım"}
        )
        Topic.objects.get_or_create(
            subject=fen, slug="ilk-fen-canli", defaults={"name": "Canlılar"}
        )
        Topic.objects.get_or_create(
            subject=fen, slug="ilk-fen-dunya", defaults={"name": "Dünya ve evren"}
        )
        ensure_ilkokul_curriculum()

        fen_topics = list(
            Topic.objects.filter(subject=fen, is_active=True)
            .order_by("sort_order")
            .values_list("slug", "name")
        )
        self.assertEqual(
            fen_topics,
            [
                ("ilk-fen-bilim", "Bilime Yolculuk"),
                ("ilk-fen-besinlerimiz", "Sağlıklı Besleniyorum"),
                ("ilk-fen-yer-kabugu", "Dünya'mızı Keşfedelim"),
                ("ilk-fen-madde-ozellik", "Maddenin Değişimi"),
                ("ilk-fen-kuvvet", "Mıknatısı Keşfediyorum"),
                ("ilk-fen-elektrik", "Elektrik ve Enerji Kaynakları"),
                ("ilk-fen-aydinlatma-ses", "Işığı Tanıyalım"),
                ("ilk-fen-insan-cevre", "Sürdürülebilir Yaşam Alanları"),
            ],
        )
        self.assertEqual(
            subtopics_for_topic_slug("ilk-fen-madde-ozellik"),
            [
                "Maddeyi Niteleyen Özellikler",
                "Kütle ve Hacim Ölçme",
                "Maddenin Katı, Sıvı ve Gaz Hâlleri",
                "Isı Etkisiyle Hal Değişimi",
                "Saf Madde ve Karışımları Ayırma",
            ],
        )

        # Soru formu alt konuyu kaydeder ve karne alt konu + unite bazli analiz uretir.
        staff = User.objects.create_user(
            "fenstaff", "f@x.y", "fenstaff", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        madde_topic = Topic.objects.get(slug="ilk-fen-madde-ozellik")
        res = self.client.post(
            "/panel/fiziki-deneme/soru/yeni/",
            {
                "subject_id": str(fen.id),
                "topic_id": str(madde_topic.id),
                "subtopic": "Saf Madde ve Karışımları Ayırma",
                "difficulty": "medium",
                "stem": "Kum ile su karışımını ayırmak için hangi yöntem kullanılır?",
                "option_a": "Süzme",
                "option_b": "Eleme",
                "option_c": "Mıknatıs",
                "option_d": "Buharlaştırma",
                "correct_option": "A",
            },
        )
        self.assertEqual(res.status_code, 302)
        q = Question.objects.get(stem__startswith="Kum ile su karışımını")
        self.assertEqual(q.subtopic, "Saf Madde ve Karışımları Ayırma")

        exam = PrintExam.objects.create(title="Fen Karne Test", is_published=True)
        PrintExamItem.objects.create(exam=exam, question=q, number=1)
        report = grade_print_exam(exam, {"1": "A"})
        self.assertEqual(report["topics"][0]["name"], "Saf Madde ve Karışımları Ayırma")
        self.assertEqual(report["topics"][0]["unit"], "Maddenin Değişimi")

        # Telegram otomatik siniflandirma hem dogru Fen unitesinı hem alt konuyu secer.
        tg_q = Question.objects.create(
            public_id="tg_fen_auto_1",
            topic=madde_topic,
            stem="Basit elektrik devresinde pil, ampul, anahtar ve bağlantı kablosu bulunur. Anahtar açıkken ampul neden yanmaz?",
            option_a="Pil bitmiştir",
            option_b="Devre açık olduğundan elektrik geçmez",
            option_c="Kablo kısadır",
            option_d="Duy bozuktur",
            correct_option="B",
        )
        place_telegram_question_in_ilkokul(tg_q)
        tg_q.refresh_from_db()
        self.assertEqual(tg_q.topic.slug, "ilk-fen-elektrik")
        self.assertEqual(tg_q.subtopic, "Basit Elektrik Devresi Elemanları")

    def test_two_question_images_independent_drag_and_whiten_restore(self):
        import io
        import json
        from PIL import Image, ImageDraw
        from django.core.files.uploadedfile import SimpleUploadedFile

        staff = User.objects.create_user(
            "twoimgstaff", "i2@x.y", "twoimgstaff", is_staff=True, is_active=True
        )
        self.client.force_login(staff)
        ensure_ilkokul_curriculum()
        topic = Topic.objects.filter(
            subject__content_bank=Subject.BANK_ILKOKUL, is_active=True
        ).first()
        q = Question.objects.create(
            public_id="ilk_two_img_test",
            topic=topic,
            stem="İki görseli karşılaştırınız.",
            option_a="A",
            option_b="B",
            option_c="C",
            option_d="D",
            is_published=True,
        )

        def make_png(bg_rgb, ink_rgb):
            im = Image.new("RGB", (320, 220), bg_rgb)
            draw = ImageDraw.Draw(im)
            draw.rectangle((40, 40, 280, 180), outline=ink_rgb, width=6)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            return buf.getvalue()

        png1 = make_png((175, 175, 170), (20, 20, 20))
        png2 = make_png((235, 240, 250), (30, 60, 160))

        # 1. ve 2. görsel yüklenir
        r1 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {
                "field": "image",
                "image": SimpleUploadedFile("g1.png", png1, content_type="image/png"),
            },
        )
        r2 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {
                "field": "image_2",
                "image": SimpleUploadedFile("g2.png", png2, content_type="image/png"),
            },
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        q.refresh_from_db()
        self.assertTrue(bool(q.image))
        self.assertTrue(bool(q.image_2))

        # İki görsel de bağımsız taşınabilir (soru önizleme layout + kitapçık layout)
        rl1 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {"field": "image", "action": "layout", "w_mm": "42", "x_mm": "-12.5", "y_mm": "6"},
        )
        rl2 = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {"field": "image_2", "action": "layout", "w_mm": "38", "x_mm": "14.5", "y_mm": "-4"},
        )
        self.assertEqual(rl1.status_code, 200)
        self.assertEqual(rl2.status_code, 200)
        q.refresh_from_db()
        self.assertEqual(q.image_layout["image"]["x_mm"], -12.5)
        self.assertEqual(q.image_layout["image_2"]["x_mm"], 14.5)

        preview_res = self.client.get(f"/panel/fiziki-deneme/soru/{q.pk}/baski/")
        self.assertEqual(preview_res.status_code, 200)
        self.assertContains(preview_res, 'data-image-field="image"')
        self.assertContains(preview_res, 'data-image-field="image_2"')
        self.assertContains(preview_res, "--q-img-x:-12.5mm")
        self.assertContains(preview_res, "--q-img-x:14.5mm")

        # Kitapçıkta 2. görselin konumu 1. görseli bozmadan güncellenir
        exam = PrintExam.objects.create(title="İki Görsel Deneme", is_published=True)
        PrintExamItem.objects.create(exam=exam, question=q, number=1)
        rb = self.client.post(
            f"/panel/fiziki-deneme/{exam.pk}/soru-yerlesim/",
            data=json.dumps(
                {
                    "action": "image_box",
                    "booklet_kind": "A",
                    "public_id": q.public_id,
                    "field": "image_2",
                    "w_mm": 35,
                    "x_mm": 22,
                    "y_mm": 8,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(rb.status_code, 200)
        booklet_res = self.client.get(f"/panel/fiziki-deneme/{exam.pk}/baski/")
        self.assertEqual(booklet_res.status_code, 200)
        self.assertContains(booklet_res, 'data-image-field="image_2"')
        self.assertContains(booklet_res, "--q-img-x:22.0mm")
        self.assertContains(booklet_res, "--q-img-x:-12.5mm")

        # Zemini Beyazlat sonrası Geri Al (action=restore) birebir eski görsele döner
        with open(q.image.path, "rb") as fh:
            before_whiten = fh.read()
        rw = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {"field": "image", "action": "whiten"},
        )
        self.assertEqual(rw.status_code, 200)
        q.refresh_from_db()
        with open(q.image.path, "rb") as fh:
            after_whiten = fh.read()
        self.assertNotEqual(before_whiten, after_whiten)

        rr = self.client.post(
            f"/panel/fiziki-deneme/soru/{q.pk}/gorsel/",
            {
                "field": "image",
                "action": "restore",
                "image": SimpleUploadedFile(
                    "orijinal.png", before_whiten, content_type="image/png"
                ),
            },
        )
        self.assertEqual(rr.status_code, 200)
        q.refresh_from_db()
        with open(q.image.path, "rb") as fh:
            restored = fh.read()
        self.assertEqual(restored, before_whiten)

    def test_fiducials_clear_trim_edge(self):
        from content.print_exam.constants import PAGE_H_MM, PAGE_W_MM
        from content.print_exam.omr_form import FID_INSET_MM, fiducials

        self.assertGreaterEqual(FID_INSET_MM, 8)
        for fid in fiducials():
            self.assertGreaterEqual(fid.x, 8)
            self.assertGreaterEqual(fid.y, 8)
            self.assertLessEqual(fid.x + fid.size, PAGE_W_MM - 8)
            self.assertLessEqual(fid.y + fid.size, PAGE_H_MM - 8)
