# Arayüz Kuralları ve Uygulanışı

Kaynak liste: "Arayüz kuralları.txt". Her kuralın arayüzde nereye karşılık geldiği ve nasıl denetlendiği aşağıda.
Otomatik denetimler: `python -m pytest` (tests/test_ui_rules.py) ve `python tools/tokens.py`.

Not: ihs.com.tr, Utsubo ve Mantas Auk sayfalarına doğrudan ulaşılamadı. Bu üç kaynak için dosyadaki özetler
ve aynı konudaki yerleşik kılavuzlar (Nielsen sezgiselleri, Queensland/PowerMapper radyo düğmesi kılavuzları)
esas alındı.

## 1. Genel tasarım kuralları (10 kural)

| Kural | Uygulama |
|---|---|
| Sistemin durumunu göster | Üst bantta güncel tur sayısı, son tarama zamanı ve kur. Sonuç sayısı her değişimde güncellenir; yüklenirken liste `aria-busy`. |
| Kullanıcının dilini konuş | "Harem'e 400 m", "4 kişilik oda", "Önce Medine" gibi umre yolcusunun kullandığı ifadeler. |
| Kontrol kullanıcıda | Seçili filtreler tek tek kaldırılabilir düğmeler olarak gösterilir; "Tümünü temizle" her zaman görünür. Tarayıcı adresi arama durumunu taşır (paylaşılabilir). |
| Tutarlılık | Tüm renk, boşluk, köşe ve yazı boyutları tasarım jetonlarından gelir; tek düğme ailesi (birincil, ikincil, vurgu). |
| Hata önleme | Karşılaştırmada 3 tur seçilince diğer kutular devre dışı kalır ve nedeni yazılır (uyarı penceresi yok). |
| Hatırlatmak yerine tanıma | Seçili filtreler sonuçların üstünde listelenir; seçenekler gizlenmez (6 ve daha az ise hepsi görünür). |
| Esneklik | Klavye ile her şey yapılabilir; "Sonuçlara geç" bağlantısı; arama adresi kaydedilip tekrar açılabilir. |
| Sade tasarım | Degrade, gölge yığını, emoji, rozet kalabalığı kaldırıldı. Kartta bilgi tanım listesi (`dl`) düzeninde. |
| Hatadan kurtarma | Sonuç yoksa hangi filtrenin kaldırılabileceği tek tıkla önerilir. Sunucu hatasında açıklama ve "Tekrar dene". |
| Yardım | "Nasıl sıralıyoruz?" her sayfada aynı yerde (WCAG 3.2.6 Tutarlı yardım). Alanların altında kısa ipuçları. |

## 2. WCAG 2.2 AA

| Ölçüt | Uygulama | Denetim |
|---|---|---|
| 1.4.3 Metin kontrastı ≥ 4.5 | Tüm metin/zemin çiftleri açık ve koyu temada ölçülür | `tools/tokens.py`, test |
| 1.4.11 Metin dışı kontrast ≥ 3 | Form kenarlıkları, odak halkası, seçili kutu | `tools/tokens.py`, test |
| 1.4.10 Yeniden akış | 320-375 px genişlikte yatay kaydırma yok | tarayıcıda ölçüldü |
| 2.4.7 / 2.4.13 Odak görünür | 3 px odak halkası, 2 px boşluk | |
| 2.4.11 Odak gizlenmesin (yeni) | Alttaki karşılaştırma çubuğu açıkken `scroll-padding-bottom` çubuğun yüksekliğine ayarlanır | |
| 2.5.7 Sürükleme (yeni) | Fiyat kaydırıcısı kaldırıldı; yerine radyo düğmeleri | |
| 2.5.8 Hedef boyutu (yeni) | Tüm etkileşimli öğeler en az 32 px, çoğu 44 px | tarayıcıda ölçüldü |
| 3.2.6 Tutarlı yardım (yeni) | Yardım bağlantıları üst başlıkta sabit | |
| 3.3.7 Tekrarlı giriş (yeni) | Arama durumu adreste saklanır, yenilemede kaybolmaz | |
| 4.1.3 Durum mesajları | `role="status"` canlı bölge (aşağıda) | |

## 3. Canlı bölge ile bildirim (Sara Soueidan)

- Canlı bölge (`#live`, `role="status"`) sayfa yüklenirken boş olarak vardır; içerik sonradan yazılır.
- Yalnızca kısa özet okunur: "46 tur bulundu. Sıralama: Önerilen." Tur listesi canlı bölge değildir.
- Arka arkaya filtre değişimlerinde 450 ms bekleyip yalnızca son durum duyurulur.
- Aynı metin tekrar gelirse de okunsun diye önce boşaltılıp kısa süre sonra yazılır.

## 4. CSS katmanları

`@layer reset, tokens, base, layout, components, utilities;` sırası. Yardımcı sınıflar son katmanda olduğu için
`!important` gerekmez (eski sürümdeki `.only-mobile` çakışması bu yüzden çıkmıştı). Test, hareket azaltma kuralı dışında
`!important` kullanılmadığını denetler.

## 5. Form alanlarını azaltma (Baymard)

- Arama kutusu 4 alandan 2-3 alana indi. "Oda tipi" arama ölçütü değil, fiyat gösterim tercihi olduğu için sonuç araç çubuğuna taşındı.
- "Kalkış şehri" yalnızca veride en az 2 şehir varsa gösterilir (şu an tek şehir olduğu için gizli).
- Etiketler alanın üstünde, her zaman görünür; yer tutucu metin etiket yerine kullanılmaz.
- Filtreler anında uygulanır; "Turları göster" düğmesi klavye kullanıcısını sonuç başlığına götürür.

