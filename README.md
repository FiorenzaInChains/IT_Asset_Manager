# 🚀 Nexus - IT Asset Manager

*Nexus* è una piattaforma web aziendale per il censimento, l'assegnazione, la manutenzione e la tracciabilità del ciclo di vita dei dispositivi informatici (laptop, monitor, smartphone, periferiche, ecc.).
Il sistema è progettato per garantire sicurezza applicativa, conformità GDPR, tracciabilità immutabile e facilità di deploy sia in sviluppo locale sia in produzione Kubernetes.

*(Nota: il repository su GitHub mantiene il nome tecnico `IT_Asset_Manager`, mentre il prodotto presentato è `Nexus`.)*

---

## 🛠️ Stack Tecnologico
* **Backend**: Python 3.13 + Flask (API REST + serving template HTML) + Gunicorn WSGI (`-w 1 --threads 4`)
* **Database**: MySQL 8.4.13 (migrazioni gestite con Alembic / Flask-Migrate)
* **Cache & Rate Limiting**: Redis (`redis:7-alpine`) per `Flask-Limiter` condiviso multi-replica (fallback automatico `memory://` nei test CI)
* **Frontend**: HTML5, CSS3, Vanilla JavaScript (zero dipendenze CDN esterne)
* **Sicurezza & GDPR**: Autenticazione JWT ibrida (**Cookie `HttpOnly` + `SameSite=Lax` + CSRF** per il browser; `Bearer` per automazioni/API), Refresh Token Rotation, revoca istantanea via `token_version`, hashing **Argon2id**, policy password, export dati (Art. 15/20), anonimizzazione Admin (Art. 17) e retention `AuditLog`
* **Reportistica & Import/Export**: Pandas, OpenPyXL, ODFpy e ReportLab (`.xlsx`, `.ods`, `.csv`, `.pdf`)
* **Automazioni**: n8n (monitoraggio notifiche/dispositivi fermi, report settimanali Excel, archiviazione incrementale Audit Log)
* **Infrastruttura & CI/CD**: Docker, Docker Compose, Kubernetes (MicroK8s multi-replica `replicas: 2` + `CronJob`), GitHub Actions (`ruff` + `pytest` + Docker build)

---

## ✨ Funzionalità Principali
* **Gestione dei Ruoli (RBAC)**: accesso differenziato per `admin` e `dipendente` con controlli lato server su ogni endpoint.
* **Primo Accesso Admin Protetto**: l'account iniziale `admin / admin` impone il cambio password obbligatorio (`must_change_password`) prima di sbloccare qualsiasi rotta applicativa.
* **Flusso di Attivazione Account & Recupero Password**: l'Admin crea l'utente senza password generando un codice monouso (salvato come hash SHA-256); chi smarrisce la password può inviare richiesta tramite `POST /auth/forgot-password` (protetto da anti-enumerazione).
* **Ciclo di Vita Dispositivi, Garanzie e Riparazioni**: gestione `warranty_until` (impostabile solo da Admin, filtrabile per stato garanzia), categorie personalizzabili, segnalazione `Cessato Utilizzo` (rientro automatico in magazzino se approvata) e `Richiesta Riparazione` (passaggio automatico a `"In riparazione"` se accettata).
* **Gestione Seriale Mancante**: i dispositivi inseriti senza seriale vengono salvati con `serial_number: null`, `serial_missing: true`, stato `"Da verificare"` e notifica automatica all'Admin (che si chiude automaticamente all'inserimento del seriale).
* **Ricerca, Filtri e Paginazione**: ricerca libera e filtri per categoria, modello, seriale, garanzia, stato e assegnatario con supporto alla paginazione (`?page=&per_page=`).
* **Import/Export Multiformato con Pre-validazione**: esportazione inventario in `.xlsx`, `.ods`, `.csv` e `.pdf`; importazione massiva con simulazione preventiva (`?dry_run=true`) che segnala errori prima di salvare.
* **Audit Log Immutabile e Conformità GDPR**: registro protetto da listener ORM (`before_update`/`before_delete`), redazione automatica PII (`redact_pii`), informativa pubblica `GET /privacy`, export dati personali (`GET /users/me/gdpr-export`, `GET /users/<id>/gdpr-export`), anonimizzazione irreversibile Admin (`DELETE /users/<id>/gdpr-erase`) e pulizia schedulata tramite CLI `flask purge-audit-logs`.

