import base64
import io

import xlsxwriter

from odoo import models, fields, api


class ExpiredMedicineList(models.TransientModel):
    _name = 'expired.medicine.list'
    _description = 'Expired Medicine List'

    name = fields.Char(string="Name", default="Expired Medicine List")
    line_count = fields.Integer(string="Count", readonly=True)
    line_ids = fields.One2many(
        'expired.medicine.list.line', 'report_id', string="Expired Medicines")

    @api.model
    def _expired_domain(self):
        """Same records as the dashboard Expired Medicines card."""
        today = fields.Date.today()
        return [('exp_date', '<', today), ('quantity', '>', 0)]

    def action_generate(self):
        self.line_ids.unlink()
        entries = self.env['stock.entry'].search(self._expired_domain(), order='id')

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
        self.write({'line_ids': vals, 'line_count': len(entries)})
        return True

    @api.model
    def action_open_expired_medicine_list(self):
        wizard = self.create({})
        wizard.action_generate()
        return {
            'name': 'Expired Medicine List',
            'type': 'ir.actions.act_window',
            'res_model': 'expired.medicine.list',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_print_pdf(self):
        self.ensure_one()
        return self.env.ref(
            'homeo_doctor.action_report_expired_medicine_list'
        ).report_action(self)

    def action_print_excel(self):
        self.ensure_one()
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet('Expired Medicine List')
        title_fmt = workbook.add_format({
            'bold': True, 'font_size': 14, 'align': 'center', 'valign': 'vcenter',
        })
        header_fmt = workbook.add_format({
            'bold': True, 'border': 1, 'align': 'center', 'bg_color': '#D9E2F3',
        })
        cell_fmt = workbook.add_format({'border': 1, 'align': 'left'})
        center_fmt = workbook.add_format({'border': 1, 'align': 'center'})
        qty_fmt = workbook.add_format({'border': 1, 'align': 'right'})

        sheet.merge_range(0, 0, 0, 5, 'Expired Medicine List', title_fmt)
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
            'name': 'Expired_Medicine_List.xlsx',
            'type': 'binary',
            'datas': base64.b64encode(output.read()),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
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


class ExpiredMedicineListLine(models.TransientModel):
    _name = 'expired.medicine.list.line'
    _description = 'Expired Medicine List Line'
    _order = 'sl_no asc'

    report_id = fields.Many2one('expired.medicine.list', string="Report", ondelete='cascade')
    stock_entry_id = fields.Many2one('stock.entry', string="Stock Entry")
    sl_no = fields.Integer(string="SL No")
    product_id = fields.Many2one('product.product', string="Medicine Name")
    manf_date = fields.Date(string="Manufacturing Date")
    exp_date = fields.Date(string="Expiry Date")
    quantity = fields.Float(string="Stock Quantity")
    batch = fields.Char(string="Batch Number")
