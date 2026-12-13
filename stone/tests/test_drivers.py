"""Exercise local Stone jobs with intercepted model requests and an isolated Codex stand-in."""
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_harness_drivers", ROOT / "evals" / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
drivers = run.drivers
FAN = ROOT / "evals" / "tuning" / "t1_fan_guard.json"
DUMMY = "dummy-value-for-tests-42"  # stands in for a key; must never reach a log or a CLI


# --- condition names ---------------------------------------------------------------------------
def test_lfm3_and_next_keep_their_condition_names():
    # the floors in floor.json and every old run folder use these
    assert drivers.cond_name("lfm3", "S") == "cardS"
    assert drivers.cond_name("lfm3", "M", 4) == "cardM_compact4"
    assert drivers.cond_name("lfm3", "none") == "cardnone"
    assert drivers.cond_name("next", "S", model="anything") == "next"


def test_a_model_driver_names_the_driver_and_the_model():
    assert drivers.cond_name("openai", "S", model="Qwen3-8B Q4_K_M") == "openai-qwen3-8b-q4-k-m_cardS"
    assert drivers.cond_name("codex", "L", model="gpt-6.1-sol") == "codex-gpt-6.1-sol_cardL"
    assert drivers.cond_name("openai", "S", 3, "lfm3:1.7b") == "openai-lfm3-1.7b_cardS_compact3"
    # run folders split on "__": a model name never adds one
    assert "__" not in drivers.cond_name("openai", "S", model="a__b//c")


# --- openai: a fake /v1/chat/completions that plays a model --------------------------------------
SCRIPT = ["stone status", "stone recipes", "stone show fan_guard", "stone set fan_guard size=120 thickness=3",
          "stone build"]


