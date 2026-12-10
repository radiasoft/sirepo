"""test the cortexSim impurity_comparison op

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

_MODEL = "hcpbSlabAnimation"


def test_impurity_comparison_op(fc):
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from sirepo.sim_api.cortex import material_db
    import os
    import sirepo.template.cortex
    import sqlite3

    def _compare(material_id, op_name="impurity_comparison", **kwargs):
        return fc.sr_post(
            "cortexSim",
            PKDict(
                op_name=op_name,
                op_args=PKDict(
                    material_id=material_id,
                    is_public=False,
                    model=_MODEL,
                ).pkupdate(kwargs),
            ),
        )

    m = fc.sr_post(
        "cortexDb",
        data=PKDict(op_name="insert_material", op_args=PKDict()),
        file_handle=pkunit.data_dir().join("input.xlsx").open("rb"),
    ).op_result.material_id
    # the impurities' targets are their max, so the material's run is the max
    pkunit.pkre("Run the material's simulation", _compare(m).error)
    _write_run(m, _MODEL, "max")
    pkunit.pkre("Run the No Impurities simulation", _compare(m).error)
    _write_run(m, sirepo.template.cortex.impurity_report(_MODEL, "min"), "min")
    r = _compare(m)
    pkunit.pkeq("First Wall", r.layer)
    pkunit.pkeq(
        ["waste", "waste_struct_scaled", "shutdown_dose", "decay_heat"],
        [x.name for x in r.plots],
    )
    pkunit.pkeq(
        PKDict(max="Class B", min="Class A"),
        PKDict(
            max=r.classes.waste.rows[0].max.nrcClass,
            min=r.classes.waste.rows[0].min.nrcClass,
        ),
    )
    # the values of each run, for download as the other plots
    p = r.plots[2]
    pkunit.pkeq("Time after irradiation [years]", p.x_label)
    pkunit.pkeq(
        ["max impurities", "no impurities"],
        [x.label for x in p.plots],
    )
    pkunit.pkeq(len(p.x_points), len(p.plots[0].points))
    pkunit.pkok("png" not in p, "png in the reply")
    pkunit.pkeq(
        b"\x89PNG",
        bytes(_compare(m, op_name="impurity_image", name=p.name).image[:4]),
    )
    with pkunit.pkexcept("httpException"):
        _compare(m, op_name="impurity_image", name="../x")
    # saved with the material, and returned without the agent
    d = material_db.impurity_results_dir(m, _MODEL)
    pkunit.pkeq(
        sorted(
            ["comparison.json"]
            + [f"{x.name}.{e}" for x in r.plots for e in ("csv", "png")]
        ),
        sorted(x.basename for x in d.listdir()),
    )
    j = d.join("comparison.json")
    x = pkjson.load_any(j)
    x.value.layer = "saved"
    pkjson.dump_pretty(x, j)
    pkunit.pkeq("saved", _compare(m).layer)
    # a run imported again is compared again
    f = material_db.cortexdb_path(m, _MODEL, "decayheat_all_cells.csv")
    n = os.stat(str(f)).st_mtime_ns + 10**9
    os.utime(str(f), ns=(n, n))
    pkunit.pkeq("First Wall", _compare(m).layer)
    pkunit.pkeq(True, r.sameScaledClasses)
    # a run without one of the plots names it
    pkio.unchecked_remove(f)
    pkunit.pkre(
        "The material's simulation has no decayheat_all_cells.csv", _compare(m).error
    )
    # a target below its max needs the max run
    with sqlite3.connect(str(material_db._path())) as c:
        c.execute(
            "update material_component set target_pct = max_pct / 2"
            " where material_id = ? and min_pct = 0 and max_pct > 0",
            (m,),
        )
    pkunit.pkre("Run the Max Impurities simulation", _compare(m).error)
    _write_run(m, sirepo.template.cortex.impurity_report(_MODEL, "max"), "max")
    pkunit.pkeq("First Wall", _compare(m).layer)
    # an impurity report isn't a neutronics report
    with pkunit.pkexcept("httpException"):
        _compare(m, model="hcpbSlabMinImpurityAnimation")
    # another user's material
    fc.sr_logout()
    fc.sr_login_as_guest()
    with pkunit.pkexcept("httpException"):
        _compare(m)
    with pkunit.pkexcept("httpException"):
        _compare(m, op_name="impurity_image", name=p.name)


def _write_run(material_id, report, impurity):
    """Write the csv files of a run the comparison reads

    Args:
        material_id (int): material, not plasma facing, so the First Wall
        report (str): the run's report
        impurity (str): max or min, the inputs of cortex_impurity_util
    """
    from pykern import pkio
    from sirepo.sim_api.cortex import material_db
    import cortex_impurity_util
    import sirepo.template.cortex

    d = pkio.mkdir_parent(material_db.cortexdb_path(material_id, report))
    f = sirepo.template.cortex.impurity_comparison_files("First_Wall")
    for k, v in cortex_impurity_util.impurity_inputs("First_Wall")[impurity].items():
        pkio.write_text(d.join(f[k]), v)
