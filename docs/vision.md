# Photo evaluation

When someone reports a cracked chair leg and sends a photo of a sofa, the invoice can still be correct. ResolveIQ checks what the image shows and whether it resembles the claimed product separately. Open [the example](photo-comparison.png) to see both checks.

## Reproduce the results

From the repository root after installing the Python dependencies, run the following commands.

```sh
uv run python -m server.download
uv run python -m training.evaluate_vision
```

The [runner](../training/evaluate_vision.py) uses the same image normalization, local CLIP model, and reference selection as the application. It prints the expected and predicted signal, prompt score, closest cosine similarity, product comparison and damage gate for each file. It needs no merchant data or external API keys. The offline tests exercise the decision rules separately when the weights are absent.

## Dataset and results

The [manifest](../tests/fixtures/vision/labels.csv) contains 48 synthetic images from three generated 4 × 4 contact sheets. Each row specifies the split, image stem, intended demo SKU, visible signal and whether the photo is deliberately unrelated to that product. The SKU on a close-up provides claim context. It does not establish an exact model or finish. The model receives the pixels and selected product, never the filename or expected label.

| Set | Correct signal | Wrong photos flagged | False mismatch flags | Passed damage gate |
| --- | ---: | ---: | ---: | ---: |
| [Development](../web/public/inspection) | 16/16 | 2/2 | 0/14 | 2/16 |
| Validation, images 1–16 | 15/16 | 2/2 | 0/14 | 1/16 |
| Evaluation, images 17–32 | 11/16 | 2/2 | 0/14 | 2/16 |

Development images informed the prompts and include the visual examples used by the classifier. Validation informed the tray, comparison and subtype thresholds. The last sheet was generated after tuning. All three share a generator and similar layouts, so the results do not establish accuracy on customer uploads.

On the last sheet, both hardware shortages and both hardware controls were labeled correctly. Two of four breaks, one of two scratches and neither dent received the exact damage subtype. The model missed the [broken shelf](../tests/fixtures/vision/18.webp) and detached drawer front, called one scratch a break, and labeled both dents as scratches. One [dent](../tests/fixtures/vision/24.webp) passed the visual damage gate as a scratch. A complaint specifying a dent conflicts with that signal and goes to review. This benchmark measures image signals independently of the complaint and final case outcome.

## Decision rules

- The prompt score measures the strongest evidence group relative to the alternatives. The classifier groups damage prompts before softmax and uses development images to refine uncertain subtypes. A high score cannot establish a specific defect, part, cause or product identity.
- The catalog score is the highest cosine similarity across available views of the selected SKU. A score of 0.72 or more supports visual similarity. A conflicting furniture category can override similarity. A weak close-up alone does not prove the product is wrong. Similar models and finishes can look alike.
- A damage recommendation needs a prompt score of at least 0.75, a subtype margin of at least 0.5 logits, agreement with the visual subtype and a similar catalog view. The complaint, receipt, warranty, component and stock checks still apply. Only a human can approve a reservation.
- Missing hardware cues include an empty packet or a low-contrast gap among three occupied slots in a front-facing four-bay tray. This heuristic cannot count arbitrary kits. With an attached photo, missing-part claims go to review. Without one the existing optional-photo policy applies.
- No catalog photo, a low-contrast upload or an unavailable model prevents a new damage photo from supporting replacement. Existing case snapshots keep their original results.

The next evaluation should include independently labeled, permissioned customer images grouped by product, with different lighting, angles, intact controls and near-identical variants.
