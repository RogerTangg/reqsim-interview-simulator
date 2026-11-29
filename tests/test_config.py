from pathlib import Path

from reqsim.config import load_settings


def test_project_config_loads():
    settings = load_settings(Path("config.yaml"), load_env=False)
    assert settings.model.startswith("anthropic/")
    assert settings.interview.max_turns_per_stakeholder == 12
    assert settings.budget.total_usd == 10.0
