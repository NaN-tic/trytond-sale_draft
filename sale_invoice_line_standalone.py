# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import ModelView
from trytond.pool import PoolMeta
from trytond.transaction import Transaction


class Sale(metaclass=PoolMeta):
    __name__ = 'sale.sale'

    @classmethod
    @ModelView.button
    def draft(cls, sales):
        for sale in sales:
            if any(line.invoice for line in sale.invoice_lines):
                raise UserError(gettext(
                        'sale_draft.msg_draft_assigned_invoice_lines',
                        sale=sale.rec_name))
        with Transaction().set_context(allow_remove_sale_invoice_lines=True):
            super().draft(sales)
