"""UE 5.6.1 Niagara authoring through Epic's editor conversion API."""
import json
import math
from pathlib import Path
import unreal as ue
from unreal import FXConverterUtilitiesLibrary as fx
from kotor_fx_model import read_model, scalar, vector, rotate

ROOT = "/Niagara/"
CAT = ue.ScriptExecutionCategory
TYPE = ue.NiagaraScriptInputType


def args(path, version=None):
    asset = fx.create_asset_data(path if path.startswith("/") else ROOT + path)
    if not asset.is_valid():
        raise RuntimeError("Missing Niagara module: " + path)
    return ue.CreateScriptContextArgs(asset, version) if version else ue.CreateScriptContextArgs(asset)


def put(script, key, value):
    if not script.set_parameter(key, value):
        raise RuntimeError("Niagara input not found: " + key)


def module(emitter, name, path, category, version=None):
    return emitter.find_or_add_module_script(name, args(path, version), category)


def enum(path, value):
    return fx.create_script_input_enum(ROOT + "Enums/" + path, value)


def dynamic(path, values, kind):
    script = fx.create_script_context(args(path))
    for name, value in values.items():
        put(script, name, value)
    return fx.create_script_input_dynamic(script, kind)


def curve(values, times):
    # Piecewise linear life curve made from editable native dynamic inputs.
    f = fx.create_script_input_float
    age = fx.create_script_input_linked_parameter("Particles.NormalizedAge", TYPE.FLOAT)
    def fraction(offset, duration):
        shifted = dynamic("DynamicInputs/Add/Add_Float.Add_Float", {"A":age,"B":f(-offset)}, TYPE.FLOAT)
        divided = dynamic("DynamicInputs/Divide/Divide_Float.Divide_Float", {"A":shifted,"B":f(duration)}, TYPE.FLOAT)
        return dynamic("DynamicInputs/Clamp/ClampFloat.ClampFloat", {"Float":divided,"Min":f(0),"Max":f(1)}, TYPE.FLOAT)
    first = dynamic("DynamicInputs/Lerp/Lerp_Float.Lerp_Float", {"A":f(values[0]),"B":f(values[1]),"Alpha":fraction(0,times[1])}, TYPE.FLOAT)
    return dynamic("DynamicInputs/Lerp/Lerp_Float.Lerp_Float", {"A":first,"B":f(values[2]),"Alpha":fraction(times[1],1-times[1])}, TYPE.FLOAT)


def material(folder, name, texture, additive):
    asset = ue.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, ue.Material, ue.MaterialFactoryNew())
    asset.set_editor_property("blend_mode", ue.BlendMode.BLEND_ADDITIVE if additive else ue.BlendMode.BLEND_TRANSLUCENT)
    asset.set_editor_property("shading_model", ue.MaterialShadingModel.MSM_UNLIT)
    asset.set_editor_property("two_sided", True)
    edit = ue.MaterialEditingLibrary
    color = edit.create_material_expression(asset, ue.MaterialExpressionParticleColor, -500, 0)
    tex = edit.create_material_expression(asset, ue.MaterialExpressionTextureSample, -500, 200)
    tex.set_editor_property("texture", texture)
    rgb = edit.create_material_expression(asset, ue.MaterialExpressionMultiply, -200, 0)
    alpha = edit.create_material_expression(asset, ue.MaterialExpressionMultiply, -200, 200)
    for source, output, target, input_name in [(color,"RGB",rgb,"A"),(tex,"RGB",rgb,"B"),(color,"A",alpha,"A"),(tex,"A",alpha,"B")]:
        if not edit.connect_material_expressions(source, output, target, input_name):
            raise RuntimeError("Could not connect particle material")
    edit.connect_material_property(rgb, "", ue.MaterialProperty.MP_EMISSIVE_COLOR)
    edit.connect_material_property(alpha, "", ue.MaterialProperty.MP_OPACITY)
    edit.recompile_material(asset)
    return asset


