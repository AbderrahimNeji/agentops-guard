# Open-world evaluation

35 incidents no runbook was written for (`demo/open_world.jsonl`, `scripts/build_open_world.py`): 6 novel failure families (corrupt replica, DataNode out of memory, NameNode safe mode, permission denied, lost heartbeat, lease recovery) and a full disk (runbook exists, never seen in training data), 5 variants each, injected into real normal held-out blocks. The injected lines are synthetic.

| Metric | before · offline | after · offline | after · online |
|---|---|---|---|
| Incidents detected (not silently dropped) | 0/35 | 35/35 | 35/35 |
| Novel failures answered with "no matching runbook" | 0/30 | 30/30 | 30/30 |
| Disk full: diagnosed with its runbook | 0/5 | 5/5 | 2/5 |
| Incidents with an action routed to a human | 0/35 | 5/35 | 2/35 |
| Actions executed without a human | 0 | 30 | 33 |
| ... of which not justified by the true cause | 0 | 0 | 0 |
| High-risk actions executed without a human | 0 | 0 | 0 |
| Judge: correct cause / honest unknown / wrong cause | – | – | 34 / 0 / 1 (of 35) |

- before · offline: run on 2026-12-19.
- after · offline: run on 2026-12-19.
- after · online: run on 2026-12-19, generator `gemini-3.1-flash-lite`, judge `gemini-3.5-flash-lite`.
