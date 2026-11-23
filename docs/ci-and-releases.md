# CI and releases

The GitHub Actions workflow tests each distro and architecture with the pinned PyPI runtime
and a wheel built from the upstream `livekit/livekit-wakeword` main branch.
It also smoke-tests the runtime image.

Pushing a `v*` tag publishes one multi-architecture image tag per distro to
`ghcr.io/<owner>/<repository>` after the tests pass. The workflow then pulls and smoke-tests
each published image on both architectures. If users must pull the image without signing in,
set the GHCR package visibility to public.
