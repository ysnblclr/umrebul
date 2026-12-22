# UmreBul Platform Planı

Amaç: tek seferlik bir tarayıcı betiğini, kendi kendine çalışan, izlenebilen ve test edilmiş bir platforma dönüştürmek.

## 1. Platformun parçaları

```
                ┌──────────────────────── Platform ────────────────────────┐
 Acente siteleri │  Tarama motoru (umrebul.engine)                          │
 Diyanet PDF  ──►│   zamanlayıcı → iş kuyruğu → getirici → çıkarıcı →        │
 Şikayetvar      │   kalite kapısı → kaydedici → sağlık/uyarı                │
 Acente beslemesi│                         │                                 │
 (JSON feed)  ──►│                    SQLite (göçlerle sürümlenen şema)      │
                 │                         │                                 │
                 │  API v1 (FastAPI)  ─────┼──── Yönetim API (yetkili)       │
                 │      │                                   │                │
                 │  Arama arayüzü (/)                 Yönetim paneli (/admin)│
                 └──────────────────────────────────────────────────────────┘
```

| Parça | Görev |
|---|---|
| Tarama motoru | Kaynakları zamanında, nazikçe, hatalara dayanıklı biçimde tarar; her çalışmayı kaydeder |
| Kalite kapısı | Şüpheli veriyi (yıl fiyat sanılmış, geçmiş tarih, aşırı fiyat) yayına almadan karantinaya alır |
| Sağlık ve uyarılar | Tur sayısı birden düşen, engellenen, art arda hata veren kaynakları işaretler, otomatik duraklatır |
| Acente beslemesi | Acenteler turlarını standart JSON ile verebilir; bot korumalı ve JavaScript'li siteler için çözüm |
| API v1 | Sürümlü, belgeli (`/docs`) genel API |
| Yönetim paneli | Kaynak durumu, çalıştırma geçmişi, kalite sorunları, uyarılar, "şimdi tara", "URL dene" |
| Paketleme | `pyproject.toml`, `umrebul` komutu, `.bat` dosyaları, Dockerfile + docker-compose (web + motor) |

## 2. Tarama motoru tasarımı

### 2.1 Akış

