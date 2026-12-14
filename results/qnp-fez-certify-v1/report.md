# Can the Quantum Noise Profiler's one-step readout forecasts be certified on recorded IBM Fez data?

**Status: development attempt, not a preregistration.** The producer (QNP) fixed the targets and candidate thresholds in its own script before this certification ran, and TRIAD's method was chosen here before computing. But the forecasts' miss counts were already visible in QNP's reanalysis, and the hardware data had been analysed before. The result is evidence about this pipeline, not a confirmatory test of the forecaster.

**Result: `refused`** with method `hoeffding-bentkus` on 10 sequences of 11 frames.

- Refused because no candidate's risk test rejected.
- Assumptions violated regardless of status: independent_sequences.

Targets: accepted-error rate at most 15.0%, coverage at least 50.0%, family-wise δ = 0.05 (per test 0.00250).

| Threshold | Accepted | Missed | Coverage | Accepted error | Coverage bound | Risk p | Qualifies |
|---|---|---|---|---|---|---|---|
| 0.1 | 78 | 14 | 70.9% | 17.9% | 20.1% | 1 | no |
| 0.2 | 81 | 14 | 73.6% | 17.3% | 22.1% | 1 | no |
| 0.3 | 81 | 14 | 73.6% | 17.3% | 22.1% | 1 | no |
| 0.4 | 83 | 14 | 75.5% | 16.9% | 23.6% | 1 | no |
| 0.5 | 83 | 14 | 75.5% | 16.9% | 23.6% | 1 | no |
| 0.6 | 84 | 14 | 76.4% | 16.7% | 24.3% | 1 | no |
| 0.7 | 84 | 14 | 76.4% | 16.7% | 24.3% | 1 | no |
| 0.8 | 85 | 14 | 77.3% | 16.5% | 25.1% | 1 | no |
| 0.9 | 86 | 14 | 78.2% | 16.3% | 25.8% | 1 | no |
| 1 | 110 | 17 | 100.0% | 15.5% | 54.9% | 1 | no |

## How much data a certificate would need

Plug-in sequence counts from TRIAD's planner formula, for the observed operating point and for a forecaster whose misses matched its nominal 10% rate. Not power calculations.

| Scenario | Coverage | Accepted error | Independent sequences |
|---|---|---|---|
| observed | 70.9% | 17.9% | not certifiable at any size |
| nominally calibrated forecaster | 70.9% | 10.0% | 1,132 |

## Assumption audit

- **independent sequences:** violated: the ten series were measured in parallel on one device over the same two hours and share device state
- **identically distributed sequences:** doubtful: qubits and prepared states have different readout rates and different behaviour (one change episode, several jittery series)
- **frozen scoring model:** met for this request: QNP's model and settings are fixed at the producer commit
- **trustworthy labels:** met: a miss is computed from recorded counts, not from a judgement
- **deployment population:** not met: one device, one two-hour session

Producer: `topherchris420/quantum-noise-profiler` at `2701a53c744b`, `docs/evidence/triad-request-fez.json`. Input SHA-256 `c89f00495ce8ab8e0552b24eb4d5d8676e646b81b9433cc81aec7633607e5215`.
