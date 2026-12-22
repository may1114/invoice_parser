import xml.etree.ElementTree as ET
from decimal import Decimal
from schema import InvoiceData, InvoiceItem, InvoiceTypeEnum
from classifier import classify_invoice_by_text

def parse_old_tax_xml(xml_path: str) -> InvoiceData:
    """
    解析老税的xml
    """
    print(f"解析老税发票xml: {xml_path}")
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns = {}
    raw_text = ET.tostring(root, encoding="unicode")
    inv_type = classify_invoice_by_text(raw_text)

    invoice = InvoiceData(
        file_type="xml",
        invoice_type=inv_type,
        parse_source="old_tax_xml",
        parse_confidence=0.95
    )
    # 老税控标签示例，不同服务商略有差异，以你本地样例微调
    invoice.invoice_code = root.findtext(".//FPDM")
    invoice.invoice_no = root.findtext(".//FPHM")
    invoice.invoice_date = root.findtext(".//KPRQ")
    invoice.check_code = root.findtext(".//JYM")

    invoice.buyer_name = root.findtext(".//GMFMC")
    invoice.buyer_tax_no = root.findtext(".//GMFSH")
    invoice.seller_name = root.findtext(".//XSFMC")
    invoice.seller_tax_no = root.findtext(".//XSFSBH")

    total_amt = root.findtext(".//HJJE")
    total_tax = root.findtext(".//HJSE")
    total_all = root.findtext(".//JSHJ")
    if total_amt:
        invoice.total_amount = Decimal(total_amt)
    if total_tax:
        invoice.total_tax = Decimal(total_tax)
    if total_all:
        invoice.total_amount_with_tax = Decimal(total_all)
    invoice.remark = root.findtext(".//BZ")

    items = []
    for item_node in root.findall(".//FPXXMX"):
        item = InvoiceItem(
            item_name=item_node.findtext("XMMC"),
            spec=item_node.findtext("GGXH"),
            unit=item_node.findtext("DW"),
            quantity=Decimal(item_node.findtext("SL")) if item_node.findtext("SL") else None,
            unit_price=Decimal(item_node.findtext("DJ")) if item_node.findtext("DJ") else None,
            amount=Decimal(item_node.findtext("JE")) if item_node.findtext("JE") else None,
            tax_rate=item_node.findtext("SLV"),
            tax_amount=Decimal(item_node.findtext("SE")) if item_node.findtext("SE") else None,
        )
        items.append(item)
    invoice.items = items
    return invoice
