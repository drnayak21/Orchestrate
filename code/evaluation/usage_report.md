# Final run usage

Scored requests: 500. Each request invokes the local campaign agent. No hosted inference provider was used.

| Provider / model | Calls or operations | Input tokens | Output tokens | Estimated API cost |
| --- | ---: | ---: | ---: | ---: |
| Local Tesseract English OCR | 136 uncached asset/frame inspection attempts | N/A (pixels) | N/A | $0 |
| Local scikit-learn TF–IDF character n-grams | 317 ranking fits | N/A (no billed tokenizer) | N/A | $0 |
| Generative language models | 0 | 0 | 0 | $0 |

Total billed input and output tokens: 0. Average per scored request: 0. Estimated total API cost: $0. Estimated API cost per request: $0. Cached frames are reused within the process. The OCR count includes attempts that stopped at decoding and omits cache hits. No model API keys are needed.
