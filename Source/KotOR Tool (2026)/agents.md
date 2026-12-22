# Automated Contributor Rules

Read [project.md](project.md) and guides for modified directories.

- Confirm `treya/v1.0.3.5` and inspect status first.
- Target Unreal Engine 5.6.1 for the Unreal FX listener; validate against that engine's installed APIs.
- Preserve unrelated work; never copy Ebonhawk source changes into Treya with documentation.
- Avoid drive-by decompiler cleanup and opaque binary edits.
- Treat designers/resources/project metadata/manifests/command INIs as coupled.
- Test on copied fixtures, never disposable live-game data.
- Treat downloads, build scripts and plugin executables as untrusted.
- Validate both games, unknown fields, UI lifecycle and process paths.
- Use full-framework MSBuild x86 for acceptance and update docs with architecture changes.
