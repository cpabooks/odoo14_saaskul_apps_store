odoo.define('timesheet_management_saaskul.hours', function (require) {
    'use strict';

    const core = require('web.core');
    const _t = core._t;

    const CODES = {
        A: 'A', ABS: 'A', M: 'M', ML: 'M', H: 'H', OFF: 'OFF',
        J: 'JOINING', JOIN: 'JOINING', JOINING: 'JOINING', R: 'REMOVED', REMOVE: 'REMOVED', REMOVED: 'REMOVED',
    };
    const LABELS = {JOINING: 'J', REMOVED: 'R'};

    function format(value) {
        const minutes = Math.round(Math.abs(value || 0) * 60);
        return `${value < 0 && minutes ? '-' : ''}${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}`;
    }
    // 10:45 and 10.75 are the same time
    function parse(text) {
        const typed = String(text === undefined || text === null ? '' : text).trim();
        if (!typed) {
            return 0;
        }
        const clock = /^(\d*):(\d{1,2})$/.exec(typed);
        if (clock) {
            if (Number(clock[2]) > 59) {
                throw new Error(_t('After the colon are minutes, 00 to 59. For 10.75 hours write 10.75 or 10:45'));
            }
            return Number(clock[1] || 0) + Number(clock[2]) / 60;
        }
        if (!/^(\d+([.,]\d*)?|[.,]\d+)$/.test(typed)) {
            throw new Error(_.str.sprintf(_t("'%s' is not correct, write 10:45 or 10.75"), typed));
        }
        return Number(typed.replace(',', '.'));
    }
    // Text of a grid cell: {value, code, label}
    function parseCell(text) {
        const code = CODES[String(text || '').trim().toUpperCase()];
        if (code) {
            return {value: 0, code, label: LABELS[code] || code};
        }
        const value = parse(text);
        if (value > 24) {
            throw new Error(_t('A day has 24 hours'));
        }
        return {value, code: false, label: ''};
    }

    return {format, parse, parseCell};
});
