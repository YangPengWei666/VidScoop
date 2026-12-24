# PyPI release checklist (maintainer)

Status: not yet published. Do not claim `pip install vidscoop` works until
the first release is live and verified from a clean environment.

1. Verify the name: open https://pypi.org/project/vidscoop/ — if it 404s,
   the name is likely free (search alone does not prove it). Note: npm has
   an unrelated `vidscoop` downloader; keep "not a downloader" in the
   description to avoid confusion.
2. PyPI account with 2FA; create a *pending* Trusted Publisher:
   owner `YangPengWei666`, repo `VidScoop`, workflow `publish.yml`,
   environment `pypi`.
3. Add `.github/workflows/publish.yml`: build job (`uv build`) and a
   separate publish job with `permissions: id-token: write` running
   `uv publish --trusted-publishing always`. No long-lived token in secrets.
4. Rehearse on TestPyPI first; version numbers on PyPI can never be reused.
5. Tag `vX.Y.Z`, create the GitHub release, let Actions publish.
6. Verify from clean env: `uvx vidscoop doctor`, `pipx install vidscoop`,
   `pip install vidscoop` in a fresh venv; run analyze+check on the demo.
7. Update README install lines and add the PyPI version badge only after
   step 6 passes.
