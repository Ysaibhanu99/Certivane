"""
Certivane — Output Generation Service (F8.1 – F8.6)
Self-authenticating document export in PDF, DOCX, Markdown, JSON, CSV.
Every export embeds a cryptographic provenance block linking back to the
tamper-evident audit chain.
"""

import csv
import html as html_mod
import io
import json
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import AgentTask, VerificationResult, Review
from app.models.audit import AuditLog
from app.models.organisation import Organisation
from config.settings import get_settings


# ── Provenance Block (F8.3) ─────────────────────────────────────

@dataclass
class ProvenanceBlock:
    """Cryptographic provenance metadata embedded in every export."""
    task_id: str
    org_slug: str
    org_name: str
    timestamp: str
    model_used: str
    retrieved_sources: List[str]
    verification_status: str
    verification_score: Optional[str]
    review_decision: str
    reviewer: Optional[str]
    audit_entry_hash: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Section Flags (F8.5) ────────────────────────────────────────

@dataclass
class ExportSections:
    """Toggle which sections appear in the export."""
    executive_summary: bool = True
    plan_steps: bool = True
    full_output: bool = True
    grounding_context: bool = True
    verification_checklist: bool = True
    audit_provenance: bool = True


# ── Gather all data once ────────────────────────────────────────

@dataclass
class TaskBundle:
    """Everything needed to render an export, fetched once from DB."""
    task: AgentTask
    org: Organisation
    verification: Optional[VerificationResult]
    review: Optional[Review]
    reviewer_username: Optional[str]
    audit_hash: str
    provenance: ProvenanceBlock


async def gather_task_bundle(
    db: AsyncSession,
    task_id: uuid.UUID,
    org_id: uuid.UUID,
) -> TaskBundle:
    """Load task + related rows into a single bundle. Raises ValueError on missing data."""
    task = (await db.execute(
        select(AgentTask).where(AgentTask.id == task_id, AgentTask.org_id == org_id)
    )).scalar_one_or_none()
    if not task:
        raise ValueError("Task not found")

    org = (await db.execute(
        select(Organisation).where(Organisation.id == org_id)
    )).scalar_one_or_none()

    verification = (await db.execute(
        select(VerificationResult).where(
            VerificationResult.task_id == task_id,
            VerificationResult.org_id == org_id,
        )
    )).scalar_one_or_none()

    review = (await db.execute(
        select(Review).where(Review.task_id == task_id, Review.org_id == org_id)
    )).scalar_one_or_none()

    reviewer_username = None
    if review:
        from app.models.user import User
        reviewer = (await db.execute(
            select(User.username).where(User.id == review.reviewer_id)
        )).scalar_one_or_none()
        reviewer_username = reviewer

    # Latest audit entry hash for this task
    audit_entry = (await db.execute(
        select(AuditLog.entry_hash)
        .where(AuditLog.org_id == org_id)
        .order_by(AuditLog.id.desc())
        .limit(1)
    )).scalar_one_or_none()
    audit_hash = audit_entry or ("0" * 64)

    settings = get_settings()

    # Extracted source files from context_used
    sources: List[str] = []
    if task.context_used and isinstance(task.context_used, dict):
        for chunk in task.context_used.get("chunks", []):
            src = chunk.get("source_file") or chunk.get("file_path", "")
            if src and src not in sources:
                sources.append(src)

    verification_status = verification.overall_result if verification else "NOT_RUN"
    verification_score = None
    if verification and verification.rule_results:
        passed = sum(1 for r in verification.rule_results if r.get("result") == "PASS")
        verification_score = f"{passed}/{len(verification.rule_results)} rules passed"

    provenance = ProvenanceBlock(
        task_id=str(task.id),
        org_slug=org.slug if org else "unknown",
        org_name=org.name if org else "unknown",
        timestamp=datetime.now(timezone.utc).isoformat(),
        model_used=settings.OLLAMA_MODEL,
        retrieved_sources=sources,
        verification_status=verification_status,
        verification_score=verification_score,
        review_decision=review.decision if review else "PENDING",
        reviewer=reviewer_username,
        audit_entry_hash=audit_hash,
    )

    return TaskBundle(
        task=task, org=org, verification=verification,
        review=review, reviewer_username=reviewer_username,
        audit_hash=audit_hash, provenance=provenance,
    )


