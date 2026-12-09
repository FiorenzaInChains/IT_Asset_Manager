# ☁️ Architettura Cloud (AWS) — Nexus IT Asset Manager

Questo documento descrive come portare **Nexus** dall'ambiente di sviluppo/collaudo locale (**Docker Compose** e **MicroK8s**) a un'infrastruttura cloud di produzione su **Amazon Web Services (AWS)**, riutilizzando direttamente gli artefatti già realizzati e testati nel repository (`backend/Dockerfile` stage `prod` e manifest `k8s/`).

> **Nota:** l'architettura qui descritta è un blueprint progettuale allineato ai componenti reali dell'applicazione (senza file Terraform/IaC non testati in assenza di account AWS aziendale).

---

## 1. Perché Nexus è già *Cloud-Ready*

Il backend e i manifest di deploy includono già i requisiti necessari per girare dietro un Load Balancer o in un cluster cloud gestito:

* **Immagine di produzione isolata (`backend/Dockerfile` target `prod`):** multi-stage build con Python 3.13, server WSGI **Gunicorn** (`-w 1 --threads 4`), esecuzione con utente non-root (`appuser`) e inclusione statica del frontend.
* **Architettura multi-replica con Redis condiviso:** il backend è stateless (JWT + MySQL) e condivide i contatori di `Flask-Limiter` su **Redis** (`k8s/07-redis.yaml`), girando già con **`replicas: 2`** e lock MySQL nell'`initContainer` (`GET_LOCK`).
* **Gestione Proxy e HTTPS (`TRUST_PROXY=true` e `JWT_COOKIE_SECURE=true`):** attiva `Werkzeug ProxyFix` per leggere IP reale e protocollo dietro Load Balancer AWS, emettendo cookie `HttpOnly; Secure; SameSite=Lax`.
* **Healthcheck applicativo (`GET /health`):** verifica in tempo reale la raggiungibilità di Flask e MySQL, pronto per Target Group Health Check di AWS ALB e probe Kubernetes.
* **Retention GDPR automatizzata:** `CronJob` (`k8s/08-audit-retention-cronjob.yaml`) con comando `flask purge-audit-logs`.
* **Configurazione esterna (12-Factor App):** nessuna credenziale nel codice; tutte le variabili e i segreti vengono iniettati tramite `ConfigMap` / `Secret`.

---

## 2. Mappatura Locale / MicroK8s → Servizi AWS

| Componente attuale (Locale / MicroK8s) | Servizio AWS consigliato | Ruolo in produzione |
| :--- | :--- | :--- |
| Registry locale MicroK8s (`localhost:32000`) | **Amazon ECR** (*Elastic Container Registry*) | Repository privato e cifrato delle immagini Docker di `nexus-web` |
| Cluster MicroK8s (`k8s/04-web-deployment.yaml`, `replicas: 2`) | **Amazon EKS** *(o ECS Fargate)* | Orchestrazione multi-nodo e multi-AZ ad alta disponibilità |
| StatefulSet MySQL (`k8s/03-mysql-statefulset.yaml`) | **Amazon RDS for MySQL 8.4** | Database gestito in subnet privata con Multi-AZ, patch e snapshot automatici |
| Redis interno (`k8s/07-redis.yaml`) | **Amazon ElastiCache (Redis)** | Storage gestito e ad alta disponibilità per `Flask-Limiter` multi-replica |
| Kubernetes Secret (`k8s/02-secret.yaml`) | **AWS Secrets Manager** | Custodia e rotazione sicura di `JWT_SECRET_KEY` e credenziali DB |
| Ingress TLS (`k8s/06-ingress-https.yaml` + `nexus-tls`) | **AWS ALB** + **AWS Certificate Manager (ACM)** | Terminazione HTTPS con certificati TLS pubblici gratuiti e auto-rinnovati |
| CronJob retention (`k8s/08-audit-retention-cronjob.yaml`) | **Kubernetes CronJob su EKS** | Pulizia schedulata degli Audit Log secondo `AUDIT_RETENTION_DAYS` |
| Backup su disco (`backups/*.sql.gpg`) + Audit `.jsonl` | **Amazon S3** + **Amazon CloudWatch** | Archiviazione durevole e cifrata di dump, log applicativi e Audit Log |
| Automazioni `n8n` (`docker-compose.yaml`) | **EC2 / ECS dedicato** (o servizio aziendale condiviso) | Esegue i workflow pianificati chiamando le API HTTPS di Nexus (Bearer JWT) |

