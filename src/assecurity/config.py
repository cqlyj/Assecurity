from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:4b-q4_K_M"

    # Risk APIs
    zarq_mcp_url: str = "https://mcp.zarq.ai/mcp"

    # World ID 4.0
    world_app_id: str = ""
    world_rp_id: str = ""
    world_rp_signing_key: str = ""

    # AgentKit / On-chain
    world_chain_rpc_url: str = "https://worldchain-mainnet.g.alchemy.com/public"
    agentbook_contract: str = "0xA23aB2712eA7BBa896930544C7d6636a96b944dA"
    agent_wallet_private_key: str = ""

    # Storage
    database_url: str = "sqlite:///assecurity.db"


settings = Settings()
