"""inputs of the cortex impurity comparison for tests

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

#: times (years after irradiation) of the impurity comparison test data
YEARS = [1.0 / (365 * 24 * 3600), 1.0 / 365, 1.0, 10.0, 100.0, 1000.0]


def impurity_inputs(layer):
    """stateless_compute_impurity_comparison args for layer

    Waste: max impurities Class B until 100 years, then Class A; no impurities
    Class A. Decay heat and shutdown dose: max impurities 10% higher.
    """
    from pykern.pkcollections import PKDict
    import sirepo.template.cortex

    c = sirepo.template.cortex
    rv = PKDict(layer=layer)
    for i, a, v in (
        ("max", [5.0] * 4 + [0.5] * 2, 1.1),
        ("min", [0.5] * 6, 1.0),
    ):
        rv[i] = PKDict()
        for k in c.impurity_comparison_files(layer):
            if k.startswith("waste"):
                rv[i][k] = waste_summary_csv(YEARS, [0.05] * 6, a)
            else:
                rv[i][k] = "Time,Other," + c._IMPURITY_LAYERS[layer][k] + "\n"
                for y in YEARS:
                    rv[i][k] += f"{y},1.0,{v / (1 + y)}\n"
    return rv


def waste_summary_csv(years, table1, table2_class_a):
    """A waste summary csv like slab.py.jinja's

    Table 2 Class B and C are a tenth and a hundredth of Class A, Fetter is
    half of Table 1.
    """
    import sirepo.template.cortex

    c = sirepo.template.cortex
    rv = ",".join(
        ["Time after irradiation [years]", c._NRC_TABLE1, *c._NRC_TABLE2, c._FETTER]
    )
    for y, t1, a in zip(years, table1, table2_class_a):
        rv += "\n" + ",".join(str(x) for x in (y, t1, a, a / 10, a / 100, t1 / 2))
    return rv + "\n"
