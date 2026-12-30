# Browser photo evaluation

For real phone photos and production-line scratches and cracks, see the [wood surface evaluation](wood-evaluation.md). The tables below cover synthetic regression images.

The [browser test](../web/demo/benchmark.spec.ts) passes each WebP through the public vision and decision workers. The expected labels stay in the test process. Run it from `web` after [building the demo](deployment.md).

```sh
npx playwright test --config demo/playwright.config.ts benchmark.spec.ts
```

The baseline is [4ee6df8](https://github.com/LegendaryAkshat/ResolveIQ/commit/4ee6df8c276eb0fe00d565a9b3c798c8169c09f1). Both builds processed the same files and claimed SKUs in desktop Chrome. A correct label means the top visual category matched the fixture. A correct product check means the decision to raise or withhold a mismatch alert matched the fixture. An uncertain comparison counts as withholding the alert. It does not establish product identity.

| Synthetic photos | Previous labels | Updated labels | Previous product checks | Updated product checks |
| --- | ---: | ---: | ---: | ---: |
| Existing regression set | 207/208 | 208/208 | 207/208 | 208/208 |
| New regression set (193–208) | 15/16 | 16/16 | 15/16 | 16/16 |
| Unseen test (209–224) | 15/16 | 16/16 | 15/16 | 16/16 |
| Total | 237/240 | 240/240 | 237/240 | 240/240 |

The 32 added images come from two separately generated 4 × 4 contact sheets. Each cell was saved as a WebP and [labeled](../tests/fixtures/vision/labels.csv) before inference. The first batch exposed a loose-hardware error and became part of the regression set. The second batch was generated after the rules were fixed. Neither was used to fit the classifier. Some early development images were used in training. The final 16 images are a small synthetic test with similar subject matter. Independent validation on real claims is still pending.

## What changed

- **Drawer fittings.** A metal knob beside a dent won the hardware prompt in photo 186. A nearby surface signal can now override a lower-confidence hardware prompt when the full view, center crop and combined classifier agree. An empty tray slot rules that out. The result still needs human verification.
- **Desks and tables.** In photo 191 the text prompt favored a table while the catalog comparison favored the claimed desk. Distinguishing a desk from a table now requires a clear lead for the competing catalog photograph, just like distinguishing a dining chair from a lounge chair. An inconclusive comparison stays in review.
- **Loose hardware.** Three bolts and a hex key on white paper resembled a tray with an empty slot in photo 208. The tray check now looks for vertical shafts in the occupied slots. Visible hardware alone cannot establish the correct part count.

## Cross-checks

Both accelerated and software-rendered Chrome caught all 28 wrong-product submissions without flagging any of the other 212. The six strong damage signals in accelerated Chrome stayed the same. Software rendering produced nine. All of these signals had the correct product and damage class. Rendering can affect confidence even when the category agrees. A strong signal is one input to the investigation. It cannot authorize a replacement on its own.

The native workspace also classified all 32 new photos correctly, catching all four wrong-product submissions with no false alerts. It rated one of the new photos as strong evidence. Run `python -m training.evaluate_vision --split generalization` and `python -m training.evaluate_vision --split unseen` with the local model installed to reproduce that check.

## Mobile photo preprocessing

On browsers without OffscreenCanvas, the page prepares the center, detail and lower crops and transfers the pixels to the same inference worker. WebKit and Chrome produced identical decoded pixels on the comparison image, but their native high-quality resize filters disagreed. For crops under 1,024 pixels across, the fallback uses bilinear reduction with 8-bit weights and Mitchell–Netravali enlargement. Larger crops use native scaling to bound temporary memory on phones. Hardware measurements still use the original photo.

The channel rounding in [photo-inputs.mjs](../web/demo/photo-inputs.mjs) comes from a synthetic grayscale ramp. To check it, draw opaque 2×2 patches in the reference Chrome canvas. For a gray level `k`, make the left column `k` and the right column `k + 128`. Above 127, use `k + 1` and `k - 127` instead. Increment the bottom-right value by one where there is room. Sample at horizontal fraction 1/256 and sweep the vertical fraction in steps of 1/256. This places the output at `k + 0.5` plus increments of 1/65,536. Record the first step that rounds up. The offsets approximate that boundary across channel ranges. No photo labels are used for calibration.

To repeat the browser benchmark, build the demo and run `npx playwright test --config demo/playwright.config.ts demo/benchmark.spec.ts --browser webkit` from `web` with Playwright WebKit installed and `BROWSER_CHANNEL` unset. The test uses the available canvas path and checks every label and product flag. The confidence scores can still vary between devices.

## Download size

The build measures the assets required for a first photo investigation, including the decision engine and the local Brotli decoder. The total fell from 80.87 MB to 78.12 MB. The model weights are unchanged. Brotli compresses the ONNX and Python runtimes and a repacked copy of the full Python standard library. The build verifies the contents and fails above 79 MB. The page itself, optional OCR and PDF support are separate. Browser caching and HTTP compression affect the actual transfer.
