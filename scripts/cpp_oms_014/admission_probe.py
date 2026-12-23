#!/usr/bin/env python3
"""CPP-OMS-014 raw OWP broker admission probe (test-only, standard library only).

An independent raw WebSocket/OWP peer publishes unchanged repository fixtures and
frozen lexical corpora to one explicitly identified Sleet broker and records the
exact OWP responses and observer deliveries. No generated client, runtime or
sleet-client code is involved, and no expectation is taken from either broker.

This is a limited lexical-profile campaign. It does not establish general XML
Schema conformance of any broker.
"""
import argparse
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualification_broker  # noqa: E402

FIXTURES = ROOT / 'tests/fixtures'
PINS = {
    '25': ('ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27',
           '4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b'),
    '26': ('af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b',
           'ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88'),
}
PUBLISHER, OBSERVER = 'cpp-oms-014-publisher', 'cpp-oms-014-observer'
WAIT = 5


class Closed(Exception):
    """TCP EOF or reset; carries how the stream ended."""


class Peer:
    """Minimal RFC 6455 client: masked client frames, no extensions."""

    def __init__(self, port):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=WAIT)
        key = base64.b64encode(os.urandom(16))
        self.sock.sendall(b'GET / HTTP/1.1\r\nHost: 127.0.0.1:' + str(port).encode() +
                          b'\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ' + key +
                          b'\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: owp\r\n\r\n')
        self.buffer = b''
        while b'\r\n\r\n' not in self.buffer:
            self._fill()
        header, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
        lines = header.decode().split('\r\n')
        fields = {name.strip().lower(): value.strip() for name, value in (line.split(':', 1) for line in lines[1:])}
        accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest()).decode()
        if not lines[0].startswith('HTTP/1.1 101') or fields.get('sec-websocket-accept') != accept \
                or fields.get('sec-websocket-protocol') != 'owp':
            raise RuntimeError('unexpected WebSocket upgrade: ' + header.decode())

    def _fill(self):
        try:
            data = self.sock.recv(65536)
        except ConnectionResetError as error:
            raise Closed('tcp-reset') from error
        if not data:
            raise Closed('tcp-eof')
        self.buffer += data

    def _exact(self, count):
        while len(self.buffer) < count:
            self._fill()
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data

    def send(self, opcode, payload=b''):
        key = os.urandom(4)
        size = len(payload)
        if size < 126:
            header = bytes([0x80 | opcode, 0x80 | size])
        elif size < 65536:
            header = bytes([0x80 | opcode, 0x80 | 126]) + struct.pack('!H', size)
        else:
            header = bytes([0x80 | opcode, 0x80 | 127]) + struct.pack('!Q', size)
        self.sock.sendall(header + key + bytes(value ^ key[index % 4] for index, value in enumerate(payload)))

    def frame(self, timeout=WAIT):
        """One unfragmented server frame as (opcode, payload); Pings are answered."""
        self.sock.settimeout(timeout)
        while True:
            first, second = self._exact(2)
            if not first & 0x80 or first & 0x70 or second & 0x80:
                raise RuntimeError('unexpected fragmented, reserved or masked server frame')
            size = second & 0x7F
            if size in (126, 127):
                size = int.from_bytes(self._exact(2 if size == 126 else 8), 'big')
            payload = self._exact(size)
            if first & 0x0F == 9:
                self.send(10, payload)
                continue
            return first & 0x0F, payload

    def text(self, timeout=WAIT):
        opcode, payload = self.frame(timeout)
        if opcode != 1:
            raise RuntimeError(f'expected text frame, got opcode {opcode}')
        return payload.decode()

    def command(self, text):
        self.send(1, text.encode())
        return self.text()

    def close(self):
        self.sock.close()


def connect(port, schema, service):
    peer = Peer(port)
    response = peer.command('INIT ' + json.dumps(dict(versions=['1.0'], schema=schema, service_id=service, verbose=True)))
    if response != '+OK':
        raise RuntimeError('INIT rejected: ' + response)
    info = peer.text()
    if not info.startswith('INFO ') or json.loads(info[5:])['version'] != '1.0':
        raise RuntimeError('unexpected INFO: ' + info)
    return peer


