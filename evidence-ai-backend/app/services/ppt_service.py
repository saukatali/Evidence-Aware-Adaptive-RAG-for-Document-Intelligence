import io
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.core.config import settings
from app.core.exceptions import ValidationException
from app.core.logging import logger
from app.rag.answer_generator import answer_generator

try:
    from PIL import Image
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

try:
    import pytesseract
    _PYTESSERACT_AVAILABLE = True
except ImportError:
    _PYTESSERACT_AVAILABLE = False

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    _GENAI_AVAILABLE = False


class PPTService:
    """
    SAGE-RAG Slide-Aware PowerPoint Extraction & Multimodal Processing Engine.

    Extracts slide structure with bounding geometry, titles, text blocks, hierarchical
    bullets, tables, chart metadata, diagram/SmartArt nodes, embedded images, and speaker notes.
    Supports optional LibreOffice slide rendering, Tesseract OCR, and Gemini Vision while
    exposing honest runtime configuration and availability states.
    """

    ASSETS_ROOT = os.path.join("storage", "ppt_assets")
    MAX_VISION_IMAGE_SIDE = 1600
    MAX_VISION_IMAGE_BYTES = 4 * 1024 * 1024

    @classmethod
    def _find_libreoffice(cls) -> Optional[str]:
        found = shutil.which("soffice") or shutil.which("libreoffice")
        if found:
            return found
        candidates = [
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
            "/usr/bin/soffice",
            "/usr/bin/libreoffice",
        ]
        for path in candidates:
            if os.path.exists(path):
                return path
        return None

    @classmethod
    def _find_tesseract(cls) -> Optional[str]:
        found = shutil.which("tesseract")
        if found:
            return found
        candidates = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            "/usr/bin/tesseract",
            "/usr/local/bin/tesseract",
        ]
        for path in candidates:
            if os.path.exists(path):
                return path
        return None

    @classmethod
    def get_multimodal_capabilities(cls) -> Dict[str, Any]:
        soffice = cls._find_libreoffice()
        tesseract = cls._find_tesseract()
        gemini_key_present = bool(settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip())
        vision_available = bool(_GENAI_AVAILABLE and gemini_key_present)
        ocr_available = bool(tesseract)

        missing: List[str] = []
        if not vision_available:
            missing.append("GEMINI_API_KEY (multimodal vision interpretation unavailable)")
        if not soffice:
            missing.append("LibreOffice soffice (native .ppt legacy conversion & PDF slide rendering unavailable)")
        if not tesseract:
            missing.append("Tesseract OCR binary (image-embedded text OCR unavailable)")

        if vision_available and ocr_available and soffice:
            note = "Full multimodal PPT pipeline enabled (LibreOffice rendering + OCR + Gemini Vision)."
        else:
            note = (
                "Structural PPTX extraction enabled (text, bullets, tables, chart data, diagrams, "
                "coordinates, speaker notes, and embedded image extraction). "
                + "; ".join(missing)
                + "."
            )

        return {
            "python_pptx_available": True,
            "pillow_available": _PIL_AVAILABLE,
            "libreoffice_available": bool(soffice),
            "ocr_available": ocr_available,
            "pytesseract_installed": _PYTESSERACT_AVAILABLE,
            "gemini_configured": gemini_key_present,
            "multimodal_vision_available": vision_available,
            "ppt_legacy_supported": bool(soffice),
            "render_mode": "libreoffice_rendered_slides" if soffice else "structured_coordinate_canvas",
            "status_note": note,
        }

    @classmethod
    def convert_legacy_ppt_to_pptx(cls, file_path: str, work_dir: str) -> str:
        """Convert binary .ppt file to .pptx via LibreOffice if available, otherwise raise ValidationException."""
        soffice = cls._find_libreoffice()
        if not soffice:
            raise ValidationException(
                "Legacy binary .ppt conversion requires LibreOffice (`soffice`), which is not installed "
                "on this host. Please re-save your presentation as modern .pptx and upload again."
            )
        try:
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pptx", "--outdir", work_dir, file_path],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=60,
            )
        except Exception as e:
            raise ValidationException(f"LibreOffice .ppt to .pptx conversion failed: {e}")

        base = os.path.splitext(os.path.basename(file_path))[0]
        target = os.path.join(work_dir, f"{base}.pptx")
        if not os.path.exists(target):
            raise ValidationException("LibreOffice conversion did not produce a .pptx output file.")
        return target

    @classmethod
    def _render_slides_with_libreoffice(
        cls,
        pptx_path: str,
        asset_dir: str,
    ) -> Dict[int, str]:
        """Render slide PNGs via LibreOffice -> PDF -> PyMuPDF when LibreOffice is installed."""
        soffice = cls._find_libreoffice()
        if not soffice:
            return {}
        rendered: Dict[int, str] = {}
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                subprocess.run(
                    [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp_dir, pptx_path],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=90,
                )
                base = os.path.splitext(os.path.basename(pptx_path))[0]
                pdf_path = os.path.join(tmp_dir, f"{base}.pdf")
                if not os.path.exists(pdf_path):
                    return {}
                os.makedirs(asset_dir, exist_ok=True)
                pdf_doc = fitz.open(pdf_path)
                for idx in range(len(pdf_doc)):
                    page = pdf_doc.load_page(idx)
                    pix = page.get_pixmap(dpi=150)
                    out_path = os.path.join(asset_dir, f"slide_{idx + 1}.png")
                    pix.save(out_path)
                    rendered[idx + 1] = out_path
                pdf_doc.close()
        except Exception as e:
            logger.warning(f"Slide rendering via LibreOffice failed: {e}")
        return rendered

    @classmethod
    def _run_tesseract_ocr(cls, image_path: str) -> str:
        tesseract = cls._find_tesseract()
        if not tesseract or not os.path.exists(image_path):
            return ""
        try:
            proc = subprocess.run(
                [tesseract, image_path, "stdout"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
            )
            text = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
            return re.sub(r"\s+\n", "\n", text)
        except Exception as e:
            logger.debug(f"Tesseract OCR skipped for {image_path}: {e}")
            return ""

    @classmethod
    def _prepare_vision_image(cls, image_path: str) -> Tuple[Optional[bytes], str, Optional[str]]:
        """Normalize and safely resize image bytes to supported RGB PNG/JPEG under payload limits."""
        if not os.path.exists(image_path):
            return None, "", "Image file missing on disk."
        ext = os.path.splitext(image_path)[1].lower().lstrip(".")
        if ext in ("wmf", "emf"):
            return None, "", f"Unsupported Windows vector image format '.{ext}' without LibreOffice rasterization."

        try:
            with open(image_path, "rb") as f:
                raw_bytes = f.read()
        except Exception as e:
            return None, "", f"Could not read image file: {e}"

        if not _PIL_AVAILABLE:
            if len(raw_bytes) > cls.MAX_VISION_IMAGE_BYTES:
                return None, "", "Image exceeds 4MB limit and Pillow is unavailable for resizing."
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext or 'png'}"
            return raw_bytes, mime, None

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                if max(img.size) > cls.MAX_VISION_IMAGE_SIDE:
                    img.thumbnail((cls.MAX_VISION_IMAGE_SIDE, cls.MAX_VISION_IMAGE_SIDE))
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                out_format = "JPEG" if ext in ("jpg", "jpeg") and img.mode == "RGB" else "PNG"
                if out_format == "JPEG":
                    img.save(buf, format="JPEG", quality=88, optimize=True)
                    mime = "image/jpeg"
                else:
                    img.save(buf, format="PNG", optimize=True)
                    mime = "image/png"
                data = buf.getvalue()
                if len(data) > cls.MAX_VISION_IMAGE_BYTES and out_format != "JPEG":
                    rgb = img.convert("RGB")
                    buf2 = io.BytesIO()
                    rgb.save(buf2, format="JPEG", quality=82, optimize=True)
                    data = buf2.getvalue()
                    mime = "image/jpeg"
                if len(data) > cls.MAX_VISION_IMAGE_BYTES:
                    return None, "", "Image payload remains above 4MB limit after resizing."
                return data, mime, None
        except Exception as e:
            return None, "", f"Image decode/resize failed: {e}"

    @classmethod
    def _run_gemini_vision(cls, image_path: str, slide_title: str, slide_num: int) -> Dict[str, Any]:
        """Analyze slide/diagram image via Gemini Vision with resizing, timeouts, and retries."""
        if not answer_generator.is_gemini_configured():
            return {
                "ok": False,
                "text": "",
                "model": None,
                "error": "GEMINI_API_KEY is not configured or google-genai unavailable.",
            }

        img_bytes, mime, prep_err = cls._prepare_vision_image(image_path)
        if prep_err or not img_bytes:
            return {"ok": False, "text": "", "model": None, "error": prep_err or "Invalid image payload"}

        prompt = (
            f"Inspect this visual element from Slide {slide_num} ('{slide_title}'). "
            "Describe visible diagram nodes, arrows/flow relationships, chart axes/values, "
            "or text strictly visible inside the image. Do not invent unseen facts."
        )
        res = answer_generator.generate_with_retry(
            contents=[
                genai_types.Part.from_bytes(data=img_bytes, mime_type=mime),
                prompt,
            ],
            model_override=getattr(settings, "GEMINI_VISION_MODEL", settings.GEMINI_MODEL),
        )
        if not res["ok"]:
            logger.warning(f"Gemini vision call failed on slide {slide_num}: {res.get('error')}")
        return {
            "ok": bool(res["ok"]),
            "text": res.get("text", ""),
            "model": res.get("model_used"),
            "error": res.get("error"),
        }

    @staticmethod
    def _emu_box_to_pct(
        left: Any,
        top: Any,
        width: Any,
        height: Any,
        slide_w: float,
        slide_h: float,
    ) -> Dict[str, float]:
        sw = max(float(slide_w or 1), 1.0)
        sh = max(float(slide_h or 1), 1.0)
        x = max(0.0, min(100.0, round((float(left or 0) / sw) * 100.0, 2)))
        y = max(0.0, min(100.0, round((float(top or 0) / sh) * 100.0, 2)))
        w = max(1.0, min(100.0 - x, round((float(width or 0) / sw) * 100.0, 2)))
        h = max(1.0, min(100.0 - y, round((float(height or 0) / sh) * 100.0, 2)))
        return {"x_pct": x, "y_pct": y, "w_pct": w, "h_pct": h}

    @staticmethod
    def _extract_smartart_or_xml_text(shape) -> List[str]:
        texts: List[str] = []
        try:
            xml_bytes = ET.tostring(shape._element, encoding="utf-8")
            root = ET.fromstring(xml_bytes)
            for elem in root.iter():
                if elem.tag.endswith("}t") and elem.text and elem.text.strip():
                    texts.append(elem.text.strip())
        except Exception:
            pass
        return list(dict.fromkeys(texts))

    @classmethod
    def _extract_chart_metadata(cls, shape) -> Dict[str, Any]:
        chart = shape.chart
        chart_title = ""
        try:
            if chart.has_title and chart.chart_title and chart.chart_title.has_text_frame:
                chart_title = chart.chart_title.text_frame.text.strip()
        except Exception:
            chart_title = ""

        chart_type_str = str(getattr(chart, "chart_type", "CHART"))
        categories: List[str] = []
        series_list: List[Dict[str, Any]] = []

        try:
            for plot in chart.plots:
                if getattr(plot, "categories", None):
                    categories = [str(c) for c in plot.categories if c is not None][:25]
                    break
        except Exception:
            categories = []

        try:
            for s in chart.series:
                vals = []
                for v in (s.values or []):
                    if v is not None:
                        vals.append(round(float(v), 4) if isinstance(v, (int, float)) else str(v))
                series_list.append({
                    "name": str(getattr(s, "name", "Series")),
                    "values": vals[:25],
                })
        except Exception:
            pass

        lines = [f"Chart ({chart_type_str})" + (f": {chart_title}" if chart_title else "")]
        if categories:
            lines.append(f"Categories: {', '.join(categories)}")
        for s in series_list:
            vals_str = ", ".join(str(v) for v in s["values"][:10])
            lines.append(f"Series '{s['name']}': [{vals_str}]")

        return {
            "chart_title": chart_title,
            "chart_type": chart_type_str,
            "categories": categories,
            "series": series_list,
            "summary_text": " | ".join(lines),
        }

    @classmethod
    def _flatten_shapes(
        cls,
        shapes,
        slide_w: float,
        slide_h: float,
        parent_offset: Tuple[float, float] = (0.0, 0.0),
    ) -> List[Tuple[Any, Dict[str, float], bool]]:
        """Recursively flatten normal and GROUP shapes while computing accurate canvas coordinates."""
        flattened: List[Tuple[Any, Dict[str, float], bool]] = []
        for shp in shapes:
            abs_left = float(getattr(shp, "left", 0) or 0) + parent_offset[0]
            abs_top = float(getattr(shp, "top", 0) or 0) + parent_offset[1]
            width = float(getattr(shp, "width", 0) or 0)
            height = float(getattr(shp, "height", 0) or 0)

            if shp.shape_type == MSO_SHAPE_TYPE.GROUP:
                group_children = list(getattr(shp, "shapes", []))
                sub_items = cls._flatten_shapes(
                    group_children,
                    slide_w,
                    slide_h,
                    parent_offset=(parent_offset[0], parent_offset[1]),
                )
                # Mark group text shapes as diagram nodes if group has >= 2 shapes
                is_diag_group = len(sub_items) >= 2
                for sub_shp, sub_coords, _ in sub_items:
                    flattened.append((sub_shp, sub_coords, is_diag_group))
            else:
                coords = cls._emu_box_to_pct(abs_left, abs_top, width, height, slide_w, slide_h)
                flattened.append((shp, coords, False))
        return flattened

    @classmethod
    def extract_presentation(
        cls,
        file_path: str,
        document_id: str,
        original_filename: str,
        enable_multimodal: bool = True,
    ) -> Dict[str, Any]:
        """
        Parse a .pptx presentation into rich slide objects, typed elements with bounding coordinates,
        embedded visual assets, OCR / multimodal annotations, speaker notes, and slide-scoped
        retrieval page records.
        """
        if not os.path.exists(file_path):
            raise ValidationException(f"Presentation file not found at {file_path}")

        caps = cls.get_multimodal_capabilities()
        ext = os.path.splitext(original_filename)[1].lower().lstrip(".")
        asset_dir = os.path.join(cls.ASSETS_ROOT, str(document_id))
        os.makedirs(asset_dir, exist_ok=True)

        temp_dir_ctx = None
        effective_pptx_path = file_path
        if ext == "ppt":
            temp_dir_ctx = tempfile.TemporaryDirectory()
            effective_pptx_path = cls.convert_legacy_ppt_to_pptx(file_path, temp_dir_ctx.name)

        try:
            prs = Presentation(effective_pptx_path)
            if len(prs.slides) == 0:
                raise ValidationException("The uploaded presentation contains 0 slides.")

            slide_w_emu = float(prs.slide_width or 9144000)
            slide_h_emu = float(prs.slide_height or 5143500)
            slide_w_pt = round(slide_w_emu / 12700.0, 2)
            slide_h_pt = round(slide_h_emu / 12700.0, 2)

            rendered_slides: Dict[int, str] = {}
            if enable_multimodal and caps["libreoffice_available"]:
                rendered_slides = cls._render_slides_with_libreoffice(effective_pptx_path, asset_dir)

            slides_data: List[Dict[str, Any]] = []
            rag_pages: List[Dict[str, Any]] = []
            page_counter = 1  # Used sequentially for chunking; chunk metadata ALWAYS records slide_number

            for slide_idx, slide in enumerate(prs.slides, start=1):
                slide_key = f"slide-{getattr(slide, 'slide_id', slide_idx)}"
                layout_name = None
                try:
                    layout_name = slide.slide_layout.name
                except Exception:
                    layout_name = None

                # Determine slide title accurately
                slide_title = ""
                try:
                    if slide.shapes.title and slide.shapes.title.has_text_frame:
                        slide_title = " ".join(slide.shapes.title.text_frame.text.split()).strip()
                except Exception:
                    slide_title = ""

                flat_shapes = cls._flatten_shapes(slide.shapes, slide_w_emu, slide_h_emu)
                elements: List[Dict[str, Any]] = []
                slide_ocr_parts: List[str] = []
                slide_vision_parts: List[str] = []
                has_images = False
                has_charts = False
                has_tables = False
                has_diagrams = False
                has_vision_errors = False

                text_blocks_for_composite: List[str] = []
                primary_text_coords: Optional[Dict[str, float]] = None
                composite_element_ids: List[str] = []

                title_shape_id = getattr(slide.shapes.title, "shape_id", None) if slide.shapes.title else None

                for el_idx, (shp, coords, from_diag_group) in enumerate(flat_shapes):
                    el_key = f"s{slide_idx}-el{el_idx + 1}"
                    shp_name = getattr(shp, "name", f"Shape {el_idx + 1}")
                    el_type = "text_block"
                    text_content = ""
                    structured: Dict[str, Any] = {}
                    asset_path: Optional[str] = None

                    # 1. Table
                    if getattr(shp, "has_table", False):
                        has_tables = True
                        el_type = "table"
                        tbl = shp.table
                        raw_rows: List[List[str]] = []
                        for r in tbl.rows:
                            raw_rows.append([" ".join(cell.text.split()).strip() for cell in r.cells])

                        headers = raw_rows[0] if raw_rows else []
                        # Deduplicate empty headers cleanly
                        clean_headers = [h or f"Column {i + 1}" for i, h in enumerate(headers)]
                        data_rows: List[Dict[str, Any]] = []
                        for row_vals in raw_rows[1:]:
                            row_dict = {
                                clean_headers[c_i]: (row_vals[c_i] if c_i < len(row_vals) else "")
                                for c_i in range(len(clean_headers))
                            }
                            data_rows.append(row_dict)

                        lines = [
                            f"[Slide {slide_idx}: {slide_title or f'Slide {slide_idx}'} | Table Element {el_key}]",
                            f"Headers: {', '.join(clean_headers)}",
                            "Records:",
                        ]
                        for r_i, r_dict in enumerate(data_rows, start=1):
                            row_line = " | ".join(f"{k}: {v}" for k, v in r_dict.items() if str(v).strip())
                            if row_line:
                                lines.append(f"Row {r_i}: {row_line}")
                        text_content = "\n".join(lines)
                        structured = {"headers": clean_headers, "rows": data_rows}

                        elements.append({
                            "element_index": len(elements),
                            "element_key": el_key,
                            "element_type": el_type,
                            "shape_name": shp_name,
                            "text_content": text_content,
                            "structured_json": structured,
                            "coords": coords,
                            "z_order": el_idx,
                            "asset_path": None,
                        })

                        rag_pages.append({
                            "page_number": slide_idx,
                            "slide_number": slide_idx,
                            "slide_key": slide_key,
                            "slide_title": slide_title or f"Slide {slide_idx}",
                            "element_id": el_key,
                            "element_type": "table",
                            "element_ids": [el_key],
                            "coordinates": coords,
                            "is_slide": True,
                            "text": text_content,
                            "source_type": ext or "pptx",
                            "sheet_name": None,
                            "heading": f"Slide {slide_idx}: {slide_title}" if slide_title else f"Slide {slide_idx} Table",
                            "is_table": True,
                            "headers": clean_headers,
                            "rows": data_rows,
                            "stats": None,
                        })
                        page_counter += 1
                        continue

                    # 2. Chart
                    if getattr(shp, "has_chart", False):
                        has_charts = True
                        el_type = "chart"
                        chart_meta = cls._extract_chart_metadata(shp)
                        text_content = (
                            f"[Slide {slide_idx}: {slide_title or f'Slide {slide_idx}'} | Chart Element {el_key}]\n"
                            + chart_meta["summary_text"]
                        )
                        structured = chart_meta
                        elements.append({
                            "element_index": len(elements),
                            "element_key": el_key,
                            "element_type": el_type,
                            "shape_name": shp_name,
                            "text_content": text_content,
                            "structured_json": structured,
                            "coords": coords,
                            "z_order": el_idx,
                            "asset_path": None,
                        })
                        rag_pages.append({
                            "page_number": slide_idx,
                            "slide_number": slide_idx,
                            "slide_key": slide_key,
                            "slide_title": slide_title or f"Slide {slide_idx}",
                            "element_id": el_key,
                            "element_type": "chart",
                            "element_ids": [el_key],
                            "coordinates": coords,
                            "is_slide": True,
                            "text": text_content,
                            "source_type": ext or "pptx",
                            "sheet_name": None,
                            "heading": f"Slide {slide_idx} Chart: {chart_meta.get('chart_title') or shp_name}",
                            "is_table": False,
                            "headers": None,
                            "rows": None,
                            "stats": None,
                        })
                        page_counter += 1
                        continue

                    # 3. Embedded Image / Picture
                    has_picture = False
                    if shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
                        has_picture = True
                    else:
                        try:
                            has_picture = bool(getattr(shp, "image", None) is not None)
                        except Exception:
                            has_picture = False
                    if has_picture:
                        has_images = True
                        el_type = "image"
                        try:
                            img_obj = shp.image
                            img_ext = (img_obj.ext or "png").lower()
                            out_img_name = f"s{slide_idx}_el{el_idx + 1}.{img_ext}"
                            asset_path = os.path.join(asset_dir, out_img_name)
                            with open(asset_path, "wb") as f_img:
                                f_img.write(img_obj.blob)
                            img_size = getattr(img_obj, "size", None)
                            structured["image_filename"] = out_img_name
                            if img_size:
                                structured["pixel_size"] = {"width": img_size[0], "height": img_size[1]}
                        except Exception as img_err:
                            logger.debug(f"Could not save embedded image {el_key}: {img_err}")

                        ocr_out = ""
                        vision_res: Dict[str, Any] = {"ok": False, "text": "", "model": None, "error": None}
                        if enable_multimodal and asset_path:
                            ocr_out = cls._run_tesseract_ocr(asset_path)
                            vision_res = cls._run_gemini_vision(asset_path, slide_title or f"Slide {slide_idx}", slide_idx)
                        vision_out = vision_res.get("text", "") if vision_res.get("ok") else ""
                        if ocr_out:
                            slide_ocr_parts.append(ocr_out)
                        if vision_out:
                            slide_vision_parts.append(vision_out)

                        structured["ocr_text"] = ocr_out or None
                        structured["vision_caption"] = vision_out or None
                        structured["vision_model"] = vision_res.get("model")
                        if not vision_res.get("ok") and answer_generator.is_gemini_configured():
                            structured["vision_error"] = vision_res.get("error")
                            has_vision_errors = True
                        structured["visual_analysis_status"] = (
                            "vision_analyzed" if vision_out else (
                                "vision_error" if (not vision_res.get("ok") and answer_generator.is_gemini_configured()) else (
                                    "ocr_only" if ocr_out else "visual_unconfigured_no_ocr_or_vision"
                                )
                            )
                        )

                        parts = [f"[Slide {slide_idx}: {slide_title or f'Slide {slide_idx}'} | Image Element {el_key} ({shp_name})]"]
                        if ocr_out:
                            parts.append(f"OCR Image Text: {ocr_out}")
                        if vision_out:
                            parts.append(f"Visual Analysis: {vision_out}")
                        text_content = "\n".join(parts)

                        elements.append({
                            "element_index": len(elements),
                            "element_key": el_key,
                            "element_type": el_type,
                            "shape_name": shp_name,
                            "text_content": text_content if (ocr_out or vision_out) else f"Embedded Image: {shp_name}",
                            "structured_json": structured,
                            "coords": coords,
                            "z_order": el_idx,
                            "asset_path": asset_path,
                        })
                        if ocr_out or vision_out:
                            rag_pages.append({
                                "page_number": slide_idx,
                                "slide_number": slide_idx,
                                "slide_key": slide_key,
                                "slide_title": slide_title or f"Slide {slide_idx}",
                                "element_id": el_key,
                                "element_type": "image",
                                "element_ids": [el_key],
                                "coordinates": coords,
                                "is_slide": True,
                                "text": text_content,
                                "source_type": ext or "pptx",
                                "sheet_name": None,
                                "heading": f"Slide {slide_idx} Visual Element",
                                "is_table": False,
                                "headers": None,
                                "rows": None,
                                "stats": None,
                            })
                            page_counter += 1
                        continue

                    # 4. SmartArt / GraphicFrame Diagram XML
                    if shp.shape_type == MSO_SHAPE_TYPE.IGX_GRAPHIC or (
                        not getattr(shp, "has_text_frame", False)
                        and not getattr(shp, "has_table", False)
                        and not getattr(shp, "has_chart", False)
                    ):
                        xml_texts = cls._extract_smartart_or_xml_text(shp)
                        is_connector = shp.shape_type in (
                            MSO_SHAPE_TYPE.LINE,
                            getattr(MSO_SHAPE_TYPE, "CONNECTOR", MSO_SHAPE_TYPE.LINE),
                        )
                        if xml_texts or is_connector or from_diag_group:
                            has_diagrams = True
                            el_type = "diagram"
                            text_content = " -> ".join(xml_texts) if xml_texts else f"Diagram Connector ({shp_name})"
                            structured = {"diagram_nodes": xml_texts, "is_connector": is_connector}
                            elements.append({
                                "element_index": len(elements),
                                "element_key": el_key,
                                "element_type": el_type,
                                "shape_name": shp_name,
                                "text_content": text_content,
                                "structured_json": structured,
                                "coords": coords,
                                "z_order": el_idx,
                                "asset_path": None,
                            })
                            if xml_texts:
                                diag_block = (
                                    f"[Slide {slide_idx}: {slide_title or f'Slide {slide_idx}'} | Diagram Element {el_key}]\n"
                                    f"Diagram Sequence / Nodes: {text_content}"
                                )
                                text_blocks_for_composite.append(diag_block)
                                composite_element_ids.append(el_key)
                                if primary_text_coords is None:
                                    primary_text_coords = coords
                        continue

                    # 5. Text Frame (Title, Bullet List, Diagram Shape Node, Text Block)
                    if getattr(shp, "has_text_frame", False):
                        paras = []
                        bullet_items = []
                        has_bullets = False
                        for p in shp.text_frame.paragraphs:
                            p_txt = " ".join(p.text.split()).strip()
                            if not p_txt:
                                continue
                            lvl = int(getattr(p, "level", 0) or 0)
                            xml_str = ""
                            try:
                                xml_str = ET.tostring(p._p, encoding="unicode")
                            except Exception:
                                xml_str = ""
                            is_bullet = (lvl > 0) or ("buChar" in xml_str) or ("buAutoNum" in xml_str)
                            if is_bullet:
                                has_bullets = True
                            prefix = ("  " * lvl + "• ") if is_bullet else ""
                            paras.append(prefix + p_txt)
                            bullet_items.append({"level": lvl, "text": p_txt, "is_bullet": is_bullet})

                        joined_txt = "\n".join(paras).strip()
                        if not joined_txt:
                            continue

                        is_title_shape = (title_shape_id is not None and getattr(shp, "shape_id", None) == title_shape_id)
                        if not slide_title and (is_title_shape or (coords["y_pct"] < 25.0 and len(joined_txt) < 140)):
                            slide_title = " ".join(joined_txt.splitlines()[0].split()).strip()
                            is_title_shape = True

                        try:
                            auto_type = str(shp.auto_shape_type) if shp.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE else ""
                        except Exception:
                            auto_type = ""
                        shape_hint = f"{shp_name} {auto_type}".lower()
                        if from_diag_group or any(tok in shape_hint for tok in ("arrow", "flowchart", "process", "chevron", "connector")):
                            has_diagrams = True
                            el_type = "diagram"
                        elif is_title_shape:
                            el_type = "title"
                        elif has_bullets or len(bullet_items) >= 2:
                            el_type = "bullet_list"
                        else:
                            el_type = "text_block"

                        structured = {"bullets": bullet_items} if el_type == "bullet_list" else {}
                        elements.append({
                            "element_index": len(elements),
                            "element_key": el_key,
                            "element_type": el_type,
                            "shape_name": shp_name,
                            "text_content": joined_txt,
                            "structured_json": structured,
                            "coords": coords,
                            "z_order": el_idx,
                            "asset_path": None,
                        })

                        text_blocks_for_composite.append(joined_txt)
                        composite_element_ids.append(el_key)
                        if primary_text_coords is None and not is_title_shape:
                            primary_text_coords = coords

                if not slide_title:
                    slide_title = f"Slide {slide_idx}"

                # Link ordered flowchart/diagram shapes into a sequential diagram flow for the Slide Knowledge Graph
                diagram_elements = [
                    e for e in elements
                    if e.get("element_type") == "diagram" and (e.get("text_content") or "").strip()
                ]
                if len(diagram_elements) >= 2:
                    ordered_diag = sorted(
                        diagram_elements,
                        key=lambda el: (int(el["coords"]["y_pct"] // 15), el["coords"]["x_pct"]),
                    )
                    flow_labels = [
                        " ".join((el["text_content"] or "").split()).strip()
                        for el in ordered_diag
                    ]
                    if ordered_diag[0].get("structured_json") is None:
                        ordered_diag[0]["structured_json"] = {}
                    ordered_diag[0]["structured_json"]["diagram_nodes"] = flow_labels

                if primary_text_coords is None and elements:
                    primary_text_coords = elements[0]["coords"]
                elif primary_text_coords is None:
                    primary_text_coords = {"x_pct": 5.0, "y_pct": 10.0, "w_pct": 90.0, "h_pct": 80.0}

                # Build main textual retrieval record for THIS slide alone (never merges unrelated slides)
                if text_blocks_for_composite:
                    header_line = f"[Slide {slide_idx}: {slide_title}]"
                    body_lines = []
                    for blk in text_blocks_for_composite:
                        if blk.strip() == slide_title and len(text_blocks_for_composite) > 1:
                            continue
                        body_lines.append(blk)
                    slide_text_block = header_line + ("\n" + "\n".join(body_lines) if body_lines else "")
                    rag_pages.append({
                        "page_number": slide_idx,
                        "slide_number": slide_idx,
                        "slide_key": slide_key,
                        "slide_title": slide_title,
                        "element_id": composite_element_ids[0] if composite_element_ids else f"s{slide_idx}-body",
                        "element_type": "bullet_list" if any(e["element_type"] == "bullet_list" for e in elements) else "text_block",
                        "element_ids": composite_element_ids,
                        "coordinates": primary_text_coords,
                        "is_slide": True,
                        "text": slide_text_block,
                        "source_type": ext or "pptx",
                        "sheet_name": None,
                        "heading": f"Slide {slide_idx}: {slide_title}",
                        "is_table": False,
                        "headers": None,
                        "rows": None,
                        "stats": None,
                    })
                    page_counter += 1

                # 6. Speaker Notes
                speaker_notes = ""
                try:
                    if slide.has_notes_slide and slide.notes_slide and slide.notes_slide.notes_text_frame:
                        speaker_notes = slide.notes_slide.notes_text_frame.text.strip()
                except Exception:
                    speaker_notes = ""

                if speaker_notes:
                    notes_el_key = f"s{slide_idx}-notes"
                    notes_coords = {"x_pct": 0.0, "y_pct": 100.0, "w_pct": 100.0, "h_pct": 15.0}
                    elements.append({
                        "element_index": len(elements),
                        "element_key": notes_el_key,
                        "element_type": "speaker_notes",
                        "shape_name": "Speaker Notes",
                        "text_content": speaker_notes,
                        "structured_json": {"is_speaker_notes": True},
                        "coords": notes_coords,
                        "z_order": len(elements),
                        "asset_path": None,
                    })
                    rag_pages.append({
                        "page_number": slide_idx,
                        "slide_number": slide_idx,
                        "slide_key": slide_key,
                        "slide_title": slide_title,
                        "element_id": notes_el_key,
                        "element_type": "speaker_notes",
                        "element_ids": [notes_el_key],
                        "coordinates": notes_coords,
                        "is_slide": True,
                        "text": f"[Slide {slide_idx}: {slide_title} | Speaker Notes]\n{speaker_notes}",
                        "source_type": ext or "pptx",
                        "sheet_name": None,
                        "heading": f"Slide {slide_idx} Speaker Notes",
                        "is_table": False,
                        "headers": None,
                        "rows": None,
                        "stats": None,
                    })
                    page_counter += 1

                # Full-slide Vision pass if LibreOffice rendered the slide and Gemini is configured
                rendered_path = rendered_slides.get(slide_idx)
                if enable_multimodal and rendered_path and caps["multimodal_vision_available"]:
                    full_vision_res = cls._run_gemini_vision(rendered_path, slide_title, slide_idx)
                    if full_vision_res.get("ok") and full_vision_res.get("text"):
                        full_vision_txt = full_vision_res["text"]
                        slide_vision_parts.append(full_vision_txt)
                        rag_pages.append({
                            "page_number": slide_idx,
                            "slide_number": slide_idx,
                            "slide_key": slide_key,
                            "slide_title": slide_title,
                            "element_id": f"s{slide_idx}-render",
                            "element_type": "image",
                            "element_ids": [f"s{slide_idx}-render"],
                            "coordinates": {"x_pct": 0.0, "y_pct": 0.0, "w_pct": 100.0, "h_pct": 100.0},
                            "is_slide": True,
                            "text": f"[Slide {slide_idx}: {slide_title} | Full Rendered Slide Vision]\n{full_vision_txt}",
                            "source_type": ext or "pptx",
                            "sheet_name": None,
                            "heading": f"Slide {slide_idx} Visual Overview",
                            "is_table": False,
                            "headers": None,
                            "rows": None,
                            "stats": None,
                        })
                        page_counter += 1
                    elif not full_vision_res.get("ok"):
                        has_vision_errors = True

                vision_combined = "\n".join(dict.fromkeys(slide_vision_parts)).strip()
                ocr_combined = "\n".join(dict.fromkeys(slide_ocr_parts)).strip()

                if vision_combined:
                    mm_status = "vision_analyzed"
                elif has_vision_errors:
                    mm_status = "vision_error_structural_fallback"
                elif ocr_combined:
                    mm_status = "ocr_and_structural"
                elif has_images or has_charts or has_diagrams:
                    mm_status = "structural_extracted_vision_unconfigured"
                else:
                    mm_status = "structural_text_only"

                slide_summary_seed = " ".join(text_blocks_for_composite)[:240].replace("\n", " ").strip()
                slides_data.append({
                    "slide_number": slide_idx,
                    "slide_key": slide_key,
                    "title": slide_title,
                    "layout_name": layout_name,
                    "slide_width_pt": slide_w_pt,
                    "slide_height_pt": slide_h_pt,
                    "speaker_notes": speaker_notes or None,
                    "rendered_image_path": rendered_path,
                    "summary": slide_summary_seed or f"Slide {slide_idx}: {slide_title}",
                    "element_count": len(elements),
                    "has_images": has_images,
                    "has_charts": has_charts,
                    "has_tables": has_tables,
                    "has_diagrams": has_diagrams,
                    "multimodal_status": mm_status,
                    "visual_caption": vision_combined or None,
                    "ocr_text": ocr_combined or None,
                    "elements": elements,
                })

            if not rag_pages:
                # Guarantee at least a metadata stub page if slides only had non-OCR pictures
                for s in slides_data:
                    rag_pages.append({
                        "page_number": s["slide_number"],
                        "slide_number": s["slide_number"],
                        "slide_key": s["slide_key"],
                        "slide_title": s["title"],
                        "element_id": f"s{s['slide_number']}-stub",
                        "element_type": "title",
                        "element_ids": [el["element_key"] for el in s["elements"]],
                        "coordinates": {"x_pct": 5.0, "y_pct": 10.0, "w_pct": 90.0, "h_pct": 25.0},
                        "is_slide": True,
                        "text": f"[Slide {s['slide_number']}: {s['title']}]",
                        "source_type": ext or "pptx",
                        "sheet_name": None,
                        "heading": s["title"],
                        "is_table": False,
                        "headers": None,
                        "rows": None,
                        "stats": None,
                    })

            logger.info(
                f"Extracted {len(slides_data)} slides ({len(rag_pages)} slide-scoped segments) "
                f"from {original_filename}"
            )
            return {
                "slides": slides_data,
                "rag_pages": rag_pages,
                "total_slides": len(slides_data),
                "capabilities": caps,
            }
        except ValidationException:
            raise
        except Exception as e:
            logger.exception(f"Failed extracting presentation {file_path}: {e}")
            raise ValidationException(f"Failed to parse PowerPoint presentation: {str(e)}")
        finally:
            if temp_dir_ctx is not None:
                temp_dir_ctx.cleanup()


ppt_service = PPTService()

