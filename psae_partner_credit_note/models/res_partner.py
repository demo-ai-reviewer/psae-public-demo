from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    credit_remark = fields.Text(string="Credit Remark")