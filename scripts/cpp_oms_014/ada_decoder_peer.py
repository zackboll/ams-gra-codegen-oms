#!/usr/bin/env python3
"""CPP-OMS-014R2 (test-only): attribution and independent decoder peer for Ada Task101-106.

On the original pin the Task101-106 drivers publish lexically invalid documents
that the broker admits and the generated Ada decoder rejects
(CLIENT_DECODER_REJECTED). The reviewed corrected broker refuses the same
documents itself (BROKER_REJECTED). The two layers are never interchangeable:
a driver selects the corrected expectations only from the exact broker identity
it has already asserted against the clean checkout (`require_corrected`), never
from a broker response. The original pin never loads this module.

For the corrected profile the drivers require the exact broker refusal and no
observer MSG, and keep decoder coverage through DecoderPeer: a frame-aligned TCP
forwarder between the unchanged Ada consumer and the real broker. It relays every
handshake and frame byte unchanged and in order in both directions and, only when
a driver asks, inserts one complete server text frame `MSG <sid> <document>` to
the consumer's own subscription (the SID is learned from the consumer's SUB). It
never rewrites, drops or reorders a broker frame and never speaks OWP itself.
"""
import hashlib
import json
from pathlib import Path
import socket
import sys
import threading
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualification_broker  # noqa: E402

QUIET = 0.5


def require_corrected(revision, tree):
    """The only non-original identity a Task101-106 driver accepts."""
    selection, _, selected_revision, selected_tree = qualification_broker.selected()
    if selection != qualification_broker.CORRECTED or (selected_revision, selected_tree) != (revision, tree):
        raise ValueError('driver broker identity is not the exactly selected corrected profile')
    return selection


def rejection(message, path):
    """Exact BROKER_REJECTED prefix: category, member path and lexical facet."""
    if not path.startswith(message + '.'):
        raise ValueError('rejection path must start at the global element')
    return ('-ERR Invalid-Message schema validation failed: FacetViolation { path: '
            f'"{path}", facet: "lexicalRepresentation"')


def require_quiet(observer, label, transcript):
    """No frame may reach an independent subscriber after a broker rejection."""
    try:
        frame = observer.recv(timeout=QUIET)
    except TimeoutError:
        transcript.append(dict(label=label + '-observer-quiet', quiet_seconds=QUIET))
        return
    raise ValueError(f'{label}: observer received a frame after broker rejection: {frame[:200]!r}')


def open_observer(connect, url, initialize, exchange, message, topic, sid='77'):
    """Independent subscriber on its own connection, before any negative is sent."""
    observer = connect(url, subprotocols=['owp'])
    if observer.subprotocol != 'owp':
        raise ValueError('observer OWP negotiation')
    initialize(observer)
    exchange(observer, 'observer-sub', f'SUB {sid} {message} {topic}', '+OK')
    return observer


def broker_rejected_controls(exchange, client, observer, peer, topic, message, invalid, paths, transcript):
    """Each document: exact BROKER_REJECTED, no observer MSG, then the same bytes as
    an independent MSG to the unchanged consumer's own SID (CLIENT_DECODER_REJECTED)."""
    if set(paths) != {label for label, _ in invalid}:
        raise ValueError('every decoder negative needs its exact rejected member path')
    for label, document in invalid:
        exchange(client, label, f'PUB {topic} ' + json.dumps({message: document}), rejection(message, paths[label]))
        require_quiet(observer, label, transcript)
        peer.inject(message, document)
        transcript.append(dict(label=label + '-independent-decoder-msg', path=paths[label]))
    peer.require_not_forwarded(message, [document for _, document in invalid])


def observer_recovered(observer, message, document, transcript, sid='77'):
    """The observer's first frame is the valid recovery document: it was live
    throughout and no rejected document reached it before recovery. Later frames
    before the UNSUB acknowledgement may only be MSGs on this same SID (the
    consumer's own valid publications on the topic)."""
    frame = observer.recv(timeout=5)
    if not frame.startswith(f'MSG {sid} ') or json.loads(frame.split(' ', 2)[2]) != {message: document}:
        raise ValueError('observer did not receive exactly the recovery document: ' + frame[:200])
    transcript.append(dict(label='observer-recovery', response=frame))
    observer.send(f'UNSUB {sid}')
    later = 0
    while (frame := observer.recv(timeout=5)) != '+OK':
        if not frame.startswith(f'MSG {sid} {{"{message}":'):
            raise ValueError('unexpected observer frame before UNSUB acknowledgement: ' + frame[:200])
        later += 1
    transcript.append(dict(label='observer-unsub', response='+OK', later_valid_msgs=later))
    observer.close()


