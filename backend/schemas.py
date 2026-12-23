from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EmailOnlyRequest(BaseModel):
    email: str = Field(default="")


class LoginRequest(BaseModel):
    email: str = Field(default="")
    password: str = Field(default="")


class Login2FAVerifyRequest(BaseModel):
    email: str = Field(default="")
    password: str = Field(default="")
    code: str = Field(default="")


class RegisterRequest(BaseModel):
    email: str = Field(default="")
    password: str = Field(default="")
    code: str = Field(default="")


class ResetVerifyRequest(BaseModel):
    email: str = Field(default="")
    code: str = Field(default="")


class ResetConfirmRequest(BaseModel):
    email: str = Field(default="")
    code: str = Field(default="")
    new_password: str = Field(default="")


class SendNewEmailCodeRequest(BaseModel):
    new_email: str = Field(default="")


class ChangeEmailRequest(BaseModel):
    old_code: str = Field(default="")
    new_email: str = Field(default="")
    new_code: str = Field(default="")


class GlobalSettingsUpdateRequest(BaseModel):
    global_system_prompt: str = Field(default="", max_length=4000)


class CreateChatRequest(BaseModel):
    title: str = Field(default="Новый чат", max_length=120)
    system_prompt: str | None = Field(default=None, max_length=4000)
    story_mode: bool = Field(default=False)
    enable_thinking: bool = Field(default=False)
    story_tracker: bool = Field(default=True)
    world_setting: str = Field(default="", max_length=6000)
    protagonist_profile: str = Field(default="", max_length=3000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=64, le=16384)
    turn_frequency: str = Field(default="auto", pattern=r"^(auto|frequent|balanced|rare)$")
    story_engine_mode: str = Field(default="local_director", pattern=r"^(auto|local_director|local_only)$")
    auto_illustrate: bool = Field(default=True)
    protagonist_orientation: str = Field(default="men", pattern=r"^(men|women|all)$")


class UpdateChatRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    system_prompt: str | None = Field(default=None, max_length=4000)
    story_mode: bool | None = Field(default=None)
    enable_thinking: bool | None = Field(default=None)
    story_tracker: bool | None = Field(default=None)
    world_setting: str | None = Field(default=None, max_length=6000)
    protagonist_profile: str | None = Field(default=None, max_length=3000)
    story_summary: str | None = Field(default=None, max_length=6000)
    current_scene: str | None = Field(default=None, max_length=1500)
    protagonist_orientation: str | None = Field(default=None, pattern=r"^(men|women|all)$")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=64, le=16384)
    turn_frequency: str | None = Field(default=None, pattern=r"^(auto|frequent|balanced|rare)$")
    story_engine_mode: str | None = Field(default=None, pattern=r"^(auto|local_director|local_only)$")
    auto_illustrate: bool | None = Field(default=None)


class ChatAttachment(BaseModel):
    filename: str = Field(default="file.txt", max_length=255)
    mime_type: str = Field(default="text/plain", max_length=120)
    data_base64: str = Field(default="")
    text_content: str = Field(default="", max_length=120000)


class SendMessageRequest(BaseModel):
    content: str = Field(default="", max_length=32000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=16, le=16384)
    top_p: float | None = Field(default=None, ge=0.05, le=1.0)
    enable_thinking: bool | None = Field(default=None)
    web_search: str = Field(default="off", pattern=r"^(off|auto|always)$")
    message_type: str = Field(default="normal", pattern=r"^(normal|action|speech|director)$")
    regenerate: bool = Field(default=False)
    continue_scene: bool = Field(default=False)
    attachments: list[ChatAttachment] = Field(default_factory=list, max_length=6)


class UpdateMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=32000)


class OpeningSceneRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=16000)


class CharacterUpsertRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    tag: str = Field(default="other", max_length=40)
    role: str = Field(default="", max_length=120)
    mood: str = Field(default="", max_length=60)
    relationship: int = Field(default=50, ge=0, le=100)
    traits: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=500)
    is_alive: bool = Field(default=True)
    location_name: str = Field(default="", max_length=120)
    structure_name: str = Field(default="", max_length=120)
    zone_name: str = Field(default="", max_length=100)
    appearance: str = Field(default="", max_length=240)
    outfit: str = Field(default="", max_length=240)
    hairstyle: str = Field(default="", max_length=140)
    physical_state: str = Field(default="", max_length=180)


