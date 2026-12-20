# OpenOrbit as a dedicated server (fork, branch server-only): the panel without the game client (panel.py --server-only), the game and
# web servers, and the remote gateway the players reach with the OpenOrbit client. See docs/serveur-dedie.md.
#   docker build -t openorbit-server .
#   docker run -d -p 8077:8077 -p 8443:8443 -e OO_PANEL_PASSWORD=... -v /mnt/user/appdata/openorbit:/data openorbit-server
FROM python:3.13-slim

# ps: the panel's process list (processes.py); tini: forwards docker stop to the panel, which saves and closes the servers;
# tzdata: TZ (the game's events follow the local time)
RUN apt-get update && apt-get install -y --no-install-recommends procps tini tzdata && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server/ server/
COPY LICENSE README.md ./

ENV OO_SERVER_ONLY=1 \
    OO_PANEL_HOST=0.0.0.0 \
    OO_SAVE_DIR=/data/save \
    OO_LOG_DIR=/data/logs \
    OO_LANG=fr \
    TZ=Europe/Brussels \
    PYTHONUNBUFFERED=1

# the game's images the web server fetches from the official CDN on first use: kept with the data
RUN mkdir -p /data/save /data/logs /data/cdn && rm -rf /app/server/cdn/do_img && ln -s /data/cdn /app/server/cdn/do_img
VOLUME /data

# 8077: the panel (local network only, password); 8443: the remote gateway (behind the HTTPS reverse proxy, e.g. SWAG)
EXPOSE 8077 8443

HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD python3 -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8077/login', timeout=4)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python3", "-I", "server/panel/panel.py", "--server-only", "--no-window"]
