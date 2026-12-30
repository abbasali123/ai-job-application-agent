from job_agent.config import Settings


def test_blank_secrets_are_unset():
    s = Settings(_env_file=None, api_key="", openai_api_key="  ", alert_webhook_url="")
    assert s.api_key is None and s.openai_api_key is None and s.alert_webhook_url is None


def test_missing_credentials_and_demo_mode():
    assert Settings(_env_file=None, demo_mode=False).missing_credentials()
    assert Settings(_env_file=None, demo_mode=True).missing_credentials() == []
