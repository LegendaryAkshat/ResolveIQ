# Scratch, dent and damage checks on real wood

The browser found 104 of 138 damaged surfaces on the first test, up from 91. It also correctly identified 62 of 82 intact ones, up from 57. The workspace improved on both measures. **A scratch and a dent can still be confused.** Treat the subtype as a suggestion, especially when it conflicts with the complaint.

The comparison uses the same public photos with the [previous release](https://github.com/LegendaryAkshat/ResolveIQ/commit/6b0f75dd97248374d6766a8c3d28637ff90e8222) and the updated classifier. Columns show the number correct unless a row explicitly counts errors.

## 220 photos from camera models excluded from training

| Measure | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| Damaged | 91/138 | 104/138 | 97/138 | 103/138 |
| Intact | 57/82 | 62/82 | 43/82 | 56/82 |
| Condition overall | 148/220 | 166/220 | 140/220 | 159/220 |
| Scratch | 17/34 | 22/34 | 19/34 | 22/34 |
| Dent | 6/15 | 6/15 | 6/15 | 6/15 |
| Break | 18/35 | 19/35 | 20/35 | 22/35 |
| Scratch called dent (errors) | 1 | 2 | 2 | 1 |
| Dent called scratch (errors) | 1 | 4 | 2 | 4 |

## Replication on another 263 photos

| Measure | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| Damaged | 119/160 | 130/160 | 125/160 | 139/160 |
| Intact | 65/103 | 73/103 | 58/103 | 64/103 |
| Condition overall | 184/263 | 203/263 | 183/263 | 203/263 |
| Scratch | 19/42 | 20/42 | 24/42 | 24/42 |
| Dent | 8/21 | 10/21 | 8/21 | 10/21 |
| Break | 25/45 | 30/45 | 26/45 | 29/45 |
| Scratch called dent (errors) | 4 | 4 | 5 | 5 |
| Dent called scratch (errors) | 5 | 5 | 5 | 5 |

Camera metadata was available for 77 of these photos and missing for 186. All 263 have distinct checksums. The missing metadata means this second set cannot establish separation by camera for every image.

| Condition by camera metadata | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| Known camera | 54/77 | 63/77 | 54/77 | 63/77 |
| Unknown camera | 130/186 | 140/186 | 129/186 | 140/186 |

Across the two batches, direct scratch–dent swaps rose from 11 to 15 in the browser and from 14 to 15 in the workspace. The browser identified 58 of 112 scratches and dents exactly, up from 50. These measures can move in opposite directions because a prediction can also be a break, an intact surface or an inconclusive result. The sample is too small to claim reliable dent identification.

## What counts as a hit

The source provides damaged or intact labels. A scratch, dent or break suggestion counts as a damage hit. Only an intact answer counts as a correct intact result. All other answers, including uncertain, count as misses. Subtype rows use a smaller set of provisional visual labels assigned by the coding assistant before seeing predictions. Those labels are unverified. Images with ambiguous surface marks still count in the condition totals. A prediction can detect damage and still name the wrong type.

The public demo ran in Chrome with a mobile viewport. Both versions used identical scene and crop embeddings from each photo inside the same runtime. The workspace normalizes uploads as JPEG and the browser decodes the source PNG. Their predictions can differ. Neither the photo filename nor the reference label was an input to the model.

All 483 new photos went to review in the browser with the same fictional chair complaint and no invoice. None produced a confirmed damage finding in the workspace. The missing invoice and unrelated catalog selection limit what these runs can tell us about a fully documented claim.

## What changed

- The model uses 529 more public phone photos, keeping both the original 388 surface examples and 130 product views. Training ignores the two test splits. Training gives each example a weight inversely proportional to the square root of its subtype’s frequency. That gives scarce dents more influence. Training on damaged versus intact wood gives half weight to the production-line source because it contains only damaged examples.
- Development checks grouped phone photos by camera model. The classifier reuses the same two CLIP views and the same number of coefficients. The signed condition score must fall below −0.15 to overturn a possible mark and suggest an intact view. A suggestion needs a lead of 0.10 to displace another plausible defect.
- If the top two subtype scores differ by less than 0.05, the reviewer sees a request for a side-lit photo from another angle. The system keeps the original suggestion only when it is one of those two types. It clears the old confidence and blocks automatic replacement on that evidence.

## Data and repeatability

The [split list](../training/wood_extension.csv) records source filenames, camera models, public labels, provisional subtypes and SHA-256 checksums. It uses [DefectAtlas-20](https://doi.org/10.5281/zenodo.21719370) by Ricardo Buettner, Leopold Fischer-Brandies, Lukas Pasold and Luca Eisentraut, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The new training examples use iPhone cameras. The first test uses 15 other phone models. Both tests exclude all training and earlier evaluation filenames and hashes. Visual review, perceptual hashes and feature matching screened for near-duplicates. Several photos may still show the same object. Only public data was used for fitting and tuning.

The first test was set aside before fitting. The replication batch was selected after seeing the first workspace results, with the same model and thresholds. It uses more images from the same source. Neither test measures full claim accuracy, independent customer validation or the cost of a wrong recommendation.

To repeat the workspace checks, place the original PNGs listed under the desired split in `data/wood/field/`. The evaluator verifies file checksums. The checked-in coefficients are sufficient.

```sh
python -m server.download
python -m training.evaluate_surfaces data/wood --batch extension
python -m training.evaluate_surfaces data/wood --batch replication
```

To refit, include the training rows in that folder and the [previous training files](wood-evaluation.md#reproduce-the-workspace-check), then run `python -m training.train_surfaces data/wood --output data/wood/rebuilt.npz`.

## Earlier benchmarks

The earlier 262 images were rerun unchanged. The browser found more damaged phone photos, but exact calls on coated-wood cracks fell from 16 to 13. Those are separate tests with different labels. The workspace also lost one correct crack suggestion.

| Earlier checks | Browser before | Browser after | Workspace before | Workspace after |
| --- | ---: | ---: | ---: | ---: |
| First phone batch, damage | 36/58 | 40/58 | 42/58 | 44/58 |
| First phone batch, intact | 34/52 | 38/52 | 33/52 | 36/52 |
| Later phone batch, damage | 24/33 | 28/33 | 27/33 | 29/33 |
| Later phone batch, intact | 50/64 | 54/64 | 44/64 | 43/64 |
| Production-line cracks | 16/28 | 13/28 | 13/28 | 12/28 |
| Production-line scratches | 12/27 | 13/27 | 15/27 | 15/27 |

See the [earlier evaluation](wood-evaluation.md) for the first model’s results and credits, and the [synthetic benchmark](photo-evaluation.md) for product comparisons.
