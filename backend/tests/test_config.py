import os
import pytest
from app.config import Settings

def test_config_has_adzuna_credentials():
    """Verify Settings includes Adzuna API fields"""
    os.environ['ADZUNA_APP_ID'] = 'test_id'
    os.environ['ADZUNA_API_KEY'] = 'test_key'
    os.environ['ANTHROPIC_API_KEY'] = 'test'

    settings = Settings()
    assert settings.adzuna_app_id == 'test_id'
    assert settings.adzuna_api_key == 'test_key'
    assert settings.model_search_scoring == 'claude-haiku-4-5'
