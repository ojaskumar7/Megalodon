from dataclasses import dataclass
from pathlib import Path

import tomllib


@dataclass(frozen=True)
class Settings:
    storage_directory: Path
    workers: int = 4
    max_upload_bytes: int = 5_000_000_000
    persistent_file_bytes: int = 500_000_000
    disk_budget_bytes: int = 20_000_000_000
    free_reserve_bytes: int = 10_000_000_000

    @classmethod
    def load(cls, path: Path = Path("megalodon.toml")):
        with path.open("rb") as source:
            values = tomllib.load(source)
        values["storage_directory"] = (path.parent / values["storage_directory"]).resolve()
        settings = cls(**values)
        for key, value in vars(settings).items():
            if key != "storage_directory" and (type(value) is not int or value < 0):
                raise ValueError(f"{key} must be a nonnegative integer")
        if not settings.workers or not settings.max_upload_bytes or not settings.disk_budget_bytes:
            raise ValueError("workers, max_upload_bytes and disk_budget_bytes must be positive")
        return settings
