# Contributing

Building a wheel from source also requires a current stable Rust toolchain (`cargo`).

Build release wheels from the portable sdist. On a Mac with both Rust targets and the SDK, set `HANAPI_CARGO_TARGET` to `aarch64-apple-darwin` or `x86_64-apple-darwin` before `uv build --wheel`. Run the install smoke on the matching architecture. For Linux, the Hatch wheel is an intermediate (including `HANAPI_CARGO_TARGET=x86_64-unknown-linux-gnu` with a matching cross-linker and sysroot): inspect it with `auditwheel show` and repair it to the supported `manylinux` tag before upload. Do not relabel an unverified wheel or upload a plain `linux_*` wheel. to hanapi

## Before you start

Use the [issue forms](https://github.com/elfenomenokim/hanapi/issues/new/choose)
to report a bug or discuss a new provider before writing an adapter.
Give a short question, the command you ran, the result and what you expected.
For a new dataset, link the issuer's API reference and terms.

Never post a key, a request URL containing a key, or a private record.
For a security problem, follow [SECURITY.md](SECURITY.md) instead.
Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## Set up

Use Python 3.10 or newer. In a POSIX shell, run:

```sh
git clone https://github.com/elfenomenokim/hanapi.git
cd hanapi
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[mcp]'
python -m unittest discover -s tests -v
```

Tests run the installed package. Reinstall after changing code or registries.
Use `uv build` to check the wheel and source distribution.
Tests must work offline without provider credentials.

## What makes a good patch

- Reproduce the failure with a small synthetic fixture, not a real account.
- Include a test for the change and a line under Unreleased in [CHANGELOG.md](CHANGELOG.md).
- Check that examples still parse and update both READMEs for visible changes.
- Keep source links, KST dates and partial-result warnings in the output.
- List Python versions, platforms and provider calls you could not check.