class FakeChat:
    seen: list = []
    auth: list = []
    cuts = 0  # turns cut at the token limit before the script starts

    @staticmethod
    def respond(req, timeout):
        body = json.loads(req.data)
        FakeChat.seen.append({"path": urlsplit(req.full_url).path, "body": body})
        FakeChat.auth.append(req.get_header("Authorization"))
        n = sum(m["role"] == "tool" for m in body["messages"])
        assert [m["role"] for m in body["messages"][-2:]] != ["assistant", "assistant"]
        if FakeChat.cuts:
            FakeChat.cuts -= 1
            msg, finish = {"role": "assistant", "content": "thinking about the guard "}, "length"
        elif n < len(SCRIPT):
            msg = {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"call_{n}", "type": "function",
                 "function": {"name": "stone", "arguments": json.dumps({"command": SCRIPT[n]})}}]}
            finish = "tool_calls"
        else:
            msg, finish = {"role": "assistant", "content": "The fan guard is ready."}, "stop"
        out = json.dumps({"choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                          "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode()
        return io.BytesIO(out)


@pytest.fixture
def fake_chat(monkeypatch):
    FakeChat.seen, FakeChat.auth, FakeChat.cuts = [], [], 0
    monkeypatch.setattr(drivers._LOCAL, "open", FakeChat.respond)
    return "http://127.0.0.1:8091/v1"


def _main(monkeypatch, tmp_path, *args):
    from smoothstone import cli

    # Use the checkout's CLI directly, including the real recipe and mesh checks.
    def local(command, env, cwd):
        argv = shlex.split(command)
        if argv[0] == "stone":
            argv = argv[1:]
        return cli.run(["--job", env["STONE_JOB"], *argv])[0]

    def setup(spec, spec_path, seed, env, rdir):
        monkeypatch.setenv("STONE_TIER", env["STONE_TIER"])
        return local(shlex.join(["new", spec["request"]]), env, rdir), None

    monkeypatch.setattr(run, "setup_job", setup)
    monkeypatch.setattr(run, "run_stone", local)
    if not (ROOT / "skill" / "tiers").is_dir():
        tiers = tmp_path / "skill" / "tiers"
        tiers.mkdir(parents=True)
        for tier in ("S", "M"):
            (tiers / f"{tier}.md").write_text(f"Test card {tier}")
        monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run, "SCORES", tmp_path / "scores.jsonl")
    monkeypatch.setattr(sys, "argv", ["run.py", str(FAN), "--seed", "1", "--out", str(tmp_path / "runs"), *args])
    run.main()
    (log,) = list((tmp_path / "runs").glob("*/log.json"))
    return json.loads(log.read_text()), log


def test_the_openai_driver_builds_a_part_through_tool_calls(monkeypatch, tmp_path, fake_chat, openscad):
    log, path = _main(monkeypatch, tmp_path, "--driver", "openai", "--model", "fake-model", "--base-url", fake_chat)
    assert log["pass"], log["why"]
    assert log["recipe"] == "fan_guard" and log["params"]["size"] == 120 and log["stl_sha256"]
    assert any(c["name"] == "finger_gap" and c["ok"] for c in log["checks"])
    assert log["condition"] == "openai-fake-model_cardS"
    assert path.parent.name.startswith("t1_fan_guard__openai-fake-model_cardS__s1__")
    assert log["driver"] == "openai" and log["model"] == "fake-model"
    assert log["card_sha256"] == run.sha((run.ROOT / "skill" / "tiers" / "S.md").read_bytes())
    assert isinstance(log["seconds"], float)
    # the same transcript as lfm3: one step per turn, each stone call with its result
    cmds = [c["args"]["command"] for s in log["steps"] for c in s["tool_calls"]]
    assert cmds == SCRIPT and len(log["steps"]) == len(SCRIPT) + 1
    assert "Part ready" in log["steps"][4]["tool_calls"][0]["result"]
    # the request: one tool named stone, the card in the system message, no credentials
    first = FakeChat.seen[0]
    assert first["path"] == "/v1/chat/completions" and first["body"]["model"] == "fake-model"
    assert [t["function"]["name"] for t in first["body"]["tools"]] == ["stone"]
    assert "A skill is loaded" in first["body"]["messages"][0]["content"]
    assert set(FakeChat.auth) == {None}
    line = json.loads((tmp_path / "scores.jsonl").read_text())
    assert line["driver"] == "openai" and line["condition"] == "openai-fake-model_cardS" and line["pass"] == 1


def test_two_cut_turns_in_a_row_go_on_as_one_assistant_message(monkeypatch, tmp_path, fake_chat, openscad):
    FakeChat.cuts = 2
    log, _ = _main(monkeypatch, tmp_path, "--driver", "openai", "--model", "fake-model", "--base-url", fake_chat)
    assert log["pass"], log["why"]
    assert [s.get("finish_reason") for s in log["steps"][:3]] == ["length", "length", "tool_calls"]
    # the third request goes on from one open assistant message holding both cut turns
    third = FakeChat.seen[2]["body"]["messages"]
    assert third[-1] == {"role": "assistant", "content": "thinking about the guard thinking about the guard "}
    # and the chat keeps one assistant turn for the three steps, the tool call on it
    first_call = next(m for m in log["messages"] if m["role"] == "assistant")
    assert first_call["content"].count("thinking about the guard") == 2 and first_call["tool_calls"]


def test_the_openai_driver_reads_ollama_style_arguments(monkeypatch):
    class R:
        def __init__(self, body):
            self.body = body

        def read(self):
            return json.dumps(self.body).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass
    body = {"choices": [{"message": {"content": None, "tool_calls": [
        {"function": {"name": "stone", "arguments": {"command": "stone status"}}}]}, "finish_reason": "stop"}]}
    monkeypatch.setattr(drivers._LOCAL, "open", lambda req, timeout: R(body))
    r = drivers.openai_step("http://localhost/v1", "m", [], run.TOOLS, 1, 10)
    assert r["tool_calls"][0]["id"] == "call0"
    assert json.loads(r["tool_calls"][0]["function"]["arguments"]) == {"command": "stone status"}


@pytest.mark.parametrize("base", ["https://example.org", "http://127.0.0.1.example.org",
                                 "http://localhost@elsewhere", "http://127.0.0.1/?auth=value"])
def test_model_servers_reject_external_or_authenticated_urls(base, monkeypatch):
    monkeypatch.setattr(drivers._LOCAL, "open", lambda *a, **kw: pytest.fail("unexpected request"))
    with pytest.raises(ValueError, match="loopback"):
        drivers.local_post(base, "/completion", {})


def test_local_requests_cannot_follow_redirects_or_use_proxies():
    assert drivers.local_url("http://localhost:8091/") == "http://127.0.0.1:8091"
    assert drivers.local_url("http://[::1]:8091/v1") == "http://[::1]:8091/v1"
    handlers = drivers._LOCAL.handlers
    assert not any(isinstance(h, drivers.urllib.request.ProxyHandler) for h in handlers)
    redirects = [h for h in handlers if isinstance(h, drivers.urllib.request.HTTPRedirectHandler)]
    assert len(redirects) == 1 and redirects[0].redirect_request(None, None, 302, "", {}, "http://example.org") is None


def test_only_supported_model_drivers_are_routed(monkeypatch, tmp_path):
    assert drivers.MODEL_DRIVERS == ("openai", "codex")
    monkeypatch.setattr(drivers, "run_cli", lambda *args: pytest.fail("unexpected CLI"))
    with pytest.raises(ValueError, match="Unsupported CLI driver"):
        drivers.cli_phase("other", "model", "S", "U", {}, tmp_path, tmp_path, tmp_path, 0, None, 1)


def test_next_follows_stone_without_a_provider(monkeypatch, tmp_path):
    def blocked(*args, **kwargs):
        pytest.fail("unexpected provider call")

    monkeypatch.setattr(drivers, "run_cli", blocked)
    monkeypatch.setattr(drivers._LOCAL, "open", blocked)
    log, _ = _main(monkeypatch, tmp_path, "--driver", "next", "--card", "none")
    assert log["condition"] == "next"
    assert log["steps"][0]["tool_calls"][0]["args"]["command"] == "stone status"


def test_the_codex_call_runs_in_the_job_on_the_sign_in(tmp_path):
    env = drivers.cli_env("codex", {"OPENAI_API_KEY": DUMMY, "CODEX_API_KEY": DUMMY, "PATH": "/usr/bin"},
                          Path("/v/bin"))
    assert "OPENAI_API_KEY" not in env and "CODEX_API_KEY" not in env
    argv = drivers.codex_argv("gpt-6.1-sol", tmp_path / "job", "CARD\n\n---\n\nREQ", tmp_path / "last.txt")
    assert argv[:2] == ["codex", "exec"] and argv[-1] == "CARD\n\n---\n\nREQ"
    assert argv[argv.index("-m") + 1] == "gpt-6.1-sol"
    assert argv[argv.index("-s") + 1] == "workspace-write"
    assert argv[argv.index("-C") + 1] == str(tmp_path / "job")
    assert "--json" in argv and "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert not any("api" in a.lower() and "key" in a.lower() for a in argv)
    p = drivers.codex_prompt("CARD", "REQ")
    assert p.startswith("CARD") and p.endswith("REQ")
    again = drivers.codex_argv("m", tmp_path, "more", tmp_path / "l.txt", resume="t-1")
    assert again[:3] == ["codex", "exec", "resume"] and again[-2:] == ["t-1", "more"]


FAKE_CODEX = r'''
import json, os, sys
open(os.environ["FAKE_SEEN"], "w").write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
    "openai": "OPENAI_API_KEY" in os.environ, "job": os.environ.get("STONE_JOB")}))
def out(ev): print(json.dumps(ev), flush=True)
out({"type": "thread.started", "thread_id": "th-1"})
out({"type": "turn.started"})
out({"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "status first"}})
out({"type": "item.completed", "item": {"id": "item_1", "type": "command_execution",
     "command": "/bin/bash -lc 'stone status'", "aggregated_output": "NEXT: stone recipes", "exit_code": 0, "status": "completed"}})
out({"type": "item.completed", "item": {"id": "item_2", "type": "agent_message", "text": "Which fan size?"}})
out({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 3}})
'''


def _fake_cli(tmp_path, monkeypatch, name, text):
    bindir = tmp_path / "fakebin"
    bindir.mkdir(exist_ok=True)
    exe = bindir / name
    exe.write_text(text)
    run_cli = drivers.run_cli

    def launch(argv, env, cwd, timeout):
        assert argv[0] == name
        safe = {k: env[k] for k in ("FAKE_SEEN", "STONE_JOB", "OPENAI_API_KEY") if k in env}
        return run_cli([sys.executable, "-I", str(exe), *argv[1:]], safe, cwd, timeout)

    monkeypatch.setattr(drivers, "run_cli", launch)
    seen = tmp_path / f"{name}_seen.json"
    monkeypatch.setenv("FAKE_SEEN", str(seen))
    return seen


def test_the_codex_driver_logs_its_events_and_grades_the_job(monkeypatch, tmp_path):
    seen = _fake_cli(tmp_path, monkeypatch, "codex", FAKE_CODEX)
    monkeypatch.setenv("OPENAI_API_KEY", DUMMY)
    log, path = _main(monkeypatch, tmp_path, "--driver", "codex", "--model", "gpt-6.1-sol", "--card", "M")
    got = json.loads(seen.read_text())
    assert got["openai"] is False and got["cwd"] == got["job"] == str(path.parent / "job")
    assert got["argv"][got["argv"].index("-C") + 1] == str(path.parent / "job")
    assert got["argv"][-1].startswith(run.SYSTEM) and got["argv"][-1].endswith("The job is ready; use the stone tool.")
    assert log["condition"] == "codex-gpt-6.1-sol_cardM"
    assert [c["args"]["command"] for s in log["steps"] for c in s["tool_calls"]] == ["stone status"]
    assert log["messages"][-1] == {"role": "assistant", "content": "Which fan size?"}
    assert log["cli"][0]["session"] == "th-1" and log["cli"][0]["usage"] == {"input_tokens": 5, "output_tokens": 3}
    assert log["pass"] is False and "no finished part" in log["why"]


def test_a_cli_that_fails_says_why(monkeypatch, tmp_path):
    _fake_cli(tmp_path, monkeypatch, "codex", "import sys\nsys.exit('Not logged in. Please run /login')\n")
    job = tmp_path / "job"
    job.mkdir()
    got = drivers.cli_phase("codex", "gpt-6.3-astra", "SYS", "REQ", {}, Path("/nonexistent"), job, tmp_path,
                            0, None, 30)
    assert got["exit"] == 1 and got["error"] == "exit 1: Not logged in. Please run /login"
    assert got["steps"] == [] and got["argv"][-1] == "<request>"


def test_summary_keeps_model_conditions_apart(tmp_path):
    for i, (cond, ok) in enumerate([("cardS", True), ("codex-gpt-6.1-sol_cardS", False),
                                    ("openai-qwen3-8b-q4-k-m_cardS", True)]):
        d = tmp_path / f"r{i}"
        d.mkdir()
        (d / "log.json").write_text(json.dumps({"spec": "t1_fan_guard", "condition": cond, "seed": 1, "pass": ok,
                                                "why": ["all checks pass" if ok else "no finished part"]}))
    out = subprocess.run([sys.executable, str(ROOT / "evals" / "summary.py"), str(tmp_path)], capture_output=True,
                         text=True, check=True).stdout.splitlines()
    assert out[0].split() == ["spec", "cardS", "codex-gpt-6.1-sol_cardS", "openai-qwen3-8b-q4-k-m_cardS"]
    assert out[1].split() == ["t1_fan_guard", "1/1", "0/1", "1/1"]
    # each column starts where its name does, so long names do not run together
    assert out[1].index("0/1") == out[0].index("codex-gpt-6.1-sol_cardS")


def test_no_route_to_api_billing_reaches_codex():
    bad = {k: DUMMY for k in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL")}
    env = drivers.cli_env("codex", {**bad, "PATH": "/usr/bin", "HOME": "/h"}, Path("/v/bin"))
    assert not set(bad) & set(env)
    assert env["PATH"] == "/v/bin" + os.pathsep + "/usr/bin"


# --- a tool call written as text (climb 4 round 2) ---------------------------------------------
TEXT = "<function=stone>\n<parameter=command>\nshow round_case\n</parameter>\n</function>\n</tool_call>"


def test_text_call_reads_a_call_the_model_wrote_as_text():
    """LFM3 e12 s1 step 4 (climb 4): the call is the end of its reasoning, and no tool_calls came back."""
    c = drivers.text_call("", "Let me run it.\n" + TEXT, "")
    assert c["function"]["name"] == "stone" and json.loads(c["function"]["arguments"]) == {"command": "show round_case"}
    # split by a token cut across two turns
    c = drivers.text_call("thinking <function=stone>\n<parameter=command>\nstone st", "atus\n</parameter>\n</function>")
    assert json.loads(c["function"]["arguments"]) == {"command": "stone status"}
    assert drivers.text_call("I will call <function=stone> later, then say more.") is None
    assert drivers.text_call("<|tool_call_end|>") is None


class TextChat:
    @staticmethod
    def respond(req, timeout):
        body = json.loads(req.data)
        if not any(m["role"] == "tool" for m in body["messages"]):
            msg = {"role": "assistant", "content": "", "reasoning_content": "First the status.\n" +
                   TEXT.replace("show round_case", "stone status")}
        else:
            msg = {"role": "assistant", "content": "Stopping here."}
        out = json.dumps({"choices": [{"index": 0, "message": msg, "finish_reason": "stop"}]}).encode()
        return io.BytesIO(out)


def test_the_openai_driver_runs_a_call_written_as_text_and_logs_it(monkeypatch, tmp_path):
    monkeypatch.setattr(drivers._LOCAL, "open", TextChat.respond)
    log, _ = _main(monkeypatch, tmp_path, "--driver", "openai", "--model", "fake-model", "--base-url",
                   "http://127.0.0.1:8091/v1")
    first = log["steps"][0]
    assert first["text_call"] is True and first["tool_calls"][0]["args"] == {"command": "stone status"}
    assert "NEXT: stone recipes" in first["tool_calls"][0]["result"]
    assert not log["steps"][1].get("text_call")
    assert json.loads((tmp_path / "scores.jsonl").read_text())["text_calls"] == 1
