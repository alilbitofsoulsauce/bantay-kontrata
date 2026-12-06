# Bantay release verifier

Run the commands offline once the executable is built:

```text
bantay verify C:\path\to\editions\RELEASE_ID
bantay diff C:\path\to\older-release C:\path\to\newer-release
```

Provide completed edition directories, not a release root or active pointer.
Both commands check the manifest against the files before printing JSON.
An edition directory named by its SHA-256 must match the raw manifest bytes.
If you use a copied directory with a friendlier name, compare the reported
release digest with a trusted out-of-band value. Enter only local, stable
directories (not a snapshot actively being modified).

`diff` compares the sealed case indexes by stable reference and evidence
fingerprint. Missing from the newer edition does not imply cancellation,
retirement, or an allegation. It does not write to either bundle.

A successful verification says the files match the supplied manifest. It does
not authenticate the issuer, certify the source's contents, or authorize a
review disposition. Review notes do not belong in public release packets.
