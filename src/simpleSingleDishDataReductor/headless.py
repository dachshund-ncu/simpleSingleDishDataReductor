"""Run a transient reduction without importing Qt. Use the auto command for experimental automation."""

import argparse
import logging
import json
import signal
import sys
from pathlib import Path
from threading import Event, current_thread, main_thread

from .data.mode import MODES, record
from .data.programmatic import PolarizationPlan, load_session
from .data.review import BaselineSettings, FinalProposal, ScanProposal
from .data.session import DEFAULT_BBCS, DEFAULT_EDGE_FRACTION, validate_edge_fraction
from .data.workspace import Workspace



def mode_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--onoff", dest="mode", action="store_const", const="on-off")
    group.add_argument("--mode", choices=MODES)
    parser.set_defaults(mode="auto")


def parse_edge_fraction(value):
    fraction = float(value)
    try:
        validate_edge_fraction(fraction)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return fraction


def add_edge_option(parser):
    parser.add_argument("--edge-fraction", type=parse_edge_fraction, default=DEFAULT_EDGE_FRACTION,
                        help="fraction excluded per side from every baseline fit (default: 0.01; minimum one channel)")


def add_overwrite_option(parser):
    parser.add_argument("--force-overwrite", action="store_true", help="atomically replace existing FITS destinations")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "prepare-astronomy":
        return prepare_astronomy_main(args[1:])
    if args and args[0] == "auto":
        return automatic_main(args[1:])
    if args and args[0] == "models":
        return models_main(args[1:])
    return manual_main(args)


def prepare_astronomy_main(argv):
    parser = argparse.ArgumentParser(
        description="Cache IERS B and JPL DE430 for the RT32 observation reader."
    )
    parser.parse_args(argv)

    from astropy.coordinates import solar_system_ephemeris
    from astropy.utils import data, iers

    try:
        # barycorrpy opens IERS B by URL. Astropy resolves the same DE430
        # kernel as the reader when it calculates barycentric velocities.
        path = data.download_file(iers.IERS_B_URL, cache=True)
        iers.IERS_B.open(path)
        with solar_system_ephemeris.set("de430"):
            pass
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not prepare astronomy data: {exc}\n")
    print("IERS B and JPL DE430 are available in the Astropy cache.")
    return 0


