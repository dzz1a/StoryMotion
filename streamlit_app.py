"""Interactive StoryMotion production console."""

from __future__ import annotations

import json
import os
import uuid
from hashlib import sha256
from pathlib import Path
import base64

import streamlit as st
from dotenv import load_dotenv

from storymotion.models import ProjectBrief, StoryMotionBundle
from storymotion.providers import (
    HailuoVideoProvider,
    MiniMaxImageProvider,
    OpenAICompatibleChatClient,
    RuleShotProvider,
    TextGenerationError,
    UrllibWanMediaTransport,
    UrllibMiniMaxMediaTransport,
    WanImageProvider,
)
from storymotion.services import (
    CreationPipeline,
    HailuoVideoRenderer,
    NarrativeGenerator,
    VisualReferenceRenderer,
)


ROOT = Path(__file__).resolve().parent
SAMPLE_FILE = ROOT / "tests" / "fixtures" / "valid_storymotion_bundle.json"
LATEST_BUNDLE_FILE = ROOT / "outputs" / "latest_storymotion_bundle.json"
load_dotenv(ROOT / ".env")

# 页面配置
st.set_page_config(page_title="StoryMotion", page_icon="🎬", layout="wide")

# 图标辅助函数
def icon_html(filename: str, width: int = 48) -> str:
    path = ROOT / "assets" / filename
    if not path.exists():
        return ""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    ext = path.suffix.lower()
    mime = "image/png" if ext == ".png" else "image/jpeg" if ext in (".jpg", ".jpeg") else "image/webp"
    return f'<img src="data:{mime};base64,{data}" width="{width}" style="vertical-align:middle; margin-right:8px;" alt="">'

# 基础样式 + 居中卡片 + 内部滚动（去除外层滚动条）
st.markdown("""
<style>
    /* 禁用全局滚动，使页面本身不滚动 */
    html, body {
        overflow: hidden;
        height: 100%;
        margin: 0;
    }

    /* 全局背景：bg0.png 平铺外围，并叠加半透明遮罩 */
    .stApp {
        background: url("data:image/png;base64,__BG_BASE64__") no-repeat center center fixed;
        background-size: cover;
        height: 100vh;
        overflow: hidden;
        position: relative;
    }
    /* 半透明遮罩层 */
    .stApp::before {
        content: "";
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        background-color: rgba(0, 0, 0, 0.3);
        z-index: 0;
        pointer-events: none;
    }

    /* 主容器：居中宽度卡片，无滚动，圆角10px */
    div[data-testid="stAppViewContainer"] {
        max-width: 90%;
        margin: 0.4rem auto;
        height: calc(100vh - 0.8rem);
        overflow: hidden;           /* 卡片容器不滚动 */
        border-radius: 10px;
        background-color: #ffffff;
        box-shadow: 0 8px 40px rgba(0, 0, 0, 0.2);
        padding: 0;                 /* 内边距移交给内部元素 */
        position: relative;
        z-index: 1;
    }

    /* 深色模式卡片背景 */
    @media (prefers-color-scheme: dark) {
        div[data-testid="stAppViewContainer"] {
            background-color: #1e1e1e !important;
            box-shadow: 0 8px 40px rgba(0, 0, 0, 0.6);
        }
    }

    /* 主内容区域：占满卡片高度，内部滚动 */
    section.main {
        height: 100%;
        overflow-y: auto;
        padding: 1rem 1.5rem;       /* 原来的内边距移到此处 */
        box-sizing: border-box;
    }

    /* 侧边栏背景透明，保持默认滚动 */
    section.sidebar {
        background: transparent !important;
    }
    section.sidebar > div {
        background: transparent !important;
    }

    /* 顶部导航栏透明 */
    header[data-testid="stHeader"] {
        background: transparent !important;
        backdrop-filter: none !important;
        border-bottom: none !important;
    }

    /* 标题样式微调 */
    h1 {
        margin-top: 0 !important;
        margin-bottom: 0.2rem !important;
    }
    .stCaption {
        margin-top: -0.2rem !important;
    }

    /* 保持原有控件布局紧凑 */
    .css-1d391kg {
        padding-top: 0.5rem !important;
    }
    .css-1d391kg .stHeader {
        font-size: 2.6rem !important;
        font-weight: bold !important;
        margin-bottom: 0.5rem !important;
        letter-spacing: 2px;
    }
    .stTextArea label {
        font-size: 1.4rem !important;
        font-weight: 600 !important;
        margin-bottom: 0.2rem !important;
    }
    .stTextArea textarea {
        font-size: 1.0rem !important;
    }
    .css-1d391kg .stTextArea, .css-1d391kg .stTextInput {
        margin-bottom: 0.2rem !important;
    }
    .stExpander {
        margin-top: 0.2rem !important;
    }
    .stButton {
        margin-top: 0.2rem !important;
    }
    .stSlider {
        margin-top: 0.2rem !important;
    }
    .stMarkdown, .stCaption {
        margin-bottom: 0.2rem !important;
    }
    .stTabs {
        margin-top: 0.2rem !important;
    }
    .cover-container {
        display: flex;
        justify-content: center;
        align-items: center;
        height: 100%;
        min-height: 200px;
    }
    .cover-container img {
        max-width: 400px;
        max-height: 500px;
        object-fit: contain;
        border-radius: 8px;
        box-shadow: 0 4px 20px rgba(0,0,0,0.5);
    }

    /* 主内容区域滚动条样式 */
    section.main::-webkit-scrollbar {
        width: 8px;
    }
    section.main::-webkit-scrollbar-track {
        background: rgba(0,0,0,0.05);
        border-radius: 4px;
    }
    section.main::-webkit-scrollbar-thumb {
        background: #888;
        border-radius: 4px;
    }
    section.main::-webkit-scrollbar-thumb:hover {
        background: #555;
    }
</style>
""".replace("__BG_BASE64__", 
    base64.b64encode((ROOT / "assets" / "bg0.png").read_bytes()).decode() 
    if (ROOT / "assets" / "bg0.png").exists() else ""
), unsafe_allow_html=True)

