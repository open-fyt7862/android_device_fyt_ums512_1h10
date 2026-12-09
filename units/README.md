# FYT 6315 units

Shared Android 15/Linux 5.15 integration lives at the repository root. Every model-specific value belongs under
`units/<unit>/`, with matching private-input metadata under the vendor repository's `units/<unit>/`.

A unit must define product identity, panel/density and the stock build used for its private configuration inputs.
GPIO assignments and hardware values move into a unit only after a gate proves that they differ between units;
runtime-detected camera/radio variants remain shared.
