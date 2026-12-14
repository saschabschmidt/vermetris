# Gleiche Python-Version wie in der CI
# python:3.12-slim (Multi-Arch-Index)
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
# Datensicherung (B-1, 23.11.2026): restic (BSD-2) und rclone (MIT, für WebDAV/Nextcloud) aus Debian.
# tzdata (gemeinfrei) für die Zeitzone des Betriebs (VERMETRIS_TZ, Standard Europe/Berlin).
# fonts-liberation2 (SIL OFL 1.1): Unicode-Schrift für die PDF-Berichte (app/reports/stil.py).
RUN apt-get update \
    && apt-get install -y --no-install-recommends restic rclone ca-certificates tzdata fonts-liberation2 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY alembic.ini .
COPY ./migrations ./migrations
COPY ./app ./app
COPY ./scripts ./scripts

# Ohne Root-Rechte laufen. UID/GID 1000 entspricht dem
# Standardnutzer auf Raspberry Pi OS; compose.yaml kann sie über
# VERMETRIS_UID/VERMETRIS_GID an den Eigentümer von ./data und ./backups anpassen.
RUN mkdir -p /app/data /backups /sicherung && chown 1000:1000 /app/data /backups /sicherung
USER 1000:1000

# Die Datenbank liegt standardmäßig unter /app/data/vermetris.db (siehe app/config.py).
# Den Ordner als Volume einbinden, damit Daten eine Neuerstellung des Containers überstehen.
# Eine andere Datenbank lässt sich über VERMETRIS_DATABASE_URL setzen.
VOLUME ["/app/data"]

# Version und Commit des Builds: Anzeige unter Einstellungen > System. Bewusst spät im
# Dockerfile, damit ein neuer Commit nicht die Schichten mit Systempaketen und pip neu baut.
ARG VERMETRIS_VERSION=0.2.0
ARG VERMETRIS_COMMIT=unbekannt
ENV VERMETRIS_VERSION=${VERMETRIS_VERSION}
ENV VERMETRIS_COMMIT=${VERMETRIS_COMMIT}

EXPOSE 8000

# Schema per Alembic aktualisieren, danach die API starten.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers"]
