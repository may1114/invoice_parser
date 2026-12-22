from enum import Enum
from schema import InvoiceTypeEnum

def guess_xml_namespace(root_ns: str) -> str:
    """判断XML是 数电国标 / 老税控"""
    if "http://www.chinatax.gov.cn/schema/fapiao" in root_ns:
        return "sd"
    return "old_tax"

def classify_invoice_by_text(text) -> InvoiceTypeEnum:
    """
    根据OCR/提取文本关键词判断票种
    :param text: 原始文本
    :return: InvoiceTypeEnum
    """
    if isinstance(text, str):
        t = text.upper()
    if isinstance(text, list):
        t = " ".join(text).upper() 
    if "机动车销售统一发票" in t:
        return InvoiceTypeEnum.SD_MOTOR
    if "通行费" in t and "电子发票" in t:
        return InvoiceTypeEnum.SD_ELEC_TOLL
    if "铁路电子客票" in t or "车次" in t and "乘车日期" in t:
        return InvoiceTypeEnum.SD_RAIL
    if "航空运输电子客票行程单" in t or "民航发展基金" in t:
        return InvoiceTypeEnum.SD_AIR
    if "增值税专用发票" in t:
        if "数电" in t or "电子发票服务平台" in t:
            return InvoiceTypeEnum.SD_ZHUAN
        else:
            return InvoiceTypeEnum.OLD_TAX_ZHUAN
    if "增值税普通发票" in t:
        if "数电" in t or "电子发票服务平台" in t:
            return InvoiceTypeEnum.SD_PU
        else:
            return InvoiceTypeEnum.OLD_TAX_PU
    if "定额发票" in t:
        return InvoiceTypeEnum.QUOTA
    if "出租车" in t:
        return InvoiceTypeEnum.TAXI
    if "电子发票" in t and ("专用发票" in t or "普通发票" in t or "普发票" in t):
        return InvoiceTypeEnum.EL_PU
    if "医疗" in t and "电子" in t:
        return InvoiceTypeEnum.EL_MEDICAL
    return InvoiceTypeEnum.UNKNOWN
