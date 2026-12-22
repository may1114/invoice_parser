# evaluator.py
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any
from schema import InvoiceTypeEnum

# -------------------------- 分票种权重配置 --------------------------
INVOICE_TYPE_WEIGHT_MAP = {
    InvoiceTypeEnum.EL_PU: {
        "invoice_no": {"type": "exact", "weight": 12},
        "invoice_code": {"type": "exact", "weight": 6},
        "buyer_name": {"type": "text", "weight": 8},
        "buyer_tax_no": {"type": "exact", "weight": 12},
        "seller_name": {"type": "text", "weight": 8},
        "seller_tax_no": {"type": "exact", "weight": 12},
        "invoice_date": {"type": "date", "weight": 4},
        "total_amount": {"type": "money", "weight": 10},
        "total_tax": {"type": "money", "weight": 10},
        "total_amount_with_tax": {"type": "money", "weight": 10},
    },
    InvoiceTypeEnum.EL_MEDICAL: {
        "invoice_no": {"type": "exact", "weight": 12},
        "invoice_code": {"type": "exact", "weight": 12},
        "buyer_name": {"type": "text", "weight": 8},
        "buyer_tax_no": {"type": "exact", "weight": 12},
        "seller_name": {"type": "text", "weight": 8},
        "invoice_date": {"type": "date", "weight": 4},
        "total_amount_with_tax": {"type": "money", "weight": 15},
        "check_code": {"type": "exact", "weight": 2},
    }
}
DEFAULT_WEIGHT = {
    "invoice_no": {"type": "exact", "weight": 10},
    "buyer_name": {"type": "text", "weight": 6},
    "buyer_tax_no": {"type": "exact", "weight": 10},
    "seller_name": {"type": "text", "weight": 6},
    "seller_tax_no": {"type": "exact", "weight": 10},
    "invoice_date": {"type": "date", "weight": 4},
    "total_amount_with_tax": {"type": "money", "weight": 10},
}

ITEM_KEY_RULE = {
    InvoiceTypeEnum.EL_PU: ["item_name", "quantity", "amount", "tax_amount"],
    InvoiceTypeEnum.EL_MEDICAL: ["item_name", "quantity", "amount"],
}
DEFAULT_ITEM_KEY = ["item_name", "quantity", "amount"]

# -------------------------- 归一化工具函数 --------------------------
def normalize_text(s: Any) ->str | None:
    if s is None:
        return None
    s = str(s).strip()
    s = s.replace("　", " ").replace("，", ",").replace("。", ".")
    s = re.sub(r"\s+", " ", s)
    return s

def normalize_money(val: Any) ->Decimal | None:
    if val is None:
        return None
    s = str(val)
    s = re.sub(r"[^\d.]", "", s)
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except Exception:
        return None

def normalize_date(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val)
    m = re.search(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return s

def field_equal(field_name: str, rule: dict, pred_val, gt_val) -> bool:
    t = rule["type"]
    if t == "exact":
        return normalize_text(pred_val) == normalize_text(gt_val)
    elif t == "money":
        return normalize_money(pred_val) == normalize_money(gt_val)
    elif t == "date":
        return normalize_date(pred_val) == normalize_date(gt_val)
    else:
        return normalize_text(pred_val) == normalize_text(gt_val)

def item_to_key(item: dict, use_keys: list[str]) -> str:
    parts = []
    for k in use_keys:
        v = item.get(k)
        if k in ["amount", "tax_amount"]:
            v = normalize_money(v)
        else:
            v = normalize_text(v)
        parts.append(str(v))
    return "|".join(parts)

def calc_item_f1(pred_items: list[dict], gt_items: list[dict], use_keys: list[str]) -> float:
    pred_keys = {item_to_key(x, use_keys) for x in pred_items}
    gt_keys = {item_to_key(x, use_keys) for x in gt_items}
    tp = len(pred_keys & gt_keys)
    p = tp / len(pred_keys) if pred_keys else 0.0
    r = tp / len(gt_keys) if gt_keys else 0.0
    if p + r == 0:
        return 0.0
    return 2 * p * r / (p + r)

class InvoiceEvaluator:
    def __init__(self, annotation_path: str):
        self.ann_path = Path(annotation_path)
        self.samples = []
        with open(self.ann_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                self.samples.append(json.loads(line))

    def eval_one(self, pred: dict, gt: dict) -> dict[str, Any]:
        """
        评估一个样本"""
        inv_type = gt.get("invoice_type", "")
        # 按票种拿权重
        field_rules = INVOICE_TYPE_WEIGHT_MAP.get(inv_type, DEFAULT_WEIGHT)
        item_compare_keys = ITEM_KEY_RULE.get(inv_type, DEFAULT_ITEM_KEY)

        total_weight = 0
        hit_weight = 0
        field_details = {}
        pred_dict = pred.model_dump()
        for k, rule in field_rules.items():
            gt_v = gt.get(k)
            pred_v = pred_dict.get(k)
            ok = field_equal(k, rule, pred_v, gt_v)
            w = rule["weight"]
            total_weight += w
            if ok:
                hit_weight += w
            field_details[k] = {
                "ok": ok,
                "gt": gt_v,
                "pred": pred_v,
                "weight": w
            }
        field_score = hit_weight / total_weight if total_weight > 0 else 1.0

        # 明细F1
        pred_items = pred_dict.get("items", []) or []
        gt_items = gt.get("items", []) or []
        item_f1 = calc_item_f1(pred_items, gt_items, item_compare_keys)

        # 综合分：70%字段得分 + 30%明细F1，这个比例你后续也可以单独调
        final = field_score * 70 + item_f1 * 30
        return {
            "field_score": round(field_score * 100, 2),
            "item_f1": round(item_f1 * 100, 2),
            "final_score": round(final, 2),
            "field_details": field_details,
            "invoice_type": inv_type
        }

    def run(self, parse_func, filter_tags=None, filter_invoice_type=None):
        report = []
        score_sum = 0.0
        valid_sample_count = 0
        for samp in self.samples:
            # tag过滤
            if filter_tags:
                stags = set(samp.get("tags", []))
                if not any(t in stags for t in filter_tags):
                    continue
            # 票种过滤
            if filter_invoice_type and samp.get("invoice_type") != filter_invoice_type:
                continue

            fp = Path(self.ann_path).parent / samp["file_path"]
            if not fp.exists():
                report.append({
                    "sample_id": samp.get("sample_id", samp["file_path"]),
                    "file_path": samp["file_path"],
                    "error": "文件不存在"
                })
                continue
            try:
                pred_res = parse_func(str(fp))
            except Exception as e:
                report.append({
                    "sample_id": samp.get("sample_id", samp["file_path"]),
                    "file_path": samp["file_path"],
                    "error": f"解析异常:{e}"
                })
                continue
            res = self.eval_one(pred_res, samp["ground_truth"])
            res["sample_id"] = samp.get("sample_id", samp["file_path"])
            res["file_path"] = samp["file_path"]
            report.append(res)
            score_sum += res["final_score"]
            valid_sample_count += 1

        avg_score = score_sum / valid_sample_count if valid_sample_count > 0 else 0
        print(f"\n===== 评测汇总 有效样本:{valid_sample_count} 平均分:{avg_score:.2f} =====")
        return report
