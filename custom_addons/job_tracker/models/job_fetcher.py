import logging
import re
import requests
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class JobFetcher(models.TransientModel):
    _name = "job.fetcher"
    _description = "Live Job Discovery & Matching Engine"

    def _clean_html(self, raw_html):
        if not raw_html:
            return ""
        text = re.sub(r"<[^>]+>", " ", str(raw_html))
        return re.sub(r"\s+", " ", text).strip()[:2000]

    def _infer_work_mode(self, text, remote_flag=False):
        lower = (text or "").lower()
        if remote_flag or "remote" in lower or "télétravail" in lower:
            return "remote"
        if "hybrid" in lower or "hybride" in lower:
            return "hybrid"
        return "onsite"

    def _infer_contract(self, text):
        lower = (text or "").lower()
        if any(k in lower for k in ["intern", "stage", "pfe", "trainee"]):
            return "internship"
        if any(k in lower for k in ["freelance", "contract", "contractor"]):
            return "freelance"
        return "full_time"

    def _infer_country_and_city(self, location_str):
        loc = (location_str or "").strip()
        lower = loc.lower()
        tn_cities = [
            "sfax", "tunis", "sousse", "ariana", "monastir",
            "nabeul", "gabes", "gabès", "bizerte", "ben arous", "manouba", "la soukra",
        ]
        for c in tn_cities:
            if c in lower:
                return "Tunisia", c.title()
        if "tunisia" in lower or "tunisie" in lower:
            return "Tunisia", ""
        if any(k in lower for k in ["worldwide", "anywhere", "global", "remote only"]) or not lower or lower == "remote":
            return "Worldwide (Remote)", ""
        country_map = {
            "germany": "Germany", "deutschland": "Germany", "berlin": "Germany",
            "munich": "Germany", "münchen": "Germany", "hamburg": "Germany",
            "frankfurt": "Germany", "cologne": "Germany", "köln": "Germany",
            "stuttgart": "Germany", "düsseldorf": "Germany", "leipzig": "Germany",
            "dortmund": "Germany", "essen": "Germany", "bremen": "Germany",
            "karlsruhe": "Germany", "bonn": "Germany", "mannheim": "Germany",
            "france": "France", "paris": "France", "lyon": "France", "marseille": "France",
            "toulouse": "France", "bordeaux": "France", "lille": "France",
            "uk": "United Kingdom", "united kingdom": "United Kingdom", "london": "United Kingdom",
            "usa": "United States", "united states": "United States", "us only": "United States",
            "canada": "Canada", "europe": "Europe", "emea": "Europe",
            "austria": "Austria", "vienna": "Austria", "wien": "Austria",
            "spain": "Spain", "madrid": "Spain", "barcelona": "Spain",
            "netherlands": "Netherlands", "amsterdam": "Netherlands", "rotterdam": "Netherlands",
            "belgium": "Belgium", "brussels": "Belgium",
            "switzerland": "Switzerland", "zurich": "Switzerland", "zürich": "Switzerland", "geneva": "Switzerland",
        }
        for key, cname in country_map.items():
            if key in lower:
                return cname, ""
        # Fallback: take last comma segment if it looks like a country
        if "," in loc:
            return loc.split(",")[-1].strip()[:60], loc.split(",")[0].strip()[:60]
        return loc[:60] or "Other", ""

    def compute_match_score(self, profile, offer_vals_or_rec):
        """Deterministic 100-point matching engine (Skills/Keywords 65, Mode 20, Contract 15)."""
        if isinstance(offer_vals_or_rec, dict):
            title = offer_vals_or_rec.get("name", "")
            tags = offer_vals_or_rec.get("tags_text", "")
            desc = offer_vals_or_rec.get("description", "")
            work_mode = offer_vals_or_rec.get("work_mode", "remote")
            contract = offer_vals_or_rec.get("contract_type", "full_time")
        else:
            title = offer_vals_or_rec.name or ""
            tags = offer_vals_or_rec.tags_text or ""
            desc = offer_vals_or_rec.description or ""
            work_mode = offer_vals_or_rec.work_mode
            contract = offer_vals_or_rec.contract_type

        haystack = f"{title} {tags} {desc}".lower()

        tokens = []
        for s in profile.skill_ids:
            if s.name:
                tokens.append(s.name.strip())
        if profile.target_keywords:
            for kw in profile.target_keywords.split(","):
                kw_clean = kw.strip()
                if kw_clean and kw_clean.lower() not in [t.lower() for t in tokens]:
                    tokens.append(kw_clean)

        matched = [t for t in tokens if t.lower() in haystack]
        if tokens:
            # Cap denominator at 5 so long skill lists don't unfairly crush good matches
            denom = min(len(tokens), 5)
            skill_score = min(65.0, 65.0 * (len(matched) / denom))
        else:
            skill_score = 35.0

        # Work mode (20 pts)
        if profile.preferred_work_mode == "any" or profile.preferred_work_mode == work_mode:
            mode_score = 20.0
        elif work_mode == "hybrid":
            mode_score = 10.0
        else:
            mode_score = 0.0

        # Contract type (15 pts)
        if profile.preferred_contract == "any" or profile.preferred_contract == contract:
            contract_score = 15.0
        else:
            contract_score = 0.0

        total = round(min(100.0, skill_score + mode_score + contract_score), 1)
        return total, matched

    def _fetch_remotive(self, search_term):
        items = []
        try:
            resp = requests.get(
                "https://remotive.com/api/remote-jobs",
                params={"search": search_term, "limit": 12},
                timeout=12,
            )
            if resp.status_code == 200:
                for job in resp.json().get("jobs", []):
                    tags = ", ".join(job.get("tags", [])[:8])
                    desc = self._clean_html(job.get("description"))
                    loc = job.get("candidate_required_location") or "Worldwide Remote"
                    country, city = self._infer_country_and_city(loc)
                    items.append(
                        {
                            "external_ref": f"remotive-{job.get('id')}",
                            "name": job.get("title") or "Untitled Role",
                            "company_name": job.get("company_name") or "Unknown Company",
                            "company_email": "",
                            "location": loc,
                            "city": city,
                            "country": country,
                            "work_mode": "remote",
                            "contract_type": self._infer_contract(
                                f"{job.get('job_type', '')} {job.get('title', '')}"
                            ),
                            "salary_info": job.get("salary") or "",
                            "source": "remotive",
                            "job_url": job.get("url") or "",
                            "tags_text": tags,
                            "description": desc,
                        }
                    )
        except Exception as exc:
            _logger.warning("Remotive fetch error: %s", exc)
        return items

    def _fetch_arbeitnow(self):
        items = []
        try:
            resp = requests.get(
                "https://www.arbeitnow.com/api/job-board-api",
                timeout=12,
            )
            if resp.status_code == 200:
                for job in resp.json().get("data", [])[:20]:
                    tags = ", ".join(job.get("tags", [])[:8])
                    desc = self._clean_html(job.get("description"))
                    is_remote = bool(job.get("remote"))
                    loc = job.get("location") or ("Remote" if is_remote else "Europe")
                    country, city = self._infer_country_and_city(loc)
                    items.append(
                        {
                            "external_ref": f"arbeitnow-{job.get('slug')}",
                            "name": job.get("title") or "Untitled Role",
                            "company_name": job.get("company_name") or "Unknown Company",
                            "company_email": "",
                            "location": loc,
                            "city": city,
                            "country": country,
                            "work_mode": self._infer_work_mode(desc, remote_flag=is_remote),
                            "contract_type": self._infer_contract(
                                f"{job.get('title', '')} {' '.join(job.get('job_types', []))}"
                            ),
                            "salary_info": "",
                            "source": "arbeitnow",
                            "job_url": job.get("url") or "",
                            "tags_text": tags,
                            "description": desc,
                        }
                    )
        except Exception as exc:
            _logger.warning("Arbeitnow fetch error: %s", exc)
        return items

    def _fetch_jsearch(self, query, api_key):
        items = []
        if not api_key:
            return items
        try:
            resp = requests.get(
                "https://jsearch.p.rapidapi.com/search",
                headers={
                    "X-RapidAPI-Key": api_key.strip(),
                    "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
                },
                params={"query": query, "num_pages": "1"},
                timeout=15,
            )
            if resp.status_code == 200:
                for job in resp.json().get("data", [])[:12]:
                    desc = self._clean_html(job.get("job_description"))
                    is_remote = bool(job.get("job_is_remote"))
                    loc = ", ".join(
                        p for p in [job.get("job_city"), job.get("job_country")] if p
                    ) or "N/A"
                    country, city = self._infer_country_and_city(loc)
                    items.append(
                        {
                            "external_ref": f"jsearch-{job.get('job_id')}",
                            "name": job.get("job_title") or "Untitled Role",
                            "company_name": job.get("employer_name") or "Unknown Company",
                            "company_email": "",
                            "location": loc,
                            "city": city or (job.get("job_city") or ""),
                            "country": country,
                            "work_mode": self._infer_work_mode(desc, remote_flag=is_remote),
                            "contract_type": self._infer_contract(
                                f"{job.get('job_title', '')} {job.get('job_employment_type', '')}"
                            ),
                            "salary_info": "",
                            "source": "jsearch",
                            "job_url": job.get("job_apply_link") or "",
                            "tags_text": job.get("job_publisher") or "LinkedIn/Indeed",
                            "description": desc,
                        }
                    )
        except Exception as exc:
            _logger.warning("JSearch fetch error: %s", exc)
        return items

    def fetch_jobs_for_profile(self, profile):
        Offer = self.env["job.offer"]
        first_kw = (profile.target_keywords or "Software").split(",")[0].strip()

        raw_offers = []
        raw_offers.extend(self._fetch_remotive(first_kw))
        raw_offers.extend(self._fetch_arbeitnow())
        if profile.rapidapi_key:
            query = f"{first_kw} {profile.country or ''}".strip()
            raw_offers.extend(self._fetch_jsearch(query, profile.rapidapi_key))

        created_count = 0
        demands_count = 0

        for vals in raw_offers:
            ext_ref = vals.get("external_ref")
            if ext_ref and Offer.search_count([("external_ref", "=", ext_ref)]):
                continue

            score, matched = self.compute_match_score(profile, vals)
            vals.update(
                {
                    "profile_id": profile.id,
                    "match_score": score,
                    "matched_keywords": ", ".join(matched),
                }
            )
            offer = Offer.create(vals)
            created_count += 1

            if profile.auto_create_demand and score >= profile.min_match_score:
                app = offer._get_or_create_application()
                demands_count += 1
                if profile.auto_send_demand and app.company_email:
                    try:
                        app.action_send_demand()
                    except Exception as exc:
                        _logger.warning("Auto-send failed for %s: %s", app.name, exc)

        return {
            "fetched": len(raw_offers),
            "created": created_count,
            "demands": demands_count,
        }

    @api.model
    def cron_fetch_all_profiles(self):
        profiles = self.env["job.profile"].search([("active", "=", True)])
        for profile in profiles:
            self.fetch_jobs_for_profile(profile)
