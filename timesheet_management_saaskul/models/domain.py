# -*- coding: utf-8 -*-
from odoo.fields import Domain


def domain_and(domains):
    return list(Domain.AND([Domain(domain) for domain in domains]))