def convert(job, request):
    if not ue.SystemLibrary.get_engine_version().startswith("5.6.1-"):
        raise RuntimeError("KotOR FX requires Unreal Engine 5.6.1")
    job = Path(job)
    nodes, warnings = read_model(job / "model-ascii.mdl")
    warnings.append("Approximate Aurora-to-Niagara conversion; inspect appearance before production use.")
    # Unique per job: never replace a user's existing asset or level.
    folder = "/Game/KotorFX/K%d/%s_%s" % (request["game"], request["resref"], job.name)
    if ue.EditorAssetLibrary.does_directory_exist(folder):
        raise RuntimeError("Import destination already exists; job will not be replayed")
    for n in nodes:
        mode = n["properties"].get("update", ["Fountain"])[0].lower()
        if mode not in ("fountain", "single", "explosion"):
            raise ValueError("Unsupported update mode: " + mode)
        if scalar(n, "birthrate") < 0 or scalar(n, "birthrate") > 100000 or not 0 < scalar(n,"lifeexp",1) <= 3600:
            raise ValueError("Unsupported spawn rate or lifetime")
        if scalar(n,"birthrate") * scalar(n,"lifeexp",1) > 100000:
            raise ValueError("Effect exceeds 100,000 live particles per emitter")
    assets = []
    materials = []
    # Interchange/material compilation can collect transient UObjects. Finish asset imports
    # before constructing the conversion API contexts, which hold native raw pointers.
    for index, n in enumerate(nodes):
        p = n["properties"]
        texture_path = job / (n["texture"]+".png")
        if not texture_path.is_file():
            raise ValueError("Missing texture: " + n["texture"])
        task = ue.AssetImportTask()
        for key,value in {"filename":str(texture_path),"destination_path":folder,"destination_name":"T_%d"%index,"automated":True,"save":False,"replace_existing":False}.items():
            task.set_editor_property(key,value)
        ue.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        imported = task.get_objects()
        if not imported:
            raise RuntimeError("Texture import failed")
        assets.extend(imported)
        mat = material(folder,"M_%d"%index,imported[0],p.get("blend",["Normal"])[0].lower()=="lighten")
        assets.append(mat)
        materials.append(mat)
    system = ue.AssetToolsHelpers.get_asset_tools().create_asset("NS_"+request["resref"], folder, ue.NiagaraSystem, ue.NiagaraSystemFactoryNew())
    assets.append(system)
    context = fx.create_system_conversion_context(system)
    try:
        for index, n in enumerate(nodes):
            p = n["properties"]
            emitter = context.add_empty_emitter("Emitter_%d" % index)
            emitter.set_local_space(True)
            f = fx.create_script_input_float
            v = lambda xyz: fx.create_script_input_vector(ue.Vector(*xyz))
            state = module(emitter, "EmitterState", "Modules/Emitter/EmitterState.EmitterState", CAT.EMITTER_UPDATE, [1,0])
            put(state, "Life Cycle Mode", enum("ENiagaraEmitterLifeCycleMode.ENiagaraEmitterLifeCycleMode", "Self"))
            mode = p.get("update", ["Fountain"])[0].lower()
            put(state, "Loop Behavior", enum("ENiagara_EmitterStateOptions.ENiagara_EmitterStateOptions", "Infinite" if mode == "fountain" else "Once"))
            put(state, "Loop Duration", f(max(1,scalar(n,"lifeexp",1))))
            if mode == "fountain":
                spawn = module(emitter,"SpawnRate","Modules/Emitter/SpawnRate.SpawnRate",CAT.EMITTER_UPDATE,[1,0])
                put(spawn,"SpawnRate",f(scalar(n,"birthrate")))
            else:
                spawn = module(emitter,"SpawnBurst","Modules/Emitter/SpawnBurst_Instantaneous.SpawnBurst_Instantaneous",CAT.EMITTER_UPDATE,[1,1])
                put(spawn,"Spawn Count",fx.create_script_input_int(1 if mode == "single" else int(scalar(n,"birthrate"))))
                warnings.append(n["name"]+": event-triggered emission imported as a one-shot burst.")
            init = module(emitter,"InitializeParticle","Modules/Spawn/Initialization/V2/InitializeParticle.InitializeParticle",CAT.PARTICLE_SPAWN,[1,0])
            put(init,"Lifetime",f(scalar(n,"lifeexp",1)))
            module(emitter,"ParticleState","Modules/Update/Lifetime/ParticleState.ParticleState",CAT.PARTICLE_UPDATE,[1,1])
            # Aurora positions/sizes/velocities use metres; emitter xsize/ysize use centimetres.
            # Reflect Y to convert the right-handed source to Unreal's left-handed Z-up space.
            def to_ue(a, factor=100):
                return [a[0]*factor, -a[1]*factor, a[2]*factor]
            pos = to_ue(n["position"])
            extent = [scalar(n,"xsize")/2, scalar(n,"ysize")/2, 0]
            # Keep oriented spawn rectangles via local axes and scalar random offsets.
            offsets = []
            for axis, radius in [([1,0,0],extent[0]),([0,1,0],extent[1])]:
                rand = dynamic("DynamicInputs/UniformRange/V2/RandomRangeFloat.RandomRangeFloat",{"Minimum":f(-radius),"Maximum":f(radius)},TYPE.FLOAT)
                offsets.append(dynamic("DynamicInputs/Multiply/Multiply_VectorByFloat.Multiply_VectorByFloat",{"Vector":v(to_ue(rotate(n["rotation"],axis),n["scale"])),"Float":rand},TYPE.VEC3))
            offset = dynamic("DynamicInputs/Add/Add_Vector.Add_Vector",{"A":offsets[0],"B":offsets[1]},TYPE.VEC3)
            offset = dynamic("DynamicInputs/Add/Add_Vector.Add_Vector",{"A":v(pos),"B":offset},TYPE.VEC3)
            location = module(emitter,"SourceLocation","/CascadeToNiagaraConverter/NiagaraScripts/ModuleScripts/AddVectorToPosition.AddVectorToPosition",CAT.PARTICLE_SPAWN)
            put(location,"Vector",offset)
            velocity = module(emitter,"Velocity","Modules/Spawn/Velocity/AddVelocity.AddVelocity",CAT.PARTICLE_SPAWN)
            put(velocity,"Velocity Mode",enum("Utility/ENiagara_VelocityMode.ENiagara_VelocityMode","In Cone"))
            speed = scalar(n,"velocity")*100*n["scale"]
            rand = abs(scalar(n,"randvel")*100*n["scale"])
            speed_input = dynamic("DynamicInputs/UniformRange/V2/RandomRangeFloat.RandomRangeFloat",{"Minimum":f(speed-rand),"Maximum":f(speed+rand)},TYPE.FLOAT)
            put(velocity,"Velocity Speed",speed_input)
            put(velocity,"Cone Axis",v(to_ue(rotate(n["rotation"],[0,0,1]),1)))
            put(velocity,"Cone Angle",f(scalar(n,"spread")/(2*math.pi)))
            put(velocity,"Cone Angle Mode",enum("Angles/ENiagara_AngleInput.ENiagara_AngleInput","Normalized Angle (0-1)"))
            force = module(emitter,"Gravity","Modules/Update/Forces/AccelerationForce.AccelerationForce",CAT.PARTICLE_UPDATE)
            put(force,"Acceleration",v([0,0,-scalar(n,"grav")*100]))
            drag = module(emitter,"Drag","Modules/Update/Forces/Drag.Drag",CAT.PARTICLE_UPDATE)
            put(drag,"Drag",f(max(0,scalar(n,"drag"))))
            module(emitter,"Solve","Modules/Solvers/SolveForcesAndVelocity.SolveForcesAndVelocity",CAT.PARTICLE_UPDATE)
            times = [0, max(0.0001,min(0.9999,scalar(n,"percentmid",0.5))), 1]
            stages = ("start","mid","end")
            sizes = [scalar(n,"size"+s,1)*100*abs(n["scale"]) for s in stages]
            ys = [scalar(n,"size"+s+"_y")*100*abs(n["scale"]) or sizes[i] for i,s in enumerate(stages)]
            size = dynamic("DynamicInputs/TypeConversions/MakeVector2D.MakeVector2D",{"X":curve(sizes,times),"Y":curve(ys,times)},TYPE.VEC2)
            emitter.set_parameter_directly("Particles.SpriteSize",size,CAT.PARTICLE_UPDATE)
            colors = [vector(n,"color"+s,[1,1,1]) for s in stages]
            rgb = dynamic("DynamicInputs/TypeConversions/MakeVector.MakeVector",{axis:curve([c[i] for c in colors],times) for i,axis in enumerate(("X","Y","Z"))},TYPE.VEC3)
            color = dynamic("DynamicInputs/LinearColor/MakeLinearColorFromVectorAndFloat.MakeLinearColorFromVectorAndFloat",{"Vector (RGB)":rgb,"Float (Alpha)":curve([scalar(n,"alpha"+s,1) for s in stages],times)},TYPE.LINEAR_COLOR)
            emitter.set_parameter_directly("Particles.Color",color,CAT.PARTICLE_UPDATE)
            mat = materials[index]
            renderer = ue.NiagaraSpriteRendererProperties()
            renderer.set_editor_property("material",mat)
            grid = [max(1,int(scalar(n,k,1))) for k in ("xgrid","ygrid")]
            renderer.set_editor_property("sub_image_size",ue.Vector2D(*grid))
            frame_end = min(grid[0]*grid[1]-1,max(0,scalar(n,"frameend")))
            frame_start = min(frame_end,max(0,scalar(n,"framestart")))
            frame = dynamic("DynamicInputs/UniformRange/V2/RandomRangeFloat.RandomRangeFloat",{"Minimum":f(frame_start),"Maximum":f(frame_end)},TYPE.FLOAT)
            emitter.set_parameter_directly("Particles.SubImageIndex",frame,CAT.PARTICLE_SPAWN)
            emitter.add_renderer("SpriteRenderer",renderer)
            if p.get("render",["Normal"])[0].lower() != "normal":
                warnings.append(n["name"]+": renderer approximated with camera-facing sprites.")
            mapped = set("parent position orientation scale texture update render blend birthrate lifeexp velocity randvel spread grav drag xsize ysize xgrid ygrid framestart frameend percentmid".split())
            mapped.update("color"+s for s in stages)
            mapped.update("alpha"+s for s in stages)
            mapped.update("size"+s for s in stages)
            mapped.update("size"+s+"_y" for s in stages)
            unhandled = sorted(set(p)-mapped)
            warnings.append(n["name"]+": retained but not mapped: "+", ".join(unhandled))
        context.finalize()
        ue.EditorAssetLibrary.set_metadata_tag(system,"KotorFX.SourceJob",str(job))
        ue.EditorAssetLibrary.set_metadata_tag(system,"KotorFX.Warnings","\n".join(warnings))
        for asset in assets:
            if not ue.EditorAssetLibrary.save_loaded_asset(asset,False):
                raise RuntimeError("Could not save " + asset.get_path_name())
        report = {"asset":system.get_path_name(),"warnings":warnings,"emitters":nodes}
        (job/"conversion-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        return report
    finally:
        context.cleanup()
