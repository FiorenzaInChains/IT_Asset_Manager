# 🤖 Automazioni n8n - Nexus IT Asset Manager

Questa cartella contiene i workflow **n8n** esportati in formato JSON per l'orchestrazione e il monitoraggio automatico di **Nexus**, eseguiti tramite il servizio `nexus_n8n` definito in `docker-compose.yaml`.

I workflow comunicano con il backend Flask sulla rete interna Docker (`http://web:5000`) autenticandosi tramite **JWT** (`POST /login` in modalità `Bearer`, pienamente supportata dal backend ibrido accanto ai cookie `HttpOnly` del browser), nel pieno rispetto dei controlli RBAC, dell'Audit Log e della redazione PII.

---

## 📋 Workflow inclusi

1. **`workflow-notifiche-seriali.json`** — *Alert Seriali Mancanti e Dispositivi Fermi*
   - Schedulazione: ogni **15 minuti** (più *Avvio Manuale* per test/demo).
   - Interroga `GET /notifications?status=aperta` e `GET /assets`.
   - Rileva sia le notifiche aperte per seriale mancante sia eventuali dispositivi fermi da oltre **7 giorni** negli stati `"Da verificare"` o `"In riparazione"`.
   - Prepara un messaggio riepilogativo (`alert_message`) e, se `has_alerts = true`, può inoltrarlo via Webhook verso **Slack / Microsoft Teams / Discord** (nodo opzionale disabilitato di default).

2. **`workflow-report-settimanale.json`** — *Report Settimanale Inventario*
   - Schedulazione: ogni **lunedì alle 08:30** (più *Avvio Manuale* per test/demo).
   - Interroga `GET /assets` per calcolare i totali per stato e categoria e il numero di dispositivi con seriale mancante.
   - Scarica il file Excel aggiornato tramite `GET /assets/export?format=xlsx` e lo mantiene come allegato binario (`data`).
   - Prepara oggetto e corpo email con allegato pronti per l'invio agli amministratori tramite nodo SMTP (opzionale, disabilitato di default).

3. **`workflow-archivio-audit-log.json`** — *Archivio Esterno Incrementale Audit Log*
   - Schedulazione: ogni giorno alle **02:00** (più *Avvio Manuale* per test/demo).
   - Legge `GET /audit-logs?page=1&per_page=100` e confronta con `last_exported_id` salvato nello static data persistente di `n8n`.
   - Esporta **solo i nuovi record** in ordine cronologico crescente, li converte in file **JSON Lines** (`.jsonl`) datato e li salva nel volume persistente `/home/node/.n8n/audit_archive_YYYYMMDD_HHMMSS.jsonl` (con nodo Webhook SIEM/collector opzionale disabilitato di default).

---

## 🔐 Sicurezza e Prerequisiti

- **Mai salvare password reali nei file JSON**: in tutti i file `n8n/*.json` tracciati su Git deve restare il segnaposto `"SOSTITUISCI_CON_PASSWORD_ADMIN"`. La password reale va inserita **solo dentro la UI di `n8n`** dopo l'importazione.
- **Cambio password iniziale obbligatorio**: l'utente `admin` usato da `n8n` deve aver già completato il primo cambio password (`must_change_password = false`), altrimenti il backend restituisce `403` sulle chiamate successive al login.

---

## 🚀 Come importare i workflow in `n8n`

1. Avvia lo stack Docker Compose (con DB già migrato e popolato):
   ```bash
   docker compose up -d
   ```
2. Apri `http://localhost:5678` e accedi al tuo account locale `n8n`.
3. Crea un nuovo workflow vuoto → clicca `...` (in alto a destra) → **`Import from File...`** → seleziona il file `.json` desiderato.
4. Apri il nodo **`Login API Nexus`** e sostituisci `SOSTITUISCI_CON_PASSWORD_ADMIN` con la password reale del tuo `admin`.
5. Clicca **`Execute workflow`** per eseguire un test manuale immediato.
6. *(Opzionale)* Per attivare i nodi esterni (`Slack/Teams`, `Email SMTP`, `Collector SIEM`), configura URL/credenziali reali sul nodo interessato e riattivalo (`Enable`).

