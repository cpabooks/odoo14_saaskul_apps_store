/** @odoo-module **/
/* Rent Contracts list: "Show Location Wise Clubbed" toggle and "Expenses & Prepaid" (Odoo 19, js_class). */

import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ListController } from "@web/views/list/list_controller";
import { _t } from "@web/core/l10n/translation";

export class RentContractListController extends ListController {
    get rentLocationGrouped() {
        return (this.env.searchModel.groupBy || []).includes("property_location_id");
    }

    get rentClubLabel() {
        return this.rentLocationGrouped ? _t("Exit Location Clubbed") : _t("Show Location Wise Clubbed");
    }

    onRentLocationClub() {
        const searchModel = this.env.searchModel;
        const item = searchModel.getSearchItems((i) => i.type === "groupBy" && i.fieldName === "property_location_id")[0];
        if (item) {
            searchModel.toggleSearchItem(item.id);
        }
    }

    onRentExpensePrepaid() {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: _t("Expenses & Prepaid"),
            res_model: "rent.expense.prepaid.wizard",
            views: [[false, "form"]],
            target: "new",
            context: { default_year: String(new Date().getFullYear()) },
        });
    }
}

registry.category("views").add("rent_contract_list", {
    ...listView,
    Controller: RentContractListController,
    buttonTemplate: "daily_reports_saaskul.RentContractListButtons",
});
