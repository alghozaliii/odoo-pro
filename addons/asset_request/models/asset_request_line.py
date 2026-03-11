# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AssetRequestLine(models.Model):
    _name = 'asset.request.line'
    _description = 'Asset Request Line Item'
    _order = 'sequence asc, id asc'

    sequence = fields.Integer(
        string='Sequence',
        default=10,
    )
    line_number = fields.Integer(
        string='No.',
        compute='_compute_line_number',
    )

    request_id = fields.Many2one(
        'asset.request',
        string='Asset Request',
        required=True,
        ondelete='cascade',
    )
    brand_id = fields.Many2one(
        'fleet.vehicle.model.brand',
        string='Product Brand',
        required=True,
    )
    model_id = fields.Many2one(
        'fleet.vehicle.model',
        string='Product Model',
        required=True,
        domain="[('brand_id', '=', brand_id)]",
    )
    quantity = fields.Integer(
        string='Quantity',
        default=1,
        required=True,
    )

    @api.depends('request_id', 'request_id.line_ids', 'request_id.line_ids.sequence')
    def _compute_line_number(self):
        requests = self.mapped('request_id')
        for request in requests:
            ordered_lines = request.line_ids.sorted(lambda line: (line.sequence, line.id))
            for idx, line in enumerate(ordered_lines, 1):
                line.line_number = idx
        for rec in self.filtered(lambda line: not line.request_id):
            rec.line_number = 0

    @api.onchange('brand_id')
    def _onchange_brand_id(self):
        """Reset model when brand changes."""
        self.model_id = False
