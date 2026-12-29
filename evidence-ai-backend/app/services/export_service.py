import csv
import io
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
import pymupdf as fitz  # PyMuPDF (already installed)
from docx import Document as DocxDocument
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.document import Document
from app.models.conversation import Conversation
from app.models.user import User
from app.services.citation_service import citation_service
from app.services.chat_service import chat_service
from app.services.research_service import research_service
from app.core.exceptions import ValidationException


class ExportService:
    """
    Generates authentic downloadable PDF, DOCX, and CSV research deliverables
    strictly from user-owned PostgreSQL records.
    """

    def build_report(
        self,
        db: Session,
        user: User,
        report_type: str,
        file_format: str,
        chat_id: Optional[str] = None,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        status_filter: Optional[str] = None,
        topic: Optional[str] = None,
    ) -> Tuple[bytes, str, str]:
        fmt = (file_format or "pdf").lower().strip()
        if fmt not in ("pdf", "docx", "csv"):
            raise ValidationException("Unsupported export format. Choose pdf, docx, or csv.")

        r_type = (report_type or "evidence_audit").lower().strip()
        timestamp_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")

        if r_type == "chat_session":
            if not chat_id:
                raise ValidationException("chat_id is required to export a chat session report.")
            session = chat_service.get_chat_by_id(db, user.id, chat_id)
            title = f"EvidenceAI Research Session Report — {session['title']}"
            subtitle = f"Researcher: {user.full_name} ({user.email}) | Target Document: {session['documentName']}"
            sections, table_headers, table_rows = self._prepare_chat_sections(session)
            filename = f"EvidenceAI_Session_{timestamp_tag}.{fmt}"

        elif r_type == "corpus_inventory":
            stmt = select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
            docs = list(db.scalars(stmt).all())
            title = "EvidenceAI Indexed Corpus & Intelligence Report"
            subtitle = f"Researcher: {user.full_name} ({user.email}) | Total Documents: {len(docs)}"
            sections, table_headers, table_rows = self._prepare_corpus_sections(docs)
            filename = f"EvidenceAI_Corpus_{timestamp_tag}.{fmt}"

        elif r_type == "research_compare":
            compare_res = research_service.compare_documents(
                db=db,
                user=user,
                document_ids=document_ids or [],
                topic=topic,
                mode="compare",
            )
            title = f"EvidenceAI Cross-Document Comparison Report — {compare_res['topic']}"
            subtitle = (
                f"Documents Compared: {compare_res['documentCount']} | "
                f"Evidence Coverage: {compare_res['coverageScore']}%"
            )
            sections, table_headers, table_rows = self._prepare_compare_sections(compare_res)
            filename = f"EvidenceAI_Comparison_{timestamp_tag}.{fmt}"

        else:
            ev_items, count = citation_service.get_evidence_registry(
                db=db,
                user_id=user.id,
                status=status_filter,
                document_id=document_id,
            )
            title = "EvidenceAI Evidence Verification & Citation Audit Report"
            subtitle = f"Researcher: {user.full_name} ({user.email}) | Verified Entries: {count}"
            sections, table_headers, table_rows = self._prepare_evidence_sections(ev_items)
            filename = f"EvidenceAI_Evidence_Audit_{timestamp_tag}.{fmt}"

        if fmt == "csv":
            return self._render_csv(table_headers, table_rows), "text/csv; charset=utf-8", filename
        if fmt == "docx":
            return (
                self._render_docx(title, subtitle, sections, table_headers, table_rows),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                filename,
            )
        return self._render_pdf(title, subtitle, sections, table_headers, table_rows), "application/pdf", filename

    @staticmethod
    def _prepare_chat_sections(session: Dict[str, Any]):
        sections = []
        rows = []
        for idx, msg in enumerate(session.get("messages", []), start=1):
            role_label = "Researcher Question" if msg.get("sender") == "user" else "EvidenceAI Verified Response"
            sections.append({"heading": f"Turn {idx} — {role_label} ({msg.get('timestamp', '')})", "body": msg.get("text", "")})
            for ev in msg.get("evidenceList", []):
                rows.append([
                    msg.get("timestamp", ""),
                    ev.get("citationRef", ""),
                    ev.get("status", ""),
                    ev.get("documentName", ""),
                    str(ev.get("page", "")),
                    str(ev.get("relevanceScore", "")),
                    (ev.get("claimAssociation") or "")[:200],
                    (ev.get("passage") or "")[:280],
                ])
        headers = ["Time", "Citation", "Status", "Document", "Location", "Score", "Associated Claim", "Source Passage"]
        return sections, headers, rows

    @staticmethod
    def _prepare_corpus_sections(docs: List[Document]):
        sections = []
        rows = []
        for d in docs:
            sections.append({
                "heading": f"{d.title} ({d.file_type.upper()} — {d.status})",
                "body": f"Pages: {d.total_pages} | Chunks: {d.total_chunks} | Verified Citations: {d.evidence_count}\nSummary: {d.summary or 'Indexed in pgvector.'}",
            })
            rows.append([
                d.title,
                d.file_type.upper(),
                d.status,
                str(d.file_size),
                str(d.total_pages),
                str(d.total_chunks),
                str(d.evidence_count),
                d.created_at.strftime("%Y-%m-%d") if d.created_at else "",
            ])
        headers = ["Document", "Format", "Status", "Bytes", "Pages", "Chunks", "Citations", "Created"]
        return sections, headers, rows

    @staticmethod
    def _prepare_compare_sections(comp: Dict[str, Any]):
        sections = [
            {"heading": "Cross-Document Grounded Synthesis", "body": comp.get("synthesis", "")},
        ]
        rows = []
        for df in comp.get("documentFindings", []):
            snippet = df.get("topSnippet") or "No matching spans found."
            sections.append({
                "heading": f"Source: {df['documentName']} ({df['coverageStatus']})",
                "body": snippet,
            })
            rows.append([df["documentName"], df["coverageStatus"], str(df["matchedCount"]), snippet[:260]])
        for c in comp.get("contradictions", []):
            sections.append({
                "heading": f"Contradiction Flagged: {c['docA']} vs {c['docB']}",
                "body": c["explanation"],
            })
        headers = ["Document", "Coverage Status", "Matches", "Lead Excerpt"]
        return sections, headers, rows

    @staticmethod
    def _prepare_evidence_sections(items: List[Dict[str, Any]]):
        sections = []
        rows = []
        for ev in items[:50]:
            sections.append({
                "heading": f"{ev.get('citationRef', '')} {ev.get('documentName', '')} ({ev.get('page', '')}) — [{ev.get('status', '')}]",
                "body": f"Claim: {ev.get('claim', '')}\nSource Passage: {ev.get('passage', '')}",
            })
        for ev in items:
            rows.append([
                ev.get("citationRef", ""),
                ev.get("status", ""),
                ev.get("documentName", ""),
                str(ev.get("page", "")),
                str(ev.get("relevanceScore", "")),
                ev.get("claim", ""),
                ev.get("passage", ""),
                ev.get("verifiedDate", ""),
            ])
        headers = ["Citation", "Status", "Document", "Location", "Score", "Claim", "Source Passage", "Verified Date"]
        return sections, headers, rows

    @staticmethod
    def _render_csv(headers: List[str], rows: List[List[str]]) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        for r in rows:
            writer.writerow(r)
        return buf.getvalue().encode("utf-8-sig")

    @staticmethod
    def _render_docx(title: str, subtitle: str, sections: List[Dict[str, str]], headers: List[str], rows: List[List[str]]) -> bytes:
        doc = DocxDocument()
        doc.add_heading(title, level=0)
        doc.add_paragraph(f"{subtitle}\nGenerated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")

        for sec in sections[:60]:
            doc.add_heading(sec["heading"], level=2)
            doc.add_paragraph(sec["body"] or "—")

        if rows and headers:
            doc.add_heading("Structured Data & Citation Appendix", level=1)
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            for col_idx, h in enumerate(headers):
                table.rows[0].cells[col_idx].text = str(h)
            for row in rows[:80]:
                cells = table.add_row().cells
                for col_idx, val in enumerate(row[:len(headers)]):
                    cells[col_idx].text = str(val or "")[:300]

        out = io.BytesIO()
        doc.save(out)
        return out.getvalue()

    @staticmethod
    def _render_pdf(title: str, subtitle: str, sections: List[Dict[str, str]], headers: List[str], rows: List[List[str]]) -> bytes:
        pdf = fitz.open()
        page_w, page_h = 595, 842  # A4
        margin = 44
        y = margin
        page = pdf.new_page(width=page_w, height=page_h)

        def ensure_space(needed: float):
            nonlocal page, y
            if y + needed > page_h - margin:
                page = pdf.new_page(width=page_w, height=page_h)
                y = margin

        # Header Block
        page.insert_text((margin, y + 14), title[:85], fontsize=15, fontname="helv", color=(0.12, 0.16, 0.28))
        y += 26
        page.insert_text((margin, y + 10), subtitle[:105], fontsize=9, fontname="helv", color=(0.35, 0.42, 0.52))
        y += 18
        page.draw_line((margin, y), (page_w - margin, y), color=(0.75, 0.78, 0.85), width=0.8)
        y += 14

        for sec in sections[:50]:
            ensure_space(60)
            page.insert_text((margin, y + 10), sec["heading"][:92], fontsize=10.5, fontname="helv", color=(0.18, 0.24, 0.48))
            y += 16

            body_text = (sec["body"] or "").strip()
            rect = fitz.Rect(margin, y, page_w - margin, page_h - margin)
            # Wrap paragraph cleanly using insert_textbox line estimation
            words = body_text.split()
            lines = []
            cur = ""
            for w in words[:280]:
                candidate = f"{cur} {w}".strip()
                if len(candidate) > 95:
                    lines.append(candidate)
                    cur = ""
                else:
                    cur = candidate
            if cur:
                lines.append(cur)

            for line in lines[:18]:
                ensure_space(16)
                page.insert_text((margin, y + 9), line, fontsize=8.8, fontname="helv", color=(0.18, 0.22, 0.28))
                y += 12.5
            y += 8

        if rows and not sections:
            for r in rows[:45]:
                ensure_space(24)
                summary_line = " | ".join(str(x)[:35] for x in r if x)
                page.insert_text((margin, y + 9), summary_line[:105], fontsize=8.5, fontname="helv", color=(0.2, 0.24, 0.3))
                y += 14

        out = pdf.tobytes()
        pdf.close()
        return out


export_service = ExportService()

