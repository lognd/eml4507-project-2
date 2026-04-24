from abaqus_optimizer.wrapper.runtime import JSONSerializable, run_script
from abaqus_optimizer.wrapper.structures import SketchParamArgs, SketchParamResults
from abaqus_optimizer.macros import MACRO_PATHS, Macro

async def sub(sketch_args: SketchParamArgs) -> SketchParamResults:
    app = CAEDispatcher(
        "run_sketch_params",
        **sketch_args
    )
    return await app.run()

class CAEDispatcher:
    def __init__(self, macro: Macro, /, **kwargs: JSONSerializable) -> None:
        self.macro = macro
        self.sketch_parameters: dict[str, JSONSerializable] = kwargs.copy()  # allows for editable feature labels in the future.

    async def run(self) -> SketchParamResults:
        path = MACRO_PATHS[self.macro]
        result = await run_script(path, **self.sketch_parameters)
        return SketchParamResults(**result)