"""Write usage figures from the run's own case traces."""
import json
from pathlib import Path


def usage(traces,report):
    rows=[json.loads(line) for line in traces.read_text().splitlines()]
    n=len(rows)
    ocr=sum(x['media_inspections'] for x in rows)
    fits=sum(x['retrieval_fits'] for x in rows)
    report.write_text(f"""# Final run usage

Scored requests: {n}. Each request invokes the local campaign agent. No hosted inference provider was used.

| Provider / model | Calls or operations | Input tokens | Output tokens | Estimated API cost |
| --- | ---: | ---: | ---: | ---: |
| Local Tesseract English OCR | {ocr} uncached asset/frame inspection attempts | N/A (pixels) | N/A | $0 |
| Local scikit-learn TF–IDF character n-grams | {fits} ranking fits | N/A (no billed tokenizer) | N/A | $0 |
| Generative language models | 0 | 0 | 0 | $0 |

Total billed input and output tokens: 0. Average per scored request: 0. Estimated total API cost: $0. Estimated API cost per request: $0. Cached frames are reused within the process. The OCR count includes attempts that stopped at decoding and omits cache hits. No model API keys are needed.
""",encoding='utf-8')


if __name__=='__main__':
    here=Path(__file__).parent
    usage(here/'scored.jsonl',here/'usage_report.md')
