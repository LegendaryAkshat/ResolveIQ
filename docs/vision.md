# Photo evaluation

When someone reports a cracked chair leg and sends a photo of a sofa, the invoice can still be correct. ResolveIQ checks what the image shows and whether it resembles the claimed product separately. Open [the example](photo-comparison.png) to see both checks.

## Reproduce the results

From the repository root after installing the Python dependencies, run the following commands.

```sh
uv run python -m server.download
uv run python -m training.evaluate_vision --split audit
```

The [runner](../training/evaluate_vision.py) uses the same image normalization, local CLIP model, and reference selection as the application. It prints the expected and predicted signal, prompt score, closest cosine similarity, product comparison and damage gate for each file. It needs no merchant data or external API keys. The offline tests exercise the decision rules separately when the weights are absent.

## Latest check

The `audit` split contains [16 new synthetic images](../tests/fixtures/vision/labels.csv) labeled before inference, four each for breaks, dents, scratches and intact furniture. The model labeled 16/16 correctly and flagged both wrong products. Of the 14 matching products, seven were similar and seven were uncertain. Only the [broken shelf](../tests/fixtures/vision/136.webp) met all the requirements for strong damage evidence.

The earlier 144 images now serve as regression tests. All 144 labels matched, including the desk dent, table edge impact, snapped chair leg and shelf scratch missed previously. All 16 incorrect products or unrelated images were flagged. There were no false mismatch alerts. The development examples overlap training, and errors on earlier sets guided the new training examples. Only the new 16 were held out for this check. Results from one generator cannot estimate accuracy on real claims.

The classifier now sees a wider range of surface marks, damaged joints and intact controls. For chairs and shelves, the prompt check compares a broken and an intact view of the same kind of furniture. Both views compete in the score when the broken view adds evidence. A weak hardware cue from a drawer pull can leave a possible surface defect visible to a reviewer. It cannot qualify a claim for replacement.

## Earlier comparison at [f4641ce](https://github.com/LegendaryAkshat/ResolveIQ/tree/f4641ce)

The [manifest](../tests/fixtures/vision/labels.csv) records the expected label, claimed SKU and mismatch flag. The SKU represents a product category in these synthetic images. A matching category cannot prove the exact model or finish.

The [paired results](surface-comparison.csv) compare [the baseline](https://github.com/LegendaryAkshat/ResolveIQ/blob/4bbd0b6deeb3b25e023edf424298bb7eee4c1afa/server/vision.py) and this revision on identical normalized inputs, CLIP weights, catalog views and hardware. Each cell shows the baseline followed by the revision. An uncertain label counts as a miss, even when the case is correctly routed to review.

| Image set | Exact labels | Dents | Scratches | Wrong products detected | False alerts on matching products |
| --- | ---: | ---: | ---: | ---: | ---: |
| Regression, 33–64 (`fresh`) | 30 → 32 of 32 | 7 → 8 of 8 | 7 → 8 of 8 | 2 → 2 of 2 | 4 → 0 of 30 |
| Development, 65–96 (`surface`) | 28 → 31 of 32 | 7 → 9 of 10 | 9 → 10 of 10 | 3 → 4 of 4 | 2 → 0 of 28 |
| Held out, 97–128 (`holdout`) | 29 → 29 of 32 | 9 → 9 of 10 | 9 → 9 of 10 | 4 → 4 of 4 | 1 → 0 of 28 |

### What changed

The original four false alerts involved unfamiliar angles and detailed views of a seat and drawers. All four now report an uncertain product and need review. The classifier recovered the [shallow dent](../tests/fixtures/vision/50.webp) and the [scratched red drawer](../tests/fixtures/vision/52.webp). The [earlier benchmark](vision-comparison.csv) records how the baseline itself performed against its predecessor.

The first pass on images 65–96 missed two wrong products. The comparison now checks the lead over the claimed category separately from how confidently it can name the alternative. The [desk panel](../tests/fixtures/vision/72.webp) still looks intact to the classifier, but a stronger surface prompt keeps the product uncertain. These images informed the changes and serve as regression tests.

### What remains uncertain

Images 97–128 came from two new synthetic contact sheets generated after the last fit and rule changes. Labels were assigned before running either version. Both versions identified 3/4 breaks and 8/8 intact products. The new classifier recovered a [scratch on a glossy table](../tests/fixtures/vision/125.webp) but called a [shelf scratch](../tests/fixtures/vision/122.webp) a dent. It also called a [broken chair](../tests/fixtures/vision/101.webp) intact and abstained on a [table edge impact](../tests/fixtures/vision/98.webp), labeled as a dent because the four classes have no separate chip label. All three misses stayed in review.

Of the 28 matching products, eight were marked similar and 20 uncertain, compared with nine similar, 18 uncertain and one mismatch before. Only three images met the strong damage criteria in either version. Fewer false alerts did not increase automatic acceptance. This small held-out set shows no net gain in label accuracy. A single image generator and staged scenes limit what these numbers say about customer photos. The next check should use permissioned photos with independent labels and new product families.

## Training and regression sets

The [training script](../training/train_vision.py) fits a four-class ridge classifier on 130 images. These include [112 training images](../training/vision), 11 development examples and seven intact demo products. It weights the original CLIP view and the central 60% crop equally. The script never reads customer cases. Refit with `uv run python -m training.train_vision` and restart the API to load the new [weights](../server/assets/defects.npz).

Omit `--split audit` to run all 160 benchmark images. Tests check for duplicate files across training and evaluation images, with the 11 development examples intentionally shared.

## Decision rules

- The prompt score measures the strongest evidence group relative to the alternatives. The classifier groups damage prompts before softmax and presents the winning text description separately from the fitted image label. A high score cannot establish a specific defect, part, cause or product identity.
- The catalog score is the highest cosine similarity across available views of the selected SKU. A score of 0.72 or more supports visual similarity. A low score alone leaves the comparison uncertain. Below 0.95 similarity, another category can trigger a mismatch if its logit reaches 27, leads the claimed category by at least 2.5 and beats both surface prompts. If a surface prompt is at least as strong as this competing category, the product stays uncertain. When the leading categories are within 1.5 logits, the alert avoids naming an alternative. Unrelated images are flagged separately.
- A damage recommendation needs a prompt score of at least 0.75, a text subtype margin of at least 0.5 logits, agreement with the fitted classifier, a classifier margin of at least 0.20 and a similar catalog view. The classifier margin is the difference between the two highest class scores. Gaps under 0.05 yield an uncertain label. The complaint, receipt, warranty, component and stock checks still apply. Only a human can approve a reservation.
- Missing hardware cues include an empty packet or a low-contrast gap among three occupied slots in a front-facing four-bay tray. This heuristic cannot count arbitrary kits. With an attached photo, missing-part claims go to review. Without one the existing optional-photo policy applies.
- No catalog photo, a low-contrast upload or an unavailable model prevents a new damage photo from supporting replacement. Existing case snapshots keep their original results.
