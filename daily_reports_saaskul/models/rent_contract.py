from odoo import api, models, fields, _
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta
from calendar import monthrange
import math
from odoo.exceptions import ValidationError
from odoo.osv import expression
from odoo.tools.sql import column_exists, create_column


class RentPropertyLocation(models.Model):
    _name = 'rent.property.location'
    _description = 'Rent Property Location'
    _order = 'name'

    name = fields.Char(string='Location', required=True, index=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )

    @api.model
    def _company_ids(self):
        return self.env.context.get('allowed_company_ids') or [self.env.company.id]

    @api.model
    def _search(self, args, offset=0, limit=None, order=None, count=False, access_rights_uid=None):
        if not self.env.context.get('drs_rent_all_companies'):
            args = expression.AND([args or [], [('company_id', 'in', self._company_ids())]])
        return super(RentPropertyLocation, self)._search(
            args, offset=offset, limit=limit, order=order, count=count,
            access_rights_uid=access_rights_uid,
        )

    @api.constrains('name', 'company_id')
    def _check_unique_location_name(self):
        for rec in self:
            name = (rec.name or '').strip()
            if not name:
                continue
            dup = self.search([
                ('id', '!=', rec.id),
                ('company_id', '=', rec.company_id.id),
                ('name', '=ilike', name),
            ], limit=1)
            if dup:
                raise ValidationError(
                    _('This location already exists: %s') % dup.name
                )

    def _auto_init(self):
        res = super(RentPropertyLocation, self)._auto_init()
        cr = self.env.cr
        if column_exists(cr, 'rent_property_location', 'id'):
            if not column_exists(cr, 'rent_property_location', 'company_id'):
                create_column(cr, 'rent_property_location', 'company_id', 'int4')
            if 'rent.contract' in self.env:
                self.env['rent.contract']._migrate_property_locations()
        return res


