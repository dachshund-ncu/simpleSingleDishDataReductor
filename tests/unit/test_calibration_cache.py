from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from threading import Barrier

import pytest
import requests

from simpleSingleDishDataReductor.data import calibration_cache as cache_module
from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache, TIMEOUT
from simpleSingleDishDataReductor.data.dataClass import dataContainter


LHC = b"2.25 6\n1.25 2\n2.25 4\n"
RHC = b"3.5 9\n1.5 3\n"
URLS = ("https://example.test/left", "https://example.test/right")


class Response:
    def __init__(self, content, status=200, *, length=None, error=None):
        self.content = content
        self.status_code = status
        self.headers = {"Content-Length": str(len(content) if length is None else length)}
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, chunk_size):
        yield self.content
        if self.error:
            raise self.error


@pytest.fixture
def service(tmp_path):
    sources = tmp_path / "sources.ini"
    sources.write_text(
        f"[low]\nminFreq=5\nmaxFreq=8\nlhcCaltab={URLS[0]}\nrhcCaltab={URLS[1]}\n"
    )
    return CalibrationCache(tmp_path / "caltabs", sources, get=mock_get)


def mock_get(url, *, timeout, stream):
    assert timeout == TIMEOUT
    assert stream is True
    return Response(dict(zip(URLS, (LHC, RHC)))[url])


def test_publish_replace_metadata_and_snapshot(service):
    assert service.load() == ()
    first, = service.refresh()
    dataset = json.loads(service.path.read_text())
    assert dataset["generation"] == first.generation
    assert dataset["downloaded_at_utc"].endswith("+00:00")
    band, = dataset["bands"]
    assert band["bounds_ghz"] == [5, 8]
    for index, (member, raw, coverage) in enumerate(zip(
        band["tables"], (LHC, RHC), ([50001.25, 50002.25], [50001.5, 50003.5])
    )):
        assert member["url"] == URLS[index]
        assert member["sha256"] == sha256(raw).hexdigest()
        assert member["coverage_mjd"] == coverage
    service.get = lambda *a, **k: Response(b"1 10\n2 20\n")
    second, = service.refresh()
    assert first.coefficient(50002.25, True) == 4
    assert second.coefficient(50002, True) == 20
    assert service.load()[0].generation == second.generation != first.generation


@pytest.mark.parametrize(("problem", "message"), [
    (requests.ConnectTimeout("connect timed out"), "Network or transfer"),
    (requests.ConnectionError("DNS failure"), "Network or transfer"),
    (Response(b"data", error=requests.ReadTimeout("read timed out")), "Network or transfer"),
    (Response(b"data", error=requests.exceptions.ChunkedEncodingError("interrupted")), "Network or transfer"),
    (Response(b"error", status=503), "HTTP failure"),
    (Response(b"1 1\n", status=206), "HTTP 206"),
    (Response(b"1 1\n", length=90), "Incomplete HTTP response"),
    (Response(b"<html>not a table</html>"), "parsing failed"),
    (Response(b"1 inf\n"), "finite and positive"),
    (Response(b"nan 2\n"), "epochs must be finite"),
    (Response(b""), "Empty calibration table"),
])
def test_failure_of_one_pair_member_preserves_cache(service, problem, message):
    previous, = service.refresh()
    old_bytes = service.path.read_bytes()

    def get(url, **kwargs):
        if url == URLS[0]:
            return mock_get(url, **kwargs)
        if isinstance(problem, Exception):
            raise problem
        return problem

    service.get = get
    with pytest.raises(ValueError, match=message) as error:
        service.refresh()
    assert "low CALTAB_R1" in str(error.value)
    assert URLS[1] in str(error.value)
    assert service.path.read_bytes() == old_bytes
    assert service.load()[0].generation == previous.generation


def test_interrupted_publication_and_abandoned_file(service, monkeypatch):
    first, = service.refresh()
    (service.directory / ".dataset-abandoned").write_text("{")

    def fail(source, dest):
        assert source.parent == dest.parent
        assert service.load()[0].generation == first.generation
        raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(cache_module.os, "replace", fail)
        with pytest.raises(OSError, match="publish calibration cache.*interrupted"):
            service.refresh()
    assert service.load()[0].generation == first.generation
    assert [p.name for p in service.directory.glob(".dataset-*")] == [".dataset-abandoned"]
    assert service.refresh()[0].generation != first.generation


