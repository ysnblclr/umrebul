# UmreBul — Analiz, Şartname ve Plan

> obilet tarzı umre turu arama ve karşılaştırma motoru.
> Umre acentelerinin sitelerini tarar, tur şartlarını ve özelliklerini ortak bir formata çevirir, puanlar ve sıralar.

Tarih: 11 Ekim 2026

---

## 1. Problem

Umre turu almak isteyen biri bugün:

- 10–20 acente sitesini tek tek açıyor; her site fiyatı, oteli ve süreyi farklı biçimde yazıyor.
- "Harem'e 400 m", "3 dk yürüme", "Şişe bölgesi servisli" gibi ifadeleri karşılaştırmakta zorlanıyor.
- Fiyata nelerin dahil olduğunu (vize, uçak, yemek, ziyaret, çıkış harcı…) detay sayfalarında arıyor.
- Acentenin Diyanet yetkisi olup olmadığını ayrıca araştırmak zorunda kalıyor.

**Hedef:** Tek arama kutusundan "Ankara kalkışlı, Kasım'da, 14 gün civarı, 4 kişilik oda, Harem'e 500 m'den yakın" gibi bir sorguyu yanıtlayan ve sonuçları şeffaf bir puanla sıralayan sistem.

## 2. Pazar ve Rakip Analizi

| Oyuncu | Ne yapıyor | Not |
|---|---|---|
| Acente siteleri (Altınyol, Vahdet, Hacılar, Hasene, …) | Kendi turlarını listeliyor | Formatlar tamamen farklı |
| Diyanet Hac ve Umre Genel Müdürlüğü | Kendi turlarını PDF broşürle duyuruyor | En büyük tekil sağlayıcı, fiyatları USD |
| umredunyasi.com | Tur karşılaştırma platformu (rakip) | Acentelerin kendi girdiği veriye dayanıyor |
| obilet / enuygun | Otobüs/uçak araması | Umre kapsamı yok; UX referansı |

**Farkımız:**
1. Acentenin veri girmesini beklemeden sitelerden otomatik toplamak.
2. Diyanet'in resmi yetkili acente listesiyle **otomatik yetki doğrulaması** yapmak.
3. Açıklanabilir puan: her tur için puanın nereden geldiği (fiyat, mesafe, uçuş, dahil hizmetler, güven) gösterilir.
4. Kullanıcı profiline göre sıralama: Dengeli / Bütçe / Konfor / Yaşlı-Engelli dostu.

## 3. Veri Kaynakları Analizi (gerçek siteler incelendi)

| Kaynak | Format | Erişim | Çıkarım stratejisi |
|---|---|---|---|
| hacumre.diyanet.gov.tr (tur broşürleri) | PDF tablo: "10. TUR 27.08.2026 02-04 EKİM 2026 … 1450 N021310D 1495 … 1575 …" | Açık, robots izinli | Özel PDF ayrıştırıcı (banka kodu harfi D/C/B = 4/3/2 kişilik) |
| hacumre.diyanet.gov.tr (yetkili acenteler) | 33 sayfalık PDF, 640 acente, TÜRSAB belge no | Açık | Acente kayıt defteri + yetki doğrulama |
| altinyolturizm.com.tr | HTML kart: başlık, tarih, havayolu, otel, "Kâbe'ye 50 Mt.", oda tipine göre fiyat | Açık | Genel kart çıkarıcı (DOM tabanlı) |
| vahdetturizm.com | HTML + `data-copy-text="Tur Adı: …|||Uçuş: …|||Mekke Oteli: …"` | Açık | Siteye özel adaptör (yapısal veri) |
| hacilar.com.tr | HTML tablo: süre satırları × 2'li/3'lü/4'lü sütunlar | Açık | Genel tablo çıkarıcı |
| hasenetur.com | Elementor blokları: "4 Kişilik Oda: 1250$", "SAW-MED/JED-SAW", "01.07.2026 - 20.07.2026" | Açık | Genel kart çıkarıcı + rota kodu ayrıştırma |
| toprakturizm.com | Cloudflare korumalı (403) | Engelli | Atlanır; ileride izinli API/ortaklık |
| İlk 20 acente (Hisar, İsra, Amade, İkram, Alkış, Elçi, RK, Revan, İnanç, Altınyol, Uzman, Nizam, İkbal, Nil, Güvenç, Aksatur, Ammar, Postallı, İklim, Ecmain) | Çoğu WordPress/özel kart, birkaçı tablo | 18'i okunuyor; Nil ve Ecmain JavaScript ile yükleniyor | Genel kart/tablo çıkarıcı; gerekirse kaynak ayarı (`all_umre`, bağlantı izleme) |
| sikayetvar.com (marka sayfaları) | Next.js gömülü veri: puan, şikâyet sayısı, yıldız dağılımı | robots.txt marka sayfalarına izin veriyor | Yalnızca toplam sayılar; şikâyet metni alınmaz |

