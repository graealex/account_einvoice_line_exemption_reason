from odoo import models

from odoo.addons.account_edi_ubl_cii.tools import cii_facturx_invoice

REASON = "ram:ExemptionReason"
REASON_CODE = "ram:ExemptionReasonCode"


def extend_line_tax_template(template):
    """Let the tax of a line carry the exemption reason and its code.

    Odoo renders the invoice from dictionaries against a template that names
    every element a node may have, in the order of the schema, and refuses an
    element the template does not name. For the tax of a line it names type,
    category and rate. The two elements are put where the schema of the
    profile EXTENDED has them: the reason after the type, the code after the
    category.

    The template is one dictionary for the whole server process. Naming two
    more elements changes nothing for a database without this module: an
    element nobody fills in is not written.
    """
    line_tax = template["ram:SpecifiedLineTradeSettlement"]["ram:ApplicableTradeTax"]
    if REASON in line_tax and REASON_CODE in line_tax:
        return
    names = {}
    for name, value in line_tax.items():
        names[name] = value
        if name == "ram:TypeCode":
            names.setdefault(REASON, line_tax.get(REASON, {}))
        elif name == "ram:CategoryCode":
            names.setdefault(REASON_CODE, line_tax.get(REASON_CODE, {}))
    # in place: the template of the document refers to this very dictionary
    line_tax.clear()
    line_tax.update(names)


extend_line_tax_template(cii_facturx_invoice.LineItem)


class AccountEdiCii(models.AbstractModel):
    _inherit = "account.edi.cii"

    def _cii_get_line_applicable_trade_tax_nodes(self, vals, base_line):
        """Give each tax of a line the exemption reason (BT-X-96) and its code
        (BT-X-97) that the VAT breakdown of the invoice (BT-120, BT-121)
        carries for the same tax.

        Odoo works both out from the same grouping key and writes them into
        the breakdown only. The rules of ZUGFeRD 2.5 / Factur-X 1.09 and later
        add up the lines of a breakdown group by category, rate and exemption
        reason; a line without the reason belongs to no group, and the taxable
        amount of the group then counts as unexplained (BR-FXEXT-AE-08rev and
        its siblings for the other categories, a warning today).
        """
        nodes = super()._cii_get_line_applicable_trade_tax_nodes(vals, base_line)
        aggregated_values = self.env["account.tax"]._aggregate_base_line_tax_details(
            base_line=base_line,
            grouping_function=lambda base_line, tax_data: self._cii_get_default_applicable_trade_tax_grouping_key(
                base_line=base_line,
                tax_data=tax_data,
                vals=vals,
                currency=vals["currency_id"],
            ),
        )
        grouping_keys = [grouping_key for grouping_key in aggregated_values if grouping_key]
        if len(grouping_keys) != len(nodes):
            # the nodes are not the ones Odoo itself writes: leave them as they are
            return nodes
        for node, grouping_key in zip(nodes, grouping_keys):
            self._einvoice_add_exemption_reason(node, grouping_key)
        return nodes

    def _einvoice_add_exemption_reason(self, node, grouping_key):
        """Add the reason and the code of ``grouping_key`` to the tax node of a
        line, unless the node has them already. The order of the elements is
        the template's."""
        reason = grouping_key.get("tax_exemption_reason")
        code = grouping_key.get("tax_exemption_reason_code")
        if reason and REASON not in node:
            node[REASON] = {"_text": reason}
        if code and REASON_CODE not in node:
            node[REASON_CODE] = {"_text": code}