# 页面标题
st.markdown(
    f'<h1 style="display:flex; align-items:center;">{icon_html("icon2.png", 66)} StoryMotion · AI 漫剧制作台</h1>',
    unsafe_allow_html=True
)
st.caption("一句需求 → 小说 → 漫剧剧本 → 分镜与视频 Prompt。所有生成结果均会经过跨层协议校验。")

# -------------------- 核心函数 --------------------
def configured_client() -> OpenAICompatibleChatClient | None:
    minimax_key = os.getenv("MINIMAX_API_KEY", "").strip()
    if minimax_key:
        return OpenAICompatibleChatClient(
            api_key=minimax_key,
            model=os.getenv("MINIMAX_TEXT_MODEL", "MiniMax-M2.7").strip(),
            base_url="https://api.minimaxi.com/v1",
            use_json_response_format=False,
            max_completion_tokens=8192,
            extra_payload={"reasoning_split": True},
            timeout_seconds=300.0,
        )

    key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    if not key or not model:
        return None
    return OpenAICompatibleChatClient(
        api_key=key,
        model=model,
        base_url=os.getenv("LLM_API_BASE", "https://api.openai.com/v1"),
    )


def generate(brief: ProjectBrief) -> StoryMotionBundle:
    client = configured_client()
    if client is None:
        raise RuntimeError("缺少 LLM_API_KEY 或 MINIMAX_API_KEY；请检查 .env 配置。")
    return CreationPipeline(
        narrative_generator=NarrativeGenerator(client), shot_provider=RuleShotProvider(max_shot_duration=6)
    ).create(brief)


