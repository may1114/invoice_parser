from pydantic import BaseModel, Field
from enum import Enum
from decimal import Decimal
from typing import Any


# 票种枚举
class InvoiceTypeEnum(Enum):
    SD_ZHUAN = "数电增值税专用发票"
    SD_PU = "数电增值税普通发票"
    SD_ELEC_TOLL = "数电通行费电子发票"
    SD_MOTOR = "数电机动车销售统一发票"
    SD_RAIL = "铁路电子客票"
    SD_AIR = "航空运输电子客票行程单"
    OLD_TAX_PU = "老税控增值税电子普通发票"
    OLD_TAX_ZHUAN = "老税控增值税专用发票"
    QUOTA = "定额发票"
    TAXI = "出租车发票"
    EL_PU = "电子发票"
    EL_MEDICAL = "医疗收费电子票据"
    UNKNOWN = "未知票种"


class InvoiceItem(BaseModel):
    """
    发票商品明细
    """
    item_name: str = None
    spec: str | None = ""
    unit: str | None = ""
    quantity: Decimal | None = Decimal(0)
    unit_price: Decimal | None = Decimal(0)
    amount: Decimal | None = Decimal(0)
    tax_rate: str | None = ""
    tax_amount: Decimal | None = Decimal(0)

class InvoiceData(BaseModel):
    """统一发票结构化对象，财务系统直接映射"""
    file_path: str | None = Field("", description="源文件路径")
    file_type: str = Field(description="源文件类型: xml/ofd/pdf/image")
    invoice_type: str = Field(None, description="专票/普票/数电票/通行费/机动车等")
    invoice_code: str | None = ""
    invoice_no: str | None=  ""
    invoice_date: str | None= ""
    check_code: str | None = Field("", description="校验码")
    creator: str = Field(None, description="开票人")

    buyer_name: str = None
    buyer_tax_no: str | None = ""
    buyer_addr_tel: str | None = ""
    buyer_bank_account: str | None = ""

    seller_name: str = None
    seller_tax_no: str | None = ""
    seller_addr_tel: str | None = ""
    seller_bank_account: str | None = ""

    total_amount: Decimal | None = Field(Decimal(0), description="不含税金额合计")
    total_tax: Decimal | None = Field(Decimal(0), description="税额合计")
    total_amount_with_tax: Decimal | None = Field(Decimal(0), description="价税合计")
    total_amount_with_tax_in_words: str | None = Field("", description="价税合计大写")
    remark: str | None = ""
    items: list[InvoiceItem] = []
    # 扩展字段：医疗/铁路/航空/机动车特有
    ext: dict[str,Any] = {}
    parse_source: str = Field(description="解析来源：xml/ofd/pdf_text/ocr/llm")
    parse_confidence: float = Field(None, description="置信度，llm场景使用")


def dict_to_invoice_data(data: dict[str, Any]) -> InvoiceData:
    items = []
    for it in data.get("items", []):
        item = InvoiceItem(
            item_name=it.get("item_name"),
            spec=it.get("spec", ""),
            unit=it.get("unit", ""),
            quantity=Decimal(it["quantity"]) if it.get("quantity") else None,
            unit_price=Decimal(it["unit_price"]) if it.get("unit_price") else None,
            amount=Decimal(it["amount"]) if it.get("amount") else None,
            tax_rate=it.get("tax_rate", ""),
            tax_amount=Decimal(it["tax_amount"]) if it.get("tax_amount") else None
        )
        items.append(item)
    inv = InvoiceData(
        file_type=data.get("file_type", "unknown"),
        file_path=data.get("file_path",""),
        invoice_type=data.get("invoice_type", InvoiceTypeEnum.UNKNOWN),
        invoice_code=data.get("invoice_code"),
        invoice_no=data.get("invoice_no"),
        invoice_date=data.get("invoice_date"),
        check_code=data.get("check_code"),
        buyer_name=data.get("buyer_name"),
        buyer_tax_no=data.get("buyer_tax_no"),
        buyer_addr_tel=data.get("buyer_addr_tel"),
        buyer_bank_account=data.get("buyer_bank_account"),
        seller_name=data.get("seller_name"),
        seller_tax_no=data.get("seller_tax_no"),
        seller_addr_tel=data.get("seller_addr_tel"),
        seller_bank_account=data.get("seller_bank_account"),
        total_amount=Decimal(data["total_amount"]) if data.get("total_amount") else None,
        total_tax=Decimal(data["total_tax"]) if data.get("total_tax") else None,
        total_amount_with_tax=Decimal(data["total_amount_with_tax"]) if data.get("total_amount_with_tax") else None,
        remark=data.get("remark"),
        items=items,
        ext=data.get("ext", {}),
        parse_source=data.get("parse_source", "unknown"),
        parse_confidence=data.get("parse_confidence", 0.6)

    )
    return inv
