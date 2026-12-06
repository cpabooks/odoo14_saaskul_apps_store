odoo.define("daily_reports_saaskul.rent_contract_list_buttons", function (require) {
    "use strict";

    var ListController = require("web.ListController");
    var core = require("web.core");
    var _t = core._t;

    ListController.include({
        renderButtons: function () {
            this._super.apply(this, arguments);
            if (this.modelName !== "rent.contract" || !this.$buttons) {
                return;
            }
            if (!this.$buttons.find(".o_rent_location_club").length) {
                var $club = $("<button/>", {
                    type: "button",
                    class: "btn btn-secondary o_rent_location_club",
                });
                $club.on("click", this._onRentLocationClub.bind(this));
                var $create = this.$buttons.find(".o_list_button_add");
                if ($create.length) {
                    $create.after($club);
                } else {
                    this.$buttons.prepend($club);
                }
                this._syncRentLocationClubButton();
            }
            if (!this.$buttons.find(".o_rent_expense_prepaid").length) {
                var $btn = $("<button/>", {
                    type: "button",
                    class: "btn btn-secondary o_rent_expense_prepaid",
                    text: _t("Expenses & Prepaid"),
                });
                $btn.on("click", this._onRentExpensePrepaid.bind(this));
                var $after = this.$buttons.find(".o_rent_location_club");
                if ($after.length) {
                    $after.after($btn);
                } else {
                    var $create2 = this.$buttons.find(".o_list_button_add");
                    if ($create2.length) {
                        $create2.after($btn);
                    } else {
                        this.$buttons.prepend($btn);
                    }
                }
            }
        },
        _rentLocationGrouped: function () {
            var groupedBy = [];
            if (this.renderer && this.renderer.state) {
                groupedBy = this.renderer.state.groupedBy || [];
            }
            return groupedBy.indexOf("property_location_id") !== -1;
        },
        _syncRentLocationClubButton: function () {
            if (!this.$buttons) {
                return;
            }
            var $club = this.$buttons.find(".o_rent_location_club");
            if (!$club.length) {
                return;
            }
            $club.text(
                this._rentLocationGrouped()
                    ? _t("Exit Location Clubbed")
                    : _t("Show Location Wise Clubbed")
            );
        },
        _onRentLocationClub: function (ev) {
            ev.preventDefault();
            var grouped = this._rentLocationGrouped();
            var self = this;
            this.update({
                groupBy: grouped ? [] : ["property_location_id"],
            }).then(function () {
                self._syncRentLocationClubButton();
            });
        },
        _onRentExpensePrepaid: function (ev) {
            ev.preventDefault();
            this.do_action({
                type: "ir.actions.act_window",
                name: _t("Expenses & Prepaid"),
                res_model: "rent.expense.prepaid.wizard",
                views: [[false, "form"]],
                target: "new",
                context: {default_year: "2025"},
            });
        },
    });
});
