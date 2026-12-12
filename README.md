# Orchestrate

A campaign budget agent for HackerRank Orchestrate, December 2026. This checkpoint contains evidence retrieval and a conservative cost-per-outcome baseline. It runs locally with Python 3 and its standard library.

Copy the unchanged `dataset/` directory from the [challenge starter](https://github.com/interviewstreet/hackerrank-orchestrate-december26) into the repository root. From that root, inspect the Starbucks evidence with:

```sh
python code/evidence.py case_01 --sample
```

To reproduce the allocation:

```sh
python -c "import sys; sys.path.insert(0,'code'); from pathlib import Path; from evidence import load_case; from baseline import plan; print(plan(load_case(Path('dataset'),'case_01',True)))"
```

Expected: $110 for Seattle video, $55 for Boston text, $15 held. The baseline checks the secondary limit before ranking settled options. For repeated deliveries with matching outcome definitions and review windows, it pools underlying counts before calculating rates. Ambiguous snapshots and unsupported objectives can cause it to withhold funding. Creative analysis, the full agent and evaluation remain in development.
