import base64
import io
from datetime import timedelta

import xlsxwriter

from odoo import models, fields, api


class ToExpireMedicineList(models.TransientModel):
    _name = 'to.expire.medicine.list'
    _description = 'To Be Expire Medicine List'

    name = fields.Char(string="Name", default="To Be Expire Medicine")
    expiry_period = fields.Selection([
        ('30', '30 Days'),
        ('60', '60 Days'),
        ('90', '90 Days'),
        ('120', '120 Days'),
    ], string="Expiring Days")
    line_count = fields.Integer(string="Count", readonly=True)
    line_ids = fields.One2many(
        'to.expire.medicine.list.line', 'report_id', string="To Be Expire Medicines")

    @api.model
    def _to_expire_domain(self, period='empty'):
        """Same buckets as the dashboard Item To Be Expire card."""
        today = fields.Date.today()
        quantity = [('quantity', '>', 0)]
        if period == '30':
            return quantity + [
                ('exp_date', '>=', today),
                ('exp_date', '<=', today + timedelta(days=30)),
            ]
        if period == '60':
            return quantity + [
                ('exp_date', '>', today + timedelta(days=30)),
                ('exp_date', '<=', today + timedelta(days=60)),
            ]
        if period == '90':
            return quantity + [
                ('exp_date', '>', today + timedelta(days=60)),
                ('exp_date', '<=', today + timedelta(days=90)),
            ]
        if period == '120':
            return quantity + [
                ('exp_date', '>', today + timedelta(days=90)),
                ('exp_date', '<=', today + timedelta(days=120)),
            ]
        return quantity + [
            ('exp_date', '>=', today),
            ('exp_date', '<=', today + timedelta(days=120)),
        ]

    def _period_label(self):
        self.ensure_one()
        if not self.expiry_period:
            return ''
        return dict(self._fields['expiry_period'].selection).get(self.expiry_period, '')

    def _line_vals(self, entries):
        vals = []
        for index, entry in enumerate(entries, start=1):
            vals.append((0, 0, {
                'sl_no': index,
                'stock_entry_id': entry.id,
                'product_id': entry.product_id.id,
                'manf_date': entry.manf_date,
                'exp_date': entry.exp_date,
                'quantity': entry.quantity,
                'batch': entry.batch or '',
            }))
        return vals

    def _reload_lines(self, period):
        """Keep this wizard on the selected period and rebuild its lines."""
        self.ensure_one()
        entries = self.env['stock.entry'].search(
            self._to_expire_domain(period), order='id')
        self.write({
            'expiry_period': period or False,
            'line_ids': [(5, 0, 0)] + self._line_vals(entries),
            'line_count': len(entries),
        })
        return self

    @api.model
    def _build_wizard(self, period):
        wizard = self.create({'expiry_period': period or False})
        return wizard._reload_lines(period)

    def action_generate(self):
        for wizard in self:
            wizard._reload_lines(wizard.expiry_period)
        return True

    @api.onchange('expiry_period')
    def _onchange_expiry_period(self):
        period = self.expiry_period
        entries = self.env['stock.entry'].search(
            self._to_expire_domain(period), order='id')
        self.line_ids = [(5, 0, 0)]
        self.line_count = len(entries)
        self.line_ids = self._line_vals(entries)

    def _reopen(self):
        self.ensure_one()
        return {
            'name': 'To Be Expire Medicine',
            'type': 'ir.actions.act_window',
            'res_model': 'to.expire.medicine.list',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                **dict(self.env.context),
                'default_expiry_period': self.expiry_period or False,
            },
        }

    def action_show(self):
        self.ensure_one()
        # Reload in place so the selected days and count stay on this form
        # after Show / PDF / Excel.
        self._reload_lines(self.expiry_period)
        return self._reopen()

    @api.model
    def action_open_to_expire_medicine_list(self):
        period = self.env.context.get('default_expiry_period') or False
        return self._build_wizard(period)._reopen()

    def action_print_pdf(self):
        self.ensure_one()
        period = self.expiry_period
        # Reload on this same wizard so Count stays on the selected period,
        # then use the normal report action (auto download, no new tab).
        self._reload_lines(period)
        return self.env.ref(
            'homeo_doctor.action_report_to_expire_medicine_list'
        ).report_action(self)

    def action_print_excel(self):
        self.ensure_one()
        period = self.expiry_period
        self._reload_lines(period)

        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet('To Be Expire Medicine')
        title_fmt = workbook.add_format({
            'bold': True, 'font_size': 14, 'align': 'center', 'valign': 'vcenter',
        })
        header_fmt = workbook.add_format({
            'bold': True, 'border': 1, 'align': 'center', 'bg_color': '#D9E2F3',
        })
        cell_fmt = workbook.add_format({'border': 1, 'align': 'left'})
        center_fmt = workbook.add_format({'border': 1, 'align': 'center'})
        qty_fmt = workbook.add_format({'border': 1, 'align': 'right'})

        title = 'To Be Expire Medicine'
        if self._period_label():
            title = '%s - %s' % (title, self._period_label())
        sheet.merge_range(0, 0, 0, 5, title, title_fmt)
        sheet.set_row(0, 22)
        headers = [
            'SL No', 'Medicine Name', 'Manufacturing Date',
            'Expiry Date', 'Stock Quantity', 'Batch Number',
        ]
        for col, header in enumerate(headers):
            sheet.write(2, col, header, header_fmt)

        for row, line in enumerate(self.line_ids.sorted('sl_no'), start=3):
            sheet.write(row, 0, line.sl_no, center_fmt)
            sheet.write(row, 1, line.product_id.display_name or '', cell_fmt)
            sheet.write(row, 2, self._format_date(line.manf_date), center_fmt)
            sheet.write(row, 3, self._format_date(line.exp_date), center_fmt)
            sheet.write(row, 4, self._qty_value(line.quantity), qty_fmt)
            sheet.write(row, 5, line.batch or '', center_fmt)

        sheet.set_column(0, 0, 10)
        sheet.set_column(1, 1, 36)
        sheet.set_column(2, 3, 22)
        sheet.set_column(4, 4, 16)
        sheet.set_column(5, 5, 18)
        workbook.close()
        output.seek(0)

        attachment = self.env['ir.attachment'].create({
            'name': 'To_Be_Expire_Medicine.xlsx',
            'type': 'binary',
            'datas': base64.b64encode(output.read()),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        # New tab download keeps this wizard open on the same filtered count.
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'new',
        }

    @staticmethod
    def _format_date(value):
        return value.strftime('%d-%m-%Y') if value else ''

    @staticmethod
    def _qty_value(quantity):
        quantity = quantity or 0.0
        if float(quantity).is_integer():
            return int(quantity)
        return quantity


class ToExpireMedicineListLine(models.TransientModel):
    _name = 'to.expire.medicine.list.line'
    _description = 'To Be Expire Medicine List Line'
    _order = 'sl_no asc'

    report_id = fields.Many2one('to.expire.medicine.list', string="Report", ondelete='cascade')
    stock_entry_id = fields.Many2one('stock.entry', string="Stock Entry")
    sl_no = fields.Integer(string="SL No")
    product_id = fields.Many2one('product.product', string="Medicine Name")
    manf_date = fields.Date(string="Manufacturing Date")
    exp_date = fields.Date(string="Expiry Date")
    quantity = fields.Float(string="Stock Quantity")
    batch = fields.Char(string="Batch Number")
