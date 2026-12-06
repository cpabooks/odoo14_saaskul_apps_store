from datetime import timedelta

from odoo import api, fields, models


class DailyGoodsConsumption(models.Model):
    _name = 'daily.goods.consumption'
    _description = 'Daily Goods Consumption'
    _order = 'consume_date desc, product_id'

    consume_date = fields.Date(required=True, index=True)
    product_id = fields.Many2one('product.product', required=True, index=True, ondelete='cascade')
    opening_qty = fields.Float(default=0.0)
    has_opening_qty = fields.Boolean(default=False)
    qty = fields.Float(default=0.0)
    req_for = fields.Char()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)

    _daily_goods_consumption_unique = models.Constraint(
        'unique(consume_date, product_id, company_id)',
        'Consumption already exists for this date and item.',
    )


class GoodsMovementDashboard(models.AbstractModel):
    _name = 'daily.goods.movement.dashboard'
    _description = 'Goods Movement Dashboard Helper'

    @api.model
    def _get_day_range(self, report_date):
        report_date = fields.Date.to_date(report_date or fields.Date.context_today(self))
        month_start = report_date.replace(day=1)
        return [month_start + timedelta(days=offset) for offset in range((report_date - month_start).days + 1)]
