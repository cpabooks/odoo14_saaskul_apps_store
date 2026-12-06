# -*- coding: utf-8 -*-
{
    'name': 'Daily Reports - Sales, Invoices, Goods Movement, Transactions & Rent Contracts',
    'summary': 'Daily business reports for Odoo: daily invoice, sales analysis, goods in/out dashboards, daily transactions and a daily control report with PDF and Excel export, plus rent contracts with prepaid rent schedules.',
    'description': """
Daily Reports
=============
One menu for the reports a manager checks every day.

* Daily Invoice Report: customer and vendor invoices for any date range
* Daily Sales Analysis: sales by day, customer and product
* Daily Goods Report with Goods In and Goods Out dashboards
* Daily Transaction Report: cash, bank and journal movements
* Daily Control Report wizard with PDF and Excel (xlsx) export
* Rent Contracts: landlord, property location, payment numbers, monthly
  amounts and a Rent Expenses Prepaid schedule with Excel export
* Multi-company aware

Keywords: daily report, daily sales report, daily invoice report, goods in
goods out, daily transaction report, daily control report, rent contract,
prepaid rent, Odoo 19.
""",
    'version': '19.0.1.0.0',
    'category': 'Accounting',
    'author': 'Saaskul',
    'website': 'https://saaskul.com',
    'live_test_url': 'https://saaskul.com/contactus?name=Live%20Preview%20-%20Daily%20Reports',
    'support': 'info.cpabooks@gmail.com',
    'license': 'OPL-1',
    'price': 20.00,
    'currency': 'USD',
    'images': [
        'static/description/banner.png',
    ],
    'depends': ['account', 'purchase'],
    'data': [
        'security/ir.model.access.csv',
        'security/rent_contract_security.xml',
        'views/daily_invoice_report.xml',
        'views/daily_goods_report_view.xml',
        'views/daily_transaction_report_view.xml',
        'views/daily_sales_analysis_view.xml',
        'views/sequences.xml',
        'views/rent_contract_view.xml',
        'wizard/rent_expense_prepaid_wizard_view.xml',
        'views/account_move_veiw_inherit.xml',
        'wizard/daily_control_report_wizard_view.xml',
        'reports/reports.xml',
        'reports/daily_control_report_template.xml',
        'reports/daily_goods_report_template.xml',
        'reports/daily_invoice_report_template.xml',
        'reports/daily_transaction_report_template.xml',
        'reports/daily_sales_analysis_report_template.xml',
        'reports/rent_contract_report_template.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'daily_reports_saaskul/static/src/css/dc_readonly_html.css',
            'daily_reports_saaskul/static/src/css/daily_goods_dashboard.css',
            'daily_reports_saaskul/static/src/xml/*.xml',
            'daily_reports_saaskul/static/src/js/*.js',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'auto_install': False,
}
