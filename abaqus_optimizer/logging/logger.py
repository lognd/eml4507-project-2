from __future__ import annotations

import logging
import logging.config
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore[no-redef]


def configure_logging(
    *,
    run_name: str = "optimizer",
    output_dir: Path = Path("."),
    config_path: Path = Path(__file__).parent / "config.toml",
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    with config_path.open("rb") as f:
        config = tomllib.load(f)

    config["handlers"]["run_file"]["filename"] = str(output_dir / f"{run_name}.log")
    config["handlers"]["diag_file"]["filename"] = str(output_dir / f"{run_name}.diag.log")

    logging.config.dictConfig(config)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)