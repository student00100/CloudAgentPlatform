"""环境变量加载 — API Keys、数据库连接、MCP Server 地址等。"""
import os
from dotenv import load_dotenv

load_dotenv()

# ---- AI 模型 ----
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL")
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY")
ZHIPU_BASE_URL = os.getenv("ZHIPU_BASE_URL")
# ---- OpenSandbox ----
OPENSANDBOX_DOMAIN = os.getenv("OPENSANDBOX_DOMAIN", "http://39.100.100.28:8080")

# ---- MongoDB ----
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "cloud_agent_db")

# ---- MCP Server ----
MCP_ANALYSIS_URL = os.getenv("MCP_ANALYSIS_URL")
MCP_TRAIN_TICKET_URL = os.getenv("MCP_TRAIN_TICKET_URL")