**Sonuç:** Tek bir çıkarıcı yetmez. Katmanlı strateji:

1. **Siteye özel adaptör** (varsa) — en yüksek doğruluk.
2. **PDF çıkarıcı** (Diyanet formatı).
3. **Genel tablo çıkarıcı** — oda tipi başlıklı tablolar.
4. **Genel kart çıkarıcı** — fiyat çapalarından başlayıp DOM'da "tek tur içeren en büyük kutu"ya kadar tırmanır.
5. **Yapay zeka çıkarıcı (isteğe bağlı)** — yukarıdakiler sonuç vermezse, `ANTHROPIC_API_KEY` tanımlıysa Claude ile yapılandırılmış JSON çıkarımı.

## 4. Veri Modeli (normalize tur)

| Alan | Örnek | Kaynak ifade örnekleri |
|---|---|---|
| `agency` | Altınyol Turizm | sources.json |
| `title` | 10 Gün Delux Umre Turu | kart başlığı |
| `start_date` / `end_date` | 2026-10-15 / 2026-10-24 | "15 Ekim 2026 - 24 Ekim 2026", "01.07.2026", "02-04 EKİM 2026" |
| `days` / `nights` | 10 / 9 | "9 Gece 10 Gün", "20 Günlük", "3 Haftalık" |
| `mecca_nights` / `medina_nights` | 6 / 3 | "6 gece Mekke", "Mekke … (6 Gece)" |
| `prices` | {2: 2500, 3: 2450, 4: 2400} | "2 Kişilik Oda Kişi Başı 2.500 $", "4'lü odada 1 kişi fiyatı $1.190", "İkili odada: 1.650 $ → 1.600 $" |
| `currency` + `prices_usd` + `prices_try` | USD | TCMB günlük kur ile çevrilir |
| `departure_city` | İstanbul | "ISTANBUL / MEKKE", "SAW-MED", "Ankara kalkışlı" |
| `first_city` | Mekke / Medine | "Başlangıç: MEKKE → MEDINE", "SAW-MED/JED-SAW" |
| `airline` / `direct_flight` | Türk Hava Yolları / true | "THY", "A JET", "Aktarmasız", "IST-CAI/CAI-JED" (aktarmalı) |
| `mecca_hotel` / `medina_hotel` | {name, stars, distance_m, distance_source} | "Kâbe'ye 50 Mt.", "3 dk yürüme", "Şişe 3/5 km", otel kataloğu |
| `meal_plan` | Yarım pansiyon | "Kahvaltı + Akşam Yemeği" |
| `features` | vize, uçak, transfer, rehber, ziyaret, zemzem, hızlı tren… | kart ve detay metinleri |
| `included` / `excluded` | listeler | "Fiyata Dahil Olan Hizmetler", "Dahil Olmayanlar" |
| `conditions` | ödeme, iptal, evrak | detay sayfası bölümleri |
| `tags` | Ramazan, Şevval, Sömestr, Kandil, Kudüs bağlantılı, Yürüme mesafeli, Servisli, Lüks, Ekonomik | başlık/kategori |
| `license` | Diyanet yetkili ✔ / TÜRSAB 7593 | resmi liste eşleşmesi |
| `confidence` | 0–1 | kaç alanın bulunduğu |

## 5. Şartlar (Gereksinimler)

### 5.1 Fonksiyonel

