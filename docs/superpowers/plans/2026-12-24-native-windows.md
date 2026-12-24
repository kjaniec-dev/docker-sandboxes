# Windows implementation plan

1. Cover same launcher behavior through existing Unix tests, plus Windows-specific tests for reparse points, case-insensitive metadata names, PowerShell arguments and profile refusal.
2. Port shared launcher from Bash to Python, retaining Unix aliases, client behavior, identity and all policy gates. Use native `sbx.exe` on Windows and avoid shell parsing of agent args.
3. Harden Git audit for NTFS routing and no-follow traversal; exercise real disposable Git repositories and junctions.
4. Add Windows offline CI and setup/native test documentation. Run existing offline suite and lint, review the changed host boundary, publish draft PR only. Native SBX acceptance remains pending until tested on Windows.
