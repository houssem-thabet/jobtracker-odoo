{
    "name": "JobTracker - Smart Job Finder & Auto-Apply",
    "version": "17.0.1.7.0",
    "category": "Human Resources/Recruitment",
    "summary": "Discover matching jobs from public APIs & LinkedIn URLs, score them against your profile, and send application demands.",
    "description": """
JobTracker (Odoo 17)
====================
* Candidate Profile & Preferences (skills, keywords, location, remote mode, contract type, PDF CV)
* Automated Job Discovery (Remotive, Arbeitnow, optional RapidAPI JSearch for LinkedIn/Indeed, plus manual LinkedIn URLs)
* Smart Match Scoring (0-100%) based on skills, keywords, work mode, and contract type
* Demand / Application Pipeline (Kanban, Form, Graph, Pivot) with Chatter tracking
* 1-Click Send Application Email (with QWeb Cover Letter PDF + Candidate CV attached)
* Scheduled Cron Job for automatic job fetching & matching
    """,
    "author": "Houssem Thebet",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/mail_server_data.xml",
        "report/application_report.xml",
        "data/mail_template.xml",
        "data/cron_jobs.xml",
        "data/demo_data.xml",
        "data/tunisia_sfax_offers.xml",
        "views/candidate_views.xml",
        "views/job_offer_views.xml",
        "views/application_views.xml",
        "views/import_wizard_views.xml",
        "views/dashboard_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "job_tracker/static/src/css/job_tracker.css",
            "job_tracker/static/src/js/jobtracker_home.js",
            "job_tracker/static/src/xml/jobtracker_home.xml",
        ],
    },
    "installable": True,
    "application": True,
}
