#!/bin/sh
# İlk açılışta veri klasörü boşsa hazır veritabanını kopyala; böylece ilk tarama bitmeden turlar görünür.
set -e
if [ ! -f /data/umrebul.sqlite3 ] && [ -f /app/seed/umrebul.sqlite3 ]; then
  cp /app/seed/umrebul.sqlite3 /data/umrebul.sqlite3
  echo "UmreBul: başlangıç verisi yüklendi"
fi
exec python -m umrebul.cli serve --host 0.0.0.0 --port 8840 --scheduler
