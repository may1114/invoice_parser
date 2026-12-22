import requests
import json
from schema import InvoiceData, InvoiceItem, InvoiceTypeEnum
from decimal import Decimal
import re

LLM_BASE_URL = "https://ws-90br14ibtdafewrm.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
LLM_MODEL = "glm-5.4"
LLM_API_KEY = "sk-ws-H.PRHDPLI.PfQJ.MEUCIEjD6_KdUZWyccHjoufMJbNb2WKJBwnihx9fO3uvtGQgAiEA1zugtfmr0V1ZngjI-9uqs1I0dQFIbFU1bpO4jzoZ47E"

PROMPT_POOL = {
    InvoiceTypeEnum.SD_ZHUAN: """
你是财务票据解析专家，当前票据：数电增值税专用发票。
提取下面OCR文本信息，严格输出JSON，**只输出JSON，无多余文字**。
字段：
invoice_type: "数电增值税专用发票"
invoice_code, invoice_no, invoice_date(yyyy-MM-dd), check_code
buyer_name, buyer_tax_no, buyer_addr_tel, buyer_bank_account
seller_name, seller_tax_no, seller_addr_tel, seller_bank_account
total_amount(不含税合计), total_tax(税额合计), total_amount_with_tax(价税合计)
remark
items数组：item_name,spec,unit,quantity,unit_price,amount,tax_rate,tax_amount
parse_confidence:0~1
识别不到填null.固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
    InvoiceTypeEnum.SD_PU: """
你是财务票据解析专家，当前票据：数电增值税普通发票。
严格输出JSON，只输出JSON，无多余文字。字段同上，识别不到填null。
文本：{ocr_text}
""",
    InvoiceTypeEnum.SD_RAIL: """
当前票据：铁路电子客票，**没有税率、不含税金额、商品明细**！
提取：invoice_type="铁路电子客票"，invoice_no，invoice_date，buyer_name（乘车人），total_amount_with_tax（票价总额），remark（车次、发到站），items留空。
只输出JSON，识别不到填null。固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
    InvoiceTypeEnum.SD_AIR: """
当前票据：航空电子行程单，无增值税明细；提取：乘机人、航班、票价、民航发展基金、合计金额。
invoice_type="航空运输电子客票行程单"，items为空。只输出JSON，识别不到填null。固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
    InvoiceTypeEnum.QUOTA: """
当前票据：定额发票，一般无税号、明细。只提取发票代码、号码、金额、开票日期。items为空。
只输出JSON，识别不到填null。
固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
    InvoiceTypeEnum.TAXI: """
当前票据：出租车发票。提取发票代码、号码、日期、金额，无购销方税号、明细。items为空。
只输出JSON，识别不到填null。
固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
    InvoiceTypeEnum.EL_PU: """
你是财务票据解析专家，当前票据：电子普通发票。
提取：invoice_type="电子普通发票"，invoice_no，invoice_date，
buyer_name, buyer_tax_no, buyer_addr_tel, buyer_bank_account
seller_name, seller_tax_no, seller_addr_tel, seller_bank_account
total_amount(不含税合计), total_tax(税额合计), total_amount_with_tax(价税合计)
remark
items数组：item_name,spec,unit,quantity,unit_price,amount,tax_rate,tax_amount
parse_confidence:0~1
识别不到填null。
固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}    
""",
    InvoiceTypeEnum.UNKNOWN: """
