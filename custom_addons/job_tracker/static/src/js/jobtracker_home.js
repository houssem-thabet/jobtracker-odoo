/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class JobTrackerHome extends Component {
    static template = "job_tracker.HomeDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            loading: true,
            fetching: false,
            stats: {
                profile_id: false,
                profile_name: "Candidate",
                target_keywords: "",
                total_offers: 0,
                tunisia_offers: 0,
                sfax_offers: 0,
                total_demands: 0,
                sent_demands: 0,
                avg_match: 0,
                country_breakdown: [],
                top_offers: [],
            },
        });

        onWillStart(async () => {
            await this.loadStats();
        });
    }

    async loadStats() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("job.profile", "get_home_dashboard_data", []);
            this.state.stats = data;
        } finally {
            this.state.loading = false;
        }
    }

    async onFetchNow() {
        if (!this.state.stats.profile_id) {
            this.notification.add("Please create a Candidate Profile first.", { type: "warning" });
            this.openProfiles();
            return;
        }
        this.state.fetching = true;
        try {
            const res = await this.orm.call("job.profile", "run_home_fetch", []);
            this.notification.add(
                `Scan complete: ${res.fetched} fetched, ${res.created} new offers, ${res.demands} demands created.`,
                { type: "success" }
            );
            await this.loadStats();
        } catch (err) {
            this.notification.add("Could not fetch live jobs right now.", { type: "danger" });
        } finally {
            this.state.fetching = false;
        }
    }

    openAllOffers(countryFilter = null, cityFilter = null) {
        const domain = [];
        let title = "Job Offers";
        if (countryFilter) {
            domain.push(["country", "=", countryFilter]);
            title = `Job Offers — ${countryFilter}`;
        }
        if (cityFilter) {
            domain.push("|", ["city", "ilike", cityFilter], ["location", "ilike", cityFilter]);
            title = `Job Offers — ${cityFilter}`;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: title,
            res_model: "job.offer",
            views: [
                [false, "kanban"],
                [false, "list"],
                [false, "form"],
            ],
            domain,
        });
    }

    openOfferForm(offerId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Job Offer",
            res_model: "job.offer",
            res_id: offerId,
            views: [[false, "form"]],
        });
    }

    openApplications() {
        this.action.doAction("job_tracker.action_job_application");
    }

    openImportWizard() {
        this.action.doAction("job_tracker.action_job_import_wizard");
    }

    openProfiles() {
        if (this.state.stats.profile_id) {
            this.action.doAction({
                type: "ir.actions.act_window",
                name: "My Profile & Preferences",
                res_model: "job.profile",
                res_id: this.state.stats.profile_id,
                views: [[false, "form"]],
            });
        } else {
            this.action.doAction("job_tracker.action_job_profile");
        }
    }
}

registry.category("actions").add("job_tracker.home_dashboard", JobTrackerHome);
