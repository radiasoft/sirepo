"""inputs of cortex isotopic pathway analysis for tests

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

_CHAIN = """<?xml version="1.0"?>
<depletion_chain>
  <nuclide name="U235" decay_modes="0" reactions="1">
    <reaction type="fission" Q="0.0"/>
    <neutron_fission_yields>
      <energies>2.53000e-02</energies>
      <fission_yields energy="2.53000e-02">
        <products>I135 Xe135</products>
        <data>0.06 0.01</data>
      </fission_yields>
    </neutron_fission_yields>
  </nuclide>
  <nuclide name="I135" decay_modes="1" reactions="1" half_life="2.36520E+04">
    <decay type="beta" target="Xe135" branching_ratio="1.0"/>
    <reaction type="(n,gamma)" Q="0.0" target="Xe136" branching_ratio="1.0"/>
  </nuclide>
  <nuclide name="Xe135" decay_modes="0" reactions="0"/>
  <nuclide name="Xe136" decay_modes="0" reactions="0"/>
</depletion_chain>
"""

#: depletion material id of the First_Wall layer
_MAT_ID = "18"


def write_inputs(directory):
    """Pathway analysis inputs with the First_Wall layer, see SimData.PATHWAY_FILES

    Args:
        directory (py.path): created if it doesn't exist
    Returns:
        PKDict: path by key of PATHWAY_FILES
    """
    from pykern import pkio
    from pykern.pkcollections import PKDict
    import sirepo.sim_data

    pkio.mkdir_parent(directory)
    rv = PKDict(
        {
            k: directory.join(v)
            for k, v in sirepo.sim_data.get_class("cortex").PATHWAY_FILES.items()
        }
    )
    rv.chain.write(_CHAIN)
    rv.layer.write("First_Wall\n")
    rv.material_map.write(
        "cell_id,mat_id,material_name,chunk_key,volume_cm3\n"
        + f"67,{_MAT_ID},First_Wall,OB_1_b6,1.0\n",
    )
    _results(rv.results)
    return rv


def _results(path):
    """depletion_results.h5 of one material: a source, shutdown, then 100 years

    Like openmc-pathway-analysis tests/fixtures/make_simple_results.py
    """
    import h5py
    import numpy
    import sirepo.template.cortex

    y = sirepo.template.cortex._SECONDS_PER_YEAR
    n = ["U235", "I135", "Xe135"]
    x = ["fission", "(n,gamma)"]
    t = numpy.array(
        [[0.0, 10.0], [10.0, 10.0 + 100 * y], [10.0 + 100 * y, 10.0 + 100 * y]],
    )
    a = numpy.zeros((len(t), 1, len(n)))
    a[:, 0, 0] = 100.0
    a[:, 0, 1] = 5.0
    r = numpy.zeros((len(t), 1, len(n), len(x)))
    r[0, 0, 0, 0] = 1.0
    r[0, 0, 1, 1] = 0.1
    with h5py.File(str(path), "w") as f:
        f.attrs["filetype"] = numpy.bytes_("depletion results")
        f.attrs["version"] = numpy.array([1, 2], dtype=int)
        f.create_dataset("time", data=t)
        f.create_dataset("number", data=a)
        f.create_dataset("reaction rates", data=r)
        f.create_dataset("eigenvalues", data=numpy.zeros((len(t), 2)))
        f.create_dataset("depletion time", data=numpy.zeros(len(t)))
        # shutdown at step 1
        f.create_dataset("source_rate", data=numpy.array([1.0, 0.0, 0.0]))
        g = f.create_group("materials").create_group(_MAT_ID)
        g.attrs["index"] = 0
        g.attrs["volume"] = 1.0
        g = f.create_group("nuclides")
        for i, v in enumerate(n):
            g.create_group(v).attrs.update(
                {"atom number index": i, "reaction rate index": i}
            )
        g = f.create_group("reactions")
        for i, v in enumerate(x):
            g.create_group(v).attrs["index"] = i
