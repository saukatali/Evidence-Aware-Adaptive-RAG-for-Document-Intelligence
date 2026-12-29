import re
from typing import List, Dict, Any, Optional
from app.core.logging import logger


class ChunkingService:
    """
    Provenance-preserving document chunking engine.
    
    Key Features:
    - Preserves page numbers and Excel sheet names.
    - Preserves heading and section context.
    - Preserves tabular structure: keeps headers on every sub-chunk and never splits mid-row.
    - Preserves document IDs, chunk indexes, and source filenames.
    - Supports configurable chunk sizes and overlap thresholds.
    """

    def __init__(self, target_chunk_chars: int = 1200, overlap_chars: int = 200):
        self.target_chunk_chars = target_chunk_chars
        self.overlap_chars = overlap_chars

    def create_chunks(
        self,
        pages: List[Dict[str, Any]],
        document_id: Optional[str] = None,
        source_filename: Optional[str] = None,
        target_chunk_chars: Optional[int] = None,
        overlap_chars: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        target_size = target_chunk_chars or self.target_chunk_chars
        overlap_size = overlap_chars or self.overlap_chars

        chunks = []
        global_chunk_index = 0

        for page in pages:
            page_num = page.get("page_number", 1)
            page_text = page.get("text", "")
            sheet_name = page.get("sheet_name")
            heading = page.get("heading")
            is_table = page.get("is_table", False)
            headers = page.get("headers")
            structured_rows = page.get("rows")
            stats = page.get("stats")
            source_type = page.get("source_type", "document")
            slide_meta = None
            if page.get("is_slide"):
                slide_meta = {
                    "is_slide": True,
                    "presentation_id": document_id,
                    "slide_id": page.get("slide_key"),
                    "slide_key": page.get("slide_key"),
                    "slide_number": page.get("slide_number", page_num),
                    "slide_title": page.get("slide_title"),
                    "element_id": page.get("element_id"),
                    "element_type": page.get("element_type"),
                    "element_ids": page.get("element_ids"),
                    "coordinates": page.get("coordinates"),
                }

            if not page_text or len(page_text.strip()) == 0:
                continue

            # Specialized Table Chunking
            if is_table:
                table_chunks = self._chunk_table_page(
                    page_text=page_text,
                    page_number=page_num,
                    sheet_name=sheet_name,
                    heading=heading,
                    headers=headers,
                    structured_rows=structured_rows,
                    stats=stats,
                    document_id=document_id,
                    source_filename=source_filename,
                    start_idx=global_chunk_index,
                    target_size=target_size,
                    slide_meta=slide_meta,
                )
                chunks.extend(table_chunks)
                global_chunk_index += len(table_chunks)
            else:
                # Prose & Paragraph Chunking
                page_chunks = self._chunk_prose_page(
                    text=page_text,
                    page_number=page_num,
                    heading=heading,
                    source_type=source_type,
                    document_id=document_id,
                    source_filename=source_filename,
                    start_idx=global_chunk_index,
                    target_size=target_size,
                    overlap_size=overlap_size,
                    slide_meta=slide_meta,
                )
                chunks.extend(page_chunks)
                global_chunk_index += len(page_chunks)

        logger.info(
            f"Generated {len(chunks)} provenance-aware chunks across {len(pages)} source pages "
            f"(target_size={target_size}, overlap={overlap_size})"
        )
        return chunks

    def _chunk_table_page(
        self,
        page_text: str,
        page_number: int,
        sheet_name: Optional[str],
        heading: Optional[str],
        headers: Optional[List[str]],
        structured_rows: Optional[List[Dict[str, Any]]],
        stats: Optional[Dict[str, Any]],
        document_id: Optional[str],
        source_filename: Optional[str],
        start_idx: int,
        target_size: int,
        slide_meta: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Chunks tabular/spreadsheet data while preserving table headers and preventing
        splitting in the middle of structured records.
        """
        extra_slide = slide_meta or {}
        # If the table block comfortably fits in one chunk
        if len(page_text) <= target_size:
            return [{
                "chunk_index": start_idx,
                "page_number": page_number,
                "content": page_text.strip(),
                "token_count": self._estimate_tokens(page_text),
                "metadata_json": {
                    "page_number": page_number,
                    "sheet_name": sheet_name,
                    "heading": heading,
                    "is_table": True,
                    "headers": headers,
                    "structured_rows": structured_rows,
                    "summary_stats": stats,
                    "document_id": document_id,
                    "source_filename": source_filename,
                    "char_start": 0,
                    "char_end": len(page_text),
                    "length": len(page_text),
                    **extra_slide,
                }
            }]

        # Split large table by whole row lines (never mid-row)
        lines = page_text.split("\n")
        header_lines = []
        record_lines = []
        is_in_records = False

        for line in lines:
            if "Records:" in line:
                is_in_records = True
                header_lines.append(line)
            elif not is_in_records:
                header_lines.append(line)
            else:
                record_lines.append(line)

        header_prefix = "\n".join(header_lines) + "\n"
        chunks = []
        current_records = []
        current_len = len(header_prefix)
        current_idx = start_idx

        for r_line in record_lines:
            r_len = len(r_line) + 1
            if current_len + r_len > target_size and current_records:
                chunk_content = header_prefix + "\n".join(current_records)
                chunks.append({
                    "chunk_index": current_idx,
                    "page_number": page_number,
                    "content": chunk_content.strip(),
                    "token_count": self._estimate_tokens(chunk_content),
                    "metadata_json": {
                        "page_number": page_number,
                        "sheet_name": sheet_name,
                        "heading": heading,
                        "is_table": True,
                        "headers": headers,
                        "summary_stats": stats if current_idx == start_idx else None,
                        "document_id": document_id,
                        "source_filename": source_filename,
                        "length": len(chunk_content),
                        **extra_slide,
                    }
                })
                current_idx += 1
                current_records = []
                current_len = len(header_prefix)

            current_records.append(r_line)
            current_len += r_len

        if current_records:
            chunk_content = header_prefix + "\n".join(current_records)
            chunks.append({
                "chunk_index": current_idx,
                "page_number": page_number,
                "content": chunk_content.strip(),
                "token_count": self._estimate_tokens(chunk_content),
                "metadata_json": {
                    "page_number": page_number,
                    "sheet_name": sheet_name,
                    "heading": heading,
                    "is_table": True,
                    "headers": headers,
                    "summary_stats": stats if current_idx == start_idx else None,
                    "document_id": document_id,
                    "source_filename": source_filename,
                    "length": len(chunk_content),
                    **extra_slide,
                }
            })

        return chunks

    def _chunk_prose_page(
        self,
        text: str,
        page_number: int,
        heading: Optional[str],
        source_type: str,
        document_id: Optional[str],
        source_filename: Optional[str],
        start_idx: int,
        target_size: int,
        overlap_size: int,
        slide_meta: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Chunks prose text respecting sentence and paragraph boundaries with configurable overlap.
        """
        extra_slide = slide_meta or {}
        if len(text) <= target_size:
            return [{
                "chunk_index": start_idx,
                "page_number": page_number,
                "content": text.strip(),
                "token_count": self._estimate_tokens(text),
                "metadata_json": {
                    "page_number": page_number,
                    "sheet_name": None,
                    "heading": heading,
                    "is_table": False,
                    "source_type": source_type,
                    "document_id": document_id,
                    "source_filename": source_filename,
                    "char_start": 0,
                    "char_end": len(text),
                    "length": len(text),
                    **extra_slide,
                }
            }]

        sentences = self._split_into_sentences(text)
        page_chunks = []
        current_chunk_sentences = []
        current_char_count = 0
        current_start_offset = 0
        current_idx = start_idx

        for sentence in sentences:
            sentence_len = len(sentence)
            if current_char_count + sentence_len > target_size and current_chunk_sentences:
                chunk_text = " ".join(current_chunk_sentences).strip()
                page_chunks.append({
                    "chunk_index": current_idx,
                    "page_number": page_number,
                    "content": chunk_text,
                    "token_count": self._estimate_tokens(chunk_text),
                    "metadata_json": {
                        "page_number": page_number,
                        "sheet_name": None,
                        "heading": heading,
                        "is_table": False,
                        "source_type": source_type,
                        "document_id": document_id,
                        "source_filename": source_filename,
                        "char_start": current_start_offset,
                        "char_end": current_start_offset + len(chunk_text),
                        "length": len(chunk_text),
                        **extra_slide,
                    }
                })
                current_idx += 1

                # Retain overlap sentences
                overlap_sentences = []
                overlap_len = 0
                for s in reversed(current_chunk_sentences):
                    if overlap_len + len(s) <= overlap_size:
                        overlap_sentences.insert(0, s)
                        overlap_len += len(s)
                    else:
                        break

                current_chunk_sentences = overlap_sentences
                current_char_count = overlap_len
                current_start_offset += (len(chunk_text) - overlap_len)

            current_chunk_sentences.append(sentence)
            current_char_count += sentence_len

        if current_chunk_sentences:
            chunk_text = " ".join(current_chunk_sentences).strip()
            page_chunks.append({
                "chunk_index": current_idx,
                "page_number": page_number,
                "content": chunk_text,
                "token_count": self._estimate_tokens(chunk_text),
                "metadata_json": {
                    "page_number": page_number,
                    "sheet_name": None,
                    "heading": heading,
                    "is_table": False,
                    "source_type": source_type,
                    "document_id": document_id,
                    "source_filename": source_filename,
                    "char_start": current_start_offset,
                    "char_end": current_start_offset + len(chunk_text),
                    "length": len(chunk_text),
                    **extra_slide,
                }
            })

        return page_chunks

    @staticmethod
    def _split_into_sentences(text: str) -> List[str]:
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        words = text.split()
        return max(1, int(len(words) * 1.33))


chunking_service = ChunkingService()
