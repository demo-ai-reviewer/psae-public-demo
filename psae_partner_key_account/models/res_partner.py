from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    is_key_account = fields.Boolean(string="Key Account")
