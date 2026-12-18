from odoo import fields, models


class ResPartner(models.Model)
    _inherit = 'res.partner'

    customer_rank_level = fields.Integer(string="Rank Level")
