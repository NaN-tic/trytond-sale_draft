import unittest
from decimal import Decimal

from proteus import Model, Wizard

from trytond.exceptions import UserError
from trytond.modules.account.tests.tools import create_chart, get_accounts
from trytond.modules.account_invoice.tests.tools import create_payment_term
from trytond.modules.company.tests.tools import create_company, get_company
from trytond.tests.test_tryton import drop_db
from trytond.tests.tools import activate_modules


class TestDraftDropShipment(unittest.TestCase):

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def test(self):
        activate_modules(['sale_draft', 'sale_supply_drop_shipment'])
        create_company()
        company = get_company()
        create_chart(company)
        accounts = get_accounts(company)
        payment_term = create_payment_term()
        payment_term.save()

        Party = Model.get('party.party')
        customer = Party(name='Customer')
        customer.save()
        supplier = Party(name='Supplier')
        supplier.save()
        Category = Model.get('product.category')
        category = Category(name='Account Category', accounting=True)
        category.account_expense = accounts['expense']
        category.account_revenue = accounts['revenue']
        category.save()
        Uom = Model.get('product.uom')
        unit, = Uom.find([('name', '=', 'Unit')])
        Template = Model.get('product.template')
        template = Template(name='Drop Product', type='goods',
            salable=True, purchasable=True, supply_on_sale='always',
            default_uom=unit, list_price=Decimal('10'),
            account_category=category)
        template.save()
        product, = template.products
        ProductSupplier = Model.get('purchase.product_supplier')
        product_supplier = ProductSupplier(template=template, party=supplier,
            drop_shipment=True)
        product_supplier.save()

        Sale = Model.get('sale.sale')
        PurchaseRequest = Model.get('purchase.request')
        Shipment = Model.get('stock.shipment.drop')
        Invoice = Model.get('account.invoice')
        Move = Model.get('stock.move')

        # Exercise the same sale/purchase workflow at each shipment stage.
        for state in [
                None, 'draft', 'waiting', 'cancelled', 'shipped', 'done']:
            with self.subTest(shipment_state=state):
                sale = Sale(party=customer, payment_term=payment_term,
                    invoice_method='order', shipment_method='order')
                line = sale.lines.new()
                line.product = product
                line.quantity = 1
                sale.click('quote')
                sale.click('confirm')
                sale.reload()
                self.assertEqual(sale.state, 'processing')
                line, = sale.lines
                request = line.purchase_request
                self.assertIsNotNone(request)
                invoice, = sale.invoices

                if state is None:
                    self.assertIsNone(request.purchase_line)
                    self.assertTrue(sale.allow_draft)
                    sale.click('draft')
                    sale.reload()
                    self.assertEqual(sale.state, 'draft')
                    self.assertIsNone(sale.lines[0].purchase_request)
                    self.assertFalse(sale.invoices)
                    self.assertEqual(PurchaseRequest.find([
                                ('id', '=', request.id)]), [])
                    self.assertEqual(Invoice.find([
                                ('id', '=', invoice.id)]), [])
                    continue

                Wizard('purchase.request.create_purchase', [request])
                request.reload()
                purchase = request.purchase_line.purchase
                purchase.payment_term = payment_term
                purchase.lines[0].unit_price = Decimal('5')
                purchase.save()
                purchase.click('quote')
                purchase.click('confirm')
                sale.reload()
                shipment, = sale.drop_shipments
                self.assertEqual(shipment.state, 'waiting')

                if state == 'draft':
                    shipment.click('draft')
                elif state == 'cancelled':
                    shipment.click('cancel')
                elif state in {'shipped', 'done'}:
                    shipment.click('ship')
                    if state == 'done':
                        shipment.click('do')
                shipment.reload()
                sale.reload()
                self.assertEqual(shipment.state, state)
                self.assertEqual(sale.state, 'processing')
                move_ids = {move.id for move in shipment.moves}
                self.assertTrue(move_ids)

                if state in {'shipped', 'done'}:
                    self.assertFalse(sale.allow_draft)
                    move_states = {move.id: move.state
                        for move in shipment.moves}
                    with self.assertRaisesRegex(UserError,
                            'shipped or completed direct shipments'):
                        sale.click('draft')
                    sale.reload()
                    shipment.reload()
                    self.assertEqual(sale.state, 'processing')
                    self.assertEqual(sale.drop_shipments, [shipment])
                    self.assertEqual(shipment.state, state)
                    self.assertEqual({move.id: move.state
                            for move in shipment.moves}, move_states)
                    self.assertEqual(sale.lines[0].purchase_request.id,
                        request.id)
                    self.assertEqual(sale.invoices, [invoice])
                else:
                    self.assertTrue(sale.allow_draft)
                    sale.click('draft')
                    sale.reload()
                    self.assertEqual(sale.state, 'draft')
                    self.assertFalse(sale.drop_shipments)
                    self.assertFalse(sale.invoices)
                    self.assertIsNone(sale.lines[0].purchase_request)
                    self.assertEqual(Shipment.find([
                                ('id', '=', shipment.id)]), [])
                    self.assertEqual(Move.find([
                                ('id', 'in', list(move_ids))]), [])
                    self.assertEqual(Invoice.find([
                                ('id', '=', invoice.id)]), [])
                    # The existing purchase request belongs to a purchase and
                    # must remain; only its link to this sale is removed.
                    request.reload()
                    self.assertEqual(request.purchase_line.purchase.id,
                        purchase.id)
