# -*- coding: utf-8 -*-
"""

发票归一化 + 财务勾稽校验模块
统一规则：
- spec 内容合并进 item_name，向后输出时删除 spec、unit 字段
- 校验只保留财务刚需字段，不维护规格黑白词表，避免词表膨胀
- 支持来源：XML / OFD / PDF表格 / LLM识别结果
"""
from typing import Any
import re


def normalize_invoice_for_finance(raw_invoice: dict[str, Any]) -> dict[str, Any]:
    """
    归一化入口：所有解析分支（xml/pdf/llm/ofd）统一走这里
    1. 明细中如果spec有值，拼接到item_name（xxx（spec内容））
    2. 删除 spec、unit 字段，不再传给财务系统
    3. 所有修改记录写入 fix_log，用于审计追溯
    """
    invoice = raw_invoice.copy()
    fix_log: list[dict[str, Any]] = invoice.get("fix_log", [])
    new_items: list[dict[str, Any]] = []

    for idx, item in enumerate(invoice.get("items", [])):
        it = item.copy()
        spec_val = (it.pop("spec", "") or "").strip()
        unit_val = (it.pop("unit", "") or "").strip()

        before_name = it.get("item_name", "") or ""
        # spec非空则合并到项目名称
        if spec_val:
            it["item_name"] = f"{before_name}（{spec_val}）"
            fix_log.append({
                "item_idx": idx,
                "action": "merge_spec_to_item_name",
                "before": {"item_name": before_name, "spec": spec_val},
                "after": {"item_name": it["item_name"]},
                "desc": "规格字段合并至项目名称，移除spec"
            })
        # unit直接丢弃，记录日志
        if unit_val:
            fix_log.append({
                "item_idx": idx,
                "action": "drop_unit",
                "before": {"unit": unit_val},
                "desc": "丢弃单位字段，财务输出不需要unit"
            })
        new_items.append(it)

    invoice["items"] = new_items
    invoice["fix_log"] = fix_log
    return invoice


def calc_item_summary(inv: dict[str, Any]) -> dict[str, float]:
    """明细求和工具函数，给校验器使用"""
    sum_amt = 0.0
    sum_tax = 0.0
    for it in inv.get("items", []):
        try:
            amt = float(it["amount"])
            tax = float(it["tax_amount"])
            sum_amt += amt
            sum_tax += tax
        except (ValueError, TypeError, KeyError):
            continue
    try:
        header_amt = float(inv["total_amount"])
        header_tax = float(inv["total_tax"])
        header_with_tax = float(inv["total_amount_with_tax"])
    except (ValueError, TypeError, KeyError):
        header_amt = None
        header_tax = None
        header_with_tax = None
    return {
        "item_sum_amount": round(sum_amt, 4),
        "item_sum_tax": round(sum_tax, 4),
        "header_total_amount": header_amt,
        "header_total_tax": header_tax,
        "header_total_with_tax": header_with_tax
    }


def is_valid_tax_no(tax_no: str) -> bool:
    """简单税号格式校验（统一社会信用代码），允许为空"""
    if not tax_no:
        return True
    s = tax_no.strip()
    # 统一社会信用代码 18位，字母+数字
    pattern = re.compile(r'^[0-9A-Z]{18}$')
    return bool(pattern.match(s))


def is_valid_date(date_str: str) -> bool:
    """简单日期格式校验：yyyy年mm月dd日 或者 yyyy-mm-dd"""
    if not date_str:
        return True
    s = date_str.strip()
    p1 = re.compile(r'^\d{4}年\d{2}月\d{2}日$')
    p2 = re.compile(r'^\d{4}-\d{2}-\d{2}$')
    return bool(p1.match(s) or p2.match(s))


