# UmreBul acente beslemesi (Feed v1)

Sitesi bot korumalı (Cloudflare) ya da turlarını yalnızca JavaScript ile yükleyen acenteler, turlarını tek bir
JSON dosyasıyla yayınlayabilir. Tarama motoru bu dosyayı sayfa çıkarıcılarından geçirmeden doğrudan okur;
bu yüzden en güvenilir veri yolu budur.

## Kaynak tanımı

`sources.json` içinde:

```json
{
  "id": "ornek",
  "name": "Örnek Turizm",
  "type": "feed",
  "start_urls": ["https://ornek.com.tr/umrebul.json"],
  "frequency_hours": 6
}
```

## Dosya biçimi

```json
{
  "version": "1",
  "agency": "Örnek Turizm",
  "tours": [
    {
      "id": "ex-101",
      "title": "14 Günlük Yürüme Mesafeli Umre",
      "url": "https://ornek.com.tr/umre/101",
      "start_date": "2026-11-20",
      "days": 14,
      "currency": "USD",
      "prices": {"2": 2050, "3": 1990, "4": 1890},
      "departure_city": "Ankara",
      "airline": "THY",
      "direct_flight": true,
      "mecca_hotel": {"name": "Hilton Suites Makkah", "stars": 5, "distance_m": 150},
      "medina_hotel": {"name": "Dar Al Taqwa", "stars": 5, "distance_m": 50},
      "mecca_nights": 9,
      "medina_nights": 4,
      "meal_plan": "Yarım pansiyon",
      "included": ["Vize", "Uçak bileti", "Transferler", "Rehberlik"],
      "excluded": ["Yurt dışı çıkış harcı"]
    }
  ]
}
```

| Alan | Zorunlu | Kural |
|---|---|---|
| `version` | evet | `"1"` |
| `agency` | evet | Acentenin görünen adı |
| `tours[].id` | evet | Acente içinde benzersiz, 1-80 karakter |
| `tours[].title` | evet | 3-160 karakter |
| `tours[].url` | evet | `http://` ya da `https://` ile başlar; kullanıcı bu sayfaya yönlendirilir |
| `tours[].start_date` | evet | `YYYY-AA-GG` |
| `tours[].end_date` / `days` | biri | `days` 3-60; yalnızca `end_date` verilirse gün sayısı ondan hesaplanır; bitiş başlangıçtan önce olamaz |
| `tours[].prices` | evet | Kişi başı fiyat; anahtar odadaki kişi sayısı (`"1"`-`"5"`), değer pozitif sayı |
| `tours[].currency` | hayır | `USD` (varsayılan), `EUR`, `TRY`, `SAR` |
| `mecca_hotel`, `medina_hotel` | hayır | `name`, `stars` (1-5), `distance_m` (0-20000, Harem'e metre) |
| `mecca_nights`, `medina_nights` | hayır | 0-60 |
| `meal_plan` | hayır | Ör. `Kahvaltı`, `Yarım pansiyon`, `Tam pansiyon`; verilmezse başlık ve dahil hizmetlerden çıkarılır |
| `included`, `excluded` | hayır | Dahil ve hariç hizmetler, düz metin listesi |
| `departure_city`, `airline`, `direct_flight` | hayır | Kalkış şehri, havayolu, aktarmasız mı |

## Doğrulama

Her tur ayrı doğrulanır: hatalı bir satır atlanır, geçerli satırlar yayınlanır ve kaynak "kısmi" durumuna geçer.
Hatalar yönetim panelinde (Çalıştırmalar ve Kalite görünümleri) satır numarasıyla gösterilir, ör.
`satır 3 (ex-103): prices - en az bir oda fiyatı gerekli`.

Yayından önce dosyayı denemek için:

```bash
.venv\Scripts\python -m umrebul.cli feed-validate https://ornek.com.tr/umrebul.json
```

Beslemeden gelen turlar da sitelerden toplanan turlar gibi kalite kapısından geçer (geçmiş tarih, akla aykırı
fiyat, oda fiyat sırası, gece toplamı gibi kurallar: [PLATFORM_PLANI.md](PLATFORM_PLANI.md)).
