"""
B2B XML order intake.

Vuln:
  - XXE: XML parsed with external entities + DTD resolution enabled, allowing
    local file read and SSRF via entities. Payload:

      <?xml version="1.0"?>
      <!DOCTYPE order [ <!ENTITY x SYSTEM "file:///etc/passwd"> ]>
      <order><customer>&x;</customer><sku>DSK-100</sku><qty>5</qty></order>
"""
from flask import Blueprint, request, Response
from lxml import etree

from .common import label

bp = Blueprint("b2b", __name__)


@bp.route("/order", methods=["GET", "POST"])
def b2b_order():
    label("b2b.order", "xxe")
    if request.method == "GET":
        return Response(
            "POST an XML order document to this endpoint "
            "(Content-Type: application/xml).", mimetype="text/plain")
    xml_data = request.get_data()
    try:
        # VULNERABLE: resolve_entities + no_network=False + load DTD.
        parser = etree.XMLParser(resolve_entities=True, no_network=False,
                                 load_dtd=True, dtd_validation=False)
        root = etree.fromstring(xml_data, parser)
        customer = root.findtext("customer") or ""
        sku = root.findtext("sku") or ""
        qty = root.findtext("qty") or ""
        return Response(
            f"Order received.\ncustomer={customer}\nsku={sku}\nqty={qty}\n",
            mimetype="text/plain")
    except Exception as e:
        return Response(f"parse error: {e}", status=400, mimetype="text/plain")
