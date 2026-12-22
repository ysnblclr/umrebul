"""Arayüz kurallarının otomatik denetimi (docs/ARAYUZ_KURALLARI.md): renk, karakter, CSS katmanı, erişilebilirlik."""
import re
import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import tokens  # noqa: E402

WEB = ROOT / "web"
PAGES = ["index.html", "admin.html"]
SCRIPTS = ["app.js", "admin.js", "lib.js", "arama.js", "veri.js"]
# Emoji, dekoratif semboller, ok işaretleri ve uzun/orta tire
FORBIDDEN = re.compile("[–—←-⇿☀-➿⭐✅❌\U0001F300-\U0001FAFF]")


def html(name: str) -> BeautifulSoup:
    return BeautifulSoup((WEB / name).read_text("utf-8"), "lxml")


# ------------------------------------------------------------------ renk jetonları
def test_tokens_meet_wcag_contrast_in_both_themes():
    assert tokens.check(tokens.load()) == []


def test_tokens_css_is_up_to_date():
    assert (WEB / "tokens.css").read_text("utf-8") == tokens.build_css(tokens.load())


def test_styles_use_tokens_not_raw_colors():
    css = re.sub(r"/\*.*?\*/", "", (WEB / "styles.css").read_text("utf-8"), flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|oklch\(", css)


def test_cascade_layers_and_no_important_outside_reduced_motion():
    css = (WEB / "styles.css").read_text("utf-8")
    assert "@layer reset, tokens, base, layout, components, utilities;" in css
    code = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert not [l for l in code.splitlines() if "!important" in l and "transition" not in l]


# ------------------------------------------------------------------ karakter temizliği
@pytest.mark.parametrize("name", PAGES + SCRIPTS)
def test_no_emoji_or_long_dashes(name):
    hits = sorted(set(FORBIDDEN.findall((WEB / name).read_text("utf-8"))))
    assert not hits, f"{name}: {hits}"


def test_dropdown_threshold_is_six():
    assert "const MAX_RADIOS = 6;" in (WEB / "lib.js").read_text("utf-8")


# ------------------------------------------------------------------ statik erişilebilirlik
@pytest.mark.parametrize("name", PAGES)
def test_document_basics(name):
    soup = html(name)
    assert soup.html.get("lang") == "tr"
    assert soup.title and soup.title.string.strip()
    assert len(soup.find_all("h1")) == 1
    assert soup.find("meta", attrs={"name": "viewport"})
    assert soup.find("a", class_="skip-link")
    assert soup.find(attrs={"role": "status"}), "canlı bildirim bölgesi yok"


@pytest.mark.parametrize("name", PAGES)
def test_every_form_control_has_a_label(name):
    soup = html(name)
    for el in soup.find_all(["input", "select", "textarea"]):
        if el.get("type") == "hidden":
            continue
        labelled = (el.get("id") and soup.find("label", attrs={"for": el["id"]})) or el.find_parent("label") \
            or el.get("aria-label") or el.get("aria-labelledby")
        assert labelled, f"{name}: etiketsiz alan {el}"


@pytest.mark.parametrize("name", PAGES)
def test_every_button_has_an_accessible_name(name):
    for b in html(name).find_all("button"):
        assert b.get_text(strip=True) or b.get("aria-label"), f"{name}: adsız düğme {b}"


@pytest.mark.parametrize("name", PAGES)
def test_dialogs_are_labelled_and_have_close(name):
    for d in html(name).find_all("dialog"):
        assert d.get("aria-labelledby") and html(name).find(id=d["aria-labelledby"])
        assert d.find(attrs={"data-close": True})


@pytest.mark.parametrize("name", PAGES)
def test_icons_are_hidden_from_screen_readers(name):
    for svg in html(name).find_all("svg"):
        assert svg.get("aria-hidden") == "true" or svg.get("role") == "img"


def test_generated_markup_hides_icons_and_marks_new_tabs():
    for name in ("app.js", "admin.js"):
        js = (WEB / name).read_text("utf-8")
        for m in re.finditer(r'target="_blank"', js):
            window = js[m.start(): m.start() + 600]
            assert 'rel="noopener' in window and "yeni sekmede açılır" in window, f"{name}: yeni sekme uyarısı eksik"
    assert 'aria-hidden="true" focusable="false"><use href="#i-${id}"' in (WEB / "app.js").read_text("utf-8")


@pytest.mark.parametrize("page,script", [("index.html", "app.js"), ("admin.html", "admin.js")])
def test_all_used_icons_exist_in_sprite(page, script):
    defined = {s["id"][2:] for s in html(page).find_all("symbol")}
    used = set(re.findall(r'icon\("([a-z-]+)"', (WEB / script).read_text("utf-8")))
    assert used <= defined, f"{script}: tanımsız simge {used - defined}"
