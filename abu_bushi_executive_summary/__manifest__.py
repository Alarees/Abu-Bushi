# -*- coding: utf-8 -*-
{
    'name': "الملخص التنفيذي",
    'version': '20.0.1.0.0',
    'category': 'Reporting',
    'summary': "لوحة تنفيذية: مبيعات نقاط البيع والمشتريات والمصروفات ودوران المخزون مع فلاتر التاريخ",
    'description': "شاشة واحدة للإدارة: مبيعات نقاط البيع، أوامر الشراء المؤكدة، "
                   "المصروفات (حسابات المصروفات في القيود وhr.expense) وكميات المخزون ودورانه. "
                   "بطاقات وجداول بتصميم Material Design 3 مع فلاتر التاريخ والمقارنة التلقائية "
                   "مع الفترة السابقة.",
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
