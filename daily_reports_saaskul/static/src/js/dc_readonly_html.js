/** @odoo-module **/
/* Read-only HTML preview for the Daily Control Report and Rent Prepaid wizards (Odoo 19). */

import { Component, markup } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

function decodeHtmlMarkup(value) {
    value = String(value || "");
    if (value.includes("<div") || value.includes("<table") || value.includes("<style") || !value.includes("&lt;")) {
        return value;
    }
    const textarea = document.createElement("textarea");
    textarea.innerHTML = value;
    return textarea.value;
}

export class DcReadonlyHtmlField extends Component {
    static template = "daily_reports_saaskul.DcReadonlyHtmlField";
    static props = { ...standardFieldProps };

    get html() {
        return markup(decodeHtmlMarkup(this.props.record.data[this.props.name]));
    }
}

registry.category("fields").add("dc_readonly_html", {
    component: DcReadonlyHtmlField,
    supportedTypes: ["html", "char", "text"],
});
