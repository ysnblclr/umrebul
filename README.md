# UmreBul

obilet tarzı umre turu arama platformu. Türkiye'nin en büyük 20 umre acentesinin ve Diyanet'in sitelerini
düzenli olarak tarar; her turun fiyatını, otellerini, Harem'e mesafesini, uçuşunu, dahil/hariç hizmetlerini ve
şartlarını ortak bir biçime çevirir, Şikayetvar memnuniyet oranıyla birlikte açıklanabilir bir puanla sıralar.

- Analiz ve gereksinimler: [docs/ANALIZ.md](docs/ANALIZ.md)
- Platform ve tarama motoru planı: [docs/PLATFORM_PLANI.md](docs/PLATFORM_PLANI.md)
- Acente veri beslemesi biçimi: [docs/FEED.md](docs/FEED.md)
- Arayüz kuralları ve uygulanışı: [docs/ARAYUZ_KURALLARI.md](docs/ARAYUZ_KURALLARI.md)
- PR, otomatik kontroller ve yayın: [docs/CI.md](docs/CI.md)

## Çalıştırma

İki yol var; ikisi de aynı 8840 bağlantı noktasını kullanır, aynı anda yalnızca biri açık olmalı.

### Docker Desktop ile (önerilen)

| Dosya | Ne yapar |
|---|---|
| `docker-baslat.bat` | İlk seferde imajı derler, konteyneri başlatır, tarayıcıyı açar |
| `docker-durdur.bat` | Konteyneri durdurur (veriler korunur) |
| `docker-guncelle.bat` | Kod değiştiyse imajı yeniden derler, eski imajı siler |
| `docker-kaldir.bat` | Konteyneri ve imajı kaldırır; isterseniz verileri de |

Başlattıktan sonra Docker Desktop > Containers listesinde **umrebul** görünür; oradan Start/Stop ile açıp
kapatabilir, Logs sekmesinden motorun taramalarını izleyebilirsiniz.

Diskte kapladığı yer:

- İmaj 127 MB görünür, ama bunun 62 MB'ı bu bilgisayarda zaten bulunan `python:3.12-alpine` tabanıyla
  ortaktır. UmreBul'a özgü kısım yaklaşık 64 MB.
- Veri birimi (`umrebul-veri`) yaklaşık 40 MB: veritabanı yaklaşık 4 MB, gerisi sıkıştırılmış sayfa önbelleği.
  Önbellek 2 günden eski sayfaları kendisi siler.
- Bellek sınırı 384 MB; olağan kullanım yaklaşık 50 MB.
- Günlük dosyası en fazla 2 x 2 MB.

İlk açılışta hazır bir veritabanı yüklenir, turlar hemen görünür. Motor her 5 dakikada bir zamanı gelen
kaynakları tarar; her kaynak varsayılan olarak 6 saatte bir taranır.

Uygulama yalnızca bu bilgisayardan açılır (`127.0.0.1:8840`). Telefondan ya da başka bir cihazdan erişmek için
`docker-compose.yml` içindeki açıklamaları izleyin ve yönetim paneli için mutlaka `UMREBUL_ADMIN_TOKEN` tanımlayın.

### Doğrudan Windows'ta

| Dosya | Ne yapar |
|---|---|
| `baslat.bat` | Gerekirse Python ortamını kurar, ilk taramayı yapar, sunucuyu ve tarama motorunu açar |
| `tara.bat` | Tüm kaynakları hemen tarar ve durum tablosunu gösterir |
| `motor.bat` | Yalnızca tarama motorunu çalıştırır (sunucusuz) |
| `test.bat` | Python ve JavaScript testlerini çalıştırır, kapsam raporu üretir (`data\kapsam\index.html`) |

Adresler: arama http://localhost:8840, yönetim http://localhost:8840/admin, API belgeleri http://localhost:8840/docs

### İnternette (sunucusuz yayın)

Spacefast statik site barındırır, Python sunucusu çalıştırmaz. Bu yüzden yayına arayüz ve güncel turların JSON hâli
gider; arama, puanlama ve sıralama tarayıcıda yapılır (`web/arama.js`, sunucuyla aynı sonuç verdiği testle denetlenir).
Yönetim paneli ve tarama motoru yayına girmez. Çıktıyı üretmek için: `python -m umrebul.cli export --out dist`

## Komut satırı

```bash
.venv\Scripts\python -m umrebul.cli --help
```

