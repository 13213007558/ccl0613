try:
    import paramiko
except ImportError:
    from mycli.packages.paramiko_stub import paramiko  # type: ignore[no-redef]


class SSHConfigError(Exception):
    """Raised when an SSH configuration file cannot be read or parsed."""


def read_ssh_config(ssh_config_path: str):
    ssh_config = paramiko.config.SSHConfig()
    try:
        with open(ssh_config_path) as f:
            ssh_config.parse(f)
    except SSHConfigError:
        raise
    except FileNotFoundError as e:
        raise SSHConfigError(str(e)) from e
    # Paramiko prior to version 2.7 raises Exception on parse errors.
    # In 2.7 it has become paramiko.ssh_exception.SSHException,
    # but let's catch everything for compatibility
    except Exception as err:
        raise SSHConfigError(f"Could not parse SSH configuration file {ssh_config_path}:\n{err} ") from err
    else:
        return ssh_config
