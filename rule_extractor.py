# rule_extractor.py
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from schema import InvoiceData, InvoiceTypeEnum
from config_invoice import (
    FIELD_SYNONYMS,
    EXT_FIELDS,
    ITEM_PATTERN_STR,
    ITEM_PATTERN_LA_STR,
    normalize_key,
)

# ===================== OCR清洗工具 =====================
DIRTY_WORDS = {"其", "他", "信", "息", "章", "时务收资专用章", "财政部监制"}
FIX_MAP = {
    "医疗新据": "医疗票据",
    "医疗费新据": "医疗门诊收费票据",
}

def clean_ocr_list(ocr_lines: list[str]) -> str:
    """
    适配你这种OCR list输入：
    ["四川省医疗新据", "（电子）", "票据代码：51060126", ...]
    返回清洗后的连续文本
    """
    #pattern = re.compile(r"下载次数[:：]?\s*(\d+)")
    clean_lines = []
    for line in ocr_lines:
        s = str(line).strip()
        if not s:
            continue
        # 脏碎片过滤
        if s in DIRTY_WORDS:
            continue
        # 识别错别字替换
        for bad, good in FIX_MAP.items():
            s = s.replace(bad, good)
        # 下载次数过滤    
        s = re.sub(r"下载次数[:：]?\s*(\d+)", "", s)
        clean_lines.append(s)
    
    return "\n".join(clean_lines)


# ===================== 构建【core + ext】统一同义词索引 =====================
def build_full_synonym_index():
    """
    合并 FIELD_SYNONYMS 和全部 EXT_FIELDS，返回：
    index: {归一化key: (路径, 原始key长度, 类型core/ext)}
    ext_meta: {ext_path: 所属票种key}
    """
    index = {}
    ext_meta = {}

    # core 字段
    for path, words in FIELD_SYNONYMS["core"].items():
        for w in words:
            nk = normalize_key(w)
            if index.get(nk, None) is not None:
                path_prev, l, t = index[nk]
                index[nk] = ([path_prev,path], l, t)
            else:
              index[nk] = (path, len(nk), "core")
    # 扩展字段
    for doc_type, ext_map in EXT_FIELDS.items():
        for ext_path, words in ext_map.items():
            full_ext_path = f"ext.{ext_path}"
            ext_meta[full_ext_path] = doc_type
            for w in words:
                nk = normalize_key(w)
                if index.get(nk, None) is not None:
                    path_prev, l, t = index[nk]
                    index[nk] = ([path_prev,full_ext_path], l, t)
                else:
                    index[nk] = (full_ext_path, len(nk), "ext")
    return index, ext_meta

full_syn_index, ext_path_owner = build_full_synonym_index()
# 长key优先排序
syn_candidates = sorted(full_syn_index.items(), key=lambda x: x[1][1], reverse=True)
all_raw_keys = list({k for k, (p, l, t) in full_syn_index.items()})

# ===================== KV抽取正则 =====================
def build_kv_pattern(all_keys: list[str]) -> re.Pattern:
    esc = [re.escape(k) for k in all_keys]
    key_group = "|".join(esc)
    pat = re.compile(rf"({key_group})[：:]?\s*(.*?)(?=\n|{key_group}|$)", re.S)
    return pat

kv_pattern = build_kv_pattern(all_raw_keys)


def extract_kv(text: str) -> dict[str, str]:
    """抽取 key:value，输出 {core/ext路径: value}"""
    raw_kv: dict[str, str] = {}
    print(f"key_patter:{kv_pattern}")
    matches = kv_pattern.findall(text)
    for raw_key, val in matches:
        nk = normalize_key(raw_key)
        if nk in full_syn_index:
            target_path, _, _ = full_syn_index[nk]
            val_clean = val.strip()
            print(f"nk:{nk},target_path:{target_path}, val: {val_clean}")
            if val_clean:
                if isinstance(target_path,list):
                      for tt in target_path:
                          if raw_kv.get(tt, None) is None:
                              raw_kv[tt] = val_clean
                              break
                else:
                    raw_kv[target_path] = val_clean
    print(f"raw_kv:{raw_kv}")                
    return raw_kv

