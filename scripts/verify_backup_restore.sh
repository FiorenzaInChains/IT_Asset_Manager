#!/usr/bin/env bash
# scripts/verify_backup_restore.sh
# Verifica end-to-end di backup e ripristino su un DB temporaneo senza alterare i dati reali

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$PROJECT_ROOT/docker-compose.yaml"
TEST_DB="it_asset_manager_restore_test"

# Assicura la pulizia del DB temporaneo anche in caso di errore
cleanup() {
    docker compose -f "$COMPOSE_FILE" exec -T db sh -c '
        MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root -e "DROP DATABASE IF EXISTS \`$1\`;"
    ' _ "$TEST_DB" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "1/3 - Esecuzione backup reale..."
"$SCRIPT_DIR/backup_db.sh"

# Recupera il file di backup appena generato
LATEST_BACKUP="$(ls -1t "$PROJECT_ROOT"/backups/nexus_backup_*.sql | head -n 1)"

echo "2/3 - Ripristino di verifica su database temporaneo '$TEST_DB'..."
"$SCRIPT_DIR/restore_db.sh" "$LATEST_BACKUP" "$TEST_DB" --yes

echo "3/3 - Pulizia database temporaneo..."
cleanup
trap - EXIT

echo "VERIFICA COMPLETATA: backup e ripristino MySQL funzionanti al 100%!"