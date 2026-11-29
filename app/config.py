from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://recon:recon@localhost:5432/recon"

    # Matching tolerances (absolute). Boundary is inclusive: |a - b| <= tolerance matches.
    price_tolerance: Decimal = Decimal("0.0001")
    quantity_tolerance: Decimal = Decimal("0")

    # Exception SLA by severity (hours until due)
    sla_hours_high: int = 4
    sla_hours_medium: int = 24
    sla_hours_low: int = 72

    def sla_hours(self, severity: str) -> int:
        return {"HIGH": self.sla_hours_high, "MEDIUM": self.sla_hours_medium}.get(
            severity, self.sla_hours_low
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
