# PR, otomatik kontroller ve yayın

Her iş bir PR ile gelir. PR'ın son sürümünde her şey geçince PR kendiliğinden birleşir ve site Spacefast'te güncellenir.

```
PR ─┬─ CI            testler, arayüz testleri, Docker imajı            her PR
    ├─ IronBee QA    uygulamayı gerçek tarayıcıda dener                her PR
    └─ CodeRabbit    kod incelemesi                                    her PR
              └─▶ kapı (tools/merge_gate.py) ─▶ birleştir ─▶ birleşen sürümü sına ─▶ turları tara ─▶ Spacefast
Güvenlik             bağımlılık açıkları + IronBee tarama özeti        pazartesileri
Yayınla              aynı sınama + tarama + yayın                      her sabah 06:17 ve elle birleştirmeden sonra
```

## Kapının kuralları

Birleştirmek için hepsi gerekir; emin olunamayan durumda birleştirilmez. Nedeni Actions > "Birleştir ve yayınla" özetinde yazar.

- `Testler`, `Docker imajı`, `IronBee QA` ve `CodeRabbit` kontrolleri PR'ın son commit'inde **başarılı** olmalı.
  CodeRabbit'in atladığı ya da kotaya takıldığı inceleme GitHub'da yeşil görünür, burada geçmiş sayılmaz.
- Başka bir kontrol başarısız olmamalı, "değişiklik istendi" incelemesi ve çözülmemiş yorum kalmamalı.
- PR depo sahibinden ya da ekipten gelmeli, taslak olmamalı, `elle-birleştir` etiketi taşımamalı.
  Kapı etiketi birleştirmeden hemen önce okur; o anda durdurmak için PR'ı taslağa çevirin, GitHub taslağı birleştirmez.
- `.github/`, `.coderabbit.yaml` ya da kapının kendisi değiştiyse kapı durur, PR'ı insan birleştirir. (GitHub da Actions'ın
  iş akışı dosyası değiştirmesine izin vermez.)

Kapı kontroller bittikçe ve yarım saatte bir çalışır; bir yorumu elle çözdükten sonra en geç yarım saatte yeniden bakar. Hemen
baktırmak için: Actions > "Birleştir ve yayınla" > Run workflow > PR numarası.

## Bir kez yapılacak kurulum

Hesap açmak, uygulama yetkisi vermek ve anahtar girmek depo sahibinin işidir. Anahtarlar yalnızca GitHub'ın gizli kutusuna yazılır.

### 1. CodeRabbit