**Tarama**
- F1. Kaynaklar `sources.json` dosyasında tanımlanır (başlangıç URL'leri, sitemap keşfi, detay sayfası takibi, sayfa limiti).
- F2. Her kaynak için `robots.txt` okunur; izin verilmeyen URL taranmaz.
- F3. Alan adı başına istek aralığı (varsayılan 2 sn) ve önbellek (varsayılan 6 saat) uygulanır.
- F4. HTML ve PDF desteklenir. Cloudflare/403 gibi engeller kaynak durumuna "engellendi" olarak yazılır, sistem çökmez.
- F5. Liste sayfasındaki "İncele/Detay" bağlantıları takip edilip dahil/hariç hizmetler, ödeme ve iptal şartları çıkarılır.
- F6. Yeni site eklemek için kod yazmak gerekmez: `python -m umrebul.crawl --add https://site.com` sitemap'ten umre sayfalarını bulup kaynak önerir.
- F7. Diyanet yetkili acente listesi indirilir; acenteler TÜRSAB belge no veya isim benzerliğiyle eşleştirilir.

**Normalizasyon**
- F8. Türkçe tarih biçimlerinin hepsi (Ekim/Eki/Oct, 01.07.2026, gün aralıkları) tek formata çevrilir.
- F9. Fiyatlar orijinal para birimiyle saklanır, TCMB kuruyla USD ve TL'ye çevrilir. Kur alınamazsa son bilinen kur kullanılır ve arayüzde belirtilir.
- F10. Eski→yeni fiyat (indirim) gösterimlerinde yeni fiyat alınır.
- F11. Mesafe metinleri metreye çevrilir; mesafe yazmıyorsa otel kataloğu, o da yoksa bölge tahmini kullanılır ve **kaynağı etiketlenir** (site / katalog / bölge tahmini).
- F12. Geçmiş tarihli turlar arama sonuçlarında gösterilmez.
- F13. Aynı tur iki kez bulunursa (aynı acente + başlık + tarih + süre) tekilleştirilir.

**Arama ve Sıralama**
- F14. Arama: kalkış şehri, ay veya tarih aralığı, süre aralığı, oda tipi (2/3/4 kişilik).
- F15. Filtreler: fiyat aralığı, Mekke otel mesafesi, otel yıldızı, havayolu, aktarmasız uçuş, ilk durak (Mekke/Medine), yemek, etiketler (Ramazan, Kudüs…), acente, yalnızca Diyanet yetkili.
- F16. Sıralama: Önerilen (puan), En ucuz, Harem'e en yakın, En erken tarih, En kısa / en uzun, Gecelik en ucuz.
- F17. Puan profilleri: Dengeli, Bütçe, Konfor, Yaşlı/Engelli dostu. Kullanıcı ağırlıkları kendisi de ayarlayabilir.
- F18. Her kartta puan dökümü (hangi kriterden kaç puan) gösterilir.
- F19. En fazla 3 tur yan yana karşılaştırılır.
- F20. Her tur orijinal sayfaya bağlantı verir (rezervasyon acentede yapılır).

**Yönetim**
- F21. `/api/sources` kaynak durumunu (son tarama, tur sayısı, hata) döner.
- F22. Tarama komut satırından ve (yalnızca localhost'tan) `POST /api/crawl` ile tetiklenir.
- F23. Fiyat geçmişi tutulur; fiyatı düşen turlar işaretlenir.

### 5.2 Fonksiyonel Olmayan

- N1. Arama yanıtı < 300 ms (birkaç bin tur için bellek içi filtreleme).
- N2. Ek altyapı gerektirmez: Python 3.11 + SQLite. Windows'ta tek komutla çalışır.
- N3. Mobil uyumlu arayüz (360 px genişlikte yatay kaydırma yok).
- N4. Her çıkarılan alan için güven puanı; düşük güvenli turlar "eksik bilgi" rozetiyle gösterilir.
- N5. Hiçbir kişisel veri toplanmaz. Arayüzde çerez kullanılmaz.

### 5.3 Yasal ve Etik Şartlar

- Y1. Yalnızca herkese açık sayfalar taranır, `robots.txt`'ye uyulur, bot kimliği açıkça belirtilir (`UmreBulBot`).
- Y2. Sunucuları yormamak için düşük hız ve önbellek kullanılır.
- Y3. Metin ve görseller kopyalanmaz; yalnızca olgusal veriler (fiyat, tarih, otel adı) gösterilir ve kaynak sitesine bağlantı verilir.
- Y4. Arayüzde "Fiyatlar acente sitelerinden otomatik toplanmıştır; kesin fiyat ve şartlar için acenteyle teyitleşin" uyarısı bulunur.
- Y5. Bir acente çıkarılmak isterse `sources.json`'da `enabled: false` yapılır.
- Y6. Ticari yayına geçmeden önce acentelerle veri kullanımı izni/ortaklık anlaşması önerilir (veri tabanı hakları, FSEK md. 39 vb. hukuki görüş alınmalı).
- Y7. Şikayetvar'dan yalnızca marka düzeyinde toplam sayılar alınır, kaynağa bağlantı verilir; kişisel veri içeren şikâyet metinleri alınmaz. Ticari kullanım için Şikayetvar'dan izin alınmalıdır.

## 6. Puanlama Algoritması

Her kriter 0–1 arası alt puan üretir, profile göre ağırlıklandırılıp 0–100'e ölçeklenir.

| Kriter | Hesap | Dengeli | Bütçe | Konfor | Yaşlı dostu |
|---|---|---|---|---|---|
| Fiyat | Seçilen oda tipinde **gecelik** fiyat; sonuç kümesindeki 5.–95. yüzdelik aralığa göre ters ölçek | 30 | 55 | 10 | 15 |
| Mekke mesafesi | 50 m → 1, 5 km → 0 (logaritmik) | 20 | 10 | 25 | 35 |
| Medine mesafesi | aynı | 8 | 5 | 10 | 15 |
| Otel yıldızı | (yıldız − 2) / 3 | 10 | 5 | 25 | 5 |
| Uçuş | Aktarmasız 1, bilinmiyor 0,5, aktarmalı 0,2 | 10 | 5 | 10 | 15 |
| Dahil hizmetler | vize, uçak, transfer, rehber, ziyaret, yemek, sigorta, zemzem → bulunan / 8 | 10 | 10 | 10 | 10 |
| Güven | Diyanet yetkisi 0,6 + site puanı (varsa) 0,4 | 12 | 10 | 10 | 5 |

- Bilinmeyen alan nötr değil, hafif cezalı alt puan (0,35) alır: eksik bilgi veren tur, eksiksiz bilgi verenin önüne geçemez.
- Fiyat puanı **göreli** hesaplanır (o anki filtrelenmiş sonuç kümesine göre); 7 günlük tur ile 20 günlük tur adil karşılaştırılsın diye gecelik fiyat kullanılır.

## 7. Mimari

```
sources.json ──► crawl.py ──► fetcher (robots, hız sınırı, önbellek)
                    │
                    ├─► extractors/ (adaptör → pdf → tablo → kart → [LLM])
                    ├─► detail.py (dahil/hariç/şartlar)
                    ├─► normalize.py (kur, mesafe, otel kataloğu, etiketler)
                    ├─► registry.py (Diyanet yetkili acente listesi)
                    └─► db.py (SQLite: tours, price_history, sources)
                                     │
api.py (FastAPI) ◄───────────────────┘
   ├─ /api/search  (filtre + scoring.py ile puan + sıralama)
   ├─ /api/tours/{id}, /api/meta, /api/sources, POST /api/crawl
   └─ web/ (obilet tarzı arayüz: arama kutusu, filtreler, kartlar, karşılaştırma)
```

## 8. Yol Haritası

| Faz | Kapsam | Durum |
|---|---|---|
| MVP | 5 kaynak + Diyanet PDF, katmanlı çıkarıcı, puanlama, arama arayüzü, karşılaştırma | **Bu teslimde** |
| v1.1 | `--add` ile toplu site ekleme, yetkili acente listesinden site keşfi (arama API'si ile) | Kısmen (`--add` var) |
| v1.2 | Zamanlanmış tarama (Windows Görev Zamanlayıcı / cron), fiyat düşüş alarmı | Planlandı |
| v2 | Cloudflare'lı siteler için acente ortaklığı / veri beslemesi (XML/JSON feed) | Planlandı |
| v2 | Kullanıcı yorumları, şikayetvar entegrasyonu, Nusuk otel doğrulaması | Planlandı |

## 9. Bilinen Sınırlar

- Siteler tasarım değiştirdiğinde genel çıkarıcı çoğunlukla çalışmaya devam eder, ancak siteye özel adaptörlerin güncellenmesi gerekebilir. Kaynak durum ekranı tur sayısı aniden düşen kaynakları gösterir.
- Otel kataloğundaki mesafeler yaklaşıktır ve "katalog" etiketiyle gösterilir.
- JavaScript ile sonradan yüklenen içerik (SPA) okunamaz; bunun için Playwright eklentisi v2'de.
