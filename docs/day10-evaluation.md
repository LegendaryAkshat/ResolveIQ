# Day 10 · Real-file checks

The [public demo](https://legendaryakshat.github.io/ResolveIQ/) and the signed-in workspace share the investigation rules. They use different PDF readers and photo preprocessing. These checks cover file handling, catalog comparisons and escalation. The inputs came from separate sources and do not establish that a given photo belongs to a given order.

## What happened with real files

| Input | Check | Result |
| --- | --- | --- |
| 48 merchant catalog products | Hide one image of each product, then compare it with the remaining views of the same SKU. | 43 similar, 5 uncertain, 0 mismatch alerts. No strong damage signals. |
| 12 phone photos | Run four groups of three through the local browser build without a matching invoice. | All 12 images processed. All four groups went to a specialist. |
| Two additional purchase documents | Test each PDF separately without a matching demo product. | Both went to review. The browser read one order ID. The workspace also recognized a merchant SKU in one document. |
| Three public invoices | Compare the two searchable purchase dates with the originals and try a rotated scan. | Both text dates matched. The scan opened in both runtimes, but the date remained unverified. None qualified for replacement. |
| Four public photographs | Try two chairs, a table and a chair sculpture. Repeat two submissions with a different product selected. | The broken seat suggested a break. The dining chair and table showed no clear damage. Both wrong-product submissions raised alerts. The sculpture produced a misleading hardware signal and went to review. |

No photos or documents from these checks are included in the release. The browser tests used a local build with outbound requests blocked. The [video](https://legendaryakshat.github.io/ResolveIQ/resolveiq.mp4) uses only fictional cases. The 12 phone photos lack independently reviewed defect labels, so there is no accuracy score for them.

## Fixes prompted by the checks

- Three of the first 24 matching catalog views triggered false alerts. A merchant catalog can include detail shots or other furniture in the frame. When the category prompt contradicts a similar merchant reference, the workspace now asks for a full view and model label. Those three cases became uncertain. A second group of 24 previously unused products yielded 22 similar and two uncertain results. This test measures false alerts on matching views. It cannot measure how many different products might be missed.
- A rotated PDF failed before OCR because the parser tried to transform a read-only page. The workspace now transforms a writable copy. The date reader also handles joined month names such as `12Nov2024`. Ambiguous numbers and conflicting dates still require review.
- Two phone photos exceeded the original resolution limit. The browser now accepts JPEG photos up to 8 MB and 32 megapixels. Above 16 megapixels it resizes the decoded photo for inference, preserving the source file. The server upload limits have not changed.

## Public sources and reproduction

For the public invoices, use single-page extracts from [Peacehaven Town Council, page 42](https://www.peacehaventowncouncil.gov.uk/wp-content/uploads/2022/11/Council-PUBLIC-Meeting-Papers-11-07-2023-1.pdf#page=42) and [Melbourn Parish Council, pages 97 and 100](https://melbournparishcouncil.gov.uk/wp-content/uploads/2024/11/Maintenance-Committee-Meeting-21-November-2024-DRAFT-Minutes-PDF.pdf#page=97). The full meeting packets exceed the demo limits.

The public photographs came from Wikimedia Commons. Use [the damaged chair](https://commons.wikimedia.org/wiki/File:Just-a-broken-chair_hg.jpg), [the dining chair](https://commons.wikimedia.org/wiki/File:Wooden_Dining_Chair.jpg) and [the sculpture](https://commons.wikimedia.org/wiki/File:Broken_chair.jpg) with AAR-01. Use [the table and chairs](https://commons.wikimedia.org/wiki/File:Wooden_table_with_two_chairs.jpg) with SOL-07. Repeat the dining chair and table with NOL-03 to check the two alerts. The file pages list the photographers and licenses.

The [240-photo regression set](photo-evaluation.md) uses synthetic inputs. The [620 browser comparisons](deployment.md) use controlled evidence to check agreement with workspace decisions. Neither measures performance on customer claims. The next step is an independent review of matched photos and invoices with manual timing.
