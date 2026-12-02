# Profile Configurations

The configurations in this directory are generated from the profiles in `spec/std/isa/profile/`.
Do not edit them. To regenerate them, run `mise run gen`. The `riscv-udb` package includes them: give
the profile name to `-c`, for example `riscv-udb inspect extensions -c RVA23U64`.

Each file is a partial configuration for an implementation that agrees with the profile. The
configurations are _strict_. They list the extensions and parameters in the profile, and also
the extensions and parameters that these require (for example, `A` requires `Zaamo` and
`Zalrsc`).

A strict configuration is compatible with a configuration that is not strict. It gives more
information.
