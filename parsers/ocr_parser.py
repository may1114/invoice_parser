from paddleocr import PaddleOCR
from utils import clean_text, is_attach_page
import numpy as np
import threading
from PIL import Image
from classifier import classify_invoice_by_text
from schema import InvoiceTypeEnum
class OCRParser:
    """
    OCR识别
    """
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance
    def __init__(self):
        if self._initialized:
            return
        try:
            self.ocr_engine = PaddleOCR(
              text_detection_model_name="PP-OCRv5_mobile_det",
              text_recognition_model_name="PP-OCRv5_mobile_rec",
              lang="ch",
              enable_mkldnn=False,  # 构造层再关一次，双保险
              cpu_threads=1,
              use_doc_orientation_classify=False,  # 发票是正的，关掉省两个模型
              use_doc_unwarping=False,
              use_textline_orientation=False,
          )
            print("OCR初始化成功")
            self._initialized = True
        except Exception as e:
            print(f"OCR初始化失败: {e}")
            raise e

    def _pil_to_numpy(self, img: Image.Image):
        """稳健的 PIL 转 NumPy 转换"""
        print(f"Image size: {img.size}, Mode: {img.mode}")
        if img.mode != 'RGB':
            img = img.convert('RGB')
        return np.array(img)
    
    def _normalize_rows(self,items, y_tol=20):
        """
        将 y1 相近的框归为同一行，并把该行所有框的 y1 统一为行内最小值。
        items: [{'x1','y1','x2','y2','text','score'}, ...]
        y_tol: 同一行的 y1 容差（像素），建议取行高的一半左右
        """
        if not items:
            return items

        # 1. 先按 y1 升序排，方便逐行扫描
        items = sorted(items, key=lambda d: d["y1"])

        # 2. 聚行：以当前行最小 y1 为基准
        rows = []
        current_row = [items[0]]
        row_min_y1 = items[0]["y1"]

        for it in items[1:]:
            if it["y1"] - row_min_y1 <= y_tol:
                current_row.append(it)
            else:
                rows.append((row_min_y1, current_row))
                current_row = [it]
                row_min_y1 = it["y1"]
        rows.append((row_min_y1, current_row))

        # 3. 统一 y1 为该行最小值，并按 x1 排序
        result = []
        for min_y1, row in rows:
            for it in row:
                it["y1"] = min_y1
            row.sort(key=lambda d: d["x1"])
            result.append(row)
        #print(f"result={result}")
        lines = []
        for line in result:
          line_text = None
          for col in line:
              if line_text is None:
                  line_text = clean_text(col["text"]) if col["score"] > 0.6 else ""
              else:
                  line_text += "    " + clean_text(col["text"]) if col["score"] > 0.6 else ""
          if line_text is not None and len(line_text) > 1:
              lines.append(line_text) 
        return lines
        
    def ocr_image_text(self, img) -> list[str]:
            """img: 图片路径str 或者 PIL.Image对象, 得到字符数据后，对它进行排序，归一化，并返回"""
            
            lines_text = []
            if not self._initialized:
                raise RuntimeError("OCR 引擎未正确初始化")
            try:
                if isinstance(img, Image.Image):
                    input_data = self._pil_to_numpy(img)
                    print(f"Numpy shape: {input_data.shape}, dtype: {input_data.dtype}")
                else :
                    input_data = img
                res = self.ocr_engine.predict(input_data)
                lines = []
                res_data = None
                
                if isinstance(res, dict):
                    res_data = res["res"]
                    
                elif isinstance(res, list):
                    if not res:
                        return lines
                    res_data = res[0]
                rec_boxes  = res_data.get("rec_boxes")
                rec_texts  = res_data.get("rec_texts", [])
                rec_scores = res_data.get("rec_scores", [])
                if rec_boxes is None:
                    return lines  
                for box, txt, score in zip(rec_boxes, rec_texts, rec_scores):
                    x1, y1, x2, y2 = map(int, box)
                    lines.append({
                        "x1": x1,
                        "y1": y1,
                        "x2": x2,
                        "y2": y2,
                        "text": txt,
                        "score": float(score)
                    })
                # lines.sort(key=lambda item: (item["y1"], item["x1"]))
                # lines_text = [line["text"] for line in lines]
                ###将同一行的文本放一个列表中（y1相近的框归为同一行）
                lines_text = self._normalize_rows(lines)
                # print(f"lines_text:{lines_text}")
                return lines_text
            except Exception as e:
                print(f"OCR识别失败: {e}")
            return lines_text
            
                    
    def ocr_image_text_to_invoice_text(self, img) -> tuple[list[str],list[str], InvoiceTypeEnum]:
        """
        img: 图片路径str 或者 PIL.Image对象
        返回发票数据InvoiceData或者None
        """
        lines_text = self.ocr_image_text(img)
        inv_type = classify_invoice_by_text(lines_text)
        main_text = []
        attach_text = []
        is_attach_start = False
        for lines in lines_text:
            if is_attach_start:
                attach_text.append(lines)
            else:
                if is_attach_page(lines):
                    is_attach_start = True
                    attach_text.append(lines)
                else:
                    main_text.append(lines)
            
        return main_text, attach_text, inv_type
