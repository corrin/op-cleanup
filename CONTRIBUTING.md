# Contributing to Rotation Assistant

You can help without writing code. If a website follows a different sequence, describe the first difference using the **Website compatibility** issue form. Check existing issues for the same pattern first. Only name a website if you are comfortable making that association public.

Keep recordings, credentials, account identifiers, screenshots, browser profiles and logs local. Even an ordinary Chrome Recorder export can contain working passwords. Never attach one to an issue or pull request. Report security vulnerabilities privately to the maintainer.

## Contributing code

By submitting a contribution for inclusion, you agree to license it under [GPL-3.0-only](LICENSE). Submit only work you have the right to share. No separate contributor agreement is required.

For Windows development, run these commands from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Install Node.js to run the JavaScript tests. The offline tests require no vault access.

1. Pick one issue and describe the observed behaviour. Explain how the change might apply to other sites.
2. Start in `rotation_operations.py` for a shared field or action pattern. Use `rotation_patterns.py` for differences in capture formats. Keep website names out of shared behaviour.
3. Run `python -m unittest discover -q` and `node --test rotation.test.mjs`. See [setup and offline checks](ROTATION.md). Tests that require unavailable private data can skip. State which tests actually ran.
4. If you have registered local recordings, run `python offline_batch.py rebuild` and report aggregate results. A sequence pass checks recorded interactions. Describe any separately observed outcome and any untested branches.
5. Review the staged changes for personal information. Submit a focused pull request with the failure, the change and the checks you ran.

For a first contribution, look for a missing field label, an ambiguous control or a confusing error message. A useful report can be as short as "The current password appears on its own page before the two new password fields."
