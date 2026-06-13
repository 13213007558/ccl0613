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

    ## Run the onboarding script

    The `scripts/onboard-user` CLI creates the user account in Kanidm and generates
    a delivery package you can send to a manager for confirmation.

    ```sh
    ./scripts/onboard-user johndoe "John Doe" "johndoe@example.com"
    ```

    ### Options

    | Option | Description | Default |
    |---|---|---|
    | `--groups GROUPS` | Comma-separated list of groups | `editor` |
    | `--format {terminal,markdown,json}` | Output format for the delivery package | `terminal` |
    | `--output FILE` | Write the delivery package to a file | stdout |
    | `--kanidm-host HOST` | Kanidm server hostname | auto-detected from cluster |
    | `--dry-run` | Preview actions without executing | off |

    ### Generate a delivery package

    Produce a Markdown or JSON file to send to a manager:

    ```sh
    # Markdown delivery package
    ./scripts/onboard-user --format markdown --output onboarding-johndoe.md \
        johndoe "John Doe" "johndoe@example.com"

    # JSON delivery package
    ./scripts/onboard-user --format json --output onboarding-johndoe.json \
        johndoe "John Doe" "johndoe@example.com"
    ```

    ### Assign custom groups

    ```sh
    ./scripts/onboard-user --groups "editor,developers" \
        johndoe "John Doe" "johndoe@example.com"
    ```

    ### Preview without making changes

    ```sh
    ./scripts/onboard-user --dry-run johndoe "John Doe" "johndoe@example.com"
    ```

    ## Set up credentials

    Let the user scan the QR code or follow the reset link to set up passkeys or password + TOTP.
