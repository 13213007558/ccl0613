# Configuration

Open the [development shell](../../concepts/development-shell.md), which includes all the tools needed:

```sh
nix develop
```

## Preview changes (optional)

Before applying any modifications you can preview which files will be affected:

```sh
./scripts/configure --dry-run
```

This runs the same interactive prompts but does **not** edit any files. It prints a human-readable summary grouped by category (domain, seed repo URL, time zone, etc.), listing every tracked file that would be touched.

For machine-readable output — useful for CI validation or scripting — add `--format json`:

```sh
./scripts/configure --dry-run --format json
```

The JSON output contains one entry per replacement category with the pattern, replacement value, and affected file list, plus a `total_files` count.

There is also a Makefile shortcut:

```sh
make configure-dry-run
```

## Apply configuration

Run the following script to configure the homelab:

```sh
make configure
```

!!! example

    <!-- TODO update example input -->

    ```
    Text editor (nvim):
    Enter seed repo (github.com/khuedoan/homelab): github.com/example/homelab
    Enter your domain (khuedoan.com): example.com
    ```

It will prompt you to edit the inventory:

- IP address: the desired one, not the current one, since your servers have no operating system installed yet
- Disk: based on `/dev/$DISK`, in my case it's `sda`, but yours can be `sdb`, `nvme0n1`...
- Network interface: usually it's `eth0`, mine is `eno1`
- MAC address: the **lowercase, colon separated** MAC address of the above network interface

!!! example

    ```yaml title="metal/inventories/prod.yml"
    --8<--
    metal/inventories/prod.yml
    --8<--
    ```

At the end it will show what has changed. After examining the diff, commit and push the changes.
