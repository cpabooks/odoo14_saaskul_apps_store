odoo.define('crm_enquiry_saaskul.copy', function (require) {
'use strict';

const Widget = require('web.Widget');
const registry = require('web.widget_registry');

/** Copy Image (WhatsApp) or Copy Email (formatted text), ready to paste. */
const EnquiryCopy = Widget.extend({
    template: 'crm_enquiry_saaskul.Copy',
    xmlDependencies: ['/crm_enquiry_saaskul/static/src/xml/crm_dashboard.xml'],
    events: {click: '_onCopy'},

    init: function (parent, record, node) {
        this._super.apply(this, arguments);
        this.record = record;
        this.mode = node.attrs.mode;
    },
    updateState: function (record) {
        this.record = record;
    },
    _items: function () {
        if (this.mode === 'image') {
            const img = this.el.closest('.o_form_view').querySelector('.o_enq_image img');
            const png = fetch(img.src).then(response => response.blob()).then(blob => new Blob([blob], {type: 'image/png'}));
            return {'image/png': png};
        }
        const html = String(this.record.data.body_html || '');
        const plain = new DOMParser().parseFromString(html, 'text/html').body.textContent;
        return {
            'text/html': new Blob([html], {type: 'text/html'}),
            'text/plain': new Blob([plain], {type: 'text/plain'}),
        };
    },
    _onCopy: async function (ev) {
        ev.preventDefault();
        try {
            await navigator.clipboard.write([new ClipboardItem(this._items())]);
            this.displayNotification({message: 'Copied. Paste it with Ctrl+V.', type: 'success'});
        } catch (error) {
            this.displayNotification({message: 'Could not copy: ' + (error.message || error), type: 'danger'});
        }
    },
});

registry.add('enquiry_copy', EnquiryCopy);
return EnquiryCopy;
});
