err-storage-firebase
====================

*This is a storage plugin for [Errbot](https://errbot.io/)
that uses [Firebase Realtime Database](https://firebase.google.com/docs/database)
for persistent storage.*


Installation
------------

### Using `pip` (entry point package)

```bash
pip install git+https://github.com/errbotio/err-storage-firebase.git
```

Errbot will automatically discover the storage plugin via the `errbot.backend_plugins` entry point.

### Using `BOT_EXTRA_STORAGE_PLUGINS_DIR`

Clone the repository and install its dependencies:

```bash
mkdir -p /path/to/err-storage
cd /path/to/err-storage
git clone https://github.com/errbotio/err-storage-firebase.git
pip install -r err-storage-firebase/requirements.txt
```

Then point `BOT_EXTRA_STORAGE_PLUGINS_DIR` to the directory in your `config.py`:

```python
BOT_EXTRA_STORAGE_PLUGINS_DIR = "/path/to/err-storage"
```


Configuration & Usage
---------------------

Configure Errbot to use the `Firebase` storage backend in your `config.py`:

```python
STORAGE = "Firebase"
STORAGE_CONFIG = {
    "data_url": "https://your-project-default-rtdb.firebaseio.com/",
    "secret": "your-auth-token-or-database-secret",
    # Optional: HTTP request timeout in seconds (default: 30)
    # "timeout": 30,
}
```

- `data_url` (required): The URL of your Firebase Realtime Database instance.
- `secret` (optional): Authentication token or legacy database secret passed via the `auth` query parameter. Omit when connecting to an unauthenticated local Firebase Emulator.
- `timeout` (optional): HTTP request timeout in seconds (defaults to `30`).

Start your bot in text mode to verify the configuration:

```bash
errbot -T
```

If you want to migrate from local storage to Firebase, back up your data with `STORAGE` commented out, then restore it with `STORAGE = "Firebase"` enabled.


Testing & Development
---------------------

Requires Python 3.12 or newer.

1. Create a virtual environment and install the plugin with development dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install ".[dev]"
   ```

2. Run the test suite:

   ```bash
   pytest -v
   ```

3. Run linting, import sorting, and formatting checks (or install the git pre-commit hook):

   ```bash
   ruff check .
   ruff format --check .
   ```

   To run checks automatically before every commit:

   ```bash
   pre-commit install
   pre-commit run --all-files
   ```