---

## 🧪 Come testare i 3 workflow

Prima di avviare i test, verifica che il backend sia sano (`GET http://localhost:5000/health` deve rispondere `200 OK`) e che la password reale sia stata impostata nel nodo **`Login API Nexus`**.

1. **`workflow-notifiche-seriali.json`**
   - Avvia il flusso con **`Execute workflow`**.
   - Verifica che **`Login API Nexus`** restituisca `200 OK` con l'`access_token` e che le chiamate `GET /notifications?status=aperta` e `GET /assets` si completino senza errori (`401`/`403`/`500`).
   - Controlla il nodo finale:
     - Se ci sono notifiche aperte o dispositivi fermi da oltre 7 giorni, `has_alerts` deve risultare `true` con `alert_message` valorizzato.
     - Se non ce ne sono, `has_alerts` deve risultare `false` e il flusso deve comunque terminare in verde.
   - *(Test extra opzionale)*: crea un dispositivo senza seriale su Nexus e rilancia il workflow per verificare l'intercettazione immediata della nuova notifica.

2. **`workflow-report-settimanale.json`**
   - Avvia il flusso con **`Execute workflow`**.
   - Verifica che il nodo di elaborazione calcoli correttamente i totali per stato/categoria e il conteggio dei seriali mancanti.
   - Apri l'output del nodo `GET /assets/export?format=xlsx` e seleziona la scheda **Binary**: deve risultare presente l'allegato `data` (`.xlsx` valido, non un payload JSON di errore).
   - Scarica il file dall'anteprima di `n8n` e controlla che si apra correttamente in Excel o LibreOffice Calc, insieme a oggetto e corpo email nel nodo finale.

3. **`workflow-archivio-audit-log.json` (verifica incrementale e anti-duplicati)**
   - **1ª esecuzione:** avvia con **`Execute workflow`**. Controlla (con il comando nella sezione seguente) che sia stato creato il file `audit_archive_YYYYMMDD_HHMMSS.jsonl` in `/home/node/.n8n/`.
   - **2ª esecuzione (subito dopo, senza nuove azioni su Nexus):** rilancia **`Execute workflow`**. Verifica che **non** vengano esportati duplicati né scritti nuovi record, poiché non ci sono log con `id > last_exported_id`.
   - **3ª esecuzione (dopo una nuova azione su Nexus):** esegui un'operazione tracciata (es. creazione o modifica di un asset), rilancia **`Execute workflow`** e verifica che vengano archiviati **esclusivamente** i nuovi record generati.

---

## 📂 Ispezionare i file JSONL archiviati dal Workflow 3

I file salvati dal Workflow 3 risiedono nel volume persistente `n8n_data` (`/home/node/.n8n/`). Puoi controllarli da terminale con:

```bash
docker compose exec n8n sh -c 'ls -lh /home/node/.n8n/audit_archive_*.jsonl && tail -n 10 /home/node/.n8n/audit_archive_*.jsonl'
```

---

## 🗺️ Evoluzioni future

- **Alert automatici su garanzie in scadenza (`warranty_until`)**: il campo `warranty_until` e il filtro `?warranty=` sono già attivi nelle API di `Asset`; è possibile aggiungere un quarto workflow schedulato per avvisare gli amministratori 30 giorni prima della scadenza.
- **Smistamento automatico richieste dipendenti (`POST /notifications`)**: avendo già attivi gli endpoint per *Cambio Credenziali*, *Richiesta Dispositivo* e *Richiesta Riparazione*, è possibile integrare un inoltro automatico verso Slack / Microsoft Teams / Email IT.

> **Nota infrastrutturale:** `n8n` resta intenzionalmente in `docker-compose.yaml` separato dai manifest `k8s/` di Nexus; in un cluster aziendale può comunque chiamare le API HTTPS di Nexus (modalità `Bearer`) come servizio orchestratore esterno condiviso.