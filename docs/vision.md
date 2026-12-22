# Photo evaluation

When someone reports a cracked chair leg and sends a photo of a sofa, the invoice can still be correct. ResolveIQ checks what the image shows and whether it resembles the claimed product separately. Open [the example](photo-comparison.png) to see both checks.

## Reproduce the results

From the repository root after installing the Python dependencies, run the following commands.

```sh
uv run python -m server.download
uv run python -m training.evaluate_vision --split fresh
```

The [runner](../training/evaluate_vision.py) uses the same image normalization, local CLIP model, and reference selection as the application. It prints the expected and predicted signal, prompt score, closest cosine similarity, product comparison and damage gate for each file. It needs no merchant data or external API keys. The offline tests exercise the decision rules separately when the weights are absent.

## Fresh comparison

The [manifest](../tests/fixtures/vision/labels.csv) maps each image to an expected visual label, claimed SKU and mismatch flag. Images 33–64 came from two new synthetic contact sheets generated after fitting the model and fixing the decision thresholds. Each sheet mixes four examples of each class, with varied lighting, finishes and camera angles. The SKU provides category context. It does not establish the exact model or finish.

The [paired results](vision-comparison.csv) compare [the previous classifier](https://github.com/LegendaryAkshat/ResolveIQ/blob/ffcc26b18ff904bd4bbc4b8d057bea880a556c4f/server/vision.py) with the new one on the same normalized files, catalog views, CLIP weights and machine. Counts measure exact labels. A review outcome does not count as a correct label by itself.

| Expected signal | Previous | Revised |
| --- | ---: | ---: |
| Break or crack | 6/8 | 8/8 |
| Dent | 3/8 | 7/8 |
| Scratch | 7/8 | 7/8 |
| Intact | 8/8 | 8/8 |
| Total | 24/32 (75%) | 30/32 (93.75%) |

The classifier recovered two broken shelves and four dents. It missed a [shallow dent in shadow](../tests/fixtures/vision/50.webp) and called [scratches on a glossy red drawer](../tests/fixtures/vision/52.webp) a dent. Both had a small gap between the two leading labels and remained unclear for review.

Both versions flagged the two deliberately wrong products. Both also flagged four of the 30 matching products incorrectly (images 39, 51, 56 and 63). Only [image 55](../tests/fixtures/vision/55.webp) met all the visual requirements for strong damage evidence in either version. The improvement is in labeling evidence for a reviewer. It did not increase the number of cases eligible for replacement.

This small exercise uses a single generator and staged scenes. The next test should use permissioned customer photos with independent labels and different product families held out. Include oblique views, multiple simultaneous defects and similar-looking products.

## Training and regression sets

The [training script](../training/train_vision.py) fits a four-class ridge classifier on 50 images. These include [32 additional training photos](../training/vision), 11 relevant development examples and seven intact demo products. It averages frozen CLIP embeddings from the original view and the central 60% of the image in each dimension. It never reads customer cases. Refit with `uv run python -m training.train_vision` and restart the API to load the new [weights](../server/assets/defects.npz).

Omit `--split fresh` to run all 80 benchmark images. The development, validation and original evaluation sets each returned 16/16 in the local run. These are regression results. The original evaluation set informed this revision and is no longer independent. Tests check for duplicate files across the training and held-out sets. Hardware and unrelated-object checks remain in the earlier sets.

## Decision rules

- The prompt score measures the strongest evidence group relative to the alternatives. The classifier groups damage prompts before softmax and presents the winning text description separately from the fitted image label. A high score cannot establish a specific defect, part, cause or product identity.
- The catalog score is the highest cosine similarity across available views of the selected SKU. A score of 0.72 or more supports visual similarity. A conflicting furniture category can override similarity. A weak close-up alone does not prove the product is wrong. Similar models and finishes can look alike.
- A damage recommendation needs a prompt score of at least 0.75, a text subtype margin of at least 0.5 logits, agreement with the fitted classifier, a classifier margin of at least 0.20 and a similar catalog view. The classifier margin is the difference between the two highest class scores. Gaps under 0.05 yield an uncertain label. The complaint, receipt, warranty, component and stock checks still apply. Only a human can approve a reservation.
- Missing hardware cues include an empty packet or a low-contrast gap among three occupied slots in a front-facing four-bay tray. This heuristic cannot count arbitrary kits. With an attached photo, missing-part claims go to review. Without one the existing optional-photo policy applies.
- No catalog photo, a low-contrast upload or an unavailable model prevents a new damage photo from supporting replacement. Existing case snapshots keep their original results.
