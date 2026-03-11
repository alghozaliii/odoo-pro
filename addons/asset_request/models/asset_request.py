# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class AssetRequest(models.Model):
    _name = 'asset.request'
    _description = 'Asset Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(
        string='Request Description',
        required=True,
        tracking=True,
    )
    request_number = fields.Char(
        string='Request Number',
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
        tracking=True,
        index=True,
    )
    date = fields.Date(
        string='Date',
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer/Partner',
        required=True,
        tracking=True,
    )
    request_type = fields.Selection(
        [
            ('replacement_temporary', 'Replacement Car Temporary'),
            ('replacement_new', 'Replacement Car New'),
        ],
        string='Type of Request',
        required=True,
        tracking=True,
    )
    required_date = fields.Date(
        string='Required Date',
        required=True,
        tracking=True,
    )
    date_display = fields.Char(
        string='Date (DD/MM/YYYY)',
        compute='_compute_date_display',
    )
    
    required_date_display = fields.Char(
        string='Required Date (DD/MM/YYYY)',
        compute='_compute_date_display',
    )
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('waiting', 'Waiting for Approval'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ],
        string='Status',
        default='draft',
        tracking=True,
        copy=False,
    )
    notes = fields.Text(
        string='Notes / Catatan',
        tracking=True,
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'asset_request_ir_attachments_rel',
        'request_id',
        'attachment_id',
        string='Attachments',
    )
    attachment_count = fields.Integer(
        string='Attachment Total',
        compute='_compute_attachment_count',
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        default=lambda self: self.env.company.currency_id.id,
        required=True,
        tracking=True,
    )

    # --- Line Items ---
    line_ids = fields.One2many(
        'asset.request.line',
        'request_id',
        string='Line Items',
    )

    # --- Approval Stage ---
    approval_ids = fields.One2many(
        'asset.request.approval',
        'request_id',
        string='Approval Stages',
        readonly=True,
    )

    # =====================
    # CRUD / Sequence
    # =====================
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('request_number', _('New')) == _('New'):
                vals['request_number'] = self.env['ir.sequence'].next_by_code('asset.request') or _('New')
        records = super().create(vals_list)
        records._link_uploaded_attachments()
        return records

    def write(self, vals):
        result = super().write(vals)
        if 'attachment_ids' in vals:
            self._link_uploaded_attachments()
        return result

    def _link_uploaded_attachments(self):
        """Bind orphan uploads from many2many_binary to this request record.

        Without this, uploaded files can remain detached (no res_model/res_id) and
        become invisible for other approvers depending on attachment access rules.
        """
        for rec in self:
            # Only link attachments that are still orphan or half-bound to this model.
            attachments_to_link = rec.attachment_ids.sudo().filtered(
                lambda att: (not att.res_model or att.res_model == rec._name)
                and (not att.res_id or att.res_id == rec.id)
                and (att.res_model != rec._name or att.res_id != rec.id)
            )
            if attachments_to_link:
                attachments_to_link.write({
                    'res_model': rec._name,
                    'res_id': rec.id,
                })

    # =====================
    # Workflow buttons
    # =====================
    @api.depends('date', 'required_date')
    def _compute_date_display(self):
        for rec in self:
            rec.date_display = rec.date.strftime('%d/%m/%Y') if rec.date else ''
            rec.required_date_display = rec.required_date.strftime('%d/%m/%Y') if rec.required_date else ''

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = len(rec.attachment_ids)

    def _get_notification_author_id(self):
        """Use the current user's partner as chatter author, with safe fallback."""
        return self.env.user.partner_id.id or self.env.ref('base.partner_root').id

    def action_submit(self):
        """Submit the request – generate approval lines from the matrix and move to waiting."""
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft requests can be submitted.'))
            if not rec.line_ids:
                raise UserError(_('Please add at least one line item before submitting.'))
            rec._generate_approval_lines()
            rec.state = 'waiting'
            rec.message_post(
                body=_('Request %s submitted for approval.', rec.request_number),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=rec._get_notification_author_id(),
            )
            # Notify first pending approver
            rec._notify_next_approver()

    def action_resubmit(self):
        """Move rejected request back to draft so requester can revise before submit again."""
        for rec in self:
            if rec.state != 'rejected':
                raise UserError(_('Only rejected requests can be moved to draft.'))
            is_manager = self.env.user.has_group('asset_request.group_asset_request_manager')
            if rec.create_uid != self.env.user and not is_manager:
                raise UserError(_('Only the requester or manager can move this request to draft.'))

            rec.approval_ids.unlink()
            rec.state = 'draft'
            rec.message_post(
                body=_('Request moved to draft by %s for revision.', self.env.user.name),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=rec._get_notification_author_id(),
            )

    def action_reset_to_new(self):
        for rec in self:
            rec.approval_ids.unlink()
            rec.state = 'draft'
            rec.message_post(
                body=_('Request reset to draft by %s.', self.env.user.name),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=rec._get_notification_author_id(),
            )

    def action_reject(self):
        for rec in self:
            rec.state = 'rejected'

    # =====================
    # Approval logic
    # =====================
    def _get_max_approval_level(self):
        """Determine the highest required approval level based on brands and quantities in lines."""
        self.ensure_one()
        max_level = 0
        matrix_obj = self.env['asset.request.approval.matrix']
        for line in self.line_ids:
            level = matrix_obj.get_required_level(line.brand_id, line.quantity)
            if level > max_level:
                max_level = level
        return max_level

    def _previous_levels_are_approved(self, sequence):
        """A previous level is complete when at least one PIC in that level approved."""
        self.ensure_one()
        lower_sequences = sorted(set(self.approval_ids.filtered(lambda a: a.sequence < sequence).mapped('sequence')))
        for seq in lower_sequences:
            level_lines = self.approval_ids.filtered(lambda a: a.sequence == seq)
            if not any(a.status == 'approved' for a in level_lines):
                return False
        return True

    def _generate_approval_lines(self):
        """Create approval stage records (L1, L2, L3) up to the required level."""
        self.ensure_one()
        self.approval_ids.unlink()
        max_level = self._get_max_approval_level()
        if max_level == 0:
            raise UserError(_('No approval matrix rule found for the given brands/quantities.'))

        matrix_lines = self.env['asset.request.approval.matrix'].search(
            [('level', '<=', max_level)], order='level asc'
        )

        if not matrix_lines:
            raise UserError(_('Please configure approval matrix first.'))

        first_sequence = min(matrix_lines.mapped('level'))
        for matrix in matrix_lines:
            # OR concept per level: all PIC in active level are pending.
            status = 'pending' if matrix.level == first_sequence else 'waiting'

            self.env['asset.request.approval'].create({
                'request_id': self.id,
                'sequence': matrix.level,
                'role': matrix.role,
                'matrix_line_id': matrix.id,
                'user_id': matrix.user_id.id,
                'delegated_user_id': matrix.delegate_user_id.id,
                'delegation_start_date': matrix.delegation_start_date,
                'delegation_end_date': matrix.delegation_end_date,
                'status': status,
            })

    def _notify_next_approver(self):
        """Send an activity / mail notification to the next pending approver."""
        self.ensure_one()
        pending_lines = self.approval_ids.filtered(lambda a: a.status == 'pending').sorted('sequence')
        if not pending_lines:
            return

        current_sequence = min(pending_lines.mapped('sequence'))
        current_level_lines = pending_lines.filtered(lambda a: a.sequence == current_sequence)

        notified_users = self.env['res.users']
        for approval in current_level_lines:
            target_users = approval.user_id
            if approval._is_delegation_active() and approval.delegated_user_id:
                target_users |= approval.delegated_user_id

            for target_user in target_users:
                if target_user in notified_users:
                    continue
                notified_users |= target_user

                existing = self.env['mail.activity'].search([
                    ('res_model', '=', 'asset.request'),
                    ('res_id', '=', self.id),
                    ('user_id', '=', target_user.id),
                    ('activity_type_id', '=', self.env.ref('mail.mail_activity_data_todo').id),
                ], limit=1)
                if not existing:
                    self.activity_schedule(
                        'mail.mail_activity_data_todo',
                        user_id=target_user.id,
                        summary=_('Approval needed for Asset Request %s - Level %s (%s)',
                                 self.request_number, approval.sequence, approval.role),
                    )

        if notified_users:
            role_labels = [role for role in current_level_lines.mapped('role') if role]
            self.message_post(
                body=_('Approval request sent for level %s (%s).', current_sequence, ', '.join(role_labels) or '-'),
                partner_ids=notified_users.mapped('partner_id').ids,
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=self._get_notification_author_id(),
            )

    def _check_all_approved(self):
        """Set request as approved when each level has at least one approval."""
        self.ensure_one()
        if not self.approval_ids:
            return
        levels = sorted(set(self.approval_ids.mapped('sequence')))
        if all(any(a.status == 'approved' for a in self.approval_ids.filtered(lambda l: l.sequence == seq)) for seq in levels):
            self.state = 'approved'

    # =====================
    # Cron: daily reminder
    # =====================
    @api.model
    def _cron_send_approval_reminders(self):
        """Send reminder notifications to approvers who haven't approved yet."""
        pending_requests = self.search([('state', '=', 'waiting')])
        for req in pending_requests:
            # Only notify current pending level.
            pending_approvals = req.approval_ids.filtered(lambda a: a.status == 'pending').sorted('sequence')
            if pending_approvals:
                current_sequence = min(pending_approvals.mapped('sequence'))
                current_level_lines = pending_approvals.filtered(lambda a: a.sequence == current_sequence)
                target_users = self.env['res.users']
                for approval in current_level_lines:
                    target_users |= approval.user_id
                    if approval._is_delegation_active() and approval.delegated_user_id:
                        target_users |= approval.delegated_user_id

                for target_user in target_users:
                    existing = self.env['mail.activity'].search([
                        ('res_model', '=', 'asset.request'),
                        ('res_id', '=', req.id),
                        ('user_id', '=', target_user.id),
                        ('activity_type_id', '=', self.env.ref('mail.mail_activity_data_todo').id),
                    ], limit=1)
                    if not existing:
                        req.activity_schedule(
                            'mail.mail_activity_data_todo',
                            user_id=target_user.id,
                            summary=_('Reminder: Approval needed for Asset Request %s - Level %s', req.request_number, current_sequence),
                        )

                if target_users:
                    req.message_post(
                        body=_('Reminder: please approve Asset Request %s (Level %s).', req.request_number, current_sequence),
                        partner_ids=target_users.mapped('partner_id').ids,
                        message_type='notification',
                        subtype_xmlid='mail.mt_note',
                        author_id=req._get_notification_author_id(),
                    )
