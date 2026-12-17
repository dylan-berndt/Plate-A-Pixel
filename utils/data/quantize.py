"""Fitting a palette of N colors to an image (color quantization): k-means
in LAB, so the palette minimises the total squared LAB distance between
each pixel and its palette color - the error as the eye sees it.

Identical colors are grouped and weighted by how many pixels have them;
k-means++ picks the starting colors from a fixed seed, so the same image
always gives the same palette. Pure numpy, no Qt - domain layer."""

import numpy as np

from .colorSpace import rgbToLab, labToRgb, nearestIndices

# Past this many distinct colors (a photo), the fit runs on a weighted
# sample of them: the palette barely changes and it stays quick.
SAMPLE_COLORS = 20000


def _initialCenters(labs, weights, count, rng):
    """Greedy k-means++ (as scikit-learn seeds k-means): the first center
    drawn by weight; for each next one, a few candidates drawn by weight
    times squared distance to the nearest center so far, keeping the one
    that lowers the total error most. Plain k-means++ (one candidate) can
    start two centers in one tight cluster and leave two clusters to
    share one, which k-means then can't undo."""
    candidatesPerStep = 2 + int(np.log(count))
    centers = [labs[rng.choice(len(labs), p=weights / weights.sum())]]
    distances = ((labs - centers[0]) ** 2).sum(axis=1)
    for _ in range(1, count):
        score = distances * weights
        total = score.sum()
        if total <= 0:
            break  # every color already sits on a center
        candidates = rng.choice(len(labs), size=candidatesPerStep, p=score / total)
        best = None
        for candidate in candidates:
            newDistances = np.minimum(distances, ((labs - labs[candidate]) ** 2).sum(axis=1))
            error = (newDistances * weights).sum()
            if best is None or error < best[0]:
                best = (error, candidate, newDistances)
        _, candidate, distances = best
        centers.append(labs[candidate])
    return np.array(centers)


def _kmeans(labs, weights, centers, maxIterations):
    assignment = None
    for _ in range(maxIterations):
        newAssignment = nearestIndices(labs, centers)
        if assignment is not None and np.array_equal(newAssignment, assignment):
            break
        assignment = newAssignment
        totals = np.bincount(assignment, weights=weights, minlength=len(centers))
        for channel in range(3):
            sums = np.bincount(assignment, weights=weights * labs[:, channel], minlength=len(centers))
            centers[:, channel] = np.where(totals > 0, sums / np.maximum(totals, 1e-12), centers[:, channel])
        empty = np.nonzero(totals == 0)[0]
        if len(empty):
            # A center nothing chose restarts at the color worst served now.
            error = ((labs - centers[assignment]) ** 2).sum(axis=1) * weights
            for index, worst in zip(empty, np.argsort(error)[::-1]):
                centers[index] = labs[worst]
    return centers


def generatePalette(rgb, count, seed=0, maxIterations=40):
    """(k, 3) uint8: up to `count` colors fitted to `rgb` ((..., 3) uint8)
    in LAB, sorted dark to light. An image with no more than `count`
    distinct colors gets exactly those. Fewer than `count` can come back
    when two fitted colors round to the same RGB."""
    if count < 1:
        raise ValueError("A palette needs at least one color")
    unique, weights = np.unique(np.asarray(rgb, dtype=np.uint8).reshape(-1, 3), axis=0, return_counts=True)
    if len(unique) <= count:
        palette = unique
    else:
        rng = np.random.default_rng(seed)
        labs = rgbToLab(unique).astype(np.float64)
        weights = weights.astype(np.float64)
        if len(labs) > SAMPLE_COLORS:
            pick = rng.choice(len(labs), size=SAMPLE_COLORS, replace=False, p=weights / weights.sum())
            labs, weights = labs[pick], weights[pick]
        centers = _kmeans(labs, weights, _initialCenters(labs, weights, count, rng), maxIterations)
        palette = np.unique(labToRgb(centers), axis=0)
    return palette[np.argsort(rgbToLab(palette)[:, 0], kind="stable")]