| Komut | Ne yapar |
|---|---|
| `umrebul crawl [--source ID] [--due] [--workers 6] [--no-cache]` | Şimdi tarar; `--due` yalnızca zamanı gelenleri |
| `umrebul export [--out dist]` | Sunucusuz yayın dosyalarını üretir |
| `umrebul worker [--interval 60] [--workers 4]` | Sürekli tarama motoru |
| `umrebul serve [--scheduler] [--host] [--port 8840]` | Web sunucusu; `--scheduler` ile motor da içinde çalışır |
| `umrebul status` | Kaynak başına durum, son tarama, sonraki tarama, tur sayısı |
| `umrebul test-url URL [--source ID] [--all-umre]` | Bir adresten tur çıkarmayı dener, kaydetmez |
| `umrebul feed-validate URL_VEYA_DOSYA` | Acente beslemesini doğrular |
| `umrebul registry` | Diyanet yetkili acente listesini (640 acente) günceller |
| `umrebul add URL` | Yeni site için `sources.json` girdisi önerir |

`umrebul` komutu `pip install -e .` ile kurulur; kurmadan `python -m umrebul.cli` aynı işi yapar.

## Platform

```
sources.json ─▶ zamanlayıcı (kaynak başına sıklık, hata sonrası bekletme)
                  └▶ çalıştırıcı (aynı anda N site, çalıştırma kilidi)
                       └▶ kaynak hattı
                            ├ sınır (frontier): derinlik, adres normalleştirme, izin/yasak kalıpları, önce PDF
                            ├ getirici: robots.txt + Crawl-delay, site başına ortak hız sınırı, ETag/304,
                            │           üstel geri çekilme, 429 Retry-After, bot duvarı algılama, gzip önbellek
                            ├ çıkarıcılar: besleme | adaptör | Diyanet PDF | tablo | kart | detay | [yapay zeka]
                            ├ normalleştirme: TCMB kuru, otel kataloğu, Diyanet yetki doğrulaması
                            └ kalite kapısı: yayın / karantina / uyarı
                       └▶ sağlık: düşüş uyarısı, 3 hatadan sonra otomatik bekletme (2^(n-2) saat, en çok 48)
SQLite (WAL, sürümlü göç) ◀─ turlar, fiyat geçmişi, çalıştırmalar, görevler, kalite, uyarılar, kaynak durumu
FastAPI ─▶ /api/v1 (genel)  ·  /api/admin (yönetim)  ·  /health  ·  / ve /admin arayüzleri
```

