# JMeter business verification

| Plan | Samples | HTTP 4xx/5xx | Business errors | Mean ms | Requests/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01-crud | 32 | 0 | 0 | 24.0 | 32.0 |
| 02-conflicts | 24 | 3 | 0 | 22.75 | 27.91 |
| 03-uniqueness | 60 | 7 | 0 | 23.03 | 41.38 |
| 04-import | 40 | 4 | 0 | 23.43 | 29.18 |

See each plan's database-and-http.json for HTTP codes and final database state.