---

## 🚀 Avvio rapido in locale (Docker Compose)

### Prerequisiti
* Docker e Docker Compose installati.
* Git installato.

### Installazione passo dopo passo
1. Clona il repository:
   ```bash
   git clone https://github.com/FiorenzaInChains/IT_Asset_Manager.git
   cd IT_Asset_Manager
   ```

2. Configura le variabili d'ambiente:
   ```bash
   cp .env.example .env
   ```
   Apri `.env` e imposta password personali per MySQL e chiavi casuali sicure di **almeno 32 caratteri** per `JWT_SECRET_KEY` e `N8N_ENCRYPTION_KEY` (es. `openssl rand -hex 32`).

3. Avvia i container Docker (`db`, `redis`, `web`, `phpmyadmin`, `n8n`):
   ```bash
   docker compose up -d --build
   ```

4. Applica le migrazioni del database e popola gli utenti iniziali:
   *(attendi qualche secondo che `db` e `redis` risultino `healthy`)*
   ```bash
   docker compose exec web flask db upgrade
   docker compose exec web python seed.py
   ```

5. Accedi all'applicazione:
   * Web App: `http://localhost:5000/login` *(Informativa Privacy: `http://localhost:5000/privacy`)*
     * Admin iniziale: `admin` / `admin` *(con cambio password obbligatorio al primo accesso)*
     * Dipendente demo: `mario` / `mario`
   * phpMyAdmin (esposto solo in locale): `http://127.0.0.1:8080`
   * Automazioni n8n: `http://localhost:5678` *(vedi [`n8n/README.md`](n8n/README.md))*
   

> **Ruolo di `seed.py` e Bootstrap iniziale (stile account "root"):**  
> `seed.py` è uno script di inizializzazione idempotente pensato per il primo avvio su database vergine. Crea il primo amministratore di sistema (`admin / admin`) con cambio password obbligatorio (`must_change_password=True`), analogo all'account *root* di un cloud provider.  
> Al primo accesso, l'amministratore imposta una password personale e crea le utenze nominali per i tecnici IT (per garantire la tracciabilità individuale nell'`AuditLog`), riservando l'utenza `admin` ai soli accessi di emergenza (*break-glass*).  
> **Come disattivare l'utente demo `mario` in produzione:**
> * Con **Docker Compose**: imposta `SEED_DEMO_USERS=false` nel file `.env`.
> * Con **Kubernetes (`k8s/`)**: aggiungi `SEED_DEMO_USERS: "false"` in `k8s/01-configmap.yaml`.  
> In questo modo `seed.py` creerà **esclusivamente** il primo amministratore di bootstrap.

---

## 🧪 Linting, Test e CI/CD

Esecuzione locale dentro il container di sviluppo (`web`):

```bash
# Controllo statico del codice Python con Ruff (configurato in backend/ruff.toml)
docker compose exec web ruff check . --exclude migrations

# Suite completa di test API, sicurezza, cookie HttpOnly/CSRF e GDPR contro MySQL reale
docker compose exec -e RATELIMIT_ENABLED=false web pytest test_api.py -v
```

Per testare manualmente le API REST da VSCode (*REST Client*), è disponibile la collezione pronta in [`docs/requests.http`](docs/requests.http) (include anche `GET /health`).

Su GitHub Actions (`.github/workflows/ci.yml`), ogni push o pull request verso `main` esegue:
1. Linting con `ruff`
2. Migrazioni `flask db upgrade` + `seed.py` su servizio MySQL 8.0
3. Suite `pytest test_api.py -v`
4. Build dell'immagine Docker di produzione (`backend/Dockerfile`)

---

## 🛡️ Sicurezza e Conformità GDPR

