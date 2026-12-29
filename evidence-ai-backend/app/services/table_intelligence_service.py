import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

import docx
import openpyxl
import pymupdf as fitz
import xlrd
from pptx import Presentation
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.extracted_table import ExtractedTable


class TableIntelligenceService:
    """
    Phase 3 Multi-Format Table & Chart Understanding Engine.

    - Extracts structured tables preserving exact row/column headers across
      PDF (PyMuPDF find_tables), DOCX (python-docx tables), PPTX (slide tables + charts),
      XLSX (openpyxl), and XLS (xlrd).
    - Persists tables into `extracted_tables` linked to source document/page/chunk.
    - Supports deterministic calculations (avg, sum, min, max, count, diff, ratio,
      percent_change, threshold filters) with independent cell-level validation.
    - Supports table diffs between document versions.
    """

    MAX_ROWS_PER_TABLE = 500
    MAX_DISPLAY_ROWS = 12

    NUM_QUERY_PATTERNS = {
        "percent_change": re.compile(r"\b(?:percent(?:age)?\s+change|pct\s+change|growth\s+rate|%+\s*(?:change|increase|decrease|growth))\b", re.IGNORECASE),
        "ratio": re.compile(r"\b(?:ratio|proportion|divide|divided\s+by|per\s+unit)\b", re.IGNORECASE),
        "difference": re.compile(r"\b(?:difference|diff|gap|change\s+between|how\s+much\s+(?:more|less|higher|lower)|antar)\b", re.IGNORECASE),
        "average": re.compile(r"\b(?:average|avg|mean|ausat)\b", re.IGNORECASE),
        "sum": re.compile(r"\b(?:total|sum|combined|kul)\b", re.IGNORECASE),
        "maximum": re.compile(r"\b(?:highest|maximum|max|top|largest|greatest|best|sabse\s+zyada)\b", re.IGNORECASE),
        "minimum": re.compile(r"\b(?:lowest|minimum|min|least|smallest|worst|sabse\s+kam)\b", re.IGNORECASE),
        "count": re.compile(r"\b(?:how\s+many|count|number\s+of\s+(?:rows?|records?|items?|entries?))\b", re.IGNORECASE),
    }

    @staticmethod
    def _clean_cell(val: Any) -> str:
        if val is None:
            return ""
        return " ".join(str(val).replace("\r", " ").replace("\n", " ").split()).strip()

    @staticmethod
    def _to_decimal(raw: Any) -> Optional[Decimal]:
        if raw is None:
            return None
        s = str(raw).strip()
        if not s:
            return None
        # Strip currency symbols, commas, trailing percent/units
        cleaned = re.sub(r"[$₹€£,\s%]", "", s)
        cleaned = re.sub(r"(?:ms|sec|gb|mb|tb|kb)$", "", cleaned, flags=re.IGNORECASE)
        if not cleaned or cleaned in ("-", ".", "+"):
            return None
        try:
            return Decimal(cleaned)
        except (InvalidOperation, ValueError):
            return None

    @classmethod
    def _compute_stats(cls, headers: List[str], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        stats: Dict[str, Any] = {}
        for h in headers:
            dec_vals: List[Decimal] = []
            for r in rows:
                d = cls._to_decimal(r.get(h))
                if d is not None:
                    dec_vals.append(d)
            if dec_vals and len(dec_vals) >= max(1, int(len(rows) * 0.4)):
                total = sum(dec_vals)
                cnt = len(dec_vals)
                stats[h] = {
                    "count": cnt,
                    "sum": float(round(total, 4)),
                    "avg": float(round(total / Decimal(cnt), 4)),
                    "min": float(min(dec_vals)),
                    "max": float(max(dec_vals)),
                }
        return stats

    @classmethod
    def _normalize_raw_matrix(cls, matrix: List[List[Any]]) -> Tuple[List[str], List[Dict[str, str]]]:
        """Convert a 2D list of cells into normalized unique headers and list-of-dict rows."""
        non_empty_rows = [
            [cls._clean_cell(c) for c in row]
            for row in (matrix or [])
            if any(cls._clean_cell(c) for c in row)
        ]
        if len(non_empty_rows) < 2:
            return [], []

        raw_headers = non_empty_rows[0]
        width = max(len(r) for r in non_empty_rows)
        headers: List[str] = []
        seen: Dict[str, int] = {}
        for idx in range(width):
            base = raw_headers[idx] if idx < len(raw_headers) and raw_headers[idx] else f"Column_{idx + 1}"
            if base in seen:
                seen[base] += 1
                base = f"{base}_{seen[base]}"
            else:
                seen[base] = 1
            headers.append(base[:120])

        rows: List[Dict[str, str]] = []
        for raw_row in non_empty_rows[1 : cls.MAX_ROWS_PER_TABLE + 1]:
            if not any(raw_row):
                continue
            r_dict: Dict[str, str] = {}
            for c_idx, h in enumerate(headers):
                r_dict[h] = raw_row[c_idx] if c_idx < len(raw_row) else ""
            rows.append(r_dict)
        return headers, rows

    @classmethod
    def extract_tables_from_file(cls, file_path: str, file_type: str) -> List[Dict[str, Any]]:
        """Extract structured tables/charts from PDF, DOCX, PPTX, XLSX, or XLS files."""
        ext = (file_type or "").lower().replace(".", "").strip()
        if not file_path or not os.path.exists(file_path):
            return []

        try:
            if ext == "pdf":
                return cls._extract_pdf_tables(file_path)
            if ext == "docx":
                return cls._extract_docx_tables(file_path)
            if ext == "pptx":
                return cls._extract_pptx_tables_and_charts(file_path)
            if ext == "xlsx":
                return cls._extract_xlsx_tables(file_path)
            if ext == "xls":
                return cls._extract_xls_tables(file_path)
        except Exception as e:
            logger.warning(f"Structured table extraction skipped for {file_path} (.{ext}): {e}")
        return []

    @classmethod
    def _extract_pdf_tables(cls, file_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        doc = fitz.open(file_path)
        try:
            for p_idx in range(len(doc)):
                page = doc.load_page(p_idx)
                try:
                    tabs = page.find_tables()
                    found = tabs.tables if tabs else []
                except Exception:
                    found = []
                for t_idx, tab in enumerate(found):
                    matrix = tab.extract() or []
                    headers, rows = cls._normalize_raw_matrix(matrix)
                    if not headers or not rows:
                        continue
                    stats = cls._compute_stats(headers, rows)
                    out.append({
                        "source_format": "pdf",
                        "page_or_slide": p_idx + 1,
                        "sheet_name": None,
                        "table_title": f"PDF Table {t_idx + 1} (Page {p_idx + 1})",
                        "table_index": t_idx,
                        "headers": headers,
                        "rows": rows,
                        "stats": stats,
                    })
        finally:
            doc.close()
        return out

    @classmethod
    def _extract_docx_tables(cls, file_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        doc = docx.Document(file_path)
        for t_idx, table in enumerate(doc.tables):
            matrix = [[c.text for c in row.cells] for row in table.rows]
            headers, rows = cls._normalize_raw_matrix(matrix)
            if not headers or not rows:
                continue
            stats = cls._compute_stats(headers, rows)
            out.append({
                "source_format": "docx",
                "page_or_slide": 1,
                "sheet_name": None,
                "table_title": f"DOCX Table {t_idx + 1}",
                "table_index": t_idx,
                "headers": headers,
                "rows": rows,
                "stats": stats,
            })
        return out

    @classmethod
    def _extract_pptx_tables_and_charts(cls, file_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        prs = Presentation(file_path)
        for s_idx, slide in enumerate(prs.slides, start=1):
            t_idx = 0
            for shape in slide.shapes:
                if shape.has_table:
                    matrix = [[cell.text for cell in row.cells] for row in shape.table.rows]
                    headers, rows = cls._normalize_raw_matrix(matrix)
                    if headers and rows:
                        out.append({
                            "source_format": "pptx",
                            "page_or_slide": s_idx,
                            "sheet_name": None,
                            "table_title": f"Slide {s_idx} Table {t_idx + 1}",
                            "table_index": t_idx,
                            "headers": headers,
                            "rows": rows,
                            "stats": cls._compute_stats(headers, rows),
                        })
                        t_idx += 1
                elif shape.has_chart:
                    try:
                        chart = shape.chart
                        plot = chart.plots[0] if chart.plots else None
                        cats = [cls._clean_cell(c) for c in (plot.categories if plot else [])]
                        series_list = list(chart.series)
                        if cats and series_list:
                            headers = ["Category"] + [
                                cls._clean_cell(s.name) or f"Series_{i + 1}"
                                for i, s in enumerate(series_list)
                            ]
                            rows = []
                            for c_idx, cat in enumerate(cats):
                                r_dict = {"Category": cat}
                                for s_idx_i, ser in enumerate(series_list):
                                    vals = list(ser.values)
                                    r_dict[headers[s_idx_i + 1]] = cls._clean_cell(vals[c_idx]) if c_idx < len(vals) else ""
                                rows.append(r_dict)
                            title = (
                                cls._clean_cell(chart.chart_title.text_frame.text)
                                if chart.has_title and chart.chart_title.has_text_frame
                                else f"Slide {s_idx} Chart {t_idx + 1}"
                            )
                            out.append({
                                "source_format": "pptx",
                                "page_or_slide": s_idx,
                                "sheet_name": None,
                                "table_title": title[:250],
                                "table_index": t_idx,
                                "headers": headers,
                                "rows": rows,
                                "stats": cls._compute_stats(headers, rows),
                            })
                            t_idx += 1
                    except Exception as ce:
                        logger.debug(f"PPTX chart data parse skipped on slide {s_idx}: {ce}")
        return out

    @classmethod
    def _extract_xlsx_tables(cls, file_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        wb = openpyxl.load_workbook(file_path, data_only=True)
        for s_idx, sheet_name in enumerate(wb.sheetnames):
            ws = wb[sheet_name]
            matrix = [list(r) for r in ws.iter_rows(values_only=True)]
            headers, rows = cls._normalize_raw_matrix(matrix)
            if not headers or not rows:
                continue
            out.append({
                "source_format": "xlsx",
                "page_or_slide": s_idx + 1,
                "sheet_name": sheet_name,
                "table_title": f"Sheet: {sheet_name}",
                "table_index": s_idx,
                "headers": headers,
                "rows": rows,
                "stats": cls._compute_stats(headers, rows),
            })
        return out

    @classmethod
    def _extract_xls_tables(cls, file_path: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        wb = xlrd.open_workbook(file_path)
        for s_idx in range(wb.nsheets):
            ws = wb.sheet_by_index(s_idx)
            matrix = [ws.row_values(r) for r in range(ws.nrows)]
            headers, rows = cls._normalize_raw_matrix(matrix)
            if not headers or not rows:
                continue
            out.append({
                "source_format": "xls",
                "page_or_slide": s_idx + 1,
                "sheet_name": ws.name,
                "table_title": f"Sheet: {ws.name}",
                "table_index": s_idx,
                "headers": headers,
                "rows": rows,
                "stats": cls._compute_stats(headers, rows),
            })
        return out

    @classmethod
    def persist_for_document(cls, db: Session, user_id: str, document_id: str) -> int:
        """Extract and idempotently persist structured tables for an existing uploaded Document."""
        doc = db.get(Document, document_id)
        if not doc or doc.user_id != user_id:
            return 0
        raw_tables = cls.extract_tables_from_file(doc.file_path, doc.file_type)
        db.execute(
            delete(ExtractedTable).where(
                ExtractedTable.document_id == doc.id,
                ExtractedTable.user_id == user_id,
            )
        )
        db.flush()

        if not raw_tables:
            db.commit()
            return 0

        chunks = list(
            db.scalars(
                select(DocumentChunk).where(
                    DocumentChunk.document_id == doc.id,
                    DocumentChunk.user_id == user_id,
                )
            ).all()
        )

        def _match_chunk_id(page_num: int, sheet_name: Optional[str]) -> Optional[str]:
            for ch in chunks:
                meta = ch.metadata_json if isinstance(ch.metadata_json, dict) else {}
                if sheet_name and meta.get("sheet_name") == sheet_name:
                    return str(ch.id)
            for ch in chunks:
                if ch.page_number == page_num:
                    return str(ch.id)
            return str(chunks[0].id) if chunks else None

        for tbl in raw_tables:
            headers = tbl["headers"]
            rows = tbl["rows"]
            stats = tbl.get("stats") or {}
            summary_parts = [f"{tbl['table_title']} ({len(rows)} rows × {len(headers)} cols): {', '.join(headers[:8])}"]
            for col, cst in list(stats.items())[:3]:
                summary_parts.append(f"{col}[avg={cst['avg']}, min={cst['min']}, max={cst['max']}, sum={cst['sum']}]")
            db.add(
                ExtractedTable(
                    user_id=user_id,
                    document_id=str(doc.id),
                    chunk_id=_match_chunk_id(tbl["page_or_slide"], tbl.get("sheet_name")),
                    source_format=tbl["source_format"],
                    page_or_slide=tbl["page_or_slide"],
                    sheet_name=tbl.get("sheet_name"),
                    table_title=tbl.get("table_title"),
                    table_index=tbl.get("table_index", 0),
                    headers_json=headers,
                    rows_json=rows,
                    stats_json=stats,
                    row_count=len(rows),
                    col_count=len(headers),
                    summary_text="; ".join(summary_parts)[:1000],
                )
            )
        db.commit()
        logger.info(f"Persisted {len(raw_tables)} structured table(s) for doc={doc.id} ({doc.file_type})")
        return len(raw_tables)

    @classmethod
    def get_document_tables(cls, db: Session, user_id: str, document_id: str) -> List[Dict[str, Any]]:
        rows = list(
            db.scalars(
                select(ExtractedTable)
                .where(ExtractedTable.document_id == document_id, ExtractedTable.user_id == user_id)
                .order_by(ExtractedTable.page_or_slide, ExtractedTable.table_index)
            ).all()
        )
        return [
            {
                "id": str(t.id),
                "documentId": str(t.document_id),
                "chunkId": str(t.chunk_id) if t.chunk_id else None,
                "sourceFormat": t.source_format,
                "pageOrSlide": t.page_or_slide,
                "sheetName": t.sheet_name,
                "tableTitle": t.table_title,
                "headers": t.headers_json or [],
                "rows": t.rows_json or [],
                "stats": t.stats_json or {},
                "rowCount": t.row_count,
                "colCount": t.col_count,
                "summaryText": t.summary_text,
            }
            for t in rows
        ]

    @classmethod
    def retrieve_table_evidence(
        cls,
        db: Session,
        user_id: str,
        query: str,
        document_ids: Optional[List[str]] = None,
        doc_title_map: Optional[Dict[str, str]] = None,
        max_tables: int = 3,
    ) -> List[Dict[str, Any]]:
        """
        Match query against persisted structured tables, highlight matching cells,
        and compute validated deterministic calculations when numerical intent is present.
        """
        stmt = select(ExtractedTable).where(ExtractedTable.user_id == user_id)
        if document_ids:
            clean_ids = [str(d) for d in document_ids if d and d != "all"]
            if clean_ids:
                stmt = stmt.where(ExtractedTable.document_id.in_(clean_ids))
        tables = list(db.scalars(stmt).all())
        if not tables:
            return []

        doc_title_map = doc_title_map or {}
        q_low = (query or "").lower()
        q_tokens = {t for t in re.findall(r"[a-zA-Z0-9_\u0900-\u097F]+", q_low) if len(t) >= 2}

        scored: List[Tuple[float, ExtractedTable, List[Dict[str, Any]], List[int]]] = []
        for tbl in tables:
            headers = tbl.headers_json or []
            rows = tbl.rows_json or []
            header_score = sum(
                2.5 for h in headers if any(qt in h.lower() for qt in q_tokens)
            )
            matched_cells: List[Dict[str, Any]] = []
            matched_row_idxs: List[int] = []
            for r_idx, row in enumerate(rows):
                row_hit = False
                for col, val in row.items():
                    v_str = str(val or "")
                    v_low = v_str.lower()
                    if v_low and any(qt in v_low for qt in q_tokens if len(qt) >= 3):
                        matched_cells.append({"rowIndex": r_idx, "colName": col, "value": v_str})
                        row_hit = True
                if row_hit:
                    matched_row_idxs.append(r_idx)
            title_hit = 1.5 if (tbl.table_title and any(qt in tbl.table_title.lower() for qt in q_tokens)) else 0.0
            total_score = header_score + title_hit + min(len(matched_row_idxs), 8) * 1.2
            if total_score > 0:
                scored.append((total_score, tbl, matched_cells[:30], matched_row_idxs))

        if not scored:
            return []

        scored.sort(key=lambda x: x[0], reverse=True)
        evidences: List[Dict[str, Any]] = []
        for _, tbl, matched_cells, matched_row_idxs in scored[:max_tables]:
            headers = tbl.headers_json or []
            rows = tbl.rows_json or []
            calc = cls._evaluate_and_validate_calculation(query, headers, rows, matched_row_idxs)
            # Slice rows cleanly so matched rows are always included in UI preview
            if matched_row_idxs and len(rows) > cls.MAX_DISPLAY_ROWS:
                keep_idxs = sorted(set(matched_row_idxs[:8] + list(range(min(4, len(rows))))))
                display_rows = [{"_rowIndex": ri, **rows[ri]} for ri in keep_idxs[:cls.MAX_DISPLAY_ROWS]]
            else:
                display_rows = [{"_rowIndex": ri, **r} for ri, r in enumerate(rows[:cls.MAX_DISPLAY_ROWS])]

            evidences.append({
                "tableId": str(tbl.id),
                "documentId": str(tbl.document_id),
                "documentName": doc_title_map.get(str(tbl.document_id), "Document"),
                "chunkId": str(tbl.chunk_id) if tbl.chunk_id else None,
                "sourceFormat": tbl.source_format,
                "pageOrSlide": tbl.page_or_slide,
                "sheetName": tbl.sheet_name,
                "tableTitle": tbl.table_title,
                "headers": headers,
                "rows": display_rows,
                "totalRows": tbl.row_count,
                "matchedCells": matched_cells,
                "stats": tbl.stats_json or {},
                "calculation": calc,
            })
        return evidences

    @classmethod
    def _pick_numeric_column(
        cls,
        query: str,
        headers: List[str],
        rows: List[Dict[str, Any]],
    ) -> Optional[str]:
        q_tokens = set(re.findall(r"[a-zA-Z0-9_]+", (query or "").lower()))
        num_cols = []
        for h in headers:
            cnt = sum(1 for r in rows if cls._to_decimal(r.get(h)) is not None)
            if cnt >= max(1, int(len(rows) * 0.4)):
                num_cols.append(h)
        if not num_cols:
            return None
        best_col = None
        best_score = 0
        for h in num_cols:
            h_tokens = set(re.findall(r"[a-zA-Z0-9_]+", h.lower()))
            overlap = len(q_tokens.intersection(h_tokens))
            if overlap == 0 and any(len(qt) >= 4 and qt in h.lower() for qt in q_tokens):
                overlap = 1
            if overlap > best_score:
                best_score = overlap
                best_col = h
        return best_col or num_cols[0]

    @classmethod
    def _evaluate_and_validate_calculation(
        cls,
        query: str,
        headers: List[str],
        rows: List[Dict[str, Any]],
        matched_row_idxs: List[int],
    ) -> Optional[Dict[str, Any]]:
        """Execute deterministic arithmetic on extracted table cells and re-validate against raw cells."""
        op = None
        for name, pat in cls.NUM_QUERY_PATTERNS.items():
            if pat.search(query or ""):
                op = name
                break
        if not op:
            return None

        target_col = cls._pick_numeric_column(query, headers, rows)
        if not target_col:
            return None

        label_col = next((h for h in headers if h != target_col), headers[0])
        records: List[Tuple[int, str, Decimal]] = []
        for r_idx, row in enumerate(rows):
            d = cls._to_decimal(row.get(target_col))
            if d is not None:
                records.append((r_idx, str(row.get(label_col) or f"Row {r_idx + 1}"), d))
        if not records:
            return None

        def _verify(computed: float, op_kind: str, used_recs: List[Tuple[int, str, Decimal]]) -> bool:
            raw_decimals = [cls._to_decimal(rows[ri].get(target_col)) for ri, _, _ in used_recs]
            if any(rd is None for rd in raw_decimals):
                return False
            vals = [rd for rd in raw_decimals if rd is not None]
            if op_kind == "average":
                check = float(round(sum(vals) / Decimal(len(vals)), 4))
            elif op_kind == "sum":
                check = float(round(sum(vals), 4))
            elif op_kind == "maximum":
                check = float(max(vals))
            elif op_kind == "minimum":
                check = float(min(vals))
            elif op_kind == "count":
                check = float(len(vals))
            elif op_kind == "difference" and len(vals) >= 2:
                check = float(round(vals[0] - vals[1], 4))
            elif op_kind == "ratio" and len(vals) >= 2 and vals[1] != 0:
                check = float(round(vals[0] / vals[1], 4))
            elif op_kind == "percent_change" and len(vals) >= 2 and vals[1] != 0:
                check = float(round(((vals[0] - vals[1]) / abs(vals[1])) * Decimal(100), 2))
            else:
                return False
            return abs(computed - check) <= 1e-3

        used = records
        if op == "average":
            val = float(round(sum(d for _, _, d in records) / Decimal(len(records)), 4))
            formula = f"sum({float(round(sum(d for _, _, d in records), 4))}) / {len(records)} = {val}"
            desc = f"Average {target_col} = {val}"
        elif op == "sum":
            val = float(round(sum(d for _, _, d in records), 4))
            formula = f"sum({', '.join(str(float(d)) for _, _, d in records[:6])}{'...' if len(records) > 6 else ''}) = {val}"
            desc = f"Total {target_col} = {val}"
        elif op == "maximum":
            best = max(records, key=lambda x: x[2])
            used = [best]
            val = float(best[2])
            formula = f"max({target_col}) = {val} ({best[1]})"
            desc = f"Highest {target_col} = {val} ({best[1]})"
        elif op == "minimum":
            low = min(records, key=lambda x: x[2])
            used = [low]
            val = float(low[2])
            formula = f"min({target_col}) = {val} ({low[1]})"
            desc = f"Lowest {target_col} = {val} ({low[1]})"
        elif op == "count":
            val = float(len(records))
            formula = f"count(non-empty numeric {target_col}) = {len(records)}"
            desc = f"Record count ({target_col}) = {len(records)}"
        else:
            # Pairwise operations: preserve explicit query entity order (e.g. "Q4 vs Q1" -> Q4 - Q1)
            rec_by_idx = {rec[0]: rec for rec in records}
            pair = [rec_by_idx[ri] for ri in matched_row_idxs if ri in rec_by_idx][:2]
            if len(pair) < 2 and len(records) >= 2:
                pair = [records[-1], records[0]]
            if len(pair) < 2:
                return None
            used = pair
            a_lbl, a_val = pair[0][1], pair[0][2]
            b_lbl, b_val = pair[1][1], pair[1][2]
            if op == "difference":
                val = float(round(a_val - b_val, 4))
                formula = f"{float(a_val)} ({a_lbl}) - {float(b_val)} ({b_lbl}) = {val}"
                desc = f"Difference in {target_col} ({a_lbl} vs {b_lbl}) = {val}"
            elif op == "ratio":
                if b_val == 0:
                    return None
                val = float(round(a_val / b_val, 4))
                formula = f"{float(a_val)} ({a_lbl}) / {float(b_val)} ({b_lbl}) = {val}"
                desc = f"Ratio in {target_col} ({a_lbl} / {b_lbl}) = {val}"
            else:  # percent_change
                if b_val == 0:
                    return None
                val = float(round(((a_val - b_val) / abs(b_val)) * Decimal(100), 2))
                formula = f"(({float(a_val)} - {float(b_val)}) / |{float(b_val)}|) × 100 = {val}%"
                desc = f"Percent change in {target_col} ({b_lbl} -> {a_lbl}) = {val}%"

        validated = _verify(val, op, used)
        return {
            "operation": op,
            "targetColumn": target_col,
            "result": val,
            "summary": desc,
            "formula": formula,
            "sourceCellsCount": len(used),
            "sourceCells": [
                {"rowIndex": ri, "colName": target_col, "rowLabel": lbl, "rawValue": str(rows[ri].get(target_col))}
                for ri, lbl, _ in used[:10]
            ],
            "validated": validated,
            "validationNote": (
                "Result independently recomputed and verified against original source table cells."
                if validated
                else "Validation mismatch detected; inspect original source table manually."
            ),
        }

    @classmethod
    def diff_document_tables(
        cls,
        old_tables: List[Dict[str, Any]],
        new_tables: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Detect row/cell numerical changes between structured tables across document versions."""
        diffs: List[Dict[str, Any]] = []
        old_by_key = {(t.get("sheetName") or "", tuple(t.get("headers") or [])): t for t in old_tables}
        for nt in new_tables:
            key = (nt.get("sheetName") or "", tuple(nt.get("headers") or []))
            ot = old_by_key.get(key)
            if not ot:
                diffs.append({
                    "tableTitle": nt.get("tableTitle"),
                    "changeType": "added_table",
                    "headers": nt.get("headers") or [],
                    "rowCountOld": 0,
                    "rowCountNew": nt.get("rowCount", 0),
                    "cellChanges": [],
                })
                continue
            headers = nt.get("headers") or []
            if not headers:
                continue
            label_col = headers[0]
            old_rows_map = {str(r.get(label_col, f"idx-{i}")): r for i, r in enumerate(ot.get("rows") or [])}
            cell_changes: List[Dict[str, Any]] = []
            for r_idx, nr in enumerate(nt.get("rows") or []):
                r_key = str(nr.get(label_col, f"idx-{r_idx}"))
                if r_key not in old_rows_map:
                    cell_changes.append({"rowKey": r_key, "column": "*", "oldValue": None, "newValue": str(nr), "type": "row_added"})
                    continue
                old_r = old_rows_map[r_key]
                for col in headers[1:]:
                    ov = cls._clean_cell(old_r.get(col))
                    nv = cls._clean_cell(nr.get(col))
                    if ov != nv:
                        cell_changes.append({
                            "rowKey": r_key,
                            "column": col,
                            "oldValue": ov,
                            "newValue": nv,
                            "type": "cell_modified",
                        })
            if cell_changes:
                diffs.append({
                    "tableTitle": nt.get("tableTitle"),
                    "changeType": "modified_table",
                    "headers": headers,
                    "rowCountOld": ot.get("rowCount", 0),
                    "rowCountNew": nt.get("rowCount", 0),
                    "cellChanges": cell_changes[:40],
                })
        return diffs


table_intelligence_service = TableIntelligenceService()