class Broker:
    def __init__(self, binary, directory, schema, version, topics):
        directory.mkdir(parents=True)
        services = directory / 'services.d'
        services.mkdir()
        allowed = ', '.join(json.dumps(topic) for topic in topics)
        for index, service in enumerate((PUBLISHER, OBSERVER)):
            (services / f'{service}.toml').write_text(
                f'service_id = "{service}"\nservice_uuid = "550e8400-e29b-41d4-a716-44665544014{index}"\n'
                f'allowed_topics = [{allowed}]\n')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            self.port = listener.getsockname()[1]
        config = directory / 'server.toml'
        config.write_text(f'bind_addr = "127.0.0.1:{self.port}"\nserver_id = "cpp-oms-014"\n'
                          f'system_label = "CPP-OMS-014 admission probe"\nschema_path = "{schema}"\n'
                          f'schema_version = "{version}"\nservices_dir = "{services}"\n'
                          'system_uuid = "550e8400-e29b-41d4-a716-446655440000"\n')
        self.version = version
        self.log = directory / 'sleet.log'
        self.stream = self.log.open('wb')
        self.process = subprocess.Popen([str(binary), str(config)], stdout=self.stream, stderr=subprocess.STDOUT,
                                        env=dict(os.environ, RUST_LOG='sleet=debug', NO_COLOR='1'))

    def __enter__(self):
        deadline = time.monotonic() + 60
        while True:
            if self.process.poll() is not None:
                raise RuntimeError('Sleet exited before admission: ' + self.log.read_text())
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=0.2).close()
                return self
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError('Sleet readiness not observed') from None
                time.sleep(0.05)

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.stream.close()


def unescape(field):
    """The shared frozen-corpus escape vocabulary (same as scripts/task098/cases.py)."""
    if field == '<empty>':
        return ''
    out, index = [], 0
    while index < len(field):
        character = field[index]
        index += 1
        if character != '\\':
            out.append(character)
            continue
        code = field[index]
        index += 1
        if code in 'stnr\\':
            out.append({'s': ' ', 't': '\t', 'n': '\n', 'r': '\r', '\\': '\\'}[code])
        elif code == 'u' and field[index] == '{':
            end = field.index('}', index)
            out.append(chr(int(field[index + 1:end], 16)))
            index = end + 1
        else:
            raise RuntimeError(f'unknown corpus escape in {field!r}')
    return ''.join(out)


def corpus(name):
    """[(value, 'ACCEPT'|'REJECT')] from an unchanged frozen OMS lexical corpus."""
    cases = []
    for line in (FIXTURES / 'temporal' / name).read_text().splitlines():
        line = line.rstrip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('VALID '):
            cases.append((unescape(line[6:].split(' => ')[0]), 'ACCEPT'))
        elif line == 'INVALID':
            cases.append(('', 'REJECT'))
        elif line.startswith('INVALID '):
            cases.append((unescape(line[8:]), 'REJECT'))
        else:
            raise RuntimeError(f'malformed corpus line {line!r}')
    return cases


def replaced(document, path, value):
    result = copy.deepcopy(document)
    target = result
    for key in path[:-1]:
        target = target[key]
    if value is ...:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return result