La piattaforma implementa i controlli tecnici e documentali descritti in [`docs/GDPR_COMPLIANCE.md`](docs/GDPR_COMPLIANCE.md):
* **Trasporto sicuro dei token:** Cookie `HttpOnly`, `SameSite=Lax`, protezione **CSRF** (`X-CSRF-TOKEN`) e `Secure` abilitato su HTTPS (`JWT_COOKIE_SECURE=true` su Kubernetes).
* **Informativa Privacy e Diritti:** rotta pubblica `/privacy`, esportazione dati JSON/PDF (`/users/me/gdpr-export` e `/users/<id>/gdpr-export`) e anonimizzazione offboarding riservata all'Admin (`/users/<id>/gdpr-erase`).
* **Retention Audit Log (`AUDIT_RETENTION_DAYS`, predefinito `365` giorni):**
  * Su **Kubernetes**, è gestita automaticamente dal `CronJob` `k8s/08-audit-retention-cronjob.yaml` ogni notte alle `03:00`.
  * Su **server Linux / Docker Compose**, è eseguibile via CLI o pianificabile in `crontab` (es. `0 3 * * * cd /percorso/IT_Asset_Manager && docker compose exec -T web flask purge-audit-logs`).

---

## 🤖 Automazioni n8n

Nella cartella `n8n/` sono presenti 3 workflow pronti per l'importazione su `nexus_n8n` (autenticazione JWT `Bearer` verso `http://web:5000` sulla rete interna Docker):
* **`workflow-notifiche-seriali.json`**: monitoraggio notifiche aperte e dispositivi fermi da oltre 7 giorni.
* **`workflow-report-settimanale.json`**: statistiche settimanali inventario con allegato Excel (`.xlsx`).
* **`workflow-archivio-audit-log.json`**: archiviazione incrementale su file `.jsonl` degli Audit Log.

Per importazione, sicurezza e test passo passo consulta [`n8n/README.md`](n8n/README.md).

---

## 💾 Backup e Ripristino MySQL

Sono disponibili script dedicati in `scripts/` e la guida completa (inclusa cifratura GPG e comandi Windows PowerShell) in [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md).

```bash
chmod +x scripts/*.sh

# Esegue un backup consistente in backups/ (cartella esclusa da Git)
./scripts/backup_db.sh

# Verifica automatica end-to-end su database temporaneo senza toccare i dati reali
./scripts/verify_backup_restore.sh

# Ripristino su database principale
./scripts/restore_db.sh backups/nexus_backup_YYYYMMDD_HHMMSS.sql
```

---

## ☸️ Deploy su MicroK8s (Kubernetes) e Cloud AWS

I manifest Kubernetes sono nella cartella `k8s/` e includono **2 repliche** di `nexus-web` (`replicas: 2`) con **Redis condiviso** (`07-redis.yaml`), lock MySQL su `initContainer` per avvii simultanei sicuri e **CronJob** notturno di retention GDPR (`08-audit-retention-cronjob.yaml`).
Per portare la stessa architettura su **Amazon Web Services (AWS)** consulta [`docs/CLOUD_ARCHITECTURE.md`](docs/CLOUD_ARCHITECTURE.md).

### 1. Abilita gli addon necessari su MicroK8s
```bash
microk8s enable dns hostpath-storage ingress registry
```

