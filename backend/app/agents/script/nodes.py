from __future__ import annotations

from typing import Any

from app.agents.script.state import ScriptGraphState
from app.modules.research.models import ResearchReport

LANGUAGE_PACKS: dict[str, dict[str, str]] = {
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

LANGUAGE_ALIASES: dict[str, str] = {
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
    "chinese": "zh",
    "hindi": "hi",
}


def resolve_language_pack(language: str) -> tuple[str, dict[str, str]]:
    """Resolve a language code or name to its canonical code and phrase pack."""
    normalized = language.strip().lower()
    code = LANGUAGE_ALIASES.get(normalized, normalized)
    if code in LANGUAGE_PACKS:
        return code, LANGUAGE_PACKS[code]
    return code, {
        "name": language.strip().title() or "Custom",
        "hook_prefix": f"[{language.strip()}] Did you know",
        "intro_prefix": f"[{language.strip()}] In this breakdown for",
        "scene_label": "Scene",
        "visual_prefix": "Visual direction",
        "conclusion_prefix": f"[{language.strip()}] To wrap up",
        "cta_prefix": f"[{language.strip()}] Subscribe and share your thoughts on",
        "translated_tag": language.strip(),
    }


def _record_tool(state: ScriptGraphState, tool_name: str) -> list[str]:
    tools = list(state.get("tools_used") or [])
    tools.append(tool_name)
    return tools


def extract_verified_facts(report: ResearchReport | None, topic: str) -> dict[str, Any]:
    """Extract verified facts, limitations, and opportunities from a research report."""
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


def extract_research_facts_node(state: ScriptGraphState) -> ScriptGraphState:
    """Node 1: Resolve language pack and extract verified facts from research."""
    lang_code, pack = resolve_language_pack(state["language"])
    facts = extract_verified_facts(state.get("report"), state["topic"])
    return {
        **state,
        "lang_label": lang_code,
        "language_pack": pack,
        "verified_facts": facts,
        "tools_used": _record_tool(state, "extract_research_facts"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def plan_script_structure_node(state: ScriptGraphState) -> ScriptGraphState:
    """Node 2: Plan title, hook, introduction, conclusion, and CTA for target platform."""
    topic = state["topic"]
    audience = state["audience"]
    tone = state["tone"]
    video_format = state["video_format"]
    duration_seconds = state["duration_seconds"]
    platform = state["platform"]
    content_category = state["content_category"]
    focus_instructions = state.get("focus_instructions")
    lang_label = state["lang_label"]
    pack = state["language_pack"]
    facts = state["verified_facts"]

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
    conclusion = (
        f"{pack['conclusion_prefix']} ({tone} tone): {topic} offers clear value for {audience}, "
        f"provided teams account for documented constraints."
    )
    call_to_action = f"{pack['cta_prefix']} {topic} on {platform} — drop your questions below!"

    return {
        **state,
        "title": title,
        "hook": hook,
        "introduction": introduction,
        "conclusion": conclusion,
        "call_to_action": call_to_action,
        "tools_used": _record_tool(state, "plan_script_structure"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def compose_scenes_node(state: ScriptGraphState) -> ScriptGraphState:
    """Node 3: Compose timed scenes with narration, visual instructions, and subtitles."""
    topic = state["topic"]
    audience = state["audience"]
    tone = state["tone"]
    duration_seconds = state["duration_seconds"]
    platform = state["platform"]
    pack = state["language_pack"]
    facts = state["verified_facts"]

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

    return {
        **state,
        "scenes": scenes,
        "visual_instructions": "\n".join(visual_lines),
        "subtitle_text": "\n".join(subtitle_lines),
        "tools_used": _record_tool(state, "compose_scenes"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def finalize_script_node(state: ScriptGraphState) -> ScriptGraphState:
    """Node 4: Assemble final script payload and compute token/cost telemetry."""
    payload = {
        "title": state["title"],
        "hook": state["hook"],
        "introduction": state["introduction"],
        "scenes": state["scenes"],
        "visual_instructions": state["visual_instructions"],
        "subtitle_text": state["subtitle_text"],
        "conclusion": state["conclusion"],
        "call_to_action": state["call_to_action"],
    }
    prompt_text = f"{state['topic']} {state['audience']} {state.get('focus_instructions') or ''}"
    output_text = " ".join(
        [
            payload["title"],
            payload["hook"],
            payload["introduction"],
            payload["visual_instructions"],
            payload["subtitle_text"],
            payload["conclusion"],
            payload["call_to_action"],
        ]
    )
    input_tokens = max(1, len(prompt_text) // 4)
    output_tokens = max(1, len(output_text) // 4)
    total_tokens = input_tokens + output_tokens
    estimated_cost = round((input_tokens * 0.0000015) + (output_tokens * 0.0000045), 6)

    return {
        **state,
        "script_payload": payload,
        "provider_name": "script-agent-local",
        "model_used": state.get("model_name") or "script-agent-v1",
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": estimated_cost,
        "fallback_used": True,
        "tools_used": _record_tool(state, "finalize_script"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def regenerate_section_with_agent(
    *,
    section: str,
    title: str,
    tone: str,
    platform: str,
    language: str,
    current_scenes: list[dict[str, Any]],
    instructions: str | None = None,
    scene_number: int | None = None,
) -> dict[str, Any]:
    """Regenerate a single script section or an individual scene deterministically."""
    instruction_note = f" ({instructions.strip()})" if instructions else ""
    _, pack = resolve_language_pack(language)

    if section == "scenes" and scene_number is not None:
        updated_scenes: list[dict[str, Any]] = []
        for scene in current_scenes:
            if scene.get("scene_number") == scene_number:
                new_narration = (
                    f"[{tone}] {scene.get('title', f'Scene {scene_number}')} — "
                    f"Refined narration{instruction_note}."
                )
                updated_scenes.append(
                    {
                        **scene,
                        "narration": new_narration,
                        "visual_instructions": (
                            f"{pack['visual_prefix']}: Updated framing for scene {scene_number}"
                            f"{instruction_note}."
                        ),
                        "subtitle_text": f"[{scene_number}] {new_narration}",
                    }
                )
            else:
                updated_scenes.append(scene)
        return {"scenes": updated_scenes}

    if section == "hook":
        return {"hook": f"[{tone} tone] Regenerated hook for {title}{instruction_note}."}
    if section == "introduction":
        return {
            "introduction": (
                f"[{tone} tone] Regenerated introduction for {title} on {platform}"
                f"{instruction_note}."
            )
        }
    if section == "title":
        return {"title": f"{title} [Refined{instruction_note}]"}
    if section == "visual_instructions":
        return {
            "visual_instructions": (
                f"{pack['visual_prefix']} ({tone} tone): Updated visual storyboard"
                f"{instruction_note}."
            )
        }
    if section == "subtitle_text":
        return {
            "subtitle_text": (f"[1] Updated subtitles for {title} ({tone} tone){instruction_note}.")
        }
    if section == "conclusion":
        return {
            "conclusion": f"[{tone} tone] Regenerated conclusion for {title}{instruction_note}."
        }
    if section == "call_to_action":
        return {
            "call_to_action": (
                f"[{tone} tone] Regenerated CTA for {platform}{instruction_note} — "
                "follow and comment!"
            )
        }

    # Full scenes regeneration
    regenerated_scenes: list[dict[str, Any]] = []
    for idx, scene in enumerate(current_scenes, start=1):
        new_narration = (
            f"[{tone}] {scene.get('title', f'Scene {idx}')} — "
            f"Regenerated narration{instruction_note}."
        )
        regenerated_scenes.append(
            {
                **scene,
                "narration": new_narration,
                "subtitle_text": f"[{idx}] {new_narration}",
            }
        )
    return {"scenes": regenerated_scenes}


def translate_script_with_agent(
    *,
    source_title: str,
    source_hook: str,
    source_introduction: str,
    source_scenes: list[dict[str, Any]],
    source_conclusion: str,
    source_cta: str,
    target_language: str,
    tone: str,
) -> dict[str, Any]:
    """Translate a script and its scenes into the target language while preserving structure."""
    lang_code, pack = resolve_language_pack(target_language)
    tag = pack["translated_tag"]

    translated_scenes: list[dict[str, Any]] = []
    subtitle_lines: list[str] = []
    visual_lines: list[str] = []
    for idx, scene in enumerate(source_scenes, start=1):
        narration = f"[{tag}] {scene.get('narration', '')}"
        visual = f"[{tag}] {scene.get('visual_instructions', '')}"
        subtitle = f"[{idx}] {narration}"
        translated_scenes.append(
            {
                "scene_number": scene.get("scene_number", idx),
                "title": f"{pack['scene_label']} {idx}: [{tag}] {scene.get('title', '')}",
                "narration": narration,
                "visual_instructions": visual,
                "subtitle_text": subtitle,
                "duration_seconds": scene.get("duration_seconds", 30),
            }
        )
        subtitle_lines.append(subtitle)
        visual_lines.append(f"{pack['scene_label']} {idx}: {visual}")

    return {
        "language": lang_code,
        "tone": tone,
        "title": f"[{tag}] {source_title}",
        "hook": f"{pack['hook_prefix']} — [{tag}] {source_hook}",
        "introduction": f"{pack['intro_prefix']} — [{tag}] {source_introduction}",
        "scenes": translated_scenes,
        "visual_instructions": "\n".join(visual_lines),
        "subtitle_text": "\n".join(subtitle_lines),
        "conclusion": f"{pack['conclusion_prefix']} — [{tag}] {source_conclusion}",
        "call_to_action": f"{pack['cta_prefix']} — [{tag}] {source_cta}",
    }