[github.com/apps/coderabbitai](https://github.com/apps/coderabbitai) adresinden yalnızca bu depoya kurun. Ayarlar `.coderabbit.yaml` içinde.

Bu depo herkese açık olduğu için inceleme ücretsizdir, ama CodeRabbit 10 yıldızın altındaki depolarda incelemeyi kendiliğinden
başlatmaz: PR hazır olunca (ve sonraki her push'tan sonra) PR'a `@coderabbitai full review` yazılır. Yazılmazsa kontrol "skipped"
kalır ve kapı açılmaz. 10 yıldızdan sonra kendiliğinden çalışır. Depo özele alınırsa satır satır inceleme ücretli plan ister; ücretsiz planda
yalnızca özet yazar ve kapı açılmaz.

### 2. IronBee

1. [console.ironbee.ai](https://console.ironbee.ai) hesabı açın, [GitHub uygulamasını](https://github.com/apps/ironbee-ai) bu depoya kurun
   (bulguları PR'a yazması ve güvenlik taraması için gerekli). Depoyu elle seçin: sayfa bütün depoları seçili açar.
2. Settings > Account sayfasındaki API anahtarını kopyalayıp şu komutun sorduğu yere yapıştırın:

   ```powershell
   gh secret set IRONBEE_API_KEY --repo ysnblclr/umrebul
   ```

3. Projenin Settings > Code review sayfasında bu deponun incelemesini kapatın. İncelemeyi CodeRabbit yapıyor; IronBee'ninki QA'nın kredisini harcar.
4. Güvenlik taraması: projenin Code security ayarında açın; Profile **Quick**, Scheduled scan **Monthly**.
   Proje kimliği adres çubuğunda (`/projects/<kimlik>/`). Haftalık özet için:

   ```powershell
   gh variable set IRONBEE_PROJECT_ID --repo ysnblclr/umrebul
   ```

Ücretsiz planda ayda 100 kredi var ve hesaptaki bütün depolar bunu paylaşır: QA'nın her dakikası 1 kredi, ilk Quick tarama 30 kredi, sonrakiler bunun yaklaşık üçte biri.

### 3. Spacefast

```powershell
npx.cmd --yes spacefast@0.19.0 login
```

```powershell
npx.cmd --yes spacefast@0.19.0 spaces create --name UmreBul --slug umrebul
```

Çıktıdaki kısa ad farklıysa sonraki iki komutta onu kullanın.

```powershell
gh variable set SPACEFAST_SPACE --repo ysnblclr/umrebul --body umrebul
```

Yalnızca bu siteye yayın yapabilen, 1 yıl geçerli anahtar; ekrana yazılmadan doğrudan GitHub'daki `yayin` ortamına gider. Bu ortamı
yalnızca `main` dalı kullanabilir (Settings > Environments); başka daldaki bir iş akışı anahtarı okuyamaz:

```powershell
(npx.cmd --yes spacefast@0.19.0 deploy-tokens create --name github-actions --space umrebul --live --expires 365d --show-secret --json | ConvertFrom-Json).data.token | gh secret set SPACEFAST_TOKEN --env yayin --repo ysnblclr/umrebul
```

Yeni site yalnızca size görünür. Herkese açmak için:

```powershell
npx.cmd --yes spacefast@0.19.0 share grant --to public --role viewer --path '/**' --target live --space umrebul
```

### 4. İlk PR

Kapı `main`'deki dosyadan çalıştığı için onu getiren ilk PR'ı kendisi birleştiremez; o PR elle birleştirilir. Elle birleştirme `Yayınla`yı kendiliğinden başlatır.

## Yayın nasıl çalışır

Spacefast statik dosya barındırır. `yayinla.yml` hangi yoldan başlarsa başlasın (kapı, elle birleştirme, sabah, elle) aynı sırayı izler:

1. Yayınlanacak sürümü `ci.yml` ile sınar. Testi geçmeyen sürüm yayınlanmaz.
2. Sürüm hâlâ `main`'in son sürümü mü diye bakar; değilse durur. Göndermeden hemen önce bir kez daha bakar: eski ya da geri
   alınmış bir sürüm yenisinin üzerine yazamaz.
3. Zamanı gelen siteleri tarar. Veritabanı Actions önbelleğinde taşınır, fiyat geçmişi korunur. Herkese açık depoda bu önbelleği
   dış PR'lar da okuyabildiği için Diyanet listesindeki kişisel veriler ve ham sayfa alıntıları önce silinir.
   Yayın sonradan dursa bile tarama sonucu saklanır; fiyat gözlemi kaybolmaz. Önbelleğin yedeği yok: GitHub silerse (7 gün kullanılmazsa) geçmiş depodaki başlangıç verisinden yeniden başlar.
4. `umrebul export` ile siteyi üretir ve gönderir. Güncel tur sayısı 100'ün altına düşerse yayın durur, eski sürüm yerinde kalır;
   son tarama iki günden eskiyse sayfa bunu ziyaretçiye yazar.

GitHub, 60 gün hiç commit gelmeyen herkese açık depolarda zamanlanmış çalıştırmaları kapatır. Sabah güncellemesi durursa
Actions > Yayınla > Enable workflow ile yeniden açın.

QA'da PR'ın kodu, IronBee anahtarını görmeyen bir konteynerde çalışır (`ironbee-qa.yml`). Depoya yazma yetkisi olan biri iş akışı
dosyasını değiştirerek bu sınırı aşabilir; bu yüzden yazma yetkisini yalnızca güvendiğiniz kişilere verin.
