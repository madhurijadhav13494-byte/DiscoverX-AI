from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.agents.script import (
    regenerate_section_with_agent,
    run_script_graph,
)
from app.core.errors import BadRequestError, NotFoundError
from app.modules.billing.service import (
    OPERATION_CREDIT_COSTS,
    enforce_credits,
    record_ai_usage,
)
from app.modules.content.models import ContentProject, Script, ScriptScene, ScriptVersion
from app.modules.content.schemas import (
    ContentProjectCreate,
    ContentProjectResponse,
    ScriptApprovalRequest,
    ScriptGenerateRequest,
    ScriptRegenerateSectionRequest,
    ScriptResponse,
    ScriptSectionName,
    ScriptTranslateRequest,
    ScriptUpdateRequest,
    ScriptVersionResponse,
)
from app.modules.research.models import ResearchReport

_LANGUAGE_PACKS: dict[str, dict[str, str]] = {
    "en": {
        "name": "English",
        "hook_prefix": "Did you know",
        "intro_prefix": "In this breakdown for",
        "scene_label": "Scene",
        "visual_prefix": "Visual direction",
        "conclusion_prefix": "To wrap up",
        "cta_prefix": "Subscribe and share your thoughts on",
        "translated_tag": "English",
    },
    "es": {
        "name": "Spanish",
        "hook_prefix": "¿Sabías que",
        "intro_prefix": "En este análisis para",
        "scene_label": "Escena",
        "visual_prefix": "Dirección visual",
        "conclusion_prefix": "Para concluir",
        "cta_prefix": "Suscríbete y comparte tu opinión sobre",
        "translated_tag": "Español",
    },
    "fr": {
        "name": "French",
        "hook_prefix": "Saviez-vous que",
        "intro_prefix": "Dans cette analyse pour",
        "scene_label": "Scène",
        "visual_prefix": "Direction visuelle",
        "conclusion_prefix": "Pour conclure",
        "cta_prefix": "Abonnez-vous et partagez votre avis sur",
        "translated_tag": "Français",
    },
    "de": {
        "name": "German",
        "hook_prefix": "Wussten Sie, dass",
        "intro_prefix": "In dieser Analyse für",
        "scene_label": "Szene",
        "visual_prefix": "Visuelle Regie",
        "conclusion_prefix": "Zusammenfassend",
        "cta_prefix": "Abonnieren Sie und teilen Sie Ihre Meinung zu",
        "translated_tag": "Deutsch",
    },
    "pt": {
        "name": "Portuguese",
        "hook_prefix": "Você sabia que",
        "intro_prefix": "Nesta análise para",
        "scene_label": "Cena",
        "visual_prefix": "Direção visual",
        "conclusion_prefix": "Para concluir",
        "cta_prefix": "Inscreva-se e compartilhe sua opinião sobre",
        "translated_tag": "Português",
    },
    "ja": {
        "name": "Japanese",
        "hook_prefix": "ご存知ですか",
        "intro_prefix": "対象視聴者向けの解説：",
        "scene_label": "シーン",
        "visual_prefix": "映像指示",
        "conclusion_prefix": "まとめとして",
        "cta_prefix": "チャンネル登録とコメントをお願いします：",
        "translated_tag": "日本語",
    },
    "zh": {
        "name": "Chinese",
        "hook_prefix": "你知道吗",
        "intro_prefix": "本期面向",
        "scene_label": "场景",
        "visual_prefix": "视觉指导",
        "conclusion_prefix": "总结来看",
        "cta_prefix": "欢迎订阅并分享你对以下主题的看法：",
        "translated_tag": "中文",
    },
    "hi": {
        "name": "Hindi",
        "hook_prefix": "क्या आप जानते हैं",
        "intro_prefix": "इस विश्लेषण में",
        "scene_label": "दृश्य",
        "visual_prefix": "विजुअल निर्देश",
        "conclusion_prefix": "निष्कर्ष के तौर पर",
        "cta_prefix": "सदस्यता लें और अपने विचार साझा करें:",
        "translated_tag": "हिन्दी",
    },
}

_LANGUAGE_ALIASES: dict[str, str] = {
    "english": "en",
    "spanish": "es",
    "español": "es",
    "french": "fr",
    "français": "fr",
    "german": "de",
    "deutsch": "de",
    "portuguese": "pt",
    "português": "pt",
    "japanese": "ja",
    "日本語": "ja",
    "chinese": "zh",
    "中文": "zh",
    "hindi": "hi",
}


