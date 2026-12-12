"""Runtime configuration, read from environment variables prefixed with SAATHI_ (or backend/.env).

Paid providers (Bedrock, Anthropic API) are opt-in twice: the provider must be selected AND
SAATHI_ALLOW_PAID_CALLS must be true. The default configuration never makes a billable call.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAATHI_", env_file=".env", extra="ignore")

    # Storage
    data_dir: Path = Path("data")

    # Model providers. "offline" / "local" are free and run on this machine.
    # groq, gemini, openrouter and ollama are free-tier / local models reached through one
    # OpenAI-compatible connector; "openai_compat" is any other such endpoint (counted as paid).
    llm_provider: Literal["offline", "groq", "gemini", "openrouter", "ollama", "openai_compat",
                          "bedrock", "anthropic"] = "offline"
    embed_provider: Literal["local", "bedrock", "fastembed"] = "local"
    # Free multilingual model run locally by fastembed (`uv sync --extra semantic`; ~220 MB, downloaded once).
    fastembed_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    model_cache_dir: Path = Path.home() / ".cache" / "saathi-models"
    rerank_provider: Literal["none", "bedrock"] = "none"
    allow_paid_calls: bool = False

    aws_region: str = "ap-south-1"
    bedrock_answer_model: str = "anthropic.claude-sonnet-5-5"
    bedrock_router_model: str = "anthropic.claude-haiku-5-5"
    bedrock_embed_model: str = "amazon.titan-embed-text-v2:0"
    bedrock_rerank_model: str = "cohere.rerank-v3-5:0"
    anthropic_answer_model: str = "claude-sonnet-5-5"
    anthropic_router_model: str = "claude-haiku-5-5"

    # OpenAI-compatible providers. Leave blank to use the provider's defaults (see llm.PRESETS).
    # The key can also come from GROQ_API_KEY / GEMINI_API_KEY / OPENROUTER_API_KEY.
    llm_api_key: SecretStr = SecretStr("")
    llm_base_url: str = ""
    llm_model: str = ""
    llm_fast_model: str = ""          # used for follow-up rewriting; defaults to llm_model
    llm_timeout_s: float = 30.0
    llm_max_retries: int = 2

    # Crawling
    sitemap_urls: list[str] = [
        "https://www.au.bank.in/sitemap-index.xml",
        "https://www.au.bank.in/sitemap.xml",
    ]
    allowed_hosts: list[str] = ["www.au.bank.in", "au.bank.in"]
    exclude_patterns: list[str] = [
        r"/login",
        r"/netbanking",
        r"/careers?/",
        r"/blog/tag/",
        r"\.(jpg|jpeg|png|gif|svg|webp|zip|mp4)$",
    ]
    user_agent: str = "AUSaathiBot/0.1 (hackathon prototype; respects robots.txt)"
    crawl_concurrency: int = 2
    crawl_delay_s: float = 1.0
    request_timeout_s: float = 20.0
    max_pages: int = 5000
    # Extraction runs in separate processes so parsing never blocks downloads.
    # 0 = auto (one per CPU core, at most 4); 1 = a single background thread, no process pool.
    extract_workers: int = 0
    # URLs matching earlier patterns are crawled first (case-insensitive); the rest follow.
    priority_patterns: list[str] = [
        r"interest-rate|rates?(/|$|-)",
        r"charges|fees|schedule-of",
        r"kyc|documents?-required|eligibility",
        r"fixed-deposit|savings|current-account|loan|credit-card",
    ]
    refresh_hour_ist: int = 2  # nightly refresh time; -1 disables the scheduler
    stale_after_days: int = 365
    # A source page not re-fetched for this long is shown as overdue (the refresh runs every 24 hours).
    source_check_warn_hours: int = 48

    # Retrieval and answering
    chunk_words: int = 220
    chunk_overlap_words: int = 40
    top_k: int = 6
    # Optional cross-encoder re-ranking of the top `rerank_candidates` passages (free local multilingual model).
    rerank: bool = False
    rerank_model: str = "BAAI/bge-reranker-v2-m3-int8"
    rerank_candidates: int = 20
    rerank_keep_weight: float = 0.5   # how much the first-stage order still counts (0 = re-ranker only)
    min_confidence: float = 0.35

    # API
    admin_token: str = "dev-admin-token"  # the "admin" account; `saathi serve` refuses it on a public address
    # Folder of saved pages to index on first start when no index exists yet (the Docker image sets the demo site).
    seed_dir: Path | None = None
    # Named admin accounts, name -> token, e.g. SAATHI_ADMIN_USERS='{"asha": "...", "ravi": "..."}'.
    # With two or more admins, a config change needs approval from an admin other than its author.
    admin_users: dict[str, str] = {}
    config_require_approval: bool = True
    config_canary_percent: int = 10  # share of visitors who see an approved change before it is promoted
    public_keys: list[str] = ["pk_demo_123"]
    allowed_origins: list[str] = ["*"]
    rate_limit_per_min: int = 30
    # "sqlite": one limit across all server processes; "memory": counted per process.
    rate_limit_store: Literal["sqlite", "memory"] = "sqlite"
    session_ttl_s: int = 1800
    review_window_s: int = 3600          # how long an answer can still be 👎'd into the review queue
    review_retention_days: int = 30      # resolved and unresolved review items are deleted after this
    gap_retention_days: int = 30  # how long keywords of unanswered questions are kept
    # Repeat questions (same wording, same language, first turn of a conversation) are answered from a
    # cache that a new index version makes stale. 0 turns the cache off.
    answer_cache_ttl_s: int = 21600
    # Total time an answer may spend waiting for the language model (including retries) before the
    # offline answer is used instead.
    answer_deadline_s: float = 8.0
    # Semantic cache: also reuse an answer for a question with the same meaning (vector similarity at or above
    # the threshold) when language, question type, products, numbers and negation all match. Uses the local
    # multilingual model (`uv sync --extra semantic`); the search itself is unchanged.
    semantic_cache: bool = False
    semantic_cache_threshold: float = 0.92
    # Where follow-up context is kept. "sqlite" lets several server processes share conversations;
    # "memory" is per process (fine for one worker).
    session_store: Literal["sqlite", "memory"] = "sqlite"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "saathi.sqlite3"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    def require_paid(self, what: str) -> None:
        if not self.allow_paid_calls:
            raise RuntimeError(
                f"{what} is a paid provider. Set SAATHI_ALLOW_PAID_CALLS=true to enable it "
                "(it is off by default so nothing is billed by accident)."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
