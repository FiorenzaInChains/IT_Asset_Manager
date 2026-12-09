# 🎬 Guida Demo & Walkthrough End-to-End — Nexus

Questa guida descrive un percorso operativo completo (circa **10–15 minuti**) per provare e dimostrare dal vivo tutte le funzionalità di **Nexus**: interfaccia web, sicurezza applicativa (`Cookie HttpOnly` + `CSRF`), ciclo di vita dei dispositivi, conformità **GDPR**, automazioni **n8n**, test automatici, backup e alta disponibilità su **MicroK8s**.

---

## 0. Preparazione di un ambiente pulito (Docker Compose)

> **Prerequisito:** assicurati che MicroK8s sia spento (`microk8s stop`) per evitare conflitti di RAM o sulla porta `8080`.

Se desideri partire da un database vergine (per testare anche il cambio password iniziale `admin / admin`) senza perdere i workflow salvati su `n8n`:

```bash
docker compose down
docker volume rm it-asset-manager_mysql_data
docker compose up -d
```

Attendi circa **15 secondi** che `db` e `redis` risultino `healthy` (`docker compose ps`), poi applica le migrazioni ed esegui lo script di bootstrap `seed.py`:

```bash
docker compose exec web flask db upgrade
docker compose exec web python seed.py
```

> **Ruolo di `seed.py` (Bootstrap primo `admin`):**
> * In modalità **demo/sviluppo** (`SEED_DEMO_USERS=true`, predefinito), `seed.py` crea il primo amministratore **`admin / admin`** *(con cambio password obbligatorio al primo accesso)* e il dipendente demo **`mario / mario`**.
> * In **produzione aziendale** (`SEED_DEMO_USERS=false` in `.env` per Docker Compose, oppure in `k8s/01-configmap.yaml` per Kubernetes), `seed.py` crea **esclusivamente** il primo `admin` iniziale (stile account *root* di bootstrap), permettendo all'amministratore di accedere, cambiare subito la password e creare poi le utenze nominali dei tecnici IT.

