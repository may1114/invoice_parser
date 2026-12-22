from utils import get_file_suffix, is_image, is_attach_page
from parsers.xml_parser import dispatch_xml_parser
from parsers.ofd_parser import parse_invoice_ofd
from parsers.pdf_parser import PDFParser
from parsers.ocr_parser import OCRParser
from parsers.llm_parser import llm_parse_invoice_text
from classifier import classify_invoice_by_text
from schema import InvoiceData, dict_to_invoice_data, InvoiceTypeEnum
from rule_extractor import rule_extract_data
from invoice_scoring import score_invoice
CONFIDENCE_LEVEL = 0.8
def parse_invoice(file_path: str) -> InvoiceData:
    suffix = get_file_suffix(file_path)
    print(f"suffix:{suffix}")
    if suffix == "xml":
        return dispatch_xml_parser(file_path)
    if suffix == "ofd":
        inv = parse_invoice_ofd(file_path)
        # 如果ofd走了文本降级，remark里存了原文，送入LLM
        if inv.parse_source == "ofd_text_fallback":
            txt = inv.remark
            inv_type = classify_invoice_by_text(txt)
            inv = llm_parse_invoice_text(txt, inv_type)
            inv.file_type = "ofd"
        return inv
        
    if is_image(suffix) or suffix == "pdf":
        return parse_file_to_invoice(file_path)
    

def compose_invoice_main_attach_data(main_data: dict, detail_data:dict) -> dict:
    if main_data:
        ext = main_data.get("ext",{})
        ext["detail_items"] = detail_data
    return main_data
def parse_file_to_invoice(file_path: str) -> InvoiceData | None:
    suffix = get_file_suffix(file_path)
    inv_data = {"file_path": file_path, "file_type": suffix}
    if suffix == "pdf":
        main_text, attach_text, inv_type = PDFParser.extract_pdf_text(file_path)
    elif is_image(suffix):
        main_text, attach_text, inv_type= OCRParser().ocr_image_text_to_invoice_text(file_path)
    else:
        raise Exception(f"不支持的文件格式：{suffix}")
    inv_data["invoice_type"] = inv_type.value
    inv = get_invoice_data_with_regex(inv_data.copy(), main_text, attach_text, inv_type)
    score = score_invoice(inv)
    print(f"score:{score}")
    print(f"inv_data:{inv_data}")
    inv.parse_confidence = score.final_score
    if score.final_score < 0.9:
        print("score 不满足，不返回,走llm")
        inv = get_invoice_data_with_llm(inv_data, main_text, attach_text, inv_type)
        if inv.parse_confidence < 0.9:
            print(f"score 不满足，不返回, 需要人工审核,inv:{inv}")
            return None
        return None
    
    return inv

def get_invoice_data_with_llm(inv_data:dict, main_text:list[str], attach_text:list[str],inv_type: InvoiceTypeEnum) -> InvoiceData:
    if main_text:
        inv_data.update(llm_parse_invoice_text(main_text, inv_type, False))
    if attach_text:
        inv_data = compose_invoice_main_attach_data(inv_data, llm_parse_invoice_text(attach_text,inv_type, True))
    inv_data["parse_source"] = "llm"
    inv = dict_to_invoice_data(inv_data)
    score = score_invoice(inv)
    print(f"score:{score}")
    inv.parse_confidence = score.final_score
    return inv
def get_invoice_data_with_regex(inv_data:dict, main_text:list[str], attach_text:list[str],inv_type: InvoiceTypeEnum) -> InvoiceData:
    if main_text:
        inv_data.update(rule_extract_data(main_text, inv_type, True))
    if attach_text:
        inv_data = compose_invoice_main_attach_data(inv_data, rule_extract_data(attach_text, inv_type, False)) 
    inv_data["parse_source"] = "regex"
    inv = dict_to_invoice_data(inv_data)
    print(f"inv:{inv}")
    score = score_invoice(inv)
    print(f"score:{score}")
    inv.parse_confidence = score.final_score
    return inv
def test_medicine_invoice():
    inv_data = {"file_path": "./invoice_files/medicine_2_invoice.PDF", "file_type": "PDF"}
    main_text = ['四川省医疗新据    （电子）', '四川省', '财政部监制', '票据代码：51060126    票据号码：0189055539', '交款人统一社会信用代码：510113********0429    校验码：    c5a9e1', '交款人：林蓉    开票日期：2026-12-07', '项目名称    数量/单位    金额（元)    备注    项目名称    数量/单位    金额（元)    备注', '西药费    52.36    卫生材料费    69.35', '检查费    184.00    治疗费    85.00', '金额合计（大写）叁佰玖拾元柒角壹分    （小写）    390.71', '业务流水号：20Z26120701084    门诊号：261206356700    就诊日期：20261206', '医疗机构类型：妇幼保健院    医保类型：自费    医保编号：    性别：女', '医保统筹基金支付：0.00    其他支付：0.00    个人账户支付：0.00    个人现金支付：390.71', '个人自付：0.00    个人自费：0.00', '息    备注微信公众号：390.71', '收款单位    章    成都市锦江妇幼保健院    复核人：微信公众号（三官堂）    收款人：微信公众号（三官堂）', '时务收资专用章'] 
    attach_text = ['医疗收费明细（电子）', '所属电子票据代码：51060126    所属电子票据号码：0189055539', '交款人：林蓉    开票日期：2026年12月07    日', '项目名称    数量单位    金额（元)    备注', '检查费(小计:184.0000元)', '临床操作的彩色多普勒超声引导(三官堂)    1    次    120.0000    自费', '术前B超检查(三官堂)    1    次    64.0000    自费', '治疗费(小计:85.0000元)', '阴道冲洗    1    次    30.0000    自费', '妇科常规治疗费-三官堂    1    部位    55.0000    自费', '卫生材料费（小计：69.3500元）', '密闭式静脉留置针 (22G)    1    支支盒    12.7800    自费', '次性使用鼻氧管双鼻式(成人2M)（三官堂）    1    2.5700    自费', '一次性壳聚糖阴道填塞吸附栓54    1    54.0000    自费', '西药费（小计：52.3600元）', '头孢克洛胶囊(0.25g*6粒)    2    盒    44.2600    自费', '(基)0.9%氯化钠冲洗液(500m1)    3    瓶    8.1000    自费', '小计390.7100', '合计390.7100', '收款单位（章）成都市锦江区妇幼保传    健院    第1页共1页', '时务收资专用章']
    inv_data.update(rule_extract_data(main_text, "医疗收费电子票据", True))
    print(f"main_invoice:{inv_data}")
    attach = rule_extract_data(attach_text, "医疗收费电子票据", False)
    print(f"attach:{attach}")
    inv_data = compose_invoice_main_attach_data(inv_data, attach)
    print(f"attach_invoice:{inv_data}")
def test_invoice():
    import json
    # invoice = parse_file_to_invoice("./invoice_files/test_in1_invoice.pdf")
    # invoice = parse_invoice("./invoice_files/photo_medi_invoice.jpg")#("./invoice_files/test1_invoice.png")
    invoice = parse_invoice("./invoice_files/test2_invoice.pdf")
    # print(f"invoice:{invoice}") 
    print(json.dumps(invoice.model_dump(), ensure_ascii=False, indent=2, default=str))    
if __name__ == "__main__":
    test_invoice()
    # test_llm()
    # test_medicine_invoice()
