# UmreBul

Umre turu arama platformu. Python 3.12 (FastAPI, SQLite), sade JavaScript arayüz. Genel bakış: README.md

## Çalışma düzeni

- Her iş kendi dalında yapılır ve bir PR ile gelir. `main`'e doğrudan commit atılmaz.
- PR'ı `tools/merge_gate.py` birleştirir: testler, Docker imajı, IronBee QA ve CodeRabbit incelemesi geçince. Elle birleştirme yalnızca
  kapı bunu istediğinde ve depo sahibinin onayıyla yapılır (`.github/`, `.coderabbit.yaml` ya da kapının kendisi değiştiyse).
- PR hazır olunca ve sonraki her push'tan sonra PR'a `@coderabbitai full review` yorumu yazılır (10 yıldızın altında kendiliğinden
  başlamaz). Kota sınırlı: commit'leri biriktirip tek seferde gönder.
- CodeRabbit ve IronBee bulguları aynı PR'da düzeltilir. Yanlış bulguya nedeni yazılarak yanıt verilir, yorum öyle kapatılır.
- Kurallar ve kurulum: docs/CI.md

## Kontroller

```
python -m pytest -q
node --test tests/js/*.test.js
python tools/qa_server.py --port 8851     # ağsız örnek veri: / sunuculu, /yayin/ sunucusuz sürüm
```

## Dikkat

- Arama ve puanlama iki yerde: `umrebul/scoring.py` + `umrebul/api.py` ve `web/arama.js`. İkisi birlikte değişir; test karşılaştırır.
- Diyanet listesinin ham metninde kişilerin adı ve telefonu var. Bu bilgisayardan dışarı (depo, Actions önbelleği, yayın,
  günlük) çıkmaz; veritabanı taşınacaksa önce motor durdurulur, sonra `umrebul registry --strip`. Docker'daki veritabanı
  ayrı bir birimdedir: `docker compose stop`, ardından
  `docker compose run --rm --entrypoint python umrebul -m umrebul.cli registry --strip`.
- `docker/seed/umrebul.sqlite3` yalnızca `tools/make_seed.py` ile üretilir.
- Arayüz kuralları docs/ARAYUZ_KURALLARI.md: emoji ve uzun tire yok, renkler jetonlardan.
- `.bat` dosyaları CRLF, BOM'suz.
