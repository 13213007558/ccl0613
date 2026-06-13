# User onboarding

=== "For user"

    ## Create user

    Ask an admin to create your account, provide the following information:

    - [ ] Full name (John Doe)
    - [ ] Select a username (`johndoe`)
    - [ ] Email address (`johndoe@example.com`)

    ## Install companion apps

    For all users:

    - [ ] A password manager (I personally recommend [Bitwarden](https://bitwarden.com/download))
    - [ ] A [Matrix chat client](https://matrix.org/clients) (optional, you can use the web version)

    For technical users:

    - [ ] [Docker](https://docs.docker.com/engine/install)
    - [ ] [Nix](https://nixos.org/download) and [direnv](https://direnv.net) (optional, but highly recommended)
    - [ ] [Lens](https://k8slens.dev) (optional, you can use the included `kubectl` or `k9s` command in the tools container)

=== "For admin"

    Run the onboarding CLI:

    ```sh
    ./scripts/onboard-user johndoe "John Doe" "johndoe@example.com"
    ```

    This provisions the account in Kanidm and writes an **onboarding delivery package**
    to `onboarding/johndoe-<timestamp>.md` and `.json`. Send the package to whoever
    requested the account so they can confirm the details, then have the new user scan
    the QR code or follow the credential reset link it contains to set up passkeys or
    password + TOTP.

    !!! warning

        The package contains a credential **reset link**. The `onboarding/` directory
        is gitignored — share the link only with the new user.

    Useful options:

    - `--format md|json|both` — package format (default: `both`).
    - `--group editor` — add the user to extra groups (repeatable).
    - `--output PATH` — write to a directory, a file basename, or `-` for stdout.
    - `--dry-run` — preview the package without touching the cluster.

    Run `./scripts/onboard-user --help` for the full list of options.
