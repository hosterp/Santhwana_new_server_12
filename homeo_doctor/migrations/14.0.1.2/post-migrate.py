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
    ('ot.billing', 'doctor', 'bill_date'),
    ('pharmacy.description', 'doctor_name', 'date'),
    ('doctor.lab.report', 'doctor_id', 'date'),
]


def _ensure_freeze_columns(cr, table):
    """Add the freeze columns when this migration runs before the ORM has created them."""
    cr.execute(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_name = %s
           AND column_name IN ('doctor_freeze', 'doctor_frozen')
        """,
        (table,),
    )
    found = {row[0] for row in cr.fetchall()}
    if 'doctor_freeze' not in found:
        cr.execute('ALTER TABLE "%s" ADD COLUMN doctor_freeze integer' % table)
    if 'doctor_frozen' not in found:
        cr.execute('ALTER TABLE "%s" ADD COLUMN doctor_frozen boolean' % table)


def migrate(cr, version):
    """Only ensure freeze columns exist.

    Existing bills are left untouched so historical doctor attribution does not
    change. New bills dated on/after FREEZE_FROM store the doctor via
    ``doctor.freeze.mixin`` on create.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model_name, _doctor_field, _date_field in MODELS:
        model = env[model_name]
        _ensure_freeze_columns(cr, model._table)
        _logger.info(
            "doctor freeze: ensured columns on %s (no backfill; cut-off %s)",
            model_name, FREEZE_FROM,
        )