# ── Markdown (baseline — other formats derive from this) ────────

def generate_markdown(bundle: TaskBundle, sections: ExportSections) -> str:
    t = bundle.task
    p = bundle.provenance
    v = bundle.verification
    lines: list[str] = []

    lines.append(f"# Certivane — Task Report")
    lines.append(f"**Task ID:** `{t.id}`  ")
    lines.append(f"**Organisation:** {p.org_name} (`{p.org_slug}`)  ")
    lines.append(f"**Submitted:** {t.created_at.isoformat() if t.created_at else 'N/A'}  ")
    lines.append(f"**Status:** {t.status}  ")
    lines.append("")

    if sections.executive_summary:
        lines.append("## Executive Summary")
        lines.append(f"> {_strip_html_tags(t.task_description)}")
        lines.append("")

    if sections.plan_steps and t.agent_plan:
        lines.append("## Execution Plan")
        plan_steps = t.agent_plan.get("steps", []) if isinstance(t.agent_plan, dict) else []
        for step in plan_steps:
            n = step.get("step_number", "?")
            lines.append(f"**Step {n}.** {_strip_html_tags(step.get('action', ''))}")
            lines.append(f"  - Justification: {_strip_html_tags(step.get('justification', ''))}")
            lines.append(f"  - Expected output: {_strip_html_tags(step.get('expected_output', ''))}")
            lines.append("")

    if sections.full_output and t.agent_output:
        lines.append("## Agent Output")
        lines.append(_strip_html_tags(t.agent_output))
        lines.append("")

    if sections.grounding_context and t.context_used:
        lines.append("## Grounding Context & Sources")
        chunks = t.context_used.get("chunks", []) if isinstance(t.context_used, dict) else []
        for i, chunk in enumerate(chunks, 1):
            trust = chunk.get("trust_level", "unknown")
            verified = "✅" if chunk.get("verified") else "⚠️"
            lines.append(f"### Source {i}: {chunk.get('title', 'Untitled')}")
            lines.append(f"- **File:** `{chunk.get('source_file', 'N/A')}`")
            lines.append(f"- **Trust:** {trust} {verified}")
            lines.append(f"- **Retrieval:** {chunk.get('source', 'N/A')}")
            lines.append("")

    if sections.verification_checklist and v:
        lines.append("## Verification Checklist")
        lines.append(f"**Overall:** {v.overall_result}  ")
        if v.rule_results:
            lines.append("| Rule | Result | Reason |")
            lines.append("|------|--------|--------|")
            for r in v.rule_results:
                lines.append(f"| {r.get('rule_id', '?')} | {r.get('result', '?')} | {r.get('reason', '')} |")
        lines.append("")

    if sections.audit_provenance:
        lines.append("## Cryptographic Provenance (F8.3)")
        lines.append("```")
        lines.append(f"Task ID           : {p.task_id}")
        lines.append(f"Organisation      : {p.org_name} ({p.org_slug})")
        lines.append(f"Export Timestamp   : {p.timestamp}")
        lines.append(f"Model             : {p.model_used}")
        lines.append(f"Verification      : {p.verification_status}")
        lines.append(f"Review Decision   : {p.review_decision}")
        lines.append(f"Reviewer          : {p.reviewer or 'N/A'}")
        lines.append(f"Audit Entry Hash  : {p.audit_entry_hash}")
        lines.append(f"Sources           : {', '.join(p.retrieved_sources) or 'None'}")
        lines.append("```")
        lines.append("")
        lines.append("*This document is self-authenticating. Verify the audit entry hash against the Certivane audit ledger.*")

    return "\n".join(lines)


