# Deployment Notes

## Fubon Neo SDK wheel

The Fubon Neo SDK wheel must not be committed to git.

Long-term deployment should use CI-built Docker images:

1. CI downloads the official Linux Fubon Neo SDK wheel.
2. CI verifies the wheel checksum.
3. CI installs the wheel during the worker image build.
4. CI pushes the built worker image to the container registry.
5. Production servers deploy by pulling the prebuilt image.

Production servers should not rely on a manually copied local `.whl` file.

Recommended configuration names for the future CI pipeline:

```text
FUBON_NEO_WHEEL_URL
FUBON_NEO_WHEEL_SHA256
```

Keep these out of git:

```text
.env
certs/*.p12
fubon_neo-*.whl
fubon_neo-*.zip
```

The `.p12` certificate is secret material. The SDK wheel is not a secret, but it is a platform-specific binary artifact and should live in CI/artifact storage rather than the repository.
