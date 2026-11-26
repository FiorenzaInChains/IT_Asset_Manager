#!/usr/bin/env bash
# scripts/backup_db.sh
# Esegue un backup consistente del database MySQL dal container Docker senza esporre password in CLI

set -euo pipefail

# Cartella di destinazione dei backup nella root del progetto
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BACKUP_DIR="$PROJECT_ROOT/backups"
mkdir -p "$BACKUP_DIR"

# Nome file con data e ora (es. nexus_backup_20261126_123000.sql)
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="$BACKUP_DIR/nexus_backup_${TIMESTAMP}.sql"

# Verifica che il container db sia in esecuzione prima di iniziare
if ! docker compose -f "$PROJECT_ROOT/docker-compose.yaml" ps --status running --services | grep -qx "db"; then
    echo "Errore: il servizio Docker 'db' non è in esecuzione. Avvialo con: docker compose up -d db" >&2
    exit 1
fi

echo "Avvio backup MySQL verso: $BACKUP_FILE"

# --single-transaction garantisce uno snapshot coerente InnoDB senza bloccare le tabelle
# --set-gtid-purged=OFF evita conflitti GTID durante il ripristino su altri server/cluster (es. MicroK8s)
if ! docker compose -f "$PROJECT_ROOT/docker-compose.yaml" exec -T db sh -c '
    MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump \
        -u root \
        --single-transaction \
        --routines \
        --triggers \
        --events \
        --no-tablespaces \
        --set-gtid-purged=OFF \
        "$MYSQL_DATABASE"
' > "$BACKUP_FILE"; then
    rm -f "$BACKUP_FILE"
    echo "Errore durante l'esecuzione di mysqldump." >&2
    exit 1
fi

# Controllo che il file generato non sia vuoto
if [ ! -s "$BACKUP_FILE" ]; then
    rm -f "$BACKUP_FILE"
    echo "Errore: il file di backup generato è vuoto." >&2
    exit 1
fi

FILE_SIZE="$(du -h "$BACKUP_FILE" | cut -f1)"
echo "Backup completato con successo ($FILE_SIZE): $BACKUP_FILE"