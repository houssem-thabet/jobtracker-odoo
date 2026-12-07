import html
import json
import logging
import re
import requests
from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class JobImportWizard(models.TransientModel):
    _name = "job.import.wizard"
    _description = "Import Job Offer from LinkedIn / Webpage URL"

    job_url = fields.Char(
        string="Job / LinkedIn URL",
        required=True,
        placeholder="https://www.linkedin.com/jobs/view/...",
    )
    fallback_title = fields.Char(
        string="Job Title (Optional / Fallback)",
        help="Used if the target site blocks automated metadata reading.",
    )
    fallback_company = fields.Char(
        string="Company Name (Optional / Fallback)",
    )
    company_email = fields.Char(
        string="Company / HR Email (Optional)",
        help="Add an HR email to send a demand directly from Odoo.",
    )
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
    profile_id = fields.Many2one(
        "job.profile",
        string="Target Profile",
        required=True,
        default=lambda self: self.env["job.profile"].search(
            [("is_primary", "=", True)], limit=1
        ),
    )

    def _extract_metadata_from_html(self, raw_html):
        title = ""
        company = ""
        location = ""
        description = ""

        # 1. Try JSON-LD JobPosting schema
        for block in re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            raw_html,
            flags=re.I | re.S,
        ):
            try:
                data = json.loads(html.unescape(block.strip()))
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if isinstance(item, dict) and item.get("@type") == "JobPosting":
                        title = item.get("title") or title
                        org = item.get("hiringOrganization") or {}
                        if isinstance(org, dict):
                            company = org.get("name") or company
                        loc = item.get("jobLocation") or {}
                        if isinstance(loc, list) and loc:
                            loc = loc[0]
                        if isinstance(loc, dict):
                            addr = loc.get("address") or {}
                            if isinstance(addr, dict):
                                location = ", ".join(
                                    p
                                    for p in [
                                        addr.get("addressLocality"),
                                        addr.get("addressCountry"),
                                    ]
                                    if p
                                )
                        raw_desc = item.get("description") or ""
                        description = re.sub(r"<[^>]+>", " ", raw_desc)
                        description = re.sub(r"\s+", " ", html.unescape(description)).strip()[:2000]
                        break
            except Exception:
                continue

        # 2. Fallback to OpenGraph / HTML title & meta description
        if not title:
            og_t = re.search(
                r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\'](.*?)["\']',
                raw_html,
                flags=re.I | re.S,
            )
            if og_t:
                title = html.unescape(og_t.group(1)).strip()
            else:
                t_tag = re.search(r"<title>(.*?)</title>", raw_html, flags=re.I | re.S)
                if t_tag:
                    title = html.unescape(t_tag.group(1)).strip()

        if not description:
            m_desc = re.search(
                r'<meta[^>]+(?:name|property)=["\'](?:og:description|description)["\'][^>]+content=["\'](.*?)["\']',
                raw_html,
                flags=re.I | re.S,
            )
            if m_desc:
                description = html.unescape(m_desc.group(1)).strip()[:2000]

        # Clean LinkedIn title format e.g. "Acme hiring Python Dev in Sfax | LinkedIn"
        if title and " hiring " in title and not company:
            parts = title.split(" hiring ", 1)
            company = parts[0].strip()
            rest = parts[1].split("|")[0].strip()
            if " in " in rest:
                t_part, l_part = rest.rsplit(" in ", 1)
                title = t_part.strip()
                location = location or l_part.strip()
            else:
                title = rest

        return {
            "title": title,
            "company": company,
            "location": location,
            "description": description,
        }

    def _fetch_page_html(self, url):
        resp = requests.get(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
                )
            },
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.text
        return ""

    def action_import_offer(self):
        self.ensure_one()
        url = (self.job_url or "").strip()
        if not url.startswith(("http://", "https://")):
            raise UserError("Please enter a valid URL starting with http:// or https://.")

        meta = {"title": "", "company": "", "location": "", "description": ""}
        try:
            raw_html = self._fetch_page_html(url)
            if raw_html:
                meta = self._extract_metadata_from_html(raw_html)
        except Exception as exc:
            _logger.info("URL metadata fetch fallback for %s: %s", url, exc)

        title = self.fallback_title or meta["title"] or "Imported Job Opportunity"
        company = self.fallback_company or meta["company"] or "Target Company"
        location = meta["location"] or ("Remote" if self.work_mode == "remote" else "")
        fetcher = self.env["job.fetcher"]
        country, city = fetcher._infer_country_and_city(location)
        source = "linkedin" if "linkedin.com" in url.lower() else "manual"

        offer_vals = {
            "name": title[:200],
            "company_name": company[:120],
            "company_email": self.company_email or "",
            "location": location,
            "city": city,
            "country": country,
            "work_mode": self.work_mode,
            "contract_type": self.contract_type,
            "source": source,
            "job_url": url,
            "external_ref": f"url-{abs(hash(url))}",
            "description": meta["description"] or f"Imported from {url}",
            "profile_id": self.profile_id.id,
        }

        score, matched = fetcher.compute_match_score(
            self.profile_id, offer_vals
        )
        offer_vals.update(
            {
                "match_score": score,
                "matched_keywords": ", ".join(matched),
            }
        )
        offer = self.env["job.offer"].create(offer_vals)

        return {
            "type": "ir.actions.act_window",
            "name": "Imported Job Offer",
            "res_model": "job.offer",
            "res_id": offer.id,
            "view_mode": "form",
            "target": "current",
        }
