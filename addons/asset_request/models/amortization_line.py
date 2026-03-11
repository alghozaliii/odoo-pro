# -*- coding: utf-8 -*-
from odoo import fields, models


class AssetRequestAmortizationLine(models.Model):
    _name = 'asset.request.amortization.line'
    _description = 'Asset Request Amortization Line'
    _order = 'sequence asc, id asc'

    leasing_id = fields.Many2one(
        'asset.request.leasing',
        string='Leasing',
        ondelete='cascade',
        index=True,
    )
    request_id = fields.Many2one(
        'asset.request',
        string='Asset Request',
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(
        string='Month #',
        required=True,
    )
    date = fields.Date(
        string='Month',
        required=True,
    )
    interest_rate = fields.Float(
        string='Interest Rate',
        digits=(16, 8),
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='request_id.currency_id',
        store=True,
        readonly=True,
    )
    payment_amount = fields.Monetary(
        string='Payment',
        currency_field='currency_id',
    )
    interest_amount = fields.Monetary(
        string='Interest Amount',
        currency_field='currency_id',
    )
    principal_amount = fields.Monetary(
        string='Net Deduction',
        currency_field='currency_id',
    )
    balance_amount = fields.Monetary(
        string='Remaining Balance',
        currency_field='currency_id',
    )
    move_id = fields.Many2one(
        'account.move',
        string='Vendor Bill',
        readonly=True,
        copy=False,
    )
    move_state = fields.Selection(
        related='move_id.state',
        string='Bill Status',
        readonly=True,
    )

    def action_create_vendor_bill(self):
        self.ensure_one()
        return self.leasing_id._create_vendor_bill_for_line(self)