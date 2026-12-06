odoo.define("daily_reports_saaskul.GoodsMovementDashboard", function (require) {
    "use strict";

    var AbstractAction = require("web.AbstractAction");
    var core = require("web.core");
    var QWeb = core.qweb;

    var GoodsMovementDashboard = AbstractAction.extend({
        contentTemplate: "GoodsMovementDashboard",
        xmlDependencies: ["/daily_reports_saaskul/static/src/xml/goods_movement_dashboard.xml"],
        events: {
            "click .gm_dashboard_apply": "_onApply",
            "click .gm_dashboard_reset": "_onReset",
            "click .gm_drill_item": "_onItemDrilldown",
            "click .gm_drill_cell": "_onCellDrilldown",
            "change #gm_report_date": "_onApply",
        },

        init: function (parent, action) {
            this._super(parent, action);
            this.mode = (action.context && action.context.goods_mode) || "in";
            this.dashboardData = null;
            this.filterOptions = {};
            this.charts = {};
        },

        start: function () {
            this.set("title", this.mode === "in" ? "Run Goods In Report" : "Run Goods Out Report");
            return this._super.apply(this, arguments).then(this._renderDashboard.bind(this));
        },

        _renderDashboard: function () {
            this.$el.html(QWeb.render("GoodsMovementDashboard", {widget: this}));
            return this._loadFilterOptions().then(this._loadDashboardData.bind(this));
        },

        _loadFilterOptions: function () {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_movement_dashboard_filters",
                args: [this.mode],
            }).then(function (result) {
                self.filterOptions = result || {};
                self.$("#gm_report_date").val(self.filterOptions.default_report_date || "");
            });
        },

        _getFilters: function () {
            return {report_date: this.$("#gm_report_date").val()};
        },

        _loadDashboardData: function () {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_movement_dashboard_data",
                args: [this.mode, this._getFilters()],
            }).then(function (result) {
                self.dashboardData = result || {};
                self._renderSummary();
                self._renderChart();
                self._renderTable();
            });
        },

        _renderSummary: function () {
            var summary = this.dashboardData.summary || {};
            this.$("#gm_title").text(this.dashboardData.title || "");
            this.$("#gm_badge").text(this.dashboardData.report_date || "");
            this.$("#gm_item_count").text(summary.item_count || 0);
            this.$("#gm_total_qty").text(this._formatQty(summary.total_qty));
            this.$("#gm_avg_qty").text(this._formatQty(summary.avg_qty));
        },

        _renderChart: function () {
            if (this.charts.top) {
                this.charts.top.destroy();
            }
            var canvas = this.el.querySelector("#gm_top_chart");
            if (!canvas || typeof Chart === "undefined") {
                return;
            }
            var chart = this.dashboardData.chart || {};
            var self = this;
            this.charts.top = new Chart(canvas, {
                type: "horizontalBar",
                data: {
                    labels: chart.labels || [],
                    datasets: [{
                        label: "Qty",
                        backgroundColor: this.mode === "in" ? "#2f7a72" : "#c96f3a",
                        data: chart.values || [],
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    legend: {display: false},
                    scales: {
                        xAxes: [{
                            ticks: {
                                beginAtZero: true,
                                callback: function (value) { return self._formatQty(value); },
                            },
                        }],
                        yAxes: [{gridLines: {display: false}}],
                    },
                    onClick: function (event, elements) {
                        if (!elements || !elements.length) {
                            return;
                        }
                        var productId = (chart.product_ids || [])[elements[0]._index];
                        if (productId) {
                            self._openDrilldown({product_id: productId});
                        }
                    },
                },
            });
        },

        _renderTable: function () {
            var labels = this.dashboardData.day_labels || [];
            var head = "<th>Sr.</th><th>Item Code</th><th>Item Name</th><th class='gm_num'>Opening Qty</th>" + _.map(labels, function (label) {
                return "<th class='gm_num'>" + _.escape(label) + "</th>";
            }).join("") + "<th class='gm_num'>Closing Qty</th>";
            this.$("#gm_header_row").html(head);
            this.$("#gm_table_body").html(_.map(this.dashboardData.rows || [], this._renderTableRow, this).join("") || this._renderEmptyRow(labels.length));
        },

        _renderTableRow: function (row) {
            var cells = _.map(row.day_qtys || [], function (qty, idx) {
                var dayNo = idx + 1;
                var value = qty ? this._formatQty(qty) : "";
                return "<td class='gm_num'><button type='button' class='btn btn-link gm_table_link gm_drill_cell' data-product-id='" + row.product_id + "' data-day-no='" + dayNo + "'>" + value + "</button></td>";
            }, this).join("");
            return "<tr>" +
                "<td>" + _.escape(row.sr_no || "") + "</td>" +
                "<td><button type='button' class='btn btn-link gm_table_link gm_drill_item' data-product-id='" + row.product_id + "'>" + _.escape(row.item_code || "") + "</button></td>" +
                "<td><button type='button' class='btn btn-link gm_table_link gm_drill_item' data-product-id='" + row.product_id + "'>" + _.escape(row.item_name || "") + "</button></td>" +
                "<td class='gm_num'>" + this._formatQtyOrBlank(row.opening_qty) + "</td>" +
                cells +
                "<td class='gm_num'>" + this._formatQty(row.closing_qty) + "</td>" +
                "</tr>";
        },

        _renderEmptyRow: function (dayCount) {
            return "<tr><td colspan='" + (dayCount + 5) + "' class='gm_empty'>No data found.</td></tr>";
        },

        _formatQtyOrBlank: function (value) {
            return value ? this._formatQty(value) : "";
        },

        _formatQty: function (value) {
            return new Intl.NumberFormat("en-US", {
                minimumFractionDigits: 0,
                maximumFractionDigits: 2,
            }).format(value || 0);
        },

        _openDrilldown: function (payload) {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "action_open_goods_movement_item",
                args: [this.mode, this._getFilters(), payload || {}],
            }).then(function (action) {
                self.do_action(action);
            });
        },

        _onApply: function () {
            this._loadDashboardData();
        },

        _onReset: function () {
            this.$("#gm_report_date").val(this.filterOptions.default_report_date || "");
            this._loadDashboardData();
        },

        _onItemDrilldown: function (ev) {
            this._openDrilldown({product_id: $(ev.currentTarget).data("product-id")});
        },

        _onCellDrilldown: function (ev) {
            this._openDrilldown({
                product_id: $(ev.currentTarget).data("product-id"),
                day_no: $(ev.currentTarget).data("day-no"),
            });
        },
    });

    core.action_registry.add("goods_in_dashboard_tag", GoodsMovementDashboard);
    core.action_registry.add("goods_out_dashboard_tag", GoodsMovementDashboard);
    return GoodsMovementDashboard;
});
