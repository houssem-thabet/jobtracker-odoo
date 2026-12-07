import json
import logging
import os
import requests
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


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

    # ==================== HYBRID HOMEPAGE CHATBOT (OPTION B) ====================

    @api.model
    def get_chatbot_config(self):
        icp = self.env["ir.config_parameter"].sudo()
        provider = icp.get_param("job_tracker.ai_provider", "groq")
        model = icp.get_param("job_tracker.ai_model", "")
        api_key = icp.get_param("job_tracker.ai_api_key", "") or os.environ.get("GROQ_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        return {
            "provider": provider or "groq",
            "model": model,
            "has_api_key": bool(api_key.strip()) or provider == "ollama",
        }

    @api.model
    def save_chatbot_config(self, provider="groq", api_key="", model=""):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("job_tracker.ai_provider", (provider or "groq").strip())
        icp.set_param("job_tracker.ai_model", (model or "").strip())
        if api_key is not None and api_key != "__KEEP__":
            icp.set_param("job_tracker.ai_api_key", api_key.strip())
        return self.get_chatbot_config()

    def _find_matching_offers_for_query(self, query_text, limit=4):
        Offer = self.env["job.offer"]
        q = (query_text or "").lower()
        offers = Offer.search([], order="match_score desc, id desc")
        filtered = offers
        if "sfax" in q:
            filtered = filtered.filtered(
                lambda o: (o.city and "sfax" in o.city.lower()) or (o.location and "sfax" in o.location.lower())
            )
        elif "tunis" in q and "tunisia" not in q:
            filtered = filtered.filtered(
                lambda o: (o.city and "tunis" in o.city.lower()) or (o.location and "tunis" in o.location.lower())
            )
        elif "sousse" in q:
            filtered = filtered.filtered(
                lambda o: (o.city and "sousse" in o.city.lower()) or (o.location and "sousse" in o.location.lower())
            )
        elif "tunisia" in q or "tunisie" in q:
            filtered = filtered.filtered(lambda o: o.country and "tunisia" in o.country.lower())
        elif "remote" in q or "télétravail" in q:
            filtered = filtered.filtered(lambda o: o.work_mode == "remote")

        tech_terms = [
            "python", "odoo", "java", "spring", "react", "angular", "vue", "next",
            "docker", "sql", "php", "node", "devops", "javascript", "typescript",
        ]
        mentioned_tech = [t for t in tech_terms if t in q]
        if mentioned_tech:
            tech_matches = filtered.filtered(
                lambda o: any(
                    t in f"{o.name or ''} {o.tags_text or ''} {o.description or ''}".lower()
                    for t in mentioned_tech
                )
            )
            if tech_matches:
                filtered = tech_matches

        return [
            {
                "id": o.id,
                "name": o.name,
                "company_name": o.company_name,
                "location": o.city or o.country or o.location or "",
                "match_score": o.match_score,
            }
            for o in filtered[:limit]
        ]

    def _call_external_llm(self, user_message, context_payload, history=None):
        icp = self.env["ir.config_parameter"].sudo()
        provider = (icp.get_param("job_tracker.ai_provider", "groq") or "groq").strip().lower()
        api_key = (
            icp.get_param("job_tracker.ai_api_key", "")
            or os.environ.get("GROQ_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        ).strip()
        custom_model = (icp.get_param("job_tracker.ai_model", "") or "").strip()

        if provider != "ollama" and not api_key:
            return None, "built-in"

        system_prompt = (
            "You are JobTracker Assistant inside an Odoo 17 career management app focused on Tunisia (Sfax, Tunis, Sousse) "
            "and remote IT roles. Be concise, practical, and helpful (answer in the user's language: English or French). "
            "Use ONLY the real Odoo workspace data below; never invent companies or scores.\n\n"
            f"WORKSPACE_CONTEXT:\n{json.dumps(context_payload, ensure_ascii=False)}"
        )

        messages = [{"role": "system", "content": system_prompt}]
        for item in (history or [])[-6:]:
            role = item.get("role")
            text = item.get("text")
            if role in ("user", "assistant") and text:
                messages.append({"role": role, "content": text})
        messages.append({"role": "user", "content": user_message})

        try:
            if provider == "ollama":
                model_name = custom_model or "llama3.2"
                base_url = os.environ.get("OLLAMA_URL", "http://host.docker.internal:11434")
                resp = requests.post(
                    f"{base_url}/api/chat",
                    json={"model": model_name, "messages": messages, "stream": False},
                    timeout=18,
                )
                if resp.status_code == 200:
                    content = resp.json().get("message", {}).get("content")
                    if content:
                        return content.strip(), f"Ollama ({model_name})"
            else:
                if provider == "openai":
                    url = "https://api.openai.com/v1/chat/completions"
                    model_name = custom_model or "gpt-4o-mini"
                    label = f"OpenAI ({model_name})"
                else:
                    url = "https://api.groq.com/openai/v1/chat/completions"
                    model_name = custom_model or "llama-3.3-70b-versatile"
                    label = f"Groq ({model_name})"

                resp = requests.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"model": model_name, "messages": messages, "temperature": 0.4, "max_tokens": 550},
                    timeout=18,
                )
                if resp.status_code == 200:
                    choices = resp.json().get("choices", [])
                    if choices:
                        content = choices[0].get("message", {}).get("content")
                        if content:
                            return content.strip(), label
                _logger.warning("LLM provider %s returned %s: %s", provider, resp.status_code, resp.text[:200])
        except Exception as exc:
            _logger.warning("External LLM call failed, falling back to built-in assistant: %s", exc)

        return None, "built-in"

    def _built_in_chatbot_reply(self, user_message, profile, offer_cards):
        q = (user_message or "").lower()
        Offer = self.env["job.offer"]
        App = self.env["job.application"]
        all_offers = Offer.search([], order="match_score desc, id desc")
        all_apps = App.search([])

        # 1. Pipeline status
        if any(k in q for k in ["status", "pipeline", "demand", "application", "candidature", "statut", "draft"]):
            counts = {s: len(all_apps.filtered(lambda a, st=s: a.state == st)) for s in ("matched", "draft", "sent", "interview", "offer", "rejected")}
            drafts = all_apps.filtered(lambda a: a.state in ("matched", "draft"))[:3]
            draft_txt = ", ".join(d.company_name for d in drafts) if drafts else "none"
            return (
                f"Here is your Application Pipeline summary ({len(all_apps)} total):\n"
                f"• Draft / Matched: {counts['draft'] + counts['matched']} (next to send: {draft_txt})\n"
                f"• Sent: {counts['sent']} | Interviews: {counts['interview']} | Offers: {counts['offer']}"
            )

        # 2. Cover letter draft
        if any(k in q for k in ["cover letter", "lettre", "motivation", "write", "draft a", "rédige"]):
            target = None
            for o in all_offers:
                if o.company_name and o.company_name.lower() in q:
                    target = o
                    break
            target = target or (all_offers[0] if all_offers else None)
            role = target.name if target else "Software / Odoo Developer"
            comp = target.company_name if target else "Hiring Team"
            cand_name = profile.name if profile else "Candidate"
            skills = profile.target_keywords if profile else "Python, Odoo, Java, SQL"
            if any(fr in q for fr in ["lettre", "français", "french", "rédige"]):
                return (
                    f"Objet : Candidature au poste de {role} — {comp}\n\n"
                    f"Madame, Monsieur,\n\n"
                    f"Actuellement spécialisé(e) en {skills}, je vous soumets ma candidature pour le poste de {role} au sein de {comp}. "
                    f"Motivé(e) et rigoureux(se), je serais ravi(e) de contribuer à vos projets techniques.\n\n"
                    f"Cordialement,\n{cand_name}"
                )
            return (
                f"Subject: Application for {role} — {comp}\n\n"
                f"Dear {comp} Hiring Team,\n\n"
                f"I am excited to apply for the {role} position. With hands-on experience in {skills}, "
                f"I can contribute immediately to your engineering team.\n\n"
                f"Best regards,\n{cand_name}"
            )

        # 3. Skill gap / match advice
        if any(k in q for k in ["skill", "gap", "score", "why", "improve", "compétence", "pourquoi", "add"]):
            profile_tokens = set(
                t.strip().lower()
                for t in ((profile.target_keywords if profile else "") or "").split(",")
                if t.strip()
            )
            if profile:
                profile_tokens.update(s.name.lower() for s in profile.skill_ids if s.name)
            tag_freq = {}
            for o in all_offers[:15]:
                for raw in (o.tags_text or "").split(","):
                    tag = raw.strip()
                    if tag and tag.lower() not in profile_tokens:
                        tag_freq[tag] = tag_freq.get(tag, 0) + 1
            missing = sorted(tag_freq.items(), key=lambda x: -x[1])[:5]
            if missing:
                missing_str = ", ".join(f"{k} ({v} offers)" for k, v in missing)
                return (
                    f"Your profile currently targets: {profile.target_keywords if profile else 'N/A'}.\n"
                    f"Top skills appearing in your discovered offers that aren't in your profile yet:\n• {missing_str}\n"
                    f"Adding relevant ones in Preferences will boost your match scores."
                )
            return "Your profile keywords already align well with the top offers in your feed!"

        # 4. Default / Job search summary
        if offer_cards:
            lines = "\n".join(
                f"• {c['name']} at {c['company_name']} ({c['location']}) — {c['match_score']}%"
                for c in offer_cards
            )
            return f"I found {len(offer_cards)} matching offer(s) in your workspace (click any card below to open it):\n{lines}"

        return (
            "I can help you search Sfax & Tunisia offers, check your pipeline status, analyze missing skills, "
            "fetch new jobs, or draft a cover letter. Try clicking one of the quick prompts above!"
        )

    @api.model
    def ask_homepage_chatbot(self, message, history=None):
        user_msg = (message or "").strip()
        if not user_msg:
            return {"reply": "Please type a question.", "mode": "built-in", "offers": [], "did_fetch": False}

        profile = self.search([("is_primary", "=", True)], limit=1) or self.search([], limit=1)
        did_fetch = False
        q_lower = user_msg.lower()

        # Execute live fetch intent if requested
        if any(k in q_lower for k in ["fetch", "scan now", "refresh jobs", "new jobs", "chercher des offres"]):
            if profile:
                fetch_res = self.env["job.fetcher"].fetch_jobs_for_profile(profile)
                did_fetch = True
                if len(user_msg.split()) <= 5:
                    top_cards = self._find_matching_offers_for_query("sfax", limit=3) or self._find_matching_offers_for_query("", limit=3)
                    return {
                        "reply": (
                            f"Job scan finished! Fetched {fetch_res['fetched']} external listings, "
                            f"added {fetch_res['created']} new offer(s), and created {fetch_res['demands']} draft demand(s)."
                        ),
                        "mode": "Action Executed",
                        "offers": top_cards,
                        "did_fetch": True,
                    }

        offer_cards = self._find_matching_offers_for_query(user_msg, limit=4)

        Offer = self.env["job.offer"]
        App = self.env["job.application"]
        top_offers = Offer.search([], order="match_score desc, id desc", limit=10)
        all_apps = App.search([])

        context_payload = {
            "candidate": {
                "name": profile.name if profile else "Candidate",
                "city": profile.city if profile else "",
                "country": profile.country if profile else "Tunisia",
                "target_keywords": profile.target_keywords if profile else "",
                "skills": [s.name for s in profile.skill_ids] if profile else [],
                "preferred_work_mode": profile.preferred_work_mode if profile else "any",
            },
            "stats": {
                "total_offers": Offer.search_count([]),
                "tunisia_offers": Offer.search_count([("country", "ilike", "Tunisia")]),
                "sfax_offers": Offer.search_count(["|", ("city", "ilike", "Sfax"), ("location", "ilike", "Sfax")]),
                "applications_total": len(all_apps),
                "applications_by_state": {
                    st: len(all_apps.filtered(lambda a, s=st: a.state == s))
                    for st in ("matched", "draft", "sent", "interview", "offer", "rejected")
                },
            },
            "top_offers": [
                {
                    "id": o.id,
                    "title": o.name,
                    "company": o.company_name,
                    "city": o.city or "",
                    "country": o.country or "",
                    "work_mode": o.work_mode,
                    "match_score": o.match_score,
                    "tags": o.tags_text or "",
                }
                for o in top_offers
            ],
        }

        llm_reply, mode_label = self._call_external_llm(user_msg, context_payload, history=history)
        if llm_reply:
            return {
                "reply": llm_reply,
                "mode": mode_label,
                "offers": offer_cards if any(w in q_lower for w in ["job", "offer", "sfax", "tunis", "python", "odoo", "java", "remote", "show", "find", "offre"]) else [],
                "did_fetch": did_fetch,
            }

        built_in = self._built_in_chatbot_reply(user_msg, profile, offer_cards)
        show_cards = offer_cards if any(w in q_lower for w in ["job", "offer", "sfax", "tunis", "sousse", "python", "odoo", "java", "remote", "show", "find", "best", "offre"]) else []
        return {
            "reply": built_in,
            "mode": "Smart Local",
            "offers": show_cards,
            "did_fetch": did_fetch,
        }
