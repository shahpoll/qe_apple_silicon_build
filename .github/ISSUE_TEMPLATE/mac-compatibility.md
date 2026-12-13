---
name: Mac installation report
about: Record a successful installation or a specific failure on a new Mac
title: "Mac installation report"
---

## Environment

- Manager tag or checkout revision and package SHA-256
- Chip, memory, macOS version and build, output of `uname -m`
- Existing developer tools or fresh setup, Python, CMake, Fortran, Open MPI, BLAS and FFTW versions
- Free space, first download or reused cache, approximate setup and build time

## What happened

- Result of `doctor --deep`
- Fetch result, changes needed and retries
- Build profile, job count and final installation state
- Two-rank smoke result, observed MPI ranks and energy in Ry/cell
- Full core result and observed 1/2/4 ranks, if run
- Activation or rollback result, if requested
- First failed stage, typed reason and smallest relevant log excerpt

Remove identifying details, credentials and private paths. Keep the original run directory locally. A partial or failed run is useful evidence.