def extract_itmes(items_str:list[str],col_head: str) -> list[str, Any]:
    """
    根据明细的表头和明细数据，提取items的数据
    返回list[str, Any]
    """
    heads = []
    patter_str = None
    col_path = []
    items_data = []
    is_need_LA = False
    patter_la_str = None
    print(f"col_head:{col_head}")
    if isinstance(col_head, list):
        col_head = " ".join(col_head)
    # print(f"invoice_data:{invoice_data}")
    if col_head:
        # 有明细表头，根据表头组成正则表达式
        heads_str = re.split(r'\s{2,}', col_head)
        heads = [normalize_key(h) for h in heads_str]
        for col_h in heads:
          for path, words in FIELD_SYNONYMS["items"].items():      
            if col_h in words:
                if path in col_path:
                    is_need_LA = True
                    break  
                else:
                    col_path.append(path)
                    if patter_str is None:
                        patter_str = rf"{ITEM_PATTERN_STR[path]}"
                        pattern_la_str = rf"{ITEM_PATTERN_LA_STR[path]}"
                    else:
                        if path == "remark":
                            patter_str += rf"\s*{ITEM_PATTERN_STR[path]}"
                        else:
                            patter_str += rf"\s+{ITEM_PATTERN_STR[path]}"
                            pattern_la_str += rf"{ITEM_PATTERN_LA_STR[path]}"
        if pattern_la_str:
            pattern_la_str += rf"|\s*$)"
        print(f"patter_str:{patter_str}, la : {pattern_la_str}, is_need_la:{is_need_LA}")
        if is_need_LA:
            item_pattern = re.compile(patter_str + pattern_la_str)
        else:
            item_pattern = re.compile(patter_str)
        print(f"item_patter:{item_pattern}")
        for row in items_str:
            it = item_pattern.finditer(row)
            print(f"iter:{it}, row:{row}")
            all_items = [m.groupdict() for m in it]
            print(f"all_items:{all_items}")
            if all_items:
                items_data.extend(all_items)
            elif len(row) > 0 and row[0] != " " and len(items_data) > 0:
                items_data[-1]["item_name"] += row
        # tax = 0
        # amount = 0        
        # for item in items_data:
        #     if "amount" in item:
        #         amount += float(item["amount"])
        #     if "tax_amount" in item:
        #         tax += float(item["tax_amount"])
        # if invoice_data.total_tax is not None and tax == float(invoice_data.total_tax):
        #     invoice_data.parse_confidence += 0.04
        # if invoice_data.total_amount is not None and amount == float(invoice_data.total_amount):
        #     invoice_data.parse_confidence += 0.04
        # if invoice_data.total_amount_with_tax is not None and (amount + tax) == float(invoice_data.total_amount_with_tax):
        #     invoice_data.parse_confidence += 0.04

    return items_data
              

# ===================== 类型转换：金额、日期（兼容YYYYMMDD） =====================
RE_ISO_DATE = re.compile(r'(?P<y>\d{4})[-/.年](?P<m>\d{1,2})[-/.月](?P<d>\d{1,2})')
RE_SHORT_DATE = re.compile(r'^(\d{4})(\d{2})(\d{2})$')
RE_MONEY = re.compile(r'[￥¥]?\s*(?P<val>\d+\.\d{2})')

def parse_date(s: str) -> str | None:
    s = s.strip()
    m1 = RE_ISO_DATE.search(s)
    if m1:
        g = m1.groupdict()
        return f"{g['y']}-{int(g['m']):02d}-{int(g['d']):02d}"
    m2 = RE_SHORT_DATE.match(s)
    if m2:
        return f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}"
    return None

def parse_money(s: str) -> Decimal | None:
    m = RE_MONEY.search(s)
    if not m:
        return None
    try:
        return Decimal(m.group("val"))
    except InvalidOperation:
        return None

