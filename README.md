# Orchestrate · campaign budget agent

The agent turns a dated campaign request into placement bookings, evidence citations, creative recommendations and comparison designs. It runs offline after setup. The bundled evaluation examines the 500 plans from the scored run.

## Reproduce

Use Python 3.12, FFmpeg and Tesseract with English language data. From the solution checkout install the Python dependency with `python -m pip install -r code/requirements.txt`. Put the unchanged official release in `dataset/` and run:

```sh
python code/main.py
python code/evaluation/main.py
```

For the extracted submission ZIP, the files are already at the archive root. Place the official dataset next to main.py, install requirements.txt and run `python main.py` followed by `python evaluation/main.py`. Both forms write output.csv in the current directory. See the [starter](https://github.com/interviewstreet/hackerrank-orchestrate-december26) for inputs.

To check the 37 worked samples from the checkout, run `python code/main.py --sample --output samples.csv --traces sample-traces.jsonl` followed by `python code/evaluation/main.py --sample --output samples.csv --trace sample-traces.jsonl --report sample-report.md`. Reference outputs are for evaluation only.

## How decisions are made

1. The request identifies a case, campaign and cutoff. Read-only SQLite queries find its scopes, delivered ads, visible reports, limits and A/B assignments. The brief and creative catalog supply context.
2. For each ad and scope, select the latest visible matching outcome and secondary report per delivery. Unknown counts stay unknown. Pool eligible delivery counts before calculating ratios. Conflicting definitions or review windows prevent pooling.
3. Filter for eligible client placements, quality thresholds and supported capacity. Rank by efficiency, confirmed volume, projected whole-block outcomes or contribution per dollar according to the request. Calculate spend in decimal dollars. Some requests authorize a shared cap, minimum volume or complete block.
4. Inspect actual images and timestamped video frames with FFmpeg and Tesseract. A local character n-gram TF–IDF model ranks copy and OCR excerpts against the question. Scene-dependent sign-offs can require manual review. The agent limits automatic clearance when it lacks visual evidence. OCR accuracy depends on language data, resolution and frame selection.
5. Reconstruct each comparison from the assigned deliveries and calculate both arm metrics. Proposed tests stay outside rollout spend. When available, parse signed prices, inventory, start dates and reporting delay.
6. The evaluator reads the generated CSV, the actual retrieval trace and the raw databases. It checks coverage, citation scope, cutoff, arm membership, primary and secondary arithmetic, balances and placement caps. A passing verdict covers those implemented checks. Free-text interpretation, isolated creative attribution and optimality remain harder to verify automatically.

The runtime uses a local OCR model and statistical retrieval. It calls no hosted model or language-model API. Standard-library rules interpret financial terms and generate structured decisions. Free-form terms outside their supported patterns and non-textual visual details are limitations. OCR output can change across FFmpeg, Tesseract or language-data versions. Scored traces and reports are in evaluation/. The development transcript and the official inputs are kept outside the code submission.

## Verification and interview walkthrough

Run `python code/evaluation/test_decisions.py` for five synthetic regressions. Use `python code/evaluation/samples.py samples.csv dataset/sample_output.csv` for the exact allocation comparison. Run `python code/evaluation/usage.py` after the final scored run to regenerate the usage report from the scored traces.

For a walkthrough, start with the Starbucks worked example. Look up the request's cutoff, identify the two Boston deliveries, and compare the numerator and denominator behind each uninstall rate. Show why the cheaper video fails its protective limit. Follow the surviving alternative to the ad cap, then inspect the other market before explaining the leftover dollars. Change a synthetic test's review date or denominator to demonstrate how eligibility changes.

For a second walkthrough, use an indivisible booking. The whole quoted amount must fit. The projection is the floor of quoted dollars divided by historical cost per qualifying outcome. This assumes stable performance within the quoted block, so the output distinguishes projected count from observed volume. A separate experiment quote never reduces today's rollout balance.
