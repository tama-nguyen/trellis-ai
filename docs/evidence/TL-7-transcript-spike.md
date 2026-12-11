# TL-7 spike: fetching YouTube captions with `youtube-transcript-api`

Date: 2026-12-10. Library: `youtube-transcript-api` **1.2.6** (latest on PyPI that day), Python 3.12,
throwaway venv outside the repo. Run from one residential IP, no proxy, no cookies.

Purpose: decide whether the library can back the `video-transcript` worker, and which of its
exceptions map to which `failureCode` of the backend contract.

## Sample

32 videos: the two Blender films (`R6MlUcmOul8`, `eRsGyueVLvQ`) and 30 found through YouTube search
filtered to Creative Commons or "subtitles", across en, vi, ja, ko, zh, es. Per video: list the tracks,
fetch the preferred one (manual first, else generated), then try `translate('vi')` (`'en'` for vi tracks).

| Language of the picked track | Videos | Tracks offered (examples) |
| --- | --- | --- |
| en (manual 6, generated 5) | 11 | |
| vi (manual 1, generated 2) | 3 | |
| ja (manual 1, generated 3) | 4 | |
| ko (generated) | 4 | no manual track |
| es (manual 1, generated 3) | 4 | |
| zh (manual 1) | 1 | |
| ar / sq (first of the manual tracks of the two Blender films, 28 and 29 languages) | 2 | |
| no track at all (`TranscriptsDisabled`, all zh search hits) | 3 | |

## Results

| Step | Result |
| --- | --- |
| List tracks | 32/32 answered. 29 had tracks, 3 `TranscriptsDisabled`. Latency median 0.58 s, max 1.62 s |
| Fetch the picked track | **29/29 succeeded** (9 to 3265 segments). Latency median 0.10 s, max 0.20 s |
| Translate to `vi` | **0 successes** (see below) |

Translation, the part that decides the design:

* Which targets a track offers differs per track: the ja, es and zh tracks of this sample offered only
  `en`, so `translate('vi')` raised `TranslationLanguageNotAvailable`. The ko generated tracks raised
  `NotTranslatable`. Only the English tracks offered `vi`.
* Every `translate('vi')` on a track that offered it raised `IpBlocked`, from the first call of the run,
  while plain caption fetches from the same IP kept succeeding (29 in a row). The translated
  timed-text URL is rate-limited separately and sooner.
* After roughly 70 caption/translation requests in about ten minutes the plain fetch also started
  returning `IpBlocked` (HTTP 429 from the timed-text endpoint) and had not recovered 10 minutes later;
  listing tracks (the player request) kept working. The block is on the timed-text endpoint, not on
  the video page.

So on a residential IP: tracks and captions are reliable and fast; translation through YouTube is
not dependable even for a handful of requests, and sustained use needs a proxy (decision D6) or a
translation service of our own. This was **not** measured from a server or datacenter IP; repeat the
run there once a proxy provider is chosen.

## Exceptions and the worker's mapping

| Library exception | Seen | Meaning | Worker action |
| --- | --- | --- | --- |
| `TranscriptsDisabled` | yes (3) | uploader disabled captions | FAILED `NO_CAPTIONS` |
| `NoTranscriptFound` | yes | `find_transcript` found no such language | worker selects itself: no tracks `NO_CAPTIONS`, tracks but not this language `LANGUAGE_UNAVAILABLE` |
| `VideoUnavailable` | yes (made-up and removed ids) | gone or private | FAILED `VIDEO_UNAVAILABLE` |
| `InvalidVideoId` | no | id is not 11 chars | FAILED `VIDEO_UNAVAILABLE` |
| `VideoUnplayable` | yes ("We're processing this video") | playability error with a reason text | reason mentions sign-in or age: `LOGIN_REQUIRED`, else `VIDEO_UNAVAILABLE` |
| `AgeRestricted` | no | login needed for age | FAILED `LOGIN_REQUIRED` |
| `IpBlocked`, `RequestBlocked`, `PoTokenRequired` | yes (`IpBlocked`) | YouTube refuses this IP | retry with backoff; after the last attempt FAILED `UPSTREAM_BLOCKED` |
| `YouTubeRequestFailed`, `YouTubeDataUnparsable`, `FailedToCreateConsentCookie`, other `CouldNotRetrieveTranscript`, `requests` errors (timeouts too) | no | YouTube changed or is down | retry; after the last attempt FAILED `UPSTREAM_ERROR` |
| `NotTranslatable`, `TranslationLanguageNotAvailable` | yes | no translation for this track/target | READY without translation |
| `IpBlocked` while translating | yes | translation endpoint rate limit | READY without translation (retrying cannot bring it back within the backoff window) |

Not observed in this run (code paths follow the library source, not a measurement): `AgeRestricted`,
`PoTokenRequired`, `YouTubeDataUnparsable`, `YouTubeRequestFailed`.

The library has **no request timeout** (it calls `requests` without one), so the worker mounts an
adapter that applies `request_timeout_s` to every call.

## Decision

* Pin `youtube-transcript-api==1.2.6` exactly: the library parses YouTube's internal responses, so any
  release can change behaviour. Bump it only together with a new run of this spike.
* Reliability of caption fetch is good enough to build on from a residential IP; a proxy is required
  before anything runs from a server (decision D6, unchanged).
* A translation that YouTube refuses must not fail the transcript: the worker returns READY with the
  source segments and no `translation`. Whether to translate ourselves is a product decision for later.

## Method

Scripts lived outside the repo (a venv in the session scratch directory): one script listed tracks,
fetched and translated per video and printed one JSON line each; a second probed error classes with
made-up, removed and unplayable ids. Timings are wall-clock from this machine.
