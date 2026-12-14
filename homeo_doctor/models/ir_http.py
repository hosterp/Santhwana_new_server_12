import logging

from odoo import models

_logger = logging.getLogger(__name__)


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def _binary_record_content(
            self, record, field='datas', filename=None,
            filename_field='name', default_mimetype='application/octet-stream'):
        # Download reads the stored attachment directly. Rebuild a missing
        # Consolidated Bill PDF here so the file shown on the form can open.
        if (
            record._name == 'discharge.billing'
            and field == 'consolidated_pdf'
            and record.status in ('paid', 'discharged')
        ):
            try:
                bill = record.with_context(skip_pdf_recover=True)
                if not bill._consolidated_pdf_available():
                    bill._store_consolidated_pdf()
                    record.invalidate_cache(fnames=['consolidated_pdf', 'consolidated_pdf_filename'])
            except Exception:
                _logger.exception(
                    'Auto-recover consolidated PDF failed for discharge %s', record.id,
                )
        return super(IrHttp, self)._binary_record_content(
            record, field=field, filename=filename,
            filename_field=filename_field, default_mimetype=default_mimetype,
        )
