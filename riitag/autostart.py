"""Starts RiiTag-RPC in the background when the user logs in."""
import os
import plistlib
import sys
import tempfile

from .util import get_launch_command, is_bundled

NAME = 'RiiTag-RPC'
WINDOWS_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
MACOS_LABEL = 'de.t0g3pii.riitag-rpc'


class AutostartError(Exception):
    pass


def _is_temporary():
    """Windows runs programs inside of a ZIP file from a temporary folder."""
    if not is_bundled():
        return False

    temp_dir = os.path.realpath(tempfile.gettempdir())
    try:
        return os.path.commonpath([temp_dir, os.path.realpath(sys.executable)]) == temp_dir
    except ValueError:  # different drives
        return False


def _linux_file():
    config = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
    return os.path.join(config, 'autostart', 'riitag-rpc.desktop')


def _macos_file():
    return os.path.expanduser(f'~/Library/LaunchAgents/{MACOS_LABEL}.plist')


def _quote_desktop(argument):
    for char in '\\"`$':
        argument = argument.replace(char, '\\' + char)

    # Backslashes have to be escaped once more for the desktop file itself
    return '"' + argument.replace('\\', '\\\\').replace('%', '%%') + '"'


def _get_content():
    command = get_launch_command('--background')

    if sys.platform == 'win32':
        return ' '.join(f'"{argument}"' for argument in command)

    if sys.platform == 'darwin':
        return plistlib.dumps({
            'Label': MACOS_LABEL,
            'ProgramArguments': command,
            'RunAtLoad': True
        })

    return (
        '[Desktop Entry]\n'
        'Type=Application\n'
        f'Name={NAME}\n'
        f'Exec={" ".join(_quote_desktop(argument) for argument in command)}\n'
        'Terminal=false\n'
    ).encode()


def _read():
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_KEY) as key:
                return winreg.QueryValueEx(key, NAME)[0]
        except FileNotFoundError:
            return None

    try:
        with open(_macos_file() if sys.platform == 'darwin' else _linux_file(), 'rb') as file:
            return file.read()
    except FileNotFoundError:
        return None


def is_enabled():
    try:
        return _read() is not None
    except OSError:
        return False


def enable():
    if _is_temporary():
        raise AutostartError(
            'RiiTag-RPC is running from a temporary folder.\n'
            'Please extract it from the ZIP file first and\n'
            'move it to a folder where it can stay.'
        )

    content = _get_content()
    try:
        if sys.platform == 'win32':
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, WINDOWS_KEY) as key:
                winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, content)
            return

        path = _macos_file() if sys.platform == 'darwin' else _linux_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as file:
            file.write(content)
    except OSError as error:
        raise AutostartError(f'Could not change the autostart:\n{error}') from error


def disable():
    try:
        if sys.platform == 'win32':
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, NAME)
        else:
            os.remove(_macos_file() if sys.platform == 'darwin' else _linux_file())
    except FileNotFoundError:
        pass
    except OSError as error:
        raise AutostartError(f'Could not change the autostart:\n{error}') from error


def update_path():
    """Repairs the autostart if the app was moved or replaced by an update."""
    try:
        if is_bundled() and _read() not in (None, _get_content()):
            enable()
    except (AutostartError, OSError):
        pass
