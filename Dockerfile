# UmreBul: web + tarama motoru tek konteynerde.
#
# Disk için alınan önlemler:
#  - Taban, bu bilgisayarda zaten bulunan python:3.12-alpine imajının aynısı (özetiyle sabit).
#    Docker katmanları paylaştığı için taban ikinci kez yer kaplamaz.
#  - Kütüphaneler tek katmanda kurulur: pip önbelleği tutulmaz, bayt kodu derlenmez,
#    kütüphanelerin test klasörleri ve .pyi dosyaları aynı adımda silinir.
#  - Testler, belgeler ve geliştirme araçları imaja girmez (.dockerignore).
ARG BASE=python:3.12-alpine@sha256:1b668429b3511ab407d8e00648891631b0b1a4d7e15e3ca70f38ab5b91ad4ab4
FROM ${BASE}
LABEL org.opencontainers.image.title="UmreBul" \
      org.opencontainers.image.description="Umre turu arama ve karşılaştırma platformu"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UMREBUL_DATA=/data \
    UMREBUL_SCHEDULER=1 \
    UMREBUL_INTERVAL=300 \
    UMREBUL_WORKERS=3 \
    TZ=Europe/Istanbul
COPY requirements.txt /tmp/requirements.txt
# tzdata: günlükler ve tarama saatleri Türkiye saatiyle. Uygulama root olmayan kullanıcıyla çalışır.
RUN apk add --no-cache tzdata \
 && pip install --no-cache-dir --no-compile --only-binary=:all: -r /tmp/requirements.txt \
 && find /usr/local/lib/python3.12/site-packages -type d \( -name tests -o -name test -o -name __pycache__ \) -prune -exec rm -rf {} + \
 && find /usr/local/lib/python3.12/site-packages -name "*.pyi" -delete \
 && rm /tmp/requirements.txt \
 && addgroup -S umrebul && adduser -S -G umrebul -h /app umrebul \
 && mkdir -p /data && chown umrebul:umrebul /data
WORKDIR /app
COPY --chmod=755 docker/entrypoint.sh /entrypoint.sh
COPY docker/seed ./seed
COPY sources.json ./
COPY research/ilk20.json ./research/ilk20.json
COPY web ./web
COPY umrebul ./umrebul
USER umrebul
VOLUME ["/data"]
EXPOSE 8840
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8840/health', timeout=4).status == 200 else 1)"
ENTRYPOINT ["/entrypoint.sh"]
