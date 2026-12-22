import ofdkit
from schema import InvoiceData, InvoiceItem
from parsers.xml_parser import dispatch_xml_parser

def parse_invoice_ofd(ofd_path: str) -> InvoiceData:
    with ofdkit.open(ofd_path) as doc:
        data = doc.invoice()
        print(f"OFD解析结果: {data}")
        text = doc.text()
        print(f"OFD文本提取结果: {text}")
    # # 优先读取OFD包内嵌入的业务XML
    # inner_xml_path = ofd.get_invoice_xml_path()
    # if inner_xml_path:
    #     # 里面有结构化XML，直接走xml分发逻辑
    #     return dispatch_xml_parser(inner_xml_path)
    # # 没有内嵌结构化XML，降级：提取文本，交给LLM
    # text = ofd.get_page_text()
    invoice = InvoiceData(
        file_type="ofd",
        parse_source="ofd_text_fallback",
        parse_confidence=0.65
    )
    # 这里返回后，上层main会继续丢给llm_parser
    invoice.remark = text
    return invoice
