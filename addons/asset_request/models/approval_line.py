# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class AssetRequestApproval(models.Model):
    _name = 'asset.request.approval'
    _description = 'Asset Request Approval Stage'
    _order = 'sequence asc'

    request_id = fields.Many2one(
        'asset.request',
        string='Asset Request',
        required=True,
        ondelete='cascade',
    )
    sequence = fields.Integer(string='Level')
    role = fields.Char(string='Position / Role')
    matrix_line_id = fields.Many2one(
        'asset.request.approval.matrix',
        string='Approval Matrix Line',
        readonly=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Approver',
        required=True,
    )
    delegated_user_id = fields.Many2one(
        'res.users',
        string='Delegate Approver',
    )
    delegation_start_date = fields.Date(string='Delegation Start')
    delegation_end_date = fields.Date(string='Delegation End')
    status = fields.Selection(
        [
            ('waiting', 'Waiting'),
            ('pending', 'Pending'),
            ('approved', 'Approved'),
            ('skipped', 'Skipped'),
            ('rejected', 'Rejected'),
        ],
        string='Status',
        default='waiting',
    )
    is_current_step = fields.Boolean(
        string='Is Current Step',
        compute='_compute_is_current_step',
        store=False,
    )
    approval_date = fields.Datetime(string='Approval Date', readonly=True)
    note = fields.Text(string='Note')

    @api.depends('status', 'sequence', 'request_id.approval_ids.status')
    def _compute_is_current_step(self):
        """Determine if this is the current active step that can be approved."""
        for rec in self:
            if rec.status in ('approved', 'rejected', 'skipped'):
                rec.is_current_step = False
                continue

            rec.is_current_step = rec.status == 'pending' and rec.request_id._previous_levels_are_approved(rec.sequence)

    def _is_delegation_active(self):
        self.ensure_one()
        if not self.delegated_user_id:
            return False
        today = fields.Date.today()
        if self.delegation_start_date and today < self.delegation_start_date:
            return False
        if self.delegation_end_date and today > self.delegation_end_date:
            return False
        return True

    def _is_allowed_user(self, user):
        self.ensure_one()
        if user == self.user_id:
            return True
        return user == self.delegated_user_id and self._is_delegation_active()

    def _allowed_user_names(self):
        self.ensure_one()
        names = [self.user_id.name]
        if self._is_delegation_active() and self.delegated_user_id:
            names.append(self.delegated_user_id.name)
        return ', '.join(names)

    def action_approve(self):
        """Approve this level – then notify next approver or complete the request."""
        for rec in self:
            # Check 1: Already processed?
            if rec.status in ['approved', 'rejected', 'skipped']:
                raise UserError(_('This approval has already been processed.'))

            if rec.status != 'pending':
                raise UserError(_('This approval is not in pending status.'))
            
            # Check 2: Sequential approval - check if previous levels are all approved
            all_approvals = rec.request_id.approval_ids
            if not rec.request_id._previous_levels_are_approved(rec.sequence):
                previous_approvals = all_approvals.filtered(lambda a: a.sequence < rec.sequence)
                not_approved_levels = previous_approvals.filtered(lambda a: a.status not in ('approved', 'skipped'))
                level_names = ', '.join([f"Level {a.sequence} ({a.role})" for a in not_approved_levels])
                raise UserError(
                    _('Sequential approval required!\n\n'
                      'The following levels must be approved first:\n%s', level_names)
                )
            
            # Check 3: Assigned approver or active delegate can approve
            if not rec._is_allowed_user(rec.env.user):
                raise UserError(
                    _('Only assigned approver/delegate can approve this level.\n\n'
                      'Allowed users: %s\nCurrent user: %s', rec._allowed_user_names(), rec.env.user.name)
                )

            # All checks passed - approve this level
            acting_user = rec.env.user
            rec.status = 'approved'
            rec.approval_date = fields.Datetime.now()

            # OR concept per level: one approved is enough, close peers as skipped.
            same_level_others = all_approvals.filtered(
                lambda a: a.id != rec.id and a.sequence == rec.sequence and a.status in ('waiting', 'pending')
            )
            if same_level_others:
                same_level_others.write({
                    'status': 'skipped',
                    'approval_date': fields.Datetime.now(),
                })

            # Move next level (all PICs in that level) from waiting to pending.
            next_levels = all_approvals.filtered(lambda a: a.sequence > rec.sequence)
            if next_levels:
                next_sequence = min(next_levels.mapped('sequence'))
                next_level_lines = next_levels.filtered(lambda a: a.sequence == next_sequence and a.status == 'waiting')
                if next_level_lines:
                    next_level_lines.write({'status': 'pending'})

            # Mark the activity as done
            activities = self.env['mail.activity'].search([
                ('res_model', '=', 'asset.request'),
                ('res_id', '=', rec.request_id.id),
                ('user_id', 'in', [uid for uid in [rec.user_id.id, rec.delegated_user_id.id] if uid]),
            ])
            activities.action_feedback(feedback=_('Approved by %s', acting_user.name))

            # Check completion or notify next
            rec.request_id._check_all_approved()
            if rec.request_id.state == 'waiting':
                rec.request_id._notify_next_approver()

            rec.request_id.message_post(
                body=_('Approval level %s approved by %s (%s).', rec.sequence, acting_user.name, rec.role),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=rec.request_id._get_notification_author_id(),
            )

    def action_reject(self):
        """Reject at this level – the whole request becomes rejected."""
        for rec in self:
            # Check 1: Already processed?
            if rec.status in ['approved', 'rejected', 'skipped']:
                raise UserError(_('This approval has already been processed.'))

            if rec.status != 'pending':
                raise UserError(_('This approval is not in pending status.'))
            
            # Check 2: Assigned approver or active delegate can reject
            if not rec._is_allowed_user(rec.env.user):
                raise UserError(
                    _('Only assigned approver/delegate can reject this level.\n\n'
                      'Allowed users: %s\nCurrent user: %s', rec._allowed_user_names(), rec.env.user.name)
                )

            reject_time = fields.Datetime.now()
            acting_user = rec.env.user
            rec.status = 'rejected'
            rec.approval_date = reject_time

            rec.request_id.state = 'rejected'

            pending_activities = self.env['mail.activity'].search([
                ('res_model', '=', 'asset.request'),
                ('res_id', '=', rec.request_id.id),
                ('activity_type_id', '=', self.env.ref('mail.mail_activity_data_todo').id),
            ])
            if pending_activities:
                pending_activities.action_feedback(feedback=_('Request rejected at level %s', rec.sequence))

            rec.request_id.message_post(
                body=_('Approval level %s rejected by %s (%s). Request status set to Rejected.', rec.sequence, acting_user.name, rec.role),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
                author_id=rec.request_id._get_notification_author_id(),
            )