def parse_chinese_money(text:str) -> str | None:
    PATTERN = re.compile(
        r"[零壹贰叁肆伍陆柒捌玖拾佰仟万亿]+[元圆]"
        r"(?:[零壹贰叁肆伍陆柒捌玖]角)?"
        r"(?:[零壹贰叁肆伍陆柒捌玖]分)?"
        r"(?:整|正)?"
    )
    m = PATTERN.search(text)
    return m.group(0) if m else None
def cast_kv_values(raw_kv: dict[str, str]) -> dict[str, Any]:
    out = {}
    has_ext = False
    for path, v in raw_kv.items():
        if path.startswith("ext"):
            has_ext = True
        # 金额类
        if any(k in path for k in ["amount", "tax", "fund_payment", "cash_payment", "self_pay", "self_expense"]):
            num = parse_money(v)
            if num is not None:
                out[path] = num
            elif path == "total_amount_with_tax_in_words":
                    value = parse_chinese_money(v)
                    if value is not None:
                        out[path] = value
                    else:
                        out[path] = v
            elif "tax_no" in path:
                out[path] = v
            else:    
                out[path] = None
        # 日期类
        elif "date" in path or "Date" in path:
            dt = parse_date(v)
            if dt:
                out[path] = dt
            else:
                out[path] = v
        else:
            out[path] = v
    if has_ext:
        ext = {}
        ext_key = []
        for key,val in out.items():
            if key.startswith("ext."):
                ext[key[4:]] = val
                ext_key.append(key)
        out["ext"] = ext
        for key in ext_key:
            del out[key]

    print(f"out:{out}")
    return out


# ===================== 填充 InvoiceData + 计算置信 =====================
def kv_to_invoice(casted_kv: dict[str, Any], inv: InvoiceData) -> tuple[InvoiceData, float]:
    score = 0.0
    # core 主字段映射
    path_map = [
        ("invoice_code", 0.12),
        ("invoice_no", 0.12),
        ("invoice_date", 0.15),
        ("check_code", 0.08),
        ("buyer_name", 0.10),
        ("buyer_tax_no", 0.10),
        ("seller_name", 0.10),
        ("seller_tax_no", 0.10),
        ("total_amount_with_tax", 0.13),
    ]
    for attr, s_add in path_map:
        if attr in casted_kv:
            setattr(inv, attr, casted_kv[attr])
            score += s_add

    # 剩下core字段
    if "buyer_addr_tel" in casted_kv:
        inv.buyer_addr_tel = casted_kv["buyer_addr_tel"]
    if "buyer_bank_account" in casted_kv:
        inv.buyer_bank_account = casted_kv["buyer_bank_account"]
    if "seller_addr_tel" in casted_kv:
        inv.seller_addr_tel = casted_kv["seller_addr_tel"]
    if "seller_bank_account" in casted_kv:
        inv.seller_bank_account = casted_kv["seller_bank_account"]
    if "total_amount" in casted_kv:
        inv.total_amount = casted_kv["total_amount"]
    if "total_tax" in casted_kv:
        inv.total_tax = casted_kv["total_tax"]
    if "total_amount_with_tax_in_words" in casted_kv:
        inv.total_amount_with_tax_in_words = casted_kv["total_amount_with_tax_in_words"]
    if "remark" in casted_kv:
        inv.remark = casted_kv["remark"]
    if "creator" in casted_kv:
        inv.creator = casted_kv["creator"]

    # ext扩展字段灌入
    ext_data = {}
    for path, val in casted_kv.items():
        if path.startswith("ext."):
            ext_key = path.replace("ext.", "")
            ext_data[ext_key] = val
    inv.ext = ext_data

    inv.parse_confidence = min(score, 1.0)
        
    return inv
def is_detail_head(line: str) -> bool:
    head_start = FIELD_SYNONYMS["items"].get("item_name")
    if head_start:
        for item in head_start:
            if item in line:
                return True
    return False
