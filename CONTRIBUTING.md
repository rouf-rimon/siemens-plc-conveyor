# Contributing

Thanks for your interest. This is a portfolio / learning project; issues and small, focused pull requests are welcome.

## Before you start

- Search existing issues first, and open an issue for larger changes so the approach can be agreed.
- Keep claims honest: distinguish simulated, host-tested and hardware-measured results. This project has never run on a physical S7-1200; do not present simulation output as PLC data.
- Safety first: the software E-stop and interlocks are **not** a certified safety function. Never rely on them for personal protection; a hardwired safety circuit is required on real machinery.
- Never commit secrets, tokens or personal data.

## Local checks

```bash
python3 -m unittest discover -s tests -v
```

CI runs the host tests on every push and pull request. PLC / hardware changes should state clearly what was and was not tested on real hardware, including TIA Portal version if used.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Make one logical change per pull request, with tests where practical.
3. Update the README / docs if behaviour, I/O mapping or results change.
4. Describe the change, the test command you ran and its result in the PR description.

## Licence

By contributing, you agree that your contribution is licensed under the MIT Licence (see `LICENSE`). Siemens, SIMATIC and TIA Portal are trademarks of Siemens AG; this is an independent project, not affiliated with or endorsed by Siemens.
