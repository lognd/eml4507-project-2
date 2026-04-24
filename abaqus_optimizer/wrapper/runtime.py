from functools import lru_cache
from pathlib import Path
from typing import TypeAlias
import asyncio
import shutil
import tempfile
import json

from abaqus_optimizer.logging import get_logger

JSONSerializable: TypeAlias = (
    None | bool | int | float | str | list["JSONSerializable"] | dict[str, "JSONSerializable"]
)

# If you end up using my script and this list is incomplete; please add to it and pull-request :)
CAE_PATHS: list[Path] = [
    Path(r"C:\SIMULIA\CAE\2025LE\win_b64\resources\install\le\launcher.bat")
]

@lru_cache
def discover_path() -> Path:
    for path in CAE_PATHS:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"Could not find any valid ABAQUS CAE launcher. Please look for the batch file or launcher script, and add it to "
        f"`CAE_PATHS` in `abaqus_optimizer.wrapper.runtime`. The paths that were looked through were: `{'`, `'.join(str(p) for p in CAE_PATHS)}`."
    )

ABAQUS_SEM = asyncio.Semaphore(1)  # I didn't realize only one ABAQUS CAE instance at a time.
async def run_script(script: Path, **kwargs: JSONSerializable) -> dict[str, JSONSerializable]:
    async with ABAQUS_SEM:
        return await _run_script_impl(script, **kwargs)

async def _run_script_impl(script: Path, mesh_size: float = 1.2, **kwargs: JSONSerializable) -> dict[str, JSONSerializable]:
    if not script.is_file():
        raise FileNotFoundError(
            f"Passed a non-existent script, `{script}`, to `run_script` in `abaqus_optimizer.wrapper.runtime`."
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / script.name
        cae_path = Path(tmpdir) / Path(kwargs["cae_file_path"]).name
        arg_path = Path(tmpdir) / "args.json"
        res_path = Path(tmpdir) / "res.json"
        shutil.copy(kwargs["cae_file_path"], cae_path)

        contents = script.read_text()
        contents = contents.replace('BASE_PATH = Path(".")', f'BASE_PATH = Path(r"{str(arg_path.parent.resolve())}")')
        contents = contents.replace('MESH_SIZE = 1.3', f'MESH_SIZE = {mesh_size}')
        tmp_path.write_text(contents)

        kwargs["cae_file_path"] = str(cae_path.resolve())
        json.dump(kwargs, arg_path.open('w'))

        proc = await asyncio.create_subprocess_exec(
            discover_path(), "cae", f'noGUI="{str(tmp_path)}"',
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmp_path.parent
        )

        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            if b"is restricted to 1,000 nodes" in stderr:
                get_logger("abaqus_optimizer.diag").debug("re-run: increased mesh size from %.3g to %.3g", mesh_size, mesh_size + 0.02)
                return await _run_script_impl(script, mesh_size + 0.02, **kwargs)
            raise RuntimeError(
                f"ABAQUS CAE returned with non-zero return code, `{proc.returncode}`:\n"
                f"<BEGIN STDOUT CAPTURE>\n"
                f"{stdout.decode(errors="ignore")}\n"
                f"<END STDOUT CAPTURE>\n"
                f"<BEGIN STDERR CAPTURE>\n"
                f"{stderr.decode(errors="ignore")}\n"
                f"<END STDERR CAPTURE>"
            )
        if stderr and stderr != b"Exit code: 0\n":
            raise RuntimeError(
                f"ABAQUS CAE returned with successful return code, `0`, but a non-empty error stream:\n"
                f"<BEGIN STDOUT CAPTURE>\n"
                f"{stdout.decode(errors="ignore")}\n"
                f"<END STDOUT CAPTURE>\n"
                f"<BEGIN STDERR CAPTURE>\n"
                f"{stderr.decode(errors="ignore")}\n"
                f"<END STDERR CAPTURE>"
            )

        return json.load(res_path.open())