def campaign(port, schema, element, topic, sentinel, cases):
    """Publish every case, then a distinct valid sentinel on the SAME observer subscription.

    Anything the observer receives before the sentinel is the case's delivery, so a
    rejected publication is positively shown to produce no MSG and the original
    subscription is shown to recover, without relying on a timeout.
    """
    rows = []
    observer = connect(port, schema, OBSERVER)
    publisher = connect(port, schema, PUBLISHER)
    try:
        if observer.command(f'SUB probe-1 {element} {topic}') != '+OK':
            raise RuntimeError('observer SUB rejected')
        marker = 'PUB ' + topic + ' ' + json.dumps({element: sentinel})
        for group, label, expected, source, document in cases:
            command = 'PUB ' + topic + ' ' + (document if isinstance(document, str) else json.dumps({element: document}))
            response = publisher.command(command)
            recovery_response = publisher.command(marker)
            if recovery_response != '+OK':
                raise RuntimeError('valid sentinel rejected after ' + label)
            deliveries = []
            while True:
                message = observer.text()
                if message == 'MSG probe-1 ' + marker.split(' ', 2)[2]:
                    break
                deliveries.append(message)
            observed = 'ACCEPT' if response == '+OK' else 'REJECT'
            if (observed == 'ACCEPT') != (len(deliveries) == 1) or len(deliveries) > 1:
                raise RuntimeError(f'{label}: response {response!r} inconsistent with {len(deliveries)} deliveries')
            rows.append(dict(group=group, label=label, schema=schema, element=element, expected=expected,
                             expectation_source=source, command=command, response=response, observed=observed,
                             observer_messages=len(deliveries),
                             observer_byte_exact=bool(deliveries) and deliveries[0] == 'MSG probe-1 ' + command.split(' ', 2)[2],
                             observer_deliveries=deliveries,
                             recovery=dict(command=marker, response=recovery_response, delivery=message),
                             recovered_on_original_subscription=True))
        if observer.command('UNSUB probe-1') != '+OK':
            raise RuntimeError('observer UNSUB rejected')
        if publisher.command(marker) != '+OK':
            raise RuntimeError('post-UNSUB sentinel rejected')
        observer.send(9, b'cpp-oms-014')
        opcode, payload = observer.frame()
        if (opcode, payload) != (10, b'cpp-oms-014'):
            raise RuntimeError('MSG or unexpected frame after acknowledged UNSUB')
    finally:
        observer.close()
        publisher.close()
    return rows


HASH = ['MessageData', 'SHA_2_Hash']
SPEC = 'XML Schema Part 2 hexBinary (whiteSpace=collapse; length facets in octets)'


def file_metadata_cases(release):
    base = json.loads((FIXTURES / f'rust-oms-010/uci{release}-hash.json').read_text())
    absent = json.loads((FIXTURES / f'rust-oms-010/uci{release}-normal.json').read_text())
    value = base['MessageData']['SHA_2_Hash']
    assert len(bytes.fromhex(value)) == 32 and value == value.upper() and 'SHA_2_Hash' not in absent['MessageData']
    fixture = f'tests/fixtures/rust-oms-010/uci{release}-'
    cases = [
        ('A-valid-hex', '32-octets-uppercase-authentic-fixture', 'ACCEPT', fixture + 'hash.json (unchanged)', base),
        ('A-valid-hex', 'optional-hash-absent-authentic-fixture', 'ACCEPT', fixture + 'normal.json (unchanged)', absent),
        ('A-valid-hex', 'second-authentic-fixture', 'ACCEPT', fixture + 'second.json (unchanged)',
         json.loads((FIXTURES / f'rust-oms-010/uci{release}-second.json').read_text())),
    ]
    for group, label, expected, text in [
        ('A-valid-hex', '32-octets-lowercase', 'ACCEPT', value.lower()),
        ('A-valid-hex', '32-octets-mixed-case', 'ACCEPT', value[:32].lower() + value[32:]),
        ('A-valid-hex', '32-octets-all-FF', 'ACCEPT', 'FF' * 32),
        ('B-invalid-hex', '31-octets', 'REJECT', value[:62]),
        ('B-invalid-hex', '33-octets', 'REJECT', value + '20'),
        ('B-invalid-hex', '0-octets', 'REJECT', ''),
        ('B-invalid-hex', 'odd-63-digits', 'REJECT', value[:63]),
        ('B-invalid-hex', 'odd-65-digits', 'REJECT', value + 'A'),
        ('B-invalid-hex', 'non-hex-G', 'REJECT', 'G' + value[1:]),
        ('B-invalid-hex', 'non-hex-0x-prefix', 'REJECT', '0x' + value[2:]),
        ('B-invalid-hex', 'non-hex-fullwidth-digit', 'REJECT', '\uff10' + value[1:]),
        ('B-invalid-hex', 'json-null', 'REJECT', None),
        ('B-invalid-hex', 'json-number', 'REJECT', 0),
        ('B-invalid-hex', 'json-true', 'REJECT', True),
        ('B-invalid-hex', 'json-array', 'REJECT', [value]),
        ('B-invalid-hex', 'json-object', 'REJECT', {'value': value}),
        ('C-whitespace', 'leading-space', 'ACCEPT', ' ' + value),
        ('C-whitespace', 'trailing-space', 'ACCEPT', value + ' '),
        ('C-whitespace', 'leading-and-trailing-tab-cr-lf-space', 'ACCEPT', '\t\r\n ' + value + ' \n\r\t'),
        ('C-whitespace', 'internal-space', 'REJECT', value[:32] + ' ' + value[32:]),
        ('C-whitespace', 'internal-tab', 'REJECT', value[:32] + '\t' + value[32:]),
        ('C-whitespace', 'internal-space-between-nibbles', 'REJECT', value[:31] + ' ' + value[31:]),
        ('C-whitespace', 'only-xml-whitespace', 'REJECT', ' \t\r\n'),
        ('C-whitespace', 'leading-nbsp-u00a0', 'REJECT', '\u00a0' + value),
        ('C-whitespace', 'trailing-em-space-u2003', 'REJECT', value + '\u2003'),
        ('C-whitespace', 'leading-vertical-tab-u000b', 'REJECT', '\u000b' + value),
        ('C-whitespace', 'trailing-form-feed-u000c', 'REJECT', value + '\u000c'),
        ('C-whitespace', 'leading-bom-ufeff', 'REJECT', '\ufeff' + value),
    ]:
        cases.append((group, label, expected, SPEC, replaced(base, HASH, text)))
    # The recovery sentinel must be admissible on BOTH brokers, so it is the
    # unchanged hash-absent fixture: the baseline rejects every 32-octet hash.
    return absent, cases


