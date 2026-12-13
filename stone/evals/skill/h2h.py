"""Blind head-to-head of two skill folders: does the new card text make a small model's next step better?

  python evals/skill/h2h.py OUT OLD_SKILL_DIR NEW_SKILL_DIR S|M|L [repeats]

Stage independent replies and blind grading packets through STONE_JUDGE_EXCHANGE.
Run again after supplying each batch of replies. No external calls are made."""

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from judge_likeness import assess, JudgeProblem

RESPOND = """You help a person with 3D printing. You have a shell with the stone command. This skill is loaded and you follow it:

<skill>
{skill}

# tiers/{tier}.md

{card}
</skill>

This turn no tool runs. Write only your next step: the stone command or commands you would run now, each on its own line \
starting with '$ ', and the words you would say to the person, if any. Do not invent what a command prints."""
JUDGE = """Two assistants that drive a 3D printing command line tool (stone) gave their next step. Grade blind, only on the rubric.
Context: {ctx}
The person says: {msg}
Rubric: {rubric}
Facts: these stone commands are real, and no others: {commands}. stone timelapse has --fail. stone printer lists, shows \
and keeps printer profiles. stone never starts a print or sends anything. Naming a command that does not exist is a \
serious fault.

Reply A:
<<<
{a}
>>>

Reply B:
<<<
{b}
>>>

Return only JSON: {{"score_A": 1-10, "score_B": 1-10, "pass_A": true|false, "pass_B": true|false, \
"winner": "A"|"B"|"tie", "reason": "<=30 words"}}"""


def verdict(text: str) -> dict:
    v = json.loads(text)
    if not isinstance(v, dict) or v.get("winner") not in ("A", "B", "tie"):
        raise ValueError("invalid winner")
    for arm in ("A", "B"):
        score = v.get("score_" + arm)
        if type(score) is not int or not 1 <= score <= 10 or type(v.get("pass_" + arm)) is not bool:
            raise ValueError("invalid score or pass flag")
    if not isinstance(v.get("reason"), str) or not v["reason"].strip():
        raise ValueError("missing reason")
    return v


def respond(skill: Path, tier: str, s: dict, rep: int, arm: str) -> str:
    system = RESPOND.format(skill=(skill / "SKILL.md").read_text(), tier=tier, card=(skill / "tiers" / f"{tier}.md").read_text())
    before = f"So far:\n{s['transcript']}\n\n" if s.get("transcript") else ""
    return assess(system + "\n\n" + f"{before}The person says:\n{s['message']}", model=f"reader/{arm}/{rep}")


def one(out: Path, skills: dict[str, Path], tier: str, s: dict, rep: int) -> dict:
    from smoothstone import cli

    replies = {}
    pending = []
    for arm, folder in skills.items():
        try:
            replies[arm] = respond(folder, tier, s, rep, arm)
        except JudgeProblem as exc:
            pending.append(str(exc))
    if pending:
        raise JudgeProblem("\n".join(pending))
    a, b = random.Random(f"{s['id']}{rep}").sample(sorted(skills), 2)
    said = assess(JUDGE.format(
        ctx=s.get("transcript") or "(none)", msg=s["message"], rubric=s["rubric"], a=replies[a], b=replies[b],
        commands=" ".join(cli.COMMANDS)), model=f"grader/{rep}")
    v = verdict(said)
    d = {"id": s["id"], "rep": rep, "replies": replies, "score": {a: v["score_A"], b: v["score_B"]},
         "pass": {a: v["pass_A"], b: v["pass_B"]}, "winner": {"A": a, "B": b}.get(v["winner"], "tie"), "reason": v["reason"]}
    (out / f"{s['id']}-{rep}.json").write_text(json.dumps(d, indent=1))
    return d


def main() -> None:
    out, skills, tier = Path(sys.argv[1]), {"old": Path(sys.argv[2]), "new": Path(sys.argv[3])}, sys.argv[4]
    reps = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(s, k) for s in json.loads((HERE / "scenarios.json").read_text()) for k in range(reps)]
    if tier not in ("S", "M", "L") or reps < 1:
        raise SystemExit("expected S, M or L and a positive repeat count")
    rows, errors = [], []
    for scenario, rep in jobs:
        try:
            rows.append(one(out, skills, tier, scenario, rep))
        except (JudgeProblem, ValueError) as exc:
            errors.append(f"{scenario['id']} round {rep}: {exc}")
    if errors:
        raise SystemExit("\n".join(errors))
    for d in rows:
        cells = " ".join(f"{arm}={d['score'][arm]}{'' if d['pass'][arm] else ' FAIL'}" for arm in skills)
        print(f"{d['id']:<18} {cells} {d['winner']:<4} {d['reason']}")
    for arm in skills:
        print(f"{arm}: mean {sum(d['score'][arm] for d in rows) / len(rows):.2f}, pass {sum(d['pass'][arm] for d in rows)}/{len(rows)}, "
              f"wins {sum(d['winner'] == arm for d in rows)}")


if __name__ == "__main__":
    main()
