# Rebalancium contributor instructions

- Use English for source code, comments, documentation, user interfaces,
  commit messages, and test descriptions.
- Respect the existing BSD-3-Clause license.
- Keep the C++17 core portable across Linux ARM64, Linux x86-64, and macOS.
- Prefer GNU Make and minimal dependencies.
- Keep backtesting deterministic and explicitly document modelling assumptions.
- Run `make test` before committing changes to the simulator.
- Never store private keys, credentials, wallet secrets, or private financial
  data in this public repository.
- Keep research simulation separate from real transaction execution.
