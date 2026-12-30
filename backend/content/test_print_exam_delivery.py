import io
import zipfile
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase

from content.models import PrintExam, Question, Topic
from content.print_exam.assemble import replace_questions_preserving_key
from content.print_exam.bank import ensure_ilkokul_curriculum
from content.print_exam.booklet import booklet_questions
from content.print_exam.delivery import delivery_rows, is_local_url, key_lines, pending_order_kinds

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def sheet_rows(data: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        root = ElementTree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    return [["".join(c.itertext()) for c in row] for row in root.findall(".//m:row", NS)]


class DeliveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_ilkokul_curriculum()
        cls.user = User.objects.create_user("dladmin", password="x", is_staff=True)
        cls.exam = PrintExam.objects.create(
            title="Işık & Deneme", grade=4, public_token="dltok",
            print_options={"make_ab_booklets": True},
        )
        ids = []
        for s, slug in enumerate(("ilk-tr-paragraf", "ilk-mat-sayilar")):
            topic = Topic.objects.get(slug=slug)
            for i in range(6):
                pid = f"dl_{s}_{i}"
                Question.objects.create(
                    public_id=pid, topic=topic, subtopic="=Alt" if i == 0 else "Alt konu",
                    stem=f"Soru {pid}", option_a="1", option_b="2", option_c="3", option_d="4",
                    correct_option="ABCD"[(i + s) % 4], is_published=True, difficulty="hard",
                    solution="" if i == 5 else ("Bak https://youtu.be/abc." if i == 1 else "Çözüm metni"),
                )
                ids.append(pid)
        replace_questions_preserving_key(cls.exam, ids)
        cls.base = f"/panel/fiziki-deneme/{cls.exam.pk}/teslim/"

    def setUp(self):
        self.client.force_login(self.user)

    def freeze(self):
        self.client.post(self.base + "sabitle/")
        self.exam.refresh_from_db()

    def test_blocked_until_order_is_fixed(self):
        self.assertEqual(pending_order_kinds(self.exam), ["A", "B"])
        self.assertContains(self.client.get(self.base), "Mevcut sırayı sabitle")
        self.assertRedirects(self.client.get(self.base + "excel/"), self.base)
        self.freeze()
        self.assertEqual(pending_order_kinds(self.exam), [])
        page = self.client.get(self.base)
        self.assertContains(page, "Excel indir")
        self.assertContains(page, "A001ABCDABBCDABC")

    def test_rows_match_printed_booklets(self):
        rows = delivery_rows(self.exam)
        a_by_q = {r["question"].pk: r["number"] for r in rows if r["kind"] == "A"}
        for kind in "AB":
            mine = [r for r in rows if r["kind"] == kind]
            printed = booklet_questions(self.exam, kind)
            self.assertEqual(
                [(r["question"].pk, r["number"], r["seq"]) for r in mine],
                [(p["question"].pk, p["display_number"], p["number"]) for p in printed],
            )
            for r in mine:
                self.assertEqual(r["answer"], r["question"].correct_option)
                self.assertEqual(r["a_number"], a_by_q[r["question"].pk])

    def test_files(self):
        self.freeze()
        res = self.client.get(self.base + "excel/")
        self.assertIn("isik-deneme", res["Content-Disposition"])
        table = sheet_rows(res.content)
        self.assertEqual(len(table), 25)
        self.assertEqual(table[0][:4], ["Kitapçık Türü", "Ders Adı", "Soru Numarası", "Doğru Cevap"])
        self.assertEqual(table[1][:4] + table[1][5:8], ["A", "Türkçe", "1", "A", "Zor", "1", "1"])
        self.assertEqual(table[13][0], "B")
        txt = self.client.get(self.base + "txt/").content.decode().split("\r\n")
        self.assertEqual(txt[0], "A001ABCDABBCDABC")
        self.assertTrue(txt[1].startswith("B001"))
        plain = self.client.get(self.base + "txt/?bicim=sade").content.decode()
        self.assertTrue(plain.startswith("AABCDAB"))
        with zipfile.ZipFile(io.BytesIO(self.client.get(self.base + "zip/").content)) as zf:
            self.assertEqual(len(zf.namelist()), 2)
        self.assertEqual(self.client.get(self.base + "yok/").status_code, 404)

    def test_missing_answer_blocks(self):
        self.freeze()
        Question.objects.filter(public_id="dl_0_0").update(correct_option="")
        PrintExam.objects.filter(pk=self.exam.pk).update(answer_key={})
        self.assertContains(self.client.get(self.base), "Doğru cevabı eksik")
        self.assertEqual(self.client.get(self.base + "txt/").status_code, 302)

    def test_print_pages(self):
        self.freeze()
        PrintExam.objects.filter(pk=self.exam.pk).update(
            print_options={**self.exam.print_options, "include_answer_key": True}
        )
        url = f"/panel/fiziki-deneme/{self.exam.pk}/baski/"
        book = self.client.get(url + "?teslim=kitapcik").content.decode()
        self.assertIn("q-sheet", book)
        self.assertNotIn("optical-page", book)
        self.assertNotIn("pe-key-grid", book)
        self.assertIn('"autoPack": false', book)
        opt = self.client.get(url + "?teslim=optik&kitapcik=B").content.decode()
        self.assertIn("optical-page", opt)
        self.assertNotIn("q-sheet", opt)
        sol = self.client.get(self.base + "cozumler/?kitapcik=B")
        self.assertContains(sol, "sb-correct", count=12)
        self.assertContains(sol, 'href="https://youtu.be/abc"')
        self.assertContains(sol, "<svg")

    def test_single_booklet_and_helpers(self):
        self.exam.print_options = {"auto_pack": False}
        self.assertEqual(pending_order_kinds(self.exam), [])
        self.assertEqual(len(key_lines(delivery_rows(self.exam))), 1)
        self.assertTrue(is_local_url("http://192.168.1.5:8000/optik/x/"))
        self.assertFalse(is_local_url("https://ornek.com/optik/x/"))
