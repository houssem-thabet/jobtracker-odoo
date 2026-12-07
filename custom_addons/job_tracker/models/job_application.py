from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import UserError


class JobApplication(models.Model):
    _name = "job.application"
    _description = "Job Application Demand"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(
        string="Reference",
        compute="_compute_name",
        store=True,
    )
    profile_id = fields.Many2one(
        "job.profile",
        string="Candidate",
        required=True,
        tracking=True,
    )
    offer_id = fields.Many2one(
        "job.offer",
        string="Job Offer",
        required=True,
        ondelete="cascade",
        tracking=True,
    )
    company_name = fields.Char(
        related="offer_id.company_name", string="Company", store=True
    )
    company_email = fields.Char(
        string="Recipient Email",
        help="Defaults to the offer's HR email; can be edited before sending.",
    )
    job_url = fields.Char(related="offer_id.job_url", string="Job URL")
    match_score = fields.Float(
        related="offer_id.match_score", string="Match (%)", store=True
    )
    state = fields.Selection(
        [
            ("matched", "Matched"),
            ("draft", "Draft Demand"),
            ("sent", "Sent"),
            ("interview", "Interview"),
            ("offer", "Offer Received"),
            ("rejected", "Rejected"),
        ],
        string="Stage",
        default="draft",
        required=True,
        tracking=True,
        group_expand="_expand_states",
    )
    cover_letter = fields.Text(string="Cover Letter / Demand Message")
    applied_date = fields.Datetime(string="Sent On", tracking=True)
    interview_date = fields.Datetime(string="Interview Date", tracking=True)
    notes = fields.Text(string="Personal Notes")

    @api.model
    def _expand_states(self, states, domain, order):
        return ["matched", "draft", "sent", "interview", "offer", "rejected"]

    @api.depends("offer_id.name", "offer_id.company_name")
    def _compute_name(self):
        for rec in self:
            if rec.offer_id:
                rec.name = f"{rec.offer_id.name} @ {rec.offer_id.company_name}"
            else:
                rec.name = "New Job Demand"

    @api.onchange("offer_id")
    def _onchange_offer_id(self):
        for rec in self:
            if rec.offer_id and not rec.company_email:
                rec.company_email = rec.offer_id.company_email

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("company_email") and vals.get("offer_id"):
                offer = self.env["job.offer"].browse(vals["offer_id"])
                vals["company_email"] = offer.company_email
        return super().create(vals_list)

    def action_move_draft(self):
        self.write({"state": "draft"})

    def action_mark_interview(self):
        self.write({"state": "interview"})

    def action_mark_offer(self):
        self.write({"state": "offer"})

    def action_mark_rejected(self):
        self.write({"state": "rejected"})

    def action_send_demand(self):
        template = self.env.ref(
            "job_tracker.mail_template_job_demand", raise_if_not_found=False
        )
        for rec in self:
            recipient = rec.company_email or rec.offer_id.company_email
            if not recipient:
                raise UserError(
                    "Please enter a Recipient Email (HR / Company Email) before sending."
                )

            attachment_ids = []
            if rec.profile_id.cv_file:
                cv_att = self.env["ir.attachment"].create(
                    {
                        "name": rec.profile_id.cv_filename or f"CV_{rec.profile_id.name}.pdf",
                        "type": "binary",
                        "datas": rec.profile_id.cv_file,
                        "res_model": "job.application",
                        "res_id": rec.id,
                    }
                )
                attachment_ids.append(cv_att.id)

            if template:
                email_values = {
                    "email_from": rec.profile_id.email,
                    "email_to": recipient,
                }
                if attachment_ids:
                    email_values["attachment_ids"] = [(4, aid) for aid in attachment_ids]
                template.send_mail(rec.id, force_send=True, email_values=email_values)
            else:
                mail = self.env["mail.mail"].create(
                    {
                        "subject": f"Application for {rec.offer_id.name} - {rec.profile_id.name}",
                        "email_from": rec.profile_id.email,
                        "email_to": recipient,
                        "body_html": f"<pre>{rec.cover_letter or ''}</pre>",
                        "attachment_ids": [(6, 0, attachment_ids)],
                    }
                )
                mail.send()

            rec.write({"state": "sent", "applied_date": fields.Datetime.now()})
            rec.message_post(
                body=(
                    f"Application demand email sent to <b>{recipient}</b> "
                    f"(Match Score: {rec.match_score:.1f}%)."
                )
            )

    @api.model
    def cron_schedule_followups(self, days=7):
        """Schedule a follow-up activity for applications still in 'sent' state after N days."""
        cutoff = fields.Datetime.now() - timedelta(days=days)
        stale_apps = self.search(
            [
                ("state", "=", "sent"),
                ("applied_date", "!=", False),
                ("applied_date", "<=", cutoff),
            ]
        )
        created = 0
        for app in stale_apps:
            existing = app.activity_ids.filtered(
                lambda a: a.summary and "Follow up" in a.summary
            )
            if not existing:
                app.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=f"Follow up with {app.company_name}",
                    note=(
                        f"Your application for <b>{app.offer_id.name}</b> was sent "
                        f"over {days} days ago. Consider sending a polite follow-up email or LinkedIn message."
                    ),
                    date_deadline=fields.Date.today(),
                )
                created += 1
        return created