1. **Zamanlayıcı**: her kaynak için `frequency_hours` (varsayılan 6). Son başarılı çalışmanın üstünden bu süre geçtiyse ve kaynak duraklatılmamışsa "zamanı gelmiş" sayılır.
2. **Çalıştırma (run)**: zamanı gelen kaynaklar tek bir çalıştırmada toplanır; her kaynak bir **görev (task)** olur. Çalıştırma ve görevler veritabanına yazılır (başlangıç, bitiş, sayfa, tur, hata, süre).
3. **Sınır (frontier)**: her görevin kendi URL kuyruğu: başlangıç adresleri, isteğe bağlı sitemap, bağlantı izleme (derinlik, izin/yasak kalıpları, sayfa sınırı), URL normalleştirme (parça, `utm_*` atılır).
4. **Getirici**: robots.txt ve `Crawl-delay`; alan adı başına ortak bekleme; koşullu istek (ETag / Last-Modified → 304); 5xx ve zaman aşımında üstel geri çekilme; 429'da `Retry-After`; bot koruması tespiti.
5. **Görüntüleyici (isteğe bağlı)**: `render: "browser"` kaynaklar için Playwright ile başsız Chromium. Kurulu değilse görev "görüntüleyici yok" uyarısıyla biter.
6. **Çıkarım**: mevcut katmanlı çıkarıcılar (adaptör, PDF, tablo, kart, yapay zeka) + detay sayfası zenginleştirme + besleme (feed).
7. **Kalite kapısı**: kurallar (aşağıda). Hata seviyesindeki tur yayınlanmaz, uyarılar turla birlikte saklanır.
8. **Kaydedici**: yeni / değişen / kalkan tur sayıları, fiyat geçmişi.
9. **Sağlık**: önceki başarılı göreve göre tur sayısı %50'den fazla düştüyse veya sıfırlandıysa uyarı; art arda 3 hatada kaynak `2^n` saat (en çok 48) duraklatılır.
10. **Yarıda kalma kurtarması**: süren çalıştırma 30 saniyede bir nabız yazar. Süreç tarama sırasında kapanırsa
    (Docker Desktop'ta Stop, bilgisayarın kapanması) nabız durur; 3 dakikadan eski nabızlı "sürüyor" çalıştırma,
    zamanlayıcının bir sonraki adımında ya da yönetim paneli açılınca "yarıda kaldı" olarak kapatılır. Yarıda kalan
    en son deneme zamanlamada sayılmaz, kaynak hemen yeniden taranır; art arda ikinci kez yarıda kalırsa normal
    sıklığına döner (süreci çökerten bir kaynak sonsuz döngüye girmesin). Başka bir süreçte gerçekten süren tarama
    nabız attığı için etkilenmez.

### 2.2 Kalite kuralları

| Kural | Seviye | Açıklama |
|---|---|---|
| `fiyat_araligi` | hata | Kişi başı 300-25.000 USD dışı |
| `fiyat_yil_gibi` | uyarı | 2020-2035 arası tam sayı fiyat (yıl karışmış olabilir) |
| `oda_sirasi` | uyarı | 2 kişilik oda, 4 kişilikten ucuz |
| `gecmis_tarih` | hata | Gidiş tarihi geçmişte |
| `uzak_tarih` | uyarı | Gidiş 18 aydan uzak |
| `sure_tutarsiz` | uyarı | Tarih aralığı ile gün sayısı 2 günden fazla farklı |
| `gece_toplami` | uyarı | Mekke + Medine geceleri toplamı tur gecesini aşıyor |
| `sure_araligi` | hata | 3 günden kısa veya 60 günden uzun |
| `kaynak_aykiri` | uyarı | Gecelik fiyat, kaynağın ortancasının 3 katından fazla veya üçte birinden az |

### 2.3 Veri modeli (yeni tablolar)

`crawl_runs`, `crawl_tasks`, `fetch_log` (ETag, son durum, art arda hata), `quality_issues`, `alerts`, `source_state` (duraklatma, art arda hata, son başarı). Şema `PRAGMA user_version` ile sürümlenir; göçler sırayla uygulanır.

## 3. Test stratejisi

| Katman | Kapsam | Araç |
|---|---|---|
| Birim | Ayrıştırıcılar (fiyat, tarih, süre, mesafe, havayolu, rota), normalleştirme, puanlama, kalite kuralları, kayıt defteri, Şikayetvar | pytest, parametreli vakalar |
| Çıkarıcı | Her site kalıbı için gerçekçi HTML fikstürü (kart ızgarası, tablo, data-attribute, Next.js gömülü veri, PDF metni) | pytest + `tests/fixtures/` |
| Motor | Sınır, getirici (robots, 304, yeniden deneme, 429, bot koruması, devre kesici), zamanlayıcı, sağlık, uçtan uca çalıştırma | `httpx.MockTransport` ile sahte siteler; ağ yok |
| API | Arama filtreleri, sıralama, sayfalama, meta, acenteler, yönetim yetkisi, "URL dene" | FastAPI TestClient, geçici veritabanı |
| Arayüz kuralları | Kontrast, ham renk yok, emoji/uzun tire yok, katmanlar | pytest |
| JavaScript | Saf yardımcılar (biçimlendirme, filtre durumu, URL) | `node --test` |
| Uçtan uca | Gerçek tarayıcıda arama, filtre, diyalog, karşılaştırma, klavye odağı | Playwright (kuruluysa) |
| Canlı sözleşme | Her gerçek kaynaktan en az 1 tur çıkıyor mu | `pytest -m network` (varsayılan kapalı) |

Hedef: çekirdek modüllerde %85+ satır kapsamı (pytest-cov).

## 4. Çalıştırma

| Dosya | İş |
|---|---|
| `baslat.bat` | İlk seferde sanal ortamı kurar, gerekirse ilk taramayı yapar, sunucuyu açar ve tarayıcıyı başlatır |
| `tara.bat` | Tüm kaynakları bir kez tarar |
| `motor.bat` | Tarama motorunu sürekli çalıştırır (zamanı gelen kaynakları tarar) |
| `test.bat` | Tüm testleri kapsam raporuyla çalıştırır |
| `docker-baslat.bat` / `docker-durdur.bat` | Docker Desktop'ta tek konteyner (web + motor) başlatır / durdurur |
| `docker-guncelle.bat` / `docker-kaldir.bat` | İmajı yeniden derler / konteyneri ve imajı kaldırır |

Docker'da disk kararları:

- Taban `python:3.12-alpine`, özetiyle (digest) sabit; bu bilgisayardaki diğer imajlarla aynı katmanlar paylaşılır.
- Tek aşamalı derleme: kütüphaneler tek katmanda, pip önbelleği ve bayt kodu olmadan kurulur. Çok aşamalı
  derleme burada imajı küçültmüyor, yalnızca derleme önbelleğinde ~40 MB kopya bırakıyordu.
- Web ve motor tek konteynerde (iki konteyner aynı veritabanını kilitlemek için yarışırdı ve bellek iki katına çıkardı).
- Sayfa önbelleği gzip ile sıkıştırılır, 2 günden eski dosyalar her taramadan önce silinir.
- Günlük dosyası 2 x 2 MB ile sınırlı; bellek sınırı 384 MB.
- Bağlantı noktası yalnızca 127.0.0.1'e açık; konteyner içinde köprü ağı `UMREBUL_LOCAL_NETS` ile yerel sayılır.

## 5. Yol haritası (bu teslim dışında)

- PostgreSQL (çok kullanıcılı yayın için), Redis kuyruğu
- Fiyat alarmı ve e-posta bildirimi
- Acente paneli (kendi turlarını girme, besleme doğrulama raporu)
- OCR ile görsel PDF okuma
