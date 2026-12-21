# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.exceptions import UserWarning
from trytond.i18n import gettext
from trytond.pool import PoolMeta, Pool
from trytond.model import fields
from trytond.pyson import Eval
from trytond.transaction import Transaction


class Sale(metaclass=PoolMeta):
    __name__ = 'sale.sale'

    allow_draft = fields.Function(
        fields.Boolean("Allow Draft Sale"), 'get_allow_draft')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._transitions |= set((('processing', 'draft'),))
        cls._buttons['draft']['invisible'] = ~Eval('allow_draft', False)
        cls._buttons['draft']['depends'] += ['allow_draft']

    def get_allow_draft(self, name):
        if self.state in ('draft', 'done'):
            return False
        invoices = set(self.invoices + self.invoices_ignored
            + self.invoices_recreated)
        invoices.update(il.invoice for line in self.lines
            for il in line.invoice_lines if il.invoice)
        return all(i.state == 'draft' and not i.number for i in invoices)

    @classmethod
    def process(cls, sales):
        if Transaction().context.get('_sale_processing2confirmed_draft'):
            return
        super().process(sales)

    @classmethod
    def draft(cls, sales):
        pool = Pool()
        Move = pool.get('stock.move')
        Shipment = pool.get('stock.shipment.out')
        ShipmentReturn = pool.get('stock.shipment.out.return')
        LineRecreated = pool.get('sale.line-recreated-stock.move')
        LineIgnored = pool.get('sale.line-ignored-stock.move')
        Warning = pool.get('res.user.warning')
        production_sales = []

        moves = set()
        shipments = set()
        shipment_returns = set()
        invoice_lines = set()
        # sale module does not prevent to draft a sale with a shipment
        # so we do it explicitly here
        to_draft = []
        for sale in sales:
            if not sale.allow_draft:
                continue
            to_draft.append(sale)
            if hasattr(cls, 'productions') and sale.state == 'processing':
                production_sales.append(sale)
            moves.update(m for line in sale.lines for m in line.moves)
            shipments.update(sale.shipments)
            shipment_returns.update(sale.shipment_returns)
            invoice_lines.update(il for line in sale.lines
                for il in line.invoice_lines)

        completed_shipments = sorted(
            (s for s in shipments | shipment_returns if s.state == 'done'),
            key=lambda s: (s.__name__, s.id))
        if completed_shipments:
            warning_name = Warning.format('sale_draft_completed_shipments',
                sorted(to_draft) + completed_shipments)
            if Warning.check(warning_name):
                names = ', '.join(s.rec_name for s in completed_shipments[:5])
                if len(completed_shipments) > 5:
                    names += '...'
                raise UserWarning(warning_name, gettext(
                        'sale_draft.msg_draft_completed_shipments',
                        shipments=names))

        # Include the internal legs of the sale's shipment moves, while
        # preserving moves belonging to other sales in shared shipments.
        pending_moves = list(moves)
        while pending_moves:
            move = pending_moves.pop()
            for outcome in move.outcome_moves:
                if (move.shipment and outcome.shipment == move.shipment
                        and outcome not in moves):
                    moves.add(outcome)
                    pending_moves.append(outcome)
        shipments = [s for s in shipments if set(s.moves) <= moves]
        shipment_returns = [s for s in shipment_returns
            if set(s.moves) <= moves]
        moves = sorted(moves)

        # Draft first so deleting documents cannot process the sale again.
        with Transaction().set_context(_sale_processing2confirmed_draft=True):
            super().draft(to_draft)
        with Transaction().set_user(0), Transaction().set_context(
                _sale_processing2confirmed_draft=True):
            for Relation, field, records in [
                    (LineRecreated, 'move', moves),
                    (LineIgnored, 'move', moves)]:
                if records:
                    Relation.delete(Relation.search([
                                (field, 'in', records),
                                ]))
            # Use stock transitions to reverse completed moves and retain
            # the checks and accounting hooks of the stock modules.
            Shipment.cancel(shipments)
            ShipmentReturn.cancel(shipment_returns)
            Move.cancel(moves)
            Move.delete(moves)
            Shipment.delete(shipments)
            ShipmentReturn.delete(shipment_returns)
            cls._delete_invoice_lines(list(invoice_lines))
            if production_sales:
                cls._delete_sale_productions(production_sales)
        cls._process_invoice_fulfillment_states(cls.browse(to_draft))

    @classmethod
    def _delete_sale_productions(cls, sales):
        Production = Pool().get('production')
        productions = {p for sale in sales for p in sale.productions}
        if productions:
            Production.delete(list(productions))

    @classmethod
    def _delete_invoice_lines(cls, lines):
        pool = Pool()
        InvoiceLine = pool.get('account.invoice.line')
        Invoice = pool.get('account.invoice')
        by_invoice = {}
        for line in lines:
            by_invoice.setdefault(line.invoice, []).append(line.id)
        if standalone := by_invoice.pop(None, []):
            InvoiceLine.delete(InvoiceLine.browse(standalone))

        # Removing the sale's lines through the invoice also updates its taxes.
        actions = []
        for invoice, line_ids in by_invoice.items():
            actions.extend(([invoice], {'lines': [('delete', line_ids)]}))
        if actions:
            Invoice.write(*actions)
            empty = [i for i in Invoice.browse(by_invoice)
                if i.state == 'draft' and not i.number and not i.lines]
            if empty:
                Invoice.delete(empty)
