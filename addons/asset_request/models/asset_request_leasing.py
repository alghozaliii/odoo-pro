# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class AssetRequestLeasing(models.Model):
    _name = 'asset.request.leasing'
    _description = 'Asset Request Leasing'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='Request Description',
        compute='_compute_name',
        store=True,
        readonly=True,
    )
    request_id = fields.Many2one(
        'asset.request',
        string='Request Reference',
        required=True,
        domain="[('state', '=', 'approved')]",
        tracking=True,
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer/Partner',
        related='request_id.partner_id',
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        default=lambda self: self.env.company.currency_id.id,
        required=True,
        tracking=True,
    )

    lease_principal = fields.Monetary(
        string='Principal (P)',
        currency_field='currency_id',
        default=200000.0,
    )
    lease_term_years = fields.Integer(
        string='Term in Years',
        default=2,
    )
    lease_months = fields.Integer(
        string='Number of Months (n)',
        compute='_compute_lease_metrics',
        store=True,
        readonly=True,
    )
    lease_annual_rate = fields.Float(
        string='Annual Rate (%)',
        default=7.0,
        digits=(16, 6),
    )
    lease_monthly_rate = fields.Float(
        string='Monthly Rate (i)',
        compute='_compute_lease_metrics',
        store=True,
        readonly=True,
        digits=(16, 8),
    )
    lease_start_date = fields.Date(
        string='Lease Start Date',
        required=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('confirmed', 'Confirmed'),
            ('done', 'Done'),
            ('rejected', 'Rejected'),
            ('cancel', 'Canceled'),
        ],
        string='Status',
        default='draft',
        required=True,
        tracking=True,
        copy=False,
    )
    lease_monthly_payment = fields.Monetary(
        string='Monthly Loan Payment',
        currency_field='currency_id',
        compute='_compute_lease_metrics',
        store=True,
        readonly=True,
    )
    amortization_line_ids = fields.One2many(
        'asset.request.amortization.line',
        'leasing_id',
        string='Amortization Schedule',
        copy=False,
    )
    purchase_journal_id = fields.Many2one(
        'account.journal',
        string='Purchase Journal',
        domain="[('type', '=', 'purchase'), ('company_id', '=', company_id)]",
        tracking=True,
    )
    lease_payable_account_id = fields.Many2one(
        'account.account',
        string='Leasing Payable Account',
        domain="[('active', '=', True), ('company_ids', 'in', [company_id]), ('account_type', 'not in', ('liability_payable', 'asset_receivable'))]",
        tracking=True,
    )
    interest_expense_account_id = fields.Many2one(
        'account.account',
        string='Interest Expense Account',
        domain="[('active', '=', True), ('company_ids', 'in', [company_id]), ('account_type', 'not in', ('liability_payable', 'asset_receivable'))]",
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        required=True,
        readonly=True,
    )

    @api.depends('request_id', 'lease_start_date')
    def _compute_name(self):
        for rec in self:
            year_value = fields.Date.to_date(rec.lease_start_date).year if rec.lease_start_date else fields.Date.today().year
            request_number = rec.request_id.request_number or _('DRAFT')
            number_value = request_number.split('/')[-1] if request_number else _('DRAFT')
            rec.name = 'AMORT/%s/%s' % (year_value, number_value)

    @api.constrains('request_id')
    def _check_request_is_approved(self):
        for rec in self:
            if rec.request_id and rec.request_id.state != 'approved':
                raise ValidationError(_('Leasing can only be linked to an approved Asset Request.'))

    @api.depends('lease_principal', 'lease_term_years', 'lease_annual_rate')
    def _compute_lease_metrics(self):
        for rec in self:
            rec.lease_months = max(rec.lease_term_years, 0) * 12
            rec.lease_monthly_rate = (rec.lease_annual_rate / 100.0) / 12.0 if rec.lease_annual_rate else 0.0

            if not rec.lease_principal or rec.lease_months <= 0:
                rec.lease_monthly_payment = 0.0
                continue

            if rec.lease_monthly_rate:
                rate = rec.lease_monthly_rate
                factor = (1 + rate) ** rec.lease_months
                rec.lease_monthly_payment = rec.lease_principal * ((rate * factor) / (factor - 1))
            else:
                rec.lease_monthly_payment = rec.lease_principal / rec.lease_months

    def action_generate_amortization_schedule(self):
        for rec in self:
            if rec.lease_principal <= 0:
                raise UserError(_('Principal must be greater than zero.'))
            if rec.lease_months <= 0:
                raise UserError(_('Term in years must be greater than zero.'))
            if not rec.lease_start_date:
                raise UserError(_('Please set Lease Start Date before generating schedule.'))

            rec.amortization_line_ids.unlink()

            currency = rec.currency_id or rec.env.company.currency_id
            balance = rec.lease_principal
            rate = rec.lease_monthly_rate
            monthly_payment = rec.lease_monthly_payment

            for month in range(1, rec.lease_months + 1):
                interest_amount = balance * rate
                principal_amount = monthly_payment - interest_amount

                if month == rec.lease_months or principal_amount > balance:
                    principal_amount = balance
                    payment_amount = principal_amount + interest_amount
                else:
                    payment_amount = monthly_payment

                balance -= principal_amount
                if balance < 0:
                    balance = 0.0

                rec.env['asset.request.amortization.line'].create({
                    'leasing_id': rec.id,
                    'request_id': rec.request_id.id,
                    'sequence': month,
                    'date': rec.lease_start_date + relativedelta(months=month - 1),
                    'interest_rate': rate,
                    'payment_amount': currency.round(payment_amount),
                    'interest_amount': currency.round(interest_amount),
                    'principal_amount': currency.round(principal_amount),
                    'balance_amount': currency.round(balance),
                })

    def action_submit(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft leasing can be submitted.'))
            if rec.request_id.state != 'approved':
                raise UserError(_('Asset Request must be approved before submitting leasing.'))
            rec.state = 'confirmed'

    def action_approve(self):
        for rec in self:
            if rec.state != 'confirmed':
                raise UserError(_('Only confirmed leasing can be approved.'))
            if not self.env.user.has_group('asset_request.group_asset_request_approver') and not self.env.user.has_group('asset_request.group_asset_request_manager'):
                raise UserError(_('Only approver or manager can approve this leasing.'))
            rec.state = 'done'

    def action_reject(self):
        for rec in self:
            if rec.state != 'confirmed':
                raise UserError(_('Only confirmed leasing can be rejected.'))
            if not self.env.user.has_group('asset_request.group_asset_request_approver') and not self.env.user.has_group('asset_request.group_asset_request_manager'):
                raise UserError(_('Only approver or manager can reject this leasing.'))
            rec.state = 'rejected'

    def action_cancel(self):
        for rec in self:
            if rec.state in ('done', 'rejected'):
                raise UserError(_('Done or rejected leasing cannot be canceled.'))
            rec.state = 'cancel'

    def action_set_draft(self):
        for rec in self:
            if not self.env.user.has_group('asset_request.group_asset_request_manager'):
                raise UserError(_('Only manager can reset leasing to draft.'))
            rec.state = 'draft'

    def action_post_monthly_vendor_bill(self):
        for rec in self:
            line = rec.amortization_line_ids.filtered(lambda l: not l.move_id and l.date and l.date <= fields.Date.today()).sorted('sequence')[:1]
            if not line:
                raise UserError(_('No due amortization line is available to post this month.'))
            return rec._create_vendor_bill_for_line(line, auto_post=True)

    def _create_vendor_bill_for_line(self, line, auto_post=True):
        self.ensure_one()
        line.ensure_one()

        if line.leasing_id != self:
            raise UserError(_('Selected amortization line does not belong to this leasing request.'))
        if self.state != 'done':
            raise UserError(_('Leasing must be approved before posting vendor bills.'))
        if self.request_id.state != 'approved':
            raise UserError(_('Asset Request must remain approved before posting vendor bills.'))
        if line.move_id:
            raise UserError(_('Vendor bill is already created for month %s.') % line.sequence)
        if not line.date or line.date > fields.Date.today():
            raise UserError(_('You can only post vendor bill for due month.'))
        if not self.partner_id:
            raise UserError(_('Please set Customer/Partner on the source request.'))

        journal = self.purchase_journal_id or self.env['account.journal'].search([
            ('type', '=', 'purchase'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_('No purchase journal found for company %s.') % self.company_id.display_name)
        if not self.lease_payable_account_id or not self.interest_expense_account_id:
            raise UserError(_('Please set Leasing Payable Account and Interest Expense Account first.'))
        if self.lease_payable_account_id.account_type in ('liability_payable', 'asset_receivable'):
            raise UserError(_(
                'Leasing Payable Account cannot be a Payable/Receivable account. '
                'Please use a non-partner liability account (for example Current Liabilities).'
            ))
        if self.interest_expense_account_id.account_type in ('liability_payable', 'asset_receivable'):
            raise UserError(_(
                'Interest Expense Account cannot be a Payable/Receivable account. '
                'Please use an expense account.'
            ))

        month_label = fields.Date.to_date(line.date).strftime('%b-%Y')
        move_vals = {
            'move_type': 'in_invoice',
            'partner_id': self.partner_id.id,
            'invoice_date': line.date,
            'invoice_date_due': line.date,
            'journal_id': journal.id,
            'currency_id': self.currency_id.id,
            'invoice_origin': self.name,
            'ref': '%s/%s' % (self.name, month_label),
            'invoice_line_ids': [
                (0, 0, {
                    'name': _('Leasing Payable %s') % month_label,
                    'account_id': self.lease_payable_account_id.id,
                    'quantity': 1.0,
                    'price_unit': line.principal_amount,
                }),
                (0, 0, {
                    'name': _('Interest Expense %s') % month_label,
                    'account_id': self.interest_expense_account_id.id,
                    'quantity': 1.0,
                    'price_unit': line.interest_amount,
                }),
            ],
        }

        move = self.env['account.move'].create(move_vals)
        if auto_post:
            move.action_post()
        line.move_id = move.id

        status_text = _('posted') if auto_post else _('created in draft')
        self.message_post(
            body=_('Vendor bill <b>%s</b> %s for month %s (payment %.2f).') % (
                move.name,
                status_text,
                month_label,
                line.payment_amount,
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
            author_id=self.env.user.partner_id.id,
        )

        return {
            'type': 'ir.actions.act_window',
            'name': _('Vendor Bill'),
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': move.id,
            'target': 'current',
        }

    @api.model
    def _cron_create_monthly_vendor_bills(self):
        """Create due monthly vendor bills in draft state when processed by scheduler."""
        due_leasing = self.search([('state', '=', 'done')])
        for leasing in due_leasing:
            due_line = leasing.amortization_line_ids.filtered(
                lambda l: not l.move_id and l.date and l.date <= fields.Date.today()
            ).sorted('sequence')[:1]
            if due_line:
                leasing._create_vendor_bill_for_line(due_line, auto_post=False)
