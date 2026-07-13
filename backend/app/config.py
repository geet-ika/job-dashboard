from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    '''
    Configs for the backend app. The anthropic_api_key is retrieved as a device environment variable
    '''
    anthropic_api_key: str
    database_url: str = "sqlite+aiosqlite:///./jobs.db"
    model_sonnet_46: str = "claude-sonnet-4-6"
    model_cover: str = "claude-opus-4-8"
    frontend_origin: str = "http://localhost:5173"
    adzuna_app_id: str = ""
    adzuna_api_key: str = ""
    model_search_scoring: str = "claude-haiku-4-5"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()