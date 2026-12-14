# -*- coding: utf-8 -*-
import logging

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Apply icon pack after install; never raise (missing apps are skipped)."""
    try:
        updated = env['ir.ui.menu'].apply_home_menu_icons_saaskul()
        _logger.info('Home Menu Icon Pack: post_init applied %s menu icon(s)', updated)
    except Exception:
        _logger.exception('Home Menu Icon Pack: post_init apply failed (non-fatal)')
