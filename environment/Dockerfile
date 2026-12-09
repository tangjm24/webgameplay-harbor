FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium chromium-driver python3 python3-selenium python3-pil \
    && rm -rf /var/lib/apt/lists/*
COPY game/ /opt/webgame/
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/browser && /opt/browser/bin/pip install playwright==1.55.0 \
    && useradd --create-home player && chmod 700 /opt/webgame
COPY referee/ /opt/referee/
COPY gui_client.py /usr/local/lib/game_gui_client.py
RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-media /opt/browser/bin/playwright install ffmpeg
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-media
RUN chmod 700 /opt/referee && cd /opt/webgame && sha256sum -c /opt/referee/assets.sha256
