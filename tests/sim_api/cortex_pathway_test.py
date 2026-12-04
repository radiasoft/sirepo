"""test cortex isotopic pathway analysis

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import pytest

pytest.importorskip("openmc_pathway_analysis")


def test_pathway_analysis(monkeypatch):
    from pykern import pkunit
    from pykern.pkcollections import PKDict
    from sirepo import srunit
    import cortex_pathway_util
    import openmc
    import os
    import sirepo.sim_data
    import sirepo.simulation_db
    import sirepo.template.cortex
    import tempfile

    s = sirepo.sim_data.get_class("cortex")
    with srunit.quest_start(want_user=True) as qcall:
        # not empty, the work dir has the user's db
        with pkunit.save_chdir_work(want_empty=False):
            for k, v in cortex_pathway_util.write_inputs(
                pkunit.work_dir().join("inputs")
            ).items():
                for x in ("stamp1", "stamp2", "armor"):
                    s.lib_file_write(s.pathway_lib_file(x, k), v, qcall=qcall)
            # a run which recorded a layer that isn't in its material map
            s.lib_file_write(
                s.pathway_lib_file("armor", "layer"), b"Armor\n", qcall=qcall
            )
            # not in an agent, so lib_file_abspath needs the user
            sirepo.simulation_db._cfg.logged_in_user = qcall.auth.logged_in_user()

            def _compute(**kwargs):
                return sirepo.template.cortex.stateful_compute_pathway_analysis(
                    PKDict(
                        args=PKDict(
                            metric="activity",
                            by_element=False,
                            cooling_seconds=100 * y,
                            stamp="stamp1",
                        ).pkupdate(kwargs),
                    ),
                )

            def _nuclide(nuclide):
                return sirepo.template.cortex.stateful_compute_pathway_nuclide(
                    PKDict(
                        args=PKDict(
                            nuclide=nuclide,
                            cooling_seconds=100 * y,
                            stamp="stamp2",
                        ),
                    ),
                )

            y = sirepo.template.cortex._SECONDS_PER_YEAR
            r = _compute()
            pkunit.pkeq("First_Wall", r.layer)
            pkunit.pkeq("Bq/kg", r.units)
            pkunit.pkeq(100 * y, r.coolingSeconds)
            pkunit.pkeq(False, r.byElement)
            # the nearest step, shutdown, since the results have no step at 1 day
            x = _compute(cooling_seconds=86_400)
            pkunit.pkeq(0, x.coolingSeconds)
            # the time asked for, which a nuclide's pathway is asked for with
            pkunit.pkeq(86_400, x.coolingRequest)
            pkunit.pkeq(["I135"], [x.name for x in r.rows])
            pkunit.pkeq(100.0, round(sum(x.percent for x in r.rows), 6))
            # its share of the layer's mass before irradiation, with U235
            pkunit.pkok(
                0 < r.rows[0].composition < 100, "composition={}", r.rows[0].composition
            )
            pkunit.pkeq(round(r.total, 12), round(sum(x.value for x in r.rows), 12))
            # the final nuclides which carry the activity
            pkunit.pkeq("I135", r.radionuclides[0].name)
            pkunit.pkeq(100.0, round(sum(x.percent for x in r.radionuclides), 6))
            # only with the waste disposal rating
            pkunit.pkok("wasteClass" not in r, "wasteClass with activity")
            # all of it is traced
            pkunit.pkeq(0.0, r.untraced.percent)
            pkunit.pkeq(
                ["I"],
                [x.name for x in _compute(by_element=True).rows],
            )
            x = _compute(metric="waste_disposal_rating")
            pkunit.pkeq(None, x.units)
            pkunit.pkre(r"^Class", x.wasteClass)
            pkunit.pkeq("W/cm³", _compute(metric="decay_heat").units)
            # the pathways of the traced radionuclides
            pkunit.pkeq(["I135"], list(r.pathways.keys()))
            pkunit.pkeq(["I135"], [x.name for x in r.pathways.I135.chain])
            # the new traces are returned to be saved
            t = r.traces
            pkunit.pkeq(["I135"], list(t.keys()))
            # the inputs' directory is removed with the request
            d = []
            m = tempfile.mkdtemp
            monkeypatch.setattr(tempfile, "mkdtemp", lambda: d.append(m()) or d[-1])
            # no time to trace, the traces are sent
            monkeypatch.setattr(sirepo.template.cortex, "_PATHWAY_TRACE_SECS", -1)
            r = _compute(by_element=True, traces=t)
            pkunit.pkeq(["I"], [x.name for x in r.rows])
            pkunit.pkeq(0.0, r.untraced.percent)
            pkunit.pkeq(PKDict(), r.traces)
            pkunit.pkeq(1, len(d))
            pkunit.pkok(not os.path.exists(d[0]), "inputs' directory not removed")
            # the sent traces are used, not traced again
            t.I135.fractions = PKDict(Xe136=1.0)
            pkunit.pkeq(
                ["Xe"], [x.name for x in _compute(by_element=True, traces=t).rows]
            )
            # no traces sent, and there was no time to trace
            r = _compute(stamp="stamp2")
            pkunit.pkeq([], r.rows)
            pkunit.pkeq(100.0, r.untraced.percent)
            pkunit.pkeq(r.total, r.untraced.value)
            pkunit.pkeq("I135", r.radionuclides[0].name)
            monkeypatch.undo()
            with pkunit.pkexcept("invalid metric"):
                _compute(metric="nope")
            with pkunit.pkexcept("invalid cooling_seconds"):
                _compute(cooling_seconds=60)
            with pkunit.pkexcept("layer=Armor not in the material map"):
                _compute(stamp="armor")
            # production pathway of a final nuclide
            r = _nuclide("Xe135")
            pkunit.pkeq("Xe135", r.nuclide)
            pkunit.pkeq(r.origins[0].name, r.chain[0].name)
            pkunit.pkeq(None, r.chain[0].channel)
            pkunit.pkeq("Xe135", r.chain[-1].name)
            pkunit.pkok(r.chain[-1].channel, "no channel to the nuclide")
            # in the material from the start
            r = _nuclide("I135")
            pkunit.pkeq(["I135"], [x.name for x in r.chain])
            with pkunit.pkexcept("invalid nuclide"):
                _nuclide("../x")
            pkunit.pkok(
                "chain_file" not in openmc.config, "openmc chain_file not restored"
            )
