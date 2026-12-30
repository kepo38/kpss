import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand

from content.telegram_bot import (
    DrainStats,
    TelegramBotLockError,
    drain_error_summary,
    drain_error_footer,
    ensure_polling_mode,
    get_webhook_info,
    handle_update,
    notify_drain_complete,
    peek_update_queue,
    register_bot_commands,
    set_polling_active,
    set_webhook,
    telegram_configured,
    telegram_lock,
    wait_for_photo_queue,
)
from content.panel_context import pending_telegram_question_count
from content.print_exam import telegram_pair


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    return ctx


def _fetch_updates(token: str, offset: int, *, timeout: int) -> list[dict]:
    allowed = urllib.parse.quote(
        json.dumps(["message", "edited_message", "callback_query"])
    )
    api = (
        f"https://api.telegram.org/bot{token}/getUpdates"
        f"?timeout={timeout}&offset={offset}&allowed_updates={allowed}"
    )
    with urllib.request.urlopen(
        api, timeout=max(timeout + 5, 10), context=_ssl_context()
    ) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("result", [])


class Command(BaseCommand):
    help = (
        "Telegram bot: kuyruk aktarımı (varsayılan) veya sürekli dinleme (--watch)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--set-webhook",
            metavar="PUBLIC_URL",
            help="Webhook kur (örn. https://alanadiniz.com)",
        )
        parser.add_argument(
            "--watch",
            action="store_true",
            help="Sürekli dinle (Ctrl+C ile dur). Varsayılan: kuyruğu boşalt ve çık.",
        )
        parser.add_argument(
            "--diagnose",
            action="store_true",
            help="Webhook / kuyruk / panel özeti; mesaj işlemeden çık.",
        )

    def handle(self, *args, **options):
        if not telegram_configured():
            self.stderr.write(
                self.style.ERROR("TELEGRAM_BOT_TOKEN tanımlı değil.")
            )
            return

        if options.get("diagnose"):
            self._run_diagnose()
            return

        if options.get("set_webhook"):
            secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "") or ""
            if not secret:
                self.stderr.write(
                    self.style.ERROR("TELEGRAM_WEBHOOK_SECRET tanımlı değil.")
                )
                return
            url = set_webhook(options["set_webhook"], secret)
            self.stdout.write(self.style.SUCCESS(f"Webhook kuruldu: {url}"))
            return

        token = settings.TELEGRAM_BOT_TOKEN
        try:
            with telegram_lock():
                set_polling_active(True)
                telegram_pair.enable()
                try:
                    if options.get("watch"):
                        self._run_watch(token)
                    else:
                        self._run_drain(token)
                finally:
                    telegram_pair.disable()
                    set_polling_active(False)
        except TelegramBotLockError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            raise SystemExit(2) from exc

    def _prepare_polling(self) -> None:
        cleared = ensure_polling_mode()
        if cleared:
            self.stdout.write(
                self.style.WARNING(
                    f"Webhook kapatıldı (yerel aktarım için): {cleared}"
                )
            )
        register_bot_commands()

    def _run_diagnose(self) -> None:
        wh = get_webhook_info()
        wh_url = (wh.get("url") or "").strip()
        total, photos = peek_update_queue()
        pending = pending_telegram_question_count()
        allowed = getattr(settings, "TELEGRAM_ALLOWED_USER_IDS", []) or []

        self.stdout.write("=== Telegram tanı ===")
        self.stdout.write(f"Panel onay bekleyen: {pending}")
        self.stdout.write(
            f"Webhook: {wh_url or '(yok — polling uygun)'}"
        )
        if wh_url:
            self.stdout.write(
                self.style.WARNING(
                    "Webhook açıkken TELEGRAM.bat mesaj alamaz; "
                    "aktarım başlarken otomatik kapatılır."
                )
            )
        self.stdout.write(
            f"Telegram kuyruk (getUpdates): {photos} fotoğraf / {total} mesaj"
        )
        self.stdout.write(
            f"Yetkili kullanıcı ID: {', '.join(str(x) for x in allowed) or '(yok!)'}"
        )
        if not allowed:
            self.stdout.write(
                self.style.ERROR(
                    "TELEGRAM_ALLOWED_USER_IDS boş — bot kimseye cevap vermez."
                )
            )
        self.stdout.write("")
        self.stdout.write(
            "Evde sürekli dinleme: TELEGRAM-WATCH.bat\n"
            "Tek seferlik aktarım: TELEGRAM.bat"
        )

    def _process_batch(
        self,
        batch: list[dict],
        offset: int,
        stats: DrainStats | None,
        *,
        advance_on_error: bool = False,
    ) -> tuple[int, int, bool]:
        """Offset yalnizca basarili/atlanan mesajlarda ilerler; hatada kalir."""
        processed = 0
        # Sıra bozulmamalı: offset = son islenen update_id + 1. Yeniden
        # siralamak offset'i geri alir ve ayni callback iki kez islenir.
        telegram_pair.note_batch(batch)
        for update in batch:
            try:
                outcome = handle_update(update)
            except Exception as exc:  # noqa: BLE001
                if stats is not None:
                    stats.errors += 1
                self.stderr.write(f"Mesaj işlenemedi: {exc}")
                if advance_on_error:
                    offset = update["update_id"] + 1
                    continue
                return offset, processed, True
            if outcome == "error":
                if stats is not None:
                    stats.errors += 1
                if advance_on_error:
                    offset = update["update_id"] + 1
                    continue
                return offset, processed, True
            if stats is not None:
                stats.record(outcome)
            processed += 1
            offset = update["update_id"] + 1
        return offset, processed, False

    def _run_drain(self, token: str) -> None:
        self._prepare_polling()
        offset = 0
        stats = DrainStats()

        self.stdout.write(
            "Telegram kuyruğu kontrol ediliyor…\n"
            "• Son 24 saat: otomatik işlenir.\n"
            "• Daha eski fotoğraflar: sohbette kalır — İlet (forward) ile gönderin.\n"
            "• Hata olursa mesaj kuyrukta kalır — TELEGRAM.bat tekrar deneyin.\n"
            "• Panel: Onay bekleyen sorular"
        )

        stopped_on_error = False
        while True:
            try:
                batch = _fetch_updates(token, offset, timeout=0)
            except (urllib.error.URLError, TimeoutError) as exc:
                self.stderr.write(f"Telegram bağlantı hatası: {exc}")
                time.sleep(2)
                continue

            if not batch:
                break

            self.stdout.write(f"{len(batch)} bekleyen mesaj işleniyor…")
            offset, processed, stopped_on_error = self._process_batch(
                batch, offset, stats
            )
            if stopped_on_error:
                self.stdout.write(
                    self.style.WARNING(
                        f"{processed} mesaj işlendi; hatalı mesaj kuyrukta kaldı."
                    )
                )
                break
            self.stdout.write(
                self.style.SUCCESS(f"{processed} mesaj işlendi.")
            )

        if not stopped_on_error:
            for outcome in telegram_pair.release_expired(force=True):
                stats.record(outcome)

        self.stdout.write("")
        self.stdout.write("OCR kuyruğu boşalana kadar bekleniyor…")
        ocr_ok = wait_for_photo_queue()
        if ocr_ok:
            self.stdout.write(self.style.SUCCESS("OCR kuyruğu boş."))
        else:
            self.stdout.write(
                self.style.WARNING(
                    "OCR bekleme süresi doldu — bazı fotoğraflar hâlâ işleniyor "
                    "olabilir. TELEGRAM-WATCH.bat açık tutun veya tekrar çalıştırın."
                )
            )

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=== Aktarım tamamlandı ==="))
        self.stdout.write(f"Yeni soru: {stats.ingested}")
        if stats.skipped:
            self.stdout.write(f"Zaten kayıtlı (atlandı): {stats.skipped}")
        if stats.errors:
            self.stdout.write(self.style.WARNING(drain_error_summary(stats.errors)))
            self.stdout.write(drain_error_footer())
        if stats.commands:
            self.stdout.write(f"Komut/yardım: {stats.commands}")
        if stats.ingested == 0 and stats.skipped == 0 and stats.errors == 0:
            self.stdout.write(
                "Telegram kuyruğunda işlenecek fotoğraf kalmadı."
            )
        elif stats.errors:
            pass
        elif ocr_ok:
            self.stdout.write(
                self.style.SUCCESS(
                    "Telegram kuyruğu ve OCR tamam — Evet/Hayır mesajları gönderildi."
                )
            )
        else:
            self.stdout.write(
                self.style.WARNING(
                    "Telegram kuyruğu alındı; OCR hâlâ sürebilir — WATCH kullanın."
                )
            )
        self.stdout.write("")
        self.stdout.write("Telegram sohbetinize de özet gönderildi.")
        self.stdout.write("Bu pencereyi kapatabilirsiniz.")

        notify_drain_complete(stats, ocr_complete=ocr_ok)

    def _run_watch(self, token: str) -> None:
        self._prepare_polling()
        offset = 0
        # Aynı update_id'de ardışık hata — zehirli mesajda sonsuz döngüyü kır.
        poison_update_id: int | None = None
        poison_failures = 0
        max_poison_retries = 5
        self.stdout.write(
            self.style.SUCCESS(
                "Bot sürekli dinliyor (--watch).\n"
                "• PC kapalıyken gelenler (Telegram ~24 saat tutar): açılınca otomatik işlenir.\n"
                "• Daha eski fotoğraflar: sohbette İlet (forward) ile yeniden gönderin.\n"
                "• Hata olursa mesaj kuyrukta kalır ve yeniden denenir.\n"
                "• Durdurmak: Ctrl+C"
            )
        )
        while True:
            try:
                batch = _fetch_updates(
                    token, offset, timeout=telegram_pair.poll_timeout(30)
                )
            except (urllib.error.URLError, TimeoutError):
                time.sleep(2)
                continue
            if not batch:
                self._release_held_figures()
            if batch:
                self.stdout.write(f"{len(batch)} bekleyen mesaj işleniyor…")
                # advance_on_error=False: PC açılışındaki kuyruk / geçici OCR
                # hatalarında offset ilerletilmez — mesaj Telegram'da kalır.
                offset, processed, stopped_on_error = self._process_batch(
                    batch, offset, None, advance_on_error=False
                )
                if stopped_on_error:
                    failed_id = batch[processed]["update_id"] if processed < len(batch) else None
                    if failed_id is not None and failed_id == poison_update_id:
                        poison_failures += 1
                    else:
                        poison_update_id = failed_id
                        poison_failures = 1
                    if poison_failures >= max_poison_retries and failed_id is not None:
                        self.stdout.write(
                            self.style.WARNING(
                                f"{processed} mesaj işlendi; update {failed_id} "
                                f"{max_poison_retries} kez başarısız — atlanıyor "
                                "(fotoğrafı İlet ile yeniden gönderin)."
                            )
                        )
                        offset = failed_id + 1
                        poison_update_id = None
                        poison_failures = 0
                    else:
                        self.stdout.write(
                            self.style.WARNING(
                                f"{processed} mesaj işlendi; hatalı mesaj kuyrukta "
                                f"(deneme {poison_failures}/{max_poison_retries}), "
                                "birazdan tekrar."
                            )
                        )
                        time.sleep(min(5 * poison_failures, 30))
                else:
                    poison_update_id = None
                    poison_failures = 0
                    self.stdout.write(
                        self.style.SUCCESS(f"{processed} mesaj tamam.")
                    )
                    self._release_held_figures()

    def _release_held_figures(self) -> None:
        try:
            telegram_pair.release_expired()
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"Bekleyen görsel işlenemedi: {exc}")
