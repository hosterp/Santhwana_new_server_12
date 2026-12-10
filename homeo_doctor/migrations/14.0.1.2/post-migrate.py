# -*- coding: utf-8 -*-
"""Freeze the doctor of bills dated on/after 2026-12-09.

``bb775c1`` added ``store=True`` to the computed doctor fields, but the column
had not been written since the field became non-stored (~June 2026), so newer
bills showed a blank doctor.  The fix restores the live computation for older
bills and stores the resolved doctor only for bills dated on/after the cut-off
(``doctor_freeze`` / ``doctor_frozen``).

This migration fills the new freeze fields once for the bills that were
already dated on/after the cut-off, so they are protected immediately.  Older
bills are left untouched and keep the legacy live lookup.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

FREEZE_FROM = '2026-12-09'

MODELS = [
    ('general.billing', 'doctor', 'bill_date'),
    ('ip.part.billing', 'doctor', 'bill_date'),
    ('casuality.billing', 'doctor', 'bill_date'),
    ('audiology.billing', 'doctor', 'bill_date'),
    ('xray.billing', 'doctor', 'bill_date'),
    ('pharmacy.description', 'doctor_name', 'date'),
    ('doctor.lab.report', 'doctor_id', 'date'),
]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model_name, doctor_field, date_field in MODELS:
        model = env[model_name]
        records = model.search([(date_field, '>=', FREEZE_FROM)])
        frozen = 0
        for rec in records:
            doctor = rec[doctor_field]
            if not doctor:
                continue
            cr.execute(
                'UPDATE %s SET doctor_freeze = %%s, doctor_frozen = true WHERE id = %%s' % model._table,
                (doctor.id, rec.id),
            )
            frozen += 1
        _logger.info(
            "doctor freeze: %s frozen %s of %s bills dated on/after %s",
            model_name, frozen, len(records), FREEZE_FROM,
        )
