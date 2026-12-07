"""Duct Studio: a local web tool for building and reviewing the 3D model of the kiln exhaust duct."""
import os

# OpenBLAS can fail to allocate its per-thread buffers when numpy loads (seen on the owner's laptop while reading
# the scan). Duct Studio's maths is small, so one thread is enough. This must run before numpy is first imported.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
