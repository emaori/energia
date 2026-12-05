"""Gas detail, VAT tiers and original readings; all input is synthetic."""

from decimal import Decimal
import unittest
from energia.demo import demo_records,invoice_pages,pdf_bytes
from energia.parsers import ParserRegistry,read_pdf
from energia.parsers.sorgenia import sorgenia_parsers
from sorgenia_fixtures import native_pages


class SorgeniaGasTests(unittest.TestCase):
    def parse(self,pages):
        return ParserRegistry(sorgenia_parsers()).parse(read_pdf(pdf_bytes(pages))).batch.invoices[0]

    def test_native_and_demo_preserve_tiered_charges_and_separate_vat_bases(self):
        for expected in [r for r in demo_records() if r.supply_id.endswith('gas')]:
            for builder in (native_pages,invoice_pages):
                with self.subTest(invoice=expected.id,format=builder.__name__):
                    invoice=self.parse(builder(expected))
                    self.assertEqual(invoice.service_total_cents,expected.service_total_cents)
                    self.assertEqual([(r.quantity,r.unit_price,r.amount_cents) for r in invoice.charges],[(r.quantity,r.unit_price,r.amount_cents) for r in expected.charges])
                    self.assertEqual([(r.rate,r.taxable_cents,r.amount_cents) for r in invoice.taxes if r.kind=='vat'],[(r.rate,r.taxable_cents,r.amount_cents) for r in expected.taxes if r.kind=='vat'])
                    self.assertEqual([(r.starts_on,r.ends_on) for r in invoice.periods],[(r.starts_on,r.ends_on) for r in expected.periods])
                    self.assertEqual([r.quantity for r in invoice.consumptions],[r.quantity for r in expected.consumptions])
                    self.assertEqual(sum(r.amount_cents for r in (*invoice.charges,*invoice.taxes)),invoice.service_total_cents)

    def test_conversion_and_meter_reset_remain_printed_values(self):
        pages=native_pages(demo_records()[1])
        pages[1] += ['CONSUMI','80,0 1,000000 80,0Effettivi','0,039500 GJ/smc']
        pages[2] += ['Lettura Rilevata al 01/01/2030 4.000 1,000000 4.000',
                     'Lettura Rilevata al 02/01/2030 0 1,000000 0',
                     'Lettura Rilevata al 31/01/2030 80 1,000000 80']
        invoice=self.parse(pages)
        self.assertEqual(invoice.attributes['gas_conversion']['metered_mc'],'80.0')
        self.assertEqual(invoice.attributes['gas_conversion']['coefficient_c'],'1.000000')
        self.assertEqual(invoice.attributes['calorific_value']['value'],'0.039500')
        self.assertEqual([r['mc_as_printed'] for r in invoice.attributes['meter_readings']],['4000','0','80'])
        self.assertTrue(all(r['source_page']==3 for r in invoice.attributes['meter_readings']))
        self.assertEqual(invoice.consumptions[0].quantity,Decimal('80.0000'))

    def test_printed_index_is_not_replaced_by_billed_energy_price(self):
        invoice=self.parse(invoice_pages(demo_records()[2]))
        index=next(t for t in invoice.tariffs if t.kind=='index')
        energy=next(c for c in invoice.charges if c.category=='energy')
        self.assertEqual(index.value,Decimal('0.80000000'))
        self.assertEqual(energy.unit_price,Decimal('0.50000000'))
        self.assertEqual((index.source.page,energy.source.page),(2,3))
