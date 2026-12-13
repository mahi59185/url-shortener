# M8 load-test comparison

| Metric | With Redis | Without Redis |
| --- | ---: | ---: |
| RPS | 10.01 | 10.01 |
| p50 latency | 9.16 ms | 8.92 ms |
| p95 latency | 12.16 ms | 13.09 ms |
| p99 latency | 15.06 ms | 19.35 ms |
| Unexpected response rate | 0.000% | 0.000% |

The two runs used the same k6 profile and three app replicas. These are single-laptop measurements: k6, Nginx, the app replicas, PostgreSQL, and Redis share the machine's CPU and resources, so contention can skew throughput and latency. See `NOTES.md` for machine details and exact commands.
