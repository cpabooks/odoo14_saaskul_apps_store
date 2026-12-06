# -*- coding: utf-8 -*-

def post_init_hook(env):
    env["rent.contract"]._assign_rent_contract_companies()
    env["rent.contract"]._migrate_landlord_to_partner()
    env["rent.contract"]._migrate_property_locations()


from . import models
from . import wizard
from . import reports
