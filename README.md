# VAT Exemption Reason on E-Invoice Lines (BT-X-96, BT-X-97)

**Replaced by [`account_einvoice_valid_data`](https://github.com/graealex/account_einvoice_valid_data)**, which
contains this correction together with the others for the same file. This module is not maintained any further:
install that one, then uninstall this one.

Odoo 20 writes the VAT exemption reason of a ZUGFeRD / Factur-X invoice, as text and as code, into the VAT breakdown at
the foot of the invoice only. The tax of each line carries its type, category and rate and no reason.

Since ZUGFeRD 2.5 / Factur-X 1.09 the rules of the profile EXTENDED, which is the profile Odoo writes, add up the lines
of a breakdown group by category, rate and exemption reason. A line without the reason belongs to no group, so the
taxable amount of the group counts as unexplained. Validators report this as a warning (`BR-FXEXT-AE-08rev` for reverse
charge, and the same rule for the other categories), and the rule text announces that it will be the only way that
counts. It concerns every invoice whose taxes have an exemption reason: reverse charge, intra-community supply, export,
exempt.

With this module, the tax of each line carries the exemption reason (BT-X-96) and its code (BT-X-97) of its own tax,
the same values Odoo writes into the breakdown (BT-120, BT-121). A line whose tax has no exemption reason is written
as before.

Not touched: the VAT breakdown, the amounts, invoices in UBL (XRechnung, Peppol BIS 3), where the lines have no place
for an exemption reason.

How: Odoo renders the invoice against a template that names every element a node may have. The module adds the two
elements to the template of a line's tax, at the places the schema has them, and fills them in
(`account.edi.cii._cii_get_line_applicable_trade_tax_nodes`). It does nothing while the system parameter
`account_edi_ubl_cii.use_new_dict_to_xml_helpers` is switched off, which makes Odoo render the old way.

Depends on `account_edi_ubl_cii`. Nothing to configure.

## Tests

`odoo-bin -d <test database> -u account_einvoice_line_exemption_reason --test-tags /account_einvoice_line_exemption_reason --stop-after-init`
