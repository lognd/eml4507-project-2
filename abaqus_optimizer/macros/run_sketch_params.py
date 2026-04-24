# type: ignore

import sys
from abaqus import *
from abaqusConstants import *
from odbAccess import openOdb
import uuid
import json
from pathlib import Path

MESH_SIZE = 1.3
BASE_PATH = Path(".")
ARGS_PATH = str(BASE_PATH / "args.json")
RES_PATH = str(BASE_PATH / "res.json")

def load_arguments():
    return json.load(open(ARGS_PATH))

def _to_jsonable(obj):
    # Fast path: already JSON-safe
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj

    # Handle numpy / Abaqus scalar types (float32, float64, etc.)
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            pass

    # Lists / tuples
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(x) for x in obj]

    # Dicts
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}

    # Fallback: stringify (last resort)
    return str(obj)

def save_output(**kwargs):
    kwargs = _to_jsonable(kwargs)
    json.dump(kwargs, open(RES_PATH, "w"))

def main() -> int:
    args = load_arguments()

    openMdb(pathName=args['cae_file_path'])

    model = mdb.models[args['model_name']]
    part = model.parts[args['part_name']]
    assembly = model.rootAssembly

    # Copy base feature sketch into editable sketch
    if '__edit__' in model.sketches.keys():
        del model.sketches['__edit__']

    base_sketch = part.features[args['feature_name']].sketch
    model.ConstrainedSketch(name='__edit__', objectToCopy=base_sketch)

    s2 = model.sketches['__edit__']
    s2.setPrimaryObject(option=SUPERIMPOSE)

    part.projectReferencesOntoSketch(
        sketch=s2,
        upToFeature=part.features[args['feature_name']],
        filter=COPLANAR_EDGES
    )

    # Set your design variables
    for name, param in args["sketch_params"].items():
        s2.parameters[name].setValues(expression=str(param))

    # Apply edited sketch back to feature
    s2.unsetPrimaryObject()
    part.features[args['feature_name']].setValues(sketch=s2)
    del model.sketches['__edit__']

    # Regenerate geometry
    part.regenerate()
    assembly.regenerate()

    # Remesh the assembly instance
    inst = assembly.instances[args["assembly_name"]]
    regions = (inst,)

    assembly.deleteMesh(regions=regions)
    assembly.seedPartInstance(
        regions=regions,
        size=MESH_SIZE,
        deviationFactor=0.1,
        minSizeFactor=0.1
    )
    assembly.generateMesh(regions=regions)
    assembly.regenerate()

    mass_props = assembly.getMassProperties(regions=regions)
    mass = mass_props.get('mass', None)
    volume = mass_props.get('volume', None)

    # Create a unique job
    job_name = "TorqueArm_" + uuid.uuid4().hex[:8]
    job_name = job_name.replace('.', 'p').replace('-', 'm')

    job = mdb.Job(name=job_name, model='Model-1')
    job.writeInput()
    job.submit(consistencyChecking=OFF)
    job.waitForCompletion()

    odb = openOdb(path=job_name + '.odb')
    frame = odb.steps['Load'].frames[-1]

    stress_field = frame.fieldOutputs['S']
    von_mises = [float(v.mises) for v in stress_field.values]

    rp_set = odb.rootAssembly.nodeSets['SET-10']
    u_field = frame.fieldOutputs['U'].getSubset(region=rp_set)
    u = u_field.values[0].data

    odb.close()

    save_output(
        von_mises=von_mises,
        mass=mass if mass is None else float(mass),
        volume=volume if volume is None else float(volume),
        load_displacement=(u[0], u[1])
    )

    return 0

if __name__ == '__main__':
    sys.exit(main())