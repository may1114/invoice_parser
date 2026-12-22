import pymupdf as fitz
import logging
from parsers.ocr_parser import OCRParser
from schema import InvoiceData, InvoiceTypeEnum
from classifier import classify_invoice_by_text
from utils import CheckTextIsGarbled, is_attach_page
import numpy as np
Logger = logging.getLogger(__name__)

class PDFParser:
    """
    解析PDF格式的发票
    """
    @staticmethod
    def pdf_to_orc(pdf_path: str, need_score:float) -> tuple[InvoiceData | None, bool]:
        """
        将PDF转换为图片,然后给OCR去解析,得到发票数据
        返回：发票数据或文本（带坐标），是否需要LLM解析（True=需要LLM解析）
        """
        invoice_data = None
        with fitz.open(pdf_path) as reader:
            for page in reader:
                pix = page.get_pixmap(dpi=300)
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                        pix.height, pix.width, pix.n
                )
                if pix.n == 4:  # RGBA 去掉透明通道
                    img = img[:, :, :3]
                invoice_data = OCRParser().ocr_image_text(img, need_score,pdf_path = pdf_path)
        return invoice_data
    def _render_page_to_rgb(page: fitz.Page, dpi: int) -> np.ndarray:
        """渲染为 HWC uint8 RGB 数组，供 OCR 使用。"""
        pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB)
        array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )
        if pix.n == 4:                          # RGBA -> RGB
            array = array[:, :, :3]
        return np.ascontiguousarray(array)
    OCR_DPI = 300
  
  
    @staticmethod
    def _is_page_text_null(text: list[str]):
        if text:
            all_txt = "".join(text)
            if all_txt.strip():
                return False
        return True
    @staticmethod    
    def extract_pdf_text(pdf_path: str) -> tuple[list[str], list[str], InvoiceTypeEnum]:
        """
        解析PDF文本，返回文本
        """
        is_need_ocr = False
        is_attach = False
        invoice_type = None
        invoice_main_text = []
        attach_text = []
        page_texts: dict[int, str] = {}
        ocr_pages: list[tuple[int, np.ndarray]] = []
        with fitz.open(pdf_path) as reader:
            for page in reader:
                is_need_ocr, _ = CheckTextIsGarbled.need_ocr(page)
                if is_need_ocr is False:
                    # 无乱码
                    t = page.get_text("text", sort=True)
                    page_texts[page.number] = [t]
                    
                else:
                    # 乱码，则直接OCR
                    pix = page.get_pixmap(dpi=300)
                    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                            pix.height, pix.width, pix.n
                    )
                    if pix.n == 4:  # RGBA 去掉透明通道
                        img = img[:, :, :3]
                    ocr_pages.append((page.number, PDFParser._render_page_to_rgb(page,PDFParser.OCR_DPI)))
                    
        if ocr_pages:
            for page_no, img in ocr_pages:
                page_texts[page_no] = OCRParser().ocr_image_text(img)
        #print(f"page_texts:{page_texts}, keys:{page_texts.keys()}")
        for page_no in sorted(page_texts.keys()):
            text = page_texts[page_no]
            print(f"page_no:{page_no}, page_text:{text}")
            if PDFParser._is_page_text_null(text):
                print("字符为空")
                continue
            if invoice_type is None:
                invoice_type = classify_invoice_by_text(text)   # 票种，暂无下游用途可删
                invoice_main_text.extend(text)
            elif is_attach or is_attach_page(text):
                is_attach = True
                attach_text.extend(text)
            else:
                invoice_main_text.extend(text)
            
        return invoice_main_text, attach_text, invoice_type
    def extract_pdf_to_invoice(pdf_path: str, need_score:float = 0.9) -> tuple[InvoiceData | None, bool]:
        """
        解析pdf为发票,返回发票数据和是否需要LLM解析
        """
        main_text, attach_text, inv_type = PDFParser.extract_pdf_text(pdf_path)
        iv = InvoiceData(file_path=pdf_path, file_type="pdf", invoice_type=inv_type, parse_source="pdf_text", parse_confidence=0.65)
        data, score = rule_extract_from_ocr_lines(main_text, iv)
        if attach_text:
            print("处理附件明细的数据")
        return data, score < need_score
    # @staticmethod
    # def extract_pdf_text_to_invoice(pdf_path: str, need_score:float = 0.9) -> tuple[InvoiceData | None, bool]:
    #     """
    #     返回：发票数据或文本（带坐标），是否扫描件（True=需要LLM解析）
    #     """
    #     with fitz.open(pdf_path) as reader:
    #         page_count = reader.page_count
    #         for page_num, page in enumerate(reader):
    #           result = CheckTextIsGarbled.diagnose_page(page)
    #           if result["garbled"] is False:
    #               t = page.get_text("text", sort=True)
    #               raw_text = clean_text(t)
    #               inv_type = classify_invoice_by_text(raw_text)
    #               if len(raw_text.replace("\n","").strip()) > 30:
    #                   iv = InvoiceData(file_path=pdf_path, file_type="pdf", invoice_type=inv_type, parse_source="pdf_text", parse_confidence=0.65)
    #                   data, score = rule_extract_from_ocr_lines(raw_text.split("\n"), iv)
    #                   # 如果只有一页，就直接返回数据，如果还有一页（还不知道是什么，没处理）
    #                   print(f"data:{data},score:{score}")
    #                   if page_num == page_count - 1:
    #                       if score >= need_score:
    #                           return data, False
    #                       else:
    #                           #  没达到要求，则将原始文本返回，并标记为需要LLM处理
    #                           return page.get_text("block", sort= True), True
    #               else:
    #                   #  文字少，也走OCR，
    #                   return PDFParser.pdf_to_orc(pdf_path, need_score)
    #           else:
    #             # 文本太少，判定为扫描PDF，转图片OCR
    #             data, is_llm = PDFParser.pdf_to_orc(pdf_path, need_score)
    #             return data, is_llm
