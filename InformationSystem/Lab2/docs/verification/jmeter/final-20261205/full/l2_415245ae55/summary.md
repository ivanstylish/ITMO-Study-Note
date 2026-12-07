# JMeter business verification

| Plan | Samples | HTTP 4xx/5xx | Business errors | Mean ms | Requests/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01-crud | 32 | 0 | 0 | 31.59 | 27.83 |
| 02-conflicts | 24 | 3 | 0 | 23.5 | 24.97 |
| 03-uniqueness | 60 | 7 | 0 | 24.23 | 39.89 |
| 04-import | 40 | 4 | 0 | 26.48 | 28.01 |

See each plan's database-and-http.json for HTTP codes and final database state.
