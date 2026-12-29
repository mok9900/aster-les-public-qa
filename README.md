# AsTeR Ai Les – public verification harness

Public test code and synthetic fixture evidence only. Private APK inputs are held in a separate owner-controlled QA repository. Never commit APKs, signing keys, credentials, personal data or real-device logs here.

- `platform-location.yml`: disposable Android 35, standard marked GPS/network providers, independent HTTP/HTTPS observer and restoration check. [Verified predecessor run](https://github.com/mok9900/roblox/actions/runs/52426014239).
- `private-location.yml`: authorized original and OSM APK differential test. Reads only the pinned private QA commit through a scoped Actions secret, verifies SHA-256 and publishes only summary evidence. No location-integrity bypass, account login or real user coordinates. A pass does not establish Naver Map acceptance.

Use a dedicated read-only credential for the private QA repository, not a broad account token.
