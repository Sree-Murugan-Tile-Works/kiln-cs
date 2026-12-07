"""Scan Studio: a local web tool to view the Poly scan of the duct, place it, mark P1 / P2 and measure the cross-section."""
import os

# OpenBLAS can fail to allocate its per-thread buffers when numpy loads (seen on the owner's laptop while reading
# the scan). The maths here is small, so one thread is enough. This must run before numpy is first imported.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
