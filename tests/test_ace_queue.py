import os
import queue
import sys
import types
import unittest

sys.path.insert(0, os.path.join(
    os.path.dirname(__file__), '..', 'klipper', 'extras'))

if 'serial' not in sys.modules:
    serial = types.ModuleType('serial')

    class SerialException(Exception):
        pass

    serial.SerialException = SerialException
    serial.serialutil = types.SimpleNamespace(SerialException=SerialException)
    sys.modules['serial'] = serial

from ace import AceException, BunnyAce


class FakeReactor:
    def __init__(self):
        self.now = 0.
        self.callbacks = []

    def monotonic(self):
        return self.now

    def pause(self, waketime):
        self.now = waketime

    def register_async_callback(self, callback):
        self.callbacks.append(callback)

    def run_all(self):
        while self.callbacks:
            callback = self.callbacks.pop(0)
            callback(self.now)


class FakeGCode:
    def __init__(self):
        self.messages = []

    def respond_raw(self, message):
        self.messages.append(message)


class FakePrinter:
    def __init__(self):
        self.events = []

    def send_event(self, *event):
        self.events.append(event)


def make_ace():
    ace = BunnyAce.__new__(BunnyAce)
    ace.reactor = FakeReactor()
    ace.gcode = FakeGCode()
    ace.printer = FakePrinter()
    ace.operation_timeout = 1.
    ace._connected = True
    ace._info = {
        'status': 'ready',
        'temp': 0,
        'dryer_status': {'status': 'stop', 'target_temp': 0,
                          'duration': 0, 'remain_time': 0},
        'slots': [
            {'index': i, 'status': 'empty', 'sku': '', 'type': '',
             'rfid': 0, 'brand': '', 'color': [0, 0, 0]}
            for i in range(4)
        ],
    }
    ace._callback_map = {}
    ace._op_queue = queue.Queue()
    ace._op_running = False
    ace._op_worker_scheduled = False
    ace._last_operation_error = None
    ace._feed_assist_index = -1
    ace._desired_feed_assist_index = -1
    ace._assist_reconcile_scheduled = False
    ace.extruder_gate_map = [0, 1, 2, 3]
    ace._config_extruder_gate_map = [0, 1, 2, 3]
    ace._saved_extruder_gate_map = None
    ace._gate_preloaded = [False, False, False, False]
    ace._preload_retry = [False, False, False, False]
    ace.gate_feed_length = [600, 600, 600, 600]
    ace.feed_speed = 50
    ace.retract_length = 100
    ace.retract_speed = 20
    ace.max_dryer_temperature = 70
    return ace


class FakeCommandError(Exception):
    pass


class FakeGCmd:
    def __init__(self, **params):
        self.params = params
        self.messages = []

    def get(self, name, default=None):
        return self.params.get(name, default)

    get_int = get

    def error(self, message):
        return FakeCommandError(message)

    def respond_info(self, message):
        self.messages.append(message)


def make_gate_map_ace(print_state='standby'):
    ace = make_ace()
    ace.save_variables = types.SimpleNamespace(allVariables={})
    ace.gcode.run_script_from_command = lambda script: None
    print_stats = types.SimpleNamespace(state=print_state)
    ace.printer.lookup_object = lambda name, default=None: (
        print_stats if name == 'print_stats' else default)
    ace.gate_status = [0, 0, 0, 0]
    return ace


