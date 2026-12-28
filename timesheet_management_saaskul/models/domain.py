# -*- coding: utf-8 -*-
from odoo.osv import expression


def domain_and(domains):
    return expression.AND([expression.normalize_domain(domain) for domain in domains])
