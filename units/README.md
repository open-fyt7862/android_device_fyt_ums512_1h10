# FYT 6315 units

Shared Android 15/Linux 5.15 integration lives at the repository root. Every model-specific value belongs under
`units/<unit>/`, with matching private-input metadata under the vendor repository's `units/<unit>/`.

A unit must define product identity, panel/density and the stock build used for its private configuration inputs.
GPIO assignments and hardware values move into a unit only after a gate proves that they differ between units;
runtime-detected camera/radio variants remain shared.

A unit name is 1-63 characters of `a-z`, `0-9` and `-`, neither starting nor ending with `-`. `fyt-unit.mk`
refuses any other `FYT_UNIT`, from the command line, the environment, `fyt-config.local.mk` or the default,
before it is used as a path.