def _frame(payload):
    size = len(payload)
    if size < 126:
        header = bytes([0x81, size])
    elif size < 65536:
        header = bytes([0x81, 126]) + size.to_bytes(2, 'big')
    else:
        header = bytes([0x81, 127]) + size.to_bytes(8, 'big')
    return header + payload


def _split(buffer):
    """(frames, rest): complete RFC 6455 frames as (fin, opcode, payload, raw)."""
    frames = []
    while len(buffer) >= 2:
        size, offset = buffer[1] & 0x7F, 2
        if size == 126:
            if len(buffer) < 4:
                break
            size, offset = int.from_bytes(buffer[2:4], 'big'), 4
        elif size == 127:
            if len(buffer) < 10:
                break
            size, offset = int.from_bytes(buffer[2:10], 'big'), 10
        mask = buffer[offset:offset + 4] if buffer[1] & 0x80 else b''
        offset += len(mask)
        if len(buffer) < offset + size:
            break
        payload = buffer[offset:offset + size]
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        frames.append((bool(buffer[0] & 0x80), buffer[0] & 0x0F, payload, bytes(buffer[:offset + size])))
        buffer = buffer[offset + size:]
    return frames, buffer


def _handshake(source, sink):
    data = b''
    while b'\r\n\r\n' not in data:
        chunk = source.recv(4096)
        if not chunk:
            raise ConnectionError('EOF during WebSocket handshake')
        data += chunk
        if len(data) > 65536:
            raise ConnectionError('excessive WebSocket handshake')
    header, rest = data.split(b'\r\n\r\n', 1)
    sink.sendall(header + b'\r\n\r\n')
    return rest


class _Session:
    def __init__(self, number, consumer):
        self.number, self.consumer = number, consumer
        self.subscriptions, self.commands, self.forwarded = {}, [], []
        self.fragmented, self.open, self.directions = False, True, 2
        self.broker = None


