# resume-generator

Render the résumé and compile it:

```bash
uv run python build.py
```

If `lualatex` is not on your `PATH`, create `conf.yaml` in the project root with the path to the executable.

```yaml
lualatex: /path/to/lualatex
```

With MacTeX, that path is usually `/Library/TeX/texbin/lualatex`.
