"""FastAPI Web 层配置。"""
from pathlib import Path

from agent.env_utils import MONGODB_URI, MONGODB_DB_NAME

PROJECT_ROOT = Path(__file__).parent.parent

API_TITLE = "Cloud Agent Platform"
API_VERSION = "1.0.0"
API_DESCRIPTION = "云端自主 Agent 运行平台"

MONGODB_CHECKPOINT_COLLECTION = "checkpoints"

HOST = "0.0.0.0"
PORT = 8090
