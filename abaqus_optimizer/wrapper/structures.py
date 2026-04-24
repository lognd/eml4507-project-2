from typing import TypedDict, Optional

class SketchParamArgs(TypedDict):
    sketch_params: dict[str, float]
    cae_file_path: str
    model_name: str
    feature_name: str
    part_name: str
    assembly_name: str

class SketchParamResults(TypedDict):
    von_mises: list[float]
    load_displacement: tuple[float, float]
    mass: Optional[float]
    volume: Optional[float]

class SketchParamGrad(TypedDict):
    von_mises: float
    load_displacement: tuple[float, float]
    mass: Optional[float]
    volume: Optional[float]

def get_forward_gradient_from_results(
    base: SketchParamResults,
    plus: SketchParamResults,
    eps: float,
) -> SketchParamGrad:
    von_mises = (max(plus["von_mises"]) - max(base["von_mises"])) / eps

    pld = plus["load_displacement"]
    bld = base["load_displacement"]

    mass = None
    if plus["mass"] is not None and base["mass"] is not None:
        mass = (plus["mass"] - base["mass"]) / eps

    volume = None
    if plus["volume"] is not None and base["volume"] is not None:
        volume = (plus["volume"] - base["volume"]) / eps

    return SketchParamGrad(
        von_mises=von_mises,
        load_displacement=((pld[0] - bld[0]) / eps, (pld[1] - bld[1]) / eps),
        mass=mass,
        volume=volume,
    )

def get_central_gradient_from_results(
    minus: SketchParamResults,
    plus: SketchParamResults,
    eps: float,
) -> SketchParamGrad:
    denom = 2.0 * eps

    von_mises = (max(plus["von_mises"]) - max(minus["von_mises"])) / denom

    pld = plus["load_displacement"]
    mld = minus["load_displacement"]

    mass = None
    if plus["mass"] is not None and minus["mass"] is not None:
        mass = (plus["mass"] - minus["mass"]) / denom

    volume = None
    if plus["volume"] is not None and minus["volume"] is not None:
        volume = (plus["volume"] - minus["volume"]) / denom

    return SketchParamGrad(
        von_mises=von_mises,
        load_displacement=((pld[0] - mld[0]) / denom, (pld[1] - mld[1]) / denom),
        mass=mass,
        volume=volume,
    )

