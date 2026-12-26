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


def test_adjacent_y2038_epochs_cannot_overwrite_a_reserved_product(tmp_path):
    from simpleSingleDishDataReductor.data.exports import publish, reserve_fits_destination

    def destination(second):
        obs = SimpleNamespace(mjd=40587 + second / 86400, scans=[SimpleNamespace(sourcename="cepa")])
        return tmp_path / fits_filename(obs)

    first, second = map(destination, [2147483647, 2147483648])
    assert first == second  # Four MJD decimal places are only a display convention.
    with reserve_fits_destination(first):
        with pytest.raises(FileExistsError), reserve_fits_destination(second):
            pytest.fail("double reservation")
        publish(first, lambda path: path.write_bytes(b"first"), overwrite=False)
    with pytest.raises(FileExistsError):
        publish(second, lambda path: path.write_bytes(b"second"), overwrite=False)
    assert first.read_bytes() == b"first"
