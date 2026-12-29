from lxml import etree

from odoo import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.account_edi_ubl_cii.tools import cii_facturx_invoice

NS = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}

PLAIN = ["TypeCode", "CategoryCode", "RateApplicablePercent"]
WITH_REASON = ["TypeCode", "ExemptionReason", "CategoryCode", "ExemptionReasonCode", "RateApplicablePercent"]


@tagged("post_install", "-at_install")
class TestEinvoiceLineExemptionReason(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Where a company has the VIES check switched on, Odoo looks the VAT number of the test
        # company up on the internet, is not allowed to during tests, and logs that as an error.
        cls.enterClassContext(mute_logger("odoo.addons.l10n_eu_account_vies.models.res_partner"))
        germany = cls.env.ref("base.de")
        france = cls.env.ref("base.fr")
        # The seller needs a VAT number for Odoo to tell an intra-community supply. The number is
        # one that Odoo's own e-invoice tests use.
        cls.env.company.partner_id.write(
            {"street": "Hauptstr. 1", "zip": "10115", "city": "Berlin", "country_id": germany.id, "vat": "DE257486969"}
        )
        partner = cls.env["res.partner"]
        cls.customer_de = partner.create(
            {
                "name": "Inland GmbH",
                "is_company": True,
                "street": "Nebenstr. 2",
                "zip": "20095",
                "city": "Hamburg",
                "country_id": germany.id,
            }
        )
        cls.customer_fr = partner.create(
            {
                "name": "Client SARL",
                "is_company": True,
                "street": "1 rue de la Paix",
                "zip": "75002",
                "city": "Paris",
                "country_id": france.id,
            }
        )
        tax = cls.env["account.tax"]
        cls.tax_19 = tax.create({"name": "19 % test", "amount": 19.0, "amount_type": "percent", "type_tax_use": "sale"})
        cls.tax_0 = tax.create({"name": "0 % test", "amount": 0.0, "amount_type": "percent", "type_tax_use": "sale"})
        cls.tax_reverse = tax.create(
            {
                "name": "0 % reverse charge test",
                "amount": 0.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "ubl_cii_tax_category_code": "AE",
                "ubl_cii_tax_exemption_reason_code": "VATEX-EU-AE",
            }
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _invoice(self, partner, taxes):
        move = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": partner.id,
                "invoice_date": "2026-01-15",
                "invoice_line_ids": [
                    Command.create(
                        {"product_id": self.product_a.id, "quantity": 1, "price_unit": 100.0, "tax_ids": [Command.set(tax.ids)]}
                    )
                    for tax in taxes
                ],
            }
        )
        move.action_post()
        return move

    def _taxes(self, move):
        """The tax of each line and each group of the VAT breakdown, as lists of
        (element name, text) in the order they are written."""
        xml, _errors = self.env["account.edi.xml.cii"]._export_invoice(move)
        tree = etree.fromstring(xml)

        def read(node):
            return [(etree.QName(child).localname, child.text) for child in node]

        lines = [
            read(node)
            for node in tree.findall(
                ".//ram:IncludedSupplyChainTradeLineItem/ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax", NS
            )
        ]
        breakdown = [read(node) for node in tree.findall(".//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax", NS)]
        return lines, breakdown

    # ------------------------------------------------------------------
    # tests
    # ------------------------------------------------------------------
    def test_template_names_the_reason_where_the_schema_has_it(self):
        line_tax = cii_facturx_invoice.LineItem["ram:SpecifiedLineTradeSettlement"]["ram:ApplicableTradeTax"]
        self.assertEqual(list(line_tax), ["ram:%s" % name for name in WITH_REASON])
        # and the template of the document is the one that was extended
        document = cii_facturx_invoice.CrossIndustryInvoice
        lines = document["rsm:SupplyChainTradeTransaction"]["ram:IncludedSupplyChainTradeLineItem"]
        self.assertIs(lines["ram:SpecifiedLineTradeSettlement"]["ram:ApplicableTradeTax"], line_tax)

    def test_intra_community_lines_carry_the_reason_of_the_breakdown(self):
        lines, breakdown = self._taxes(self._invoice(self.customer_fr, [self.tax_0, self.tax_0]))
        self.assertEqual(len(breakdown), 1)
        group = dict(breakdown[0])
        self.assertEqual(group["CategoryCode"], "K")
        self.assertTrue(group["ExemptionReason"])
        self.assertEqual(group["ExemptionReasonCode"], "VATEX-EU-IC")
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertEqual([name for name, _text in line], WITH_REASON)
            self.assertEqual(dict(line)["ExemptionReason"], group["ExemptionReason"])
            self.assertEqual(dict(line)["ExemptionReasonCode"], group["ExemptionReasonCode"])
            self.assertEqual(dict(line)["CategoryCode"], "K")

    def test_reverse_charge_lines_carry_the_reason_of_the_breakdown(self):
        lines, breakdown = self._taxes(self._invoice(self.customer_de, [self.tax_reverse]))
        group = dict(breakdown[0])
        self.assertEqual(group["CategoryCode"], "AE")
        self.assertEqual(group["ExemptionReasonCode"], "VATEX-EU-AE")
        self.assertTrue(group["ExemptionReason"])
        self.assertEqual([name for name, _text in lines[0]], WITH_REASON)
        self.assertEqual(dict(lines[0])["ExemptionReason"], group["ExemptionReason"])
        self.assertEqual(dict(lines[0])["ExemptionReasonCode"], "VATEX-EU-AE")

    def test_taxed_lines_stay_as_they_were(self):
        lines, breakdown = self._taxes(self._invoice(self.customer_de, [self.tax_19]))
        self.assertEqual(dict(breakdown[0])["CategoryCode"], "S")
        self.assertNotIn("ExemptionReason", dict(breakdown[0]))
        self.assertEqual([name for name, _text in lines[0]], PLAIN)

    def test_each_line_gets_the_reason_of_its_own_tax(self):
        lines, breakdown = self._taxes(self._invoice(self.customer_fr, [self.tax_19, self.tax_0]))
        self.assertEqual(sorted(dict(group)["CategoryCode"] for group in breakdown), ["K", "S"])
        by_category = {dict(line)["CategoryCode"]: line for line in lines}
        self.assertEqual([name for name, _text in by_category["S"]], PLAIN)
        self.assertEqual([name for name, _text in by_category["K"]], WITH_REASON)
        self.assertEqual(dict(by_category["K"])["ExemptionReasonCode"], "VATEX-EU-IC")
