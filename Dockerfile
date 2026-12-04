FROM python:3.12-slim

# FFmpeg(動画編集)と日本語フォント(字幕・サムネイル)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY run.py .

ENV PYTHONUNBUFFERED=1 \
    FONT_PATH=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc \
    PORT=8000

# 編集はアプリ内のバックグラウンド処理で行うため、ワーカーは1つ(スレッドで同時アクセスに対応)
CMD gunicorn --workers 1 --threads 8 --timeout 600 --bind 0.0.0.0:${PORT} run:app
