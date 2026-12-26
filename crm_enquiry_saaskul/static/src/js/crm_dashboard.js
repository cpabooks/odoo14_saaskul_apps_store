odoo.define('crm_enquiry_saaskul.dashboard', function (require) {
'use strict';
/* Enquiry Dashboard: every number opens the enquiries behind it. */

const AbstractAction = require('web.AbstractAction');
const core = require('web.core');
const Dialog = require('web.Dialog');
const session = require('web.session');

const XMLID = 'crm_enquiry_saaskul.';

const EnquiryDashboard = AbstractAction.extend({
    hasControlPanel: false,
    contentTemplate: false,
    events: {
        'change .o_enq_unit': '_onUnit',
        'click .o_enq_period': '_onPeriod',
        'click .o_enq_open': '_onOpen',
        'keydown tr[tabindex]': '_onKey',
        'click .o_enq_lead': '_onLead',
        'click .o_enq_go': '_onGo',
        'click .o_enq_call': '_onCall',
    },

    init: function () {
        this._super.apply(this, arguments);
        this.periods = [['all', 'All'], ['month', 'This Month'], ['quarter', 'This Quarter'], ['year', 'This Year']];
        this.blocks = [
            ['by_unit', 'Business Units', 'Business unit'],
            ['by_sales', 'Sales Persons', 'Sales'],
            ['by_sheet', 'Enquiry Sheets', 'Sheet'],
        ];
        this.period = 'all';
        this.unit = false;
    },
    willStart: function () {
        return Promise.all([this._super.apply(this, arguments), this._load()]);
    },
    start: function () {
        return this._super.apply(this, arguments).then(() => this._draw());
    },
    on_attach_callback: function () {
        this._super.apply(this, arguments);
        if (this.drawn) {
            this._refresh();
        }
        this.drawn = true;
    },

    _load: function () {
        return this._rpc({
            model: 'enquiry.dashboard',
            method: 'get_data',
            args: [this.period, this.unit],
            context: session.user_context,
        }).then(data => {
            this.data = data;
        });
    },
    _draw: function () {
        this.$('.o_content').html(core.qweb.render('crm_enquiry_saaskul.Dashboard', {widget: this, data: this.data}));
    },
    _refresh: function () {
        return this._load().then(() => this._draw());
    },
    amount: function (entry) {
        const value = entry.value;
        const short = value >= 1e6 ? (value / 1e6).toFixed(2) + ' M' :
            value >= 1e3 ? (value / 1e3).toFixed(1) + ' K' : value.toFixed(0);
        return entry.currency + ' ' + short;
    },
    share: function (rows, row, least) {
        const top = Math.max(...rows.map(r => r.count), 1);
        return Math.max(row.count / top * 100, row.count ? 2 : least);
    },

    _onUnit: function (ev) {
        this.unit = parseInt(ev.target.value) || false;
        this._refresh();
    },
    _onPeriod: function (ev) {
        this.period = ev.currentTarget.dataset.period;
        this._refresh();
    },
    _onKey: function (ev) {
        if (ev.key === 'Enter') {
            ev.currentTarget.click();
        }
    },
    /** The list with the same filter as the number that was clicked. */
    _onOpen: function (ev) {
        ev.stopPropagation();
        const title = ev.currentTarget.dataset.title;
        const domain = JSON.parse(ev.currentTarget.dataset.domain);
        this._rpc({route: '/web/action/load', params: {action_id: XMLID + 'action_enquiry_all'}}).then(action => {
            this.do_action(Object.assign({}, action, {name: title, display_name: title, domain: domain, context: {}}));
        });
    },
    _onLead: function (ev) {
        const id = parseInt(ev.currentTarget.dataset.id);
        this._rpc({route: '/web/action/load', params: {action_id: XMLID + 'action_enquiry_all'}}).then(action => {
            const form = action.views.find(view => view[1] === 'form');
            this.do_action({type: 'ir.actions.act_window', res_model: 'crm.lead', res_id: id, views: [form]});
        });
    },
    _onGo: function (ev) {
        this.do_action(XMLID + ev.currentTarget.dataset.action);
    },
    _onCall: function (ev) {
        const {method, confirm} = ev.currentTarget.dataset;
        const run = () => this._rpc({
            model: 'crm.lead', method: method, args: [[]], context: session.user_context,
        }).then(action => this.do_action(action));
        if (confirm) {
            Dialog.confirm(this, confirm, {confirm_callback: run});
        } else {
            run();
        }
    },
});

core.action_registry.add('crm_enquiry_saaskul.dashboard', EnquiryDashboard);
return EnquiryDashboard;
});
