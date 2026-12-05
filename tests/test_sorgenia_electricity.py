"""Electricity extraction tested with synthetic native rows and demo PDFs."""

from decimal import Decimal
import unittest
from energia.demo import demo_records, invoice_pages, pdf_bytes
from energia.parsers import ParseError, ParserRegistry, read_pdf
from energia.parsers.sorgenia import SorgeniaElectricityParser, sorgenia_parsers
from sorgenia_fixtures import native_pages


class SorgeniaElectricityTests(unittest.TestCase):
    def parse(self, pages):
        return ParserRegistry(sorgenia_parsers()).parse(read_pdf(pdf_bytes(pages)))

    def test_native_and_demo_rows_preserve_exact_prices_taxes_and_bands(self):
        for expected in [r for r in demo_records() if r.supply_id.endswith('electricity')]:
            for builder in (native_pages, invoice_pages):
                with self.subTest(invoice=expected.id, format=builder.__name__):
                    result = self.parse(builder(expected))
                    invoice = result.batch.invoices[0]
                    self.assertEqual(invoice.number, expected.number)
                    self.assertEqual(invoice.service_total_cents, expected.service_total_cents)
                    self.assertEqual(invoice.payable_total_cents, expected.payable_total_cents)
                    self.assertEqual(invoice.tv_license_cents, 900)
                    self.assertEqual({r.band:r.quantity for r in invoice.consumptions},{r.band:r.quantity for r in expected.consumptions})
                    self.assertEqual([(r.amount_cents,r.unit_price) for r in invoice.charges],[(r.amount_cents,r.unit_price) for r in expected.charges])
                    self.assertEqual([(r.kind,r.amount_cents,r.rate,r.taxable_cents) for r in invoice.taxes],[(r.kind,r.amount_cents,r.rate,r.taxable_cents) for r in expected.taxes])
                    self.assertTrue(all(r.source.page==3 for r in (*invoice.charges,*invoice.taxes)))
                    self.assertEqual(str(invoice.charges[0].unit_price),'0.13000000')

    def test_native_offer_continuation_and_readings_have_original_pages(self):
        pages=native_pages(demo_records()[0])
        pages[1]=[line for line in pages[1] if not line.startswith('Fee:')]
        pages.insert(2,['Fee gen-30 0,0200 €/kWh'])
        result=self.parse(pages)
        invoice=result.batch.invoices[0]
        fee=next(t for t in invoice.tariffs if t.kind=='fee')
        self.assertEqual((fee.value,fee.source.page),(Decimal('0.0200'),3))
        self.assertEqual(len(invoice.attributes['meter_readings']),2)
        self.assertEqual(invoice.attributes['meter_readings'][0]['source_page'],4)
        self.assertEqual(result.batch.contracts[0].starts_on.isoformat(),'2030-01-01')

    def test_missing_detail_and_malformed_rows_are_explicit(self):
        for mode,code in (('missing','missing_details'),('broken','extraction_error')):
            pages=native_pages(demo_records()[0])
            if mode=='missing':pages=pages[:2]
            else:pages[2]=[line.replace('0,13000000','UNREADABLE') for line in pages[2]]
            with self.subTest(mode=mode),self.assertRaises(ParseError) as caught:self.parse(pages)
            self.assertEqual(caught.exception.code,code)

    def test_estimated_bands_are_explicit(self):
        pages=native_pages(demo_records()[0])
        pages=[[line.replace('consumi effettivi','consumi stimati').replace('Consumi Effettivi','Consumi Stimati') for line in page] for page in pages]
        invoice=self.parse(pages).batch.invoices[0]
        self.assertTrue(all(r.kind=='estimated' for r in invoice.consumptions))
        self.assertEqual(next(r.quantity for r in invoice.consumptions if r.band=='total'),Decimal('100'))

    def test_other_supplier_and_gas_are_not_claimed(self):
        parser=SorgeniaElectricityParser()
        pages=native_pages(demo_records()[0])
        pages[0]=[l.replace('Sorgenia','Other supplier') for l in pages[0]]
        self.assertEqual(parser.detect(read_pdf(pdf_bytes(pages))).status,'no_match')
        self.assertEqual(parser.detect(read_pdf(pdf_bytes(invoice_pages(demo_records()[1])))).status,'no_match')
