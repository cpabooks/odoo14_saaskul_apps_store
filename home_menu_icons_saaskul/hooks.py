# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)


def post_init_hook(cr, registry):
    """Apply icon pack after install; never raise (missing apps are skipped)."""
    from odoo import api, SUPERUSER_ID

    try:
        env = api.Environment(cr, SUPERUSER_ID, {})
        updated = env['ir.ui.menu'].apply_home_menu_icons_saaskul()
        _logger.info(
            'Home Menu Icon Pack: post_init applied %s menu icon(s)',
            updated,
        )
    except Exception:
        _logger.exception(
            'Home Menu Icon Pack: post_init apply failed (non-fatal)'
        )
