"""ROS-independent protocol validation and telemetry cache."""
import copy
import json
import math
import threading
import time


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= 1.7976931348623157e308 and math.isfinite(value)


def number_or_none(value):
    return value if finite(value) else None


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class ProtocolError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def decode_command(raw):
    if len(raw.encode('utf-8')) > 65536:
        raise ProtocolError('INVALID_COMMAND', 'Command exceeds 64 KiB')
    try:
        def reject_constant(value):
            raise ValueError('Non-finite JSON value: ' + value)
        value = json.loads(raw, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError('INVALID_COMMAND', 'Invalid JSON') from exc
    if not isinstance(value, dict):
        raise ProtocolError('INVALID_COMMAND', 'Command must be an object')
    return value


def validate_command(command, vehicles, now, future_skew):
    if type(command.get('schema_version')) is not int or command['schema_version'] != 1:
        raise ProtocolError('INVALID_COMMAND', 'schema_version must be 1')
    for field in ('command_id', 'mission_id', 'vehicle_id', 'action'):
        value = command.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ProtocolError('INVALID_COMMAND', field + ' must be a non-empty string up to 128 characters')
    if command['vehicle_id'] not in vehicles:
        raise ProtocolError('UNKNOWN_VEHICLE', 'vehicle_id is not configured')
    issued, expires = command.get('issued_at'), command.get('expires_at')
    if not finite(issued) or not finite(expires) or expires <= issued:
        raise ProtocolError('INVALID_COMMAND', 'issued_at and expires_at must be ordered Unix seconds')
    if issued > now + future_skew:
        raise ProtocolError('CLOCK_SKEW', 'Command time is ahead of the bridge clock')
    if expires <= now:
        raise ProtocolError('EXPIRED', 'Command has expired')
    if not isinstance(command.get('payload'), dict):
        raise ProtocolError('INVALID_COMMAND', 'payload must be an object')


class TelemetryCache:
    SOURCES = ('state', 'extended_state', 'battery', 'world_odom')

    def __init__(self, vehicles, stale_after, wall=time.time, monotonic=time.monotonic):
        self.vehicles = dict(vehicles)
        self.stale_after = stale_after
        self.wall, self.monotonic = wall, monotonic
        self._data = {vehicle: {} for vehicle in vehicles}
        self._lock = threading.Lock()

    def update(self, vehicle, source, data, source_stamp):
        with self._lock:
            self._data[vehicle][source] = {
                'data': copy.deepcopy(data),
                'source_stamp_ros': number_or_none(source_stamp),
                'received_at': self.wall(), '_monotonic': self.monotonic(),
            }

    def snapshot(self, vehicle):
        with self._lock:
            cached = copy.deepcopy(self._data[vehicle])
        sources = {}
        for source in self.SOURCES:
            item = cached.get(source)
            if item is None:
                sources[source] = {'data': None, 'received_at': None,
                                   'source_stamp_ros': None, 'age_sec': None, 'stale': True}
            else:
                age = max(0.0, self.monotonic() - item.pop('_monotonic'))
                item.update(age_sec=round(age, 3), stale=age > self.stale_after)
                sources[source] = item
        return {'vehicle_id': vehicle, 'namespace': self.vehicles[vehicle], 'sources': sources}


class CommandHandler:
    def __init__(self, cache, future_skew=5.0, clock=time.time):
        self.cache, self.future_skew, self.clock = cache, future_skew, clock

    def handle(self, raw, dispatch=None):
        command = {}
        result = {'schema_version': 1, 'phase': 'rejected', 'executed': False,
                  'flight_execution_supported': dispatch is not None, 'received_at': self.clock()}
        try:
            command = decode_command(raw)
            validate_command(command, self.cache.vehicles, self.clock(), self.future_skew)
            result.update({k: command[k] for k in ('command_id','mission_id','vehicle_id','action')}, goal_id=None)
            if command['action'] == 'query_state':
                result.update(phase='completed', code='STATE_SNAPSHOT',
                              message='State query completed; no flight action issued',
                              telemetry=self.cache.snapshot(command['vehicle_id']))
            elif dispatch is not None:
                dispatch(command, result)
                return None
            else:
                result.update(code='EXECUTION_NOT_IMPLEMENTED',
                              message='Read-only bridge: flight actions are not connected')
        except ProtocolError as exc:
            result.update(code=exc.code, message=str(exc))
        for key in ('command_id', 'mission_id', 'vehicle_id', 'action'):
            value = command.get(key)
            result[key] = value if isinstance(value, str) and len(value) <= 128 else None
        result['goal_id'] = None
        return result
