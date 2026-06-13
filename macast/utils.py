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
import shutil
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
# Schema version of the on-disk settings file. Bump this whenever the shape of
# the saved config changes and register a migration in CONFIG_MIGRATIONS below.
# This is unrelated to the application version read from the '.version' file.
CONFIG_VERSION = 1
CONFIG_VERSION_KEY = "__config_version__"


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


def _migrate_to_v1(setting):
    """Upgrade a legacy (unversioned) config to schema version 1.

    Legacy configs are flat ``{SettingProperty.name: value}`` dicts that are
    already in the v1 shape, so no field changes are required here. This is the
    anchor of the migration chain: future migrations (v1 -> v2, ...) use the
    same signature -- transform ``setting`` in place and return it.
    """
    return setting


# Maps a *target* schema version to the function that upgrades a config from
# the previous version up to it. To add a migration: bump CONFIG_VERSION and
# register the next function here (e.g. ``2: _migrate_to_v2``).
CONFIG_MIGRATIONS = {
    1: _migrate_to_v1,
}


class Setting:
    setting = {}
    version = None
    config_version = None
    setting_path = os.path.join(SETTING_DIR, "macast_setting.json")
    last_ip = None
    base_path = None
    friendly_name = "Macast({})".format(platform.node())
    temp_friendly_name = None
    mpv_default_path = 'mpv'

    @staticmethod
    def save():
        """Save user settings to disk atomically, keeping a backup.

        The settings are written to a temporary file which is then atomically
        swapped in via ``os.replace``. This prevents a crash mid-write from
        truncating (and thus corrupting) the config. The previous good file is
        copied to ``<setting>.bak`` first, giving one level of undo.
        """
        if not os.path.exists(SETTING_DIR):
            os.makedirs(SETTING_DIR)
        # Persist the schema version next to the settings without polluting the
        # in-memory dict the rest of the app (and the web UI) operates on.
        if Setting.config_version is None:
            Setting.config_version = CONFIG_VERSION
        data = dict(Setting.setting)
        data[CONFIG_VERSION_KEY] = Setting.config_version
        tmp_path = Setting.setting_path + '.tmp'
        with open(tmp_path, "w") as f:
            json.dump(obj=data, fp=f, sort_keys=True, indent=4)
            f.flush()
            os.fsync(f.fileno())
        Setting._backup_file('.bak')
        os.replace(tmp_path, Setting.setting_path)

    @staticmethod
    def load():
        """Load user settings, migrating old configs and guarding corruption.

        Old (unversioned or lower-version) configs are migrated up to
        ``CONFIG_VERSION``. A config that fails to parse is moved aside instead
        of being silently overwritten, so the user can recover it.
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
                # Fresh install: start at the current schema version.
                Setting.setting = {}
                Setting.config_version = CONFIG_VERSION
            else:
                try:
                    with open(Setting.setting_path, "r") as f:
                        Setting.setting = json.load(fp=f)
                except Exception as e:
                    # Corrupt / hand-broken JSON. Preserve it instead of
                    # silently overwriting, then continue with defaults.
                    quarantine = Setting._quarantine_corrupt_file()
                    logger.error(
                        "Failed to parse config '%s': %s. The broken file was "
                        "kept at '%s'; a previous good copy may also exist at "
                        "'%s'. Starting with default settings.",
                        Setting.setting_path, e, quarantine,
                        Setting.setting_path + '.bak')
                    Setting.setting = {}
                    Setting.config_version = CONFIG_VERSION
                else:
                    # Keep the schema version out of the user-facing dict so it
                    # never leaks into the editable web UI settings.
                    stored = Setting.setting.pop(CONFIG_VERSION_KEY, 0)
                    try:
                        stored = int(stored)
                    except (TypeError, ValueError):
                        stored = 0
                    Setting.config_version = stored
                    if stored < CONFIG_VERSION:
                        Setting._migrate_setting(stored)
                    elif stored > CONFIG_VERSION:
                        # Written by a newer Macast: don't downgrade or clobber
                        # it. Unknown keys survive because save() dumps the
                        # whole dict back out.
                        logger.warning(
                            "Config version %s is newer than supported %s; "
                            "loading as-is without migration.",
                            stored, CONFIG_VERSION)
        return Setting.setting

    @staticmethod
    def reload():
        Setting.setting = None
        Setting.load()

    @staticmethod
    def _backup_file(suffix):
        """Copy the current setting file to ``setting_path + suffix``.

        Best effort: a failed backup must never break settings handling.
        Returns the backup path, or None if there was nothing to copy.
        """
        src = Setting.setting_path
        if not os.path.exists(src):
            return None
        dst = src + suffix
        try:
            shutil.copy2(src, dst)
            return dst
        except Exception as e:
            logger.error("Failed to back up config to '%s': %s", dst, e)
            return None

    @staticmethod
    def _quarantine_corrupt_file():
        """Move an unreadable config aside so it is never silently overwritten.

        Returns the quarantine path, or None if there was nothing to move or
        the move failed.
        """
        src = Setting.setting_path
        if not os.path.exists(src):
            return None
        dst = "{}.corrupt-{}".format(src, time.strftime("%Y%m%d%H%M%S"))
        try:
            os.replace(src, dst)
            return dst
        except Exception as e:
            logger.error("Failed to quarantine corrupt config '%s': %s", src, e)
            return None

    @staticmethod
    def _migrate_setting(from_version):
        """Upgrade ``Setting.setting`` in place from ``from_version`` to
        ``CONFIG_VERSION``, backing up the original first and persisting the
        result. Returns True if any migration ran.
        """
        if from_version >= CONFIG_VERSION:
            return False
        # Snapshot the pre-migration config so it stays recoverable.
        Setting._backup_file('.bak')
        for target in range(from_version + 1, CONFIG_VERSION + 1):
            migrate = CONFIG_MIGRATIONS.get(target)
            if migrate is None:
                continue
            logger.info("Migrating config schema to version %s", target)
            Setting.setting = migrate(Setting.setting)
        Setting.config_version = CONFIG_VERSION
        Setting.save()
        return True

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
