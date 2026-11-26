#!/usr/bin/env bash
# scripts/restore_db.sh
# Ripristina un dump .sql dentro il container MySQL e verifica la presenza delle tabelle principali

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$PROJECT_ROOT/docker-compose.yaml"

# Controllo argomenti: richiede il percorso del file .sql (opzionale: nome DB destinazione e --yes)
if [ "$#" -lt 1 ]; then
    echo "Uso: $0 <percorso_file_backup.sql> [nome_db_destinazione] [--yes]" >&2
    exit 1
fi

BACKUP_FILE="$1"
TARGET_DB="${2:-}"
AUTO_YES="${3:-}"

if [ "$TARGET_DB" = "--yes" ]; then
    TARGET_DB=""
    AUTO_YES="--yes"
fi

# Verifica esistenza e contenuto del file di backup
if [ ! -f "$BACKUP_FILE" ] || [ ! -s "$BACKUP_FILE" ]; then
    echo "Errore: file di backup non trovato o vuoto: $BACKUP_FILE" >&2
    exit 1
fi

# Verifica che il container db sia attivo
if ! docker compose -f "$COMPOSE_FILE" ps --status running --services | grep -qx "db"; then
    echo "Errore: il servizio Docker 'db' non è in esecuzione." >&2
    exit 1
fi

# Se non è stato specificato un DB alternativo, usa MYSQL_DATABASE configurato nel container
if [ -z "$TARGET_DB" ]; then
    TARGET_DB="$(docker compose -f "$COMPOSE_FILE" exec -T db sh -c 'printf "%s" "$MYSQL_DATABASE"')"
fi

# Validazione di sicurezza sul nome del database (solo lettere, numeri e underscore)
if [[ ! "$TARGET_DB" =~ ^[a-zA-Z0-9_]+$ ]]; then
    echo "Errore: nome database non valido: $TARGET_DB" >&2
    exit 1
fi

# Chiede conferma esplicita prima di sovrascrivere (a meno che non sia passato --yes)
if [ "$AUTO_YES" != "--yes" ]; then
    read -r -p "Vuoi ripristinare '$BACKUP_FILE' nel database '$TARGET_DB'? [s/N] " REPLY
    if [[ ! "$REPLY" =~ ^[sSyY]$ ]]; then
        echo "Ripristino annullato."
        exit 0
    fi
fi

echo "Preparazione database '$TARGET_DB'..."
docker compose -f "$COMPOSE_FILE" exec -T db sh -c '
    MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root -e \
        "CREATE DATABASE IF NOT EXISTS \`$1\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
' _ "$TARGET_DB"

echo "Ripristino dei dati da '$BACKUP_FILE' in corso..."
docker compose -f "$COMPOSE_FILE" exec -T db sh -c '
    MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root "$1"
' _ "$TARGET_DB" < "$BACKUP_FILE"

echo "Verifica post-ripristino delle tabelle e dei record su '$TARGET_DB':"
docker compose -f "$COMPOSE_FILE" exec -T db sh -c '
    MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root -D "$1" -e "
        SELECT '\''alembic_version'\'' AS tabella, COUNT(*) AS righe FROM alembic_version
        UNION ALL SELECT '\''users'\'', COUNT(*) FROM users
        UNION ALL SELECT '\''assets'\'', COUNT(*) FROM assets
        UNION ALL SELECT '\''notifications'\'', COUNT(*) FROM notifications
        UNION ALL SELECT '\''audit_logs'\'', COUNT(*) FROM audit_logs;
    "
' _ "$TARGET_DB"

echo "Ripristino e verifica su '$TARGET_DB' completati con successo."