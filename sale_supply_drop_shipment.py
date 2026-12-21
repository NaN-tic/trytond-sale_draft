# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction


class SaleDropShipment(metaclass=PoolMeta):
    __name__ = 'sale.sale'

    def get_allow_draft(self, name):
        if not super().get_allow_draft(name):
            return False
        return all(shipment.state in {'draft', 'waiting', 'cancelled'}
            for shipment in self.drop_shipments)

    @classmethod
    def draft(cls, sales):
        pool = Pool()
        DropShipment = pool.get('stock.shipment.drop')
        PurchaseRequest = pool.get('purchase.request')
        SaleLine = pool.get('sale.line')

        to_draft = []
        drop_shipments = []
        requests = []
        lines = []
        for sale in sales:
            if any(shipment.state in {'shipped', 'done'}
                    for shipment in sale.drop_shipments):
                raise UserError(gettext(
                        'sale_draft'
                        '.msg_sale_draft_drop_shipment',
                        sale=sale.rec_name))
            if not sale.allow_draft:
                continue
            to_draft.append(sale)
            drop_shipments.extend(sale.drop_shipments)
            for line in sale.lines:
                request = line.purchase_request
                if not request:
                    continue
                if request.purchase_line:
                    if request.customer:
                        lines.append(line)
                else:
                    requests.append(request)

        if drop_shipments or requests or lines:
            with Transaction().set_user(0), Transaction().set_context(
                    _sale_processing2confirmed_draft=True):
                DropShipment.cancel([shipment for shipment in drop_shipments
                        if shipment.state != 'cancelled'])
                DropShipment.delete(drop_shipments)
                if requests:
                    PurchaseRequest.delete(requests)
                if lines:
                    SaleLine.write(lines, {'purchase_request': None})
        with Transaction().set_context(_sale_processing2confirmed_draft=True):
            super().draft(to_draft)
