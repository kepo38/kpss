"""Telegram: önce gelen görseli bekletip ardından gelen ilkokul sorusuna bağlar."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from django.core.files.base import ContentFile
from django.utils import timezone

from content.models import Question, Subject

from .telegram_ingest import split_ilkokul_grade
from .telegram_pair_ocr import paired_ocr_runner, read_paired_question

logger = logging.getLogger(__name__)

HOLD_SECONDS = 90
EXPLICIT_HOLD_SECONDS = 300
CONTEXT_HOURS = 24
CALLBACK_RELEASE = "ilk_fig_kpss:"
_EXPLICIT_TAGS = {"gorsel", "ilkokul gorsel", "ilkokul gorseli", "soru gorseli"}


@dataclass
class HeldFigure:
    chat_id: int
    message: dict[str, Any]
    explicit: bool = False
    deadline: float = 0.0
    prompt_id: int = 0
    quiet: bool = False
    retry: bool = False

    @property
    def message_id(self) -> int:
        return int(self.message.get("message_id") or 0)

    @property
    def window(self) -> int:
        return EXPLICIT_HOLD_SECONDS if self.explicit else HOLD_SECONDS


@dataclass
class FigurePair:
    held: HeldFigure
    figure: tuple[bytes, str] | None = None
    ocr: Any = None
    extra: dict[str, Any] = field(default_factory=dict)


_lock = threading.RLock()
_enabled = False
_held: dict[int, HeldFigure] = {}
_context: dict[int, bool] = {}
_lookahead: set[tuple[int, int]] = set()


def _bot():
    from content import telegram_bot

    return telegram_bot


def _state_path() -> Path:
    return _bot().lock_file_path().parent / "telegram_held_figures.json"


def _save() -> None:
    path = _state_path()
    try:
        if not _held and not path.exists():
            return
        payload = [asdict(h) for h in _held.values()]
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        logger.warning("Bekleyen görsel kaydedilemedi: %s", path)


def enable() -> None:
    """Yalnızca poll eden bot sürecinde açılır; yarım kalan beklemeleri yükler."""
    global _enabled
    with _lock:
        _enabled = True
        _held.clear()
        _context.clear()
        _lookahead.clear()
        path = _state_path()
        if not path.exists():
            return
        try:
            for row in json.loads(path.read_text(encoding="utf-8")):
                held = HeldFigure(**row)
                _held[held.chat_id] = held
        except (OSError, ValueError, TypeError):
            logger.warning("Bekleyen görsel okunamadı: %s", path)


def disable() -> None:
    global _enabled
    with _lock:
        _enabled = False
        _held.clear()
        _context.clear()
        _lookahead.clear()


def _caption(message: dict[str, Any]) -> str:
    return (message.get("caption") or "").strip()


def is_explicit_figure(caption: str) -> bool:
    folded = " ".join(caption.casefold().lstrip("#").split())
    folded = folded.replace("ö", "o").replace("ı", "i").replace("i̇", "i")
    return folded in _EXPLICIT_TAGS


def _is_ilkokul(message: dict[str, Any]) -> bool:
    caption = _caption(message)
    return not is_explicit_figure(caption) and split_ilkokul_grade(caption)[0] in {3, 4, 9}


def _gap(first: dict[str, Any], second: dict[str, Any]) -> float:
    a, b = first.get("date"), second.get("date")
    if not a or not b:
        return 0.0
    return float(b) - float(a)


def _chat_id(message: dict[str, Any]) -> int | None:
    cid = (message.get("chat") or {}).get("id")
    return int(cid) if cid is not None else None


def note_batch(batch: list[dict[str, Any]]) -> None:
    """Kuyrukta ardından ilkokul sorusu gelen alt yazısız fotoğrafları işaretler."""
    if not _enabled:
        return
    bot = _bot()
    last: dict[int, dict[str, Any]] = {}
    with _lock:
        _lookahead.clear()
        for update in batch:
            message = update.get("message") or {}
            cid = _chat_id(message)
            if cid is None:
                continue
            prev = last.pop(cid, None)
            if bot._extract_image(message) is None:
                continue
            if prev is not None and _is_ilkokul(message) and _gap(prev, message) <= HOLD_SECONDS:
                _lookahead.add((cid, int(prev.get("message_id") or 0)))
            elif not _caption(message):
                last[cid] = message


def _in_ilkokul_context(chat_id: int) -> bool:
    if chat_id in _context:
        return _context[chat_id]
    bank = (
        Question.objects.filter(
            telegram_chat_id=chat_id,
            submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
            created_at__gte=timezone.now() - timedelta(hours=CONTEXT_HOURS),
        )
        .order_by("-id")
        .values_list("topic__subject__content_bank", flat=True)
        .first()
    )
    return bank in Subject.ILKOKUL_BANKS


def _pop(chat_id: int) -> HeldFigure | None:
    with _lock:
        held = _held.pop(chat_id, None)
        if held is not None:
            _save()
        return held


def _clear_prompt(held: HeldFigure) -> None:
    if held.prompt_id:
        _bot().edit_message_reply_markup(held.chat_id, held.prompt_id, None)


def _release(held: HeldFigure) -> str:
    """Eşleşmeyen bekleyen fotoğrafı bırakır."""
    bot = _bot()
    _clear_prompt(held)
    if held.explicit or held.retry:
        bot.send_message(
            held.chat_id,
            "Bu görselden sonra «ilkokul» yazılı soru gelmedi; görsel kaydedilmedi. "
            "Görseli ve soruyu yeniden gönderin.",
            reply_to_message_id=held.message_id or None,
        )
        return "skipped"
    _context[held.chat_id] = False
    return bot._process_photo_message(held.message, held.chat_id, skip_pair=True)


def _hold(message: dict[str, Any], chat_id: int, *, explicit: bool, quiet: bool) -> None:
    held = HeldFigure(chat_id=chat_id, message=message, explicit=explicit, quiet=quiet)
    sent = float(message.get("date") or time.time())
    held.deadline = sent + held.window
    if not quiet:
        if explicit:
            text = (
                "🖼 Görsel alındı. Şimdi soruyu «ilkokul» alt yazısıyla gönderin "
                f"({EXPLICIT_HOLD_SECONDS // 60} dk içinde)."
            )
            markup = None
        else:
            text = (
                "🖼 Bu fotoğraf bir ilkokul sorusunun görseli mi?\n"
                f"{HOLD_SECONDS} sn içinde soruyu «ilkokul» alt yazısıyla gönderirseniz "
                "ikisi birlikte okunur. Gelmezse KPSS sorusu olarak işlenir."
            )
            markup = {"inline_keyboard": [[{
                "text": "KPSS sorusu, hemen işle",
                "callback_data": f"{CALLBACK_RELEASE}{held.message_id}",
            }]]}
        held.prompt_id = int(_bot().send_message(
            chat_id, text, reply_markup=markup,
            reply_to_message_id=held.message_id or None,
        ) or 0)
    with _lock:
        _held[chat_id] = held
        _save()


def route_photo(message: dict[str, Any], chat_id: int) -> tuple[str | None, FigurePair | None]:
    """(sonuç, None) fotoğraf beklemeye alındı; (None, eş) görselle birlikte işle."""
    if not _enabled:
        return None, None
    bot = _bot()
    chat_id = int(chat_id)
    mid = int(message.get("message_id") or 0)
    caption = _caption(message)
    explicit = is_explicit_figure(caption)
    ilkokul = _is_ilkokul(message)
    queued = (chat_id, mid) in _lookahead

    held = _held.get(chat_id)
    if held is not None and held.message_id == mid:
        return "ignored", None
    released = False
    if held is not None:
        _pop(chat_id)
        if ilkokul and (held.retry or _gap(held.message, message) <= held.window):
            _clear_prompt(held)
            _context[chat_id] = True
            return None, FigurePair(held=held)
        _release(held)
        released = not (held.explicit or held.retry)

    if ilkokul:
        _context[chat_id] = True
        return None, None
    if explicit:
        _hold(message, chat_id, explicit=True, quiet=False)
        return "command", None
    if caption:
        _context[chat_id] = False
        return None, None
    if not queued:
        if released or not _in_ilkokul_context(chat_id):
            _context[chat_id] = False
            return None, None
        if time.time() - float(message.get("date") or time.time()) > HOLD_SECONDS:
            _context[chat_id] = False
            return None, None
    extracted = bot._extract_image(message)
    if extracted is None:
        return None, None
    existing, _match = bot._find_existing_telegram_question(
        chat_id=chat_id, message_id=mid, file_unique_id=extracted[1]
    )
    if existing is not None:
        return None, None
    _hold(message, chat_id, explicit=False, quiet=queued)
    return "command", None


def restore(pair: FigurePair) -> None:
    """Soru işlenemediyse görseli yeniden denemeye saklar."""
    if pair.extra.get("settled"):
        return
    pair.extra["settled"] = True
    held = pair.held
    with _lock:
        free = held.chat_id not in _held
        if free:
            held.retry = True
            held.prompt_id = 0
            held.deadline = time.time() + EXPLICIT_HOLD_SECONDS
            _held[held.chat_id] = held
            _save()
    if free:
        text = (
            "Soru işlenemedi; bu görsel saklandı. Soruyu "
            f"{EXPLICIT_HOLD_SECONDS // 60} dk içinde «ilkokul» alt yazısıyla yeniden gönderin. "
            "Vazgeçmek için /iptal yazın."
        )
    else:
        text = "Soru işlenemedi ve sırada başka bir görsel var. Bu görseli ve soruyu yeniden gönderin."
    try:
        _bot().send_message(held.chat_id, text, reply_to_message_id=held.message_id or None)
    except Exception:  # noqa: BLE001
        logger.warning("Görsel saklama bildirimi gönderilemedi.")


def guard_work(pair: FigurePair | None, work):
    """Arka planda çalışan işin hatasında görseli geri koyar."""
    if pair is None:
        return work

    def run():
        try:
            outcome = work()
        except Exception:
            restore(pair)
            raise
        if outcome == "error":
            restore(pair)
        elif outcome == "skipped" and not pair.extra.get("settled"):
            pair.extra["settled"] = True
            drop_skipped(pair)
        return outcome

    return run


def drop_skipped(pair: FigurePair) -> None:
    """Soru zaten kayıtlıysa görseli KPSS'ye göndermeden bırakır."""
    if pair.extra.get("settled") == "dropped":
        return
    pair.extra["settled"] = "dropped"
    _bot().send_message(
        pair.held.chat_id,
        "Soru işlenmediği için önceki görsel de kaydedilmedi.",
        reply_to_message_id=pair.held.message_id or None,
    )


