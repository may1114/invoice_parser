# -*- coding: utf-8 -*-
"""发票解析规则表：字段同义词、票种识别、扩展字段定义。

设计要点
--------
1. 全部票种共用一套统一字段（core schema）。票种差异只体现在两处：
   - 票面叫法不同      -> FIELD_SYNONYMS（同义词表）
   - 该票种特有字段    -> EXT_FIELDS（扩展字段表）
2. 规则集中在本文件，解析逻辑里不硬编码任何票面文字。
3. 实测事实：不同开票系统导出的字段命名差异极大，同一个"发票号码"可能叫
   InvoiceNumber / InvoiceNo / 发票号码 / 票据号码，因此必须靠同义词表兜住。

真实文件中的标签名（含命名空间、BOM、中英混排）以实际文件为准，
本表按主流开票平台与税务端导出习惯整理，可按需增补。
"""

CURRENCY_DEFAULT = "CNY"

# ------------------------------------------------------------------ 统一字段同义词
# key  : 统一字段路径（点号分层，items[] 表示明细行字段）
# value: 该字段在各票面上可能出现的写法（顺序无关，匹配时取最长命中）
FIELD_SYNONYMS = {
    # ---------------- identity 票面身份 ----------------
    "core":{
        "invoice_code": [
            "发票代码", "票据代码", "电子票据代码", "财政票据代码",
            "InvoiceCode", "invoiceCode", "InvoiceCodeValue", "BillCode", "billCode",
        ],
        "invoice_no": [
            "发票号码", "票据号码", "电子票据号码", "票号",
            "InvoiceNumber", "invoiceNumber", "InvoiceNo", "invoiceNo",
            "BillNo", "billNo", "InvoiceNum",
        ],
        "invoice_date": [
            "开票日期", "开票时间", "开具日期", "票据日期", "开具时间",
            "IssueDate", "issueDate", "IssueTime", "issueTime", "BillDate", "billDate",
        ],
        "check_code": [
            "校验码", " CheckCode", "CheckCode", "checkCode", "VerifyCode",
        ],
        # "machine_code": [
        #     "机器编号", "机器码", "MachineCode", "machineCode",
        # ],
        "buyer_name": [
            "购买方名称", "购方名称", "购买方", "买方名称", "购方",
            "交款人", "患者姓名", "乘车人", "乘机人",
            "BuyerName", "buyerName", "Buyer", "PayerName", "payer",
            "PurchaserName", "payerName",
        ],
        "buyer_tax_no": [
            "纳税人识别号", "购买方纳税人识别号", "购方税号", "购买方税号",
            "交款人统一社会信用代码", "统一社会信用代码",
            "BuyerTaxID", "buyerTaxId", "BuyerId", "BuyerTaxNo", "TaxpayerID",
        ],
        "buyer_addr_tel": [
            "购买方地址电话", "购方地址电话", "购买方地址、电话", "BuyerAddressPhone",
        ],
        "buyer_bank_account": [
            "购买方开户行及账号", "购方开户行及账号", "BuyerBankAccount",
        ],
    
        # ---------------- seller 销售方 ----------------
        "seller_name": [
            "销售方名称", "销方名称", "销售方", "销方", "卖方名称",
            "收款单位", "开票单位", "医疗机构名称","收款单位(章)","收款单位章",
            "SellerName", "sellerName", "Seller", "SalerName", "PayeeName",
        ],
        "seller_tax_no": [
            "销售方纳税人识别号", "销方税号", "销售方税号", "销方纳税人识别号",
            "SellerTaxID", "sellerTaxId", "SellerId", "SellerTaxNo", "SalerTaxId",
        ],
        "seller_addr_tel": [
            "销售方地址电话", "销方地址电话", "销售方地址、电话", "SellerAddressPhone",
        ],
        "seller_bank_account": [
            "销售方开户行及账号", "销方开户行及账号", "SellerBankAccount",
        ],
        "total_amount_with_tax": [
            "价税合计", "价税合计（小写）", "价税合计小写", "含税金额", "金额合计（小写）",
            "金额合计小写", "开票总金额", "总金额", "小写", "小写金额","（小写）",
            "TotalAmount", "totalAmount", "TaxInclusiveAmount", "Total",
            "totalAmt", "GrandTotal",
        ],
        "total_amount": [
            "金额", "不含税金额", "合计金额", "金额合计", "合计",
            "Amount", "amount", "TaxExclusiveAmount", "amountWithoutTax",
            "TotalAmountWithoutTax",
        ],
        "total_tax": [
            "税额", "合计税额", "总税额", "TaxAmount", "taxAmount", "TotalTax",
        ],
        "total_amount_with_tax_in_words": [
            "价税合计（大写）", "价税合计大写", "金额合计（大写）", "金额合计大写",
            "合计金额（大写）", "大写", "大写金额",
            "TotalInWords", "AmountInWords", "totalAmountInWords",
        ],
        "remark": ["备注", "备注栏", "Remark", "remark", "Note", "note"],
        "creator": ["开票人", "开票人名称", "开票人姓名"]
    },  
    "items":{
        # ---------------- items[] 明细行 ----------------
        "item_name": [
            "货物或应税劳务名称", "货物或应税劳务、服务名称", "项目名称", "商品名称",
            "货物名称", "服务名称", "项目",
            "Description", "ItemName", "itemName", "GoodsName", "projectName",
            "ProjectName",
        ],
        "spec": [
            "规格型号", "规格", "Specification", "spec", "Spec",
        ],
        "unit": [
            "单位", "计量单位", "Unit", "unit",
        ],
        "quantity": [
            "数量", "Quantity", "quantity", "Qty",
        ],
        "unit_price": [
            "单价", "UnitPrice", "unitPrice", "Price",
        ],
        "amount": [
            "金额", "金额(元)","Amount", "amount", "TotalAmount", "LineAmount", 
        ],
        "tax_rate": [
            "税率", "税率/征收率", "TaxRate", "taxRate",
        ],
        "tax_amount": [
            "税额", "TaxAmount", "taxAmount",
        ],
        "remark": ["备注"]
        # "items[].tax_category_code": [
        #     "税收分类编码", "商品和服务税收分类编码", "税收分类",
        #     "TaxClassificationCode", "TaxCategoryCode",
        # ],
    }

    
}
# ------------------------------------------------------------------ 项目详细正则
ITEM_PATTERN_STR = {
  "item_name": r"(?P<item_name>[^\s]+)",
  "spec": r"(?P<spec>\d+(?:\.\d+)?\s*(ml|l|g|kg|mg|cm|m|mm|inch|英寸|斤|两|pcs|片|粒|盒|瓶))?",
  "unit": r"(?P<unit>[\u4e00-\u9fa5A-Za-z]{1,4})?",
  "quantity": r"(?P<quantity>\d+)?",
  "unit_price": r"(?P<unit_price>\d+(\.\d+)?)?",
  "amount": r"(?P<amount>\d+\.\d{2,})(?![0-9])",
  "tax_rate": r"(?P<tax_rate>\d+(?:\.\d+)?%)?",
  "tax_amount": r"(?P<tax_amount>\d+(?:\.\d+)?)?",
  "tax_category_code": r"(?P<tax_category_code>\d+)?",
  "remark": r"(?P<remark>.*?)?",
  "tail":r"(?P<tail>.*?)?"
}

