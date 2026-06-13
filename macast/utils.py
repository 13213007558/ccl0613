# Copyright (c) 2021 by xfangfang. All Rights Reserved.

import os
import sys
import uuid
import json
import time
import ctypes
import appdirs
import logging
import platform
import locale
import cherrypy
import subprocess
from enum import Enum
import netifaces as ni

if sys.platform == 'darwin':
    from AppKit import NSBundle
elif sys.platform == 'win32':
    import win32api
    import win32con

logger = logging.getLogger("Utils")
DEFAULT_PORT = 0
SETTING_DIR = appdirs.user_config_dir('Macast', 'xfangfang')
PROTOCOL_DIR = 'protocol'
RENDERER_DIR = 'renderer'


class SettingProperty(Enum):
    USN = 0
    CheckUpdate = 1
    StartAtLogin = 2
    MenubarIcon = 3
    ApplicationPort = 4
    DLNA_FriendlyName = 5
    Macast_Renderer = 6
    Macast_Protocol = 7
    Blocked_Interfaces = 8
    Additional_Interfaces = 9


class Setting:
    setting = {}
    version = None
    setting_path = os.path.join(SETTING_DIR, "macast_setting.json")
    last_ip = None
    base_path = None
    friendly_name = "Macast({})".format(platform.node())
    temp_friendly_name = None
    mpv_default_path = 'mpv'

    @staticmethod
    def save():
        """Save user settings
        """
        if not os.path.exists(SETTING_DIR):
            os.makedirs(SETTING_DIR)
        with open(Setting.setting_path, "w") as f:
            json.dump(obj=Setting.setting, fp=f, sort_keys=True, indent=4)

    @staticmethod
    def load():
        """Load user settings
        """
        logger.info("Load Setting")
        if Setting.version is None:
            try:
                with open(Setting.get_base_path('.version'), 'r') as f:
                    Setting.version = f.read().strip()
            except FileNotFoundError as e:
                Setting.version = "0.0"
        if bool(Setting.setting) is False:
            if not os.path.exists(Setting.setting_path):
                Setting.setting = {}
            else:
                try:
                    with open(Setting.setting_path, "r") as f:
                        Setting.setting = json.load(fp=f)
                    logger.error(Setting.setting)
                except Exception as e:
                    logger.error(e)
        return Setting.setting

    @staticmethod
    def reload():
        Setting.setting = None
        Setting.load()

    @staticmethod
    def get_system_version():
        """Get system version
        """
        return str(platform.release())

    @staticmethod
    def get_system():
        """Get system name
        """
        return str(platform.system())

    @staticmethod
    def get_version():
        """Get application version
        """
        return Setting.version

    @staticmethod
    def get_friendly_name():
        """Get application friendly name
        This name will show in the device search list of the DLNA client
        and as player window default name.
        """
        if Setting.temp_friendly_name:
            return Setting.temp_friendly_name
        return Setting.get(SettingProperty.DLNA_FriendlyName, Setting.friendly_name)

    @staticmethod
    def set_temp_friendly_name(name):
        Setting.temp_friendly_name = name

    @staticmethod
    def get_usn(refresh=False):
        """Get device unique identification
        """
        dlna_id = str(uuid.uuid4())
        if not refresh:
            dlna_id_temp = Setting.get(SettingProperty.USN, dlna_id)
            if dlna_id == dlna_id_temp:
                Setting.set(SettingProperty.USN, dlna_id)
            return dlna_id_temp
        else:
            Setting.set(SettingProperty.USN, dlna_id)
            return dlna_id

    @staticmethod
    def is_ip_changed():
        if Setting.last_ip != Setting.get_ip():
            return True
        return False

    @staticmethod
    def get_ip():
        last_ip = []
        gateways = ni.gateways()  # {type: [{ip, interface, default},{},...], type: []}
        interfaces = set(Setting.get(SettingProperty.Additional_Interfaces, []))
        interface_type = [ni.AF_INET, ni.AF_LINK]
        for t in interface_type:
            if t in gateways:
                for i in gateways[t]:
                    if len(i) > 1:
                        interfaces.add(i[1])
        for i in Setting.get(SettingProperty.Blocked_Interfaces, []):
            if i in interfaces:
                interfaces.remove(i)
        logger.debug(interfaces)
        for i in interfaces:
            try:
                iface = ni.ifaddresses(i)
            except ValueError as e:
                continue
            if ni.AF_INET in iface:
                for j in iface[ni.AF_INET]:
                    if 'addr' in j and 'netmask' in j:
                        last_ip.append((j['addr'], j['netmask']))
        Setting.last_ip = set(last_ip)
        logger.debug(Setting.last_ip)
        return Setting.last_ip

    @staticmethod
    def get_port():
        """Get application port
        """
        return Setting.get(SettingProperty.ApplicationPort, DEFAULT_PORT)

    @staticmethod
    def get_locale():
        """Get the language settings of the system
        Default: en_US
        """
        if sys.platform == 'darwin':
            lang = subprocess.check_output(
                ["osascript", "-e",
                 "user locale of (get system info)"]).decode().strip()
        elif sys.platform == 'win32':
            windll = ctypes.windll.kernel32
            lang = locale.windows_locale[windll.GetUserDefaultUILanguage()]
        else:
            lang = os.environ.get('LANGUAGE')
            if lang is None:
                lang = os.environ['LANG']
            if lang is None:
                return 'en_US'
            lang = lang.split(':')[0].split('.')[0]
        return lang

    @staticmethod
    def get(property, default=1):
        """Get application settings
        """
        if not bool(Setting.setting):
            Setting.load()
        if property.name in Setting.setting:
            return Setting.setting[property.name]
        Setting.setting[property.name] = default
        return default

    @staticmethod
    def set(property, data):
        """Set application settings
        """
        Setting.setting[property.name] = data
        Setting.save()

    @staticmethod
    def system_shell(shell):
        result = subprocess.run(shell, stdout=subprocess.PIPE)
        return result.returncode, result.stdout.decode('UTF-8').strip()

    @staticmethod
    def set_start_at_login(launch):
        if sys.platform == 'darwin':
            app_path = NSBundle.mainBundle().bundlePath()
            if not app_path.startswith("/Applications"):
                return (1, "You need move Macast.app to Applications folder.")
            app_name = app_path.split("/")[-1].split(".")[0]
            res = Setting.system_shell(
                ['osascript',
                 '-e',
                 'tell application "System Events" ' +
                 'to get the name of every login item'])
            if res[0] == 1:
                return (1, "Cannot access System Events.")
            apps = list(map(lambda app: app.strip(), res[1].split(",")))
            # apps which start at login
            if launch:
                if app_name in apps:
                    return (0, "Macast is already in login items.")
                res = Setting.system_shell(
                    ['osascript',
                     '-e',
                     'tell application "System Events" ' +
                     'to make login item at end with properties ' +
                     '{{name: "{}",path:"{}", hidden:false}}'.format(
                         app_name, app_path)
                     ])
            else:
                if app_name not in apps:
                    return (0, "Macast is already not in login items.")
                res = Setting.system_shell(
                    ['osascript',
                     '-e',
                     'tell application "System Events" ' +
                     'to delete login item "{}"'.format(app_name)])
            return res
        elif sys.platform == 'win32':
            """Find the path of Macast.exe so as to create shortcut.
            """
            if "python" in os.path.basename(sys.executable).lower():
                return (1, "Not support to set start at login.")

            key = win32api.RegOpenKey(win32con.HKEY_CURRENT_USER,
                                      r'Software\Microsoft\Windows\CurrentVersion\Run',
                                      0,
                                      win32con.KEY_SET_VALUE)
            logger.info(sys.executable)
            if launch:
                try:
                    win32api.RegSetValueEx(key, 'Macast', 0, win32con.REG_SZ, sys.executable)
                    win32api.RegCloseKey(key)
                except Exception as e:
                    logger.error(e)
                    # cherrypy.engine.publish("app_notify", "ERROR", f"{e}")
                return 0, 1
            else:
                try:
                    win32api.RegDeleteValue(key, 'Macast')
                    win32api.RegCloseKey(key)
                except Exception as e:
                    logger.error(e)
                    # cherrypy.engine.publish("app_notify", "ERROR", f"{e}")
                return 0, 1
        else:
            return (1, 'Not support current platform.')

    @staticmethod
    def get_base_path(path="."):
        """PyInstaller creates a temp folder and stores path in _MEIPASS
            https://stackoverflow.com/a/13790741
            see also: https://pyinstaller.readthedocs.io/en/stable/\
                runtime-information.html#run-time-information
        """
        if Setting.base_path is not None:
            return os.path.join(Setting.base_path, path)
        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            Setting.base_path = sys._MEIPASS
        else:
            Setting.base_path = os.path.join(os.path.dirname(__file__), '.')
        return os.path.join(Setting.base_path, path)

    @staticmethod
    def get_server_info():
        return '{}/{} UPnP/1.0 Macast/{}'.format(Setting.get_system(),
                                                 Setting.get_system_version(),
                                                 Setting.get_version())

    @staticmethod
    def get_system_env():
        # Get system env(for GNU/Linux and *BSD).
        # https://pyinstaller.readthedocs.io/en/stable/runtime-information.html#run-time-information
        env = dict(os.environ)
        logger.debug(env)
        lp_key = 'LD_LIBRARY_PATH'
        lp_orig = env.get(lp_key + '_ORIG')
        if lp_orig is not None:
            env[lp_key] = lp_orig
        else:
            env.pop(lp_key, None)
        return env

    @staticmethod
    def stop_service():
        """Stop all DLNA threads
        stop MPV
        stop DLNA HTTP Server
        stop SSDP
        stop SSDP notify thread
        """
        if cherrypy.engine.state in [cherrypy.engine.states.STOPPED,
                                     cherrypy.engine.states.STOPPING,
                                     cherrypy.engine.states.EXITING,
                                     ]:
            return
        while cherrypy.engine.state != cherrypy.engine.states.STARTED:
            time.sleep(0.5)
        cherrypy.engine.exit()

    @staticmethod
    def is_service_running():
        return cherrypy.engine.state in [cherrypy.engine.states.STARTING,
                                         cherrypy.engine.states.STARTED,
                                         ]

    @staticmethod
    def restart():
        if sys.platform == 'darwin' and sys.executable.endswith("Contents/MacOS/python"):
            # run from py2app build
            Setting.stop_service()
            executable = sys.executable[:-6] + 'Macast'
            os.execv(executable, [executable, executable])
        elif sys.platform == 'linux' and getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            # run from pyinstaller build on linux
            Setting.stop_service()
            env = Setting.get_system_env()
            executable = sys.executable
            os.execve(executable, [executable, executable], env)
        else:
            cherrypy.engine.restart()