---

## 3. Schema Architetturale su AWS (VPC)

```text
                        [ Utenti Aziendali / Browser ]
                                      │
                               HTTPS (porta 443)
                                      ▼
                ┌───────────────────────────────────────────┐
                │   Subnet Pubblica (Multi-AZ)              │
                │   AWS Application Load Balancer (ALB)     │
                │   + Certificato TLS (ACM) + AWS WAF       │
                └─────────────────────┬─────────────────────┘
                                      │ HTTP interno (X-Forwarded-*)
                                      ▼
                ┌───────────────────────────────────────────┐
                │   Subnet Privata Applicativa (Multi-AZ)   │
                │   Amazon EKS (Deployment nexus-web >= 2)  │
                │   - TRUST_PROXY=true                      │
                │   - JWT_COOKIE_SECURE=true                │
                │   - Healthcheck: GET /health              │
                └──────────┬─────────────────────┬──────────┘
                           │                     │
                           ▼                     ▼
      ┌─────────────────────────────┐   ┌─────────────────────────────┐
      │ Subnet Privata Dati         │   │ Subnet Privata Cache        │
      │ Amazon RDS for MySQL 8.4    │   │ Amazon ElastiCache (Redis)  │
      │ (Multi-AZ + Backup S3)      │   │ (Rate Limiter condiviso)    │
      └─────────────────────────────┘   └─────────────────────────────┘
```

---

## 4. Scenari di Deploy per l'Azienda

