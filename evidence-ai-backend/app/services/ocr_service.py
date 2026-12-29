import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import pymupdf as fitz

from app.core.config import settings
from app.core.logging import logger


class OCRService:
    """
    Production-grade local OCR pipeline powered by Tesseract 5.4 + OpenCV + PyMuPDF.

    Supports English (`eng`), Hindi Devanagari (`hin`), and mixed Hindi-English (`eng+hin`)
    scanned or image-only PDF pages with:
    - Memory-efficient page-by-page rendering (never holds full rendered PDF in RAM).
    - Safe subprocess execution (`shell=False`, explicit timeout, isolated temp directory).
    - OpenCV preprocessing: empty-page detection, adaptive contrast cleanup, and deskew.
    - OSD orientation correction (90/180/270 deg) when `osd.traineddata` is present.
    - Single-pass TSV parsing returning both normalized text and real mean word confidence.
    """

    def __init__(self) -> None:
        self._tesseract_path: Optional[str] = None
        self._tesseract_checked: bool = False
        self._default_tessdata_dir: Optional[str] = None

    def _locate_tesseract(self) -> Optional[str]:
        if self._tesseract_checked:
            return self._tesseract_path

        self._tesseract_checked = True
        found = shutil.which("tesseract")
        if found:
            self._tesseract_path = found
        else:
            candidates = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Tesseract-OCR", "tesseract.exe"),
                "/usr/bin/tesseract",
                "/usr/local/bin/tesseract",
            ]
            for cand in candidates:
                if cand and os.path.isfile(cand):
                    self._tesseract_path = cand
                    break

        if self._tesseract_path:
            exe_dir = os.path.dirname(self._tesseract_path)
            sys_td = os.path.join(exe_dir, "tessdata")
            if os.path.isdir(sys_td):
                self._default_tessdata_dir = sys_td
        return self._tesseract_path

    def _resolve_tessdata_and_langs(self, requested_langs: Optional[str] = None) -> Tuple[Optional[str], str, List[str]]:
        """Select tessdata directory (preferring repo `storage/tessdata` for eng/hin) and validated language string."""
        req_str = (requested_langs or getattr(settings, "OCR_LANGUAGES", "eng+hin")).strip()
        req_parts = [p.strip() for p in re.split(r"[+,\s]+", req_str) if re.fullmatch(r"[a-zA-Z_]{2,12}", p.strip())]
        if not req_parts:
            req_parts = ["eng"]

        configured_td = getattr(settings, "OCR_TESSDATA_DIR", "storage/tessdata")
        abs_configured_td = os.path.abspath(configured_td)
        search_dirs = [abs_configured_td]
        if self._default_tessdata_dir and self._default_tessdata_dir not in search_dirs:
            search_dirs.append(self._default_tessdata_dir)

        for td in search_dirs:
            if not os.path.isdir(td):
                continue
            present = [lang for lang in req_parts if os.path.isfile(os.path.join(td, f"{lang}.traineddata"))]
            if present:
                return td, "+".join(present), present

        return self._default_tessdata_dir, "eng", ["eng"] if self._default_tessdata_dir else []

    def get_capabilities(self) -> Dict[str, Any]:
        exe = self._locate_tesseract()
        td, lang_str, present = self._resolve_tessdata_and_langs()
        osd_available = False
        for d in filter(None, [td, self._default_tessdata_dir]):
            if os.path.isfile(os.path.join(d, "osd.traineddata")):
                osd_available = True
                break
        version = None
        if exe:
            try:
                proc = subprocess.run(
                    [exe, "--version"],
                    shell=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                first_line = (proc.stdout or proc.stderr or "").splitlines()
                version = first_line[0].strip() if first_line else None
            except Exception:
                pass
        return {
            "enabled": bool(getattr(settings, "OCR_ENABLED", True)),
            "available": bool(exe and present),
            "engine": "tesseract" if exe else "unavailable",
            "binary_found": bool(exe),
            "version": version,
            "tessdata_dir": td,
            "languages_configured": getattr(settings, "OCR_LANGUAGES", "eng+hin"),
            "languages_available": present,
            "effective_languages": lang_str if present else None,
            "dpi": int(getattr(settings, "OCR_DPI", 200)),
            "osd_rotation_available": osd_available,
            "deskew_enabled": bool(getattr(settings, "OCR_DESKEW_ENABLED", True)),
        }

    @staticmethod
    def _is_blank_page(gray: np.ndarray) -> bool:
        """Detect nearly blank/white/solid pages to skip wasted OCR time."""
        if gray is None or gray.size == 0:
            return True
        std = float(np.std(gray))
        if std < 5.0:
            return True
        dark_ratio = float(np.mean(gray < 200))
        return dark_ratio < 0.0015 and std < 10.0

    @staticmethod
    def _deskew_image(gray: np.ndarray) -> Tuple[np.ndarray, float]:
        """Estimate and correct mild page skew (0.5° to 12°) using foreground pixel geometry."""
        try:
            _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            # Dilate horizontally to form text line blobs for reliable angle estimation
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
            dilated = cv2.dilate(thresh, kernel, iterations=1)
            coords = np.column_stack(np.where(dilated > 0))
            if coords.shape[0] < 500:
                return gray, 0.0
            # Subsample for speed on large images
            if coords.shape[0] > 50000:
                step = coords.shape[0] // 25000
                coords = coords[::step]
            rect = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))
            angle = rect[-1]
            if angle < -45:
                angle = 90 + angle
            elif angle > 45:
                angle = angle - 90
            if 0.6 <= abs(angle) <= 12.0:
                h, w = gray.shape[:2]
                center = (w // 2, h // 2)
                rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
                rotated = cv2.warpAffine(
                    gray,
                    rot_mat,
                    (w, h),
                    flags=cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=255,
                )
                return rotated, round(float(angle), 2)
        except Exception as e:
            logger.debug(f"Deskew skipped: {e}")
        return gray, 0.0

    @staticmethod
    def _preprocess_gray(gray: np.ndarray, do_deskew: bool = True) -> Tuple[np.ndarray, float]:
        """Apply lightweight contrast enhancement, denoising on noisy scans, and optional deskew."""
        if gray is None or gray.size == 0:
            return gray, 0.0

        work = gray
        # Boost faint/low-contrast scans softly
        p5, p95 = np.percentile(work, (5, 95))
        if (p95 - p5) < 140 and (p95 - p5) > 10:
            work = cv2.normalize(work, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX)

        skew_angle = 0.0
        if do_deskew:
            work, skew_angle = OCRService._deskew_image(work)

        # Light bilateral/Gaussian cleanup only if image variance suggests compression noise
        lap_var = float(cv2.Laplacian(work, cv2.CV_64F).var())
        if lap_var > 2500:
            work = cv2.GaussianBlur(work, (3, 3), 0)

        return work, skew_angle

    def _detect_and_fix_rotation(self, exe: str, img_path: str, gray: np.ndarray) -> Tuple[np.ndarray, int]:
        """Detect 90/180/270 degree page rotation via Tesseract OSD when `osd.traineddata` exists."""
        osd_dir = None
        for d in filter(None, [os.path.abspath(getattr(settings, "OCR_TESSDATA_DIR", "storage/tessdata")), self._default_tessdata_dir]):
            if os.path.isfile(os.path.join(d, "osd.traineddata")):
                osd_dir = d
                break
        if not osd_dir:
            return gray, 0

        try:
            proc = subprocess.run(
                [exe, img_path, "stdout", "--tessdata-dir", osd_dir, "--psm", "0"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            out = proc.stdout or ""
            m_rot = re.search(r"Rotate:\s*(\d+)", out)
            m_conf = re.search(r"Orientation confidence:\s*(\d+(?:\.\d+)?)", out)
            rot = int(m_rot.group(1)) if m_rot else 0
            conf = float(m_conf.group(1)) if m_conf else 0.0
            if conf >= 3.0 and rot in (90, 180, 270):
                if rot == 90:
                    return cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE), 90
                if rot == 180:
                    return cv2.rotate(gray, cv2.ROTATE_180), 180
                if rot == 270:
                    return cv2.rotate(gray, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
        except Exception as e:
            logger.debug(f"OSD rotation check skipped: {e}")
        return gray, 0

    @staticmethod
    def _parse_tesseract_tsv(tsv_output: str) -> Tuple[str, Optional[float], int]:
        """Reconstruct paragraph/line structure and compute real mean word confidence from Tesseract TSV."""
        lines_map: Dict[Tuple[int, int, int, int], List[str]] = {}
        confs: List[float] = []
        word_count = 0

        for idx, raw_line in enumerate((tsv_output or "").splitlines()):
            if idx == 0:
                continue
            parts = raw_line.split("\t")
            if len(parts) < 12:
                continue
            try:
                level = int(parts[0])
                if level != 5:
                    continue
                block = int(parts[2])
                par = int(parts[3])
                line_num = int(parts[4])
                conf = float(parts[10])
                word = parts[11].strip()
            except ValueError:
                continue
            if not word:
                continue
            word_count += 1
            if conf >= 0:
                confs.append(conf)
            key = (block, par, line_num, 0)
            lines_map.setdefault(key, []).append(word)

        if not lines_map:
            return "", None, 0

        out_blocks: List[str] = []
        prev_par: Optional[Tuple[int, int]] = None
        for (block, par, line_num, _), words in sorted(lines_map.items()):
            line_txt = " ".join(words).strip()
            if not line_txt:
                continue
            cur_par = (block, par)
            if prev_par is not None and cur_par != prev_par:
                out_blocks.append("")
            out_blocks.append(line_txt)
            prev_par = cur_par

        text = "\n".join(out_blocks).strip()
        # Clean stray hyphen line wraps without touching Devanagari/numbers
        text = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", text)
        avg_conf = round(sum(confs) / len(confs), 2) if confs else None
        return text, avg_conf, word_count

    def ocr_image_array(
        self,
        gray_img: np.ndarray,
        page_number: int = 1,
        languages: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run OCR over one grayscale numpy image safely with preprocessing and confidence tracking."""
        t0 = time.perf_counter()
        if not getattr(settings, "OCR_ENABLED", True):
            return {
                "text": "",
                "confidence": None,
                "word_count": 0,
                "blank": False,
                "rotation_deg": 0,
                "skew_deg": 0.0,
                "engine": "disabled",
                "languages": None,
                "duration_ms": 0,
                "error": "OCR is disabled via configuration (OCR_ENABLED=false).",
            }

        exe = self._locate_tesseract()
        td, lang_str, present = self._resolve_tessdata_and_langs(languages)
        if not exe or not present:
            return {
                "text": "",
                "confidence": None,
                "word_count": 0,
                "blank": False,
                "rotation_deg": 0,
                "skew_deg": 0.0,
                "engine": "unavailable",
                "languages": None,
                "duration_ms": 0,
                "error": "Tesseract OCR binary or traineddata files are not available.",
            }

        if self._is_blank_page(gray_img):
            return {
                "text": "",
                "confidence": None,
                "word_count": 0,
                "blank": True,
                "rotation_deg": 0,
                "skew_deg": 0.0,
                "engine": "tesseract",
                "languages": lang_str,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "error": None,
            }

        processed, skew_deg = self._preprocess_gray(
            gray_img, do_deskew=bool(getattr(settings, "OCR_DESKEW_ENABLED", True))
        )
        rotation_deg = 0
        timeout_sec = int(getattr(settings, "OCR_PAGE_TIMEOUT_SECONDS", 45))

        with tempfile.TemporaryDirectory(prefix="evai_ocr_") as tmp_dir:
            img_path = os.path.join(tmp_dir, f"page_{page_number}.png")
            cv2.imwrite(img_path, processed)

            if getattr(settings, "OCR_OSD_ROTATION_ENABLED", True):
                rotated, rot_deg = self._detect_and_fix_rotation(exe, img_path, processed)
                if rot_deg:
                    rotation_deg = rot_deg
                    cv2.imwrite(img_path, rotated)

            out_base = os.path.join(tmp_dir, "ocr_out")
            tsv_path = f"{out_base}.tsv"
            cmd = [
                exe,
                img_path,
                out_base,
                "--tessdata-dir",
                td,
                "-l",
                lang_str,
                "--oem",
                "1",
                "--psm",
                "3",
                "-c",
                "tessedit_create_txt=0",
                "-c",
                "tessedit_create_tsv=1",
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    shell=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_sec,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return {
                    "text": "",
                    "confidence": None,
                    "word_count": 0,
                    "blank": False,
                    "rotation_deg": rotation_deg,
                    "skew_deg": skew_deg,
                    "engine": "tesseract",
                    "languages": lang_str,
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "error": f"OCR timed out on page {page_number} after {timeout_sec}s.",
                }
            except Exception as e:
                return {
                    "text": "",
                    "confidence": None,
                    "word_count": 0,
                    "blank": False,
                    "rotation_deg": rotation_deg,
                    "skew_deg": skew_deg,
                    "engine": "tesseract",
                    "languages": lang_str,
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "error": f"OCR subprocess error on page {page_number}: {str(e)[:160]}",
                }

            if proc.returncode != 0:
                err_msg = (proc.stderr or "").strip()[:200] or f"Exit code {proc.returncode}"
                return {
                    "text": "",
                    "confidence": None,
                    "word_count": 0,
                    "blank": False,
                    "rotation_deg": rotation_deg,
                    "skew_deg": skew_deg,
                    "engine": "tesseract",
                    "languages": lang_str,
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                    "error": f"OCR failed on page {page_number}: {err_msg}",
                }

            tsv_content = ""
            if os.path.isfile(tsv_path):
                with open(tsv_path, "r", encoding="utf-8", errors="replace") as tf:
                    tsv_content = tf.read()
            text, avg_conf, wc = self._parse_tesseract_tsv(tsv_content)
        return {
            "text": text,
            "confidence": avg_conf,
            "word_count": wc,
            "blank": wc == 0,
            "rotation_deg": rotation_deg,
            "skew_deg": skew_deg,
            "engine": "tesseract",
            "languages": lang_str,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "error": None,
        }

    def ocr_pdf_page(
        self,
        page: fitz.Page,
        page_number: int,
        dpi: Optional[int] = None,
        languages: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Render a single PyMuPDF page to bounded grayscale pixels and execute OCR."""
        target_dpi = int(dpi or getattr(settings, "OCR_DPI", 200))
        max_side = int(getattr(settings, "OCR_MAX_IMAGE_SIDE_PX", 3200))

        rect = page.rect
        w_pt = max(float(rect.width), 1.0)
        h_pt = max(float(rect.height), 1.0)
        scale = target_dpi / 72.0
        # Cap rendered pixel dimension to protect RAM on oversized scans
        max_px = max(w_pt * scale, h_pt * scale)
        if max_px > max_side:
            scale = max_side / max(w_pt, h_pt)

        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY, alpha=False)
        gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape((pix.height, pix.width)).copy()
        del pix
        return self.ocr_image_array(gray, page_number=page_number, languages=languages)


ocr_service = OCRService()

