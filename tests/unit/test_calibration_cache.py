from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
    def __init__(self, content, status=200, *, length=None, error=None, headers=None):
        self.content = content
        self.status_code = status
        self.headers = {"Content-Length": str(len(content) if length is None else length)}
        self.headers.update(headers or {})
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
    assert service.refresh()[0].generation == first.generation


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


def test_loose_calibration_pairs_are_not_loaded_implicitly(service):
    directory = write_local_pair(service.directory, "low")
    (directory / "freq_ranges").write_text("5\n8\n")
    assert service.load() == ()
    assert not service.path.exists()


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
    refresh_service = CalibrationCache(service.directory, service.sources,
                                       get=lambda *a, **k: Response(b"1 5\n"))
    publish = service._publish

    def publish_after_refresh(*args, **kwargs):
        refresh_service.refresh()
        return publish(*args, **kwargs)

    monkeypatch.setattr(service, "_publish", publish_after_refresh)
    recovered, = service.load()
    assert recovered.generation != dataset["generation"]
    assert recovered.generation == service.load()[0].generation


def write_local_pair(directory, label, left=LHC, right=RHC):
    band = directory / label
    band.mkdir(parents=True, exist_ok=True)
    (band / "CALTAB_L1").write_bytes(left)
    (band / "CALTAB_R1").write_bytes(right)
    return band


def test_import_updates_one_band_and_preserves_other_sources(service, tmp_path):
    with service.sources.open("a") as stream:
        stream.write(f"\n[high]\nminFreq=20\nmaxFreq=25\nlhcCaltab={URLS[0]}\nrhcCaltab={URLS[1]}\n")
    previous, _ = service.refresh()
    old_cache = service.path.read_bytes()
    service.get = lambda *a, **k: pytest.fail("Local import must stay offline")
    directory = tmp_path / "local"
    band = write_local_pair(directory, "low", left=b"1 10\n2 20\n")
    prepared = service.prepare_import(directory)
    assert service.path.read_bytes() == old_cache
    assert prepared["bands"][0]["tables"][0]["coverage_mjd"] == [50001, 50002]
    # The published contents are the same bytes covered by the preview.
    (band / "CALTAB_L1").unlink()
    low, high = service.publish_import(prepared)
    assert low.coefficient(50001.5, True) == 15
    assert high.coefficient(50002.25, True) == previous.coefficient(50002.25, True)
    assert low.generation == high.generation != previous.generation
    dataset = json.loads(service.path.read_text())
    local, retained = (entry["tables"][0] for entry in dataset["bands"])
    assert retained["url"] == URLS[0]
    assert local["url"] is None
    assert local["local_path"] == str(band / "CALTAB_L1")
    assert local["sha256"] == sha256(b"1 10\n2 20\n").hexdigest()
    assert dataset["imported_at_utc"].endswith("+00:00")
    assert service.load()[0].coefficient(50001.5, True) == 15


@pytest.mark.parametrize("invalid", [None, b"1 -2\n", b"nan 3\n"])
def test_invalid_local_pair_preserves_cache(service, tmp_path, invalid):
    service.refresh()
    original = service.path.read_bytes()
    band = write_local_pair(tmp_path, "low", right=invalid or RHC)
    if invalid is None:
        (band / "CALTAB_R1").unlink()
    with pytest.raises(ValueError, match="complete LHC/RHC pair|finite"):
        service.prepare_import(band)
    assert service.path.read_bytes() == original


def test_failed_local_cache_publication_keeps_previous_cache(service, tmp_path, monkeypatch):
    service.refresh()
    original = service.path.read_bytes()
    prepared = service.prepare_import(write_local_pair(tmp_path, "low"))

    def fail(*args):
        raise OSError("replacement failed")

    monkeypatch.setattr(cache_module.os, "replace", fail)
    with pytest.raises(OSError, match="replacement failed"):
        service.publish_import(prepared)
    assert service.path.read_bytes() == original


def test_local_import_rejects_overlap_with_retained_band(service, tmp_path):
    service.refresh()
    original = service.path.read_bytes()
    service.sources.write_text(
        f"[new]\nminFreq=7\nmaxFreq=9\nlhcCaltab={URLS[0]}\nrhcCaltab={URLS[1]}\n"
    )
    prepared = service.prepare_import(write_local_pair(tmp_path, "new"))
    with pytest.raises(ValueError, match="frequency bands overlap"):
        service.publish_import(prepared)
    assert service.path.read_bytes() == original


