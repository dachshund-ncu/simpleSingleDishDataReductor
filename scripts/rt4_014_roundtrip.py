"""Offline RAW -> final Qt curves -> disposable FITS. Use an empty scratch directory."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.utils import data, iers
from PyQt6.QtWidgets import QApplication
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.UI.finishWidget import finishWidgetP

data.conf.allow_internet = False
iers.conf.auto_download = False
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("root", type=Path, help="SSDDR tests directory")
parser.add_argument("out", type=Path, help="new directory in temporary storage")
parser.add_argument("--jy", action="store_true", help="apply 1 and 1.25 Jy/K")
args = parser.parse_args()
app = QApplication([])
view = finishWidgetP()
root = args.root
out = args.out
out.mkdir(exist_ok=False)
for mode, archive in [
    ("fs", "sample_data/g30p398_20160517.tar.bz2"),
    ("onoff", "sample_data_k/g111p25_20170318.tar.bz2"),
]:
    path = root / archive
    r = dataContainter(None, str(path.resolve()), mode == "onoff", load_calibration=False, bbcs=(3, 2))
    for pol in ("LHC", "RHC"):
        r.select_polarization(pol)
        for i in range(len(r.obs.mergedScans)):
            r.addToStack(i)
        r.calculateSpectrumFromStack(pol)
        if args.jy:
            r.calibrate(lhc=pol == "LHC", coefficient=1.0 if pol == "LHC" else 1.25)
        r.clearStack(pol)
    rows = r.getFinalPols()
    vel = r.velTab[[2, 1]]
    freq = r.freqTab[[2, 1], ::-1]
    view.plotPols(*vel, *rows)
    for k, pol in enumerate(("I", "V", "LHC", "RHC")):
        x, y = getattr(view.fig, "plot" + pol).getData()
        np.testing.assert_array_equal(x, vel[int(k == 3)])
        np.testing.assert_array_equal(y, rows[k])
    target = out / (mode + ".fits")
    r.saveReducedDataToFits(destination=target, overwrite=False)
    with fits.open(target) as hdus:
        h = hdus[1].header
        for i in range(2):
            assert h[f"TUNIT{i + 1}"] == ("Jy" if args.jy else "K")
            np.testing.assert_allclose([h["FRQ_BEG"], h["FRQ_END"]], freq[i, [-1, 0]], atol=1e-9, rtol=0)
            np.testing.assert_allclose([h["VEL_BEG"], h["VEL_END"]], vel[i, [-1, 0]], atol=1e-9, rtol=0)
            col = hdus[1].data.field(i)[::-1]
            np.testing.assert_array_equal(col, rows[i + 2].astype("f4"))
            np.testing.assert_allclose(
                vel[i], 299792.458 * (1 - freq[i] * 1e6 / h[f"FREQ{i + 1}"]), rtol=0, atol=2e-10
            )
            print(mode, i, h[f"TUNIT{i + 1}"], len(col), np.max(abs(rows[i + 2] - col)))
        print(
            mode,
            hashlib.sha256(path.read_bytes()).hexdigest(),
            hashlib.sha256(target.read_bytes()).hexdigest(),
            {k: h[k] for k in h if k.startswith(("VEL", "FRQ", "FREQ", "REST", "GRID", "VSYS", "DOPP"))},
        )
    np.savez(out / mode, vel=vel, freq=freq, rows=rows)
