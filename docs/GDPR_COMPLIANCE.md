# 🛡️ Conformità GDPR — Nexus (IT Asset Manager)

Questo documento formalizza gli adempimenti organizzativi e le misure tecniche adottate dalla piattaforma **Nexus** in conformità al **Regolamento (UE) 2016/679 (GDPR)**.

---

## 1. Ambito e Finalità del Trattamento

**Nexus** è un applicativo aziendale interno dedicato esclusivamente al censimento, all'assegnazione e alla tracciabilità del ciclo di vita dei dispositivi IT aziendali assegnati ai dipendenti. Non raccoglie dati di utenti esterni o clienti finali.

---

## 2. Registro delle Attività di Trattamento (Art. 30 GDPR)

| Attività di trattamento | Categorie di interessati | Categorie di dati trattati | Base giuridica (Art. 6) | Tempi di conservazione |
| :--- | :--- | :--- | :--- | :--- |
| **Gestione account e accessi** | Dipendenti e Amministratori IT | Username, nome e cognome, email aziendale, ruolo, hash password (Argon2id), token di attivazione/refresh (hash SHA-256) | **Art. 6(1)(b)** Esecuzione del contratto di lavoro; **Art. 6(1)(f)** Sicurezza IT | Durata del rapporto lavorativo; anonimizzazione su procedura di offboarding |
| **Assegnazione e tracciabilità asset IT** | Dipendenti | Associazione dispositivo (`assigned_user_id`, `assigned_to`), stato bene, notifiche operative | **Art. 6(1)(b)** Esecuzione del contratto; **Art. 6(1)(f)** Tutela patrimonio aziendale | Fino a rientro del bene e successiva anonimizzazione dell'utente |
| **Audit Log e sicurezza applicativa** | Utenti autenticati | ID attore, azione eseguita, entità coinvolta, snapshot minimizzati (`redact_pii`), timestamp | **Art. 6(1)(f)** Legittimo interesse alla sicurezza e tracciabilità; **Art. 32** | Configurabile via `AUDIT_RETENTION_DAYS` (predefinito **365 giorni**) |
| **Protezione anti brute-force (Rate Limiter)** | Client HTTP/HTTPS | Indirizzo IP temporaneo in memoria / Redis per i limiti su `/login` e `/auth/*` | **Art. 6(1)(f)** Prevenzione accessi abusivi | Finestra temporale di 1 minuto (scadenza automatica) |
| **Backup DB e Archivi n8n** | Utenti e Asset censiti | Dump SQL MySQL (`backups/`) e archivi incrementali Audit Log (`n8n_data/*.jsonl`) | **Art. 32** Resilienza e disponibilità dei dati | Soggetti alla policy di retention aziendale e protezione d'accesso |

---

## 3. Misure di Sicurezza Tecniche e Organizzative (Art. 32 GDPR)

* **Minimizzazione e Pseudonimizzazione nei log (Art. 5(1)(c)):** `AuditLog.redact_pii()` oscura automaticamente campi sensibili (`email`, `full_name`, password, codici di attivazione, token) prima del salvataggio nei dettagli JSON.
* **Immutabilità dei log di Audit:** garantita a livello ORM tramite listener SQLAlchemy (`before_update` e `before_delete`) e assenza di endpoint HTTP di cancellazione/modifica.
* **Autenticazione e trasporto sicuro:**
  * Hashing password con **Argon2id** e policy minima lato server (>= 10 caratteri, maiuscola, minuscola, numero, simbolo).
  * Cambio password obbligatorio al primo accesso dell'amministratore iniziale (`must_change_password`).
  * Sessioni browser basate su **Cookie `HttpOnly`**, `SameSite=Lax`, protezione **CSRF** (`X-CSRF-TOKEN`) e flag `Secure` abilitato su HTTPS (`JWT_COOKIE_SECURE=true` in Kubernetes). Nessun token JWT viene salvato in `localStorage`.
  * Scadenza breve dell'`access_token` (15 min), **Refresh Token Rotation** e revoca istantanea tramite `token_version`.
* **Controllo accessi (RBAC):** separazione netta tra `admin` e `dipendente` verificata lato server su ogni endpoint.
* **Risorse statiche locali:** icone/font esterni verso CDN di terze parti rimossi per evitare la trasmissione di indirizzi IP verso server esterni.

---

## 4. Cookie e Informativa Privacy (Art. 13–14 GDPR)

* Nexus utilizza **esclusivamente cookie tecnici strettamente necessari** all'autenticazione sicura e alla difesa anti-CSRF (`access_token_cookie`, `refresh_token_cookie`, `csrf_access_token`, `csrf_refresh_token`).
* Non vengono impiegati cookie di profilazione, analisi o terze parti: secondo le linee guida del Garante per la protezione dei dati personali, i cookie tecnici sono esenti da banner di consenso.
* L'informativa completa è sempre consultabile alla rotta pubblica **`GET /privacy`**, collegata direttamente dalla schermata di accesso.

---

## 5. Esercizio dei Diritti dell'Interessato (Art. 15–20 GDPR)

* **Diritto di accesso e portabilità (Art. 15 e 20):**
  * Ogni utente può scaricare autonomamente tutti i propri dati (profilo, asset assegnati, notifiche, eventi di audit) tramite **`GET /users/me/gdpr-export`** (in formato JSON strutturato o `?format=pdf`) o dal pulsante dedicato nell'area dipendente.
  * L'amministratore può generare lo stesso export per uno specifico utente tramite **`GET /users/<id>/gdpr-export`**.
* **Diritto alla cancellazione / Anonimizzazione (Art. 17) e Offboarding:**
  * Finché il dipendente è in servizio ed utilizza beni aziendali, i dati sono necessari all'esecuzione del contratto e alla gestione dell'inventario (Art. 17(3)).
  * Alla cessazione del rapporto lavorativo, l'amministratore gestisce il rientro o la riassegnazione dei dispositivi (`409` di sicurezza se risultano ancora beni assegnati) ed esegue l'anonimizzazione irreversibile tramite **`DELETE /users/<id>/gdpr-erase`**:
    * `username` → `deleted_user_<id>`
    * `email` → `deleted_<id>@anonymized.local`
    * `full_name` → `Utente Rimosso`
    * revoca immediata di tutti i token, pulizia delle notifiche personali e registrazione di `gdpr_erased_at` e dell'evento `GDPR_ERASE` (mantenendo intatta l'integrità referenziale e l'immutabilità di `AuditLog`).

---

## 6. Conservazione e Pulizia Automatica (Retention — Art. 5(1)(e))

* Il parametro `AUDIT_RETENTION_DAYS` (predefinito `365` giorni) definisce la finestra massima di conservazione dei record in `audit_logs`.
* La pulizia schedulata viene eseguita automaticamente tramite:
  * **Kubernetes (`k8s/08-audit-retention-cronjob.yaml`):** `CronJob` eseguito ogni notte alle `03:00` con il comando `flask purge-audit-logs`.
  * **Server Linux / Docker Compose:** esecuzione pianificata via `cron` (`docker compose exec -T web flask purge-audit-logs`).
* I dump SQL in `backups/` (esclusi da Git) vanno protetti con cifratura simmetrica/asimmetrica (es. GPG AES-256, documentata in `docs/BACKUP_RESTORE.md`) e ruotati secondo la medesima policy di retention.