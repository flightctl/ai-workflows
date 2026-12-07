# Design: Image Build Pipeline — SCAN-PILOT-02

## Purpose

Define the architecture for the container image build pipeline that
produces device OS images from source manifests.

## Architecture

The build pipeline runs as a set of Kubernetes jobs orchestrated by a
custom controller. Each job pulls a source manifest, runs the image
build, and pushes the result to the internal registry.

### Components

- **Build Controller** — watches for new manifests and creates build jobs
- **Builder Pod** — executes the image build using Buildah
- **Registry** — stores completed images; uses the existing Harbor
  deployment
- **Notifier** — sends build status updates to the fleet management API

### Data Flow

1. A new manifest is committed to the source repository.
2. The Build Controller detects the commit via webhook.
3. A Builder Pod is scheduled with the manifest reference.
4. The Builder Pod pulls the manifest, builds the image, and pushes to
   the Registry.
5. The Notifier reports build completion to the fleet management API.

## Security Considerations

- Builder Pods run as non-root with a read-only root filesystem.
- Registry access requires a service account token scoped to push-only.
- Build manifests are validated against a schema before execution.

## Open Items

- Decide on retention policy for old images in the Registry.
- Determine whether multi-arch builds are in scope for the initial
  release.
