import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { useSetupAction } from "@web/search/action_hook";
import { standardViewProps } from "@web/views/standard_view_props";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { Component, onWillStart, onWillUpdateProps, useExternalListener, useRef, useState } from "@odoo/owl";
import { format, parseCell } from "@timesheet_management_saaskul/js/timesheet_hours";

const { DateTime } = luxon;
const ISO = "yyyy-MM-dd";
const MODEL = "account.analytic.line";
const same = (a, b) => Math.abs(a - b) < 0.005;
const sum = (values) => values.reduce((total, value) => total + value, 0);

function toBlob(base64, type) {
    const bytes = atob(base64);
    return new Blob([Uint8Array.from(bytes, (char) => char.charCodeAt(0))], { type });
}

function saveFile(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    Object.assign(link, { href: url, download: name });
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export class RemoveEmployeeDialog extends Component {
    static template = "timesheet_management_saaskul.Remove";
    static components = { Dialog };
    static props = { close: Function, row: Object, info: Object, confirm: Function };
    setup() {
        this.state = useState({ checked: false });
        this.format = format;
    }
    async remove() {
        this.props.close();
        await this.props.confirm();
    }
}

export class WhatsAppDialog extends Component {
    static template = "timesheet_management_saaskul.WhatsApp";
    static components = { Dialog };
    static props = { close: Function, row: Object, data: Object, savePhone: Function };
    setup() {
        this.notification = useService("notification");
        this.state = useState({ phone: this.props.data.phone, invalid: false });
        this.blob = toBlob(this.props.data.image.split(",")[1], "image/png");
    }
    async copy() {
        try {
            await navigator.clipboard.write([new ClipboardItem({ "image/png": this.blob })]);
            this.notification.add(_t("Image copied. Open the WhatsApp chat and press Ctrl+V."), { type: "success" });
        } catch {
            saveFile(this.blob, `${this.props.row.name} ${this.props.data.month}.png`);
            this.notification.add(
                _t("The browser did not allow copying. The image is in Downloads: attach it in WhatsApp."),
                { type: "warning" }
            );
        }
    }
    async send() {
        const digits = (this.state.phone || "").replace(/\D/g, "");
        if (!digits) {
            this.state.invalid = true;
            return;
        }
        await this.copy();
        await this.props.savePhone(this.state.phone);
        const frame = document.createElement("iframe");
        frame.style.display = "none";
        frame.src = `whatsapp://send?phone=${digits}`;
        document.body.appendChild(frame);
        setTimeout(() => frame.remove(), 2500);
        this.props.close();
    }
}

/**
 * View type ts_sheet: section (project or supplier) > employee > days of a month
 * or week. What is typed stays a draft in the browser until Save.
 */
export class TimesheetSheetController extends Component {
    static template = "timesheet_management_saaskul.View";
    static components = { Layout, SearchBar, CogMenu };
    static props = { ...standardViewProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.root = useRef("root");
        this.searchBarToggler = useSearchBarToggler();
        this.format = format;
        this.months = [...Array(12).keys()].map((i) => [
            i + 1, `${i + 1} ${DateTime.local(2000, i + 1, 1).toFormat("LLL")}`,
        ]);
        this.mode = this.props.context.ts_mode === "supplier" ? "supplier" : "client";
        this.data = { sections: [], cols: [], can_edit: false };
        this.drafts = {}; // {'project|employee|date': {value, code, label}}
        this.added = []; // rows of Add a line, not saved yet
        this.open = {}; // {section id: bool}, else openAll
        this.closedSuppliers = {};
        this.openAll = false;
        this.editing = false;
        this.saving = false;
        this.menu = null;
        this.request = 0;
        const saved = this.props.state || {};
        this.anchor = saved.anchor || DateTime.local().toFormat(ISO);
        this.span = saved.span || "month";
        this.projectFirst = !!saved.projectFirst;
        useSetupAction({
            rootRef: this.root,
            beforeLeave: () => this.confirmLeave(),
            beforeUnload: (ev) => {
                if (this.dirty) {
                    ev.preventDefault();
                    ev.returnValue = "Unsaved changes";
                }
            },
            getLocalState: () => ({ anchor: this.anchor, span: this.span, projectFirst: this.projectFirst }),
        });
        const closeMenu = (ev) => {
            const outside = ev.type === "keydown" ? ev.key === "Escape" : !ev.target.closest?.(".o_tsm_menu");
            if (this.menu && outside) {
                this.menu = null;
                this.render();
            }
        };
        ["mousedown", "keydown", "wheel"].forEach((name) =>
            useExternalListener(window, name, closeMenu, { capture: true })
        );
        onWillStart(() => this.fetch(this.props));
        onWillUpdateProps((props) => this.fetch(props));
    }

    // ------------------------------------------------------------------
    // Data
    // ------------------------------------------------------------------
    call(method, args = [], kwargs = {}) {
        return this.orm.call(MODEL, method, args, { ...kwargs, context: this.props.context });
    }
    serverParams(props = this.props) {
        return {
            domain: props.domain, anchor: this.anchor, span: this.span, mode: this.mode,
            project_first: this.projectFirst, group_by: props.groupBy[0] || false,
        };
    }
    async fetch(props) {
        const request = ++this.request;
        const data = await this.orm.call(MODEL, "tsm_read", [], {
            ...this.serverParams(props), context: props.context,
        });
        // Months changed quickly: a late answer must not replace the last one
        if (request === this.request) {
            this.data = data;
            this.applyDrafts();
        }
    }
    async reload(params = {}) {
        Object.assign(this, params);
        await this.fetch(this.props);
        this.render();
    }
    get dirty() {
        return Object.keys(this.drafts).length;
    }
    key(row, index) {
        return [row.project[0], row.id, this.data.cols[index].date].join("|");
    }
    // New data (other month, filter ...): put the unsaved hours back
    applyDrafts() {
        if (this.data.can_edit) {
            this.added.forEach((row) => this.insert(row));
        }
        if (this.dirty && !this.data.grouped) {
            this.allRows().forEach((row) =>
                row.cells.forEach((cell, index) => {
                    const draft = this.drafts[this.key(row, index)];
                    if (draft) {
                        cell.orig = { v: cell.v, l: cell.l };
                        Object.assign(cell, { v: draft.value, l: draft.label });
                    }
                })
            );
        }
    }
    insert(added) {
        let section = this.data.sections.find((s) => s.id === added.project[0]);
        if (!section) {
            section = { id: added.project[0], name: added.project[1], rows: [] };
            this.data.sections.push(section);
        }
        if (!section.rows.some((row) => row.id === added.id)) {
            section.rows.push({
                ...added, added: true, cells: this.data.cols.map(() => ({ v: 0, l: "", ro: false })),
            });
        }
    }
    dropRow(projectId, employeeId) {
        const start = `${projectId}|${employeeId}|`;
        const keep = (row) => row.project[0] !== projectId || row.id !== employeeId;
        Object.keys(this.drafts).filter((key) => key.startsWith(start)).forEach((key) => delete this.drafts[key]);
        this.added = this.added.filter(keep);
        this.data.sections.forEach((section) => (section.rows = section.rows.filter(keep)));
    }
    clearDrafts() {
        this.drafts = {};
        this.added = [];
    }

    // ------------------------------------------------------------------
    // Helpers of the template
    // ------------------------------------------------------------------
    get edit() {
        return this.editing && this.data.can_edit;
    }
    get monthLabel() {
        const start = DateTime.fromISO(this.data.start);
        const end = DateTime.fromISO(this.data.end);
        return start.hasSame(end, "month") ? start.toFormat("LLL yyyy")
            : `${start.toFormat("LLL")} - ${end.toFormat("LLL yyyy")}`;
    }
    get shown() {
        return DateTime.fromISO(this.anchor);
    }
    get years() {
        const now = DateTime.local().year;
        const first = Math.min(now - 4, this.shown.year);
        const last = Math.max(now + 1, this.shown.year);
        return [...Array(last - first + 1).keys()].map((i) => last - i);
    }
    isOpen(section) {
        return this.open[section.id] ?? this.openAll;
    }
    get allOpen() {
        return !!this.data.sections.length && this.data.sections.every((section) => this.isOpen(section));
    }
    dayTotals(rows) {
        return this.data.cols.map((col, index) => sum(rows.map((row) => row.cells[index].v)));
    }
    total(rows) {
        return sum(rows.map((row) => sum(row.cells.map((cell) => cell.v))));
    }
    hours(value) {
        return value ? format(value) : "";
    }
    employees(rows) {
        return new Set(rows.map((row) => row.id)).size;
    }
    allRows() {
        return this.data.sections.flatMap((section) => section.rows);
    }
    employeeName(row) {
        // The Emp ID has its own column: do not repeat it in the name
        return row.code && row.name.startsWith(row.code + " ")
            ? row.name.slice(row.code.length).replace(/^[\s-]+/, "") : row.name;
    }
    // Rows with their number; project wise, a supplier line before its employees
    lines(section) {
        const lines = [];
        let current, no = 0;
        section.rows.forEach((row, index) => {
            const key = `${section.id}-${row.supplier[0]}`;
            if (this.data.project_first && key !== current) {
                current = key;
                no = 0;
                lines.push({
                    id: `s${key}`, key, supplier: row.supplier[1], open: !this.closedSuppliers[key],
                    rows: section.rows.filter((other) => other.supplier[0] === row.supplier[0]),
                });
            }
            no += 1;
            if (!this.data.project_first || !this.closedSuppliers[key]) {
                lines.push({ id: `r${row.project[0]}-${row.id}`, row, index, no });
            }
        });
        return lines;
    }
    bar(value, values) {
        const max = Math.max(...values, 0);
        return max ? Math.round((value / max) * 100) : 0;
    }
    cellText(cell) {
        return cell.v ? format(cell.v) : cell.l;
    }
    // ------------------------------------------------------------------
    // Period and folding
    // ------------------------------------------------------------------
    move(step) {
        const unit = this.span === "month" ? "month" : "week";
        const from = unit === "month" ? this.shown.startOf("month") : this.shown;
        return this.reload({ anchor: from.plus({ [unit]: step }).toFormat(ISO) });
    }
    today() {
        return this.reload({ anchor: DateTime.local().toFormat(ISO) });
    }
    pick(part, value) {
        const day = { year: this.shown.year, month: this.shown.month, day: 1, [part]: Number(value) };
        return this.reload({ span: "month", anchor: DateTime.fromObject(day).toFormat(ISO) });
    }
    toggleProjectWise() {
        this.open = {};
        this.closedSuppliers = {};
        return this.reload({ projectFirst: !this.projectFirst });
    }
    toggleAll() {
        this.openAll = !this.allOpen;
        this.open = {};
        this.closedSuppliers = {};
        this.render();
    }
    toggleSection(section) {
        this.open[section.id] = !this.isOpen(section);
        this.render();
    }
    toggleSupplier(key) {
        this.closedSuppliers[key] = !this.closedSuppliers[key];
        this.render();
    }

    // ------------------------------------------------------------------
    // Edit / Save / Discard
    // ------------------------------------------------------------------
    startEdit() {
        this.editing = true;
        this.render();
    }
    onCell(ev, row, colIndex) {
        const input = ev.target;
        const cell = row.cells[colIndex];
        let typed;
        try {
            typed = parseCell(input.value);
        } catch (error) {
            input.classList.add("o_tsm_error");
            input.title = error.message;
            return;
        }
        input.classList.remove("o_tsm_error");
        input.title = "";
        const orig = cell.orig || { v: cell.v, l: cell.l };
        const key = this.key(row, colIndex);
        if (same(typed.value, orig.v) && typed.label === orig.l) {
            Object.assign(cell, orig);
            delete cell.orig;
            delete this.drafts[key];
        } else {
            Object.assign(cell, { v: typed.value, l: typed.label, orig });
            this.drafts[key] = typed;
        }
        input.value = this.cellText(cell);
        this.render();
    }
    // Enter / arrows: cell below or above, like a spreadsheet
    onKeydown(ev, colIndex) {
        const step = { Enter: 1, ArrowDown: 1, ArrowUp: -1 }[ev.key];
        if (!step) {
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        const inputs = [...this.root.el.querySelectorAll(`input.o_tsm_input[data-col="${colIndex}"]`)];
        const next = inputs[inputs.indexOf(ev.target) + step];
        if (next) {
            next.focus();
        } else {
            ev.target.blur();
        }
    }
    discard() {
        this.clearDrafts();
        return this.reload({ editing: false });
    }
    async save() {
        if (this.root.el.contains(document.activeElement)) {
            document.activeElement.blur();
        }
        const red = this.root.el.querySelector(".o_tsm_error");
        if (red) {
            red.scrollIntoView({ block: "center", inline: "center" });
            this.notification.add(
                _t("This red cell is not correct. Write the hours like 10:45 or 10.75, or a letter: A, M, H, J, R, OFF."),
                { type: "danger" }
            );
            return;
        }
        const changes = Object.entries(this.drafts).map(([key, draft]) => {
            const [projectId, employeeId, date] = key.split("|");
            return {
                project_id: Number(projectId), employee_id: Number(employeeId), date,
                hours: draft.value, code: draft.code,
            };
        });
        if (!changes.length) {
            return this.discard();
        }
        this.saving = true;
        this.render();
        try {
            await this.call("tsm_save", [changes]);
            this.clearDrafts();
            this.editing = false;
            await this.fetch(this.props);
        } finally {
            this.saving = false;
            this.render();
        }
    }
    // Leaving the page with unsaved hours: ask first
    confirmLeave() {
        if (!this.dirty) {
            return true;
        }
        return new Promise((resolve) => {
            this.dialog.add(ConfirmationDialog, {
                body: _t("The hours you typed are not saved. Leave without saving?"),
                confirmLabel: _t("Leave"),
                confirm: () => {
                    this.clearDrafts();
                    resolve(true);
                },
                cancel: () => resolve(false),
            }, { onClose: () => resolve(false) });
        });
    }

    // ------------------------------------------------------------------
    // Employees and lines
    // ------------------------------------------------------------------
    openMenu(ev, row) {
        this.menu = {
            row, style: `left: ${Math.min(ev.clientX, window.innerWidth - 230)}px; top: ${Math.min(ev.clientY, window.innerHeight - 170)}px;`,
        };
        this.render();
    }
    fromMenu(method) {
        const { row } = this.menu;
        this.menu = null;
        this.render();
        return this[method](row);
    }
    openEmployee(row) {
        if (!this.data.can_open_employee) {
            return this.openLines(row);
        }
        this.dialog.add(FormViewDialog, {
            resModel: "hr.employee", resId: row.id, title: _t("Edit Employee"), onRecordSaved: () => this.reload(),
        });
    }
    async openLines(row) {
        const action = await this.call("tsm_open_lines", [
            row.id, row.project[0], this.data.start, this.data.end, this.mode === "supplier",
        ]);
        return this.action.doAction(action);
    }
    // Toolbar: one line, also for a project that is not in the list yet
    async addLine() {
        const now = DateTime.local().toFormat(ISO);
        const day = now >= this.data.start && now <= this.data.end ? now : this.data.start;
        const viewId = await this.call("tsm_add_line_view");
        this.dialog.add(FormViewDialog, {
            resModel: MODEL, viewId, title: _t("Add a line"), canExpand: false,
            context: { default_date: day, default_employee_id: false },
            onRecordSaved: (record) => {
                const project = record.data.project_id;
                if (project) {
                    this.open[project.id] = true;
                }
                return this.reload();
            },
        });
    }
    // Edit mode, "Add a line" under a project: empty rows to type in
    addRows(section) {
        this.dialog.add(SelectCreateDialog, {
            resModel: "hr.employee",
            title: `${_t("Add employees")}: ${section.name}`,
            noCreate: !this.data.can_open_employee,
            onSelected: async (ids) => {
                const here = new Set(section.rows.map((row) => row.id));
                const rows = await this.call("tsm_new_rows", [section.id, ids]);
                const names = rows.filter((row) => here.has(row.id)).map((row) => row.name);
                if (names.length) {
                    this.notification.add(`${_t("Already in this project")}: ${names.join(", ")}`, { type: "warning" });
                }
                const fresh = rows.filter((row) => !here.has(row.id));
                this.added.push(...fresh);
                fresh.forEach((row) => this.insert(row));
                this.open[section.id] = true;
                this.render();
            },
        });
    }
    // No time in the month: removed at once. Else the time is shown and the
    // user has to tick a box first.
    async removeEmployee(row) {
        if (row.added) {
            this.dropRow(row.project[0], row.id);
            return this.render();
        }
        const remove = async (deleteTime) => {
            const info = await this.call("tsm_remove_employee", [row.id, row.project[0], this.data.start, deleteTime]);
            if (info.removed) {
                this.dropRow(row.project[0], row.id);
                this.notification.add(`${row.name}: ${_t("removed from")} ${row.project[1]}, ${info.month}`, { type: "success" });
                await this.reload();
            }
            return info;
        };
        const info = await remove(false);
        if (!info.removed) {
            this.dialog.add(RemoveEmployeeDialog, { row, info, confirm: () => remove(true) });
        }
    }

    // ------------------------------------------------------------------
    // Excel, Print, WhatsApp: the saved hours of the screen
    // ------------------------------------------------------------------
    unsaved() {
        if (this.dirty) {
            this.notification.add(_t("Save or discard the typed hours first."), { type: "warning" });
        }
        return !!this.dirty;
    }
    async excel(sectionId = false) {
        if (this.unsaved()) {
            return;
        }
        const file = await this.call("tsm_excel", [this.serverParams(), sectionId]);
        saveFile(toBlob(file.data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), file.filename);
    }
    async print(sectionId) {
        if (this.unsaved()) {
            return;
        }
        const html = await this.call("tsm_print", [this.serverParams(), sectionId]);
        document.querySelectorAll(".o_tsm_print_frame").forEach((el) => el.remove());
        const frame = document.createElement("iframe");
        frame.className = "o_tsm_print_frame";
        frame.style.cssText = "position:fixed;width:0;height:0;border:0;right:0;bottom:0;";
        frame.addEventListener("load", () => {
            frame.contentWindow.focus();
            frame.contentWindow.print();
        });
        frame.srcdoc = html;
        document.body.appendChild(frame);
    }
    async whatsapp(row) {
        if (this.unsaved()) {
            return;
        }
        const data = await this.call("tsm_whatsapp", [this.serverParams(), row.project[0], row.id]);
        this.dialog.add(WhatsAppDialog, {
            row, data, savePhone: (phone) => this.call("tsm_save_whatsapp", [row.id, phone]),
        });
    }
}

export const timesheetSheetView = {
    type: "ts_sheet",
    Controller: TimesheetSheetController,
    searchMenuTypes: ["filter", "groupBy", "favorite"],
};

registry.category("views").add("ts_sheet", timesheetSheetView);
