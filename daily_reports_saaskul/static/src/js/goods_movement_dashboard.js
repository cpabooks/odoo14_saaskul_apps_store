/** @odoo-module **/
/* Goods In / Goods Out report (Odoo 19 OWL port of the Odoo 14 AbstractAction). */

import { Component, onMounted, onWillStart, onWillUnmount, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { escape } from "@web/core/utils/strings";
import { fmtQty2, hbarConfig } from "./daily_goods_dashboard";

export class GoodsMovementDashboard extends Component {
    static template = "daily_reports_saaskul.GoodsMovementDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.root = useRef("root");
        const context = (this.props.action && this.props.action.context) || {};
        this.mode = context.goods_mode || "in";
        this.chart = null;
        this.dashboardData = {};
        this.filterOptions = {};
        onWillStart(() => loadBundle("web.chartjs_lib"));
        onMounted(() => {
            this._onClick = (ev) => {
                const el = ev.target.closest(".gm_dashboard_apply, .gm_dashboard_reset, .gm_drill_item, .gm_drill_cell");
                if (!el) {
                    return;
                }
                if (el.classList.contains("gm_dashboard_apply")) {
                    this._loadDashboardData();
                } else if (el.classList.contains("gm_dashboard_reset")) {
                    this.q("#gm_report_date").value = this.filterOptions.default_report_date || "";
                    this._loadDashboardData();
                } else if (el.classList.contains("gm_drill_cell")) {
                    this._openDrilldown({ product_id: Number(el.dataset.productId), day_no: Number(el.dataset.dayNo) });
                } else {
                    this._openDrilldown({ product_id: Number(el.dataset.productId) });
                }
            };
            this._onChange = (ev) => {
                if (ev.target.id === "gm_report_date") {
                    this._loadDashboardData();
                }
            };
            this.root.el.addEventListener("click", this._onClick);
            this.root.el.addEventListener("change", this._onChange);
            this._loadFilterOptions().then(() => this._loadDashboardData());
        });
        onWillUnmount(() => {
            this.root.el.removeEventListener("click", this._onClick);
            this.root.el.removeEventListener("change", this._onChange);
            this.chart && this.chart.destroy();
        });
    }

    q(selector) {
        return this.root.el && this.root.el.querySelector(selector);
    }
    setText(selector, value) {
        const el = this.q(selector);
        if (el) {
            el.textContent = value;
        }
    }
    _getFilters() {
        return { report_date: this.q("#gm_report_date").value };
    }

    async _loadFilterOptions() {
        this.filterOptions = (await this.orm.call("daily.goods.report", "get_goods_movement_dashboard_filters", [this.mode])) || {};
        this.q("#gm_report_date").value = this.filterOptions.default_report_date || "";
    }

    async _loadDashboardData() {
        this.dashboardData = (await this.orm.call("daily.goods.report", "get_goods_movement_dashboard_data", [this.mode, this._getFilters()])) || {};
        const summary = this.dashboardData.summary || {};
        this.setText("#gm_title", this.dashboardData.title || "");
        this.setText("#gm_badge", this.dashboardData.report_date || "");
        this.setText("#gm_item_count", summary.item_count || 0);
        this.setText("#gm_total_qty", fmtQty2(summary.total_qty));
        this.setText("#gm_avg_qty", fmtQty2(summary.avg_qty));
        this._renderChart();
        this._renderTable();
    }

    _renderChart() {
        this.chart && this.chart.destroy();
        this.chart = null;
        const canvas = this.q("#gm_top_chart");
        if (!canvas || !window.Chart) {
            return;
        }
        const chart = this.dashboardData.chart || {};
        this.chart = new window.Chart(canvas, hbarConfig({
            labels: chart.labels || [],
            datasets: [{ label: "Qty", backgroundColor: this.mode === "in" ? "#2f7a72" : "#c96f3a", data: chart.values || [] }],
        }, {
            legend: false,
            fmtTooltip: fmtQty2,
            onPick: (index) => {
                const productId = (chart.product_ids || [])[index];
                if (productId) {
                    this._openDrilldown({ product_id: productId });
                }
            },
        }));
    }

    _renderTable() {
        const labels = this.dashboardData.day_labels || [];
        this.q("#gm_header_row").innerHTML = "<th>Sr.</th><th>Item Code</th><th>Item Name</th><th class='gm_num'>Opening Qty</th>" +
            labels.map((label) => "<th class='gm_num'>" + escape(label) + "</th>").join("") + "<th class='gm_num'>Closing Qty</th>";
        const rows = (this.dashboardData.rows || []).map((row) => {
            const cells = (row.day_qtys || []).map((qty, idx) =>
                `<td class='gm_num'><button type='button' class='btn btn-link gm_table_link gm_drill_cell' data-product-id='${row.product_id}' data-day-no='${idx + 1}'>${qty ? fmtQty2(qty) : ""}</button></td>`).join("");
            return "<tr><td>" + escape(String(row.sr_no || "")) + "</td>" +
                `<td><button type='button' class='btn btn-link gm_table_link gm_drill_item' data-product-id='${row.product_id}'>${escape(row.item_code || "")}</button></td>` +
                `<td><button type='button' class='btn btn-link gm_table_link gm_drill_item' data-product-id='${row.product_id}'>${escape(row.item_name || "")}</button></td>` +
                "<td class='gm_num'>" + (row.opening_qty ? fmtQty2(row.opening_qty) : "") + "</td>" + cells +
                "<td class='gm_num'>" + fmtQty2(row.closing_qty) + "</td></tr>";
        }).join("");
        this.q("#gm_table_body").innerHTML = rows || "<tr><td colspan='" + (labels.length + 5) + "' class='gm_empty'>No data found.</td></tr>";
    }

    async _openDrilldown(payload) {
        const action = await this.orm.call("daily.goods.report", "action_open_goods_movement_item", [this.mode, this._getFilters(), payload || {}]);
        this.actionService.doAction(action);
    }
}

registry.category("actions").add("goods_in_dashboard_tag", GoodsMovementDashboard);
registry.category("actions").add("goods_out_dashboard_tag", GoodsMovementDashboard);