def dlz_cases(release):
    full = json.loads((FIXTURES / f'task101/uci{release}-full-dlz.json').read_text())
    data = ['MessageData', 'DLZ_Data']
    assert full['MessageData']['DLZ_Data']['TimeToRelease'] == '24:00:00.000Z'
    assert full['MessageData']['DLZ_Data']['TimeOfActivation'] == '23:59:60Z'
    neutral = replaced(replaced(full, data + ['TimeToRelease'], '12:00:00Z'), data + ['TimeOfActivation'], '12:00:01Z')
    fixture = f'tests/fixtures/task101/uci{release}-full-dlz.json'
    cases = [
        ('D-temporal-time', 'authentic-full-dlz-fixture-unchanged', 'ACCEPT', fixture + ' (unchanged)', full),
        ('D-temporal-time', 'isolated-24:00:00.000Z-TimeToRelease', 'ACCEPT', fixture,
         replaced(neutral, data + ['TimeToRelease'], '24:00:00.000Z')),
        ('D-temporal-time', 'isolated-23:59:60Z-TimeOfActivation', 'ACCEPT', fixture,
         replaced(neutral, data + ['TimeOfActivation'], '23:59:60Z')),
    ]
    for value, expected in corpus('time-zulu.txt'):
        cases.append(('D-temporal-time', 'TimeOfIntercept=' + json.dumps(value), expected,
                      'tests/fixtures/temporal/time-zulu.txt', replaced(neutral, data + ['TimeOfIntercept'], value)))
    return replaced(neutral, data + ['TimeOfIntercept'], '01:02:03Z'), cases


def datetime_cases():
    positive = json.loads((FIXTURES / 'python-datetime/positive.json').read_text())
    plain, zulu = '2024-02-29T00:00:00', '2024-02-29T00:00:00Z'
    neutral = dict(Inherited=plain, Direct=plain, Named=zulu, Values=[zulu], Nested=dict(Value=zulu))
    cases = [('D-temporal-dateTime', 'python-datetime-positive-fixture-unchanged', 'ACCEPT',
              'tests/fixtures/python-datetime/positive.json (unchanged)', positive)]
    for value, expected in corpus('datetime-direct.txt'):
        cases.append(('D-temporal-dateTime', 'Direct=' + json.dumps(value), expected,
                      'tests/fixtures/temporal/datetime-direct.txt', replaced(neutral, ['Direct'], value)))
    for value, expected in corpus('datetime-zulu.txt'):
        cases.append(('D-temporal-dateTime', 'Named=' + json.dumps(value), expected,
                      'tests/fixtures/temporal/datetime-zulu.txt', replaced(neutral, ['Named'], value)))
    lexical = json.loads((FIXTURES / 'python-datetime/lexical.json').read_text())
    for value, _ in lexical['valid']:
        cases.append(('D-temporal-dateTime', 'lexical Direct=' + json.dumps(value), 'ACCEPT',
                      'tests/fixtures/python-datetime/lexical.json', replaced(neutral, ['Direct'], value)))
    for value in lexical['invalid']:
        cases.append(('D-temporal-dateTime', 'lexical Direct=' + json.dumps(value), 'REJECT',
                      'tests/fixtures/python-datetime/lexical.json', replaced(neutral, ['Direct'], value)))
    return replaced(neutral, ['Direct'], '1999-01-01T00:00:00Z'), cases


