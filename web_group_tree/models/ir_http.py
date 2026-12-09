# -*- coding: utf-8 -*-
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        result = super().session_info()
        # The list view asks the server for a tree only when it groups by a field
        # pointing to one of these models.
        result['group_tree_models'] = self.env['base']._group_tree_models()
        return result
