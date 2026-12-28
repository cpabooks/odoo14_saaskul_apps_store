odoo.define('timesheet_management_saaskul.TimesheetView', function (require) {
    'use strict';

    /*
     * View type ts_sheet: timesheets by client project or by labour supplier.
     * Section (project or supplier) > employee > days of a month or week.
     * What is typed stays a draft in the browser until Save.
     */
    const AbstractController = require('web.AbstractController');
    const AbstractModel = require('web.AbstractModel');
    const AbstractRenderer = require('web.AbstractRenderer');
    const AbstractView = require('web.AbstractView');
    const core = require('web.core');
    const Dialog = require('web.Dialog');
    const dialogs = require('web.view_dialogs');
    const hours = require('timesheet_management_saaskul.hours');
    const viewRegistry = require('web.view_registry');
    const _t = core._t;
    const _lt = core._lt;
    const QWeb = core.qweb;

    const same = (a, b) => Math.abs(a - b) < 0.005;
    const sum = values => values.reduce((total, value) => total + value, 0);
    const toBlob = (base64, type) => {
        const bytes = atob(base64);
        return new Blob([Uint8Array.from(bytes, char => char.charCodeAt(0))], {type});
    };
    const saveFile = (blob, name) => {
        const url = URL.createObjectURL(blob);
        const link = $('<a/>', {href: url, download: name}).appendTo(document.body);
        link[0].click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
    };

    //----------------------------------------------------------------------
    // Model
    //----------------------------------------------------------------------
    const TimesheetModel = AbstractModel.extend({
        init() {
            this._super.apply(this, arguments);
            this.drafts = {};   // {'project|employee|date': {value, code, label}}
            this.added = [];    // rows of Add a line, not saved yet
            this.data = {sections: [], cols: []};
        },
        __get() {
            return this.data;
        },
        __load(params) {
            this.context = params.context || {};
            this.domain = params.domain || [];
            this.groupBy = params.groupedBy || [];
            this.mode = this.context.ts_mode === 'supplier' ? 'supplier' : 'client';
            this.anchor = moment().format('YYYY-MM-DD');
            this.span = 'month';
            this.projectFirst = false;
            return this._fetch();
        },
        __reload(handle, params) {
            if (params.domain) {
                this.domain = params.domain;
            }
            if (params.context) {
                this.context = params.context;
            }
            if (params.groupBy) {
                this.groupBy = params.groupBy;
            }
            ['anchor', 'span', 'projectFirst'].forEach(name => {
                if (name in params) {
                    this[name] = params[name];
                }
            });
            return this._fetch();
        },
        serverParams() {
            return {
                domain: this.domain,
                anchor: this.anchor,
                span: this.span,
                mode: this.mode,
                project_first: this.projectFirst,
                group_by: this.groupBy[0] || false,
            };
        },
        callServer(method, args, kwargs) {
            return this._rpc({
                model: 'account.analytic.line', method, args: args || [], kwargs: kwargs || {}, context: this.context,
            });
        },
        async _fetch() {
            const request = this.request = (this.request || 0) + 1;
            const data = await this.callServer('tsm_read', [], this.serverParams());
            // Months changed quickly: a late answer must not replace the last one
            if (request === this.request) {
                this.data = data;
                this._applyDrafts();
            }
        },
        dirty() {
            return Object.keys(this.drafts).length;
        },
        key(row, index) {
            return [row.project[0], row.id, this.data.cols[index].date].join('|');
        },
        // New data (other month, filter ...): put the unsaved hours back
        _applyDrafts() {
            if (this.data.can_edit) {
                this.added.forEach(row => this._insert(row));
            }
            if (this.dirty() && !this.data.grouped) {
                this.data.sections.forEach(section => section.rows.forEach(
                    row => row.cells.forEach((cell, index) => {
                        const draft = this.drafts[this.key(row, index)];
                        if (draft) {
                            cell.orig = {v: cell.v, l: cell.l};
                            Object.assign(cell, {v: draft.value, l: draft.label});
                        }
                    })));
            }
        },
        _insert(added) {
            let section = this.data.sections.find(s => s.id === added.project[0]);
            if (!section) {
                section = {id: added.project[0], name: added.project[1], rows: []};
                this.data.sections.push(section);
            }
            if (!section.rows.some(row => row.id === added.id)) {
                section.rows.push(Object.assign({}, added, {
                    added: true, cells: this.data.cols.map(() => ({v: 0, l: '', ro: false})),
                }));
            }
        },
        addRows(rows) {
            this.added = this.added.concat(rows);
            rows.forEach(row => this._insert(row));
        },
        // Row and its unsaved hours
        dropRow(projectId, employeeId) {
            const start = `${projectId}|${employeeId}|`;
            this.drafts = _.omit(this.drafts, (draft, key) => key.startsWith(start));
            this.added = this.added.filter(row => row.project[0] !== projectId || row.id !== employeeId);
            this.data.sections.forEach(section => {
                section.rows = section.rows.filter(row => row.project[0] !== projectId || row.id !== employeeId);
            });
        },
        setCell(section, rowIndex, colIndex, typed) {
            const row = this.data.sections[section].rows[rowIndex];
            const cell = row.cells[colIndex];
            const orig = cell.orig || {v: cell.v, l: cell.l};
            const key = this.key(row, colIndex);
            if (same(typed.value, orig.v) && typed.label === orig.l) {
                Object.assign(cell, orig);
                delete cell.orig;
                delete this.drafts[key];
            } else {
                Object.assign(cell, {v: typed.value, l: typed.label, orig});
                this.drafts[key] = typed;
            }
            return cell;
        },
        clearDrafts() {
            this.drafts = {};
            this.added = [];
        },
        changes() {
            return Object.keys(this.drafts).map(key => {
                const [projectId, employeeId, date] = key.split('|');
                return {
                    project_id: Number(projectId), employee_id: Number(employeeId), date,
                    hours: this.drafts[key].value, code: this.drafts[key].code,
                };
            });
        },
    });

    //----------------------------------------------------------------------
    // Renderer
    //----------------------------------------------------------------------
    const TimesheetRenderer = AbstractRenderer.extend({
        className: 'o_tsm_ts',
        events: {
            'click .o_tsm_all': '_onToggleAll',
            'click tr.o_tsm_project': '_onToggleSection',
            'click tr.o_tsm_supplier': '_onToggleSupplier',
            'click .o_tsm_excel, .o_tsm_print': '_onReport',
            'click .o_tsm_wa': '_onWhatsApp',
            'click td.o_tsm_c2': '_onEmployee',
            'click td.o_tsm_c3, td.o_tsm_c5': '_onLines',
            'click .o_tsm_add_link': '_onAddRow',
            'contextmenu tr.o_tsm_row > .o_tsm_lead': '_onContextMenu',
            'focus input.o_tsm_input': '_onFocus',
            'change input.o_tsm_input': '_onChange',
            'keydown input.o_tsm_input': '_onKeydown',
        },
        init() {
            this._super.apply(this, arguments);
            this.editing = false;
            this.open = {};       // {section id: bool}, else openAll
            this.openAll = false;
            this.closedSuppliers = {};
        },
        destroy() {
            this._closeMenu();
            return this._super.apply(this, arguments);
        },
        async _renderView() {
            const table = this.el.querySelector('.o_tsm_scroll');
            const scroll = table ? [table.scrollLeft, table.scrollTop] : [0, 0];
            this._closeMenu();
            this.$el.html(QWeb.render('timesheet_management_saaskul.Grid', {
                state: this.state, view: this, format: hours.format,
            }));
            const $scroll = this.$('.o_tsm_scroll');
            $scroll.scrollLeft(scroll[0]).scrollTop(scroll[1]);
        },
        // -- helpers of the template
        isOpen(section) {
            const open = this.open[section.id];
            return open === undefined ? this.openAll : open;
        },
        allOpen() {
            return !!this.state.sections.length && this.state.sections.every(section => this.isOpen(section));
        },
        dayTotals(rows) {
            return this.state.cols.map((col, index) => sum(rows.map(row => row.cells[index].v)));
        },
        total(rows) {
            return sum(rows.map(row => sum(row.cells.map(cell => cell.v))));
        },
        employees(rows) {
            return new Set(rows.map(row => row.id)).size;
        },
        allRows() {
            return [].concat(...this.state.sections.map(section => section.rows));
        },
        monthLabel() {
            const start = moment(this.state.start);
            const end = moment(this.state.end);
            return start.isSame(end, 'month') ? start.format('MMM YYYY') :
                `${start.format('MMM')} - ${end.format('MMM YYYY')}`;
        },
        employeeName(row) {
            // The Emp ID has its own column: do not repeat it in the name
            return row.code && row.name.startsWith(row.code + ' ') ?
                row.name.slice(row.code.length).replace(/^[\s-]+/, '') : row.name;
        },
        // Rows with their number; project wise, a supplier line before its employees
        lines(section) {
            if (!this.state.project_first) {
                return section.rows.map((row, index) => ({row, index, no: index + 1}));
            }
            const lines = [];
            let current, no;
            section.rows.forEach((row, index) => {
                const key = `${section.id}-${row.supplier[0]}`;
                if (key !== current) {
                    current = key;
                    no = 0;
                    lines.push({
                        supplier: row.supplier[1], key, open: !this.closedSuppliers[key],
                        rows: section.rows.filter(other => other.supplier[0] === row.supplier[0]),
                    });
                }
                no += 1;
                if (!this.closedSuppliers[key]) {
                    lines.push({row, index, no});
                }
            });
            return lines;
        },
        bar(value, values) {
            const max = Math.max(...values, 0);
            return max ? Math.round(value / max * 100) : 0;
        },
        cellText(cell) {
            return cell.v ? hours.format(cell.v) : cell.l;
        },
        // -- state
        setEditing(editing) {
            this.editing = editing;
        },
        toggleAll() {
            this.openAll = !this.allOpen();
            this.open = {};
            this.closedSuppliers = {};
            return this._render();
        },
        resetFold() {
            this.open = {};
            this.closedSuppliers = {};
        },
        openSection(id) {
            this.open[id] = true;
        },
        // Sums after a typed value, without drawing the inputs again
        updateTotals(sectionIndex, rowIndex) {
            const section = this.state.sections[sectionIndex];
            const fill = ($cells, values) => $cells.each((i, el) => {
                el.textContent = values[i] ? hours.format(values[i]) : '';
            });
            const $row = this.$(`tr.o_tsm_row[data-section=${sectionIndex}][data-row=${rowIndex}]`);
            fill($row.find('.o_tsm_total'), [this.total([section.rows[rowIndex]])]);
            const $section = this.$(`tr.o_tsm_project[data-section=${sectionIndex}]`);
            fill($section.find('.o_tsm_sumcell'), this.dayTotals(section.rows));
            fill($section.find('.o_tsm_total'), [this.total(section.rows)]);
            const rows = this.allRows();
            const totals = this.dayTotals(rows);
            fill(this.$('tfoot .o_tsm_bar_text'), totals);
            this.$('tfoot .o_tsm_bar').each((i, el) => {
                el.style.height = `${this.bar(totals[i], totals)}%`;
            });
            fill(this.$('tfoot .o_tsm_total'), [this.total(rows)]);
        },
        // -- events
        _row(ev) {
            const data = $(ev.currentTarget).closest('tr')[0].dataset;
            return this.state.sections[data.section].rows[data.row];
        },
        _onToggleAll() {
            this.toggleAll();
            this.trigger_up('tsm_changed');
        },
        _onToggleSection(ev) {
            const section = this.state.sections[ev.currentTarget.dataset.section];
            this.open[section.id] = !this.isOpen(section);
            this._render();
            this.trigger_up('tsm_changed');
        },
        _onToggleSupplier(ev) {
            const key = ev.currentTarget.dataset.key;
            this.closedSuppliers[key] = !this.closedSuppliers[key];
            this._render();
        },
        _onReport(ev) {
            ev.stopPropagation();
            const section = this.state.sections[$(ev.currentTarget).closest('tr')[0].dataset.section];
            this.trigger_up('tsm_report', {
                type: ev.currentTarget.classList.contains('o_tsm_excel') ? 'excel' : 'print', sectionId: section.id,
            });
        },
        _onWhatsApp(ev) {
            ev.stopPropagation();
            this.trigger_up('tsm_whatsapp', {row: this._row(ev)});
        },
        _onEmployee(ev) {
            this.trigger_up('tsm_employee', {row: this._row(ev)});
        },
        _onLines(ev) {
            this.trigger_up('tsm_lines', {row: this._row(ev)});
        },
        _onAddRow(ev) {
            ev.preventDefault();
            const section = this.state.sections[$(ev.currentTarget).closest('tr')[0].dataset.section];
            this.trigger_up('tsm_add_row', {section});
        },
        _onContextMenu(ev) {
            ev.preventDefault();
            this._closeMenu();
            const row = this._row(ev);
            const $menu = $('<div class="o_tsm_menu dropdown-menu show" role="menu"/>')
                .append($('<h6 class="dropdown-header"/>').text(row.name));
            const add = (icon, label, name) => $('<a href="#" class="dropdown-item" role="menuitem"/>')
                .append($('<i/>', {class: `fa fa-fw ${icon}`}), document.createTextNode(` ${label}`))
                .on('click', e => {
                    e.preventDefault();
                    this._closeMenu();
                    this.trigger_up(name, {row});
                })
                .appendTo($menu);
            if (this.state.can_open_employee) {
                add('fa-pencil', _t('Edit Employee'), 'tsm_employee');
            }
            add('fa-list', _t('Show TS'), 'tsm_lines');
            if (this.state.can_edit) {
                add('fa-trash-o', _t('Remove Employee'), 'tsm_remove');
            }
            $menu.appendTo(document.body).css({
                left: Math.min(ev.clientX, window.innerWidth - $menu.outerWidth() - 5),
                top: Math.min(ev.clientY, window.innerHeight - $menu.outerHeight() - 5),
            });
            this.$menu = $menu;
            this._menuListener = e => {
                if (e.type === 'keydown' ? e.key === 'Escape' : !$menu[0].contains(e.target)) {
                    this._closeMenu();
                }
            };
            ['mousedown', 'keydown', 'wheel'].forEach(
                name => document.addEventListener(name, this._menuListener, true));
        },
        _closeMenu() {
            if (this.$menu) {
                this.$menu.remove();
                this.$menu = null;
                ['mousedown', 'keydown', 'wheel'].forEach(
                    name => document.removeEventListener(name, this._menuListener, true));
            }
        },
        _onFocus(ev) {
            ev.currentTarget.select();
        },
        _onChange(ev) {
            const input = ev.currentTarget;
            const {section, row} = $(input).closest('tr')[0].dataset;
            let typed;
            try {
                typed = hours.parseCell(input.value);
            } catch (error) {
                input.classList.add('o_tsm_error');
                input.title = error.message;
                return;
            }
            input.classList.remove('o_tsm_error');
            input.title = '';
            this.trigger_up('tsm_cell', {
                section: Number(section), row: Number(row), col: Number(input.dataset.col), typed,
                done: cell => {
                    input.value = this.cellText(cell);
                    input.classList.toggle('o_tsm_status', !!cell.l && !cell.v);
                    input.parentNode.classList.toggle('o_tsm_changed', !!cell.orig);
                    this.updateTotals(Number(section), Number(row));
                },
            });
        },
        // Enter / arrows: cell below or above, like a spreadsheet
        _onKeydown(ev) {
            const step = {Enter: 1, ArrowDown: 1, ArrowUp: -1}[ev.key];
            if (!step) {
                return;
            }
            ev.preventDefault();
            ev.stopPropagation();
            const $inputs = this.$(`input.o_tsm_input[data-col=${ev.currentTarget.dataset.col}]`);
            const next = $inputs[$inputs.index(ev.currentTarget) + step];
            if (next) {
                next.focus();
            } else {
                ev.currentTarget.blur();
            }
        },
    });

    //----------------------------------------------------------------------
    // Controller
    //----------------------------------------------------------------------
    // Employee list of "Add a line", with a Create Employee button
    const AddEmployeeDialog = dialogs.SelectCreateDialog.extend({
        setup() {
            return this._super.apply(this, arguments).then(fragment => {
                $('<button type="button" class="btn btn-primary mr-2"/>').text(_t('Create Employee'))
                    .on('click', () => new dialogs.FormViewDialog(this, {
                        res_model: 'hr.employee',
                        title: _t('Create Employee'),
                        disable_multiple_selection: true,
                        on_saved: record => {
                            this.on_selected([{id: record.res_id}]);
                            this.close();
                        },
                    }).open())
                    .prependTo($(fragment).find('.o_cp_bottom_left'));
                return fragment;
            });
        },
    });

    const TimesheetController = AbstractController.extend({
        custom_events: _.extend({}, AbstractController.prototype.custom_events, {
            tsm_changed: '_updateToolbar',
            tsm_cell: '_onCell',
            tsm_report: '_onReport',
            tsm_whatsapp: '_onWhatsApp',
            tsm_employee: '_onEmployee',
            tsm_lines: '_onLines',
            tsm_add_row: '_onAddRow',
            tsm_remove: '_onRemove',
        }),
        renderButtons($node) {
            this.$buttons = $(QWeb.render('timesheet_management_saaskul.Buttons', {
                months: _.range(1, 13).map(month => [month, `${month} ${moment({year: 2000, month: month - 1}).format('MMM')}`]),
            }));
            const on = (cls, handler) => this.$buttons.on('click', cls, handler.bind(this));
            on('.o_tsm_edit', () => this._setEditing(true));
            on('.o_tsm_save', this._onSave);
            on('.o_tsm_discard', this._onDiscard);
            on('.o_tsm_expand', () => this.renderer.toggleAll().then(() => this._updateToolbar()));
            on('.o_tsm_excel_all', () => this._onReport({data: {type: 'excel', sectionId: false}}));
            on('.o_tsm_add_line', this._onAddLine);
            on('.o_tsm_prev', () => this._move(-1));
            on('.o_tsm_next', () => this._move(1));
            on('.o_tsm_today', () => this._go({anchor: moment().format('YYYY-MM-DD')}));
            on('.o_tsm_span', ev => this._go({span: ev.currentTarget.dataset.span}));
            on('.o_tsm_project_wise', this._onProjectWise);
            this.$buttons.on('change', 'select', () => this._go({
                span: 'month',
                anchor: moment({
                    year: Number(this.$buttons.find('.o_tsm_year_select').val()),
                    month: Number(this.$buttons.find('.o_tsm_month_select').val()) - 1,
                }).format('YYYY-MM-DD'),
            }));
            this._updateToolbar();
            if ($node) {
                this.$buttons.appendTo($node);
            }
        },
        updateButtons() {
            this._super.apply(this, arguments);
            this._updateToolbar();
        },
        _updateToolbar() {
            if (!this.$buttons || !this.$buttons.length) {
                return;
            }
            const {data, span, mode, projectFirst} = this.model;
            const editing = this.renderer.editing;
            const canEdit = !!data.can_edit && this.activeActions.edit;
            const show = (cls, visible) => this.$buttons.find(cls).toggleClass('d-none', !visible);
            const count = this.model.dirty();
            show('.o_tsm_edit', canEdit && !editing);
            // A Group By is read only; what was typed comes back without it
            show('.o_tsm_save, .o_tsm_discard', editing && canEdit);
            show('.o_tsm_add_line', canEdit && !editing);
            show('.o_tsm_excel_all', !data.grouped);
            show('.o_tsm_project_wise', mode === 'supplier' && !data.grouped);
            this.$buttons.find('.o_tsm_save').text(count ? `${_t('Save')} (${count})` : _t('Save'));
            this.$buttons.find('.o_tsm_expand').text(this.renderer.allOpen() ? _t('Fold') : _t('Expand'));
            this.$buttons.find('.o_tsm_project_wise').text(
                projectFirst ? _t('Show Supplier Wise') : _t('Show Project Wise'));
            this.$buttons.find('.o_tsm_span').each((i, el) => {
                el.classList.toggle('active', el.dataset.span === span);
            });
            const shown = moment(this.model.anchor);
            this.$buttons.find('.o_tsm_month_select').val(shown.month() + 1);
            const now = moment().year();
            const years = _.range(Math.min(now - 4, shown.year()), Math.max(now + 1, shown.year()) + 1).reverse();
            this.$buttons.find('.o_tsm_year_select').empty().append(
                years.map(year => $('<option/>', {value: year, text: year}))).val(shown.year());
        },
        _notify(type, message) {
            // The message is shown as HTML: names must be escaped
            this.displayNotification({type, message: _.escape(message)});
        },
        _go(params) {
            return this.reload(params);
        },
        _move(step) {
            return this._go({anchor: moment(this.model.anchor).startOf(this.model.span === 'month' ? 'month' : 'day')
                .add(step, this.model.span).format('YYYY-MM-DD')});
        },
        _onProjectWise() {
            this.renderer.resetFold();
            return this._go({projectFirst: !this.model.projectFirst});
        },
        //------------------------------------------------------------------
        // Edit / Save / Discard
        //------------------------------------------------------------------
        async _setEditing(editing) {
            this.renderer.setEditing(editing);
            await this.renderer._render();
            this._updateToolbar();
        },
        _onCell(ev) {
            const {section, row, col, typed, done} = ev.data;
            done(this.model.setCell(section, row, col, typed));
            this._updateToolbar();
        },
        _onDiscard() {
            this.model.clearDrafts();
            this.renderer.setEditing(false);
            return this.reload();
        },
        async _onSave() {
            if (document.activeElement && this.el.contains(document.activeElement)) {
                document.activeElement.blur();
            }
            const red = this.el.querySelector('.o_tsm_error');
            if (red) {
                red.scrollIntoView({block: 'center', inline: 'center'});
                return this._notify('danger', _t(
                    'This red cell is not correct. Write the hours like 10:45 or 10.75, or a letter: A, M, H, J, R, OFF.'));
            }
            const changes = this.model.changes();
            if (!changes.length) {
                return this._onDiscard();
            }
            const $buttons = this.$buttons.find('.o_tsm_save, .o_tsm_discard').prop('disabled', true);
            try {
                await this.model.callServer('tsm_save', [changes]);
                this.model.clearDrafts();
                this.renderer.setEditing(false);
                await this.reload();
            } finally {
                $buttons.prop('disabled', false);
            }
        },
        // The web client asks to discard at each change of the URL: another month
        // with unsaved hours must not do that.
        _pushState() {
            if (!this.model.dirty()) {
                this._super.apply(this, arguments);
            }
        },
        // Leaving the page with unsaved hours: ask first
        discardChanges() {
            if (!this.model.dirty()) {
                return Promise.resolve();
            }
            return new Promise((resolve, reject) => {
                const dialog = Dialog.confirm(this, _t('The hours you typed are not saved. Leave without saving?'), {
                    confirm_callback: () => {
                        this.model.clearDrafts();
                        resolve();
                    },
                    cancel_callback: () => reject(),
                });
                dialog.on('closed', this, () => reject());
            });
        },
        //------------------------------------------------------------------
        // Employees and lines
        //------------------------------------------------------------------
        _onEmployee(ev) {
            if (!this.model.data.can_open_employee) {
                return this._onLines(ev);
            }
            new dialogs.FormViewDialog(this, {
                res_model: 'hr.employee',
                res_id: ev.data.row.id,
                title: _t('Edit Employee'),
                on_saved: () => this.reload(),
            }).open();
        },
        async _onLines(ev) {
            const {row} = ev.data;
            const {start, end} = this.model.data;
            this.do_action(await this.model.callServer('tsm_open_lines',
                [row.id, row.project[0], start, end, this.model.mode === 'supplier']));
        },
        // Toolbar: one line, also for a project that is not in the list yet
        async _onAddLine() {
            const today = moment();
            const {start, end} = this.model.data;
            const day = today.isBetween(start, end, 'day', '[]') ? today : moment(start);
            const viewId = await this._rpc({
                model: 'ir.model.data', method: 'xmlid_to_res_id',
                args: ['timesheet_management_saaskul.timesheet_add_line_form'],
            });
            new dialogs.FormViewDialog(this, {
                res_model: 'account.analytic.line',
                view_id: viewId,
                title: _t('Add a line'),
                context: {default_date: day.format('YYYY-MM-DD'), default_employee_id: false},
                disable_multiple_selection: true,
                on_saved: record => {
                    const project = record.data.project_id;
                    if (project && project.res_id) {
                        this.renderer.openSection(project.res_id);
                    }
                    this.reload();
                },
            }).open();
        },
        // Edit mode, "Add a line" under a project: empty rows to type in
        _onAddRow(ev) {
            const {section} = ev.data;
            new AddEmployeeDialog(this, {
                res_model: 'hr.employee',
                title: `${_t('Add employees')}: ${section.name}`,
                no_create: true,
                on_selected: async records => {
                    const here = new Set(section.rows.map(row => row.id));
                    const rows = await this.model.callServer('tsm_new_rows', [section.id, records.map(r => r.id)]);
                    const names = rows.filter(row => here.has(row.id)).map(row => row.name);
                    if (names.length) {
                        this._notify('warning', `${_t('Already in this project')}: ${names.join(', ')}`);
                    }
                    this.model.addRows(rows.filter(row => !here.has(row.id)));
                    this.renderer.openSection(section.id);
                    await this.renderer._render();
                    this._updateToolbar();
                },
            }).open();
        },
        // No time in the month: removed at once. Else the time is shown and the
        // user has to tick a box first.
        async _onRemove(ev) {
            const {row} = ev.data;
            if (row.added) {
                this.model.dropRow(row.project[0], row.id);
                await this.renderer._render();
                return this._updateToolbar();
            }
            const remove = async deleteTime => {
                const info = await this.model.callServer('tsm_remove_employee',
                    [row.id, row.project[0], this.model.data.start, deleteTime]);
                if (info.removed) {
                    this.model.dropRow(row.project[0], row.id);
                    this._notify('success', `${row.name}: ${_t('removed from')} ${row.project[1]}, ${info.month}`);
                    await this.reload();
                }
                return info;
            };
            const info = await remove(false);
            if (info.removed) {
                return;
            }
            const $content = $(QWeb.render('timesheet_management_saaskul.Remove', {row, info, format: hours.format}));
            const $check = $content.find('input');
            const dialog = new Dialog(this, {
                title: _t('Remove Employee'),
                size: 'medium',
                $content,
                buttons: [
                    {text: _t('Remove Employee'), classes: 'btn-danger o_tsm_remove', click: () => {
                        if ($check.prop('checked')) {
                            dialog.close();
                            return remove(true);
                        }
                    }},
                    {text: _t('Keep'), classes: 'btn-secondary', close: true},
                ],
            });
            const update = () => dialog.$footer.find('.o_tsm_remove').prop('disabled', !$check.prop('checked'));
            $check.on('change', update);
            dialog.opened().then(update);
            dialog.open();
        },
        //------------------------------------------------------------------
        // Excel, Print, WhatsApp: the saved hours of the screen
        //------------------------------------------------------------------
        _unsaved() {
            if (this.model.dirty()) {
                this._notify('warning', _t('Save or discard the typed hours first.'));
                return true;
            }
            return false;
        },
        async _onReport(ev) {
            if (this._unsaved()) {
                return;
            }
            const {type, sectionId} = ev.data;
            const args = [this.model.serverParams(), sectionId];
            if (type === 'excel') {
                const file = await this.model.callServer('tsm_excel', args);
                return saveFile(toBlob(file.data,
                    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'), file.filename);
            }
            const html = await this.model.callServer('tsm_print', args);
            $('.o_tsm_print_frame').remove();
            const $frame = $('<iframe class="o_tsm_print_frame"/>')
                .css({position: 'fixed', width: 0, height: 0, border: 0, right: 0, bottom: 0});
            $frame.on('load', () => {
                $frame[0].contentWindow.focus();
                $frame[0].contentWindow.print();
            });
            $frame.attr('srcdoc', html).appendTo(document.body);
        },
        async _onWhatsApp(ev) {
            if (this._unsaved()) {
                return;
            }
            const {row} = ev.data;
            const data = await this.model.callServer('tsm_whatsapp', [this.model.serverParams(), row.project[0], row.id]);
            const blob = toBlob(data.image.split(',')[1], 'image/png');
            const $content = $(QWeb.render('timesheet_management_saaskul.WhatsApp', {data, row}));
            const $phone = $content.find('input');
            const copy = async () => {
                try {
                    await navigator.clipboard.write([new ClipboardItem({'image/png': blob})]);
                    this._notify('success', _t('Image copied. Open the WhatsApp chat and press Ctrl+V.'));
                } catch (error) {
                    saveFile(blob, `${row.name} ${data.month}.png`);
                    this._notify('warning', _t(
                        'The browser did not allow copying. The image is in Downloads: attach it in WhatsApp.'));
                }
            };
            const dialog = new Dialog(this, {
                title: `WhatsApp: ${row.name}, ${data.month}`,
                size: 'medium',
                $content,
                buttons: [
                    {text: _t('Copy Image'), classes: 'btn-primary', click: copy},
                    {text: _t('Send WhatsApp'), classes: 'btn-success', click: async () => {
                        const digits = $phone.val().replace(/\D/g, '');
                        if (!digits) {
                            return $phone.addClass('is-invalid').focus();
                        }
                        await copy();
                        await this.model.callServer('tsm_save_whatsapp', [row.id, $phone.val()]);
                        const $frame = $('<iframe/>', {src: `whatsapp://send?phone=${digits}`}).hide()
                            .appendTo(document.body);
                        setTimeout(() => $frame.remove(), 2500);
                        dialog.close();
                    }},
                    {text: _t('Cancel'), close: true},
                ],
            });
            dialog.open();
        },
    });

    //----------------------------------------------------------------------
    // View
    //----------------------------------------------------------------------
    const TimesheetView = AbstractView.extend({
        display_name: _lt('Timesheet'),
        icon: 'fa-th',
        viewType: 'ts_sheet',
        config: _.extend({}, AbstractView.prototype.config, {
            Model: TimesheetModel,
            Renderer: TimesheetRenderer,
            Controller: TimesheetController,
        }),
        searchMenuTypes: ['filter', 'groupBy', 'favorite'],
    });
    viewRegistry.add('ts_sheet', TimesheetView);

    return TimesheetView;
});
