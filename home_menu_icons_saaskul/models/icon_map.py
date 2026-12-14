# -*- coding: utf-8 -*-
"""Menu xmlid -> PNG under this module's static/description/."""

ICON_SET_MODULE = 'home_menu_icons_saaskul'

# Root (Home screen) menus of standard Odoo apps, Community and Enterprise.
# Missing xmlids are skipped safely when the owning app is not installed.
HOME_MENU_ICONS = {
    'mail.menu_root_discuss': 'static/description/discuss.png',
    'calendar.mail_menu_calendar': 'static/description/calendar.png',
    'note.menu_note_notes': 'static/description/notes.png',
    'contacts.menu_contacts': 'static/description/contacts.png',
    'crm.crm_menu_root': 'static/description/crm.png',
    'sale.sale_menu_root': 'static/description/sales.png',
    'sale_subscription.menu_sale_subscription_root': 'static/description/subscriptions.png',
    'utm.menu_link_tracker_root': 'static/description/link_tracker.png',
    'website.menu_website_configuration': 'static/description/website.png',
    'documents.menu_root': 'static/description/documents.png',
    'sign.menu_document': 'static/description/sign.png',
    'purchase.menu_purchase_root': 'static/description/purchase.png',
    'planning.planning_menu_root': 'static/description/planning.png',
    'helpdesk.menu_helpdesk_root': 'static/description/helpdesk.png',
    'stock.menu_stock_root': 'static/description/inventory.png',
    'mrp.menu_mrp_root': 'static/description/manufacturing.png',
    'approvals.approvals_menu_root': 'static/description/approvals.png',
    'account_accountant.menu_accounting': 'static/description/accounting.png',
    'account.menu_finance': 'static/description/accounting.png',
    'hr_work_entry_contract.menu_hr_payroll_root': 'static/description/payroll.png',
    'project.menu_main_pm': 'static/description/project.png',
    'quality_control.menu_quality_root': 'static/description/quality.png',
    'hr_timesheet.timesheet_menu_root': 'static/description/timesheets.png',
    'industry_fsm.fsm_menu_root': 'static/description/field_service.png',
    'hr.menu_hr_root': 'static/description/employees.png',
    'hr_recruitment.menu_hr_recruitment_root': 'static/description/recruitment.png',
    'hr_attendance.menu_hr_attendance_root': 'static/description/attendances.png',
    'hr_holidays.menu_hr_holidays_root': 'static/description/time_off.png',
    'hr_expense.menu_hr_expense_root': 'static/description/expenses.png',
    'maintenance.menu_maintenance_title': 'static/description/maintenance.png',
    'base.menu_management': 'static/description/apps.png',
    'base.menu_administration': 'static/description/settings.png',
    'base.menu_board_root': 'static/description/dashboard.png',
    'spreadsheet_dashboard.spreadsheet_dashboard_menu_root': 'static/description/dashboard.png',
}

# Files in static/description that are listing artwork, never menu icons.
LISTING_FILES = {'icon.png', 'banner.png'}
