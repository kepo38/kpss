import html
import re
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.test import TestCase

from content.models import PrintExam, PrintExamScan
from content.print_exam.karne_access import karne_key

REPORT = {
    "correct": 40, "total": 60, "wrong": 12, "blank": 8, "net": 36.5, "percent": 66.7,
    "subjects": [], "topics": [], "questions": [],
}


class KarneShareTests(TestCase):
    def setUp(self):
        self.exam = PrintExam.objects.create(
            title="Deneme & 1", grade=4, public_token="paylas", is_published=True,
            public_base_url="https://ornek.test",
        )
        self.scan = PrintExamScan.objects.create(
            exam=self.exam, student_name="Çağrı", topic_report=REPORT
        )
        self.path = f"/optik/paylas/karne/{karne_key(self.scan)}/"

    def shared_text(self):
        body = self.client.get(self.path).content.decode()
        self.assertIn("WhatsApp'ta paylaş", body)
        href = html.unescape(re.search(r'class="karne-share" href="([^"]+)"', body).group(1))
        parsed = urlparse(href)
        self.assertEqual(parsed.netloc, "wa.me")
        return parse_qs(parsed.query)["text"][0]

    def test_share_text_has_summary_and_link(self):
        text = self.shared_text()
        self.assertIn("Deneme & 1", text)
        self.assertIn("Çağrı", text)
        self.assertIn("Doğru: 40/60 · Yanlış: 12 · Boş: 8", text)
        self.assertIn("Net: 36,5 · Başarı: %66,7", text)
        self.assertTrue(text.endswith("https://ornek.test" + self.path))

    def test_without_name_uses_request_host(self):
        PrintExam.objects.filter(pk=self.exam.pk).update(public_base_url="")
        PrintExamScan.objects.filter(pk=self.scan.pk).update(student_name="")
        text = self.shared_text()
        self.assertTrue(text.splitlines()[1].startswith("Doğru:"))
        self.assertTrue(text.endswith("http://testserver" + self.path))

    def test_summary_card(self):
        PrintExamScan.objects.filter(pk=self.scan.pk).update(student_no="42")
        resp = self.client.get(self.path)
        self.assertContains(resp, 'stroke-dasharray="66.7 100"')
        self.assertContains(resp, "%66,7")
        self.assertContains(resp, "<strong>36,5</strong>")
        self.assertContains(resp, "No 42")

    def test_summary_card_without_questions(self):
        PrintExamScan.objects.filter(pk=self.scan.pk).update(topic_report={})
        resp = self.client.get(self.path)
        self.assertContains(resp, "kh-ring-track")
        self.assertNotContains(resp, "kh-ring-fill")
        self.assertNotContains(resp, "kh-split")

    def test_hidden_for_unpublished_exam(self):
        PrintExam.objects.filter(pk=self.exam.pk).update(is_published=False)
        self.client.force_login(User.objects.create_user("paylasci", is_staff=True))
        resp = self.client.get(self.path)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "wa.me")
