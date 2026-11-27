# Face enrollment

Enrollment is optional and requires a current explicit biometric consent record. The API
accepts sampled camera frames, validates each one, requires exactly one suitable face, and
uses the real OpenCV SFace extractor to create 128-dimensional vectors. The enrollment
path rejects synthetic descriptors and does not store the submitted images.

## Student flow

1. Open `/proctoring`, read the collection and retention notice, and grant consent.
2. Allow camera access and select a device. Enrollment captures a small set of in-memory
   JPEG frames from the preview.
3. The API reports how many samples passed face, quality, size, and SFace checks.
4. An accepted template is encrypted before it is written to `face_enrollments`.
5. Use **Delete template** to remove enrollment, or **Withdraw consent** to remove it and
   stop active capture sessions.

## Stored template

The database stores the encrypted JSON template, a SHA-256 integrity digest, model/version,
dimension, sample count, average quality score, and enrollment timestamps. The API returns
only safe metadata such as model name and sample count; it never returns vectors, encrypted
template bytes, or raw images.

Encryption uses Fernet authenticated encryption. Production requires a dedicated
`BIOMETRIC_ENCRYPTION_KEY`; do not reuse the JWT secret there. Development can derive a key
from the JWT secret and logs a warning. Generate a dedicated value locally with:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy the output directly into the ignored `backend/.env` file. Do not commit it or include
it in logs.

## Identity verification gate

Enrollment and operational verification are separate. Verification compares a probe only
with the authenticated student's own encrypted enrollment. It is disabled unless both
`PROCTORING_OPERATIONAL_VERIFICATION_ENABLED=true` and
`PROCTORING_VERIFICATION_CALIBRATION_APPROVED=true`. Both defaults are false. Leave them
false until consented real-data evaluation, threshold calibration, and review are complete.

## Deletion and retention

- `DELETE /api/v1/proctoring/enrollment` physically deletes the user's template.
- Withdrawing consent also deletes the template and ends active capture sessions.
- Default biometric template retention is 180 days from enrollment. An administrator can
  run `/api/v1/admin/proctoring/retention/cleanup`; deployment operators should schedule
  this operation according to local policy.
- Deleting the template does not erase the separate consent audit row. Deleting a user
  cascades through consent, enrollment, sessions, and events.
