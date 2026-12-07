import base64
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestJobTracker(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Skill = cls.env["job.skill"]
        cls.Profile = cls.env["job.profile"]
        cls.Offer = cls.env["job.offer"]
        cls.Application = cls.env["job.application"]
        cls.Fetcher = cls.env["job.fetcher"]

        cls.skill_py = cls.Skill.create({"name": "TestPython"})
        cls.skill_odoo = cls.Skill.create({"name": "TestOdoo"})
        cls.skill_docker = cls.Skill.create({"name": "TestDocker"})

        cls.profile = cls.Profile.create(
            {
                "name": "Test Candidate",
                "email": "candidate.test@example.com",
                "city": "Sfax",
                "country": "Tunisia",
                "target_keywords": "TestPython, TestOdoo, TestDocker",
                "skill_ids": [(6, 0, [cls.skill_py.id, cls.skill_odoo.id, cls.skill_docker.id])],
                "preferred_work_mode": "remote",
                "preferred_contract": "full_time",
                "min_match_score": 60.0,
                "auto_create_demand": True,
                "auto_send_demand": False,
                "is_primary": True,
            }
        )

    def test_01_primary_profile_uniqueness(self):
        """Only one profile should remain marked as primary."""
        second = self.Profile.create(
            {
                "name": "Second Candidate",
                "email": "second@example.com",
                "target_keywords": "Java",
                "is_primary": True,
            }
        )
        self.assertTrue(second.is_primary)
        self.assertFalse(self.profile.is_primary)
        # Restore primary for subsequent clarity if needed
        self.profile.write({"is_primary": True})
        self.assertFalse(second.is_primary)

    def test_02_match_score_100_percent(self):
        """Matching all skills, work mode, and contract type yields 100.0%."""
        offer = self.Offer.create(
            {
                "name": "Senior TestOdoo & TestPython Engineer",
                "company_name": "Acme Tech",
                "work_mode": "remote",
                "contract_type": "full_time",
                "tags_text": "TestPython, TestOdoo, TestDocker",
                "description": "Develop Odoo modules with TestPython and TestDocker.",
                "profile_id": self.profile.id,
            }
        )
        offer.action_recompute_score()
        self.assertEqual(offer.match_score, 100.0)
        self.assertIn("TestPython", offer.matched_keywords)
        self.assertIn("TestOdoo", offer.matched_keywords)

    def test_03_match_score_mismatch(self):
        """Non-matching skills, work mode, and contract yield 0.0%."""
        offer = self.Offer.create(
            {
                "name": "Accountant",
                "company_name": "Finance Corp",
                "work_mode": "onsite",
                "contract_type": "internship",
                "tags_text": "Excel, SAP",
                "description": "Corporate accounting role.",
                "profile_id": self.profile.id,
            }
        )
        offer.action_recompute_score()
        self.assertEqual(offer.match_score, 0.0)
        self.assertFalse(offer.matched_keywords)

    def test_04_fetch_deduplication_and_auto_demand(self):
        """Fetcher deduplicates by external_ref and creates demands only >= min_match_score."""
        mock_remotive = [
            {
                "external_ref": "test-rem-high-1",
                "name": "TestOdoo TestPython Developer",
                "company_name": "RemoteCo",
                "company_email": "jobs@remoteco.test",
                "location": "Remote",
                "work_mode": "remote",
                "contract_type": "full_time",
                "salary_info": "50k",
                "source": "remotive",
                "job_url": "https://example.com/1",
                "tags_text": "TestPython, TestOdoo, TestDocker",
                "description": "Great TestOdoo TestPython role",
            },
            {
                "external_ref": "test-rem-low-2",
                "name": "Chef",
                "company_name": "Bistro",
                "company_email": "",
                "location": "Paris",
                "work_mode": "onsite",
                "contract_type": "internship",
                "salary_info": "",
                "source": "remotive",
                "job_url": "https://example.com/2",
                "tags_text": "Cooking",
                "description": "Kitchen staff",
            },
        ]

        with patch.object(type(self.Fetcher), "_fetch_remotive", return_value=mock_remotive), \
             patch.object(type(self.Fetcher), "_fetch_arbeitnow", return_value=[]):
            res1 = self.Fetcher.fetch_jobs_for_profile(self.profile)
            self.assertEqual(res1["fetched"], 2)
            self.assertEqual(res1["created"], 2)
            self.assertEqual(res1["demands"], 1)

            # Second run must skip existing external_ref entries
            res2 = self.Fetcher.fetch_jobs_for_profile(self.profile)
            self.assertEqual(res2["fetched"], 2)
            self.assertEqual(res2["created"], 0)
            self.assertEqual(res2["demands"], 0)

        high_offer = self.Offer.search([("external_ref", "=", "test-rem-high-1")], limit=1)
        low_offer = self.Offer.search([("external_ref", "=", "test-rem-low-2")], limit=1)
        self.assertTrue(high_offer.is_applied)
        self.assertFalse(low_offer.is_applied)

    def test_05_create_demand_idempotent_and_missing_email_error(self):
        """Creating demand is idempotent; sending without recipient raises UserError."""
        offer = self.Offer.create(
            {
                "name": "TestPython Backend Dev",
                "company_name": "NoMail Corp",
                "work_mode": "remote",
                "contract_type": "full_time",
                "profile_id": self.profile.id,
            }
        )
        offer.action_create_demand()
        offer.action_create_demand()
        apps = self.Application.search([("offer_id", "=", offer.id)])
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps.state, "draft")

        with self.assertRaises(UserError):
            apps.action_send_demand()

    def test_06_send_demand_email_with_cv(self):
        """Sending demand with email and CV updates state to sent and logs message."""
        self.profile.write(
            {
                "cv_file": base64.b64encode(b"%PDF-1.4 sample cv"),
                "cv_filename": "houssem_cv.pdf",
            }
        )
        offer = self.Offer.create(
            {
                "name": "Odoo Developer",
                "company_name": "MailTest SAS",
                "company_email": "hr@mailtest.local",
                "work_mode": "remote",
                "contract_type": "full_time",
                "profile_id": self.profile.id,
            }
        )
        offer.action_create_demand()
        app = self.Application.search([("offer_id", "=", offer.id)], limit=1)

        with patch.object(type(self.env["mail.template"]), "send_mail", return_value=1) as mock_send:
            app.action_send_demand()
            self.assertTrue(mock_send.called)

        self.assertEqual(app.state, "sent")
        self.assertTrue(app.applied_date)

    def test_07_linkedin_url_wizard_import(self):
        """Wizard extracts JSON-LD JobPosting metadata from a LinkedIn URL and scores it."""
        sample_html = """
        <html><head>
        <script type="application/ld+json">
        {
            "@type": "JobPosting",
            "title": "TestOdoo & TestPython Engineer",
            "hiringOrganization": {"name": "LinkedIn Demo Corp"},
            "jobLocation": {"address": {"addressLocality": "Tunis", "addressCountry": "TN"}},
            "description": "Build TestOdoo modules with TestPython and TestDocker."
        }
        </script>
        </head><body></body></html>
        """
        wizard = self.env["job.import.wizard"].create(
            {
                "job_url": "https://www.linkedin.com/jobs/view/123456789",
                "work_mode": "remote",
                "contract_type": "full_time",
                "profile_id": self.profile.id,
            }
        )
        with patch.object(type(wizard), "_fetch_page_html", return_value=sample_html):
            action = wizard.action_import_offer()

        offer = self.Offer.browse(action["res_id"])
        self.assertEqual(offer.source, "linkedin")
        self.assertEqual(offer.company_name, "LinkedIn Demo Corp")
        self.assertEqual(offer.match_score, 100.0)

    def test_08_followup_activity_cron(self):
        """Cron schedules a follow-up activity for applications sent over 7 days ago."""
        offer = self.Offer.create(
            {
                "name": "TestPython Engineer",
                "company_name": "FollowUp Corp",
                "work_mode": "remote",
                "contract_type": "full_time",
                "profile_id": self.profile.id,
            }
        )
        old_app = self.Application.create(
            {
                "profile_id": self.profile.id,
                "offer_id": offer.id,
                "state": "sent",
                "applied_date": fields.Datetime.now() - timedelta(days=9),
            }
        )
        scheduled = self.Application.cron_schedule_followups(days=7)
        self.assertGreaterEqual(scheduled, 1)
        self.assertTrue(
            old_app.activity_ids.filtered(lambda a: a.summary and "FollowUp Corp" in a.summary)
        )

    def test_09_country_classification_and_tunisia_offers(self):
        """Fetcher classifies Tunisia/Sfax vs Worldwide vs Germany accurately."""
        c1, city1 = self.Fetcher._infer_country_and_city("Sfax, Tunisie")
        self.assertEqual(c1, "Tunisia")
        self.assertEqual(city1, "Sfax")

        c2, _ = self.Fetcher._infer_country_and_city("Worldwide Only")
        self.assertEqual(c2, "Worldwide (Remote)")

        c3, _ = self.Fetcher._infer_country_and_city("Berlin, Germany")
        self.assertEqual(c3, "Germany")

        dash = self.Profile.get_home_dashboard_data()
        self.assertIn("tunisia_offers", dash)
        self.assertIn("sfax_offers", dash)
        self.assertIn("country_breakdown", dash)

    def test_10_homepage_hybrid_chatbot(self):
        # Built-in fallback works with no API key
        cfg = self.Profile.save_chatbot_config(provider="groq", api_key="", model="")
        self.assertFalse(cfg["has_api_key"])

        res_jobs = self.Profile.ask_homepage_chatbot("Best jobs in Sfax")
        self.assertIn("reply", res_jobs)
        self.assertEqual(res_jobs["mode"], "Smart Local")

        res_pipe = self.Profile.ask_homepage_chatbot("What is my pipeline status?")
        self.assertIn("Pipeline", res_pipe["reply"])

        res_cover = self.Profile.ask_homepage_chatbot("Draft a cover letter")
        self.assertIn("Subject:", res_cover["reply"])

        # Mocked Groq external LLM response
        self.Profile.save_chatbot_config(provider="groq", api_key="test-key-123", model="llama-3.3-70b-versatile")
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "Top Sfax match is UNITYLINK at 85%."}}]
        }
        with patch("odoo.addons.job_tracker.models.candidate_profile.requests.post", return_value=mock_resp):
            res_llm = self.Profile.ask_homepage_chatbot("Recommend a Sfax role")
        self.assertIn("UNITYLINK", res_llm["reply"])
        self.assertIn("Groq", res_llm["mode"])