def facet_cases():
    """Exact/minimum/maximum hexBinary length facets of the unchanged Task 053 fixture."""
    base = dict(Id=1, Ranged='ABCD', Middle='000AEEFF', Zero='', Ranges=['0102', '030405'])
    cases = [('A-valid-hex', 'task053-sample-without-Exact', 'ACCEPT', SPEC, base)]
    for member, facet, octets, expected in [
        ('Exact', 'length=4', 4, 'ACCEPT'), ('Exact', 'length=4', 3, 'REJECT'), ('Exact', 'length=4', 5, 'REJECT'),
        ('Exact', 'length=4', 2, 'REJECT'), ('Exact', 'length=4', 8, 'REJECT'),
        ('Ranged', 'minLength=2,maxLength=6', 1, 'REJECT'), ('Ranged', 'minLength=2,maxLength=6', 2, 'ACCEPT'),
        ('Ranged', 'minLength=2,maxLength=6', 3, 'ACCEPT'), ('Ranged', 'minLength=2,maxLength=6', 4, 'ACCEPT'),
        ('Ranged', 'minLength=2,maxLength=6', 6, 'ACCEPT'), ('Ranged', 'minLength=2,maxLength=6', 7, 'REJECT'),
        ('Middle', 'minLength=4,maxLength=16 (inherited)', 3, 'REJECT'),
        ('Middle', 'minLength=4,maxLength=16 (inherited)', 4, 'ACCEPT'),
        ('Middle', 'minLength=4,maxLength=16 (inherited)', 8, 'ACCEPT'),
        ('Middle', 'minLength=4,maxLength=16 (inherited)', 16, 'ACCEPT'),
        ('Middle', 'minLength=4,maxLength=16 (inherited)', 17, 'REJECT'),
        ('Zero', 'length=0', 0, 'ACCEPT'), ('Zero', 'length=0', 1, 'REJECT'),
    ]:
        group = 'A-valid-hex' if expected == 'ACCEPT' else 'B-invalid-hex'
        for style, text in (('uppercase', 'AB' * octets), ('lowercase', 'ab' * octets)):
            if octets or style == 'uppercase':
                cases.append((group, f'{member} {facet}: {octets} octets {style}', expected, SPEC, replaced(base, [member], text)))
    cases.append(('A-valid-hex', 'Ranges repeated 2,6 octets', 'ACCEPT', SPEC, replaced(base, ['Ranges'], ['0102', 'AB' * 6])))
    cases.append(('B-invalid-hex', 'Ranges repeated second item 7 octets', 'REJECT', SPEC,
                  replaced(base, ['Ranges'], ['0102', 'AB' * 7])))
    cases.append(('B-invalid-hex', 'Ranged odd 5 digits', 'REJECT', SPEC, replaced(base, ['Ranged'], 'ABCDE')))
    cases.append(('C-whitespace', 'Exact 4 octets leading/trailing XML whitespace', 'ACCEPT', SPEC,
                  replaced(base, ['Exact'], ' \tDEADBEEF\r\n')))
    cases.append(('C-whitespace', 'Zero only XML whitespace (collapses to zero octets)', 'ACCEPT', SPEC,
                  replaced(base, ['Zero'], ' \t\r\n')))
    return replaced(base, ['Id'], 999999), cases


def close_case(port, schema, label, payload, subscribe=False):
    """Send one client Close and record every byte-level event until the TCP stream ends."""
    peer = connect(port, schema, PUBLISHER)
    events = []
    try:
        if subscribe and peer.command('SUB closing-1 FileMetadata file.metadata') != '+OK':
            raise RuntimeError('SUB before Close rejected')
        peer.send(8, payload)
        started = time.monotonic()
        while True:
            try:
                opcode, data = peer.frame(timeout=WAIT)
                events.append(dict(opcode=opcode, payload_hex=data.hex()))
            except Closed as end:
                events.append(dict(end=str(end)))
                break
            except socket.timeout:
                events.append(dict(end='timeout-no-eof'))
                break
        elapsed = time.monotonic() - started
    finally:
        peer.close()
    closes = [event for event in events if event.get('opcode') == 8]
    return dict(group='E-websocket-close', label=label, schema=schema, sent_close_payload_hex=payload.hex(),
                events=events, reciprocal_close_frames=len(closes),
                reciprocal_payload_echoed=len(closes) == 1 and closes[0]['payload_hex'] == payload.hex(),
                stream_end=events[-1].get('end'), seconds=round(elapsed, 3))