@pytest.mark.parametrize("damage", ["truncated", "checksum", "pair", "malformed"])
def test_corrupt_cache_can_be_replaced(service, damage):
    service.refresh()
    dataset = json.loads(service.path.read_text())
    if damage == "truncated":
        service.path.write_text("{")
    else:
        members = dataset["bands"][0]["tables"]
        if damage == "checksum":
            members[0]["text"] = "1 5\n"
        elif damage == "pair":
            members.pop()
        else:
            members[0]["text"] = 42
        service.path.write_text(json.dumps(dataset))
    assert service.load() == ()
    assert service.refresh()[0].generation == service.load()[0].generation


def test_legacy_migration(service):
    directory = service.directory / "low"
    directory.mkdir(parents=True)
    (directory / "freq_ranges").write_text("5\n8\n")
    (directory / "CALTAB_L1").write_bytes(LHC)
    assert service.load() == ()
    assert not service.path.exists()
    (directory / "CALTAB_R1").write_bytes(RHC)
    migrated, = service.load()
    dataset = json.loads(service.path.read_text())
    assert dataset["downloaded_at_utc"] is None
    assert all(member["url"] is None for member in dataset["bands"][0]["tables"])
    assert migrated.coefficient(50002.25, True) == 4
    assert service.load()[0].generation == migrated.generation
    assert (directory / "CALTAB_L1").read_bytes() == LHC


def test_overlap_rejected_before_network(service):
    text = service.sources.read_text()
    service.sources.write_text(text + text.replace("[low]", "[overlap]"))
    service.get = lambda *a, **k: pytest.fail("overlap must be validated before downloading")
    with pytest.raises(ValueError, match="overlap"):
        service.refresh()


def test_concurrent_publications_keep_complete_pairs(service):
    barrier = Barrier(2)

    def publish(factor):
        def get(url, **kwargs):
            if url == URLS[1]:
                barrier.wait(timeout=5)
            return Response(f"1 {factor}\n".encode())

        return CalibrationCache(service.directory, service.sources, get=get).refresh()[0]

    with ThreadPoolExecutor(2) as pool:
        snapshots = list(pool.map(publish, (2, 4)))
    winner, = service.load()
    assert winner.generation in {snapshot.generation for snapshot in snapshots}
    for table in [winner, *snapshots]:
        assert table.coefficient(50001, True) == table.coefficient(50001, False)


def test_no_automatic_cache_access_and_explicit_headless_selections():
    class Unavailable:
        def load(self):
            pytest.fail("--nocal must skip cache access")

    data = dataContainter(None, load_calibration=False, bbcs=(4, 1),
                           calibration_cache=Unavailable())
    assert data.selection.bbcs == (4, 1)
    assert not data.caltabsLoaded
    with pytest.raises(ValueError, match="one-based"):
        dataContainter(None, load_calibration=False, bbcs=(4, 0))


@pytest.mark.parametrize("damage", ["unsupported schema", "corrupt JSON"])
def test_incompatible_cache_is_rebuilt_from_legacy_pairs_offline(service, damage):
    directory = service.directory / "low"
    directory.mkdir(parents=True)
    (directory / "freq_ranges").write_text("5\n8\n")
    (directory / "CALTAB_L1").write_bytes(LHC)
    (directory / "CALTAB_R1").write_bytes(RHC)
    service.path.write_text('{"version": 999}' if damage == "unsupported schema" else "{")
    service.get = lambda *a, **k: pytest.fail("validated legacy pairs should be reused")

    recovered, = service.load()
    assert recovered.coefficient(50002.25, True) == 4
    assert recovered.coefficient(50003.5, False) == 9
    assert service.load()[0].generation == recovered.generation
    assert (directory / "CALTAB_L1").read_bytes() == LHC


def test_rebuild_derived_coverage_from_verified_cached_data(service):
    previous, = service.refresh()
    dataset = json.loads(service.path.read_text())
    del dataset["bands"][0]["tables"][0]["coverage_mjd"]
    service.path.write_text(json.dumps(dataset))
    service.get = lambda *a, **k: pytest.fail("verified table contents should be reused")

    recovered, = service.load()
    assert recovered.generation == previous.generation
    assert json.loads(service.path.read_text())["bands"][0]["tables"][0]["coverage_mjd"] == [50001.25, 50002.25]


def test_recovery_keeps_snapshot_published_during_rebuild(service, monkeypatch):
    service.refresh()
    dataset = json.loads(service.path.read_text())
    del dataset["bands"][0]["tables"][0]["coverage_mjd"]
    service.path.write_text(json.dumps(dataset))
    refresh_service = CalibrationCache(service.directory, service.sources, get=mock_get)
    publish = service._publish

    def publish_after_refresh(*args, **kwargs):
        refresh_service.refresh()
        return publish(*args, **kwargs)

    monkeypatch.setattr(service, "_publish", publish_after_refresh)
    recovered, = service.load()
    assert recovered.generation != dataset["generation"]
    assert recovered.generation == service.load()[0].generation
