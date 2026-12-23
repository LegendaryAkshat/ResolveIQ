# Invoice verification, 23 December 2026

## Follow-up checks

The current parser collects all labeled date values before choosing a date. It accepts single-digit months and days, as well as named months such as `01 Jan 2020`. Equivalent dates agree. An ambiguous date alone stays unset. If a second labeled date conflicts or cannot be parsed, the claim goes to specialist review. The [date cases](../tests/test_invoice_dates.py) and [approval checks](../tests/test_api.py) cover these paths.

## Original comparison

The same 20 checks ran on baseline 6614517 and the updated parser. Counts are passing checks, not independent customer invoices.

| Check | Before | After |
| --- | ---: | ---: |
| 12 labeled date cases | 6/12 | 12/12 |
| Conflicting order IDs and SKUs | 2/2 | 2/2 |
| RapidOCR line cutoff, injected scores 0.64, 0.65 and 0.99 | 3/3 | 3/3 |
| Same chair invoice as searchable PDF, PNG and scanned PDF | 3/3 | 3/3 |
| Total | 14/20 | 20/20 |

Four previously missed values now resolve to 23 December 2026, namely 2026/12/23, 23/12/2026, 12/23/2026 and 23-12-2026. With 2026-12-23 already present, a second date of 24/12/2026 or 03/04/2026 previously left the first date verified by the parser. Both pairs now leave the date unset and flag a conflict. Equivalent dates agree. A lone ambiguous date stays unset.

Coverage is limited to labeled lines with four-digit years and two-digit months and days. Unsupported formats can still be missed. The cutoff test checks filtering only. It does not measure OCR accuracy.

Run from the repository root with the Python environment active. To reproduce the baseline, use a separate checkout at 6614517 and copy only the new test file into tests.

~~~sh
python -m pytest -q tests/test_invoice_dates.py tests/test_invoice_extraction.py::test_same_invoice_as_text_pdf_image_and_scan
~~~
