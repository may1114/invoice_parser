from evaluator import InvoiceEvaluator
# 导入你自己写的发票主解析函数
from main import parse_file_to_invoice
import json
from decimal import Decimal

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            # 转字符串，保留财务精度，不转float
            return str(obj)
        return super().default(obj)

if __name__ == "__main__":
    eval = InvoiceEvaluator("annotations.jsonl")
    # 全部样本跑
    report = eval.run(parse_file_to_invoice, filter_invoice_type="医疗收费电子票据")
    # report = eval.run(parse_file_to_invoice, filter_tags=["pdf-n"])
    # 只跑图片类样本 eval.run(parse_file_to_invoice, filter_tags=["image"])
    # 只跑医疗票据 eval.run(parse_file_to_invoice, filter_tags=["medical"])

    # 输出报告到json，方便你复盘哪些样本一直低分
    import json
    with open("eval_report.json","w",encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, cls=DecimalEncoder)