class DecoderPeer:
    """Forwarder for the consumer's connections (including any warm-up connection)."""

    def __init__(self, broker_port):
        self.broker_port = broker_port
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.listener.settimeout(0.2)
        self.url = f'ws://127.0.0.1:{self.listener.getsockname()[1]}/'
        self.condition = threading.Condition()
        self.sessions, self.injected, self.errors, self.threads = [], [], [], []
        self.stopping = threading.Event()
        self.acceptor = threading.Thread(target=self._accept, name='decoder-peer', daemon=True)
        self.acceptor.start()

    def _accept(self):
        try:
            while not self.stopping.is_set():
                try:
                    consumer, _ = self.listener.accept()
                except TimeoutError:
                    continue
                broker = socket.create_connection(('127.0.0.1', self.broker_port), timeout=30)
                consumer.settimeout(None)
                broker.settimeout(None)
                with self.condition:
                    session = _Session(len(self.sessions) + 1, consumer)
                    session.broker = broker
                    self.sessions.append(session)
                for target, args in ((self._upstream, (session, consumer, broker)),
                                     (self._downstream, (session, broker, consumer))):
                    thread = threading.Thread(target=target, args=args, name=f'decoder-peer-{session.number}', daemon=True)
                    self.threads.append(thread)
                    thread.start()
        except BaseException as error:
            self.errors.append(f'accept {type(error).__name__}: {error}')
        finally:
            self.listener.close()

    def _upstream(self, session, consumer, broker):
        """Consumer to broker: raw bytes, unchanged; SUB/UNSUB are only observed."""
        try:
            buffer = _handshake(consumer, broker)
            if buffer:
                broker.sendall(buffer)
            while True:
                frames, buffer = _split(buffer)
                for fin, opcode, payload, _ in frames:
                    if opcode == 1 and fin:
                        self._observe(session, payload.decode())
                chunk = consumer.recv(65536)
                if not chunk:
                    break
                broker.sendall(chunk)
                buffer += chunk
        except OSError as error:
            self.errors.append(f'upstream {session.number} {type(error).__name__}: {error}')
        finally:
            try:
                broker.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            self._finish(session)

    def _observe(self, session, text):
        words = text.split()
        with self.condition:
            session.commands.append(' '.join(words[:2]) + ' <document>' if words[:1] == ['PUB'] else text)
            if words[:1] == ['SUB'] and len(words) >= 4:
                session.subscriptions[words[1]] = words[2]
            elif words[:1] == ['UNSUB'] and len(words) == 2:
                session.subscriptions.pop(words[1], None)
            self.condition.notify_all()

    def _downstream(self, session, broker, consumer):
        """Broker to consumer: complete frames, unchanged and in order."""
        try:
            buffer = _handshake(broker, consumer)
            while True:
                frames, buffer = _split(buffer)
                with self.condition:
                    for fin, opcode, payload, raw in frames:
                        consumer.sendall(raw)
                        if opcode in (1, 2):
                            session.fragmented = not fin
                        elif opcode == 0 and fin:
                            session.fragmented = False
                        if opcode == 1 and fin and payload.startswith(b'MSG '):
                            session.forwarded.append(payload.decode())
                    self.condition.notify_all()
                chunk = broker.recv(65536)
                if not chunk:
                    break
                buffer += chunk
            if buffer:
                raise ConnectionError('broker closed inside a frame')
        except OSError as error:
            self.errors.append(f'downstream {session.number} {type(error).__name__}: {error}')
        finally:
            with self.condition:
                session.open = False
                self.condition.notify_all()
            try:
                consumer.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            self._finish(session)

    def _finish(self, session):
        """Close both sockets once both relay directions have ended."""
        with self.condition:
            session.directions -= 1
            if session.directions:
                return
        session.consumer.close()
        session.broker.close()

    def inject(self, message, document, timeout=15):
        """One decoder-negative MSG `{message: document}` to the consumer's own SID."""
        deadline = time.monotonic() + timeout
        with self.condition:
            while True:
                live = [(s, sid) for s in self.sessions if s.open
                        for sid, name in s.subscriptions.items() if name == message]
                if len(live) == 1 and not live[0][0].fragmented:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.errors:
                    raise TimeoutError(f'no single consumer subscription for {message}: {self.errors}')
                self.condition.wait(remaining)
            session, sid = live[0]
            text = f'MSG {sid} {json.dumps({message: document})}'
            session.consumer.sendall(_frame(text.encode()))
            self.injected.append(dict(session=session.number, sid=sid, message=message,
                                      sha256=hashlib.sha256(text.encode()).hexdigest()))
        return text

    def require_not_forwarded(self, message, documents):
        """No broker-forwarded MSG may carry a document the broker rejected."""
        with self.condition:
            forwarded = [json.loads(text.split(' ', 2)[2]) for s in self.sessions for text in s.forwarded]
        if any({message: document} in forwarded for document in documents):
            raise ValueError('broker forwarded a document it rejected')

    def close(self, directory):
        """Join after the broker has stopped and record evidence. Never raises, so a
        primary failure is not masked; the driver then calls require_clean()."""
        self.stopping.set()
        self.acceptor.join(timeout=10)
        for thread in self.threads:
            thread.join(timeout=10)
        if self.acceptor.is_alive() or any(thread.is_alive() for thread in self.threads):
            self.errors.append('decoder peer thread leaked')
        report = dict(url=self.url, injected=self.injected, errors=self.errors,
                      sessions=[dict(session=s.number, consumer_commands=s.commands,
                                     broker_msg_frames=len(s.forwarded)) for s in self.sessions])
        (directory / 'decoder-peer.json').write_text(json.dumps(report, indent=2) + '\n')
        return report

    def require_clean(self, injected):
        if self.errors:
            raise ValueError('decoder peer failure: ' + '; '.join(self.errors))
        if len(self.injected) != injected:
            raise ValueError(f'expected {injected} independent decoder MSGs, sent {len(self.injected)}')