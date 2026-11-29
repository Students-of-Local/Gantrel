"""gantrel-backplane doctor and fetch: pinned release, --yes gate, hash checks, and cleanup."""

from __future__ import annotations

import hashlib
import io
import tarfile
import urllib.error
import urllib.request

import pytest

from gantrel_backplane import cli, pin

TARGET = cli.target()
if TARGET not in pin.FILES:
    pytest.skip(f"Backplane {pin.VERSION} has no build for {TARGET[0]} {TARGET[1]}", allow_module_level=True)


def installed(home):
    return [p for p in home.rglob("*")]


def tarball(hub_text: str, guard_text: str | None = "#!/bin/sh\necho backplane\n") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, text in (("backplane-hub", hub_text), ("backplane", guard_text)):
            if text is None:
                continue
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def serve(release, body: bytes, listed: str):
    name, _ = pin.FILES[TARGET]
    (release.root / name).write_bytes(body)
    (release.root / pin.SUMS).write_text(f"{listed}  {name}\n")
    return name


def test_doctor_with_nothing_installed_names_the_pinned_file(run, tmp_path):
    empty = tmp_path / "empty-path"
    empty.mkdir()
    run.env["PATH"] = str(empty)
    code, out = run("doctor", "--json")
    assert code == 1 and out["ok"] is False and out["path"] is None and out["pinned"] is False
    name, sha = pin.FILES[TARGET]
    assert out["install"]["url"] == f"{pin.RELEASE}/{name}" and out["install"]["sha256"] == sha
    assert any(sha in s for s in out["install"]["steps"])
    assert installed(run.home) == []


def test_fetch_without_yes_downloads_nothing(run, release):
    serve(release, tarball("x"), pin.FILES[TARGET][1])
    run.env["GANTREL_BACKPLANE_RELEASE"] = release.url
    code, out = run("fetch")
    assert code == 2 and out["ok"] is False and "--yes" in out["error"]
    assert release.requests == [] and installed(run.home) == []


@pytest.mark.parametrize("listed", ["pin", "tampered"])
def test_fetch_refuses_a_file_that_is_not_the_pinned_one(run, release, listed):
    body = tarball(f"#!/bin/sh\necho backplane-hub {pin.VERSION}\n")
    sha = pin.FILES[TARGET][1] if listed == "pin" else hashlib.sha256(body).hexdigest()
    name = serve(release, body, sha)
    run.env["GANTREL_BACKPLANE_RELEASE"] = release.url
    code, out = run("fetch", "--yes")
    assert code == 1 and out["ok"] is False and pin.FILES[TARGET][1] in out["error"]
    assert installed(run.home) == []
    assert (f"/{name}" in release.requests) == (listed == "pin")


def test_a_failed_fetch_removes_only_the_folders_it_made(run, release):
    name = serve(release, tarball(f"#!/bin/sh\necho backplane-hub {pin.VERSION}\n"), pin.FILES[TARGET][1])
    keep = run.home / ".local" / "bin" / "keep"

    def other_program(path):
        if path == f"/{name}":
            keep.parent.mkdir(parents=True)
            keep.write_text("not fetch's")

    release.before = other_program
    run.env["GANTREL_BACKPLANE_RELEASE"] = release.url
    code, out = run("fetch", "--yes")
    assert code == 1 and out["ok"] is False and "not the pinned" in out["error"]
    assert sorted(p.relative_to(run.home).as_posix() for p in installed(run.home)) == [
        ".local",
        ".local/bin",
        ".local/bin/keep",
    ]


@pytest.mark.parametrize("how", ["bad-url", "cut-sums", "cut-tarball"])
def test_a_broken_fetch_prints_its_error_and_leaves_nothing(run, release, how):
    name = serve(release, tarball(f"#!/bin/sh\necho backplane-hub {pin.VERSION}\n"), pin.FILES[TARGET][1])
    release.cut = {"cut-sums": {f"/{pin.SUMS}"}, "cut-tarball": {f"/{name}"}}.get(how, set())
    run.env["GANTREL_BACKPLANE_RELEASE"] = "not-a-url" if how == "bad-url" else release.url
    code, out = run("fetch", "--yes")
    assert code == 1 and out["ok"] is False and out["error"]
    assert installed(run.home) == []


def test_fetch_installs_verified_tarball_and_rejects_missing_guard(tmp_path, monkeypatch, release):
    body = tarball(f"#!/bin/sh\necho backplane-hub {pin.VERSION}\n")
    sha = hashlib.sha256(body).hexdigest()
    name = "backplane-test.tar.gz"
    (release.root / name).write_bytes(body)
    (release.root / pin.SUMS).write_text(f"{sha}  {name}\n")
    monkeypatch.setattr(pin, "FILES", {TARGET: (name, sha)})
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GANTREL_BACKPLANE_RELEASE", release.url)

    rc = cli.main(["fetch", "--yes"])
    assert rc == 0
    hub = cli.data_dir() / "backplane-hub"
    guard = cli.data_dir() / "backplane"
    assert hub.is_file() and guard.is_file()
    assert cli.version_of(str(hub)) == pin.VERSION

    bad_body = tarball(f"#!/bin/sh\necho backplane-hub {pin.VERSION}\n", guard_text=None)
    bad_sha = hashlib.sha256(bad_body).hexdigest()
    (release.root / name).write_bytes(bad_body)
    (release.root / pin.SUMS).write_text(f"{bad_sha}  {name}\n")
    monkeypatch.setattr(pin, "FILES", {TARGET: (name, bad_sha)})
    assert cli.main(["fetch", "--yes"]) == 1


def fake_hub(path, version):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho backplane-hub {version}\n")
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("on_path", ["0.15.3", pin.VERSION])
def test_doctor_prefers_pinned_copy_over_older_path(run, tmp_path, on_path):
    other = fake_hub(tmp_path / "bin" / "backplane-hub", on_path)
    own = fake_hub(run.home / ".local/share/gantrel/backplane" / pin.VERSION / "backplane-hub", pin.VERSION)
    run.env["PATH"] = f"{other.parent}:/usr/bin:/bin"
    code, out = run("doctor", "--json")
    want = other if on_path == pin.VERSION else own
    assert code == 0 and out["ok"] is True and out["path"] == str(want) and out["pinned"] is True


def test_on_windows_doctor_names_and_finds_the_exe(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "target", lambda: ("windows", "x86_64"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.delenv("GANTREL_BACKPLANE", raising=False)
    assert any("backplane-hub.exe" in s for s in cli.install_steps()["steps"])
    exe = cli.data_dir() / "backplane-hub.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert cli.find() == str(exe)


def test_pinned_hashes_match_the_release_sums():
    try:
        with urllib.request.urlopen(f"{pin.RELEASE}/{pin.SUMS}", timeout=60) as r:
            text = r.read().decode()
    except urllib.error.HTTPError as e:
        pytest.fail(f"the release's {pin.SUMS} answered {e.code}: {e.reason}")
    except (urllib.error.URLError, TimeoutError) as e:
        pytest.skip(f"offline, could not read the release's {pin.SUMS}: {e}")
    sums = {
        parts[1].lstrip("*"): parts[0].lower()
        for parts in map(str.split, text.splitlines())
        if len(parts) == 2
    }
    assert {name: sums.get(name) for name, _ in pin.FILES.values()} == dict(pin.FILES.values())