Tieni pronte nel browser queste schede (preferibilmente in **finestra in incognito** per l'app web):
* **Nexus Web App:** `http://localhost:5000/login`
* **Informativa Privacy GDPR:** `http://localhost:5000/privacy`
* **phpMyAdmin:** `http://127.0.0.1:8080`
* **Automazioni n8n:** `http://localhost:5678`

*(Opzionale per verifiche API dirette: apri `docs/requests.http` in VSCode con estensione REST Client.)*

---

## 1. Primo accesso Admin & Verifica Cookie `HttpOnly` + `CSRF`

1. Apri `http://localhost:5000/login` e verifica il link **`Informativa Privacy (GDPR)`** (apre `/privacy`, consultabile senza login).
2. Torna al login ed entra con le credenziali iniziali di bootstrap: `admin` / `admin`.
3. Il sistema segnala `must_change_password: true` e indirizza automaticamente a **`#cambio-password`**:
   * Prova a forzare la navigazione su `#admin-utenti` nell'URL: il sistema ti riporta su `#cambio-password` (e qualsiasi chiamata API protetta riceve `403 Forbidden`).
   * Imposta una password conforme alla policy (es. `AdminSicura!2026`, min 10 caratteri con maiuscola, minuscola, numero e simbolo).
4. **Verifica tecnica in DevTools (`F12` → `Application` / `Archiviazione`):**
   * **Local Storage:** contiene **solo** `nexus_user` (metadati UI); **nessun token JWT** è presente in `localStorage`.
   * **Cookies:** sono presenti `access_token_cookie` e `refresh_token_cookie` con flag **`HttpOnly`** e **`SameSite=Lax`**, affiancati da `csrf_access_token` e `csrf_refresh_token` per la protezione `X-CSRF-TOKEN`.

---

## 2. Gestione Utenti, Attivazione e Recupero Password

1. Nella dashboard Admin (**Utenti**), clicca **`+ Nuovo utente`** e crea ad esempio `l.bianchi` (ruolo `dipendente`):
   * Il backend salva l'account inattivo senza password e mostra una sola volta il codice temporaneo monouso (salvato su DB come hash SHA-256).
   * Copia il codice di attivazione.
2. Clicca **`Esci`** (`POST /auth/logout` revoca la sessione lato server e rimuove i cookie dal browser).
3. Nella schermata di login clicca **`Attiva il tuo account - Nuova password`** (`#attivazione`), inserisci username `l.bianchi`, il codice temporaneo e scegli una password personale (es. `Dipendente!2026`).
4. Torna al login ed entra come `l.bianchi`:
   * Il dipendente accede esclusivamente alla propria **Area Dipendente** (se tenta `#admin-utenti` viene reindirizzato; le API admin rispondono `403`).
5. *(Opzionale)* Su `http://127.0.0.1:8080` (**phpMyAdmin → tabella `users`**) puoi verificare che tutte le password salvate iniziano con `$argon2id$` e non sono mai in chiaro.

---

## 3. Ciclo di vita dei Dispositivi (Seriale mancante, Garanzie e Riparazioni)

### Lato Dipendente (`l.bianchi`)
1. Clicca **`+ Nuovo dispositivo`**:
   * Inserisci Nome, Categoria, Modello e spunta **"Seriale mancante"** → salva.
   * Il bene viene salvato con stato **`Da verificare`**, `serial_number: null` e genera una notifica ad alta priorità per l'Admin.
2. Inserisci un secondo dispositivo con seriale valido (es. `SN-DEMO-001`, stato `In uso`).
3. Vai su **`Richiedi riparazione`** (`#richiesta-riparazione`), seleziona il dispositivo appena creato e invia la segnalazione di guasto.

### Lato Admin (`admin`)
1. Fai login come `admin`: nella barra di navigazione compare il **badge rosso/viola** con il numero delle notifiche aperte.
2. Vai in **Notifiche** (`#admin-notifiche`):
   * Sulla notifica **Seriale Mancante**, clicca **`Approva`** e inserisci il seriale reale nel prompt (es. `SN-RISOLTO-999`): il dispositivo passa automaticamente a **`In uso`** e la notifica si chiude.
   * Sulla **Richiesta Riparazione**, clicca **`Accetta (In riparazione)`**: lo stato del dispositivo in inventario si aggiorna automaticamente a **`In riparazione`**.
3. Vai in **Inventario Dispositivi** (`#admin-dispositivi`):
   * Apri **Modifica** su un dispositivo e imposta una **Scadenza garanzia** (`warranty_until`), poi prova i filtri combinati (ricerca libera, categoria, stato, garanzia).
   * Apri **+ Gestisci categorie** per aggiungere/rimuovere dinamicamente una categoria personalizzata.

---

## 4. Importazione intelligente (`dry_run`), Esportazione e Audit Log

1. **Importazione con pre-validazione (`POST /assets/import?dry_run=true`):**
   * Carica un file `.xlsx` / `.csv` / `.ods` contenente almeno una riga con stato errato o utente inesistente.
   * Il sistema esegue prima il controllo a vuoto (`dry_run=true`), mostra l'elenco degli errori trovati e chiede conferma prima di importare le sole righe valide.
2. **Esportazione multiformato (`GET /assets/export`):**
   * Dal menu **Esporta ▾** scarica l'inventario in Excel (`.xlsx`), LibreOffice (`.ods`), CSV (`.csv`) o PDF (`.pdf`).
3. **Registro Audit (`#admin-audit`):**
   * Mostra la cronologia immutabile delle operazioni (`LOGIN`, `CREATE_USER`, `CREATE_ASSET`, `UPDATE_ASSET`, `RESOLVE_NOTIFICATION`, `EXPORT_ASSETS`, ecc.) con snapshot `before` e `details` filtrati tramite `redact_pii()` (nessuna email, nome completo o credenziale esposta nei JSON di audit).

---

## 5. Conformità GDPR (Export Personale, Offboarding & Retention)

1. **Diritto di accesso e portabilità (Art. 15 e 20 GDPR):**
   * Dall'Area Dipendente clicca **`Esporta i miei dati (GDPR)`** (`GET /users/me/gdpr-export`): scarica il file JSON completo con profilo, dispositivi assegnati, notifiche ed eventi audit (disponibile anche in `?format=pdf`).
2. **Offboarding dipendente e Anonimizzazione (Art. 17 GDPR — solo Admin):**
   * In **Utenti** (`#admin-utenti`), clicca **`Disattiva`** su `l.bianchi` (verificando il rientro dei beni in magazzino o la riassegnazione).
   * Successivamente clicca **`Anonimizza GDPR`**: i dispositivi residui vengono eventualmente ritirati (`409` di sicurezza se ancora assegnati), lo username diventa `deleted_user_<id>`, nome `"Utente Rimosso"`, email anonimizzata, tutte le sessioni revocate e l'Audit Log mantiene intatta la propria integrità referenziale e immutabilità.
3. **Retention automatica Audit Log (Art. 5(1)(e) GDPR):**
   * Da terminale esegui la pulizia schedulabile oltre `AUDIT_RETENTION_DAYS` (predefinito `365` giorni):
     ```bash
     docker compose exec web flask purge-audit-logs
     ```

---

## 6. Automazioni n8n

1. Apri `http://localhost:5678` (con i 3 workflow importati da `n8n/` e la password admin aggiornata nel nodo **`Login API Nexus`**).
2. Clicca **`Execute workflow`** sul **Workflow 2 (Report Settimanale)** e ispeziona il nodo **`Prepara Riepilogo Report`**:
   * Scheda **JSON**: statistiche per stato, categoria e seriali mancanti.
   * Scheda **Binary**: allegato Excel `inventario_nexus.xlsx` generato in tempo reale.
3. Clicca **`Execute workflow`** sul **Workflow 3 (Archivio Audit Log)** e verifica da terminale il salvataggio incrementale in `.jsonl` nel volume persistente:
   ```bash
   docker compose exec n8n sh -c 'ls -lh /home/node/.n8n/audit_archive_*.jsonl && tail -n 5 /home/node/.n8n/audit_archive_*.jsonl'
   ```

---

## 7. Qualità del Codice, Test Automatici e Backup

```bash
# 1. Controllo statico Python (0 errori su Ubuntu e Windows)
docker compose exec web ruff check . --exclude migrations

# 2. Suite completa di test automatici contro MySQL reale (0 warning)
docker compose exec -e RATELIMIT_ENABLED=false web pytest test_api.py -v

# 3. Verifica end-to-end Backup & Ripristino su database temporaneo
./scripts/verify_backup_restore.sh
```

---

## 8. Collaudo Kubernetes su MicroK8s (Zero-Downtime & CronJob)

*(Per la procedura completa di setup su Linux/Ubuntu e Windows WSL2/Multipass consulta [`docs/MICROK8S_DEPLOYMENT.md`](MICROK8S_DEPLOYMENT.md).)*

1. Spegni Docker Compose e avvia MicroK8s:
   ```bash
   docker compose down
   microk8s start
   microk8s status --wait-ready
   ```
2. Verifica i pod attivi (**2 repliche** `nexus-web`, `redis`, `mysql-0`, `phpmyadmin`, `Ingress`, `CronJob`):
   ```bash
   microk8s kubectl get pods,pvc,svc,ingress,cronjob -n nexus
   curl -k -i https://nexus.local/health
   ```
3. **Test Zero-Downtime:** elimina uno dei due pod `nexus-web-...` e verifica immediatamente `/health` — la seconda replica continua a rispondere `200 OK` senza interruzioni mentre Kubernetes ricrea il pod.
4. **Test manuale del CronJob di retention GDPR:**
   ```bash
   microk8s kubectl create job --from=cronjob/nexus-audit-retention test-retention -n nexus
   microk8s kubectl logs -n nexus job/test-retention
   microk8s kubectl delete job test-retention -n nexus
   ```
5. **Accesso privato a phpMyAdmin:**
   ```bash
   microk8s kubectl port-forward -n nexus svc/phpmyadmin 8080:80
   ```
   Apri `http://127.0.0.1:8080` (premi `Ctrl + C` per chiudere il tunnel).
6. Spegni MicroK8s al termine della demo:
   ```bash
   microk8s stop
   ```