"""Selection state for a single observation, independent of Qt."""

from dataclasses import dataclass, replace
from typing import Literal

Polarization = Literal["LHC", "RHC"]
DEFAULT_BBCS = (3, 4)


@dataclass(frozen=True)
class ReductionSelection:
    """Selected converters are one-based. The first polarization is LHC."""

    bbcs: tuple[int, int] = DEFAULT_BBCS
    polarization: Polarization = "LHC"

    @property
    def index(self) -> int:
        return 0 if self.polarization == "LHC" else 1

    def with_bbc(self, polarization: Polarization, bbc: int) -> "ReductionSelection":
        lhc, rhc = self.bbcs
        return replace(self, bbcs=(bbc, rhc) if polarization == "LHC" else (lhc, bbc))
