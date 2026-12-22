# KotOR FX Listener — Unreal Engine 5.6.1

Copy the `KotorFX` folder into `<YourProject>/Plugins/KotorFX`. In Unreal Engine **5.6.1**, enable **KotOR FX Listener** in Edit > Plugins and restart the editor. Its dependencies are Niagara, Python Editor Script Plugin, Editor Scripting Utilities and Cascade to Niagara Converter. This is an editor-only Python authoring tool; the generated Niagara assets use Unreal's standard runtime. No C++ build or opaque binary templates are required.

Open the destination project, then right-click an emitter MDL in KoTOR Tool and choose **Send FX to Unreal Engine 5.6.1**. The existing MDLOps plugin must be installed and enabled. The action works from the tree, list and details menus. It extracts the selected K1/K2 model, companion MDX and emitter textures into a persistent job, then waits for the listener's acknowledgement. The progress window stays open with the resulting asset path and conversion warnings. Open the generated Niagara system in the Content Browser, or drag it into your level.

The listener creates new assets under `/Game/KotorFX/K1|K2/<resref>_<job id>`. It saves only those new textures, materials and systems; it does not change or save the current level. The UUID folder prevents overwriting prior imports. Partial assets from a failed import remain available for inspection. Review `conversion-report.json` beside the source model for properties and diagnostics. Source game data is never written.

## Conversion contract

Fountain emitters become continuous CPU sprite emitters. Single and Explosion become one-shot bursts; their original game event triggers are not reconstructed. Niagara receives lifetime, spawn rate, cone velocity/random velocity, spawn rectangle, hierarchical rest transforms, gravity, drag, start/mid/end colour, alpha and size, texture atlas dimensions and a random initial frame. Normal and Lighten become translucent and additive unlit materials with particle colour and image alpha.

Coordinate conversion reflects Y and changes metres to centimetres. Aurora emitter `xsize` and `ysize` are already centimetres. Rest hierarchy is baked into the system's local space. These mappings are approximations, not a guarantee of game-renderer parity. Wind, collision/bounce, blurlength, texture animation FPS, TXI shader effects, game event timing, emitter animation controllers, inheritance and non-normal facing modes are not reproduced. Every unmapped emitter field is retained in the source and enumerated in the report. Fog sprites can be converted; area/environment fog is not an emitter and is not converted into volumetric fog. Unsupported update modes fail explicitly. Missing textures fail instead of silently creating a misleading substitute.

Limits: 64 MiB ASCII input, 10,000 nodes, 128 emitters, 128 hierarchy depth, 100,000 particles per emitter and lifetime up to one hour. Duplicate root/emitter names such as `fx_Rain` resolve by excluding the node itself; ambiguous parents and cycles fail. The parser does not rewrite MDL/MDX or drop unknown fields from the retained source.

## Queue and lifecycle

The sender writes `HKCU\Software\KotOR Tool\UnrealFX`, 64-bit registry view, `ApplicationDirectory`. The plugin polls that application's `working\UnrealFX\jobs` on the Unreal editor thread. No network socket, remote execution endpoint or request-provided script is used. One listening project owns an OS file lock and publishes its project path in `listener.alive`; other projects wait. To select another project, close the first or run `import kotor_fx_listener; kotor_fx_listener.stop()` in its Python console. Use `start()` to resume.

Jobs use a 32-hex UUID folder. `request.ready` is atomically published UTF-8 JSON with exactly `protocol: KotorFX/1`, `game: 1|2`, and a safe `resref`. The listener atomically claims it as `request.working`; requests older than two minutes are rejected and claimed jobs are never replayed. Result and progress files are atomically replaced. Closing the sender's window withdraws an unclaimed request; a claimed import can finish later. The sender times out after ten minutes. Source files and reports persist. No existing Max bridge queue or installation is changed.

The plugin supports 5.6.1 explicitly and reports other engine versions rather than assuming module compatibility. Builds package its text source under `Tools/Unreal`; they do not install it into a user's Unreal project. Tests and generated caches are excluded from packaging.

## Validation

Use full-framework Visual Studio MSBuild, Release/x86 and Debug/x86. `tests/test_model.py` runs outside Unreal and covers parser safety and transforms. Unreal integration tests must run against copied fixtures in a disposable project with the four dependencies enabled; never run against a live production project. See `tests/smoke_unreal.py` for the commandlet entry point. Engine compilation/asset creation and interactive visual equivalence are separate checks.
