"""全局配置模块 — 模型、沙箱、路径、数据库。"""
from datetime import timedelta
from pathlib import Path

import httpx
from langchain.chat_models import init_chat_model
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.mongodb import MongoDBSaver
from langgraph.store.memory import InMemoryStore
from opensandbox.config import ConnectionConfigSync
from pymongo import MongoClient

from agent.env_utils import (
    DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL,
    ZHIPU_API_KEY, ZHIPU_BASE_URL,
    OPENSANDBOX_DOMAIN,
    MONGODB_URI, MONGODB_DB_NAME,
)

# ============================================================
# 模型配置
# ============================================================
# 主 Agent 模型
MAIN_MODEL = ChatOpenAI(
    model="deepseek-v4-pro",
    temperature=1.1,
    openai_api_key=DEEPSEEK_API_KEY,
    openai_api_base=DEEPSEEK_BASE_URL,
    max_tokens=2560000,
    model_kwargs={"extra_body": {"thinking": {"type": "disabled"}}},
)
# 摘要专用模型（摘要需要稳定输出，temperature 设为较低值）
SUMMARY_MODEL = ChatOpenAI(
    model="deepseek-v4-flash",
    temperature=0.3,
    openai_api_key=DEEPSEEK_API_KEY,
    openai_api_base=DEEPSEEK_BASE_URL,
    max_tokens=2560000,
    model_kwargs={"extra_body": {"thinking": {"type": "disabled"}}},
)
# 备用模型（当主模型故障时使用）
# 注意: GLM 是智谱的模型，使用智谱的 base_url
FALLBACK_MODEL = init_chat_model(
    "glm-5.2",
    model_provider="openai",
    temperature=1.0,
    base_url=ZHIPU_BASE_URL,
    api_key=ZHIPU_API_KEY,
)

# ============================================================
# 沙箱配置
# ============================================================
SANDBOX_CONFIG = ConnectionConfigSync(
    domain=OPENSANDBOX_DOMAIN,
    use_server_proxy=True,
    request_timeout=timedelta(seconds=60),
    transport=httpx.HTTPTransport(limits=httpx.Limits(max_connections=20)),
)

# ============================================================
# 路径常量
# ============================================================
PROJECT_ROOT = Path(__file__).parent.parent
DOWNLOAD_DIR = PROJECT_ROOT / "download"

# 沙箱内路径
SANDBOX_WORKSPACE = "/workspace"       # 代码仓库克隆目标
SANDBOX_OUTPUT = "/output"             # 报告/产物输出
SANDBOX_SKILLS_ROOT = "/skills"        # 技能根路径
SANDBOX_MEMORIES_ROOT = "/memories"    # 用户长期记忆

# 本地资源目录
LOCAL_SKILLS_DIR = PROJECT_ROOT / "agent" / "skills"
LOCAL_SUBAGENT_CONFIG_DIR = PROJECT_ROOT / "agent" / "subagents"
LOCAL_AGENTS_MD = PROJECT_ROOT / "agent" / "memory" / "AGENTS.md"

# ============================================================
# 文件名常量
# ============================================================
AGENTS_MD_FILENAME = "/AGENTS.md"
USER_PREFERENCES_FILENAME = "preferences.md"

# ============================================================
# 用户技能持久化
# ============================================================
PERSISTED_SKILLS_ROOT = "/persisted-skills"
SKILLS_STORE_NAMESPACE = ("skills",)
SCOPE_MAP = {
    "main": "main",
    "train-ticket-agent": "ticket",
    "report-generator": "report",
}

# ============================================================
# MongoDB 配置
# ============================================================
MONGODB_CHECKPOINT_COLLECTION = "checkpoints"

# ============================================================
# 持久化存储
# ============================================================
STORE = InMemoryStore()

_mongodb_client = MongoClient(MONGODB_URI)
CHECKPOINTER = MongoDBSaver(
    client=_mongodb_client,
    db_name=MONGODB_DB_NAME,
    checkpoint_collection_name=MONGODB_CHECKPOINT_COLLECTION,
)