## 6. Tasarım jetonları (W3C DTCG)

- Kaynak: `web/tokens.json`, DTCG biçimi (`$value`, `$type`, takma ad `{color.brand.9}`).
- Koyu tema değeri her jetonun `$extensions["com.umrebul.modes"].dark` alanında.
- `python tools/tokens.py` jetonlardan `web/tokens.css` üretir ve kontrastı denetler; test, CSS'in güncel olduğunu doğrular.
- `styles.css` içinde ham renk (hex, rgb, oklch) yoktur; test bunu denetler.

## 7. Erişilebilir pencere (HTML `dialog`)

- `showModal()` ile açılır: arka plan etkisizleşir, odak pencerede kalır, sayfa kaydırması kilitlenir.
- `aria-labelledby` ile başlıklandırılır; açılınca odak başlığa gider.
- Kapanış üç yoldan aynı işlevle yapılır (Kapat düğmesi, arka plana tıklama, Esc). Kapanınca odak, pencereyi açan düğmeye döner.
- Mobilde filtre paneli de bir `dialog` içinde açılır; aynı form taşınır, kapanınca yerine döner.

## 8. Renk ölçeği (Radix Colors, 12 adım) ve OKLCH

Her ton ailesi (nötr, marka, vurgu, başarı, uyarı, tehlike) 12 adımdır ve adımların görevi sabittir:

| Adım | Görev |
|---|---|
| 1-2 | Sayfa ve kart zemini |
| 3-5 | Bileşen zemini: normal, üzerine gelince, seçili |
| 6-8 | Kenarlık: ince ayraç, bileşen, üzerine gelince |
| 9-10 | Dolu zemin (düğme) ve üzerine gelince hali |
| 11 | Düşük kontrastlı metin |
| 12 | Yüksek kontrastlı metin |

Değerler OKLCH ile tanımlıdır; açıklık (L) adımlar arasında algısal olarak düzgün artar. Gam dışı renkler
üretimde otomatik olarak doygunluğu düşürülerek sRGB'ye sığdırılır.

### Renk aileleri (canlı palet)

Ana renk turkuaz, arama düğmesi mercan. Bunlara ek olarak gökyüzü, mor, gül, güneş ve yeşil aileleri vardır.
Hepsi aynı 12 adımlık şablondan türetilir (`tools/gen_tokens.py`), bu yüzden birbiriyle uyumludur. Kullanım:

| Öğe | Renk |
|---|---|
| Acente rozeti ve kartın sol kenarı | acente adından türetilen sabit aile (her acente hep aynı renk) |
| Tur türü etiketleri | türe göre: Ramazan/Kandil mor, Lüks güneş, Ekonomik/Yürüme yeşil, Kudüs gökyüzü, Servisli mercan |
| Bilgi simgeleri | tarih gökyüzü, süre gül, uçuş mor, Mekke turkuaz, Medine yeşil, yemek güneş |
| Puan ve Şikayetvar rozetleri | 75+ / 4+ yeşil, 60-74 / 3-4 güneş, altı gül |
| Üst bant | turkuaz zemin üzerinde sekiz köşeli yıldız (Rub-ül hizb) deseni; desen maskeyle çizilir, rengi jetondan gelir |

Her ailenin etiket zemini (adım 3) ile yazısı (adım 11) arasındaki kontrast açık ve koyu temada 4.5'in
üstünde olacak şekilde denetlenir. Renk tek başına bilgi taşımaz: puan sayıyla, memnuniyet yüzdeyle de yazılır.

## 9. Onay kutusu ve seçenekler (GOV.UK)

- Her grup `fieldset` + `legend`; gerekirse altında ipucu ("Birden fazla seçebilirsiniz.").
- Kutular 24 px, satır yüksekliği en az 32 px; etiketin tamamı tıklanabilir.
- Tek seçim radyo düğmesi, çoklu seçim onay kutusu. Eski sürümdeki "düğme gibi görünen seçim çipleri" kaldırıldı.
- Seçenekte açıklama gerekiyorsa etiketin altında küçük ipucu (sıralama profilleri).

## 10. Açılır liste mi, seçenek mi? (6 kuralı)

`MAX_RADIOS = 6`: 6 ve daha az seçenek radyo düğmesi olarak açık gösterilir, fazlası açılır listedir.
Kural bileşen düzeyinde uygulanır (`radiosOrSelect`), yani veri değişince biçim kendiliğinden değişir:

| Alan | Seçenek | Biçim |
|---|---|---|
| Süre | 6 | radyo |
| Sıralama | 6 (eski 7'den indirildi) | radyo |
| Fiyat gösterimi | 3 | radyo |
| Sıralama profili, fiyat, mesafe, yıldız, ilk durak | 3-5 | radyo |
| Gidiş ayı | 8+ | açılır liste |
| Tur türü | 11, çoklu | onay kutusu; ilk 6 görünür, "5 tür daha göster" |

## 11. Yapay zekâ izlenimi veren işaretlerin temizliği

- Emoji ve sembol simge yok (eski: ✓ ✕ ★ ▼ ↗ →). Hepsi tek bir SVG simge setiyle değiştirildi.
- Uzun ve orta tire yok. Arayüz metinleri ve tur başlıkları normalleştirilir (`normalize._plain_dashes`); tarih aralığı ok yerine "Gidiş / Dönüş" alanlarıyla verilir.
- Degrade arka plan, renkli gölgeler ve rozet kalabalığı kaldırıldı; etiketler düz metin.
- Test, `index.html` ve `app.js` içinde bu karakterlerin bulunmadığını denetler.
