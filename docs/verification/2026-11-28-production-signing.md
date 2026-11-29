# Android production signing

User explicitly authorized creating a private production key on2026-11-28. Files are outside Git in `/home/gilly/.config/agrieldo-payroll/android-signing/`: `production.p12` and `store-password`, directory0700/files0600. Keep a private offline backup; losing this identity prevents future compatible updates. No secret contents belong in source/build logs.

Build with `AGRIELDO_ANDROID_KEYSTORE` and `AGRIELDO_ANDROID_STORE_PASSWORD_FILE` paths. Release builds without both paths remain unsigned; no silent debug signing fallback. Alias `agrieldo-payroll`, RSA4096, PKCS12,10000day validity. VersionCode2/versionName1.1.0.

Existing connected-phone installation uses an old debug signing identity; Android cannot replace that package with the new production identity while preserving its app data. Verify features using an update-compatible verification artifact, and independently verify the public release APK signature. Do not uninstall or clear phone data automatically. Production APK migration remains an explicit installation choice.
