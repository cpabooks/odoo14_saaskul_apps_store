# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api


def post_init_hook(cr, registry):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["rent.contract"]._assign_rent_contract_companies()
    env["rent.contract"]._migrate_landlord_to_partner()
    env["rent.contract"]._migrate_property_locations()


from . import models
from . import wizard
from . import reports