### 2. Costruisci e pubblica l'immagine sul registry locale di MicroK8s
```bash
docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v1 .
docker push localhost:32000/nexus-backend:v1
```
*(In alternativa, puoi pubblicare l'immagine su Docker Hub aggiornando il campo `image:` in `k8s/04-web-deployment.yaml` e `k8s/08-audit-retention-cronjob.yaml`.)*

> **Guida completa (Linux/Ubuntu, Windows WSL2/Multipass e test dal vivo):** consulta [`docs/MICROK8S_DEPLOYMENT.md`](docs/MICROK8S_DEPLOYMENT.md).
### 3. Crea Namespace, Secret reali e certificato TLS HTTPS

```bash
# Crea il namespace 'nexus'
microk8s kubectl apply -f k8s/00-namespace.yaml

# Crea e compila il Secret con le password reali (file ignorato da Git)
cp k8s/02-secret.example.yaml k8s/02-secret.yaml
nano k8s/02-secret.yaml
microk8s kubectl apply -f k8s/02-secret.yaml

# Genera un certificato TLS di test/laboratorio per HTTPS (in produzione usa cert-manager/CA aziendale)
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout tls.key -out tls.crt -subj "/CN=nexus.local/O=Nexus"
microk8s kubectl create secret tls nexus-tls --cert=tls.crt --key=tls.key -n nexus
rm -f tls.key tls.crt
```

### 4. Applica i manifest e verifica il deploy
```bash
microk8s kubectl apply -f k8s/
microk8s kubectl apply -f k8s/02-secret.yaml
microk8s kubectl get pods,pvc,svc,ingress,cronjob -n nexus
```
*(Ogni pod di `nexus-web` esegue `flask db upgrade && python seed.py` nell'`initContainer` acquisendo un lock esclusivo `GET_LOCK` su MySQL prima di avviare Gunicorn.)*

### 5. Accesso all'app e a phpMyAdmin (ristretto)
* Aggiungi `127.0.0.1 nexus.local` (o l'IP del nodo MicroK8s) nel file `/etc/hosts` del client e apri `https://nexus.local`.
* **phpMyAdmin** non è esposto su Ingress pubblico: per accedervi in sicurezza dalla rete amministrativa usa:
  ```bash
  microk8s kubectl port-forward -n nexus svc/phpmyadmin 8080:80
  ```
  e apri `http://127.0.0.1:8080`.

### 6. Aggiornamento (upgrade) dell'applicazione
```bash
docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v2 .
docker push localhost:32000/nexus-backend:v2
microk8s kubectl set image deployment/nexus-web \
  db-migrate-and-seed=localhost:32000/nexus-backend:v2 \
  nexus-web=localhost:32000/nexus-backend:v2 -n nexus
microk8s kubectl rollout status deployment/nexus-web -n nexus
```

---

## 📁 Struttura del Progetto

```text
IT_Asset_Manager/
├── .github/workflows/ci.yml   # Pipeline CI (Ruff lint, Pytest + MySQL, Docker build)
├── backend/
│   ├── app.py                 # Entry point Flask, cookie HttpOnly, /privacy e CLI purge-audit-logs
│   ├── database.py            # Istanza SQLAlchemy
│   ├── extensions.py          # Configurazione Flask-Limiter (Redis / fallback memory://)
│   ├── models.py              # Modelli User, RefreshToken, Asset, Notification, ActivationToken, AuditLog
│   ├── routes.py              # Endpoint REST API (Auth, Asset, Notifiche, Audit, Import/Export, GDPR)
│   ├── security.py            # JWT blocklist, Argon2id, policy password, RBAC
│   ├── seed.py                # Utenti iniziali idempotenti (admin, mario)
│   ├── test_api.py            # Suite test funzionali, sicurezza, cookie/CSRF e GDPR
│   ├── ruff.toml              # Regole condivise Ruff (compatibilità Ubuntu / Windows)
│   ├── migrations/            # Migrazioni Alembic
│   ├── requirements.txt       # Dipendenze di produzione
│   ├── requirements-dev.txt   # Dipendenze di test e lint
│   └── Dockerfile             # Build multi-stage (dev / prod non-root)
├── frontend/
│   ├── js/main.js             # Logica client Vanilla JS (Cookie HttpOnly + CSRF)
│   └── templates/pagina_iniziale.html
├── k8s/                       # Manifest Kubernetes (MySQL, Redis, Web 2 repliche, phpMyAdmin, Ingress, CronJob)
├── n8n/                       # Workflow n8n e guida importazione/test
├── scripts/                   # Script verificati di backup e ripristino MySQL
├── docs/
│   ├── API_DOCUMENTATIONS.md  # Specifica completa delle API REST
│   ├── BACKUP_RESTORE.md      # Guida backup, ripristino e cifratura GPG
│   ├── CLOUD_ARCHITECTURE.md  # Blueprint di migrazione su AWS
│   ├── GDPR_COMPLIANCE.md     # Registro trattamenti, misure tecniche e procedure GDPR
│   ├── MICROK8S_DEPLOYMENT.md # Guida completa MicroK8s (Linux, Windows WSL2/Multipass, test)
│   ├── TUTORIAL_DEMO.md       # Guida walkthrough e demo end-to-end del sistema
│   └── requests.http          # Collezione chiamate API (VSCode REST Client)
├── .dockerignore
├── .env.example
├── .gitignore
└── docker-compose.yaml
```

---
*Progetto sviluppato per lo stage formativo presso NSE (New Solution Enterprise) SRL*