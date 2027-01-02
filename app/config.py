from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # paths
    knowledge_base_path: Path = ROOT / "knowledge-base"
    chroma_path: Path = ROOT / "preprocessed_db"
    collection_name: str = "docs"

    # models
    openai_api_key: str = ""
    llm_model: str = "openai/gpt-4.1-nano"
    embedding_model: str = "text-embedding-3-large"

    # tuning
    chunk_size: int = 800
    chunk_overlap: int = 150
    top_k: int = 5
    max_retries: int = 2
    
    chunk_tokens: int = 500
    overlap_tokens: int = 80
    small_tokens: int = 60

    # services (used later)
    opensearch_url: str = "http://localhost:9200"
    database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"

    # tracing (used later)
    langfuse_host: str = "http://localhost:3001"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    
    web_urls: list[str] = []
    force_ocr: bool = False      # True if PDF text comes out garbled
    max_file_mb: int = 50
    
    
settings = Settings()