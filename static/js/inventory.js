/*
 * Inventario: máscara y validación del campo «IP o rango».
 *
 * Solo permite dígitos, puntos, guiones y barras para que no se puedan
 * escribir letras ni otros caracteres. Al enviar, valida una IPv4 suelta, un
 * rango inclusivo «inicio-fin» o un CIDR; el servidor vuelve a validar con
 * `pin_target` antes de guardar.
 */
(function () {
    'use strict';

    var OCTET = '(?:25[0-5]|2[0-4]\\d|1\\d{2}|[1-9]?\\d)';
    var IPV4 = new RegExp('^' + OCTET + '(?:\\.' + OCTET + '){3}$');
    var RANGE = new RegExp(
        '^(' + OCTET + '(?:\\.' + OCTET + '){3})-(' +
        OCTET + '(?:\\.' + OCTET + '){3})$'
    );
    var CIDR = new RegExp(
        '^(' + OCTET + '(?:\\.' + OCTET + '){3})/(3[0-2]|[12]?\\d)$'
    );

    function ipv4ToInt(value) {
        return value.split('.').reduce(function (total, part) {
            return total * 256 + parseInt(part, 10);
        }, 0);
    }

    function entryError(value) {
        var text = (value || '').trim();
        if (!text) {
            return 'Escribe una IP o un rango.';
        }
        if (IPV4.test(text)) {
            return '';
        }
        var range = RANGE.exec(text);
        if (range) {
            if (ipv4ToInt(range[1]) > ipv4ToInt(range[2])) {
                return 'El inicio del rango no puede ser mayor que el fin.';
            }
            return '';
        }
        if (CIDR.test(text)) {
            return '';
        }
        return 'Formato no válido. Usa 10.0.0.5, 10.0.0.1-10.0.0.20 o 10.0.0.0/24.';
    }

    function sanitize(value) {
        return (value || '').replace(/[^0-9./-]/g, '');
    }

    function attach(input) {
        input.addEventListener('input', function () {
            var clean = sanitize(input.value);
            if (clean !== input.value) {
                input.value = clean;
            }
            input.setCustomValidity(entryError(clean));
        });
        input.addEventListener('blur', function () {
            input.setCustomValidity(entryError(input.value));
        });
        if (input.form) {
            input.form.addEventListener('submit', function (event) {
                input.setCustomValidity(entryError(input.value));
                if (!input.checkValidity()) {
                    event.preventDefault();
                    input.reportValidity();
                }
            });
        }
        input.setCustomValidity(entryError(input.value));
    }

    document.querySelectorAll('[data-ip-target]').forEach(attach);
})();
