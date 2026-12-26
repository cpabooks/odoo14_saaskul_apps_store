from odoo import SUPERUSER_ID, api

from . import models
from . import wizard
from . import controllers


def post_init_hook(cr, registry):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['enquiry.setup'].after_install()
