# -*- coding: utf-8 -*-
{
    'name': "Executive Summary (الملخص التنفيذي)",
    'version': '20.0.1.0.0',
    'category': 'Reporting',
    'summary': "Executive dashboard: POS sales, purchases, expenses and stock turnover with date filters",
    'description': "One screen for management: POS sales, confirmed purchase "
                   "orders, expenses (expense accounts in journal entries and "
                   "hr.expense) and stock quantities/turnover. Material Design 3 "
                   "cards and tables, date filters and automatic comparison "
                   "with the previous period.",
    'author': 'Abu Bushi',
    'depends': ['point_of_sale', 'purchase', 'stock', 'account'],
    'data': [
        'security/security.xml',
        'views/menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'abu_bushi_executive_summary/static/src/js/executive_summary.js',
            'abu_bushi_executive_summary/static/src/js/executive_summary.xml',
            'abu_bushi_executive_summary/static/src/js/executive_summary.scss',
        ],
    },
    'license': 'LGPL-3',
    'installable': True,
    'auto_install': False,
    'application': True,
}
