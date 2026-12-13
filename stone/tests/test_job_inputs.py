import multiprocessing
"""Keep job state and user intent intact across commands."""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import os
from threading import Barrier

import pytest

from smoothstone import refs, term
from smoothstone.job import Job, read_json, write_json


def test_restore_brief(tmp_path):
    job = Job(tmp_path)
    request = "#8 screw holder\n\n# Request\n#10 screws too"
    job.create(request)
    assert Job(tmp_path).request() == request


@pytest.mark.parametrize("name", ["tough PLA", "PLA+", "PLA Pro", "PLA plus"])
def test_material_aliases(name):
    assert refs.named_material(f"make a holder in {name}") == "PLA+"


def test_plain_pla():
    assert refs.named_material("make a holder in PLA") == "PLA"
    assert refs.named_material("PLA prototype") == "PLA"


@pytest.mark.parametrize("protocol", ["kitty", "sixel", "iterm"])
def test_only_explicit_graphics_can_be_piped(protocol):
    env = {"STONE_IMAGES": protocol}
    assert term.protocol({"TERM": "xterm-kitty"}, tty=False) is None
    assert term.protocol(env, tty=False) == protocol
    assert term.protocol(env, tty=True) == protocol


def test_independent_atomic_writes(tmp_path, monkeypatch):
    path = tmp_path / "plan.json"
    barrier = Barrier(2, timeout=10)
    replace = os.replace

    def publish(src, dst):
        barrier.wait()
        replace(src, dst)

    monkeypatch.setattr(os, "replace", publish)
    with ThreadPoolExecutor(2) as workers:
        list(workers.map(lambda value: write_json(path, value), [1, 2]))
    assert read_json(path) in (1, 2)
    assert list(tmp_path.iterdir()) == [path]


def test_failed_publish_preserves_previous_value(tmp_path, monkeypatch):
    path = tmp_path / "plan.json"
    write_json(path, "old")

    def fail(src, dst):
        raise OSError("publication failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="publication failed"):
        write_json(path, "new")
    assert read_json(path) == "old"
    assert list(tmp_path.iterdir()) == [path]


def _record(root, worker):
    job = Job(root)
    for i in range(8):
        name = f"worker-{worker}-{i}"
        job.update(**{name: True})
        job.add_note(name)


def test_parallel_job_writers(tmp_path):
    job = Job(tmp_path)
    job.create("holder")
    with ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as workers:
        list(workers.map(_record, [tmp_path] * 4, range(4)))
    expected = {f"worker-{w}-{i}" for w in range(4) for i in range(8)}
    assert set(job.notes()) == expected
    assert expected <= job.status().keys()


@pytest.mark.parametrize("name", ["status", "notes"])
def test_corrupt_state(tmp_path, name):
    job = Job(tmp_path)
    path = tmp_path / (name + ".json")
    path.write_text("{")
    with pytest.raises(ValueError):
        job.update(passed=True) if name == "status" else job.add_note("later")
    assert path.read_text() == "{"
