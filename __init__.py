# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import Pool
from . import sale
from . import kit
from . import sale_invoice_line_standalone
from . import sale_supply_drop_shipment


def register():
    Pool.register(
        sale.Sale,
        module='sale_draft', type_='model')
    Pool.register(
        kit.Sale,
        module='sale_draft', type_='model', depends=['sale_kit'])
    Pool.register(
        sale_invoice_line_standalone.Sale,
        module='sale_draft', type_='model',
        depends=['sale_invoice_line_standalone'])

    Pool.register(
        sale_supply_drop_shipment.SaleDropShipment,
        module='sale_draft', type_='model',
        depends=['sale_supply_drop_shipment'])
