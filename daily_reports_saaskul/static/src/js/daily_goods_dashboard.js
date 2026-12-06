/** @odoo-module **/
/* Daily Goods Dashboard (Odoo 19 OWL port of the Odoo 14 AbstractAction).
 * The template is static markup; this component fills it imperatively, like the 14 widget did. */

import { Component, onMounted, onWillStart, onWillUnmount, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { debounce } from "@web/core/utils/timing";
import { escape } from "@web/core/utils/strings";

export function fmtQty(value) {
    return new Intl.NumberFormat("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(Math.round(value || 0));
}
export function fmtMoney(value) {
    return new Intl.NumberFormat("en-US", { style: "currency", currency: "AED", minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(value || 0);
}
export function fmtQty2(value) {
    return new Intl.NumberFormat("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(value || 0);
}

/** Chart.js v4 horizontal bar config. */
export function hbarConfig(data, { money = false, legend = true, onPick = null, fmtTooltip = null } = {}) {
    const fmt = (v) => (money ? fmtMoney(v) : fmtQty(v));
    return {
        type: "bar",
        data,
        options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: legend, position: "top", labels: { boxWidth: 12 } },
                tooltip: {
                    callbacks: {
                        label: (ctx) => {
                            const ds = ctx.dataset;
                            if (ds.amounts && ds.qtys) {
                                return `${ds.label}: ${fmtMoney(ds.amounts[ctx.dataIndex])} | Qty: ${fmtQty(ds.qtys[ctx.dataIndex])}`;
                            }
                            return `${ds.label}: ${fmtTooltip ? fmtTooltip(ctx.parsed.x) : fmt(ctx.parsed.x)}`;
                        },
                    },
                },
            },
            scales: {
                x: { beginAtZero: true, ticks: { callback: (value) => fmt(value) } },
                y: { grid: { display: false } },
            },
            onClick: (event, elements) => {
                if (elements && elements.length && onPick) {
                    onPick(elements[0].index);
                }
            },
        },
    };
}

/** Delegated events: [eventType, selector, method]. */
function bindEvents(component, root, events) {
    const handlers = [];
    for (const [type, selector, method] of events) {
        const handler = (ev) => {
            const target = ev.target.closest(selector);
            if (target && root.contains(target)) {
                component[method](ev, target);
            }
        };
        root.addEventListener(type, handler);
        handlers.push([type, handler]);
    }
    return () => handlers.forEach(([type, handler]) => root.removeEventListener(type, handler));
}

export class DailyGoodsDashboard extends Component {
    static template = "daily_reports_saaskul.DailyGoodsDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.root = useRef("root");
        this.charts = {};
        this.filterOptions = {};
        this.dashboardData = null;
        this.movementData = { in: null, out: null };
        this.combinedMovementData = null;
        this.manualInputs = { opening_map: {}, consumption_map: {}, req_for_map: {} };
        this._debouncedSaveInputs = debounce(() => this._saveInputs(), 300);
        onWillStart(() => loadBundle("web.chartjs_lib"));
        onMounted(() => {
            this.unbind = bindEvents(this, this.root.el, [
                ["click", ".dg_dashboard_apply", "_onApply"],
                ["click", ".dg_dashboard_reset", "_onReset"],
                ["click", ".dg_dashboard_export_excel", "_onExportExcel"],
                ["click", ".dg_dashboard_export_pdf", "_onExportPdf"],
                ["click", ".dg_drill_product", "_onProductDrilldown"],
                ["click", ".dg_drill_vendor", "_onVendorDrilldown"],
                ["click", ".dg_tab_link", "_onTabClick"],
                ["click", ".dg_movement_drill_item", "_onMovementItemDrilldown"],
                ["click", ".dg_movement_drill_cell", "_onMovementCellDrilldown"],
                ["input", ".dg_opening_input", "_onOpeningInput"],
                ["change", ".dg_opening_input", "_onOpeningChanged"],
                ["input", ".dg_consumed_input", "_onConsumptionInput"],
                ["change", ".dg_consumed_input", "_onConsumptionChanged"],
                ["change", ".dg_req_for_input", "_onReqForChanged"],
                ["change", "#dg_report_date", "_onApply"],
            ]);
            this._loadFilterOptions().then(() => this._loadDashboardData());
        });
        onWillUnmount(() => {
            this.unbind && this.unbind();
            Object.keys(this.charts).forEach((name) => this._destroyChart(name));
        });
    }

    // --- DOM helpers -------------------------------------------------------
    q(selector) {
        return this.root.el && this.root.el.querySelector(selector);
    }
    setText(selector, value) {
        const el = this.q(selector);
        if (el) {
            el.textContent = value;
        }
    }
    setHtml(selector, value) {
        const el = this.q(selector);
        if (el) {
            el.innerHTML = value;
        }
    }
    get reportDate() {
        const el = this.q("#dg_report_date");
        return el ? el.value : "";
    }

    // --- data --------------------------------------------------------------
    async _loadFilterOptions() {
        this.filterOptions = (await this.orm.call("daily.goods.report", "get_goods_dashboard_filters", [])) || {};
        const el = this.q("#dg_report_date");
        if (el) {
            el.value = this.filterOptions.default_report_date || "";
        }
    }

    _getFilters() {
        return {
            report_date: this.reportDate,
            opening_map: this.manualInputs.opening_map,
            consumption_map: this.manualInputs.consumption_map,
            req_for_map: this.manualInputs.req_for_map,
        };
    }

    async _loadDashboardData() {
        const root = this.root.el;
        root.classList.add("dg_dashboard_loading");
        try {
            this.dashboardData = await this.orm.call("daily.goods.report", "get_goods_dashboard_data", [this._getFilters()]);
            this._renderSummary();
            this._renderCharts();
            this._renderTable();
            await this._loadMovementDashboards();
        } finally {
            root.classList.remove("dg_dashboard_loading");
        }
    }

    async _loadMovementDashboards() {
        await Promise.all([
            this._loadMovementDashboard("in"),
            this._loadMovementDashboard("out"),
            this._loadCombinedMovementDashboard(),
        ]);
        this._renderActiveMovementChart();
    }

    async _loadMovementDashboard(mode) {
        this.movementData[mode] = (await this.orm.call("daily.goods.report", "get_goods_movement_dashboard_data", [mode, { report_date: this.reportDate }])) || {};
        this._renderMovementDashboard(mode);
    }

    async _loadCombinedMovementDashboard() {
        this.combinedMovementData = (await this.orm.call("daily.goods.report", "get_goods_combined_movement_dashboard_data", [{ report_date: this.reportDate }])) || {};
        this._renderCombinedMovementDashboard();
    }

    _saveInputs() {
        return this.orm.call("daily.goods.report", "save_goods_dashboard_inputs", [this._getFilters()]);
    }

    // --- rendering ---------------------------------------------------------
    _renderSummary() {
        const summary = this.dashboardData.summary || {};
        this.setText("#dg_lm_amount", fmtMoney(summary.lm_amount));
        this.setText("#dg_lm_qty", "QTY " + fmtQty(summary.lm_qty));
        this.setText("#dg_cm_amount", fmtMoney(summary.cm_amount));
        this.setText("#dg_cm_qty", "QTY " + fmtQty(summary.cm_qty));
        this.setText("#dg_last_7_amount", fmtMoney(summary.last_7_amount));
        this.setText("#dg_last_7_qty", this._formatUsedDays(summary.used_three_days || []));
        this.setText("#dg_next_7_amount", fmtMoney(summary.next_7_estimate_amount));
        this.setText("#dg_next_7_note", this._formatForecastDays(summary.forecast_three_days || []));
        this.setText("#dg_last_days_badge", (this.dashboardData.report_day_labels || []).join(" / "));
    }

    _renderCharts() {
        const chartData = this.dashboardData.charts || {};
        const items = chartData.top_items || {};
        const vendors = chartData.top_vendors || {};
        this._renderChart("items", "#dg_item_chart", hbarConfig({
            labels: items.labels || [],
            datasets: [{ label: "30-Day Value", backgroundColor: "#415f77", data: items.values || [], qtys: items.qtys || [], amounts: items.amounts || [] }],
        }, {
            money: true,
            onPick: (index) => {
                const productId = (items.product_ids || [])[index];
                if (productId) {
                    this._openDrilldown({ product_id: productId, scope: "last_30_days" });
                }
            },
        }));
        this._renderChart("vendors", "#dg_vendor_chart", hbarConfig({
            labels: vendors.labels || [],
            datasets: [{ label: "30-Day Value", backgroundColor: "#2f7a72", data: vendors.values || [], qtys: vendors.qtys || [], amounts: vendors.amounts || [] }],
        }, {
            money: true,
            onPick: (index) => {
                const vendorName = (vendors.vendor_names || [])[index];
                if (vendorName) {
                    this._openDrilldown({ vendor_name: vendorName, scope: "last_30_days" });
                }
            },
        }));
    }

    _renderTable() {
        this._applyManualInputsToRows();
        const rows = this.dashboardData.rows || [];
        this.setHtml("#dg_table_body", rows.map((row) => this._renderTableRow(row)).join("") || this._renderEmptyRow());
        const todayLabel = this.dashboardData.today_label || "Today";
        this.setText("#dg_in_today", "Qty In Today " + todayLabel);
        this.setText("#dg_out_today", "Qty Out Today " + todayLabel);
    }

    _renderMovementDashboard(mode) {
        const data = this.movementData[mode] || {};
        const summary = data.summary || {};
        const prefix = "#dg_movement_" + mode + "_";
        this.setText(prefix + "title", data.title || (mode === "in" ? "Goods In Report" : "Goods Out Report"));
        this.setText(prefix + "badge", data.report_date || "");
        this.setText(prefix + "items", summary.item_count || 0);
        this.setText(prefix + "total", fmtQty2(summary.total_qty));
        this.setText(prefix + "avg", fmtQty2(summary.avg_qty));
        this._renderMovementTable(mode);
        this._renderMovementChart(mode);
    }

    _renderMovementTable(mode) {
        const data = this.movementData[mode] || {};
        const labels = data.day_labels || [];
        const header = "<th>Sr.</th><th>Item Code</th><th>Item Name</th><th class='dg_num'>Opening Qty</th>" +
            labels.map((label) => "<th class='dg_num'>" + escape(label) + "</th>").join("") +
            "<th class='dg_num'>Closing Qty</th>";
        this.setHtml("#dg_movement_" + mode + "_header", header);
        this.setHtml("#dg_movement_" + mode + "_body",
            (data.rows || []).map((row) => this._renderMovementTableRow(mode, row)).join("") || this._renderMovementEmptyRow(labels.length));
    }

    _renderMovementTableRow(mode, row) {
        const cells = (row.day_qtys || []).map((qty, idx) => {
            const value = qty ? fmtQty2(qty) : "";
            return `<td class='dg_num'><button type='button' class='btn btn-link dg_table_link dg_movement_drill_cell' data-mode='${mode}' data-product-id='${row.product_id}' data-day-no='${idx + 1}'>${value}</button></td>`;
        }).join("");
        return "<tr>" +
            "<td>" + escape(String(row.sr_no || "")) + "</td>" +
            `<td><button type='button' class='btn btn-link dg_table_link dg_movement_drill_item' data-mode='${mode}' data-product-id='${row.product_id}'>${escape(row.item_code || "")}</button></td>` +
            `<td><button type='button' class='btn btn-link dg_table_link dg_movement_drill_item' data-mode='${mode}' data-product-id='${row.product_id}'>${escape(row.item_name || "")}</button></td>` +
            "<td class='dg_num'>" + (row.opening_qty ? fmtQty2(row.opening_qty) : "") + "</td>" +
            cells +
            "<td class='dg_num'>" + fmtQty2(row.closing_qty) + "</td>" +
            "</tr>";
    }

    _renderMovementEmptyRow(dayCount) {
        return "<tr><td colspan='" + (dayCount + 5) + "' class='dg_empty_state'>No data found.</td></tr>";
    }

    _renderMovementChart(mode) {
        const canvas = this.q("#dg_movement_" + mode + "_chart");
        if (!canvas || canvas.offsetParent === null) {
            return;
        }
        const chart = (this.movementData[mode] || {}).chart || {};
        this._renderChart("movement_" + mode, "#dg_movement_" + mode + "_chart", hbarConfig({
            labels: chart.labels || [],
            datasets: [{ label: "Qty", backgroundColor: mode === "in" ? "#2f7a72" : "#c96f3a", data: chart.values || [] }],
        }, {
            fmtTooltip: fmtQty,
            onPick: (index) => {
                const productId = (chart.product_ids || [])[index];
                if (productId) {
                    this._openMovementDrilldown(mode, { product_id: productId });
                }
            },
        }));
    }

    _renderActiveMovementChart() {
        const active = this.q(".dg_report_tab.active");
        if (active && active.dataset.mode) {
            this._renderMovementChart(active.dataset.mode);
        }
    }

    _renderCombinedMovementDashboard() {
        const data = this.combinedMovementData || {};
        const summary = data.summary || {};
        this.setText("#dg_combined_title", data.title || "Goods In/Out Report");
        this.setText("#dg_combined_badge", data.report_date || "");
        this.setText("#dg_combined_items", summary.item_count || 0);
        this.setText("#dg_combined_total_in", fmtQty2(summary.total_in_qty));
        this.setText("#dg_combined_total_out", fmtQty2(summary.total_out_qty));
        this.setText("#dg_combined_closing", fmtQty2(summary.closing_qty));
        this._renderCombinedMovementTable();
    }

    _renderCombinedMovementTable() {
        const data = this.combinedMovementData || {};
        const labels = data.day_labels || [];
        const dayClass = (index) => (index % 2 ? "dg_day_strip_even" : "dg_day_strip_odd");
        const dayHeader = "<th class='dg_combined_static' rowspan='2'>Sr.</th>" +
            "<th class='dg_combined_static' rowspan='2'>Item Code</th>" +
            "<th class='dg_combined_static' rowspan='2'>Item Name</th>" +
            labels.map((label, index) => `<th class='dg_num dg_day_group ${dayClass(index)}' colspan='3'>${escape(label)}</th>`).join("");
        const metricHeader = labels.map((label, index) => {
            const c = dayClass(index);
            return `<th class='dg_num ${c}'>In</th><th class='dg_num ${c}'>Out</th><th class='dg_num ${c}'>Closing</th>`;
        }).join("");
        this.setHtml("#dg_combined_header_days", dayHeader);
        this.setHtml("#dg_combined_header_metrics", metricHeader);
        const body = (data.rows || []).map((row) => {
            const cells = (row.day_lines || []).map((line, index) => {
                const c = dayClass(index);
                return `<td class='dg_num ${c}'>${line.in_qty ? fmtQty2(line.in_qty) : ""}</td>` +
                    `<td class='dg_num ${c}'>${line.out_qty ? fmtQty2(line.out_qty) : ""}</td>` +
                    `<td class='dg_num ${c}'>${fmtQty2(line.closing_qty)}</td>`;
            }).join("");
            return "<tr><td>" + escape(String(row.sr_no || "")) + "</td><td>" + escape(row.item_code || "") + "</td><td>" + escape(row.item_name || "") + "</td>" + cells + "</tr>";
        }).join("");
        this.setHtml("#dg_combined_body", body || "<tr><td colspan='" + (labels.length * 3 + 3) + "' class='dg_empty_state'>No data found.</td></tr>");
    }

    _renderChart(name, selector, config) {
        this._destroyChart(name);
        const canvas = this.q(selector);
        if (!canvas) {
            return;
        }
        const wrap = canvas.closest(".dg_chart_wrap");
        const message = wrap && wrap.querySelector(".dg_chart_message");
        canvas.classList.remove("dg_chart_hidden");
        if (message) {
            message.style.display = "none";
        }
        try {
            this.charts[name] = new window.Chart(canvas, config);
        } catch (error) {
            canvas.classList.add("dg_chart_hidden");
            if (wrap) {
                let msg = message;
                if (!msg) {
                    msg = document.createElement("div");
                    msg.className = "dg_chart_message";
                    wrap.appendChild(msg);
                }
                msg.textContent = "Unable to render chart.";
                msg.style.display = "";
            }
            console.error(error);
        }
    }

    _destroyChart(name) {
        if (this.charts[name]) {
            this.charts[name].destroy();
            delete this.charts[name];
        }
    }

    _renderEmptyRow() {
        return "<tr><td colspan='10' class='dg_empty_state'>No data found for the selected date.</td></tr>";
    }

    _renderTableRow(row) {
        const isTotal = row.is_total;
        const pid = row.product_id;
        const cellQty = (v) => (v ? fmtQty(v) : "");
        const link = (cls, scope, label, extra = "") =>
            `<button type='button' class='btn btn-link dg_table_link ${cls}' data-product-id='${pid}' data-scope='${scope}'${extra}>${label}</button>`;
        const button = isTotal ? "" : link("dg_drill_product", "month", "Details");
        const itemCode = isTotal ? "" : link("dg_drill_product", "month", escape(row.item_code || ""));
        const itemName = isTotal ? escape(row.item_name || "") : link("dg_drill_product", "month", escape(row.item_name || ""));
        const vendorName = isTotal
            ? escape(row.vendor_name || "")
            : link("dg_drill_vendor", "month", escape(row.vendor_name || ""), ` data-vendor-name='${escape(row.vendor_full_name || row.vendor_name || "")}'`);
        const openingValue = row.has_opening_qty || row.opening_qty ? row.opening_qty : "";
        const openingQty = isTotal
            ? cellQty(row.opening_qty)
            : `<input type='number' min='0' step='any' class='form-control dg_inline_input dg_opening_input dg_num' data-product-id='${pid}' value='${escape(String(openingValue))}'/>`;
        const inQtyToday = isTotal ? cellQty(row.in_qty_today) : link("dg_drill_product dg_num", "today", cellQty(row.in_qty_today));
        const consumed = isTotal
            ? cellQty(row.qty_consumed)
            : `<input type='number' min='0' step='any' class='form-control dg_inline_input dg_consumed_input dg_num' data-product-id='${pid}' value='${escape(String(row.has_qty_consumed ? row.qty_consumed : ""))}'/>`;
        const closing = row.has_qty_consumed ? fmtQty2(row.closing_qty) : "";
        const reqFor = isTotal
            ? escape(row.req_for || "")
            : `<input type='text' class='form-control dg_inline_input dg_req_for_input' data-product-id='${pid}' value='${escape(row.req_for || "")}'/>`;
        return `<tr class='${isTotal ? "dg_total_row" : ""}'>` +
            `<td>${escape(String(row.sr_no || ""))}</td><td>${itemCode}</td><td>${itemName}</td><td>${vendorName}</td>` +
            `<td class='dg_num'>${openingQty}</td><td class='dg_num'>${inQtyToday}</td><td class='dg_num'>${consumed}</td>` +
            `<td class='dg_num'>${closing}</td><td>${reqFor}</td><td>${button}</td></tr>`;
    }

    _applyManualInputsToRows() {
        let totalOpening = 0;
        let totalConsumed = 0;
        let totalClosing = 0;
        let hasTotalConsumption = false;
        const has = (map, key) => Object.prototype.hasOwnProperty.call(map, key);
        for (const row of this.dashboardData.rows || []) {
            if (row.is_total) {
                continue;
            }
            const key = String(row.product_id || "");
            const opening = this.manualInputs.opening_map[key];
            const consumed = this.manualInputs.consumption_map[key];
            if (opening !== undefined && opening !== null && opening !== "") {
                row.opening_qty = parseFloat(opening) || 0;
                row.has_opening_qty = true;
            } else if (has(this.manualInputs.opening_map, key)) {
                row.opening_qty = 0;
                row.has_opening_qty = false;
            }
            totalOpening += row.opening_qty || 0;
            if (consumed !== undefined && consumed !== null && consumed !== "") {
                row.qty_consumed = parseFloat(consumed) || 0;
                row.has_qty_consumed = true;
            } else if (has(this.manualInputs.consumption_map, key)) {
                row.qty_consumed = false;
                row.closing_qty = false;
                row.has_qty_consumed = false;
            }
            if (row.has_qty_consumed) {
                row.closing_qty = (row.opening_qty || 0) + (row.in_qty_today || 0) - (row.qty_consumed || 0);
                totalConsumed += row.qty_consumed || 0;
                totalClosing += row.closing_qty || 0;
                hasTotalConsumption = true;
            }
            if (has(this.manualInputs.req_for_map, key)) {
                row.req_for = this.manualInputs.req_for_map[key] || "";
            }
        }
        const totalRow = (this.dashboardData.rows || []).find((row) => row.is_total);
        if (totalRow) {
            totalRow.opening_qty = totalOpening;
            totalRow.qty_consumed = hasTotalConsumption ? totalConsumed : false;
            totalRow.closing_qty = hasTotalConsumption ? totalClosing : false;
            totalRow.has_qty_consumed = hasTotalConsumption;
            totalRow.req_for = "";
        }
    }

    _formatUsedDays(rows) {
        return rows.map((row) => row.label + ": " + fmtQty(row.qty)).join(" | ");
    }

    _formatForecastDays(rows) {
        return rows.map((row) => row.label + ": " + fmtMoney(row.amount)).join(" | ");
    }

    // --- actions -----------------------------------------------------------
    async _openDrilldown(payload) {
        const action = await this.orm.call("daily.goods.report", "action_open_goods_dashboard_item", [this._getFilters(), payload || {}]);
        this.actionService.doAction(action);
    }

    async _openMovementDrilldown(mode, payload) {
        const action = await this.orm.call("daily.goods.report", "action_open_goods_movement_item", [mode, { report_date: this.reportDate }, payload || {}]);
        this.actionService.doAction(action);
    }

    async _onApply() {
        await this._saveInputs();
        await this._loadDashboardData();
    }

    _onReset() {
        const el = this.q("#dg_report_date");
        if (el) {
            el.value = this.filterOptions.default_report_date || "";
        }
        this.manualInputs = { opening_map: {}, consumption_map: {}, req_for_map: {} };
        this._loadDashboardData();
    }

    async _onExportExcel() {
        await this._saveInputs();
        const action = await this.orm.call("daily.goods.report", "action_export_dashboard_xlsx", [this._getFilters()]);
        this.actionService.doAction(action);
    }

    async _onExportPdf() {
        await this._saveInputs();
        const action = await this.orm.call("daily.goods.report", "action_print_dashboard_pdf", [this._getFilters()]);
        this.actionService.doAction(action);
    }

    _onProductDrilldown(ev, el) {
        this._openDrilldown({ product_id: Number(el.dataset.productId), scope: el.dataset.scope || "month" });
    }

    _onVendorDrilldown(ev, el) {
        this._openDrilldown({ product_id: Number(el.dataset.productId), vendor_name: el.dataset.vendorName, scope: el.dataset.scope || "month" });
    }

    /** Bootstrap-free tabs: the 14 template used data-toggle="tab". */
    _onTabClick(ev, link) {
        ev.preventDefault();
        const root = this.root.el;
        root.querySelectorAll(".dg_tab_link").forEach((a) => {
            a.classList.toggle("active", a === link);
            a.setAttribute("aria-selected", a === link ? "true" : "false");
        });
        root.querySelectorAll(".dg_tab_pane").forEach((pane) => {
            pane.classList.toggle("active", "#" + pane.id === link.getAttribute("href"));
            pane.classList.toggle("show", "#" + pane.id === link.getAttribute("href"));
        });
        if (link.classList.contains("dg_report_tab")) {
            const mode = link.dataset.mode;
            this._saveInputs().then(() => this._loadMovementDashboard(mode)).then(() => this._renderMovementChart(mode));
        } else if (link.classList.contains("dg_combined_report_tab")) {
            this._saveInputs().then(() => this._loadCombinedMovementDashboard());
        }
    }

    _onMovementItemDrilldown(ev, el) {
        this._openMovementDrilldown(el.dataset.mode, { product_id: Number(el.dataset.productId) });
    }

    _onMovementCellDrilldown(ev, el) {
        this._openMovementDrilldown(el.dataset.mode, { product_id: Number(el.dataset.productId), day_no: Number(el.dataset.dayNo) });
    }

    _onOpeningChanged(ev, el) {
        this.manualInputs.opening_map[String(el.dataset.productId || "")] = el.value;
        this._renderTable();
        this._saveInputs();
    }

    _onOpeningInput(ev, el) {
        this.manualInputs.opening_map[String(el.dataset.productId || "")] = el.value;
        this._debouncedSaveInputs();
    }

    _onConsumptionChanged(ev, el) {
        this.manualInputs.consumption_map[String(el.dataset.productId || "")] = el.value;
        this._renderTable();
        this._saveInputs();
    }

    _onConsumptionInput(ev, el) {
        this.manualInputs.consumption_map[String(el.dataset.productId || "")] = el.value;
        this._debouncedSaveInputs();
    }

    _onReqForChanged(ev, el) {
        const key = String(el.dataset.productId || "");
        if (el.value === "") {
            delete this.manualInputs.req_for_map[key];
        } else {
            this.manualInputs.req_for_map[key] = el.value;
        }
        this._renderTable();
        this._saveInputs();
    }
}

registry.category("actions").add("daily_goods_dashboard_tag", DailyGoodsDashboard);
