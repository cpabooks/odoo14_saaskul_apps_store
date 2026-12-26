/** @odoo-module **/
/* CRM Dashboard: every number opens the enquiries behind it. */
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const XMLID = "crm_enquiry_saaskul.";

export class CrmEnquiriesDashboard extends Component {
    static template = "crm_enquiry_saaskul.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.periods = [
            ["all", "All"],
            ["month", "This Month"],
            ["quarter", "This Quarter"],
            ["year", "This Year"],
        ];
        this.state = useState({ period: "all", unit: "", data: null });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("enquiry.dashboard", "get_data", [
            this.state.period,
            this.state.unit ? parseInt(this.state.unit) : false,
        ]);
    }

    setPeriod(period) {
        this.state.period = period;
        return this.load();
    }

    setUnit(ev) {
        this.state.unit = ev.target.value;
        return this.load();
    }

    amount(entry) {
        const value = entry.value;
        const short =
            value >= 1e6 ? `${(value / 1e6).toFixed(2)} M` : value >= 1e3 ? `${(value / 1e3).toFixed(1)} K` : value.toFixed(0);
        return `${entry.currency} ${short}`;
    }

    width(rows, row) {
        const top = Math.max(...rows.map((r) => r.count), 1);
        return `width:${Math.max((row.count / top) * 100, row.count ? 2 : 0)}%`;
    }

    height(rows, row) {
        const top = Math.max(...rows.map((r) => r.count), 1);
        return `height:${Math.max((row.count / top) * 100, 2)}%`;
    }

    /** Opens the list with the same filter as the number that was clicked. */
    async open(xmlid, title, domain) {
        const action = await this.action.loadAction(XMLID + xmlid);
        return this.action.doAction({ ...action, name: title, display_name: title, domain, context: {} });
    }

    openEnquiries(title, domain) {
        return this.open("action_enquiry_all", title, domain);
    }

    openApprovals() {
        return this.open("action_estimation_approval", "Budget Sheet Approvals", this.state.data.approvals.domain);
    }

    async openLead(id) {
        const action = await this.action.loadAction(XMLID + "action_enquiry_all");
        const form = action.views.find((view) => view[1] === "form");
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "crm.lead",
            res_id: id,
            views: [form],
        });
    }

    go(xmlid) {
        return this.action.doAction(XMLID + xmlid);
    }
}

registry.category("actions").add("crm_enquiry_saaskul.dashboard", CrmEnquiriesDashboard);
