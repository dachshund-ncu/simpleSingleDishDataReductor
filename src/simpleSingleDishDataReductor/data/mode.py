"""SSDDR request adapters and presentation. SALSA owns detection and resolution."""

from copy import copy
from dataclasses import asdict, replace

from ncu_salsa_rt4.observing_mode import ModeOrigin, ModeRequest, detect_observing_mode, resolve_observing_mode
from ncu_salsa_rt4.scientific_contracts import RawMode

MODES = {"auto": None, "frequency-switch": False, "on-off": True}
LABELS = {None: "Auto", False: "FS", True: "ON/OFF"}


def resolve(request, detection):
    if request is not None and type(request) is not bool:
        raise ValueError("Select Auto, FS or ON/OFF.")
    mode = ModeRequest.AUTO if request is None else ModeRequest.ON_OFF if request else ModeRequest.FREQUENCY_SWITCH
    return resolve_observing_mode(mode, detection)


def select_geometry(original, request, detection, prepare):
    prepared = None
    if detection is None:
        prepared = prepare(original)
        detection = detect_observing_mode(prepared)
    choice = resolve(request, detection)
    on_off = choice.effective == RawMode.ON_OFF
    raw = original
    if on_off != original.isOnOff:
        # Only the public reduction settings differ. Borrow the protected pre-folding rows.
        raw = copy(original)
        raw.isOnOff = on_off
        raw.scans = [copy(scan) for scan in original.scans]
        for scan in raw.scans:
            scan.isOnOff = on_off
        if getattr(original, "reduction_provenance", None) is not None:
            raw.reduction_provenance = replace(original.reduction_provenance, requested_mode=choice.effective)
        prepared = prepare(raw)
    if prepared is None:
        prepared = prepare(raw)
    return raw, prepared, detection, choice


def record(session):
    choice = session.mode_choice
    origin = {ModeOrigin.AUTOMATIC: "Auto", ModeOrigin.MANUAL: "Manual",
              ModeOrigin.FALLBACK: "Auto fallback · indeterminate"}[choice.origin]
    label = f"{LABELS[session.isOnOff]} · {origin}"
    if choice.conflict:
        label += " · detector conflict"
    return dict(asdict(choice), label=label, detection=asdict(session.detection))


def details(info):
    return "\n".join([f"Requested {info['requested']} · suggested {info['suggestion']}",
                      f"{info['label']} · {info['reason']}",
                      *(f"BBC {slot['slot']} · {slot['usable_pairs']} usable pairs · {slot['reason']} "
                        f"· shift {slot['displacement']} · opposite {slot['opposite_score']} · positive {slot['positive_score']}"
                        for slot in info['detection']['slots'])])
