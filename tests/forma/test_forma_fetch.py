"""gantrel-forma doctor, fetch, and spec: pinned tarball, --yes gate, SHA256, and tar safety."""

from __future__ import annotations

import hashlib, io, os, shutil, stat, tarfile
from pathlib import Path

import pytest

from gantrel_forma import cli, pin


def _make_tarball(dest: Path, entries: dict[str, bytes], symlink: tuple[str, str] | None = None) -> str:
    with tarfile.open(dest, "w:gz") as tf:
        for name, data in entries.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        if symlink:
            link = tarfile.TarInfo(name=symlink[0])
            link.type, link.linkname = tarfile.SYMTYPE, symlink[1]
            tf.addfile(link)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


def test_doctor_reports_missing_and_install_steps(run):
    code, out = run("doctor", "--json")
    assert code == 1 and out["ok"] is False and out["pinned"] is False
    assert out["install"]["sha256"] == pin.SHA256
    assert any("gantrel-forma fetch --yes" in s for s in out["install"]["steps"])


def test_fetch_refuses_without_yes_and_downloads_nothing(run, release):
    run.env["GANTREL_FORMA_RELEASE"] = release.url
    code, out = run("fetch")
    assert code == 2 and out["ok"] is False and "--yes" in out["error"] and release.requests == []
    assert not (run.home / ".local").exists()


def test_fetch_refuses_non_https_remote_url(run):
    run.env["GANTREL_FORMA_RELEASE"] = "http://example.com/forma"
    code, out = run("fetch", "--yes")
    assert code == 1 and out["ok"] is False and "non-HTTPS" in out["error"]


def test_fetch_refuses_bad_sha256_and_truncated_download(run, release):
    (release.root / pin.TARBALL).write_bytes(b"not the real tarball" * 4)
    run.env["GANTREL_FORMA_RELEASE"] = release.url
    code, out = run("fetch", "--yes")
    assert code == 1 and "not the pinned" in out["error"] and not (run.home / ".local").exists()

    release.cut.add(f"/{pin.TARBALL}")
    code, out = run("fetch", "--yes")
    assert code == 1 and "truncated" in out["error"]


@pytest.mark.parametrize("bad", ["../escape.txt", "package/../../escape.txt", "other/file.txt", "package/a\\b"])
def test_unpack_refuses_traversal_and_symlinks(tmp_path, bad):
    tgz = tmp_path / "bad.tgz"
    _make_tarball(tgz, {bad: b"x"})
    with pytest.raises(cli.Refused):
        cli.unpack_pkg(tgz, tmp_path / "out")

    sym = tmp_path / "sym.tgz"
    _make_tarball(sym, {"package/LICENSE": b"MIT"}, symlink=("package/bin/forma.mjs", "/etc/passwd"))
    with pytest.raises(cli.Refused, match="disallowed entry type"):
        cli.unpack_pkg(sym, tmp_path / "out2")


def test_fetch_unpacks_and_verifies_pinned_package(tmp_path, release, monkeypatch, capsys):
    if not shutil.which("node"):
        pytest.skip("node is not on PATH")
    fake = (f'const a=process.argv.slice(2);'
            f'if(a[0]==="--version")console.log("forma {pin.VERSION}");'
            f'else if(a[0]==="spec")console.log(a.includes("--gbnf")?"root ::= expr":"Forma-Pipe");\n').encode()
    entries = {f"package/{f}": b"stub" for f in pin.REQUIRED_FILES}
    entries["package/bin/forma.mjs"] = fake
    sha = _make_tarball(release.root / pin.TARBALL, entries)

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GANTREL_FORMA_RELEASE", release.url)
    monkeypatch.delenv("GANTREL_FORMA", raising=False)
    monkeypatch.setattr(pin, "SHA256", sha)

    assert cli.main(["fetch", "--yes"]) == 0
    capsys.readouterr()
    assert cli.main(["doctor", "--json"]) == 0
    doc = capsys.readouterr().out
    assert f'"version": "{pin.VERSION}"' in doc and '"pinned": true' in doc and '"runtime": "wasm"' in doc
    assert cli.main(["spec", "--gbnf", "--json"]) == 0
    assert "root ::= expr" in capsys.readouterr().out


def test_gantrel_forma_env_override_and_real_tarball(run, release, tmp_path):
    stub = tmp_path / "forma"
    stub.write_text(f'#!/bin/sh\n[ "$1" = "--version" ] && echo "forma {pin.VERSION}" && exit 0\n'
                    f'[ "$1" = "spec" ] && echo "SPEC:$*" && exit 0\nexit 1\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    run.env["GANTREL_FORMA"] = str(stub)
    code, doc = run("doctor", "--json")
    assert code == 0 and doc["runtime"] == "native" and doc["pinned"] is True
    code, sp = run("spec", "--gbnf", "--json")
    assert code == 0 and "--gbnf" in sp["text"]

    tarball = os.environ.get("GANTREL_FORMA_TARBALL")
    if tarball and Path(tarball).is_file():
        del run.env["GANTREL_FORMA"]
        shutil.copy(tarball, release.root / pin.TARBALL)
        run.env["GANTREL_FORMA_RELEASE"] = release.url
        code, out = run("fetch", "--yes")
        assert code == 0 and out["ok"] is True and out["sha256"] == pin.SHA256
        code, sp = run("spec", "--gbnf", "--json")
        assert code == 0 and "::=" in sp["text"]