def close_cases(port, schema, document, log):
    rows = [close_case(port, schema, 'normal-1000', struct.pack('!H', 1000)),
            close_case(port, schema, 'normal-1000-with-reason', struct.pack('!H', 1000) + b'cpp-oms-014 done'),
            close_case(port, schema, 'empty-close-payload', b'')]
    # Active subscription: the closing connection owns a live SID while an
    # independent observer and publisher keep using the broker afterwards.
    observer = connect(port, schema, OBSERVER)
    try:
        if observer.command('SUB witness-1 FileMetadata file.metadata') != '+OK':
            raise RuntimeError('witness SUB rejected')
        row = close_case(port, schema, 'normal-1000-with-active-subscription', struct.pack('!H', 1000), subscribe=True)
        publisher = connect(port, schema, PUBLISHER)
        try:
            command = 'PUB file.metadata ' + json.dumps({'FileMetadata': document})
            row['publish_after_close'] = publisher.command(command)
            row['witness_message_byte_exact'] = observer.text() == 'MSG witness-1 ' + command.split(' ', 2)[2]
            row['same_sid_resubscribe'] = publisher.command('SUB closing-1 FileMetadata file.metadata')
            row['same_sid_unsubscribe'] = publisher.command('UNSUB closing-1')
        finally:
            publisher.close()
        row['witness_unsubscribe'] = observer.command('UNSUB witness-1')
    finally:
        observer.close()
    time.sleep(0.5)
    text = log.read_text(errors='replace')
    row['broker_log_disconnect_lines'] = sum('disconnected' in line for line in text.splitlines())
    row['broker_log_error_or_warn_lines'] = [line for line in text.splitlines() if ' ERROR ' in line or ' WARN ' in line][:20]
    rows.append(row)
    return rows


def run(args):
    out = args.out.resolve()
    if ROOT == out or ROOT in out.parents:
        raise SystemExit('evidence must be written outside the repository')
    identity = qualification_broker.build(args.selection, args.checkout, args.target)
    binary = Path(identity['executable'])
    out.mkdir(parents=True)
    rows = []
    schemas = {}
    for release, root in (('25', args.schema25), ('26', args.schema26)):
        root = root.resolve()
        markings = root.with_name(f'UCI_SecurityMarkings_v2_{release[1]}_0.xsd')
        if (qualification_broker.digest(root), qualification_broker.digest(markings)) != PINS[release]:
            raise SystemExit(f'UCI 2.{release[1]} schema fingerprints do not match the repository pins')
        schemas[release] = dict(message_definitions=PINS[release][0], security_markings=PINS[release][1])
        version = f'002.{release[1]}.0'
        with Broker(binary, out / f'uci{release}', root, version, ['file.metadata', 'task098-dlz']) as broker:
            sentinel, cases = file_metadata_cases(release)
            sentinel = replaced(sentinel, ['MessageData', 'FileName'], 'sentinel.txt')
            rows += campaign(broker.port, version, 'FileMetadata', 'file.metadata', sentinel, cases)
            sentinel_dlz, cases = dlz_cases(release)
            rows += campaign(broker.port, version, 'DLZ', 'task098-dlz', sentinel_dlz, cases)
            rows += close_cases(broker.port, version, sentinel, broker.log)
    blob = FIXTURES / 'service-generate/constrained-binary-sleet.xsd'
    with Broker(binary, out / 'task053-facets', blob, '000.1.0', ['sleet-blob-topic']) as broker:
        sentinel, cases = facet_cases()
        rows += campaign(broker.port, '000.1.0', 'SleetBlobNotice', 'sleet-blob-topic', sentinel, cases)
    with Broker(binary, out / 'python-datetime', FIXTURES / 'python-datetime/oam.xsd', '002.5.0', ['datetime.loop']) as broker:
        sentinel, cases = datetime_cases()
        rows += campaign(broker.port, '002.5.0', 'DateNotice', 'datetime.loop', sentinel, cases)
    commit, tree = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD', 'HEAD^{tree}'],
                                          text=True).splitlines()
    result = dict(task='CPP-OMS-014R2', broker=identity, schemas=schemas, oms_commit=commit, oms_tree=tree,
                  scope='limited lexical-profile campaign; not a general XSD conformance claim', rows=rows)
    (out / 'admission.json').write_text(json.dumps(result, indent=1, ensure_ascii=True) + '\n')
    admission = [row for row in rows if 'expected' in row]
    print(f"{args.selection} {identity['revision']}: {len(admission)} admission cases, "
          f"{sum(row['expected'] != row['observed'] for row in admission)} differ from the OMS expectation; "
          f"{len(rows) - len(admission)} Close cases; evidence {out / 'admission.json'}")
    if args.selection != 'candidate':  # Historical CPP-OMS-014 profile stays diagnostic.
        from admission_acceptance import verify
        errors = verify(result, args.selection)
        (out / 'acceptance.json').write_text(json.dumps(dict(passed=not errors, errors=errors), indent=2) + '\n')
        if errors:
            raise SystemExit('\n'.join(errors))
        print(f'CPP-OMS-014R2 {args.selection}: 400 admission and 8 Close expectations verified')


