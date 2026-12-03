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