### Scenario A — Azienda con Kubernetes gestito (**Amazon EKS**)
I manifest nella cartella `k8s/` sono riutilizzabili quasi integralmente apportando solo 4 adattamenti operativi:
1. Caricare l'immagine prod su **Amazon ECR** e aggiornare `image:` in `k8s/04-web-deployment.yaml` e `k8s/08-audit-retention-cronjob.yaml`.
2. Puntare `MYSQL_HOST` in `k8s/01-configmap.yaml` all'endpoint privato di **Amazon RDS** (rimuovendo `k8s/03-mysql-statefulset.yaml`), ed eventualmente `RATELIMIT_STORAGE_URI` verso **Amazon ElastiCache** (rimuovendo `k8s/07-redis.yaml`).
3. Rimuovere `k8s/05-phpmyadmin-restricted.yaml` (in produzione l'accesso DB avviene solo via Bastion Host / AWS Session Manager / VPN).
4. Sostituire l'Ingress locale con **AWS Load Balancer Controller** + certificato **ACM** (`JWT_COOKIE_SECURE: "true"` è già impostato).

### Scenario B — Azienda snella (**Amazon EC2** singolo nodo)
Per team piccoli o ambienti intranet dietro VPN aziendale:
1. Avvio di una singola istanza **EC2 Ubuntu LTS** con Security Group ristretto alla sola VPN/rete aziendale (porte `443` / `22`).
2. Esecuzione diretta con **MicroK8s** (seguendo la guida già presente nel `README.md`) oppure **Docker Compose** target `prod` dietro reverse proxy HTTPS, collegato opzionalmente ad **Amazon RDS** e backup cifrati su **Amazon S3**.

---

## 5. Checklist di Sicurezza prima della messa online pubblica

* [ ] Nessuna credenziale di sviluppo o chiave temporanea riutilizzata (`JWT_SECRET_KEY` e password DB rigenerate in **AWS Secrets Manager**).
* [ ] Primo cambio password `admin` completato immediatamente dopo il `seed.py` iniziale.
* [ ] Database e Redis collocati esclusivamente in **subnet private** non raggiungibili da Internet.
* [ ] `phpMyAdmin` non deployato in produzione pubblica.
* [ ] Cookie `HttpOnly; Secure; SameSite=Lax` + `CSRF` attivi (`JWT_COOKIE_SECURE=true` già abilitato in `k8s/01-configmap.yaml`, da verificare dietro certificato TLS reale ACM).
* [ ] Backup SQL cifrati (`GPG` / KMS su S3) e policy retention (`AUDIT_RETENTION_DAYS`) verificata in base ai requisiti legali aziendali.

---

## 6. Stima Economica (TCO / FinOps)

### 6.1 Nota FinOps: ipotesi e limiti della stima
I valori riportati di seguito sono **stime indicative On-Demand** espresse in **Euro (€/mese)** come ordini di grandezza orientativi (convertiti indicativamente dai listini AWS in USD al netto di IVA/imposte locali e soggetti a oscillazioni del tasso di cambio EUR/USD). **Non costituiscono un preventivo commerciale vincolante**: prima del provisioning reale è necessario generare un calcolo puntuale tramite **AWS Pricing Calculator**.

**Assunzioni di riferimento:**
* **Regione AWS:** Europa (`eu-south-1` Milano o `eu-west-1` Irlanda).
* **Profilo d'uso:** piattaforma B2B aziendale interna (50–500 dipendenti), traffico HTTP/HTTPS moderato, egress Internet contenuto e generazione on-demand di report `.xlsx`/`.ods`/`.csv`/`.pdf`.
* **Storage e retention:** database iniziale inferiore a 20 GB; dump SQL cifrati (`.sql.gpg`) e archivi `.jsonl` allineati a `AUDIT_RETENTION_DAYS=365` (`k8s/08-audit-retention-cronjob.yaml`).
* **Perimetro:** costi riferiti al solo ambiente di **produzione** (eventuali ambienti `dev`/`staging` vanno sommati in proporzione alle ore di attività).

---

### 6.2 Scomposizione delle voci di costo e Cost Driver

| Area / Servizio AWS | Componente Nexus mappato | Principali *Cost Driver* |
| :--- | :--- | :--- |
| **Compute & Orchestrazione** (`EC2`, `ECS Fargate`, `EKS`) | `nexus-web` (`replicas: 2`, `100m–500m CPU`, `256–512 MiB RAM`), eventuale `n8n` | Costo fisso del Control Plane EKS (~€68/mese, assente su ECS/EC2), classe/numero istanze o vCPU/RAM Fargate, ore di esecuzione |
| **Database gestito** (`RDS for MySQL 8.4`) | Sostituisce `k8s/03-mysql-statefulset.yaml` | Classe istanza (`db.t4g.*`), opzione **Multi-AZ** (raddoppia compute e storage), GB GP3 allocati, retention snapshot |
| **Cache in-memory** (`ElastiCache Redis`) | Sostituisce `k8s/07-redis.yaml` per `Flask-Limiter` | Nodo dedicato vs pod in-cluster, eventuale replica Multi-AZ |
| **Networking & Sicurezza** (`ALB`, `ACM`, `WAF`, `NAT Gateway`, IPv4) | `k8s/06-ingress-https.yaml`, `TRUST_PROXY=true`, `JWT_COOKIE_SECURE=true` | Ore attive ALB e NAT Gateway, LCU/GB processati, numero regole **AWS WAF**, indirizzi IPv4 pubblici; certificati **ACM** gratuiti su ALB |
| **Storage, Registry & Segreti** (`ECR`, `S3`, `CloudWatch`, `Secrets Manager`) | Immagine prod `backend/Dockerfile`, backup `.sql.gpg`, archivi `n8n` `.jsonl`, `k8s/02-secret.yaml` | GB di immagini/backup salvati, numero di segreti custoditi, GB di log ingeriti e giorni di retention su CloudWatch |

---

### 6.3 Tabella comparativa dei profili di costo indicativi (mensili)

| Voce di costo | Profilo 1: Snello / Intranet (`EC2`) | Profilo 2: Standard Produzione (`EKS` / `ECS Fargate`) | Profilo 3: Enterprise / Alta Disponibilità (`EKS Multi-AZ`) |
| :--- | :--- | :--- | :--- |
| **Target d'uso** | Team piccolo, intranet dietro VPN, singolo nodo Docker/MicroK8s | Azienda media, `replicas: 2`, failover automatico su più AZ | Azienda strutturata, SLA elevati, `WAF` e `n8n` dedicati |
| **Compute & Orchestrazione** | 1 × `EC2` (`t3.small`/`medium` per app + Redis + `n8n`): **~€18–€37** | `EKS` Control Plane + 2 nodi: **~€125–€150** *(oppure `ECS Fargate`: **~€42–€65**)* | `EKS` Control Plane + 3+ nodi Multi-AZ + `n8n`: **~€185–€275** |
| **Database (`MySQL 8.4`)** | Locale su EBS o `RDS` Single-AZ (`db.t4g.micro`): **~€0–€18** | `RDS` **Multi-AZ** (`db.t4g.small`) + GP3: **~€50–€70** | `RDS` **Multi-AZ** (`db.t4g.medium`) + backup estesi: **~€110–€150** |
| **Cache (`Redis`)** | Container in locale (`nexus_redis`): **€0** | `ElastiCache` 1 nodo (`t4g.micro`): **~€11–€17** | `ElastiCache` **Multi-AZ** (Primary + Replica): **~€28–€46** |
| **Network, ALB, WAF, S3, ECR, Log, Segreti** | EBS/S3 backup, IPv4 pubblico, CloudWatch base: **~€9–€23** | `ALB` + 1 `NAT Gateway` + `ACM` (€0) + `ECR`/`S3`/`Secrets`/`CW`: **~€60–€83** | `ALB` + `AWS WAF` + `NAT` Multi-AZ + `S3`/`ECR`/`Secrets`/`CW` estesi: **~€110–€165** |
| **Totale indicativo (EUR/mese)** | **~€27 – €78 / mese** | **~€245 – €320 / mese** *(con EKS)*<br>**~€165 – €235 / mese** *(con ECS Fargate)* | **~€435 – €635+ / mese** |

---

### 6.4 Azioni concrete di ottimizzazione FinOps per Nexus

1. **Scelta dell'orchestratore (`ECS Fargate` vs `EKS`) e Redis in-cluster:**
   Per un singolo applicativo leggero come Nexus (`nexus-web` richiede `100m–500m CPU` e `256–512 MiB` RAM), adottare **ECS Fargate** elimina il costo fisso del Control Plane EKS (~€68/mese). In alternativa su EKS, mantenere `k8s/07-redis.yaml` come pod in-cluster (invece di un nodo ElastiCache dedicato) azzera il costo gestito finché il rate limiter non richiede SLA dedicati.
2. **Right-sizing e immagini snelle (`backend/Dockerfile` stage `prod`):**
   Monitorare il consumo reale con `CloudWatch Container Insights` evitando di sovradimensionare i limiti dei pod e impostare **Lifecycle Policy su Amazon ECR** (es. conservare solo gli ultimi 5–10 tag `:vX`) per evitare costi crescenti di registry.
3. **Lifecycle S3, `AUDIT_RETENTION_DAYS` e retention CloudWatch:**
   * Applicare regole **S3 Lifecycle** sui dump cifrati `.sql.gpg` e sugli archivi `.jsonl` di `n8n` (transizione a *S3 Standard-IA* o *Glacier Instant Retrieval* dopo 30–90 giorni e scadenza allineata a `AUDIT_RETENTION_DAYS=365`).
   * Impostare una scadenza esplicita sui Log Group di **CloudWatch** (es. 30–90 giorni invece di *Never Expire*), dato che i log storici applicativi sono già gestiti su `audit_logs` e `n8n`.
4. **Ottimizzazione traffico di rete (`Gateway VPC Endpoint`):**
   Attivare un **Gateway VPC Endpoint gratuito per Amazon S3** nella VPC privata per inviare i backup senza passare (e pagare traffico) attraverso il NAT Gateway.
5. **Spegnimento automatico ambienti non produttivi:**
   Schedulare lo stop di eventuali ambienti `dev`/`staging` (EC2, RDS e task) fuori orario lavorativo (es. 19:00–08:00 e weekend), ottenendo una riduzione fino al **~65%** dei costi compute non produttivi.
6. **Governance, Tagging e Impegni (Savings Plans / Reserved Instances):**
   Applicare tag FinOps obbligatori (`Project=Nexus`, `Environment`, `Owner`, `CostCenter`), configurare **AWS Budgets** con alert automatici al 50%, 80% e 100% della soglia mensile e, dopo 1–3 mesi di baseline stabile, valutare **Compute Savings Plans** e **RDS Reserved Instances** (risparmio indicativo del 25–40% rispetto all'On-Demand).