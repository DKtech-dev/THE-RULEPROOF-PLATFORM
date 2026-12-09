#!/usr/bin/env python3
"""E6-A1 ρ pass (registry): exp_optc_fp.py unchanged, except that the saved least repairs are
loaded one unit at a time.

``least_match.load_dir`` unpickles every saved repair at once. For the 362 files of the five E2
v3 shards (210 MB compressed) that needed 12.7 GB and the pass was killed by the kernel's
out-of-memory handler. Here ``load_dir`` returns a lazy map. It indexes the files once, loading
one file at a time to read its key. ``items()`` then yields each unit with its repairs, loads
them when the unit is reached and drops them when the next unit is loaded. The same files, the
same ``SavedRepair`` objects and the same order of units as ``load_dir`` (sorted file names,
grouped by key in first-seen order). Detection logic is not touched.

  python e6a1_rho_lazy.py <exp_optc_fp.py arguments>
"""
import glob
import gzip
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_optc_fp
import least_match as lm


class LazySaved:
    def __init__(self, dirname):
        self._files = {}
        for fn in sorted(glob.glob(os.path.join(dirname, "*.pkl.gz"))):
            r = _load(fn)
            k = (r.key[0], r.key[1], r.tool, r.profile)
            self._files.setdefault(k, []).append(fn)
            del r
        print(f"lazy least index: {sum(map(len, self._files.values()))} files, "
              f"{len(self._files)} units", flush=True)

    def __len__(self):
        return len(self._files)

    def __iter__(self):
        return iter(self._files)

    def keys(self):
        return self._files.keys()

    def __getitem__(self, k):
        return [_load(fn) for fn in self._files[k]]

    def items(self):
        for k in self._files:
            yield k, self[k]


def _load(fn):
    with gzip.open(fn, "rb") as fh:
        return lm.SavedRepair(pickle.load(fh))


lm.load_dir = LazySaved

if __name__ == "__main__":
    exp_optc_fp.main()