def compose_total_tax(text: str) -> str:
    pattern = r"\d+\.\d{2}(?!\d)"
    matches = list(re.finditer(pattern, text))
    line_text = []
    data_1 = -1
    data_2 = -1
    if matches and len(matches) == 2:
        ## 有合计金额，也有总税额
        print(f"处理合计金额：{text}")
        for match in matches:
            if len(line_text) == 0:
                #第一个金额前的文字（去掉文字间中的空格，将中文的()转成英文的
                #value = re.sub(r"\s+", "", text[:match.start()]).replace("（", "(").replace("）", ")")
                value = "合计:" + match.group()
                line_text.append(value)
                data_1 = float(match.group())
            else:
                data_2 = float(match.group())
                if (data_1 > data_2):
                    line_text.append(f"总税额:{match.group()}")
                else:
                    line_text.append(f"合计:{match.group()}")
        return " ".join(line_text)
    return re.sub(r"\s+", "", text).replace("（", "(").replace("）", ")")
def compose_bank_info(text:str) -> str:
    key_words = FIELD_SYNONYMS["core"]["buyer_bank_account"]
    key_words.extend(FIELD_SYNONYMS["core"]["seller_bank_account"])
    for key_word in key_words:
        if key_word in text:
            return text
    return f"备注:{text}"
def compose_seller_buyer_name(text:str) -> str:
    key_words_buy = FIELD_SYNONYMS["core"]["buyer_name"]
    key_words_sell = FIELD_SYNONYMS["core"]["seller_name"]
    print(f"buy_key:{key_words_buy}, sell_key:{key_words_sell}")
    for key_word in key_words_buy:
        if key_word in text:
            return text
    for key_word in key_words_sell:
        if key_word in text:
            return text
    pattern = r"名称\s*[：:]\s*(?P<name>[^\s]+)"
    results = [m.group("name").strip() for m in re.finditer(pattern, text)]
    print(f"matches:{results}")
    if len(results) == 2:
        return f"购方:{results[0]}     销方:{results[1]}"
    return text
def compose_seller_buyer_tax_no(text:str) -> str:
    """
      PDF读文本的时候，电子发票这类，
      纳税人识别号不论是销售方的还是买方的，名称都一样
      因此要对它做处理，电子发票，在左边的是买方的纳税人识别号，
      右边的是销售方的纳税人识别号，因此我们自己给它注明，
      这样方便取值。
    """
    print("准备匹配纳税号")
    pattern = r"统一社会信用代码/纳税人识别号\s*[:：]\s*(?P<tax_no>[A-Z0-9]{18})"
    results = [m.group("tax_no").strip() for m in re.finditer(pattern, text)]
    print(f"matches:{results}")
    if len(results) == 2:
        return f"购买方纳税人识别号:{results[0]}     销售方纳税人识别号:{results[1]}"
    return text
def is_total_line(line: str) -> bool: 
    if line and (("计" in line) or ("total" in line.lower() and "amount" in line.lower()) or "￥" in line or "¥" in line):
        return True
    return False
def is_total_line_in_attach_detail(text:str)-> bool:
    """
    判断是否是明细表中的items表里的小计行
    """
    PATTERN = re.compile(r"[（(]\s*小\s*计\s*[:：]?")
    return bool(PATTERN.search(text)) and not (text.startswith("小计"))
def is_total_line_in_attach_content(text:str) -> bool:
    """
      判断是否是发票附件表里的小计行或合计行
    """
    return text and (text.startswith("小计")) or (text.startswith("合计"))
