"""Tasarım jetonları: web/tokens.json (W3C DTCG biçimi) → web/tokens.css + WCAG kontrast denetimi.

    python tools/tokens.py          # tokens.css üret, kontrastı denetle
    python tools/tokens.py --check  # yalnızca denetle

Renkler OKLCH. Her renk ölçeği Radix Colors mantığıyla 12 adımlıdır:
  1-2 arka plan, 3-5 bileşen zemini (normal/üzerine gelince/seçili), 6-8 kenarlık,
  9-10 dolu zemin (düğme), 11 düşük kontrastlı metin, 12 yüksek kontrastlı metin.
Koyu tema değerleri jetonun `$extensions["com.umrebul.modes"].dark` alanındadır.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "web" / "tokens.json"
CSS_OUT = ROOT / "web" / "tokens.css"
MODES_KEY = "com.umrebul.modes"

# (ön plan, arka plan, en düşük oran, açıklama) — WCAG 2.2 AA: metin 4.5, metin dışı öğe 3.0
CONTRAST_PAIRS = [
    ("text.default", "bg.app", 4.5, "gövde metni"),
    ("text.on-header", "bg.header", 4.5, "üst bant metni"),
    ("text.default", "bg.surface", 4.5, "kart metni"),
    ("text.muted", "bg.surface", 4.5, "ikincil metin"),
    ("text.muted", "bg.app", 4.5, "ikincil metin (sayfa)"),
    ("text.muted", "bg.subtle", 4.5, "ikincil metin (açılır alan)"),
    ("text.brand", "bg.surface", 4.5, "bağlantı / marka metni"),
    ("text.brand", "bg.selected", 4.5, "seçili seçenek metni"),
    ("text.on-solid", "solid.brand", 4.5, "birincil düğme"),
    ("text.on-solid", "solid.brand-hover", 4.5, "birincil düğme (üzerine gelince)"),
    ("text.on-solid", "solid.accent", 4.5, "arama düğmesi"),
    ("text.on-solid", "solid.accent-hover", 4.5, "arama düğmesi (üzerine gelince)"),
    ("text.success", "bg.surface", 4.5, "olumlu durum"),
    ("text.warning", "bg.surface", 4.5, "uyarı"),
    ("text.danger", "bg.surface", 4.5, "hata / hariç"),
    ("text.success", "tint.success", 4.5, "olumlu rozet"),
    ("text.warning", "tint.warning", 4.5, "uyarı rozeti"),
    ("text.danger", "tint.danger", 4.5, "olumsuz rozet"),
    ("palette.brand.fg", "palette.brand.bg", 4.5, "etiket: turkuaz"),
    ("palette.sky.fg", "palette.sky.bg", 4.5, "etiket: gökyüzü"),
    ("palette.violet.fg", "palette.violet.bg", 4.5, "etiket: mor"),
    ("palette.rose.fg", "palette.rose.bg", 4.5, "etiket: gül"),
    ("palette.sun.fg", "palette.sun.bg", 4.5, "etiket: güneş"),
    ("palette.lime.fg", "palette.lime.bg", 4.5, "etiket: yeşil"),
    ("palette.accent.fg", "palette.accent.bg", 4.5, "etiket: mercan"),
    ("text.on-sun", "color.sun.9", 4.5, "güneş zemin üstü koyu yazı"),
    ("border.control", "bg.surface", 3.0, "form denetimi kenarlığı"),
    ("border.control", "bg.app", 3.0, "form denetimi kenarlığı (sayfa)"),
    ("border.focus", "bg.surface", 3.0, "odak halkası"),
    ("border.focus", "bg.app", 3.0, "odak halkası (sayfa)"),
    ("solid.brand", "bg.surface", 3.0, "seçili onay kutusu"),
    ("icon.star", "bg.header", 1.0, "logo bandı (dekoratif)"),
]


# ------------------------------------------------------------------ renk matematiği

def oklch_to_linear_srgb(L: float, C: float, h: float) -> tuple[float, float, float]:
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def in_gamut(L: float, C: float, h: float) -> bool:
    return all(-1e-4 <= c <= 1 + 1e-4 for c in oklch_to_linear_srgb(L, C, h))


def luminance(L: float, C: float, h: float) -> float:
    r, g, b = (min(1.0, max(0.0, c)) for c in oklch_to_linear_srgb(L, C, h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(c1, c2) -> float:
    y1, y2 = luminance(*c1), luminance(*c2)
    hi, lo = max(y1, y2), min(y1, y2)
    return (hi + 0.05) / (lo + 0.05)


def to_hex(L: float, C: float, h: float) -> str:
    def enc(c):
        c = min(1.0, max(0.0, c))
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        return round(c * 255)
    return "#%02x%02x%02x" % tuple(enc(c) for c in oklch_to_linear_srgb(L, C, h))


# ------------------------------------------------------------------ jeton çözümleme

def load() -> dict:
    return json.loads(TOKENS.read_text("utf-8"))


def _walk(node: dict, path: list[str]):
    for k, v in node.items():
        if k.startswith("$"):
            continue
        if isinstance(v, dict) and "$value" in v:
            yield path + [k], v
        elif isinstance(v, dict):
            yield from _walk(v, path + [k])


def flatten(tokens: dict) -> dict[str, dict]:
    out = {}
    for path, tok in _walk(tokens, []):
        group_type = None
        node = tokens
        for p in path[:-1]:
            node = node[p]
            group_type = node.get("$type", group_type)
        tok = dict(tok)
        tok.setdefault("$type", group_type)
        out[".".join(path)] = tok
    return out


def value(flat: dict, name: str, mode: str):
    tok = flat[name]
    v = tok.get("$extensions", {}).get(MODES_KEY, {}).get(mode, tok["$value"]) if mode != "light" else tok["$value"]
    if isinstance(v, str) and v.startswith("{") and v.endswith("}"):
        return value(flat, v[1:-1], mode)
    return v


def color_tuple(v) -> tuple[float, float, float]:
    assert v["colorSpace"] == "oklch", v
    return tuple(v["components"])  # type: ignore[return-value]


def css_var(name: str) -> str:
    return "--" + name.replace(".", "-")


def css_value(tok_type: str, v, flat: dict) -> str:
    if isinstance(v, str) and v.startswith("{"):
        return f"var({css_var(v[1:-1])})"
    if tok_type == "color":
        L, C, h = v["components"]
        return f"oklch({L * 100:.1f}% {C:.3f} {h:g})"
    if tok_type == "dimension":
        return f"{v['value']}{v['unit']}"
    if tok_type == "fontFamily":
        return ", ".join(f'"{f}"' if " " in f else f for f in v)
    if tok_type == "duration":
        return f"{v['value']}{v['unit']}"
    return str(v)


def build_css(tokens: dict) -> str:
    flat = flatten(tokens)
    light, dark = [], []
    for name, tok in flat.items():
        t = tok["$type"]
        light.append(f"  {css_var(name)}: {css_value(t, tok['$value'], flat)};")
        d = tok.get("$extensions", {}).get(MODES_KEY, {}).get("dark")
        if d is not None:
            dark.append(f"  {css_var(name)}: {css_value(t, d, flat)};")
    body_dark = "\n".join("  " + l for l in dark)
    return (
        "/* tools/tokens.py tarafından web/tokens.json'dan üretildi; elle düzenlemeyin. */\n"
        ":root {\n  color-scheme: light;\n" + "\n".join(light) + "\n}\n"
        "@media (prefers-color-scheme: dark) {\n  :root:not([data-theme=\"light\"]) {\n    color-scheme: dark;\n"
        + body_dark + "\n  }\n}\n"
        ":root[data-theme=\"dark\"] {\n  color-scheme: dark;\n" + "\n".join(dark) + "\n}\n"
    )


def check(tokens: dict) -> list[str]:
    flat = flatten(tokens)
    problems = []
    for name, tok in flat.items():
        if tok["$type"] != "color":
            continue
        for mode in ("light", "dark"):
            v = value(flat, name, mode)
            if isinstance(v, dict) and not in_gamut(*color_tuple(v)):
                problems.append(f"[{mode}] {name} sRGB gamı dışında")
    for fg, bg, minimum, label in CONTRAST_PAIRS:
        for mode in ("light", "dark"):
            ratio = contrast(color_tuple(value(flat, fg, mode)), color_tuple(value(flat, bg, mode)))
            if ratio < minimum:
                problems.append(f"[{mode}] {label}: {fg} / {bg} = {ratio:.2f} (en az {minimum})")
    return problems


def report(tokens: dict) -> str:
    flat = flatten(tokens)
    rows = []
    for fg, bg, minimum, label in CONTRAST_PAIRS:
        r = [contrast(color_tuple(value(flat, fg, m)), color_tuple(value(flat, bg, m))) for m in ("light", "dark")]
        rows.append(f"  {label:<34} açık {r[0]:5.2f}  koyu {r[1]:5.2f}  (≥{minimum})")
    return "\n".join(rows)


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tokens = load()
    problems = check(tokens)
    print(report(tokens))
    if problems:
        print("\nSORUNLAR:\n  " + "\n  ".join(problems))
        return 1
    if "--check" not in argv:
        CSS_OUT.write_text(build_css(tokens), "utf-8")
        print(f"\n{CSS_OUT.relative_to(ROOT)} yazıldı.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
