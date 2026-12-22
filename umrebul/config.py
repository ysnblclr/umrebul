import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("UMREBUL_DATA", ROOT / "data"))
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "umrebul.sqlite3"
SOURCES_FILE = ROOT / "sources.json"
WEB_DIR = ROOT / "web"

USER_AGENT = os.environ.get(
    "UMREBUL_USER_AGENT",
    "UmreBulBot/0.1 (+umre turu karsilastirma; robots.txt'ye uyar)",
)
REQUEST_DELAY_SECONDS = float(os.environ.get("UMREBUL_DELAY", "2"))
CACHE_TTL_SECONDS = int(os.environ.get("UMREBUL_CACHE_TTL", str(6 * 3600)))

# İsteğe bağlı yapay zeka çıkarıcısı (ANTHROPIC_API_KEY tanımlıysa devreye girer)
LLM_MODEL = os.environ.get("UMREBUL_LLM_MODEL", "claude-opus-5-5")
LLM_ENABLED = os.environ.get("UMREBUL_LLM", "auto")  # auto | off

# Kur alınamazsa kullanılacak yedek değerler (1 birim = ? TL)
FALLBACK_RATES = {"USD": 44.0, "EUR": 51.0, "SAR": 11.73, "TRY": 1.0}

DIYANET_AGENCY_LIST_URL = (
    "https://hacumre.diyanet.gov.tr/Documents/"
    "2026-2027%20UMRE%20S%C3%96ZLE%C5%9EMES%C4%B0%20%C4%B0MZALAYAN%20ACENTALAR.pdf"
)
