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
| Cross-platform regression set | 15/16 | 16/16 | 15/16 | 16/16 |
| Blind test | 14/16 | 15/16 | 15/16 | 15/16 |

The 48 new images came from three independently generated 4 × 4 contact sheets. Each cell was extracted as a separate WebP. The [labels](../tests/fixtures/vision/labels.csv) include filled and empty hardware packets, dents, scratches, fractured parts, intact furniture and wrong products. The first two sets (145–176) informed the final decision rules and cross-platform checks. The blind set (177–192) was generated after those changes. No new photo was used to fit the classifier. Some original development images were used in training. Treat the first 192 images as regression checks. Real customer photos still need independent evaluation.

## What changed

- A clear packet can trigger the empty-bag prompt even when bolts are visible. When the prompts are close, the center crop can supply evidence of hardware. An empty tray slot still takes precedence. The reviewer must confirm the count.
- A small mark can be easier to see in a close-up. A break near the bottom of a chair can disappear in that crop. When a chair looks broken at full size and intact at the center, a lower crop can reveal the foot of a leg or a fallen fragment. These extra checks can suggest a label for review. The damage threshold for recommending a replacement is unchanged.
- A narrow lead for another product category needs supporting evidence from its catalog photograph. This extra check applies to intact views of the public catalog. The broad term “chair” can describe an armchair too, so distinguishing those categories requires visual support.

In desktop Chrome, the new build correctly labeled 207 of 208 photos and flagged all 24 mismatches with one false alarm. Software rendering gave the same totals. The two errors involved different photos. In photo 186 a drawer knob sits beside a dent. The accelerated browser returned an uncertain result and the software renderer reported hardware. Both flagged the intact desk in photo 191 as a possible product mismatch. Neither photo provided strong evidence for a replacement.

The six photos that supplied strong damage evidence in the previous accelerated browser still did so, with no additions. Software rendering produced nine strong signals, all on matching products with the correct defect label. Rendering can change pixel values and confidence, even with identical weights. The extra lower crop runs only for conflicting evidence and cannot authorize a replacement.

The model, ONNX runtime and Python interpreter decompress to the original bytes. The first photo investigation uses 80.87 MB of assets, down from 87.45 MB. The build fails above 82 MB. This budget excludes the page itself and the optional invoice OCR and PDF files.
