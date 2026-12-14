# -*- coding: utf-8 -*-
import logging
from datetime import date, datetime

from odoo import fields, models

_logger = logging.getLogger(__name__)


def _is_empty_value(value):
    return value is False or value is None


def cache_computed_value(record, field_name, value):
    """Keep a non-stored computed value on the record without writing it.

    Assigning these fields during a form read calls write(), which updates
    the bill and creates an audit log even though the value is not stored.
    """
    field = record._fields[field_name]
    record.env.cache.set(record, field, field.convert_to_cache(value, record))


def assign_stored_if_changed(record, field_name, value):
    """Assign a stored field only when the saved value would change.

    Bill totals are recomputed when a list or form is opened. Assigning a
    stored field writes the row and creates an audit log entry. Skipping
    unchanged values keeps the stored amount and avoids that write.
    """
    current = record[field_name]
    field = record._fields[field_name]
    if _stored_values_equal(field, current, value):
        return
    record[field_name] = value


def _stored_values_equal(field, current, value):
    if field.type in ('float', 'monetary'):
        try:
            return abs(float(current or 0.0) - float(value or 0.0)) < 0.00001
        except (TypeError, ValueError):
            return current == value
    if field.type == 'integer':
        if _is_empty_value(current) and _is_empty_value(value):
            return True
        if _is_empty_value(current) or _is_empty_value(value):
            return False
        try:
            return int(current) == int(value)
        except (TypeError, ValueError):
            return current == value
    if field.type == 'char':
        cur = '' if _is_empty_value(current) else str(current)
        new = '' if _is_empty_value(value) else str(value)
        if cur == new:
            return True
        if cur == '' or new == '':
            return False
        try:
            return float(cur) == float(new)
        except (TypeError, ValueError):
            return False
    return current == value


def _ensure_index(cr, name, table, columns):
    cr.execute("SELECT to_regclass(%s)", (table,))
    if not cr.fetchone()[0]:
        return
    cr.execute(
        """
        SELECT count(*)
          FROM information_schema.columns
         WHERE table_name = %s
           AND column_name = ANY(%s)
        """,
        (table, list(columns)),
    )
    if cr.fetchone()[0] != len(columns):
        return
    cols = ', '.join('"%s"' % column for column in columns)
    cr.execute(
        'CREATE INDEX IF NOT EXISTS "%s" ON "%s" (%s)' % (name, table, cols)
    )


def ensure_bill_read_indexes(cr):
    """Indexes used when bill lists look up doctors and sort bills."""
    indexes = [
        ('patient_appointment_patient_date_idx', 'patient_appointment', ('patient_id', 'appointment_date')),
        ('patient_registration_patient_date_idx', 'patient_registration', ('patient_id', 'date')),
        ('patient_registration_user_date_idx', 'patient_registration', ('user_id', 'date')),
        ('hospital_admitted_patient_patient_idx', 'hospital_admitted_patient', ('patient_id', 'admission_date')),
        ('discharged_patient_record_patient_idx', 'discharged_patient_record', ('patient_id',)),
        ('general_billing_mrd_idx', 'general_billing', ('mrd_no',)),
        ('ip_part_billing_mrd_idx', 'ip_part_billing', ('mrd_no',)),
        ('casuality_billing_mrd_idx', 'casuality_billing', ('mrd_no',)),
        ('audiology_billing_mrd_idx', 'audiology_billing', ('mrd_no',)),
        ('xray_billing_mrd_idx', 'xray_billing', ('mrd_no',)),
        ('ot_billing_mrd_idx', 'ot_billing', ('mrd_no',)),
        ('pharmacy_description_uhid_idx', 'pharmacy_description', ('uhid_id',)),
        ('doctor_lab_report_user_idx', 'doctor_lab_report', ('user_ide',)),
        ('discharge_billing_mrd_idx', 'discharge_billing', ('mrd_no',)),
        ('general_billing_order_idx', 'general_billing', ('fiscal_year_end', 'bill_sequence')),
        ('ip_part_billing_order_idx', 'ip_part_billing', ('fiscal_year_end', 'bill_sequence')),
        ('casuality_billing_order_idx', 'casuality_billing', ('fiscal_year_end', 'bill_sequence')),
        ('audiology_billing_order_idx', 'audiology_billing', ('fiscal_year_end', 'bill_sequence')),
        ('xray_billing_order_idx', 'xray_billing', ('fiscal_year_end', 'bill_sequence')),
        ('ot_billing_order_idx', 'ot_billing', ('fiscal_year_end', 'bill_sequence')),
        ('pharmacy_description_order_idx', 'pharmacy_description', ('fiscal_year_end', 'bill_sequence')),
        ('doctor_lab_report_order_idx', 'doctor_lab_report', ('fiscal_year_end', 'bill_sequence')),
        ('discharge_billing_order_idx', 'discharge_billing', ('fiscal_year_end', 'bill_sequence')),
    ]
    for name, table, columns in indexes:
        try:
            with cr.savepoint():
                _ensure_index(cr, name, table, columns)
        except Exception:
            _logger.exception('Could not create index %s on %s', name, table)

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
        ensure_bill_read_indexes(cr)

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
