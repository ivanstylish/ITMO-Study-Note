# JMeter business verification

| Plan | Samples | HTTP 4xx/5xx | Business errors | Mean ms | Requests/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01-crud | 32 | 0 | 0 | 31.56 | 26.51 |
| 02-conflicts | 24 | 3 | 0 | 25.88 | 25.78 |
| 03-uniqueness | 60 | 7 | 0 | 23.7 | 39.97 |
| 04-import | 40 | 4 | 0 | 26.27 | 27.25 |

See each plan's database-and-http.json for HTTP codes and final database state.