def validate_finance_invoice(inv: dict[str, Any]) -> dict[str, Any]:
    """
    财务主校验器
    校验项：
    1. 顶层必填字段非空
    2. 买卖方税号格式
    3. 开票日期格式
    4. 明细每行项目名称、金额、税额合法性
    5. 勾稽关系：明细合计 和票面头部金额一致；不含税+税额=价税合计
    """
    errors: list[str] = []
    warnings: list[str] = []

    # 顶层必填字段
    required_root = [
        "invoice_no",
        "buyer_name",
        "seller_name",
        "total_amount",
        "total_tax",
        "total_amount_with_tax"
    ]
    for k in required_root:
        val = inv.get(k)
        if val is None or (isinstance(val, str) and val.strip() == ""):
            errors.append(f"顶层必填字段【{k}】为空")

    # 税号校验
    buyer_tax = inv.get("buyer_tax_no")
    seller_tax = inv.get("seller_tax_no")
    if not is_valid_tax_no(buyer_tax):
        warnings.append(f"购买方税号 {buyer_tax} 格式不符合统一社会信用代码规范")
    if not is_valid_tax_no(seller_tax):
        warnings.append(f"销售方税号 {seller_tax} 格式不符合统一社会信用代码规范")

    # 开票日期
    invoice_date = inv.get("invoice_date")
    if not is_valid_date(invoice_date):
        warnings.append(f"开票日期【{invoice_date}】格式异常，支持 yyyy年mm月dd日 / yyyy-mm-dd")

    # 明细行校验
    items = inv.get("items", [])
    if not isinstance(items, list) or len(items) == 0:
        errors.append("没有明细数据 items")
    for idx, it in enumerate(items):
        name = it.get("item_name")
        if not name or (isinstance(name, str) and name.strip() == ""):
            errors.append(f"第{idx}行明细：项目名称为空")
        try:
            float(it["amount"])
            float(it["tax_amount"])
        except Exception:
            errors.append(f"第{idx}行明细：金额或税额数值错误")

    # 勾稽校验
    summary = calc_item_summary(inv)
    item_sum_amt = summary["item_sum_amount"]
    item_sum_tax = summary["item_sum_tax"]
    h_amt = summary["header_total_amount"]
    h_tax = summary["header_total_tax"]
    h_with = summary["header_total_with_tax"]

    if h_amt is not None and abs(item_sum_amt - h_amt) > 1e-4:
        errors.append(
            f"不含税金额勾稽异常：明细求和={item_sum_amt:.2f}，票面合计={h_amt:.2f}"
        )
    if h_tax is not None and abs(item_sum_tax - h_tax) > 1e-4:
        errors.append(
            f"税额勾稽异常：明细求和={item_sum_tax:.2f}，票面税额合计={h_tax:.2f}"
        )
    if h_amt is not None and h_tax is not None and h_with is not None:
        if abs((h_amt + h_tax) - h_with) > 1e-4:
            errors.append(
                f"价税勾稽异常：不含税+税额={h_amt + h_tax:.2f}，价税合计={h_with:.2f}"
            )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "summary": summary
    }


if __name__ == "__main__":
    # 测试：你刚才这条LLM输出原始数据
    test_raw = {
      "invoice_type": "电子发票（普通发票）",
      "invoice_code": None,
      "invoice_no": "26512000005396603986",
      "invoice_date": "2026年12月01日",
      "check_code": None,
      "buyer_name": "重庆医科大学附属第一医院",
      "buyer_tax_no": "12500000450405726W",
      "buyer_addr_tel": None,
      "buyer_bank_account": None,
      "seller_name": "成都赛纳思生物科技有限公司",
      "seller_tax_no": "91510107MA69HWU31G",
      "seller_addr_tel": None,
      "seller_bank_account": "中国光大银行股份有限公司成都人民南路三段支行 7830 0188 0002 1827 0",
      "total_amount": 3841.59,
      "total_tax": 38.41,
      "total_amount_with_tax": 3880.00,
      "remark": None,
      "items": [
        {
          "item_name": "*生产生活服务*软组织石蜡包埋",
          "spec": None,
          "unit": "样",
          "quantity": 88,
          "unit_price": 9.9009900990099,
          "amount": 871.29,
          "tax_rate": "1%",
          "tax_amount": 8.71
        },
        {
          "item_name": "*生产生活服务*全景扫描",
          "spec": "白光",
          "unit": "片",
          "quantity": 60,
          "unit_price": 29.7029702970297,
          "amount": 1782.18,
          "tax_rate": "1%",
          "tax_amount": 17.82
        },
        {
          "item_name": "*生产生活服务*HE染色",
          "spec": None,
          "unit": "片",
          "quantity": 30,
          "unit_price": 9.9009900990099,
          "amount": 297.03,
          "tax_rate": "1%",
          "tax_amount": 2.97
        },
        {
          "item_name": "*生产生活服务*IHC(OCN)",
          "spec": None,
          "unit": "片",
          "quantity": 30,
          "unit_price": 29.7029702970297,
          "amount": 891.09,
          "tax_rate": "1%",
          "tax_amount": 8.91
        }
      ],
      "parse_confidence": 0.95
    }

    # 1.归一化
    normalized = normalize_invoice_for_finance(test_raw)
    print("===== 归一化后财务输出数据 =====")
    import json
    print(json.dumps(normalized, ensure_ascii=False, indent=2))

    # 2.校验
    ret = validate_finance_invoice(normalized)
    print("\n===== 校验结果 =====")
    print(json.dumps(ret, ensure_ascii=False, indent=2))
