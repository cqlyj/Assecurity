from __future__ import annotations

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # LLM
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:4b-q4_K_M"

    # Risk APIs
    zarq_mcp_url: str = "https://mcp.zarq.ai/mcp"

    # World ID 4.0 — session proofs require app_id + rp_id + signing key
    world_app_id: str = ""
    world_rp_id: str = ""
    world_rp_signing_key: SecretStr = SecretStr("")

    # On-chain — defaults to local Anvil
    world_chain_rpc_url: str = "http://127.0.0.1:8545"
    chain_id: int = 31337
    agentbook_contract: str = "0xA23aB2712eA7BBa896930544C7d6636a96b944dA"
    agent_wallet_private_key: SecretStr = SecretStr("")


settings = Settings()