class CharacterEdgeUpsertRequest(BaseModel):
    source_name: str = Field(..., min_length=1, max_length=60)
    target_name: str = Field(..., min_length=1, max_length=60)
    weight: int = Field(default=50, ge=0, le=100)
    relation_label: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=240)


class LocationUpsertRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=320)
    atmosphere: str = Field(default="", max_length=120)


class StructureTypeUpsertRequest(BaseModel):
    type_key: str = Field(default="", max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    category: str = Field(default="custom", max_length=40)
    description: str = Field(default="", max_length=400)
    fixed_traits: dict[str, Any] = Field(default_factory=dict)
    default_zones: list[dict[str, Any]] = Field(default_factory=list)
    default_edges: list[dict[str, Any]] = Field(default_factory=list)


class StructureTypeGenerateRequest(BaseModel):
    type_name: str = Field(..., min_length=1, max_length=100)
    prompt: str = Field(default="", max_length=1200)
    instantiate_name: str = Field(default="", max_length=120)
    location_name: str = Field(default="", max_length=120)


class StructureUpsertRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    location_name: str = Field(default="", max_length=120)
    type_key: str = Field(default="", max_length=64)
    type_name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=480)
    properties: dict[str, Any] = Field(default_factory=dict)
    from_template: bool = Field(default=False)
    zones: list[dict[str, Any]] = Field(default_factory=list)
    zone_edges: list[dict[str, Any]] = Field(default_factory=list)


class StructureZoneUpsertRequest(BaseModel):
    zone_id: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    floor: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=320)
    features: str = Field(default="", max_length=240)
    pos_x: float | None = Field(default=None)
    pos_y: float | None = Field(default=None)


class StructureZoneEdgeUpsertRequest(BaseModel):
    edge_id: str | None = Field(default=None, max_length=64)
    from_zone: str = Field(..., min_length=1, max_length=100)
    to_zone: str = Field(..., min_length=1, max_length=100)
    connection_type: str = Field(default="проход", max_length=50)
    is_locked: bool = Field(default=False)
    is_one_way: bool = Field(default=False)
    note: str = Field(default="", max_length=180)


class GraphNarrativeRequest(BaseModel):
    graph_type: str = Field(default="relationships", max_length=32)
    changes: list[str] = Field(default_factory=list, max_length=40)


class GraphGenerateRequest(BaseModel):
    entity_type: str = Field(default="character", max_length=24)
    prompt: str = Field(default="", max_length=1200)


class GeminiCLISettingsRequest(BaseModel):
    api_service: str | None = Field(default=None, max_length=32)
    api_mode: str | None = Field(default=None, max_length=20)
    enabled: bool | None = None
    auto_switch: bool | None = None
    model: str | None = Field(default=None, max_length=128)
    proxy: str | None = Field(default=None, max_length=200)
    selected_secret_id: str | None = Field(default=None, max_length=64)
    timeout_seconds: int | None = Field(default=None, ge=15, le=180)
    api_key: str | None = Field(default=None, max_length=256)
    clear_api_key: bool | None = None


class GeminiTestRequest(BaseModel):
    model: str | None = Field(default=None, max_length=128)


class ApiSecretCreateRequest(BaseModel):
    service: str = Field(default="gemini", max_length=40)
    api_key: str = Field(..., min_length=8, max_length=240)
    label: str = Field(default="", max_length=80)
    make_active: bool = True


class LocationEdgeUpsertRequest(BaseModel):
    from_location: str = Field(..., min_length=1, max_length=120)
    to_location: str = Field(..., min_length=1, max_length=120)
    travel_note: str = Field(default="", max_length=120)


class StoryClockUpdateRequest(BaseModel):
    day_number: int | None = Field(default=None, ge=1, le=99999)
    weekday: str | None = Field(default=None, max_length=30)
    time_of_day: str | None = Field(default=None, max_length=40)
    exact_time: str | None = Field(default=None, max_length=20)
    weather: str | None = Field(default=None, max_length=80)
    season: str | None = Field(default=None, max_length=40)


class StorySecretUpsertRequest(BaseModel):
    fact: str = Field(..., min_length=1, max_length=300)
    known_by: list[str] = Field(default_factory=list)
    hidden_from: list[str] = Field(default_factory=list)


class PlotThreadUpsertRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    status: str = Field(default="active", max_length=20)
    deadline_day: str = Field(default="", max_length=40)
    involved_characters: list[str] = Field(default_factory=list)
    next_beat: str = Field(default="", max_length=240)


class StoryItemUpsertRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    owner_type: str = Field(default="character", max_length=20)
    owner_name: str = Field(default="", max_length=120)
    state: str = Field(default="", max_length=140)
    significance: str = Field(default="", max_length=240)


class ImportParseRequest(BaseModel):
    content: str = Field(default="", max_length=15000000)
    filename: str = Field(default="", max_length=260)


class ImportUrlRequest(BaseModel):
    url: str = Field(default="", max_length=2000)


class ImportStoryRequest(BaseModel):
    content: str = Field(default="", max_length=15000000)
    filename: str = Field(default="", max_length=260)
    conversation_index: int = Field(default=0, ge=0)
    title: str = Field(default="", max_length=120)
    protagonist_orientation: str = Field(default="men", pattern=r"^(men|women|all)$")
    analyze_with_ai: bool = Field(default=True)


class EnhanceStoryRequest(BaseModel):
    source_work: str = Field(default="", max_length=240)
    idea: str = Field(default="", max_length=4000)
    existing_world: str = Field(default="", max_length=6000)
    existing_protagonist: str = Field(default="", max_length=3000)
    plot_setting: str = Field(default="", max_length=1500)
    male_lead_archetype: str = Field(default="", max_length=1500)
    initial_relations: list[str] = Field(default_factory=list)
    drama_level: int = Field(default=3, ge=1, le=5)
    romance_arc: str = Field(default="", max_length=1500)
    extra_wishes: str = Field(default="", max_length=3000)
    protagonist_orientation: str = Field(default="men", pattern=r"^(men|women|all)$")
    auto_generate_characters: bool = Field(default=True)
    manual_characters: list[dict[str, Any]] = Field(default_factory=list)


class RefreshStoryDetailsRequest(BaseModel):
    source_work: str = Field(default="", max_length=240)
    title: str = Field(default="", max_length=120)
    world_setting: str = Field(default="", max_length=6000)
    protagonist_profile: str = Field(default="", max_length=3000)
    protagonist_orientation: str = Field(default="men", pattern=r"^(men|women|all)$")
    auto_generate_characters: bool = Field(default=True)
    manual_characters: list[dict[str, Any]] = Field(default_factory=list)


class CharacterUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    tag: str | None = Field(default=None, max_length=40)
    role: str | None = Field(default=None, max_length=120)
    mood: str | None = Field(default=None, max_length=60)
    relationship: int | None = Field(default=None, ge=0, le=100)
    traits: list[str] | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=500)
    is_alive: bool | None = Field(default=None)
    location_name: str | None = Field(default=None, max_length=120)
    structure_name: str | None = Field(default=None, max_length=120)
    zone_name: str | None = Field(default=None, max_length=100)
    appearance: str | None = Field(default=None, max_length=240)
    outfit: str | None = Field(default=None, max_length=240)
    hairstyle: str | None = Field(default=None, max_length=140)
    physical_state: str | None = Field(default=None, max_length=180)


class LlamaProfileRequest(BaseModel):
    model_key: str = Field(..., min_length=1, max_length=260)
    launch_args: str = Field(default="", max_length=1000)


class LlamaSwitchRequest(BaseModel):
    model_key: str = Field(..., min_length=1, max_length=260)
    launch_args: str | None = Field(default=None, max_length=1000)


class UpdateProfileRequest(BaseModel):
    avatar_url: str | None = Field(default=None, max_length=300000)


class ChangePasswordRequest(BaseModel):
    code: str = Field(default="")
    new_password: str = Field(default="")


class ImageGenSettingsRequest(BaseModel):
    enabled: bool | None = Field(default=None)
    auto_generate_in_story: bool | None = Field(default=None)
    comfyui_dir: str | None = Field(default=None, max_length=260)
    comfyui_url: str | None = Field(default=None, max_length=120)
    autostart_comfyui: bool | None = Field(default=None)
    diffusion_model: str | None = Field(default=None, max_length=260)
    text_encoder: str | None = Field(default=None, max_length=260)
    vae_model: str | None = Field(default=None, max_length=260)
    style_preset: str | None = Field(default=None, max_length=60)
    width: int | None = Field(default=None, ge=512, le=1280)
    height: int | None = Field(default=None, ge=512, le=1280)
    steps: int | None = Field(default=None, ge=6, le=50)
    cfg: float | None = Field(default=None, ge=1.0, le=5.0)
    auto_turn_cooldown: int | None = Field(default=None, ge=1, le=20)
    max_gpu_temp_c: int | None = Field(default=None, ge=65, le=88)
    cooldown_seconds: int | None = Field(default=None, ge=10, le=300)
    timeout_seconds: int | None = Field(default=None, ge=60, le=600)
    vram_swap_with_llama: bool | None = Field(default=None)
    lowvram_mode: bool | None = Field(default=None)


