import argparse
from pathlib import Path
import sys
from typing import TypedDict
from abaqus_optimizer.cli.sub import sub
from abaqus_optimizer.wrapper.runtime import JSONSerializable
from abaqus_optimizer.wrapper.structures import (
    SketchParamArgs,
    SketchParamGrad,
    get_forward_gradient_from_results,
    get_central_gradient_from_results,
)
from abaqus_optimizer.logging import configure_logging, get_logger, DataLogger
import asyncio

def existing_file(p: str) -> str:
    path = Path(p)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"File, `{path}`, does not exist.")
    return str(path)

class AppConfig(TypedDict):
    allowable_stress: float
    allowable_violation: float
    max_iterations: int
    parameter_change_tol: float
    initial_step_size: float
    min_step_size: float
    step_growth: float
    step_shrink: float
    penalty_schedule_growth: float
    penalty_schedule_interval: int
    gradient_scheme: str  # "forward" or "central"

def main() -> int:
    parser = argparse.ArgumentParser(formatter_class=argparse.RawTextHelpFormatter)

    parser.add_argument(
        "X1",
        type=float,
        default=12.0,
        help=(
            "Required argument; no default.\n"
            "This argument specifies the start value in `cm` that the dimension corresponding to `X1` will take."
        ),
    )
    parser.add_argument(
        "X2",
        type=float,
        default=2.0,
        help=(
            "Required argument; no default.\n"
            "This argument specifies the start value in `cm` that the dimension corresponding to `X2` will take."
        ),
    )
    parser.add_argument(
        "X3",
        type=float,
        default=30.0,
        help=(
            "Required argument; no default.\n"
            "This argument specifies the start value in `cm` that the dimension corresponding to `X3` will take."
        ),
    )
    parser.add_argument(
        "--cae-file-path",
        type=existing_file,
        default='project-2.cae',
        help=(
            "Defaults to: `project-2.cae`\n"
            "The CAE file to open (set up exactly as the original `project-2.cae`)."
        )
    )
    parser.add_argument(
        "--model-name",
        type=str,
        default='Model-1',
        help=(
            "Defaults to: `Model-1`"
        )
    )
    parser.add_argument(
        "--part-name",
        type=str,
        default='Torque-Arm',
        help=(
            "Defaults to: `Torque-Arm`"
        )
    )
    parser.add_argument(
        "--feature-name",
        type=str,
        default='Shell planar-1',
        help=(
            "Defaults to: `Shell planar-1`"
        )
    )
    parser.add_argument(
        "--assembly-name",
        type=str,
        default='Torque-Arm-1',
        help=(
            "Defaults to: `Torque-Arm-1`"
        )
    )
    parser.add_argument(
        "--allowable_stress",
        type=float,
        default=550,
        help=(
            "Defaults to: `550` (units of MPa)"
        )
    )
    parser.add_argument(
        "--allowable_violation",
        type=float,
        default=0.01,
        help=(
            "Defaults to: `0.01` (not percent); indirectly controls the weights for the cost function."
        )
    )
    parser.add_argument("--run-name", type=str, default="optimizer")
    parser.add_argument("--log-dir", type=Path, default=Path("logs"))
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from the latest accepted parameters in the JSONL data file.",
    )
    parser.add_argument(
        "--gradient-scheme",
        choices=("forward", "central"),
        default="central",
        help="Finite-difference scheme for gradients. Defaults to central.",
    )

    args = parser.parse_args()
    configure_logging(run_name=args.run_name, output_dir=args.log_dir)
    sketch_args = SketchParamArgs(
        sketch_params=dict(
            X1=args.X1,
            X2=args.X2,
            X3=args.X3,
        ),
        cae_file_path=args.cae_file_path,
        model_name=args.model_name,
        part_name=args.part_name,
        feature_name=args.feature_name,
        assembly_name=args.assembly_name,
    )
    app_config = AppConfig(
        allowable_stress=args.allowable_stress * 100.0,  # MPa -> N/cm^2
        allowable_violation=args.allowable_violation,
        max_iterations=25,
        parameter_change_tol=0.00001,  # 0.001%
        initial_step_size=0.25,
        min_step_size=0.005,
        step_growth=1.10,
        step_shrink=0.50,
        penalty_schedule_growth=2.0,
        penalty_schedule_interval=5,
        gradient_scheme=args.gradient_scheme,
    )
    data_logger = DataLogger(args.log_dir / f"{args.run_name}.data.jsonl")

    offset = 0
    if args.resume:
        checkpoint = data_logger.latest_checkpoint()

        if checkpoint is not None:
            offset = checkpoint["iteration"]
            params = checkpoint["parameters"]

            sketch_args["sketch_params"]["X1"] = float(params["X1"])
            sketch_args["sketch_params"]["X2"] = float(params["X2"])
            sketch_args["sketch_params"]["X3"] = float(params["X3"])

            get_logger("abaqus_optimizer.run").info(
                "resume: loaded checkpoint iteration=%d from %s with X1=%.6g X2=%.6g X3=%.6g",
                offset,
                data_logger.path,
                sketch_args["sketch_params"]["X1"],
                sketch_args["sketch_params"]["X2"],
                sketch_args["sketch_params"]["X3"],
            )
        else:
            get_logger("abaqus_optimizer.run").info(
                "resume: no checkpoint found at %s; starting from CLI parameters",
                data_logger.path,
            )

    app = App(sketch_args, app_config, data_logger=data_logger)
    asyncio.run(app(offset))
    return 0

