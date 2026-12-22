"""Mekke/Medine otel kataloğu ve bölge tahminleri.

Mesafeler yürüme mesafesi olarak YAKLAŞIKTIR (Harem'in en yakın kapısına).
Sitede mesafe yazmıyorsa kullanılır ve arayüzde "katalog" / "bölge tahmini" diye etiketlenir.
Yeni otel eklemek için listeye satır eklemek yeterli.
"""
from __future__ import annotations

import re

from .textutil import fold

# (eşleşme kalıbı [fold edilmiş], görünen ad, şehir, yıldız, yaklaşık mesafe m)
CATALOG: list[tuple[str, str, str, int | None, int]] = [
    # --- Mekke: Ebrac el-Beyt (Saat Kulesi) kompleksi
    (r"raffles makkah", "Raffles Makkah Palace", "mekke", 5, 50),
    (r"fairmont", "Fairmont Makkah Clock Royal Tower", "mekke", 5, 100),
    (r"swiss ?otel al maqam|swissotel al maqam", "Swissôtel Al Maqam", "mekke", 5, 100),
    (r"swiss ?otel makkah|swissotel makkah", "Swissôtel Makkah", "mekke", 5, 100),
    (r"pullman zam ?zam makkah|pullman zamzam mekke", "Pullman ZamZam Makkah", "mekke", 5, 100),
    (r"al marwa rayhaan|marwa rayhan", "Al Marwa Rayhaan by Rotana", "mekke", 5, 100),
    (r"movenpick.*hajar|hajar tower", "Mövenpick Hajar Tower", "mekke", 5, 100),
    (r"dar al tawhid|dar al tauhid", "Dar Al Tawhid InterContinental", "mekke", 5, 50),
    (r"hilton suites makkah", "Hilton Suites Makkah", "mekke", 5, 150),
    (r"makkah hilton|hilton makkah convention", "Makkah Hilton", "mekke", 5, 200),
    (r"al safwah royale|safwah royale orchid", "Al Safwah Royale Orchid", "mekke", 5, 100),
    (r"elaf kinda", "Elaf Kinda", "mekke", 5, 150),
    (r"anjum (?:hotel )?makkah|\banjum\b", "Anjum Hotel Makkah", "mekke", 5, 200),
    # --- Mekke: Cebel-i Ömer
    (r"conrad makkah", "Conrad Makkah", "mekke", 5, 300),
    (r"hyatt regency makkah", "Hyatt Regency Makkah", "mekke", 5, 300),
    (r"jabal omar marriott|marriott.*jabal omar", "Jabal Omar Marriott", "mekke", 5, 500),
    (r"address jabal omar", "Address Jabal Omar", "mekke", 5, 400),
    (r"doubletree.*jabal omar", "DoubleTree by Hilton Jabal Omar", "mekke", 4, 450),
    (r"sheraton makkah", "Sheraton Makkah Jabal Al Kaaba", "mekke", 5, 550),
    # --- Medine: Merkeziye
    (r"anwar al madinah|anwar al medina", "Anwar Al Madinah Mövenpick", "medine", 5, 80),
    (r"oberoi madina", "The Oberoi Madinah", "medine", 5, 50),
    (r"dar al taqwa", "Dar Al Taqwa", "medine", 5, 50),
    (r"pullman zam ?zam madina|pullman zamzam medine", "Pullman ZamZam Madinah", "medine", 5, 150),
    (r"madinah hilton|hilton madinah", "Madinah Hilton", "medine", 5, 100),
    (r"crowne plaza madinah", "Crowne Plaza Madinah", "medine", 5, 200),
    (r"shaza (?:al )?madina", "Shaza Al Madina", "medine", 5, 150),
    (r"frontel al harithia|al harithia", "Frontel Al Harithia", "medine", 5, 100),
    (r"dallah taibah", "Dallah Taibah", "medine", 4, 200),
    (r"al aqeeq madinah|aqeeq madina", "Al Aqeeq Madinah", "medine", 4, 250),
]
_CATALOG_RX = [(re.compile(p), name, city, stars, dist) for p, name, city, stars, dist in CATALOG]

# Bölge → yaklaşık mesafe (m). Site ve katalog yoksa son çare.
AREAS: list[tuple[str, str, str, int]] = [
    (r"ebrac|abraj|saat kulesi|clock tower", "Ebrac el-Beyt", "mekke", 100),
    (r"cebel-?i ?omer|jabal omar|cebeli omer", "Cebel-i Ömer", "mekke", 450),
    (r"ibrahim (?:el|al)? ?halil|ibrahim al khalil", "İbrahim Halil Cd.", "mekke", 900),
    (r"misfala|misfalah", "Misfala", "mekke", 1000),
    (r"ecyad|ajyad", "Ecyad", "mekke", 700),
    (r"hindaviye|hindawiyah|hindawiya", "Hindaviye", "mekke", 1500),
    (r"kudey|kudai", "Kudey", "mekke", 2500),
    (r"aziziye|azizia|aziziyah", "Aziziye", "mekke", 5000),
    (r"\bsise\b|shisha|shesha", "Şişe", "mekke", 4500),
    (r"merkeziye|markaziya|merkezi bolge|central area", "Merkeziye", "medine", 300),
]
_AREAS_RX = [(re.compile(p), name, city, dist) for p, name, city, dist in AREAS]


def match_hotels(folded: str) -> list[dict]:
    """Metinde geçen katalog otellerini konum sırasıyla döner."""
    found = []
    for rx, name, city, stars, dist in _CATALOG_RX:
        m = rx.search(folded)
        if m:
            found.append({"pos": m.start(), "name": name, "city": city, "stars": stars, "distance_m": dist})
    found.sort(key=lambda h: h["pos"])
    return found


def catalog_lookup(name: str | None) -> dict | None:
    if not name:
        return None
    hits = match_hotels(fold(name))
    return hits[0] if hits else None


def match_area(folded: str, city: str) -> tuple[str, int] | None:
    for rx, name, c, dist in _AREAS_RX:
        if c == city and rx.search(folded):
            return name, dist
    return None