def compose_text_list_for_attach(text: str, invoice_type: InvoiceTypeEnum) -> tuple[str, list[str], str]:
    """
    对OCR结果进行清理，将多行文本拼接成单行
    PDF读出来的发票的主文本，因为表格不规整，同一行之间有很多空格，
    因此可以按多空格将其分割成多行，然后对每行进行清理，将多空格替换成单空格，
    将英文括号替换成中文括号，将英文的（）替换成中文的()，将英文的.替换成中文的。
    另外，同时将发票明细的文本（不作任何处理单独提出来，放到details中，还有明细表的表头，放到detail_col_head中）
    """
    text_list = text.split("\n")
    texts = []
    detail_col_head = None
    details = []
    is_add_detail = False
    

    for line in text_list:
        if is_detail_head(line):
            detail_col_head = line
            is_add_detail = True
            continue
        elif is_total_line_in_attach_detail(line):
            # 明细行中的小计不要
            continue
        elif is_total_line_in_attach_content(line):
            is_add_detail = False
            texts.append(line)
            
        elif is_add_detail:
            details.append(line)
        else:
            data = re.split(r'\s{2,}', line)
            if data:
                for col in data:
                  if len(col.strip()) > 1:
                    texts.append(col.replace(" ", "").replace("（", "(").replace("）", ")"))
    print(f"details: {details}")
    if detail_col_head is not None:
            detail_col_head = detail_col_head.replace("数量/单位", "数量    单位")
            detail_col_head = detail_col_head.replace("数量单位", "数量    单位")
    print(f"detail_col_head: {detail_col_head}")
    return "\n".join(texts), details, detail_col_head
    
def compose_text_list(text: str, invoice_type: InvoiceTypeEnum) -> tuple[str, list[str], str]:
    """
    对OCR结果进行清理，将多行文本拼接成单行
    PDF读出来的发票的主文本，因为表格不规整，同一行之间有很多空格，
    因此可以按多空格将其分割成多行，然后对每行进行清理，将多空格替换成单空格，
    将英文括号替换成中文括号，将英文的（）替换成中文的()，将英文的.替换成中文的。
    另外，同时将发票明细的文本（不作任何处理单独提出来，放到details中，还有明细表的表头，放到detail_col_head中）
    """
    text_list = text.split("\n")
    texts = []
    detail_col_head = None
    details = []
    is_add_detail = False
    for line in text_list:
        print(f"=====line:{line}====")
        if not detail_col_head and is_detail_head(line):
            detail_col_head = line
            is_add_detail = True
            continue
        if is_total_line(line=line):
            # 判断是否到了合计行，如果是合计行，则明细已结束
            is_add_detail = False
            # 如果合计行里有两个数字金额值，且没有税的字或tax的字，则需要手动添加
            # line = re.sub(r"\s+", "", line).replace("（", "(").replace("）", ")")
            line = compose_total_tax(line)

        if is_add_detail:
            details.append(line)
            continue
        if invoice_type == InvoiceTypeEnum.EL_PU:
            # 在电子发票，销售方和买方名称都是叫名称，因此要作处理将其区别开
            if "名称" in line:
                # 处理名称行
                print(f"处理名称行:{line}")
                line = compose_seller_buyer_name(line)
                print(f"处理名称后:{line}")
            if "纳税人识别号" in line:
                # 处理纳税人识别号行
                print(f"处理纳：{line}")
                line = compose_seller_buyer_tax_no(line)
        if "银行" in line:
            # 银行信息，但是不知道是销方还是买方，则作为备注信息
            line = compose_bank_info(line)
            line = re.sub(r"\s+", "", line)
        data = re.split(r'\s{2,}', line)
        if data:
            for col in data:
              if len(col.strip()) > 1:
                texts.append(col.replace(" ", "").replace("（", "(").replace("）", ")"))
    print(f"details: {details}")
    if detail_col_head is not None:
        detail_col_head = detail_col_head.replace("数量/单位", "数量    单位")
    print(f"details_head: {detail_col_head}")
    return "\n".join(texts), details, detail_col_head

# ===================== 对外统一入口 =====================
def rule_extract_data(ocr_lines: list[str], inv_type: InvoiceTypeEnum, is_main:bool) -> dict[str, Any]:
    text = clean_ocr_list(ocr_lines)
    if is_main:
        out_text, details, detail_head = compose_text_list(text, inv_type)
    else:
        out_text, details, detail_head = compose_text_list_for_attach(text, inv_type)
    # print(f"out_text:{out_text}")
    raw_kv = extract_kv(out_text)
    casted = cast_kv_values(raw_kv)
    items_data = extract_itmes(details, detail_head)
    casted["items"] = items_data
    print(f"casted:{casted}")
    return  casted

    
    
