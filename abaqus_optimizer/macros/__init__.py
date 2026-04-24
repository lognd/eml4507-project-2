from typing import Literal
from pathlib import Path

Macro = Literal["run_sketch_params"]

PARENT_DIR = Path(__file__).parent
MACRO_PATHS: dict[Macro, Path] = {
    "run_sketch_params": PARENT_DIR / "run_sketch_params.py"
}