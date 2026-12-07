from odoo import api, fields, models
from odoo.exceptions import UserError


class JobOffer(models.Model):
    _name = "job.offer"
    _description = "Discovered Job Offer"
    _order = "match_score desc, id desc"

    name = fields.Char(string="Job Title", required=True)
    company_name = fields.Char(string="Company", required=True)
    company_email = fields.Char(
        string="Company / HR Email",
        help="Used when sending an application demand email directly from Odoo.",
    )
    location = fields.Char(string="Location", default="Remote")
    city = fields.Char(string="City", index=True)
    country = fields.Char(string="Country", index=True)
    work_mode = fields.Selection(
        [
            ("remote", "Remote"),
            ("hybrid", "Hybrid"),
            ("onsite", "On-site"),
        ],
        string="Work Mode",
        default="remote",
        required=True,
    )
    contract_type = fields.Selection(
        [
            ("full_time", "Full-Time"),
            ("internship", "Internship / PFE"),
            ("freelance", "Freelance / Contract"),
        ],
        string="Contract Type",
        default="full_time",
        required=True,
    )
    salary_info = fields.Char(string="Salary / Compensation")
    source = fields.Selection(
        [
            ("remotive", "Remotive API"),
            ("arbeitnow", "Arbeitnow API"),
            ("jsearch", "JSearch (LinkedIn/Indeed)"),
            ("linkedin", "LinkedIn"),
            ("keejob", "Keejob (Tunisia)"),
            ("tanitjobs", "Tanitjobs (Tunisia)"),
            ("manual", "Manual Entry"),
        ],
        string="Source",
        default="manual",
        required=True,
    )
    job_url = fields.Char(string="Job / LinkedIn URL")
    external_ref = fields.Char(string="External Reference", index=True)
    tags_text = fields.Char(string="Tags / Skills")
    published_date = fields.Date(string="Published Date", default=fields.Date.today)
    description = fields.Text(string="Job Description")

    profile_id = fields.Many2one(
        "job.profile",
        string="Target Profile",
        default=lambda self: self.env["job.profile"].search(
            [("is_primary", "=", True)], limit=1
        ),
    )
    match_score = fields.Float(string="Match Score (%)", digits=(5, 1), default=0.0)
    matched_keywords = fields.Char(string="Matched Keywords")

    application_ids = fields.One2many(
        "job.application", "offer_id", string="Applications"
    )
    is_applied = fields.Boolean(string="Demand Created", compute="_compute_is_applied")

    @api.model
    def _fix_legacy_offer_countries(self):
        """Re-infer country & city for previously fetched API offers that got default 'Tunisia'."""
        fetcher = self.env["job.fetcher"]
        api_offers = self.search([("source", "in", ["remotive", "arbeitnow", "jsearch"])])
        for rec in api_offers:
            country, city = fetcher._infer_country_and_city(rec.location)
            if country != rec.country or (city and city != rec.city):
                rec.write({"country": country, "city": city or rec.city})

    @api.depends("application_ids", "application_ids.state")
    def _compute_is_applied(self):
        for rec in self:
            rec.is_applied = bool(rec.application_ids)

    def action_recompute_score(self):
        fetcher = self.env["job.fetcher"]
        for rec in self:
            profile = rec.profile_id or self.env["job.profile"].search(
                [("is_primary", "=", True)], limit=1
            )
            if profile:
                score, matched = fetcher.compute_match_score(profile, rec)
                rec.write(
                    {
                        "profile_id": profile.id,
                        "match_score": score,
                        "matched_keywords": ", ".join(matched),
                    }
                )

    def _get_or_create_application(self):
        self.ensure_one()
        existing = self.env["job.application"].search(
            [("offer_id", "=", self.id), ("profile_id", "=", self.profile_id.id)],
            limit=1,
        )
        if existing:
            return existing
        profile = self.profile_id or self.env["job.profile"].search(
            [("is_primary", "=", True)], limit=1
        )
        if not profile:
            raise UserError("Please create a Candidate Profile first.")

        cover = (
            f"Dear {self.company_name} Hiring Team,\n\n"
            f"I am writing to express my strong interest in the {self.name} position"
            f"{' (' + self.location + ')' if self.location else ''}.\n\n"
            f"{profile.summary or ''}\n\n"
            f"Key matching skills: {self.matched_keywords or profile.target_keywords}.\n"
            f"Please find my CV and application dossier attached.\n\n"
            f"Best regards,\n{profile.name}\n{profile.email}"
            f"{' | ' + profile.phone if profile.phone else ''}"
        )
        return self.env["job.application"].create(
            {
                "profile_id": profile.id,
                "offer_id": self.id,
                "state": "draft",
                "cover_letter": cover,
            }
        )

    def action_create_demand(self):
        app = self._get_or_create_application()
        return {
            "type": "ir.actions.act_window",
            "name": "Job Demand",
            "res_model": "job.application",
            "res_id": app.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_quick_apply(self):
        app = self._get_or_create_application()
        if app.company_email:
            app.action_send_demand()
        else:
            app.state = "sent"
            app.applied_date = fields.Datetime.now()
            app.message_post(
                body=(
                    "Marked as Applied. No company email was available on the offer; "
                    f"open the job link to complete submission if needed: {self.job_url or ''}"
                )
            )
        return {
            "type": "ir.actions.act_window",
            "name": "Job Demand",
            "res_model": "job.application",
            "res_id": app.id,
            "view_mode": "form",
            "target": "current",
        }
