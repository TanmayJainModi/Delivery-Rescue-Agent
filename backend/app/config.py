from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings,
                                   file_secret_settings):
        """Normally the computer's own settings beat .env. Not for API keys: another project's
        key on the same computer would be used, and paid for, without anyone noticing."""
        def keys_in_our_file():
            return {name: value for name, value in dotenv_settings().items()
                    if name.endswith("_api_key") and value}
        return init_settings, keys_in_our_file, env_settings, dotenv_settings, file_secret_settings

    tms_base_url: str = "https://em6eedf3kv.ap-south-1.awsapprunner.com"
    tms_api_key: str = ""
    database_url: str = "sqlite:///./rescue.db"

    gemini_api_key: str = ""
    llm_model: str = "gemini-3.1-flash-lite"

    # Main LLM. Backups: Gemini, then Groq. Each is used only if it has a key.
    sarvam_api_key: str = ""
    sarvam_model: str = "deepseekv4.1-flash-1214"

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Phone or email of the ops team, given to angry customers. Empty: "just write here".
    ops_contact: str = ""

    # Password for the staff screen at /ops. Empty: the screen is off.
    ops_password: str = ""
    # To show the AI cost in rupees
    usd_inr: float = 90

    # Practice chats on WhatsApp through Twilio's test number. Empty: off
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""

    # Voice calls on the website for customers who don't reply. Needs the Sarvam key
    voice_calls: bool = False
    voice_calls_per_day: int = 100

    # Collect failures and send first messages in the background
    run_workers: bool = False
    # Public page that lists chats and starts test ones. Keep off with real customers.
    demo_page: bool = False
    # The two addresses the graders' program uses (/api/eval/conversations)
    eval_doors: bool = False
    # The TMS in the challenge text, where the graders make their keys. It and tms_base_url may
    # be separate systems that refuse each other's keys, so the graders' doors try both.
    eval_tms_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"

    # When a customer goes quiet: one reminder, then a person. To agree with Dellivery.
    remind_after_minutes: float = 60
    hand_over_after_minutes: float = 60

    poll_seconds: int = 120
    full_sync_minutes: int = 30
    # First messages and reminders go out only between these hours, Indian time. To agree with Dellivery.
    message_start_hour: int = 9
    message_end_hour: int = 21


settings = Settings()
