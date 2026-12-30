import re
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from PIL import Image

from content.print_exam.back_qr_card import _CARD, LINES, TITLE, draw_back_qr_card
from content.print_exam.cover_art import render_back_image


def _live_qr_box(size):
    css = (Path(settings.BASE_DIR) / "static" / "panel" / "print-exam-back.css").read_text("utf-8")
    rule = re.search(r"\.pe-back-qr-live \{(.*?)\}", css, re.S).group(1)
    pct = {k: float(v) / 100 for k, v in re.findall(r"(left|top|width|height): ([\d.]+)%", rule)}
    w, h = size
    return (
        int(pct["left"] * w),
        int(pct["top"] * h),
        int((pct["left"] + pct["width"]) * w),
        int((pct["top"] + pct["height"]) * h),
    )


class BackQrCardTests(SimpleTestCase):
    def test_caption_explains_scan_flow(self):
        self.assertEqual(TITLE, "KARNE VE ÇÖZÜMLER")
        self.assertIn("optik form", " ".join(LINES))

    def test_live_qr_sits_on_white_pad(self):
        im = Image.new("RGB", (2480, 3508), (0, 0, 0))
        draw_back_qr_card(im)
        self.assertEqual(im.crop(_live_qr_box(im.size)).getextrema(), ((255, 255),) * 3)

    def test_rendered_back_cover_has_card(self):
        payload, _ = render_back_image(type("G", (), {"grade": 4})())
        im = Image.open(BytesIO(payload)).convert("RGB")
        sx, sy = im.size[0] / 864, im.size[1] / 1152
        self.assertGreater(min(im.getpixel((int(762 * sx), int(1010 * sy)))), 245)
        caption = im.crop((int((_CARD[0] + 10) * sx), int(1070 * sy), int((_CARD[2] - 10) * sx), int(1120 * sy)))
        small = caption.resize((200, 60)).load()
        px = [small[x, y] for x in range(200) for y in range(60)]
        self.assertGreater(sum(1 for r, g, b in px if r > 180 and r - b > 60), 50)
