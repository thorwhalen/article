# About this build

This documentation was built on **2026-12-24 04:52 UTC** from commit 6c4efb6 on branch main, for **article 0.1.9** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.9) is behind the latest release on PyPI (0.1.10): `pip install article` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 6c4efb62b2c5ed6aed4a0934efd5d55536f0e3a6 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/article    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/article                                                            |
| Run          | 51512495971                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 6c4efb62b2c5ed6aed4a0934efd5d55536f0e3a6 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #933334                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.1.10, newer than the documented version (0.1.9).

## Reproduce

```bash
git clone https://github.com/thorwhalen/article && cd article
git checkout 6c4efb62b2c5ed6aed4a0934efd5d55536f0e3a6
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
