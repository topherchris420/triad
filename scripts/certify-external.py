#!/usr/bin/env python3
"""Certify another instrument's scored outputs with TRIAD and keep the result checkable.

  python scripts/certify-external.py experiments/qnp-fez-certify-v1.json            verify; exit 1 on drift
  python scripts/certify-external.py experiments/qnp-fez-certify-v1.json --write    write summary and report
  python scripts/certify-external.py experiments/qnp-fez-certify-v1.json --triad target/release/triad
      also run `triad certify-abstention` on the vendored request and require agreement

The protocol names a vendored request (with its SHA-256 and the producer's commit), the one method used,
and an audit of the method's assumptions. This script checks the hash, recomputes the certificate with the
independent standard-library reference in scripts/verify-certify.py, adds plug-in planning numbers, and
writes results/<id>/summary.json and report.md. Standard library only.

A certificate is a statement under the method's assumptions. When the protocol's assumption audit records
a violation, the report says so beside the status, whatever the status is.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _reference():
    spec = importlib.util.spec_from_file_location("verify_certify", ROOT / "scripts/verify-certify.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VC = _reference()


def plan_hb(coverage, risk, alpha, cmin, delta, candidates):
    """Hoeffding-Bentkus plug-in sequence count, the same formula as triad::certify::plan."""
    joint = coverage * risk
    log_k = math.log(2.0 * candidates / delta)

    def ceil(x):
        return max(1, math.ceil(x)) if math.isfinite(x) and x > 0 else None

    if not (coverage > cmin and (alpha >= 1.0 or joint < alpha * coverage)):
        return None
    risk_n = 1 if alpha >= 1.0 else ceil(log_k / VC.kl(joint - alpha * coverage + alpha, alpha))
    cov_n = ceil(log_k / VC.kl(coverage, cmin))
    return None if risk_n is None or cov_n is None else max(risk_n, cov_n)


def build(protocol_path):
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    raw = (ROOT / protocol["input"]["path"]).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != protocol["input"]["sha256"]:
        raise SystemExit(f"input {protocol['input']['path']} has SHA-256 {digest}, protocol pins {protocol['input']['sha256']}")
    request = json.loads(raw)
    spec, seqs = request["spec"], request["sequences"]
    frames = len(seqs[0]["frames"])
    method = protocol["method"]
    rows = VC.recompute(request, method)
    candidates = []
    for t, row in zip(spec["candidate_thresholds"], rows):
        accepted = sum(f["score"] <= t for s in seqs for f in s["frames"])
        missed = sum(f["score"] <= t and f["incorrect"] for s in seqs for f in s["frames"])
        candidates.append({
            "threshold": t,
            "accepted_frames": accepted,
            "accepted_incorrect_frames": missed,
            "observed_coverage": row["observed_coverage"],
            "observed_conditional_error": missed / accepted if accepted else None,
            "coverage_lower_bound": row.get("coverage_lower_bound"),
            "risk_p_value": row["risk_p_value"],
            "coverage_certified": row["coverage_certified"],
            "risk_certified": row["risk_certified"],
            "qualifies": row["qualifies"],
        })
    qualifying = [c for c in candidates if c["qualifies"]]
    chosen = max(qualifying, key=lambda c: (c["observed_coverage"], -c["threshold"]), default=None)
    alpha, cmin, delta = spec["maximum_accepted_error_rate"], spec["minimum_coverage"], spec["delta"]
    k = len(spec["candidate_thresholds"])
    first = candidates[0]
    plans = []
    for scenario in protocol["planning"]["scenarios"]:
        risk = first["observed_conditional_error"] if scenario["conditional_error"] == "observed at the lowest candidate threshold" \
            else scenario["conditional_error"]
        coverage = first["observed_coverage"]
        plans.append({"name": scenario["name"], "coverage": coverage, "conditional_error": risk,
                      "hoeffding_bentkus_sequences": plan_hb(coverage, risk, alpha, cmin, delta, k)})
    violated = sorted(key for key, value in protocol["assumption_audit"].items() if value.startswith("violated"))
    summary = {
        "schema_version": "triad-external-certification-summary-1",
        "protocol": protocol["id"],
        "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
        "input_sha256": digest,
        "producer": protocol["producer"],
        "method": method,
        "method_id": spec["method_id"],
        "status": "ready" if chosen else "refused",
        "threshold": chosen["threshold"] if chosen else None,
        "independent_sequences": len(seqs),
        "frames_per_sequence": frames,
        "targets": {"maximum_accepted_error_rate": alpha, "minimum_coverage": cmin, "delta": delta,
                    "per_test_delta": delta / (2 * k)},
        "refusal_reasons": [] if chosen else sorted({
            "no candidate's risk test rejected" if not any(c["risk_certified"] for c in candidates) else "",
            "no candidate's coverage bound reached the minimum" if not any(c["coverage_certified"] for c in candidates) else "",
            "no candidate passed both tests" if any(c["risk_certified"] for c in candidates)
            and any(c["coverage_certified"] for c in candidates) else "",
        } - {""}),
        "assumptions_violated": violated,
        "supports_deployment_claim": False if violated else chosen is not None,
        "candidates": candidates,
        "planning": plans,
        "verified_by": "scripts/verify-certify.py recompute (standard library, written separately from src/certify.rs)",
    }
    return protocol, request, summary


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def report(protocol, summary):
    lines = [
        f"# {protocol['title']}",
        "",
        f"**Status: {protocol['status']}.** {protocol['status_note']}",
        "",
        f"**Result: `{summary['status']}`** with method `{summary['method']}` on "
        f"{summary['independent_sequences']} sequences of {summary['frames_per_sequence']} frames.",
        "",
    ]
    for reason in summary["refusal_reasons"]:
        lines.append(f"- Refused because {reason}.")
    if summary["assumptions_violated"]:
        lines.append(f"- Assumptions violated regardless of status: {', '.join(summary['assumptions_violated'])}.")
    t = summary["targets"]
    lines += [
        "",
        f"Targets: accepted-error rate at most {_pct(t['maximum_accepted_error_rate'])}, coverage at least "
        f"{_pct(t['minimum_coverage'])}, family-wise δ = {t['delta']} (per test {t['per_test_delta']:.5f}).",
        "",
        "| Threshold | Accepted | Missed | Coverage | Accepted error | Coverage bound | Risk p | Qualifies |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in summary["candidates"]:
        lines.append(
            f"| {c['threshold']:g} | {c['accepted_frames']} | {c['accepted_incorrect_frames']} | "
            f"{_pct(c['observed_coverage'])} | {_pct(c['observed_conditional_error'])} | "
            f"{_pct(c['coverage_lower_bound'])} | {c['risk_p_value']:.3g} | {'yes' if c['qualifies'] else 'no'} |")
    lines += ["", "## How much data a certificate would need", "", protocol["planning"]["note"], "",
              "| Scenario | Coverage | Accepted error | Independent sequences |", "|---|---|---|---|"]
    for p in summary["planning"]:
        n = p["hoeffding_bentkus_sequences"]
        lines.append(f"| {p['name']} | {_pct(p['coverage'])} | {_pct(p['conditional_error'])} | "
                     f"{'not certifiable at any size' if n is None else f'{n:,}'} |")
    lines += ["", "## Assumption audit", ""]
    for key, value in protocol["assumption_audit"].items():
        lines.append(f"- **{key.replace('_', ' ')}:** {value}")
    lines += ["", f"Producer: `{protocol['producer']['repository']}` at `{protocol['producer']['commit'][:12]}`, "
              f"`{protocol['producer']['path']}`. Input SHA-256 `{summary['input_sha256']}`.", ""]
    return "\n".join(lines)


def cross_check(triad, protocol, summary):
    out = subprocess.run([triad, "certify-abstention", "--method", protocol["method"],
                          "--input", str(ROOT / protocol["input"]["path"])], check=True, capture_output=True)
    cert = json.loads(out.stdout)
    assert cert["status"] == summary["status"], (cert["status"], summary["status"])
    assert cert["threshold"] == summary["threshold"], (cert["threshold"], summary["threshold"])
    assert len(cert["candidates"]) == len(summary["candidates"])
    for a, b in zip(cert["candidates"], summary["candidates"]):
        assert a["threshold"] == b["threshold"]
        assert VC.near(a["observed_coverage"], b["observed_coverage"]), (a, b)
        assert VC.near(a["risk_p_value"], b["risk_p_value"]), (a, b)
        assert VC.near(a["coverage_lower_bound"], b["coverage_lower_bound"]), (a, b)
        for key in ("coverage_certified", "risk_certified", "qualifies"):
            assert a[key] == b[key], (key, a, b)
    t = summary["targets"]
    for p in summary["planning"]:
        args = ["plan-certification", "--coverage", repr(p["coverage"]), "--risk", repr(p["conditional_error"]),
                "--alpha", repr(t["maximum_accepted_error_rate"]), "--min-coverage", repr(t["minimum_coverage"]),
                "--delta", repr(t["delta"]), "--candidates", str(len(summary["candidates"]))]
        plan = json.loads(subprocess.run([triad, *args], check=True, capture_output=True).stdout)
        assert plan["hoeffding_bentkus_sequences"] == p["hoeffding_bentkus_sequences"], (p, plan)
    print(f"PASS: triad certify-abstention agrees with the committed {protocol['id']} summary "
          f"({summary['status']}, {len(summary['candidates'])} candidates, {len(summary['planning'])} planning scenarios)")


def dump(doc):
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("protocol", type=Path)
    ap.add_argument("--write", action="store_true", help="write results/<id>/summary.json and report.md")
    ap.add_argument("--triad", help="also cross-check against this TRIAD binary")
    args = ap.parse_args()
    protocol_path = args.protocol if args.protocol.is_absolute() else ROOT / args.protocol
    protocol, _request, summary = build(protocol_path)
    out = ROOT / "results" / protocol["id"]
    files = {out / "summary.json": dump(summary), out / "report.md": report(protocol, summary)}
    if args.write:
        out.mkdir(parents=True, exist_ok=True)
        for path, text in files.items():
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT).as_posix()}")
    else:
        stale = [p.relative_to(ROOT).as_posix() for p, text in files.items()
                 if not p.exists() or p.read_text(encoding="utf-8") != text]
        if stale:
            print("FAIL: recomputed certification differs from " + ", ".join(stale), file=sys.stderr)
            return 1
        print(f"PASS: {protocol['id']} recomputes exactly: {summary['status']} "
              f"({'; '.join(summary['refusal_reasons']) or 'certified'})")
    if args.triad:
        cross_check(args.triad, protocol, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