def test_daily_checks_persist_timestamps_and_keep_unchanged_generation(service):
    started = datetime(2026, 12, 4, tzinfo=timezone.utc)
    now = started
    service.clock = lambda: now
    last_modified = "Thu, 03 Dec 2026 10:00:00 GMT"
    calls = []

    def get(url, **options):
        calls.append((url, options.get("headers")))
        if url == URLS[0]:
            return Response(LHC, headers={"ETag": '"version-1"'})
        return Response(RHC, headers={"Last-Modified": last_modified})

    service.get = get
    assert service.refresh_if_due() == timedelta(days=1)
    first, = service.load()
    assert service.freshness() == (started, started)
    assert calls == [(url, None) for url in URLS]

    def unchanged(url, **options):
        calls.append((url, options["headers"]))
        return Response(b"", status=304)

    now += timedelta(hours=23)
    restored = CalibrationCache(service.directory, service.sources, get=unchanged, clock=service.clock)
    assert restored.refresh_if_due() == timedelta(hours=1)
    assert len(calls) == 2

    now += timedelta(hours=1)
    assert restored.refresh_if_due() == timedelta(days=1)
    assert calls[2:] == [(URLS[0], {"If-None-Match": '"version-1"'}),
                         (URLS[1], {"If-Modified-Since": last_modified})]
    assert restored.freshness() == (now, started)
    assert restored.load()[0].generation == first.generation

    # A conditional response for one polarization can be combined with a fresh body for the other.
    now += timedelta(days=1)
    restored.get = lambda url, **options: (Response(b"1 11\n") if url == URLS[0]
                                            else unchanged(url, **options))
    restored.refresh_if_due()
    newest, = restored.load()
    assert newest.generation != first.generation
    assert newest.coefficient(50001, True) == 11
    assert newest.coefficient(50003.5, False) == 9
    assert restored.freshness() == (now, now)


def test_checksums_and_manual_downloads_without_http_validators(service):
    started = datetime(2026, 12, 4, tzinfo=timezone.utc)
    now = started
    service.clock = lambda: now
    first, = service.refresh()
    now += timedelta(hours=2)
    same, = service.refresh()  # Explicit requests bypass the 24-hour schedule.
    assert same.generation == first.generation
    assert service.freshness() == (now, started)
    now += timedelta(days=1)
    service.refresh_if_due()
    assert service.load()[0].generation == first.generation
    assert service.freshness() == (now, started)


def test_failed_freshness_check_preserves_snapshot_and_timestamp(service):
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    service.clock = lambda: now
    service.refresh()
    original = service.path.read_bytes()
    freshness = service.freshness()
    now += timedelta(days=1)

    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")

    service.get = offline
    with pytest.raises(ValueError, match="offline"):
        service.refresh_if_due()
    assert service.path.read_bytes() == original
    assert service.freshness() == freshness
    assert service.load()[0].coefficient(50002.25, True) == 4


def test_missing_snapshot_downloads_even_after_recent_check(service):
    service.refresh()
    dataset = json.loads(service.path.read_text())
    dataset["bands"][0]["tables"][0]["text"] = "corrupt contents"
    service.path.write_text(json.dumps(dataset))
    service.refresh_if_due()
    assert service.load()[0].coefficient(50002.25, True) == 4


def test_old_config_and_offline_snapshot_keep_only_m(service, tmp_path):
    service.sources.write_text(service.sources.read_text().replace("[low]", "[CALTAB_M]") +
                               "[CALTAB_X]\nminFreq=8\nmaxFreq=14\nlhcCaltab=https://old/xl\nrhcCaltab=https://old/xr\n")
    # mock_get accepts only the two M URLs.
    table, = service.refresh()
    dataset = json.loads(service.path.read_text())
    old = dict(dataset["bands"][0], label="CALTAB_X", bounds_ghz=[8, 14])
    dataset["bands"].append(old)
    service.path.write_text(json.dumps(dataset))
    before = service.path.read_bytes()
    restored = CalibrationCache(service.directory, service.sources, get=mock_get)
    active, = restored.load()
    assert active.label == "CALTAB_M" and active.generation == table.generation
    assert active.coefficient(50002.25, True) == 4
    assert service.path.read_bytes() == before
    x = write_local_pair(tmp_path, "CALTAB_X")
    write_local_pair(tmp_path, "CALTAB_M")
    with pytest.raises(ValueError, match="CALTAB_X.*Jy/K"):
        restored.prepare_import(x)
    with pytest.raises(ValueError, match="CALTAB_X.*Jy/K"):
        restored.publish_import(dataset)
    assert [b["label"] for b in restored.prepare_import(tmp_path)["bands"]] == ["CALTAB_M"]
    old["tables"] = []
    service.path.write_text(json.dumps(dataset))
    assert [band.label for band in restored.load()] == ["CALTAB_M"]
    def updated_m(url, **kwargs):
        assert url in URLS
        return Response(b"1 10\n2 20\n")

    restored.get = updated_m
    refreshed, = restored.refresh()
    assert refreshed.label == "CALTAB_M" and refreshed.generation != table.generation
    assert refreshed.coefficient(50002, True) == 20
    assert "CALTAB_X" not in service.path.read_text()
    service.path.write_text(json.dumps(dict(dataset, bands=[old])))
    assert restored.load() == ()
