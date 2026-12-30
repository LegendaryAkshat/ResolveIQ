# Real wood surface evaluation

These results describe [the first surface model](https://github.com/LegendaryAkshat/ResolveIQ/commit/6b0f75dd97248374d6766a8c3d28637ff90e8222). For the current release and updated scores on these photos, see the [scratch and dent evaluation](surface-evaluation.md).

**The mobile browser classified 74 of 97 fresh phone photos correctly.** The previous classifier got 40 right on the same views. The biggest gain was recognizing intact surfaces. The browser also missed four more damaged surfaces, so an intact suggestion still needs verification when the customer reports damage.

## Final holdout

These 97 smartphone photos were reserved before the final rule was tested. The rules and weights were frozen before the first prediction on this batch. All inputs were unique by SHA-256 and separate from training and the first evaluation. Phone models in the holdout were excluded from training. The source does not guarantee that different devices photographed different objects.

| Condition | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| Damaged wood | 28/33 | 24/33 | 26/33 | 27/33 |
| Intact wood | 12/64 | 50/64 | 14/64 | 44/64 |
| Total | 40/97 | 74/97 | 40/97 | 71/97 |

An image labeled damaged counts as correct when the detector suggests a break, a scratch or a dent. For an intact image, only an intact prediction counts. Uncertain and unrelated answers count as misses. These are visual suggestions. They do not measure replacement eligibility, product identity or complete claim accuracy. The smartphone data provides no ground truth for individual defect types.

## First evaluation

The first test exposed a drop in damage recall. I changed the cutoff for suggesting an intact surface from 0 to −0.20, using grouped development results to choose the new threshold. This table shows the first set again after that change. Treat it as a regression check. The table above uses the separate final holdout.

| Check | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| Damaged phone photos | 46/58 | 36/58 | 44/58 | 42/58 |
| Intact phone photos | 10/52 | 34/52 | 12/52 | 33/52 |
| Cracks in coated wood | 0/28 | 16/28 | 0/28 | 13/28 |
| Scratches in coated wood | 5/27 | 12/27 | 9/27 | 15/27 |

The coated-wood test requires the exact subtype. It uses whole, original photos taken on a production line, with no defect boxes supplied to the model. This is a different task from classifying the condition of phone photos. It does not validate dent detection or performance on complete furniture claims.

## How the review works

The original model uses CLIP embeddings of the scene and a central crop. The new classifier reuses both embeddings and first checks whether the image resembles a surface detail. A ridge regression estimates surface condition, then a separate classifier suggests the defect type. A confident packaging or paperwork match asks for a product photo. A changed label clears the original confidence, stays in human review and cannot create a strong damage finding.

The old and new paths used identical input pixels and the same synthetic chair selection. The only difference was the surface review. The workspace normalizes uploads as JPEG. The browser decodes the source file directly, so its labels can differ. All 97 final holdout cases went to review in the browser when tested without matching proof of purchase.

## Data and attribution

- [DefectAtlas-20](https://doi.org/10.5281/zenodo.21719370) by Ricardo Buettner, Leopold Fischer-Brandies, Lukas Pasold and Luca Eisentraut. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Training used 263 coated and uncoated wood images with Apple camera metadata. The evaluation used 207 other phone images with known, non-Apple camera metadata. I added provisional subtype labels to 54 visible defects in the training set only. Generic damage labels train only the condition and image selection models.
- [A Public Image Dataset for Surface Defect Detection of Water-Based Coated Wood Products](https://doi.org/10.5281/zenodo.15679291) by Na Jia, Kai Chen, Cheng Liu and NanChao Wang. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The training set contains 125 originals with a single annotated defect category up through image 220. The test uses 55 originals after image 240. Augmented copies were excluded. The original annotations were converted to image-level labels.
- The existing 130 training views provide full-product context and subtype examples. Only the source lists, checksums, training code and fitted coefficients are included for the new data. No customer photos, labels or model updates derived from customer files are published.

## Reproduce the workspace check

Using the [training list](../training/wood_surfaces.csv) and [evaluation list](../training/wood_evaluation.csv), place the selected original DefectAtlas PNGs in `data/wood/field/` and the original coated-wood JPEGs in `data/wood/coat/`. Keep the published filenames. Both scripts verify the SHA-256 checksums before use. The checked-in weights are sufficient for evaluation.

```sh
python -m server.download
python -m training.evaluate_surfaces data/wood --batch final
python -m training.evaluate_surfaces data/wood --batch first
python -m training.train_surfaces data/wood --output data/wood/rebuilt.npz
```

The existing [synthetic benchmark](photo-evaluation.md) remains a separate regression suite. A larger independent sample with labeled dents, hardware and paired purchase records is needed before quoting a customer-claim accuracy rate.