class XMLPath(Enum):
    BASE_PATH = os.path.dirname(__file__)
    DESCRIPTION = BASE_PATH + '/xml/Description.xml'
    AV_TRANSPORT = BASE_PATH + '/xml/AVTransport.xml'
    CONNECTION_MANAGER = BASE_PATH + '/xml/ConnectionManager.xml'
    RENDERING_CONTROL = BASE_PATH + '/xml/RenderingControl.xml'
    SETTING_PAGE = BASE_PATH + '/xml/setting.html'
    PROTOCOL_INFO = BASE_PATH + '/xml/SinkProtocolInfo.csv'


def load_xml(path):
    with open(path, encoding="utf-8") as f:
        xml = f.read()
    return xml


def notify_error(msg=None):
    """publish a notification when error occured
    """

    def wrapper_fun(fun):
        def wrapper(*args, **kwargs):
            nonlocal msg
            try:
                return fun(*args, **kwargs)
            except Exception as e:
                logger.error(str(e))
                if msg is None:
                    msg = str(e)
                else:
                    logger.error(msg)
                cherrypy.engine.publish('app_notify', 'Error', msg)

        return wrapper

    return wrapper_fun


def publish_method(func):
    def wrap(*args, **kwargs):
        func(*args, **kwargs)
        cherrypy.engine.publish(func.__name__, *args, **kwargs)

    return wrap


