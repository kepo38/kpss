from django.test import SimpleTestCase

from content.print_exam.pdf_ingest import infer_ders
from content.stem_table_repair import (
    prefer_stem_after_fallback,
    stem_has_markdown_table,
    stem_needs_table_repair,
)


class InferDersFenTableTests(SimpleTestCase):
    def test_yer_alan_does_not_classify_as_mat(self):
        text = (
            "Tabloda yer alan besin içerikleri ile görevlerini eşleştiriniz. "
            "Proteinler vücudun yapı taşıdır."
        )
        self.assertEqual(infer_ders(text), "Fen Bilimleri")


class StemTableRepairTests(SimpleTestCase):
    def test_detects_broken_besin_stem(self):
        stem = "**Besin içerikleri Görevi**\nProteinler vücut\nVitaminler"
        self.assertTrue(stem_needs_table_repair(stem))
        self.assertFalse(stem_has_markdown_table(stem))

    def test_prefers_gemini_pipe_table(self):
        tess = "**Besin içerikleri Görevi**\nProteinler yapı"
        gem = (
            "| Besin içerikleri | Görevi |\n"
            "| --- | --- |\n"
            "| Proteinler | Yapı taşıdır. |"
        )
        self.assertTrue(stem_has_markdown_table(gem))
        self.assertEqual(prefer_stem_after_fallback(tess, gem), gem)