def manual_main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.epilog = "Other commands: auto, models, prepare-astronomy. Use COMMAND --help for details."
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    mode_options(parser)
    parser.add_argument("--bbcs", nargs=2, type=int, default=DEFAULT_BBCS, metavar=("LHC", "RHC"))
    parser.add_argument("--max-tsys-k", type=float, help="override each raw scan limit in K (0 restores automatic)")
    parser.add_argument("--accept", nargs="+", type=int, required=True, metavar="PAIR",
                        help="one-based pair numbers to accept in both polarizations")
    parser.add_argument("--baseline", nargs=2, type=int, action="append", required=True,
                        metavar=("FIRST", "LAST"), help="one-based inclusive continuum channels, repeatable")
    parser.add_argument("--order", type=int, default=1)
    parser.add_argument("--factors", nargs=2, type=float, metavar=("LHC", "RHC"),
                        help="manual Jy/K factors, omit for K")
    parser.add_argument("--allow-grid-mismatch", action="store_true", help="allow index-wise Stokes pairing")
    add_overwrite_option(parser)
    add_edge_option(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    log = logging.getLogger(__name__)
    workspace = Workspace(args.output.absolute().parent, calibrate=False)
    (entry,), _ = workspace.add([args.archive], on_off=MODES[args.mode], bbcs=tuple(args.bbcs))
    try:
        session = load_session(entry.archive, entry.on_off, False, entry.bbcs)
        count = len(session.obs.mergedScans)
        log.info("Observing mode %s", json.dumps(record(session)))
        accepted = set(args.accept)
        if min(accepted) < 1 or max(accepted) > count:
            raise ValueError(f"Accepted pairs must be within 1–{count}.")
        baseline = BaselineSettings(args.order, tuple(map(tuple, args.baseline)), args.edge_fraction)
        scans = tuple(
            ScanProposal(True, baseline) if pair in accepted else ScanProposal(False, reason="Excluded by input")
            for pair in range(1, count + 1)
        )
        plans = tuple(PolarizationPlan(scans, FinalProposal(coefficient=factor), args.max_tsys_k)
                      for factor in (args.factors or (None, None)))

        # Reuse the observation already opened to validate the input pair numbers.
        output = workspace.reduce(entry, plans, destination=args.output,
                                  allow_grid_mismatch=args.allow_grid_mismatch,
                                  force_overwrite=args.force_overwrite,
                                  loader=lambda *_: session)
    except Exception as exc:
        log.error("%s: %s", entry.filename, exc)
        return 1
    for warning in entry.completion_warnings:
        log.warning("%s", warning)
    log.info("Accepted %d of %d pairs per polarization. Wrote %s", len(accepted), count, output)
    return 0


def automatic_main(argv):
    from .data.automation import DecisionConfig
    from .data.batch import AutomationOptions, run_batch

    defaults = DecisionConfig()
    parser = argparse.ArgumentParser(
        prog=f"{Path(sys.argv[0]).name} auto", description="Experimental automated reduction of one or more observations."
    )
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--output-dir", type=Path, required=True)
    mode_options(parser)
    parser.add_argument("--archive-mode", nargs=2, action="append", default=[], metavar=("PATH", "MODE"),
                        help="override --mode for a listed archive (repeatable)")
    parser.add_argument("--bbcs", nargs=2, type=int, choices=range(1, 5), default=DEFAULT_BBCS,
                        metavar=("LHC", "RHC"))
    parser.add_argument("--batch-size", type=int, default=32, help="spectra per inference batch")
    parser.add_argument("--max-tsys-k", type=float, help="override each raw scan limit in K (0 restores automatic)")
    parser.add_argument("--min-span-k", type=float, default=defaults.min_span_k)
    parser.add_argument("--min-continuum-fraction", type=float, default=defaults.min_continuum_fraction)
    parser.add_argument("--min-continuum-span", type=float, default=defaults.min_continuum_span)
    parser.add_argument("--scan-order", type=int, default=defaults.scan_order)
    parser.add_argument("--final-order", type=int, default=defaults.final_order)
    parser.add_argument("--no-rfi-repair", action="store_true")
    parser.add_argument("--calibration", choices=("none", "table", "endpoint"), default="none",
                        help="use K, local tables with coverage required, or local tables with endpoint fallback")
    parser.add_argument("--allow-grid-mismatch", action="store_true", help="allow index-wise Stokes pairing")
    add_overwrite_option(parser)
    add_edge_option(parser)
    args = parser.parse_args(argv)
    try:
        policy = DecisionConfig(
            max_tsys_k=args.max_tsys_k, min_span_k=args.min_span_k,
            min_continuum_fraction=args.min_continuum_fraction, min_continuum_span=args.min_continuum_span,
            edge_fraction=args.edge_fraction, scan_order=args.scan_order, final_order=args.final_order, repair_rfi=not args.no_rfi_repair,
            use_calibration_tables=args.calibration != "none", use_nearest_calibration=args.calibration == "endpoint",
        )
        options = AutomationOptions(tuple(args.bbcs), args.batch_size, policy,
                                    args.allow_grid_mismatch, force_overwrite=args.force_overwrite)
        args.output_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    workspace = Workspace(args.output_dir)
    entries, duplicates = workspace.add(args.archives, on_off=MODES[args.mode], bbcs=options.bbcs)
    by_path = {entry.archive: entry for entry in entries}
    for path, mode in args.archive_mode:
        entry = by_path.get(Path(path).resolve())
        if entry is None or mode not in MODES or entry.mode_override:
            parser.error("Use --archive-mode once per input with auto, frequency-switch or on-off.")
        entry.on_off, entry.mode_override = MODES[mode], True
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    log = logging.getLogger(__name__)
    log.warning("Automated reduction is experimental.")
    for archive in duplicates:
        log.warning("Duplicate input skipped: %s", archive)

    def report(update):
        level = logging.ERROR if update.outcome == "failed" else logging.INFO
        log.log(level, "[%d/%d, %d%%] %s: %s", update.number, update.total,
                update.percent, update.entry.filename, update.message)
        if update.outcome and update.mode_info:
            log.info("%s observing mode %s", update.entry.filename, json.dumps(update.mode_info))
        if update.outcome == "completed":
            for warning in update.entry.completion_warnings:
                log.warning("%s: %s", update.entry.filename, warning)
            workspace.remove(update.entry)

    cancelled = Event()
    previous = None
    if current_thread() is main_thread():
        previous = signal.signal(signal.SIGINT, lambda *_: cancelled.set())
    try:
        result = run_batch(workspace, options, cancelled=cancelled, report=report)
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)
    log.info("Completed %d, failed %d%s", result.completed, result.failed,
             ", cancelled" if result.cancelled else "")
    if result.cancelled:
        return 130
    if result.failed:
        return 3 if result.completed else 1
    return 0


def models_main(argv):
    from .ml.bundles import BundleManager

    parser = argparse.ArgumentParser(
        prog=f"{Path(sys.argv[0]).name} models", description="Manage local spectral segmentation model bundles."
    )
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("status", help="show the active and previous model bundles")
    install = commands.add_parser("install", help="validate and activate a local model bundle")
    install.add_argument("source", type=Path, help="directory or ZIP with bundle files at the root")
    commands.add_parser("rollback", help="reactivate the previous bundle")
    commands.add_parser("restore-factory", help="activate the bundled factory models")
    args = parser.parse_args(argv)
    manager = BundleManager()
    try:
        if args.action == "install":
            manager.install(args.source)
        elif args.action == "rollback":
            manager.rollback()
        elif args.action == "restore-factory":
            manager.restore_factory()
        status = manager.status()
    except (OSError, ValueError) as exc:
        print(f"Model bundles · {exc}", file=sys.stderr)
        return 1
    print({"factory": "Factory model bundle", "local": "User-installed model bundle",
           "remote": "Remote model bundle"}[status.source])
    print(status.active.describe())
    if status.previous is not None:
        print(f"Previous bundle · {status.previous.version} · SHA-256 {status.previous.manifest_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