class ImageGenTestRequest(BaseModel):
    prompt: str = Field(
        default="cinematic book illustration of a cozy moonlit library with warm candlelight and glowing dust motes, detailed, atmospheric",
        max_length=1200,
    )


class IllustrateMessageRequest(BaseModel):
    custom_prompt: str = Field(default="", max_length=1200)


class ChatImageAttachment(BaseModel):
    filename: str = "reference.png"
    mime_type: str = "image/png"
    data_base64: str = ""


class GenerateChatImageRequest(BaseModel):
    prompt: str = ""
    images: list[ChatImageAttachment] = Field(default_factory=list)
    count: int = Field(default=1, ge=1, le=8)
    width: int | None = Field(default=None, ge=256, le=1536)
    height: int | None = Field(default=None, ge=256, le=1536)
    steps: int | None = Field(default=None, ge=1, le=60)
    cfg: float | None = Field(default=None, ge=0.5, le=15.0)
    denoise: float | None = Field(default=None, ge=0.05, le=1.0)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    negative_prompt: str | None = Field(default=None, max_length=1200)
    sampler_name: str | None = Field(default=None, max_length=64)
    style_preset: str | None = Field(default=None, max_length=64)


class VideoGenSettingsRequest(BaseModel):
    enabled: bool | None = Field(default=None)
    model_family: str | None = Field(default=None, pattern=r"^(wan22_5b|wan21_1_3b)$")
    diffusion_model: str | None = Field(default=None, max_length=260)
    text_encoder: str | None = Field(default=None, max_length=260)
    vae_model: str | None = Field(default=None, max_length=260)
    lora_name: str | None = Field(default=None, max_length=260)
    lora_strength: float | None = Field(default=None, ge=0.0, le=2.0)
    width: int | None = Field(default=None, ge=256, le=1280)
    height: int | None = Field(default=None, ge=256, le=1280)
    duration_sec: float | None = Field(default=None, ge=1.0, le=8.0)
    fps: int | None = Field(default=None, ge=8, le=30)
    steps: int | None = Field(default=None, ge=1, le=60)
    cfg: float | None = Field(default=None, ge=1.0, le=12.0)
    shift: float | None = Field(default=None, ge=1.0, le=12.0)
    negative_prompt: str | None = Field(default=None, max_length=1200)


class GenerateChatVideoRequest(BaseModel):
    prompt: str = Field(..., max_length=2000)
    images: list[str] = Field(default_factory=list, max_length=4)
    model_family: str | None = Field(default=None, pattern=r"^(wan22_5b|wan21_1_3b)$")
    width: int | None = Field(default=None, ge=256, le=1280)
    height: int | None = Field(default=None, ge=256, le=1280)
    duration_sec: float | None = Field(default=None, ge=1.0, le=8.0)
    fps: int | None = Field(default=None, ge=8, le=30)
    steps: int | None = Field(default=None, ge=1, le=60)
    cfg: float | None = Field(default=None, ge=1.0, le=12.0)
    shift: float | None = Field(default=None, ge=1.0, le=12.0)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    negative_prompt: str | None = Field(default=None, max_length=1200)
    lora_name: str | None = Field(default=None, max_length=260)
    lora_strength: float | None = Field(default=None, ge=0.0, le=2.0)


class AnimateMessageRequest(BaseModel):
    custom_prompt: str = Field(default="", max_length=2000)
    model_family: str | None = Field(default=None, pattern=r"^(wan22_5b|wan21_1_3b)$")
    width: int | None = Field(default=None, ge=256, le=1280)
    height: int | None = Field(default=None, ge=256, le=1280)
    duration_sec: float | None = Field(default=None, ge=1.0, le=8.0)
    fps: int | None = Field(default=None, ge=8, le=30)
    steps: int | None = Field(default=None, ge=1, le=60)
    cfg: float | None = Field(default=None, ge=1.0, le=12.0)
    shift: float | None = Field(default=None, ge=1.0, le=12.0)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    negative_prompt: str | None = Field(default=None, max_length=1200)
    lora_name: str | None = Field(default=None, max_length=260)
    lora_strength: float | None = Field(default=None, ge=0.0, le=2.0)




