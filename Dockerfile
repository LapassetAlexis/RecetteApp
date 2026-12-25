# ---- Build stage ----
FROM python:3.12-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ---- Runtime stage ----
FROM python:3.12-slim

WORKDIR /app

# Dépendances système minimales. tzdata : sans lui, TZ serait ignoré en silence
# et l'app repasserait à l'heure UTC ; `test` arrête alors la construction.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl gosu tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && test -f /usr/share/zoneinfo/Europe/Paris

# « Aujourd'hui » (accueil, semaine, courses) change à minuit, heure de Paris.
# Les dates enregistrées par SQLite (datetime('now')) restent en UTC.
ENV TZ=Europe/Paris

COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY app/ /app/app/
COPY scripts/ /app/scripts/
COPY entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

# Utilisateur non-root + dossier de données lui appartenant
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data

# Volume pour les données SQLite
VOLUME ["/data"]

EXPOSE 8000

# L'entrypoint démarre en root (pour corriger les droits du volume /data hérité
# d'anciens conteneurs root), puis bascule sur appuser via gosu.
ENTRYPOINT ["/app/entrypoint.sh"]
