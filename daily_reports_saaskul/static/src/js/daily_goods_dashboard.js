odoo.define("daily_reports_saaskul.DailyGoodsDashboard", function (require) {
    "use strict";

    var AbstractAction = require("web.AbstractAction");
    var core = require("web.core");
    var QWeb = core.qweb;

    var DailyGoodsDashboard = AbstractAction.extend({
        contentTemplate: "DailyGoodsDashboard",
        xmlDependencies: ["/daily_reports_saaskul/static/src/xml/daily_goods_dashboard.xml"],
        events: {
            "click .dg_dashboard_apply": "_onApply",
            "click .dg_dashboard_reset": "_onReset",
            "click .dg_dashboard_export_excel": "_onExportExcel",
            "click .dg_dashboard_export_pdf": "_onExportPdf",
            "click .dg_drill_product": "_onProductDrilldown",
            "click .dg_drill_vendor": "_onVendorDrilldown",
            "click .dg_report_tab": "_onMovementTabShown",
            "click .dg_combined_report_tab": "_onCombinedTabShown",
            "click .dg_movement_drill_item": "_onMovementItemDrilldown",
            "click .dg_movement_drill_cell": "_onMovementCellDrilldown",
            "input .dg_opening_input": "_onOpeningInput",
            "change .dg_opening_input": "_onOpeningChanged",
            "input .dg_consumed_input": "_onConsumptionInput",
            "change .dg_consumed_input": "_onConsumptionChanged",
            "change .dg_req_for_input": "_onReqForChanged",
            "change #dg_report_date": "_onApply",
        },

        init: function (parent, action) {
            this._super(parent, action);
            this.charts = {};
            this.filterOptions = {};
            this.dashboardData = null;
            this.movementData = {
                in: null,
                out: null,
            };
            this.combinedMovementData = null;
            this.manualInputs = {
                opening_map: {},
                consumption_map: {},
                req_for_map: {},
            };
            this._debouncedSaveInputs = _.debounce(this._saveInputs.bind(this), 300);
        },

        start: function () {
            this.set("title", "Daily Goods Report");
            return this._super.apply(this, arguments).then(this._renderDashboard.bind(this));
        },

        _renderDashboard: function () {
            this.$el.html(QWeb.render("DailyGoodsDashboard", {widget: this}));
            return this._loadFilterOptions().then(this._loadDashboardData.bind(this));
        },

        _loadFilterOptions: function () {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_dashboard_filters",
            }).then(function (result) {
                self.filterOptions = result || {};
                self.$("#dg_report_date").val(self.filterOptions.default_report_date || "");
            });
        },

        _getFilters: function () {
            return {
                report_date: this.$("#dg_report_date").val(),
                opening_map: this.manualInputs.opening_map,
                consumption_map: this.manualInputs.consumption_map,
                req_for_map: this.manualInputs.req_for_map,
            };
        },

        _loadDashboardData: function () {
            var self = this;
            this.$el.addClass("dg_dashboard_loading");
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_dashboard_data",
                args: [this._getFilters()],
            }).then(function (result) {
                self.dashboardData = result;
                self._renderSummary();
                self._renderCharts();
                self._renderTable();
                return self._loadMovementDashboards();
            }).then(function () {
                self.$el.removeClass("dg_dashboard_loading");
            }, function (error) {
                self.$el.removeClass("dg_dashboard_loading");
                throw error;
            });
        },

        _loadMovementDashboards: function () {
            var self = this;
            return $.when(
                this._loadMovementDashboard("in"),
                this._loadMovementDashboard("out"),
                this._loadCombinedMovementDashboard()
            ).then(function () {
                self._renderActiveMovementChart();
            });
        },

        _loadMovementDashboard: function (mode) {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_movement_dashboard_data",
                args: [mode, {report_date: this.$("#dg_report_date").val()}],
            }).then(function (result) {
                self.movementData[mode] = result || {};
                self._renderMovementDashboard(mode);
            });
        },

        _loadCombinedMovementDashboard: function () {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "get_goods_combined_movement_dashboard_data",
                args: [{report_date: this.$("#dg_report_date").val()}],
            }).then(function (result) {
                self.combinedMovementData = result || {};
                self._renderCombinedMovementDashboard();
            });
        },

        _renderSummary: function () {
            var summary = this.dashboardData.summary || {};
            this.$("#dg_lm_amount").text(this._formatMoney(summary.lm_amount));
            this.$("#dg_lm_qty").text("QTY " + this._formatQty(summary.lm_qty));
            this.$("#dg_cm_amount").text(this._formatMoney(summary.cm_amount));
            this.$("#dg_cm_qty").text("QTY " + this._formatQty(summary.cm_qty));
            this.$("#dg_last_7_amount").text(this._formatMoney(summary.last_7_amount));
            this.$("#dg_last_7_qty").text(this._formatUsedDays(summary.used_three_days || []));
            this.$("#dg_next_7_amount").text(this._formatMoney(summary.next_7_estimate_amount));
            this.$("#dg_next_7_note").text(this._formatForecastDays(summary.forecast_three_days || []));
            this.$("#dg_last_days_badge").text((this.dashboardData.report_day_labels || []).join(" / "));
        },

        _renderCharts: function () {
            var chartData = this.dashboardData.charts || {};
            this._renderHorizontalBarChart("items", "#dg_item_chart", {
                labels: (chartData.top_items || {}).labels || [],
                datasets: [{
                    label: "30-Day Value",
                    backgroundColor: "#415f77",
                    data: (chartData.top_items || {}).values || [],
                    qtys: (chartData.top_items || {}).qtys || [],
                    amounts: (chartData.top_items || {}).amounts || [],
                }],
            }, true, function (elements) {
                var element = elements[0];
                var productId = ((chartData.top_items || {}).product_ids || [])[element._index];
                if (productId) {
                    this._openDrilldown({product_id: productId, scope: "last_30_days"});
                }
            }.bind(this));

            this._renderHorizontalBarChart("vendors", "#dg_vendor_chart", {
                labels: (chartData.top_vendors || {}).labels || [],
                datasets: [{
                    label: "30-Day Value",
                    backgroundColor: "#2f7a72",
                    data: (chartData.top_vendors || {}).values || [],
                    qtys: (chartData.top_vendors || {}).qtys || [],
                    amounts: (chartData.top_vendors || {}).amounts || [],
                }],
            }, true, function (elements) {
                var element = elements[0];
                var vendorName = ((chartData.top_vendors || {}).vendor_names || [])[element._index];
                if (vendorName) {
                    this._openDrilldown({vendor_name: vendorName, scope: "last_30_days"});
                }
            }.bind(this));
        },

        _renderTable: function () {
            this._applyManualInputsToRows();
            this.$("#dg_table_body").html(_.map(this.dashboardData.rows || [], this._renderTableRow, this).join("") || this._renderEmptyRow());

            var todayLabel = this.dashboardData.today_label || "Today";
            this.$("#dg_in_today").text("Qty In Today " + todayLabel);
            this.$("#dg_out_today").text("Qty Out Today " + todayLabel);
        },

        _renderMovementDashboard: function (mode) {
            var data = this.movementData[mode] || {};
            var summary = data.summary || {};
            var prefix = "#dg_movement_" + mode + "_";
            this.$(prefix + "title").text(data.title || (mode === "in" ? "Goods In Report" : "Goods Out Report"));
            this.$(prefix + "badge").text(data.report_date || "");
            this.$(prefix + "items").text(summary.item_count || 0);
            this.$(prefix + "total").text(this._formatMovementQty(summary.total_qty));
            this.$(prefix + "avg").text(this._formatMovementQty(summary.avg_qty));
            this._renderMovementTable(mode);
            this._renderMovementChart(mode);
        },

        _renderMovementTable: function (mode) {
            var data = this.movementData[mode] || {};
            var labels = data.day_labels || [];
            var header = "<th>Sr.</th><th>Item Code</th><th>Item Name</th><th class='dg_num'>Opening Qty</th>" + _.map(labels, function (label) {
                return "<th class='dg_num'>" + _.escape(label) + "</th>";
            }).join("") + "<th class='dg_num'>Closing Qty</th>";
            this.$("#dg_movement_" + mode + "_header").html(header);
            this.$("#dg_movement_" + mode + "_body").html(_.map(data.rows || [], function (row) {
                return this._renderMovementTableRow(mode, row);
            }, this).join("") || this._renderMovementEmptyRow(labels.length));
        },

        _renderMovementTableRow: function (mode, row) {
            var cells = _.map(row.day_qtys || [], function (qty, idx) {
                var dayNo = idx + 1;
                var value = qty ? this._formatMovementQty(qty) : "";
                return "<td class='dg_num'><button type='button' class='btn btn-link dg_table_link dg_movement_drill_cell' data-mode='" + mode + "' data-product-id='" + row.product_id + "' data-day-no='" + dayNo + "'>" + value + "</button></td>";
            }, this).join("");
            return "<tr>" +
                "<td>" + _.escape(row.sr_no || "") + "</td>" +
                "<td><button type='button' class='btn btn-link dg_table_link dg_movement_drill_item' data-mode='" + mode + "' data-product-id='" + row.product_id + "'>" + _.escape(row.item_code || "") + "</button></td>" +
                "<td><button type='button' class='btn btn-link dg_table_link dg_movement_drill_item' data-mode='" + mode + "' data-product-id='" + row.product_id + "'>" + _.escape(row.item_name || "") + "</button></td>" +
                "<td class='dg_num'>" + this._formatMovementQtyOrBlank(row.opening_qty) + "</td>" +
                cells +
                "<td class='dg_num'>" + this._formatMovementQty(row.closing_qty) + "</td>" +
                "</tr>";
        },

        _renderMovementEmptyRow: function (dayCount) {
            return "<tr><td colspan='" + (dayCount + 5) + "' class='dg_empty_state'>No data found.</td></tr>";
        },

        _renderMovementChart: function (mode) {
            var selector = "#dg_movement_" + mode + "_chart";
            if (!this.$(selector).is(":visible")) {
                return;
            }
            var data = this.movementData[mode] || {};
            var chart = data.chart || {};
            this._renderHorizontalBarChart("movement_" + mode, selector, {
                labels: chart.labels || [],
                datasets: [{
                    label: "Qty",
                    backgroundColor: mode === "in" ? "#2f7a72" : "#c96f3a",
                    data: chart.values || [],
                }],
            }, false, function (elements) {
                var productId = (chart.product_ids || [])[elements[0]._index];
                if (productId) {
                    this._openMovementDrilldown(mode, {product_id: productId});
                }
            }.bind(this));
        },

        _renderActiveMovementChart: function () {
            var mode = this.$(".dg_report_tab.active").data("mode");
            if (mode) {
                this._renderMovementChart(mode);
            }
        },

        _renderCombinedMovementDashboard: function () {
            var data = this.combinedMovementData || {};
            var summary = data.summary || {};
            this.$("#dg_combined_title").text(data.title || "Goods In/Out Report");
            this.$("#dg_combined_badge").text(data.report_date || "");
            this.$("#dg_combined_items").text(summary.item_count || 0);
            this.$("#dg_combined_total_in").text(this._formatMovementQty(summary.total_in_qty));
            this.$("#dg_combined_total_out").text(this._formatMovementQty(summary.total_out_qty));
            this.$("#dg_combined_closing").text(this._formatMovementQty(summary.closing_qty));
            this._renderCombinedMovementTable();
        },

        _renderCombinedMovementTable: function () {
            var data = this.combinedMovementData || {};
            var labels = data.day_labels || [];
            var dayHeader = "<th class='dg_combined_static' rowspan='2'>Sr.</th>" +
                "<th class='dg_combined_static' rowspan='2'>Item Code</th>" +
                "<th class='dg_combined_static' rowspan='2'>Item Name</th>" +
                _.map(labels, function (label, index) {
                    return "<th class='dg_num dg_day_group " + this._getCombinedDayClass(index) + "' colspan='3'>" + _.escape(label) + "</th>";
                }, this).join("");
            var metricHeader = _.map(labels, function (label, index) {
                var dayClass = this._getCombinedDayClass(index);
                return "<th class='dg_num " + dayClass + "'>In</th><th class='dg_num " + dayClass + "'>Out</th><th class='dg_num " + dayClass + "'>Closing</th>";
            }, this).join("");
            this.$("#dg_combined_header_days").html(dayHeader);
            this.$("#dg_combined_header_metrics").html(metricHeader);
            this.$("#dg_combined_body").html(_.map(data.rows || [], this._renderCombinedMovementRow, this).join("") || this._renderCombinedMovementEmptyRow(labels.length));
        },

        _getCombinedDayClass: function (index) {
            return index % 2 ? "dg_day_strip_even" : "dg_day_strip_odd";
        },

        _renderCombinedMovementRow: function (row) {
            var cells = _.map(row.day_lines || [], function (dayLine, index) {
                var dayClass = this._getCombinedDayClass(index);
                return "<td class='dg_num " + dayClass + "'>" + this._formatMovementQtyOrBlank(dayLine.in_qty) + "</td>" +
                    "<td class='dg_num " + dayClass + "'>" + this._formatMovementQtyOrBlank(dayLine.out_qty) + "</td>" +
                    "<td class='dg_num " + dayClass + "'>" + this._formatMovementQty(dayLine.closing_qty) + "</td>";
            }, this).join("");
            return "<tr>" +
                "<td>" + _.escape(row.sr_no || "") + "</td>" +
                "<td>" + _.escape(row.item_code || "") + "</td>" +
                "<td>" + _.escape(row.item_name || "") + "</td>" +
                cells +
                "</tr>";
        },

        _renderCombinedMovementEmptyRow: function (dayCount) {
            return "<tr><td colspan='" + ((dayCount * 3) + 3) + "' class='dg_empty_state'>No data found.</td></tr>";
        },

        _formatCombinedOpeningQty: function (dayLine) {
            var hasCalculationContext = dayLine.opening_qty || dayLine.in_qty || dayLine.out_qty || dayLine.closing_qty;
            return hasCalculationContext ? this._formatMovementQty(dayLine.opening_qty) : "";
        },

        _renderBarChart: function (name, selector, data, formatAsMoney, clickHandler) {
            this._destroyChart(name);
            this._renderChartInstance(name, selector, {
                type: "bar",
                data: data,
                options: this._getCartesianOptions(formatAsMoney, false, clickHandler),
            });
        },

        _saveInputs: function () {
            return this._rpc({
                model: "daily.goods.report",
                method: "save_goods_dashboard_inputs",
                args: [this._getFilters()],
            });
        },

        _renderHorizontalBarChart: function (name, selector, data, formatAsMoney, clickHandler) {
            this._destroyChart(name);
            this._renderChartInstance(name, selector, {
                type: "horizontalBar",
                data: data,
                options: this._getCartesianOptions(formatAsMoney, true, clickHandler),
            });
        },

        _renderChartInstance: function (name, selector, config) {
            var canvas = this.el.querySelector(selector);
            if (!canvas) {
                return;
            }
            this._clearChartMessage(canvas);
            if (typeof Chart === "undefined") {
                this._showChartMessage(canvas, "Chart library is not loaded.");
                return;
            }
            try {
                this.charts[name] = new Chart(canvas, config);
            } catch (error) {
                this._showChartMessage(canvas, "Unable to render chart.");
                window.console && console.error && console.error(error);
            }
        },

        _getCartesianOptions: function (formatAsMoney, horizontal, clickHandler) {
            var self = this;
            var axisOptions = horizontal ? {
                xAxes: [{
                    ticks: {
                        beginAtZero: true,
                        callback: function (value) {
                            return formatAsMoney ? self._formatMoney(value) : self._formatQty(value);
                        },
                    },
                }],
                yAxes: [{
                    gridLines: {
                        display: false,
                    },
                }],
            } : {
                xAxes: [{
                    gridLines: {
                        display: false,
                    },
                }],
                yAxes: [{
                    ticks: {
                        beginAtZero: true,
                        callback: function (value) {
                            return formatAsMoney ? self._formatMoney(value) : self._formatQty(value);
                        },
                    },
                }],
            };
            return {
                responsive: true,
                maintainAspectRatio: false,
                legend: {
                    position: "top",
                    labels: {boxWidth: 12},
                },
                tooltips: {
                    callbacks: {
                        label: function (tooltipItem, chartData) {
                            var dataset = chartData.datasets[tooltipItem.datasetIndex];
                            var value = horizontal ? tooltipItem.xLabel : tooltipItem.yLabel;
                            if (dataset.amounts && dataset.qtys) {
                                return dataset.label + ": " + self._formatMoney(dataset.amounts[tooltipItem.index]) + " | Qty: " + self._formatQty(dataset.qtys[tooltipItem.index]);
                            }
                            return dataset.label + ": " + (formatAsMoney ? self._formatMoney(value) : self._formatQty(value));
                        },
                    },
                },
                scales: axisOptions,
                onClick: function (event, elements) {
                    if (elements && elements.length && clickHandler) {
                        clickHandler(elements);
                    }
                },
            };
        },

        _destroyChart: function (name) {
            if (this.charts[name]) {
                this.charts[name].destroy();
                delete this.charts[name];
            }
        },

        _showChartMessage: function (canvas, message) {
            $(canvas).addClass("dg_chart_hidden");
            var $wrap = $(canvas).closest(".dg_chart_wrap");
            var $message = $wrap.find(".dg_chart_message");
            if (!$message.length) {
                $message = $("<div/>", {"class": "dg_chart_message"}).appendTo($wrap);
            }
            $message.text(message).show();
        },

        _clearChartMessage: function (canvas) {
            $(canvas).removeClass("dg_chart_hidden");
            $(canvas).closest(".dg_chart_wrap").find(".dg_chart_message").hide();
        },

        _renderEmptyRow: function () {
            return "<tr><td colspan='10' class='dg_empty_state'>No data found for the selected date.</td></tr>";
        },

        _renderTableRow: function (row) {
            var isTotal = row.is_total;
            var cssClass = isTotal ? "dg_total_row" : "";
            var button = isTotal ? "" : "<button type='button' class='btn btn-link dg_table_link dg_drill_product' data-product-id='" + row.product_id + "' data-scope='month'>Details</button>";
            var itemCode = isTotal ? "" : "<button type='button' class='btn btn-link dg_table_link dg_drill_product' data-product-id='" + row.product_id + "' data-scope='month'>" + _.escape(row.item_code || "") + "</button>";
            var itemName = isTotal ? _.escape(row.item_name || "") : "<button type='button' class='btn btn-link dg_table_link dg_drill_product' data-product-id='" + row.product_id + "' data-scope='month'>" + _.escape(row.item_name || "") + "</button>";
            var vendorName = isTotal ? _.escape(row.vendor_name || "") : "<button type='button' class='btn btn-link dg_table_link dg_drill_vendor' data-product-id='" + row.product_id + "' data-vendor-name='" + _.escape(row.vendor_full_name || row.vendor_name || "") + "' data-scope='month'>" + _.escape(row.vendor_name || "") + "</button>";
            var srNo = _.escape(row.sr_no || "");
            var openingValue = (row.has_opening_qty || row.opening_qty) ? row.opening_qty : "";
            var openingQty = isTotal
                ? this._formatCellQty(row.opening_qty)
                : "<input type='number' min='0' step='any' class='form-control dg_inline_input dg_opening_input dg_num' data-product-id='" + row.product_id + "' value='" + _.escape(openingValue) + "'/>";
            var inQtyToday = isTotal ? this._formatCellQty(row.in_qty_today) : "<button type='button' class='btn btn-link dg_table_link dg_drill_product dg_num' data-product-id='" + row.product_id + "' data-scope='today'>" + this._formatCellQty(row.in_qty_today) + "</button>";
            var consumed = isTotal
                ? this._formatCellQty(row.qty_consumed)
                : "<input type='number' min='0' step='any' class='form-control dg_inline_input dg_consumed_input dg_num' data-product-id='" + row.product_id + "' value='" + _.escape(row.has_qty_consumed ? row.qty_consumed : "") + "'/>";
            var closing = this._formatClosingQty(row.closing_qty, row.has_qty_consumed);
            var reqFor = isTotal
                ? _.escape(row.req_for || "")
                : "<input type='text' class='form-control dg_inline_input dg_req_for_input' data-product-id='" + row.product_id + "' value='" + _.escape(row.req_for || "") + "'/>";
            return "<tr class='" + cssClass + "'>" +
                "<td>" + srNo + "</td>" +
                "<td>" + itemCode + "</td>" +
                "<td>" + itemName + "</td>" +
                "<td>" + vendorName + "</td>" +
                "<td class='dg_num'>" + openingQty + "</td>" +
                "<td class='dg_num'>" + inQtyToday + "</td>" +
                "<td class='dg_num'>" + consumed + "</td>" +
                "<td class='dg_num'>" + closing + "</td>" +
                "<td>" + reqFor + "</td>" +
                "<td>" + button + "</td>" +
                "</tr>";
        },

        _formatQty: function (value) {
            return new Intl.NumberFormat("en-US", {
                minimumFractionDigits: 0,
                maximumFractionDigits: 0,
            }).format(Math.round(value || 0));
        },

        _formatMoney: function (value) {
            return new Intl.NumberFormat("en-US", {
                style: "currency",
                currency: "AED",
                minimumFractionDigits: 0,
                maximumFractionDigits: 0,
            }).format(value || 0);
        },

        _formatMovementQty: function (value) {
            return new Intl.NumberFormat("en-US", {
                minimumFractionDigits: 0,
                maximumFractionDigits: 2,
            }).format(value || 0);
        },

        _formatMovementQtyOrBlank: function (value) {
            return value ? this._formatMovementQty(value) : "";
        },

        _formatCellQty: function (value) {
            if (!value) {
                return "";
            }
            return this._formatQty(value);
        },

        _formatClosingQty: function (value, hasConsumption) {
            if (!hasConsumption) {
                return "";
            }
            return new Intl.NumberFormat("en-US", {
                minimumFractionDigits: 0,
                maximumFractionDigits: 2,
            }).format(value || 0);
        },

        _applyManualInputsToRows: function () {
            var totalOpening = 0;
            var totalConsumed = 0;
            var totalClosing = 0;
            var hasTotalConsumption = false;
            _.each(this.dashboardData.rows || [], function (row) {
                if (row.is_total) {
                    return;
                }
                var key = String(row.product_id || "");
                var opening = this.manualInputs.opening_map[key];
                var consumed = this.manualInputs.consumption_map[key];
                var reqFor = this.manualInputs.req_for_map[key];
                var hasOpeningOverride = Object.prototype.hasOwnProperty.call(this.manualInputs.opening_map, key);
                var hasConsumedOverride = Object.prototype.hasOwnProperty.call(this.manualInputs.consumption_map, key);
                var hasReqForOverride = Object.prototype.hasOwnProperty.call(this.manualInputs.req_for_map, key);
                if (opening !== undefined && opening !== null && opening !== "") {
                    row.opening_qty = parseFloat(opening) || 0;
                    row.has_opening_qty = true;
                } else if (hasOpeningOverride) {
                    row.opening_qty = 0;
                    row.has_opening_qty = false;
                }
                totalOpening += row.opening_qty || 0;
                if (consumed !== undefined && consumed !== null && consumed !== "") {
                    row.qty_consumed = parseFloat(consumed) || 0;
                    row.closing_qty = (row.opening_qty || 0) + (row.in_qty_today || 0) - row.qty_consumed;
                    row.has_qty_consumed = true;
                } else if (hasConsumedOverride) {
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
                if (hasReqForOverride) {
                    row.req_for = reqFor || "";
                }
            }, this);
            var totalRow = _.findWhere(this.dashboardData.rows || [], {is_total: true});
            if (totalRow) {
                totalRow.opening_qty = totalOpening;
                totalRow.qty_consumed = hasTotalConsumption ? totalConsumed : false;
                totalRow.closing_qty = hasTotalConsumption ? totalClosing : false;
                totalRow.has_qty_consumed = hasTotalConsumption;
                totalRow.req_for = "";
            }
        },

        _formatUsedDays: function (rows) {
            if (!rows.length) {
                return "";
            }
            return _.map(rows, function (row) {
                return row.label + ": " + this._formatQty(row.qty);
            }, this).join(" | ");
        },

        _formatForecastDays: function (rows) {
            if (!rows.length) {
                return "";
            }
            return _.map(rows, function (row) {
                return row.label + ": " + this._formatMoney(row.amount);
            }, this).join(" | ");
        },

        _openDrilldown: function (payload) {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "action_open_goods_dashboard_item",
                args: [this._getFilters(), payload || {}],
            }).then(function (action) {
                self.do_action(action);
            });
        },

        _openMovementDrilldown: function (mode, payload) {
            var self = this;
            return this._rpc({
                model: "daily.goods.report",
                method: "action_open_goods_movement_item",
                args: [mode, {report_date: this.$("#dg_report_date").val()}, payload || {}],
            }).then(function (action) {
                self.do_action(action);
            });
        },

        _onApply: function () {
            var self = this;
            return this._saveInputs().then(function () {
                return self._loadDashboardData();
            });
        },

        _onReset: function () {
            this.$("#dg_report_date").val(this.filterOptions.default_report_date || "");
            this.manualInputs = {
                opening_map: {},
                consumption_map: {},
                req_for_map: {},
            };
            this._loadDashboardData();
        },

        _onExportExcel: function () {
            var self = this;
            return this._saveInputs().then(function () {
                return self._rpc({
                    model: "daily.goods.report",
                    method: "action_export_dashboard_xlsx",
                    args: [self._getFilters()],
                });
            }).then(function (action) {
                self.do_action(action);
            });
        },

        _onExportPdf: function () {
            var self = this;
            return this._saveInputs().then(function () {
                return self._rpc({
                    model: "daily.goods.report",
                    method: "action_print_dashboard_pdf",
                    args: [self._getFilters()],
                });
            }).then(function (action) {
                self.do_action(action);
            });
        },

        _onProductDrilldown: function (ev) {
            this._openDrilldown({
                product_id: $(ev.currentTarget).data("product-id"),
                scope: $(ev.currentTarget).data("scope") || "month",
            });
        },

        _onVendorDrilldown: function (ev) {
            this._openDrilldown({
                product_id: $(ev.currentTarget).data("product-id"),
                vendor_name: $(ev.currentTarget).data("vendor-name"),
                scope: $(ev.currentTarget).data("scope") || "month",
            });
        },

        _onMovementTabShown: function (ev) {
            var self = this;
            var mode = $(ev.currentTarget).data("mode");
            window.setTimeout(function () {
                self._saveInputs().then(function () {
                    return self._loadMovementDashboard(mode);
                }).then(function () {
                    self._renderMovementChart(mode);
                });
            }, 0);
        },

        _onCombinedTabShown: function () {
            var self = this;
            window.setTimeout(function () {
                self._saveInputs().then(function () {
                    return self._loadCombinedMovementDashboard();
                });
            }, 0);
        },

        _onMovementItemDrilldown: function (ev) {
            this._openMovementDrilldown($(ev.currentTarget).data("mode"), {
                product_id: $(ev.currentTarget).data("product-id"),
            });
        },

        _onMovementCellDrilldown: function (ev) {
            this._openMovementDrilldown($(ev.currentTarget).data("mode"), {
                product_id: $(ev.currentTarget).data("product-id"),
                day_no: $(ev.currentTarget).data("day-no"),
            });
        },

        _onOpeningChanged: function (ev) {
            var productId = String($(ev.currentTarget).data("product-id") || "");
            this._setOpeningInput(productId, $(ev.currentTarget).val());
            this._renderTable();
            this._saveInputs();
        },

        _onOpeningInput: function (ev) {
            var productId = String($(ev.currentTarget).data("product-id") || "");
            this._setOpeningInput(productId, $(ev.currentTarget).val());
            this._debouncedSaveInputs();
        },

        _setOpeningInput: function (productId, value) {
            if (value === "") {
                this.manualInputs.opening_map[productId] = "";
            } else {
                this.manualInputs.opening_map[productId] = value;
            }
        },

        _onConsumptionChanged: function (ev) {
            var productId = String($(ev.currentTarget).data("product-id") || "");
            var value = $(ev.currentTarget).val();
            this._setConsumptionInput(productId, value);
            this._renderTable();
            this._saveInputs();
        },

        _onConsumptionInput: function (ev) {
            var productId = String($(ev.currentTarget).data("product-id") || "");
            this._setConsumptionInput(productId, $(ev.currentTarget).val());
            this._debouncedSaveInputs();
        },

        _setConsumptionInput: function (productId, value) {
            if (value === "") {
                this.manualInputs.consumption_map[productId] = "";
            } else {
                this.manualInputs.consumption_map[productId] = value;
            }
        },

        _onReqForChanged: function (ev) {
            var productId = String($(ev.currentTarget).data("product-id") || "");
            var value = $(ev.currentTarget).val();
            if (value === "") {
                delete this.manualInputs.req_for_map[productId];
            } else {
                this.manualInputs.req_for_map[productId] = value;
            }
            this._renderTable();
            this._saveInputs();
        },
    });

    core.action_registry.add("daily_goods_dashboard_tag", DailyGoodsDashboard);
    return DailyGoodsDashboard;
});