你是财务票据解析专家，未知类型中国发票，OCR文本如下。
严格按照schema输出JSON，识别不到填null，只输出JSON，不加任何解释。
字段：
invoice_type, invoice_code, invoice_no, invoice_date, check_code
buyer_name, buyer_tax_no, buyer_addr_tel, buyer_bank_account
seller_name, seller_tax_no, seller_addr_tel, seller_bank_account
total_amount, total_tax, total_amount_with_tax, remark
items数组: [item_name,spec,unit,quantity,unit_price,amount,tax_rate,tax_amount]
parse_confidence:0~1
固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",
   "INVOICE_ATTACH_ITEM":"""
你是财务票据信息抽取专家，专门解析中国各类发票、财政票据、医疗收费票据的明细行。
【基础规则】
1. 输入是OCR识别出来的文本，可能存在文字乱序、换行错位、表格断裂、附表分页、合并单元格。
2. 只抽取商品/收费明细，和所属票据代码(invoice_code)或号码(invoice_no),开票日期，不要提取抬头、购买方、销售方这些头部信息。
3. 明细固定字段，只输出下面4个，其他字段一律丢弃：
item_name: 项目/商品名称，清洗冗余文字，简短规范,quantity: 数量，数字；无则null,unit_price: 单价，小数；无则null,amount: 该行金额，小数，必填，识别不到则null
4. 过滤规则：
   - 合计、小计、大写金额、备注、税率、税额、收款人、复核、开票人这些不属于明细行，直接跳过，不要放进明细列表。
   - 同一项目被换行拆分的，合并成一条item_name；
   - 多行属于同一个项目（比如备注、说明），合并到item_name，不要拆成多条明细。
   - 不要把表头文字（项目名称、金额、数量）当成明细。
5. 金额校验：识别所有明细的amount，自动求和，和票面合计金额对比；如果差异很大，在result外层增加 check_warn 字段填写差异说明，无异常填""。
6. 输出结构固定，只能是下面格式，禁止增加任何自定义字段：
invoice_no: 票据号码,invoice_date: 开票日期,invoice_code: 票据代码,items:数组item_name: xxx, quantity: 数字或null, unit_price: 数字或null, amount: 数字或null
7. 严格输出纯JSON，不要```、不要注释、不要自然语言说明；数字直接输出，不要加元、逗号千分位；识别失败、没有明细行，items = []
【票种兼容】
增值税电子普票/专票、数电票、财政票据、医疗收费票据、门诊住院单据、附表明细。
【重点提醒】
我们财务系统不需要规格、型号、计量单位，这类信息全部丢掉，不要放进item_name，不要新增字段。  
票据OCR文本内容：
{ocr_text}
""",
InvoiceTypeEnum.EL_MEDICAL: """
你是医疗收费票据抽取专家。【重要】医疗票据有汇总行+明细行，明细金额之和≠总金额，禁止求和校验。
提取下面OCR文本信息，严格输出JSON，**只输出JSON，无多余文字**。
字段：
nvoice_type: 医疗收费电子票据,invoice_code, invoice_no, invoice_date(yyyy-MM-dd), check_code
buyer_name, buyer_tax_no, seller_name, total_amount,total_amount_with_tax(与total_amount值一样),remark
items数组：item_name, quantity 数字或null, unit, amount,remark
parse_confidence:0~1
自费/医保 标记放入remark。
ext扩展字典：payee:收款人|null,reviewer:复核人|null,supervise_info:监制信息|null,还有票据上的其它信息都放在ext中。
识别不到填null
固定输出JSON，禁止额外文字、markdown、代码块：
文本：{ocr_text}
""",

}

INVOICE_TYPE_DETAIL = {
    InvoiceTypeEnum.EL_MEDICAL:"INVOICE_ATTACH_ITEM"
}
FENCE_RE = re.compile(r"```[ \t]*(?:json)?[ \t]*\n?(.*?)```", re.DOTALL)
def extract_json(content: str) -> dict:
    """从模型返回文本里取出第一段 JSON 对象，忽略代码块围栏与尾部说明。"""
    content = content.replace("\ufeff", "").replace("\u200b", "").strip()

    # 1. 优先剥离 markdown 代码块围栏
    match = FENCE_RE.search(content)
    candidate = match.group(1) if match else content

    # 2. 从第一个 { 开始，用 raw_decode 解析，尾部说明自动被忽略
    start = candidate.find("{")
    if start == -1:
        raise ValueError("响应中找不到 JSON 对象")

    obj, _ = json.JSONDecoder().raw_decode(candidate[start:])
    return obj

def llm_parse_invoice_text(ocr_text, inv_type: InvoiceTypeEnum, is_detail:bool = False) -> dict:
    if isinstance(ocr_text, list):
        ocr_text = " ".join(ocr_text)
    if is_detail:
        prompt_template = PROMPT_POOL.get(INVOICE_TYPE_DETAIL.get(inv_type), PROMPT_POOL["INVOICE_ATTACH_ITEM"])
    else:
        prompt_template = PROMPT_POOL.get(inv_type, PROMPT_POOL[InvoiceTypeEnum.UNKNOWN])
    # print(f"prompt_template:{prompt_template},type:{inv_type}")
    print(f"==============llm_中的:{ocr_text}================")
    prompt = prompt_template.format(ocr_text=ocr_text)
    print(f"llm 中的prompt:{prompt}")
    
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0
    }
    # print(f"invent_type:{inv_type}")
    resp = requests.post(f"{LLM_BASE_URL}/chat/completions", headers=headers, json=payload, timeout=60)
    print(f"resp:{resp}")
    resp_json = resp.json()
    content = resp_json["choices"][0]["message"]["content"].strip()
    
    # if content.startswith("```json"):
    #     content = content[7:]
    # if content.endswith("```"):
    #     content = content[:-3]
    print(f"content:{content}")
    data = extract_json(content)
    if data:
        data["invoice_type"] = inv_type.value
        data["parse_source"] = "llm"
    print(f"data:{data}")
    return data