def format_class_name(instance):
    """
    eg1: DLNAHandler -> DLNA Handler
    eg2: AabcBabc -> Aabc Babc
    :param instance:
    :return:
    """
    name = instance.__class__.__name__
    res = name[0]
    for i in range(1, len(name) - 1):
        if 'A' <= name[i] <= 'Z' and 'a' <= name[i + 1] <= 'z':
            res += f' {name[i]}'
        else:
            res += name[i]
    res += name[-1]
    return res


def cherrypy_publish(method, default=None):
    res = cherrypy.engine.publish(method)
    if len(res) > 0:
        return res.pop()
    return default


def diagnose():
    """Print a comprehensive diagnostic report for troubleshooting.

    This function collects environment information useful for filing issues,
    without starting the DLNA service, mpv player, or any GUI component.
    """
    import shutil
    import socket

    LINE = "=" * 60
    SECTION = "-" * 60

    # Ensure settings and version are loaded
    Setting.load()

    print(LINE)
    print(" Macast Diagnostic Report")
    print(LINE)

    # ── 1. Application & Platform ──────────────────────────────
    print("\n[Application & Platform]")
    print(SECTION)
    print(f"  Macast version  : {Setting.get_version()}")
    print(f"  Python version  : {sys.version}")
    print(f"  Platform        : {sys.platform}")
    print(f"  OS release      : {platform.platform()}")
    print(f"  Frozen (pkg)    : {getattr(sys, 'frozen', False)}")
    if hasattr(sys, '_MEIPASS'):
        print(f"  _MEIPASS        : {sys._MEIPASS}")
    print(f"  Executable      : {sys.executable}")

    # ── 2. mpv Media Player ────────────────────────────────────
    print("\n[mpv Media Player]")
    print(SECTION)
    mpv_path = Setting.mpv_default_path
    print(f"  Configured path : {mpv_path}")

    mpv_resolved = shutil.which(mpv_path)
    if mpv_resolved:
        print(f"  Resolved path   : {mpv_resolved}")
        print(f"  Exists          : YES")
        print(f"  Executable      : {os.access(mpv_resolved, os.X_OK)}")
        # Try to get mpv version
        try:
            result = subprocess.run(
                [mpv_resolved, '--version'],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=10
            )
            version_line = result.stdout.decode('utf-8', errors='replace').split('\n')[0]
            print(f"  Version         : {version_line.strip()}")
        except FileNotFoundError:
            print(f"  Version         : FAILED (binary not found)")
        except subprocess.TimeoutExpired:
            print(f"  Version         : FAILED (timeout after 10s)")
        except Exception as e:
            print(f"  Version         : FAILED ({e})")
    else:
        print(f"  Resolved path   : NOT FOUND on PATH")
        print(f"  Exists          : NO")
        print(f"  >> mpv is REQUIRED for playback. Install it via:")
        print(f"       macOS   : brew install mpv")
        print(f"       Linux   : apt install mpv / pacman -S mpv")
        print(f"       Windows : choco install mpv / scoop install mpv")
        print(f"       Or download from https://mpv.io/installation/")

    # ── 3. Configuration Directory ─────────────────────────────
    print("\n[Configuration Directory]")
    print(SECTION)
    print(f"  Config dir      : {SETTING_DIR}")
    print(f"  Exists          : {os.path.isdir(SETTING_DIR)}")
    print(f"  Setting file    : {Setting.setting_path}")
    print(f"  Setting exists  : {os.path.isfile(Setting.setting_path)}")

    if os.path.isdir(SETTING_DIR):
        try:
            entries = os.listdir(SETTING_DIR)
            print(f"  Contents ({len(entries)} entries):")
            for entry in sorted(entries):
                full = os.path.join(SETTING_DIR, entry)
                kind = "DIR " if os.path.isdir(full) else "FILE"
                size = ""
                if os.path.isfile(full):
                    try:
                        size = f"  ({os.path.getsize(full)} bytes)"
                    except OSError:
                        pass
                print(f"    [{kind}] {entry}{size}")
        except OSError as e:
            print(f"  >> Cannot list directory: {e}")

    # Print settings content (sanitized)
    if os.path.isfile(Setting.setting_path):
        print(f"\n  Settings content:")
        try:
            with open(Setting.setting_path, 'r') as f:
                for line in f:
                    print(f"    {line.rstrip()}")
        except Exception as e:
            print(f"    >> Cannot read: {e}")

    # ── 4. Network & Discovery ─────────────────────────────────
    print("\n[Network & Discovery]")
    print(SECTION)
    from .ssdp import SSDP_ADDR, SSDP_PORT

    print(f"  SSDP multicast  : {SSDP_ADDR}:{SSDP_PORT}")
    print(f"  Configured port : {Setting.get_port()} (0 = auto)")
    print(f"  Friendly name   : {Setting.get_friendly_name()}")
    print(f"  USN             : {Setting.get_usn()}")

    # Interfaces
    print(f"\n  Network interfaces (used for SSDP discovery):")
    try:
        ip_list = Setting.get_ip()
        if ip_list:
            for ip, mask in ip_list:
                print(f"    {ip}  netmask {mask}")
        else:
            print(f"    >> No usable interfaces found!")
    except Exception as e:
        print(f"    >> Error enumerating interfaces: {e}")

    # Blocked / additional interfaces from settings
    blocked = Setting.get(SettingProperty.Blocked_Interfaces, [])
    additional = Setting.get(SettingProperty.Additional_Interfaces, [])
    if blocked:
        print(f"  Blocked ifaces  : {blocked}")
    if additional:
        print(f"  Additional ifaces: {additional}")

    # Quick SSDP port bind test
    print(f"\n  SSDP port bind test ({SSDP_PORT}):")
    try:
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        test_sock.bind(('0.0.0.0', SSDP_PORT))
        test_sock.close()
        print(f"    Result: OK (port {SSDP_PORT} is available)")
    except OSError as e:
        print(f"    Result: FAILED ({e})")
        print(f"    >> SSDP requires port {SSDP_PORT}. Another process may be using it.")

    # Multicast membership test
    print(f"  Multicast join test ({SSDP_ADDR}):")
    try:
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        test_sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
        ip_list = Setting.get_ip()
        joined = 0
        for ip, mask in ip_list:
            try:
                mreq = socket.inet_aton(SSDP_ADDR) + socket.inet_aton(ip)
                test_sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                joined += 1
            except OSError:
                pass
        test_sock.close()
        total = len(ip_list) if ip_list else 0
        print(f"    Result: joined on {joined}/{total} interface(s)")
        if joined == 0 and total > 0:
            print(f"    >> Multicast join failed on all interfaces.")
            print(f"       This may prevent DLNA discovery from working.")
    except Exception as e:
        print(f"    Result: ERROR ({e})")

    # ── 5. Key Resources ───────────────────────────────────────
    print("\n[Key Resources]")
    print(SECTION)
    base = os.path.dirname(os.path.abspath(__file__))

    resources = {
        "xml/Description.xml":       "UPnP device description template",
        "xml/AVTransport.xml":        "AVTransport SCPD",
        "xml/ConnectionManager.xml":  "ConnectionManager SCPD",
        "xml/RenderingControl.xml":   "RenderingControl SCPD",
        "xml/SinkProtocolInfo.csv":   "DLNA protocol info",
        "xml/setting.html":           "Web settings page",
        "assets/icon.png":            "Application icon (PNG)",
        ".version":                   "Version file",
    }

    for rel_path, description in resources.items():
        full_path = os.path.join(base, rel_path)
        exists = os.path.isfile(full_path)
        status = "OK" if exists else "MISSING"
        print(f"  [{status:>7}] {rel_path:<35} {description}")

    # Plugin directories
    print(f"\n  Plugin directories:")
    for subdir in [RENDERER_DIR, PROTOCOL_DIR]:
        plugin_dir = os.path.join(SETTING_DIR, subdir)
        exists = os.path.isdir(plugin_dir)
        count = 0
        if exists:
            count = len([f for f in os.listdir(plugin_dir)
                         if f.endswith('.py') and f != '__init__.py'])
        status = "OK" if exists else "MISSING"
        print(f"    [{status:>7}] {plugin_dir}  ({count} plugin(s))")

    # ── 6. Python Dependencies ─────────────────────────────────
    print("\n[Python Dependencies]")
    print(SECTION)
    deps = [
        'cherrypy', 'lxml', 'netifaces', 'appdirs',
        'requests', 'pyperclip', 'PIL', 'pystray', 'rumps',
        'portend',
    ]
    for dep in deps:
        try:
            mod = __import__(dep)
            ver = getattr(mod, '__version__', getattr(mod, 'VERSION', '?'))
            loc = getattr(mod, '__file__', '?')
            print(f"  [     OK] {dep:<16} {str(ver):<16} {loc}")
        except ImportError:
            print(f"  [MISSING] {dep:<16} (not installed)")

    # ── 7. Log File ────────────────────────────────────────────
    print("\n[Log File]")
    print(SECTION)
    log_path = os.path.join(SETTING_DIR, 'macast.log')
    print(f"  Path            : {log_path}")
    print(f"  Exists          : {os.path.isfile(log_path)}")
    if os.path.isfile(log_path):
        try:
            size = os.path.getsize(log_path)
            print(f"  Size            : {size} bytes")
            if size > 0:
                print(f"  Last 10 lines   :")
                with open(log_path, 'r', errors='replace') as f:
                    lines = f.readlines()
                    for line in lines[-10:]:
                        print(f"    {line.rstrip()}")
        except OSError as e:
            print(f"  >> Cannot read: {e}")

    print(f"\n{LINE}")
    print(" End of diagnostic report")
    print(LINE)