def release_expired(*, force: bool = False) -> list[str]:
    if not _enabled:
        return []
    now = time.time()
    outcomes = []
    for chat_id, held in list(_held.items()):
        if force or now >= held.deadline:
            taken = _pop(chat_id)
            if taken is not None:
                outcomes.append(_release(taken))
    return outcomes


def poll_timeout(default: int = 30) -> int:
    if not _enabled or not _held:
        return default
    wait = min(h.deadline for h in list(_held.values())) - time.time()
    return max(1, min(default, int(wait) + 1))


def before_text(chat_id: int, text: str) -> bool:
    """Metin gelince bekleyen fotoğrafı ele alır. True → komut burada bitti."""
    held = _held.get(int(chat_id)) if _enabled else None
    if held is None:
        return False
    bot = _bot()
    if text.startswith("/iptal") or bot._is_clear_chat_command(text):
        _pop(int(chat_id))
        _clear_prompt(held)
        if text.startswith("/iptal"):
            bot.send_message(int(chat_id), "Bekleyen görsel iptal edildi; kaydedilmedi.")
            return True
        return False
    if not text.startswith("/") and not (held.explicit or held.retry):
        # Ardından gelen metin büyük olasılıkla KPSS çözümüdür.
        _pop(int(chat_id))
        _release(held)
    return False


