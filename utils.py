import os
from pathlib import Path
import pymupdf as fitz
def get_file_suffix(file_path: str) -> str:
    p = Path(file_path)
    return p.suffix.lower().strip(".")

def is_image(suffix: str) -> bool:
    return suffix in ["jpg", "jpeg", "png", "bmp", "tiff"]

def clean_text(txt: str) -> str:
    """OCR文本清洗：换行、多余空格、特殊符号"""
    if not txt:
        return ""
    lines = [line.strip() for line in txt.splitlines() if line.strip()]
    return "\n".join(lines)
ATTACH_ALL_KEYWORDS = ("明细", "电子")     # 需同时出现
ATTACH_ANY_KEYWORDS = ("所属电子票",) 
def is_attach_page(text) -> bool:
    """明细附表页：同时含多个关键字，或含任一独立标记。"""
    if isinstance(text, list):
        text = " ".join(text)
    if all(kw in text for kw in ATTACH_ALL_KEYWORDS):
        return True
    print(f"any keywords: {ATTACH_ANY_KEYWORDS}")
    return any(kw in text for kw in ATTACH_ANY_KEYWORDS)


class CheckTextIsGarbled:
    
    MIN_TEXT_CHARS = 30          # 有效字符数下限
    IMG_COVER_RATIO = 0.5        # 单图覆盖页面比例阈值
    @staticmethod
    def garbled_score( text: str) -> dict:
        """
        返回文本的异常信号分数
        分数越高，越异常
        """
        t = text.strip()
        if not t:
            return {
                "empty": True,
                "replace_ratio": 0.0,
                "pua_ratio": 0.0,
                "ctrl_ratio": 0.0,
            }
        n = len(t)
        repl = t.count("\ufffd")
        pua = sum(1 for ch in t if 0xE000 <= ord(ch) <= 0xF8FF)
        ctrl = sum(
            1
            for ch in t
            if (ord(ch) < 0x20 and ch not in "\n\r\t")
            or 0x7F <= ord(ch) <= 0x9F
            or 0xD800 <= ord(ch) <= 0xDFFF
        )
        return {
            "empty": False,
            "replace_ratio": repl / n,
            "pua_ratio": pua / n,
            "ctrl_ratio": ctrl / n,
        }
    @staticmethod
    def is_garbled(text: str) -> tuple[bool, str]:
        """
        返回是否异常，异常原因
        """
        s = CheckTextIsGarbled.garbled_score(text)
        if s["empty"]:
            return True, "空文本/无文本层"
        if s["replace_ratio"] > 0:
            return True, "含替换字符 U+FFFD"
        if s["pua_ratio"] > 0:
            return True, "含私用区字符(字体缺 ToUnicode)"
        if s["ctrl_ratio"] > 0.005:
            return True, "含异常控制字符"
        return False, "正常"
    @staticmethod
    def fonts_missing_tounicode(page):
        """返回缺 ToUnicode 映射的字体列表"""
        bad = set()
        for span in page.get_texttrace():
            for ch in span["chars"]:
                unicode_cp = ch[0]  # 码点，0xFFFD 即为坏字
                if unicode_cp == 0xFFFD or 0xE000 <= unicode_cp <= 0xF8FF:
                    bad.add((span["font"], round(span["size"], 1)))
        return bad
    @staticmethod
    def dominant_image_ratio(page, eps: float = 1.0):
        """返回页面被单张图片覆盖的最大面积占比；无图返回 0.0。"""
        page_rect = page.rect
        page_area = abs(page_rect)
        if page_area <= 0:
            return 0.0
        best = 0.0
        for info in page.get_image_info():
            rect = fitz.Rect(info["bbox"])
            best = max(best, abs(rect & page_rect) / page_area)
        return best

    @staticmethod
    def diagnose_page(page) -> dict:
        """
        检测页面是否异常
        返回页面异常报告
        返回值：
        {
            "page": page.number,
            "garbled": True,  
         }
        """
        text = page.get_text()
        report = {"page": page.number, "garbled": False, "raw_text": text, "reasons": []}

        # A. 无文本层
        if text.strip() == "":
            report["garbled"] = None
            report["reasons"].append("无文本层，可能是扫描件/图片PDF")
            if page.get_images():
                report["reasons"].append(
                    f"页面含 {len(page.get_images())} 张图，建议 OCR"
                )
            return report

        # B. 字符层信号
        s = CheckTextIsGarbled.garbled_score(text)
        if s["replace_ratio"] > 0:
            report["garbled"] = True
            report["reasons"].append(f"替换字符 U+FFFD 占比 {s['replace_ratio']:.1%}")
        if s["pua_ratio"] > 0:
            report["garbled"] = True
            report["reasons"].append(f"私用区字符占比 {s['pua_ratio']:.1%}")
        if s["ctrl_ratio"] > 0.005:
            report["garbled"] = True
            report["reasons"].append(f"异常控制符占比 {s['ctrl_ratio']:.1%}")

        # C. 字体层复核
        bad_fonts = CheckTextIsGarbled.fonts_missing_tounicode(page)
        if bad_fonts:
            report["garbled"] = True
            report["reasons"].append(f"字体缺 ToUnicode：{bad_fonts}")

        # D. 检测图片
        report["image_ratio"] = CheckTextIsGarbled.dominant_image_ratio(page)
        # E. 检查字符长度
        report["text_char_count"] = len(text.replace("\n", "").strip())

        return report

    def need_ocr(page) -> tuple[bool, str]:
        report = CheckTextIsGarbled.diagnose_page(page)
        garbled = report.get("garbled")
        char_n = report.get("text_char_count", 0)
        img_ratio = report.get("image_ratio", 0.0)

        # 1) 乱码或缺文本层
        if garbled is not False:
            return True, "乱码"
        # 2) 文本层过薄（页眉页脚/水印页），OCR 结果更全时择优
        if char_n < CheckTextIsGarbled.MIN_TEXT_CHARS:
            return True, "文本层过薄"
        # 3) 整页大图 + 文字稀少
        if img_ratio >= CheckTextIsGarbled.IMG_COVER_RATIO and char_n < 200:
            return True, "整页大图且文字稀少"
        return False,"正常"
