"""Paket türüne özel zorluk dağılımı. Profil yoksa standart %30/%50/%20 geçerlidir."""

from __future__ import annotations

STANDARD = "standard"

# profil → (ad, kolay, orta, zor) yüzde
MIX_PROFILES: dict[str, tuple[str, int, int, int]] = {
    STANDARD: ("Standart", 30, 50, 20),
    "high": ("Yüksek", 10, 40, 50),
    "very_high": ("Çok yüksek", 0, 30, 70),
}


def normalize_profile(profile) -> str:
    return profile if profile in MIX_PROFILES else STANDARD


def profile_percents(profile) -> tuple[int, int, int]:
    _label, easy, medium, hard = MIX_PROFILES[normalize_profile(profile)]
    return easy, medium, hard


def profile_text(profile) -> str:
    easy, medium, hard = profile_percents(profile)
    return f"%{easy} kolay, %{medium} orta, %{hard} zor"


def profile_label(profile) -> str:
    return f"{MIX_PROFILES[normalize_profile(profile)][0]} ({profile_text(profile)})"


def profile_choices() -> list[tuple[str, str]]:
    return [(key, profile_label(key)) for key in ("high", "very_high", STANDARD)]


def profile_for_exam(exam) -> str:
    stored = getattr(exam, "print_options", None)
    package = stored.get("package") if isinstance(stored, dict) else None
    return normalize_profile(package.get("difficulty_profile") if isinstance(package, dict) else None)
