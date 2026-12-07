# JobTracker — Smart Job Finder & Auto-Apply (Odoo 17 + Docker Compose)

![Odoo](https://img.shields.io/badge/Odoo-17.0-714B67?logo=odoo&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Full **Odoo 17** module (`job_tracker`) built for PyCharm + Docker Compose that discovers matching job opportunities, scores them (`0–100%`) against candidate preferences, imports LinkedIn/webpage job URLs, generates QWeb PDF application dossiers, schedules 7-day follow-up activities, and sends application emails (tested safely via Mailpit).

---

## Key Features (v1.1)

- **Candidate Profile & Preferences (`job.profile`, `job.skill`):** Target keywords, skill tags, work mode, contract preference, PDF CV upload, and auto-demand threshold.
- **Live Job Discovery (`job.fetcher`):** Pulls live offers from **Remotive** & **Arbeitnow** (zero API key) + optional **RapidAPI JSearch** (LinkedIn/Indeed) via button or 6-hour Odoo Cron.
- **LinkedIn / Job URL Importer (`job.import.wizard`):** Paste any LinkedIn or careers page URL; parses JSON-LD `JobPosting` / OpenGraph metadata and auto-scores the offer.
- **Demand Sender & Pipeline (`job.application`):** Kanban (`Matched → Draft → Sent → Interview → Offer → Rejected`), Chatter, Graph & Pivot analytics, QWeb PDF Application Dossier, 1-click email with attached CV, and automated **7-day follow-up activities**.
- **Automated Testing & CI:** 8 `TransactionCase` unit tests (`tests/test_job_tracker.py`) + GitHub Actions CI workflow (`.github/workflows/ci.yml`).

---

## Quick Start in PyCharm

1. Open `jobtracker/` in **PyCharm** with **Docker Desktop** running:
   ```bash
   docker compose up -d
   ```
2. Open **Odoo** (`http://localhost:8069`) → create DB `jobtracker_db` (Master Password: `admin`).
3. Enable **Developer Mode** in Settings → **Apps → Update Apps List** → install **JobTracker**.
4. Open **Mailpit** (`http://localhost:8025`) to inspect sent application emails and attached PDFs.

### Reload After Editing Code in PyCharm
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d jobtracker_db -u job_tracker --stop-after-init
docker compose restart odoo
```

### Run All 8 Automated Unit Tests
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d jobtracker_db -u job_tracker --test-tags /job_tracker --stop-after-init
```
