# 💾 Procedura di Backup e Ripristino MySQL - Nexus

Questa guida descrive la procedura verificata di backup e ripristino per il database MySQL del progetto **Nexus**, come richiesto dalle specifiche tecniche (§8 e §9) e dalle misure di sicurezza GDPR (Art. 32).

---

## 1. Linux / macOS / WSL / Git Bash

Assicurati che gli script abbiano i permessi di esecuzione (una sola volta):
```bash
chmod +x scripts/*.sh
```

### Eseguire un backup
```bash
./scripts/backup_db.sh
```
Il dump viene salvato in `backups/nexus_backup_YYYYMMDD_HHMMSS.sql` (cartella esclusa da Git).

### Verificare backup e ripristino senza toccare i dati reali
```bash
./scripts/verify_backup_restore.sh
```
Lo script esegue un backup reale, lo ripristina in un database temporaneo (`it_asset_manager_restore_test`), controlla il numero di righe delle tabelle principali (`alembic_version`, `users`, `assets`, `notifications`, `audit_logs`) e poi elimina il database temporaneo.

### Ripristinare un backup sul database principale
```bash
./scripts/restore_db.sh backups/nexus_backup_YYYYMMDD_HHMMSS.sql
```
*(In caso di ripristino completo da zero su un volume nuovo, assicurati che il container `db` sia avviato e sano prima di lanciare lo script: `docker compose up -d db`.)*

---

## 2. Windows PowerShell (per sviluppo locale)

### Backup
```powershell
New-Item -ItemType Directory -Force -Path backups | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
docker compose exec -T db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -u root --single-transaction --routines --triggers --events --no-tablespaces --set-gtid-purged=OFF "$MYSQL_DATABASE"' > "backups\nexus_backup_$ts.sql"
```

### Ripristino
```powershell
Get-Content "backups\nexus_backup_YYYYMMDD_HHMMSS.sql" -Raw | docker compose exec -T db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root "$MYSQL_DATABASE"'
```

---

## 3. Cifratura dei Backup (Conformità GDPR Art. 32)

Poiché i dump `.sql` contengono dati personali degli utenti (`users`, `notifications`, `audit_logs`), per l'archiviazione fuori dal server o a lungo termine i file devono essere **cifrati** (es. tramite **GPG AES-256**) e sottoposti alla stessa policy di retention applicata al database:

```bash
# Cifra un backup esistente con passphrase robusta (genera il file .sql.gpg) e rimuove il file in chiaro
gpg --symmetric --cipher-algo AES256 backups/nexus_backup_YYYYMMDD_HHMMSS.sql
rm -f backups/nexus_backup_YYYYMMDD_HHMMSS.sql

# Decifra al momento di un eventuale ripristino
gpg --output backups/nexus_backup_YYYYMMDD_HHMMSS.sql --decrypt backups/nexus_backup_YYYYMMDD_HHMMSS.sql.gpg
```

---

## 4. Backup manuale in ambiente Kubernetes (MicroK8s)

Se il database gira su MicroK8s (`StatefulSet` `mysql-0` nel namespace `nexus`), è possibile estrarre un dump consistente direttamente dal pod:

```bash
mkdir -p backups
TS=$(date +%Y%m%d_%H%M%S)
microk8s kubectl exec -n nexus mysql-0 -- sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -u root --single-transaction --routines --triggers --events --no-tablespaces --set-gtid-purged=OFF "$MYSQL_DATABASE"' \
  > "backups/nexus_k8s_backup_${TS}.sql"
```