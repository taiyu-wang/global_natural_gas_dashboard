# Security and Secret Handling

## Local credentials

Runtime credentials must be stored in one of these locations:

1. shell environment variables,
2. the ignored local file `.streamlit/secrets.toml`, or
3. the hosting platform's encrypted secret manager.

Supported or reserved variable names:

- `GIE_API_KEY`
- `EIA_API_KEY`
- `ENTSOE_API_KEY`

Never put real values in source code, notebooks, CSV files, documentation,
screenshots, issues, pull requests, or committed configuration.

## Before pushing

Run:

```bash
git status --short --ignored
python scripts/check_secrets.py
```

The scanner checks publishable files against locally configured secret values
without printing those values. It also detects suspicious credential
assignments. Placeholder values in example files are acceptable; real
credentials are not.

Verify that local secret files are ignored:

```bash
git check-ignore -v .streamlit/secrets.toml .env
```

## If a credential is exposed

1. Revoke or rotate it at the provider immediately.
2. Remove it from the working tree.
3. Purge it from Git history before publishing.
4. Replace it with an environment-variable lookup.

Deleting a key from the latest commit is not sufficient once it has entered
Git history.
