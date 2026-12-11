"""api for cortex

:copyright: Copyright (c) 2025 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp, pkdexc
import asyncio
import asyncio.exceptions
import base64
import datetime
import io
import os
import pykern.pkasyncio
import pykern.pkio
import pykern.pkjson
import re
import shutil
import time
import zipfile
import sirepo.quest

# POSIT: batch imports this module, which works because both only use the
# other's attributes when called, so don't change either to a `from` import
import sirepo.sim_api.cortex.batch
import sirepo.sim_api.cortex.material_db
import sirepo.sim_api.cortex.material_xlsx
import sirepo.sim_api.cortex.tea_cost
import sirepo.sim_data
import sirepo.simulation_db
import sirepo.template.cortex
import sirepo.util

_SIM_DATA, SIM_TYPE, _ = sirepo.sim_data.template_globals(sim_type="cortex")

#: These operations are all fast. There shouldn't be much contention
_ACTION_TIMEOUT = 20

_EXT = ".xlsx"

#: saved impurity comparison, in material_db.impurity_results_dir with a png
#: and csv file of each plot it lists
_IMPURITY_COMPARISON_JSON = "comparison.json"

#: a saved pathway analysis result is named by these
_PATHWAY_KEY_RE = re.compile(r"^\w+$")

#: staged pathway inputs of other runs older than this are removed, much
#: longer than an analysis, see template.cortex _PATHWAY_TRACE_SECS
_PATHWAY_STAGE_SECS = 3600

#: a plot of a run, see action_stat_image
_STAT_RE = re.compile(r"^\w+$")

_action_loop = None


def check_for_sim_summary(qcall, uid):
    """Import a sim summary zip written by template.cortex

    The zip is the summary json, and the png and hdf5 files of the sim.

    Args:
        qcall (quest.API): its logged in user's lib dir is searched for zips
        uid (str): owner of the material, which is authorized to the results.
            Differs from qcall's user when the batch user ran the sim.
    Returns:
        bool: True if a summary was imported, more may remain
    """

    def _extract(zip_file, material_id, report):
        d = pykern.pkio.mkdir_parent(
            sirepo.sim_api.cortex.material_db.cortexdb_path(material_id, report)
        )
        # computed from the previous run's inputs
        pykern.pkio.unchecked_remove(
            sirepo.sim_api.cortex.material_db.pathway_results_dir(material_id, report)
        )
        for n in zip_file.namelist():
            if n == _SIM_DATA.SUMMARY_JSON:
                continue
            if n != pykern.pkio.py_path(n).basename:
                raise AssertionError(f"invalid name={n} in summary zip")
            pykern.pkio.atomic_write(d.join(n), zip_file.read(n), mode="wb")

    # TODO(pjm): this should be replaced with a direct sim_api call from template.cortex
    for p in pykern.pkio.sorted_glob(
        str(_SIM_DATA.lib_file_write_path(_SIM_DATA.SUMMARY_GLOB, qcall=qcall))
    ):
        if not (x := _SIM_DATA.parts_from_summary_file(p.basename)):
            # don't let one unexpected file stop the other imports
            pkdlog("unexpected summary file={}, moved to .failed", p)
            shutil.move(str(p), f"{p}.failed")
            continue
        report, material_id = x
        # move the file before processing to prevent other import attempts
        n = p.dirpath().join(f"{p.basename}.import")
        shutil.move(str(p), str(n))
        with zipfile.ZipFile(str(n)) as z:
            d = pykern.pkjson.load_any(z.read(_SIM_DATA.SUMMARY_JSON))
            # The file name is chosen by whoever can write the lib dir, but only
            # the json is checked for ownership below, so they must be the same
            # before either is used for a path.
            if (d.model, d.material_id) != (report, material_id):
                raise AssertionError(
                    f"summary file={p.basename} does not match json model={d.model} material_id={d.material_id}"
                )
            if report not in sirepo.template.cortex.SIM_VERSION:
                raise AssertionError(f"invalid report={report} file={p.basename}")
            d.completed = datetime.datetime.fromisoformat(d.completed)
            # verifies material ownership, so must happen before any file is written
            sirepo.sim_api.cortex.material_db.update_sim_summary(d, uid)
            _extract(z, material_id, report)
        for q in d.plots:
            # plot points and legend are only stored in the csv, written atomically
            # so load_summary never reads a partial file
            c = sirepo.sim_api.cortex.material_db.plot_csv_path(
                material_id, report, q.stat
            )
            pykern.pkio.mkdir_parent_only(c)
            pykern.pkio.atomic_write(c, q.csv)
        n.remove()
        # TODO(pjm): processing can be slow and running too many can cause a tornado timeout
        # so only process one in one call for now
        return True
    return False


async def get_sim_data(qcall, material_id, create=False):
    """The sirepo sim for the material_id of the logged in user

    Args:
        qcall (quest.API): request state
        material_id (int): material which names the sim
        create (bool): create the sim if it doesn't exist [False]
    Returns:
        PKDict: sim data or None if not found and not create
    """
    s = (
        await qcall.call_api(
            "listSimulations",
            body=PKDict(
                simulationType=SIM_TYPE,
                search=PKDict({"simulation.name": str(material_id)}),
            ),
        )
    ).content_as_object()
    if len(s):
        return sirepo.simulation_db.open_json_file(
            SIM_TYPE, sid=s[0].simulationId, qcall=qcall
        )
    if not create:
        return None
    d = sirepo.simulation_db.default_data(SIM_TYPE)
    d.models.simulation.name = str(material_id)
    return sirepo.simulation_db.save_new_simulation(d, qcall=qcall)


def init_apis(**kwargs):
    global _action_loop

    sirepo.sim_api.cortex.material_db.init_module()
    _action_loop = _CortexDb()


def run_simulation_body(sim, report):
    """The runSimulation (and runStatus, runCancel) request body for report

    Args:
        sim (PKDict): sim data of the material
        report (str): one of `sirepo.template.cortex.SIM_VERSION`
    Returns:
        PKDict: body for call_api
    """
    return PKDict(
        report=report,
        models=sim.models,
        simulationType=SIM_TYPE,
        simulationId=sim.models.simulation.simulationId,
    )


def update_sim_from_material_detail(sim, material_id, detail):
    sim.models.material.pkupdate(
        name=detail.name,
        density=detail.density,
        percent_type="ao" if detail.is_atom_pct else "wo",
        # Sirepo booleans are 0/1 strings
        is_plasma_facing="1" if detail.is_plasma_facing else "0",
        material_id=material_id,
        components=[
            PKDict(
                component_type=(
                    "nuclide"
                    if re.search(r"\d", c.material_component_name)
                    else "element"
                ),
                component=c.material_component_name,
                # None if no range; template.cortex uses them for the
                # impurity reports
                max_percent=c.max_pct,
                min_percent=c.min_pct,
                percent=c.target_pct,
            )
            for c in detail.components
        ],
    )


class API(sirepo.quest.API):

    @sirepo.quest.Spec("require_adm", sim_type=f"SimType const={SIM_TYPE}")
    async def api_cortexBatch(self):
        a = self.parse_post(type=SIM_TYPE).req_data
        return await sirepo.sim_api.cortex.batch.op(a.op_name, a.op_args)

    @sirepo.quest.Spec("require_plan", sim_type=f"SimType const={SIM_TYPE}")
    async def api_cortexDb(self):
        a = self.parse_post(type=SIM_TYPE).req_data
        self.__loop = asyncio.get_event_loop()
        self.__result = asyncio.Queue()
        try:
            _action_loop.action(a.op_name, a.op_args.pkupdate(qcall=self))
            r = await asyncio.wait_for(self.__result.get(), timeout=_ACTION_TIMEOUT)
            self.__result.task_done()
            err = None
            if isinstance(r, sirepo.util.NotFound):
                err = "Not Found"
            elif isinstance(r, Exception):
                err = "An internal error occurred. Please contact support@sirepo.com"
            if err:
                return PKDict(
                    error=PKDict(
                        value=err,
                    ),
                )
            return r
        except asyncio.exceptions.TimeoutError:
            pkdlog("timed out secs={} req_data={}", _ACTION_TIMEOUT, a)
            # TODO(robnagler) is there a better way?
            raise

    @sirepo.quest.Spec("require_plan", sim_type=f"SimType const={SIM_TYPE}")
    async def api_cortexSim(self):
        # TODO(pjm): does this need a asyncio loop also?
        a = self.parse_post(type=SIM_TYPE).req_data
        return await getattr(self, f"_sim_{a.op_name}")(a.op_args)

    def cortex_db_done(self, result):
        self.__loop.call_soon_threadsafe(self.__result.put_nowait, result)

    def _impurity_material(self, args):
        """Authorize the user to the material, and what the comparison reads

        Args:
            args (PKDict): material_id, is_public, model (one of
                template.cortex.NEUTRONICS_REPORTS)
        Returns:
            PKDict: layer (key of template.cortex impurity_comparison_files'
                layer), reports (by max and min: the run's report, the
                material's own for max if template.cortex.impurity_runs
                doesn't need one) and paths (by max and min: the csv files
                of the run by key of impurity_comparison_files)
        """
        if args.model not in sirepo.template.cortex.NEUTRONICS_REPORTS:
            raise AssertionError(f"invalid model={args.model}")
        d = sirepo.sim_api.cortex.material_db.material_detail(
            args.material_id, args.is_public, self.auth.logged_in_user()
        )
        r = sirepo.template.cortex.impurity_runs(
            [(c.target_pct, c.min_pct, c.max_pct) for c in d.components]
        )
        rv = PKDict(
            layer=sirepo.template.cortex.material_layer(d.is_plasma_facing),
            reports=PKDict(
                (
                    i,
                    (
                        sirepo.template.cortex.impurity_report(args.model, i)
                        if i in r
                        else args.model
                    ),
                )
                for i in ("max", "min")
            ),
        )
        f = sirepo.template.cortex.impurity_comparison_files(rv.layer)
        rv.paths = PKDict(
            (
                i,
                PKDict(
                    (
                        k,
                        sirepo.sim_api.cortex.material_db.cortexdb_path(
                            args.material_id, x, v
                        ),
                    )
                    for k, v in f.items()
                ),
            )
            for i, x in rv.reports.items()
        )
        return rv

    async def _pathway_compute(self, method, args, compute_args, key):
        """Run a pathway analysis method of template.cortex on an agent

        The result is saved with the material (material_db.pathway_results_dir),
        so it is computed once for everyone who can view the material,
        including public viewers. So are the traces of a cooling time: the
        saved ones are sent with the request, and the new ones the agent
        returns are added.

        Args:
            method (str): stateful_compute method
            args (PKDict): material_id, is_public, model (one of
                template.cortex.SIM_VERSION), cooling_seconds
            compute_args (PKDict): the method's own args
            key (list): the args which identify the result, each a word
        Returns:
            PKDict: the method's result, or error
        """
        if args.model not in sirepo.template.cortex.SIM_VERSION:
            raise AssertionError(f"invalid model={args.model}")
        # authorizes the user to the material
        sirepo.sim_api.cortex.material_db.material_detail(
            args.material_id, args.is_public, self.auth.logged_in_user()
        )
        p = sirepo.sim_api.cortex.material_db.pathway_paths(
            args.material_id, args.model
        )
        if not p:
            return PKDict(
                error="The pathway analysis inputs are not available, run the simulation again"
            )
        c = int(args.cooling_seconds)
        k = [method, str(c)] + key
        if not all(_PATHWAY_KEY_RE.search(x) for x in k):
            raise AssertionError(f"invalid key={k}")
        x = sirepo.sim_api.cortex.material_db.pathway_results_dir(
            args.material_id, args.model
        )
        f = x.join("-".join(k) + ".json")
        # identifies the run, the files are replaced by each run
        s = f"{args.material_id}-{args.model}-{os.stat(str(p.results)).st_mtime_ns}"
        if (r := _stamped_read(f, s)) is not None:
            return r
        # a result's name starts with its method, so it can't be this
        t = x.join(f"traces-{c}.json")
        self._pathway_stage(p, s)
        r = (
            await self.call_api(
                "statefulCompute",
                body=PKDict(
                    method=method,
                    args=compute_args.pkupdate(
                        # validated by template.cortex
                        cooling_seconds=c,
                        stamp=s,
                        traces=_stamped_read(t, s) or PKDict(),
                    ),
                    simulationType=SIM_TYPE,
                ),
            )
        ).content_as_object()
        if n := r.pkdel("traces"):
            # read again, another request may have added traces. Two requests
            # adding at once may lose one's traces, which are then traced again.
            _stamped_write(t, s, (_stamped_read(t, s) or PKDict()).pkupdate(n))
        if not r.get("error"):
            _stamped_write(f, s, r)
        return r

    def _pathway_stage(self, paths, stamp):
        """Stage a run's pathway inputs in the user's lib dir for the agent

        The agent can't read the material's files (material_db.pathway_paths).
        Each input is named by `stamp` and written atomically, so one which
        exists is the complete input of that run. The inputs of other runs
        are removed once they are too old to be in use.

        Args:
            paths (PKDict): material_db.pathway_paths
            stamp (str): identifies the run
        """
        for k, p in paths.items():
            n = _SIM_DATA.pathway_lib_file(stamp, k)
            if _SIM_DATA.lib_file_exists(n, qcall=self):
                continue
            t = f"{n}.{sirepo.util.random_base62(8)}"
            _SIM_DATA.lib_file_write(t, p, qcall=self)
            t = _SIM_DATA.lib_file_abspath(t, qcall=self)
            t.rename(t.dirpath().join(n))
        x = _SIM_DATA.lib_file_abspath(n, qcall=self)
        o = time.time() - _PATHWAY_STAGE_SECS
        for f in pykern.pkio.sorted_glob(
            x.dirpath().join(_SIM_DATA.PATHWAY_LIB_PREFIX + "*")
        ):
            if (
                not f.basename.startswith(f"{_SIM_DATA.PATHWAY_LIB_PREFIX}{stamp}-")
                and f.mtime() < o
            ):
                pykern.pkio.unchecked_remove(f)

    async def _sim_calculate_cost(self, args):
        """Query the material (fast) then dispatch the CPU-heavy tea
        evaluation/chart rendering to template.cortex via statelessCompute,
        so it doesn't run on the single-threaded cortexDb action loop and
        can execute off this server entirely."""
        m = sirepo.sim_api.cortex.tea_cost.material_spec(
            args.material_id, args.is_public, self.auth.logged_in_user()
        )
        r = (
            await self.call_api(
                "statelessCompute",
                body=PKDict(
                    method="calculate_cost",
                    args=PKDict(
                        material=m,
                        is_plasma_facing=m.pkdel("is_plasma_facing"),
                        processes=args.processes,
                        cmp=args.cmp,
                        production_qty=args.production_qty,
                    ),
                    simulationType=SIM_TYPE,
                ),
            )
        ).content_as_object()
        if not args.is_public and "error" not in r:
            sirepo.sim_api.cortex.material_db.save_cost_input(
                material_id=args.material_id,
                uid=self.auth.logged_in_user(),
                processes=args.processes,
                cmp=args.cmp,
                production_qty=args.production_qty,
            )
        return r

    async def _sim_delete(self, args):
        s = await get_sim_data(self, args.material_id)
        if s:
            await self.call_api(
                "deleteSimulation",
                body=PKDict(
                    simulationType=SIM_TYPE,
                    simulationId=s.models.simulation.simulationId,
                ),
            )
        return PKDict()

    async def _sim_impurity_comparison(self, args):
        """Compare the material's layer with impurities at their max and at 0

        The comparison is saved with the material the first time it is
        computed for the impurity runs, see material_db.impurity_results_dir.

        Args:
            args (PKDict): material_id, is_public, model (one of
                template.cortex.NEUTRONICS_REPORTS)
        Returns:
            PKDict: layer, classes, sameScaledClasses (see
                template.cortex.stateless_compute_impurity_comparison) and
                plots (list of PKDict name, title, x_label, y_label, x_points
                and plots: label and points of each curve; the image is
                `_sim_impurity_image`), or error
        """

        async def _compute(material):
            # the comparison of the runs' csv files, drawn on an agent
            return (
                await self.call_api(
                    "statelessCompute",
                    body=PKDict(
                        method="impurity_comparison",
                        args=PKDict(layer=material.layer).pkupdate(
                            (
                                i,
                                PKDict(
                                    (k, pykern.pkio.read_text(x)) for k, x in v.items()
                                ),
                            )
                            for i, v in material.paths.items()
                        ),
                        simulationType=SIM_TYPE,
                    ),
                )
            ).content_as_object()

        def _missing(material):
            # a user error if a run, or one of its files, is missing
            for i, v in material.paths.items():
                # POSIT: VImpurities.vue RUNS titles
                n = (
                    "the material's simulation"
                    if material.reports[i] == args.model
                    else f"the {'Max' if i == 'max' else 'No'} Impurities simulation"
                )
                if not any(x.exists() for x in v.values()):
                    return f"Run {n} to compare them"
                if m := [x for x in v.values() if not x.exists()]:
                    # the run completed, but its output doesn't have the plot
                    pkdlog("missing impurity comparison files={}", m)
                    return f"{n[0].upper()}{n[1:]} has no {m[0].basename}, run it again"
            return None

        def _reply(directory, result):
            # the saved comparison for the client, with each plot's points

            def _points(path):
                p = sirepo.template.cortex.plot_from_csv(pykern.pkio.read_text(path))
                return PKDict(
                    x_points=p.points[0],
                    plots=[
                        PKDict(label=x, points=v)
                        for x, v in zip(p.legend[1:], p.points[1:])
                    ],
                )

            return PKDict(
                classes=result.classes,
                layer=result.layer,
                sameScaledClasses=result.sameScaledClasses,
                plots=[
                    PKDict(
                        name=x.name,
                        title=x.title,
                        x_label=x.xlabel,
                        y_label=x.ylabel,
                    ).pkupdate(_points(directory.join(f"{x.name}.csv")))
                    for x in result.plots
                ],
            )

        def _save(directory, stamp, result):
            # a png and csv of each plot, removed from result, then the rest
            pykern.pkio.mkdir_parent(directory)
            for x in result.plots:
                pykern.pkio.atomic_write(
                    directory.join(f"{x.name}.png"),
                    base64.b64decode(x.pkdel("png")),
                    mode="wb",
                )
                pykern.pkio.atomic_write(
                    directory.join(f"{x.name}.csv"), x.pkdel("csv")
                )
            # last, so the files it lists are written
            _stamped_write(directory.join(_IMPURITY_COMPARISON_JSON), stamp, result)

        def _stamp(paths):
            # an import rewrites a run's files, so their times identify the runs
            return "-".join(
                [str(sirepo.template.cortex.IMPURITY_COMPARISON_VERSION)]
                + [
                    str(os.stat(str(x)).st_mtime_ns)
                    for v in paths.values()
                    for x in v.values()
                ]
            )

        a = self._impurity_material(args)
        if e := _missing(a):
            return PKDict(error=e)
        d = sirepo.sim_api.cortex.material_db.impurity_results_dir(
            args.material_id, args.model
        )
        s = _stamp(a.paths)
        if (r := _stamped_read(d.join(_IMPURITY_COMPARISON_JSON), s)) is None:
            r = await _compute(a)
            if "plots" not in r:
                return r
            _save(d, s, r)
        return _reply(d, r)

    async def _sim_impurity_image(self, args):
        """A plot of the saved impurity comparison

        Args:
            args (PKDict): material_id, is_public, model (see
                `_sim_impurity_comparison`) and name (of the plot)
        Returns:
            PKDict: image (png bytes as a list, as action_stat_image)
        """
        self._impurity_material(args)
        d = sirepo.sim_api.cortex.material_db.impurity_results_dir(
            args.material_id, args.model
        )
        j = d.join(_IMPURITY_COMPARISON_JSON)
        # only the plots of the saved comparison, which also validates name
        if not j.exists() or args.name not in [
            x.name for x in pykern.pkjson.load_any(j).value.plots
        ]:
            raise sirepo.util.NotFound(
                f"impurity plot={args.name} material_id={args.material_id} model={args.model}"
            )
        return PKDict(image=list(d.join(f"{args.name}.png").read_binary()))

    async def _sim_pathway_analysis(self, args):
        """Isotopic pathway analysis of the material's layer in a model's run

        Args:
            args (PKDict): see `_pathway_compute`, and metric, by_element
        Returns:
            PKDict: see template.cortex.stateful_compute_pathway_analysis
        """
        return await self._pathway_compute(
            "pathway_analysis",
            args,
            PKDict(by_element=bool(args.by_element), metric=args.metric),
            [args.metric, "element" if args.by_element else "nuclide"],
        )

    async def _sim_pathway_nuclide(self, args):
        """Production pathway of a final nuclide of the material's layer

        Args:
            args (PKDict): see `_pathway_compute`, and nuclide
        Returns:
            PKDict: see template.cortex.stateful_compute_pathway_nuclide
        """
        return await self._pathway_compute(
            "pathway_nuclide",
            args,
            PKDict(nuclide=args.nuclide),
            [args.nuclide],
        )

    async def _sim_runSim(self, args):
        s = await self._update_material_sim(args.material_id)
        await self.call_api(
            "runSimulation",
            body=run_simulation_body(s, args.report).pkupdate(forceRun=True),
        )
        return PKDict()

    async def _sim_synchronize(self, args):
        return PKDict(
            simulationId=(
                await self._update_material_sim(args.material_id)
            ).models.simulation.simulationId,
        )

    async def _update_material_sim(self, material_id):
        """Get/create the associated Sirepo sim for the material_id and update
        the sirepo-data.json from values in the database.
        """

        async def _material_detail(material_id):
            return (
                (
                    await self.call_api(
                        "cortexDb",
                        body=PKDict(
                            op_name="material_detail",
                            op_args=PKDict(
                                material_id=material_id,
                                is_public=False,
                            ),
                        ),
                    )
                )
                .content_as_object()
                .op_result.detail
            )

        async def _update_sim(sim, material_id):
            m = await _material_detail(material_id)
            update_sim_from_material_detail(sim, material_id, m)
            return sirepo.simulation_db.save_simulation_json(
                sim, fixup=True, qcall=self
            )

        return await _update_sim(
            await get_sim_data(self, material_id, create=True), material_id
        )


class _CortexDb(pykern.pkasyncio.ActionLoop):

    def action_delete_material(self, arg, uid):
        sirepo.sim_api.cortex.material_db.delete_material(
            material_id=arg.material_id, uid=uid
        )
        pykern.pkio.unchecked_remove(
            sirepo.sim_api.cortex.material_db.cortexdb_path(arg.material_id)
        )
        return PKDict()

    def action_stat_image(self, arg, uid):
        _check_output_access(arg, uid)
        if not isinstance(arg.stat, str) or not _STAT_RE.search(arg.stat):
            raise AssertionError(f"invalid stat={arg.stat!r}")
        # POSIT: check_for_sim_summary extracts the png of each stat from the
        # summary zip, named as written by template.cortex._save_summary_to_database
        p = sirepo.sim_api.cortex.material_db.cortexdb_path(
            arg.material_id, arg.modelName, f"{arg.stat}.png"
        )
        if not p.exists():
            raise sirepo.util.NotFound(
                f"stat={arg.stat} material_id={arg.material_id} modelName={arg.modelName}"
            )
        return PKDict(image=list(p.read_binary()))

    def action_featured_materials(self, arg, uid):
        return PKDict(
            rows=sirepo.sim_api.cortex.material_db.featured_materials(),
        )

    def action_insert_material(self, arg, uid):
        def _save():
            f = arg.qcall.sreq.form_file_get()
            if not f.filename.lower().endswith(_EXT):
                arg.qcall.reply_error(f"invalid file='{f.filename}' must be '{_EXT}'")
            p = _SIM_DATA.lib_file_name_with_type(
                sirepo.srtime.utc_now().strftime("%Y%m%d%H%M%S") + _EXT,
                "import-material",
            )
            _SIM_DATA.lib_file_write(p, f.as_bytes(), qcall=arg.qcall)
            return _SIM_DATA.lib_file_abspath(p, qcall=arg.qcall)

        # TODO(pjm): first entrypoint into app - openmc must exist prior to running cortex sims
        #  this should be part of feature_config _DEPENDENT_CODES
        sirepo.simulation_db.simulation_dir("openmc", qcall=arg.qcall)
        p = sirepo.sim_api.cortex.material_xlsx.parse(_save())
        if p.errors:
            return PKDict(error=p.errors)
        try:
            m = sirepo.sim_api.cortex.material_db.insert_materials(
                parsed=p.materials, uid=uid
            )
        except sirepo.sim_api.cortex.material_db.Error as e:
            return PKDict(error=[PKDict(msg=m) for m in e.args[0]])
        # the first material is also returned at the top level for the
        # browser to run, the others are only imported
        return PKDict(
            material_id=m[0].material_id,
            material_name=m[0].material_name,
            materials=m,
        )

    def action_list_materials(self, arg, uid):
        check_for_sim_summary(arg.qcall, uid)
        return PKDict(
            rows=sirepo.sim_api.cortex.material_db.list_materials(
                uid=uid,
                model=arg.get(
                    "model", sirepo.sim_api.cortex.material_db.DEFAULT_LIST_MODEL
                ),
            ),
        )

    def action_load_cost_input(self, arg, uid):
        return PKDict(
            input=sirepo.sim_api.cortex.material_db.load_cost_input(
                arg.material_id, arg.is_public, uid
            ),
        )

    def action_load_output_zip(self, arg, uid):
        _check_output_access(arg, uid)
        d = sirepo.sim_api.cortex.material_db.cortexdb_path(
            arg.material_id, arg.modelName
        )
        if not d.exists():
            raise sirepo.util.NotFound(
                f"material_id={arg.material_id} modelName={arg.modelName}"
            )
        v = io.BytesIO()
        with zipfile.ZipFile(v, "w", zipfile.ZIP_DEFLATED) as z:
            for p in d.visit():
                if p.check(file=True):
                    z.write(str(p), p.relto(d))
        return PKDict(zipfile=list(v.getvalue()))

    def action_load_summary(self, arg, uid):
        if not arg.is_public:
            check_for_sim_summary(arg.qcall, uid)
        return sirepo.sim_api.cortex.material_db.load_summary(
            arg.material_id, arg.is_public, uid
        )

    def action_material_detail(self, arg, uid):
        check_for_sim_summary(arg.qcall, uid)
        try:
            return PKDict(
                detail=sirepo.sim_api.cortex.material_db.format_material_detail(
                    arg.material_id, arg.is_public, uid
                )
            )
        except pykern.sql_db.NoRows:
            raise sirepo.util.NotFound("Material not found")

    def action_set_material_public(self, arg, uid):
        try:
            sirepo.sim_api.cortex.material_db.set_public(
                arg.material_id, arg.is_public, uid
            )
        except sirepo.sim_api.cortex.material_db.Error as e:
            return PKDict(error=PKDict(value=" ".join(e.args[0])))
        return PKDict()

    def _destroy(self):
        pass

    def _dispatch_action(self, method, arg):
        qcall = arg.qcall
        try:
            r = method(arg, uid=qcall.auth.logged_in_user())
            if not isinstance(r, PKDict):
                raise AssertionError(
                    f"invalid action result type={type(r)} method={method}"
                )
            if e := r.get("error"):
                r = qcall.reply_error(e)
            else:
                r = qcall.reply_ok(PKDict(op_result=r))
        except Exception as e:
            pkdlog(
                "returning error={} method={} stack={}",
                e,
                method,
                pkdexc(simplify=True),
            )
            r = e
        qcall.cortex_db_done(r)
        return None


def _check_output_access(arg, uid):
    """The user may read the run's output: action_stat_image, action_load_output_zip

    Args:
        arg (PKDict): material_id, is_public and modelName (a report of
            template.cortex.SIM_VERSION)
        uid (str): user
    """
    if arg.modelName not in sirepo.template.cortex.SIM_VERSION:
        raise AssertionError(f"invalid modelName={arg.modelName!r}")
    sirepo.sim_api.cortex.material_db.check_material_access(
        arg.material_id, arg.get("is_public"), uid
    )


def _stamped_read(path, stamp):
    """Read a saved result of a run, e.g. a pathway analysis or traces

    Args:
        path (py.path): e.g. in material_db.pathway_results_dir
        stamp (str): identifies the run
    Returns:
        object: what was saved for the run, or None if it wasn't
    """
    if path.exists() and (rv := pykern.pkjson.load_any(path)).stamp == stamp:
        return rv.value
    return None


def _stamped_write(path, stamp, value):
    """Save a result of a run, e.g. a pathway analysis or traces

    The stamp is saved, because a compute may finish after another run is
    imported, see `_stamped_read`.

    Args:
        path (py.path): e.g. in material_db.pathway_results_dir
        stamp (str): identifies the run
        value (object): to save
    """
    pykern.pkio.mkdir_parent_only(path)
    pykern.pkio.atomic_write(
        path, pykern.pkjson.dump_pretty(PKDict(stamp=stamp, value=value))
    )
