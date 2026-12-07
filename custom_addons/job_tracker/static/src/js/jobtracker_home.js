/** @odoo-module **/

import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class JobTrackerHome extends Component {
    static template = "job_tracker.HomeDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.chatBodyRef = useRef("chatBody");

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
            chatOpen: false,
            chatSettingsOpen: false,
            chatSending: false,
            chatInput: "",
            chatMode: "Smart Local",
            aiConfig: {
                provider: "groq",
                model: "",
                apiKeyInput: "",
                has_api_key: false,
            },
            messages: [
                {
                    id: 1,
                    role: "assistant",
                    text: "Hi! I'm your JobTracker Assistant. Ask me to find Sfax/Tunisia offers, check your pipeline, spot missing skills, fetch new jobs, or draft a cover letter.",
                    offers: [],
                    mode: "Smart Local",
                },
            ],
        });

        this.quickPrompts = [
            "Best jobs in Sfax",
            "My pipeline status",
            "What skills should I add?",
            "Draft a cover letter",
        ];

        onWillStart(async () => {
            await this.loadStats();
            await this.loadChatbotConfig();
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

    async loadChatbotConfig() {
        try {
            const cfg = await this.orm.call("job.profile", "get_chatbot_config", []);
            this.state.aiConfig.provider = cfg.provider || "groq";
            this.state.aiConfig.model = cfg.model || "";
            this.state.aiConfig.has_api_key = Boolean(cfg.has_api_key);
            if (cfg.has_api_key) {
                this.state.chatMode = cfg.provider === "ollama" ? "Ollama" : `${cfg.provider.toUpperCase()} Ready`;
            }
        } catch (err) {
            // Keep default local mode
        }
    }

    toggleChat() {
        this.state.chatOpen = !this.state.chatOpen;
        this.scrollChatBottom();
    }

    toggleChatSettings() {
        this.state.chatSettingsOpen = !this.state.chatSettingsOpen;
    }

    async saveAiSettings() {
        try {
            const keyArg = this.state.aiConfig.apiKeyInput ? this.state.aiConfig.apiKeyInput : "__KEEP__";
            const cfg = await this.orm.call("job.profile", "save_chatbot_config", [
                this.state.aiConfig.provider,
                keyArg,
                this.state.aiConfig.model,
            ]);
            this.state.aiConfig.has_api_key = Boolean(cfg.has_api_key);
            this.state.aiConfig.apiKeyInput = "";
            this.state.chatSettingsOpen = false;
            this.state.chatMode = cfg.has_api_key ? `${cfg.provider.toUpperCase()} Ready` : "Smart Local";
            this.notification.add("Chatbot AI settings saved.", { type: "success" });
        } catch (err) {
            this.notification.add("Could not save AI settings.", { type: "danger" });
        }
    }

    async clearAiKey() {
        this.state.aiConfig.apiKeyInput = "";
        const cfg = await this.orm.call("job.profile", "save_chatbot_config", [
            this.state.aiConfig.provider,
            "",
            this.state.aiConfig.model,
        ]);
        this.state.aiConfig.has_api_key = Boolean(cfg.has_api_key);
        this.state.chatMode = "Smart Local";
        this.notification.add("Switched to built-in Smart Local mode.", { type: "info" });
    }

    scrollChatBottom() {
        setTimeout(() => {
            if (this.chatBodyRef.el) {
                this.chatBodyRef.el.scrollTop = this.chatBodyRef.el.scrollHeight;
            }
        }, 30);
    }

    async sendChatMessage(presetText = null) {
        const text = (presetText || this.state.chatInput || "").trim();
        if (!text || this.state.chatSending) {
            return;
        }
        if (!presetText) {
            this.state.chatInput = "";
        }

        const history = this.state.messages.map((m) => ({ role: m.role, text: m.text }));
        this.state.messages.push({
            id: Date.now(),
            role: "user",
            text,
            offers: [],
        });
        this.state.chatSending = true;
        this.scrollChatBottom();

        try {
            const res = await this.orm.call("job.profile", "ask_homepage_chatbot", [text, history]);
            this.state.chatMode = res.mode || "Smart Local";
            this.state.messages.push({
                id: Date.now() + 1,
                role: "assistant",
                text: res.reply || "No response.",
                offers: res.offers || [],
                mode: res.mode || "Smart Local",
            });
            if (res.did_fetch) {
                await this.loadStats();
            }
        } catch (err) {
            this.state.messages.push({
                id: Date.now() + 1,
                role: "assistant",
                text: "Sorry, I hit a snag processing that request. Please try again.",
                offers: [],
                mode: "Error",
            });
        } finally {
            this.state.chatSending = false;
            this.scrollChatBottom();
        }
    }

    onChatKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.sendChatMessage();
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
