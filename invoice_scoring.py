"""按票种对发票解析结果打分：基本信息与明细信息分开评估。

用法::

    from invoice_scoring import score_invoice

    result = score_invoice(invoice, raw_text=raw_text)
    if result.passed:
        ...            # 基本信息与明细都达标，可直接使用
    else:
        ...            # result.gates / result.issues 指明哪一项有问题

设计要点
--------
1. 只依赖对象属性（发票类型），不 import 具体模型类，可直接接 InvoiceData / InvoiceItem。
2. 票种差异（必填字段、权重、明细字段、阈值、关键项）全部收敛到 ScoringProfile 配置。
3. 双层判定：
   - 分数门槛：基本信息分、明细分各自达到阈值；
   - 关键项门禁：关键字段缺失/格式可疑、关键勾稽不符，直接判不通过，不给分数兜底机会。
4. 金额勾稽：
   - 基本信息：不含税合计 + 税额合计 == 价税合计
   - 明细信息：sum(明细金额) == 表头金额；sum(明细税额) == 表头税额；单价 × 数量 == 金额
5. 明细逐行打分后取平均；漏行或行内字段缺失会把明细分拉低。

计分口径
--------
得分区间 0~100。字段取到且合法 = 1.0，取到但格式可疑 = 0.5，必填未取到 = 0.0。
可选字段未取到时不计入分母，既不扣分也不加分。
多条勾稽项按最差的一条计入，避免"一项过一项不过"被平均掉。

已知边界
--------
1. 格式校验只能发现"缺字段 / 格式不对"，发现不了语义错配
   （例如购销方名称与税号互换后，每个字段本身仍然合法）。
2. InvoiceData 的数值字段默认值是 Decimal(0)，无法区分"未解析出"与"解析结果就是 0"。
   本模块用 zero_is_blank 标记把 0 当成"未取到"，因此对合法的 0 元明细会误判。
   把模型字段改成 Decimal | None = None 后，所有 zero_is_blank 都可以关掉，判定转为精确。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from collections.abc import Sequence

VALIDATOR = Callable[[Any], bool]

# ================================ 归一化 ================================

_FULL2HALF = str.maketrans("０１２３４５６７８９（）", "0123456789()")
_AMOUNT_TOL = Decimal("0.02")
TAX_BREAKDOWN_KEYS = ("total_amount", "total_tax", "total_amount_with_tax")

_DATE_FORMS = (
    re.compile(r"\d{4}-\d{1,2}-\d{1,2}"),
    re.compile(r"\d{4}/\d{1,2}/\d{1,2}"),
    re.compile(r"\d{4}年\d{1,2}月\d{1,2}日"),
    re.compile(r"\d{8}"),
)


def norm_text(value: Any) -> str:
    """名称类归一化：去空白、全角转半角、括号统一、转大写。"""
    if value is None:
        return ""
    s = str(value).translate(_FULL2HALF)
    s = re.sub(r"\s+", "", s)
    return s.replace("（", "(").replace("）", ")").upper()


def norm_alnum(value: Any) -> str:
    """税号 / 号码类归一化：只保留字母数字并转大写。"""
    if value is None:
        return ""
    return re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()


def norm_amount(value: Any) -> Decimal | None:
    """金额类归一化：去掉货币符号与千分位，取数字部分。"""
    if value is None or isinstance(value, (list, dict, tuple, set)):
        return None
    s = str(value).translate(_FULL2HALF)
    s = s.replace(",", "").replace("¥", "").replace("￥", "")
    match = re.search(r"-?\d+(?:\.\d+)?", s)
    if not match:
        return None
    try:
        return Decimal(match.group())
    except InvalidOperation:
        return None


# ================================ 校验器 ================================

def is_date_like(value: Any) -> bool:
    """日期能否归一化成 YYYY-MM-DD，且是真实存在的日期。"""
    s = norm_text(value)
    if not any(form.fullmatch(s) for form in _DATE_FORMS):
        return False
    s = s.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    if "-" not in s and len(s) == 8:
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def is_tax_no_like(value: Any) -> bool:
    """纳税人识别号 / 统一社会信用代码：15、18、20 位。"""
    return len(norm_alnum(value)) in (15, 18, 20)


def is_code_like(value: Any) -> bool:
    """发票号码 / 票据代码 / 校验码：6~25 位字母数字。"""
    s = norm_alnum(value)
    return 6 <= len(s) <= 25


def is_number_like(value: Any) -> bool:
    return norm_amount(value) is not None


# ============================== 字段与配置 ==============================

def _get_by_key(obj: Any, key: str) -> Any:
    """取字段值；key 以 'ext.' 开头时从扩展字典取值。

    ext 是纯字典，键不存在即是真缺失，没有默认值干扰。
    """
    if key.startswith("ext."):
        ext = getattr(obj, "ext", None) or {}
        return ext.get(key[len("ext."):])
    return getattr(obj, key, None)


def _is_blank(value: Any, zero_is_blank: bool = False) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, bool):
        return False
    if isinstance(value, Decimal):
        return zero_is_blank and value == 0
    if isinstance(value, (int, float)):
        return zero_is_blank and float(value) == 0.0
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    return False


@dataclass(frozen=True)
class FieldSpec:
    """基本信息字段的评分配置。"""

    key: str
    label: str
    weight: float = 1.0
    required: bool = True
    validator: VALIDATOR | None= None
    zero_is_blank: bool = False


@dataclass(frozen=True)
class ItemFieldSpec:
    """明细行字段的评分配置。"""

    key: str
    label: str
    weight: float = 1.0
    required: bool = True
    validator: VALIDATOR | None= None
    zero_is_blank: bool = False


@dataclass(frozen=True)
class ScoringProfile:
    """一个票种的评分口径。"""

    name: str
    aliases: tuple[str, ...]
    basic_fields: tuple[FieldSpec, ...]
    item_fields: tuple[ItemFieldSpec, ...]
    content_keywords: tuple[str, ...] = ()
    # 关键项：缺失或格式可疑即判不通过，与分数高低无关
    critical_basic: frozenset[str] = frozenset()
    critical_item: frozenset[str] = frozenset()
    critical_cross: frozenset[str] = frozenset()
    basic_threshold: float = 80.0
    item_threshold: float = 80.0
    min_confidence: float = 0.60
    min_items: int = 1
    basic_share: float = 0.50
    item_cross_share: float = 0.35
    check_header_identity: bool = True
    basic_cross_weight: float | None = None   # None 表示按相关字段权重之和自动计算


@dataclass
class Issue:
    scope: str          # basic / item
    code: str           # missing / invalid / cross / low_score
    detail: str
    weight: float = 0.0
    critical: bool = False

    def to_dict(self) -> dict:
        return {
            "scope": self.scope,
            "code": self.code,
            "detail": self.detail,
            "weight": self.weight,
            "critical": self.critical,
        }


@dataclass
class ScoreResult:
    profile: str
    basic_score: float
    item_score: float | None
    final_score: float
    passed: bool
    gates: dict[str, bool] = field(default_factory=dict)
    parse_confidence: float | None= None
    item_count: int = 0
    issues: list[Issue] = field(default_factory=list)
    field_ratios: dict[str, float] = field(default_factory=dict)
    row_scores: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "profile": self.profile,
            "basic_score": round(self.basic_score, 2),
            "item_score": None if self.item_score is None else round(self.item_score, 2),
            "final_score": round(self.final_score, 2),
            "passed": self.passed,
            "need_review": not self.passed,
            "gates": self.gates,
            "parse_confidence": self.parse_confidence,
            "item_count": self.item_count,
            "field_ratios": {k: round(v, 3) for k, v in self.field_ratios.items()},
            "row_scores": [round(s, 2) for s in self.row_scores],
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def review_hint(self) -> str:
        """一句话说明为什么需要复核。"""
        if self.passed:
            return "基本信息与明细均达标，可直接使用"
        problems = [issue.detail for issue in self.issues if issue.critical] or [
            issue.detail for issue in self.issues if issue.code == "low_score"
        ]
        if not problems:
            problems = [issue.detail for issue in self.issues]
        return "；".join(problems[:3]) or "存在未通过项，建议复核"


# ================================ 票种配置 ================================

ELECTRONIC_BASIC = (
    FieldSpec("invoice_no", "发票号码", 2.0, True, is_code_like),
    FieldSpec("invoice_date", "开票日期", 2.0, True, is_date_like),
    FieldSpec("creator", "开票人", 0.5, False),
    FieldSpec("buyer_name", "购买方名称", 2.0, True),
    FieldSpec("buyer_tax_no", "购买方税号", 2.0, True, is_tax_no_like),
    FieldSpec("seller_name", "销售方名称", 2.0, True),
    FieldSpec("seller_tax_no", "销售方税号", 2.0, True, is_tax_no_like),
    FieldSpec("total_amount", "不含税金额合计", 2.0, True, None, True),
    FieldSpec("total_tax", "税额合计", 2.0, True),
    FieldSpec("total_amount_with_tax", "价税合计", 3.0, True, None, True),
)

ELECTRONIC_ITEMS = (
    ItemFieldSpec("item_name", "项目名称", 3.0, True),
    ItemFieldSpec("spec", "规格型号", 0.5, False),
    ItemFieldSpec("unit", "单位", 0.5, False),
    ItemFieldSpec("quantity", "数量", 1.0, False, None, True),
    ItemFieldSpec("unit_price", "单价", 1.0, False, None, True),
    ItemFieldSpec("amount", "金额", 3.0, True, None, True),
    ItemFieldSpec("tax_rate", "税率", 2.0, True),
    ItemFieldSpec("tax_amount", "税额", 2.0, True, None, True),
)

MEDICAL_BASIC = (
    FieldSpec("invoice_code", "票据代码", 2.0, True, is_code_like),
    FieldSpec("invoice_no", "票据号码", 2.0, True, is_code_like),
    FieldSpec("check_code", "校验码", 0.5, False, is_code_like),
    FieldSpec("invoice_date", "开票 / 就诊日期", 2.0, True, is_date_like),
    FieldSpec("buyer_name", "交款人", 1.5, True),
    FieldSpec("seller_name", "收款单位", 2.0, True),
    FieldSpec("creator", "收款人 / 复核人", 0.5, False),
    FieldSpec("total_amount_with_tax", "金额合计", 3.0, True, None, True),
    FieldSpec("ext.医保统筹基金支付", "医保统筹基金支付", 0.5, False, is_number_like),
    FieldSpec("ext.个人自付", "个人自付", 0.5, False, is_number_like),
    FieldSpec("ext.个人账户支付", "个人账户支付", 0.5, False, is_number_like),
    FieldSpec("ext.个人现金支付", "个人现金支付", 0.5, False, is_number_like),
)

MEDICAL_ITEMS = (
    ItemFieldSpec("item_name", "项目名称", 3.0, True),
    ItemFieldSpec("unit", "单位", 0.5, False),
    ItemFieldSpec("quantity", "数量", 1.0, False, None, True),
    ItemFieldSpec("amount", "金额", 3.0, True, None, True),
)

GENERIC_BASIC = (
    FieldSpec("invoice_no", "发票号码", 2.0, True, is_code_like),
    FieldSpec("invoice_date", "开票日期", 2.0, True, is_date_like),
    FieldSpec("seller_name", "销售方 / 收款单位", 2.0, True),
    FieldSpec("buyer_name", "购买方名称 / 交款人", 1.0, False),
    FieldSpec("total_amount_with_tax", "价税合计 / 金额合计", 3.0, True, None, True),
)

GENERIC_ITEMS = (
    ItemFieldSpec("item_name", "项目名称", 3.0, True),
    ItemFieldSpec("amount", "金额", 3.0, True, None, True),
    ItemFieldSpec("quantity", "数量", 1.0, False, None, True),
    ItemFieldSpec("unit", "单位", 0.5, False),
)

PROFILES: dict[str, ScoringProfile] = {
    "医疗票据": ScoringProfile(
        name="医疗票据",
        aliases=(
            "医疗票据", "医疗收费票据", "医疗收费电子票据", "医疗电子票据",
            "财政电子票据", "门诊收费票据", "住院收费票据", "门诊票据", "住院票据",
        ),
        basic_fields=MEDICAL_BASIC,
        item_fields=MEDICAL_ITEMS,
        content_keywords=(
            "医疗", "医保", "就诊", "参保", "统筹基金", "个人自付", "个人账户支付",
            "个人现金支付", "门诊号", "住院号", "交款人", "收款单位", "妇幼保健",
        ),
        critical_basic=frozenset({"invoice_no", "invoice_date", "seller_name", "total_amount_with_tax"}),
        critical_item=frozenset({"item_name", "amount"}),
        critical_cross=frozenset({"items_sum_amount"}),
        check_header_identity=False,
        min_items=0,
        item_cross_share=0.40,
    ),
    "电子发票": ScoringProfile(
        name="电子发票",
        aliases=(
            "电子发票", "电子普通发票", "电子发票(普通发票)", "电子发票（普通发票）",
            "增值税电子普通发票", "增值税普通发票", "增值税专用发票", "电子专用发票",
            "数电票", "全电发票", "全面数字化的电子发票", "专票", "普票",
        ),
        basic_fields=ELECTRONIC_BASIC,
        item_fields=ELECTRONIC_ITEMS,
        content_keywords=("价税合计", "税额", "税率", "校验码", "发票代码", "发票号码", "电子发票"),
        critical_basic=frozenset({
            "invoice_no", "invoice_date", "buyer_name", "buyer_tax_no",
            "seller_name", "seller_tax_no", "total_amount", "total_tax", "total_amount_with_tax",
        }),
        critical_item=frozenset({"item_name", "amount"}),
        critical_cross=frozenset({"header_identity", "items_sum_amount", "price_qty_amount"}),
    ),
    "通用": ScoringProfile(
        name="通用",
        aliases=("", "未知", "其他", "generic", "unknown", "票据"),
        basic_fields=GENERIC_BASIC,
        item_fields=GENERIC_ITEMS,
        basic_threshold=70.0,
        item_threshold=70.0,
        min_items=0,
    ),
}

# 未声明票种时按内容推断的优先级：医疗关键词辨识度最高，先判
_PROFILE_INFER_ORDER = ("医疗票据", "电子发票")


def resolve_profile(invoice: Any, raw_text: str | None= None) -> ScoringProfile:
    """确定用哪个票种口径：先看声明的票种，再看内容关键词，最后看税务要素。"""
    declared = norm_text(getattr(invoice, "invoice_type", "") or "")
    if declared:
        for profile in PROFILES.values():
            for alias in profile.aliases:
                if alias and (alias in declared or declared in alias):
                    return profile

    parts = [raw_text or ""]
    for key in ("invoice_type", "remark", "seller_name", "buyer_name"):
        parts.append(str(getattr(invoice, key, "") or ""))
    for item in list(getattr(invoice, "items", []) or []):
        parts.append(str(getattr(item, "item_name", "") or ""))
    haystack = norm_text("".join(parts))

    for name in _PROFILE_INFER_ORDER:
        profile = PROFILES[name]
        if any(keyword in haystack for keyword in profile.content_keywords):
            return profile

    if _has_tax_elements(invoice):
        return PROFILES["电子发票"]
    return PROFILES["通用"]


def _has_tax_elements(invoice: Any) -> bool:
    """有非零税额，或明细里带税率，视为含税票。"""
    tax = norm_amount(getattr(invoice, "total_tax", None))
    if tax is not None and tax != 0:
        return True
    for item in list(getattr(invoice, "items", []) or []):
        if not _is_blank(getattr(item, "tax_rate", None)):
            return True
    return False


# ============================== 通用字段打分 ==============================

def _score_group(
    obj: Any,
    specs: Sequence[Any],
    scope: str,
    extras: Sequence[tuple[str, float| None, float, str]] | None = None,
    critical_keys: frozenset[str] = frozenset(),
) -> tuple[float, dict[str, float], list[Issue], float]:
    """对一组字段打分。

    extras: [(键, 得分率或 None, 权重, 不通过时的说明)]，None 表示无法校验、跳过。
    返回 (得分 0~100, 各字段得分率, 问题列表, 参与权重总量)。
    """
    numerator = 0.0
    denominator = 0.0
    ratios: dict[str, float] = {}
    issues: list[Issue] = []

    for spec in specs:
        value = _get_by_key(obj, spec.key)
        blank = _is_blank(value, spec.zero_is_blank)
        if blank and not spec.required:
            continue
        denominator += spec.weight
        is_critical = spec.key in critical_keys
        if blank:
            ratio = 0.0
            issues.append(Issue(
                scope, "missing", f"{spec.label}未取到", spec.weight, is_critical
            ))
        else:
            ratio = 1.0
            if spec.validator is not None and not spec.validator(value):
                ratio = 0.5
                issues.append(Issue(
                    scope, "invalid", f"{spec.label}格式可疑：{value!r}", spec.weight, is_critical
                ))
        ratios[spec.key] = ratio
        numerator += spec.weight * ratio

    for key, ratio, weight, detail in extras or ():
        if ratio is None:
            continue
        denominator += weight
        numerator += weight * ratio
        ratios[key] = ratio
        if ratio < 1.0:
            issues.append(Issue(
                scope, "cross", detail or f"{key}勾稽不通过", weight, key in critical_keys
            ))

    score = 100.0 * numerator / denominator if denominator else 0.0
    return score, ratios, issues, denominator


def _check_header_identity(invoice: Any) -> tuple[float, str] | None:
    """基本信息勾稽：不含税合计 + 税额合计 == 价税合计。"""
    total = norm_amount(getattr(invoice, "total_amount", None))
    tax = norm_amount(getattr(invoice, "total_tax", None))
    gross = norm_amount(getattr(invoice, "total_amount_with_tax", None))
    if _is_blank(getattr(invoice, "total_amount", None), True):
        return None
    if _is_blank(getattr(invoice, "total_amount_with_tax", None), True):
        return None
    if total is None or tax is None or gross is None:
        return None
    diff = abs(total + tax - gross)
    if diff <= _AMOUNT_TOL:
        return 1.0, ""
    return 0.0, f"合计勾稽不符：不含税{total} + 税额{tax} != 价税合计{gross}（差{diff}）"


def _row_extras(item: Any) -> list[tuple[str, float | None, float, str]]:
    """单行勾稽：单价 × 数量 == 金额。三者有一为空或为 0 就跳过。"""
    quantity = norm_amount(getattr(item, "quantity", None))
    price = norm_amount(getattr(item, "unit_price", None))
    amount = norm_amount(getattr(item, "amount", None))
    if quantity is None or price is None or amount is None:
        return []
    if quantity == 0 or price == 0:
        return []
    diff = abs(price * quantity - amount)
    if diff <= _AMOUNT_TOL:
        return [("price_qty_amount", 1.0, 1.0, "")]
    return [(
        "price_qty_amount",
        0.0,
        1.0,
        f"单价{price} × 数量{quantity} = {price * quantity}，与金额{amount}不符（差{diff}）",
    )]


def _check_items_vs_header(invoice: Any) -> list[tuple[str, float | None, float, str]]:
    """明细勾稽：明细金额合计对齐表头金额，明细税额合计对齐表头税额。"""
    items = list(getattr(invoice, "items", []) or [])
    if not items:
        return []
    if all(_is_blank(getattr(item, "amount", None), True) for item in items):
        return []

    extras: list[tuple[str, float | None, float, str]] = []
    amounts = [norm_amount(getattr(item, "amount", None)) or Decimal(0) for item in items]

    header_amount = None
    for key in ("total_amount", "total_amount_with_tax"):
        value = getattr(invoice, key, None)
        if not _is_blank(value, True):
            header_amount = norm_amount(value)
            break
    if header_amount is not None:
        diff = abs(sum(amounts) - header_amount)
        extras.append((
            "items_sum_amount",
            1.0 if diff <= _AMOUNT_TOL else 0.0,
            3.0,
            f"明细金额合计{sum(amounts)} != 表头金额{header_amount}（差{diff}）",
        ))

    header_tax = getattr(invoice, "total_tax", None)
    if not _is_blank(header_tax, True):
        tax_amounts = [norm_amount(getattr(item, "tax_amount", None)) or Decimal(0) for item in items]
        diff = abs(sum(tax_amounts) - norm_amount(header_tax))
        extras.append((
            "items_sum_tax",
            1.0 if diff <= _AMOUNT_TOL else 0.0,
            2.0,
            f"明细税额合计{sum(tax_amounts)} != 表头税额{norm_amount(header_tax)}（差{diff}）",
        ))

    return extras


# ============================== 基本信息 / 明细打分 ==============================

def _score_basic(
    invoice: Any, profile: ScoringProfile
) -> tuple[float, dict[str, float], list[Issue]]:
    extras: list[tuple[str, float | None, float, str]] = []
    if profile.check_header_identity:
        identity = _check_header_identity(invoice)
        if identity is not None:
            weight = profile.basic_cross_weight
            if weight is None:
                weight = sum(
                    spec.weight for spec in profile.basic_fields
                    if spec.key in TAX_BREAKDOWN_KEYS
                ) or 3.0
            extras.append(("header_identity", identity[0], weight, identity[1]))
    score, ratios, issues, _ = _score_group(
        invoice,
        profile.basic_fields,
        "basic",
        extras,
        profile.critical_basic | profile.critical_cross,
    )
    return score, ratios, issues


def _score_items(
    invoice: Any, profile: ScoringProfile
) -> tuple[float | None, dict[str, float], list[Issue], list[float]]:
    items = list(getattr(invoice, "items", []) or [])

    if len(items) < profile.min_items:
        return (
            0.0,
            {},
            [Issue("item", "missing", f"明细行数{len(items)}，少于要求的{profile.min_items}行", 0.0, True)],
            [],
        )
    if not items:
        return None, {}, [], []

    row_scores: list[float] = []
    issues: list[Issue] = []
    ratio_acc: dict[str, list[float]] = {}

    for index, item in enumerate(items, 1):
        row_score, ratios, row_issues, _ = _score_group(
            item,
            profile.item_fields,
            "item",
            _row_extras(item),
            profile.critical_item | profile.critical_cross,
        )
        row_scores.append(row_score)
        for ratio_key, ratio in ratios.items():
            ratio_acc.setdefault(ratio_key, []).append(ratio)
        for issue in row_issues:
            issue.detail = f"第{index}行：{issue.detail}"
            issues.append(issue)

    merged_ratios = {key: sum(values) / len(values) for key, values in ratio_acc.items()}
    row_mean = sum(row_scores) / len(row_scores)

    cross = [entry for entry in _check_items_vs_header(invoice) if entry[1] is not None]
    if cross:
        worst = min(entry[1] for entry in cross)
        share = min(max(profile.item_cross_share, 0.0), 1.0)
        item_score = (1.0 - share) * row_mean + share * 100.0 * worst
        for key, ratio, weight, detail in cross:
            merged_ratios[key] = ratio if ratio is not None else 0.0
            if ratio is not None and ratio < 1.0:
                issues.append(Issue("item", "cross", detail, weight, key in profile.critical_cross))
    else:
        item_score = row_mean

    return item_score, merged_ratios, issues, row_scores


# ================================ 入口 ================================

def _confidence_ok(invoice: Any, profile: ScoringProfile, confidence: float | None) -> bool:
    """xml / ofd 属于机器可读格式，不受置信度约束。"""
    source = str(getattr(invoice, "parse_source", "") or "").lower()
    if source in ("xml", "ofd"):
        return True
    if confidence is None:
        return True
    return confidence >= profile.min_confidence


def score_invoice(
    invoice: Any,
    raw_text: str | None = None,
    profile: ScoringProfile | None = None,
) -> ScoreResult:
    """对一份解析结果打分，返回基本信息分、明细分与是否可直接使用。"""
    profile = profile or resolve_profile(invoice, raw_text)
    items = list(getattr(invoice, "items", []) or [])

    basic_score, basic_ratios, basic_issues = _score_basic(invoice, profile)
    item_score, item_ratios, item_issues, row_scores = _score_items(invoice, profile)

    confidence = getattr(invoice, "parse_confidence", None)
    try:
        confidence = None if confidence is None else float(confidence)
    except (TypeError, ValueError):
        confidence = None

    critical_issues = [issue for issue in basic_issues + item_issues if issue.critical]
    basic_ok = basic_score >= profile.basic_threshold
    item_ok = item_score is None or item_score >= profile.item_threshold
    critical_ok = not critical_issues
    confidence_ok = _confidence_ok(invoice, profile, confidence)
    passed = basic_ok and item_ok and critical_ok and confidence_ok

    if not basic_ok:
        basic_issues.append(Issue(
            "basic", "low_score",
            f"基本信息得分{basic_score:.1f}低于阈值{profile.basic_threshold:.1f}",
        ))
    if not item_ok and item_score is not None:
        item_issues.append(Issue(
            "item", "low_score",
            f"明细得分{item_score:.1f}低于阈值{profile.item_threshold:.1f}",
        ))
    if not confidence_ok and confidence is not None:
        basic_issues.append(Issue(
            "basic", "low_score",
            f"解析置信度{confidence:.2f}低于要求{profile.min_confidence:.2f}",
        ))

    item_for_final = basic_score if item_score is None else item_score
    share = min(max(profile.basic_share, 0.0), 1.0)
    final_score = share * basic_score + (1.0 - share) * item_for_final

    merged_ratios = dict(basic_ratios)
    merged_ratios.update({f"item.{key}": value for key, value in item_ratios.items()})

    return ScoreResult(
        profile=profile.name,
        basic_score=basic_score,
        item_score=item_score,
        final_score=final_score,
        passed=passed,
        gates={
            "basic_score_ok": basic_ok,
            "item_score_ok": item_ok,
            "critical_ok": critical_ok,
            "confidence_ok": confidence_ok,
        },
        parse_confidence=confidence,
        item_count=len(items),
        issues=basic_issues + item_issues,
        field_ratios=merged_ratios,
        row_scores=row_scores,
    )


def _demo() -> None:
    import json
    from decimal import Decimal as D
    from types import SimpleNamespace as NS

    electronic = NS(
        file_type="pdf", invoice_type="电子普通发票", parse_source="llm", parse_confidence=0.95,
        invoice_no="26512000005472548176", invoice_code="", invoice_date="2026-12-05",
        check_code="", creator="张三",
        buyer_name="四川康辉国际旅行社有限公司", buyer_tax_no="915101002019397430",
        seller_name="绵阳市绵州嘉来会务服务有限公司", seller_tax_no="91510724738313716X",
        total_amount=D("225.47"), total_tax=D("13.53"), total_amount_with_tax=D("239.00"),
        items=[NS(item_name="*生产生活服务*餐饮费", spec="", unit="", quantity=D("1"),
                  unit_price=D("225.47"), amount=D("225.47"), tax_rate="6%", tax_amount=D("13.53"))],
        ext={},
    )

    electronic_bad = NS(
        file_type="pdf", invoice_type="电子普通发票", parse_source="llm", parse_confidence=0.95,
        invoice_no="26512000005472548176", invoice_code="", invoice_date="2026-12-05",
        check_code="", creator="",
        buyer_name="四川康辉国际旅行社有限公司", buyer_tax_no="915101002019",
        seller_name="", seller_tax_no="91510724738313716X",
        total_amount=D("225.47"), total_tax=D("13.53"), total_amount_with_tax=D("249.00"),
        items=[NS(item_name="*生产生活服务*餐饮费", spec="", unit="", quantity=D("1"),
                  unit_price=D("100.00"), amount=D("100.00"), tax_rate="6%", tax_amount=D("13.53"))],
        ext={},
    )

    medical = NS(
        file_type="image", invoice_type="医疗收费票据", parse_source="ocr", parse_confidence=None,
        invoice_code="51060126", invoice_no="0189055538", invoice_date="20261206",
        buyer_name="林蓉", seller_name="成都市锦江妇幼保健院",
        total_amount=D("2157.00"), total_tax=D("0"), total_amount_with_tax=D("2157.00"),
        items=[NS(item_name="辅助生殖-取卵术(三官堂)", spec="", unit="次", quantity=D("1"),
                  unit_price=D("2157.00"), amount=D("2157.00"), tax_rate="", tax_amount=D("0"))],
        ext={"医保统筹基金支付": "0.00", "个人现金支付": "2157.00"},
    )

    demos = (("电子发票-正常", electronic), ("电子发票-有缺陷", electronic_bad), ("医疗票据", medical))
    for title, invoice in demos:
        result = score_invoice(invoice)
        print(f"=== {title} / profile={result.profile} ===")
        print(f"    passed={result.passed}  {result.review_hint()}")
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _demo()