def handle_callback(data: str, chat_id: int) -> str | None:
    if not (data or "").startswith(CALLBACK_RELEASE):
        return None
    held = _held.get(int(chat_id))
    if held is None or str(held.message_id) != data[len(CALLBACK_RELEASE):]:
        _bot().send_message(int(chat_id), "Bu fotoğraf artık beklemede değil.")
        return "command"
    _pop(int(chat_id))
    return _release(held)


def prepare(pair: FigurePair, image_bytes: bytes, mime: str) -> bool:
    """Görseli indirip soruyla birlikte okur. False → eşleşme yok, ayrı işlenir."""
    bot = _bot()
    held = pair.held
    extracted = bot._extract_image(held.message)
    try:
        if extracted is None:
            raise RuntimeError("görsel bulunamadı")
        pair.figure = bot._download_file(extracted[0])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Eşli görsel indirilemedi: %s", exc)
        bot.send_message(
            held.chat_id,
            "⚠️ Önceki görsel indirilemedi; soru görselsiz okunuyor. "
            "Görsel KPSS'ye kaydedilmedi.",
            reply_to_message_id=held.message_id or None,
        )
        return False
    result = read_paired_question(pair.figure, (image_bytes, mime), explicit=held.explicit)
    if result.rejected:
        pair.extra["settled"] = "dropped"
        bot.send_message(
            held.chat_id,
            f"Görsel bağlanmadı: {result.rejected}. Fotoğraflar ayrı işleniyor.",
            reply_to_message_id=held.message_id or None,
        )
        _release(held)
        _context[held.chat_id] = True
        return False
    if result.ocr is None:
        logger.warning("Eşli okuma başarısız: %s", result.error)
        pair.extra["warning"] = (
            "Uyarı: görsel ile soru birlikte okunamadı; doğru cevap boş bırakıldı. "
            "Panelden işaretleyin."
        )
        return True
    pair.ocr = result.ocr
    return True


def ingest_kwargs(pair: FigurePair | None) -> dict[str, Any]:
    if pair is None or pair.ocr is None:
        return {}
    return {"ocr_runner": paired_ocr_runner(pair.ocr)}


def attach(pair: FigurePair, result) -> None:
    """Görseli soruya ekler; yerleştirme adımından önce çağrılır."""
    from .print_dpi import prepare_question_image_300dpi

    question = result.question
    data, mime = pair.figure
    ext = "jpg" if "jpeg" in mime else (mime.split("/")[-1] or "jpg")
    name = f"tg_gorsel_{pair.held.message_id}.{ext}"
    prepared = prepare_question_image_300dpi(data, filename=name)
    if not isinstance(prepared, ContentFile):
        prepared = ContentFile(data, name=name)
    question.image.save(prepared.name, prepared, save=False)
    question.figure_svg = ""
    fields = ["image", "figure_svg", "updated_at"]
    warning = pair.extra.get("warning", "")
    if warning:
        question.correct_option = ""
        question.solution = ""
        fields += ["correct_option", "solution"]
        result.operator_warning = warning
    question.save(update_fields=fields)
    pair.extra["settled"] = True
