# -*- coding: utf-8 -*-
import logging
import os
import re

from odoo import api, models
from odoo.modules.module import get_module_path

from .icon_map import HOME_MENU_ICONS, ICON_SET_MODULE, LISTING_FILES

_logger = logging.getLogger(__name__)


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    def _register_hook(self):
        """Apps installed after this pack get their icon on the next registry load."""
        res = super()._register_hook()
        try:
            self.with_context(home_menu_icons_saaskul_only_missing=True).apply_home_menu_icons_saaskul()
        except Exception:
            _logger.debug('Home Menu Icon Pack: register hook skipped', exc_info=True)
        return res

    @api.model
    def apply_home_menu_icons_saaskul(self):
        """
        Point Home (root) menus at PNGs in this icon-set module only.

        Mapped xmlids use their PNG. Unmapped roots: match menu name to a PNG
        in this pack, else the app keeps its own icon.
        Never copy Community/Enterprise/other-module icons.
        """
        try:
            module_path = get_module_path(ICON_SET_MODULE)
        except Exception:
            _logger.exception('Home Menu Icon Pack: get_module_path failed')
            return 0

        if not module_path:
            _logger.warning('Home Menu Icon Pack: module path not found for %s', ICON_SET_MODULE)
            return 0

        dest_dir = os.path.join(module_path, 'static', 'description')

        only_missing = self.env.context.get('home_menu_icons_saaskul_only_missing')

        def _set_web_icon(menu, rel_path):
            web_icon = '%s,%s' % (ICON_SET_MODULE, rel_path)
            if only_missing and menu.web_icon == web_icon:
                return
            if menu.web_icon == web_icon and menu.web_icon_data:
                menu.sudo().write({'web_icon': False})
            menu.sudo().write({'web_icon': web_icon})

        updated = 0
        skipped = 0
        mapped_ids = set()
        for xmlid, rel_path in HOME_MENU_ICONS.items():
            try:
                rel_path = (rel_path or '').strip().replace('\\', '/')
                full_path = os.path.join(module_path, *rel_path.split('/'))
                if not os.path.isfile(full_path):
                    skipped += 1
                    continue

                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if not menu:
                    skipped += 1
                    continue
                try:
                    if not menu.exists():
                        skipped += 1
                        continue
                except Exception:
                    skipped += 1
                    continue

                _set_web_icon(menu, rel_path)
                mapped_ids.add(menu.id)
                updated += 1
            except Exception:
                skipped += 1
                _logger.debug(
                    'Home Menu Icon Pack: skip %s (module not installed or write failed)',
                    xmlid,
                    exc_info=True,
                )
                continue

        png_by_slug = {}
        if os.path.isdir(dest_dir):
            for fname in os.listdir(dest_dir):
                if not fname.lower().endswith('.png'):
                    continue
                if fname.lower() in LISTING_FILES:
                    continue
                slug = re.sub(r'[^a-z0-9]+', '', os.path.splitext(fname)[0].lower())
                png_by_slug[slug] = 'static/description/%s' % fname

        roots = self.sudo().search([('parent_id', '=', False)])
        for menu in roots:
            if menu.id in mapped_ids:
                continue
            # Unmapped apps: only a menu whose name matches an icon file
            # (e.g. "Requisitions") is changed; any other app keeps its own icon.
            slug = re.sub(r'[^a-z0-9]+', '', (menu.name or '').lower())
            rel_path = png_by_slug.get(slug) if slug else False
            if not rel_path:
                continue
            try:
                _set_web_icon(menu, rel_path)
                updated += 1
            except Exception:
                skipped += 1
                continue

        try:
            if updated:
                self.env.registry.clear_cache()
        except Exception:
            _logger.debug('Home Menu Icon Pack: clear_caches skipped', exc_info=True)

        _logger.info(
            'Home Menu Icon Pack: updated=%s skipped=%s',
            updated,
            skipped,
        )
        return updated

    @api.model
    def _import_root_menu_icons_into_set(self, icon_set_path):
        """Disabled: pack uses only its own PNGs (no Community/Enterprise copy)."""
        return 0
