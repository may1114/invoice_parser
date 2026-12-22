import xml.etree.ElementTree as ET
from decimal import Decimal
from schema import InvoiceData, InvoiceItem, InvoiceTypeEnum
from classifier import classify_invoice_by_text

def parse_sd_xml(xml_path: str) -> InvoiceData:
    """
    解析数电国标发票xml
    """
    print(f"解析数电国标发票xml: {xml_path}")
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns = {"fp": "http://www.chinatax.gov.cn/schema/fapiao"}
    raw_text = ET.tostring(root, encoding="unicode")
    inv_type = classify_invoice_by_text(raw_text)

    invoice = InvoiceData(
        file_type="xml",
        invoice_type=inv_type,
        parse_source="sd_xml",
        parse_confidence=0.98
    )
    invoice.invoice_code = root.findtext(".//fp:FPDM", namespaces=ns)
    invoice.invoice_no = root.findtext(".//fp:FPHM", namespaces=ns)
    invoice.invoice_date = root.findtext(".//fp:KPRQ", namespaces=ns)
    invoice.check_code = root.findtext(".//fp:JYM", namespaces=ns)

    invoice.buyer_name = root.findtext(".//fp:GMFMC", namespaces=ns)
    invoice.buyer_tax_no = root.findtext(".//fp:GMFSH", namespaces=ns)
    invoice.seller_name = root.findtext(".//fp:XSFMC", namespaces=ns)
    invoice.seller_tax_no = root.findtext(".//fp:XSFSBH", namespaces=ns)

    total_amt = root.findtext(".//fp:HJJE", namespaces=ns)
    total_tax = root.findtext(".//fp:HJSE", namespaces=ns)
    total_all = root.findtext(".//fp:JSHJ", namespaces=ns)
    if total_amt:
        invoice.total_amount = Decimal(total_amt)
    if total_tax:
        invoice.total_tax = Decimal(total_tax)
    if total_all:
        invoice.total_amount_with_tax = Decimal(total_all)
    invoice.remark = root.findtext(".//fp:BZ", namespaces=ns)

    items = []
    for item_node in root.findall(".//fp:FPXXMX", namespaces=ns):
        item = InvoiceItem(
            item_name=item_node.findtext("fp:XMMC", namespaces=ns),
            spec=item_node.findtext("fp:GGXH", namespaces=ns),
            unit=item_node.findtext("fp:DW", namespaces=ns),
            quantity=Decimal(item_node.findtext("fp:SL", namespaces=ns)) if item_node.findtext("fp:SL", namespaces=ns) else None,
            unit_price=Decimal(item_node.findtext("fp:DJ", namespaces=ns)) if item_node.findtext("fp:DJ", namespaces=ns) else None,
            amount=Decimal(item_node.findtext("fp:JE", namespaces=ns)) if item_node.findtext("fp:JE", namespaces=ns) else None,
            tax_rate=item_node.findtext("fp:SLV", namespaces=ns),
            tax_amount=Decimal(item_node.findtext("fp:SE", namespaces=ns)) if item_node.findtext("fp:SE", namespaces=ns) else None,
        )
        items.append(item)
    invoice.items = items
    return invoice