class AceQueueTests(unittest.TestCase):
    def test_extruder_gate_map_configuration(self):
        self.assertEqual(
            [2, None, 0, None],
            BunnyAce._parse_extruder_gate_map('0=2, 2=0'))
        self.assertEqual(
            [None, None, None, None],
            BunnyAce._parse_extruder_gate_map('none'))
        with self.assertRaises(ValueError):
            BunnyAce._parse_extruder_gate_map('0=4')
        with self.assertRaises(ValueError):
            BunnyAce._parse_extruder_gate_map('0=invalid')
        with self.assertRaises(ValueError):
            BunnyAce._parse_extruder_gate_map('0=1, 2=1')

    def test_extruder_gate_map_lookups_both_directions(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]

        self.assertEqual(2, ace.gate_for_extruder(0))
        self.assertIsNone(ace.gate_for_extruder(1))
        self.assertEqual(2, ace.extruder_for_gate(0))
        self.assertIsNone(ace.extruder_for_gate(1))

    def test_status_is_json_safe_and_does_not_publish_internal_map(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace._info.update({
            'temp': 25,
            'dryer_status': {'profiles': {0: {'steps': {1: 50}}}},
        })
        ace.gate_status = [0, 0, 0, 0]

        status = ace.get_status()

        self.assertNotIn('extruder_gate_map', status)
        self.assertEqual(
            {'0': {'steps': {'1': 50}}},
            status['dryer_status']['profiles'])

    def test_status_exposes_gate_slots_and_extruder_mapping(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace._info['slots'][0]['status'] = 'ready'
        ace._info['slots'][0]['type'] = 'PLA'
        ace._info['slots'][0]['brand'] = 'Generic'
        ace._info['slots'][0]['rfid'] = 2
        ace._info['slots'][0]['color'] = [255, 0, 0]
        ace.gate_status = [1, 0, 0, 0]

        status = ace.get_status()

        self.assertEqual([1, 0, 0, 0], status['gate_status'])
        self.assertEqual([2, None, 0, None], status['gate_extruder'])
        self.assertEqual('PLA', status['slots'][0]['type'])
        self.assertEqual(2, status['slots'][0]['rfid'])
        self.assertEqual([255, 0, 0], status['slots'][0]['color'])

    def test_set_gate_map_saves_and_requires_restart(self):
        ace = make_gate_map_ace()

        ace.cmd_ACE_SET_GATE_MAP(FakeGCmd(MAP='0=2,1=3,2=1'))

        self.assertEqual(
            [2, 3, 1, None],
            ace.save_variables.allVariables[ace.VARS_EXTRUDER_GATE_MAP])
        # The active mapping only changes after FIRMWARE_RESTART.
        self.assertEqual([0, 1, 2, 3], ace.extruder_gate_map)
        status = ace.get_status()
        self.assertEqual([2, 3, 1, None], status['pending_extruder_gate'])
        self.assertEqual('ui', status['gate_map_source'])
        self.assertTrue(status['gate_map_restart_required'])

    def test_set_gate_map_rejects_invalid_or_duplicate_gates(self):
        ace = make_gate_map_ace()

        for value in ('0=1,2=1', '0=4', 'garbage'):
            with self.assertRaises(Exception):
                ace.cmd_ACE_SET_GATE_MAP(FakeGCmd(MAP=value))
        self.assertNotIn(
            ace.VARS_EXTRUDER_GATE_MAP, ace.save_variables.allVariables)

    def test_set_gate_map_refused_while_printing(self):
        ace = make_gate_map_ace(print_state='printing')

        with self.assertRaises(Exception):
            ace.cmd_ACE_SET_GATE_MAP(FakeGCmd(MAP='0=2'))
        self.assertNotIn(
            ace.VARS_EXTRUDER_GATE_MAP, ace.save_variables.allVariables)

    def test_reset_gate_map_falls_back_to_config(self):
        ace = make_gate_map_ace()
        ace._config_extruder_gate_map = [2, None, 1, 3]
        ace.extruder_gate_map = [0, 1, 2, 3]
        ace._saved_extruder_gate_map = [0, 1, 2, 3]
        ace.save_variables.allVariables[ace.VARS_EXTRUDER_GATE_MAP] = [0, 1, 2, 3]

        ace.cmd_ACE_RESET_GATE_MAP(FakeGCmd())

        self.assertNotIn(
            ace.VARS_EXTRUDER_GATE_MAP, ace.save_variables.allVariables)
        status = ace.get_status()
        self.assertEqual('config', status['gate_map_source'])
        self.assertEqual([2, None, 1, 3], status['pending_extruder_gate'])
        self.assertTrue(status['gate_map_restart_required'])

    def test_saved_gate_map_is_validated_on_load(self):
        ace = make_gate_map_ace()

        self.assertEqual(
            [2, None, 1, 3], ace._load_saved_gate_map([2, None, 1, 3]))
        self.assertIsNone(ace._load_saved_gate_map([1, 1, None, None]))
        self.assertIsNone(ace._load_saved_gate_map([0, 1]))
        self.assertIsNone(ace._load_saved_gate_map('0=1'))
        self.assertIsNone(ace._load_saved_gate_map(None))

    def test_status_reports_actual_serial_connection_state(self):
        ace = make_ace()
        ace.gate_status = [0, 0, 0, 0]

        ace._connected = False
        self.assertFalse(ace.get_status()['connected'])

        ace._connected = True
        self.assertTrue(ace.get_status()['connected'])

    def test_non_string_key_diagnostic_reports_nested_path(self):
        value = {'valid': [{2: {'nested': True}}]}

        self.assertEqual(
            ["$.valid[0]: int key 2"],
            BunnyAce._find_non_string_keys(value))

    def test_feed_assist_requests_coalesce_to_latest_gate(self):
        ace = make_ace()
        calls = []

        def enable(index):
            calls.append(('enable', index))
            ace._feed_assist_index = index

        ace._enable_feed_assist_impl = enable
        ace._enable_feed_assist(1)
        ace._enable_feed_assist(3)

        ace.reactor.run_all()

        self.assertEqual([('enable', 3)], calls)
        self.assertEqual(3, ace._feed_assist_index)

    def test_gate_change_disables_old_gate_before_enabling_new_gate(self):
        ace = make_ace()
        ace._feed_assist_index = 0
        ace._desired_feed_assist_index = 0
        calls = []

        def disable(index=-1):
            calls.append(('disable', ace._feed_assist_index))
            ace._feed_assist_index = -1

        def enable(index):
            calls.append(('enable', index))
            ace._feed_assist_index = index

        ace._disable_feed_assist_impl = disable
        ace._enable_feed_assist_impl = enable
        ace._enable_feed_assist(2)

        ace.reactor.run_all()

        self.assertEqual([('disable', 0), ('enable', 2)], calls)

    def test_feed_on_assisted_gate_restores_feed_assist_afterwards(self):
        ace = make_ace()
        ace._feed_assist_index = 2
        ace._desired_feed_assist_index = 2
        calls = []

        def request(req, timeout=None):
            calls.append((req['method'], req['params']['index']))

        def enable(index):
            calls.append(('enable', index))
            ace._feed_assist_index = index

        ace._request_and_wait = request
        ace._enable_feed_assist_impl = enable
        ace.dwell = lambda delay=1.0: None

        ace._enqueue_ace_job(ace._feed_impl, 2, 100, 20, 0)
        ace.reactor.run_all()

        self.assertEqual(
            [('feed_filament', 2), ('enable', 2)], calls)
        self.assertEqual(2, ace._feed_assist_index)

    def test_feed_on_other_gate_keeps_feed_assist_state(self):
        ace = make_ace()
        ace._feed_assist_index = 2
        ace._desired_feed_assist_index = 2
        calls = []

        ace._request_and_wait = lambda req, timeout=None: calls.append(
            (req['method'], req['params']['index']))
        ace._enable_feed_assist_impl = lambda index: calls.append(
            ('enable', index))
        ace.dwell = lambda delay=1.0: None

        ace._enqueue_ace_job(ace._feed_impl, 1, 100, 20, 0)
        ace.reactor.run_all()

        self.assertEqual([('feed_filament', 1)], calls)
        self.assertEqual(2, ace._feed_assist_index)

    def test_disable_is_idempotent_when_no_gate_is_active(self):
        ace = make_ace()
        calls = []
        ace._disable_feed_assist_impl = lambda index=-1: calls.append(index)

        ace._disable_feed_assist()
        ace.reactor.run_all()

        self.assertEqual([], calls)

    def test_print_stop_disables_active_feed_assist(self):
        ace = make_ace()
        ace._feed_assist_index = 2
        ace._desired_feed_assist_index = 2
        calls = []

        def disable(index=-1):
            calls.append(ace._feed_assist_index)
            ace._feed_assist_index = -1

        ace._disable_feed_assist_impl = disable

        ace._handle_print_stop()
        ace.reactor.run_all()

        self.assertEqual([2], calls)
        self.assertEqual(-1, ace._desired_feed_assist_index)
        self.assertEqual(-1, ace._feed_assist_index)

    def test_print_start_syncs_feed_assist_to_active_extruder(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(extruder_num=0))
        calls = []
        ace._enable_feed_assist_impl = lambda index: (
            calls.append(('enable', index)),
            setattr(ace, '_feed_assist_index', index))

        ace._handle_print_start()
        ace.reactor.run_all()

        self.assertEqual([('enable', 2)], calls)

    def test_keeps_feed_assist_only_for_extruder_on_requested_gate(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, 3, 1, None]
        ace._desired_feed_assist_index = 3

        self.assertTrue(ace.keeps_feed_assist_for(1))
        self.assertFalse(ace.keeps_feed_assist_for(0))
        self.assertFalse(ace.keeps_feed_assist_for(3))
        ace._desired_feed_assist_index = -1
        self.assertFalse(ace.keeps_feed_assist_for(1))

    def test_is_printing_follows_print_stats_state(self):
        ace = make_ace()
        print_stats = types.SimpleNamespace(state='standby')
        ace.printer.lookup_object = lambda name, default=None: (
            print_stats if name == 'print_stats' else default)

        self.assertFalse(ace.is_printing())
        print_stats.state = 'printing'
        self.assertTrue(ace.is_printing())
        print_stats.state = 'paused'
        self.assertFalse(ace.is_printing())

    def test_sync_feed_assist_enables_for_mapped_active_extruder(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(extruder_num=0))
        calls = []
        ace._enable_feed_assist_impl = lambda index: (
            calls.append(('enable', index)),
            setattr(ace, '_feed_assist_index', index))

        ace._sync_feed_assist_to_active_extruder()
        ace.reactor.run_all()

        self.assertEqual([('enable', 2)], calls)
        self.assertEqual(2, ace._feed_assist_index)

    def test_sync_feed_assist_skips_parked_active_extruder(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, 3, None, None]
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(
                extruder_num=0,
                get_park_detector_status=lambda: {'state': 'PARKED'}))
        calls = []
        ace._enable_feed_assist_impl = lambda index: calls.append(
            ('enable', index))

        ace._sync_feed_assist_to_active_extruder()
        ace.reactor.run_all()

        self.assertEqual([], calls)
        self.assertEqual(-1, ace._desired_feed_assist_index)

    def test_sync_feed_assist_enables_for_activated_extruder(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, 3, None, None]
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(
                extruder_num=1,
                get_park_detector_status=lambda: {'state': 'ACTIVATE'}))
        calls = []
        ace._enable_feed_assist_impl = lambda index: (
            calls.append(('enable', index)),
            setattr(ace, '_feed_assist_index', index))

        ace._sync_feed_assist_to_active_extruder()
        ace.reactor.run_all()

        self.assertEqual([('enable', 3)], calls)

    def test_sync_feed_assist_disables_for_unmapped_active_extruder(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace._feed_assist_index = 2
        ace._desired_feed_assist_index = 2
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(extruder_num=1))
        calls = []
        ace._disable_feed_assist_impl = lambda index=-1: (
            calls.append(('disable', ace._feed_assist_index)),
            setattr(ace, '_feed_assist_index', -1))

        ace._sync_feed_assist_to_active_extruder()
        ace.reactor.run_all()

        self.assertEqual([('disable', 2)], calls)
        self.assertEqual(-1, ace._feed_assist_index)

    def test_sync_feed_assist_leaves_state_alone_without_extruder_num(self):
        # A transient toolhead extruder (e.g. mid-probing) with no
        # extruder_num attribute is ambiguous, not "unmapped" - regression
        # guard for a bug where this incorrectly force-disabled feed assist
        # during bed-leveling/calibration mid-print (2026-09-10).
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        ace._feed_assist_index = 2
        ace._desired_feed_assist_index = 2
        ace.toolhead = types.SimpleNamespace(
            get_extruder=lambda: types.SimpleNamespace(name='probe'))
        calls = []
        ace._disable_feed_assist_impl = lambda index=-1: calls.append('disable')
        ace._enable_feed_assist_impl = lambda index: calls.append('enable')

        ace._sync_feed_assist_to_active_extruder()
        ace.reactor.run_all()

        self.assertEqual([], calls)
        self.assertEqual(2, ace._feed_assist_index)
        self.assertEqual(2, ace._desired_feed_assist_index)

    def test_retract_runs_after_previously_queued_disable(self):
        ace = make_ace()
        ace._feed_assist_index = 1
        ace._desired_feed_assist_index = 1
        ace._gate_preloaded[1] = True
        calls = []

        def disable(index=-1):
            calls.append(('disable', ace._feed_assist_index))
            ace._feed_assist_index = -1

        def retract(index, length, speed):
            calls.append(('retract', index, length, speed))

        ace._disable_feed_assist_impl = disable
        ace._retract_impl = retract
        ace._disable_feed_assist()
        ace.retract_fil(1)

        ace.reactor.run_all()

        self.assertEqual(
            [('disable', 1), ('retract', 1, 100, 20)], calls)
        self.assertFalse(ace._gate_preloaded[1])

    def test_prepare_gate_for_load_only_feeds_after_retract(self):
        ace = make_ace()
        calls = []
        ace._feed = lambda index, length, speed, how_wait=None: calls.append(
            (index, length, speed, how_wait))

        ace.prepare_gate_for_load(2)
        ace.prepare_gate_for_load(2)

        self.assertEqual([(2, 600, 50, 0)], calls)
        self.assertTrue(ace._gate_preloaded[2])

    def test_queue_continues_after_failed_job(self):
        ace = make_ace()
        calls = []

        def fail():
            raise RuntimeError('expected failure')

        ace._enqueue_ace_job(fail, _job_name='failing job')
        ace._enqueue_ace_job(
            lambda: calls.append('completed'), _job_name='next job')

        ace.reactor.run_all()

        self.assertEqual(['completed'], calls)
        self.assertEqual('expected failure', ace._last_operation_error)
        self.assertEqual(
            ('ace:operation_error', 'failing job', 'expected failure'),
            ace.printer.events[0])

    def test_wait_ace_ready_times_out(self):
        ace = make_ace()
        ace._info['status'] = 'busy'
        ace.operation_timeout = 0.2

        with self.assertRaises(AceException):
            ace.wait_ace_ready()

    def test_filament_detect_skips_rfid_requests_for_ace_fed_extruders(self):
        ace = make_ace()
        ace.extruder_gate_map = [2, None, 0, None]
        calls = []

        class FakeFilamentDetect:
            def request_update_filament_info(self, channel):
                calls.append(('update', channel))

            def request_clear_filament_info(self, channel):
                calls.append(('clear', channel))

            def runout(self, channel):
                # Stock filament_detect calls through self, so the guard
                # must apply to its internal event handlers too.
                self.request_clear_filament_info(channel)
                self.request_update_filament_info(channel)

        filament_detect = FakeFilamentDetect()
        ace._guard_filament_detect(filament_detect)

        for channel in range(4):
            filament_detect.runout(channel)

        self.assertEqual(
            [('clear', 1), ('update', 1), ('clear', 3), ('update', 3)],
            calls)

    def test_preload_retries_after_disconnect_without_raising(self):
        ace = make_ace()
        ace.gate_status = [0, 0, 0, 0]
        feeds = []
        ace._feed = lambda *args: feeds.append(args)
        requests = []
        ace.send_request = lambda request, callback: requests.append(callback)
        slots = [{'index': i, 'status': 'empty', 'rfid': 0} for i in range(4)]
        slots[2]['status'] = 'ready'
        response = {'result': {'status': 'busy', 'slots': slots}}

        ace._periodic_heartbeat_event(0.)
        requests.pop()(ace, response)
        ace._connected = False
        ace.reactor.run_all()

        self.assertEqual([], feeds)
        self.assertEqual([False, False, True, False], ace._preload_retry)

        ace._connected = True
        response['result']['status'] = 'ready'
        ace._periodic_heartbeat_event(0.)
        requests.pop()(ace, response)
        ace.reactor.run_all()

        self.assertEqual([(2, 600, 50, 0)], feeds)
        self.assertEqual([False] * 4, ace._preload_retry)
        self.assertTrue(ace._gate_preloaded[2])

        ace._periodic_heartbeat_event(0.)
        requests.pop()(ace, response)
        ace.reactor.run_all()
        self.assertEqual(1, len(feeds))

    def test_feed_length_is_taken_from_the_gate(self):
        ace = make_ace()
        ace.gate_feed_length = [600, 520, 600, 700]
        feeds = []
        ace._feed = lambda *args: feeds.append(args)

        ace._pre_load(1)
        ace.prepare_gate_for_load(3)

        self.assertEqual([(1, 520, 50, 0), (3, 700, 50, 0)], feeds)

    def test_feed_length_configuration(self):
        class FakeConfig:
            error = ValueError

            def __init__(self, **options):
                self.options = options

            def get_printer(self):
                printer = FakePrinter()
                printer.get_reactor = FakeReactor
                printer.register_event_handler = lambda *args: None
                gcode = types.SimpleNamespace(
                    register_command=lambda *args, **kwargs: None)
                variables = types.SimpleNamespace(
                    allVariables={'ace__revision': 0})
                printer.lookup_object = lambda name, default=None: {
                    'gcode': gcode, 'save_variables': variables,
                }.get(name, default)
                return printer

            def get_name(self):
                return 'ace'

            def get(self, name, default=None, **kwargs):
                return self.options.get(name, default)

            getint = getfloat = getboolean = get

        self.assertEqual(
            [600] * 4, BunnyAce(FakeConfig(feed_length=600)).gate_feed_length)
        self.assertEqual(
            [600, 520, 600, 700],
            BunnyAce(FakeConfig(
                feed_length=600, feed_length_gate1=520,
                feed_length_gate3=700)).gate_feed_length)
        with self.assertRaises(ValueError):
            BunnyAce(FakeConfig(feed_length=600, feed_length_gate2=0))

    def test_preload_is_not_retried_once_feeding_started(self):
        ace = make_ace()

        def feed(*args):
            ace._connected = False
            raise AceException('ACE disconnected')

        ace._feed = feed
        ace._pre_load(1)

        self.assertEqual([False] * 4, ace._preload_retry)
        self.assertFalse(ace._gate_preloaded[1])
        self.assertEqual([], ace.printer.events)

    def test_preload_survives_refused_save_variable(self):
        ace = make_ace()
        ace.save_variables = types.SimpleNamespace(allVariables={})

        def refuse(script):
            raise RuntimeError('Printer is shutdown')

        ace.gcode.run_script_from_command = refuse
        ace._feed = lambda *args: None
        ace._pre_load(1)

        self.assertTrue(ace._gate_preloaded[1])

    def test_commands_report_ace_failure_as_command_error(self):
        ace = make_ace()
        ace._connected = False

        for command, params in (
                (ace.cmd_ACE_FEED, {'INDEX': 1, 'LENGTH': 10, 'SPEED': 10}),
                (ace.cmd_ACE_RETRACT, {'INDEX': 1, 'LENGTH': 10, 'SPEED': 10}),
                (ace.cmd_ACE_START_DRYING, {'TEMP': 50, 'DURATION': 10}),
                (ace.cmd_ACE_STOP_DRYING, {})):
            with self.subTest(command=command.__name__):
                with self.assertRaises(FakeCommandError):
                    command(FakeGCmd(**params))


if __name__ == '__main__':
    unittest.main()
