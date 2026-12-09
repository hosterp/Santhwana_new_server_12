# -*- coding: utf-8 -*-
"""Migrate legacy audiology discounts to the new total logic.

Before this version the audiology billing form always subtracted
``discount`` as a rupee amount, while ``discount_type`` defaulted to
``percentage``. As a result every historical bill stores an amount in
``discount`` but is tagged as a percentage discount.

The new total calculation respects ``discount_type``, so those legacy
rows must be marked as ``amount`` or their totals are computed as
``gross * discount / 100`` (usually a huge negative number).

This migration is idempotent: rows already set to ``amount`` are left
untouched.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        UPDATE audiology_billing
           SET discount_type = 'amount'
         WHERE discount_type = 'percentage'
    """)
    if cr.rowcount:
        _logger.info(
            "audiology billing: converted %s legacy percentage discounts to amount",
            cr.rowcount,
        )
