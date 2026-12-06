# -*- coding: utf-8 -*-
import base64
import io
from calendar import monthrange
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools.sql import column_exists, create_column

try:
    from odoo.tools.misc import xlsxwriter
except ImportError:
    import xlsxwriter


MONTH_NAMES = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)
MONTH_FULL = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


class RentExpensePrepaidWizard(models.TransientModel):
    _name = "rent.expense.prepaid.wizard"
    _description = "Rent Expenses and Prepaid"

    year = fields.Char(string="Year", required=True, default="2025", size=4)
    html_table = fields.Html(string="Schedule", sanitize=False)
    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, required=True,
    )
    shop_rent_account_id = fields.Many2one(
        "account.account", string="Shop Rent (expense)",
        domain="[('deprecated', '=', False), ('company_id', '=', company_id)]",
    )
    prepaid_account_id = fields.Many2one(
        "account.account", string="Shop Rent Prepaid",
        domain="[('deprecated', '=', False), ('company_id', '=', company_id)]",
    )
    accrued_account_id = fields.Many2one(
        "account.account", string="Shop Rent Accrued",
        domain="[('deprecated', '=', False), ('company_id', '=', company_id)]",
    )

    def _auto_init(self):
        cr = self.env.cr
        table = "rent_expense_prepaid_wizard"
        for name, typ in (
            ("company_id", "int4"),
            ("shop_rent_account_id", "int4"),
            ("prepaid_account_id", "int4"),
            ("accrued_account_id", "int4"),
        ):
            if column_exists(cr, table, "id") and not column_exists(cr, table, name):
                create_column(cr, table, name, typ)
        if column_exists(cr, table, "year"):
            cr.execute(
                """
                SELECT data_type FROM information_schema.columns
                WHERE table_name = %s AND column_name = 'year'
                """,
                (table,),
            )
            row = cr.fetchone()
            if row and row[0] in ("integer", "bigint", "numeric"):
                cr.execute(
                    "ALTER TABLE rent_expense_prepaid_wizard "
                    "ALTER COLUMN year TYPE varchar USING year::varchar"
                )
        return super()._auto_init()

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        res["year"] = "2025"
        res["company_id"] = self.env.company.id
        res.update(self._default_rent_accounts())
        wizard = self.new({"year": "2025", "company_id": self.env.company.id})
        res["html_table"] = wizard._build_html(2025)
        return res

    @api.onchange("year")
    def _onchange_year(self):
        year = int(self.year or 2025)
        self.html_table = self._build_html(year)

    def action_refresh(self):
        self.ensure_one()
        year = int(self.year or 2025)
        self.html_table = self._build_html(year)
        return {
            "type": "ir.actions.act_window",
            "name": _("Expenses & Prepaid"),
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
        }

    def _fmt(self, amount):
        try:
            n = float(amount or 0.0)
        except (TypeError, ValueError):
            return ""
        if abs(n) < 0.005:
            return ""
        return "{:,.2f}".format(n)

    def _fmt_date(self, value):
        if not value:
            return ""
        return value.strftime("%d/%m/%Y")

    def _month_amount(self, contract, year, month):
        full = MONTH_FULL[month - 1]
        prefix = "%s %s" % (full, year)
        lines = contract.monthly_rent_ids.filtered(
            lambda rec: (rec.month or "").startswith(prefix)
        )
        if lines:
            return sum(float(rec.amount or 0.0) for rec in lines)
        start = contract.start
        end = contract.end
        if not start or not end:
            return 0.0
        first = date(year, month, 1)
        last = date(year, month, monthrange(year, month)[1])
        if end < first or start > last:
            return 0.0
        monthly = float(contract.rent_monthly or 0.0)
        if not monthly and contract.rent_yearly:
            monthly = float(contract.rent_yearly) / 12.0
        ov_start = max(start, first)
        ov_end = min(end, last)
        days_in_month = last.day
        cover_days = (ov_end - ov_start).days + 1
        if cover_days >= days_in_month:
            return monthly
        return monthly * (cover_days / float(days_in_month))

    def _prepaid(self, contract, year, ytd):
        end = contract.end
        year_end = date(year, 12, 31)
        if not end or end <= year_end:
            return 0.0
        monthly = float(contract.rent_monthly or 0.0)
        if not monthly and contract.rent_yearly:
            monthly = float(contract.rent_yearly) / 12.0
        remaining = 0.0
        cursor = date(year + 1, 1, 1)
        while cursor <= end:
            last = date(cursor.year, cursor.month, monthrange(cursor.year, cursor.month)[1])
            ov_end = min(end, last)
            remaining += ((ov_end - cursor).days + 1) / float(last.day)
            cursor = date(cursor.year + 1, 1, 1) if cursor.month == 12 else date(cursor.year, cursor.month + 1, 1)
        return max(monthly * remaining, 0.0)

    def _company(self):
        return self.company_id or self.env.company

    def _find_account(self, needles):
        Account = self.env["account.account"].sudo()
        company = self._company()
        base = [
            ("company_id", "=", company.id),
            ("deprecated", "=", False),
        ]
        for needle in needles:
            needle = (needle or "").strip()
            if len(needle) < 4:
                continue
            rec = Account.search(base + [("name", "ilike", needle)], limit=1)
            if rec:
                return rec
        return Account

    def _related_accounts(self, account):
        if not account or "cpabooks_related_account_ids" not in account._fields:
            return self.env["account.account"]
        return account.cpabooks_related_account_ids.filtered(
            lambda rec: rec.company_id == self._company() and not rec.deprecated
        )

    def _pick_related(self, account, tokens):
        related = self._related_accounts(account)
        for rec in related:
            name = (rec.name or "").lower()
            if any(token in name for token in tokens):
                return rec
        return self.env["account.account"]

    def _default_rent_accounts(self):
        shop = self._find_account(["shop rent", "rent - shop", "rent expense"])
        prepaid = self._pick_related(shop, ("prepaid", "pre-paid", "pre paid"))
        if not prepaid:
            prepaid = self._find_account([
                "shop rent prepaid", "prepaid rent", "rent prepaid", "pre-paid rent",
            ])
        accrued = self._pick_related(shop, ("accrued", "payable"))
        if not accrued:
            accrued = self._find_account([
                "shop rent accrued", "accrued rent", "rent accrued", "rent payable",
            ])
        return {
            "shop_rent_account_id": shop.id if shop else False,
            "prepaid_account_id": prepaid.id if prepaid else False,
            "accrued_account_id": accrued.id if accrued else False,
        }

    def _anniversary_in_year(self, start, year):
        last = monthrange(year, start.month)[1]
        return date(year, start.month, min(start.day, last))

    def _contract_year_period(self, contract, year):
        """12-month window that starts in the selected year (contract anniversary)."""
        start = contract.start
        end = contract.end
        if not start or not end:
            return False, False
        pstart = self._anniversary_in_year(start, year)
        if pstart < start:
            pstart = start
        if pstart.year != year or pstart > end:
            return False, False
        pend = pstart + relativedelta(years=1) - timedelta(days=1)
        if pend > end:
            pend = end
        return pstart, pend

    def _schedule_yearly_amount(self, amounts):
        if not amounts:
            return 0.0
        first = amounts[0]
        if all(abs(val - first) < 0.005 for val in amounts):
            return first
        return sum(amounts)

    def _schedule_rows(self, year):
        year = int(year or 2025)
        contracts = self.env["rent.contract"].search([], order="start, id")
        grouped = {}
        for rec in contracts:
            if not rec.start or not rec.end:
                continue
            if rec.end < date(year, 1, 1) or rec.start > date(year, 12, 31):
                continue
            months = [self._month_amount(rec, year, m) for m in range(1, 13)]
            ytd = sum(months)
            prepaid = self._prepaid(rec, year, ytd)
            loc_name = (
                rec.property_location_id.name
                or rec.property_location
                or rec.ref
                or ""
            )
            loc_key = rec.property_location_id.id or ("t", (loc_name or "").strip().lower())
            landlord = rec.partner_id.display_name or rec.landlord_name or rec.name or rec.ref or ""
            pstart, pend = self._contract_year_period(rec, year)
            if loc_key not in grouped:
                grouped[loc_key] = {
                    "location": loc_name,
                    "landlords": [],
                    "yearlies": [],
                    "periods": [],
                    "months": [0.0] * 12,
                    "ytd": 0.0,
                    "prepaid": 0.0,
                }
            row = grouped[loc_key]
            if landlord and landlord not in row["landlords"]:
                row["landlords"].append(landlord)
            row["yearlies"].append(float(rec.rent_yearly or 0.0))
            if pstart and pend:
                row["periods"].append((pstart, pend, float(rec.rent_yearly or 0.0)))
            row["ytd"] += ytd
            row["prepaid"] += prepaid
            for i, amt in enumerate(months):
                row["months"][i] += amt
        rows = []
        for row in grouped.values():
            period = ""
            if row["periods"]:
                best = max(row["periods"], key=lambda item: (item[2], (item[1] - item[0]).days))
                period = "%s - %s" % (self._fmt_date(best[0]), self._fmt_date(best[1]))
            rows.append({
                "location": row["location"],
                "landlord": ", ".join(row["landlords"]),
                "yearly": self._schedule_yearly_amount(row["yearlies"]),
                "period": period,
                "months": row["months"],
                "ytd": row["ytd"],
                "prepaid": row["prepaid"],
            })
        rows.sort(key=lambda rec: (rec["location"] or "").lower())
        return rows

    def _build_html(self, year):
        year = int(year or 2025)
        schedule = self._schedule_rows(year)
        rows = []
        tot_year = 0.0
        tot_months = [0.0] * 12
        tot_ytd = 0.0
        tot_prepaid = 0.0
        sr = 0
        for rec in schedule:
            sr += 1
            tot_year += rec["yearly"]
            tot_ytd += rec["ytd"]
            tot_prepaid += rec["prepaid"]
            for i, amt in enumerate(rec["months"]):
                tot_months[i] += amt
            cells = []
            for amt in rec["months"]:
                if amt:
                    cells.append("<td class='text-right'>%s</td>" % self._fmt(amt))
                else:
                    cells.append("<td class='o_rc_empty' style='background:#fff3cd;'></td>")
            rows.append(
                "<tr>"
                "<td>%s</td>"
                "<td>%s</td>"
                "<td class='text-right'>%s</td>"
                "<td>%s</td>"
                "%s"
                "<td class='text-right'><b>%s</b></td>"
                "<td class='text-right'>%s</td>"
                "</tr>"
                % (
                    sr,
                    rec["location"] or rec["landlord"],
                    self._fmt(rec["yearly"]),
                    rec["period"],
                    "".join(cells),
                    self._fmt(rec["ytd"]),
                    self._fmt(rec["prepaid"]) if rec["prepaid"] else "",
                )
            )
        tot_cells = []
        for amt in tot_months:
            tot_cells.append(
                "<td class='text-right'><b>%s</b></td>" % (self._fmt(amt) if amt else "")
            )
        body = "".join(rows) or (
            "<tr><td colspan='19' class='text-muted'>No rent contracts overlap year %s.</td></tr>" % year
        )
        if rows:
            body += (
                "<tr style='background:#dbeafe;font-weight:bold;'>"
                "<td></td><td>TOTAL</td>"
                "<td class='text-right'>%s</td><td></td>%s"
                "<td class='text-right'>%s</td><td class='text-right'>%s</td>"
                "</tr>"
                % (self._fmt(tot_year), "".join(tot_cells), self._fmt(tot_ytd), self._fmt(tot_prepaid))
            )
        headers = "".join("<th>%s</th>" % name for name in MONTH_NAMES)
        return (
            "<div class='o_rc_prepaid'>"
            "<h4>Rent Expenses &amp; Prepaid — %s</h4>"
            "<table class='table table-sm table-bordered' style='font-size:12px;'>"
            "<thead style='background:#fff3cd;'>"
            "<tr>"
            "<th>Sr</th><th>Property Location</th><th>Yearly Rent</th><th>Period</th>"
            "%s"
            "<th>YTD Cost Amount</th><th>Prepaid Balance</th>"
            "</tr></thead><tbody>%s</tbody></table>"
            "<p class='text-muted'>Yellow month = no cover in that month. "
            "YTD = sum of months in %s. Prepaid = remaining rent after 31/12/%s if contract continues.</p>"
            "</div>"
            % (year, headers, body, year, year)
        )

    def _rent_prepaid_xlsx_bytes(self):
        self.ensure_one()
        year = int(self.year or 2025)
        schedule = self._schedule_rows(year)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        sheet = workbook.add_worksheet("Rent prepaid %s" % year)
        last_col = 17
        num_fmt = "#,##0.00"
        title = workbook.add_format({
            "bold": True, "font_size": 14, "font_name": "Calibri", "align": "left",
        })
        subtitle = workbook.add_format({
            "bold": True, "font_size": 12, "font_name": "Calibri",
        })
        header = workbook.add_format({
            "bold": True, "bg_color": "#FFF3CD", "border": 1,
            "align": "center", "valign": "vcenter", "text_wrap": True,
            "font_name": "Calibri", "font_size": 10,
        })
        cell_sr = workbook.add_format({
            "border": 1, "align": "center", "valign": "vcenter", "font_name": "Calibri",
        })
        cell_text = workbook.add_format({
            "border": 1, "align": "left", "valign": "vcenter", "font_name": "Calibri",
        })
        cell_num = workbook.add_format({
            "border": 1, "num_format": num_fmt, "align": "right", "valign": "vcenter",
            "font_name": "Calibri",
        })
        cell_ytd = workbook.add_format({
            "bold": True, "border": 1, "num_format": num_fmt, "align": "right",
            "valign": "vcenter", "font_name": "Calibri",
        })
        month_num = workbook.add_format({
            "border": 1, "num_format": num_fmt, "align": "right", "valign": "vcenter",
            "bg_color": "#FFF3CD", "font_name": "Calibri",
        })
        month_empty = workbook.add_format({
            "border": 1, "bg_color": "#FFF3CD", "font_name": "Calibri",
        })
        tot_text = workbook.add_format({
            "bold": True, "border": 1, "bg_color": "#DBEAFE", "valign": "vcenter",
            "font_name": "Calibri",
        })
        tot_num = workbook.add_format({
            "bold": True, "border": 1, "num_format": num_fmt, "align": "right",
            "valign": "vcenter", "bg_color": "#DBEAFE", "font_name": "Calibri",
        })

        sheet.merge_range(0, 0, 0, last_col, (self._company().name or "").upper(), title)
        sheet.merge_range(1, 0, 1, last_col, "Rent Expenses & Prepaid — %s" % year, subtitle)
        sheet.set_row(0, 20)
        sheet.set_row(1, 18)
        sheet.set_row(3, 22)
        cols = ["Sr", "Property Location", "Yearly Rent", "Period"] + list(MONTH_NAMES) + [
            "YTD Cost Amount", "Prepaid Balance",
        ]
        for col, name in enumerate(cols):
            sheet.write(3, col, name, header)
        widths = [5, 34, 13, 24] + [10] * 12 + [16, 15]
        for col, width in enumerate(widths):
            sheet.set_column(col, col, width)

        tot_year = tot_ytd = tot_prepaid = 0.0
        tot_months = [0.0] * 12
        row = 4
        sr = 0
        for rec in schedule:
            sr += 1
            tot_year += rec["yearly"]
            tot_ytd += rec["ytd"]
            tot_prepaid += rec["prepaid"]
            sheet.set_row(row, 18)
            sheet.write(row, 0, sr, cell_sr)
            sheet.write(row, 1, rec["location"] or rec["landlord"], cell_text)
            sheet.write_number(row, 2, rec["yearly"], cell_num)
            sheet.write(row, 3, rec["period"], cell_text)
            for i, amt in enumerate(rec["months"]):
                tot_months[i] += amt
                if amt:
                    sheet.write_number(row, 4 + i, amt, month_num)
                else:
                    sheet.write(row, 4 + i, "", month_empty)
            excel_r = row + 1
            ytd_f = "=SUM(E%s:P%s)" % (excel_r, excel_r)
            sheet.write_formula(row, 16, ytd_f, cell_ytd, rec["ytd"])
            if rec["prepaid"]:
                sheet.write_number(row, 17, rec["prepaid"], cell_num)
            else:
                sheet.write(row, 17, "", cell_text)
            row += 1
        if schedule:
            sheet.set_row(row, 20)
            first_r = 5
            last_r = 4 + len(schedule)
            sheet.write(row, 0, "", tot_text)
            sheet.write(row, 1, "TOTAL", tot_text)
            sheet.write_formula(
                row, 2, "=SUM(C%s:C%s)" % (first_r, last_r), tot_num, tot_year,
            )
            sheet.write(row, 3, "", tot_text)
            for i, amt in enumerate(tot_months):
                col_letter = chr(ord("E") + i)
                if amt:
                    sheet.write_formula(
                        row, 4 + i,
                        "=SUM(%s%s:%s%s)" % (col_letter, first_r, col_letter, last_r),
                        tot_num, amt,
                    )
                else:
                    sheet.write(row, 4 + i, "", tot_text)
            sheet.write_formula(
                row, 16, "=SUM(Q%s:Q%s)" % (first_r, last_r), tot_num, tot_ytd,
            )
            sheet.write_formula(
                row, 17, "=SUM(R%s:R%s)" % (first_r, last_r), tot_num, tot_prepaid,
            )
        sheet.freeze_panes(4, 0)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.set_paper(9)
        sheet.set_margins(0.4, 0.4, 0.5, 0.5)
        workbook.close()
        return output.getvalue()

    def action_export_excel(self):
        self.ensure_one()
        year = int(self.year or 2025)
        data = self._rent_prepaid_xlsx_bytes()
        attachment = self.env["ir.attachment"].create({
            "name": "Rent_Expenses_Prepaid_%s.xlsx" % year,
            "type": "binary",
            "datas": base64.b64encode(data),
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "res_model": self._name,
            "res_id": self.id,
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }

    def _rent_journal(self):
        Journal = self.env["account.journal"].sudo()
        company = self._company()
        journal = Journal.search([
            ("company_id", "=", company.id),
            ("type", "=", "general"),
        ], limit=1)
        if not journal:
            raise UserError(_("No miscellaneous journal found for this company."))
        return journal

    def action_pass_rent_jv(self):
        self.ensure_one()
        year = int(self.year or 2025)
        schedule = self._schedule_rows(year)
        if not schedule:
            raise UserError(_("No rent contracts overlap year %s.") % year)
        ytd = sum(rec["ytd"] for rec in schedule)
        prepaid_bal = sum(rec["prepaid"] for rec in schedule)
        shop = self.shop_rent_account_id
        prepaid = self.prepaid_account_id
        accrued = self.accrued_account_id
        if not shop:
            raise UserError(_("Set Shop Rent (expense) ledger, or name a COA ledger Shop Rent."))
        related_prepaid = self._pick_related(shop, ("prepaid", "pre-paid", "pre paid"))
        use_related = bool(related_prepaid)
        if use_related:
            prepaid = related_prepaid
        line_cmds = []
        label = _("Rent expenses %s") % year

        def _aml(account, debit, credit, name):
            if not account or (abs(debit) < 0.005 and abs(credit) < 0.005):
                return
            line_cmds.append((0, 0, {
                "account_id": account.id,
                "name": name,
                "debit": debit,
                "credit": credit,
            }))

        if use_related and prepaid:
            _aml(shop, ytd, 0.0, label)
            _aml(prepaid, 0.0, ytd, label)
        else:
            if not accrued:
                raise UserError(_(
                    "Related prepaid ledger is not set on Shop Rent. "
                    "Set Shop Rent Accrued (and Prepaid) on this wizard or Related Ledgers on COA."
                ))
            _aml(shop, ytd, 0.0, label)
            extra = prepaid_bal if prepaid else 0.0
            if prepaid and prepaid_bal:
                _aml(prepaid, prepaid_bal, 0.0, _("Rent prepaid balance %s") % year)
            _aml(accrued, 0.0, ytd + extra, _("Rent accrued %s") % year)
        if not line_cmds:
            raise UserError(_("YTD and prepaid amounts are zero — nothing to post."))
        debit = sum(cmd[2]["debit"] for cmd in line_cmds)
        credit = sum(cmd[2]["credit"] for cmd in line_cmds)
        if abs(debit - credit) > 0.05:
            raise UserError(_("Journal is not balanced (Dr %.2f / Cr %.2f).") % (debit, credit))
        move = self.env["account.move"].sudo().create({
            "move_type": "entry",
            "journal_id": self._rent_journal().id,
            "date": date(year, 12, 31),
            "company_id": self._company().id,
            "ref": _("Rent JV %s") % year,
            "narration": _(
                "Rent Expenses & Prepaid %s. YTD %.2f, prepaid %.2f. Related prepaid: %s."
            ) % (year, ytd, prepaid_bal, _("yes") if use_related else _("no")),
            "line_ids": line_cmds,
        })
        return {
            "type": "ir.actions.act_window",
            "name": _("Rent JV"),
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
            "target": "current",
        }