def save_latest_bundle(bundle: StoryMotionBundle) -> None:
    LATEST_BUNDLE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LATEST_BUNDLE_FILE.write_text(
        json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def find_saved_bundle() -> Path | None:
    if LATEST_BUNDLE_FILE.is_file():
        return LATEST_BUNDLE_FILE
    candidates = sorted(
        ROOT.glob("outputs/*/storymotion_bundle.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def bundle_fingerprint(bundle: StoryMotionBundle) -> str:
    payload = json.dumps(
        bundle.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def save_bundle_copy(bundle: StoryMotionBundle, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "storymotion_bundle.json"
    path.write_text(
        json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def has_image_provider_config() -> bool:
    return bool(
        os.getenv("DASHSCOPE_API_KEY", "").strip()
        or os.getenv("MINIMAX_API_KEY", "").strip()
    )


def configured_image_provider() -> MiniMaxImageProvider | WanImageProvider:
    wan_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if wan_key:
        return WanImageProvider(
            UrllibWanMediaTransport(
                api_key=wan_key,
                base_url=os.getenv(
                    "DASHSCOPE_API_HOST", "https://dashscope.aliyuncs.com"
                ),
            ),
            model=os.getenv(
                "DASHSCOPE_IMAGE_MODEL", "wan2.7-image-pro"
            ).strip(),
        )
    image_key = os.getenv("MINIMAX_API_KEY", "").strip()
    if not image_key:
        raise RuntimeError(
            "Missing DASHSCOPE_API_KEY or MINIMAX_API_KEY; visual references require image quota."
        )
    return MiniMaxImageProvider(
        UrllibMiniMaxMediaTransport(
            api_key=image_key,
            base_url=os.getenv("MINIMAX_API_BASE", "https://api.minimaxi.com"),
        )
    )


def configured_image_provider_label() -> str:
    return "阿里万相 wan2.7-image-pro" if os.getenv(
        "DASHSCOPE_API_KEY", ""
    ).strip() else "MiniMax image-01"


def prepare_visual_references(bundle: StoryMotionBundle) -> Path:
    output_dir = (
        ROOT
        / "outputs"
        / "visual_reference_previews"
        / bundle_fingerprint(bundle)
        / VisualReferenceRenderer.PIPELINE_VERSION
    )
    VisualReferenceRenderer(configured_image_provider()).prepare(bundle, output_dir=output_dir)
    save_bundle_copy(bundle, output_dir)
    return output_dir


def load_visual_assets(bundle: StoryMotionBundle) -> tuple[dict[str, dict[str, Path]], Path | None]:
    fingerprint = bundle_fingerprint(bundle)
    candidates: list[Path] = []
    session_dir = st.session_state.get("visual_reference_dir")
    if session_dir:
        candidates.append(Path(session_dir) / "visual_references" / "reference_manifest.json")
    candidates.append(
        ROOT / "outputs" / "visual_reference_previews" / fingerprint
        / VisualReferenceRenderer.PIPELINE_VERSION
        / "visual_references" / "reference_manifest.json"
    )
    for bundle_file in ROOT.glob("outputs/**/storymotion_bundle.json"):
        try:
            saved = StoryMotionBundle.model_validate_json(bundle_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if bundle_fingerprint(saved) == fingerprint:
            candidates.append(bundle_file.parent / "visual_references" / "reference_manifest.json")

    root = ROOT.resolve()
    for manifest in candidates:
        if not manifest.is_file():
            continue
        try:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        assets: dict[str, dict[str, Path]] = {}
        for group in ("characters", "character_turnarounds", "props", "scenes", "shots"):
            values = raw.get(group, {})
            if not isinstance(values, dict):
                continue
            valid: dict[str, Path] = {}
            for asset_id, value in values.items():
                if not isinstance(asset_id, str) or not isinstance(value, str):
                    continue
                path = Path(value)
                try:
                    path.resolve().relative_to(root)
                except (OSError, ValueError):
                    continue
                if path.is_file():
                    valid[asset_id] = path
            if valid:
                assets[group] = valid
        if assets:
            return assets, manifest
    return {}, None


def generate_video(bundle: StoryMotionBundle, *, preview_only: bool = False) -> Path:
    key = os.getenv("MINIMAX_VIDEO_API_KEY", "").strip()
    if not key:
        raise RuntimeError("缺少 MINIMAX_VIDEO_API_KEY，无法提交 Hailuo 视频任务。")
    provider = HailuoVideoProvider(
        UrllibMiniMaxMediaTransport(
            api_key=key,
            base_url=os.getenv("MINIMAX_API_BASE", "https://api.minimaxi.com"),
        )
    )
    image_provider = configured_image_provider()
    generated_root = ROOT / "outputs" / "generated"
    active_file = generated_root / "active_hailuo_job.json"
    if active_file.is_file():
        output_dir = Path(json.loads(active_file.read_text(encoding="utf-8"))["output_dir"])
    else:
        output_dir = generated_root / uuid.uuid4().hex
    package = bundle.storyboard
    if preview_only:
        first_shot = package.shots[0]
        package = package.model_copy(
            update={"target_duration": int(first_shot.duration), "shots": [first_shot]}
        )
    references = VisualReferenceRenderer(image_provider).prepare(
        bundle, output_dir=output_dir
    )
    save_bundle_copy(bundle, output_dir)
    st.session_state.visual_reference_dir = str(output_dir)
    return HailuoVideoRenderer(
        provider,
        image_provider=image_provider,
        character_references=references.character_frames,
    ).render(
        package,
        output_dir=output_dir,
        shot_keyframes=references.shot_frames,
    )


def update_title(bundle: StoryMotionBundle, new_title: str) -> StoryMotionBundle:
    bundle.story.title = new_title
    bundle.screenplay.title = new_title
    bundle.storyboard.title = new_title
    return bundle

# -------------------- 封面图片初始化 --------------------
if "cover_image" not in st.session_state:
    default_cover_path = ROOT / "assets" / "bg0.png"
    if default_cover_path.exists():
        with open(default_cover_path, "rb") as f:
            st.session_state.cover_image = f.read()
        st.session_state.cover_mime = "image/png"
    else:
        st.session_state.cover_image = None
        st.session_state.cover_mime = None

# 从文件加载已有 bundle（若 session 中无）
if "bundle" not in st.session_state:
    saved = find_saved_bundle()
    if saved is not None:
        try:
            st.session_state.bundle = StoryMotionBundle.model_validate_json(saved.read_text(encoding="utf-8"))
        except:
            pass

# -------------------- 侧边栏 --------------------
with st.sidebar:
    st.header("创意输入")
    
    idea = st.text_area("一句需求", placeholder="例如：外卖员发现每次差评都会让时间倒退十分钟", height=100)
    
    with st.expander("详细内容", expanded=False):
        current_bundle = st.session_state.get("bundle")
        default_title = current_bundle.story.title if current_bundle else ""
        title_input = st.text_input("故事标题", value=default_title, placeholder="例如：倒退十秒")
        if current_bundle and title_input != current_bundle.story.title:
            current_bundle = update_title(current_bundle, title_input)
            st.session_state.bundle = current_bundle
            save_latest_bundle(current_bundle)
            st.rerun()
        
        genre = st.text_input("类型", "都市奇幻")
        style = st.text_input("风格（用中文逗号分隔）", "悬疑，热血")
    
    duration = st.slider("成片时长（秒）", min_value=15, max_value=180, value=60, step=1)
    
    can_generate = configured_client() is not None
    if not can_generate:
        st.warning("尚未配置文本模型 Key；可先查看内置样例。")
    if st.button("生成小说、剧本和分镜", type="primary", disabled=not can_generate):
        if not idea.strip():
            st.error("请先输入一句需求。")
        else:
            try:
                genre_val = genre.strip() or "短剧"
                style_val = style.strip() if style else "电影感"
                style_list = [item.strip() for item in style_val.replace("，", ",").split(",") if item.strip()] or ["电影感"]
                title_val = title_input.strip() if title_input else "未命名故事"
                brief = ProjectBrief(
                    genre=genre_val,
                    style=style_list,
                    protagonist_name="主角",
                    core_idea=idea.strip(),
                    target_duration=duration,
                )
                with st.spinner("编剧 Agent 正在创作并校验结构…"):
                    bundle = generate(brief)
                    if title_val:
                        bundle = update_title(bundle, title_val)
                    st.session_state.bundle = bundle
                    save_latest_bundle(bundle)
                st.success("故事、剧本和分镜已生成。")
            except (RuntimeError, TextGenerationError, ValueError) as exc:
                st.error(f"生成失败：{exc}")
    if st.button("载入内置样例"):
        bundle = StoryMotionBundle.model_validate_json(SAMPLE_FILE.read_text(encoding="utf-8"))
        st.session_state.bundle = bundle
        save_latest_bundle(bundle)
        st.rerun()

# -------------------- 主内容区 --------------------
bundle: StoryMotionBundle | None = st.session_state.get("bundle")
if bundle is None:
    st.info("在左侧输入一句创意开始；也可以载入样例查看最终交付格式。")
    st.stop()

st.subheader(bundle.story.title)
st.write(bundle.story.logline)
st.caption(f"{bundle.brief.genre} · {bundle.brief.target_duration} 秒 · {len(bundle.storyboard.shots)} 个镜头")

story_tab, screenplay_tab, shots_tab, visuals_tab, export_tab, cover_tab = st.tabs(
    ["小说", "漫剧剧本", "分镜", "视觉资产", "导出", "封面"]
)

# 小说
with story_tab:
    st.markdown(f"{icon_html('icon0.png', 48)} **小说内容**", unsafe_allow_html=True)
    story_text = st.text_area(
        "",
        value=bundle.story.story_text,
        height=150,
        key="story_editor",
        label_visibility="collapsed"
    )
    if st.button("保存", key="save_story"):
        bundle.story.story_text = story_text
        st.session_state.bundle = bundle
        save_latest_bundle(bundle)
        st.rerun()
    
    st.markdown("---")
    st.markdown(f"{icon_html('icon1.png', 48)} **角色设定**", unsafe_allow_html=True)
    
    edited_characters = []
    for idx, character in enumerate(bundle.story.characters):
        with st.container():
            col1, col2, col3 = st.columns([2, 2, 3])
            with col1:
                label = "主人公姓名" if (idx == 0 and character.role == "protagonist") else "姓名"
                new_name = st.text_input(label, value=character.name, key=f"char_name_{idx}")
            with col2:
                new_role = st.text_input("角色", value=character.role, key=f"char_role_{idx}")
            with col3:
                new_goal = st.text_input("目标", value=character.goal, key=f"char_goal_{idx}")
            edited_characters.append(character.model_copy(update={"name": new_name, "role": new_role, "goal": new_goal}))
    if st.button("保存角色", key="save_characters"):
        bundle.story.characters = edited_characters
        for idx, char in enumerate(bundle.screenplay.characters):
            if char.id == edited_characters[idx].id:
                bundle.screenplay.characters[idx] = edited_characters[idx]
        st.session_state.bundle = bundle
        save_latest_bundle(bundle)
        st.rerun()

# 漫剧剧本
with screenplay_tab:
    st.markdown(f"{icon_html('icon1.png', 48)} **漫剧剧本**", unsafe_allow_html=True)
    edited_scenes = []
    for idx, scene in enumerate(bundle.screenplay.scenes):
        with st.expander(f"{scene.scene_id} · {scene.duration} 秒 · {scene.emotion}", expanded=False):
            new_action = st.text_area(f"动作描述（{scene.scene_id}）", value=scene.action, key=f"action_{idx}")
            new_dialogues = []
            for d_idx, dialogue in enumerate(scene.dialogues):
                new_text = st.text_input(f"对白 {d_idx+1} ({dialogue.speaker_id})", value=dialogue.text, key=f"dialogue_{idx}_{d_idx}")
                new_dialogues.append(dialogue.model_copy(update={"text": new_text}))
            edited_scenes.append(scene.model_copy(update={"action": new_action, "dialogues": new_dialogues}))
    if st.button("保存", key="save_scenes"):
        bundle.screenplay.scenes = edited_scenes
        st.session_state.bundle = bundle
        save_latest_bundle(bundle)
        st.rerun()

# 分镜
with shots_tab:
    st.markdown(f"{icon_html('icon0.png', 48)} **分镜列表**", unsafe_allow_html=True)
    for shot in bundle.storyboard.shots:
        with st.expander(f"{shot.shot_id} · {shot.duration:g} 秒 · {shot.shot_type}"):
            st.write(shot.visual_description)
            st.code(shot.video_prompt, language="text")

# 视觉资产
with visuals_tab:
    st.markdown(f"{icon_html('icon0.png', 48)} **角色与分镜视觉资产**", unsafe_allow_html=True)
    assets, manifest = load_visual_assets(bundle)
    if assets:
        if manifest is not None:
            st.caption(f"已加载：{manifest.relative_to(ROOT)}")

        st.markdown(f"{icon_html('icon1.png', 48)} **角色建模**", unsafe_allow_html=True)
        character_columns = st.columns(min(3, max(1, len(bundle.story.characters))))
        for index, character in enumerate(bundle.story.characters):
            with character_columns[index % len(character_columns)]:
                turnaround = assets.get("character_turnarounds", {}).get(character.id)
                anchor = assets.get("characters", {}).get(character.id)
                image = turnaround or anchor
                if image is not None:
                    st.image(str(image), use_container_width=True)
                    label = "多角度建模图" if turnaround else "身份锚点图"
                    st.caption(f"{character.name} · {label}")
                else:
                    st.info(f"{character.name} 暂无已保存的建模图。")

        prop_images = assets.get("props", {})
        if prop_images:
            st.markdown(f"{icon_html('icon2.png', 48)} **关键道具设定**", unsafe_allow_html=True)
            prop_columns = st.columns(min(3, len(prop_images)))
            for index, prop in enumerate(bundle.story.props):
                image = prop_images.get(prop.id)
                if image is not None:
                    with prop_columns[index % len(prop_columns)]:
                        st.image(str(image), use_container_width=True)
                        st.caption(f"{prop.name} · 道具标准图")
                        st.caption(prop.visual_description)

        scene_images = assets.get("scenes", {})
        if scene_images:
            st.markdown(f"{icon_html('icon0.png', 48)} **场景参考图**", unsafe_allow_html=True)
            scene_columns = st.columns(min(3, len(scene_images)))
            for index, scene in enumerate(bundle.screenplay.scenes):
                image = scene_images.get(scene.scene_id)
                if image is not None:
                    with scene_columns[index % len(scene_columns)]:
                        st.image(str(image), use_container_width=True)
                        st.caption(f"{scene.scene_id} · {scene.emotion}")

        shot_images = assets.get("shots", {})
        if shot_images:
            st.markdown(f"{icon_html('icon2.png', 48)} **分镜关键帧**", unsafe_allow_html=True)
            shot_columns = st.columns(3)
            for index, shot in enumerate(bundle.storyboard.shots):
                image = shot_images.get(shot.shot_id)
                if image is not None:
                    with shot_columns[index % len(shot_columns)]:
                        st.image(str(image), use_container_width=True)
                        st.caption(f"{shot.shot_id} · {shot.duration:g} 秒")
                        st.caption(shot.visual_description)

        using_current_pipeline = (
            manifest is not None
            and VisualReferenceRenderer.PIPELINE_VERSION in manifest.parts
        )
        if not using_current_pipeline:
            st.warning("当前展示的是旧版视觉资产；新版已加入关键道具锁定。")
            regenerate = st.checkbox(
                f"我确认重新生成会消耗 {configured_image_provider_label()} 图片额度",
                key="confirm_visual_reference_upgrade",
            )
            if st.button(
                "按新版一致性流程重新生成",
                disabled=not (
                    has_image_provider_config() and regenerate
                ),
            ):
                try:
                    with st.spinner("正在按新版流程重建角色、道具、场景和关键帧…"):
                        st.session_state.visual_reference_dir = str(
                            prepare_visual_references(bundle)
                        )
                    st.rerun()
                except Exception as exc:
                    st.error(f"视觉资产重新生成失败：{exc}")
    else:
        st.info("当前故事尚未生成视觉资产。")
        has_image_key = has_image_provider_config()
        confirmed = st.checkbox(
            f"我确认生成视觉资产会消耗 {configured_image_provider_label()} 图片额度",
            key="confirm_visual_references",
        )
        if st.button(
            "生成并展示视觉参考图",
            type="primary",
            disabled=not (has_image_key and confirmed),
        ):
            try:
                with st.spinner("正在生成角色、关键道具、场景参考图和分镜关键帧…"):
                    st.session_state.visual_reference_dir = str(prepare_visual_references(bundle))
                st.rerun()
            except Exception as exc:
                st.error(f"视觉资产生成失败：{exc}")
        if not has_image_key:
            st.warning("未配置 DASHSCOPE_API_KEY 或 MINIMAX_API_KEY，暂不能生成视觉资产。")

# 导出
with export_tab:
    payload = json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2)
    st.download_button("下载完整制作包 JSON", payload, file_name="storymotion_bundle.json", mime="application/json")
    has_video_key = bool(os.getenv("MINIMAX_VIDEO_API_KEY", "").strip())
    has_image_key = has_image_provider_config()
    st.warning(
        f"整集将提交 {len(bundle.storyboard.shots)} 个海螺视频任务，并预先生成角色、场景和每个镜头的参考图。"
        "不要重复点击：运行中的任务会自动复用，不会再次提交。"
    )
    preview = st.checkbox("先只生成首镜预览（推荐，消耗 1 个视频任务）")
    confirmed = st.checkbox("我确认此次生成会消耗海螺视频额度")
    label = "生成首镜预览 MP4" if preview else "生成整集 Hailuo MP4"
    if st.button(
        label,
        type="primary",
        disabled=not (has_video_key and has_image_key and confirmed),
    ):
        try:
            with st.spinner("正在逐镜头生成并合成 MP4；海螺任务通常需要数分钟，请保持页面打开…"):
                st.session_state.video_path = generate_video(bundle, preview_only=preview)
            st.success("MP4 已生成。")
        except Exception as exc:
            st.error(f"视频生成失败：{exc}")
    if not has_video_key:
        st.warning("未配置 MINIMAX_VIDEO_API_KEY，暂不能生成海螺视频。")
    if not has_image_key:
        st.warning("未配置 DASHSCOPE_API_KEY 或 MINIMAX_API_KEY，无法生成逐镜头参考图。")
    video_path = st.session_state.get("video_path")
    if video_path and Path(video_path).is_file():
        st.video(str(video_path))
        st.download_button(
            "下载生成的 MP4",
            data=Path(video_path).read_bytes(),
            file_name="storymotion_hailuo.mp4",
            mime="video/mp4",
        )

# 封面
with cover_tab:
    st.markdown(f"{icon_html('icon0.png', 48)} **项目封面**", unsafe_allow_html=True)
    col1, col2 = st.columns([2, 1])
    with col1:
        if st.session_state.cover_image is not None:
            st.markdown(
                f'<div class="cover-container"><img src="data:image/png;base64,{base64.b64encode(st.session_state.cover_image).decode()}" /></div>',
                unsafe_allow_html=True
            )
        else:
            st.info("未设置封面")
    with col2:
        uploaded_file = st.file_uploader("上传封面", type=["jpg", "jpeg", "png", "webp"], key="cover_uploader")
        if uploaded_file is not None:
            file_bytes = uploaded_file.read()
            st.session_state.cover_image = file_bytes
            st.session_state.cover_mime = uploaded_file.type
            st.rerun()
        if st.button("恢复默认封面", key="restore_cover"):
            default_path = ROOT / "assets" / "bg0.png"
            if default_path.exists():
                with open(default_path, "rb") as f:
                    st.session_state.cover_image = f.read()
                    st.session_state.cover_mime = "image/png"
                st.rerun()
        if st.session_state.cover_image is not None:
            st.download_button(
                "下载封面",
                data=st.session_state.cover_image,
                file_name="project_cover.png",
                mime=st.session_state.cover_mime or "image/png",
                key="download_cover"
            )