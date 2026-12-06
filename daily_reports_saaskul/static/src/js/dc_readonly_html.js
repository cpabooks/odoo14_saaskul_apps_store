odoo.define("daily_reports_saaskul.readonly_html", function (require) {
    "use strict";

    /**
     * Daily Control Report previews.
     * Community maps widget "html" → FieldText (.text()), so markup shows as plain text.
     */
    var AbstractField = require("web.AbstractField");
    var fieldRegistry = require("web.field_registry");

    function decodeHtmlMarkup(value) {
        value = value || "";
        if (
            value.indexOf("<div") !== -1 ||
            value.indexOf("<table") !== -1 ||
            value.indexOf("<style") !== -1
        ) {
            return value;
        }
        if (value.indexOf("&lt;") === -1) {
            return value;
        }
        return $("<textarea/>").html(value).text();
    }

    function paintHtml($el, value) {
        if (!$el || !$el.length) {
            return;
        }
        var html = decodeHtmlMarkup(String(value || ""));
        if ($el.is("textarea")) {
            var $host = $(
                '<div class="o_field_widget o_field_dc_readonly_html o_readonly"/>'
            );
            $host.attr("name", $el.attr("name") || "");
            $('<div class="dc_readonly_html"/>').html(html).appendTo($host);
            $el.replaceWith($host);
            return $host;
        }
        $el.empty();
        $el.removeClass("o_field_text o_field_html").addClass(
            "o_field_dc_readonly_html o_readonly"
        );
        $('<div class="dc_readonly_html"/>').html(html).appendTo($el);
        return $el;
    }

    var FieldDcReadonlyHtml = AbstractField.extend({
        className: "o_field_dc_readonly_html",
        supportedFieldTypes: ["html", "char", "text"],
        formatType: "html",
        _render: function () {
            paintHtml(this.$el, this.value);
        },
        _renderEdit: function () {
            paintHtml(this.$el, this.value);
        },
        _renderReadonly: function () {
            paintHtml(this.$el, this.value);
        },
    });

    if (fieldRegistry.contains("dc_readonly_html")) {
        fieldRegistry.map.dc_readonly_html = FieldDcReadonlyHtml;
    } else {
        fieldRegistry.add("dc_readonly_html", FieldDcReadonlyHtml);
    }

    return FieldDcReadonlyHtml;
});
