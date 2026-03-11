# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class AssetRequestApprovalMatrix(models.Model):
    _name = 'asset.request.approval.matrix'
    _description = 'Approval Matrix Configuration'
    _order = 'level asc'

    name = fields.Char(compute='_compute_name', store=True)
    level = fields.Integer(string='Level', required=True)
    role = fields.Char(string='Position / Role', required=True)
    user_id = fields.Many2one(
        'res.users',
        string='Approver',
        required=True,
    )
    delegate_user_id = fields.Many2one(
        'res.users',
        string='Delegate Approver',
    )   
    delegation_start_date = fields.Date(string='Delegation Start')
    delegation_end_date = fields.Date(string='Delegation End')

    @api.depends('level', 'role')
    def _compute_name(self):
        for rec in self:
            rec.name = f"L{rec.level} - {rec.role}" if rec.role else f"L{rec.level}"

    def write(self, vals):
        old_values_by_id = {
            rec.id: {
                'level': rec.level,
                'role': rec.role,
                'user_id': rec.user_id.id,
                'delegate_user_id': rec.delegate_user_id.id,
                'delegation_start_date': rec.delegation_start_date,
                'delegation_end_date': rec.delegation_end_date,
            }
            for rec in self
        }

        result = super().write(vals)

        sync_keys = {
            'role',
            'user_id',
            'delegate_user_id',
            'delegation_start_date',
            'delegation_end_date',
        }
        if not sync_keys.intersection(vals):
            return result

        approval_obj = self.env['asset.request.approval']
        for matrix in self:
            old_values = old_values_by_id.get(matrix.id, {})

            # Keep in-progress requests aligned with matrix changes, but never rewrite
            # completed approval history.
            linked_lines = approval_obj.search([
                ('matrix_line_id', '=', matrix.id),
                ('status', 'in', ['waiting', 'pending']),
                ('request_id.state', '=', 'waiting'),
            ])
            if linked_lines:
                linked_lines.write({
                    'role': matrix.role,
                    'user_id': matrix.user_id.id,
                    'delegated_user_id': matrix.delegate_user_id.id,
                    'delegation_start_date': matrix.delegation_start_date,
                    'delegation_end_date': matrix.delegation_end_date,
                })

            legacy_lines = approval_obj.search([
                ('matrix_line_id', '=', False),
                ('sequence', '=', old_values.get('level', matrix.level)),
                ('role', '=', old_values.get('role', matrix.role)),
                ('status', 'in', ['waiting', 'pending']),
                ('request_id.state', '=', 'waiting'),
            ])
            if legacy_lines:
                legacy_lines.write({
                    'matrix_line_id': matrix.id,
                    'role': matrix.role,
                    'user_id': matrix.user_id.id,
                    'delegated_user_id': matrix.delegate_user_id.id,
                    'delegation_start_date': matrix.delegation_start_date,
                    'delegation_end_date': matrix.delegation_end_date,
                })

        return result

    @api.model
    def get_required_level(self, brand, quantity):
        return self.env['asset.request.approval.rule'].get_required_level(brand, quantity)


class AssetRequestApprovalRule(models.Model):
    _name = 'asset.request.approval.rule'
    _description = 'Asset Request Approval Rule'
    _order = 'required_level, min_quantity, max_quantity, id'

    name = fields.Char(compute='_compute_name', store=True)
    brand_id = fields.Many2one(
        'fleet.vehicle.model.brand',
        string='Legacy Brand',
        help='Legacy single-brand field kept for backward compatibility.',
    )
    brand_ids = fields.Many2many(
        'fleet.vehicle.model.brand',
        string='Brands',
        required=True,
    )
    min_quantity = fields.Integer(string='Min Quantity', default=1, required=True)
    max_quantity = fields.Integer(
        string='Max Quantity',
        help='Set to 0 for no maximum quantity limit.',
        default=0,
        required=True,
    )
    required_level = fields.Integer(string='Required Approval Level', required=True)

    @api.depends('brand_ids', 'brand_id', 'min_quantity', 'max_quantity', 'required_level')
    def _compute_name(self):
        for rec in self:
            qty_text = '%s+' % rec.min_quantity if not rec.max_quantity else '%s-%s' % (rec.min_quantity, rec.max_quantity)
            if rec.brand_ids:
                brand_names = ', '.join(rec.brand_ids.mapped('name'))
            else:
                brand_names = rec.brand_id.name or '-'
            rec.name = '%s / Qty %s -> L%s' % (brand_names, qty_text, rec.required_level)

    @api.constrains('brand_ids', 'brand_id', 'min_quantity', 'max_quantity', 'required_level')
    def _check_quantities(self):
        for rec in self:
            if not rec.brand_ids and not rec.brand_id:
                raise ValidationError(_('Please select at least one brand.'))
            if rec.min_quantity < 1:
                raise ValidationError(_('Min Quantity must be at least 1.'))
            if rec.max_quantity and rec.max_quantity < rec.min_quantity:
                raise ValidationError(_('Max Quantity must be greater than or equal to Min Quantity.'))
            if rec.required_level < 1:
                raise ValidationError(_('Required Approval Level must be at least 1.'))

    @api.model
    def get_required_level(self, brand, quantity):
        if not brand:
            return 0

        qty = quantity or 0
        rules = self.search([
            '|',
            ('brand_ids', 'in', brand.id),
            ('brand_id', '=', brand.id),
        ], order='required_level asc, min_quantity asc, id asc')
        for rule in rules:
            if qty < rule.min_quantity:
                continue
            if rule.max_quantity and qty > rule.max_quantity:
                continue
            return rule.required_level

        # Fallback to legacy behavior if no configurable rule exists yet.
        brand_name = (brand.name or '').strip().lower()
        premium_brands = ['bmw', 'mercedes']
        standard_brands = ['honda', 'toyota', 'mitsubishi', 'mazda']
        if brand_name in standard_brands:
            return 1 if qty <= 2 else 3
        if brand_name in premium_brands:
            return 2 if qty <= 2 else 3
        return 3

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('brand_id') and not vals.get('brand_ids'):
                vals['brand_ids'] = [(4, vals['brand_id'])]
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('brand_id') and not vals.get('brand_ids'):
            vals = dict(vals)
            vals['brand_ids'] = [(4, vals['brand_id'])]
        return super().write(vals)