ITEM_PATTERN_LA_STR = {
  "item_name": r"(?=\s*[^\s]+\s+",
  "spec": r"(?:\d+(?:\.\d+)?\s*(ml|l|g|kg|mg|cm|m|mm|inch|英寸|斤|两|pcs|片|粒|盒|瓶)\s+)?",
  "unit": r"(?:[\u4e00-\u9fa5A-Za-z]{1,4}\s+)?",
  "quantity": r"(?:\d+\s+)?",
  "unit_price": r"(?:\d+(\.\d+)?\s+)?",
  "amount": r"(?:\d+\.\d{2,})(?![0-9])",
  "tax_rate": r"(?:\d+(?:\.\d+)?%\s+)?",
  "tax_amount": r"(?:\d+(?:\.\d+)?\s+)?",
  "tax_category_code": r"(?:\d+\s+)?",
}
# ------------------------------------------------------------------ 票种表
# code -> (票种名称, 内部类别, 载体)
# 说明：数电票（全电发票）票面通常直接标注"电子发票（普通发票）""电子发票（增值税专用发票）"，
#       并不使用老式发票代码；老式代码仅用于纸质票与税控电子票。
# DOC_TYPE_TABLE = {
#     "01": ("增值税专用发票", "vat_special", "paper"),
#     "04": ("增值税普通发票", "vat_normal", "paper"),
#     "08": ("增值税电子专用发票", "vat_special", "electronic"),
#     "10": ("增值税电子普通发票", "vat_normal", "electronic"),
#     "0910": ("电子发票（普通发票）", "vat_normal", "electronic"),
#     "0920": ("电子发票（增值税专用发票）", "vat_special", "electronic"),
#     "61": ("电子发票（铁路电子客票）", "railway_eticket", "electronic"),
#     "83": ("航空运输电子客票行程单", "air_itinerary", "electronic"),
#     "15": ("机动车销售统一发票", "vehicle_sale", "paper"),
#     "16": ("二手车销售统一发票", "vehicle_used", "paper"),
#     "medical": ("医疗收费电子票据", "medical", "electronic"),
# }

# 票种识别：按票面标题 / 特征关键字判定，从上到下取第一个命中的
# (匹配关键字列表, 全部命中才算 / 任一命中即可, 票种 key)
# TITLE_RULES = [
#     (["医疗", "财政"], "medical"),
#     (["医疗", "票据"], "medical"),
#     (["铁路电子客票"], "railway_eticket"),
#     (["航空运输电子客票行程单"], "air_itinerary"),
#     (["航空运输电子客票"], "air_itinerary"),
#     (["机动车销售统一发票"], "vehicle_sale"),
#     (["二手车销售统一发票"], "vehicle_used"),
#     (["增值税专用发票"], "vat_special"),
#     (["专用发票"], "vat_special"),
#     (["普通发票"], "vat_normal"),
#     (["电子发票"], "vat_normal"),
# ]

