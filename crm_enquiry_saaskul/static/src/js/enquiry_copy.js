import { Component, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** Copy Image (WhatsApp) or Copy Email (formatted text), ready to paste. */
export class EnquiryCopy extends Component {
    static template = xml`
        <button type="button" class="btn btn-secondary o_enq_copy" t-on-click="copy">
            <i class="fa fa-clone me-1"/><t t-if="props.mode === 'image'">Copy Image</t><t t-else="">Copy Email</t>
        </button>`;
    static props = { ...standardWidgetProps, mode: { type: String } };

    setup() {
        this.notification = useService("notification");
    }

    _items(button) {
        if (this.props.mode === "image") {
            const img = button.closest(".modal").querySelector(".o_enq_image img");
            const png = fetch(img.src)
                .then((response) => response.blob())
                .then((blob) => new Blob([blob], { type: "image/png" }));
            return { "image/png": png };
        }
        const html = String(this.props.record.data.body_html || "");
        const plain = new DOMParser().parseFromString(html, "text/html").body.textContent;
        return {
            "text/html": new Blob([html], { type: "text/html" }),
            "text/plain": new Blob([plain], { type: "text/plain" }),
        };
    }

    async copy(ev) {
        try {
            await navigator.clipboard.write([new ClipboardItem(this._items(ev.target))]);
            this.notification.add("Copied. Paste it with Ctrl+V.", { type: "success" });
        } catch (error) {
            this.notification.add(`Could not copy: ${error.message || error}`, { type: "danger" });
        }
    }
}

registry.category("view_widgets").add("enquiry_copy", {
    component: EnquiryCopy,
    extractProps: ({ attrs }) => ({ mode: attrs.mode }),
});
