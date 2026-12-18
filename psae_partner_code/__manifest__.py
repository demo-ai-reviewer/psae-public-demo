{
    'name': 'PSAE Partner Code',
    'version': '19.0.1.0.0',
    'summary': 'Normalised customer code on contacts',
    'author': 'Odoo PS',
    'website': 'https://www.odoo.com',
    'license': 'LGPL-3',
    'depends': ['web'],
    'assets': {
        'web.assets_backend': [
            'psae_partner_code/static/src/partner_code_service.js',
        ],
    },
}
