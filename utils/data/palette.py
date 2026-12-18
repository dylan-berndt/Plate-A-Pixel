import numpy as np
from dataclasses import dataclass, asdict

from .colorSpace import nearestPaletteIndices


@dataclass
class PaletteEntry:
    """One color in a Canvas's palette. `color` is an (r, g, b) triple in
    the same 0-255 range as the source image; `name` is a user-facing
    label with no meaning to the domain layer beyond display."""

    color: tuple
    name: str = ""

    def to_dict(self):
        d = asdict(self)
        d["color"] = [int(c) for c in self.color]
        return d

    @staticmethod
    def from_dict(d):
        return PaletteEntry(color=tuple(int(c) for c in d["color"]), name=d.get("name", ""))


class Palette:
    """An ordered list of PaletteEntry, indexed the same way as
    Canvas.map's color values (entry i is the color that map == i means).
    Wraps what used to be a bare Nx3 numpy array so a color can carry a
    name without every numeric consumer (bucketSelect, Mesh's per-color
    grouping, objExport's folder naming) needing to change how it looks
    colors up."""

    def __init__(self, colors, entries=None):
        """`colors` is an Nx3 array/list of RGB rows, in the exact order
        Canvas.map's indices refer to. `entries` optionally supplies the
        full PaletteEntry list directly (used by from_dict/Canvas.fromSaved
        where names already exist) - when given, `colors` is ignored."""
        if entries is not None:
            self._entries = list(entries)
        else:
            self._entries = [PaletteEntry(color=tuple(int(c) for c in row)) for row in colors]

    def __len__(self):
        return len(self._entries)

    def __getitem__(self, index):
        return self._entries[index]

    def __iter__(self):
        return iter(self._entries)

    @property
    def colors(self):
        """Nx3 numpy array of every entry's color, for the numeric code
        (bucketSelect and friends) that just wants RGB rows."""
        return np.array([entry.color for entry in self._entries], dtype=np.uint8)

    def indexOf(self, color):
        """The index of the entry matching `color`, or None if no entry
        matches."""
        for i, entry in enumerate(self._entries):
            if tuple(entry.color) == tuple(color):
                return i
        return None

    def rename(self, index, name):
        self._entries[index].name = name

    def setColor(self, index, color):
        self._entries[index].color = tuple(int(c) for c in color)

    def add(self, color, name=""):
        """Appends a color; returns its index."""
        self._entries.append(PaletteEntry(color=tuple(int(c) for c in color), name=name))
        return len(self._entries) - 1

    def remove(self, index):
        del self._entries[index]

    def nearestIndex(self, color):
        """The index of the entry closest to `color` (straight RGB distance)."""
        distances = ((self.colors.astype(int) - np.array(color, dtype=int)) ** 2).sum(axis=1)
        return int(distances.argmin())

    def merge(self, other):
        """Appends every color of `other` (a Palette) that isn't here
        already - an exact RGB match counts as here, and a color `other`
        lists twice comes in once - with its name. Existing entries are
        left alone. Returns the indices of the entries added."""
        have = {tuple(entry.color) for entry in self._entries}
        added = []
        for entry in other:
            color = tuple(int(c) for c in entry.color)
            if color in have:
                continue
            have.add(color)
            added.append(self.add(color, entry.name))
        return added

    def nearestIndices(self, rgb):
        """Each (..., 3) color's nearest entry by LAB distance (see
        colorSpace) - how imported pixels are matched to a palette."""
        return nearestPaletteIndices(rgb, self.colors)

    @staticmethod
    def fromGpl(text: str):
        """A palette from a GIMP palette (.gpl) file's text: a "GIMP
        Palette" first line, optional "Name:"/"Columns:" lines and "#"
        comments, then one "R G B name" line per color. The name is
        optional, and "Untitled" (what many exporters write) counts as no
        name, so auto-naming can give it one. Raises ValueError for text
        that isn't a GIMP palette or has no colors."""
        lines = text.splitlines()
        if not lines or lines[0].strip() != "GIMP Palette":
            raise ValueError("Not a GIMP palette: the first line isn't \"GIMP Palette\"")
        entries = []
        for number, line in enumerate(lines[1:], start=2):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or ":" in stripped.split()[0]:
                continue  # blank, a comment, or a "Name:"/"Columns:" header
            parts = stripped.split(None, 3)
            try:
                color = tuple(int(part) for part in parts[:3])
            except ValueError:
                raise ValueError(f"Line {number} isn't a color: {stripped!r}") from None
            if len(color) != 3 or not all(0 <= c <= 255 for c in color):
                raise ValueError(f"Line {number} isn't a color: {stripped!r}")
            name = parts[3].strip() if len(parts) > 3 else ""
            entries.append(PaletteEntry(color=color, name="" if name.lower() == "untitled" else name))
        if not entries:
            raise ValueError("The palette has no colors")
        return Palette(colors=None, entries=entries)

    @staticmethod
    def loadGpl(path: str):
        with open(path, encoding="utf-8", errors="replace") as f:
            return Palette.fromGpl(f.read())

    def to_dict(self):
        return [entry.to_dict() for entry in self._entries]

    @staticmethod
    def from_dict(data):
        return Palette(colors=None, entries=[PaletteEntry.from_dict(d) for d in data])
