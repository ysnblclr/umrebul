"""UmreBul tarama motoru.

    frontier   URL kuyruğu (derinlik, normalleştirme, izin/yasak)
    pipeline   tek kaynak: getir → çıkar → zenginleştir → normalleştir → kalite kapısı
    quality    kalite kuralları ve karantina
    feed       acente JSON beslemesi (UmreBul Feed v1)
    render     isteğe bağlı Playwright görüntüleyici
    runner     çalıştırma: paralel görevler, kayıt, sağlık
    health     uyarılar ve otomatik duraklatma
    scheduler  zamanı gelen kaynaklar
    worker     sürekli çalışan motor döngüsü
"""
