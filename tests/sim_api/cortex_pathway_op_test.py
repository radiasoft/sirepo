"""test the cortexSim pathway_analysis op

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import pytest

pytest.importorskip("openmc_pathway_analysis")

_COOLING_SECONDS = 100 * 365 * 24 * 3600

_MODEL = "hcpbSlabAnimation"


def test_pathway_analysis_op(fc):
    from pykern import pkio, pkjson, pkunit
    from pykern.pkcollections import PKDict
    from sirepo.sim_api.cortex import material_db
    import cortex_pathway_util
    import datetime
    import os
    import sirepo.sim_data

    s = sirepo.sim_data.get_class("cortex")

    def _analyze(material_id, op_name="pathway_analysis", **kwargs):
        return fc.sr_post(
            "cortexSim",
            PKDict(
                op_name=op_name,
                op_args=PKDict(
                    material_id=material_id,
                    is_public=False,
                    model=_MODEL,
                    metric="activity",
                    by_element=False,
                    cooling_seconds=_COOLING_SECONDS,
                ).pkupdate(kwargs),
            ),
        )

    def _staged():
        return [
            x.basename
            for x in pkio.sorted_glob(
                fc.sr_user_dir().join("cortex", "lib", s.PATHWAY_LIB_PREFIX + "*")
            )
        ]

    m = fc.sr_post(
        "cortexDb",
        data=PKDict(op_name="insert_material", op_args=PKDict()),
        file_handle=pkunit.data_dir().join("input.xlsx").open("rb"),
    ).op_result.material_id
    pkunit.pkre("not available", _analyze(m).error)
    i = cortex_pathway_util.write_inputs(material_db.cortexdb_path(m, _MODEL))
    r = _analyze(m)
    # not plasma facing
    pkunit.pkeq("First_Wall", r.layer)
    pkunit.pkeq(["I135"], [x.name for x in r.rows])
    pkunit.pkeq(0.0, r.untraced.percent)
    # the run's inputs, named by the run
    t = _staged()
    pkunit.pkeq(len(s.PATHWAY_FILES), len(t))
    pkunit.pkeq(["I"], [x.name for x in _analyze(m, by_element=True).rows])
    pkunit.pkeq(t, _staged())
    # each result is saved with the material and returned without the agent
    d = material_db.pathway_results_dir(m, _MODEL)
    pkunit.pkeq(
        [
            f"pathway_analysis-{_COOLING_SECONDS}-activity-element.json",
            f"pathway_analysis-{_COOLING_SECONDS}-activity-nuclide.json",
            f"traces-{_COOLING_SECONDS}.json",
        ],
        sorted(x.basename for x in d.listdir()),
    )
    f = d.join(f"pathway_analysis-{_COOLING_SECONDS}-activity-nuclide.json")
    x = pkjson.load_any(f)
    pkunit.pkok("traces" not in x.value, "traces saved with the result")
    x.value.total = -1.0
    pkjson.dump_pretty(x, f)
    pkunit.pkeq(-1.0, _analyze(m).total)
    # the saved traces are used by the agent
    f = d.join(f"traces-{_COOLING_SECONDS}.json")
    x = pkjson.load_any(f)
    pkunit.pkeq(["I135"], list(x.value.keys()))
    x.value.I135.fractions = PKDict(Xe136=1.0)
    pkjson.dump_pretty(x, f)
    d.join(f"pathway_analysis-{_COOLING_SECONDS}-activity-element.json").remove()
    r = _analyze(m, by_element=True)
    pkunit.pkeq(["Xe"], [x.name for x in r.rows])
    pkunit.pkok("traces" not in r, "traces returned to the client")
    # another run's inputs are staged, and the saved results aren't used
    n = os.stat(str(i.results)).st_mtime_ns + 10**9
    os.utime(str(i.results), ns=(n, n))
    pkunit.pkne(-1.0, _analyze(m).total)
    pkunit.pkeq(2 * len(s.PATHWAY_FILES), len(_staged()))
    # production pathway of a final nuclide, same inputs
    pkunit.pkeq(
        "Xe135",
        _analyze(m, op_name="pathway_nuclide", nuclide="Xe135").chain[-1].name,
    )
    pkunit.pkeq(2 * len(s.PATHWAY_FILES), len(_staged()))
    with pkunit.pkexcept("httpException"):
        _analyze(m, model="../x")
    with pkunit.pkexcept("httpException"):
        _analyze(m, op_name="pathway_nuclide", nuclide="../x")
    # another user can analyze it once it's public
    u = fc.sr_uid
    material_db.update_sim_summary(
        PKDict(
            material_id=m,
            model=_MODEL,
            version="1",
            completed=datetime.datetime.now(datetime.timezone.utc),
            values=[],
            plots=[],
        ),
        u,
    )
    fc.sr_logout()
    fc.sr_login_as_guest()
    pkunit.pkne(u, fc.sr_uid)
    with pkunit.pkexcept("httpException"):
        _analyze(m)
    with pkunit.pkexcept("httpException"):
        _analyze(m, is_public=True)
    material_db.set_public(m, True, u)
    pkunit.pkeq(["I135"], [x.name for x in _analyze(m, is_public=True).rows])
    # the owner's saved result
    pkunit.pkeq([], _staged())
    # computed on the viewer's agent, with the inputs staged in its lib
    pkunit.pkeq(
        ["I"],
        [x.name for x in _analyze(m, is_public=True, by_element=True).rows],
    )
    pkunit.pkeq(len(s.PATHWAY_FILES), len(_staged()))