def get_epsilon(value: float) -> float:
    return max(0.002, 0.001 * abs(value))

class App:

    PARAMETERS = ("X1", "X2", "X3")
    BOUNDS = {
        "X1": (8.0, 15.0),
        "X2": (0.5, 3.0),
        "X3": (20.0, 37.0),
    }

    def __init__(
            self,
            starting_args: SketchParamArgs,
            config: AppConfig,
            data_logger: DataLogger,
    ) -> None:
        self.args = starting_args
        self.config = config
        self.data = data_logger

        self.run_logger = get_logger("abaqus_optimizer.run")
        self.diag_logger = get_logger("abaqus_optimizer.diag")

        self._params: dict[str, list[float]] = {}
        self.max_von_mises: list[float] = []
        self.weight: list[float] = []

    def get(self, parameter: str) -> JSONSerializable:
        return self.args['sketch_params'][parameter]

    def set_arguments(self, **kwargs: JSONSerializable) -> None:
        for name, value in kwargs.items():
            self.args['sketch_params'][name] = value

    def generate_arguments(self, **kwargs: JSONSerializable) -> SketchParamArgs:
        args = self.args.copy()
        args['sketch_params'] = self.args['sketch_params'].copy()

        for name, value in kwargs.items():
            args['sketch_params'][name] = value

        return args

    def max_stress(self, result) -> float:
        return max(result["von_mises"])

    def clamp_params(self, params: dict[str, float]) -> dict[str, float]:
        out = params.copy()
        for name, (lo, hi) in self.BOUNDS.items():
            out[name] = max(lo, min(hi, out[name]))
        return out

    def relative_parameter_change(
            self,
            old: dict[str, float],
            new: dict[str, float],
    ) -> float:
        changes = []
        for name in self.PARAMETERS:
            denom = max(abs(old[name]), 1.0)
            changes.append(abs(new[name] - old[name]) / denom)
        return max(changes)

    def penalty_factor(self, reference_mass: float, schedule_multiplier: float = 1.0) -> float:
        stress_scale = self.config["allowable_violation"] * self.config["allowable_stress"]
        return schedule_multiplier * reference_mass / (stress_scale * stress_scale)

    def cost(self, result, penalty_factor: float) -> float:
        mass = result["mass"]
        if mass is None:
            raise ValueError("Mass is missing from Abaqus result.")

        sigma = self.max_stress(result)
        violation = max(0.0, sigma - self.config["allowable_stress"])

        return mass + penalty_factor * violation * violation

    async def evaluate(
            self,
            args: SketchParamArgs,
            *,
            purpose: str,
            iteration: int,
            parameter: str | None = None,
            perturbation: float | None = None,
    ):
        params = dict(args["sketch_params"])

        self.run_logger.info(
            "abaqus call start: purpose=%s iteration=%d parameter=%s perturbation=%s "
            "X1=%.6g X2=%.6g X3=%.6g",
            purpose,
            iteration,
            parameter,
            perturbation,
            params["X1"],
            params["X2"],
            params["X3"],
        )

        result = await sub(args)

        mass = result["mass"]
        sigma = self.max_stress(result)

        self.run_logger.info(
            "abaqus call done: purpose=%s iteration=%d parameter=%s "
            "mass=%s sigma=%.6g feasible=%s",
            purpose,
            iteration,
            parameter,
            "None" if mass is None else f"{mass:.6g}",
            sigma,
            sigma <= self.config["allowable_stress"],
        )

        self.data.write(
            "abaqus_call",
            purpose=purpose,
            iteration=iteration,
            parameter=parameter,
            perturbation=perturbation,
            parameters=params,
            mass=mass,
            max_von_mises=sigma,
            von_mises=result["von_mises"],
            load_displacement=result["load_displacement"],
            feasible=sigma <= self.config["allowable_stress"],
        )

        return result

    async def single_gradient(
            self,
            parameter: str,
            *,
            base_result,
            iteration: int,
    ) -> SketchParamGrad:
        arg = self.get(parameter)
        if not isinstance(arg, float):
            raise TypeError(
                f"Type of `{parameter}` is `{arg.__class__.__name__}`, but it must be a float!"
            )

        eps = get_epsilon(arg)
        scheme = self.config["gradient_scheme"]

        if scheme == "forward":
            plus_args = self.generate_arguments(**{parameter: arg + eps})

            self.diag_logger.debug(
                "gradient call: scheme=forward iteration=%d parameter=%s base=%.6g plus=%.6g eps=%.6g",
                iteration, parameter, arg, arg + eps, eps,
            )

            plus_result = await self.evaluate(
                plus_args,
                purpose="gradient_plus",
                iteration=iteration,
                parameter=parameter,
                perturbation=eps,
            )

            grad = get_forward_gradient_from_results(base_result, plus_result, eps)

        elif scheme == "central":
            plus_args = self.generate_arguments(**{parameter: arg + eps})
            minus_args = self.generate_arguments(**{parameter: arg - eps})

            self.diag_logger.debug(
                "gradient call: scheme=central iteration=%d parameter=%s minus=%.6g base=%.6g plus=%.6g eps=%.6g",
                iteration, parameter, arg - eps, arg, arg + eps, eps,
            )

            minus_result = await self.evaluate(
                minus_args,
                purpose="gradient_minus",
                iteration=iteration,
                parameter=parameter,
                perturbation=-eps,
            )

            plus_result = await self.evaluate(
                plus_args,
                purpose="gradient_plus",
                iteration=iteration,
                parameter=parameter,
                perturbation=eps,
            )

            grad = get_central_gradient_from_results(minus_result, plus_result, eps)

        else:
            raise ValueError(f"Unknown gradient scheme: {scheme!r}")

        self.data.write(
            "gradient",
            scheme=scheme,
            iteration=iteration,
            parameter=parameter,
            base_value=arg,
            epsilon=eps,
            gradient=grad,
        )

        self.diag_logger.debug(
            "gradient result: scheme=%s iteration=%d parameter=%s "
            "dmax_mises=%.6g dmass=%.6g dU1=%.6g dU2=%.6g",
            scheme,
            iteration,
            parameter,
            grad["von_mises"],
            float("nan") if grad["mass"] is None else grad["mass"],
            grad["load_displacement"][0],
            grad["load_displacement"][1],
        )

        return grad

    async def total_gradient(
            self,
            *,
            base_result,
            iteration: int,
    ) -> dict[str, SketchParamGrad]:
        scheme = self.config["gradient_scheme"]
        self.run_logger.info(
            "gradient batch start: iteration=%d scheme=%s parameters=%s",
            iteration,
            scheme,
            ",".join(self.PARAMETERS),
        )

        grads: dict[str, SketchParamGrad] = {}

        for name in self.PARAMETERS:
            self.run_logger.info(
                "gradient parameter start: iteration=%d parameter=%s",
                iteration,
                name,
            )
            grads[name] = await self.single_gradient(
                name,
                base_result=base_result,
                iteration=iteration,
            )
            self.run_logger.info(
                "gradient parameter done: iteration=%d parameter=%s",
                iteration,
                name,
            )

        self.run_logger.info(
            "gradient batch done: iteration=%d calls=%d scheme=%s",
            iteration,
            len(grads) * (2 if scheme == "central" else 1),
            scheme,
        )

        return grads

    async def __call__(self, start_offset: int = 0) -> None:
        baseline_iteration = start_offset

        current_result = await self.evaluate(
            self.args,
            purpose="baseline",
            iteration=baseline_iteration,
        )

        current_mass = current_result["mass"]
        if current_mass is None:
            raise ValueError("Initial mass is missing from Abaqus result.")

        reference_mass = current_mass
        step_size = self.config["initial_step_size"]
        schedule_multiplier = 1.0

        current_penalty = self.penalty_factor(reference_mass, schedule_multiplier)
        current_cost = self.cost(current_result, current_penalty)
        current_sigma = self.max_stress(current_result)

        self.run_logger.info(
            "resume/start: iteration=%d X1=%.6g X2=%.6g X3=%.6g mass=%.6g sigma=%.6g cost=%.6g feasible=%s",
            baseline_iteration,
            self.args["sketch_params"]["X1"],
            self.args["sketch_params"]["X2"],
            self.args["sketch_params"]["X3"],
            current_mass,
            current_sigma,
            current_cost,
            current_sigma <= self.config["allowable_stress"],
        )

        self.data.write(
            "iteration",
            iteration=baseline_iteration,
            accepted=True,
            resumed=start_offset > 0,
            parameters=dict(self.args["sketch_params"]),
            mass=current_mass,
            max_von_mises=current_sigma,
            von_mises=current_result["von_mises"],
            load_displacement=current_result["load_displacement"],
            cost=current_cost,
            penalty=current_penalty,
            step_size=0.0,
            relative_parameter_change=0.0,
            feasible=current_sigma <= self.config["allowable_stress"],
        )

        stop_iteration = start_offset + self.config["max_iterations"]

        for iteration in range(start_offset + 1, stop_iteration + 1):
            if (
                    self.config["penalty_schedule_interval"] > 0
                    and iteration > 1
                    and (iteration - 1) % self.config["penalty_schedule_interval"] == 0
            ):
                schedule_multiplier *= self.config["penalty_schedule_growth"]
                self.run_logger.info(
                    "penalty schedule: iteration=%d multiplier=%.6g",
                    iteration,
                    schedule_multiplier,
                )

            penalty = self.penalty_factor(reference_mass, schedule_multiplier)

            self.diag_logger.debug("computing gradients: iteration=%d", iteration)
            grads = await self.total_gradient(
                base_result=current_result,
                iteration=iteration,
            )

            sigma = self.max_stress(current_result)
            violation = max(0.0, sigma - self.config["allowable_stress"])

            direction: dict[str, float] = {}
            cost_gradient: dict[str, float] = {}

            for name in self.PARAMETERS:
                mass_grad = grads[name]["mass"]
                if mass_grad is None:
                    raise ValueError(f"Mass gradient missing for {name}.")

                stress_grad = grads[name]["von_mises"]
                cost_grad = mass_grad + 2.0 * penalty * violation * stress_grad

                cost_gradient[name] = cost_grad
                direction[name] = -cost_grad

            norm = sum(v * v for v in direction.values()) ** 0.5

            self.diag_logger.debug(
                "gradient: iteration=%d violation=%.6g "
                "dJ/dX1=%.6g dJ/dX2=%.6g dJ/dX3=%.6g norm=%.6g",
                iteration,
                violation,
                cost_gradient["X1"],
                cost_gradient["X2"],
                cost_gradient["X3"],
                norm,
            )

            if norm == 0.0:
                self.run_logger.info("stopping: reason=zero_gradient iteration=%d", iteration)
                self.data.write("stop", reason="zero_gradient", iteration=iteration)
                break

            direction = {k: v / norm for k, v in direction.items()}
            old_params = self.args["sketch_params"].copy()

            trial_accepted = False
            last_rel_change: float | None = None
            last_trial_cost: float | None = None
            last_trial_sigma: float | None = None
            last_trial_mass: float | None = None

            while step_size >= self.config["min_step_size"]:
                trial_params = {
                    name: old_params[name] + step_size * direction[name]
                    for name in self.PARAMETERS
                }
                trial_params = self.clamp_params(trial_params)

                rel_change = self.relative_parameter_change(old_params, trial_params)
                last_rel_change = rel_change

                trial_args = self.generate_arguments(**trial_params)
                trial_result = await self.evaluate(
                    trial_args,
                    purpose="trial",
                    iteration=iteration,
                )

                trial_cost = self.cost(trial_result, penalty)
                trial_sigma = self.max_stress(trial_result)
                trial_mass = trial_result["mass"]

                if trial_mass is None:
                    raise ValueError("Trial mass is missing from Abaqus result.")

                last_trial_cost = trial_cost
                last_trial_sigma = trial_sigma
                last_trial_mass = trial_mass

                accepted = trial_cost < current_cost

                self.diag_logger.debug(
                    "trial: iteration=%d step=%.6g accepted=%s "
                    "X1=%.6g X2=%.6g X3=%.6g mass=%.6g sigma=%.6g cost=%.6g "
                    "old_cost=%.6g rel_change=%.6g",
                    iteration,
                    step_size,
                    accepted,
                    trial_params["X1"],
                    trial_params["X2"],
                    trial_params["X3"],
                    trial_mass,
                    trial_sigma,
                    trial_cost,
                    current_cost,
                    rel_change,
                )

                self.data.write(
                    "trial",
                    iteration=iteration,
                    accepted=accepted,
                    parameters=dict(trial_params),
                    mass=trial_mass,
                    max_von_mises=trial_sigma,
                    von_mises=trial_result["von_mises"],
                    load_displacement=trial_result["load_displacement"],
                    cost=trial_cost,
                    previous_cost=current_cost,
                    penalty=penalty,
                    step_size=step_size,
                    relative_parameter_change=rel_change,
                    feasible=trial_sigma <= self.config["allowable_stress"],
                )

                if accepted:
                    self.args = trial_args
                    current_result = trial_result
                    current_cost = trial_cost

                    self.max_von_mises.append(trial_sigma)
                    self.weight.append(trial_mass)

                    trial_accepted = True

                    self.run_logger.info(
                        "iteration=%d accepted: X1=%.6g X2=%.6g X3=%.6g "
                        "mass=%.6g sigma=%.6g cost=%.6g penalty=%.6g "
                        "step=%.6g rel_change=%.6g feasible=%s",
                        iteration,
                        trial_params["X1"],
                        trial_params["X2"],
                        trial_params["X3"],
                        trial_mass,
                        trial_sigma,
                        trial_cost,
                        penalty,
                        step_size,
                        rel_change,
                        trial_sigma <= self.config["allowable_stress"],
                    )

                    self.data.write(
                        "iteration",
                        iteration=iteration,
                        accepted=True,
                        parameters=dict(trial_params),
                        mass=trial_mass,
                        max_von_mises=trial_sigma,
                        von_mises=trial_result["von_mises"],
                        load_displacement=trial_result["load_displacement"],
                        cost=trial_cost,
                        penalty=penalty,
                        step_size=step_size,
                        relative_parameter_change=rel_change,
                        feasible=trial_sigma <= self.config["allowable_stress"],
                    )

                    if rel_change < self.config["parameter_change_tol"]:
                        self.run_logger.info(
                            "stopping: reason=parameter_change_tol iteration=%d rel_change=%.6g",
                            iteration,
                            rel_change,
                        )
                        self.data.write(
                            "stop",
                            reason="parameter_change_tol",
                            iteration=iteration,
                            relative_parameter_change=rel_change,
                        )
                        return

                    step_size *= self.config["step_growth"]
                    break

                step_size *= self.config["step_shrink"]

            if not trial_accepted:
                self.run_logger.info(
                    "stopping: reason=no_acceptable_step iteration=%d step=%.6g "
                    "last_rel_change=%s last_mass=%s last_sigma=%s last_cost=%s",
                    iteration,
                    step_size,
                    "None" if last_rel_change is None else f"{last_rel_change:.6g}",
                    "None" if last_trial_mass is None else f"{last_trial_mass:.6g}",
                    "None" if last_trial_sigma is None else f"{last_trial_sigma:.6g}",
                    "None" if last_trial_cost is None else f"{last_trial_cost:.6g}",
                )

                self.data.write(
                    "stop",
                    reason="no_acceptable_step",
                    iteration=iteration,
                    step_size=step_size,
                    last_relative_parameter_change=last_rel_change,
                    last_trial_mass=last_trial_mass,
                    last_trial_max_von_mises=last_trial_sigma,
                    last_trial_cost=last_trial_cost,
                )
                break

        final_sigma = self.max_stress(current_result)
        final_mass = current_result["mass"]

        self.run_logger.info(
            "final: X1=%.6g X2=%.6g X3=%.6g mass=%.6g sigma=%.6g feasible=%s",
            self.args["sketch_params"]["X1"],
            self.args["sketch_params"]["X2"],
            self.args["sketch_params"]["X3"],
            final_mass,
            final_sigma,
            final_sigma <= self.config["allowable_stress"],
        )

        self.data.write(
            "final",
            parameters=dict(self.args["sketch_params"]),
            mass=final_mass,
            max_von_mises=final_sigma,
            von_mises=current_result["von_mises"],
            load_displacement=current_result["load_displacement"],
            feasible=final_sigma <= self.config["allowable_stress"],
        )