Başarısız bir tarama mevcut turları silmez; 72 saattir hiçbir taramada görülmeyen turlar gösterilmez.
Uygulama tarama sırasında kapatılırsa (Docker Desktop'ta Stop gibi) o çalıştırma bir sonraki açılışta
"yarıda kaldı" olarak kapanır ve yarıda kalan kaynaklar hemen yeniden taranır.

**Yönetim paneli** (`/admin`): özet göstergeler, kaynak tablosu (son 10 taramanın tur eğilimi, durum,
sonraki tarama, şimdi tara / beklet / sürdür / kapat), çalıştırma geçmişi ve görev ayrıntıları, kalite
sorunları, uyarılar ve kaydetmeden "URL dene".

## Testler

```bash
.venv\Scripts\python -m pytest -q --cov=umrebul
```

```bash
node --test tests/js/*.test.js
```

| Klasör | Kapsam |
|---|---|
| `tests/unit` | Metin ayrıştırma (95 durum), çıkarıcılar, puanlama, kalite kuralları, sınır, besleme, veritabanı, CLI |
| `tests/engine` | Getirici (robots, hız sınırı, 304, geri çekilme, 429, önbellek), kaynak hattı, çalıştırıcı, zamanlayıcı |
| `tests/api` | Genel API ve yönetim API'si (yetki, Docker ağı, işlemler, önizleme) |
| `tests/ui` | Arayüz kuralları: tasarım jetonları ve kontrast, katmanlar, etiketler, iletişim kutuları, emoji yasağı |
| `tests/js` | Arayüz yardımcıları ve tarayıcı araması (Node test koşucusu) |
| `tests/network` | Canlı siteler; varsayılan olarak atlanır, `pytest -m network` ile çalışır |
| `tests/test_packaging.py` | .bat dosyaları, Dockerfile, docker-compose ve bağımlılık sabitlemeleri |

Testler ağa çıkmaz: siteler `httpx.MockTransport` ile taklit edilir, örnek sayfalar `tests/fixtures` altındadır.

## En büyük 20 acente ve Şikayetvar

Türkiye'de firmaların götürdüğü umreci sayısı resmi olarak yayımlanmıyor. `tools/rank_firms.py` büyüklüğü
kamuya açık dolaylı göstergelerle sıralar: bir umre dizinindeki aktif tur sayısı ve Google yorum sayısı
(`research/firmalar.json`), ayrıca THY'nin "hac ve umrede en fazla yolcu taşıyan özel acente" ödülü.

Her acentenin Şikayetvar marka sayfasından yalnızca toplam sayılar alınır: puan (yıldız dağılımının ortalaması),
memnuniyet (4-5 yıldız payı; Şikayetvar bunları "çözüldü" sayar), toplam ve son 12 ay şikâyet sayısı.
Şikâyet metinleri ve kullanıcı bilgisi alınmaz; robots.txt'nin yasakladığı adreslere gidilmez. 20'den az
değerlendirmesi olan acentelerde puanın etkisi orantılı olarak azaltılır. Ticari yayından önce Şikayetvar'dan
izin alınması önerilir.

## Yeni acente eklemek

1. `umrebul add https://acente.com` çıktısını `sources.json` içine ekleyin.
2. `umrebul test-url https://acente.com/umre` ile deneyin ya da yönetim panelinde "URL dene" görünümünü kullanın.
3. Tur bulunmazsa: site yapısal veri sunuyorsa `umrebul/extractors/adapters.py` içine küçük bir adaptör yazın;
   site bot korumalıysa acenteden besleme isteyin ([docs/FEED.md](docs/FEED.md)); site yalnızca JavaScript ile
   çalışıyorsa kaynağa `"render": "browser"` ekleyip Playwright kurun (`pip install playwright` ve
   `playwright install chromium`, yaklaşık 300 MB; Docker imajına bu yüzden eklenmedi).

**Yapay zeka çıkarıcısı (isteğe bağlı):** kurallı çıkarıcılar bir sayfada tur bulamazsa ve `ANTHROPIC_API_KEY`
tanımlıysa Claude (`claude-opus-5-5`, yapılandırılmış JSON çıktısı) devreye girer. `pip install anthropic` gerekir;
kapatmak için `UMREBUL_LLM=off`. Bu yol canlı API ile test edilmedi.

## Ayarlar (ortam değişkenleri)

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `UMREBUL_DATA` | `./data` (Docker'da `/data`) | Veritabanı ve önbellek klasörü |
| `UMREBUL_SOURCES` | `sources.json` | Kaynak listesi |
| `UMREBUL_SCHEDULER` | kapalı (Docker'da `1`) | Sunucunun içinde tarama motorunu çalıştırır |
| `UMREBUL_INTERVAL` | `60` (Docker'da `300`) | Zamanlayıcının kaç saniyede bir bakacağı |
| `UMREBUL_WORKERS` | `4` (Docker'da `3`) | Aynı anda taranan site sayısı |
| `UMREBUL_DELAY` | `2` | Aynı siteye istekler arası saniye (robots.txt daha uzun isterse o uygulanır) |
| `UMREBUL_CACHE_TTL` | `21600` | Önbellek süresi (saniye) |
| `UMREBUL_ADMIN_TOKEN` | boş | Tanımlıysa yönetim için Bearer belirteç gerekir |
| `UMREBUL_LOCAL_NETS` | boş (Docker'da köprü ağı) | Belirteçsiz yönetime izin verilen ağlar (bu bilgisayar dışında) |
| `UMREBUL_LLM` / `UMREBUL_LLM_MODEL` | `auto` / `claude-opus-5-5` | Yapay zeka çıkarıcısı |

## Bilinen sınırlar

- Diyanet'in bazı broşürleri yalnızca görsel PDF; OCR olmadan okunamıyor. Kaynaklar ekranında gösteriliyor.
- Cloudflare korumalı siteler (ör. Toprak Turizm) bazen engelliyor; engellenince mevcut turlar korunur, yönetim
  panelinde uyarı çıkar. Kalıcı çözüm acente beslemesi.
- Turları tamamen JavaScript ile yükleyen siteler (Ecmain, Nil Tur) tarayıcı motoru olmadan okunamıyor.
- Bazı acenteler yalnızca tarihsiz fiyat tablosu yayımlıyor; bu turlar "Tarih belirtilmemiş" diye gösterilir.
- Sitelerin kendi verisi hatalı olabiliyor; kalite kapısı akla aykırı değerleri karantinaya alır ama her şeyi
  yakalayamaz. Kesin bilgi için arayüzden acentenin sayfasına gidilmelidir.
- Otel kataloğundaki ve bölge tahminindeki mesafeler yaklaşıktır, arayüzde etiketlidir.
