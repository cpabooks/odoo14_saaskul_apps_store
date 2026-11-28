# -*- coding: utf-8 -*-
{
    'name': 'App Sidebar Navigation - Community Left Menu',
    'summary': 'Permanent left sidebar with every installed app, searchable menus and nested sub-menus for Odoo 14 Community. No web_enterprise needed.',
    'description': """
App Sidebar Navigation
======================
A fixed left sidebar for Odoo 14 Community that lists every installed app.
Search apps and menu items, open sub-menus in place, and switch back to the
standard top menu with one click. Depends only on the web module and does
not use or copy web_enterprise.
    """,
    'author': 'Saaskul',
    'website': 'https://saaskul.com',
    'live_test_url': 'https://saaskul.com/contactus?name=Live%20Preview%20-%20App%20Sidebar%20Navigation',
    'support': 'info.cpabooks@gmail.com',
    'category': 'Productivity',
    'version': '14.0.1.0.0',
    'license': 'OPL-1',
    'price': 15.00,
    'currency': 'USD',
    'images': [
        'static/description/banner.png',
    ],
    'depends': ['web'],
    'data': [
        'views/assets.xml',
    ],
    'qweb': [
        'static/src/xml/sidebar.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
