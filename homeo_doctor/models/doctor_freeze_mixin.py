# -*- coding: utf-8 -*-
from datetime import date, datetime

from odoo import fields, models

# Bills dated before this day keep the legacy (live) doctor lookup and are not
# rewritten. Bills on or after this day store the resolved doctor once at create
# time, so a same-day revisit cannot overwrite that bill's doctor.
DOCTOR_FREEZE_FROM = date(2026, 12, 9)


class DoctorFreezeMixin(models.AbstractModel):
    _name = 'doctor.freeze.mixin'
    _description = 'Frozen Doctor on Bills'

    doctor_freeze = fields.Many2one(
        'doctor.profile', string='Frozen Doctor', copy=False, readonly=True,
        help='Doctor stored with the bill. Used only for bills dated on or after '
             'the freeze cut-off; historical bills keep the live lookup.',
    )
    doctor_frozen = fields.Boolean(
        string='Doctor Frozen', copy=False, readonly=True, default=False,
        help='Set when the doctor was stored with the bill.',
    )

    # Overridden by the models inheriting this mixin.
    _doctor_field = 'doctor'
    _doctor_date_field = 'bill_date'

    def _doctor_freeze_applies(self):
        """Return True for bills dated on or after the freeze cut-off."""
        self.ensure_one()
        bill_date = self[self._doctor_date_field]
        if isinstance(bill_date, datetime):
            bill_date = bill_date.date()
        return bool(bill_date) and bill_date >= DOCTOR_FREEZE_FROM

    def _doctor_freeze_vals(self, doctor_id):
        return {'doctor_freeze': doctor_id or False, 'doctor_frozen': True}

    def _freeze_doctor_on_create(self):
        """Store the resolved doctor of a newly created bill (new period only)."""
        for rec in self:
            if not rec._doctor_freeze_applies():
                continue
            field_name = rec._doctor_field
            doctor = rec[field_name]
            # A new form often sends the computed doctor as empty. That value
            # stays in cache and blocks the lookup, so clear it and resolve again.
            if not doctor:
                rec.invalidate_cache([field_name], rec.ids)
                doctor = rec[field_name]
            if doctor:
                models.Model.write(rec, rec._doctor_freeze_vals(doctor.id))
        return self

    def _register_hook(self):
        """Create freeze columns if code was deployed before the module upgrade."""
        super()._register_hook()
        cr = self.env.cr
        tables = [
            'general_billing',
            'ip_part_billing',
            'casuality_billing',
            'audiology_billing',
            'xray_billing',
            'ot_billing',
            'pharmacy_description',
            'doctor_lab_report',
        ]
        for table in tables:
            cr.execute("SELECT to_regclass(%s)", (table,))
            if not cr.fetchone()[0]:
                continue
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
                cr.execute(
                    'ALTER TABLE "%s" ADD COLUMN doctor_frozen boolean DEFAULT false' % table
                )

    def _sync_doctor_freeze(self, vals):
        """Keep the frozen doctor in sync with an explicit doctor edit."""
        if self._doctor_field not in vals:
            return self
        value = vals[self._doctor_field]
        if isinstance(value, (list, tuple)):
            value = value[0][2] if value and value[0][0] == 6 else False
        for rec in self:
            if rec._doctor_freeze_applies():
                models.Model.write(rec, rec._doctor_freeze_vals(value))
        return self
