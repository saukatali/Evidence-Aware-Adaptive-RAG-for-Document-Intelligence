import os
import re
import subprocess
import tempfile
import zipfile
from typing import Callable, List, Dict, Any, Optional, Tuple
import pymupdf as fitz
import docx
import openpyxl
import xlrd

from app.core.config import settings
from app.core.exceptions import ValidationException
from app.core.logging import logger


class ExtractionService:
    """
    Extracts text and structured tables from 6 supported document formats:
    1. PDF (.pdf) - PyMuPDF with page-level text and optional OCR detection
    2. TXT (.txt) - UTF-8 and UTF-8-BOM support
    3. DOCX (.docx) - python-docx including paragraphs, headings, and tables
    4. DOC (.doc) - LibreOffice / Word conversion with binary OLE fallback
    5. XLSX (.xlsx) - openpyxl with sheet metadata, headers, rows, and numeric statistics
    6. XLS (.xls) - xlrd with sheet metadata, headers, rows, and numeric statistics

    Every returned page record adheres to:
    {
        "page_number": int,
        "text": str,
        "source_type": str,
        "sheet_name": Optional[str],
        "heading": Optional[str],
        "is_table": bool,
        "headers": Optional[List[str]],
        "rows": Optional[List[Dict[str, Any]]],
        "stats": Optional[Dict[str, Any]]
    }
    """

    SUPPORTED_FORMATS = {"pdf", "txt", "docx", "doc", "xlsx", "xls", "pptx", "ppt"}

    @classmethod
    def extract_document(cls, file_path: str, file_type: str) -> List[Dict[str, Any]]:
        ext = file_type.lower().replace(".", "").strip()
        if not os.path.exists(file_path):
            raise ValidationException(f"Document file does not exist at {file_path}")

        logger.info(f"Extracting content from {file_path} (Format: .{ext})")
        if ext == "pdf":
            return cls._extract_pdf(file_path)
        elif ext == "docx":
            return cls._extract_docx(file_path)
        elif ext == "doc":
            return cls._extract_doc(file_path)
        elif ext == "txt":
            return cls._extract_txt(file_path)
        elif ext == "xlsx":
            return cls._extract_xlsx(file_path)
        elif ext == "xls":
            return cls._extract_xls(file_path)
        elif ext in ("pptx", "ppt"):
            from app.services.ppt_service import ppt_service
            ppt_res = ppt_service.extract_presentation(
                file_path=file_path,
                document_id="standalone",
                original_filename=os.path.basename(file_path),
                enable_multimodal=True,
            )
            return ppt_res["rag_pages"]
        else:
            raise ValidationException(
                f"Unsupported document format: .{ext}. Supported formats: {', '.join(sorted(cls.SUPPORTED_FORMATS))}"
            )

    @classmethod
    def _validate_ooxml_zip_safety(cls, file_path: str) -> None:
        """Protect against zip decompression bombs in DOCX/PPTX/XLSX archives."""
        max_uncompressed = int(getattr(settings, "UPLOAD_MAX_UNCOMPRESSED_OFFICE_MB", 300)) * 1024 * 1024
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                total_uncompressed = 0
                total_compressed = 0
                for info in zf.infolist():
                    total_uncompressed += info.file_size
                    total_compressed += max(info.compress_size, 1)
                    if total_uncompressed > max_uncompressed:
                        raise ValidationException(
                            f"Office archive expands beyond the {settings.UPLOAD_MAX_UNCOMPRESSED_OFFICE_MB} MB safety limit."
                        )
                if total_uncompressed > 50 * 1024 * 1024 and (total_uncompressed / max(total_compressed, 1)) > 120:
                    raise ValidationException("Suspiciously high compression ratio detected (possible decompression bomb).")
        except zipfile.BadZipFile:
            raise ValidationException("Corrupted or invalid Office document archive.")

    @classmethod
    def extract_document_with_meta(
        cls,
        file_path: str,
        file_type: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Extract pages/records and return `(pages, extraction_meta)` including OCR telemetry."""
        ext = file_type.lower().replace(".", "").strip()
        if not os.path.exists(file_path):
            raise ValidationException(f"Document file does not exist at {file_path}")

        if ext in ("docx", "pptx", "xlsx"):
            cls._validate_ooxml_zip_safety(file_path)

        if ext == "pdf":
            return cls._extract_pdf_hybrid(file_path, progress_cb=progress_cb)

        pages = cls.extract_document(file_path, ext)
        return pages, {
            "extraction_mode": "native",
            "ocr_used": False,
            "ocr_engine": None,
            "ocr_pages_count": 0,
            "ocr_confidence": None,
            "total_pages": len(pages),
        }

    @classmethod
    def _extract_pdf(cls, file_path: str) -> List[Dict[str, Any]]:
        pages, _ = cls._extract_pdf_hybrid(file_path)
        return pages

    @classmethod
    def _extract_pdf_hybrid(
        cls,
        file_path: str,
        progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Hybrid PDF extractor (memory-efficient page-by-page processing):
        - Uses native PyMuPDF text extraction for searchable pages (skips OCR).
        - Automatically activates local OCR (Tesseract eng+hin + OpenCV preprocessing)
          for scanned or image-only pages with insufficient text layer.
        - Explicitly rejects encrypted/password-protected, corrupted, or oversized PDFs.
        """
        from app.services.ocr_service import ocr_service

        max_pdf_pages = int(getattr(settings, "UPLOAD_MAX_PDF_PAGES", 500))
        min_text_chars = int(getattr(settings, "OCR_MIN_TEXT_CHARS_PER_PAGE", 40))
        ocr_max_pages = int(getattr(settings, "OCR_MAX_PAGES", 200))
        ocr_enabled = bool(getattr(settings, "OCR_ENABLED", True))

        pages: List[Dict[str, Any]] = []
        ocr_pages_count = 0
        text_layer_pages = 0
        blank_pages = 0
        ocr_confs: List[float] = []
        ocr_errors: List[str] = []
        ocr_langs_used: Optional[str] = None
        ocr_engine_used: Optional[str] = None
        total_chars = 0

        try:
            doc = fitz.open(file_path)
        except Exception as e:
            logger.error(f"Corrupted or unreadable PDF {file_path}: {e}")
            raise ValidationException(
                "Corrupted or invalid PDF file. Please verify the file opens correctly and re-upload."
            )

        try:
            if doc.is_encrypted:
                # Try empty password for owner-locked PDFs that permit reading
                if not doc.authenticate(""):
                    raise ValidationException(
                        "This PDF is password-protected or encrypted. Please unlock it and re-upload."
                    )

            total_pages = len(doc)
            if total_pages == 0:
                raise ValidationException("The uploaded PDF contains 0 pages.")
            if total_pages > max_pdf_pages:
                raise ValidationException(
                    f"PDF has {total_pages} pages, exceeding the maximum allowed {max_pdf_pages} pages."
                )

            ocr_caps = ocr_service.get_capabilities() if ocr_enabled else {"available": False}
            ocr_available = bool(ocr_caps.get("available"))

            for page_idx in range(total_pages):
                page_num = page_idx + 1
                page = doc.load_page(page_idx)
                raw_text = page.get_text("text") or ""
                cleaned_text = cls._clean_text(raw_text)
                has_images = bool(page.get_images(full=False))
                page_method = "text_layer"
                page_ocr_conf: Optional[float] = None
                page_ocr_err: Optional[str] = None

                # Decide whether this page needs OCR (skip pages that already have good text)
                needs_ocr = (
                    len(cleaned_text) < min_text_chars
                    and (has_images or len(cleaned_text) == 0)
                )

                if needs_ocr and ocr_enabled and ocr_available and ocr_pages_count < ocr_max_pages:
                    if progress_cb:
                        progress_cb({
                            "stage": "ocr_processing",
                            "progress": 20 + int((page_idx / max(total_pages, 1)) * 50),
                            "current_page": page_num,
                            "total_pages": total_pages,
                            "ocr_pages_count": ocr_pages_count,
                        })
                    ocr_res = ocr_service.ocr_pdf_page(page, page_number=page_num)
                    ocr_engine_used = ocr_res.get("engine") or "tesseract"
                    ocr_langs_used = ocr_res.get("languages") or ocr_langs_used
                    if ocr_res.get("error"):
                        page_ocr_err = ocr_res["error"]
                        ocr_errors.append(page_ocr_err)
                        logger.warning(f"OCR page error in {file_path} p{page_num}: {page_ocr_err}")
                    elif ocr_res.get("blank"):
                        blank_pages += 1
                        page_method = "blank_page"
                    else:
                        ocr_txt = cls._clean_text(ocr_res.get("text") or "")
                        if ocr_txt:
                            # Combine tiny native headers with OCR body if both exist
                            cleaned_text = (
                                f"{cleaned_text}\n\n{ocr_txt}".strip()
                                if (cleaned_text and cleaned_text not in ocr_txt)
                                else ocr_txt
                            )
                            page_method = "ocr"
                            ocr_pages_count += 1
                            page_ocr_conf = ocr_res.get("confidence")
                            if page_ocr_conf is not None:
                                ocr_confs.append(float(page_ocr_conf))
                elif needs_ocr and not ocr_available and not cleaned_text:
                    ocr_errors.append(
                        f"Page {page_num} has no text layer and OCR engine is unavailable."
                    )
                else:
                    if cleaned_text:
                        text_layer_pages += 1
                    if progress_cb and (page_num == 1 or page_num % 5 == 0 or page_num == total_pages):
                        progress_cb({
                            "stage": "extracting" if ocr_pages_count == 0 else "ocr_processing",
                            "progress": 15 + int((page_num / max(total_pages, 1)) * 55),
                            "current_page": page_num,
                            "total_pages": total_pages,
                            "ocr_pages_count": ocr_pages_count,
                        })

                total_chars += len(cleaned_text)
                pages.append({
                    "page_number": page_num,
                    "text": cleaned_text,
                    "source_type": "pdf",
                    "sheet_name": None,
                    "heading": None,
                    "is_table": False,
                    "headers": None,
                    "rows": None,
                    "stats": None,
                    "extraction_method": page_method,
                    "ocr_used": page_method == "ocr",
                    "ocr_confidence": page_ocr_conf,
                    "ocr_error": page_ocr_err,
                })
        except ValidationException:
            raise
        except Exception as e:
            logger.error(f"Error extracting PDF {file_path}: {str(e)}")
            raise ValidationException(f"Failed to parse PDF document: {str(e)}")
        finally:
            doc.close()

        avg_ocr_conf = round(sum(ocr_confs) / len(ocr_confs), 2) if ocr_confs else None
        if total_chars == 0:
            if ocr_errors and not ocr_available:
                raise ValidationException(
                    "Scanned or image-only PDF detected and the OCR engine is currently unavailable on this server."
                )
            if ocr_errors:
                raise ValidationException(
                    f"OCR could not extract readable text from this scanned PDF ({ocr_errors[0]})."
                )
            raise ValidationException(
                "The uploaded PDF contains no extractable text or readable scanned content (pages appear blank)."
            )

        if ocr_pages_count > 0 and text_layer_pages > 0:
            mode = "hybrid"
        elif ocr_pages_count > 0:
            mode = "ocr"
        else:
            mode = "text_layer"

        meta = {
            "extraction_mode": mode,
            "ocr_used": ocr_pages_count > 0,
            "ocr_engine": ocr_engine_used if ocr_pages_count > 0 else None,
            "ocr_language": ocr_langs_used if ocr_pages_count > 0 else None,
            "ocr_pages_count": ocr_pages_count,
            "text_layer_pages": text_layer_pages,
            "blank_pages": blank_pages,
            "ocr_confidence": avg_ocr_conf,
            "ocr_errors_count": len(ocr_errors),
            "ocr_errors_sample": ocr_errors[:5],
            "total_pages": len(pages),
        }
        logger.info(
            f"Extracted PDF {file_path}: pages={len(pages)}, mode={mode}, "
            f"ocr_pages={ocr_pages_count}, text_pages={text_layer_pages}, "
            f"chars={total_chars}, ocr_conf={avg_ocr_conf}"
        )
        return pages, meta

    @classmethod
    def _extract_docx(cls, file_path: str) -> List[Dict[str, Any]]:
        try:
            doc = docx.Document(file_path)
            sections_text = []

            for p in doc.paragraphs:
                text = p.text.strip()
                if not text:
                    continue
                # Detect heading styles
                is_heading = p.style and ("heading" in p.style.name.lower() or "title" in p.style.name.lower())
                prefix = f"### {text}\n" if is_heading else text
                sections_text.append(prefix)

            # Extract table content with headers
            for t_idx, table in enumerate(doc.tables, start=1):
                headers = []
                table_lines = [f"\n[Table {t_idx}]"]
                for r_idx, row in enumerate(table.rows):
                    row_cells = [c.text.strip() for c in row.cells]
                    if r_idx == 0:
                        headers = row_cells
                        table_lines.append(" | ".join(headers))
                        table_lines.append(" | ".join(["---"] * len(headers)))
                    else:
                        table_lines.append(" | ".join(row_cells))
                sections_text.append("\n".join(table_lines))

            combined_text = "\n\n".join(sections_text)
            cleaned_text = cls._clean_text(combined_text)

            if not cleaned_text:
                raise ValidationException("The uploaded DOCX document contains no readable text content.")

            # Segment into estimated pages of ~350 words
            words = cleaned_text.split()
            words_per_page = 350
            pages = []

            for idx in range(0, len(words), words_per_page):
                chunk_words = words[idx:idx + words_per_page]
                page_num = (idx // words_per_page) + 1
                pages.append({
                    "page_number": page_num,
                    "text": " ".join(chunk_words),
                    "source_type": "docx",
                    "sheet_name": None,
                    "heading": None,
                    "is_table": False,
                    "headers": None,
                    "rows": None,
                    "stats": None
                })

            logger.info(f"Extracted {len(pages)} pages from DOCX: {file_path}")
            return pages
        except ValidationException:
            raise
        except Exception as e:
            logger.error(f"Error extracting DOCX {file_path}: {str(e)}")
            raise ValidationException(f"Failed to parse DOCX document: {str(e)}")

    @classmethod
    def _extract_doc(cls, file_path: str) -> List[Dict[str, Any]]:
        """
        Extracts legacy binary Word (.doc) documents.
        1. Attempts LibreOffice headless conversion to DOCX if available.
        2. Attempts Microsoft Word COM automation if on Windows.
        3. Falls back to pure Python OLE compound stream binary extraction.
        """
        temp_dir = tempfile.mkdtemp()
        docx_converted = None

        # Strategy 1: LibreOffice headless
        soffice_cmd = None
        for cand in ["soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe"]:
            try:
                res = subprocess.run([cand, "--version"], capture_output=True, timeout=5)
                if res.returncode == 0:
                    soffice_cmd = cand
                    break
            except Exception:
                continue

        if soffice_cmd:
            try:
                logger.info(f"Converting .doc to .docx via LibreOffice ({soffice_cmd})...")
                proc = subprocess.run(
                    [soffice_cmd, "--headless", "--convert-to", "docx", "--outdir", temp_dir, file_path],
                    capture_output=True,
                    timeout=30
                )
                if proc.returncode == 0:
                    base_name = os.path.splitext(os.path.basename(file_path))[0]
                    target = os.path.join(temp_dir, f"{base_name}.docx")
                    if os.path.exists(target):
                        docx_converted = target
            except Exception as e:
                logger.warning(f"LibreOffice conversion failed: {e}")

        # Strategy 2: If on Windows and Word COM is accessible
        if not docx_converted and os.name == "nt":
            try:
                import win32com.client
                word = win32com.client.Dispatch("Word.Application")
                word.Visible = False
                doc = word.Documents.Open(os.path.abspath(file_path))
                base_name = os.path.splitext(os.path.basename(file_path))[0]
                target = os.path.join(temp_dir, f"{base_name}.docx")
                # 16 = wdFormatXMLDocument (docx)
                doc.SaveAs2(target, FileFormat=16)
                doc.Close()
                word.Quit()
                if os.path.exists(target):
                    docx_converted = target
            except Exception as e:
                logger.debug(f"Word COM conversion not available: {e}")

        # If converted to docx successfully, extract using docx extractor
        if docx_converted and os.path.exists(docx_converted):
            try:
                pages = cls._extract_docx(docx_converted)
                for p in pages:
                    p["source_type"] = "doc"
                return pages
            finally:
                try:
                    os.remove(docx_converted)
                except Exception:
                    pass

        # Strategy 3: Robust Pure Python OLE Stream Extraction Fallback
        logger.info(f"Extracting .doc via binary stream text extractor: {file_path}")
        try:
            with open(file_path, "rb") as f:
                raw_bytes = f.read()

            # Extract printable unicode sequences (UTF-16LE as used in Word binary streams)
            extracted_strings = []
            try:
                text_u16 = raw_bytes.decode("utf-16-le", errors="ignore")
                matches = re.findall(r'[\w\s.,;:!?\'"\-\(\)]{8,}', text_u16)
                extracted_strings.extend([m.strip() for m in matches if len(m.strip()) > 15])
            except Exception:
                pass

            # Extract ASCII sequences
            text_ascii = raw_bytes.decode("latin1", errors="ignore")
            matches_ascii = re.findall(r'[a-zA-Z0-9\s.,;:!?\'"\-\(\)]{12,}', text_ascii)
            extracted_strings.extend([m.strip() for m in matches_ascii if len(m.strip()) > 20])

            # Deduplicate and clean
            seen = set()
            clean_lines = []
            for s in extracted_strings:
                if s not in seen and not s.startswith(("Microsoft", "CompObj", "WordDocument", "SummaryInformation")):
                    seen.add(s)
                    clean_lines.append(s)

            full_text = "\n\n".join(clean_lines)
            cleaned = cls._clean_text(full_text)

            if not cleaned or len(cleaned) < 30:
                raise ValidationException(
                    "The uploaded binary .doc file could not be parsed. "
                    "Please save the document as modern .docx or .pdf and re-upload."
                )

            words = cleaned.split()
            words_per_page = 350
            pages = []
            for idx in range(0, len(words), words_per_page):
                chunk_words = words[idx:idx + words_per_page]
                pages.append({
                    "page_number": (idx // words_per_page) + 1,
                    "text": " ".join(chunk_words),
                    "source_type": "doc",
                    "sheet_name": None,
                    "heading": None,
                    "is_table": False,
                    "headers": None,
                    "rows": None,
                    "stats": None
                })
            return pages
        except ValidationException:
            raise
        except Exception as e:
            raise ValidationException(f"Failed to parse binary .doc file: {str(e)}")

    @classmethod
    def _extract_txt(cls, file_path: str) -> List[Dict[str, Any]]:
        try:
            # utf-8-sig automatically strips UTF-8 BOM if present
            with open(file_path, "r", encoding="utf-8-sig", errors="replace") as f:
                content = f.read()

            cleaned_text = cls._clean_text(content)
            if not cleaned_text:
                raise ValidationException("The uploaded TXT document contains no readable text content.")

            words = cleaned_text.split()
            words_per_page = 400
            pages = []

            for idx in range(0, len(words), words_per_page):
                chunk_words = words[idx:idx + words_per_page]
                page_num = (idx // words_per_page) + 1
                pages.append({
                    "page_number": page_num,
                    "text": " ".join(chunk_words),
                    "source_type": "txt",
                    "sheet_name": None,
                    "heading": None,
                    "is_table": False,
                    "headers": None,
                    "rows": None,
                    "stats": None
                })

            logger.info(f"Extracted {len(pages)} pages from TXT: {file_path}")
            return pages
        except ValidationException:
            raise
        except Exception as e:
            logger.error(f"Error extracting TXT {file_path}: {str(e)}")
            raise ValidationException(f"Failed to parse TXT document: {str(e)}")

    @classmethod
    def _extract_xlsx(cls, file_path: str) -> List[Dict[str, Any]]:
        """
        Extracts Excel (.xlsx) workbooks with full preservation of:
        - Workbook name
        - Sheet names
        - Column headers
        - Row & cell values
        - Precomputed column statistics for numerical queries
        - Chunk-friendly formatted rows
        """
        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            workbook_name = os.path.basename(file_path)
            pages = []
            page_counter = 1

            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                raw_rows = list(ws.iter_rows(values_only=True))
                if not raw_rows:
                    continue

                # Find first non-empty row as header
                header_row_idx = None
                headers = []
                for idx, row in enumerate(raw_rows):
                    non_empty = [str(c).strip() for c in row if c is not None and str(c).strip() != ""]
                    if len(non_empty) >= 1:
                        header_row_idx = idx
                        # Normalize headers
                        headers = [str(c).strip() if c is not None else f"Column_{c_idx+1}" for c_idx, c in enumerate(row)]
                        break

                if header_row_idx is None or not headers:
                    continue

                # Collect data rows
                data_rows = []
                for r_idx in range(header_row_idx + 1, len(raw_rows)):
                    row = raw_rows[r_idx]
                    if not any(c is not None and str(c).strip() != "" for c in row):
                        continue
                    row_dict = {}
                    for c_idx, h in enumerate(headers):
                        val = row[c_idx] if c_idx < len(row) else None
                        row_dict[h] = val
                    data_rows.append(row_dict)

                if not data_rows:
                    continue

                # Precompute numerical statistics for numeric columns
                stats = cls._compute_table_stats(headers, data_rows)

                # Format rows into readable queryable text blocks
                # Group rows in blocks of 15 to ensure large tables are not crammed into a single chunk
                block_size = 15
                for b_start in range(0, len(data_rows), block_size):
                    batch = data_rows[b_start:b_start + block_size]
                    lines = [
                        f"[Workbook: {workbook_name} | Sheet: {sheet_name} | Rows {b_start+1}-{b_start+len(batch)} of {len(data_rows)}]",
                        f"Headers: {', '.join(headers)}"
                    ]
                    # Include stats summary on the first block of the sheet
                    if b_start == 0 and stats:
                        stat_summaries = []
                        for col_name, c_stat in stats.items():
                            stat_summaries.append(
                                f"{col_name} (avg={c_stat['avg']}, min={c_stat['min']}, max={c_stat['max']}, sum={c_stat['sum']})"
                            )
                        lines.append(f"Summary Statistics: {'; '.join(stat_summaries)}")

                    lines.append("\nRecords:")
                    for r_offset, r in enumerate(batch):
                        row_num = b_start + r_offset + 1
                        cells_str = " | ".join(f"{k}: {v}" for k, v in r.items() if v is not None and str(v).strip() != "")
                        lines.append(f"Row {row_num}: {cells_str}")

                    block_text = "\n".join(lines)
                    pages.append({
                        "page_number": page_counter,
                        "text": block_text,
                        "source_type": "xlsx",
                        "sheet_name": sheet_name,
                        "heading": f"{sheet_name} (Rows {b_start+1}-{b_start+len(batch)})",
                        "is_table": True,
                        "headers": headers,
                        "rows": batch,
                        "stats": stats if b_start == 0 else None
                    })
                    page_counter += 1

            if not pages:
                raise ValidationException("The uploaded XLSX spreadsheet contains no readable rows or data.")

            logger.info(f"Extracted {len(pages)} table blocks across sheets from XLSX: {file_path}")
            return pages
        except ValidationException:
            raise
        except Exception as e:
            logger.error(f"Error extracting XLSX {file_path}: {str(e)}")
            raise ValidationException(f"Failed to parse XLSX document: {str(e)}")

    @classmethod
    def _extract_xls(cls, file_path: str) -> List[Dict[str, Any]]:
        """
        Extracts legacy Excel (.xls) workbooks using xlrd.
        """
        try:
            wb = xlrd.open_workbook(file_path)
            workbook_name = os.path.basename(file_path)
            pages = []
            page_counter = 1

            for sheet_idx in range(wb.nsheets):
                ws = wb.sheet_by_index(sheet_idx)
                if ws.nrows == 0:
                    continue

                sheet_name = ws.name
                # Find header row
                header_row_idx = None
                headers = []
                for r in range(ws.nrows):
                    row_vals = ws.row_values(r)
                    non_empty = [str(c).strip() for c in row_vals if c is not None and str(c).strip() != ""]
                    if len(non_empty) >= 1:
                        header_row_idx = r
                        headers = [str(c).strip() if c is not None else f"Column_{c_idx+1}" for c_idx, c in enumerate(row_vals)]
                        break

                if header_row_idx is None or not headers:
                    continue

                data_rows = []
                for r in range(header_row_idx + 1, ws.nrows):
                    row_vals = ws.row_values(r)
                    if not any(c is not None and str(c).strip() != "" for c in row_vals):
                        continue
                    row_dict = {}
                    for c_idx, h in enumerate(headers):
                        val = row_vals[c_idx] if c_idx < len(row_vals) else None
                        row_dict[h] = val
                    data_rows.append(row_dict)

                if not data_rows:
                    continue

                stats = cls._compute_table_stats(headers, data_rows)

                # Batch into blocks of 15 rows
                block_size = 15
                for b_start in range(0, len(data_rows), block_size):
                    batch = data_rows[b_start:b_start + block_size]
                    lines = [
                        f"[Workbook: {workbook_name} | Sheet: {sheet_name} | Rows {b_start+1}-{b_start+len(batch)} of {len(data_rows)}]",
                        f"Headers: {', '.join(headers)}"
                    ]
                    if b_start == 0 and stats:
                        stat_summaries = []
                        for col_name, c_stat in stats.items():
                            stat_summaries.append(
                                f"{col_name} (avg={c_stat['avg']}, min={c_stat['min']}, max={c_stat['max']}, sum={c_stat['sum']})"
                            )
                        lines.append(f"Summary Statistics: {'; '.join(stat_summaries)}")

                    lines.append("\nRecords:")
                    for r_offset, r in enumerate(batch):
                        row_num = b_start + r_offset + 1
                        cells_str = " | ".join(f"{k}: {v}" for k, v in r.items() if v is not None and str(v).strip() != "")
                        lines.append(f"Row {row_num}: {cells_str}")

                    pages.append({
                        "page_number": page_counter,
                        "text": "\n".join(lines),
                        "source_type": "xls",
                        "sheet_name": sheet_name,
                        "heading": f"{sheet_name} (Rows {b_start+1}-{b_start+len(batch)})",
                        "is_table": True,
                        "headers": headers,
                        "rows": batch,
                        "stats": stats if b_start == 0 else None
                    })
                    page_counter += 1

            if not pages:
                raise ValidationException("The uploaded XLS spreadsheet contains no readable rows or data.")

            logger.info(f"Extracted {len(pages)} table blocks from XLS: {file_path}")
            return pages
        except ValidationException:
            raise
        except Exception as e:
            logger.error(f"Error extracting XLS {file_path}: {str(e)}")
            raise ValidationException(f"Failed to parse XLS document: {str(e)}")

    @staticmethod
    def _compute_table_stats(headers: List[str], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Computes deterministic mathematical aggregates (min, max, sum, average, count)
        for every numeric column in a spreadsheet table.
        """
        stats = {}
        for h in headers:
            numeric_vals = []
            for r in rows:
                val = r.get(h)
                if val is None or val == "":
                    continue
                try:
                    # Clean currency symbols, commas, percentage signs
                    val_str = str(val).replace("$", "").replace(",", "").replace("%", "").strip()
                    num = float(val_str)
                    numeric_vals.append(num)
                except (ValueError, TypeError):
                    continue

            # If at least 60% of non-empty values are numeric, compute statistics
            if len(numeric_vals) >= max(1, int(len(rows) * 0.5)):
                s = sum(numeric_vals)
                cnt = len(numeric_vals)
                avg = round(s / cnt, 2)
                stats[h] = {
                    "count": cnt,
                    "sum": round(s, 2),
                    "avg": avg,
                    "min": min(numeric_vals),
                    "max": max(numeric_vals)
                }
        return stats

    @staticmethod
    def _clean_text(text: str) -> str:
        if not text:
            return ""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = "".join(ch for ch in text if ch >= " " or ch in "\n\t")
        return text.strip()


extraction_service = ExtractionService()
