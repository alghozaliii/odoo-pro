# -*- coding: utf-8 -*-
{
    'name': 'Asset Request',
    'version': '1.0.0',
    'summary': 'Rental Asset Request with multi-level approval matrix',
    'description': """
Asset Request Management
========================
- Create asset requests with line items (brand, model, quantity from Fleet module)
- Multi-level approval matrix based on brand and quantity
- Approval workflow: New → Waiting for Approval → Approved / Rejected
- Daily cron reminders for pending approvals
- Chatter for log notes, attachments, and activity tracking
    """,
    'category': 'Services/Rental',
    'author': 'Custom',
    'website': '',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'fleet',
        'account',
    ],
    'data': [
        # Security
        'security/security.xml',
        'security/ir.model.access.csv',
        # Data
        'data/data.xml',
        # Views
        'views/asset_request_views.xml',
        'views/asset_request_leasing_views.xml',
        'views/approval_matrix_views.xml',
        'views/menu_views.xml',
    ],
    'demo': [
        'data/demo_approvers.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
