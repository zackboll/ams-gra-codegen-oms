#!/usr/bin/env python3
"""Fail-closed verification of the CPP-OMS-014R2 raw-wire admission evidence."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

import admission_probe as probe
import qualification_broker as broker

HISTORY = probe.ROOT / 'docs/evidence/cpp-oms-014/admission-responses.json'
HISTORY_SHA256 = '9ff3fd05f1e410eca2e07ed68c3e27c722f1763c2ab7babf60626ac01a80fdca'
COUNTS = {'A-valid-hex': 31, 'B-invalid-hex': 46, 'C-whitespace': 26,
          'D-temporal-time': 118, 'D-temporal-dateTime': 179, 'E-websocket-close': 8}
ACCEPTED_AND_DELIVERED = 'ACCEPTED_AND_DELIVERED'
BROKER_REJECTED = 'BROKER_REJECTED'
CLIENT_DECODER_REJECTED = 'CLIENT_DECODER_REJECTED'


def rejection(element, label):
    """Reviewed schema restriction and member for each invalid frozen command.

    Temporal lexical validation precedes the derived Z-only pattern. The
    selected pattern cases are valid primitives without the required Z. The
    lone surrogate is rejected by the JSON parser before a schema path exists.
    """
    if element == 'FileMetadata':
        path = 'FileMetadata.MessageData.SHA_2_Hash'
        if label == 'json-array':
            return 'OccurrenceMismatch', path, None
        if label.startswith('json-'):
            return 'TypeMismatch', path, None
        facet = 'length' if label in ('31-octets', '33-octets', '0-octets', 'only-xml-whitespace') else 'lexicalRepresentation'
    elif element == 'SleetBlobNotice':
        member = label.split()[0]
        if member == 'Ranges':
            member, facet = 'Ranges[1]', 'maxLength'
        elif ' odd ' in label:
            facet = 'lexicalRepresentation'
        elif member in ('Exact', 'Zero'):
            facet = 'length'
        else:
            octets = int(re.search(r': (\d+) octets ', label)[1])
            facet = 'minLength' if octets < {'Ranged': 2, 'Middle': 4}[member] else 'maxLength'
        path = f'{element}.{member}'
    elif element == 'DLZ':
        path = 'DLZ.MessageData.DLZ_Data.TimeOfIntercept'
        facet = 'pattern' if json.loads(label.split('=', 1)[1]) in {
            '12:34:56', '12:34:56+00:00', '12:34:56-00:00', '12:34:56+05:30',
        } else 'lexicalRepresentation'
    elif element == 'DateNotice':
        member, value = label.removeprefix('lexical ').split('=', 1)
        path = f'DateNotice.{member}'
        if any(0xD800 <= ord(char) <= 0xDFFF for char in json.loads(value)):
            return 'invalid JSON payload', None, None
        facet = 'pattern' if member == 'Named' and json.loads(value) in {
            '2026-09-20T12:34:56' + suffix for suffix in ('', '+00:00', '-00:00', '+05:00', '-13:30', '+14:00')
        } else 'lexicalRepresentation'
    else:
        raise ValueError(f'no rejection expectation for {element}')
    return 'FacetViolation', path, facet


def valid_error(response, element, label):
    category, path, facet = rejection(element, label)
    if path is None:
        return response.startswith('-ERR Invalid-Message invalid JSON payload: unexpected end of hex escape ')
    prefix = f'-ERR Invalid-Message schema validation failed: {category} {{ path: {json.dumps(path)}, '
    if facet is not None:
        prefix += f'facet: {json.dumps(facet)}, detail: '
    return response.startswith(prefix) and response.endswith(' }')


def recovery_commands():
    def pub(topic, element, document):
        return f'PUB {topic} ' + json.dumps({element: document})

    result = {'DateNotice': pub('datetime.loop', 'DateNotice', probe.datetime_cases()[0]),
              'SleetBlobNotice': pub('sleet-blob-topic', 'SleetBlobNotice', probe.facet_cases()[0])}
    for release in ('25', '26'):
        sentinel = probe.replaced(probe.file_metadata_cases(release)[0], ['MessageData', 'FileName'], 'sentinel.txt')
        version = f'002.{release[1]}.0'
        result[version, 'FileMetadata'] = pub('file.metadata', 'FileMetadata', sentinel)
        result[version, 'DLZ'] = pub('task098-dlz', 'DLZ', probe.dlz_cases(release)[0])
    return result


def verify(report, selection):
    """Return all mismatches; no status or count reported by a runner is trusted."""
    if selection not in ('baseline', broker.CORRECTED):
        raise ValueError('no CPP-OMS-014R2 acceptance contract for this broker')
    if broker.digest(HISTORY) != HISTORY_SHA256:
        raise ValueError('changed historical admission manifest')
    history = json.loads(HISTORY.read_text())['rows']
    if Counter(row['group'] for row in history) != COUNTS:
        raise ValueError('incomplete historical manifest')
    rows = report['rows']
    errors = []
    if len(rows) != len(history):
        errors.append(f'expected {len(history)} evidence rows, found {len(rows)}')
    if report.get('task') != 'CPP-OMS-014R2':
        errors.append('wrong evidence task')
    identity = report['broker']
    keys = ('repository', 'revision', 'tree', 'lock_sha256')
    if identity.get('selection') != selection or tuple(identity.get(k) for k in keys) != broker.PINS[selection]:
        errors.append('incorrect broker identity')
    if f'release: {broker.RUST}' not in identity.get('compiler', '').splitlines():
        errors.append('incorrect broker compiler')
    try:
        broker.verify_executable(identity, Path(identity['executable']))
    except (OSError, ValueError, KeyError) as error:
        errors.append(str(error))
    schemas = {release: dict(message_definitions=hashes[0], security_markings=hashes[1])
               for release, hashes in probe.PINS.items()}
    if report.get('schemas') != schemas:
        errors.append('incorrect UCI schema fingerprints')

    markers = recovery_commands()
    for want, row in zip(history, rows):
        group, label, schema = (want[k] for k in ('group', 'label', 'schema'))
        context = f'{schema} {label}'
        if any(row.get(k) != want[k] for k in ('group', 'label', 'schema')):
            errors.append(f'{context}: missing or wrong case identity')
            continue
        if group == 'E-websocket-close':
            payload = want['candidate']['sent_close_payload_hex']
            reciprocal = selection == broker.CORRECTED
            expected_events = ([dict(opcode=8, payload_hex=payload)] if reciprocal else []) + [dict(end='tcp-eof')]
            if (row.get('events') != expected_events or row.get('sent_close_payload_hex') != payload
                    or row.get('stream_end') != 'tcp-eof' or row.get('reciprocal_close_frames') != int(reciprocal)
                    or row.get('reciprocal_payload_echoed') is not reciprocal):
                errors.append(f'{context}: incorrect Close frame/payload/EOF')
            if label.endswith('active-subscription') and (
                    row.get('witness_message_byte_exact') is not True
                    or any(row.get(k) != '+OK' for k in ('publish_after_close', 'same_sid_resubscribe',
                                                         'same_sid_unsubscribe', 'witness_unsubscribe'))):
                errors.append(f'{context}: missing post-Close routing/cleanup')
            continue

        element = want['element']
        command = row.get('command', '')
        if (hashlib.sha256(command.encode()).hexdigest() != want['command_sha256']
                or any(row.get(k) != want[k] for k in ('element', 'expected', 'expectation_source'))):
            errors.append(f'{context}: wrong publication command identity')
            continue
        response = row.get('response', '')
        if selection == 'baseline':
            accepted = want['baseline']['response'] == '+OK'
            correct = response == want['baseline']['response']
        else:
            accepted = want['expected'] == 'ACCEPT'
            correct = response == '+OK' if accepted else valid_error(response, element, label)
        if not correct or row.get('observed') != ('ACCEPT' if accepted else 'REJECT'):
            errors.append(f'{context}: wrong verdict/category/path: {response!r}')
        expected_msgs = ['MSG probe-1 ' + command.split(' ', 2)[2]] if accepted else []
        if (row.get('observer_deliveries') != expected_msgs or row.get('observer_messages') != len(expected_msgs)
                or row.get('observer_byte_exact') is not accepted):
            errors.append(f'{context}: wrong byte-exact observer delivery')
        marker = markers.get(element) or markers[schema, element]
        recovery = dict(command=marker, response='+OK', delivery='MSG probe-1 ' + marker.split(' ', 2)[2])
        if row.get('recovery') != recovery or row.get('recovered_on_original_subscription') is not True:
            errors.append(f'{context}: missing valid recovery on the original subscription')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('selection', choices=('baseline', broker.CORRECTED))
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    errors = verify(json.loads(args.evidence.read_text()), args.selection)
    if errors:
        parser.exit(1, '\n'.join(errors) + '\n')
    print(f'{args.selection}: 400 admission and 8 Close expectations verified')


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    main()