class RentContract(models.Model):
    _name = 'rent.contract'
    _description = 'Rent Contract Entry Model'
    _rec_name = 'ref'
    _inherit = ['mail.thread', 'mail.activity.mixin']


    # Compute methods
    @api.depends('start', 'end')
    def _compute_days(self):
        today = date.today()
        for rec in self:
            if rec.start and rec.end:
                rec.days = (rec.end - today).days + 1
            else:
                rec.days = 0

    @api.depends('start', 'duration')
    def _compute_end(self):
        for rec in self:
            if rec.start and rec.duration:
                rec.end = rec.start + relativedelta(months=rec.duration) - timedelta(days=1)
            elif rec.start:
                rec.end = rec.start + relativedelta(days=364)
            else:
                rec.end = False

    @api.depends('rent_yearly', 'payment_numbers')
    def _compute_rents(self):
        for rec in self:
            # Compute rent_monthly
            rec.rent_monthly = rec.rent_yearly / 12 if rec.rent_yearly else 0

            if rec.rent_yearly and rec.payment_numbers > 0:
                rec.payment_amount = rec.rent_yearly / rec.payment_numbers
            else:
                rec.payment_amount = 0

    @api.depends('partner_id', 'landlord_name', 'property_location', 'property_location_id')
    def _compute_name(self):
        for rec in self:
            lord = (rec.partner_id.name if rec.partner_id else "") or rec.landlord_name or ""
            if lord and rec.property_location:
                rec.name = '%s - %s' % (rec.property_location, lord)
            elif rec.partner_id:
                rec.name = rec.partner_id.name
            elif lord:
                rec.name = lord
            elif rec.property_location:
                rec.name = rec.property_location
            else:
                rec.name = rec.ref

    ref = fields.Char('Ref', default='NEW', required=True, readonly=True)
    name = fields.Char('Name', compute='_compute_name', store=True)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=False,
        default=lambda self: self.env.company,
        index=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Land Lord Name",
        tracking=True,
        required=True,
        check_company=True,
        domain="[('company_id', 'in', [company_id, False])]",
        context={"default_supplier_rank": 1, "default_is_company": True},
    )
    landlord_name = fields.Char(
        string="Land Lord Name (stored)",
        tracking=True,
        help="Kept for upgrades: copied from partner so old names are not lost.",
    )
    property_location_id = fields.Many2one(
        'rent.property.location',
        string='Property Location',
        tracking=True,
        ondelete='restrict',
    )
    property_location = fields.Char('Property Location', tracking=True)
    duration = fields.Integer('Duration', default=12)
    payment_numbers = fields.Integer('Numbers Of Payments', default=4, required=True)
    payment_amount = fields.Float('Payment Amount',default=0.0, compute=_compute_rents, tracking=True)
    payment_number_line_ids = fields.One2many('payment.number.line', 'contract_id', 'Numbers of Payment and Amount')
    start = fields.Date('Contract Start', tracking=True, required=True)
    end = fields.Date('Contract End', tracking=True, required=True, compute=_compute_end, readonly=False)
    days = fields.Integer('Days', compute='_compute_days', tracking=True)
    rent_yearly = fields.Float('Yearly Rent', tracking=True, required=True)
    deposit = fields.Float('Security Deposit', tracking=True)
    rent_monthly = fields.Float('Monthly Rent', tracking=True, compute=_compute_rents)
    contract_copy = fields.Selection([
        ('yes', 'Yes'),
        ('no', 'No'),
        ('progress', 'In Progress'),
    ], 'Contract Copy', default='progress', tracking=True)
    is_payment_number_line_created = fields.Boolean(
        'Is Payment Number Line',
        default=False,
        compute='_get_is_is_payment_number_line_created',
    )
    monthly_rent_ids = fields.One2many('rent.monthly.amount.line', 'contract_id', 'Monthly Amount')
    is_account_move = fields.Boolean('Is Used On Bill')

    @api.depends('payment_number_line_ids')
    def _get_is_is_payment_number_line_created(self):
        for rec in self:
            rec.is_payment_number_line_created = bool(rec.payment_number_line_ids)

    @api.onchange('partner_id')
    def _onchange_partner_id_landlord(self):
        if self.partner_id:
            self.landlord_name = self.partner_id.name

    @api.onchange('property_location_id')
    def _onchange_property_location_id(self):
        if self.property_location_id:
            self.property_location = self.property_location_id.name

    def _auto_init(self):
        cr = self.env.cr
        if column_exists(cr, 'rent_contract', 'id') and not column_exists(cr, 'rent_contract', 'company_id'):
            create_column(cr, 'rent_contract', 'company_id', 'int4')
        if column_exists(cr, 'rent_contract', 'id'):
            self._assign_rent_contract_companies()
        res = super(RentContract, self)._auto_init()
        self._ensure_cont_sequence()
        return res

    def _register_hook(self):
        super(RentContract, self)._register_hook()
        try:
            self._assign_rent_contract_companies()
        except Exception:
            pass

    @api.model
    def _company_ids(self):
        return self.env.context.get('allowed_company_ids') or [self.env.company.id]

    @api.model
    def _search(self, args, offset=0, limit=None, order=None, count=False, access_rights_uid=None):
        if not self.env.context.get('drs_rent_all_companies'):
            args = expression.AND([args or [], [('company_id', 'in', self._company_ids())]])
        return super(RentContract, self)._search(
            args, offset=offset, limit=limit, order=order, count=count,
            access_rights_uid=access_rights_uid,
        )

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        if not self.env.context.get('drs_rent_all_companies'):
            domain = expression.AND([domain or [], [('company_id', 'in', self._company_ids())]])
        return super(RentContract, self).read_group(
            domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy,
        )

    @api.model
    def _assign_rent_contract_companies(self):
        """Stamp company from linked bill, then partner. Leave mixed leftovers hidden."""
        cr = self.env.cr
        if not column_exists(cr, 'rent_contract', 'company_id'):
            return
        if column_exists(cr, 'account_move', 'rent_contract_id'):
            cr.execute("""
                UPDATE rent_contract rc
                   SET company_id = sub.company_id
                  FROM (
                        SELECT rent_contract_id, MIN(company_id) AS company_id
                          FROM account_move
                         WHERE rent_contract_id IS NOT NULL
                         GROUP BY rent_contract_id
                  ) sub
                 WHERE rc.id = sub.rent_contract_id
                   AND rc.company_id IS NULL
            """)
        cr.execute("""
            UPDATE rent_contract rc
               SET company_id = rp.company_id
              FROM res_partner rp
             WHERE rp.id = rc.partner_id
               AND rc.company_id IS NULL
               AND rp.company_id IS NOT NULL
        """)
        if column_exists(cr, 'rent_property_location', 'company_id'):
            loc_col = None
            if column_exists(cr, 'rent_contract', 'property_location_id'):
                loc_col = 'property_location_id'
            if loc_col:
                cr.execute("""
                    UPDATE rent_property_location loc
                       SET company_id = sub.company_id
                      FROM (
                            SELECT %s AS loc_id, MIN(company_id) AS company_id
                              FROM rent_contract
                             WHERE %s IS NOT NULL
                               AND company_id IS NOT NULL
                             GROUP BY 1
                      ) sub
                     WHERE loc.id = sub.loc_id
                       AND loc.company_id IS NULL
                """ % (loc_col, loc_col))
            cr.execute("""
                UPDATE rent_property_location
                   SET company_id = (SELECT id FROM res_company ORDER BY id LIMIT 1)
                 WHERE company_id IS NULL
            """)

    @api.model
    def _ensure_cont_sequence(self):
        Sequence = self.env['ir.sequence'].sudo()
        for company in self.env['res.company'].sudo().search([]):
            seq = Sequence.search([
                ('code', '=', 'rent.contract'),
                ('company_id', '=', company.id),
            ], limit=1)
            if not seq:
                Sequence.create({
                    'name': 'Rent Contract %s' % (company.name or company.id),
                    'code': 'rent.contract',
                    'prefix': 'CONT/%(year)s/',
                    'padding': 3,
                    'company_id': company.id,
                })

    @api.model
    def _get_or_create_location(self, name):
        name = (name or '').strip()
        if not name:
            return self.env['rent.property.location']
        company = self.env.company
        Location = self.env['rent.property.location'].sudo()
        loc = Location.search([
            ('name', '=ilike', name),
            ('company_id', '=', company.id),
        ], limit=1)
        if loc:
            return loc
        return Location.create({'name': name, 'company_id': company.id})

    @api.model
    def _sync_location_vals(self, vals):
        vals = dict(vals)
        Location = self.env['rent.property.location']
        loc_id = vals.get('property_location_id')
        if loc_id:
            loc = Location.browse(loc_id)
            if loc.exists():
                vals['property_location'] = loc.name
            return vals
        text = vals.get('property_location')
        if text:
            loc = self._get_or_create_location(text)
            if loc:
                vals['property_location_id'] = loc.id
                vals['property_location'] = loc.name
        return vals

    @api.model
    def _migrate_property_locations(self):
        cr = self.env.cr
        if not column_exists(cr, 'rent_contract', 'property_location'):
            return
        self._ensure_cont_sequence()
        if not column_exists(cr, 'rent_contract', 'property_location_id'):
            return
        cr.execute(
            """
            SELECT id, property_location, property_location_id
            FROM rent_contract
            WHERE COALESCE(property_location, '') <> ''
              AND property_location_id IS NULL
            """
        )
        rows = cr.fetchall()
        for rec_id, text, _loc_id in rows:
            loc = self._get_or_create_location(text)
            if loc:
                cr.execute(
                    """
                    UPDATE rent_contract
                    SET property_location_id = %s,
                        property_location = %s
                    WHERE id = %s
                    """,
                    (loc.id, loc.name, rec_id),
                )

    @api.model
    def _migrate_landlord_to_partner(self):
        """Map stored landlord_name → res.partner on every DB upgrade. Does not drop names."""
        cr = self.env.cr
        cr.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'rent_contract' AND column_name = 'landlord_name'
            """
        )
        has_char = bool(cr.fetchone())
        Partner = self.env["res.partner"].sudo()
        for rec in self.sudo().with_context(drs_rent_all_companies=True).search([]):
            stored = ""
            if has_char:
                stored = (rec.landlord_name or "").strip()
            if rec.partner_id:
                if has_char and not stored:
                    rec.with_context(
                        skip_rent_line_rebuild=True,
                    ).write({"landlord_name": rec.partner_id.name})
                continue
            if not stored:
                continue
            partner = Partner.search([
                ("name", "=ilike", stored),
                ("company_id", "in", [rec.company_id.id, False] if rec.company_id else [False]),
            ], limit=1)
            if not partner:
                partner = Partner.create({
                    "name": stored,
                    "supplier_rank": 1,
                    "is_company": True,
                    "company_id": rec.company_id.id if rec.company_id else False,
                })
            rec.with_context(
                skip_rent_line_rebuild=True,
            ).write({"partner_id": partner.id, "landlord_name": partner.name})

    @api.model
    def _partner_from_landlord_name(self, name):
        name = (name or "").strip()
        if not name:
            return self.env["res.partner"]
        Partner = self.env["res.partner"].sudo()
        company = self.env.company
        partner = Partner.search([
            ("name", "=ilike", name),
            ("company_id", "in", [company.id, False]),
        ], limit=1)
        if not partner:
            partner = Partner.create({
                "name": name,
                "supplier_rank": 1,
                "is_company": True,
                "company_id": company.id,
            })
        elif not partner.supplier_rank:
            partner.write({"supplier_rank": 1})
        return partner

    def _sync_landlord_vals(self, vals):
        vals = dict(vals)
        partner_id = vals.get("partner_id")
        if partner_id:
            partner = self.env["res.partner"].browse(partner_id)
            if partner.exists():
                vals["landlord_name"] = partner.name
                return vals
        name = vals.get("landlord_name")
        if name:
            partner = self._partner_from_landlord_name(name)
            if partner:
                vals["partner_id"] = partner.id
                vals["landlord_name"] = partner.name
        return vals

    @api.model
    def create(self, vals):
        vals = dict(vals)
        vals.setdefault("company_id", self.env.company.id)
        vals = self._sync_location_vals(vals)
        if vals.get("ref", _("NEW")) == _("NEW"):
            seq_date = vals.get("start") or fields.Date.context_today(self)
            vals["ref"] = self.env["ir.sequence"].next_by_code(
                "rent.contract", sequence_date=seq_date
            ) or _("NEW")
        vals = self._sync_landlord_vals(vals)
        res = super(RentContract, self).create(vals)
        if res.start and res.end:
            self._create_payment_number_line_ids(res)
            self._create_monthly_rent_lines(res)
        return res

    def write(self, vals):
        if self.env.context.get("skip_rent_line_rebuild"):
            return super(RentContract, self).write(vals)
        if vals.get("partner_id"):
            partner = self.env["res.partner"].browse(vals["partner_id"])
            if partner.exists():
                vals = dict(vals, landlord_name=partner.name)
        if "property_location_id" in vals or "property_location" in vals:
            vals = self._sync_location_vals(vals)
        res = super(RentContract, self).write(vals)
        if any(key in vals for key in ("payment_numbers", "rent_yearly", "rent_monthly", "start", "end")):
            for rec in self:
                if rec.start and rec.end:
                    rec.with_context(skip_rent_line_rebuild=True)._create_payment_number_line_ids(rec)
                    rec.with_context(skip_rent_line_rebuild=True)._create_monthly_rent_lines(rec)
        return res

    def name_get(self):
        name = []
        for rec in self:
            name.append((rec.id, '%s - [%s]'%(rec.ref, rec.name)))
        return name

    def _create_payment_number_line_ids(self, contract):
        # Utility function to convert a number to its ordinal representation
        def get_ordinal(n):
            if 10 <= n % 100 <= 20:
                suffix = 'th'
            else:
                suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
            return str(n) + suffix

        # Unlink existing payment lines
        if contract.payment_number_line_ids:
            contract.payment_number_line_ids.unlink()

        # Calculate the month duration based on the number of payments
        if not contract.start or not contract.payment_numbers:
            return
        month_duration = contract.duration // contract.payment_numbers if contract.payment_numbers else 0
        payment_lines = []

        # Iterate through the number of payments
        for i in range(contract.payment_numbers):
            ordinal = get_ordinal(i + 1)

            # Calculate the payment date for each payment
            payment_date = contract.start + relativedelta(months=i * month_duration)

            payment_lines.append((0, 0, {
                'name': f'{ordinal} Payment',
                'contract_id': contract.id,
                'amount': contract.payment_amount,
                'payment_date': payment_date,
            }))

        # Update the contract with new payment lines
        contract.with_context(skip_rent_line_rebuild=True).update({'payment_number_line_ids': payment_lines})

    def _create_monthly_rent_lines(self, contract):
        if not contract.start or not contract.end:
            return
        # Unlink existing monthly rent lines
        if contract.monthly_rent_ids:
            contract.monthly_rent_ids.unlink()

        start_date = contract.start
        end_date = contract.end

        # Calculate total days in the contract period
        total_days_in_contract = (end_date - start_date).days + 1

        # Calculate daily rent based on the exact contract duration
        daily_rent = contract.rent_yearly / total_days_in_contract if total_days_in_contract else 0

        monthly_rents = []
        current_date = start_date

        while current_date <= end_date:
            # Get the last day of the current month
            month_end_day = monthrange(current_date.year, current_date.month)[1]
            month_end = current_date.replace(day=month_end_day)

            if current_date == start_date:
                # Handle first month
                if current_date.day == 1:
                    # Full month rent if contract starts on the first day of the month
                    amount = contract.rent_monthly
                    month_label = f'{current_date.strftime("%B")} {current_date.year}'
                else:
                    # Calculate number of days in the first partial month
                    days_in_first_month = (month_end - current_date).days + 1
                    amount = daily_rent * days_in_first_month
                    month_label = f'{current_date.strftime("%B")} {current_date.year} (Partial)'
            elif month_end >= end_date:
                # Handle last month
                if end_date.day == month_end.day:
                    # Full month rent if contract ends on the last day of the month
                    amount = contract.rent_monthly
                    month_label = f'{current_date.strftime("%B")} {current_date.year}'
                else:
                    # Calculate number of days in the last partial month
                    days_in_last_month = (end_date - current_date).days + 1
                    amount = daily_rent * days_in_last_month
                    month_label = f'{current_date.strftime("%B")} {current_date.year} (Partial)'
            else:
                # Normal full month rent
                amount = contract.rent_monthly
                month_label = f'{current_date.strftime("%B")} {current_date.year}'

            # Add to monthly rent lines
            monthly_rents.append((0, 0, {
                'name': f'{month_label} Rent',
                'contract_id': contract.id,
                'month': current_date.strftime('%B %Y'),
                'amount': math.ceil(amount),
            }))

            # Move to the next month
            current_date = current_date + relativedelta(months=1)
            current_date = current_date.replace(day=1)  # Move to the first day of the next month

        # Ensure the total matches the rent_yearly amount
        total_calculated_rent = sum(rent[2]['amount'] for rent in monthly_rents)

        # Adjust the last month rent to ensure total rent is exactly rent_yearly
        if total_calculated_rent != contract.rent_yearly:
            difference = contract.rent_yearly - total_calculated_rent
            last_month_rent = monthly_rents[-1][2]['amount']
            monthly_rents[-1][2]['amount'] = last_month_rent + difference

        # Create new monthly rent lines
        contract.with_context(skip_rent_line_rebuild=True).update({'monthly_rent_ids': monthly_rents})


    def _get_asset(self):
        account_id = self.env['account.move'].search([
            ('company_id', '=', self.env.company.id),
            ('rent_contract_id', '=', self.id)
        ], limit=1, order="id asc")

        assets = account_id.line_ids.mapped("asset_ids").filtered(
            lambda asset: not asset.name.startswith("VAT")
        ) if "asset_ids" in account_id.line_ids._fields else self.env["account.asset"]
        return assets

    def change_monthly_rent_ids(self):
        if 'account.asset' not in self.env:
            return
        get_all_assets = self.env['account.asset'].sudo().search([])
        for rec in self:
            if rec.is_account_move:
                asset_id = self._get_asset()
                if asset_id in get_all_assets:
                    for record in asset_id.depreciation_move_ids:
                        month = record.date.strftime("%B %Y")
                        monthly_rent_id = rec.monthly_rent_ids.filtered(lambda r: r.month == month)
                        if monthly_rent_id:
                            monthly_rent_id.sudo().write({'cost_amount': record.amount_total})



    def unlink(self):
        for rec in self:
            if rec.is_account_move:
                raise ValidationError(_("This contract is already linked to an existing bill and cannot be deleted!"))
        return super(RentContract, self).unlink()

    def action_print_pdf(self):
        data = {
            'form': self.read(),  # Read all records
            #'record': self.read(),  # Read all selected records
        }
        return self.env.ref('daily_reports_saaskul.rent_contract_report').report_action(self, data=data)

    def action_open_expense_prepaid(self):
        wizard = self.env["rent.expense.prepaid.wizard"].create({"year": "2025"})
        wizard.html_table = wizard._build_html(2025)
        return {
            "type": "ir.actions.act_window",
            "name": _("Expenses & Prepaid"),
            "res_model": "rent.expense.prepaid.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
        }

class RentContractReport(models.AbstractModel):
    _name = 'report.daily_reports_saaskul.rent_contract_report_template'
    _description = 'Rent Contract Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        ids = (id['id'] for id in data['form'])
        docs = self.env['rent.contract'].browse(ids)

        return {
            'doc_ids': docids,
            'doc_model': 'rent.contract',
            'docs': docs,
        }


class PaymentNumberLine(models.Model):
    _name = 'payment.number.line'
    _description = 'Payment Number Line'
    _rec_name = 'name'

    name = fields.Char('Name')
    contract_id = fields.Many2one('rent.contract', 'Rent', ondelete='cascade')
    amount = fields.Float('Amount')
    payment_date = fields.Date('Payment Date')



class RentMonthlyAmount(models.Model):
    _name = 'rent.monthly.amount.line'
    _description = 'Rent Monthly Amount Line'
    _rec_name = 'name'

    name = fields.Char('Label')
    contract_id = fields.Many2one('rent.contract', 'Rent' , ondelete='cascade')
    month = fields.Char('Month')
    amount = fields.Integer('Cont. Amount')
    cost_amount = fields.Integer('Cost Amount')

