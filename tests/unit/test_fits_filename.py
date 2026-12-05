from types import SimpleNamespace

import pytest

from simpleSingleDishDataReductor.data.exports import fits_filename


@pytest.mark.parametrize(("mjd", "epoch"), [
    (60112.234, "601122340"),
    (60112.23456, "601122346"),
    (60112.2, "601122000"),
    (60112.0, "601120000"),
    (60112.99996, "601130000"),
])
def test_fits_filename(mjd, epoch):
    observation = SimpleNamespace(mjd=mjd, scans=[SimpleNamespace(sourcename="cepa")])
    assert fits_filename(observation) == f"cepa_{epoch}.fits"


def test_fits_filename_cannot_select_another_directory():
    observation = SimpleNamespace(mjd=60112., scans=[SimpleNamespace(sourcename="../archive")])
    assert fits_filename(observation) == ".._archive_601120000.fits"
