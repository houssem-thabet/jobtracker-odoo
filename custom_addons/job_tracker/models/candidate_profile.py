from odoo import api, fields, models


class JobSkill(models.Model):
    _name = "job.skill"
    _description = "Candidate Technical Skill"
    _order = "name"

    name = fields.Char(string="Skill Name", required=True)
    color = fields.Integer(string="Tag Color", default=4)

    _sql_constraints = [
        ("unique_skill_name", "unique(name)", "This skill already exists."),
    ]


class JobProfile(models.Model):
    _name = "job.profile"
    _description = "Candidate Profile & Job Preferences"
    _order = "is_primary desc, id desc"

    name = fields.Char(string="Full Name", required=True)
    avatar = fields.Image(string="Photo", max_width=256, max_height=256)
    active = fields.Boolean(default=True)
    is_primary = fields.Boolean(
        string="Primary Profile",
        default=True,
        help="Used by default when fetching and scoring jobs.",
    )
    email = fields.Char(string="Email", required=True)
    phone = fields.Char(string="Phone")
    city = fields.Char(string="Preferred City", default="Sfax")
    country = fields.Char(string="Country", default="Tunisia")
    linkedin_url = fields.Char(string="LinkedIn Profile URL")
    portfolio_url = fields.Char(string="GitHub / Portfolio URL")

    target_keywords = fields.Char(
        string="Target Role / Keywords",
        required=True,
        default="Python, Odoo, Java, Backend, Software",
        help="Comma-separated keywords used to search job APIs and compute match scores.",
    )
    skill_ids = fields.Many2many(
        "job.skill",
        string="Skills",
        help="Technical skills matched against job titles and descriptions.",
    )
    preferred_work_mode = fields.Selection(
        [
            ("any", "Any"),
            ("remote", "Remote"),
            ("hybrid", "Hybrid"),
            ("onsite", "On-site"),
        ],
        string="Work Mode Preference",
        default="remote",
        required=True,
    )
    preferred_contract = fields.Selection(
        [
            ("any", "Any"),
            ("full_time", "Full-Time"),
            ("internship", "Internship / PFE"),
            ("freelance", "Freelance / Contract"),
        ],
        string="Contract Preference",
        default="full_time",
        required=True,
    )
    min_salary = fields.Float(string="Minimum Expected Salary")
    min_match_score = fields.Float(
        string="Minimum Match Score (%)",
        default=45.0,
        help="Offers scoring at or above this threshold can auto-generate demands.",
    )
    auto_create_demand = fields.Boolean(
        string="Auto-Create Draft Demands",
        default=True,
        help="Automatically create draft applications for fetched offers meeting Minimum Match Score.",
    )
    auto_send_demand = fields.Boolean(
        string="Auto-Send Demand Email (if company email found)",
        default=False,
        help="If enabled and the offer has a company email, automatically sends the demand email.",
    )
    rapidapi_key = fields.Char(
        string="RapidAPI JSearch Key (Optional LinkedIn/Indeed)",
        help="Optional free RapidAPI key for JSearch to also pull LinkedIn/Indeed/Glassdoor offers.",
    )

    summary = fields.Text(
        string="Professional Summary",
        default=(
            "Motivated software engineering student skilled in Python, Java, SOA, "
            "REST/SOAP APIs, Docker, and Odoo development."
        ),
    )
    cv_file = fields.Binary(string="Resume / CV (PDF)", attachment=True)
    cv_filename = fields.Char(string="CV Filename")

    offer_count = fields.Integer(string="Matched Offers", compute="_compute_counts")
    application_count = fields.Integer(string="Demands", compute="_compute_counts")

    def _compute_counts(self):
        Offer = self.env["job.offer"]
        App = self.env["job.application"]
        for rec in self:
            rec.offer_count = Offer.search_count([("profile_id", "=", rec.id)])
            rec.application_count = App.search_count([("profile_id", "=", rec.id)])

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            if rec.is_primary:
                self.search([("id", "!=", rec.id), ("is_primary", "=", True)]).write(
                    {"is_primary": False}
                )
        return records

    def write(self, vals):
        res = super().write(vals)
        if vals.get("is_primary"):
            for rec in self:
                self.search([("id", "!=", rec.id), ("is_primary", "=", True)]).write(
                    {"is_primary": False}
                )
        return res

    def action_fetch_matching_jobs(self):
        self.ensure_one()
        result = self.env["job.fetcher"].fetch_jobs_for_profile(self)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Job Discovery Completed",
                "message": (
                    f"Fetched {result['fetched']} offers, created {result['created']} new offers, "
                    f"generated {result['demands']} demands."
                ),
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_view_offers(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Matched Job Offers",
            "res_model": "job.offer",
            "view_mode": "tree,form",
            "domain": [("profile_id", "=", self.id)],
            "context": {"default_profile_id": self.id},
        }

    def action_view_applications(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Job Demands",
            "res_model": "job.application",
            "view_mode": "kanban,tree,form,graph,pivot",
            "domain": [("profile_id", "=", self.id)],
            "context": {"default_profile_id": self.id},
        }

    @api.model
    def run_home_fetch(self):
        profile = self.search([("is_primary", "=", True)], limit=1) or self.search([], limit=1)
        if not profile:
            return {"fetched": 0, "created": 0, "demands": 0}
        return self.env["job.fetcher"].fetch_jobs_for_profile(profile)

    @api.model
    def get_home_dashboard_data(self):
        Offer = self.env["job.offer"]
        App = self.env["job.application"]
        profile = self.search([("is_primary", "=", True)], limit=1) or self.search([], limit=1)

        all_offers = Offer.search([], order="match_score desc, id desc")
        tunisia_offers = all_offers.filtered(lambda o: o.country and "tunisia" in o.country.lower())
        sfax_offers = all_offers.filtered(
            lambda o: (o.city and "sfax" in o.city.lower()) or (o.location and "sfax" in o.location.lower())
        )
        all_apps = App.search([])
        sent_apps = all_apps.filtered(lambda a: a.state in ("sent", "interview", "offer"))

        avg_match = 0.0
        if all_offers:
            avg_match = round(sum(o.match_score for o in all_offers) / len(all_offers), 1)

        country_counts = {}
        for o in all_offers:
            c = o.country or "Other"
            country_counts[c] = country_counts.get(c, 0) + 1
        # Put Tunisia first if present
        country_list = sorted(
            [{"country": k, "count": v} for k, v in country_counts.items()],
            key=lambda x: (0 if "tunisia" in x["country"].lower() else 1, -x["count"], x["country"]),
        )

        top_offers = [
            {
                "id": o.id,
                "name": o.name,
                "company_name": o.company_name,
                "country": o.country or "Tunisia",
                "city": o.city or "",
                "location": o.location or "",
                "work_mode": o.work_mode,
                "source": o.source,
                "match_score": o.match_score,
                "is_applied": o.is_applied,
            }
            for o in all_offers[:6]
        ]

        return {
            "profile_id": profile.id if profile else False,
            "profile_name": profile.name if profile else "Candidate",
            "target_keywords": profile.target_keywords if profile else "",
            "total_offers": len(all_offers),
            "tunisia_offers": len(tunisia_offers),
            "sfax_offers": len(sfax_offers),
            "total_demands": len(all_apps),
            "sent_demands": len(sent_apps),
            "avg_match": avg_match,
            "country_breakdown": country_list,
            "top_offers": top_offers,
        }