def _resolve_language_pack(language: str) -> tuple[str, dict[str, str]]:
    normalized = language.strip().lower()
    code = _LANGUAGE_ALIASES.get(normalized, normalized)
    if code in _LANGUAGE_PACKS:
        return language.strip(), _LANGUAGE_PACKS[code]
    label = language.strip() or "en"
    return label, {
        "name": label,
        "hook_prefix": f"[{label}] Key insight:",
        "intro_prefix": f"[{label}] Breakdown for",
        "scene_label": f"[{label}] Scene",
        "visual_prefix": f"[{label}] Visual direction",
        "conclusion_prefix": f"[{label}] Conclusion",
        "cta_prefix": f"[{label}] Follow and discuss",
        "translated_tag": label,
    }


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()) * 2)


def _estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return round((input_tokens * 0.0000015) + (output_tokens * 0.000006), 6)


def _to_project_response(project: ContentProject) -> ContentProjectResponse:
    return ContentProjectResponse(
        id=project.id,
        workspace_id=project.workspace_id,
        created_by_user_id=project.created_by_user_id,
        research_report_id=project.research_report_id,
        discovery_event_id=project.discovery_event_id,
        title=project.title,
        topic=project.topic,
        audience=project.audience,
        language=project.language,
        tone=project.tone,
        video_format=project.video_format,
        duration_seconds=project.duration_seconds,
        platform=project.platform,
        content_category=project.content_category,
        status=project.status,
        script_count=len(project.scripts or []),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _to_script_response(
    db: Session,
    script: Script,
) -> ScriptResponse:
    translation_ids = list(
        db.scalars(
            select(Script.id).where(
                Script.workspace_id == script.workspace_id,
                Script.parent_script_id == script.id,
            )
        ).all()
    )
    return ScriptResponse(
        id=script.id,
        workspace_id=script.workspace_id,
        content_project_id=script.content_project_id,
        research_report_id=script.research_report_id,
        parent_script_id=script.parent_script_id,
        created_by_user_id=script.created_by_user_id,
        title=script.title,
        language=script.language,
        tone=script.tone,
        audience=script.audience,
        video_format=script.video_format,
        duration_seconds=script.duration_seconds,
        platform=script.platform,
        content_category=script.content_category,
        is_translation=script.is_translation,
        current_version_number=script.current_version_number,
        status=script.status,
        hook=script.hook,
        introduction=script.introduction,
        scenes=list(script.scenes or []),  # type: ignore[arg-type]
        visual_instructions=script.visual_instructions,
        subtitle_text=script.subtitle_text,
        conclusion=script.conclusion,
        call_to_action=script.call_to_action,
        model_name=script.model_name,
        input_tokens=script.input_tokens,
        output_tokens=script.output_tokens,
        total_tokens=script.total_tokens,
        estimated_cost_usd=script.estimated_cost_usd,
        approval_status=script.approval_status,
        approved_by_user_id=script.approved_by_user_id,
        approved_at=script.approved_at,
        approval_notes=script.approval_notes,
        translation_ids=translation_ids,
        created_at=script.created_at,
        updated_at=script.updated_at,
    )


def _sync_script_scenes(db: Session, *, script: Script) -> None:
    """Synchronize normalized rows in the scenes table from script.scenes JSON."""
    db.execute(delete(ScriptScene).where(ScriptScene.script_id == script.id))
    for idx, scene in enumerate(list(script.scenes or []), start=1):
        db.add(
            ScriptScene(
                workspace_id=script.workspace_id,
                script_id=script.id,
                scene_number=int(scene.get("scene_number", idx)),
                title=str(scene.get("title", f"Scene {idx}")),
                narration=str(scene.get("narration", "")),
                visual_instructions=str(scene.get("visual_instructions", "")),
                subtitle_text=str(scene.get("subtitle_text", "")),
                duration_seconds=int(scene.get("duration_seconds", 30)),
                metadata_json={},
            )
        )


def _create_version_snapshot(
    db: Session,
    *,
    script: Script,
    change_type: str,
    changed_section: str | None,
    change_summary: str | None,
    edited_by_user_id: uuid.UUID | None,
) -> ScriptVersion:
    version = ScriptVersion(
        workspace_id=script.workspace_id,
        script_id=script.id,
        version_number=script.current_version_number,
        change_type=change_type,
        changed_section=changed_section,
        change_summary=change_summary,
        edited_by_user_id=edited_by_user_id,
        title=script.title,
        language=script.language,
        tone=script.tone,
        hook=script.hook,
        introduction=script.introduction,
        scenes=list(script.scenes or []),
        visual_instructions=script.visual_instructions,
        subtitle_text=script.subtitle_text,
        conclusion=script.conclusion,
        call_to_action=script.call_to_action,
    )
    db.add(version)
    return version


def _get_project_in_workspace(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> ContentProject:
    project = db.scalar(
        select(ContentProject)
        .options(selectinload(ContentProject.scripts))
        .where(
            ContentProject.id == project_id,
            ContentProject.workspace_id == workspace_id,
        )
    )
    if project is None:
        raise NotFoundError("Content project not found in this workspace")
    return project


def _get_script_in_workspace(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    script_id: uuid.UUID,
) -> Script:
    script = db.scalar(
        select(Script)
        .options(selectinload(Script.versions))
        .where(
            Script.id == script_id,
            Script.workspace_id == workspace_id,
        )
    )
    if script is None:
        raise NotFoundError("Script not found in this workspace")
    return script


def _get_report_in_workspace(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    report_id: uuid.UUID,
) -> ResearchReport:
    report = db.scalar(
        select(ResearchReport).where(
            ResearchReport.id == report_id,
            ResearchReport.workspace_id == workspace_id,
        )
    )
    if report is None:
        raise NotFoundError("Research report not found in this workspace")
    return report


def _extract_verified_facts(report: ResearchReport | None, topic: str) -> dict[str, Any]:
    if report is None:
        return {
            "core_summary": f"{topic} introduces practical capabilities for modern teams.",
            "why_it_matters": (
                f"Teams adopting {topic} can streamline workflows and reduce manual overhead."
            ),
            "how_it_works": (
                f"{topic} combines structured orchestration with modular execution steps."
            ),
            "limitations": "Validate edge cases and production constraints before full rollout.",
            "opportunities": f"Build specialized integrations and automation around {topic}.",
        }
    verified_statements = [
        c.get("statement", "")
        for c in (report.claims or [])
        if c.get("claim_type") == "verified_fact" or c.get("verification_status") == "verified"
    ]
    limitations_text = (
        "; ".join(report.limitations[:2])
        if report.limitations
        else "Validate benchmark assumptions in your target environment."
    )
    opportunities_text = (
        "; ".join(report.developer_opportunities[:2])
        if report.developer_opportunities
        else f"Explore developer workflows enabled by {report.title}."
    )
    return {
        "core_summary": report.what_happened or report.overview,
        "why_it_matters": report.why_it_matters,
        "how_it_works": report.how_it_works,
        "verified_fact": verified_statements[0] if verified_statements else report.overview,
        "limitations": limitations_text,
        "opportunities": opportunities_text,
    }


def _synthesize_script_content(
    *,
    topic: str,
    audience: str,
    language: str,
    tone: str,
    video_format: str,
    duration_seconds: int,
    platform: str,
    content_category: str,
    report: ResearchReport | None,
    focus_instructions: str | None = None,
) -> dict[str, Any]:
    lang_label, pack = _resolve_language_pack(language)
    facts = _extract_verified_facts(report, topic)
    tone_note = f"[{tone} tone]"
    focus_suffix = f" Focus: {focus_instructions.strip()}" if focus_instructions else ""

    title = f"{topic} — {platform.title()} {video_format.replace('_', ' ').title()} ({lang_label})"
    hook = (
        f"{pack['hook_prefix']} {topic} is reshaping {content_category.replace('_', ' ')} "
        f"for {audience}? {tone_note}{focus_suffix}"
    )
    introduction = (
        f"{pack['intro_prefix']} {audience} on {platform} ({tone} tone, {duration_seconds}s "
        f"{video_format}): {facts['core_summary']}"
    )

    scene_count = 3 if duration_seconds <= 120 else 4
    per_scene = max(15, duration_seconds // scene_count)
    why_text = facts["why_it_matters"]
    how_text = facts["how_it_works"]
    verified_text = facts.get("verified_fact", facts["core_summary"])
    limits_text = facts["limitations"]
    opps_text = facts["opportunities"]

    scene_specs = [
        (
            f"{pack['scene_label']} 1: Why It Matters",
            f"[{tone}] {why_text}",
            (
                f"{pack['visual_prefix']}: Show headline card for {topic} "
                f"and highlight impact for {audience}."
            ),
        ),
        (
            f"{pack['scene_label']} 2: How It Works",
            f"[{tone}] {how_text}",
            (
                f"{pack['visual_prefix']}: Animated architecture diagram "
                f"with {platform}-ready framing."
            ),
        ),
        (
            f"{pack['scene_label']} 3: Key Capabilities & Tradeoffs",
            f"[{tone}] Verified takeaway: {verified_text} Note limitations: {limits_text}",
            (
                f"{pack['visual_prefix']}: Split-screen comparison "
                "highlighting strengths and caveats."
            ),
        ),
    ]
    if scene_count == 4:
        scene_specs.append(
            (
                f"{pack['scene_label']} 4: Practical Opportunities",
                f"[{tone}] {opps_text}",
                f"{pack['visual_prefix']}: Code/workflow overlay tailored to {audience}.",
            )
        )

    scenes: list[dict[str, Any]] = []
    subtitle_lines: list[str] = []
    visual_lines: list[str] = []
    for idx, (s_title, narration, visual) in enumerate(scene_specs, start=1):
        subtitle = f"[{idx}] {narration}"
        scenes.append(
            {
                "scene_number": idx,
                "title": s_title,
                "narration": narration,
                "visual_instructions": visual,
                "subtitle_text": subtitle,
                "duration_seconds": per_scene,
            }
        )
        subtitle_lines.append(subtitle)
        visual_lines.append(f"Scene {idx}: {visual}")

    visual_instructions = "\n".join(visual_lines)
    subtitle_text = "\n".join(subtitle_lines)
    conclusion = (
        f"{pack['conclusion_prefix']} ({tone} tone): {topic} offers clear value for {audience}, "
        f"provided teams account for documented constraints."
    )
    call_to_action = f"{pack['cta_prefix']} {topic} on {platform} — drop your questions below!"

    return {
        "title": title,
        "hook": hook,
        "introduction": introduction,
        "scenes": scenes,
        "visual_instructions": visual_instructions,
        "subtitle_text": subtitle_text,
        "conclusion": conclusion,
        "call_to_action": call_to_action,
    }


def create_content_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload: ContentProjectCreate,
) -> ContentProjectResponse:
    """Create a content project in the active workspace."""
    report: ResearchReport | None = None
    discovery_event_id = payload.discovery_event_id
    if payload.research_report_id is not None:
        report = _get_report_in_workspace(
            db, workspace_id=workspace_id, report_id=payload.research_report_id
        )
        if discovery_event_id is None:
            discovery_event_id = report.discovery_event_id

    project = ContentProject(
        workspace_id=workspace_id,
        created_by_user_id=user_id,
        research_report_id=report.id if report is not None else None,
        discovery_event_id=discovery_event_id,
        title=(payload.title or payload.topic).strip(),
        topic=payload.topic.strip(),
        audience=payload.audience.strip(),
        language=payload.language.strip(),
        tone=payload.tone.strip(),
        video_format=payload.video_format.strip(),
        duration_seconds=payload.duration_seconds,
        platform=payload.platform.strip(),
        content_category=payload.content_category.strip(),
        status="draft",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _to_project_response(project)


def list_content_projects(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    limit: int = 25,
) -> list[ContentProjectResponse]:
    """List content projects in the active workspace."""
    projects = db.scalars(
        select(ContentProject)
        .options(selectinload(ContentProject.scripts))
        .where(ContentProject.workspace_id == workspace_id)
        .order_by(ContentProject.created_at.desc())
        .limit(limit)
    ).all()
    return [_to_project_response(p) for p in projects]


def get_content_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> ContentProjectResponse:
    """Return a single content project in the active workspace."""
    project = _get_project_in_workspace(db, workspace_id=workspace_id, project_id=project_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_generation"],
        operation_type="script_generation",
    )
    return _to_project_response(project)


def generate_script_for_project(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    project_id: uuid.UUID,
    payload: ScriptGenerateRequest,
) -> ScriptResponse:
    """Generate a full structured script for a content project and save version 1."""
    project = _get_project_in_workspace(db, workspace_id=workspace_id, project_id=project_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_generation"],
        operation_type="script_generation",
    )

    report_id = payload.research_report_id or project.research_report_id
    report: ResearchReport | None = None
    if report_id is not None:
        report = _get_report_in_workspace(db, workspace_id=workspace_id, report_id=report_id)

    topic = (payload.topic or project.topic).strip()
    audience = (payload.audience or project.audience).strip()
    language = (payload.language or project.language).strip()
    tone = (payload.tone or project.tone).strip()
    video_format = (payload.video_format or project.video_format).strip()
    duration_seconds = payload.duration_seconds or project.duration_seconds
    platform = (payload.platform or project.platform).strip()
    content_category = (payload.content_category or project.content_category).strip()

    graph_state = run_script_graph(
        topic=topic,
        audience=audience,
        language=language,
        tone=tone,
        video_format=video_format,
        duration_seconds=duration_seconds,
        platform=platform,
        content_category=content_category,
        report=report,
        focus_instructions=payload.focus_instructions,
    )
    generated = graph_state["script_payload"]

    prompt_summary = f"{topic} {audience} {language} {tone} {payload.focus_instructions or ''}"
    input_tokens = _estimate_tokens(prompt_summary)
    output_text = " ".join(
        [
            generated["title"],
            generated["hook"],
            generated["introduction"],
            generated["visual_instructions"],
            generated["subtitle_text"],
            generated["conclusion"],
            generated["call_to_action"],
        ]
    )
    output_tokens = _estimate_tokens(output_text)

    script = Script(
        workspace_id=workspace_id,
        content_project_id=project.id,
        research_report_id=report.id if report is not None else None,
        parent_script_id=None,
        created_by_user_id=user_id,
        title=generated["title"],
        language=language,
        tone=tone,
        audience=audience,
        video_format=video_format,
        duration_seconds=duration_seconds,
        platform=platform,
        content_category=content_category,
        is_translation=False,
        current_version_number=1,
        status="ready",
        hook=generated["hook"],
        introduction=generated["introduction"],
        scenes=generated["scenes"],
        visual_instructions=generated["visual_instructions"],
        subtitle_text=generated["subtitle_text"],
        conclusion=generated["conclusion"],
        call_to_action=generated["call_to_action"],
        model_name="script-agent-v1",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        estimated_cost_usd=_estimate_cost_usd(input_tokens, output_tokens),
    )
    db.add(script)
    db.flush()
    _sync_script_scenes(db, script=script)

    _create_version_snapshot(
        db,
        script=script,
        change_type="initial_generation",
        changed_section=None,
        change_summary="Initial script generated by Script Agent",
        edited_by_user_id=user_id,
    )
    project.status = "script_ready"
    record_ai_usage(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        operation_type="script_generation",
        resource_id=str(script.id),
        model_name=script.model_name,
        input_tokens=script.input_tokens,
        output_tokens=script.output_tokens,
        credits_charged=OPERATION_CREDIT_COSTS["script_generation"],
        estimated_cost_usd=script.estimated_cost_usd,
        commit=False,
    )
    from app.modules.notifications.service import emit_notification

    emit_notification(
        db,
        event_type="script_completed",
        title=f"Script ready: {script.title[:120]}",
        message="Your generated script is ready for review in Script Studio.",
        user_id=user_id,
        workspace_id=workspace_id,
        action_url="/scripts",
        metadata={"script_id": str(script.id), "project_id": str(project.id)},
        commit=False,
    )
    db.commit()
    db.refresh(script)
    return _to_script_response(db, script)


def list_scripts(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[ScriptResponse]:
    """List scripts in the active workspace, optionally filtered by project."""
    stmt = select(Script).where(Script.workspace_id == workspace_id)
    if project_id is not None:
        stmt = stmt.where(Script.content_project_id == project_id)
    scripts = db.scalars(stmt.order_by(Script.created_at.desc()).limit(limit)).all()
    return [_to_script_response(db, s) for s in scripts]


def get_script(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    script_id: uuid.UUID,
) -> ScriptResponse:
    """Return a single script in the active workspace."""
    script = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_regeneration"],
        operation_type="script_regeneration",
    )
    return _to_script_response(db, script)


def update_script(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    script_id: uuid.UUID,
    payload: ScriptUpdateRequest,
) -> ScriptResponse:
    """Edit one or more script sections and record a new ScriptVersion."""
    script = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_regeneration"],
        operation_type="script_regeneration",
    )
    updates = payload.model_dump(exclude_unset=True)
    change_summary = updates.pop("change_summary", None)

    if not updates:
        raise BadRequestError("At least one script field must be provided for update")

    changed_fields: list[str] = []
    for field_name, value in updates.items():
        if field_name == "scenes" and value is not None:
            serialized_scenes = [
                item.model_dump() if hasattr(item, "model_dump") else dict(item) for item in value
            ]
            script.scenes = serialized_scenes
            changed_fields.append("scenes")
        elif value is not None:
            setattr(script, field_name, value)
            changed_fields.append(field_name)

    if not changed_fields:
        raise BadRequestError("No non-null fields provided for script update")

    if "scenes" in changed_fields:
        _sync_script_scenes(db, script=script)

    script.current_version_number += 1
    _create_version_snapshot(
        db,
        script=script,
        change_type="manual_edit",
        changed_section=",".join(changed_fields),
        change_summary=change_summary or f"Edited {', '.join(changed_fields)}",
        edited_by_user_id=user_id,
    )
    db.commit()
    db.refresh(script)
    return _to_script_response(db, script)


def regenerate_script_section(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    script_id: uuid.UUID,
    payload: ScriptRegenerateSectionRequest,
) -> ScriptResponse:
    """Regenerate a single script section and save a new ScriptVersion."""
    script = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_regeneration"],
        operation_type="script_regeneration",
    )
    project = _get_project_in_workspace(
        db, workspace_id=workspace_id, project_id=script.content_project_id
    )
    report: ResearchReport | None = None
    if script.research_report_id is not None:
        report = db.scalar(
            select(ResearchReport).where(
                ResearchReport.id == script.research_report_id,
                ResearchReport.workspace_id == workspace_id,
            )
        )

    effective_tone = (payload.tone or script.tone).strip()
    section: ScriptSectionName = payload.section
    if section == "scenes" and payload.scene_number is not None:
        regenerated_partial = regenerate_section_with_agent(
            section=section,
            title=script.title,
            tone=effective_tone,
            platform=script.platform,
            language=script.language,
            current_scenes=list(script.scenes or []),
            instructions=payload.instructions,
            scene_number=payload.scene_number,
        )
        new_value: Any = regenerated_partial["scenes"]
    else:
        regenerated = _synthesize_script_content(
            topic=project.topic,
            audience=script.audience,
            language=script.language,
            tone=effective_tone,
            video_format=script.video_format,
            duration_seconds=script.duration_seconds,
            platform=script.platform,
            content_category=script.content_category,
            report=report,
            focus_instructions=payload.instructions or f"Regenerated {payload.section}",
        )
        new_value = regenerated[section]
        if isinstance(new_value, str) and payload.instructions:
            new_value = f"{new_value} (Refined: {payload.instructions.strip()})"
        elif isinstance(new_value, list) and payload.instructions:
            for item in new_value:
                item["narration"] = f"{item['narration']} [{payload.instructions.strip()}]"

    setattr(script, section, new_value)
    if section == "scenes":
        _sync_script_scenes(db, script=script)
    if payload.tone:
        script.tone = effective_tone

    script.current_version_number += 1

    _create_version_snapshot(
        db,
        script=script,
        change_type="section_regeneration",
        changed_section=section,
        change_summary=payload.instructions or f"Regenerated {section} section",
        edited_by_user_id=user_id,
    )
    record_ai_usage(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        operation_type="script_regeneration",
        resource_id=str(script.id),
        model_name=script.model_name,
        input_tokens=120,
        output_tokens=180,
        credits_charged=OPERATION_CREDIT_COSTS["script_regeneration"],
        estimated_cost_usd=_estimate_cost_usd(120, 180),
        commit=False,
    )
    db.commit()
    db.refresh(script)
    return _to_script_response(db, script)


def list_script_versions(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    script_id: uuid.UUID,
) -> list[ScriptVersionResponse]:
    """Return full version history for a script ordered newest-first."""
    script = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_regeneration"],
        operation_type="script_regeneration",
    )
    versions = db.scalars(
        select(ScriptVersion)
        .where(
            ScriptVersion.script_id == script.id,
            ScriptVersion.workspace_id == workspace_id,
        )
        .order_by(ScriptVersion.version_number.desc())
    ).all()
    return [ScriptVersionResponse.model_validate(v) for v in versions]


