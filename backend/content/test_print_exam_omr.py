import hashlib
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase
from PIL import Image, ImageDraw

from content.models import PrintExam, PrintExamScan, Question, Topic
from content.print_exam import omr_detect, qr
from content.print_exam.assemble import ordered_items_for_booklet, replace_questions_preserving_key
from content.print_exam.bank import ensure_ilkokul_curriculum
from content.print_exam.booklet import subject_groups_for_exam
from content.print_exam.constants import OMR_PX_PER_MM
from content.print_exam.karne_access import karne_key
from content.print_exam.omr import png_bytes, read_optical_form, render_canonical_form_png
from content.print_exam.omr_form import build_bubble_layout
from content.print_exam.scan_admin import name_from_file
from content.print_exam.scan_ingest import bulk_scan_uploads, save_scan, scan_from_upload


def _dot(im, x, y, r, fill):
    s = OMR_PX_PER_MM
    ImageDraw.Draw(im).ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=fill)


class QrFixTests(SimpleTestCase):
    def test_reed_solomon_reference(self):
        data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(qr._rs_encode(data, 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

    def test_matrix_matches_reference(self):
        for n, want in ((40, "1a5fa27352b1d4fe48b5179b227813e7bb4911ee"),
                        (200, "90d39ad78fe0e780838efa2bf610423af9a8b5b2")):
            raw = ("https://ornek.com/" + "abcdefghij" * 40)[:n].encode()
            v = qr._choose_version(raw)
            grid, reserved = qr._blank_grid(v)
            qr._place_data(grid, reserved, qr._interleave(qr._encode_data(raw, v), v), 0)
            qr._apply_format(grid, 0)
            bits = "".join(str(b) for row in grid for b in row)
            self.assertEqual(hashlib.sha1(bits.encode()).hexdigest(), want)


class OmrDetectTests(SimpleTestCase):
    def test_non_form_is_rejected(self):
        im = Image.new("L", (800, 1100), 255)
        self.assertFalse(read_optical_form(im, question_count=5)["found"])
        ImageDraw.Draw(im).rectangle([100, 100, 600, 160], fill=0)
        self.assertFalse(read_optical_form(im, question_count=5)["found"])

    def test_faint_marks(self):
        im = render_canonical_form_png(question_count=6)
        layout = build_bubble_layout(6)
        for n, letter in ((1, "B"), (4, "D")):
            _dot(im, *layout.centers[n][letter], layout.radius, 170)
        self.assertEqual(read_optical_form(im, question_count=6)["answers"], {"1": "B", "4": "D"})

    def test_rotated_and_exif(self):
        im = render_canonical_form_png(question_count=6, filled={2: "C"})
        _dot(im, *omr_detect._SAMPLE, 2.5, 0)
        for turn in (90, 180):
            res = read_optical_form(im.rotate(turn, expand=True), question_count=6)
            self.assertEqual(res["answers"], {"2": "C"})
        exif = Image.Exif()
        exif[0x0112] = 3
        buf = BytesIO()
        im.rotate(180).save(buf, format="JPEG", quality=95, exif=exif)
        photo = Image.open(BytesIO(buf.getvalue()))
        self.assertEqual(read_optical_form(photo, question_count=6)["answers"], {"2": "C"})

    def test_name_from_file(self):
        self.assertEqual(name_from_file("Ayse_Yilmaz.jpg"), "Ayse Yilmaz")
        for generic in ("IMG_2034.jpg", "f1.png", "WhatsApp Image.jpeg", "tarama-3.jpg"):
            self.assertEqual(name_from_file(generic), "")


class KarneFixTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("oadmin", password="x", is_staff=True)
        tr = Topic.objects.get(slug="ilk-tr-paragraf")
        mat = Topic.objects.get(slug="ilk-mat-sayilar")
        for pid, topic in (("t1", tr), ("t2", tr), ("m1", mat), ("m2", mat)):
            Question.objects.create(
                public_id=pid, topic=topic, stem=f"Metin {pid}", option_a="elma",
                option_b="armut", option_c="kiraz", option_d="erik", correct_option="A",
                is_published=True, difficulty="medium",
                figure_svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                           '<circle cx="5" cy="5" r="4"/></svg>',
            )
        cls.exam = PrintExam.objects.create(
            title="Okuma", grade=4, public_token="omrtoken1234",
            print_options={"make_ab_booklets": True},
        )
        replace_questions_preserving_key(cls.exam, ["t1", "t2", "m1", "m2"])
        PrintExam.objects.filter(pk=cls.exam.pk).update(is_published=True)
        cls.exam.refresh_from_db()
        cls.base = f"/panel/fiziki-deneme/{cls.exam.pk}/"
        cls.pub = "/optik/omrtoken1234/"

    def setUp(self):
        patcher = patch("django.db.models.fields.files.FieldFile.save")
        patcher.start()
        self.addCleanup(patcher.stop)

    def form(self, filled=None, kind="", name="form.png"):
        im = render_canonical_form_png(
            question_count=4, filled={1: "A"} if filled is None else filled,
            groups=subject_groups_for_exam(self.exam), booklet_kind=kind,
        )
        return SimpleUploadedFile(name, png_bytes(im), content_type="image/png")

    def karne(self, scan):
        return f"{self.pub}karne/{karne_key(scan)}/"

    def test_unreadable_and_empty_rejected(self):
        blank = SimpleUploadedFile("x.png", png_bytes(Image.new("L", (600, 800), 255)))
        with self.assertRaisesMessage(ValueError, "bulunamadı"):
            scan_from_upload(self.exam, blank)
        with self.assertRaisesMessage(ValueError, "işaretli cevap"):
            scan_from_upload(self.exam, self.form({}, "A"))
        self.assertFalse(PrintExamScan.objects.exists())

    def test_booklet_kind_is_asked(self):
        self.assertContains(self.client.get(self.pub), 'name="booklet_kind"')
        res = self.client.post(self.pub, {"form_photo": self.form(), "student_name": "Ece"})
        self.assertContains(res, "Kitapçık türü okunamadı")
        self.assertContains(res, 'value="Ece"')
        res = self.client.post(self.pub, {"form_photo": self.form(kind="A"), "booklet_kind": "B"})
        self.assertContains(res, "A kitapçığı işaretli")
        res = self.client.post(self.pub, {"form_photo": self.form(), "booklet_kind": "B"})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(PrintExamScan.objects.get().booklet_kind, "B")

    def test_numbers_follow_booklet(self):
        scan = save_scan(self.exam, answers={"1": "A"}, booklet_kind="B")
        b_items = ordered_items_for_booklet(self.exam, "B")
        self.assertNotEqual(b_items[0].number, 1)
        res = self.client.get(self.karne(scan))
        rows = res.context["report"]["questions"]
        self.assertEqual([r["local_number"] for r in rows], [1, 2, 1, 2])
        self.assertContains(res, "Matematik 1.")
        self.assertContains(res, "eksik: 1, 2")
        sol = self.client.get(self.karne(scan) + "cozum/3/")
        self.assertContains(sol, f"Metin {b_items[2].question.public_id}")
        self.assertContains(sol, "Matematik 1. soru çözümü")
        self.assertContains(sol, "kiraz")
        self.assertContains(sol, "<circle")
        self.assertEqual(self.client.get(self.karne(scan) + "cozum/9/").status_code, 404)
        # Eski kayıt: rapor yoksa da B sırası kullanılır.
        PrintExamScan.objects.filter(pk=scan.pk).update(topic_report={})
        sol = self.client.get(self.karne(scan) + "cozum/1/")
        self.assertContains(sol, f"Metin {b_items[0].question.public_id}")

    def test_bulk(self):
        ok, errors = bulk_scan_uploads(self.exam, [object()] * 41)
        self.assertEqual(ok, 0)
        self.assertIn("41", errors[0])
        self.client.force_login(self.user)
        self.client.post(self.base + "toplu-oku/", {
            "form_photos": [self.form(name="Ece_Kaya.png"), self.form(kind="A", name="IMG_1.png")],
            "booklet_kind": "B",
        })
        self.assertEqual(
            dict(PrintExamScan.objects.values_list("student_name", "booklet_kind")),
            {"Ece Kaya": "B", "": "A"},
        )
        bad = [SimpleUploadedFile(f"bad{i}.png", b"x") for i in range(10)]
        res = self.client.post(self.base + "toplu-oku/", {"form_photos": bad}, follow=True)
        self.assertContains(res, "bad9.png")

    def test_panel_list_and_draft_access(self):
        PrintExam.objects.filter(pk=self.exam.pk).update(is_published=False)
        self.exam.refresh_from_db()
        scan = save_scan(self.exam, answers={"1": "B"})
        self.client.force_login(self.user)
        res = self.client.get(self.base)
        self.assertContains(res, "0/4 doğru")
        self.assertContains(res, self.karne(scan))
        self.assertEqual(self.client.get(self.karne(scan)).status_code, 200)
        self.assertEqual(self.client.get(self.karne(scan) + "cozum/1/").status_code, 200)
        self.assertEqual(Client().get(self.karne(scan)).status_code, 404)
        self.assertEqual(self.client.get(self.pub).status_code, 404)
        PrintExamScan.objects.bulk_create(
            PrintExamScan(exam=self.exam, student_name=f"K{i}") for i in range(40)
        )
        res = self.client.get(self.base + "?karne_sayfa=2")
        self.assertEqual([s.pk for s in res.context["scans"]], [scan.pk])

    def test_long_parent_url(self):
        self.client.force_login(self.user)
        url = "https://ornek.com/" + "a" * 180
        PrintExam.objects.filter(pk=self.exam.pk).update(public_base_url=url)
        self.assertEqual(self.client.get(self.base + "baski/").status_code, 200)
        res = self.client.post(self.base, {
            "action": "save", "title": "Okuma", "grade": "4",
            "public_base_url": "https://ornek.com/" + "ş" * 150,
        }, follow=True)
        self.assertContains(res, "çok uzun")
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.public_base_url, url)
