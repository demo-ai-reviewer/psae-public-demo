from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    preferred_channel_language = fields.Char(string="Preferred Language for Calls")