def compare(args):
    baseline, candidate = (json.loads(path.read_text()) for path in (args.baseline, args.candidate))
    assert baseline['broker']['selection'] == 'baseline' and candidate['broker']['selection'] == 'candidate'
    assert len(baseline['rows']) == len(candidate['rows'])
    summary, lines = {}, []
    for old, new in zip(baseline['rows'], candidate['rows'], strict=True):
        assert (old['group'], old['label'], old['schema']) == (new['group'], new['label'], new['schema'])
        if 'expected' not in old:
            lines.append(f"| {old['group']} | {old['schema']} | {old['label']} | one reciprocal Close, payload echoed, tcp-eof | "
                         f"{old['reciprocal_close_frames']} Close, echoed={old['reciprocal_payload_echoed']}, {old['stream_end']} | "
                         f"{new['reciprocal_close_frames']} Close, echoed={new['reciprocal_payload_echoed']}, {new['stream_end']} |")
            continue
        assert old['command'] == new['command'] and old['expected'] == new['expected']
        key = (old['group'], old['schema'])
        entry = summary.setdefault(key, dict(cases=0, baseline_ok=0, candidate_ok=0))
        entry['cases'] += 1
        entry['baseline_ok'] += old['observed'] == old['expected']
        entry['candidate_ok'] += new['observed'] == new['expected']
        if old['observed'] != old['expected'] or new['observed'] != new['expected']:
            lines.append(f"| {old['group']} | {old['schema']} | `{old['label']}` | {old['expected']} | "
                         f"{old['observed']}: `{old['response']}` | {new['observed']}: `{new['response']}` |")
    print('| Group | Schema | Cases | Baseline matches OMS expectation | Candidate matches OMS expectation |')
    print('| --- | --- | --- | --- | --- |')
    for (group, schema), entry in sorted(summary.items()):
        print(f"| {group} | {schema} | {entry['cases']} | {entry['baseline_ok']} | {entry['candidate_ok']} |")
    print()
    print('| Group | Schema | Case | OMS expectation | Baseline | Candidate |')
    print('| --- | --- | --- | --- | --- | --- |')
    print('\n'.join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='action', required=True)
    probe = commands.add_parser('run', help='probe one explicitly identified broker')
    probe.add_argument('selection', choices=qualification_broker.PINS)
    for name in ('checkout', 'target', 'schema25', 'schema26', 'out'):
        probe.add_argument('--' + name, required=True, type=Path)
    probe.set_defaults(function=run)
    table = commands.add_parser('compare', help='render the baseline/candidate comparison')
    table.add_argument('baseline', type=Path)
    table.add_argument('candidate', type=Path)
    table.set_defaults(function=compare)
    args = parser.parse_args()
    args.function(args)


if __name__ == '__main__':
    main()