import logging
import secrets
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

logger = logging.getLogger(__name__)

# The shortest JWT_SECRET accepted in production: 32 bytes of entropy as url-safe base64.
MIN_PROD_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "production" turns on the startup checks in `production_problems` and Secure cookies.
    env: Literal["development", "production"] = "development"

    database_url: str = "sqlite:///./shohojatri.db"
    # Comma-separated in the env file; NoDecode stops pydantic-settings expecting JSON.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    # Where the web app is served, e.g. https://shohojatri.vercel.app (no trailing slash).
    # Share links and QR codes point here. Empty in development: the web app uses its own origin.
    public_web_url: str = ""

    # Signs access and refresh tokens. Empty → a random per-process key (see get_settings).
    jwt_secret: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # True behind HTTPS. Off by default so cookies work on http://localhost; forced on in prod.
    cookie_secure: bool = False

    # Empty key → AI features fall back (CLAUDE.md §5). The model is OpenAI's lightweight one.
    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"
    # Passed as reasoning.effort; empty → the model's default (slower for short tasks).
    openai_reasoning_effort: str = "low"
    openai_timeout_seconds: float = 20
    # Per user per Bangladesh day; above it AI features fall back as if unconfigured. 0 = no cap.
    llm_daily_cap: int = 50

    # Banglalink AppLink (all calls go through app/applink/client.py). Empty credentials →
    # SMS features fall back: password reset by SMS is hidden and campaigns stay in-app only.
    applink_application_id: str = ""
    applink_password: str = ""
    applink_base_url: str = "https://api.applink.com.bd"
    applink_timeout_seconds: float = 15
    # Optional: lets Android's SMS Retriever autofill the OTP.
    applink_application_hash: str = ""
    # Outbound proxy with a fixed IP, which AppLink's allowlist requires (docs/DEPLOY.md).
    applink_proxy_url: str = ""
    # Shared secret in the webhook URLs registered with AppLink; they have no signature.
    applink_webhook_secret: str = ""
    # CaaS mobile-account charging (app/core/caas.py). Provisioned per app on AppLink's side,
    # so it is off until the app is approved for it, even with working credentials.
    applink_caas_enabled: bool = False
    # Charges one user may *start* per hour. Each start texts them an OTP.
    caas_starts_per_user: int = 5

    # OTP password reset. A code costs the subscriber money, so these are deliberately tight.
    otp_daily_cap_per_phone: int = 3  # per Bangladesh day
    otp_requests_per_ip: int = 10  # per hour
    otp_verify_attempts: int = 5  # per challenge
    # Demo mode: no AppLink call, the code is generated locally and returned to the caller so
    # the reset journey can be shown without an approved operator allowlist. The screen says so.
    # Refused under ENV=production by `production_problems`.
    otp_demo_mode: bool = False

    # Campaign SMS sending (app/routers/campaigns.py).
    sms_batch_size: int = 20  # recipients per send-batch call
    sms_per_second: float = 1  # pacing, to stay under AppLink's E1318
    sms_daily_cap: int = 500  # our own ceiling, hit before AppLink's E1319. 0 = no cap

    # --- panel review (SCREENING_SPEC §8) ---
    # A claim a reviewer never finishes goes back into the shared queue after this long, so a
    # doctor who claims a screening and vanishes can't block a parent forever.
    review_claim_hours: int = 24

    # --- activity videos (SCREENING_SPEC §4.10) ---
    # Any S3-compatible bucket; app/storage/client.py is the only caller. All four empty → the
    # app offers no video and runs on measurements alone. Cloudflare R2 (docs/DEPLOY.md):
    # endpoint https://<account-id>.r2.cloudflarestorage.com, region "auto".
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_region: str = "auto"
    s3_timeout_seconds: float = 15
    # One clip per game. A 2-minute free play at ~330 kbit/s is ~5 MB; the headroom is for
    # encoders that overshoot their bitrate.
    clip_max_bytes: int = 20_000_000
    clip_max_seconds: int = 200
    # Clips are deleted this many days after the doctor signs (app/jobs/purge_clips.py). The
    # bucket's own lifecycle rule (90 days, docs/DEPLOY.md) is the backstop for everything else.
    clip_retention_days: int = 30

    # --- remote counselling calls (COUNSELLING_SPEC §7) ---
    # LiveKit (Cloud for the pilot, self-hosted later); app/calls/client.py is the only caller.
    # All three empty → the whole counselling feature is hidden: a session that can't be
    # joined would only waste the parent's money.
    livekit_url: str = ""  # wss://<project>.livekit.cloud
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    # Where the call's audio and video travel, named on the consent screen (OPEN_QUESTIONS #36).
    livekit_region: str = ""

    # Abuse protection for the public demo (app/core/rate_limit.py). 0 turns a limit off.
    login_attempts_per_ip: int = 30  # per 15 minutes
    login_failures_per_account: int = 10  # per 15 minutes; counts wrong passwords only
    signups_per_ip: int = 10  # per hour

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, value: str) -> str:
        # Render (and most hosts) hand out postgres:// or postgresql:// URLs, which SQLAlchemy
        # would open with psycopg2. We ship psycopg 3.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("public_web_url")
    @classmethod
    def _no_trailing_slash(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def applink_configured(self) -> bool:
        return bool(self.applink_application_id and self.applink_password)

    @property
    def _storage_fields(self) -> tuple[str, ...]:
        return (
            self.s3_endpoint_url,
            self.s3_bucket,
            self.s3_access_key_id,
            self.s3_secret_access_key,
        )

    @property
    def storage_configured(self) -> bool:
        return all(self._storage_fields)

    @property
    def _livekit_fields(self) -> tuple[str, ...]:
        return (self.livekit_url, self.livekit_api_key, self.livekit_api_secret)

    @property
    def livekit_configured(self) -> bool:
        return all(self._livekit_fields)

    def production_problems(self) -> list[str]:
        """What a production deploy is missing. Empty when everything required is set."""
        problems = []
        if not self.database_url.startswith("postgresql"):
            problems.append("DATABASE_URL must point at Postgres")
        if len(self.jwt_secret) < MIN_PROD_SECRET_LENGTH:
            problems.append(f"JWT_SECRET must be at least {MIN_PROD_SECRET_LENGTH} characters")
        if not self.openai_api_key:
            problems.append("OPENAI_API_KEY is required")
        if not self.openai_model:
            problems.append("OPENAI_MODEL is required")
        if not self.public_web_url.startswith("https://"):
            problems.append("PUBLIC_WEB_URL must be the https:// address of the web app")
        # AppLink is optional: the app is not approved yet, and production already runs without
        # it. But half-configured would fail silently on the first SMS, so it fails loudly here.
        if bool(self.applink_application_id) != bool(self.applink_password):
            problems.append(
                "APPLINK_APPLICATION_ID and APPLINK_PASSWORD must both be set, or both be empty"
            )
        if self.applink_configured and not self.applink_base_url.startswith("https://"):
            problems.append("APPLINK_BASE_URL must be https:// when AppLink is configured")
        # A charge settles only through the charging notification, which needs the secret.
        if self.applink_caas_enabled and not self.applink_configured:
            problems.append("APPLINK_CAAS_ENABLED needs APPLINK_APPLICATION_ID and _PASSWORD")
        if self.applink_caas_enabled and not self.applink_webhook_secret:
            problems.append("APPLINK_CAAS_ENABLED needs APPLINK_WEBHOOK_SECRET")
        # Video is optional, but half-configured would only fail when a parent's upload does.
        if any(self._storage_fields) and not self.storage_configured:
            problems.append(
                "S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must all be"
                " set, or all be empty"
            )
        if self.storage_configured and not self.s3_endpoint_url.startswith("https://"):
            problems.append("S3_ENDPOINT_URL must be https://")
        # Calls are optional, but half-configured would only fail when a parent tries to join.
        if any(self._livekit_fields) and not self.livekit_configured:
            problems.append(
                "LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must all be set, or all be"
                " empty"
            )
        if self.livekit_configured and not self.livekit_url.startswith("wss://"):
            problems.append("LIVEKIT_URL must be wss://")
        # A locally generated code shown on screen is a demo aid, never a production login path.
        if self.otp_demo_mode:
            problems.append("OTP_DEMO_MODE must be off in production")
        return problems


class ConfigurationError(RuntimeError):
    """Raised at startup so a misconfigured production deploy fails its health check loudly."""


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production:
        problems = settings.production_problems()
        if problems:
            raise ConfigurationError("ENV=production but: " + "; ".join(problems))
        settings.cookie_secure = True
        # The browser only talks to the web origin (Next rewrites /api/v1/*), so CORS only
        # matters for direct calls; allow the web app unless CORS_ORIGINS says otherwise.
        if "cors_origins" not in settings.model_fields_set:
            settings.cors_origins = [settings.public_web_url]
    elif not settings.jwt_secret:
        # Keeps a fresh checkout runnable without committing a secret; the cost is that
        # everyone is logged out whenever the API restarts.
        logger.warning("JWT_SECRET is not set: using a random key, sessions end on restart.")
        settings.jwt_secret = secrets.token_urlsafe(32)
    return settings
