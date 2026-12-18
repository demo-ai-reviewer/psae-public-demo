from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    payment_preference = fields.Selection(
        selection=[
            ('cash', "Cash"),
            ('transfer', "Bank Transfer"),
            ('card', "Card"),
        ],
        string="Payment Preference",
    )
