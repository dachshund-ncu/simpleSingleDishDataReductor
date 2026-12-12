"""Name, stage and atomically publish SSDDR outputs."""

import json
import os
from contextlib import contextmanager
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory


def observation_stem(obs) -> str:
    return f"{obs.scans[0].sourcename}_{str(round(obs.mjd, 3)).replace('.', '')}"


def fits_filename(obs) -> str:
    """Name a FITS product using the observation epoch rounded to four places."""
    epoch = format(obs.mjd, ".4f").replace(".", "")
    source = str(obs.scans[0].sourcename).translate(str.maketrans("/\\:\0", "____"))
    return f"{source}_{epoch}.fits"


@contextmanager
def reserve_fits_destination(destination: Path):
    """Reserve a destination across independent workspaces and processes."""
    digest = sha256(os.fsencode(os.path.normcase(destination.name))).hexdigest()
    reservation = destination.parent.resolve() / f".ssddr-{digest}.lock"
    try:
        reservation.mkdir()
    except FileExistsError as exc:
        raise FileExistsError(f"FITS destination is reserved by another reduction: {destination}") from exc
    try:
        yield
    finally:
        reservation.rmdir()


def publish(filename: str | Path, write, *, overwrite=True) -> str:
    """Publish a complete file, optionally requiring an unoccupied destination."""
    destination = Path(filename)
    with TemporaryDirectory(dir=destination.parent) as directory:
        temporary = Path(directory) / destination.name
        write(temporary)
        if overwrite:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
    return str(filename)


def write_json(filename: str | Path, payload: list | dict, *, overwrite=True) -> str:
    def write(path: Path) -> None:
        with path.open("w") as stream:
            json.dump(payload, stream, indent=4)

    return publish(filename, write, overwrite=overwrite)


def publish_reduced_fits(obs, product, *, destination=None, overwrite=True, before_publish=None) -> str:
    from ncu_salsa_rt4.reduced_fits import FitsSerializationProfile, write_reduced_fits
    from ncu_salsa_rt4.reduced_product import SuppliedSpectralProduct

    try:
        release = version("simpleSingleDishDataReductor")
    except PackageNotFoundError:
        release = None

    def write(path):
        profile = ({"profile": FitsSerializationProfile.SSDDR_SUPPLIED}
                   if isinstance(product, SuppliedSpectralProduct) else {})
        write_reduced_fits(product, path, producer_release=release, **profile)
        if before_publish is not None:
            before_publish()

    return publish(destination if destination is not None else fits_filename(obs), write, overwrite=overwrite)


def write_fits(obs, spectra, bbcs, frequency_grids, velocity_grids, coefficients, matches,
               provenance=None, *, destination=None, overwrite=True, before_publish=None) -> str:
    """Publish supplied arrays for direct clients of the historical export helper.

    The legacy matches argument is retained for these callers. SALSA derives
    GRIDMATCH from the supplied coordinates.
    """
    from simpleSingleDishDataReductor.data.salsa_backend import supplied_product

    if (coefficients["LHC"] is None) != (coefficients["RHC"] is None):
        raise ValueError("Both polarizations must have the same calibration units (K or Jy).")
    product = supplied_product(obs, spectra, bbcs, frequency_grids, velocity_grids, coefficients, provenance or {})
    return publish_reduced_fits(obs, product, destination=destination, overwrite=overwrite,
                                before_publish=before_publish)
