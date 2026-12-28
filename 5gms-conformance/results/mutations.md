# Mutation checks

A test that cannot fail proves nothing. Each line makes one component wrong in one way that a clause forbids (in a scratch copy of the component or through its own configuration; the repositories are not touched), runs the steps that cover it and records which check failed. Written by `run.sh --mutations` from the real runs.

| Mutation | Component | How the component was made wrong | Steps run | Unmutated run | Check that failed (expected) | Result |
|---|---|---|---|---|---|---|
| `af-canonical-name-from-host` | Media AF | the Media AF takes the canonical domain name from the host of the Media AS instead of the rule of the clause (its own configuration switch canonicalDomainNameFromAsHost set to true, in a copy of maf.yaml) | content-hosting | content-hosting pass | `s3.canonical.main` in step content-hosting: the canonical domain name of the distribution dist.main is {modifiedDistributionId}.{modifiedExternalServiceId}.ms.as.3gppservices.org with every period replace | caught |
| `as-destroyed-is-404` | Media AS | a Content Hosting Configuration or Server Certificate that was destroyed is answered 404 instead of 410 (copy of the Media AS, one status code changed) | destroy-hosting | destroy-hosting pass | `d.as.gone` in step destroy-hosting: a request for a Content Hosting Configuration that was destroyed is answered by the Media AS with 410 (Gone) and a ProblemDetails document | caught |
| `as-never-caches` | Media AS | the caching time-to-live of the caching configuration is written as 0 s in the OpenResty configuration, so nothing stays in the cache (copy of the Media AS) | m4-delivery | m4-delivery pass | `s4.cached` in step m4-delivery: ingested media resources are cached until the caching time-to-live period has been exceeded: the Origin sees no second request | caught |
| `as-purge-keeps-entries` | Media AS | the purge counts the matching cache entries and answers as before, but does not delete the cache files (copy of the Media AS, one statement replaced by pass) | purge | purge pass | `p.refetch` in step purge: a request at M4 for a purged media resource triggers the fetching of the current version from the Origin at M2: the new bytes, and one request at the Origin | caught |
| `provider-purge-key` | Media Application Provider | the purge command sends the key regex instead of the key pattern in its application/x-www-form-urlencoded body (copy of the Provider, one word changed) | purge | purge pass | `p.request` in step purge: the purge is an HTTP POST to the purge sub-resource of the Content Hosting Configuration, with the body encoded as application/x-www-form-urlencoded: the key pa | caught |

5 of 5 mutations caught.

`af-canonical-name-from-host` also failed: `s3.baseurl.main`; `s3.baseurl.secure`
`as-destroyed-is-404` also failed: `d.as.put-gone`; `d.as.purge-gone`
`as-purge-keeps-entries` also failed: `p.recached`; `p.others-kept`; `p.none`
`provider-purge-key` also failed: `p.exit`; `p.as.request`; `p.as.status`; `p.count`; `p.refetch`; `p.recached`; `p.others-kept`; `p.none`
