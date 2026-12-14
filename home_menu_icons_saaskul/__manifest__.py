# -*- coding: utf-8 -*-
{
    'name': 'Home Menu Icon Pack',
    'version': '14.0.1.0.0',
    'category': 'Extra Tools',
    'summary': 'One consistent flat icon set for 60+ Odoo apps on the Home menu, applied automatically on install',
    'description': """
Home Menu Icon Pack
===================
Replaces the Home menu icons of installed apps with one consistent,
modern icon set. Depends only on base: apps that are not installed are
skipped and every icon is re-applied on install and on upgrade.
    """,
    'author': 'Saaskul',
    'website': 'https://saaskul.com',
    'live_test_url': 'https://saaskul.com/contactus?name=Live%20Preview%20-%20Home%20Menu%20Icon%20Pack',
    'support': 'info.cpabooks@gmail.com',
    'license': 'OPL-1',
    'price': 19.00,
    'currency': 'USD',
    'depends': ['base'],
    'data': ['data/apply_icons.xml'],
    'images': ['static/description/banner.png'],
    'installable': True,
    'application': False,
    'auto_install': False,
    'post_init_hook': 'post_init_hook',
}
