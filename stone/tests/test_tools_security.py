"""Security regressions for stone/scripts/heavy and stone/tools/figure/fetch.py."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

STONE_ROOT = Path(__file__).resolve().parents[1]


def _load_fetch():
    spec = importlib.util.spec_from_file_location("figure_fetch", STONE_ROOT / "tools/figure/fetch.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_heavy_does_not_eval_heavy_threads(tmp_path):
    env = dict(os.environ)
    env.pop("OPENBLAS_NUM_THREADS", None)
    env.pop("MKL_NUM_THREADS", None)
    env["HEAVY_THREADS"] = '4}"; echo INJECTED_OK; #'
    env["OMP_NUM_THREADS"] = "1"
    env["HEAVY_TMP"] = str(tmp_path)
    out = subprocess.run(
        ["sh", str(STONE_ROOT / "scripts/heavy"), "true"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert out.stdout == ""
    assert "INJECTED_OK" not in out.stderr
    echoed = subprocess.run(
        ["sh", str(STONE_ROOT / "scripts/heavy"), "sh", "-c", "printf '%s|%s' \"$OMP_NUM_THREADS\" \"$OPENBLAS_NUM_THREADS\""],
        env=env, capture_output=True, text=True, check=True,
    )
    assert echoed.stdout == '1|4}"; echo INJECTED_OK; #'


@pytest.mark.parametrize("bad_repo", ["", "onlyone", "a/b/c", "../evil", "org/..", "org/repo?x=1"])
def test_fetch_rejects_invalid_repo(bad_repo):
    fetch = _load_fetch()
    with pytest.raises(ValueError):
        fetch.validate_repo(bad_repo)


@pytest.mark.parametrize("bad_path", ["", "/tmp/outside.bin", "../../.bashrc", "a/../b", "a\\b", "."])
def test_fetch_rejects_unsafe_remote_paths(tmp_path, bad_path):
    fetch = _load_fetch()
    with pytest.raises(ValueError):
        fetch.safe_dest(tmp_path, bad_path)


def test_fetch_rejects_symlink_inside_dest_and_allows_nested_file(tmp_path):
    fetch = _load_fetch()
    outside = tmp_path.parent / "outside_target"
    outside.mkdir(exist_ok=True)
    link = tmp_path / "escape"
    link.symlink_to(outside)
    with pytest.raises(ValueError):
        fetch.safe_dest(tmp_path, "escape/file.bin")
    ok = fetch.safe_dest(tmp_path, "weights/model.safetensors")
    assert ok == (tmp_path / "weights/model.safetensors").resolve()
