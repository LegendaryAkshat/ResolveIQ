# Browser photo evaluation

The [browser test](../web/demo/benchmark.spec.ts) passes each WebP through the public vision and decision workers. The expected labels stay in the test process. Run it from `web` after [building the demo](deployment.md).

```sh
npx playwright test --config demo/playwright.config.ts benchmark.spec.ts
```

The previous build was [51518bf](https://github.com/LegendaryAkshat/ResolveIQ/commit/51518bfbd7384185d8c1cb6b91811726dc506fb2). The comparison below uses the same images and SKUs in desktop Chrome. It scores the top visual label and the product mismatch decision separately.

| Synthetic photos | Previous labels | New labels | Previous product checks | New product checks |
| --- | ---: | ---: | ---: | ---: |
| Original regression set | 157/160 | 160/160 | 160/160 | 160/160 |
| New development set | 15/16 | 16/16 | 15/16 | 16/16 |
| New release holdout | 15/16 | 15/16 | 15/16 | 15/16 |

The 32 new images came from two independently generated 4 × 4 contact sheets. Each cell was extracted as a separate WebP. The [labels](../tests/fixtures/vision/labels.csv) include filled and empty hardware packets, dents, scratches, fractured parts, intact furniture and wrong products. Images 145–160 informed the changes. Images 161–176 were reserved until the rules were fixed. No new photo was used to fit the classifier. Some original development images were used in training, so the combined score is a regression check. Real customer photos still need independent evaluation.

## What changed

- A clear packet can trigger the empty-bag prompt even when bolts are visible. When the prompts are close, the center crop can supply evidence of hardware. An empty tray slot still takes precedence. The reviewer must confirm the count.
- A small mark can be easier to see in a close-up. A break near the bottom of a chair can disappear in that crop. When the combined scores nearly tie, the two views can suggest a label for review. The damage threshold for recommending a replacement is unchanged.
- A narrow lead for another product category needs supporting evidence from its catalog photograph. This extra check applies to intact views of the public catalog.

All 22 wrong-product examples were flagged. One correct product was also flagged. The release holdout still has two distinct errors. Photo 165 shows a broken chair leg that the model labeled intact. Photo 172 shows an armchair that the model treated as a different product. Neither supplied strong evidence for a replacement. All five strong damage signals across the full set stayed the same.

The model, ONNX runtime and Python interpreter decompress to the original bytes. The first photo investigation uses 80.87 MB of assets, down from 87.45 MB. The build fails above 82 MB. This budget excludes the page itself and the optional invoice OCR and PDF files.
