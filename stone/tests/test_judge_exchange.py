"""A changed exhibit or instruction must never inherit a passing judgment."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import judge_likeness as jl


def test_bound_exchange(tmp_path, monkeypatch):
    exchange = tmp_path / "exchange"
    monkeypatch.setenv("STONE_JUDGE_EXCHANGE", str(exchange))
    exhibits = tmp_path / "input"
    exhibits.mkdir()
    image = exhibits / "view.png"
    image.write_bytes(b"first")
    def assess():
        return jl.assess(f"Grade {image}", folder=exhibits)
    with pytest.raises(jl.JudgeProblem, match="pending"):
        assess()
    packet, = exchange.iterdir()
    assert (packet / "prompt.txt").read_text() == "Grade view.png"
    (packet / "reply.txt").write_text('{"score":8,"conflicts":[]}')
    assert jl.parse(assess())["score"] == 8
    image.write_bytes(b"second")
    with pytest.raises(jl.JudgeProblem, match="pending"):
        assess()
    image.write_bytes(b"first")
    (packet / "view.png").write_bytes(b"altered")
    with pytest.raises(jl.JudgeProblem, match="changed"):
        assess()


@pytest.mark.parametrize("text", ['{"score":true}', '{"score":8.7}', '{"score":9,"conflicts":[0]}', '{}',
                                  '{"score":9}', '{"score":9,"conflicts":[],"usable":"false"}'])
def test_invalid_grade_cannot_pass(text):
    with pytest.raises(jl.JudgeProblem):
        jl.parse(text)


def test_offline_photo_comparison_uses_only_the_matching_reply(tmp_path, monkeypatch):
    from PIL import Image

    root = tmp_path / "review"
    monkeypatch.setenv("STONE_JUDGE_EXCHANGE", str(root))
    monkeypatch.setenv("STONE_NETWORK", "0")
    job = tmp_path / "job"
    source = job / "image/figure/sample"
    source.mkdir(parents=True)
    Image.new("RGB", (32, 32), "white").save(source / "style.png")
    reference = tmp_path / "answer-name.png"
    Image.new("RGB", (32, 32), "gray").save(reference)
    with pytest.raises(jl.JudgeProblem, match="pending"):
        jl.judge_photo(job, "a small ceramic cup", reference)
    packet, = root.iterdir()
    assert {p.name for p in packet.iterdir()} == {"reference.png", "render.png", "prompt.txt"}
    text = (packet / "prompt.txt").read_text()
    assert str(tmp_path) not in text and reference.name not in text
    reply = packet / "reply.txt"
    reply.write_text('{"score":2,"conflicts":[]}')
    assert not jl.judge_photo(job, "a small ceramic cup", reference)["pass"]
    reply.write_text('{"score":9,"conflicts":[]}')
    assert jl.judge_photo(job, "a small ceramic cup", reference)["pass"]
    reply.rename(packet / "prior.txt")
    reply.symlink_to(packet / "prior.txt")
    with pytest.raises(jl.JudgeProblem):
        jl.judge_photo(job, "a small ceramic cup", reference)


def test_missing_view_reviewer_fails_grade(tmp_path, monkeypatch):
    import run

    monkeypatch.delenv("STONE_JUDGE_EXCHANGE", raising=False)
    (tmp_path / "build").mkdir()
    (tmp_path / "build/views.png").write_bytes(b"views")
    grade = run.judge_run(tmp_path, tmp_path, "cup", {}, {"pass": True, "why": ["all checks pass"]})
    assert grade["pass"] is False and grade["judge"] is None
    assert "STONE_JUDGE_EXCHANGE" in grade["why"][0]


def test_unusable_landmark_reference_cannot_pass(tmp_path, monkeypatch):
    import models_grade

    (tmp_path / "build").mkdir()
    (tmp_path / "build/views.png").write_bytes(b"views")
    monkeypatch.setattr(jl, "reference", lambda title: {"title": title, "url": "mock.jpg"})
    monkeypatch.setattr(jl, "_get", lambda url: b"photo")
    monkeypatch.setattr(jl, "_suffix", lambda data: ".jpg")
    monkeypatch.setattr(jl, "assess", lambda *a, **k: '{"score":10,"usable":false,"conflicts":[]}')
    result = models_grade.judged(tmp_path, tmp_path, {"request": "Tower", "expect": {"models": {"wikipedia": "Tower"}}},
                                 {"pass": True, "why": ["all checks pass"]})
    assert result["pass"] is False and "unusable" in result["why"][0]


def test_blind_card_comparison(tmp_path, monkeypatch):
    import json
    from skill import h2h

    exchange = tmp_path / "exchange"
    monkeypatch.setenv("STONE_JUDGE_EXCHANGE", str(exchange))
    skills = {arm: tmp_path / arm for arm in ("old", "new")}
    for arm, folder in skills.items():
        (folder / "tiers").mkdir(parents=True)
        (folder / "SKILL.md").write_text("private-" + arm)
        (folder / "tiers/S.md").write_text("one step")
    scenario = {"id": "fit", "message": "Will it fit?", "rubric": "Uses stone fit."}

    def run_case(rep=0):
        return h2h.one(tmp_path, skills, "S", scenario, rep)

    with pytest.raises(jl.JudgeProblem, match="pending"):
        run_case()
    readers = set(exchange.iterdir())
    assert len(readers) == 2
    for packet in readers:
        correct = "private-new" in (packet / "prompt.txt").read_text()
        (packet / "reply.txt").write_text("$ stone fit" if correct else "guess")
    with pytest.raises(jl.JudgeProblem, match="pending"):
        run_case()
    grader, = set(exchange.iterdir()) - readers
    prompt = (grader / "prompt.txt").read_text()
    assert "private-" not in prompt
    a = prompt.index("$ stone fit") < prompt.index("guess")
    verdict = {"score_A": 10 if a else 1, "score_B": 1 if a else 10, "pass_A": a, "pass_B": not a,
               "winner": "A" if a else "B", "reason": "Checks fit"}
    (grader / "reply.txt").write_text(json.dumps({**verdict, "pass_A": "false"}))
    with pytest.raises(ValueError, match="pass flag"):
        run_case()
    (grader / "reply.txt").write_text(json.dumps(verdict))
    result = run_case()
    assert result["winner"] == "new" and result["pass"] == {"new": True, "old": False}
    with pytest.raises(jl.JudgeProblem, match="pending"):
        run_case(1)
    assert len(set(exchange.iterdir()) - readers) == 3


def test_missing_required_faults_in_exhibit_fails_closed(tmp_path, monkeypatch):
    import run

    (tmp_path / "build").mkdir()
    (tmp_path / "build/views.png").write_bytes(b"views")
    # boundaries.png is absent while faults_in requires boundaries: must fail closed without invoking judge.
    grade = run.judge_run(tmp_path, tmp_path, "jacket", {"faults_in": ["boundaries"]}, {"pass": True, "why": ["all checks pass"]})
    assert grade["pass"] is False and grade["judge"] is None
    assert "boundaries.png" in grade["why"][0]


def test_distill_walk_skips_codex_reasoning_and_length_cut_turns():
    import distill

    codex_log = {
        "pass": True,
        "why": ["all checks pass"],
        "steps": [
            {"step": 1, "phase": 0, "tool_calls": [], "reasoning": "check status first"},
            {"step": 2, "phase": 0, "tool_calls": [{"name": "stone", "args": {"command": "status"}, "result": "NEXT: stone done"}]},
            {"step": 3, "phase": 0, "tool_calls": [], "reasoning": ""},
            {"step": 4, "phase": 0, "tool_calls": [{"name": "stone", "args": {"command": "done"}, "result": "NEXT: done"}]},
        ],
    }
    assert distill.walk(codex_log)["kind"] == "pass"

    cut_log = {
        "pass": True,
        "why": ["all checks pass"],
        "steps": [
            {"step": 1, "phase": 0, "finish_reason": "length", "tool_calls": []},
            {"step": 2, "phase": 0, "tool_calls": [{"name": "stone", "args": {"command": "status"}, "result": "NEXT: done"}]},
        ],
    }
    assert distill.walk(cut_log)["kind"] == "pass"


def test_sweep_sh_does_not_execute_shell_injection(tmp_path):
    import subprocess

    repo = Path(__file__).resolve().parents[1]
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "a.json").write_text("{}")
    pwn = tmp_path / "pwned"
    out_arg = f"{tmp_path / 'out'}; touch {pwn}"
    subprocess.run(
        ["sh", str(repo / "evals/sweep.sh"), str(specs), out_arg, "1"],
        cwd=repo,
        capture_output=True,
        timeout=30,
    )
    assert not pwn.exists()