# 内部类别 -> 展示名 / 载体，供没有代码时回填 doc_type
# CATEGORY_INFO = {
#     "vat_special": ("增值税专用发票", "paper"),
#     "vat_normal": ("增值税普通发票", "paper"),
#     "vat_special_e": ("电子发票（增值税专用发票）", "electronic"),
#     "vat_normal_e": ("电子发票（普通发票）", "electronic"),
#     "railway_eticket": ("电子发票（铁路电子客票）", "electronic"),
#     "air_itinerary": ("航空运输电子客票行程单", "electronic"),
#     "vehicle_sale": ("机动车销售统一发票", "paper"),
#     "vehicle_used": ("二手车销售统一发票", "paper"),
#     "medical": ("医疗收费电子票据", "electronic"),
#     "unknown": ("未识别票种", "unknown"),
# }

# ------------------------------------------------------------------ 扩展字段
# 票种特有字段，统一放进输出的 ext 节点
from schema import InvoiceTypeEnum
EXT_FIELDS = {
    InvoiceTypeEnum.EL_MEDICAL: {
        "bus_no": ["业务流水号", "业务流水号编号", "busNo"],
        "visit_no": ["门诊号", "住院号", "就诊号", "visitNo", "outpatientNo"],
        "visit_date": ["就诊日期", "就诊时间", "visitDate"],
        "medical_org_type": ["医疗机构类型", "机构类型"],
        "insurance_type": ["医保类型", "医保类别"],
        "insurance_no": ["医保编号", "医保号"],
        "patient_gender": ["性别", "患者性别"],
        "fund_payment": ["医保统筹基金支付", "统筹基金支付"],
        "other_payment": ["其他支付"],
        "account_payment": ["个人账户支付"],
        "cash_payment": ["个人现金支付"],
        "self_pay": ["个人自付"],
        "self_expense": ["个人自费"],
        "payee": ["收款人", "收款员", "收费员"],
        "checker": ["复核人", "checker"],
        "author": ["票据编制人", "author"],
    },
    InvoiceTypeEnum.SD_RAIL: {
        "passenger": ["乘车人", "旅客姓名"],
        "id_no": ["身份证件号", "证件号"],
        "train_no": ["车次"],
        "from_station": ["出发站", "始发站"],
        "to_station": ["到达站", "终到站"],
        "travel_date": ["乘车日期"],
        "seat_class": ["席别", "座位类型"],
    },
    InvoiceTypeEnum.SD_AIR: {
        "passenger": ["乘机人", "旅客姓名"],
        "id_no": ["身份证件号", "证件号"],
        "flight_no": ["航班号"],
        "cabin_class": ["舱位", "座位等级"],
        "fuel_surcharge": ["燃油附加费"],
        "caac_fund": ["民航发展基金"],
    },
    InvoiceTypeEnum.SD_MOTOR: {
        "vin": ["车辆识别代号", "车架号", "车辆识别代码"],
        "model": ["厂牌型号", "车辆型号"],
        "engine_no": ["发动机号"],
        "tonnage": ["吨位"],
        "seats": ["座位数", "载客人数"],
    },
    # "vehicle_used": {
    #     "vin": ["车辆识别代号", "车架号"],
    #     "model": ["厂牌型号", "车辆型号"],
    #     "plate_no": ["车牌号", "号牌号码"],
    # },
    # "toll": {
    #     "plate_no": ["车牌号", "车牌号码"],
    #     "entry_station": ["入口站", "入口收费站"],
    #     "exit_station": ["出口站", "出口收费站"],
    #     "pass_date": ["通行日期"],
    # },
}


def normalize_key(key):
    """归一化票面字段名：去空白、去冒号、全角括号转半角、统一小写。

    注意：**保留括号内的内容**，不能把"（小写）""（大写）"去掉。
    原因：票面上"金额合计（小写）"是总金额，"金额合计"不含税金额，
    去掉括号后两者会撞成同一个键，把医疗票据总额错认成不含税金额。

    例：
        "价税合计（小写）" -> "价税合计(小写)"
        "金额（元)"        -> "金额(元)"
        "Invoice No:"      -> "invoiceno"
    """
    if key is None:
        return ""
    s = str(key).strip()
    s = s.replace("：", "").replace(":", "")
    s = s.replace("（", "(").replace("）", ")")
    s = s.replace(" ", "").replace("\u3000", "")
    return s.lower()


def build_synonym_index():
    """把同义词表压成 归一化写法 -> 统一字段路径 的索引，并记录原始长度用于最长匹配。"""
    index = {}
    for path, words in FIELD_SYNONYMS.items():
        for w in words:
            index[normalize_key(w)] = (path, len(normalize_key(w)))
            index.setdefault(w.strip(), (path, len(w.strip())))
    return index