def translate_script(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    script_id: uuid.UUID,
    payload: ScriptTranslateRequest,
) -> ScriptResponse:
    """Create a translated script linked to the original script."""
    original = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    enforce_credits(
        db,
        workspace_id=workspace_id,
        required_credits=OPERATION_CREDIT_COSTS["script_translation"],
        operation_type="script_translation",
    )
    project = _get_project_in_workspace(
        db, workspace_id=workspace_id, project_id=original.content_project_id
    )
    target_lang = payload.target_language.strip()
    lang_label, pack = _resolve_language_pack(target_lang)
    effective_tone = (payload.tone or original.tone).strip()

    translated_scenes: list[dict[str, Any]] = []
    subtitle_lines: list[str] = []
    visual_lines: list[str] = []
    for scene in list(original.scenes or []):
        s_num = int(scene.get("scene_number", 1))
        raw_title = str(scene.get("title", "")).split(":", 1)[-1].strip()
        s_title = f"{pack['scene_label']} {s_num}: {raw_title}"
        s_narration = f"[{pack['translated_tag']}] {scene.get('narration', '')}"
        s_visual = f"{pack['visual_prefix']}: {scene.get('visual_instructions', '')}"
        s_subtitle = f"[{pack['translated_tag']} #{s_num}] {scene.get('subtitle_text', '')}"
        translated_scenes.append(
            {
                "scene_number": s_num,
                "title": s_title,
                "narration": s_narration,
                "visual_instructions": s_visual,
                "subtitle_text": s_subtitle,
                "duration_seconds": int(scene.get("duration_seconds", 30)),
            }
        )
        subtitle_lines.append(s_subtitle)
        visual_lines.append(f"{pack['scene_label']} {s_num}: {s_visual}")

    translated_script = Script(
        workspace_id=workspace_id,
        content_project_id=original.content_project_id,
        research_report_id=original.research_report_id,
        parent_script_id=original.id,
        created_by_user_id=user_id,
        title=f"[{pack['translated_tag']}] {original.title}",
        language=target_lang,
        tone=effective_tone,
        audience=original.audience,
        video_format=original.video_format,
        duration_seconds=original.duration_seconds,
        platform=original.platform,
        content_category=original.content_category,
        is_translation=True,
        current_version_number=1,
        status="ready",
        hook=f"{pack['hook_prefix']} ({lang_label}) — {original.hook}",
        introduction=f"{pack['intro_prefix']} {original.audience}: {original.introduction}",
        scenes=translated_scenes,
        visual_instructions="\n".join(visual_lines) or original.visual_instructions,
        subtitle_text="\n".join(subtitle_lines) or original.subtitle_text,
        conclusion=f"{pack['conclusion_prefix']}: {original.conclusion}",
        call_to_action=f"{pack['cta_prefix']} {project.topic} ({original.call_to_action})",
        model_name="script-translator-v1",
        input_tokens=original.output_tokens,
        output_tokens=original.output_tokens,
        total_tokens=original.output_tokens * 2,
        estimated_cost_usd=_estimate_cost_usd(original.output_tokens, original.output_tokens),
    )
    db.add(translated_script)
    db.flush()
    _sync_script_scenes(db, script=translated_script)

    _create_version_snapshot(
        db,
        script=translated_script,
        change_type="translation",
        changed_section=None,
        change_summary=f"Translated from {original.language} to {target_lang}",
        edited_by_user_id=user_id,
    )
    project.status = "translated"
    record_ai_usage(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        operation_type="script_translation",
        resource_id=str(translated_script.id),
        model_name=translated_script.model_name,
        input_tokens=translated_script.input_tokens,
        output_tokens=translated_script.output_tokens,
        credits_charged=OPERATION_CREDIT_COSTS["script_translation"],
        estimated_cost_usd=translated_script.estimated_cost_usd,
        commit=False,
    )
    db.commit()
    db.refresh(translated_script)
    return _to_script_response(db, translated_script)


def approve_script(
    db: Session,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    script_id: uuid.UUID,
    payload: ScriptApprovalRequest,
) -> ScriptResponse:
    """Approve or request changes on a script before video production."""
    script = _get_script_in_workspace(db, workspace_id=workspace_id, script_id=script_id)
    script.approval_status = payload.status
    script.approved_by_user_id = user_id
    script.approved_at = datetime.now(UTC)
    script.approval_notes = payload.notes.strip() if payload.notes else None
    script.status = "approved" if payload.status == "approved" else "changes_requested"
    db.commit()
    db.refresh(script)
    return _to_script_response(db, script)
