#!/usr/bin/env python3
"""CPP-OMS-014R2 (test-only): the Sleet identity an Ada Task106-115 harness requires.

The original pin is the unchanged default: with no AMS_GRA_QUALIFICATION_BROKER*
variable in the environment this returns exactly the caller's original
(revision, tree) and imports nothing else. Only a complete, exact request for the
reviewed corrected-53393423 profile changes it; that request is verified by
scripts/qualification_broker.py against the clean checkout, the lockfile and the
installed build receipt (verify_installed). A partial or different request fails
closed. A harness's own revision, tree and clean-checkout assertions then apply to
the returned identity unchanged.
"""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def requested(environ=os.environ):
    return any(key.startswith('AMS_GRA_QUALIFICATION_BROKER') for key in environ)


def sleet(original_revision, original_tree, checkout=None, environ=os.environ):
    """(revision, tree) the harness must assert for its Sleet checkout."""
    if not requested(environ):
        return original_revision, original_tree
    sys.path.insert(0, str(ROOT / 'scripts'))
    import qualification_broker
    selection, _, revision, tree = qualification_broker.selected(environ)
    if selection != qualification_broker.CORRECTED:
        raise ValueError('Ada Task106-115 harnesses accept only the original pin or corrected-53393423')
    if checkout is not None:
        qualification_broker.verify_installed(selection, Path(checkout).resolve() / 'target/release/sleet')
    return revision, tree


def pins(original, checkout=None, environ=os.environ):
    """Copy of a harness PINS dict with only its 'sleet' revision selected."""
    selected = dict(original)
    selected['sleet'] = sleet(original['sleet'], None, checkout, environ)[0]
    return selected