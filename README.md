# JobTracker — Smart Job Finder & Auto-Apply (Odoo 17 + Docker Compose + PyCharm)

Full Odoo 17 module (`job_tracker`) designed to manage candidate job preferences, discover live matching job offers (Remotive, Arbeitnow, optional RapidAPI JSearch for LinkedIn/Indeed, or manual LinkedIn URLs), compute deterministic match scores (`0–100%`), generate PDF application dossiers (QWeb), and send application emails (tested safely via Mailpit).

---

## Project Structure

```text
jobtracker/
├── docker-compose.yml               # Odoo 17 + PostgreSQL 16 + Mailpit
├── config/odoo.conf                 # Odoo config mounting ./custom_addons
├── requirements-dev.txt             # Optional local PyCharm dev hints
└── custom_addons/job_tracker/       # Odoo 17 Addon
    ├── __manifest__.py
    ├── security/ir.model.access.csv
    ├── data/
    │   ├── mail_server_data.xml     # Auto-configures Mailpit SMTP (mailpit:1025)
    │   ├── mail_template.xml        # Application email template + PDF dossier
    │   ├── cron_jobs.xml            # Auto-fetch every 6 hours
    │   └── demo_data.xml            # Seed skills, profile & 2 sample offers
    ├── models/
    │   ├── candidate_profile.py     # job.profile & job.skill
    │   ├── job_offer.py             # job.offer & quick-apply
    │   ├── job_application.py       # job.application pipeline + email sender
    │   └── job_fetcher.py           # Remotive / Arbeitnow / JSearch + 0-100 scorer
    ├── views/                       # Odoo 17 Tree, Form, Kanban, Graph, Pivot, Search
    └── report/application_report.xml
```

---

## Quick Start in PyCharm

1. Open the `jobtracker/` folder in **PyCharm**.
2. Make sure **Docker Desktop** is running, then run in PyCharm Terminal:
   ```bash
   docker compose up -d
   ```
3. Open **Odoo** at `http://localhost:8069`:
   - Create database: `jobtracker_db` (Master Password: `admin`).
   - Go to **Settings → Activate the developer mode**.
   - Go to **Apps → Update Apps List** → search **JobTracker** → click **Activate**.
4. Open **Mailpit** at `http://localhost:8025` to inspect every sent application email + attached PDFs.

### Reload After Editing Code in PyCharm
```bash
docker compose exec odoo odoo -c /etc/odoo/odoo.conf -d jobtracker_db -u job_tracker --stop-after-init
docker compose restart odoo
```
