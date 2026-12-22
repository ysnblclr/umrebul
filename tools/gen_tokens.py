"""web/tokens.json üretir (renk ölçekleri + anlamsal jetonlar). Sonra: python tools/tokens.py

Her ton ailesi aynı 12 adımlık açıklık şablonundan, kendi tonu (h) ve doygunluk tepesiyle (C) türetilir.
Böylece aileler birbirleriyle uyumlu, adımların görevi (Radix) her ailede aynı olur.

    python tools/gen_tokens.py && python tools/tokens.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from tokens import in_gamut  # noqa: E402

LIGHT_L = [0.995, 0.982, 0.958, 0.932, 0.902, 0.866, 0.816, 0.748, None, None, 0.475, 0.275]
LIGHT_C = [0.010, 0.030, 0.080, 0.130, 0.180, 0.240, 0.320, 0.450, 1.000, 0.950, 0.850, 0.450]
DARK_L = [0.175, 0.205, 0.255, 0.295, 0.335, 0.380, 0.440, 0.520, None, None, 0.810, 0.945]
DARK_C = [0.080, 0.120, 0.250, 0.330, 0.400, 0.480, 0.560, 0.680, 1.000, 0.950, 0.700, 0.300]

# ad: (ton, doygunluk tepesi, adım 9 açıklığı, adım 10 açıklığı)
# Adım 9 beyaz yazı taşıyacaksa L <= ~0.555 olmalı (kontrast ≥ 4.5).
FAMILIES = {
    "neutral": (235, 0.018, 0.600, 0.560),
    "brand":   (195, 0.125, 0.530, 0.485),   # turkuaz
    "accent":  (35,  0.185, 0.555, 0.505),   # mercan
    "sky":     (245, 0.150, 0.550, 0.500),   # gökyüzü mavisi
    "violet":  (295, 0.170, 0.520, 0.470),   # mor
    "rose":    (5,   0.180, 0.555, 0.505),   # gül
    "sun":     (80,  0.150, 0.780, 0.740),   # güneş sarısı (yalnız zemin tonu olarak; üstüne koyu yazı)
    "lime":    (145, 0.150, 0.560, 0.515),   # taze yeşil
    "success": (150, 0.140, 0.545, 0.500),
    "warning": (70,  0.140, 0.780, 0.740),
    "danger":  (25,  0.190, 0.545, 0.500),
}
# Nötr ailede açıklık şablonu biraz farklı: metin adımları daha koyu
NEUTRAL_L_LIGHT = [0.997, 0.982, 0.960, 0.940, 0.918, 0.892, 0.855, 0.790, None, None, 0.475, 0.235]
NEUTRAL_L_DARK = [0.170, 0.200, 0.240, 0.270, 0.300, 0.335, 0.390, 0.470, None, None, 0.790, 0.950]


def col(L, C, h):
    L, C = round(L, 3), round(C, 3)
    while not in_gamut(L, C, h) and C > 0:
        C = round(C - 0.002, 3)
    return {"colorSpace": "oklch", "components": [L, C, h]}


def scale(name, h, peak, l9, l10):
    lL = NEUTRAL_L_LIGHT if name == "neutral" else LIGHT_L
    dL = NEUTRAL_L_DARK if name == "neutral" else DARK_L
    grp = {}
    for i in range(12):
        Ll = l9 if i == 8 else l10 if i == 9 else lL[i]
        Ld = l9 + 0.02 if i == 8 else l10 + 0.06 if i == 9 else dL[i]
        if name in ("sun", "warning") and i in (8, 9):
            Ld = Ll - 0.02
        grp[str(i + 1)] = {
            "$value": col(Ll, peak * LIGHT_C[i], h),
            "$extensions": {"com.umrebul.modes": {"dark": col(Ld, peak * DARK_C[i], h)}},
        }
    return grp


def ref(p, dark=None):
    t = {"$value": "{" + p + "}"}
    if dark:
        t["$extensions"] = {"com.umrebul.modes": {"dark": "{" + dark + "}"}}
    return t


def main():
    tokens = {
        "$description": "UmreBul tasarım jetonları (W3C Design Tokens Community Group biçimi). Koyu tema değerleri "
                        "$extensions.com.umrebul.modes.dark içinde. Üretim: python tools/gen_tokens.py; CSS: python tools/tokens.py",
        "color": {"$type": "color"},
    }
    for name, (h, peak, l9, l10) in FAMILIES.items():
        tokens["color"][name] = scale(name, h, peak, l9, l10)
    tokens["color"]["white"] = {"$value": col(1.0, 0.0, 0)}
    tokens["color"]["ink"] = {"$value": col(0.235, 0.02, 235)}
    tokens["color"]["star"] = {"$value": col(0.78, 0.16, 80), "$extensions": {"com.umrebul.modes": {"dark": col(0.84, 0.15, 85)}}}

    tokens["bg"] = {"$type": "color",
        "app": ref("color.brand.1", "color.neutral.1"),
        "surface": ref("color.neutral.1", "color.neutral.2"),
        "subtle": ref("color.neutral.3", "color.neutral.3"),
        "control": ref("color.neutral.1", "color.neutral.3"),
        "hover": ref("color.brand.3", "color.neutral.4"),
        "selected": ref("color.brand.3", "color.brand.4"),
        "header": ref("color.brand.9", "color.brand.3"),
    }
    tokens["text"] = {"$type": "color",
        "default": ref("color.neutral.12"), "muted": ref("color.neutral.11"), "brand": ref("color.brand.11"),
        "on-solid": ref("color.white"), "on-header": ref("color.white", "color.neutral.12"), "on-sun": ref("color.ink"),
        "success": ref("color.success.11"), "warning": ref("color.warning.11"), "danger": ref("color.danger.11"),
    }
    tokens["border"] = {"$type": "color",
        "subtle": ref("color.neutral.6"), "default": ref("color.neutral.7"),
        "control": ref("color.neutral.9"), "focus": ref("color.violet.9", "color.violet.11"),
    }
    tokens["solid"] = {"$type": "color",
        "brand": ref("color.brand.9", "color.brand.9"), "brand-hover": ref("color.brand.10"),
        "accent": ref("color.accent.9"), "accent-hover": ref("color.accent.10"),
    }
    tokens["tint"] = {"$type": "color",
        "success": ref("color.success.3"), "warning": ref("color.warning.3"), "danger": ref("color.danger.3"), "brand": ref("color.brand.3"),
    }
    # Kategorik palet: tür etiketleri, acente rozetleri, bilgi simgeleri. Her biri (zemin, yazı) çifti.
    tokens["palette"] = {"$type": "color"}
    for fam in ("brand", "sky", "violet", "rose", "sun", "lime", "accent"):
        tokens["palette"][fam] = {"bg": ref(f"color.{fam}.3", f"color.{fam}.4"), "fg": ref(f"color.{fam}.11"),
                                  "solid": ref(f"color.{fam}.9")}
    tokens["icon"] = {"$type": "color", "star": ref("color.star")}

    px = lambda v: {"value": v, "unit": "px"}  # noqa: E731
    tokens["space"] = {"$type": "dimension", **{str(i): {"$value": px(v)} for i, v in enumerate([0, 4, 8, 12, 16, 20, 24, 32, 40, 56])}}
    tokens["radius"] = {"$type": "dimension", "sm": {"$value": px(6)}, "md": {"$value": px(10)}, "lg": {"$value": px(16)}, "full": {"$value": px(999)}}
    tokens["size"] = {"$type": "dimension",
        "target": {"$value": px(44), "$description": "Dokunma hedefi (WCAG 2.5.8 en az 24px; önerilen 44px)"},
        "target-min": {"$value": px(32)}, "check": {"$value": px(24)}, "header": {"$value": px(60)},
    }
    tokens["font"] = {
        "family": {"$type": "fontFamily", "base": {"$value": ["system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif"]}},
        "size": {"$type": "dimension", **{k: {"$value": px(v)} for k, v in {"xs": 13, "sm": 14, "md": 16, "lg": 18, "xl": 22, "2xl": 30}.items()}},
        "weight": {"$type": "fontWeight", "regular": {"$value": 400}, "medium": {"$value": 500}, "bold": {"$value": 700}},
    }
    tokens["duration"] = {"$type": "duration", "fast": {"$value": {"value": 120, "unit": "ms"}}}
    (ROOT / "web" / "tokens.json").write_text(json.dumps(tokens, ensure_ascii=False, indent=2), "utf-8")
    print("web/tokens.json yazıldı.")


if __name__ == "__main__":
    main()
