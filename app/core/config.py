import os
try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    PROJECT_NAME: str = Field(default="FoodTrust Intelligence")
    API_V1_STR: str = "/api/v1"
    DATABASE_URL: str = Field(default="sqlite:///./test.db")
    JWT_SECRET_KEY: str = Field(default="change-me-to-a-strong-secret")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    SEED_SAMPLE_DATA: bool = False
    TAVILY_API_KEY: str = ""
    TAVILY_API_URL: str = "https://api.tavily.com/search"
    EVIDENCE_SEARCH_TIMEOUT_SECONDS: int = 15
    EVIDENCE_SEARCH_MAX_RESULTS: int = 5
    EVIDENCE_SEARCH_MIN_INTERVAL_SECONDS: float = 1.0
    OFFICIAL_SOURCE_FRESHNESS_HOURS: int = 168
    NEWS_SOURCE_FRESHNESS_HOURS: int = 168
    PUBLIC_REPORT_SOURCE_FRESHNESS_HOURS: int = 72
    BUSINESS_RESPONSE_SOURCE_FRESHNESS_HOURS: int = 168
    EVIDENCE_REFRESH_STUCK_MINUTES: int = 10
    EVIDENCE_SOURCE_RETRY_MINUTES: int = 30

    class Config:
        env_file = ".env"

settings = Settings()

def get_project_root() -> str:
    """Return the absolute path to the project root directory."""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
