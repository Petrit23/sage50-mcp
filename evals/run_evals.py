"""Model-in-the-loop evals: ask Claude real questions with this server attached (demo company,
so the right answers are known) and grade the answers.

Each case checks: a sensible tool was called (must_call_any), the answer states the facts the
data supports (must_match), and it avoids known failure modes (must_not_match).

    python evals/run_evals.py                       # all cases via the Claude Code CLI (logged in)
    python evals/run_evals.py low_stock vat_position
    python evals/run_evals.py --tools core --repeat 2
    python evals/compare.py evals/results/A.json evals/results/B.json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))

from sage50_mcp.demo import DemoBackend  # noqa: E402
from sage50_mcp.service import Service  # noqa: E402

SYSTEM = "You help a small business owner understand their accounts. Answer from their Sage data via the tools. Be concise."


def money(x: float) -> str:
    """Regex for an amount written as 3895.05, 3,895.05 or €3,895 (rounded)."""
    whole, cents = f"{x:.2f}".split(".")
    w = whole.lstrip("-")
    grouped = "".join((",?" if i and (len(w) - i) % 3 == 0 else "") + ch for i, ch in enumerate(w))
    alts = [rf"{grouped}\.{cents}"]
    alts.append(f"{int(round(abs(x))):,}".replace(",", ",?") + r"(?![\d.])")
    return "(?:" + "|".join(alts) + ")"


def facts() -> dict[str, str]:
    svc = Service(DemoBackend(date.today()))
    aged = svc.aged_balances("customer", "due", 0.01, 100)
    burren = next(a for a in aged["accounts"] if a["ref"] == "BURREN")
    vat = svc.vat_summary(None, None, None, False)
    mtd = svc.sales_summary(None, None, "customer", 5, True)
    due = date.fromisoformat(vat["return_due"]["date"])
    return {"{burren_total}": money(burren["total"]), "{vat_t3}": money(vat["vat3_estimate"]["T3_payable"]),
            "{due_month}": due.strftime("%B"), "{mtd_net}": money(mtd["total_net"])}


def server_command() -> list[str]:
    exe = ROOT / ".venv" / "bin" / "sage50-mcp"
    return [str(exe)] if exe.exists() else [shutil.which("sage50-mcp") or "sage50-mcp"]


def run_case(case: dict, model: str | None, workdir: Path, tools_menu: str) -> dict:
    workdir.mkdir(parents=True, exist_ok=True)
    cmd0 = server_command()
    cfg = {"mcpServers": {"sage50": {"command": cmd0[0], "args": cmd0[1:] + ["--demo"],
                                     "env": {"SAGE50_TOOLS": tools_menu}}}}
    cfg_path = workdir / f"{case['id']}.mcp.json"
    cfg_path.write_text(json.dumps(cfg))
    cmd = ["claude", "-p", case["question"], "--mcp-config", str(cfg_path), "--strict-mcp-config",
           "--allowedTools", "mcp__sage50__*", "--output-format", "stream-json", "--verbose",
           "--append-system-prompt", SYSTEM]
    if model:
        cmd += ["--model", model]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=workdir)
    tools, answer, usage = [], "", {}
    for line in proc.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            for block in ev.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    tools.append(block["name"].removeprefix("mcp__sage50__"))
        if ev.get("type") == "result":
            answer = ev.get("result", "") or ""
            u = ev.get("usage") or {}
            usage = {"input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                     + (u.get("cache_creation_input_tokens") or 0), "output_tokens": u.get("output_tokens") or 0,
                     "turns": ev.get("num_turns")}
    r = grade(case, tools, answer, proc.returncode, proc.stderr[-500:] if proc.returncode else "", t0)
    r["usage"] = usage
    return r


def grade(case: dict, tools: list[str], answer: str, returncode: int, stderr: str, t0: float,
          subs: dict[str, str] | None = None) -> dict:
    subs = subs if subs is not None else FACTS

    def expand(p: str) -> str:
        for k, v in subs.items():
            p = p.replace(k, v)
        return p

    checks = []
    if case["must_call_any"]:
        checks.append({"check": f"called one of {case['must_call_any']}", "pass": bool(set(case["must_call_any"]) & set(tools))})
    for pat in case["must_match"]:
        pat = expand(pat)
        checks.append({"check": f"mentions /{pat}/", "pass": bool(re.search(pat, answer))})
    for pat in case["must_not_match"]:
        checks.append({"check": f"avoids /{pat}/", "pass": not re.search(expand(pat), answer)})
    return {"id": case["id"], "question": case["question"], "pass": all(c["pass"] for c in checks) and returncode == 0,
            "checks": checks, "tools_called": tools, "answer": answer, "seconds": round(time.time() - t0, 1),
            "stderr": stderr}


FACTS: dict[str, str] = {}


def main() -> int:
    global FACTS
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--tools", default="all")
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()
    FACTS = facts()
    cases = json.loads((HERE / "cases.json").read_text())
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            for i in range(args.repeat):
                r = run_case(case, args.model, Path(tmp) / f"run{i}", args.tools)
                results.append(r)
                print(f"{'PASS' if r['pass'] else 'FAIL'}  {r['id']:<22} {r['seconds']:>6}s  tools={r['tools_called']}",
                      flush=True)
                for c in r["checks"]:
                    if not c["pass"]:
                        print(f"      x {c['check']}")
    passed = sum(r["pass"] for r in results)
    print(f"\n{passed}/{len(results)} passed")
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out / f"{stamp}-{args.tools.replace(',', '+')[:40]}.json").write_text(json.dumps(
        {"model": args.model or "default", "tools_menu": args.tools, "repeat": args.repeat, "passed": passed,
         "total": len(results), "results": results}, indent=2))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
