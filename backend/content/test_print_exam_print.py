import json
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from content.models import PrintExam, Question, Topic
from content.print_exam.assemble import replace_questions_preserving_key
from content.print_exam.bank import ensure_ilkokul_curriculum

STATIC = Path(settings.BASE_DIR) / "static" / "panel"

# Küçük sahte DOM: sütun yüksekliği 100, her soru kendi yüksekliğini taşır.
_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const dir = process.argv[1];
function load(name, extra) {
  const ctx = Object.assign({ console, Promise, setTimeout, clearTimeout }, extra);
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(dir + "/" + name, "utf8"), ctx);
  return ctx;
}
function col(hs) {
  const c = { children: [] };
  c.removeChild = (b) => { c.children.splice(c.children.indexOf(b), 1); };
  c.appendChild = (b) => { c.children.push(b); };
  c.insertBefore = (b, ref) => { if (ref) c.children.splice(c.children.indexOf(ref), 0, b); else c.children.push(b); };
  Object.defineProperty(c, "lastElementChild", { get: () => c.children[c.children.length - 1] || null });
  Object.defineProperty(c, "firstElementChild", { get: () => c.children[0] || null });
  hs.forEach((h, i) => c.appendChild({ h, offsetHeight: h, style: { zoom: "1" } }));
  return c;
}
const used = (c) => c.children.reduce((s, b) => s + b.h * parseFloat(b.style.zoom), 0);
function spill(l, r) {
  const ctx = load("print-exam-last-page.js", {});
  const left = col(l), right = col(r);
  const out = ctx.PeLastPage.settle(left, right, 100, (c, lim) => used(c) > lim);
  return { left: left.children.map((b) => b.h), right: right.children.map((b) => b.h),
           out: out.map((b) => b.h), fits: used(left) <= 100 && used(right) <= 100,
           zoom: left.children[0] ? left.children[0].style.zoom : "",
           zoomR: right.children[0] ? right.children[0].style.zoom : "" };
}
(async () => {
  const res = {
    left: spill([108], []), right: spill([90], [108]), many: spill([60, 30, 30], [60, 30]),
    ok: spill([50], [50]),
  };
  const listeners = {};
  const btn = { disabled: false, textContent: "Yazdır / PDF" };
  const cls = new Set();
  const ctx = load("print-exam-print-ready.js", {
    document: { getElementById: () => btn, documentElement: { classList: { toggle: (n, on) => on ? cls.add(n) : cls.delete(n) } } },
    addEventListener: (n, f) => { listeners[n] = f; },
  });
  const g = ctx.PePrintReady;
  const a = g.hold(), b = g.hold();
  let blocked = false;
  listeners.keydown({ ctrlKey: true, key: "p", preventDefault() { blocked = true; } });
  res.busy = [btn.disabled, blocked, cls.has("pe-print-busy")];
  a(); a();
  res.stillBusy = btn.disabled;
  b();
  res.free = [btn.disabled, btn.textContent, cls.has("pe-print-busy")];
  await g.track(Promise.reject(new Error("x")), () => false).catch(() => {});
  res.afterError = btn.disabled;
  await g.track(Promise.resolve({ ok: true }), (d) => d.ok);
  res.reloading = btn.disabled;
  console.log(JSON.stringify(res));
})();
"""


class PrintScriptTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.res = None
        if shutil.which("node"):
            proc = subprocess.run(
                ["node", "-e", _HARNESS, str(STATIC)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            if proc.returncode:
                raise AssertionError(proc.stderr)
            cls.res = json.loads(proc.stdout)

    def setUp(self):
        if self.res is None:
            self.skipTest("node yok")

    def test_single_left_question_is_fitted(self):
        r = self.res["left"]
        self.assertTrue(r["fits"])
        self.assertEqual(r["zoom"], "0.9")

    def test_single_right_question_is_fitted(self):
        r = self.res["right"]
        self.assertTrue(r["fits"])
        self.assertEqual((r["out"], r["zoom"]), ([], "1"))
        self.assertLess(float(r["zoomR"]), 1)

    def test_all_overflow_moves_in_order(self):
        r = self.res["many"]
        self.assertTrue(r["fits"])
        self.assertEqual(r["left"] + r["right"] + r["out"], [60, 30, 30, 60, 30])
        self.assertEqual(self.res["ok"]["out"], [])

    def test_print_waits_for_layout(self):
        self.assertEqual(self.res["busy"], [True, True, True])
        self.assertTrue(self.res["stillBusy"])
        self.assertEqual(self.res["free"], [False, "Yazdır / PDF", False])
        self.assertFalse(self.res["afterError"])
        self.assertTrue(self.res["reloading"])


class TeacherSolutionTests(TestCase):
    def setUp(self):
        ensure_ilkokul_curriculum()
        self.client.force_login(User.objects.create_user("padmin", password="x", is_staff=True))
        topic = Topic.objects.get(slug="ilk-mat-sayilar")
        self.q = Question.objects.create(
            public_id="s1", topic=topic, stem="2 + 2 kaç?", option_a="4",
            correct_option="A", is_published=True,
        )
        exam = PrintExam.objects.create(
            title="Baskı", grade=4, public_token="printtok",
            print_options={"include_solutions": True},
        )
        replace_questions_preserving_key(exam, ["s1"])
        self.url = f"/panel/fiziki-deneme/{exam.pk}/baski/"

    def test_image_only_solution(self):
        Question.objects.filter(pk=self.q.pk).update(solution_image="solutions/cozum.png")
        res = self.client.get(self.url)
        self.assertContains(res, "solutions/cozum.png")
        self.assertNotContains(res, "Çözüm yazılmamış.")

    def test_svg_solution_with_text(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>'
        Question.objects.filter(pk=self.q.pk).update(solution="Açıklama", solution_figure_svg=svg)
        res = self.client.get(self.url)
        self.assertContains(res, 'class="pe-sol-text" data-math')
        self.assertContains(res, "pe-sol-media")

    def test_missing_solution_and_scripts(self):
        res = self.client.get(self.url)
        self.assertContains(res, "Çözüm yazılmamış.")
        self.assertContains(res, "print-exam-print-ready.js")
        self.assertContains(res, "print-exam-last-page.js")