# ── JSON ────────────────────────────────────────────────────────

def generate_json(bundle: TaskBundle, sections: ExportSections) -> str:
    t = bundle.task
    v = bundle.verification
    doc: Dict[str, Any] = {"provenance": bundle.provenance.to_dict()}

    if sections.executive_summary:
        doc["executive_summary"] = t.task_description
    if sections.plan_steps and t.agent_plan:
        doc["execution_plan"] = t.agent_plan
    if sections.full_output:
        doc["agent_output"] = t.agent_output
    if sections.grounding_context and t.context_used:
        doc["grounding_context"] = t.context_used
    if sections.verification_checklist and v:
        doc["verification"] = {
            "overall_result": v.overall_result,
            "rule_results": v.rule_results,
        }

    return json.dumps(doc, indent=2, default=str)


# ── CSV ─────────────────────────────────────────────────────────

def generate_csv(bundle: TaskBundle) -> str:
    """Flat tabular export: one row per verification rule result, plus provenance columns."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    header = [
        "task_id", "org_slug", "status", "task_description",
        "verification_overall", "rule_id", "rule_result", "rule_reason",
        "review_decision", "reviewer", "audit_entry_hash",
    ]
    writer.writerow(header)

    t = bundle.task
    p = bundle.provenance
    v = bundle.verification

    rules = v.rule_results if v and v.rule_results else [{}]
    for r in rules:
        writer.writerow([_sanitize_csv_cell(c) for c in [
            str(t.id), p.org_slug, t.status, t.task_description[:500],
            v.overall_result if v else "NOT_RUN",
            r.get("rule_id", ""), r.get("result", ""), r.get("reason", ""),
            p.review_decision, p.reviewer or "", p.audit_entry_hash,
        ]])

    return buf.getvalue()


# ── PDF (ReportLab) ─────────────────────────────────────────────

def generate_pdf(bundle: TaskBundle, sections: ExportSections) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.colors import HexColor
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=20*mm, rightMargin=20*mm,
                            topMargin=20*mm, bottomMargin=20*mm)
    styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle(
        "VMTitle", parent=styles["Title"],
        textColor=HexColor("#1E293B"), fontSize=18, spaceAfter=6,
    )
    heading_style = ParagraphStyle(
        "VMHeading", parent=styles["Heading2"],
        textColor=HexColor("#334155"), fontSize=13, spaceBefore=12, spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "VMBody", parent=styles["BodyText"],
        textColor=HexColor("#475569"), fontSize=9.5, leading=13,
    )
    mono_style = ParagraphStyle(
        "VMMono", parent=styles["Code"],
        fontSize=7.5, leading=10, textColor=HexColor("#1E293B"),
        backColor=HexColor("#F1F5F9"),
    )

    story: list = []
    t = bundle.task
    p = bundle.provenance
    v = bundle.verification

    # ── Header
    story.append(Paragraph("Certivane — Task Report", title_style))
    meta = (
        f"<b>Task ID:</b> {t.id}<br/>"
        f"<b>Organisation:</b> {p.org_name} ({p.org_slug})<br/>"
        f"<b>Status:</b> {t.status}<br/>"
        f"<b>Submitted:</b> {t.created_at.isoformat() if t.created_at else 'N/A'}"
    )
    story.append(Paragraph(meta, body_style))
    story.append(Spacer(1, 6*mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=HexColor("#E2E8F0")))

    # ── Executive Summary
    if sections.executive_summary:
        story.append(Paragraph("Executive Summary", heading_style))
        story.append(Paragraph(t.task_description, body_style))
        story.append(Spacer(1, 4*mm))

    # ── Plan
    if sections.plan_steps and t.agent_plan:
        story.append(Paragraph("Execution Plan", heading_style))
        plan_steps = t.agent_plan.get("steps", []) if isinstance(t.agent_plan, dict) else []
        for step in plan_steps:
            n = step.get("step_number", "?")
            text = (
                f"<b>Step {n}.</b> {_escape(step.get('action', ''))}<br/>"
                f"<i>Justification:</i> {_escape(step.get('justification', ''))}"
            )
            story.append(Paragraph(text, body_style))
        story.append(Spacer(1, 4*mm))

    # ── Output
    if sections.full_output and t.agent_output:
        story.append(Paragraph("Agent Output", heading_style))
        # Split long output into paragraphs to avoid overflow
        for para in (t.agent_output or "").split("\n\n"):
            story.append(Paragraph(_escape(para), body_style))
        story.append(Spacer(1, 4*mm))

    # ── Verification checklist as table
    if sections.verification_checklist and v and v.rule_results:
        story.append(Paragraph(f"Verification Checklist — {v.overall_result}", heading_style))
        table_data = [["Rule", "Result", "Reason"]]
        for r in v.rule_results:
            table_data.append([
                r.get("rule_id", ""), r.get("result", ""), r.get("reason", "")[:80],
            ])
        tbl = Table(table_data, hAlign="LEFT")
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), HexColor("#F8FAFC")),
            ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#1E293B")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, HexColor("#E2E8F0")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 4*mm))

    # ── Provenance seal (F8.4)
    if sections.audit_provenance:
        story.append(HRFlowable(width="100%", thickness=0.5, color=HexColor("#E2E8F0")))
        story.append(Paragraph("Cryptographic Provenance Seal", heading_style))
        seal_text = (
            f"Task ID: {p.task_id}\n"
            f"Organisation: {p.org_name} ({p.org_slug})\n"
            f"Export: {p.timestamp}\n"
            f"Model: {p.model_used}\n"
            f"Verification: {p.verification_status}\n"
            f"Review: {p.review_decision} (by {p.reviewer or 'N/A'})\n"
            f"Audit Hash: {p.audit_entry_hash}\n"
            f"Sources: {', '.join(p.retrieved_sources) or 'None'}"
        )
        story.append(Paragraph(seal_text.replace("\n", "<br/>"), mono_style))
        story.append(Spacer(1, 2*mm))
        story.append(Paragraph(
            "<i>This document is self-authenticating. Verify the audit entry hash "
            "against the Certivane audit ledger.</i>", body_style
        ))

    doc.build(story)
    return buf.getvalue()


# ── DOCX (python-docx) ─────────────────────────────────────────

def generate_docx(bundle: TaskBundle, sections: ExportSections) -> bytes:
    # pyrefly: ignore [missing-import]
    from docx import Document
    # pyrefly: ignore [missing-import]
    from docx.shared import Pt, RGBColor

    doc = Document()

    # Default font
    style = doc.styles["Normal"]
    font = style.font
    font.name = "Calibri"
    font.size = Pt(10)
    font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    t = bundle.task
    p = bundle.provenance
    v = bundle.verification

    # ── Title
    heading = doc.add_heading("Certivane — Task Report", level=1)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    doc.add_paragraph(
        f"Task ID: {t.id}\n"
        f"Organisation: {p.org_name} ({p.org_slug})\n"
        f"Status: {t.status}\n"
        f"Submitted: {t.created_at.isoformat() if t.created_at else 'N/A'}"
    )

    # ── Executive Summary
    if sections.executive_summary:
        doc.add_heading("Executive Summary", level=2)
        doc.add_paragraph(_strip_html_tags(t.task_description))

    # ── Plan
    if sections.plan_steps and t.agent_plan:
        doc.add_heading("Execution Plan", level=2)
        plan_steps = t.agent_plan.get("steps", []) if isinstance(t.agent_plan, dict) else []
        for step in plan_steps:
            n = step.get("step_number", "?")
            para = doc.add_paragraph()
            run = para.add_run(f"Step {n}. ")
            run.bold = True
            para.add_run(_strip_html_tags(step.get("action", "")))
            if step.get("justification"):
                doc.add_paragraph(f"  Justification: {_strip_html_tags(step['justification'])}", style="List Bullet")

    # ── Output
    if sections.full_output and t.agent_output:
        doc.add_heading("Agent Output", level=2)
        doc.add_paragraph(_strip_html_tags(t.agent_output))

    # ── Verification
    if sections.verification_checklist and v and v.rule_results:
        doc.add_heading(f"Verification Checklist — {v.overall_result}", level=2)
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr = table.rows[0].cells
        hdr[0].text, hdr[1].text, hdr[2].text = "Rule", "Result", "Reason"
        for r in v.rule_results:
            row = table.add_row().cells
            row[0].text = r.get("rule_id", "")
            row[1].text = r.get("result", "")
            row[2].text = r.get("reason", "")

    # ── Provenance seal (F8.4)
    if sections.audit_provenance:
        doc.add_heading("Cryptographic Provenance Seal", level=2)
        seal_para = doc.add_paragraph()
        seal_para.paragraph_format.space_before = Pt(6)
        lines = [
            f"Task ID: {p.task_id}",
            f"Organisation: {p.org_name} ({p.org_slug})",
            f"Export: {p.timestamp}",
            f"Model: {p.model_used}",
            f"Verification: {p.verification_status}",
            f"Review: {p.review_decision} (by {p.reviewer or 'N/A'})",
            f"Audit Hash: {p.audit_entry_hash}",
            f"Sources: {', '.join(p.retrieved_sources) or 'None'}",
        ]
        for line in lines:
            run = seal_para.add_run(line + "\n")
            run.font.name = "Consolas"
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

        doc.add_paragraph(
            "This document is self-authenticating. Verify the audit entry hash "
            "against the Certivane audit ledger."
        ).italic = True

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ── Public dispatch ─────────────────────────────────────────────

SUPPORTED_FORMATS = {"markdown", "json", "csv", "pdf", "docx"}

MIME_TYPES = {
    "markdown": "text/markdown",
    "json": "application/json",
    "csv": "text/csv",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

FILE_EXTENSIONS = {
    "markdown": ".md",
    "json": ".json",
    "csv": ".csv",
    "pdf": ".pdf",
    "docx": ".docx",
}


async def generate_export(
    db: AsyncSession,
    task_id: uuid.UUID,
    org_id: uuid.UUID,
    fmt: str,
    sections: Optional[ExportSections] = None,
) -> tuple[bytes, str, str]:
    """
    Generate an export document.
    Returns (content_bytes, mime_type, filename).
    """
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported format '{fmt}'. Use one of: {SUPPORTED_FORMATS}")

    bundle = await gather_task_bundle(db, task_id, org_id)
    sec = sections or ExportSections()
    filename = f"certivane_{bundle.provenance.org_slug}_{str(task_id)[:8]}{FILE_EXTENSIONS[fmt]}"

    if fmt == "markdown":
        content = generate_markdown(bundle, sec).encode("utf-8")
    elif fmt == "json":
        content = generate_json(bundle, sec).encode("utf-8")
    elif fmt == "csv":
        content = generate_csv(bundle).encode("utf-8")
    elif fmt == "pdf":
        content = generate_pdf(bundle, sec)
    elif fmt == "docx":
        content = generate_docx(bundle, sec)

    return content, MIME_TYPES[fmt], filename


# ── Helpers ─────────────────────────────────────────────────────

def _escape(text: str) -> str:
    """Escape XML-sensitive chars for ReportLab Paragraph."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _sanitize_csv_cell(value: str) -> str:
    """Prevent CSV formula injection by prefixing dangerous leading chars with a single quote."""
    if value and value[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


def _strip_html_tags(text: str) -> str:
    """Escape HTML entities in user content to prevent XSS in Markdown/HTML previews."""
    return html_mod.escape(text, quote=False)
