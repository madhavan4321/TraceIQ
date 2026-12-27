# Core performance benchmarks

`benchmark_workflows.py` measures the main data paths separately and saves raw,
versioned JSON. It covers CSV snapshot capture and hashing, CSV-to-Parquet staging,
Parquet reread/profile, a group-by, a keyed join, and a full keyed investigation.
CSV fixture generation is deterministic and excluded from operation timings.

Run from the repository root after installing `traceiq-core`:

```powershell
python -m pip install -e packages/traceiq-core
python packages/traceiq-core/benchmarks/benchmark_workflows.py
```

Choose row counts and scale the CSV size with a deterministic payload:

```powershell
python packages/traceiq-core/benchmarks/benchmark_workflows.py --rows 100000 500000 --payload-width 1000
```

Each dataset row gets the requested number of extra payload characters. The actual
input byte counts are written to the result; use them to select a target tier. By
default, every run writes a new `benchmark-<run-id>.json` under `results/`. Use
`--output PATH` to choose another location. Results include the schema version, Git
revision, software and machine details, dimensions, byte counts, elapsed time, and
sampled peak working set for each operation.

## Initial conservative run

The first run used 100,000 rows per dataset and no extra payload. Each CSV was about
2.87 MB, so this is a small smoke workload rather than the plan's suggested 100 MB
small tier. It ran on Windows 11, Python 3.13.9, Polars 1.44.2, an 8-logical-CPU
Intel processor, and a machine reporting 7.75 GiB of physical memory. Recorded times:

| Operation | Elapsed | Sampled peak working set |
| --- | ---: | ---: |
| CSV snapshot capture and hash | 0.034 s | 54.0 MB |
| Stage two CSVs to Parquet | 0.177 s | 95.3 MB |
| Parquet reread and profile | 0.051 s | 129.2 MB |
| Parquet group-by | 0.005 s | 131.8 MB |
| Parquet keyed join | 0.027 s | 139.5 MB |
| End-to-end keyed investigation | 0.297 s | 207.8 MB |

Raw measurements are in
[`results/benchmark-8e04ad6bf32b45609d6e6fb9908b100f.json`](results/benchmark-8e04ad6bf32b45609d6e6fb9908b100f.json).
This is one run, with uncontrolled operating-system file cache. It is not sufficient
to set production size or concurrency limits. The sampled working-set monitor runs
every 10 ms and can miss short peaks; the non-Windows fallback reports the process
high-water RSS instead. See the larger measured tier below; do not infer safety for
larger files or concurrent investigations from either run.

## First size tier: approximately 100 MB per CSV

Two runs used 100,000 rows per dataset and `--payload-width 1000`. Each CSV was
102,867,921 bytes (about 102.9 MB); both inputs together were about 205.7 MB. The
machine reported 8,317,952,000 bytes (about 8 GiB) of physical memory. Results:

| Operation | Run 1 elapsed / peak | Run 2 elapsed / peak |
| --- | ---: | ---: |
| CSV snapshot capture and hash | 0.928 s / 55.1 MB | 0.693 s / 55.1 MB |
| Stage two CSVs to Parquet | 1.531 s / 549.3 MB | 1.257 s / 540.8 MB |
| Parquet reread and profile | 0.160 s / 630.5 MB | 0.174 s / 577.9 MB |
| Parquet group-by | 0.008 s / 630.6 MB | 0.008 s / 578.5 MB |
| Parquet keyed join | 0.037 s / 631.4 MB | 0.030 s / 579.5 MB |
| End-to-end keyed investigation | 3.043 s / 967.5 MB | 1.790 s / 996.9 MB |

The end-to-end operation peaked at roughly 968 MB in the first run and 997 MB in the
second. These are sampled process working-set peaks, not incremental memory for the
operation. The noticeable timing and memory variation also shows why these figures are
not capacity guarantees. Raw results: [`run 1`](results/benchmark-1c1bccdef7914b89bd2462022648ffa6.json)
and [`run 2`](results/benchmark-7796c52086314b45ba5edac96fd3456b.json).

The 500 MB and 1 GB tiers were **not run**: the approximately 100 MB-per-file tier
already approached 1 GB of working set on this 8 GiB machine. Do not extrapolate to
larger files or concurrent investigations without a machine with sufficient headroom
and a measured run. Production size and concurrency limits remain unset.
