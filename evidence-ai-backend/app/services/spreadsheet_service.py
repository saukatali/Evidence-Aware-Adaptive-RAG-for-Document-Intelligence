import re
from typing import List, Dict, Any, Optional, Tuple
from app.core.logging import logger


class SpreadsheetService:
    """
    Deterministic calculation engine for spreadsheet / tabular documents.
    Executes verifiable arithmetic calculations (mean, sum, min, max, threshold filtering)
    directly over extracted tabular data rather than relying purely on LLM reasoning.
    """

    NUMERICAL_KEYWORDS = {
        "average", "avg", "mean",
        "highest", "maximum", "max", "top", "best",
        "lowest", "minimum", "min", "least", "worst",
        "total", "sum",
        "below", "under", "less than",
        "above", "over", "greater than", "more than"
    }

    def has_numerical_intent(self, query: str) -> bool:
        q_lower = query.lower()
        return any(kw in q_lower for kw in self.NUMERICAL_KEYWORDS)

    def evaluate_query(
        self,
        query: str,
        passages: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """
        Evaluates whether the query can be answered deterministically from table passages.
        Returns None if passages contain no structured table data or query has no matching intent.
        """
        if not self.has_numerical_intent(query):
            return None

        # Look for table passages with structured records alongside their 1-based citation refs
        table_passages = []
        for idx, p in enumerate(passages, start=1):
            chunk = p.get("chunk")
            meta = getattr(chunk, "metadata_json", None) if chunk else p.get("metadata_json")
            if meta and meta.get("is_table"):
                chunk_id = str(chunk.id) if (chunk and getattr(chunk, "id", None)) else str(
                    p.get("chunk_id") or p.get("id") or f"ev-num-{idx}"
                )
                table_passages.append((p, meta, f"[{idx}]", chunk_id))

        if not table_passages:
            return None

        citation_refs = [item[2] for item in table_passages]
        chunk_ids = [item[3] for item in table_passages]
        inline_tags = "".join(citation_refs)

        q_lower = query.lower()

        # Combine structured records across retrieved table passages
        all_rows = []
        headers = []
        sheet_name = None
        for p, meta, _, _ in table_passages:
            sheet_name = sheet_name or meta.get("sheet_name")
            p_headers = meta.get("headers") or []
            if not headers and p_headers:
                headers = p_headers
            s_rows = meta.get("structured_rows") or []
            all_rows.extend(s_rows)

        # If structured_rows not in meta, parse from passage text
        if not all_rows:
            all_rows, headers, sheet_name = self._parse_table_text_from_passages(
                [(item[0], item[1]) for item in table_passages]
            )

        if not all_rows or not headers:
            return None

        # 1. Identify Target Numeric Column (prioritizing numeric columns)
        target_col = self._match_column_from_query(q_lower, headers, all_rows)
        if not target_col:
            return None

        # Extract numeric values with entity row identifiers
        col_data = []
        for r in all_rows:
            raw_val = r.get(target_col)
            if raw_val is None:
                continue
            val_clean = str(raw_val).replace("$", "").replace(",", "").replace("%", "").strip()
            try:
                num = float(val_clean)
                col_data.append((num, r))
            except (ValueError, TypeError):
                continue

        if not col_data:
            return None

        # 2. Check for Specific Operations
        # A) Average / Mean
        if any(w in q_lower for w in ["average", "avg", "mean"]):
            vals = [item[0] for item in col_data]
            avg_val = round(sum(vals) / len(vals), 2)
            answer_text = (
                f"Based on deterministic spreadsheet calculation over **{len(vals)} records** in sheet *\"{sheet_name or 'Sheet1'}\"*:\n\n"
                f"- **Calculated Average {target_col}**: **{avg_val}** {inline_tags}\n"
                f"- **Calculation Formula**: sum({sum(vals):.2f}) ÷ count({len(vals)}) = {avg_val}\n"
                f"- **Data Range**: Minimum = {min(vals)}, Maximum = {max(vals)}\n\n"
                f"*This calculation was computed deterministically over extracted table rows.*"
            )
            claims = [self._build_table_claim(
                claim_text=f"The average {target_col} is {avg_val} calculated across {len(vals)} records.",
                reason="Exact deterministic arithmetic calculation over source spreadsheet rows.",
                citation_refs=citation_refs,
                chunk_ids=chunk_ids,
            )]
            return {"text": answer_text, "claims": claims, "target_col": target_col, "operation": "average"}

        # B) Highest / Maximum
        if any(w in q_lower for w in ["highest", "maximum", "max", "top", "best"]):
            col_data.sort(key=lambda x: x[0], reverse=True)
            max_val, best_row = col_data[0]
            # Identify entity name column (e.g., student name, employee, product)
            entity_desc = self._format_entity_summary(best_row, target_col)
            answer_text = (
                f"Based on deterministic spreadsheet evaluation in sheet *\"{sheet_name or 'Sheet1'}\"*:\n\n"
                f"- **Highest {target_col}**: **{max_val}** achieved by **{entity_desc}** {inline_tags}\n"
                f"- **Full Record**: {', '.join(f'{k}: {v}' for k, v in best_row.items() if v is not None)}\n\n"
                f"*This result was identified deterministically by evaluating all {len(col_data)} records.*"
            )
            claims = [self._build_table_claim(
                claim_text=f"The highest {target_col} is {max_val} ({entity_desc}).",
                reason="Deterministic maximum evaluation over source spreadsheet rows.",
                citation_refs=citation_refs,
                chunk_ids=chunk_ids,
            )]
            return {"text": answer_text, "claims": claims, "target_col": target_col, "operation": "maximum"}

        # C) Lowest / Minimum
        if any(w in q_lower for w in ["lowest", "minimum", "min", "least", "worst"]):
            col_data.sort(key=lambda x: x[0])
            min_val, min_row = col_data[0]
            entity_desc = self._format_entity_summary(min_row, target_col)
            answer_text = (
                f"Based on deterministic spreadsheet evaluation in sheet *\"{sheet_name or 'Sheet1'}\"*:\n\n"
                f"- **Lowest {target_col}**: **{min_val}** for **{entity_desc}** {inline_tags}\n"
                f"- **Full Record**: {', '.join(f'{k}: {v}' for k, v in min_row.items() if v is not None)}\n\n"
                f"*This result was identified deterministically by evaluating all {len(col_data)} records.*"
            )
            claims = [self._build_table_claim(
                claim_text=f"The lowest {target_col} is {min_val} ({entity_desc}).",
                reason="Deterministic minimum evaluation over source spreadsheet rows.",
                citation_refs=citation_refs,
                chunk_ids=chunk_ids,
            )]
            return {"text": answer_text, "claims": claims, "target_col": target_col, "operation": "minimum"}

        # D) Total / Sum
        if any(w in q_lower for w in ["total", "sum"]):
            vals = [item[0] for item in col_data]
            total_val = round(sum(vals), 2)
            answer_text = (
                f"Based on deterministic spreadsheet calculation over sheet *\"{sheet_name or 'Sheet1'}\"*:\n\n"
                f"- **Total {target_col}**: **{total_val:,}** (Sum across {len(vals)} records) {inline_tags}\n\n"
                f"*This calculation was computed deterministically by summing extracted numerical values.*"
            )
            claims = [self._build_table_claim(
                claim_text=f"The total {target_col} is {total_val} summed over {len(vals)} records.",
                reason="Deterministic summation calculation over source spreadsheet rows.",
                citation_refs=citation_refs,
                chunk_ids=chunk_ids,
            )]
            return {"text": answer_text, "claims": claims, "target_col": target_col, "operation": "sum"}

        # E) Threshold Filter ("below 75%", "above 80")
        thresh_match = re.search(r'(below|under|less than|above|over|greater than)\s+(\d+(\.\d+)?)', q_lower)
        if thresh_match:
            comparator = thresh_match.group(1)
            thresh_num = float(thresh_match.group(2))
            is_less = comparator in ("below", "under", "less than")

            matching_rows = []
            for num, r in col_data:
                if (is_less and num < thresh_num) or (not is_less and num > thresh_num):
                    matching_rows.append((num, r))

            rel_word = "below" if is_less else "above"
            lines = [
                f"Found **{len(matching_rows)} record(s)** with **{target_col} {rel_word} {thresh_num}** in sheet *\"{sheet_name or 'Sheet1'}\"*:\n"
            ]
            for idx, (num, r) in enumerate(matching_rows, start=1):
                entity = self._format_entity_summary(r, target_col)
                lines.append(f"{idx}. **{entity}**: {target_col} = **{num}**")

            lines.append(f"\n*Deterministic filter verified across {len(col_data)} total records.* {inline_tags}")
            answer_text = "\n".join(lines)
            claims = [self._build_table_claim(
                claim_text=f"There are {len(matching_rows)} records with {target_col} {rel_word} {thresh_num}.",
                reason=f"Exact threshold filtering ({rel_word} {thresh_num}) over source spreadsheet rows.",
                citation_refs=citation_refs,
                chunk_ids=chunk_ids,
            )]
            return {"text": answer_text, "claims": claims, "target_col": target_col, "operation": "filter"}

        return None

    @staticmethod
    def _build_table_claim(
        claim_text: str,
        reason: str,
        citation_refs: List[str],
        chunk_ids: List[str],
    ) -> Dict[str, Any]:
        """Build a canonical verified claim payload across all contributing table passages."""
        return {
            "id": "claim-num-1",
            "text": claim_text,
            "status": "Supported",
            "evidence_id": chunk_ids[0] if chunk_ids else "ev-num-1",
            "chunk_ids": chunk_ids,
            "citation_ref": citation_refs[0] if citation_refs else "[1]",
            "citationRefs": citation_refs or ["[1]"],
            "confidence": 1.0,
            "reason": reason,
        }

    def _match_column_from_query(self, query: str, headers: List[str], rows: List[Dict[str, Any]] = None) -> Optional[str]:
        # Filter headers to columns that actually contain numeric values
        numeric_headers = []
        if rows:
            for h in headers:
                num_count = 0
                for r in rows:
                    val = r.get(h)
                    if val is not None and str(val).strip() != "":
                        val_str = str(val).replace("$", "").replace(",", "").replace("%", "").strip()
                        try:
                            float(val_str)
                            num_count += 1
                        except (ValueError, TypeError):
                            pass
                if num_count >= max(1, int(len(rows) * 0.4)):
                    numeric_headers.append(h)

        target_candidates = numeric_headers if numeric_headers else headers

        q_words = set(re.findall(r'\b\w+\b', query.lower()))
        best_col = None
        best_overlap = 0

        for h in target_candidates:
            h_words = set(re.findall(r'\b\w+\b', h.lower()))
            overlap = len(q_words.intersection(h_words))
            if overlap > best_overlap:
                best_overlap = overlap
                best_col = h

        # Fallback substring match on target candidates
        if not best_col:
            for h in target_candidates:
                h_clean = re.sub(r'[^a-zA-Z0-9]', '', h.lower())
                for w in q_words:
                    if len(w) >= 4 and (w in h_clean or h_clean in w):
                        return h

        # If still no match and query asks about numerical calculation, take first numeric column
        if not best_col and numeric_headers:
            best_col = numeric_headers[0]

        return best_col

    @staticmethod
    def _format_entity_summary(row: Dict[str, Any], target_col: str) -> str:
        # Prefer names or titles
        for key in ["Student Name", "Name", "Student", "Employee", "Product", "Title", "Company"]:
            for rk, rv in row.items():
                if key.lower() in rk.lower() and rv:
                    return str(rv)

        # Fallback to first non-target column
        for k, v in row.items():
            if k != target_col and v:
                return f"{k}: {v}"
        return "Target Row"

    @classmethod
    def _parse_table_text_from_passages(cls, table_passages):
        rows = []
        headers = []
        sheet_name = None
        for p, meta in table_passages:
            chunk = p.get("chunk")
            text = chunk.content if chunk else p.get("passage", "")
            lines = text.split("\n")
            for line in lines:
                if "Sheet:" in line and not sheet_name:
                    m = re.search(r'Sheet:\s*([^|\n]+)', line)
                    if m:
                        sheet_name = m.group(1).strip()
                if "Headers:" in line and not headers:
                    m = re.search(r'Headers:\s*(.+)', line)
                    if m:
                        headers = [h.strip() for h in m.group(1).split(",")]
                if line.startswith("Row "):
                    # Format: Row N: Col1: Val1 | Col2: Val2
                    parts = line.split(":", 2)
                    if len(parts) >= 3:
                        cells = parts[2].split(" | ")
                        r_dict = {}
                        for cell in cells:
                            kv = cell.split(":", 1)
                            if len(kv) == 2:
                                r_dict[kv[0].strip()] = kv[1].strip()
                        if r_dict:
                            rows.append(r_dict)
        return rows, headers, sheet_name


spreadsheet_service = SpreadsheetService()
