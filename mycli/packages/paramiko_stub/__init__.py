from __future__ import annotations

from textwrap import dedent


_PARAMIKO_MISSING_MESSAGE = dedent("""\
    To enable certain SSH features you need to install ssh extras:

        pip install 'mycli[ssh]'

    or

        pip install paramiko sshtunnel

    This is required for the following command-line arguments:

        --list-ssh-config
        --ssh-config-host
        --ssh-host
""")


class Paramiko:
    def __getattr__(self, name: str) -> None:
        from mycli.packages.ssh_utils import SSHConfigError

        raise SSHConfigError(_PARAMIKO_MISSING_MESSAGE)


paramiko = Paramiko()
